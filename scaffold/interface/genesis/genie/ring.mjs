// The ring round the Genie: sections first, then what is in them, the way back in the middle. It knows no page and no screen;
// it is given items: {id, label, hint?, on?, danger?, off?, stay?, quip?, page?, items?: () => [...], run?}. off: why it cannot be done from here.
import {ringLayout, RING} from '../fields.mjs'

const clamp = (v, a, b) => Math.max(a, Math.min(b, v))
/** Where n items go on a screen, from the middle of the ring. null: too small for a ring, use the list. safe: [top, right, bottom, left] taken by a notch. */
export function placeRing(n, vw, vh, safe) { return ring(n, vw, vh, safe, 54) ?? ring(n, vw, vh, safe, 46) }
function ring(n, vw, vh, safe = [0, 0, 0, 0], ih) {
  const w = vw - safe[1] - safe[3], h = vh - safe[0] - safe[2], two = n > RING, IN = [.282 / .43, .315 / .43]
  // The narrowest places: beside the lowest of the inner ring (half the outer radius), and on a low screen beside its top.
  const iw = Math.floor(two ? Math.min(124, h < 560 ? (.4339 * (w / 2 - 4) - 2) / 1.217 : (.4976 * (w / 2 - 4) - 2) / 1.2488) : Math.min(132, w * .28))
  const rx = Math.min((w - iw) / 2 - 4, two ? 400 : 215) * (two ? 1 : 1 / IN[0]), ry = Math.min((h - ih) / 2 - 4, two ? 290 : 190) * (two ? 1 : 1 / IN[1])
  // Two rings always have the places of two full ones, or an outer place could lie on an inner one; the outer items spread over theirs.
  const all = ringLayout(Array.from({length: two ? 2 * RING : n}, (_, i) => i)), spots = Array.from({length: n}, (_, i) => all[i < RING ? i : RING + Math.round((i - RING) * RING / (n - RING)) % RING]).map(([, x, y]) => [(x - .5) * rx / .43, (y - .5) * ry / .43])
  const rings = [[rx * IN[0], ry * IN[1]], ...(two ? [[rx, ry]] : [])], tall = Math.min(170, 2 * (rings[0][0] - iw / 2) / .8, 2 * (rings[0][1] - ih / 2) - 82)
  const clash = spots.some(([x, y], i) => spots.some(([a, b], j) => j > i && Math.abs(x - a) < iw && Math.abs(y - b) < ih))
  if (clash || tall < 60 || iw < 58) return null
  return {spots, rings, iw, ih, tall, hw: rings.at(-1)[0] + iw / 2 + 4, hh: rings.at(-1)[1] + ih / 2 + 4}
}
/** The item an arrow key goes to: the nearest one on that side, else round the ring, so that every item can be reached. */
export function nextInRing(spots, i, key) {
  const [dx, dy] = {ArrowUp: [0, -1], ArrowDown: [0, 1], ArrowLeft: [-1, 0], ArrowRight: [1, 0]}[key] ?? [0, 0]
  let best = -1, least = Infinity
  spots.forEach(([x, y], j) => { const a = (x - spots[i][0]) * dx + (y - spots[i][1]) * dy, b = Math.abs((x - spots[i][0]) * dy) + Math.abs((y - spots[i][1]) * dx); if (j !== i && a > 8 && a >= b * .5 && a + b * 1.2 < least) { least = a + b * 1.2; best = j } })
  return best >= 0 ? best : (i + (dx + dy > 0 ? 1 : -1) + spots.length) % spots.length
}
/** Looks for an item by its id through every section. */
export function findItem(list, id) {
  for (const i of list) { if (i.id === id) return i; const found = i.items && findItem(i.items(), id); if (found) return found }
  return null
}

/** menu(): the sections now. changed(): the ring opened, closed or went to another level. leaf(item): true when somebody else wants this choice. */
export function createRing({root, note, button, menu, safe = () => [0, 0, 0, 0], changed = () => {}, refuse = () => {}, hover = () => {}, leaf = () => false, about = () => ''}) {
  let path = null, pressed = false, spots = [], shape = null, list = []
  const items = () => [...root.children], here = () => path.reduce((l, id) => l.find(i => i.id === id)?.items?.() ?? l, menu()), title = () => { let l = menu(), t = ''; for (const id of path) { const s = l.find(i => i.id === id); t = s.label; l = s.items() } return t }
  const tell = item => { note.firstChild.textContent = title() || 'What do you need?'; note.lastChild.textContent = item ? item.off ?? item.hint ?? '' : path.length ? '' : about() }
  function focus(i) { items().forEach((b, n) => { b.tabIndex = n === i ? 0 : -1 }); items()[i]?.focus({preventScroll: true}) }
  function paint(at = 0) {
    list = here(); const [t, r, b, l] = safe()
    shape = placeRing(list.length, innerWidth, innerHeight, [t, r, b, l]); spots = shape?.spots ?? list.map((_, i) => [i % 2, i >> 1].map(v => v * 100))
    root.classList.toggle('flat', !shape); root.setAttribute('aria-label', title() || 'Pocket Troll Menu')
    root.replaceChildren(...list.map((item, i) => {
      const e = document.createElement('button'), word = document.createElement('span')
      e.type = 'button'; e.id = 'do-' + item.id; e.tabIndex = i === at ? 0 : -1; word.textContent = item.label; e.append(word)
      e.setAttribute('role', item.on === undefined ? 'menuitem' : 'menuitemcheckbox'); if (item.on !== undefined) e.setAttribute('aria-checked', !!item.on)
      if (item.items) e.setAttribute('aria-haspopup', 'menu'); if (item.off) e.setAttribute('aria-disabled', 'true'); if (item.page) e.dataset.place = item.page
      if (item.off ?? item.hint) e.title = (item.off ?? item.hint) + (item.key ? ` (${item.key})` : '')
      e.classList.toggle('danger', !!item.danger); e.classList.toggle('more', !!item.items)
      if (shape) Object.assign(e.style, {width: shape.iw + 'px', height: shape.ih + 'px'})
      e.setAttribute('aria-label', item.label)
      // The tap that opened the ring may still send its click, to whatever now lies under the finger.
      e.onclick = ev => { if (!ev.detail || pressed) choose(item, ev.detail === 0) }; e.onfocus = () => tell(item)
      e.onpointerenter = p => { if (p.pointerType === 'mouse') { tell(item); hover(item) } }; e.onpointerleave = () => tell(null)
      return e
    }))
    tell(null); changed(); api.move(api.x, api.y)
  }
  function choose(item, keys) {
    if (item.off) return refuse(item)
    if (item.items) { path.push(item.id); paint(); return focus(0) }
    if (leaf(item)) return
    if (item.stay) { const at = list.indexOf(item); item.run(); if (path) { paint(at); focus(at) } return }
    api.close(); item.run(); if (keys && (document.activeElement === document.body || !document.activeElement)) button.focus({preventScroll: true})
  }
  function key(e) {
    if (!path || e.ctrlKey || e.metaKey || e.altKey) return
    const at = items().indexOf(document.activeElement), arrow = e.key.startsWith('Arrow')
    if (e.key === 'Escape') api.close(true)
    else if (e.key === 'Backspace') api.back()
    else if (e.key === 'Tab') at < 0 ? focus(0) : button.focus({preventScroll: true})       // the middle and the ring, nothing behind them
    else if (e.key === 'Home' || e.key === 'End') focus(e.key === 'Home' ? 0 : list.length - 1)
    else if (arrow) focus(at < 0 ? 0 : nextInRing(spots, at, e.key))
    else { if (e.key === 'Enter' || e.key === ' ') e.stopPropagation(); return }
    e.preventDefault(); e.stopPropagation()
  }
  root.addEventListener('keydown', key); button.addEventListener('keydown', key)
  root.addEventListener('pointerdown', e => { pressed = true; e.stopPropagation(); if (e.target === root && !root.classList.contains('flat')) { e.preventDefault(); api.close() } })
  const api = {
    x: 0, y: 0, get open() { return !!path }, get shape() { return path && shape }, get deep() { return path?.length ?? 0 }, get path() { return [...path ?? []] },
    show(to = []) { if (!path) pressed = false; path = [...to]; root.hidden = note.hidden = false; paint(); focus(0) },
    /** One level up; from the sections: closed. */
    back() { if (!path?.length) return api.close(true); const was = path.pop(); paint(); focus(Math.max(0, list.findIndex(i => i.id === was))) },
    /** home: the focus goes back to the Genie. */
    close(home = false) { if (!path) return; path = null; root.hidden = note.hidden = true; root.replaceChildren(); changed(); if (home) button.focus({preventScroll: true}) },
    /** Something changed elsewhere. */
    fresh(size = false) { if (path && (size || JSON.stringify(here()) !== JSON.stringify(list))) { const at = items().indexOf(document.activeElement); paint(Math.max(0, at)); if (at >= 0) focus(at) } },
    /** The middle of the ring, in pixels; what does not fit is pushed back onto the screen. */
    move(x, y) {
      const [t, r, b, l] = safe(); if (!shape) return
      api.x = clamp(x, l + shape.hw, Math.max(l + shape.hw, innerWidth - r - shape.hw)); api.y = clamp(y, t + shape.hh, Math.max(t + shape.hh, innerHeight - b - shape.hh))
      items().forEach((e, i) => { e.style.left = (api.x + spots[i][0] - shape.iw / 2).toFixed(1) + 'px'; e.style.top = (api.y + spots[i][1] - shape.ih / 2).toFixed(1) + 'px' })
    },
  }
  return api
}
