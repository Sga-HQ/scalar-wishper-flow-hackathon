"""Fault-injection tests; no real credentials or provider requests."""
import asyncio
import os
import unittest
from unittest.mock import patch

from google.adk.models.base_llm import BaseLlm
from google.adk.models.llm_request import LlmRequest
from google.adk.models.llm_response import LlmResponse
from google.genai import types
from pydantic import PrivateAttr

from civic_agent.provider_router import Endpoint, ProviderRouter, ProvidersUnavailable, build_router


class APIError(Exception):
    def __init__(self, code):
        self.code = code
        super().__init__("secret-should-never-be-returned")


class FakeProvider(BaseLlm):
    model: str = "offline-provider"
    calls: int = 0
    _error: Exception | None = PrivateAttr(default=None)
    _partial: bool = PrivateAttr(default=False)
    _delay: float = PrivateAttr(default=0)
    _requests: list = PrivateAttr(default_factory=list)

    def __init__(self, error=None, partial=False, delay=0, **kwargs):
        super().__init__(**kwargs)
        self._error, self._partial, self._delay = error, partial, delay

    async def generate_content_async(self, llm_request, stream=False):
        self.calls += 1
        self._requests.append(llm_request)
        if self._partial:
            yield LlmResponse(content=types.Content(role="model", parts=[types.Part(text="discard me")]))
        if self._delay:
            await asyncio.sleep(self._delay)
        if self._error:
            raise self._error
        yield LlmResponse(content=types.Content(role="model", parts=[types.Part(text="success")]))


def endpoint(name, provider):
    return Endpoint(name, lambda: provider)


class RouterTests(unittest.IsolatedAsyncioTestCase):
    async def test_primary_success_no_fallback(self):
        a, b = FakeProvider(), FakeProvider()
        router = ProviderRouter([endpoint("gemini", a), endpoint("grok", b)])
        responses = [r async for r in router.generate_content_async(LlmRequest())]
        self.assertEqual((a.calls, b.calls, len(responses)), (1, 0, 1))

    async def test_availability_failures_switch_provider(self):
        for code in [401, 402, 403, 404, 408, 429, 500, 502, 503, 504]:
            with self.subTest(code=code):
                a, b = FakeProvider(APIError(code)), FakeProvider()
                router = ProviderRouter([endpoint("gemini", a), endpoint("grok", b)])
                responses = [r async for r in router.generate_content_async(LlmRequest())]
                self.assertEqual((a.calls, b.calls), (1, 1))
                self.assertEqual(responses[0].content.parts[0].text, "success")

    async def test_request_errors_do_not_switch(self):
        for error in [APIError(400), APIError(422), ValueError("bug")]:
            a, b = FakeProvider(error), FakeProvider()
            router = ProviderRouter([endpoint("gemini", a), endpoint("grok", b)])
            with self.assertRaises(type(error)):
                _ = [r async for r in router.generate_content_async(LlmRequest())]
            self.assertEqual(b.calls, 0)

    async def test_partial_failed_output_not_exposed(self):
        a, b = FakeProvider(APIError(503), partial=True), FakeProvider()
        router = ProviderRouter([endpoint("gemini", a), endpoint("grok", b)])
        results = [r async for r in router.generate_content_async(LlmRequest(), stream=True)]
        self.assertEqual([r.content.parts[0].text for r in results], ["success"])

    async def test_cooldown_skips_failed_provider_and_then_recovers(self):
        a, b = FakeProvider(APIError(429)), FakeProvider()
        router = ProviderRouter([endpoint("gemini", a), endpoint("grok", b)])
        router._clock = lambda: 100.0
        _ = [r async for r in router.generate_content_async(LlmRequest())]
        _ = [r async for r in router.generate_content_async(LlmRequest())]
        self.assertEqual((a.calls, b.calls), (1, 2))
        self.assertEqual(router.availability()[0]["status"], "cooling_down")
        a._error = None
        router._clock = lambda: 161.0
        _ = [r async for r in router.generate_content_async(LlmRequest())]
        self.assertEqual((a.calls, b.calls), (2, 2))

    async def test_timeout_switches(self):
        a, b = FakeProvider(delay=0.05), FakeProvider()
        router = ProviderRouter([endpoint("gemini", a), endpoint("grok", b)], timeout_seconds=0.01)
        _ = [r async for r in router.generate_content_async(LlmRequest())]
        self.assertEqual(b.calls, 1)

    async def test_all_down_error_is_redacted(self):
        router = ProviderRouter([endpoint("gemini", FakeProvider(APIError(429))),
                                 endpoint("grok", FakeProvider(APIError(503)))])
        with self.assertRaises(ProvidersUnavailable) as raised:
            _ = [r async for r in router.generate_content_async(LlmRequest())]
        self.assertNotIn("secret-should", str(raised.exception))

    async def test_request_and_history_are_preserved(self):
        a, b = FakeProvider(APIError(503), model="gemini-model"), FakeProvider(model="xai/grok-model")
        router = ProviderRouter([endpoint("gemini", a), endpoint("grok", b)])
        request = LlmRequest(contents=[types.Content(role="user", parts=[types.Part(text="My name is Anu")])])
        _ = [r async for r in router.generate_content_async(request)]
        self.assertEqual(b._requests[0].contents, request.contents)
        self.assertIsNot(b._requests[0], request)
        self.assertEqual(a._requests[0].model, "gemini-model")
        self.assertEqual(b._requests[0].model, "xai/grok-model")
        self.assertIsNone(request.model)

    async def test_no_key_is_valid_startup_but_not_a_fake_model_response(self):
        with patch.dict(os.environ, {}, clear=True):
            router = build_router()
        self.assertEqual(router.availability(), [])
        with self.assertRaises(ProvidersUnavailable):
            _ = [r async for r in router.generate_content_async(LlmRequest())]

    async def test_native_audio_is_explicitly_unsupported(self):
        provider = FakeProvider()
        router = ProviderRouter([endpoint("gemini", provider)])
        request = LlmRequest(contents=[types.Content(role="user", parts=[types.Part(inline_data=types.Blob(data=b"00", mime_type="audio/pcm"))])])
        with self.assertRaises(ValueError):
            _ = [r async for r in router.generate_content_async(request)]
        self.assertEqual(provider.calls, 0)


class ConfigurationTests(unittest.TestCase):
    def test_installed_connectors_construct_without_network_or_real_keys(self):
        with patch.dict(os.environ, {"GOOGLE_API_KEY": "fake-google", "XAI_API_KEY": "fake-xai", "AI_PROVIDER_ORDER": "gemini,grok"}, clear=True):
            router = build_router()
            clients = [endpoint.factory() for endpoint in router._endpoints]
        self.assertEqual(clients[0].model, "gemini-flash-latest")
        self.assertEqual(clients[1].model, "xai/grok-4.7")

    def test_keys_are_not_in_repr_or_status_and_priority_can_change(self):
        with patch.dict(os.environ, {"GOOGLE_API_KEY": "fake-google-secret", "XAI_API_KEY": "fake-xai-secret", "AI_PROVIDER_ORDER": "grok,gemini"}, clear=True):
            router = build_router()
        self.assertEqual([x["provider"] for x in router.availability()], ["grok", "gemini"])
        self.assertNotIn("fake-", repr(router))
        self.assertNotIn("fake-", str(router.availability()))

    def test_either_provider_can_be_used_alone(self):
        for key, provider in [("GOOGLE_API_KEY", "gemini"), ("GROQ_API_KEY", "groq"), ("XAI_API_KEY", "grok")]:
            with patch.dict(os.environ, {key: "fake"}, clear=True):
                router = build_router()
            self.assertEqual(router.availability(), [{"provider": provider, "status": "configured"}])

    def test_groq_connector_and_priority(self):
        with patch.dict(os.environ, {"GOOGLE_API_KEY": "fake-google", "GROQ_API_KEY": "fake-groq", "AI_PROVIDER_ORDER": "gemini,groq"}, clear=True):
            router = build_router()
            client = router._endpoints[1].factory()
        self.assertEqual(client.model, "groq/openai/gpt-oss-20b")
        self.assertEqual([e["provider"] for e in router.availability()], ["gemini", "groq"])

    def test_invalid_provider_order_fails_clearly(self):
        with patch.dict(os.environ, {"AI_PROVIDER_ORDER": "gemini,gemini"}, clear=True):
            with self.assertRaises(ValueError):
                build_router()


if __name__ == "__main__":
    unittest.main()
