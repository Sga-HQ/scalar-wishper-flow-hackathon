import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import vm from 'node:vm';

const live=readFileSync(new URL('../ui_preview/dist/live.js',import.meta.url),'utf8');
const app=readFileSync(new URL('../ui_preview/dist/app.js',import.meta.url),'utf8');
const bootstrap=live.split(/\r?\n/).find(line=>line.startsWith("fetch('/status')"));

for(const failure of ['network','http']){
 test(`status ${failure} failure never selects scripted playback`,async()=>{
  let enabled=false,modeChanged=false;
  const nodes=new Map();
  const ctx={sample:false,config:{},mode:'voice',fetch:async()=>{
   if(failure==='network')throw Error('offline');
   return {ok:false,json:async()=>({})};
  },setPreviewEnabled:value=>{enabled=value;},chooseMode:()=>{modeChanged=true;},
  u:()=>({offline:'server unavailable'}),$:selector=>{
   if(!nodes.has(selector))nodes.set(selector,{setAttribute(key,value){this[key]=value;}});
   return nodes.get(selector);
  }};
  await vm.runInNewContext(bootstrap,ctx);
  assert.equal(ctx.sample,false);
  assert.equal(enabled,false);
  assert.equal(modeChanged,false);
  assert.equal(nodes.get('#sample-mode')['aria-pressed'],'false');
  assert.equal(nodes.get('#connection-status').textContent,'server unavailable');
 });
}

test('scripted playback cannot start without explicit sample opt-in',async()=>{
 const playback=app.split(/\r?\n/).find(line=>line.startsWith('async function playFrom('));
 await vm.runInNewContext(playback+';playFrom(0)',{previewEnabled:false});
 // No demo state or DOM is available: accessing either would fail this test.
});
