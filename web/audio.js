// Mic capture (16 kHz PCM16) and gapless playback (24 kHz PCM16) for the Live API relay.

const WORKLET = `
class Cap extends AudioWorkletProcessor {
  constructor() { super(); this.buf = []; this.ratio = sampleRate / 16000; this.acc = 0; }
  process(inputs) {
    const ch = inputs[0][0];
    if (!ch) return true;
    let sum = 0;
    for (let i = 0; i < ch.length; i++) {
      sum += ch[i] * ch[i];
      this.acc += 1;
      if (this.acc >= this.ratio) { this.acc -= this.ratio; this.buf.push(ch[i]); }
    }
    if (this.buf.length >= 640) {                       // 40 ms chunks
      const out = new Int16Array(this.buf.length);
      for (let i = 0; i < this.buf.length; i++) out[i] = Math.max(-1, Math.min(1, this.buf[i])) * 0x7fff;
      this.port.postMessage({ pcm: out.buffer, rms: Math.sqrt(sum / ch.length) }, [out.buffer]);
      this.buf = [];
    }
    return true;
  }
}
registerProcessor('cap', Cap);`;

export class Mic {
  constructor(onChunk, onLevel) { this.onChunk = onChunk; this.onLevel = onLevel; this.ctx = null; this.muted = false; }
  async start() {
    this.stream = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true } });
    this.ctx = new AudioContext();
    const url = URL.createObjectURL(new Blob([WORKLET], { type: 'application/javascript' }));
    await this.ctx.audioWorklet.addModule(url);
    const src = this.ctx.createMediaStreamSource(this.stream);
    this.node = new AudioWorkletNode(this.ctx, 'cap');
    this.node.port.onmessage = (e) => {
      if (this.onLevel) this.onLevel(e.data.rms);
      if (!this.muted) this.onChunk(e.data.pcm);
    };
    src.connect(this.node);
  }
  stop() { if (this.stream) this.stream.getTracks().forEach(t => t.stop()); if (this.ctx) this.ctx.close(); }
}

export class Player {
  constructor() { this.ctx = new AudioContext({ sampleRate: 24000 }); this.t = 0; this.sources = []; this.onLevel = null; }
  play(buf) {
    const i16 = new Int16Array(buf);
    const f32 = new Float32Array(i16.length);
    let sum = 0;
    for (let i = 0; i < i16.length; i++) { f32[i] = i16[i] / 0x8000; sum += f32[i] * f32[i]; }
    if (this.onLevel) this.onLevel(Math.sqrt(sum / Math.max(1, f32.length)));
    const ab = this.ctx.createBuffer(1, f32.length, 24000);
    ab.copyToChannel(f32, 0);
    const s = this.ctx.createBufferSource();
    s.buffer = ab; s.connect(this.ctx.destination);
    const now = this.ctx.currentTime;
    this.t = Math.max(this.t, now + 0.03);
    s.start(this.t); this.t += ab.duration;
    this.sources.push(s);
    s.onended = () => { this.sources = this.sources.filter(x => x !== s); };
  }
  flush() { this.sources.forEach(s => { try { s.stop(); } catch (e) {} }); this.sources = []; this.t = 0; }
  get speaking() { return this.sources.length > 0; }
}
