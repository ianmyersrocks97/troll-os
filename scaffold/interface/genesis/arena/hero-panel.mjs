// Hero City's own controls and its small display. The city itself is in hero-city/ and knows nothing of the page.
import {el} from './book.mjs'

const KEYS = {j: 'punch_left', k: 'punch_right', u: 'dodge_left', o: 'dodge_right', l: 'lock', 1: 'blink', 2: 'push', 3: 'dash', 4: 'portal', f: 'fly', p: 'autopilot', e: 'eject', enter: 'drive_out'}
const HELD = {shift: 'boost', ' ': 'up', c: 'down'}
const ON_FOOT = [['punch_left', 'Left', 'J'], ['punch_right', 'Right', 'K'], ['dodge_left', 'Slip ←', 'U'], ['dodge_right', 'Slip →', 'O'], ['lock', 'Aim at', 'L'], ['blink', 'Blink', '1'], ['push', 'Push', '2'], ['dash', 'Dash', '3'], ['portal', 'Rift', '4'], ['fly', 'Fly', 'F'], ['eject', 'Car', 'E']]
const IN_CAR = [['autopilot', 'Autopilot', 'P'], ['eject', 'Step out', 'E']]
const NAMES = {GARAGE: 'Garage', DRIVE: 'Driving', AUTOPILOT: 'Autopilot', BRAWL: 'On foot', FLIGHT: 'Flying', KAIJU: 'The big one'}
const SIGNS = {circle: 'Rift', rise: 'Blink', thrust: 'Push', chevron: 'Push', zigzag: 'Dash', wing: 'Flight'}

export function createHeroPanel({root, hero, say, leave, sound}) {
  let mode = null, drawing = false, signs = null, strokes = [], stroke = 0, hand = 0, due = 0, buttons = {}
  const bar = () => el('progress', {max: 1, value: 1})
  const life = bar(), heat = el('progress', {max: 3, value: 0}), title = el('h2'), prompt = el('p'), line = el('small'), trouble = el('ul.trouble'), foe = el('div.foe'), foeName = el('b'), foeLife = bar(), deck = el('nav.deck', {ariaLabel: 'Hero City controls'}), ink = el('canvas.ink', {hidden: true, ariaHidden: 'true'})
  life.setAttribute('aria-label', 'Health'); heat.setAttribute('aria-label', 'Heat'); foeLife.setAttribute('aria-label', 'Health of the one you aim at')
  foe.append(foeName, foeLife); foe.hidden = true
  root.replaceChildren(ink, el('div.card', {}, [title, prompt, el('label', {}, [el('small', {}, 'Health'), life]), el('label', {}, [el('small', {}, 'Heat'), heat]), line, trouble]), foe, deck)
  deck.addEventListener('mousedown', e => { if (e.target.closest('button')) e.preventDefault() })   // a click must not take Space away from the hero
  const act = name => { const did = hero.act(name); if (did && /punch|push/.test(name)) sound('hit'); if (did && /blink|dash|portal|fly/.test(name)) sound('cast'); return did }
  const off = [hero.on('say', t => say(t)), hero.on('ladder', () => sound('rise'))]
  function build(h) {
    buttons = {}
    const button = ([name, text, key]) => { const b = el('button', {type: 'button', onclick: () => act(name)}, [text, el('kbd', {}, key)]); buttons[name] = b; return b }
    if (h.mode === 'GARAGE') {
      deck.replaceChildren(...Object.entries(h.garage.parts).map(([part, values]) => el('label', {}, [part, el('select', {onchange: e => { hero.act(`customize:${part}:${e.target.value}`); sound('gear') }}, values.map(v => el('option', {value: v, selected: h.garage.chosen[part] === v}, v)))])),
        el('button.main', {type: 'button', onclick: () => act('drive_out')}, 'Drive out'), el('button', {type: 'button', onclick: leave}, 'Back to the arena'))
      return
    }
    const car = h.mode === 'DRIVE' || h.mode === 'AUTOPILOT', hold = (text, key, field) => { const b = el('button', {type: 'button'}, [text, el('kbd', {}, key)]); b.addEventListener('pointerdown', e => { b.setPointerCapture(e.pointerId); hero.input[field] = true }); for (const n of ['pointerup', 'pointercancel', 'lostpointercapture']) b.addEventListener(n, () => { hero.input[field] = false }); return b }
    deck.replaceChildren(...(car ? IN_CAR : ON_FOOT).map(button), ...(car ? [hold('Boost', 'Shift', 'boost'), hold('Brake', 'Space', 'brake')] : [hold('Up', 'Space', 'up'), hold('Down', 'C', 'down'), signs = el('button', {type: 'button', ariaPressed: 'false', onclick: () => draw(!drawing)}, ['Draw a sign', el('kbd', {}, 'V')])]),
      el('button', {type: 'button', onclick: leave}, 'Back to the arena'))
  }
  function draw(on) { drawing = on; ink.hidden = !on; strokes = []; stroke = 0; signs?.setAttribute('aria-pressed', String(on)); if (on) { ink.width = innerWidth; ink.height = innerHeight; const g = ink.getContext('2d'); g.strokeStyle = '#6ff0da'; g.lineWidth = 7; g.lineCap = 'round'; say('Circle: rift. Up: blink. Across: push. Z: dash. ^: flight.') } }
  return {
    input: hero.input, get focus() { return hero.focus }, get city() { return hero },
    /** Alt-Tab, or the page losing the keys: nothing stays pressed. */
    release() { Object.assign(hero.input, {boost: false, brake: false, up: false, down: false}); if (drawing) draw(false) },
    look: (dx, dy) => hero.look(dx, dy), pose: (points, ms) => hero.pose(points, ms),
    /** True when the key was one of the city's. */
    key(e, down) {
      const k = e.key.toLowerCase()
      if (HELD[k]) { if (k === ' ') { e.preventDefault(); hero.input.brake = down } hero.input[HELD[k]] = down; return true }
      if (k === 'v') { if (!e.repeat && mode !== 'GARAGE' && down !== drawing) draw(down); return true }
      if (!KEYS[k] || k === 'enter' && document.activeElement?.tagName === 'BUTTON') return k === 'r'
      if (down && !e.repeat) act(KEYS[k])
      return true
    },
    /** The left button punches, or draws while a sign is being made. */
    pointer(kind, e) {
      if (drawing) {
        const g = ink.getContext('2d'), p = {x: e.clientX / innerWidth, y: e.clientY / innerWidth, t: e.timeStamp, stroke}   // one measure for both, or a circle on a wide screen is an egg
        if (kind === 'down') { strokes.push(p); g.beginPath(); g.moveTo(e.clientX, e.clientY) }
        if (kind === 'move' && strokes.length && e.buttons) { strokes.push(p); g.lineTo(e.clientX, e.clientY); g.stroke() }
        if (kind === 'up' && strokes.length) { const s = hero.sigil(strokes); if (s?.cast) sound('cast'); say(!s ? 'That is no sign I know.' : s.cast ? SIGNS[s.name] : `${SIGNS[s.name]}: not yet.`, 1.6); draw(false) }
        return true
      }
      if (kind === 'down' && e.pointerType === 'mouse' && e.button === 0 && !['GARAGE', 'DRIVE', 'AUTOPILOT'].includes(mode)) { act((hand ^= 1) ? 'punch_left' : 'punch_right'); return true }
      return false
    },
    update(dt, real) {
      hero.update(dt, real)
      due -= real
      if (due > 0) return
      due = .12
      const h = hero.hud()
      if (h.mode !== mode && h.mode) { const before = mode; mode = h.mode; const kind = m => m === 'GARAGE' ? 0 : m === 'DRIVE' || m === 'AUTOPILOT' ? 1 : 2; if (!before || kind(before) !== kind(mode)) { draw(false); Object.assign(hero.input, {boost: false, brake: false, up: false, down: false}); build(h) } title.textContent = NAMES[mode] ?? mode }
      const garage = mode === 'GARAGE'
      root.classList.toggle('garage', garage)
      if (prompt.textContent !== h.prompt) prompt.textContent = h.prompt ?? ''
      life.value = h.health / 100; heat.value = h.heat
      line.textContent = garage ? '' : `Round ${h.round}, ${h.score} points${h.speed ? `, ${h.speed} km/h` : ''}`
      foe.hidden = !h.target
      if (h.target) { foeName.textContent = `${h.target.name}, ${h.target.distance} m`; foeLife.value = h.target.health }
      trouble.replaceChildren(...(garage ? [] : h.crimes ?? []).slice(0, 3).map(c => { const a = el('i', {ariaHidden: 'true'}, '↑'); a.style.rotate = c.dir + 'rad'; return el('li', {}, [a, `${c.title}, ${c.distance} m`]) }))
      for (const [name, b] of Object.entries(buttons)) { b.disabled = (h.cooldowns?.[name] ?? 0) > 0 || name === 'fly' && !h.flight; if (name === 'autopilot') b.ariaPressed = String(mode === 'AUTOPILOT') }
    },
    close() { off.forEach(f => f?.()); root.replaceChildren(); root.hidden = true; root.classList.remove('garage') },
  }
}
