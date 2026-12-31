// The Genie: he floats beside you, talks to you, pulls faces at what you do, and is the menu. The same one on every screen: World Tree,
// Home Room and Arcane Arena. He is a shortcut button: tap for the ring, hold for your favourite, drag to park. This file joins his parts:
// state what he is doing, faces his face, lines his words, menu what is in the ring, ring how it lies, body the symbols he is made of.
import FORMS from '../genie-forms.json' with {type: 'json'}
import CSS from './genie.css?raw'
import {createPantheonStyleController} from './pantheon-styles.mjs'
import {createScreenRippleOverlay} from './style-ripple.mjs'
import {createMorphCursorOverlay} from './morph-cursors.mjs'
// Vite inlines the second sheet into offline builds. Plain Node has no CSS loader for skins.
const skins = import.meta.env ? import.meta.glob('./pantheon-skins.css', {query: '?raw', import: 'default', eager: true})['./pantheon-skins.css'] : ''
import {createBlobStateMachine} from './state.mjs'
import {createAsciiFaceController} from './faces.mjs'
import {createLines} from './lines.mjs'
import {createGenieBody, formShape, blobShape, windowShape, ringShape, model3DShape} from './body.mjs'
import {homeForm, repertoire} from './morph3d.mjs'
import {createRing, findItem} from './ring.mjs'
import {createMenu} from './menu.mjs'
import {parkAt, spotOf} from './park.mjs'

const FORM = new Map(FORMS.map(f => [f.id, f]))
/** What he does with himself when nothing happens: a shape, and the subject he talks about meanwhile. */
const ACTS = ['yawn', 'tapping', 'juggling', 'yo-yo', 'whistle', 'bubblegum', 'headstand', 'snooze', 'wiping', 'chasing', 'love', 'confusion'], POSES = ['calm', 'shyness', 'pride', 'classic', 'wispy', 'lanky', 'chibi', 'segmented', 'teardrop', 'puffy', 'hourglass', 'broad', 'ribbon']
/** What he makes of something: his face, how hard he is squashed, how likely he says something, and a shape for the big moments. */
const REACT = {
  punch: ['effort', .34, .3], miss: ['cheeky', .12, .12], ko: ['yay', .5, .7, 'joy'], kill: ['yay', .6, .9, 'excitement'], cast: ['shock', .3, .22], hurt: ['effort', .55, .5, 'fear'], down: ['cry', .7, 1, 'sadness'], wanted: ['shock', .5, .9, 'fear'], calm: ['proud', .2, .8, 'calm'],
  place: ['happy', .14, .14], crack: ['cheeky', .16, .12], travel: ['yay', .4, 1], biome: ['shock', .45, 1, 'excitement'], night: ['cool', .25, 1], day: ['effort', .25, 1], theme: ['yay', .35, 1, 'pride'], done: ['yay', .5, 1, 'joy'], fail: ['cry', .35, 1, 'sadness'], poke: ['yay', .5, 0], quip: ['cheeky', .06, 1],
}
const SECONDS = {lots: 9, some: 48, news: Infinity}

const store = {get(k) { try { return JSON.parse(localStorage.getItem(k)) } catch { return null } }, set(k, v) { try { localStorage.setItem(k, JSON.stringify(v)) } catch { /* full or private: he remembers until the page closes */ } }}
/** Puts him on the page: his canvas, his button, his words and his ring. */
function stand(live) {
  const make = (tag, id, props = {}) => { const e = document.createElement(tag); e.id = id; for (const [k, v] of Object.entries(props)) e.setAttribute(k, v); document.body.append(e); return e }
  const style = document.createElement('style'); style.textContent = CSS + '\n' + skins; document.head.append(style)
  const canvas = make('canvas', 'genie-ink', {'aria-hidden': 'true'}), root = make('div', 'genie-ring', {role: 'menu', hidden: ''}), note = make('p', 'genie-note', {hidden: '', 'aria-hidden': 'true'})
  const button = make('button', 'genie', {type: 'button', 'aria-label': 'Pocket Troll Menu', 'aria-expanded': 'false', 'aria-controls': 'genie-ring', 'aria-haspopup': 'menu'})
  note.append(document.createElement('b'), document.createElement('span'))
  return {canvas, root, note, button, bubble: make('p', 'genie-says', {'aria-hidden': 'true'}), live: live ?? make('p', 'genie-live', {role: 'status'}), edge: make('i', 'genie-edge', {'aria-hidden': 'true'})}
}

/** place: 'tree' | 'home' | 'arena'. menu: see menu.mjs, all but `from` and `genie`. size(): how tall he floats; spot: where, until he is parked. still(): no movement now.
 *  onPoke(page): he was clicked, and page is what he had just offered, if anything. onRing(open): the ring came or went. busy(): the player has his hands full, so no small talk.
 *  reading(): a page is open under him, so no small talk that would cover it; news still shows.
 *  facts(): things he may mention. about(): a line for the middle of the ring. rect(): where the open page lies. */
export function createGenie({place: where, menu: what, live: ear, lean, size, spot = null, still = () => false, onPoke, onWorldStyle, onAppearanceChange, onStyleChange, onRing = () => {}, busy = () => false, reading = () => false, facts = () => [], about, rect, rng = Math.random}) {
  const {canvas, root, note, button, bubble, live, edge} = stand(ear), wants = matchMedia('(prefers-reduced-motion: reduce)')
  let calm = wants.matches || still(), parked = store.get('hexgenie-park'), favourite = store.get('hexgenie-favourite'), picking = false, wasOpen = false, drawn = ''
  const body = createGenieBody({canvas, lean, calm: () => calm}), lines = createLines(rng, where), roams = where === 'tree'
  if (!spotOf(parked)) parked = null
  if (typeof favourite?.id !== 'string' || typeof favourite.label !== 'string') favourite = null
  /** What a notch or a rounded corner takes: [top, right, bottom, left]. */
  const safe = () => { const s = getComputedStyle(edge); return [s.paddingTop, s.paddingRight, s.paddingBottom, s.paddingLeft].map(v => parseFloat(v) || 0) }
  const face = createAsciiFaceController({rng}), at = {x: 0, y: 0, vx: 0, vy: 0, scale: 1, squash: 0, vs: 0}, mouse = {x: -1e4, y: -1e4, t: -99}, turn = {x: 0, y: 0}
  let t = 0, act = null, actT = 0, nextAct = 9, chat = 'lots', nextTalk = 6, lastTopic = -99, said = null, waiting = null, blob = 0, blobT = 0, stopped = false, fitted = '', later = null, offer = null, offerTill = 0
  try { const c = localStorage.getItem('hexgenie-chat'); if (c in SECONDS) chat = c } catch { /* no memory here */ }
  const tall = size ?? (() => Math.min(innerWidth, innerHeight) * (innerWidth < 700 ? .27 : .29))
  let model = null, until = 0
  const modelShape = height => model3DShape(model, height, lean ? 768 : 1024)
  function morphTo(id, {hold = true} = {}) {
    const entry = repertoire.get(id)
    if (!entry) return null
    model = entry; until = hold ? Infinity : t + 4 + rng() * 2
    act = later = null; drawn = ''
    wear(); body.stir(.85)
    return entry
  }
  function clearMorph() {
    model = act = later = null; until = 0; drawn = ''
    nextAct = t + 8 + rng() * 10
    wear()
  }
  function randomModel(category) {
    const pool = category ? repertoire.byCategory(category) : repertoire.list()
    const choices = pool.length > 1 && model ? pool.filter(e => e.id !== model.id) : pool
    return choices[Math.floor(rng() * choices.length)]
  }
  const brain = createBlobStateMachine({morph: calm ? .01 : .5, rng, onChange(now, was) {
    face.stare(now === 'FOURTH_WALL_STARE')
    if (now === 'FOURTH_WALL_STARE') { act = null; wear(); if (chat !== 'news' && !busy() && !ring.open) talk(rng() < .5 ? 'ask' : 'stare') }
    if (now !== 'COMPANION_IDLE' || was === 'FOURTH_WALL_STARE') return
    act = null
    // What happened while he was still a window, he does now.
    if (later?.till > t && until !== Infinity) {
      const l = later; later = null; brain.react(l.secs)
      if (l.entry) return morphTo(l.entry.id, {hold: false})
      act = l.shape
    }
    wear()
  }})
  /** Puts on the shape for what he is doing now. */
  function wear() {
    if (where === 'home') {
      if (homeForm.entry !== model) {
        homeForm.pose = null
        homeForm.entry = model
        onAppearanceChange?.()
      }
    }
    if (ring.shape) {
      const preview = model && (ring.path.includes('forms3d') || ring.path.includes('styles13')) ? modelShape(ring.shape.tall * .7) : null
      return body.become(ringShape(ring.shape, blob, preview))
    }
    if (brain.menu !== null) { const r = rect(); fitted = [r.width, r.height, brain.menu].join(); return body.become(windowShape(r.width, r.height, brain.menu, body.unit)) }
    body.become(model ? modelShape(tall()) : act ? formShape(FORM.get(act), tall() * 1.25) : blobShape(tall(), blob))
  }
  const show = (text, secs, mood, important, page) => { said = {text, n: 0, left: secs, important}; offer = page; offerTill = Infinity; bubble.textContent = ''; bubble.classList.add('on'); bubble.classList.toggle('ask', !!page); if (mood) face.flash(mood, Math.min(secs, 3)) }
  /** Small talk. It waits for real news to finish, and never goes to a screen reader. With only the news on, there is none, whoever asks for it. */
  function talk(topic, line = lines.pick(topic)) { if (!line || chat === 'news') return; if (reading()) { nextTalk = t + 6; return } if (said?.important) waiting = {...line, till: t + 7}; else show(line.text, 1.8 + line.text.length * .055 + (line.page ? 1.5 : 0), line.mood, false, line.page); nextTalk = t + SECONDS[chat] * (.75 + rng() * .5) }
  function idle(dt) {
    if (model && t >= until) clearMorph()
    if (!model && (blobT -= dt) < 0 && !act && !brain.menu && !calm) { blobT = 2.6; blob = (blob + 1) % 7; if (brain.state !== 'COMPANION_REACTIVE') wear() }
    if (ring.open || drag) return
    if (brain.state !== 'COMPANION_IDLE') return
    if (act && (actT -= dt) < 0) { act = null; nextAct = t + 8 + rng() * 10; wear() }
    if (busy()) { if (act) { act = null; wear() } return }
    if (!model && !act && t > nextAct && !calm) {
      if (rng() < .3) { const pick = randomModel(); if (pick) { face.flash('grin'); return morphTo(pick.id, {hold: false}) } }
      const name = rng() < .7 ? ACTS[Math.floor(rng() * ACTS.length)] : POSES[Math.floor(rng() * POSES.length)]
      if (name === 'chasing' && (!roams || t - mouse.t > 6)) return void (nextAct = t + 2)
      act = 'genie-' + name; actT = 5.5 + rng() * 3; wear(); if (chat === 'lots' && lines.has(name) && !said) return talk(rng() < .5 ? 'ask' : name)
    }
    if (t > nextTalk && !said && !waiting) { const f = facts(), dice = rng(); dice < .75 ? talk('ask') : dice < .87 && f.length ? talk('fact', {text: f[Math.floor(rng() * f.length)], mood: 'grin'}) : talk('idle') }
  }
  /** Where he wants to be: beside the play, nearer for a stare, on the page while he is one. */
  function goal() {
    const w = innerWidth, h = innerHeight, T = tall(), at = parked ?? spot
    if (drag) return [drag.x, drag.y, 1]
    if (ring.shape) return [ring.x, ring.y - 34, 1]
    if (brain.menu !== null) { const r = rect(); return [r.left + r.width / 2, r.top + r.height / 2, 1] }
    if (at) { const k = brain.state === 'FOURTH_WALL_STARE' ? 1.45 : 1; if (act !== 'genie-chasing') return [...parkAt(at, {w, h, safe: insets, bw: T * .84 * k, bh: T * k}), k] }
    if (brain.state === 'FOURTH_WALL_STARE') return [w - T * 1.35, h * .46, 1.62]
    if (act === 'genie-chasing' && t - mouse.t < 6) return [clamp(mouse.x + T * .5, T * .5, w - T * .4), clamp(mouse.y, T * .6, h - T * .6), .8]
    return [w - T * (w < 700 ? .5 : .6), h * (w < 700 ? .3 : .4), 1]
  }
  const clamp = (v, a, b) => Math.max(a, Math.min(b, v))
  function frame(dt) {
    t += dt; calm = wants.matches || still(); brain.update(dt); face.update(dt); idle(dt)
    if (brain.menu !== null) { const r = rect(); if (fitted !== [r.width, r.height, brain.menu].join()) wear() }
    const [gx, gy, gs] = goal(), menu = brain.menu !== null, held = menu || ring.open || drag, k = held ? 150 : 46, damp = held ? 21 : 9.5, bob = held || calm ? 0 : Math.sin(t * 1.7) * tall() * .045
    if (calm) { at.x = gx; at.y = gy; at.scale = gs; at.squash = at.vx = at.vy = at.vs = 0 } else {
      at.vx += ((gx + (held ? 0 : turn.x + Math.sin(t * .8) * (roams ? 5 : 2)) - at.x) * k - at.vx * damp) * dt; at.vy += ((gy + bob + (held ? 0 : turn.y) - at.y) * k - at.vy * damp) * dt; at.x += at.vx * dt; at.y += at.vy * dt
      at.scale += (gs - at.scale) * (1 - Math.exp(-dt * 5)); at.vs += (-at.squash * 210 - at.vs * 9) * dt; at.squash += at.vs * dt; turn.x *= Math.exp(-dt * 4); turn.y *= Math.exp(-dt * 4)
    }
    const sq = held ? 0 : at.squash, x = at.x, y = at.y, near = t - mouse.t < 3 && brain.state !== 'FOURTH_WALL_STARE'
    // He looks at the pointer when it moves, else at the middle of the screen, where the player is looking; in a stare straight out of it.
    const lx = near ? mouse.x : innerWidth * .4, ly = near ? mouse.y : innerHeight * .5, far = Math.hypot(lx - x, ly - y) || 1, look = brain.state === 'FOURTH_WALL_STARE' ? [0, 0] : [(lx - x) / far, (ly - y) / far]
    if (said && !said.important && reading()) { said = null; offerTill = 0; face.talk(false); bubble.classList.remove('on') }
    if (said) {
      said.n = calm ? said.text.length : said.n + dt * (said.important ? 95 : 48); const text = said.text.slice(0, Math.floor(said.n)); if (bubble.textContent !== text) bubble.textContent = text
      face.talk(said.n < said.text.length); if (said.n >= said.text.length && (said.left -= dt) < 0) { said = null; offerTill = t + 3; bubble.classList.remove('on') }
    } else if (waiting) { const w = waiting; waiting = null; if (w.till > t) talk('', w) }
    // Left alone he fades, as a shortcut button does; one word or one move and he is all there.
    const dim = !held && !said && !act && !model && !body.rippling && brain.quiet > 5 && brain.state === 'COMPANION_IDLE'; canvas.classList.toggle('dim', dim)
    // When nothing may move, nothing is drawn again until something is different.
    const now = calm ? [x, y, at.scale, face.text, !!said, act, model?.id, blob, brain.menu, fitted, ring.path, ring.shape?.iw, innerWidth, innerHeight, inked, look.map(v => v.toFixed(1)), dim].join() : ''
    if (!calm || now !== drawn) {
      const pose = {x, y, vx: at.vx, vy: at.vy, squash: sq, stare: brain.state === 'FOURTH_WALL_STARE',
        scale: at.scale, sx: 1 + sq * .55, sy: 1 - sq * .5, look, text: face.text, expression: face.expression, loud: face.loud || !!said, act, mouse: t - mouse.t < 1.2 ? [mouse.x, mouse.y] : null}
      if (where === 'home' && model) homeForm.pose = pose
      body.draw(calm ? 1 : dt, pose)
    }
    drawn = now; place(menu, x, y); return dim
  }
  /** The bubble and the real button follow him. */
  function place(menu, x, y) {
    const r = menu ? rect() : null, T = (ring.shape?.tall ?? tall()) * at.scale, u = body.unit, hx = menu ? r.left + r.width * .74 : x, hy = menu ? r.top - u * 4.2 : y - T * .1, bw = menu ? u * 21 : Math.max(44, T * .8), bh = menu ? u * 15 : Math.max(44, T)
    button.style.transform = `translate(${clamp(hx - bw / 2, 0, innerWidth - bw).toFixed(1)}px,${clamp(hy - bh / 2 + (ring.shape ? 6 : 0), 0, innerHeight - bh).toFixed(1)}px)`; button.style.width = bw.toFixed(0) + 'px'; button.style.height = (ring.shape ? bh + 26 : bh).toFixed(0) + 'px'
    const [top, , , left] = insets, s = bubble.style, over = ring.open
    bubble.classList.toggle('over', over)
    if (over) { s.left = '50%'; s.right = s.bottom = 'auto'; s.top = top + 6 + 'px'; s.maxWidth = Math.min(420, innerWidth - 20) + 'px'; bubble.hidden = !ring.shape || ring.y - ring.shape.hh < top + 44; note.style.left = ring.x + 'px'; note.style.top = (ring.y - 34 + T * .5 + 24).toFixed(0) + 'px'; note.style.width = ring.shape ? Math.max(96, 2 * (ring.shape.rings[0][0] * .85 - ring.shape.iw / 2) - 8) + 'px' : ''; return }
    bubble.hidden = false
    // He talks towards the middle of the screen, from whichever side he sits on.
    const flip = !menu && hx < innerWidth / 2, off = (flip ? hx : innerWidth - hx) + bw * .5 + 6; bubble.classList.toggle('flip', flip)
    s.left = flip ? off.toFixed(1) + 'px' : 'auto'; s.right = flip ? 'auto' : off.toFixed(1) + 'px'; s.maxWidth = Math.max(130, Math.min(330, innerWidth - off - 10)).toFixed(0) + 'px'
    if (menu) { s.top = 'auto'; s.bottom = (innerHeight - r.top + u * 1.8).toFixed(1) + 'px' } else { s.bottom = 'auto'; s.top = Math.min(innerHeight - 110, Math.max(top + 8, hy - T * .3)).toFixed(1) + 'px' }
  }

  // ---- the shortcut button
  let drag = null, down = null, spent = false, insets = safe(), inked = 0
  const ring = createRing({root, note, button, safe: () => insets, about, menu: () => rooms(),
    hover: i => { if (i.quip) api.react('quip', {line: i.quip}) }, refuse: i => api.say(i.off),
    /** While he waits for a favourite, a choice is only remembered. */
    leaf(i) {
      if (!picking || i.id.startsWith('fav-')) return false
      picking = false; favourite = {id: i.id, label: i.label}; store.set('hexgenie-favourite', favourite); ring.close(true); api.say(`Got it: ${i.label}. Hold me and I open it.`); return true
    },
    changed() {
      const on = ring.open; canvas.classList.toggle('ring', on); if (!on) picking = false
      button.textContent = on ? ring.deep ? '< back' : 'close' : ''; button.setAttribute('aria-expanded', on); button.setAttribute('aria-label', on ? ring.deep ? 'Back' : 'Close the Pocket Troll Menu' : 'Pocket Troll Menu')
      act = null; if (on && !wasOpen) { brain.activity(); if (rng() < .6) talk('ring') } wear(); body.stir(.6)
      if (on !== wasOpen) { wasOpen = on; if (!on) at.scale = 1; onRing(on) }
    }})
  function openRing(path) { document.exitPointerLock?.(); if (brain.menu !== null) api.open(null); [ring.x, ring.y] = [at.x, at.y]; ring.show(path) }
  function hold() {
    if (ring.open || brain.menu !== null) return
    spent = true; at.vs += 14
    if (!favourite) { api.pickFavourite(); return }
    api.openFavourite()
  }
  button.addEventListener('pointerdown', e => {
    spent = false; if (e.button || ring.open || brain.menu !== null) return
    try { button.setPointerCapture(e.pointerId) } catch { /* it is already gone */ }
    down = {x: e.clientX, y: e.clientY, dx: at.x - e.clientX, dy: at.y - e.clientY, timer: setTimeout(() => { down = null; hold() }, 550)}
  })
  button.addEventListener('pointermove', e => {
    if (!down) return
    if (!drag && Math.hypot(e.clientX - down.x, e.clientY - down.y) < 9) return
    clearTimeout(down.timer); drag = {x: e.clientX + down.dx, y: e.clientY + down.dy}; brain.activity()
  })
  const drop = e => { if (!down) return; clearTimeout(down.timer); down = null; if (!drag) return; spent = true; if (e.type === 'pointerup') api.park(spotOf(drag, {w: innerWidth, h: innerHeight})); drag = null }
  for (const n of ['pointerup', 'pointercancel', 'lostpointercapture']) button.addEventListener(n, drop)
  button.addEventListener('contextmenu', e => e.preventDefault())
  button.addEventListener('click', e => {
    if (spent && e.detail) { spent = false; return }                 // the end of a hold or of a drag, not a tap
    at.vs += 9; if (ring.open) return ring.back()
    const page = brain.menu === null && t < offerTill ? offer : undefined; onPoke ? onPoke(page) : openRing()
  })

  addEventListener('resize', () => { body.size(); insets = safe(); ring.fresh(true); wear(); [at.x, at.y] = goal(); place(brain.menu !== null, at.x, at.y) })
  addEventListener('pointermove', e => { mouse.x = e.clientX; mouse.y = e.clientY; if (document.pointerLockElement) mouse.t = -99; else mouse.t = t }, {passive: true})
  for (const e of ['pointerdown', 'keydown', 'wheel']) addEventListener(e, () => brain.activity(), {passive: true, capture: true})
  document.fonts?.ready.then(() => { body.ink(); inked++ })
  // Beside a page that stands still he is drawn less often once he has faded, so an idle desk stays idle.
  let last = performance.now()
  // Where nothing may move he asks for no picture at all: he only looks, a few times a second, whether something is different.
  const next = slow => calm && !roams ? setTimeout(() => loop(performance.now()), held() ? 40 : 160) : slow && !roams ? setTimeout(() => requestAnimationFrame(loop), 90) : requestAnimationFrame(loop)
  // Keep full 60 FPS during active Trollie interactions (ring, speaking, 3D morph, ripple); pace passive idle overlay in 3D Sandbox to 30 FPS to protect WebGL2 frame pacing.
  const loop = now => { if (stopped) return; const dt = Math.min(calm && !roams ? .25 : .05, (now - last) / 1000); const passiveOverlay = roams && !held() && !model && !body.rippling; if ((lean || passiveOverlay) && now - last < 32) return next(false); last = now; next(dt > 0 && frame(dt)) }
  const held = () => ring.open || drag || brain.menu !== null || !!said
  let storage, worldSymbols = true, explicitSymbols, cursorOverride = null
  try { storage = globalThis.localStorage } catch { /* file: storage can be blocked */ }
  let cursorEnabled = true
  try { if (storage?.getItem('hexgenie-morph-cursor') === '0') cursorEnabled = false } catch { /* private browsing */ }
  const screen = createScreenRippleOverlay({doc: document})
  const cursor = createMorphCursorOverlay({doc: document, win: globalThis, enabled: cursorEnabled, calm: () => calm})
  function syncCursor(override = cursorOverride) {
    cursorOverride = override
    const cur = styles?.current
    const hasPantheon = cur && (cur.morphEntity !== 'default' || cur.presetId !== 'default' || cur.trackA !== 'default' || cur.trackB !== 'default')
    cursor.setStyle(hasPantheon ? cur : (override ?? cur ?? 'cursor_wireframe'))
  }
  function syncSymbols() {
    screen.setSymbolsEnabled(explicitSymbols !== false)
    body.setSymbolsEnabled(explicitSymbols ?? (worldSymbols || !!body.style))
    drawn = ''
  }
  const styles = createPantheonStyleController({doc: document, storage,
    /** The worlds and the room make their own wave from their own picture; the page around them needs this one. */
    swap(layer, paint, fromId, toId) {
      if (layer === 'trackA' && (onWorldStyle || document.getElementById('roomCanvas'))) return paint()
      screen.sweep(paint, {fromId, toId, calm: wants.matches || still()})
    },
    onTrackA(style) {
      if (onWorldStyle) onWorldStyle(style)
      else {
        const root = document.documentElement
        if (style) root?.style.setProperty('--pantheon-world-filter', style.cssFilter)
        else root?.style.removeProperty('--pantheon-world-filter')
        onAppearanceChange?.()
      }
      syncCursor()
      onStyleChange?.(styles?.current ?? null)
    },
    onTrackB() {
      syncCursor()
      onStyleChange?.(styles?.current ?? null)
    },
    onEntity(style) {
      body.setStyle(style)
      if (where === 'home') { homeForm.style = style; onAppearanceChange?.() }
      syncSymbols()
      syncCursor()
      onStyleChange?.(styles?.current ?? null)
    },
  })
  syncCursor()
  const api = {
    styles, cursor, setStyle: styles.applyPreset, setTrackA: styles.setTrackA, setTrackB: styles.setTrackB,
    setEntityStyle: styles.setEntityStyle, nextStyle: styles.nextPreset, resetStyle: styles.reset,
    randomizeStyle: (random = rng) => styles.randomize(random),
    get currentStyle() { return styles.current },
    get cursorEnabled() { return cursor.enabled },
    setCursorStyle(next) { syncCursor(next); return cursor.style },
    setCursorEnabled(next) {
      cursorEnabled = Boolean(next)
      cursor.setEnabled(cursorEnabled)
      try { storage?.setItem('hexgenie-morph-cursor', cursorEnabled ? '1' : '0') } catch { /* private browsing */ }
      ring.fresh()
      return cursorEnabled
    },
    repertoire, morphTo, clearMorph,
    get currentModel3D() { return model },
    morphNext(category) { return morphTo(repertoire.next(model?.id, category)?.id) },
    morphRandom(category) { return morphTo(randomModel(category)?.id) },
    registerModel3D(input, meta) {
      const entry = repertoire.register(input, meta)
      if (entry.id === model?.id) { model = entry; drawn = ''; wear() }
      return entry
    },
    brain, face, ring, get favourite() { return favourite }, get parked() { return parked }, get chat() { return chat }, get act() { return act },
    get symbolsEnabled() { return body.symbolsEnabled },
    setSymbolsEnabled(on) { explicitSymbols = Boolean(on); syncSymbols() },
    setWorldSymbols(on) { worldSymbols = Boolean(on); syncSymbols() },
    setChat(v) { if (!(v in SECONDS)) return; chat = v; nextTalk = t + SECONDS[v]; try { localStorage.setItem('hexgenie-chat', v) } catch { /* no memory here */ } },
    /** The ring, or one of its sections. */
    openRing: (path = []) => openRing(path),
    /** To an edge {side, k}, or null for his usual spot. */
    park(p) { parked = p; store.set('hexgenie-park', p) },
    pickFavourite() { picking = true; if (!ring.open) openRing([]); else while (ring.deep) ring.back(); api.say('Pick anything. Hold me later and I open it.') },
    openFavourite() {
      const i = favourite && findItem(rooms(), favourite.id)
      if (!i) return api.say(favourite ? `${favourite.label} is not on this screen.` : 'Pick a favourite first.')
      if (i.items) return api.say('Pick a favourite first.')
      i.off ? api.say(i.off) : i.run()
    },
    /** News: he says it, and so does a screen reader. */
    say(text, ms = 4200) { waiting = null; live.textContent = text; show(text, ms / 1000, null, true) },
    /** He turns into this page, or back into himself with null. */
    open(page) { const was = brain.menu; act = null; if (page === null ? brain.close() : brain.open(page)) { wear(); body.stir(1); button.setAttribute('aria-expanded', page !== null); button.setAttribute('aria-label', page === null ? 'Pocket Troll Menu' : 'Close the Pocket Troll Menu'); if (chat !== 'news') { if (page === null) { if (!ring.open) talk('close') } else if (was === null && rng() < .45) talk('open'); else talk(page === 'realm' ? 'realm_desk' : lines.has(page) ? page : 'open') } } },
    /** Something happened. kind: a key of REACT; topic: which lines, if not the kind's own; form: a shape for it. */
    react(kind, {topic = kind, form, line} = {}) {
      const r = REACT[kind]; if (!r) return
      const [mood, squash, chance, big] = r; at.vs += squash * 26 * (rng() < .3 ? -1 : 1); face.flash(mood, 1.5); body.stir(squash * 1.2)
      const shape = form && FORM.has(form) ? form : big ? 'genie-' + big : null
      const secs = form ? 4.2 : big ? 2.4 : 1.3
      const free = brain.react(secs)
      if (!calm && !ring.open && until !== Infinity) {
        const entry = form ? repertoire.get(form.replace(/^genie-as-/, '')) : big && rng() < .3 ? randomModel() : null
        if (!free) { if (shape || entry) later = {shape, entry, secs, till: t + 1.2} }
        else if (entry) morphTo(entry.id, {hold: false})
        else if (shape !== act && !model) { act = shape; wear() }
      }
      if (chat === 'news' || rng() > chance || kind !== 'quip' && chance < 1 && t - lastTopic < 5) return
      lastTopic = t; talk(topic, line ? {text: line, mood} : lines.pick(topic))
    },
    /** The player moves: he hangs behind a little. */
    drift(x, y) { if (calm || ring.open) return; turn.x = clamp(turn.x + x, -90, 90); turn.y = clamp(turn.y + y, -60, 60); if (Math.abs(x) + Math.abs(y) > .4) brain.activity() },
    talk, dispose() { stopped = true; cursor.dispose(); if (where === 'home') homeForm.entry = homeForm.pose = homeForm.style = null },
  }
  const rooms = createMenu({...what, from: where === 'flat' ? 'arena' : where, genie: api})
  body.size(); [at.x, at.y] = goal(); wear(); requestAnimationFrame(loop)
  return api
}
