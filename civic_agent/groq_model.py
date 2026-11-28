"""Groq adapter: do not replay ADK thought parts as reasoning_content.

Groq's chat endpoint rejects that assistant-history property. Preserve normal
content and tool calls, while omitting provider-specific internal reasoning.
"""
from google.adk.models.lite_llm import LiteLlm
import asyncio
import re


def without_thoughts(contents):
    cleaned = []
    for content in contents:
        parts = [part for part in (content.parts or []) if not part.thought]
        if parts:
            cleaned.append(content.model_copy(update={"parts": parts}, deep=True))
    return cleaned


class GroqLlm(LiteLlm):
    async def generate_content_async(self, llm_request, stream=False):
        request = llm_request.model_copy(deep=True)
        request.contents = without_thoughts(request.contents)
        # Honour short provider-supplied refill delays without changing accounts.
        # Buffer before yielding so retries never replay an exposed tool call.
        responses = []
        for attempt in range(3):
            try:
                responses = [r async for r in super().generate_content_async(request, stream=stream)]
                break
            except Exception as error:
                code = getattr(error, 'status_code', None) or getattr(error, 'code', None)
                delay = re.search(r'try again in\s+([0-9]+(?:\.[0-9]+)?)(ms|s)', str(error), re.I)
                seconds = (float(delay.group(1)) / (1000 if delay.group(2).lower() == 'ms' else 1)) if delay else None
                if str(code) != '429' or attempt == 2 or seconds is None or seconds > 20:
                    raise
                await asyncio.sleep(max(0.25, seconds + 0.25))
        for response in responses:
            if response.content:
                parts = [part for part in (response.content.parts or []) if not part.thought]
                response = response.model_copy(deep=True)
                response.content.parts = parts
            yield response
