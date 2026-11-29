import unittest
from unittest.mock import patch
from fastapi.testclient import TestClient
from google.adk.events import Event
from google.genai import types
from voice_server import create_voice_app, intake_message
from civic_agent.tools import STATE_KEY
from civic_agent.presentation import DISPLAY_KEY

def presentation_event():
    event=Event(author='civic_agent');event.actions.state_delta[DISPLAY_KEY]={'language':'en','assistant_text':'Hello','spoken_text':'Hello','values':{},'revision':0};return event

def receive_reply(ws):
    received=[]
    for _ in range(12):
        msg=ws.receive_json();received.append(msg['type'])
        if msg['type']=='error':raise AssertionError(msg)
        if msg['type']=='turn_complete':return received
    raise AssertionError(received)

RECORD = {'profile_id':'streetlight','answers':{'name':'Ravi','state':'Telangana','city':'Hyderabad','locality':'Madhapur','issue_location':'Market Road near school','description':'Streetlight does not work','fault_type':'off'},'revision':1,'review':{'token':'never-expose-this','digest':'private'},'receipt':None}
class FakeRunner:
    def __init__(self, **kwargs): pass
    async def run_async(self, **kwargs):
        event=Event(author='civic_agent')
        event.actions.state_delta[STATE_KEY]=RECORD
        yield event
        yield Event(author='civic_agent',content=types.Content(role='model',parts=[types.Part(text='Please review your draft.')]))

class UnavailableRunner:
    def __init__(self, **kwargs): pass
    async def run_async(self, **kwargs):
        yield Event(author='civic_agent',content=types.Content(role='model',parts=[types.Part(text='The AI service is not available or its key is not configured. Your current intake is unchanged. Please retry after configuration is checked.')]))

class DuplicateLiveRunner:
    def __init__(self,**kwargs):pass
    async def run_live(self,**kwargs):
        import asyncio
        yield presentation_event()
        for i in range(2):
            yield Event(author='civic_agent',output_transcription=types.Transcription(text='Hello',finished=True),content=types.Content(role='model',parts=[types.Part(inline_data=types.Blob(data=b'00',mime_type='audio/pcm;rate=24000'))]))
            yield Event(author='civic_agent',turn_complete=True)
        event=Event(author='civic_agent');event.actions.state_delta[STATE_KEY]=RECORD;yield event
        await asyncio.Event().wait()

class ScopeRunner:
    inputs=[]
    def __init__(self,**kwargs):pass
    async def run_async(self,**kwargs):
        self.inputs.append(kwargs['new_message'].parts[0].text)
        yield Event(author='civic_agent',content=types.Content(role='model',parts=[types.Part(text='What civic issue can I help with?')]))

class MismatchedSpeechRunner:
    def __init__(self,**kwargs):pass
    async def run_live(self,**kwargs):
        import asyncio
        yield presentation_event()
        for _ in range(2):
            yield Event(author='civic_agent',output_transcription=types.Transcription(text='An unrelated airport journey',finished=True),content=types.Content(role='model',parts=[types.Part(inline_data=types.Blob(data=b'bad',mime_type='audio/pcm;rate=24000'))]))
            yield Event(author='civic_agent',turn_complete=True)
        await asyncio.Event().wait()

class FakeLiveRunner:
    def __init__(self, **kwargs): pass
    async def run_live(self, **kwargs):
        import asyncio
        yield Event(author='civic_agent',turn_complete=True)
        yield presentation_event()
        yield Event(author='civic_agent',output_transcription=types.Transcription(text='Hello',finished=True),content=types.Content(role='model',parts=[types.Part(inline_data=types.Blob(data=b'00',mime_type='audio/pcm;rate=24000'))]))
        yield Event(author='civic_agent',turn_complete=True)
        await asyncio.Event().wait()

class StalledLiveRunner:
    def __init__(self,**kwargs):pass
    async def run_live(self,**kwargs):
        import asyncio
        if False:yield Event(author='civic_agent')
        await asyncio.Event().wait()

class IntegrationTests(unittest.TestCase):
    def test_stalled_real_transport_reports_timeout_instead_of_hanging(self):
        with patch.dict('os.environ',{'GOOGLE_API_KEY':'test-placeholder'}),patch('voice_server.Runner',StalledLiveRunner),patch('voice_server.REPLY_TIMEOUT_SECONDS',0.1):
            client=TestClient(create_voice_app())
            with client.websocket_connect('/voice',headers={'origin':'http://testserver'}) as ws:
                self.assertEqual(ws.receive_json()['type'],'ready')
                ws.send_json({'type':'text','text':'Please correct my name.'})
                self.assertEqual(ws.receive_json()['code'],'reply_timeout')

    def test_render_host_accepts_http_and_same_origin_voice_and_text(self):
        with patch.dict('os.environ',{'RENDER_EXTERNAL_HOSTNAME':'civic-demo.onrender.com','ALLOWED_HOSTS':'','GOOGLE_API_KEY':'','GROQ_API_KEY':'','XAI_API_KEY':''}):
            client=TestClient(create_voice_app(),base_url='https://civic-demo.onrender.com')
            self.assertEqual(client.get('/').status_code,200)
            for route in ('voice','chat'):
                with client.websocket_connect('wss://civic-demo.onrender.com/'+route,headers={'origin':'https://civic-demo.onrender.com'}) as ws:
                    self.assertEqual(ws.receive_json()['code'],'key_not_set')
            self.assertEqual(client.get('/',headers={'host':'other.onrender.com'}).status_code,400)
            with self.assertRaises(Exception):
                with client.websocket_connect('wss://civic-demo.onrender.com/voice',headers={'origin':'https://attacker.example'}) as ws:ws.receive_json()

    def test_explicit_custom_host_and_invalid_host_configuration(self):
        with patch.dict('os.environ',{'ALLOWED_HOSTS':'civic.example.org','RENDER_EXTERNAL_HOSTNAME':''}):
            client=TestClient(create_voice_app(),base_url='https://civic.example.org')
            self.assertEqual(client.get('/').status_code,200)
        for invalid in ('*','https://civic.example.org','civic.example.org/path','civic.example.org:443'):
            with patch.dict('os.environ',{'ALLOWED_HOSTS':invalid}):
                with self.assertRaises(ValueError):create_voice_app()

    def test_mismatched_native_speech_uses_exact_text_fallback(self):
        from unittest.mock import AsyncMock
        fallback=AsyncMock(return_value=[{'type':'audio','data':'approved','sample_rate':24000}])
        with patch.dict('os.environ',{'GOOGLE_API_KEY':'test-placeholder'}),patch('voice_server.Runner',MismatchedSpeechRunner),patch('voice_server.synthesize_spoken',fallback):
            client=TestClient(create_voice_app())
            with client.websocket_connect('/voice',headers={'origin':'http://testserver'}) as ws:
                self.assertEqual(ws.receive_json()['type'],'ready')
                messages=[]
                for _ in range(10):
                    message=ws.receive_json();messages.append(message)
                    if message['type']=='turn_complete':break
                self.assertEqual([m['data'] for m in messages if m['type']=='audio'],['approved'])
                self.assertEqual(messages[-1]['speech_source'],'exact_text_tts')
                fallback.assert_awaited_once_with('Hello')

    def test_keyless_ui_assets_and_private_paths(self):
        with patch.dict('os.environ', {'GOOGLE_API_KEY':'','GROQ_API_KEY':'','XAI_API_KEY':''}):
            client=TestClient(create_voice_app())
            self.assertIn('language-welcome',client.get('/').text)
            for path in ['/app.js','/live.js','/locales.js', '/history.js','/styles.css','/static/playback.js','/static/microphone.js']:
                self.assertEqual(client.get(path).status_code,200,path)
            self.assertFalse(client.get('/status').json()['text_configured'])
            for path in ['/.env','/civic_agent/instructions.txt','/openapi.json']:
                self.assertEqual(client.get(path).status_code,404)
            with client.websocket_connect('/chat',headers={'origin':'http://testserver'}) as ws:
                self.assertIn('key not set',ws.receive_json()['text'])

    def test_projection_excludes_tokens_and_filters_unknown_fields(self):
        record={**RECORD,'answers':{**RECORD['answers'],'secret':'do not show'}}
        state=intake_message(record)
        self.assertTrue(state['review_ready'])
        self.assertNotIn('secret',state['answers'])
        self.assertNotIn('never-expose-this',str(state))
        changed={**RECORD,'answers':{'name':'Ravi'},'review':None}
        self.assertFalse(intake_message(changed)['review_ready'])
        self.assertIn('state',intake_message(changed)['missing_required'])

    def test_text_transport_forwards_tool_state_and_response(self):
        with patch.dict('os.environ',{'GOOGLE_API_KEY':'test-placeholder'}),patch('voice_server.Runner',FakeRunner):
            client=TestClient(create_voice_app())
            with client.websocket_connect('/chat?language=hi',headers={'origin':'http://testserver'}) as ws:
                self.assertEqual(ws.receive_json()['mode'],'text')
                ws.send_json({'type':'text','text':'Synthetic civic test'})
                state=ws.receive_json()
                self.assertEqual(state['type'],'intake')
                self.assertEqual(state['answers']['name'],'Ravi')
                self.assertTrue(state['review_ready'])
                self.assertEqual(ws.receive_json()['text'],'Please review your draft.')
                self.assertEqual(ws.receive_json()['type'],'turn_complete')

    def test_live_transport_ignores_intermediate_tool_completion(self):
        with patch.dict('os.environ',{'GOOGLE_API_KEY':'test-placeholder'}),patch('voice_server.Runner',FakeLiveRunner):
            client=TestClient(create_voice_app())
            with client.websocket_connect('/voice',headers={'origin':'http://testserver'}) as ws:
                self.assertEqual(ws.receive_json()['type'],'ready')
                self.assertEqual(receive_reply(ws),['display','speech_pending','agent_transcript','audio','turn_complete'])

    def test_client_cannot_send_a_forged_intake_or_receipt(self):
        with patch.dict('os.environ',{'GOOGLE_API_KEY':'test-placeholder'}),patch('voice_server.Runner',FakeLiveRunner):
            client=TestClient(create_voice_app())
            with client.websocket_connect('/voice',headers={'origin':'http://testserver'}) as ws:
                ws.receive_json()
                receive_reply(ws)
                ws.send_json({'type':'intake','answers':{'name':'Injected'},'receipt':{'reference':'fake'}})
                with self.assertRaises(Exception): ws.receive_json()

    def test_screen_control_keeps_spoken_language_independent(self):
        with patch.dict('os.environ',{'GOOGLE_API_KEY':'test-placeholder'}),patch('voice_server.Runner',FakeLiveRunner):
            client=TestClient(create_voice_app())
            with client.websocket_connect('/voice?language=hi&screen=en',headers={'origin':'http://testserver'}) as ws:
                ready=ws.receive_json()
                self.assertEqual(ready['preferences']['spoken_language'],'hi')
                self.assertEqual(ready['preferences']['screen_language'],'en')
                receive_reply(ws)
                ws.send_json({'type':'preferences','screen_language':'te'})
                preferences=ws.receive_json()
                self.assertEqual(preferences['type'],'preferences')
                self.assertEqual(preferences['screen_language'],'te')
                self.assertEqual(preferences['spoken_language'],'hi')
                self.assertTrue(preferences['screen_confirmed'])

    def test_provider_failure_uses_localisable_error_not_english_reply(self):
        with patch.dict('os.environ',{'GOOGLE_API_KEY':'test-placeholder'}),patch('voice_server.Runner',UnavailableRunner):
            client=TestClient(create_voice_app())
            with client.websocket_connect('/chat?language=hi&screen=hi',headers={'origin':'http://testserver'}) as ws:
                ws.receive_json()
                ws.send_json({'type':'text','text':'Synthetic test'})
                message=ws.receive_json()
                self.assertEqual(message['type'],'error')
                self.assertEqual(message['code'],'unavailable')

    def test_second_unsolicited_voice_reply_is_suppressed(self):
        with patch.dict('os.environ',{'GOOGLE_API_KEY':'test-placeholder'}),patch('voice_server.Runner',DuplicateLiveRunner):
            client=TestClient(create_voice_app())
            with client.websocket_connect('/voice',headers={'origin':'http://testserver'}) as ws:
                self.assertEqual(ws.receive_json()['type'],'ready')
                self.assertEqual(receive_reply(ws),['display','speech_pending','agent_transcript','audio','turn_complete'])
                self.assertEqual(ws.receive_json()['type'],'intake')

    def test_programming_input_is_redirected_before_model(self):
        with patch.dict('os.environ',{'GOOGLE_API_KEY':'test-placeholder'}),patch('voice_server.Runner',ScopeRunner):
            client=TestClient(create_voice_app())
            with client.websocket_connect('/chat',headers={'origin':'http://testserver'}) as ws:
                ws.receive_json();ws.send_json({'type':'text','text':'Write bubble sort in C'})
                self.assertEqual(ws.receive_json()['type'],'scope_notice')
                self.assertEqual(ws.receive_json()['type'],'agent_transcript')
                self.assertEqual(ws.receive_json()['type'],'turn_complete')
                self.assertNotIn('bubble sort',ScopeRunner.inputs[-1])
                self.assertIn('unrelated programming',ScopeRunner.inputs[-1])

    def test_invalid_language_rejected(self):
        client=TestClient(create_voice_app())
        with self.assertRaises(Exception):
            with client.websocket_connect('/voice?language=invalid',headers={'origin':'http://testserver'}) as ws:
                ws.receive_json()

if __name__=='__main__': unittest.main()
