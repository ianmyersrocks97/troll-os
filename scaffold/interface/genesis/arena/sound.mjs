// Every sound is made here from noise and a few tones; there are no recordings. Silent until the first tap, and off when he says so.
export function createSound() {
  let ctx = null, out = null, veil = null, deep = 1, hiss = null, on = true, last = {}, due = []
  const soon = (f, ms) => { due.push(setTimeout(f, ms)) }
  function open() {
    if (ctx || !on) return
    ctx = new AudioContext(); out = ctx.createGain(); out.gain.value = .5
    const press = ctx.createDynamicsCompressor(); veil = ctx.createBiquadFilter(); veil.type = 'lowpass'; veil.frequency.value = 20000; out.connect(veil).connect(press).connect(ctx.destination)
    hiss = ctx.createBuffer(1, ctx.sampleRate * 2, ctx.sampleRate)
    const d = hiss.getChannelData(0)
    for (let i = 0; i < d.length; i++) d[i] = Math.random() * 2 - 1
  }
  const env = (peak, attack, fall) => { const g = ctx.createGain(), t = ctx.currentTime; g.gain.setValueAtTime(.0001, t); g.gain.exponentialRampToValueAtTime(peak, t + attack); g.gain.exponentialRampToValueAtTime(.0001, t + attack + fall); g.connect(out); return g }
  function noise(peak, attack, fall, from, to, type = 'lowpass', q = 1) {
    const s = ctx.createBufferSource(), f = ctx.createBiquadFilter(), t = ctx.currentTime
    s.buffer = hiss; s.loop = true; f.type = type; f.Q.value = q
    f.frequency.setValueAtTime(from, t); f.frequency.exponentialRampToValueAtTime(to, t + attack + fall)
    s.connect(f).connect(env(peak, attack, fall)); s.start(t, Math.random()); s.stop(t + attack + fall + .05)
  }
  function tone(peak, attack, fall, from, to = from, type = 'sine') {
    const o = ctx.createOscillator(), t = ctx.currentTime
    from *= deep; to *= deep; o.type = type; o.frequency.setValueAtTime(from, t); o.frequency.exponentialRampToValueAtTime(to, t + attack + fall)
    o.connect(env(peak, attack, fall)); o.start(t); o.stop(t + attack + fall + .05)
  }
  const PLAY = {
    cast() { noise(.35, .02, .5, 700, 4200, 'bandpass', 2); tone(.22, .02, .6, 240, 760, 'triangle') },
    prime() { tone(.09, .15, .5, 320, 640, 'sine'); noise(.05, .2, .5, 3000, 6000, 'bandpass', 6) },
    hit() { noise(.55, .003, .12, 2600, 300); tone(.5, .003, .16, 170, 60) },
    slam() { noise(.8, .004, .7, 900, 60); tone(.9, .004, .8, 84, 30) },
    fall() { noise(.6, .1, 2.2, 1400, 70); for (const [i, f] of [660, 520, 390, 260].entries()) soon(() => ctx && tone(.1, .01, .4, f, f / 2, 'square'), i * 160) },
    rise() { tone(.45, .5, 1.3, 38, 92, 'sawtooth'); noise(.35, .6, 1.2, 90, 500) },
    gear() { tone(.14, .004, .4, 1180 + Math.random() * 500, 900, 'triangle'); noise(.12, .002, .08, 5200, 3000, 'highpass') },
    win() { [523, 659, 784, 1047].forEach((f, i) => soon(() => ctx && tone(.2, .01, .8, f, f, 'triangle'), i * 110)) },
    learn() { [392, 587, 784].forEach((f, i) => soon(() => ctx && tone(.16, .02, 1, f), i * 140)) },
    launch() { noise(.5, 1.4, 2.6, 160, 5200, 'bandpass', 1.4); tone(.3, 1.2, 2.6, 55, 520, 'sawtooth') },
    entry() { noise(.8, .5, 3, 500, 120); tone(.3, .4, 2.8, 70, 34, 'sawtooth') },
    tick() { tone(.06, .002, .05, 1400, 1100, 'square') },
  }
  return {
    play(name) { if (!on || !ctx || ctx.state !== 'running') return; const t = ctx.currentTime; if (t - (last[name] ?? -1) < .05) return; last[name] = t; PLAY[name]?.() },
    hush() { due.forEach(clearTimeout); due = [] },
    wake() { open(); ctx?.resume() },
    set on(v) { on = v; if (!v) ctx?.suspend(); else { open(); ctx?.resume() } }, get on() { return on },
    /** 1: as ever. Below, in slow motion: deeper and duller. */
    set deep(time) { const d = .65 + .35 * Math.min(1, Math.max(0, time)); if (d === deep) return; deep = d; veil?.frequency.setTargetAtTime(d >= 1 ? 20000 : 500 * 40 ** ((d - .65) / .35), ctx.currentTime, .05) },
    close() { ctx?.close(); ctx = null },
  }
}
