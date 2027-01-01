// The Genie's body: a crowd of symbols on one flat canvas over the page. Every symbol has a place in the shape he has now and
// swims to its place in the next one, so he is the same stuff as a blob, as a genie, as Zeus and as a window.
// A shape is {cells: [x, y, level, ...], face: {x, y, w, h}, rows?}; x and y in pixels from his middle, level 0..8 from thin to dense.
import {entityStyle} from './pantheon-styles.mjs'
import {createStyleRippleState, paintRippleFrontier} from './style-ripple.mjs'
import {paintWisp} from './wisp.mjs'
import {createMorph3DState, setMorph3D, stepMorph3D, projectModel3DToCells, surfacePoints} from './morph3d.mjs'

/** An inspectable rest pose. The same cells and face are updated in place while worn. */
export function model3DShape(entry, tall, count = 1024) {
  const shape = projectModel3DToCells(surfacePoints(entry), entry.faceAnchor, entry.locomotion, tall, {calm: true, count})
  shape.model3D = entry
  shape.tall = tall
  shape.ink = Math.max(5, tall * .055)
  return shape
}

const LEVELS = ['.`,', ':;-', '~+"', '=*<', 'xco', 'XZ&', '#KH', '%WN', '@M8'], GLYPHS = LEVELS.join('')
const SHADES = ['#4a2196', '#6a35c4', '#8a4fe6', '#ab74ff', '#cda6ff', '#f3e6ff']
const clamp = (v, a, b) => Math.max(a, Math.min(b, v)), hash = i => { const s = Math.sin(i * 127.1 + 11.7) * 43758.5453; return s - Math.floor(s) }

/** One traced picture of genie-forms.json, `tall` pixels high. */
export function formShape(form, tall) {
  const rows = form.frames[0], h = tall / rows.length, w = tall / rows[0].length * 1.06, cells = [], mx = rows[0].length / 2, my = rows.length / 2
  rows.forEach((row, y) => { for (let x = 0; x < row.length; x++) { const n = ' .:-=+*#%@'.indexOf(row[x]); if (n > 0) cells.push((x + .5 - mx) * w, (y + .5 - my) * h, n - 1) } })
  const [l, t, r, b] = form.face.box
  return {ink: h * 1.75, cells, rows: form.face.rows, face: {x: (l + r) / 2 * mx * w, y: (t + b) / 2 * my * h, w: (r - l) * mx * w, h: (b - t) * my * h}}
}
/** Cells wherever `inside(x, y)` is above 0; it says how deep, and `light` how bright. */
function fill(x0, y0, x1, y1, w, h, inside, light) {
  const cells = []
  for (let y = y0; y <= y1; y += h) for (let x = x0; x <= x1; x += w) { const d = inside(x, y); if (d > 0) cells.push(x, y, clamp(Math.round(light(x, y, d)), 0, 8)) }
  return cells
}
/** The blob: a lump that never settles, with a wisp for a tail. */
export function blobShape(tall, seed) {
  const R = tall * .36, a = seed * 2.1, h = Math.max(tall / 25, 5.5), w = h * .6, cy = -tall * .1
  const edge = t => R * (1 + .07 * Math.sin(t * 2 + a) + .05 * Math.sin(t * 3 - a * 1.7) + .03 * Math.sin(t * 5 + a * 2.3))
  const inside = (x, y) => {
    const dy = y - cy, d = edge(Math.atan2(dy, x)) - Math.hypot(x, dy * 1.06)
    const k = (y - cy - R * .6) / (tall * .5), tail = k > 0 && k < 1 ? R * .55 * (1 - k) ** 1.3 - Math.abs(x - Math.sin(k * 4.5 + a) * R * .34 * k) : -1
    return Math.max(d, tail)
  }
  return {ink: h * 1.42, cells: fill(-R * 1.3, -tall / 2, R * 1.3, tall / 2, w, h, inside, (x, y, d) => 2.2 + Math.min(1, d / (R * .5)) * 3 + (-x - (y - cy) * 1.25) / R * 2.3 + (d < h ? 1.5 : 0)), face: {x: 0, y: cy - R * .05, w: R * 1.15, h: R * .62}}
}
/** Himself in the middle of his ring, and the ring drawn in the same stuff. s: {rings: [[rx, ry]], tall}. */
export function ringShape(s, seed, preview = null) {
  const him = preview ?? blobShape(s.tall, seed), cells = preview ? [] : [...him.cells]
  for (const [rx, ry] of s.rings) { const n = Math.round((rx + ry) * .5); for (let i = 0; i < n; i++) { const a = i / n * 6.2832; cells.push(Math.cos(a) * rx, 34 + Math.sin(a) * ry, 1 + (i * 7 + seed) % 5) } }
  return preview ? {...him, ringCells: cells, rings: s.rings} : {...him, cells, rings: s.rings}
}
/** What each page does to his outline. s: the way round in pixels. */
const EDGE = {
  genie: s => 3 + 3 * Math.sin(s * .045), zones: s => 11 * Math.abs(Math.sin(s * .036)), world: s => 5 + 4 * Math.sin(s * .07) + 3 * Math.sin(s * .031),
  shop: s => s % 44 < 23 ? 9 : 0, arcane: s => 5 * (1 + Math.sin(s * .13)), wire: s => Math.abs(s % 30 - 15) * .7, menu: s => s % 26 < 6 ? 8 : 1, realm: s => 10 * Math.abs(Math.sin(s * .02)) ** 3,
}
/** The window he turns into: his body is the frame, his head looks over its top edge, his hands hold its sides. */
export function windowShape(W, H, page, unit) {
  const h = unit * 1.25, w = h * .58, thick = unit * 2.6, wave = EDGE[page] ?? EDGE.genie, r = 20, head = {x: W * .24, y: -H / 2 - unit * 4.2, a: unit * 10.5, b: unit * 7.6}
  const hands = [[-W / 2 - 3, -H * .18], [W / 2 + 3, -H * .06]]
  const inside = (x, y) => {
    const qx = Math.abs(x) - W / 2 + r, qy = Math.abs(y) - H / 2 + r, box = Math.hypot(Math.max(qx, 0), Math.max(qy, 0)) + Math.min(Math.max(qx, qy), 0) - r
    const s = Math.abs(qx) > Math.abs(qy) && qx > qy ? y + H : x + W, frame = Math.min(wave(s) - box, box + thick)
    const top = (1 - Math.hypot((x - head.x) / head.a, (y - head.y) / head.b)) * head.b
    return Math.max(frame, box > -thick * .7 ? top : -1, ...hands.map(([a, b]) => (1 - Math.hypot((x - a) / (unit * 2.3), (y - b) / (unit * 3.6))) * unit * 2.3))
  }
  const m = unit * 14
  return {window: {W, H}, cells: fill(-W / 2 - m, -H / 2 - m, W / 2 + m, H / 2 + m, w, h, inside, (x, y, d) => 2 + Math.min(1, d / (unit * 3)) * 3 + (d < h * .8 ? 2 : 0) - y / H * 1.6 - (y - head.y) / head.b * (y < -H / 2 ? 1.2 : 0)), face: {x: head.x, y: head.y - unit * .4, w: head.a * 1.12, h: head.b * 1.1}}
}

/** Things that move around him while he does something. draw(put, t, S): put(text, x, y, size, colour?) in pixels from his middle. */
const PROPS = {
  'genie-juggling': (put, t, S) => ['@', '#', '*', 'O'].forEach((c, i) => { const a = t * 3 + i * 1.571; put(c, Math.cos(a) * S * .3, -S * .42 - Math.abs(Math.sin(a)) * S * .16, S * .075, '#ffd9a0') }),
  'genie-snooze': (put, t, S) => { for (let i = 0; i < 3; i++) { const k = (t * .4 + i / 3) % 1; put('Z', S * (.02 + k * .3 + .03 * Math.sin(k * 9)), -S * (.2 + k * .42), S * (.05 + k * .06), `rgba(205,214,255,${1 - k})`) } },
  'genie-whistle': (put, t, S) => { for (let i = 0; i < 3; i++) { const k = (t * .5 + i / 3) % 1; put(i % 2 ? '♪' : '♫', S * (.14 + k * .34), -S * (.32 + k * .22 + .04 * Math.sin(k * 12)), S * .085, `rgba(159,240,255,${1 - k})`) } },
  'genie-bubblegum': (put, t, S) => { const k = (t * .35) % 1; if (k < .9) put('O', S * (.05 + k * .03), -S * .19, S * (.05 + k * .26), 'rgba(255,150,214,.85)'); else for (let i = 0; i < 8; i++) put('*', S * (.07 + Math.cos(i) * (k - .9) * 3), -S * (.19 + Math.sin(i * 1.9) * (k - .9) * 3), S * .05, '#ff96d6') },
  'genie-love': (put, t, S) => { for (let i = 0; i < 4; i++) { const k = (t * .35 + i / 4) % 1; put('♥', S * (.34 * (i % 2 ? 1 : -1) + .05 * Math.sin(k * 8 + i)), S * (.1 - k * .6), S * .08, `rgba(255,122,168,${1 - k})`) } },
  'genie-confusion': (put, t, S) => { for (let i = 0; i < 3; i++) { const a = t * 1.6 + i * 2.09; put('?', Math.cos(a) * S * .3, -S * .42 + Math.sin(a) * S * .06, S * .09, '#ffd9a0') } },
  'genie-yo-yo': (put, t, S) => { const y = Math.abs(Math.sin(t * 2.2)) * S * .36; for (let i = 0; i < 7; i++) put('|', S * .27, -S * .06 + y * i / 7, S * .035, '#cda6ff'); put('@', S * .27, -S * .06 + y, S * .085, '#ff9ab4') },
}

/** canvas covers the page. lean: fewer symbols. calm(): he does not wobble now. */
export function createGenieBody({canvas, lean = false, calm: quiet = () => false}) {
  const g = canvas.getContext('2d'), N = lean ? 1000 : 1900
  const px = new Float32Array(N), py = new Float32Array(N), tx = new Float32Array(N), ty = new Float32Array(N), lv = new Uint8Array(N), rate = new Float32Array(N), seed = new Float32Array(N), shown = new Uint8Array(N)
  for (let i = 0; i < N; i++) { rate[i] = 7 + hash(i) * 9; seed[i] = hash(i + 999) * 6.283 }
  let shape = null, cell = 0, dpr = 1, unit = 9, dirty = null, t = 0, stir = 0, open = 0, awake = false, calm = quiet()
  let symbolsEnabled = true, pending = 0, repaint = true, lastText = ''
  const face = {x: 0, y: 0, w: 60, h: 40}, morph = createMorph3DState(), pose = {}
  let landing = 0
  // What he is made of, from his middle outwards: {style, spirit, atlas, radius}. One, except while a new style spreads through
  // him. Every symbol wears the band it swims in, so a change halfway through another one only adds a band.
  const ripple = createStyleRippleState({duration: 1.2}), CORNER = Math.SQRT1_2
  const band = (style, spirit = false, radius = Infinity) => ({style, spirit, atlas: null, radius})
  let bands = [band(null)], reach = 0
  const settle = () => { ripple.finish(); bands.length = 1; bands[0].radius = Infinity }          // and the old atlas goes
  /** paint() for every band that shows, each only in its own ring around x, y. */
  function each(x, y, per, paint) {
    if (bands.length === 1) return paint(bands[0])
    bands.forEach((b, k) => {
      g.save(); g.beginPath()
      if (b.radius === Infinity) g.rect(-1e4, -1e4, 3e4, 3e4); else g.arc(x, y, b.radius * per, 0, Math.PI * 2)
      if (k) { g.moveTo(x + bands[k - 1].radius * per, y); g.arc(x, y, bands[k - 1].radius * per, 0, Math.PI * 2) }
      g.clip('evenodd'); paint(b); g.restore()
    })
  }
  function targets(c, start = 0, end = N) {
    const n = c.length / 3
    for (let i = start; i < end; i++) {
      const j = i - start, k = n > end - start ? Math.floor(j * n / (end - start)) : j % n
      tx[i] = c[k * 3]; ty[i] = c[k * 3 + 1]; lv[i] = c[k * 3 + 2]; shown[i] = j < n ? 1 : 0
    }
  }
  function size() {
    dpr = Math.min(globalThis.devicePixelRatio || 1, lean ? 1.25 : 1.5)
    canvas.width = Math.round(innerWidth * dpr); canvas.height = Math.round(innerHeight * dpr); unit = clamp(Math.min(innerWidth, innerHeight) * .0105, 6, 13); for (const b of bands) b.atlas = null; dirty = null
  }
  /** Every symbol in every shade, drawn once for each style he wears. */
  function ink(style) {
    const glyphs = style?.glyphs ?? GLYPHS, shades = style?.shades ?? SHADES
    cell = Math.ceil(unit * 1.7 * dpr); const atlas = document.createElement('canvas'); atlas.width = cell * GLYPHS.length; atlas.height = cell * SHADES.length
    const a = atlas.getContext('2d'); a.font = `700 ${Math.round(cell * .82)}px Glyph, ui-monospace, monospace`; a.textAlign = 'center'; a.textBaseline = 'middle'
    shades.forEach((c, y) => { a.fillStyle = c; [...glyphs].forEach((ch, x) => a.fillText(ch, (x + .5) * cell, (y + .54) * cell)) })
    return atlas
  }
  return {
    get unit() { return unit }, size,
    get symbolsEnabled() { return symbolsEnabled },
    setSymbolsEnabled(on) { symbolsEnabled = Boolean(on); repaint = true },
    get style() { return bands[0].style },
    /** A new style is spreading through him. */
    get rippling() { return ripple.active },
    setStyle(value) {
      const next = entityStyle(value)
      if (next === bands[0].style) return
      pending = 0; repaint = true
      if (!awake || quiet()) { bands = [band(next)]; return void settle() }
      if (!symbolsEnabled && !ripple.active) bands[0].spirit = true      // he was the text-free spirit; that is what the new style replaces
      bands.unshift(band(next, false, 0)); reach = 0
      ripple.trigger(bands[1].style?.id ?? 'default', next?.id ?? 'default', {width: 1, height: 1})
    },
    /** The drawing font has arrived: draw the symbols again. */
    ink() { for (const b of bands) b.atlas = null },
    become(next) {
      if (next.model3D) {
        if (shape?.model3D) next.pose = shape.pose
        if (!shape?.model3D || next.tall !== shape.tall) landing = awake ? .32 : 0
        setMorph3D(morph, next.model3D)
        if (next.ringCells) targets(next.ringCells, Math.min(Math.floor(N * .78), next.cells.length / 3))
      } else {
        setMorph3D(morph, null)
        targets(next.cells)
      }
      shape = next; stir = 1; repaint = true
    },
    /** Something hit the crowd. */
    stir(k = 1) { stir = Math.max(stir, k) },
    /** p: {x, y, scale, sx, sy, look: [x, y], text, loud, act, mouse: [x, y]|null, frame: 0..1 how much of a window he is} */
    draw(dt, p) {
      if (!shape) return
      if (symbolsEnabled) for (const b of bands) if (!b.spirit) b.atlas ??= ink(b.style)
      const wasCalm = calm
      calm = quiet()
      const mat = symbolsEnabled ? bands[0].style : null
      // Hold only the paint. Changes to the expression, shape, or Stop take effect immediately.
      // The wave itself is no clay: while it runs he is drawn at least 30 times a second.
      const cap = Math.max(mat?.fpsCap ?? 60, ripple.active ? 30 : 0)
      if (mat && !calm && cap < 60) {
        pending += dt
        const frames = Math.floor(pending * cap + 1e-7)
        if (!frames && !repaint && !wasCalm && lastText === p.text) return
        dt = frames / cap
        pending -= dt
      } else pending = 0
      repaint = false; lastText = p.text
      if (!calm) t += dt
      if (ripple.active && !ripple.step(dt, {calm})) settle()
      stir = Math.max(0, stir - dt * 1.6); open += ((shape.window ? 1 : 0) - open) * (calm ? 1 : 1 - Math.exp(-dt * 9))
      const model = shape.model3D
      if (model) {
        stepMorph3D(morph, dt, calm)
        pose.dt = dt; pose.time = t; pose.vx = p.vx; pose.vy = p.vy; pose.look = p.look
        pose.squash = (p.squash ?? 0) + (!calm && mat?.squash ? mat.squash * Math.sin(t * 8) : 0); pose.stir = stir; pose.calm = calm; pose.stare = p.stare
        projectModel3DToCells(morph.curPts, morph.curFace, morph.weights, shape.tall, pose, shape)
        targets(shape.cells, 0, shape.ringCells ? Math.min(Math.floor(N * .78), shape.cells.length / 3) : N)
        landing = calm ? 0 : Math.max(0, landing - dt)
      }
      const squash = !model && !calm && mat?.squash && !shape.window ? mat.squash * Math.sin(t * 8) : 0
      const kx = p.scale * (model ? 1 : p.sx) * (1 + squash), ky = p.scale * (model ? 1 : p.sy) * (1 - squash)
      const amp = calm || model ? 0 : unit * (shape.window ? .22 : .5) * p.scale, big = shape.window ? 1 : p.scale
      if (dirty) g.clearRect(...dirty)
      let x0 = 1e9, y0 = 1e9, x1 = -1e9, y1 = -1e9
      const f = calm ? 1 : 0
      const follow = model ? 1 - Math.min(1, landing / .16) : 0
      for (let i = 0; i < N; i++) {
        const gx = p.x + tx[i] * kx, gy = p.y + ty[i] * ky
        if (!awake) { px[i] = gx; py[i] = gy }
        const e = f || (follow === 1 ? 1 : 1 - (1 - follow) * Math.exp(-dt * rate[i] * (shape.window ? 1.25 : 1.9)))
        px[i] += (gx - px[i]) * e; py[i] += (gy - py[i]) * e
        if (ripple.active && shown[i]) reach = Math.max(reach, Math.hypot(px[i] - p.x, py[i] - p.y))
        if (px[i] < x0) x0 = px[i]; if (px[i] > x1) x1 = px[i]; if (py[i] < y0) y0 = py[i]; if (py[i] > y1) y1 = py[i]
      }
      awake = true
      g.setTransform(dpr, 0, 0, dpr, 0, 0)
      const q = shape.face, ease = f || 1 - (1 - follow) * Math.exp(-dt * 14)
      face.x += (q.x * kx - face.x) * ease; face.y += (q.y * ky - face.y) * ease
      face.w += (q.w * kx - face.w) * ease; face.h += (q.h * ky - face.h) * ease
      const fx = p.x + face.x + (model ? 0 : p.look[0] * face.w * .12 + Math.sin(t * 2.3 + face.y * .04) * amp)
      const fy = p.y + face.y + (model ? 0 : p.look[1] * face.h * .14)
      // Pixels in one length of the wave: its corner is his farthest symbol.
      const per = Math.max(reach, 24) / CORNER, limit = CORNER + .12, wide = clamp(reach * .07, 5, 12), bx0 = x0, by0 = y0, bx1 = x1, by1 = y1
      if (ripple.active) {
        const R = limit * per + wide * 3.6                       // the first wave spatters ahead of itself
        bands[0].radius = ripple.radius
        bands = bands.filter((b, k) => !k || b.radius > ripple.radius)
        x0 = Math.min(x0, p.x - R); x1 = Math.max(x1, p.x + R); y0 = Math.min(y0, p.y - R); y1 = Math.max(y1, p.y + R)
      }
      const wave = {cx: p.x, cy: p.y, scale: per, limit, size: wide, symbolsEnabled}
      const spirit = () => {
        const w = Math.max(unit * 1.5, face.w * (shape.window ? .58 : .83)), h = Math.max(unit * 1.65, face.h * (shape.window ? .87 : 1.16))
        paintWisp(g, fx, fy, w, h, {time: t, look: p.look, mood: p.expression, stir, calm})
        x0 = Math.min(x0, fx - w * 1.7); x1 = Math.max(x1, fx + w * 1.7)
        y0 = Math.min(y0, fy - h * 1.55); y1 = Math.max(y1, fy + h * 1.95)
      }
      // Behind him: his own glow, and the dark he is seen against. As a window it is what you read on.
      if (symbolsEnabled && open < .98) {
        const r = Math.max(bx1 - bx0, by1 - by0) * .62, cx = (bx0 + bx1) / 2, cy = (by0 + by1) / 2
        each(p.x, p.y, per, ({style: mat}) => {
          const glow = g.createRadialGradient(cx, cy, 0, cx, cy, Math.max(1, r))
          if (mat) {
            glow.addColorStop(0, mat.faceBg + 'ba')
            glow.addColorStop(.66, mat.glowColor + (mat.paperWash ? '80' : '47'))
            glow.addColorStop(1, mat.glowColor + '00')
          } else { glow.addColorStop(0, `rgba(34,10,82,${.62 * (1 - open)})`); glow.addColorStop(.5, `rgba(76,28,168,${.3 * (1 - open)})`); glow.addColorStop(1, 'rgba(90,40,200,0)') }
          g.fillStyle = glow; g.fillRect(cx - r, cy - r, r * 2, r * 2)
        })
        x0 = Math.min(x0, cx - r); y0 = Math.min(y0, cy - r); x1 = Math.max(x1, cx + r); y1 = Math.max(y1, cy + r)
      }
      if (shape.window && open > .02) {
        const w = shape.window.W * (.25 + .75 * open), h = shape.window.H * (.1 + .9 * open)
        each(p.x, p.y, per, b => {
          g.fillStyle = symbolsEnabled && b.style ? b.style.faceBg + 'ed' : `rgba(17,8,38,${.95 * open})`
          g.beginPath(); g.roundRect(p.x - w / 2, p.y - h / 2, w, h, 20); g.fill()
        })
        if (!symbolsEnabled) {
          g.lineWidth = 2.5; g.strokeStyle = `rgba(185,135,255,${.63 * open})`; g.stroke()
        }
      }
      if (!symbolsEnabled) {
        if (shape.rings) {
          g.strokeStyle = 'rgba(176,123,252,.32)'; g.lineWidth = 1.4
          for (const [rx, ry] of shape.rings) {
            g.beginPath(); g.ellipse(p.x, p.y + 34, rx, ry, 0, 0, Math.PI * 2); g.stroke()
          }
        }
        spirit()
        paintRippleFrontier(g, ripple, 0, 0, wave)
        const pad = unit * 2
        dirty = [x0 - pad, y0 - pad, x1 - x0 + pad * 2, y1 - y0 + pad * 2]
        return
      }
      const s = (shape.ink ?? unit * 1.7) * big, step = calm ? 0 : Math.floor(t * 3)
      if (bands.some(b => b.spirit)) each(p.x, p.y, per, b => { if (b.spirit) spirit() })
      if (bands.some(b => b.style?.cascade)) each(p.x, p.y, per, ({style: mat}) => {
        if (!mat?.cascade) return
        g.strokeStyle = mat.faceGlow; g.lineWidth = 1
        const w = shape.window?.W ?? face.w * 1.28, h = shape.window?.H ?? face.h * 1.45
        const cx = shape.window ? p.x : fx, cy = shape.window ? p.y : fy
        for (let j = 0; j <= 3; j += 3) g.strokeRect(cx - w / 2 - j, cy - h / 2 - j, w + j * 2, h + j * 2)
      })
      const scatter = calm || model ? 0 : stir * unit * .9
      let wears = bands[0], flare = false
      for (let i = 0; i < N; i++) {
        if (!shown[i]) continue
        if (ripple.active) {
          const d = Math.hypot(px[i] - p.x, py[i] - p.y) / per
          wears = bands[0]
          for (let k = 1; k < bands.length && d >= wears.radius; k++) wears = bands[k]
          if (wears.spirit) continue
          // His own symbols light up under both waves: the old ones as the first runs over them, the new ones as the second makes them.
          flare = Math.abs(d - ripple.inRadius) < .055 || Math.abs(d - ripple.outRadius) < .055
        }
        const mat = wears.style, motion = !calm && mat, snap = mat?.snapPx, atlas = wears.atlas, half = flare ? s * .66 : s / 2, s2 = half * 2
        let x = px[i] + Math.sin(ty[i] * .045 + t * 2.3) * amp + Math.sin(seed[i] + t * 5) * scatter, y = py[i] + Math.sin(tx[i] * .05 + t * 1.9) * amp + Math.cos(seed[i] * 2 + t * 4) * scatter
        if (p.mouse && !model && !calm) { const dx = x - p.mouse[0], dy = y - p.mouse[1], d = dx * dx + dy * dy; if (d < 1600) { const k = (1 - d / 1600) * (shape.window ? 7 : 15) / Math.max(4, Math.sqrt(d)); x += dx * k; y += dy * k } }
        const dx = x - fx, dy = y - fy
        if (motion?.spikeAmp) {
          const angle = Math.atan2(dy, dx), d = Math.max(1, Math.hypot(dx, dy))
          const hover = p.mouse ? Math.max(0, 1 - Math.hypot(x - p.mouse[0], y - p.mouse[1]) / 95) : 0
          const curl = Math.sin(t * 4 + angle * 5)
          const k = mat.spikeAmp * (.25 + stir + hover) * Math.max(0, Math.cos(13 * angle + curl)) ** 6 * Math.min(1, unit * 9 / d)
          x += (dx - dy * curl * .28) * k; y += (dy + dx * curl * .28) * k
        }
        if (motion?.waveAmp) y += mat.waveAmp * Math.min(95, Math.abs(dx) + Math.abs(dy)) * Math.sin(dx * .14 - t * 11)
        if (motion?.cascade) y += ((t * 3 + seed[i] + Math.floor(x / unit)) % 1 - .5) * s
        if (snap) { x = Math.round(x / snap) * snap; y = Math.round(y / snap) * snap }
        const l = lv[i], flip = motion?.cascade ? Math.floor(t * 11 + seed[i]) : step
        let shade = clamp(Math.floor(l * .62 + hash(i + (flip + i & 7) * 13) * 1.1), 0, 5)
        if (mat?.spikeAmp) shade = l >= 7 || i % 37 === 0 ? 5 : Math.min(3, shade)
        if (mat?.scan && (Math.floor(y / snap) + flip) % 4 === 0) shade = Math.max(0, shade - 1)
        if (flare) shade = 5
        const src = (l * 3 + (i * 7 + ((flip + i) >> 2)) % 3) * cell
        if (mat?.blockGrid) {
          g.fillStyle = mat.shades[flare ? 5 : 1 + i % 4]
          g.beginPath(); g.roundRect(x - 3, y - 3, 6, 6, 1.25); g.fill()
          g.fillStyle = mat.shades[5]; g.fillRect(x - 2, y - 2, 4, 1)
          shade = 0
        } else if (mat?.rgbSplit) {
          g.globalAlpha = .48
          g.drawImage(atlas, src, cell * 3, cell, cell, x - half - mat.rgbSplit, y - half, s2, s2)
          g.drawImage(atlas, src, cell * 4, cell, cell, x - half + mat.rgbSplit, y - half, s2, s2)
          g.globalAlpha = .76
        } else if (mat?.paperWash && i % 3 === 0) {
          g.fillStyle = mat.shades[shade]; g.globalAlpha = mat.impasto ? .8 : .18
          g.beginPath(); g.ellipse(x, y, s * .83, s * (mat.impasto ? .24 : .58), seed[i] * .25 - .9, 0, Math.PI * 2); g.fill()
          g.globalAlpha = 1
        } else if (mat && (mat.wireframe || mat.fold || mat.hatch || mat.braid) && i % 4 === 0) {
          const a = half * (mat.wireframe || mat.fold ? 1.7 : .8)
          g.strokeStyle = mat.shades[shade]; g.lineWidth = mat.braid ? 1.8 : .85
          g.beginPath(); g.moveTo(x - a, y - a); g.lineTo(x, y + a)
          if (mat.hatch) g.moveTo(x - a, y + a)
          g.lineTo(x + a, y - a)
          if (mat.wireframe || mat.fold) g.closePath()
          if (mat.fold) { g.fillStyle = mat.shades[shade] + '80'; g.fill() }
          g.stroke()
        }
        g.drawImage(atlas, src, shade * cell, cell, cell, x - half, y - half, s2, s2)
        if (mat?.rgbSplit) g.globalAlpha = 1
      }
      paintRippleFrontier(g, ripple, 0, 0, wave)
      // His face, always the brightest thing on him.
      const away = Math.hypot(fx - p.x, fy - p.y) / per, skin = (bands.find(b => away < b.radius) ?? bands[bands.length - 1]).style
      const rows = !skin && !model && !p.loud && shape.rows ? shape.rows : [p.text], tall = rows.length > 1 ? face.h / rows.length * 1.35 : Math.min(face.h * 1.15, face.w / Math.max(2, p.text.length) * 1.75)
      const halo = Math.max(face.w * .62, 8), dark = g.createRadialGradient(fx, fy, 0, fx, fy, halo); if (skin) {
        dark.addColorStop(0, skin.faceBg); dark.addColorStop(.86, skin.faceBg); dark.addColorStop(1, skin.faceBg + '00')
      } else { dark.addColorStop(0, 'rgba(22,6,56,.9)'); dark.addColorStop(.62, 'rgba(22,6,56,.72)'); dark.addColorStop(1, 'rgba(22,6,56,0)') }
      g.save(); g.translate(0, fy); g.scale(1, clamp(face.h / face.w * 1.25, .5, 1)); g.translate(0, -fy); g.fillStyle = dark; g.fillRect(fx - halo, fy - halo, halo * 2, halo * 2); g.restore()
      g.textAlign = 'center'; g.textBaseline = 'middle'; g.font = `800 ${tall.toFixed(1)}px Glyph, ui-monospace, monospace`; g.shadowColor = skin?.faceGlow ?? '#b98bff'; g.shadowBlur = (skin ? 2 : 9) * dpr; g.fillStyle = skin?.faceFg ?? '#fff'
      if (skin) {
        g.save(); g.translate(fx, fy); if (model) g.rotate(q.roll)
        g.shadowBlur = 0; g.fillStyle = skin.faceBg
        g.beginPath(); g.roundRect(-face.w * .59, -tall * .59, face.w * 1.18, tall * 1.18, tall * .4); g.fill()
        g.restore()
      }
      if (model) {
        g.save(); g.translate(fx, fy); g.rotate(q.roll); g.fillText(p.text, 0, 0); g.restore()
        x0 = Math.min(x0, fx - halo); x1 = Math.max(x1, fx + halo)
        y0 = Math.min(y0, fy - halo); y1 = Math.max(y1, fy + halo)
      } else rows.forEach((r, i) => g.fillText(r, fx, fy + (i - (rows.length - 1) / 2) * tall * .78))
      g.shadowBlur = 0
      const S = 300 * unit / 9 * p.scale
      PROPS[p.act]?.((text, x, y, size, colour) => { g.font = `800 ${size.toFixed(1)}px Glyph, "Segoe UI Symbol", ui-monospace, monospace`; g.fillStyle = colour; g.fillText(text, p.x + x, p.y + y) }, t, S)
      const m = unit * (bands.some(b => b.style?.spikeAmp) ? 12 : 5) + (PROPS[p.act] ? S * .5 : 0); dirty = [x0 - m, y0 - m, x1 - x0 + 2 * m, y1 - y0 + 2 * m]
    },
  }
}
