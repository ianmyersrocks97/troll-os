// Chrome-only D1 features stay behind a feature test. Kiosk engine: WebKitGTK 2.52.6.

export const KIOSK_ENGINE = Object.freeze({name: 'WebKitGTK', version: '2.52.6'})

export function featureTest(name, env = globalThis) {
  switch (name) {
    case 'long-animation-frame':
      return Array.isArray(env.PerformanceObserver?.supportedEntryTypes)
        && env.PerformanceObserver.supportedEntryTypes.includes('long-animation-frame')
    case 'scheduler.yield':
      return typeof env.scheduler?.yield === 'function'
    case 'webgpu':
      return !!env.navigator?.gpu
    case 'image/jxl':
      return false
    default:
      return false
  }
}

export function chromeOnly(name, env = globalThis) {
  return featureTest(name, env)
}
