// Keep scheduled sources so an interruption cancels audio already buffered locally.
export class Playback {
  constructor(context) { this.context = context; this.sources = new Set(); this.next = 0; }
  play(pcm, rate) {
    const buffer = this.context.createBuffer(1, pcm.length, rate);
    const channel = buffer.getChannelData(0);
    for (let i=0;i<pcm.length;i++) channel[i] = pcm[i] / 32768;
    const source = this.context.createBufferSource();
    source.buffer = buffer; source.connect(this.context.destination);
    this.sources.add(source);
    source.onended = () => { this.sources.delete(source); source.disconnect(); };
    this.next = Math.max(this.next, this.context.currentTime + 0.015);
    source.start(this.next); this.next += buffer.duration;
  }
  interrupt() {
    for (const source of this.sources) { try { source.stop(); } catch {} source.disconnect(); }
    this.sources.clear(); this.next = this.context.currentTime;
    // Do not stop microphone capture: user speech must keep reaching the model.
  }
}
