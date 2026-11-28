"""Bounded per-request Gemini/Groq/xAI failover for transcribed agent turns.

Keep intake in ADK state, independent of provider. Buffer a completion before
exposing tool calls so a failed stream cannot execute a partial tool call twice.
Native audio/WebSocket sessions are deliberately not routed by this adapter.
"""
import asyncio
from dataclasses import dataclass, field
import os
import time
from typing import Callable

import httpx
from pydantic import PrivateAttr
from google.adk.models.base_llm import BaseLlm
from google.adk.models.llm_response import LlmResponse


class ProvidersUnavailable(RuntimeError):
    code = 503

    def __init__(self):
        # Do not propagate vendor exceptions that might contain credentials/PII.
        super().__init__("No configured AI provider is currently available. The intake is preserved.")


@dataclass
class Endpoint:
    name: str
    factory: Callable[[], BaseLlm] = field(repr=False)
    client: BaseLlm | None = field(default=None, repr=False)
    unavailable_until: float = 0.0


def error_code(error: Exception) -> int | None:
    for candidate in (getattr(error, "code", None), getattr(error, "status_code", None),
                      getattr(getattr(error, "response", None), "status_code", None)):
        try:
            return int(candidate)
        except (ValueError, TypeError):
            pass
    return None


def can_failover(error: Exception) -> bool:
    """Only availability/auth/model access errors, never malformed requests or bugs."""
    code = error_code(error)
    return (code in {401, 402, 403, 404, 408, 429, 500, 502, 503, 504}
            or isinstance(error, (TimeoutError, ConnectionError, httpx.TransportError)))


class ProviderRouter(BaseLlm):
    """Try configured providers in priority order, skipping recent failures."""
    model: str = "civic-provider-router"
    timeout_seconds: float = 45.0
    cooldown_seconds: float = 60.0
    _endpoints: list[Endpoint] = PrivateAttr(default_factory=list)
    _clock: Callable[[], float] = PrivateAttr(default=time.monotonic)

    def __init__(self, endpoints: list[Endpoint], **kwargs):
        super().__init__(**kwargs)
        self._endpoints = endpoints

    def availability(self) -> list[dict]:
        """Local status only. Never polls paid endpoints or exposes credentials."""
        return [{"provider": endpoint.name,
                 "status": "cooling_down" if endpoint.unavailable_until > self._clock() else "configured"}
                for endpoint in self._endpoints]

    async def generate_content_async(self, llm_request, stream=False):
        # Raw audio needs a separately designed speech transport/fallback path.
        if any(getattr(part, "inline_data", None) or getattr(part, "file_data", None)
               for content in llm_request.contents for part in (content.parts or [])):
            raise ValueError("Provider fallback accepts text/transcriptions only. Raw audio needs the voice transport.")
        for endpoint in self._endpoints:
            if endpoint.unavailable_until > self._clock():
                continue
            try:
                async with asyncio.timeout(self.timeout_seconds):
                    if endpoint.client is None:
                        endpoint.client = endpoint.factory()
                    # Each connector gets its own request: adapters may mutate it.
                    request = llm_request.model_copy(deep=True)
                    # ADK populated this with the router's name. Both Gemini and
                    # LiteLLM use request.model, so replace it for EACH attempt.
                    request.model = endpoint.client.model
                    responses = [response async for response in endpoint.client.generate_content_async(
                        request, stream=False)]
                    if not responses:
                        raise ProvidersUnavailable()
                    # Some connectors emit error responses instead of raising.
                    # Treat malformed/blocked responses as request-specific and
                    # never route safety refusals to another provider.
                    failed = next((r for r in responses if r.error_code), None)
                    if failed:
                        try:
                            code = int(failed.error_code)
                        except (ValueError, TypeError):
                            raise ValueError("The provider returned an unsuccessful response.") from None
                        if code not in {401, 402, 403, 404, 408, 429, 500, 502, 503, 504}:
                            raise ValueError("The provider rejected this request.")
                        error = ProvidersUnavailable()
                        error.code = code
                        raise error
            except Exception as error:
                if not can_failover(error):
                    raise
                # Cool down at provider level; no cycling keys/accounts to
                # bypass project quotas. Retry the primary after the cooldown.
                endpoint.unavailable_until = self._clock() + self.cooldown_seconds
                continue
            for response in responses:
                yield response
            return
        raise ProvidersUnavailable()


def build_router() -> ProviderRouter:
    """Build connectors lazily so startup and offline tests never need keys."""
    endpoints = {}
    google_key = os.getenv("GOOGLE_API_KEY", "").strip()
    groq_key = os.getenv("GROQ_API_KEY", "").strip()
    xai_key = os.getenv("XAI_API_KEY", "").strip()
    if google_key:
        def gemini():
            from google import genai
            from google.genai import types
            from google.adk.models.google_llm import Gemini
            model = os.getenv("CIVIC_MODEL", "gemini-flash-latest")
            client = genai.Client(api_key=google_key, vertexai=False,
                http_options=types.HttpOptions(timeout=20000,
                    retry_options=types.HttpRetryOptions(attempts=1)))
            return Gemini(model=model, client=client)
        endpoints["gemini"] = Endpoint("gemini", gemini)
    if groq_key:
        def groq():
            os.environ.setdefault("LITELLM_LOCAL_MODEL_COST_MAP", "True")
            from .groq_model import GroqLlm
            model = os.getenv("GROQ_MODEL", "openai/gpt-oss-20b")
            options = {"reasoning_effort": "low", "include_reasoning": False} if model.startswith("openai/gpt-oss-") else {}
            return GroqLlm(model=f"groq/{model}", api_key=groq_key,
                           api_base="https://api.groq.com/openai/v1", timeout=20, num_retries=0, **options)
        endpoints["groq"] = Endpoint("groq", groq)
    if xai_key:
        def grok():
            # Keep LiteLLM's model-price lookup local; no background network
            # fetch or telemetry is needed for selecting a provider.
            os.environ.setdefault("LITELLM_LOCAL_MODEL_COST_MAP", "True")
            from google.adk.models.lite_llm import LiteLlm
            model = os.getenv("XAI_MODEL", "grok-4.7")
            return LiteLlm(model=f"xai/{model}", api_key=xai_key,
                           api_base="https://api.x.ai/v1", timeout=20, num_retries=0)
        endpoints["grok"] = Endpoint("grok", grok)
    order = [name.strip().lower() for name in os.getenv("AI_PROVIDER_ORDER", "gemini,groq,grok").split(",")]
    if not order or any(name not in {"gemini", "groq", "grok"} for name in order) or len(order) != len(set(order)):
        raise ValueError("AI_PROVIDER_ORDER must list gemini, groq and/or grok without duplicates.")
    return ProviderRouter(endpoints=[endpoints[name] for name in order if name in endpoints])
