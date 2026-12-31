// One wave for every change of style: the new look opens as a circle from the middle, the old one stays outside it, and a ring of
// white symbols runs along the seam with two thinner rings ahead of it. Pure state first, then the 2D painter, then the page overlay.
// Lengths are in heights of the picture, so the circle is round on any screen. No three.js here: the Lite build carries this file.
export const RIPPLE_DURATION = 1.45
export const RIPPLE_GLYPHS = '01@#*=+~:/\\oO8%$<>^'
const TAU = Math.PI * 2, GOLDEN = .6180339887, GAP = .15
/** Changes this close together are one choice (a preset swaps the world, the shell and the body): they share one wave. */
const JOIN = .1
const clamp = (v, a, b) => Math.max(a, Math.min(b, v)), fract = v => v - Math.floor(v)
const smooth = (a, b, v) => { const k = clamp((v - a) / (b - a), 0, 1); return k * k * (3 - 2 * k) }
const hash = v => fract(Math.sin(v * 127.1 + 11.7) * 43758.5453)

/** From the middle to a corner, and as far again as the ring is wide. */
export const maxRippleRadius = (width, height) => Math.hypot(.5 * (width / Math.max(1, height)), .5) + .14

/** No movement wanted: by the system, or by the page's own setting. */
export function rippleCalm(doc = globalThis.document) {
  if (doc?.documentElement?.dataset?.hgMotion === 'reduce') return true
  try { return Boolean(globalThis.matchMedia?.('(prefers-reduced-motion: reduce)')?.matches) } catch { return false }
}

export function createStyleRippleState({duration = RIPPLE_DURATION} = {}) {
  const s = {
    active: false, elapsed: 0, duration, progress: 1, radius: 0, maxRadius: maxRippleRadius(1, 1), aspect: 1,
    fromId: null, toId: null, phase: 0, ringWidth: .035, echo1Radius: 0, echo2Radius: 0, seed: 0,
    /** Starts at the middle, also when another wave is still under way. False: nothing to animate, the new style is there. */
    trigger(fromId, toId, {width = 1280, height = 720, calm = false} = {}) {
      s.fromId = fromId; s.toId = toId; s.seed++
      s.aspect = width / Math.max(1, height); s.maxRadius = maxRippleRadius(width, height)
      if (calm || fromId === toId) return s.finish()
      s.active = true
      s.elapsed = s.progress = s.phase = s.radius = s.echo1Radius = s.echo2Radius = 0
      return true
    },
    // No default object here: the cloud calls this in its frame loop, which may not allocate.
    step(dt, options) {
      if (!s.active) return false
      if (options?.calm) return s.finish()
      s.elapsed += Math.max(0, dt)
      s.progress = Math.min(1, s.elapsed / s.duration)
      s.radius = s.maxRadius * (1 - (1 - s.progress) ** 2.2)
      s.phase = s.elapsed * .9
      // The echoes leave first and keep their lead, so they are off the screen before the seam is.
      const lead = GAP * Math.min(1, s.aspect) * smooth(0, .12, s.progress)
      s.echo1Radius = s.radius + lead; s.echo2Radius = s.radius + lead * 2.05
      return s.radius >= s.maxRadius ? s.finish() : true
    },
    finish() {
      s.active = false; s.progress = 1; s.elapsed = s.duration
      s.radius = s.echo1Radius = s.echo2Radius = s.maxRadius
      return false
    },
    /** nx, ny: 0..1 over the picture. mixNew: how much of the new style shows there. */
    sampleMask(nx, ny, aspect = s.aspect) {
      const dist = Math.hypot((nx - .5) * aspect, ny - .5)
      if (!s.active) return {mixNew: 1, ringGlow: 0, echoGlow: 0, dist}
      const soft = Math.min(s.ringWidth * .5, s.radius), glow = (r, w) => r > 0 ? Math.exp(-(((dist - r) / w) ** 2)) : 0
      return {
        mixNew: s.radius > 0 ? 1 - smooth(s.radius - soft, s.radius + soft, dist) : 0,
        ringGlow: glow(s.radius, s.ringWidth), echoGlow: Math.max(glow(s.echo1Radius, s.ringWidth * .7), glow(s.echo2Radius, s.ringWidth * .7) * .7), dist,
      }
    },
  }
  return s
}

const FONT = 'Glyph, ui-monospace, monospace', sheets = new Map()
/** The symbols, each drawn once with its shadow. The browser rasters text anew for every angle, and a ring has hundreds of them;
 *  a turned picture costs nothing. null where no canvas can be made: then the ring is written as text. */
function glyphSheet(em, colour) {
  const doc = globalThis.document
  if (!doc?.createElement) return null
  const px = Math.ceil(em / 4) * 8, key = `${px} ${colour} ${doc.fonts?.check?.('12px Glyph')}`
  let sheet = sheets.get(key)
  if (!sheet) {
    const cell = Math.ceil(px * 1.5), canvas = doc.createElement('canvas'), g = canvas.getContext?.('2d')
    if (!g) return null
    canvas.width = cell * RIPPLE_GLYPHS.length; canvas.height = cell
    g.font = `800 ${px}px ${FONT}`; g.textAlign = 'center'; g.textBaseline = 'middle'
    ;[...RIPPLE_GLYPHS].forEach((ch, i) => { ink(g, ch, (i + .5) * cell, cell / 2, px, colour) })
    if (sheets.size > 11) sheets.clear()
    sheets.set(key, sheet = {canvas, cell, grow: 1 / px})
  }
  return sheet
}
function ink(g, ch, x, y, em, colour) {
  g.fillStyle = 'rgba(18,10,34,.6)'; g.fillText(ch, x + em * .07, y + em * .09)      // white on white paper would be lost
  g.fillStyle = colour; g.fillText(ch, x, y)
}

/** The rings of symbols. cx, cy: the middle; scale: pixels in one length of the state; size: of a symbol; limit: where the rings
 *  fade out. Without symbols the same rings are plain light. A symbol changes at most 2.5 times a second and nothing ever blinks. */
export function paintRippleFrontier(ctx, state, width, height, {glyphColor = '#ffffff', glowColor = '#e8d8ff', accentColor = null,
  cx = width / 2, cy = height / 2, scale = height, size = clamp(Math.min(width, height) * .03, 12, 26), limit = Infinity, symbolsEnabled = true} = {}) {
  if (!ctx || !state?.active || !(state.radius > 0)) return
  ctx.save()
  ctx.lineCap = 'round'; ctx.textAlign = 'center'; ctx.textBaseline = 'middle'
  for (let k = 0; k < 3; k++) {
    const r = k === 0 ? state.radius : k === 1 ? state.echo1Radius : state.echo2Radius, R = r * scale
    const alpha = [1, .8, .6][k] * clamp((limit - r) / .12, 0, 1)
    if (R < 1 || alpha <= 0) continue
    const line = (w, a, colour) => { ctx.globalAlpha = alpha * a; ctx.lineWidth = w; ctx.strokeStyle = colour; ctx.beginPath(); ctx.arc(cx, cy, R, 0, TAU); ctx.stroke() }
    line(size * (k ? 1.6 : 2.6), .13, accentColor ?? glowColor); line(size * (k ? .7 : 1.2), .22, glowColor)
    if (!symbolsEnabled) { line(size * (k ? .1 : .2), .9, glyphColor); continue }
    const em = size * (k ? .84 : 1), count = Math.min(k ? 230 : 460, Math.floor(TAU * R / (em * (k ? 1.05 : .58))))
    const sheet = glyphSheet(em, glyphColor), wide = sheet ? sheet.cell * sheet.grow * em : 0
    if (!sheet) ctx.font = `800 ${em.toFixed(1)}px ${FONT}`
    ctx.globalAlpha = alpha
    for (let i = 0; i < count; i++) {
      // By golden steps: as the circle grows new symbols fall into the gaps and those already there stay where they are.
      const h = hash(i + state.seed * 31 + k * 977), a = TAU * fract(i * GOLDEN + state.seed * .37 + k * .21) + state.phase * (k === 1 ? -1 : 1)
      const at = R * (1 + .01 * Math.sin(a * 3 + state.phase * 2 + state.seed)) + (h - .5) * em * (k ? 1 : 1.5)
      const x = cx + Math.cos(a) * at, y = cy + Math.sin(a) * at
      if (limit === Infinity && (x < -em || y < -em || x > width + em || y > height + em)) continue
      const glyph = Math.floor(hash(i * 3.7 + Math.floor(state.elapsed * 2.5 + h * 7)) * RIPPLE_GLYPHS.length), turn = a + Math.PI / 2 + (hash(h * 91) - .5) * .9
      ctx.translate(x, y); ctx.rotate(turn)
      if (sheet) ctx.drawImage(sheet.canvas, glyph * sheet.cell, 0, sheet.cell, sheet.cell, -wide / 2, -wide / 2, wide, wide)
      else ink(ctx, RIPPLE_GLYPHS[glyph], 0, 0, em, glyphColor)
      ctx.rotate(-turn); ctx.translate(-x, -y)
    }
  }
  ctx.restore()
}

const overlays = new WeakMap()
/** The wave over a page. One for each document, whoever asks: the world, the room and the shell then share one ring.
 *  trigger({source}): the picture in that canvas is frozen as it is and lies on it until the wave has passed; call it before you change it.
 *  sweep(paint): the same for the page itself. paint() changes it, with a View Transition where there is one. */
export function createScreenRippleOverlay({doc = globalThis.document, canvasId = 'pantheon-ripple'} = {}) {
  const view = doc?.defaultView, root = doc?.documentElement
  if (!view || !doc.body?.append || !view.requestAnimationFrame) return {state: createStyleRippleState(), active: false, trigger: () => false, sweep(paint) { paint(); return false }, setSymbolsEnabled() {}, dispose() {}}
  if (overlays.has(doc)) return overlays.get(doc)
  const state = createStyleRippleState()
  let canvas = null, ctx = null, layers = [], raf = 0, last = 0, w = 0, h = 0, ratio = 1, symbols = true
  let cover = null, jobs = [], names = ['', ''], pressed = false

  function show() {
    if (!canvas) {
      canvas = doc.createElement('canvas'); canvas.id = canvasId; canvas.setAttribute('aria-hidden', 'true')
      canvas.style.cssText = 'position:fixed;inset:0;width:100%;height:100%;pointer-events:none;z-index:2147483000;view-transition-name:pantheon-ripple'
      doc.body.append(canvas); ctx = canvas.getContext('2d')
    }
    canvas.style.display = 'block'
  }
  function fit() {
    const now = Math.min(view.devicePixelRatio || 1, 1.5)
    if (w === view.innerWidth && h === view.innerHeight && ratio === now && canvas.width > 1) return
    w = view.innerWidth; h = view.innerHeight; ratio = now
    canvas.width = Math.round(w * ratio); canvas.height = Math.round(h * ratio)
  }
  function begin(fromId, toId) {
    show(); fit()
    if (!(state.active && state.elapsed < JOIN)) { state.trigger(fromId, toId, {width: w, height: h}); last = 0 }
    raf ||= view.requestAnimationFrame(tick)
  }
  /** The old picture, straight above the canvas it came from and so below everything that lies on that canvas. */
  function freeze(source, filter) {
    if (!source.parentNode || !source.width || !source.height) return
    const c = doc.createElement('canvas'), g = c.getContext('2d'), css = view.getComputedStyle(source), fixed = css.position === 'fixed', at = source.getBoundingClientRect()
    c.width = source.width; c.height = source.height
    if (!g) return
    g.drawImage(source, 0, 0)
    c.setAttribute('aria-hidden', 'true'); c.dataset.styleRipple = ''
    c.style.cssText = `position:${fixed ? 'fixed' : 'absolute'};left:${fixed ? at.left : source.offsetLeft}px;top:${fixed ? at.top : source.offsetTop}px;right:auto;bottom:auto;margin:0;width:${at.width}px;height:${at.height}px;pointer-events:none;z-index:${css.zIndex};image-rendering:${css.imageRendering};filter:${filter || 'none'}`
    source.after(c)            // an older frozen picture stays above this one, with the hole it already has
    layers.push({c, g, source})
    // ponytail: six frozen pictures at most; a seventh change within one wave drops the outermost. Flatten them if anybody can press that fast.
    if (layers.length > 6) layers.shift().c.remove()
  }
  function open({c, g, source}) {
    const b = source.getBoundingClientRect(), R = state.radius * h, soft = Math.min(R, state.ringWidth * h * .6)
    if (!b.width || !b.height || R <= 0) return
    g.setTransform(c.width / b.width, 0, 0, c.height / b.height, -b.left * c.width / b.width, -b.top * c.height / b.height)
    const hole = g.createRadialGradient(w / 2, h / 2, R - soft, w / 2, h / 2, R)
    hole.addColorStop(0, '#000'); hole.addColorStop(1, 'rgba(0,0,0,0)')
    g.globalCompositeOperation = 'destination-out'; g.fillStyle = hole
    g.beginPath(); g.arc(w / 2, h / 2, R, 0, TAU); g.fill()
  }
  function tick(now) {
    raf = 0
    const dt = last ? Math.min(.05, (now - last) / 1000) : 0
    last = now
    // Somebody already waits with the next skin: this one hurries out of the way.
    state.step(cover?.anim && jobs.length ? dt * 4 : dt, {calm: rippleCalm(doc)})
    if (!state.active) return end()
    fit(); layers.forEach(open)
    // Never smaller: when another wave starts meanwhile, the page stays as open as it is until that one gets there.
    if (cover?.anim) cover.anim.currentTime = Math.max(cover.anim.currentTime, Math.min(999, state.radius / state.maxRadius * 1000))
    ctx.setTransform(ratio, 0, 0, ratio, 0, 0); ctx.clearRect(0, 0, w, h)
    paintRippleFrontier(ctx, state, w, h, {symbolsEnabled: symbols})
    raf = view.requestAnimationFrame(tick)
  }
  function end() {
    if (raf) view.cancelAnimationFrame(raf)
    raf = 0; state.finish()
    for (const l of layers) l.c.remove()
    layers = []
    if (canvas) { canvas.style.display = 'none'; canvas.width = canvas.height = 1 }     // no cost while nothing changes
    uncover()
    if (jobs.length) launch()
  }

  const flush = () => { const list = jobs; jobs = []; for (const paint of list) paint() }
  /** The page itself is covered: its old picture outside the circle, itself inside. */
  function launch() {
    if (!doc.startViewTransition || doc.hidden || rippleCalm(doc)) { flush(); return begin(...names) }
    show(); fit()
    root.dataset.styleSweep = ''
    let vt
    try { vt = doc.startViewTransition(flush) } catch { delete root.dataset.styleSweep; flush(); return begin(...names) }
    const mine = cover = {vt, anim: null}
    vt.ready.then(() => {
      if (cover !== mine) return
      begin(...names)
      const R = state.maxRadius * h
      mine.anim = root.animate({clipPath: ['circle(0px at 50% 50%)', `circle(${R}px at 50% 50%)`]}, {duration: 1000, fill: 'both', pseudoElement: '::view-transition-new(root)'})
      mine.anim.pause(); mine.anim.currentTime = state.radius / state.maxRadius * 1000
    }).catch(() => { if (cover === mine) { uncover(); flush(); begin(...names) } })
    vt.finished.catch(() => {}).then(() => { if (cover !== mine) return; uncover(); if (jobs.length && !state.active) launch() })
  }
  function uncover() {
    if (!cover) return
    const {vt, anim} = cover
    cover = null; anim?.cancel(); vt.skipTransition(); delete root.dataset.styleSweep
  }
  // While a View Transition runs the browser gives every press to <html>, a press on Stop too. So the first press ends it
  // and goes to what lies under the finger. The ring runs on over the new skin.
  const onPointerDown = e => { pressed = Boolean(cover) && e.target === root; if (cover) { uncover(); flush() } }
  const onClick = e => {
    if (!pressed) return
    pressed = false
    const under = e.isTrusted && e.target === root ? doc.elementFromPoint(e.clientX, e.clientY)?.closest('button,a,label,input,select,textarea,summary,[role],canvas') : null
    if (under) { e.stopImmediatePropagation(); under.focus?.({preventScroll: true}); under.click() }
  }
  view.addEventListener('pointerdown', onPointerDown, true)
  view.addEventListener('click', onClick, true)

  const api = {
    state,
    get active() { return state.active }, get covered() { return Boolean(cover) }, get layers() { return layers.length },
    setSymbolsEnabled(on) { symbols = Boolean(on) },
    trigger({fromId, toId, source = null, filter = '', calm = false} = {}) {
      if (calm || fromId === toId || doc.hidden || rippleCalm(doc)) return false
      if (source) freeze(source, filter)
      begin(fromId, toId)
      return true
    },
    sweep(paint, {fromId, toId, calm = false} = {}) {
      jobs.push(paint)
      if (calm || fromId === toId || doc.hidden || rippleCalm(doc)) { flush(); return false }
      names = [fromId, toId]
      if (!cover) launch()
      return true
    },
    dispose() {
      jobs = []; end(); canvas?.remove()
      view.removeEventListener?.('pointerdown', onPointerDown, true)
      view.removeEventListener?.('click', onClick, true)
      overlays.delete(doc)
    },
  }
  overlays.set(doc, api)
  return api
}
