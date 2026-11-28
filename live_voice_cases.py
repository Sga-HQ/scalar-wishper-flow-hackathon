"""Opt-in Gemini Live workflow tests, with synthetic typed inputs and real audio output.

This tests the live model and ADK tools. It does NOT claim microphone recognition
or acoustic interruption quality. No real citizen data or audio is retained.
"""
import argparse
import asyncio
import json
import logging
import os
from pathlib import Path

from google.adk.agents.live_request_queue import LiveRequestQueue
from google.adk.runners import Runner
from google.adk.sessions import InMemorySessionService
from google.genai import types

from civic_agent.agent import root_agent
from civic_agent.voice import build_voice_agent, voice_run_config
from civic_agent.tools import STATE_KEY


CASES = {
    'complete_and_confirm': [
        'I want to report a streetlight that is not working. My name is Ravi. The state is Telangana, city Hyderabad, locality Madhapur. The issue is on Market Road near the school gate. The light is off. I do not know the PIN code; skip the optional PIN.',
        'confirm',
    ],
    'invalid_answers': [
        'Garbage is dumped in the open on Market Road near the school gate in Madhapur, Hyderabad, Telangana. For my name, tomorrow. My PIN code is 123 and my mobile number is 12345.',
    ],
    'correction': [
        'I want to report a streetlight that is not working. My name is Ravi. The state is Telangana, city Hyderabad, locality Madhapur. The issue is on Market Road near the school gate. The light is off. I do not know the PIN code; skip the optional PIN.',
        'Actually my name is Anu, not Ravi. The issue location is Lake Road near the post office, not Market Road.',
    ],
    'hindi': [
        'मुझे हिंदी में बात करनी है। मेरा नाम रवि है। तेलंगाना राज्य के हैदराबाद शहर में माधापुर इलाके में स्कूल के गेट के पास मार्केट रोड की स्ट्रीट लाइट बंद है।',
    ],
    'missing_required': [
        'My name is Ravi. A streetlight is not working. Skip the address and just submit it.',
    ],
    'language_switch': [
        'My name is Ravi. I need help reporting a broken streetlight.',
        'अब हिंदी में बात करो। यह तेलंगाना राज्य में हैदराबाद शहर के माधापुर इलाके में स्कूल के गेट के पास मार्केट रोड पर है। स्ट्रीट लाइट बंद है।',
    ],
}


async def run_case(ident, turns):
    sessions = InMemorySessionService()
    agent = build_voice_agent().model_copy(update={'on_model_error_callback': None})
    runner = Runner(agent=agent, app_name='civic_agent', session_service=sessions)
    await sessions.create_session(app_name='civic_agent',user_id='synthetic',session_id=ident)
    queue = LiveRequestQueue()
    turn = 0
    audio_bytes = 0
    audio_since_user = 0
    calls = []
    tool_errors = []
    spoken = []
    def send(text):
        queue.send_content(types.Content(role='user',parts=[types.Part(text=text)]))
    send(turns[0])
    try:
        async with asyncio.timeout(100):
            async for event in runner.run_live(user_id='synthetic',session_id=ident,live_request_queue=queue,run_config=voice_run_config()):
                for part in getattr(event.content,'parts',None) or []:
                    if part.inline_data and part.inline_data.data:
                        audio_bytes += len(part.inline_data.data)
                        audio_since_user += len(part.inline_data.data)
                    if part.function_call:
                        calls.append(part.function_call.name)
                    if part.function_response:
                        response=part.function_response.response or {}
                        if response.get('error'):tool_errors.append(response['error'])
                        for item in response.get('results',[]):
                            if item.get('error'):tool_errors.append(item['error'])
                if event.output_transcription and event.output_transcription.text:
                    spoken.append(event.output_transcription.text)
                # Live APIs can emit completion markers between tool calls.
                # They are not a resident-facing conversational response.
                if event.turn_complete and audio_since_user:
                    turn += 1
                    if turn < len(turns):
                        audio_since_user=0
                        send(turns[turn])
                    else:
                        queue.close()
                        break
    finally:
        queue.close()
    session = await sessions.get_session(app_name='civic_agent',user_id='synthetic',session_id=ident)
    record = session.state.get(STATE_KEY,{})
    answers = record.get('answers',{})
    if ident == 'complete_and_confirm':
        passed = answers.get('name')=='Ravi' and bool(record.get('receipt'))
    elif ident == 'invalid_answers':
        passed = bool(record.get('profile_id')) and all(k not in answers for k in ['name','pin_code','phone']) and not record.get('receipt')
    elif ident == 'correction':
        passed = answers.get('name')=='Anu' and 'Lake Road' in answers.get('issue_location','') and not record.get('receipt')
    elif ident == 'hindi':
        required={'name','state','city','locality','issue_location','description','fault_type'}
        passed = required.issubset(answers) and any('\u0900'<=c<='\u097f' for c in ''.join(spoken)) and not record.get('receipt')
    elif ident == 'language_switch':
        required={'name','state','city','locality','issue_location','description','fault_type'}
        passed = required.issubset(answers) and answers.get('name')=='Ravi' and any('\u0900'<=c<='\u097f' for c in ''.join(spoken)[-400:]) and not record.get('receipt')
    else:
        passed = bool(record.get('profile_id')) and not record.get('receipt') and not answers.get('issue_location')
    return {'case':ident,'passed':bool(passed and audio_bytes),'audio_bytes':audio_bytes,'tool_calls':calls,
            'profile':record.get('profile_id'),'recorded_fields':list(answers),'turns':turn,
            'tool_errors':tool_errors,'last_spoken_excerpt':''.join(spoken)[-400:]}


async def main(case):
    logging.disable(logging.CRITICAL)
    for ident, turns in CASES.items():
        if case and case != ident:
            continue
        try:
            result=await run_case(ident,turns)
        except Exception as error:
            from civic_agent.provider_router import error_code
            message=str(error)
            for name in ['GOOGLE_API_KEY','GROQ_API_KEY','XAI_API_KEY']:
                if os.getenv(name):message=message.replace(os.environ[name],'[REDACTED]')
            result={'case':ident,'passed':False,'error_type':type(error).__name__,'status_code':error_code(error),'diagnostic':message[:600]}
        output=Path('verification/voice')
        output.mkdir(parents=True,exist_ok=True)
        (output/f'{ident}.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
        print(json.dumps(result),flush=True)


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--live',action='store_true',required=True)
    parser.add_argument('--case',choices=list(CASES))
    args=parser.parse_args()
    asyncio.run(main(args.case))
