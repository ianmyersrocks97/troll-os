// Procedural Web Audio room cues (zero external files, zero autoplay).
// Follows the Menu Sound toggle (enabled by default); plays only on explicit user button clicks.

const ZONE_TONES = Object.freeze({
  hive_ai: [523.25, 659.25, 'sine', 0.35],
  file_system: [330, 440, 'triangle', 0.22],
  creative: [440, 554.37, 'triangle', 0.26],
  browser: [587.33, 880, 'sine', 0.28],
  notes: [392, 493.88, 'triangle', 0.24],
  telemetry: [220, 180, 'sawtooth', 0.18],
  security: [293.66, 220, 'square', 0.16],
  arcade: [523.25, 783.99, 'triangle', 0.22],
  sound: [440, 659.25, 'sine', 0.42],
  comms: [698.46, 523.25, 'sine', 0.3],
  backup: [261.63, 196, 'triangle', 0.26],
  kernel: [146.83, 220, 'sine', 0.34],
  terminal: [185, 110, 'sawtooth', 0.22],
})

export function createRoomAcoustics() {
  let ctx = null
  let enabled = false

  function ensureContext() {
    if (!enabled) return null
    const AC = globalThis.AudioContext || globalThis.webkitAudioContext
    if (!AC) return null
    try {
      if (!ctx) ctx = new AC()
      if (ctx.state === 'suspended') ctx.resume?.().catch(() => {})
      return ctx
    } catch {
      return null
    }
  }

  return {
    get on() { return enabled },
    set on(v) { enabled = Boolean(v) },
    playCue(zoneId) {
      const ac = ensureContext()
      if (!ac) return false
      const [f0, f1, type, dur] = ZONE_TONES[zoneId] ?? [440, 554.37, 'sine', 0.24]
      try {
        const now = ac.currentTime
        const osc = ac.createOscillator()
        const gain = ac.createGain()
        osc.type = type
        osc.frequency.setValueAtTime(f0, now)
        osc.frequency.exponentialRampToValueAtTime(Math.max(40, f1), now + dur)
        gain.gain.setValueAtTime(0.0001, now)
        gain.gain.linearRampToValueAtTime(0.045, now + 0.025)
        gain.gain.exponentialRampToValueAtTime(0.0001, now + dur)
        osc.connect(gain)
        gain.connect(ac.destination)
        osc.start(now)
        osc.stop(now + dur + 0.02)
        return true
      } catch {
        return false
      }
    },
    dispose() {
      try { ctx?.close?.() } catch { /* ignore */ }
      ctx = null
    },
  }
}
