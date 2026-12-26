// Pure 2D Canvas fallback stage for World Tree when WebGL2 is unavailable.
// Zero WebGL2 dependency; accepts an optional THREE namespace for PerspectiveCamera/Color parity.

import {THEMES, normalizeTheme} from './themes.js'

const STATUS_COLOUR = {
  queued: '#7d6f9c',
  running: '#ffc27a',
  done: '#6ff0da',
  failed: '#ff5d7c',
  cancelled: '#4c4460',
}

export function createFallback2DStage({canvas, onFrame, onLost: _onLost, THREE}) {
  const ctx = canvas?.getContext?.('2d') ?? null
  const shared = {
    uTime: {value: 0},
    uDomain: {value: 0},
    uDomainColor: {value: new THREE.Color('#9f7bff')},
  }
  const camera = new THREE.PerspectiveCamera(55, 1, 0.08, 700)
  const post = {
    depth: null,
    look: {uWarp: {value: 0}, uFlash: {value: 0}, uSlow: {value: 0}},
    setLook() { return {id: 'ascii', amt: 1, size: 1} },
    getLook() { return {id: 'ascii', amt: 1, size: 1} },
    resize() {},
    render() {},
  }

  let ratio = Math.min((globalThis.devicePixelRatio || 1), 1.5)
  let width = 800, height = 600
  let handle = 0, running = false, yielded = false, tier = 'full', last = 0, fps = 20, frozen = false, userStill = false, pressureFreeze = false
  let snap = {level: 'tree', realmGod: null, gods: [], jobs: [], room: null, player: null, yaw: 0, telemetry: null, mode: null, frozen: false, theme: 'arcane'}
  let treeHitboxes = []
  let realmHitboxes = []
  let onResize = null

  function size() {
    const iw = Math.max(2, Number(globalThis.innerWidth) || width || 800)
    const ih = Math.max(2, Number(globalThis.innerHeight) || height || 600)
    width = iw; height = ih
    const w = Math.max(2, Math.round(iw * ratio)), h = Math.max(2, Math.round(ih * ratio))
    if (canvas) { canvas.width = w; canvas.height = h }
    camera.aspect = w / h
    camera.updateProjectionMatrix()
    post.resize(w, h, ratio)
  }

  function drawHeader(g) {
    g.save()
    const note = frozen || snap.frozen ? '2D view (WebGL2 unavailable) · memory pressure' : '2D view (WebGL2 unavailable)'
    g.font = '600 13px monospace'
    const tw = g.measureText ? g.measureText(note).width : note.length * 7.5
    g.fillStyle = 'rgba(12, 16, 48, 0.82)'
    g.fillRect(14, 56, tw + 20, 26)
    g.fillStyle = '#fbf1e4'
    g.textBaseline = 'middle'
    g.textAlign = 'left'
    g.fillText(note, 24, 69)
    g.restore()
  }

  function drawTree(g) {
    const gods = Array.isArray(snap.gods) ? snap.gods : []
    const cx = width / 2, cy = height / 2 + 18
    const maxR = Math.max(120, Math.min(width, height) * 0.34)
    treeHitboxes = []
    realmHitboxes = []

    const rings = [
      {frac: 0.32, phase: -Math.PI / 2, items: gods.slice(0, 2)},
      {frac: 0.66, phase: -Math.PI / 2 + 0.15, items: gods.slice(2, 12)},
      {frac: 1.0, phase: -Math.PI / 2 + 0.28, items: gods.slice(12)},
    ]

    g.save()
    const hud = THEMES[normalizeTheme(snap.theme)].hud
    g.strokeStyle = hud.ring
    g.lineWidth = 1.5
    for (const ring of rings) {
      g.beginPath()
      g.arc(cx, cy, maxR * ring.frac, 0, Math.PI * 2)
      g.stroke()
    }
    for (const ring of rings) {
      const n = ring.items.length
      if (!n) continue
      ring.items.forEach((god, idx) => {
        const angle = ring.phase + (idx / n) * Math.PI * 2
        const gx = cx + Math.cos(angle) * maxR * ring.frac
        const gy = cy + Math.sin(angle) * maxR * ring.frac
        const r = god.working ? 23 : 19
        treeHitboxes.push({god: god.id, x: gx, y: gy, r: r + 6})

        g.beginPath()
        g.moveTo(cx, cy)
        g.lineTo(gx, gy)
        g.strokeStyle = god.working ? god.colour : 'rgba(180, 164, 232, 0.22)'
        g.lineWidth = god.working ? 2.5 : 1
        g.stroke()

        g.beginPath()
        g.arc(gx, gy, r, 0, Math.PI * 2)
        g.fillStyle = hud.nodeFill
        g.fill()
        g.lineWidth = god.working ? 4 : god.busy ? 2.5 : 1.5
        g.strokeStyle = god.colour || '#9f7bff'
        g.stroke()

        g.fillStyle = '#fbf1e4'
        g.font = '700 11px monospace'
        g.textAlign = 'center'
        g.textBaseline = 'middle'
        g.fillText(String(god.name || god.id), gx, gy)
      })
    }
    g.restore()
  }

  function drawRealm(g) {
    treeHitboxes = []
    realmHitboxes = []
    const realmGod = snap.realmGod
    const jobs = Array.isArray(snap.jobs) ? snap.jobs.filter(j => !realmGod || j.god === realmGod).slice(0, 10) : []
    g.save()
    g.fillStyle = '#fbf1e4'
    g.font = '700 18px monospace'
    g.textAlign = 'left'
    g.textBaseline = 'top'
    g.fillText(`Realm: ${realmGod ?? 'all'} (${jobs.length} shown)`, 24, 100)

    const cardW = Math.min(340, Math.max(180, width - 48))
    const cardH = 58
    jobs.forEach((j, i) => {
      const col = width > 780 ? i % 2 : 0
      const row = width > 780 ? Math.floor(i / 2) : i
      const x = 24 + col * (cardW + 18)
      const y = 136 + row * 72
      realmHitboxes.push({job: j, x, y, w: cardW, h: cardH})
      g.fillStyle = 'rgba(21, 10, 40, 0.9)'
      g.fillRect(x, y, cardW, cardH)
      g.strokeStyle = STATUS_COLOUR[j.state] || '#7d6f9c'
      g.lineWidth = 2
      g.strokeRect(x, y, cardW, cardH)

      g.fillStyle = '#fbf1e4'
      g.font = '700 13px monospace'
      g.fillText(String(j.title || j.id).slice(0, 32), x + 12, y + 10)
      g.fillStyle = STATUS_COLOUR[j.state] || '#fbf1e4'
      g.font = '600 11px monospace'
      const pct = Math.round(Math.max(0, Math.min(1, Number(j.progress) || 0)) * 100)
      g.fillText(`${j.state} · ${pct}%`, x + 12, y + 32)
      g.fillStyle = 'rgba(255,255,255,0.14)'
      g.fillRect(x + 12, y + 48, cardW - 24, 4)
      g.fillStyle = STATUS_COLOUR[j.state] || '#6ff0da'
      g.fillRect(x + 12, y + 48, (cardW - 24) * Math.max(0, Math.min(1, Number(j.progress) || 0)), 4)
    })
    g.restore()
  }

  function drawBase(g) {
    treeHitboxes = []
    realmHitboxes = []
    const side = Math.max(128, Math.min(width - 48, height - 160, 448))
    const cell = side / 64
    const ox = Math.round((width - side) / 2)
    const oy = Math.round(96 + (height - 120 - side) / 2)

    g.save()
    g.fillStyle = 'rgba(15, 18, 46, 0.92)'
    g.fillRect(ox, oy, side, side)
    g.strokeStyle = 'rgba(159, 123, 255, 0.5)'
    g.lineWidth = 1.5
    g.strokeRect(ox, oy, side, side)

    const blocks = snap.room?.blocks
    if (blocks && blocks.length >= 64 * 64 * 5) {
      g.fillStyle = '#5a5aa8'
      for (let z = 0; z < 64; z++) {
        for (let x = 0; x < 64; x++) {
          if (blocks[(4 * 64 + z) * 64 + x]) {
            g.fillRect(ox + x * cell, oy + z * cell, Math.max(1, cell), Math.max(1, cell))
          }
        }
      }
    }
    const portals = snap.room?.lists?.temples ?? []
    g.fillStyle = '#ffc27a'
    for (const t of portals) {
      g.fillRect(ox + t.x * cell - 2, oy + t.z * cell - 2, Math.max(4, cell + 2), Math.max(4, cell + 2))
    }
    if (snap.player) {
      const px = ox + Math.max(0, Math.min(64, snap.player.x)) * cell
      const py = oy + Math.max(0, Math.min(64, snap.player.z)) * cell
      g.beginPath()
      g.arc(px, py, 5, 0, Math.PI * 2)
      g.fillStyle = '#6ff0da'
      g.fill()
      const yaw = Number(snap.yaw) || 0
      g.beginPath()
      g.moveTo(px, py)
      g.lineTo(px - Math.sin(yaw) * 14, py - Math.cos(yaw) * 14)
      g.strokeStyle = '#fbf1e4'
      g.lineWidth = 2
      g.stroke()
    }
    g.restore()
  }

  function draw() {
    if (!ctx) return
    const grad = ctx.createLinearGradient(0, 0, 0, height)
    const hud = THEMES[normalizeTheme(snap.theme)].hud
    grad.addColorStop(0, hud.bgTop)
    grad.addColorStop(1, hud.bgBottom)
    ctx.save()
    ctx.setTransform(ratio, 0, 0, ratio, 0, 0)
    ctx.fillStyle = grad
    ctx.fillRect(0, 0, width, height)
    if (snap.level === 'realm') drawRealm(ctx)
    else if (snap.level === 'base') drawBase(ctx)
    else drawTree(ctx)
    drawHeader(ctx)
    ctx.restore()
  }

  function tick(now) {
    if (!running) return
    if (typeof globalThis.requestAnimationFrame === 'function') {
      handle = globalThis.requestAnimationFrame(tick)
    }
    if (globalThis.document?.hidden) return
    const elapsed = last ? (now - last) / 1000 : 0.05
    if (last && elapsed < 0.05) return // cap 2D redraw cadence at ~20 fps
    const dt = Math.min(0.1, Math.max(0.001, elapsed))
    last = now
    fps += (1 / dt - fps) * 0.1
    shared.uTime.value += Math.min(dt, 0.05)
    onFrame?.(Math.min(dt, 0.05))
    draw()
  }

  if (typeof globalThis.addEventListener === 'function') {
    onResize = () => size()
    globalThis.addEventListener('resize', onResize)
  }
  size()

  return {
    renderer: null,
    camera,
    post,
    shared,
    lean: true,
    is2D: true,
    mode: '2d',
    draw,
    resize: size,
    settle() {},
    light() {},
    show() {},
    set titans(_t) {},
    freeze(on) { pressureFreeze = Boolean(on); frozen = userStill || pressureFreeze },
    pause() {
      running = false
      if (handle && typeof globalThis.cancelAnimationFrame === 'function') {
        globalThis.cancelAnimationFrame(handle)
        handle = 0
      }
    },
    yield() {
      if (yielded) return false
      yielded = true
      tier = 'headless'
      running = false
      if (handle && typeof globalThis.cancelAnimationFrame === 'function') {
        globalThis.cancelAnimationFrame(handle)
        handle = 0
      }
      return true
    },
    resume() {
      yielded = false
      tier = userStill ? 'still' : 'full'
      frozen = userStill || pressureFreeze
      if (!running) {
        running = true
        last = globalThis.performance?.now?.() ?? 0
        draw()
        if (typeof globalThis.requestAnimationFrame === 'function') {
          handle = globalThis.requestAnimationFrame(tick)
        }
      }
      return Promise.resolve(true)
    },
    setTier(next) {
      if (next === 'headless') {
        yielded = true; tier = 'headless'; running = false
        if (handle && typeof globalThis.cancelAnimationFrame === 'function') {
          globalThis.cancelAnimationFrame(handle); handle = 0
        }
        return Promise.resolve(false)
      }
      if (next !== 'still' && next !== 'full') {
        throw new Error(`Invalid compute tier: ${String(next)}`)
      }
      userStill = next === 'still'
      frozen = userStill || pressureFreeze
      yielded = false
      tier = next
      if (!running) {
        running = true
        last = globalThis.performance?.now?.() ?? 0
        draw()
        if (typeof globalThis.requestAnimationFrame === 'function') {
          handle = globalThis.requestAnimationFrame(tick)
        }
      }
      return Promise.resolve(true)
    },
    set2dSnapshot(next) { if (next && typeof next === 'object') snap = {...snap, ...next} },
    getTreeHitboxes() { return treeHitboxes.map(h => ({...h})) },
    pick2d(clientX, clientY) {
      if (snap.level !== 'tree') return null
      const rect = canvas?.getBoundingClientRect?.() ?? {left: 0, top: 0}
      const x = clientX - rect.left
      const y = clientY - rect.top
      for (const h of treeHitboxes) {
        if (Math.hypot(x - h.x, y - h.y) <= h.r) return h.god
      }
      return null
    },
    pick2dRealm(clientX, clientY) {
      if (snap.level !== 'realm') return null
      const rect = canvas?.getBoundingClientRect?.() ?? {left: 0, top: 0}
      const x = clientX - rect.left
      const y = clientY - rect.top
      for (const h of realmHitboxes) {
        if (x >= h.x && x <= h.x + h.w && y >= h.y && y <= h.y + h.h) return h.job
      }
      return null
    },
    start() {
      running = true
      last = globalThis.performance?.now?.() ?? 0
      draw()
      if (typeof globalThis.requestAnimationFrame === 'function') {
        handle = globalThis.requestAnimationFrame(tick)
      }
    },
    stop() {
      running = false
      if (handle && typeof globalThis.cancelAnimationFrame === 'function') globalThis.cancelAnimationFrame(handle)
      if (onResize && typeof globalThis.removeEventListener === 'function') {
        globalThis.removeEventListener('resize', onResize)
        onResize = null
      }
    },
    get running() { return running },
    get yielded() { return yielded },
    get tier() { return tier },
    get back() { return Promise.resolve(running) },
    get fps() { return fps },
    get ratio() { return ratio },
  }
}
