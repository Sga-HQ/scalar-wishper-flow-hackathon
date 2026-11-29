import {copy, setInterfaceLanguage, icon, setPreviewEnabled} from './app.js';
import {ui, fieldLabels, languageNames} from './locales.js';
import {Playback} from '/static/playback.js';
import {HISTORY_KEY, receiptHistory, addReceipt} from './history.js';
const $=s=>document.querySelector(s), app=$('#app');
let mode='voice', sample=false, config={}, socket=null, context=null, stream=null, microphone=null, source=null, monitor=null, playback=null;
let drainTimer=null, slowTimer=null, finishTimer=null, pendingDisplay=null;
let historyRows=[];try{historyRows=receiptHistory(JSON.parse(localStorage.getItem(HISTORY_KEY)||'[]'));}catch{}
let preferences={spoken_language:'auto',screen_language:'en',screen_confirmed:false}, display=null, connectionState='ready', errorCode=null;
let live=false, muted=false, busy=false, attempt=0, userLine=null, agentPending='', intake=null, lastAgent='', chosen='en';
const messages={
 en:{title:'Tell me what happened.',hint:'Speak naturally. You can interrupt or correct me anytime.',listening:'Listening…',speaking:'You can speak while I’m talking.',connecting:'Connecting…',ended:'Session ended. Your on-screen draft is available to read. Restart to begin again.',muted:'Microphone paused',review:'Does everything look right?',reviewHint:'Review these details. Corrections are welcome.',done:'Your draft is confirmed.',doneHint:'This session-only draft has not been filed with a municipality.',typed:'Type your reply below.',change:'Tell me what to correct for',send:'Send reply',note:'Live session · nothing is filed with a municipality'},
 hi:{title:'अपनी समस्या बताइए।',hint:'आराम से बोलिए। आप कभी भी बीच में बोलकर सुधार सकते हैं।',listening:'सुन रहे हैं…',speaking:'मेरे बोलते समय भी आप बोल सकते हैं।',connecting:'जुड़ रहे हैं…',ended:'सत्र समाप्त। ड्राफ़्ट पढ़ सकते हैं। फिर से शुरू करने पर नया सत्र बनेगा।',muted:'माइक्रोफ़ोन रुका है',review:'क्या सारी जानकारी सही है?',reviewHint:'जानकारी जाँचें। कोई सुधार हो तो बताइए।',done:'ड्राफ़्ट की पुष्टि हुई।',doneHint:'इसे नगर पालिका में जमा नहीं किया गया है।',typed:'अपना जवाब नीचे लिखिए।',change:'इस जानकारी में सुधार बताइए:',send:'जवाब भेजें',note:'लाइव सत्र · नगर पालिका में कुछ जमा नहीं होता'},
 te:{title:'మీ సమస్య చెప్పండి.',hint:'నిదానంగా మాట్లాడండి. మధ్యలో మాట్లాడి సరిచేయవచ్చు.',listening:'వింటున్నాం…',speaking:'నేను మాట్లాడుతున్నప్పుడు కూడా మీరు మాట్లాడవచ్చు.',connecting:'అనుసంధానం అవుతోంది…',ended:'సెషన్ ముగిసింది. ముసాయిదా చదవవచ్చు. మళ్లీ ప్రారంభిస్తే కొత్త సెషన్ వస్తుంది.',muted:'మైక్రోఫోన్ ఆగింది',review:'వివరాలన్నీ సరైనవేనా?',reviewHint:'వివరాలను పరిశీలించి సవరణలు చెప్పండి.',done:'ముసాయిదా నిర్ధారించబడింది.',doneHint:'మున్సిపాలిటీకి సమర్పించబడలేదు.',typed:'మీ సమాధానం కింద టైప్ చేయండి.',change:'ఈ వివరాన్ని సరిచేయండి:',send:'సమాధానం పంపండి',note:'లైవ్ సెషన్ · మున్సిపాలిటీకి సమర్పించబడదు'}
};
const t=()=>messages[document.documentElement.lang]||messages.en;
const u=()=>ui[document.documentElement.lang]||ui.en;
function label(key){return fieldLabels[document.documentElement.lang]?.[key]||fieldLabels.en[key]||key;}
function shownValue(key,value){
 const item=display?.language===preferences.screen_language?display.values?.[key]:null;
 if(item?.source===value)return item.text;
 const proper=['name','state','city','locality','issue_location','phone','pin_code','email','pole_id','account_id','previous_reference','registration_number','licence_number'];
 const lang=preferences.screen_language;
 if(!proper.includes(key)&&lang==='hi'&&/[A-Za-z]/.test(value)&&!/[\u0900-\u097f]/.test(value))return u().waitingTranslation;
 if(!proper.includes(key)&&lang==='te'&&/[A-Za-z]/.test(value)&&!/[\u0c00-\u0c7f]/.test(value))return u().waitingTranslation;
 if(!proper.includes(key)&&lang==='en'&&/[\u0900-\u097f\u0c00-\u0c7f]/.test(value))return u().waitingTranslation;
 return value;
}
function alertText(text){$('#connection-alert').hidden=!text;$('#connection-alert').textContent=text;}
function activity(state){connectionState=state;app.dataset.voice=state;const key=muted?'paused':state==='speaking'?'speaking':state==='connecting'?(busy?'thinking':'connecting'):state==='idle'?'disconnected':mode==='text'?'ready':'listening';$('#voice-label').textContent=u()[key];$('.preview-tag').textContent=u()[key];$('.preview-tag').dataset.state=key;}
function trackWait(){clearTimeout(slowTimer);slowTimer=setTimeout(()=>{if(live&&busy)alertText(u().thinking+'…');},12000);}
function send(text,show=true){text=text.trim();if(intake?.receipt||!text||!socket||socket.readyState!==WebSocket.OPEN||text.length>1200)return false;if(mode==='text'&&busy)return false;clearTimeout(drainTimer);playback?.interrupt();agentPending='';if(show){userLine=null;transcript(text,true);}busy=true;display=display?{...display,assistant_text:''}:null;trackWait();$('#confirm').disabled=mode==='text';$('#type-form button[type="submit"]').disabled=mode==='text';socket.send(JSON.stringify({type:'text',text}));activity('connecting');return true;}
function transcript(text,finished){app.classList.add('has-transcript');if(!userLine){userLine=document.createElement('p');userLine.className='transcript-line cursor';userLine.dir='auto';$('#transcripts').append(userLine);}userLine.textContent=finished?text:userLine.textContent+text;$('#transcripts').scrollTo({top:$('#transcripts').scrollHeight});if(finished){userLine.classList.remove('cursor');userLine=null;}}
function decode(data){const raw=atob(data),view=new DataView(Uint8Array.from(raw,c=>c.charCodeAt(0)).buffer),pcm=new Int16Array(raw.length/2);for(let i=0;i<pcm.length;i++)pcm[i]=view.getInt16(i*2,true);return pcm;}
async function release(){clearTimeout(finishTimer);pendingDisplay=null;clearTimeout(drainTimer);clearTimeout(slowTimer);attempt++;const old=socket;socket=null;if(old){old.onclose=null;old.onmessage=null;old.onerror=null;old.close();}playback?.interrupt();microphone?.disconnect();source?.disconnect();monitor?.disconnect();stream?.getTracks().forEach(track=>track.stop());const oldContext=context;context=null;if(oldContext&&oldContext.state!=='closed')await oldContext.close();stream=null;microphone=null;source=null;monitor=null;playback=null;live=false;busy=false;}
async function endSession(message){await release();alertText(message);$('#mic').disabled=true;$('#review').hidden=true;$('#confirm').disabled=true;$('#typed-reply').disabled=true;$('#type-form button[type="submit"]').disabled=true;activity('idle');document.querySelectorAll('#fields .edit-button').forEach(b=>b.disabled=true);}
function paint(){if(!intake)return;const c=copy[document.documentElement.lang]||copy.en;$('#fields').replaceChildren();for(const [key,value] of Object.entries(intake.answers)){const row=document.createElement('div');row.className='field-row';row.dataset.field=key;const box=document.createElement('div'),name=document.createElement('p'),answer=document.createElement('p'),edit=document.createElement('button');name.className='field-label';name.textContent=label(key);answer.className='field-value';answer.textContent=shownValue(key,value);answer.dir='auto';box.append(name,answer);edit.className='edit-button';edit.type='button';edit.setAttribute('aria-label',`${c.edit} ${label(key)}`);edit.append(icon('edit'));edit.disabled=!live;edit.onclick=()=>{showTyping();$('#typed-reply').value=`${t().change()} ${label(key)}: `;$('#typed-reply').focus();};row.append(box,edit);$('#fields').append(row);}
 const n=Object.keys(intake.answers).length;app.classList.toggle('has-details',n>0);$('.details-reveal').inert=!n;$('#capture-count').textContent=c.captured(n);$('#review').hidden=!intake.review_ready||Boolean(intake.receipt)||!live;$('#draft-badge').textContent=intake.receipt?u().demoSent:c.draft;$('.details-footer p').textContent=intake.receipt?u().demoOnly:c.checkBefore;const route=intake.suggested_department;$('#routing-note').hidden=!route;$('#routing-note').textContent=route?u().department+': '+(route.labels[preferences.screen_language]||route.labels.en)+'. '+u().routingNote:'';if(intake.receipt)$('#type-form').hidden=true;$('#receipt').hidden=!intake.receipt;$('#receipt span').textContent=intake.receipt?.reference||'';$('#question').textContent=intake.receipt?u().demoSent:intake.review_ready?t().review:t().title;$('#question-hint').textContent=intake.receipt?u().demoOnly:intake.review_ready?t().reviewHint:mode==='text'?t().typed:t().hint;
 if($('#review-dialog').open){if(!intake.review_ready||intake.receipt)$('#review-dialog').close();else fillReview();}}
function fillReview(){const route=intake?.suggested_department;$('#review-routing').hidden=!route;$('#review-routing').textContent=route?u().department+': '+(route.labels[preferences.screen_language]||route.labels.en)+'. '+u().routingNote:'';$('#confirm').textContent=u().mockSubmit;const container=$('#review-fields');container.replaceChildren();for(const [key,value] of Object.entries(intake?.answers||{})){const row=document.createElement('div'),name=document.createElement('p'),answer=document.createElement('p');row.className='review-field';name.className='field-label';name.textContent=label(key);answer.className='field-value';answer.textContent=shownValue(key,value);answer.dir='auto';row.append(name,answer);container.append(row);}}
function showTyping(){$('#type-form').hidden=false;$('#typed-reply').focus();}
function screen(lang){app.dataset.inputMode=mode;const choice=$('#start-screen-language').value;preferences={spoken_language:lang,screen_language:choice==='match'?(lang==='auto'?'en':lang):choice,screen_confirmed:choice!=='match'||lang!=='auto'};display=null;setInterfaceLanguage(preferences.screen_language);$('#language-welcome').inert=true;$('#language-welcome').setAttribute('aria-hidden','true');app.dataset.stage='conversation';$('#experience').inert=false;$('#fields').replaceChildren();$('#transcripts').replaceChildren();app.classList.remove('has-transcript','has-details','is-paused');intake=null;userLine=null;agentPending='';lastAgent='';muted=false;$('#receipt').hidden=true;$('#review').hidden=true;$('#confirm').disabled=false;$('#typed-reply').disabled=false;$('#typed-reply').value='';$('#type-form button[type="submit"]').disabled=false;$('#agent-words').hidden=false;$('#agent-words').textContent=t().connecting;$('#question').textContent=t().title;$('#question-hint').textContent=mode==='text'?t().typed:t().hint;$('#preview-badge-placeholder')?.remove();$('.preview-tag').textContent=mode==='voice'?'Live voice':'Live text';$('.simulation-note span:last-child').textContent=t().note;$('#next').hidden=true;$('#pause').hidden=true;$('#type-form').hidden=mode!=='text';$('#type-form button[type="submit"]').textContent=t().send;$('#mic').disabled=mode==='text';$('#mic').setAttribute('aria-label','Pause microphone');$('#question').focus({preventScroll:true});alertText('');localize();activity('connecting');}
async function connect(lang){setPreviewEnabled(false);await release();chosen=lang;errorCode=null;screen(lang);const id=attempt;try{
 config=await fetch('/status').then(r=>{if(!r.ok)throw Error();return r.json();});if(id!==attempt)return;
 if(mode==='voice'&&!config.configured){errorCode='keyNotSet';await endSession(u().keyNotSet);return;}
 if(mode==='text'&&!config.text_configured){errorCode='keyNotSet';await endSession(u().keyNotSet);return;}
 if(mode==='voice'){
  context=new AudioContext();await context.resume();if(id!==attempt)return;playback=new Playback(context);await context.audioWorklet.addModule('/static/microphone.js');
  const acquired=await navigator.mediaDevices.getUserMedia({audio:{echoCancellation:true,noiseSuppression:true,autoGainControl:true}});if(id!==attempt){acquired.getTracks().forEach(t=>t.stop());return;}stream=acquired;
 }
 if(id!==attempt)return;
 const ws=new WebSocket(`${location.protocol==='https:'?'wss':'ws'}://${location.host}/${mode==='voice'?'voice':'chat'}?language=${encodeURIComponent(lang)}${preferences.screen_confirmed?'&screen='+preferences.screen_language:''}`);socket=ws;
 ws.onmessage=async event=>{if(socket!==ws)return;const m=JSON.parse(event.data);
  if(m.type==='ready'){live=true;if(m.preferences)applyPreferences(m.preferences);activity('listening');if(mode==='voice'){microphone=new AudioWorkletNode(context,'microphone');source=context.createMediaStreamSource(stream);source.connect(microphone);monitor=context.createGain();monitor.gain.value=0;microphone.connect(monitor).connect(context.destination);microphone.port.onmessage=e=>{watchBargeIn(e.data);if(!intake?.receipt&&!muted&&socket===ws&&ws.readyState===WebSocket.OPEN&&ws.bufferedAmount<65536)ws.send(e.data);};}send(lang==='auto'?'Please briefly invite me to explain my civic issue. Use the language I speak next; ask if unclear. Do not collect any facts from this opening instruction.':'Please greet me briefly in my selected session language and ask what civic issue I need help with. This opening message contains no civic facts.',false);}
  else if(m.type==='interrupt'){clearTimeout(drainTimer);playback?.interrupt();agentPending='';activity('listening');}
  else if(m.type==='speech_pending'){activity('connecting');if(mode==='voice'){$('#agent-words').hidden=false;$('#agent-words').textContent=u().preparingSpeech;}}
  else if(m.type==='audio'){clearTimeout(drainTimer);playback?.play(decode(m.data),m.sample_rate);activity('speaking');}
  else if(m.type==='user_transcript'){transcript(m.text,m.finished);activity('listening');}
  else if(m.type==='agent_transcript'){if(pendingDisplay){display=pendingDisplay;pendingDisplay=null;localize();paint();}agentPending=m.finished?m.text:agentPending+m.text;lastAgent=agentPending;$('#agent-words').hidden=false;$('#agent-words').textContent=display?.language===preferences.screen_language&&display.assistant_text?display.assistant_text:preferences.spoken_language===preferences.screen_language?agentPending:u().waitingTranslation;if(m.finished)agentPending='';}
  else if(m.type==='scope_notice'){playback?.interrupt();alertText(u().civicOnly);}
  else if(m.type==='preferences'){applyPreferences(m);}
  else if(m.type==='display'){if(m.language!==preferences.screen_language)return;if(mode==='voice'){pendingDisplay=m;return;}display=m;localize();paint();$('#agent-words').hidden=false;$('#agent-words').textContent=m.assistant_text;}
  else if(m.type==='intake'){intake=m;if(m.receipt){alertText('');$('#typed-reply').disabled=true;$('#type-form button[type="submit"]').disabled=true;stream?.getTracks().forEach(track=>track.stop());historyRows=addReceipt(historyRows,m);try{localStorage.setItem(HISTORY_KEY,JSON.stringify(historyRows));}catch{}}paint();}
  else if(m.type==='turn_complete'){if(intake?.receipt){busy=false;clearTimeout(slowTimer);const wait=playback&&context?Math.max(0,playback.next-context.currentTime)*1000:0;finishTimer=setTimeout(async()=>{intake=null;display=null;await $('#end').onclick();setInterfaceLanguage('en');$('#start-screen-language').value='match';chooseMode('voice');localize();},wait+(mode==='text'?8000:2000));return;}clearTimeout(slowTimer);if(!intake?.receipt)alertText('');busy=false;$('#confirm').disabled=false;$('#type-form button[type="submit"]').disabled=false;const remaining=playback&&context?Math.max(0,playback.next-context.currentTime)*1000:0;if(remaining>20){drainTimer=setTimeout(()=>{if(socket===ws)activity('listening');},remaining);}else activity('listening');}
  else if(m.type==='error'){errorCode=({key_not_set:'keyNotSet',busy:'busy',unavailable:'unavailable',speech_mismatch:'speechMismatch',reply_timeout:'replyTimeout'})[m.code]||'unavailable';await endSession(u()[errorCode]);}
 };
 ws.onclose=()=>{if(socket===ws)endSession(u().unavailable);};ws.onerror=()=>{if(socket===ws)endSession(u().unavailable);};
 }catch{if(id===attempt)await endSession(u().permission);}}

const oldChoices=new Map();document.querySelectorAll('[data-language]').forEach(button=>{oldChoices.set(button,button.onclick);button.onclick=()=>{if(sample){errorCode=null;app.dataset.inputMode='voice';oldChoices.get(button)();}else connect(button.dataset.language);};});
$('#auto-language').removeAttribute('aria-expanded');$('#auto-language').removeAttribute('aria-controls');
$('#auto-language').onclick=()=>sample?($('#language-demo-note').hidden=false):connect('auto');
function chooseMode(value){setPreviewEnabled(false);mode=value;sample=false;$('#mode-voice').setAttribute('aria-pressed',String(mode==='voice'));$('#mode-text').setAttribute('aria-pressed',String(mode==='text'));$('#sample-mode').setAttribute('aria-pressed','false');$('#connection-status').textContent=mode==='voice'?(config.configured?u().voiceReady:u().keyNotSet):(config.text_configured?u().textReady:u().keyNotSet);}
$('#mode-voice').onclick=()=>chooseMode('voice');$('#mode-text').onclick=()=>chooseMode('text');$('#sample-mode').onclick=()=>{setPreviewEnabled(true);sample=true;$('#sample-mode').setAttribute('aria-pressed','true');$('#mode-voice').setAttribute('aria-pressed','false');$('#mode-text').setAttribute('aria-pressed','false');$('#connection-status').textContent=u().sampleReady;};
for(const id of ['restart','end']){const original=$('#'+id).onclick;$('#'+id).onclick=async()=>{await release();errorCode=null;$('#preferences-dialog').close();$('#agent-words').hidden=true;alertText('');$('#typed-reply').disabled=false;$('#confirm').disabled=false;$('#type-form button[type="submit"]').disabled=false;original();};}
const demoMic=$('#mic').onclick;$('#mic').onclick=()=>{if(sample)return demoMic();if(!live||mode!=='voice')return;muted=!muted;stream?.getAudioTracks().forEach(track=>track.enabled=!muted);playback?.interrupt();app.classList.toggle('is-paused',muted);$('#mic').setAttribute('aria-label',muted?'Resume microphone':'Pause microphone');activity('listening');};
const demoType=$('#type-toggle').onclick;$('#type-toggle').onclick=()=>sample?demoType():showTyping();
const demoSubmit=$('#type-form').onsubmit;$('#type-form').onsubmit=e=>{if(sample)return demoSubmit(e);e.preventDefault();if(send($('#typed-reply').value)){$('#typed-reply').value='';if(mode==='voice')$('#type-form').hidden=true;}};
const demoReview=$('#review').onclick;$('#review').onclick=()=>{if(sample)return demoReview();if(!live||!intake?.review_ready)return;fillReview();$('#review-dialog').showModal();};
const demoConfirm=$('#confirm').onclick;$('#confirm').onclick=()=>{if(sample)return demoConfirm();if(send('confirm')){$('#review-dialog').close();alertText(u().waitingConfirm);}};
const demoLanguage=$('#language').onchange;
$('#language').onchange=e=>{if(sample){demoLanguage(e);localize();return;}changePreferences({screen_language:e.target.value});};
window.addEventListener('pagehide',()=>{release();});
fetch('/status').then(r=>{if(!r.ok)throw Error('status_unavailable');return r.json();}).then(value=>{config=value;if(!sample)chooseMode(mode);}).catch(()=>{config={};if(!sample){setPreviewEnabled(false);$('#connection-status').textContent=u().offline;$('#sample-mode').setAttribute('aria-pressed','false');}});

function localize(){
 const words=u();document.querySelectorAll('[data-ui]').forEach(el=>{if(words[el.dataset.ui])el.textContent=words[el.dataset.ui];});
 $('#language-heading').textContent=words.languageTitle;$('.language-intro').textContent=words.languageIntro;$('.language-sheet>.eyebrow').textContent=words.comfort;
 $('#mode-voice').textContent=words.microphone;$('#mode-text').textContent=words.type;$('#sample-mode').textContent=words.sample;
 $('#auto-language span').firstChild.textContent=words.speak;$('#auto-language small').textContent=words.detect;$('.language-footnote').textContent=words.changeAnytime;$('.connection-privacy').textContent=words.privacy;
 $('#preferences-open').setAttribute('aria-label',words.preferences);$('#preferences-close').setAttribute('aria-label',words.close);$('#language').setAttribute('aria-label',words.screen);$('#start-screen-language').setAttribute('aria-label',words.screen);$('#screen-language').setAttribute('aria-label',words.screen);$('#spoken-language').setAttribute('aria-label',words.speech);
 $('#restart').setAttribute('aria-label',words.restart);$('#restart').title=words.restart;$('#end').setAttribute('aria-label',words.end);$('#close-review').setAttribute('aria-label',words.reviewClose);
 if(!sample&&app.dataset.stage==='conversation'){
  $('.details-header h2').textContent=words.yourDraft;$('.details-header .eyebrow').textContent=words.captured;
  $('.transcript .section-heading>span:first-child').textContent=words.transcript;
  $('.interrupt-hint').textContent=mode==='voice'?words.speechNote:words.textNote;
  $('.simulation-note span:last-child').textContent=t().note;$('#next').hidden=true;$('#pause').hidden=true;
  $('#type-form button[type="submit"]').textContent=t().send;$('#confirm').textContent=words.mockSubmit;
  $('#mic').setAttribute('aria-label',muted?words.micResume:words.micPause);
  $('#question').textContent=intake?.receipt?u().demoSent:intake?.review_ready?t().review:t().title;
  $('#question-hint').textContent=intake?.receipt?u().demoOnly:intake?.review_ready?t().reviewHint:mode==='text'?t().typed:t().hint;
  activity(connectionState);
 }
 if(errorCode)alertText(words[errorCode]);
}
function applyPreferences(value){
 const previous=preferences.screen_language;
 preferences={spoken_language:value.spoken_language||preferences.spoken_language,screen_language:value.screen_language||preferences.screen_language,screen_confirmed:value.screen_confirmed??preferences.screen_confirmed};
 if(previous!==preferences.screen_language)display=null;
 setInterfaceLanguage(preferences.screen_language);localize();paint();
 if(previous!==preferences.screen_language){$('#agent-words').textContent=u().waitingTranslation;$('#agent-words').hidden=false;}
}
function changePreferences(changes){
 const prefs={...preferences,...changes,screen_confirmed:true};applyPreferences(prefs);
 if(live&&socket?.readyState===WebSocket.OPEN){busy=true;trackWait();socket.send(JSON.stringify({type:'preferences',...changes}));}
}
$('#preferences-open').onclick=()=>{
 $('#spoken-language').value=preferences.spoken_language in languageNames?preferences.spoken_language:'auto';$('#screen-language').value=preferences.screen_language;
 $('#preferences-dialog').showModal();
};
$('#preferences-close').onclick=()=>$('#preferences-dialog').close();
$('#preferences-form').onsubmit=e=>{e.preventDefault();const changes={spoken_language:$('#spoken-language').value,screen_language:$('#screen-language').value};$('#preferences-dialog').close();if(sample){setInterfaceLanguage(changes.screen_language);localize();}else changePreferences(changes);};
$('#start-screen-language').onchange=e=>{if(e.target.value!=='match'){setInterfaceLanguage(e.target.value);localize();chooseMode(mode);}};
function setTheme(value){document.documentElement.dataset.theme=value;try{localStorage.setItem('civic-theme',value);}catch{}document.querySelectorAll('[data-theme-choice]').forEach(button=>button.setAttribute('aria-pressed',String(button.dataset.themeChoice===value)));}
document.querySelectorAll('[data-theme-choice]').forEach(button=>button.onclick=()=>setTheme(button.dataset.themeChoice));
try{setTheme(localStorage.getItem('civic-theme')==='dusk'?'dusk':'porcelain');}catch{setTheme('porcelain');}
localize();

let voicedFrames=0;
function watchBargeIn(buffer){
 if(intake?.receipt||muted||!playback?.sources.size){voicedFrames=0;return;}
 const pcm=new Int16Array(buffer);let energy=0;for(const sample of pcm)energy+=(sample/32768)**2;
 voicedFrames=Math.sqrt(energy/Math.max(1,pcm.length))>.025?voicedFrames+1:0;
 if(voicedFrames>=3){if(socket?.readyState===WebSocket.OPEN)socket.send(JSON.stringify({type:'playback_interrupted'}));playback.interrupt();clearTimeout(drainTimer);activity('listening');voicedFrames=0;}
}

$('#history-open').onclick=()=>{const list=$('#history-list');list.replaceChildren();if(!historyRows.length){const empty=document.createElement('p');empty.textContent=u().historyEmpty;list.append(empty);}for(const item of historyRows){const row=document.createElement('div');row.className='history-row';for(const text of [item.reference,item.department[document.documentElement.lang]||item.department.en,new Date(item.created_at).toLocaleString(),u().demoOnly]){const p=document.createElement('p');p.textContent=text;row.append(p);}list.append(row);}$('#history-dialog').showModal();};
$('#history-close').onclick=()=>$('#history-dialog').close();
