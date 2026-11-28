"""Exercise actual ADK Runner/ToolContext without a model key or network call."""
import unittest

from google.adk.models.base_llm import BaseLlm
from google.adk.models.llm_response import LlmResponse
from google.adk.runners import Runner
from google.adk.sessions import InMemorySessionService
from google.genai import types
from pydantic import Field

from civic_agent.agent import root_agent
from civic_agent.tools import STATE_KEY
from civic_agent.provider_router import Endpoint, ProviderRouter


class ScriptedModel(BaseLlm):
    responses: list[LlmResponse] = Field(default_factory=list)

    async def generate_content_async(self, llm_request, stream=False):
        yield self.responses.pop(0)


class QuotaError(Exception):
    code = 429


class QuotaModel(BaseLlm):
    async def generate_content_async(self, llm_request, stream=False):
        raise QuotaError("Simulated exhausted quota")
        yield  # This method must have the async-generator interface.


def call(name, **args):
    return LlmResponse(content=types.Content(role="model", parts=[
        types.Part(function_call=types.FunctionCall(name=name, args=args))]))


class RuntimeTests(unittest.IsolatedAsyncioTestCase):
    async def test_actual_adk_tool_context_persists_only_evidenced_answer(self):
        scripted = ScriptedModel(model="offline-test", responses=[
            call("update_intake", profile_id="streetlight", answers=[
                {"field":"name", "value":"Anu", "evidence":"My name is Anu"}]),
            # Fabricated detail is rejected by the real injected ToolContext.
            call("update_intake", profile_id="streetlight", answers=[
                {"field":"pin_code", "value":"500032", "evidence":"500032"}]),
            LlmResponse(content=types.Content(role="model", parts=[types.Part(text="Which state is the issue in?")])),
        ])
        router = ProviderRouter([Endpoint("gemini", lambda: QuotaModel(model="offline-quota")),
                                 Endpoint("grok", lambda: scripted)])
        agent = root_agent.model_copy(update={"model": router})
        sessions = InMemorySessionService()
        await sessions.create_session(app_name="civic_agent", user_id="offline-user", session_id="offline-case")
        runner = Runner(agent=agent, app_name="civic_agent", session_service=sessions)
        message = types.Content(role="user", parts=[types.Part(text="My name is Anu. A streetlight is broken.")])
        events = [event async for event in runner.run_async(
            user_id="offline-user", session_id="offline-case", new_message=message)]
        session = await sessions.get_session(app_name="civic_agent", user_id="offline-user", session_id="offline-case")
        self.assertEqual(session.state[STATE_KEY]["answers"]["name"], "Anu")
        self.assertNotIn("pin_code", session.state[STATE_KEY]["answers"])
        self.assertTrue(any(e.is_final_response() for e in events))
        self.assertEqual(router.availability()[0]["status"], "cooling_down")


if __name__ == "__main__":
    unittest.main()
