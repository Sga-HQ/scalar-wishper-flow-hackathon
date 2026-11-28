"""Opt-in synthesized-speech input + mid-response interruption integration test.

No microphone or real citizen is recorded. PCM stays in memory and is discarded.
Checks actual provider VAD, transcription, ADK tools and interruption events.
"""
import argparse
from array import array
import asyncio
import json
import logging
import os
from pathlib import Path

from google import genai
from google.genai import types
from google.adk.runners import Runner
from google.adk.sessions import InMemorySessionService
from google.adk.agents.live_request_queue import LiveRequestQueue
from civic_agent.voice import build_voice_agent, voice_run_config
from civic_agent.tools import STATE_KEY

COMPLAINT = ('My name is Ravi. I want to report a streetlight that is not working. '
             'The state is Telangana, the city is Hyderabad, the locality is Madhapur. '
             'The issue is on Market Road near the school gate. The light is off.')
CORRECTION = 'Wait. My name is Anu, not Ravi. Please correct my name.'


async def synthesize(text):
    client=genai.Client(api_key=os.environ['GOOGLE_API_KEY'],vertexai=False)
    pcm=bytearray()
    async with asyncio.timeout(45):
        async with client.aio.live.connect(model=os.getenv('CIVIC_LIVE_MODEL','gemini-3.8-live'),
                config=types.LiveConnectConfig(response_modalities=['AUDIO'])) as session:
            await session.send_client_content(turns=types.Content(role='user',parts=[types.Part(
                text='Read exactly the following English text aloud once, with no introduction or extra words: '+text)]),turn_complete=True)
            async for message in session.receive():
                turn=getattr(getattr(message,'server_content',None),'model_turn',None)
                for part in getattr(turn,'parts',[]) or []:
                    if part.inline_data and part.inline_data.data:
                        pcm.extend(part.inline_data.data)
    if not pcm:raise RuntimeError('Synthetic input audio was not generated')
    # Live output is signed 16-bit mono 24kHz. Resample to 16kHz input.
    source=array('h');source.frombytes(bytes(pcm))
    output=array('h')
    for i in range(int(len(source)*2/3)):
        position=i*1.5;left=int(position);fraction=position-left
        right=min(left+1,len(source)-1)
        output.append(round(source[left]*(1-fraction)+source[right]*fraction))
    return output.tobytes()


async def main():
    logging.disable(logging.CRITICAL)
    complaint=await synthesize(COMPLAINT)
    correction=await synthesize(CORRECTION)
    sessions=InMemorySessionService()
    agent=build_voice_agent().model_copy(update={'on_model_error_callback':None})
    runner=Runner(agent=agent,app_name='civic_agent',session_service=sessions)
    await sessions.create_session(app_name='civic_agent',user_id='synthetic-audio',session_id='audio')
    queue=LiveRequestQueue()
    first_response=asyncio.Event()
    correction_finished=asyncio.Event()
    interruptions=0; input_turns=0; output_bytes=0; completed=False; calls=[]

    async def feed(pcm):
        for start in range(0,len(pcm),3200):
            queue.send_realtime(types.Blob(data=pcm[start:start+3200],mime_type='audio/pcm;rate=16000'))
            await asyncio.sleep(.1)

    async def sender():
        await feed(complaint)
        await feed(bytes(32000))
        # Keep the connection open while the assistant starts responding.
        await first_response.wait()
        await asyncio.sleep(.2)
        await feed(correction)
        await feed(bytes(32000))
        correction_finished.set()

    sending=asyncio.create_task(sender())
    try:
        async with asyncio.timeout(130):
            async for event in runner.run_live(user_id='synthetic-audio',session_id='audio',
                    live_request_queue=queue,run_config=voice_run_config()):
                if event.interrupted:interruptions+=1
                if event.input_transcription and event.input_transcription.finished:input_turns+=1
                for part in getattr(event.content,'parts',[]) or []:
                    if part.inline_data and part.inline_data.data:
                        output_bytes+=len(part.inline_data.data)
                        first_response.set()
                    if part.function_call:calls.append(part.function_call.name)
                if event.turn_complete and correction_finished.is_set() and output_bytes:
                    snapshot=await sessions.get_session(app_name='civic_agent',user_id='synthetic-audio',session_id='audio')
                    if snapshot.state.get(STATE_KEY,{}).get('answers',{}).get('name')=='Anu':
                        completed=True
                        break
    finally:
        queue.close();sending.cancel()
        await asyncio.gather(sending,return_exceptions=True)
    session=await sessions.get_session(app_name='civic_agent',user_id='synthetic-audio',session_id='audio')
    record=session.state.get(STATE_KEY,{})
    result={'case':'audio_input_and_interruption','passed':bool(completed and interruptions and input_turns>=2 and not record.get('receipt')),
            'input_transcribed_turns':input_turns,'interruption_events':interruptions,'output_audio_bytes':output_bytes,
            'corrected_name':record.get('answers',{}).get('name'),'tool_calls':calls,
            'scope':'synthesized audio; not a human microphone/acoustic-quality test'}
    path=Path('verification/voice/audio_input_and_interruption.json');path.parent.mkdir(parents=True,exist_ok=True)
    path.write_text(json.dumps(result,indent=2),encoding='utf-8')
    print(json.dumps(result),flush=True)


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--live',action='store_true',required=True);parser.parse_args()
    try:
        asyncio.run(main())
    except Exception as error:
        # No raw provider exception strings: they can contain credential material.
        from civic_agent.provider_router import error_code
        print(json.dumps({'case':'audio_input_and_interruption','passed':False,'error_type':type(error).__name__,'status_code':error_code(error)}),flush=True)
