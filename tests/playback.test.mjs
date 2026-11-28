import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import vm from 'node:vm';
import {Playback} from '../voice_client/playback.js';

function context() {
  const sources=[];
  return {currentTime:1,destination:{},sources,
    createBuffer(channels,length,rate){return {duration:length/rate,getChannelData(){return new Float32Array(length);}};},
    createBufferSource(){const s={connect(){},disconnect(){},start(t){this.started=t;},stop(){this.stopped=true;}};sources.push(s);return s;}
  };
}
test('interruption stops playing AND queued audio; the next response starts fresh',()=>{
  const ctx=context(), player=new Playback(ctx);
  player.play(new Int16Array(24000),24000);player.play(new Int16Array(24000),24000);
  assert.equal(player.sources.size,2);
  assert.ok(ctx.sources[1].started>ctx.sources[0].started);
  player.interrupt();
  assert.ok(ctx.sources.every(s=>s.stopped));assert.equal(player.sources.size,0);
  assert.equal(player.next,ctx.currentTime);
  player.play(new Int16Array(240),24000);
  assert.ok(ctx.sources[2].started<1.1);
});
test('microphone outputs bounded 16kHz chunks without a speaking-state gate',()=>{
  for(const rate of [16000,48000]) {
    let Processor;const packets=[];
    const sandbox={sampleRate:rate,AudioWorkletProcessor:class{constructor(){this.port={postMessage:b=>packets.push(new Int16Array(b))};}},registerProcessor:(name,klass)=>{Processor=klass;},Int16Array};
    vm.runInNewContext(fs.readFileSync(new URL('../voice_client/microphone.js',import.meta.url),'utf8'),sandbox);
    const mic=new Processor();
    for(let i=0;i<rate/100;i++) mic.process([[new Float32Array(128).fill(0.5)]]);
    assert.ok(packets.length>0);
    assert.ok(packets.every(p=>p.length===320&&p.every(v=>v>16000&&v<17000)));
  }
});
