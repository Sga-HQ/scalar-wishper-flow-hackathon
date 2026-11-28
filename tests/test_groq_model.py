import unittest
from unittest.mock import patch
from unittest.mock import AsyncMock
from google.genai import types
from google.adk.models.llm_request import LlmRequest
from google.adk.models.llm_response import LlmResponse
from google.adk.models.lite_llm import LiteLlm
from civic_agent.groq_model import GroqLlm, without_thoughts


class GroqHistoryTests(unittest.TestCase):
    def test_history_removes_thoughts_preserving_tools_and_user_messages(self):
        history = [types.Content(role='user',parts=[types.Part(text='A lamp is broken')]),
            types.Content(role='model',parts=[types.Part(text='internal reasoning',thought=True),
                types.Part(function_call=types.FunctionCall(name='select_service',args={'profile_id':'streetlight'}))])]
        cleaned = without_thoughts(history)
        self.assertEqual(cleaned[0].parts[0].text,'A lamp is broken')
        self.assertEqual(cleaned[1].parts[0].function_call.name,'select_service')
        self.assertEqual(len(cleaned[1].parts),1)
        self.assertEqual(len(history[1].parts),2)


class GroqAdapterTests(unittest.IsolatedAsyncioTestCase):
    async def test_short_quota_refill_is_honoured_without_key_rotation(self):
        attempts=[]
        class QuotaError(Exception):
            status_code=429
        async def fake_generate(self, request, stream=False):
            attempts.append(1)
            if len(attempts)==1:
                raise QuotaError('Please try again in 15.405s.')
            yield LlmResponse(content=types.Content(role='model',parts=[types.Part(text='Ready')]))
        model=GroqLlm(model='groq/offline-test',api_key='fake')
        with patch.object(LiteLlm,'generate_content_async',fake_generate), patch('civic_agent.groq_model.asyncio.sleep',new_callable=AsyncMock) as sleep:
            responses=[r async for r in model.generate_content_async(LlmRequest())]
        self.assertEqual(len(attempts),2)
        sleep.assert_awaited_once_with(15.655)
        self.assertEqual(responses[0].content.parts[0].text,'Ready')

    async def test_millisecond_refill_guidance_is_also_honoured(self):
        attempts=[]
        class QuotaError(Exception):
            status_code=429
        async def fake_generate(self, request, stream=False):
            attempts.append(1)
            if len(attempts)==1:raise QuotaError('Please try again in 360ms.')
            yield LlmResponse(content=types.Content(role='model',parts=[types.Part(text='Ready')]))
        model=GroqLlm(model='groq/offline-test',api_key='fake')
        with patch.object(LiteLlm,'generate_content_async',fake_generate), patch('civic_agent.groq_model.asyncio.sleep',new_callable=AsyncMock) as sleep:
            responses=[r async for r in model.generate_content_async(LlmRequest())]
        sleep.assert_awaited_once_with(.61)
        self.assertEqual(len(responses),1)

    async def test_adapter_cleans_both_request_and_response_without_dropping_tools(self):
        async def fake_generate(self, request, stream=False):
            assert not any(p.thought for c in request.contents for p in c.parts)
            yield LlmResponse(content=types.Content(role='model',parts=[
                types.Part(text='internal',thought=True),
                types.Part(function_call=types.FunctionCall(name='get_intake_status',args={}))]))
        model=GroqLlm(model='groq/offline-test',api_key='fake')
        request=LlmRequest(contents=[types.Content(role='model',parts=[
            types.Part(text='internal',thought=True),types.Part(text='Hello')])])
        with patch.object(LiteLlm,'generate_content_async',fake_generate):
            results=[r async for r in model.generate_content_async(request)]
        self.assertEqual(len(results[0].content.parts),1)
        self.assertEqual(results[0].content.parts[0].function_call.name,'get_intake_status')
        self.assertEqual(len(request.contents[0].parts),2)
