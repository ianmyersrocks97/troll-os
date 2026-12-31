// Pure WebGL2 context lifecycle controller (Arena yield/resume pattern ported to World Tree).
// Zero Three.js or DOM global dependencies so Node unit tests exercise it directly.

export function attachStageLifecycle({
  canvas,
  gl,
  renderer,
  resize,
  frame,
  onLost,
  onLightPlace,
  canStart = () => true,
  raf = (cb) => globalThis.requestAnimationFrame(cb),
  caf = (id) => globalThis.cancelAnimationFrame(id),
  now = () => globalThis.performance.now(),
  setTimer = (cb, ms) => globalThis.setTimeout(cb, ms),
  clearTimer = (id) => globalThis.clearTimeout(id),
  restoreTimeoutMs = 8000,
}) {
  const places = new Set()
  let handle = 0
  let running = false
  let wantOff = false
  let given = false
  let stale = false
  let wake = null
  let gone = null
  let back = null
  let last = 0
  let activeTier = 'full'
  let desiredTier = 'full'
  let userStill = false
  let pressureFreeze = false
  let allowStart = typeof canStart === 'function' ? canStart : () => true

  function syncShadowAutoUpdate() {
    if (renderer.shadowMap) renderer.shadowMap.autoUpdate = !(userStill || pressureFreeze)
  }

  function clearPlaceEnvs({dispose = false} = {}) {
    for (const p of places) {
      if (dispose) p?.envTarget?.dispose?.()
      if (p) {
        p.envTarget = null
        if (p.scene) p.scene.environment = null
      }
    }
  }

  function loop(ts) {
    if (!running) return
    handle = raf(loop)
    frame(ts, last)
    last = ts
  }

  const api = {
    trackPlace(place) {
      if (place) places.add(place)
    },
    setCanStart(fn) {
      allowStart = typeof fn === 'function' ? fn : () => true
    },
    start() {
      if (running || wantOff || gl.isContextLost() || !allowStart()) return false
      running = true
      last = now()
      handle = raf(loop)
      return true
    },
    pause() {
      running = false
      if (handle) {
        caf(handle)
        handle = 0
      }
    },
    /** Release the WebGL2 context so workstation compute can reclaim GPU resources. */
    yield() {
      wantOff = true
      activeTier = 'headless'
      api.pause()
      if (given || gl.isContextLost()) return false
      if (typeof renderer.forceContextLoss !== 'function') return false
      clearPlaceEnvs({dispose: true})
      given = true
      let onGone = null
      gone = new Promise((done) => {
        onGone = () => setTimer(done, 0)
        canvas.addEventListener('webglcontextlost', onGone, {once: true})
      })
      renderer.forceContextLoss()
      if (!gl.isContextLost()) {
        if (onGone) canvas.removeEventListener?.('webglcontextlost', onGone)
        stale = true
        given = false
        gone = null
        return false
      }
      return true
    },
    /** Single-flight restore after yield(). False if still lost or yielded again meanwhile. */
    resume() {
      if (!allowStart()) return Promise.resolve(false)
      wantOff = false
      return (back ??= (async () => {
        if (gl.isContextLost() || given) {
          if (gone) {
            let goneTimer = 0
            await Promise.race([
              gone,
              new Promise((done) => { goneTimer = setTimer(done, restoreTimeoutMs) }),
            ])
            if (goneTimer) clearTimer(goneTimer)
          }
          if (gl.isContextLost()) {
            let timerId = 0
            await Promise.race([
              new Promise((done) => {
                wake = done
                if (given && typeof renderer.forceContextRestore === 'function') {
                  renderer.forceContextRestore()
                }
              }),
              new Promise((done) => {
                timerId = setTimer(done, restoreTimeoutMs)
              }),
            ])
            if (timerId) clearTimer(timerId)
            wake = null
            if (gl.isContextLost()) return false
          }
        }
        given = false
        gone = null
        if (wantOff || !allowStart()) {
          stale = true
          api.yield()
          return false
        }
        if (stale) {
          for (const p of places) onLightPlace?.(p)
          if (renderer.shadowMap) renderer.shadowMap.needsUpdate = true
          stale = false
        }
        activeTier = desiredTier === 'still' ? 'still' : 'full'
        syncShadowAutoUpdate()
        resize()
        api.start()
        return running
      })().finally(() => {
        back = null
      }))
    },
    setPressureFreeze(on) {
      pressureFreeze = Boolean(on)
      syncShadowAutoUpdate()
    },
    setTier(next) {
      if (next === 'headless') {
        api.yield()
        return Promise.resolve(false)
      }
      if (next !== 'still' && next !== 'full') {
        throw new Error(`Invalid compute tier: ${String(next)}`)
      }
      desiredTier = next
      userStill = next === 'still'
      syncShadowAutoUpdate()
      activeTier = wantOff || gl.isContextLost() || !allowStart() ? activeTier : next
      return api.resume()
    },
    get running() { return running },
    get yielded() { return wantOff },
    get contextLost() { return gl.isContextLost() },
    get tier() { return activeTier },
    get back() { return back ?? Promise.resolve(running) },
  }

  canvas.addEventListener('webglcontextlost', (e) => {
    e?.preventDefault?.()
    stale = true
    clearPlaceEnvs({dispose: false})
    const voluntary = given
    api.pause()
    onLost?.(true, {voluntary})
  })
  canvas.addEventListener('webglcontextrestored', () => {
    if (wake) {
      const done = wake
      wake = null
      done()
    } else if (wantOff) {
      stale = true
      given = false
      gone = null
      api.yield()
    } else {
      api.resume().then((ok) => {
        if (ok) onLost?.(false, {voluntary: false})
      })
    }
  })

  return api
}
