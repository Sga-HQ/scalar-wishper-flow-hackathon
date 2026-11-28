"""Opt-in bilingual presentation smoke test; fictional fixture only."""
import asyncio,json,sys
from pathlib import Path
import websockets

async def main():
    async with websockets.connect('ws://127.0.0.1:4180/voice?language=hi&screen=en',origin='http://127.0.0.1:4180',max_size=2000000) as ws:
        first=json.loads(await ws.recv())
        assert first['type']=='ready',first.get('text','not ready')
        prefs=first['preferences'];display=None;state=None;spoken=[];audio=0;checks=[]
        for index,text in enumerate(['मुझे हिंदी में बात करनी है, स्क्रीन अंग्रेज़ी में रखें। मेरा नाम रवि है। स्ट्रीट लाइट बंद है।','अब स्क्रीन भी हिंदी में कर दीजिए। बाकी जानकारी न बदलें।']):
            await ws.send(json.dumps({'type':'text','text':text}))
            heard=False
            async with asyncio.timeout(150):
                async for raw in ws:
                    msg=json.loads(raw)
                    if msg['type']=='preferences':prefs=msg
                    elif msg['type']=='display':display=msg
                    elif msg['type']=='intake':state=msg
                    elif msg['type']=='audio':audio+=1;heard=True
                    elif msg['type']=='agent_transcript':spoken.append(msg['text'])
                    elif msg['type']=='error':raise RuntimeError(msg['text'])
                    elif msg['type']=='turn_complete' and heard:break
            checks.append({'screen':prefs['screen_language'],'spoken':prefs['spoken_language'],'display_language':display['language'] if display else None,'display_text':display['assistant_text'] if display else '', 'translated_fields':len(display.get('values',{})) if display else 0,'fields':len(state['answers']) if state else 0})
            print(json.dumps({k:v for k,v in checks[-1].items() if k!='display_text'}),flush=True)
        assert checks[0]['screen']=='en' and checks[0]['spoken']=='hi' and checks[0]['display_language']=='en'
        assert any(word in checks[0]['display_text'].lower() for word in ['correct','right','understand','accurate']), 'Expected a read-back confirmation question'
        assert checks[0]['translated_fields']==checks[0]['fields']
        assert checks[1]['screen']=='hi' and checks[1]['display_language']=='hi'
        assert any('\u0900'<=c<='\u097f' for c in checks[1]['display_text'])
        result={'passed':True,'checks':checks,'audio_chunks':audio,'spoken_excerpt':''.join(spoken)[-1200:],'note':'Synthetic typed Hindi input into native voice; physical microphone untested.'}
        Path('verification/language-preferences.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
        print('PASS: Hindi speech / English screen, then explicit Hindi screen switch.',flush=True)
if __name__=='__main__':
    if '--live' not in sys.argv:raise SystemExit('Use --live to consume API quota.')
    asyncio.run(main())
