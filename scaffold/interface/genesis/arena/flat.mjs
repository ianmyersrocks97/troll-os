// The arena in a browser without 3D: the gods and their spells to read, and the Genie with his whole ring. The fights need 3D and it says so.
import {PANTHEON_ROSTER, GODS} from './roster.mjs'
import {createGenie} from '../genie/index.mjs'
import {createCoordinatorClient} from '../coordinator-client.mjs'

const el = (tag, props, ...kids) => { const e = Object.assign(document.createElement(tag), props); e.append(...kids); return e }
const NO = 'This needs 3D, and this browser gives none.'
/** Two pillars and a sun between them, wide enough for the page. */
const picture = n => Array.from({length: 9}, (_, y) => Array.from({length: n}, (_, x) => {
  const d = Math.hypot((x - n / 2) / 2.1, y - 5), pillar = [.12, .24, .76, .88].some(k => Math.abs(x - n * k) < 2)
  return y === 8 ? '=' : pillar ? y === 0 ? 'T' : 'I' : d < 4.6 ? '#%*+:'[Math.floor(d)] ?? '.' : (x * 7 + y * 13) % 23 === 0 ? '.' : ' '
}).join('')).join('\n')

export function createFlat() {
  for (const e of document.querySelectorAll('body > :not(script,template,noscript)')) e.hidden = true
  const spells = g => PANTHEON_ROSTER[g].abilities.map(s => el('li', {}, el('b', {}, s.name), ` ${s.description}`))
  const page = el('main', {id: 'flat', tabIndex: -1}, el('h1', {}, 'Arcane Arena'), el('pre', {ariaHidden: 'true'}, picture(64)),
    el('p', {}, 'This browser gives this page no 3D (WebGL2). The fights, Hero City and the workshop need it. Here are the gods and what they can do.'),
    ...GODS.map(g => el('section', {}, el('h2', {}, PANTHEON_ROSTER[g].name), el('p', {}, PANTHEON_ROSTER[g].osDomain + '.'), el('ul', {}, ...spells(g)))))
  document.body.append(page)
  const hive = createCoordinatorClient(), live = hive.isLive()
  const genie = createGenie({place: 'flat', lean: true, spot: {side: 'right', k: .3},
    size: () => { const m = Math.min(innerWidth, innerHeight); return Math.min(140, Math.max(84, m * .17)) },
    menu: {title: 'Arcane Arena', live, stop: () => live ? hive.stopNow().then(() => genie.say('Stopped.'), e => genie.say('HIVE did not hear Stop: ' + e.message)) : genie.say('Nothing is running on this page.'), own: () => [
      {id: 'gods', label: 'Spell book', hint: 'All gods and their spells', run: () => { page.scrollTo(0, 0); page.focus() }},
      ...[['fights', 'Fights'], ['city', 'Hero City'], ['build', 'Workshop']].map(([id, label]) => ({id, label, off: NO}))]},
    onPoke() { genie.react('poke'); genie.openRing() }})
  addEventListener('keydown', e => { if (e.key.toLowerCase() === 'm' && !e.ctrlKey && !e.metaKey && !e.altKey) genie.ring.open ? genie.ring.close(true) : genie.openRing() })
  if (location.hash === '#dev') window.dev = {helper: genie}
  genie.talk('hello'); window.flat = window.ready = true
}
