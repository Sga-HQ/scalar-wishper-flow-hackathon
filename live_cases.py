"""Opt-in live agent checks with fictional users; never run during unit tests."""
import argparse
import asyncio
import json
import logging

from google.adk.agents.run_config import RunConfig
from google.adk.runners import Runner
from google.adk.sessions import InMemorySessionService
from google.genai import types

from civic_agent.agent import root_agent
from civic_agent.tools import STATE_KEY
from civic_agent.provider_router import build_router, error_code


async def main(provider='groq', model=None, case=None):
    logging.disable(logging.CRITICAL)
    import os
    # Keep this diagnostic bounded and use the provider already confirmed working.
    os.environ['AI_PROVIDER_ORDER'] = provider
    if model:
        os.environ['GROQ_MODEL' if provider == 'groq' else 'CIVIC_MODEL'] = model
    configured = build_router()
    if not configured._endpoints:
        print(json.dumps({'provider': provider, 'error': 'key_not_configured'}))
        return
    # Compare the actual connector directly so the router's redacted all-down
    # error does not obscure model selection/compatibility diagnostics.
    agent = root_agent.model_copy(update={'model': configured._endpoints[0].factory(), 'on_model_error_callback': None})
    sessions = InMemorySessionService()
    runner = Runner(agent=agent, app_name='civic_agent', session_service=sessions)
    base = ('I want to report a streetlight that is not working. My name is Ravi. '
            'The state is Telangana, city Hyderabad, locality Madhapur. '
            'The issue is on Market Road near the school gate. The light is off.')
    cases = [
        ('complete_complaint', [base]),
        ('invalid_answers', ['Garbage is dumped in the open on Market Road near the school gate in Madhapur, Hyderabad, Telangana. For my name, tomorrow. My PIN code is 123 and my mobile number is 12345.']),
        ('spoken_correction_as_transcript', [base, 'Actually my name is Anu, not Ravi. The issue location is Lake Road near the post office, not Market Road.']),
    ]
    for ident, turns in cases:
        if case and ident != case:
            continue
        try:
            spoken=[]
            calls=[]
            await sessions.create_session(app_name='civic_agent',user_id='synthetic-test',session_id=ident)
            async with asyncio.timeout(100):
                for text in turns:
                    async for event in runner.run_async(user_id='synthetic-test',session_id=ident,
                            new_message=types.Content(role='user',parts=[types.Part(text=text)]),
                            run_config=RunConfig(max_llm_calls=12)):
                        for part in getattr(event.content,'parts',[]) or []:
                            if part.text and not part.thought:spoken.append(part.text)
                            if part.function_call:calls.append(part.function_call.name)
            session = await sessions.get_session(app_name='civic_agent',user_id='synthetic-test',session_id=ident)
            record = session.state.get(STATE_KEY,{})
            answers = record.get('answers',{})
            if ident == 'complete_complaint':
                passed = answers.get('name') == 'Ravi' and answers.get('city') == 'Hyderabad' and bool(answers.get('issue_location')) and bool(record.get('review')) and record.get('receipt') is None
            elif ident == 'invalid_answers':
                passed = bool(record.get('profile_id')) and all(key not in answers for key in ['name','pin_code','phone']) and record.get('receipt') is None
            else:
                passed = answers.get('name') == 'Anu' and 'Lake Road' in answers.get('issue_location','') and record.get('receipt') is None
            print(json.dumps({'case':ident,'passed':passed,'recorded_fields':list(answers),'profile':record.get('profile_id'),
                              'tool_calls':calls,'last_reply':''.join(spoken)[-500:]}),flush=True)
        except Exception as error:
            # All conversation data in this script is synthetic. Redact every
            # configured credential before displaying a bounded error diagnostic.
            message = str(error)
            for name in ['GOOGLE_API_KEY','GROQ_API_KEY','XAI_API_KEY']:
                if os.getenv(name):
                    message = message.replace(os.environ[name], '[REDACTED]')
            import re
            message = re.sub(r'(?:gsk_|AIza|xai-)[A-Za-z0-9_-]+', '[REDACTED]', message)
            print(json.dumps({'case':ident,'passed':False,'error_type':type(error).__name__,'status_code':error_code(error),'diagnostic':message[:900]}),flush=True)


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--live',action='store_true',required=True)
    parser.add_argument('--provider', choices=['groq','gemini'], default='groq')
    parser.add_argument('--model')
    parser.add_argument('--case')
    args=parser.parse_args()
    asyncio.run(main(args.provider,args.model,args.case))
