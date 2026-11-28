import {Playback} from './playback.js';
const start=document.querySelector('#start'), stop=document.querySelector('#stop');
const status=document.querySelector('#status'), user=document.querySelector('#user'), agent=document.querySelector('#agent');
let socket, context, microphone, stream, playback, monitor, pendingUser='', pendingAgent='';
function decode(data) {
  const raw=atob(data), bytes=new Uint8Array(raw.length);
  for(let i=0;i<raw.length;i++) bytes[i]=raw.charCodeAt(i);
  const view=new DataView(bytes.buffer), pcm=new Int16Array(bytes.length/2);
  for(let i=0;i<pcm.length;i++) pcm[i]=view.getInt16(i*2,true);
  return pcm;
}
async function end(message='Conversation ended. This test session has been cleared.') {
  playback?.interrupt(); microphone?.disconnect(); monitor?.disconnect();
  stream?.getTracks().forEach(track=>track.stop());
  const old=socket; socket=null; if(old) {old.onclose=null;old.close();}
  if(context && context.state!=='closed') await context.close();
  stream=null;context=null;microphone=null;playback=null;
  start.disabled=false;stop.disabled=true;status.textContent=message;
}
start.onclick=async()=>{
  start.disabled=true; status.textContent='Connecting…';
  pendingUser='';pendingAgent='';
  try {
    context=new AudioContext(); await context.resume(); playback=new Playback(context);
    await context.audioWorklet.addModule('/static/microphone.js');
    stream=await navigator.mediaDevices.getUserMedia({audio:{echoCancellation:true,noiseSuppression:true,autoGainControl:true}});
    socket=new WebSocket(`${location.protocol==='https:'?'wss':'ws'}://${location.host}/voice`);
    socket.onmessage=async(event)=>{
      const message=JSON.parse(event.data);
      if(message.type==='ready') {
        microphone=new AudioWorkletNode(context,'microphone');
        const source=context.createMediaStreamSource(stream);source.connect(microphone);
        monitor=context.createGain();monitor.gain.value=0;
        microphone.connect(monitor).connect(context.destination);
        microphone.port.onmessage=(event)=>{if(socket?.readyState===WebSocket.OPEN)socket.send(event.data);};
        stop.disabled=false;status.textContent='Listening. Say hello—you can speak while the assistant talks.';
      } else if(message.type==='interrupt') {
        playback.interrupt();pendingAgent='';status.textContent='Listening to your interruption…';
      } else if(message.type==='audio') {
        playback.play(decode(message.data),message.sample_rate);
        status.textContent='Assistant speaking. Your microphone is still on.';
      } else if(message.type==='user_transcript') {
        // ADK emits partial chunks and a finished full-turn transcript.
        pendingUser=message.finished ? message.text : pendingUser+message.text;
        user.textContent=pendingUser;
        if(message.finished)pendingUser='';
      } else if(message.type==='agent_transcript') {
        pendingAgent=message.finished ? message.text : pendingAgent+message.text;
        agent.textContent=pendingAgent;
        if(message.finished)pendingAgent='';
      } else if(message.type==='turn_complete') {
        status.textContent='Listening. You can answer or correct a detail.';
      } else if(message.type==='error') {await end(message.text);}
    };
    socket.onclose=()=>end('Connection ended. This test session has been cleared.');
    socket.onerror=()=>end('Could not connect to the voice service.');
  } catch {await end('Microphone access or voice connection failed. Check browser permissions and try again.');}
};
stop.onclick=()=>end();
fetch('/status').then(r=>r.json()).then(config=>{
  status.textContent=config.configured ? 'Ready to start a voice test.' : 'Google key not set. Add it to the local .env file and restart.';
  start.disabled=!config.configured;
}).catch(()=>{status.textContent='Could not check voice configuration.';});
