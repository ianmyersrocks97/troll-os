// The Genie: he floats beside you, talks to you, pulls faces at what you do, and is the menu. This file joins his parts:
// state.js what he is doing, faces.js his face, lines.js his words, menus.js what he can offer, body.js the symbols he is made of.
import FORMS from '../../../../scaffold/interface/genesis/genie-forms.json'
import {createBlobStateMachine} from './state.js'
import {createAsciiFaceController} from './faces.js'
import {createLines} from './lines.js'
import {createGenieBody, formShape, blobShape, windowShape} from './body.js'

const FORM = new Map(FORMS.map(f => [f.id, f]))
/** What he does with himself when nothing happens: a shape, and the subject he talks about meanwhile. */
const ACTS = ['yawn', 'tapping', 'juggling', 'yo-yo', 'whistle', 'bubblegum', 'headstand', 'snooze', 'wiping', 'chasing', 'love', 'confusion'], POSES = ['calm', 'shyness', 'pride', 'classic', 'wispy', 'lanky', 'chibi', 'segmented', 'teardrop', 'puffy', 'hourglass', 'broad', 'ribbon']
/** What he makes of something: his face, how hard he is squashed, how likely he says something, and a shape for the big moments. */
const REACT = {
  punch: ['effort', .34, .3], miss: ['cheeky', .12, .12], ko: ['yay', .5, .7, 'joy'], kill: ['yay', .6, .9, 'excitement'], cast: ['shock', .3, .22], hurt: ['effort', .55, .5, 'fear'], down: ['cry', .7, 1, 'sadness'], wanted: ['shock', .5, .9, 'fear'], calm: ['proud', .2, .8, 'calm'],
  place: ['happy', .14, .14], crack: ['cheeky', .16, .12], travel: ['yay', .4, 1], biome: ['shock', .45, 1, 'excitement'], night: ['cool', .25, 1], day: ['effort', .25, 1], theme: ['yay', .35, 1, 'pride'], done: ['yay', .5, 1, 'joy'], fail: ['cry', .35, 1, 'sadness'], poke: ['yay', .5, 0], quip: ['cheeky', .06, 1],
}
const SECONDS = {lots: 9, some: 48, news: Infinity}

/** onPoke(page): he was clicked, and page is what he had just offered, if anything. busy(): the player has his hands full, so no small talk. facts(): things he may mention. rect(): where the open page lies. */
export function createGenie({canvas, button, bubble, live, lean, onPoke, busy = () => false, facts = () => [], rect, rng = Math.random}) {
  const calm = matchMedia('(prefers-reduced-motion: reduce)').matches, body = createGenieBody({canvas, lean, calm}), lines = createLines(rng)
  const face = createAsciiFaceController({rng}), at = {x: 0, y: 0, vx: 0, vy: 0, scale: 1, squash: 0, vs: 0}, mouse = {x: -1e4, y: -1e4, t: -99}, turn = {x: 0, y: 0}
  let t = 0, act = null, actT = 0, nextAct = 9, chat = 'lots', nextTalk = 6, lastTopic = -99, said = null, waiting = null, blob = 0, blobT = 0, stopped = false, fitted = '', later = null, offer = null, offerTill = 0
  try { const c = localStorage.getItem('hexgenie-chat'); if (c in SECONDS) chat = c } catch { /* no memory here */ }
  const tall = () => Math.min(innerWidth, innerHeight) * (innerWidth < 700 ? .27 : .29)
  const brain = createBlobStateMachine({morph: calm ? .01 : .5, rng, onChange(now, was) {
    face.stare(now === 'FOURTH_WALL_STARE')
    if (now === 'FOURTH_WALL_STARE') { act = null; wear(); if (chat !== 'news' && !busy()) talk(rng() < .5 ? 'ask' : 'stare') }
    if (now !== 'COMPANION_IDLE' || was === 'FOURTH_WALL_STARE') return
    act = null
    // What happened while he was still a window, he does now.
    if (later?.till > t) { const l = later; later = null; brain.react(l.secs); act = l.shape }
    wear()
  }})
  /** Puts on the shape for what he is doing now. */
  function wear() {
    if (brain.menu !== null) { const r = rect(); fitted = [r.width, r.height, brain.menu].join(); return body.become(windowShape(r.width, r.height, brain.menu, body.unit)) }
    body.become(act ? formShape(FORM.get(act), tall() * 1.25) : blobShape(tall(), blob))
  }
  const show = (text, secs, mood, important, page) => { said = {text, n: 0, left: secs, important}; offer = page; offerTill = Infinity; bubble.textContent = ''; bubble.classList.add('on'); bubble.classList.toggle('ask', !!page); if (mood) face.flash(mood, Math.min(secs, 3)) }
  /** Small talk. It waits for real news to finish, and never goes to a screen reader. With only the news on, there is none, whoever asks for it. */
  function talk(topic, line = lines.pick(topic)) { if (!line || chat === 'news') return; if (said?.important) waiting = {...line, till: t + 7}; else show(line.text, 1.8 + line.text.length * .055 + (line.page ? 1.5 : 0), line.mood, false, line.page); nextTalk = t + SECONDS[chat] * (.75 + rng() * .5) }
  function idle(dt) {
    if ((blobT -= dt) < 0 && !act && !brain.menu && !calm) { blobT = 2.6; blob = (blob + 1) % 7; if (brain.state !== 'COMPANION_REACTIVE') body.become(blobShape(tall(), blob)) }
    if (brain.state !== 'COMPANION_IDLE') return
    if (act && (actT -= dt) < 0) { act = null; nextAct = t + 8 + rng() * 10; wear() }
    if (busy()) { if (act) { act = null; wear() } return }
    if (!act && t > nextAct && !calm) {
      const name = rng() < .7 ? ACTS[Math.floor(rng() * ACTS.length)] : POSES[Math.floor(rng() * POSES.length)]
      if (name === 'chasing' && t - mouse.t > 6) return void (nextAct = t + 2)
      act = 'genie-' + name; actT = 5.5 + rng() * 3; wear(); if (chat === 'lots' && lines.has(name) && !said) return talk(rng() < .5 ? 'ask' : name)
    }
    if (t > nextTalk && !said && !waiting) { const f = facts(), dice = rng(); dice < .75 ? talk('ask') : dice < .87 && f.length ? talk('fact', {text: f[Math.floor(rng() * f.length)], mood: 'grin'}) : talk('idle') }
  }
  /** Where he wants to be: beside the play, nearer for a stare, on the page while he is one. */
  function goal() {
    const w = innerWidth, h = innerHeight, T = tall()
    if (brain.menu !== null) { const r = rect(); return [r.left + r.width / 2, r.top + r.height / 2, 1] }
    if (brain.state === 'FOURTH_WALL_STARE') return [w - T * 1.35, h * .46, 1.62]
    if (act === 'genie-chasing' && t - mouse.t < 6) return [clamp(mouse.x + T * .5, T * .5, w - T * .4), clamp(mouse.y, T * .6, h - T * .6), .8]
    return [w - T * (w < 700 ? .5 : .6), h * (w < 700 ? .3 : .4), 1]
  }
  const clamp = (v, a, b) => Math.max(a, Math.min(b, v))
  function frame(dt) {
    t += dt; brain.update(dt); face.update(dt); idle(dt)
    if (brain.menu !== null) { const r = rect(); if (fitted !== [r.width, r.height, brain.menu].join()) wear() }
    const [gx, gy, gs] = goal(), menu = brain.menu !== null, k = menu ? 150 : 46, damp = menu ? 21 : 9.5, bob = menu || calm ? 0 : Math.sin(t * 1.7) * tall() * .045
    if (calm) { at.x = gx; at.y = gy; at.scale = gs; at.squash = 0 } else {
      at.vx += ((gx + (menu ? 0 : turn.x + Math.sin(t * .8) * 5) - at.x) * k - at.vx * damp) * dt; at.vy += ((gy + bob + (menu ? 0 : turn.y) - at.y) * k - at.vy * damp) * dt; at.x += at.vx * dt; at.y += at.vy * dt
      at.scale += (gs - at.scale) * (1 - Math.exp(-dt * 5)); at.vs += (-at.squash * 210 - at.vs * 9) * dt; at.squash += at.vs * dt; turn.x *= Math.exp(-dt * 4); turn.y *= Math.exp(-dt * 4)
    }
    const sq = menu ? 0 : at.squash, x = at.x, y = at.y, near = t - mouse.t < 3 && brain.state !== 'FOURTH_WALL_STARE'
    // He looks at the pointer when it moves, else at the middle of the screen, where the player is looking; in a stare straight out of it.
    const lx = near ? mouse.x : innerWidth * .4, ly = near ? mouse.y : innerHeight * .5, far = Math.hypot(lx - x, ly - y) || 1, look = brain.state === 'FOURTH_WALL_STARE' ? [0, 0] : [(lx - x) / far, (ly - y) / far]
    if (said) {
      said.n = calm ? said.text.length : said.n + dt * (said.important ? 95 : 48); const text = said.text.slice(0, Math.floor(said.n)); if (bubble.textContent !== text) bubble.textContent = text
      face.talk(said.n < said.text.length); if (said.n >= said.text.length && (said.left -= dt) < 0) { said = null; offerTill = t + 3; bubble.classList.remove('on') }
    } else if (waiting) { const w = waiting; waiting = null; if (w.till > t) talk('', w) }
    body.draw(dt, {x, y, scale: at.scale, sx: 1 + sq * .55, sy: 1 - sq * .5, look, text: face.text, loud: face.loud || !!said, act, mouse: t - mouse.t < 1.2 ? [mouse.x, mouse.y] : null})
    place(menu, x, y)
  }
  /** The bubble and the real button follow him. */
  function place(menu, x, y) {
    const r = menu ? rect() : null, T = tall() * at.scale, u = body.unit, hx = menu ? r.left + r.width * .74 : x, hy = menu ? r.top - u * 4.2 : y - T * .1, bw = menu ? u * 21 : T * .8, bh = menu ? u * 15 : T
    button.style.transform = `translate(${(hx - bw / 2).toFixed(1)}px,${(hy - bh / 2).toFixed(1)}px)`; button.style.width = bw.toFixed(0) + 'px'; button.style.height = bh.toFixed(0) + 'px'
    const right = innerWidth - hx + bw * .5 + 6; bubble.style.right = right.toFixed(1) + 'px'; bubble.style.maxWidth = Math.max(130, Math.min(330, innerWidth - right - 10)).toFixed(0) + 'px'
    if (menu) { bubble.style.top = 'auto'; bubble.style.bottom = (innerHeight - r.top + u * 1.8).toFixed(1) + 'px' } else { bubble.style.bottom = 'auto'; bubble.style.top = Math.max(8, hy - T * .3).toFixed(1) + 'px' }
  }
  addEventListener('resize', () => { body.size(); wear() })
  addEventListener('pointermove', e => { mouse.x = e.clientX; mouse.y = e.clientY; if (document.pointerLockElement) mouse.t = -99; else mouse.t = t }, {passive: true})
  for (const e of ['pointerdown', 'keydown', 'wheel']) addEventListener(e, () => brain.activity(), {passive: true, capture: true})
  document.fonts?.ready.then(() => body.ink())
  button.addEventListener('click', () => { at.vs += 9; onPoke(brain.menu === null && t < offerTill ? offer : undefined) })
  body.size(); [at.x, at.y] = goal(); wear()
  let last = performance.now()
  const loop = now => { if (stopped) return; requestAnimationFrame(loop); const dt = Math.min(.05, (now - last) / 1000); if (lean && now - last < 30) return; last = now; if (dt > 0) frame(dt) }
  requestAnimationFrame(loop)
  const api = {
    brain, face, get chat() { return chat }, get act() { return act },
    setChat(v) { if (!(v in SECONDS)) return; chat = v; nextTalk = t + SECONDS[v]; try { localStorage.setItem('hexgenie-chat', v) } catch { /* no memory here */ } },
    /** News: he says it, and so does a screen reader. */
    say(text, ms = 4200) { waiting = null; live.textContent = text; show(text, ms / 1000, null, true) },
    /** He turns into this page, or back into himself with null. */
    open(page) { const was = brain.menu; act = null; if (page === null ? brain.close() : brain.open(page)) { wear(); body.stir(1); button.setAttribute('aria-expanded', page !== null); button.setAttribute('aria-label', page === null ? 'Genie menu' : 'Close the Genie menu'); if (chat !== 'news') { if (page === null) talk('close'); else if (was === null && rng() < .45) talk('open'); else talk(page === 'realm' ? 'realm_desk' : lines.has(page) ? page : 'open') } } },
    /** Something happened. kind: a key of REACT; topic: which lines, if not the kind's own; form: a shape for it. */
    react(kind, {topic = kind, form, line} = {}) {
      const r = REACT[kind]; if (!r) return
      const [mood, squash, chance, big] = r; at.vs += squash * 26 * (rng() < .3 ? -1 : 1); face.flash(mood, 1.5); body.stir(squash * 1.2)
      const shape = form && FORM.has(form) ? form : big ? 'genie-' + big : null
      const secs = form ? 4.2 : big ? 2.4 : 1.3
      if (brain.react(secs)) { if (shape !== act && !calm) { act = shape; wear() } } else if (shape && !calm) later = {shape, secs, till: t + 1.2}
      if (chat === 'news' || rng() > chance || kind !== 'quip' && chance < 1 && t - lastTopic < 5) return
      lastTopic = t; talk(topic, line ? {text: line, mood} : lines.pick(topic))
    },
    /** The player moves: he hangs behind a little. */
    drift(x, y) { if (calm) return; turn.x = clamp(turn.x + x, -90, 90); turn.y = clamp(turn.y + y, -60, 60); if (Math.abs(x) + Math.abs(y) > .4) brain.activity() },
    talk, dispose() { stopped = true },
  }
  return api
}
