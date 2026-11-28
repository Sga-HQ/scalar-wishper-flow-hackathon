import unittest
from unittest.mock import patch
from copy import deepcopy
import httpx
from types import SimpleNamespace
from google.genai import types
from google.adk.models.llm_response import LlmResponse
from civic_agent.agent import civic_output_guard
from civic_agent.scope import programming_request
from civic_agent.voice_protocol import TurnOutputGate,VerifiedSpeechBuffer
from civic_agent.routing import suggested_department
from civic_agent.catalog import PROFILES
from civic_agent.location import lookup_location,confirm_location,LOCATION_KEY
from civic_agent import tools
from test_agent import Context,complete,answer

class ScopeAndVoiceTests(unittest.TestCase):
    def test_hindi_language_label_cannot_publish_an_english_reply(self):
        from civic_agent.presentation import update_display,PREFERENCES_KEY
        ctx=Context();ctx.state[PREFERENCES_KEY]={'screen_language':'hi','spoken_language':'hi'}
        self.assertEqual(update_display('hi','I changed the screen to Hindi.',[],ctx)['error'],'untranslated_display')
        self.assertTrue(update_display('hi','अब स्क्रीन हिंदी में है।',[],ctx)['display_updated'])

    def test_display_cannot_invent_a_demo_reference(self):
        from civic_agent.presentation import update_display
        ctx=Context()
        result=update_display('en','Your receipt is DEMO-1234567890.',[],ctx)
        self.assertEqual(result['error'],'receipt_reference_mismatch')

    def test_programming_requests_and_generated_code_are_not_civic_replies(self):
        for text in ['Write bubble sort in C','Void bubbleSort(int arr[], int n) { }','Give me a Python program','कोड लिखिए']:
            self.assertTrue(programming_request(text),text)
        for text in ['My PIN code is 500081','The streetlight in C Block is off','My birth certificate has a spelling error']:
            self.assertFalse(programming_request(text),text)
        ctx=SimpleNamespace(state={'civic_preferences':{'spoken_language':'hi'}})
        result=civic_output_guard(ctx,LlmResponse(content=types.Content(role='model',parts=[types.Part(text='Here is bubble sort in C. void bubbleSort() {}')])) )
        self.assertNotIn('bubble',result.content.parts[0].text)
        self.assertIn('नागरिक',result.content.parts[0].text)

    def test_one_spoken_reply_per_user_turn_but_all_chunks_survive(self):
        gate=TurnOutputGate();gate.new_user_turn()
        self.assertFalse(gate.allow({'type':'turn_complete'}))
        self.assertTrue(gate.allow({'type':'audio','data':'identical'}))
        self.assertTrue(gate.allow({'type':'audio','data':'identical'}))
        self.assertTrue(gate.allow({'type':'turn_complete'}))
        self.assertFalse(gate.allow({'type':'audio'}))
        self.assertFalse(gate.allow({'type':'agent_transcript'}))
        self.assertFalse(gate.allow({'type':'turn_complete'}))
        gate.transcription(False);epoch=gate.epoch;gate.transcription(True)
        self.assertEqual(gate.epoch,epoch)
        self.assertTrue(gate.allow({'type':'audio'}))
        self.assertTrue(gate.allow({'type':'interrupt'}))

class SpeechValidationTests(unittest.TestCase):
    def test_wrong_or_repeated_spoken_text_never_releases_audio(self):
        buffer=VerifiedSpeechBuffer();buffer.approve('The streetlight is not working. Is that correct?')
        buffer.add({'type':'audio','data':'audio'})
        buffer.add({'type':'agent_transcript','text':'Here is an explanation about a ride to the airport.','finished':True})
        self.assertIsNone(buffer.release())
        buffer.transcript=buffer.plan+' '+buffer.plan
        self.assertIsNone(buffer.release())
        buffer.transcript=buffer.plan
        self.assertEqual([x['type'] for x in buffer.release()],['agent_transcript','audio','turn_complete'])

    def test_transport_repair_cannot_supply_civic_evidence(self):
        ctx=Context().turn('[TRANSPORT CONTROL] My name is Fake')
        tools.select_service('streetlight',ctx)
        self.assertEqual(tools.record_answer('name','Fake','My name is Fake',ctx)['error'],'missing_user_evidence')

class DraftTests(unittest.TestCase):
    def test_pin_is_asked_but_explicit_skip_allows_submission(self):
        ctx=Context();complete(ctx);record=deepcopy(ctx.state[tools.STATE_KEY]);record.pop('pin_status');ctx.state[tools.STATE_KEY]=record
        status=tools.get_intake_status(ctx)
        self.assertEqual(status['missing_required'],[])
        self.assertTrue(status['pin_decision_pending'])
        self.assertIn('PIN',status['next_question'])
        ctx.turn("I don't know the PIN",'skip')
        result=tools.record_answer('pin_code','skip',"I don't know the PIN",ctx)
        self.assertTrue(result['accepted'])
        self.assertEqual(result['intake']['status'],'ready_for_review')

    def test_unchanged_answer_does_not_invalidate_or_repeat_review(self):
        ctx=Context();complete(ctx);review=tools.prepare_review(ctx);before=deepcopy(ctx.state[tools.STATE_KEY]);value=before['answers']['name'];ctx.turn(value,'same-answer')
        result=tools.record_answer('name',value,value,ctx)
        self.assertTrue(result['unchanged'])
        self.assertEqual(ctx.state[tools.STATE_KEY],before)

    def test_repeated_review_reuses_token_and_does_not_re_read(self):
        ctx=Context();complete(ctx);first=tools.prepare_review(ctx);ctx.turn('confirm','new-confirmation');second=tools.prepare_review(ctx)
        self.assertEqual(first['review_token'],second['review_token'])
        self.assertTrue(second['unchanged_review'])
        self.assertTrue(tools.finalize_prototype(second['review_token'],ctx)['mock_sent'])

    def test_implied_language_intent_does_not_require_magic_command(self):
        from civic_agent.presentation import set_language_preferences,PREFERENCES_KEY
        for phrase in ["I cannot read English",'Hindi mein dikhao','Hindi please']:
            ctx=Context().turn(phrase);ctx.state[PREFERENCES_KEY]={'spoken_language':'hi','screen_language':'en','screen_confirmed':True}
            result=set_language_preferences('','hi',phrase,ctx)
            self.assertEqual(result['preferences']['screen_language'],'hi')

    def test_demo_receipt_includes_likely_department_without_real_delivery(self):
        ctx=Context();complete(ctx,'water_supply');review=tools.prepare_review(ctx);ctx.turn('confirm','new-confirmation')
        receipt=tools.finalize_prototype(review['review_token'],ctx)
        self.assertTrue(receipt['mock_sent'])
        self.assertFalse(receipt['official_submission'])
        self.assertEqual(receipt['delivery_mode'],'simulation')
        self.assertEqual(receipt['suggested_department']['key'],'water')
        self.assertFalse(receipt['suggested_department']['verified_local_routing'])
        self.assertEqual({suggested_department(profile)['key']=='grievance' for profile in PROFILES if profile!='follow_up'},{False})

class LocationTests(unittest.IsolatedAsyncioTestCase):
    async def test_city_state_requires_fresh_confirmation(self):
        ctx=Context().turn('Hyderabad','city-turn');tools.select_service('streetlight',ctx);tools.record_answer('city','Hyderabad','Hyderabad',ctx)
        rows=[{'state':'Telangana','district':'Hyderabad','post_office':'Hyderabad GPO','pin_code':'500001'}]
        with patch('civic_agent.location.fetch_postal',return_value=rows):
            result=await lookup_location('Hyderabad','',ctx)
        self.assertNotIn('state',ctx.state[tools.STATE_KEY]['answers'])
        candidate=result['candidates'][0]['id']
        self.assertEqual(confirm_location(candidate,ctx)['error'],'wait_for_location_confirmation')
        ctx.turn('yes','next-turn')
        self.assertTrue(confirm_location(candidate,ctx)['accepted'])
        self.assertEqual(ctx.state[tools.STATE_KEY]['answers']['state'],'Telangana')

    async def test_pin_lookup_never_guesses_city_or_locality(self):
        ctx=Context().turn('500081','pin');tools.select_service('water_supply',ctx);tools.record_answer('pin_code','500081','500081',ctx)
        rows=[{'state':'Telangana','district':'Hyderabad','post_office':'Madhapur','pin_code':'500081'}, {'state':'Telangana','district':'Hyderabad','post_office':'Cyberabad','pin_code':'500081'}]
        with patch('civic_agent.location.fetch_postal',return_value=rows):result=await lookup_location('','500081',ctx)
        self.assertEqual(result['candidates'][0]['post_offices'],['Cyberabad','Madhapur'])
        ctx.turn('yes','confirmation');confirm_location(result['candidates'][0]['id'],ctx)
        answers=ctx.state[tools.STATE_KEY]['answers']
        self.assertEqual(answers['state'],'Telangana')
        self.assertNotIn('city',answers);self.assertNotIn('locality',answers)

    async def test_conflict_and_stale_suggestion_do_not_overwrite(self):
        ctx=Context();complete(ctx);ctx.turn('500081','pin');tools.record_answer('pin_code','500081','500081',ctx)
        rows=[{'state':'Telangana','district':'Hyderabad','post_office':'Madhapur','pin_code':'500081'}]
        with patch('civic_agent.location.fetch_postal',return_value=rows):result=await lookup_location('','500081',ctx)
        candidate=result['candidates'][0]['id'];ctx.turn('Pune','new-city');tools.record_answer('city','Pune','Pune',ctx);ctx.turn('yes','confirmation')
        self.assertEqual(confirm_location(candidate,ctx)['error'],'location_suggestion_stale')

    async def test_lookup_failure_falls_back_to_manual_and_rejects_unknown_input(self):
        ctx=Context().turn('Hyderabad');tools.select_service('streetlight',ctx);tools.record_answer('city','Hyderabad','Hyderabad',ctx)
        with patch('civic_agent.location.fetch_postal',side_effect=httpx.ConnectError('unavailable')):
            self.assertEqual((await lookup_location('Hyderabad','',ctx))['status'],'unavailable')
        self.assertEqual((await lookup_location('','123',ctx))['error'],'invalid_pin')
        self.assertEqual((await lookup_location('Pune','',ctx))['error'],'user_supplied_city_required')

if __name__=='__main__':unittest.main()
