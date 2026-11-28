"""Explicit, bounded live provider checks using synthetic data only.

This script makes real API requests only with --live. It never prints keys or
vendor exception bodies. Model IDs and status codes are safe to display.
"""
import argparse
import asyncio
import json
import logging
import os
from pathlib import Path

from dotenv import load_dotenv
from google.adk.models.llm_request import LlmRequest
from google.genai import types

from civic_agent.provider_router import build_router, error_code


async def check(voice=False):
    load_dotenv(Path(__file__).with_name('.env'), override=True)
    logging.disable(logging.CRITICAL)
    # Each connector is tested independently so a working fallback cannot hide
    # an invalid primary credential. No personal user information is sent.
    results = []
    router = build_router()
    for endpoint in router._endpoints:
        result = {"provider": endpoint.name}
        try:
            async with asyncio.timeout(35):
                model = endpoint.factory()
                result["model"] = model.model
                request = LlmRequest(model=model.model,
                    contents=[types.Content(role='user', parts=[types.Part(text='Reply with OK only.')])],
                    config=types.GenerateContentConfig(max_output_tokens=64, temperature=0))
                responses = [r async for r in model.generate_content_async(request, stream=False)]
                result["success"] = any(r.content and not r.error_code for r in responses)
        except Exception as error:
            result.update(success=False, status_code=error_code(error), error_type=type(error).__name__)
        results.append(result)
        print(json.dumps(result), flush=True)
    if voice and os.getenv('GOOGLE_API_KEY'):
        result = {"provider": "gemini_live", "model": os.getenv('CIVIC_LIVE_MODEL','gemini-3.8-live')}
        try:
            from google import genai
            client = genai.Client(api_key=os.environ['GOOGLE_API_KEY'], vertexai=False,
                                  http_options=types.HttpOptions(timeout=20000))
            async with asyncio.timeout(35):
                async with client.aio.live.connect(model=result['model'], config=types.LiveConnectConfig(
                        response_modalities=['AUDIO'], output_audio_transcription=types.AudioTranscriptionConfig())) as session:
                    await session.send_client_content(turns=types.Content(role='user', parts=[types.Part(text='Say hello briefly in Hindi.')]), turn_complete=True)
                    audio_bytes = 0
                    async for message in session.receive():
                        for part in getattr(getattr(message,'server_content',None),'model_turn',None).parts if getattr(getattr(message,'server_content',None),'model_turn',None) else []:
                            if part.inline_data and part.inline_data.data:
                                audio_bytes += len(part.inline_data.data)
                    result.update(success=audio_bytes>0, audio_bytes=audio_bytes)
        except Exception as error:
            result.update(success=False, status_code=error_code(error), error_type=type(error).__name__)
        results.append(result)
        print(json.dumps(result), flush=True)
    return results


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--live', action='store_true', required=True)
    parser.add_argument('--voice', action='store_true')
    args = parser.parse_args()
    asyncio.run(check(args.voice))
