// Resample the actual input rate into 16 kHz PCM in 20 ms chunks.
class Microphone extends AudioWorkletProcessor {
  constructor() { super(); this.phase=0; this.sum=0; this.count=0; this.chunk=[]; }
  process(inputs) {
    const audio=inputs[0]?.[0]; if (!audio) return true;
    for (const sample of audio) {
      this.sum+=sample; this.count++; this.phase+=16000;
      if (this.phase>=sampleRate) {
        const value=Math.max(-1,Math.min(1,this.sum/this.count));
        this.chunk.push(value<0 ? value*32768 : value*32767);
        this.phase-=sampleRate; this.sum=0; this.count=0;
      }
      if (this.chunk.length===320) {
        const pcm=new Int16Array(this.chunk); this.chunk=[];
        this.port.postMessage(pcm.buffer,[pcm.buffer]);
      }
    }
    return true;
  }
}
registerProcessor('microphone',Microphone);
