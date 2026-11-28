import unittest
from types import SimpleNamespace
from unittest.mock import patch

from google.adk.events import Event
from google.genai import types
from fastapi.testclient import TestClient

from civic_agent import tools
from civic_agent.voice import voice_run_config, build_voice_agent
from voice_server import create_voice_app, event_messages
from test_agent import Context, complete


class VoiceConfigTests(unittest.TestCase):
    def test_native_voice_has_vad_barge_in_and_transcripts(self):
        config = voice_run_config()
        self.assertEqual(config.streaming_mode.value, "bidi")
        self.assertEqual(config.response_modalities, ["AUDIO"])
        self.assertFalse(config.realtime_input_config.automatic_activity_detection.disabled)
        self.assertEqual(config.realtime_input_config.activity_handling.value, "START_OF_ACTIVITY_INTERRUPTS")
        self.assertIsNotNone(config.input_audio_transcription)
        self.assertIsNotNone(config.output_audio_transcription)
        self.assertFalse(config.save_live_blob)
        self.assertEqual(build_voice_agent().model, "gemini-3.8-live")

    def test_interruption_event_discards_same_event_obsolete_audio(self):
        event = Event(author="civic_agent", interrupted=True,
            content=types.Content(role="model", parts=[types.Part(inline_data=types.Blob(data=b"00", mime_type="audio/pcm;rate=24000"))]))
        self.assertEqual(event_messages(event), [{"type": "interrupt"}])

    def test_all_parts_and_control_events_forwarded(self):
        event = Event(author="civic_agent", turn_complete=True,
            output_transcription=types.Transcription(text="Hello", finished=True),
            content=types.Content(role="model", parts=[types.Part(inline_data=types.Blob(data=b"00", mime_type="audio/pcm;rate=24000"))]))
        self.assertEqual([m["type"] for m in event_messages(event)], ["agent_transcript", "audio", "turn_complete"])


class LiveEvidenceTests(unittest.TestCase):
    def setUp(self):
        self.ctx = Context()
        complete(self.ctx)
        self.ctx.run_config = voice_run_config()
        self.ctx.session = SimpleNamespace(events=[])
        self.ctx.invocation_id = "one-live-invocation"

    def spoken(self, text, finished=True, author="user"):
        self.ctx.session.events.append(Event(author=author, invocation_id=self.ctx.invocation_id,
            input_transcription=types.Transcription(text=text, finished=finished)))

    def test_finished_live_transcript_is_valid_evidence(self):
        self.spoken("My name is Ravi")
        result = tools.record_answer("name", "Ravi", "My name is Ravi", self.ctx)
        self.assertTrue(result["accepted"])

    def test_original_script_evidence_can_ground_a_translated_value(self):
        self.spoken('यह तेलंगाना राज्य में है')
        result = tools.record_answer('state','Telangana','तेलंगाना',self.ctx)
        self.assertTrue(result['accepted'])
        self.assertEqual(result['value'],'Telangana')

    def test_translated_quote_is_not_fabricated_as_user_speech(self):
        self.spoken('यह तेलंगाना राज्य में है')
        result = tools.record_answer('state','Telangana','Telangana',self.ctx)
        self.assertEqual(result['error'],'missing_user_evidence')
        self.assertEqual(result['field'],'state')

    def test_live_typed_input_is_grounded_in_a_user_event(self):
        self.ctx.session.events.append(Event(author='user',invocation_id=self.ctx.invocation_id,
            content=types.Content(role='user',parts=[types.Part(text='My name is Ravi')])))
        result=tools.record_answer('name','Ravi','My name is Ravi',self.ctx)
        self.assertTrue(result['accepted'])

    def test_partial_audio_turn_cannot_reuse_earlier_yes(self):
        self.spoken("yes")
        self.spoken("no wait", finished=False)
        self.assertEqual(tools._user_text(self.ctx), "")

    def test_two_spoken_turns_can_confirm_inside_one_live_invocation(self):
        self.spoken("That is all")
        review = tools.prepare_review(self.ctx)
        self.assertEqual(tools.finalize_prototype(review["review_token"], self.ctx)["error"], "wait_for_user_confirmation")
        self.spoken("confirm")
        self.assertEqual(tools.finalize_prototype(review["review_token"], self.ctx)["status"], "prototype_draft_confirmed")

    def test_interrupted_review_requires_a_fresh_summary(self):
        self.spoken("That is all")
        review = tools.prepare_review(self.ctx)
        self.ctx.session.events.append(Event(author="civic_agent", invocation_id=self.ctx.invocation_id, interrupted=True))
        self.spoken("confirm")
        self.assertEqual(tools.finalize_prototype(review["review_token"], self.ctx)["error"], "review_required")

    def test_assistant_transcript_cannot_become_user_evidence(self):
        self.spoken("Ravi", author="civic_agent")
        self.assertEqual(tools.record_answer("name", "Ravi", "Ravi", self.ctx)["error"], "missing_user_evidence")


class VoiceServerTests(unittest.TestCase):
    def test_keyless_page_loads_and_cross_origin_websocket_is_rejected(self):
        with patch.dict("os.environ", {"GOOGLE_API_KEY": ""}):
            client = TestClient(create_voice_app())
            self.assertEqual(client.get("/").status_code, 200)
            self.assertFalse(client.get("/status").json()["configured"])
            self.assertEqual(client.get("/static/client.js").status_code, 200)
            with self.assertRaises(Exception):
                with client.websocket_connect("/voice", headers={"origin": "http://evil.example"}):
                    pass
            with client.websocket_connect("/voice", headers={"origin": "http://testserver"}) as socket:
                message = socket.receive_json()
                self.assertEqual(message["type"], "error")
                self.assertIn("key not set", message["text"])


if __name__ == "__main__":
    unittest.main()
