"""Opt-in REAL API correction/latency checks. No sample UI or fake responses."""
import argparse
import asyncio
import json
from pathlib import Path
import time
import websockets


async def main(args):
    origin=args.base.rstrip('/')
    url=origin.replace('https://','wss://').replace('http://','ws://')+'/voice?language=en&screen=en'
    report={'mode':'real API native voice transport, fictional typed inputs',
            'base':origin,'target_first_audio_seconds':8,'turns':[]}
    def save():
        Path(args.output).parent.mkdir(parents=True,exist_ok=True)
        Path(args.output).write_text(json.dumps(report,indent=2),encoding='utf-8')
    async with websockets.connect(url,origin=origin,max_size=2000000) as ws:
        ready=json.loads(await asyncio.wait_for(ws.recv(),30))
        if ready.get('type')!='ready':
            report['blocked']=ready.get('code','not_ready');save();print(report,flush=True);return
        async def contender():
            try:
                async with websockets.connect(url,origin=origin,open_timeout=30) as other:
                    return json.loads(await asyncio.wait_for(other.recv(),15)).get('code')=='busy'
            except Exception as error:
                report.setdefault('contention_errors',[]).append(type(error).__name__)
                return False
        report['two_concurrent_sessions_rejected']=all(await asyncio.gather(contender(),contender()))
        state=None
        turns=[('initial','My name is Kavya Rao. A streetlight is not working.','Kavya Rao'),
               ('confirm','yes','Kavya Rao'),
               ('correction_one','Wait, my name is Aisha Khan, not Kavya Rao.','Aisha Khan'),
               ('correction_two','Please correct my name to Zoya Qureshi.','Zoya Qureshi')]
        for i in range(args.extra_corrections):
            name=['Nila Shah','Kavya Rao','Aisha Khan'][i%3]
            turns.append((f'additional_correction_{i+1}',f'Please correct my name to {name}.',name))
        for label,text,expected in turns:
            row={'case':label};report['turns'].append(row);started=time.monotonic()
            await ws.send(json.dumps({'type':'text','text':text}));audio=0;spoken=[]
            try:
                async with asyncio.timeout(120):
                    async for raw in ws:
                        m=json.loads(raw);kind=m['type']
                        row.setdefault('first_'+kind+'_seconds',round(time.monotonic()-started,2))
                        if kind=='intake':state=m
                        if kind=='audio':audio+=1
                        if kind=='agent_transcript' and m.get('finished'):spoken.append(m.get('text',''))
                        if kind=='error':row['error']=m.get('code');break
                        if kind=='turn_complete':row['speech_source']=m.get('speech_source','verified_native');break
            except TimeoutError:row['error']='120_second_timeout'
            row.update(total_seconds=round(time.monotonic()-started,2),audio_chunks=audio,
                       name_correct=bool(state and state.get('answers',{}).get('name')==expected),
                       spoken_reply=' '.join(spoken))
            if label!='confirm':row['name_read_back']=expected.casefold() in row['spoken_reply'].casefold()
            row['within_target']=bool(row.get('first_audio_seconds',999)<=8)
            save();print(json.dumps(row),flush=True)
            if row.get('error'):break
    report['functional_pass']=len(report['turns'])==len(turns) and all(r['name_correct'] and r['audio_chunks'] and not r.get('error') and r.get('name_read_back',True) for r in report['turns'])
    report['latency_pass']=report['functional_pass'] and all(r['within_target'] for r in report['turns'])
    report['contention_pass']=report['two_concurrent_sessions_rejected']
    save();print(json.dumps({'functional_pass':report['functional_pass'],'latency_pass':report['latency_pass']}),flush=True)


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--live',action='store_true',required=True)
    parser.add_argument('--base',default='http://127.0.0.1:4181')
    parser.add_argument('--output',default='verification/latency-real-api.json')
    parser.add_argument('--extra-corrections',type=int,default=0)
    asyncio.run(main(parser.parse_args()))
