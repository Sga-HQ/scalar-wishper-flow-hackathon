"""Opt-in integrated voice WebSocket smoke; only fictional fixture data."""
import asyncio, json, sys
from pathlib import Path
import websockets

async def main():
    async with websockets.connect('ws://127.0.0.1:4180/voice?language=en',origin='http://127.0.0.1:4180',max_size=2000000) as ws:
        ready=json.loads(await ws.recv())
        if ready['type']!='ready':
            print(json.dumps({'ready':False,'error':ready.get('text')})); return
        state=None
        audio=0
        total_audio=0
        for text in [
          'I want to report a streetlight that is not working. My name is Ravi. The state is Telangana, city Hyderabad, locality Madhapur. The issue is on Market Road near the school gate. The light is off. I do not know the PIN code; skip the optional PIN.',
          'Actually my name is Anu, not Ravi. Keep the other details unchanged.',
          'The streetlight fault is: off. My state is Telangana, city Hyderabad, locality Madhapur. The exact issue location is Market Road near the school gate. Skip the optional PIN because I do not know it.',
          'confirm']:
            audio=0
            await ws.send(json.dumps({'type':'text','text':text}))
            async with asyncio.timeout(100):
                async for raw in ws:
                    msg=json.loads(raw)
                    if msg['type']=='audio':
                        audio+=1;total_audio+=1
                    if msg['type']=='intake': state=msg
                    if msg['type']=='error': raise RuntimeError(msg['text'])
                    if msg['type']=='turn_complete' and audio: break
            print(json.dumps({'missing_required':state.get('missing_required') if state else None,'fields':len(state['answers']) if state else 0,'review_ready':state['review_ready'] if state else False,'corrected':state.get('answers',{}).get('name')=='Anu' if state else False,'confirmed':bool(state and state['receipt']),'audio_chunks':audio}),flush=True)
        assert state and state['answers']['name']=='Anu' and state['receipt']
        assert not state['receipt']['official_submission']
        result={'passed':True,'transport':'same-origin native voice WebSocket','validated_fields':len(state['answers']),'correction_applied':True,'confirmed':True,'official_submission':False,'audio_chunks':total_audio,'input':'fictional typed fixtures; not a physical microphone test'}
        Path('verification/integration.json').write_text(json.dumps(result,indent=2),encoding='utf-8')
        print('PASS: real native model -> tools -> validated UI state -> correction -> confirmation',flush=True)

if __name__=='__main__':
    if '--live' not in sys.argv: raise SystemExit('Pass --live to consume API quota.')
    asyncio.run(main())
