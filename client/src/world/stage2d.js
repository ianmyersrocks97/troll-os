// Pure 2D / 2.5D Canvas fallback stage for World Tree when WebGL2 is unavailable (or ?cpu=1).
// Zero WebGL2 dependency; accepts an optional THREE namespace for PerspectiveCamera/Color parity.

import {normalizeTheme} from './themes.js'
import {worldStyle, filterPixels} from '../../../scaffold/interface/genesis/genie/pantheon-world.mjs'
import {createScreenRippleOverlay} from '../../../scaffold/interface/genesis/genie/style-ripple.mjs'
import {normalizeViewMode, cycleViewMode as nextViewMode, VIEW_LABELS, renderFp25D, renderFp2D, renderTopDown, stepGridMove, pickCenterEntity, fp2dBaseY, effectiveViewYaw} from './fp25d-renderer.js'
import {spriteHasActionMotion, steppedFrame, SPRITE_CADENCE} from './fp25d-sprites.js'

const STATUS_COLOUR = {
  queued: '#7d6f9c',
  running: '#ffc27a',
  done: '#6ff0da',
  failed: '#ff5d7c',
  cancelled: '#4c4460',
}

const INK = '#fbf1e4', FONT = '700 12px Glyph,ui-monospace,monospace'
const LOOK = {
  arcane: {back: '#0b0a20', dim: '#5d5890', leaves: ['#1f5a4a', '#2f8a62', '#4fc08a'], wood: '#8f6a9c'},
  steampunk: {back: '#1b1410', dim: '#7a6450', leaves: ['#6a4426', '#96622f', '#cc9048'], wood: '#8a6a4a'},
}

export function createFallback2DStage({canvas, onFrame, onLost: _onLost, THREE, initialViewMode = 'fp25d'}) {
  const ctx = canvas?.getContext?.('2d') ?? null
  const shared = {
    uTime: {value: 0},
    uDomain: {value: 0},
    uDomainColor: {value: new THREE.Color('#9f7bff')},
  }
  const camera = new THREE.PerspectiveCamera(55, 1, 0.08, 700)
  let style = null
  const post = {
    depth: null,
    look: {uWarp: {value: 0}, uFlash: {value: 0}, uSlow: {value: 0}},
    setLook({id, calm = false} = {}) {
      const next = worldStyle(id)
      if (next !== style) {
        // The finished frame lies over the canvas until the wave has passed, and the stage goes on drawing below it.
        if (running && redrawCount && canvas?.ownerDocument) createScreenRippleOverlay({doc: canvas.ownerDocument}).trigger({
          fromId: style?.id ?? 'default', toId: next?.id ?? 'default', source: canvas, filter: canvas.style.filter, calm: calm || frozen})
        style = next
        dirty = true
        if (canvas?.style) canvas.style.filter = style?.uniforms.filter ? '' : style?.cssFilter ?? ''
      }
      return post.getLook()
    },
    getLook() { return {id: style?.id ?? 'ascii', amt: 1, size: 1} },
    resize() {},
    render() {},
  }

  let ratio = Math.min((globalThis.devicePixelRatio || 1), 1.5)
  let width = 800, height = 600
  let handle = 0, running = false, yielded = false, tier = 'full', last = 0, fps = 20, frozen = false, userStill = false, pressureFreeze = false
  let viewMode = normalizeViewMode(initialViewMode)
  let action = 'idle', actionTimer = 0, actionHold = false
  let dirty = true, redrawCount = 0, sleeping = false, lastAnimBeat = -1, lastPoseKey = ''
  let fpMeta = {viewMode, visibleEntities: 0, targetEntity: null, zBufCols: 0}
  let fpDrawnIds = null
  let snap = {level: 'tree', realmGod: null, gods: [], jobs: [], room: null, player: null, yaw: 0, pitch: 0, bots: [], foes: [], telemetry: null, mode: null, frozen: false, theme: 'arcane'}
  let treeHitboxes = []
  let realmHitboxes = []
  let viewToggleBox = null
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
    dirty = true
  }

  let cw = 7, ch = 14, cols = 1, rows = 1, cells = [], inks = []
  const noise = (x, y) => { const n = Math.sin(x * 127.1 + y * 311.7) * 43758.5453; return n - Math.floor(n) }
  function sheet(g) {
    g.font = FONT; g.textAlign = 'left'; g.textBaseline = 'top'
    cw = g.measureText('M').width || 7; ch = 14; cols = Math.ceil(width / cw); rows = Math.ceil(height / ch)
    cells = new Array(cols * rows).fill(' '); inks = new Array(cols * rows).fill('')
  }
  const put = (c, r, char, ink) => { if (c >= 0 && r >= 0 && c < cols && r < rows) { cells[r * cols + c] = char; inks[r * cols + c] = ink } }
  const write = (c, r, text, ink) => [...String(text)].forEach((char, i) => put(c + i, r, char, ink))
  function box(c, r, w, lines, ink, inkOf = () => INK) {
    write(c, r, '+' + '-'.repeat(w - 2) + '+', ink); write(c, r + lines.length + 1, '+' + '-'.repeat(w - 2) + '+', ink)
    lines.forEach((l, i) => { write(c, r + 1 + i, '|' + ' '.repeat(w - 2) + '|', ink); write(c + 1, r + 1 + i, l.slice(0, w - 2), inkOf(i)) })
  }
  function branch(c0, r0, c1, r1, ink) {
    const n = Math.max(Math.abs(c1 - c0), Math.abs(r1 - r0), 1), flat = Math.abs(r1 - r0) / Math.max(1, Math.abs(c1 - c0)), char = flat < .3 ? '_' : flat > 3 ? '|' : (c1 - c0) * (r1 - r0) > 0 ? '\\' : '/'
    for (let i = 0; i <= n; i++) put(Math.round(c0 + (c1 - c0) * i / n), Math.round(r0 + (r1 - r0) * i / n), char, ink)
  }
  function print(g) {
    for (let r = 0; r < rows; r++) for (let c = 0; c < cols;) {
      const ink = inks[r * cols + c]; let e = c + 1
      while (e < cols && inks[r * cols + e] === ink) e++
      if (ink) { g.fillStyle = ink; g.fillText(cells.slice(r * cols + c, r * cols + e).join(''), c * cw, r * ch) }
      c = e
    }
  }
  function stars(to, ink) { for (let r = 0; r < to; r++) for (let c = 0; c < cols; c++) { const n = noise(c, r); if (n > .985) put(c, r, n > .996 ? '*' : '.', ink) } }
  const look = () => LOOK[normalizeTheme(snap.theme)]
  const sheetApi = {get cols() { return cols }, get rows() { return rows }, put, write, box, stars}

  function drawHeader() {
    const tag = frozen || snap.frozen
      ? '[ CPU view: memory pressure ]'
      : snap.level === 'base'
        ? `[ ${VIEW_LABELS[viewMode]} · O view · WASD/Arrows · E/Q ]`
        : '[ 2D view: this browser gives no 3D ]'
    write(2, 1, tag, look().dim)
    viewToggleBox = null
    if (snap.level === 'base') {
      const btn = `[ ${VIEW_LABELS[viewMode]} ]`, bc = Math.max(tag.length + 4, cols - btn.length - 2)
      write(bc, 1, btn, '#6ff0da')
      viewToggleBox = {x: bc * cw, y: ch, w: btn.length * cw, h: ch * 1.4}
    }
  }

  function drawTree() {
    const gods = Array.isArray(snap.gods) ? snap.gods : [], ink = look(), beat = Math.floor(shared.uTime.value * 2)
    treeHitboxes = []; realmHitboxes = []; viewToggleBox = null
    const per = Math.max(3, Math.min(6, Math.floor(width / 92))), lines = Math.ceil(gods.length / per) || 1, ground = rows - Math.max(4, Math.min(10, Math.round(rows * .17))), top = 4, step = (ground - top - 1) / lines
    const mid = Math.floor(cols / 2), wide = Math.min(cols / per, 21), narrow = wide < 14, crown = [mid, (top + ground - 3) / 2, wide * per / 2 + 2, (ground - top) / 2 + 1]
    stars(ground, ink.dim)
    for (let r = 2; r < ground; r++) for (let c = 0; c < cols; c++) {
      const d = Math.hypot((c - crown[0]) / crown[2], (r - crown[1]) / crown[3]) + (noise(c >> 2, r >> 1) - .5) * .28, n = noise(c + (noise(r, c) > .9 ? beat : 0), r)
      if (d < 1 && n > .3) put(c, r, '&%@#*8'[Math.floor(n * 6)], ink.leaves[n > .86 ? 2 : n > .55 ? 1 : 0])
    }
    for (let r = Math.round(top + step); r < ground; r++) { const half = 2 + Math.round(Math.max(0, r - ground + 5) ** 1.5 * .5); for (let c = -half; c <= half; c++) put(mid + c, r, c === -half ? '/' : c === half ? '\\' : '|:|!'[(c + r + 40) % 4], ink.wood) }
    for (let c = 0; c < cols; c++) for (let r = ground; r < rows; r++) put(c, r, r === ground ? '=' : noise(c, r) > .8 ? '~' : noise(c, r) > .5 ? '.' : ' ', ink.dim)
    const spots = gods.map((god, i) => { const line = Math.floor(i / per), n = Math.min(per, gods.length - line * per); return {god, c: Math.round(cols / 2 + (i % per - (n - 1) / 2) * wide), r: Math.round(top + (line + .5) * step)} })
    for (const {god, c, r} of spots) branch(mid, Math.min(ground - 1, r + 3), c, r + 1, god.working ? god.colour : ink.wood)
    for (const {god, c, r} of spots) {
      const name = String(god.name || god.id), w = name.length + (narrow ? 2 : 4), mark = god.working ? '*+x+'[beat % 4] : ''
      box(c - (w >> 1), r - 1, w, [(narrow ? '' : mark || (god.busy ? '.' : ' ')) + name + (narrow ? '' : mark)], god.colour || '#9f7bff')
      treeHitboxes.push({god: god.id, x: (c - (w >> 1) + w / 2) * cw, y: (r + .5) * ch, r: 22, w: w * cw})
    }
  }

  function drawRealm() {
    treeHitboxes = []; realmHitboxes = []; viewToggleBox = null
    const realmGod = snap.realmGod, ink = look(), all = Array.isArray(snap.jobs) ? snap.jobs.filter(j => !realmGod || j.god === realmGod) : [], jobs = all.slice(0, 10), floor = rows - 5
    stars(floor, ink.dim)
    for (const c of [...new Set([0, 4, cols - 5, cols - 1].map(Math.floor))]) for (let r = 5; r < floor; r++) for (let i = -1; i < 2; i++) put(c + i, r, r === 5 ? 'T' : i ? '|' : ':', ink.wood)
    for (let r = floor; r < rows; r++) for (let c = 0; c < cols; c++) put(c, r, (c + r * 3) % 8 ? '_' : '/', ink.dim)
    write(Math.ceil(24 / cw), 7, `== ${realmGod ?? 'all'} == ${jobs.length < all.length ? `${jobs.length} of ${all.length}` : all.length} job${all.length === 1 ? '' : 's'} ==`, INK)
    if (!jobs.length) write(Math.ceil(24 / cw), 9, 'Nothing to do here right now.', ink.dim)
    const cardW = Math.min(340, Math.max(180, width - 48)), cardH = 58, w = Math.floor(cardW / cw)
    jobs.forEach((j, i) => {
      const two = width > 780, x = 24 + (two ? i % 2 : 0) * (cardW + 18), y = 136 + (two ? i >> 1 : i) * 72, tint = STATUS_COLOUR[j.state] || '#7d6f9c', hasProg = typeof j.progress === 'number' && Number.isFinite(j.progress), part = hasProg ? Math.max(0, Math.min(1, j.progress)) : 0, n = Math.max(4, w - 20)
      realmHitboxes.push({job: j, x, y, w: cardW, h: cardH})
      box(Math.round(x / cw), Math.round(y / ch), w, [' ' + String(j.title || j.id), hasProg ? ` [${'#'.repeat(Math.round(part * n)).padEnd(n, '.')}] ${Math.round(part * 100)}% ${j.state}` : ` [--] ${j.state}`], tint, k => k ? tint : INK)
    })
  }

  function drawBase() {
    treeHitboxes = []; realmHitboxes = []
    const reduced = Boolean(frozen || snap.frozen || userStill)
    const renderState = {timeSec: shared.uTime.value, action, actionTimer, reduced}
    const res = viewMode === 'topdown' ? renderTopDown(sheetApi, snap, {cols, rows, width, height, cw, ch})
      : viewMode === 'fp2d' ? renderFp2D(sheetApi, snap, renderState)
        : renderFp25D(sheetApi, snap, renderState)
    fpDrawnIds = res.drawnIds instanceof Set ? res.drawnIds : null
    fpMeta = {viewMode: res.viewMode, visibleEntities: res.visibleEntities, targetEntity: res.targetEntity, zBufCols: res.zBufCols, centerBlock: res.centerBlock ?? null}
  }

  function draw() {
    dirty = false
    sleeping = false
    if (!ctx) return
    redrawCount++
    ctx.save()
    ctx.setTransform(ratio, 0, 0, ratio, 0, 0)
    ctx.fillStyle = look().back
    ctx.fillRect(0, 0, width, height)
    sheet(ctx)
    if (snap.level === 'realm') drawRealm()
    else if (snap.level === 'base') drawBase()
    else drawTree()
    drawHeader()
    print(ctx)
    ctx.restore()
    if (style?.uniforms.filter && ctx.getImageData) {
      const pixels = ctx.getImageData(0, 0, canvas.width, canvas.height)
      filterPixels(pixels, style.uniforms.filter)
      ctx.putImageData(pixels, 0, 0)
    }
  }

  function poseSignature(s = snap) {
    const p = s.player
    const bots = (s.bots ?? []).map(b => {
      const pos = b.root?.position ?? b
      return `${b.id}:${b.state}:${b.moving ? 1 : 0}:${Number(pos?.x || 0).toFixed(2)}:${Number(pos?.z || 0).toFixed(2)}:${b.job ? Number(b.job.progress || 0).toFixed(2) : ''}`
    }).join(',')
    const foes = (s.foes ?? []).map(f => `${f.id || ''}:${f.hp ?? ''}:${Number(f.x ?? f.spot?.x ?? 0).toFixed(2)}:${Number(f.z ?? f.spot?.z ?? 0).toFixed(2)}`).join(',')
    const jobs = (s.jobs ?? []).map(j => `${j.id}:${j.state}:${Number(j.progress || 0).toFixed(2)}`).join(',')
    const gods = (s.gods ?? []).map(g => `${g.id}:${g.working ? 1 : 0}:${g.busy ? 1 : 0}`).join(',')
    return [s.level, viewMode, s.theme, s.realmGod || '', s.frozen ? 1 : 0, s.isNight ? 1 : 0, action, actionTimer > 0 ? 1 : 0,
      p && Number.isFinite(p.x) ? `${Math.floor(p.x)}:${p.x.toFixed(2)}` : '', p && Number.isFinite(p.y) ? `${fp2dBaseY(p)}:${p.y.toFixed(2)}` : '', p && Number.isFinite(p.z) ? `${Math.floor(p.z)}:${p.z.toFixed(2)}` : '',
      `${effectiveViewYaw(s.yaw, viewMode).toFixed(4)}:${(Number(s.yaw) || 0).toFixed(2)}`, (Number(s.pitch) || 0).toFixed(2),
      s.room?.rev ?? 0, s.room?.lists?.things?.length ?? 0, s.room?.lists?.temples?.length ?? 0, s.room?.lists?.pins?.length ?? 0,
      gods, jobs, bots, foes].join('|')
  }

  function tick(now) {
    if (!running) return
    if (typeof globalThis.requestAnimationFrame === 'function') handle = globalThis.requestAnimationFrame(tick)
    if (globalThis.document?.hidden) return
    const elapsed = last ? (now - last) / 1000 : 0.05
    if (last && elapsed < 0.05) return
    const dt = Math.min(0.1, Math.max(0.001, elapsed))
    last = now
    fps += (1 / dt - fps) * 0.1
    if (actionTimer > 0) { actionTimer = Math.max(0, actionTimer - dt); dirty = true; if (actionTimer === 0 && !actionHold) action = 'idle' }
    if (!frozen && !userStill) shared.uTime.value += Math.min(dt, 0.05)
    onFrame?.(Math.min(dt, 0.05))
    const sig = poseSignature()
    const changed = dirty || sig !== lastPoseKey
    const activeEntities = snap.level === 'base' && ((snap.bots ?? []).some(b => b.state === 'WORK' || b.state === 'FETCH' || b.state === 'DEPOSIT' || b.moving) || (snap.foes?.length ?? 0) > 0)
    const shouldAnimate = !frozen && !userStill && (snap.level !== 'base' || viewMode !== 'fp2d' || spriteHasActionMotion(action, activeEntities ? [{kind: 'foe'}] : []))
    const beat = Math.floor(shared.uTime.value * (action === 'idle' ? SPRITE_CADENCE.idle : SPRITE_CADENCE.hands))
    if (!changed && (!shouldAnimate || (snap.level === 'base' && beat === lastAnimBeat))) {
      sleeping = true
      return
    }
    lastPoseKey = sig
    lastAnimBeat = beat
    draw()
  }

  if (typeof globalThis.addEventListener === 'function') {
    onResize = () => size()
    globalThis.addEventListener('resize', onResize)
  }
  size()

  return {
    renderer: null, camera, post, shared, lean: true, is2D: true, mode: '2d',
    draw, resize: size, settle() {}, light() {}, show() {}, set titans(_t) {},
    get viewMode() { return viewMode },
    setViewMode(next) {
      const m = normalizeViewMode(next)
      if (m !== viewMode) { viewMode = m; dirty = true; if (running) draw() }
      return viewMode
    },
    cycleViewMode() { viewMode = nextViewMode(viewMode); dirty = true; if (running) draw(); return viewMode },
    stepGrid(dir, opts) {
      const res = stepGridMove(snap.room, snap.player, snap.yaw, dir, {worldBounds: snap.worldBounds ?? null, ...(opts || {})})
      snap = {...snap, player: {...(snap.player || {}), x: res.x, z: res.z}, yaw: res.yaw}
      if (res.moved || res.yaw !== snap.yaw) dirty = true
      return res
    },
    invalidate() { dirty = true },
    triggerAction(kind, {duration = 0.42, hold = false} = {}) {
      action = kind || 'idle'
      actionHold = Boolean(hold) && action !== 'idle'
      actionTimer = action === 'idle' || actionHold ? 0 : duration
      dirty = true
    },
    clearAction(kind) {
      if (!kind || action === kind) { action = 'idle'; actionHold = false; actionTimer = 0; dirty = true }
    },
    pickCenterEntity(opts = {}) {
      if (snap.level !== 'base') return null
      const allowedIds = (!dirty && fpMeta.viewMode === viewMode && fpDrawnIds) ? fpDrawnIds : null
      return pickCenterEntity(snap, {viewMode, allowedIds, ...opts})
    },
    getFpState() {
      return {
        ...fpMeta,
        stopMotionFrame: steppedFrame(shared.uTime.value, action === 'idle' ? SPRITE_CADENCE.idle : SPRITE_CADENCE.hands, 4, frozen || userStill),
        redrawCount,
        sleeping,
        action,
      }
    },
    freeze(on) { pressureFreeze = Boolean(on); frozen = userStill || pressureFreeze; dirty = true },
    pause() {
      running = false
      if (handle && typeof globalThis.cancelAnimationFrame === 'function') { globalThis.cancelAnimationFrame(handle); handle = 0 }
    },
    yield() {
      if (yielded) return false
      yielded = true; tier = 'headless'; running = false
      if (handle && typeof globalThis.cancelAnimationFrame === 'function') { globalThis.cancelAnimationFrame(handle); handle = 0 }
      return true
    },
    resume() {
      yielded = false; tier = userStill ? 'still' : 'full'; frozen = userStill || pressureFreeze
      if (!running) {
        running = true; last = globalThis.performance?.now?.() ?? 0; dirty = true; draw()
        if (typeof globalThis.requestAnimationFrame === 'function') handle = globalThis.requestAnimationFrame(tick)
      }
      return Promise.resolve(true)
    },
    setTier(next) {
      if (next === 'headless') {
        yielded = true; tier = 'headless'; running = false
        if (handle && typeof globalThis.cancelAnimationFrame === 'function') { globalThis.cancelAnimationFrame(handle); handle = 0 }
        return Promise.resolve(false)
      }
      if (next !== 'still' && next !== 'full') throw new Error(`Invalid compute tier: ${String(next)}`)
      userStill = next === 'still'; frozen = userStill || pressureFreeze; yielded = false; tier = next; dirty = true
      if (!running) {
        running = true; last = globalThis.performance?.now?.() ?? 0; draw()
        if (typeof globalThis.requestAnimationFrame === 'function') handle = globalThis.requestAnimationFrame(tick)
      }
      return Promise.resolve(true)
    },
    set2dSnapshot(next) {
      if (!next || typeof next !== 'object') return
      const before = poseSignature(snap)
      snap = {...snap, ...next}
      if (poseSignature(snap) !== before) dirty = true
    },
    getTreeHitboxes() { return treeHitboxes.map(h => ({...h})) },
    pick2d(clientX, clientY) {
      if (snap.level !== 'tree') return null
      const rect = canvas?.getBoundingClientRect?.() ?? {left: 0, top: 0}
      const x = clientX - rect.left, y = clientY - rect.top
      for (const h of treeHitboxes) {
        if (Math.abs(x - h.x) <= Math.max(h.r, h.w / 2) && Math.abs(y - h.y) <= h.r) return h.god
      }
      return null
    },
    pick2dRealm(clientX, clientY) {
      if (snap.level !== 'realm') return null
      const rect = canvas?.getBoundingClientRect?.() ?? {left: 0, top: 0}
      const x = clientX - rect.left, y = clientY - rect.top
      for (const h of realmHitboxes) {
        if (x >= h.x && x <= h.x + h.w && y >= h.y && y <= h.y + h.h) return h.job
      }
      return null
    },
    pick2dBase(clientX, clientY) {
      if (snap.level !== 'base') return null
      const rect = canvas?.getBoundingClientRect?.() ?? {left: 0, top: 0}
      const x = clientX - rect.left, y = clientY - rect.top
      if (viewToggleBox && x >= viewToggleBox.x && x <= viewToggleBox.x + viewToggleBox.w && y >= viewToggleBox.y && y <= viewToggleBox.y + viewToggleBox.h) {
        return {kind: 'toggleView'}
      }
      const allowedIds = (!dirty && fpMeta.viewMode === viewMode && fpDrawnIds) ? fpDrawnIds : null
      const ent = pickCenterEntity(snap, {viewMode, allowedIds})
      return ent ? {kind: 'entity', entity: ent} : null
    },
    start() {
      running = true; last = globalThis.performance?.now?.() ?? 0; dirty = true; draw()
      if (typeof globalThis.requestAnimationFrame === 'function') handle = globalThis.requestAnimationFrame(tick)
    },
    stop() {
      running = false
      if (handle && typeof globalThis.cancelAnimationFrame === 'function') globalThis.cancelAnimationFrame(handle)
      if (onResize && typeof globalThis.removeEventListener === 'function') { globalThis.removeEventListener('resize', onResize); onResize = null }
    },
    get running() { return running },
    get settled() { return true },
    setCanStart() {},
    get yielded() { return yielded },
    get tier() { return tier },
    get back() { return Promise.resolve(running) },
    get fps() { return fps },
    get ratio() { return ratio },
  }
}
