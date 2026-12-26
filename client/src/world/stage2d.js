// Pure 2D Canvas fallback stage for World Tree when WebGL2 is unavailable. It is written in characters, like the 3D one.
// Zero WebGL2 dependency; accepts an optional THREE namespace for PerspectiveCamera/Color parity.

import {normalizeTheme} from './themes.js'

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

  // ---- everything is written, nothing is painted: the page is a sheet of characters
  let cw = 7, ch = 14, cols = 1, rows = 1, cells = [], inks = []
  const noise = (x, y) => { const n = Math.sin(x * 127.1 + y * 311.7) * 43758.5453; return n - Math.floor(n) }
  function sheet(g) {
    g.font = FONT; g.textAlign = 'left'; g.textBaseline = 'top'
    cw = g.measureText('M').width || 7; ch = 14; cols = Math.ceil(width / cw); rows = Math.ceil(height / ch)
    cells = new Array(cols * rows).fill(' '); inks = new Array(cols * rows).fill('')
  }
  const put = (c, r, char, ink) => { if (c >= 0 && r >= 0 && c < cols && r < rows) { cells[r * cols + c] = char; inks[r * cols + c] = ink } }
  const write = (c, r, text, ink) => [...String(text)].forEach((char, i) => put(c + i, r, char, ink))
  /** A framed box with lines of text; it wipes what lies under it. */
  function box(c, r, w, lines, ink, inkOf = () => INK) {
    write(c, r, '+' + '-'.repeat(w - 2) + '+', ink); write(c, r + lines.length + 1, '+' + '-'.repeat(w - 2) + '+', ink)
    lines.forEach((l, i) => { write(c, r + 1 + i, '|' + ' '.repeat(w - 2) + '|', ink); write(c + 1, r + 1 + i, l.slice(0, w - 2), inkOf(i)) })
  }
  function branch(c0, r0, c1, r1, ink) {
    const n = Math.max(Math.abs(c1 - c0), Math.abs(r1 - r0), 1), flat = Math.abs(r1 - r0) / Math.max(1, Math.abs(c1 - c0)), char = flat < .3 ? '_' : flat > 3 ? '|' : (c1 - c0) * (r1 - r0) > 0 ? '\\' : '/'
    for (let i = 0; i <= n; i++) put(Math.round(c0 + (c1 - c0) * i / n), Math.round(r0 + (r1 - r0) * i / n), char, ink)
  }
  /** Runs of one colour go out as one piece of text. */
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

  function drawHeader() {
    write(2, 1, frozen || snap.frozen ? '[ 2D view: memory pressure ]' : '[ 2D view: this browser gives no 3D ]', look().dim)
  }

  function drawTree() {
    const gods = Array.isArray(snap.gods) ? snap.gods : [], ink = look(), beat = Math.floor(shared.uTime.value * 2)
    treeHitboxes = []; realmHitboxes = []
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
    treeHitboxes = []; realmHitboxes = []
    const realmGod = snap.realmGod, ink = look(), all = Array.isArray(snap.jobs) ? snap.jobs.filter(j => !realmGod || j.god === realmGod) : [], jobs = all.slice(0, 10), floor = rows - 5
    stars(floor, ink.dim)
    // His temple: pillars at both sides, a floor.
    for (const c of [...new Set([0, 4, cols - 5, cols - 1].map(Math.floor))]) for (let r = 5; r < floor; r++) for (let i = -1; i < 2; i++) put(c + i, r, r === 5 ? 'T' : i ? '|' : ':', ink.wood)
    for (let r = floor; r < rows; r++) for (let c = 0; c < cols; c++) put(c, r, (c + r * 3) % 8 ? '_' : '/', ink.dim)
    write(Math.ceil(24 / cw), 7, `== ${realmGod ?? 'all'} == ${jobs.length < all.length ? `${jobs.length} of ${all.length}` : all.length} job${all.length === 1 ? '' : 's'} ==`, INK)
    if (!jobs.length) write(Math.ceil(24 / cw), 9, 'Nothing to do here right now.', ink.dim)
    const cardW = Math.min(340, Math.max(180, width - 48)), cardH = 58, w = Math.floor(cardW / cw)
    jobs.forEach((j, i) => {
      const two = width > 780, x = 24 + (two ? i % 2 : 0) * (cardW + 18), y = 136 + (two ? i >> 1 : i) * 72, tint = STATUS_COLOUR[j.state] || '#7d6f9c', part = Math.max(0, Math.min(1, Number(j.progress) || 0)), n = Math.max(4, w - 20)
      realmHitboxes.push({job: j, x, y, w: cardW, h: cardH})
      box(Math.round(x / cw), Math.round(y / ch), w, [' ' + String(j.title || j.id), ` [${'#'.repeat(Math.round(part * n)).padEnd(n, '.')}] ${Math.round(part * 100)}% ${j.state}`], tint, k => k ? tint : INK)
    })
  }

  function drawBase() {
    treeHitboxes = []; realmHitboxes = []
    const ink = look(), side = Math.max(128, Math.min(width - 48, height - 160, 560)), w = Math.floor(side / cw), h = Math.floor(side / ch), c0 = Math.round((cols - w) / 2), r0 = Math.max(5, Math.round((rows - h) / 2) - 1), blocks = snap.room?.blocks
    stars(rows, ink.dim)
    const c = x => c0 + Math.floor(Math.max(0, Math.min(63.9, x)) / 64 * w), r = z => r0 + Math.floor(Math.max(0, Math.min(63.9, z)) / 64 * h)
    // One character stands for a few blocks: a wall anywhere in them is a wall.
    for (let i = 0; i < h; i++) for (let k = 0; k < w; k++) {
      let wall = false
      if (blocks?.length >= 64 * 64 * 5) for (let z = Math.floor(i / h * 64); z < (i + 1) / h * 64 && !wall; z++) for (let x = Math.floor(k / w * 64); x < (k + 1) / w * 64; x++) if (blocks[(4 * 64 + z) * 64 + x]) { wall = true; break }
      put(c0 + k, r0 + i, wall ? '#' : (i + k) % 2 ? ' ' : '.', wall ? ink.leaves[2] : ink.dim)
    }
    for (const t of snap.room?.lists?.things ?? []) put(c(t.x), r(t.z), '&', '#ffc27a')
    for (const t of snap.room?.lists?.temples ?? []) put(c(t.x), r(t.z), 'O', '#c9a2ff')
    if (snap.player) {
      const yaw = Number(snap.yaw) || 0, x = -Math.sin(yaw), z = -Math.cos(yaw), pc = c(snap.player.x), pr = r(snap.player.z)
      put(pc, pr, '@', '#6ff0da'); put(pc + Math.round(x), pr + Math.round(z), Math.abs(x) > Math.abs(z) ? x > 0 ? '>' : '<' : z > 0 ? 'v' : '^', '#6ff0da')
    }
    write(Math.max(1, c0), r0 - 1, '@ you   # wall   & things   O temples'.slice(0, cols - 2), INK)
  }

  function draw() {
    if (!ctx) return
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
        if (Math.abs(x - h.x) <= Math.max(h.r, h.w / 2) && Math.abs(y - h.y) <= h.r) return h.god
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
