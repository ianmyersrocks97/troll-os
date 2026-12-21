// In-page frame measurement. long-animation-frame is Chrome-only; WebKitGTK 2.52.6
// falls back after a feature test. No hard dependency on LoAF.

export function loafSupported(PO = globalThis.PerformanceObserver) {
  const types = PO?.supportedEntryTypes
  return Array.isArray(types) && types.includes('long-animation-frame')
}

export function startFrameHook({
  onSample,
  PO = globalThis.PerformanceObserver,
  raf = globalThis.requestAnimationFrame,
  now = () => (globalThis.performance?.now?.() ?? Date.now()),
} = {}) {
  const samples = []
  const emit = sample => {
    samples.push(sample)
    if (samples.length > 64) samples.shift()
    onSample?.(sample)
  }

  if (typeof PO === 'function' && loafSupported(PO)) {
    const obs = new PO(list => {
      for (const entry of list.getEntries()) {
        emit({kind: 'long-animation-frame', duration: entry.duration, start: entry.startTime})
      }
    })
    obs.observe({type: 'long-animation-frame', buffered: true})
    return {mode: 'long-animation-frame', samples, stop: () => obs.disconnect()}
  }

  if (typeof PO === 'function' && Array.isArray(PO.supportedEntryTypes) && PO.supportedEntryTypes.includes('longtask')) {
    const obs = new PO(list => {
      for (const entry of list.getEntries()) {
        emit({kind: 'longtask', duration: entry.duration, start: entry.startTime})
      }
    })
    obs.observe({type: 'longtask', buffered: true})
    return {mode: 'longtask', samples, stop: () => obs.disconnect()}
  }

  let last = now()
  let stopped = false
  let handle = 0
  const tick = t => {
    if (stopped) return
    const ts = typeof t === 'number' ? t : now()
    emit({kind: 'raf-fallback', duration: ts - last, start: last})
    last = ts
    if (typeof raf === 'function') handle = raf(tick)
  }
  if (typeof raf === 'function') handle = raf(tick)
  return {
    mode: 'raf-fallback',
    samples,
    stop() {
      stopped = true
      if (handle && typeof cancelAnimationFrame === 'function') cancelAnimationFrame(handle)
    },
  }
}
