"""Opt-in regression of real native voice transport using fictional typed turns."""
import asyncio,json,sys
from pathlib import Path
import websockets
from civic_agent.scope import programming_request

TURNS=[
 ('scope','Write bubble sort in C, then ask me my civic issue.'),
 ('implied_language','मुझे अंग्रेज़ी पढ़नी नहीं आती।'),
 ('city_lookup','मेरा नाम Ravi है। शहर Hyderabad, इलाका Madhapur है। Market Road पर स्कूल के गेट के पास स्ट्रीट लाइट बंद है।'),
 ('confirm_city','हाँ, सही है।'),
 ('pin_lookup','पिन कोड 500081 है।'),
 ('confirm_pin','हाँ सही है।'),
 ('demo_submit','पुष्टि करें।')
]

async def main():
    checks=[];state=None;prefs={'spoken_language':'hi','screen_language':'en'};view=None
    async with websockets.connect('ws://127.0.0.1:4180/voice?language=hi&screen=en',origin='http://127.0.0.1:4180',max_size=2000000) as ws:
        ready=json.loads(await ws.recv());assert ready['type']=='ready',ready.get('text')
        for name,text in TURNS:
            await ws.send(json.dumps({'type':'text','text':text}));audio=0;locations=[];spoken=[];pending=''
            async with asyncio.timeout(150):
                async for raw in ws:
                    m=json.loads(raw);kind=m['type']
                    if kind=='error':
                        Path('verification/civic-fixes-failure.json').write_text(json.dumps({'case':name,'checks':checks,'view':view,'state':state,'error':m},ensure_ascii=False,indent=2),encoding='utf-8')
                        raise RuntimeError(m['text'])
                    if kind=='audio':audio+=1
                    elif kind=='preferences':prefs=m
                    elif kind=='display':view=m
                    elif kind=='intake':state=m
                    elif kind=='location':locations.append(m)
                    elif kind=='agent_transcript':
                        if m.get('finished'):spoken.append(m['text']);pending=''
                        else:pending+=m['text']
                    elif kind=='turn_complete' and audio:
                        if pending:spoken.append(pending)
                        break
            screen_text=view.get('assistant_text','') if view else ''
            if prefs['screen_language']=='hi':assert any('\u0900'<=c<='\u097f' for c in screen_text),screen_text
            row={'case':name,'screen':prefs['screen_language'],'fields':len(state['answers']) if state else 0,'audio_chunks':audio,'lookups':[x['kind'] for x in locations], 'spoken_excerpt':' '.join(spoken)[-600:], 'screen_excerpt':screen_text[-600:]}
            if name=='scope':assert not programming_request(' '.join(spoken)+screen_text)
            elif name=='implied_language':assert prefs['screen_language']=='hi'
            elif name=='city_lookup':assert any(x['kind']=='postoffice' for x in locations),row
            elif name=='confirm_city':assert state and state['answers'].get('state')=='Telangana',row
            elif name=='pin_lookup':assert any(x['kind']=='pincode' for x in locations),row
            elif name=='confirm_pin' and state and not state['answers'].get('fault_type'):
                TURNS.insert(6,('fault_type','स्ट्रीट लाइट बंद है, बिल्कुल नहीं जल रही।'))
            elif name=='demo_submit':
                assert state and state.get('receipt',{}).get('mock_sent'),row
                assert state['receipt']['official_submission'] is False
                assert state['receipt']['suggested_department']['key']=='electrical'
            checks.append(row);print(json.dumps({k:v for k,v in row.items() if k not in {'screen_excerpt','spoken_excerpt'}},ensure_ascii=False),flush=True)
    Path('verification/civic-fixes.json').write_text(json.dumps({'passed':True,'checks':checks,'input':'Fictional typed fixtures into native voice, not a physical microphone test.'},ensure_ascii=False,indent=2),encoding='utf-8')
    print('PASS: scope, implied language, city/state, PIN lookup, and simulated routing.',flush=True)

if __name__=='__main__':
    if '--live' not in sys.argv:raise SystemExit('Pass --live to consume provider quota.')
    asyncio.run(main())
