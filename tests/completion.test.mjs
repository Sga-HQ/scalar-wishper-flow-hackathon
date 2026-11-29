import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import vm from 'node:vm';
import {receiptHistory,addReceipt} from '../ui_preview/dist/history.js';

test('history contains only confirmed demo receipts and no personal answers',()=>{
 const intake={answers:{name:'Private name',issue_location:'Private address'},receipt:{reference:'DEMO-0123456789',mock_sent:true,official_submission:false,suggested_department:{labels:{en:'Water Supply'}}}};
 const rows=addReceipt([],intake,'2026-11-29T00:00:00Z');
 assert.equal(rows[0].reference,intake.receipt.reference);
 assert.equal(rows[0].department.en,'Water Supply');
 assert.equal(JSON.stringify(rows).includes('Private'),false);
 assert.equal(addReceipt(rows,intake).length,1);
 assert.equal(addReceipt([],{receipt:{...intake.receipt,official_submission:true}}).length,0);
 assert.equal(receiptHistory([{reference:'fake'}]).length,0);
});

test('voice reply text waits for approved speech rather than showing early',()=>{
 const source=readFileSync(new URL('../ui_preview/dist/live.js',import.meta.url),'utf8');
 const handler=source.split(/\r?\n/).find(line=>line.trim().startsWith("else if(m.type==='display')"));
 const view={type:'display',language:'en',assistant_text:'I heard the corrected name. Is that correct?'};
 const ctx={m:view,mode:'voice',preferences:{screen_language:'en'},pendingDisplay:null,display:null,
  localize:()=>{throw Error('shown before audio');},paint:()=>{throw Error('shown before audio');}};
 vm.runInNewContext('(()=>{if(false){}'+handler+'})()',ctx);
 assert.equal(ctx.pendingDisplay,view);
 assert.equal(ctx.display,null);
});

test('receipt returns home only after queued speech finishes and clears the draft',async()=>{
 const source=readFileSync(new URL('../ui_preview/dist/live.js',import.meta.url),'utf8');
 const handler=source.split(/\r?\n/).find(line=>line.trim().startsWith("else if(m.type==='turn_complete')"));
 let callback,delay,ended=false,selected;
 const ctx={m:{type:'turn_complete'},intake:{receipt:{reference:'DEMO-0123456789'}},display:{assistant_text:'Closing'},busy:true,slowTimer:null,mode:'voice',playback:{next:10},context:{currentTime:3},
  clearTimeout(){},setTimeout(fn,ms){callback=fn;delay=ms;return 1;},
  $:selector=>selector==='#end'?{onclick:async()=>{ended=true;}}:{value:'en'},
  setInterfaceLanguage(){},chooseMode:value=>{selected=value;},localize(){}};
 vm.runInNewContext('(()=>{if(false){}'+handler+'})()',ctx);
 assert.equal(delay,9000);assert.equal(ended,false);
 await callback();assert.equal(ended,true);assert.equal(ctx.intake,null);assert.equal(ctx.display,null);assert.equal(selected,'voice');
});
