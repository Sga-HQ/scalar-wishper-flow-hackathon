"""Exact-text speech fallback, using the same configured Google project."""
import asyncio
import base64
from io import BytesIO
import os
import wave
from google import genai
from google.genai import types
from .scope import programming_request

async def synthesize_spoken(text: str) -> list[dict]:
    if not text.strip() or len(text)>5000 or programming_request(text):
        raise ValueError('invalid_spoken_plan')
    client=genai.Client(api_key=os.environ.get('GOOGLE_API_KEY',''),vertexai=False,
        http_options=types.HttpOptions(api_version='v1beta',timeout=30000,retry_options=types.HttpRetryOptions(attempts=1)))
    try:
        async with asyncio.timeout(35):
            response=await client.aio.interactions.create(
                model=os.getenv('CIVIC_TTS_MODEL','gemini-3.8-flash-tts'),
                input=[{'type':'user_input','content':[{'type':'text','text':text,
                    'annotations':[{'type':'speech_metadata','style':'calm, clear, conversational; read each word once'}]}]}],
                response_format={'type':'audio'},generation_config={'speech_config':[{'voice':'Kore'}]},store=False)
        audio=response.output_audio
        if not audio or not audio.data:raise ValueError('empty_tts_audio')
        data=base64.b64decode(audio.data) if isinstance(audio.data,str) else bytes(audio.data)
        if len(data)>8_000_000:raise ValueError('tts_audio_too_large')
        with wave.open(BytesIO(data),'rb') as wav:
            if wav.getnchannels()!=1 or wav.getsampwidth()!=2:raise ValueError('unexpected_tts_format')
            rate=wav.getframerate();pcm=wav.readframes(wav.getnframes())
        return [{'type':'audio','sample_rate':rate,'data':base64.b64encode(pcm[i:i+24000]).decode()} for i in range(0,len(pcm),24000)]
    finally:
        await client.aio.aclose()
