// What the ring holds on every screen: this screen's own things, every page of the OS, the other screens, himself, and Stop.
import {SECTIONS, pageTitle} from './pages.mjs'

const PLACES = {home: ['Home Room', '/', 'Pantheon.local.html'], tree: ['World Tree', '/world', '../../../client/WorldTree.local.html'], arena: ['Arcane Arena', '/arena', 'Arena.local.html']}
/** Where a screen lies as seen from another: {href, note?} or {why}. live: this page came from the Coordinator. kiosk: the OS image, which ships the Home Room only. */
export function wayTo(to, {from, protocol, live = false, kiosk = false, page}) {
  const [name, path, file] = PLACES[to], hash = page ? '#page=' + page : ''
  if (kiosk) return {why: `${name} cannot open here: this system comes with the Home Room only.`}
  if (live) return {href: path + hash}
  if (protocol !== 'file:') return {why: `${name} cannot open here: this page was not opened by the Coordinator.`}
  const name2 = file.split('/').at(-1)
  return {href: (from === 'tree' ? '../scaffold/interface/genesis/' : '') + file + hash, note: `Opens ${name2}, if it was built`}
}
/** The page the address asks for, if there is such a page. */
export const askedPage = hash => { const k = /^#page=(\w+)$/.exec(hash ?? '')?.[1]; return pageTitle(k) ? k : null }

/** from: this screen. title: its name. own(): its own items. openPage(key): only in the Home Room. genie: him. Returns menu(). */
export function createMenu({from, title, own, openPage, stop, genie, live, kiosk = () => false, location = globalThis.location}) {
  const way = (to, page) => wayTo(to, {from, protocol: location.protocol, live, kiosk: kiosk(), page})
  const go = w => () => { location.href = w.href }
  const page = (key, label) => {
    const w = openPage ? null : way('home', key)
    return {id: 'page-' + key, page: key, label, hint: w?.note, off: w?.why, run: w ? go(w) : () => openPage(key)}
  }
  const chats = [['lots', 'Talk a lot', 'As nature intended'], ['some', 'Talk sometimes', 'I will try'], ['news', 'Only the news', 'Rude, but fine']]
  return () => [
    {id: 'here', label: title, hint: 'What this screen can do', items: own},
    ...SECTIONS.map(s => ({id: s.id, label: s.label, hint: s.hint, quip: s.quip, items: () => Object.keys(s.pages).map(k => page(k, s.pages[k]))})),
    {id: 'go', label: 'Go to', hint: 'The other screens', quip: 'Road trip! I call the front. I am the front.', items: () => Object.entries(PLACES).filter(([k]) => k !== from).map(([k, [label]]) => { const w = way(k); return {id: 'go-' + k, label, hint: w.note, off: w.why, run: go(w)} })},
    {id: 'me', label: 'Trollie', hint: 'Favourite, talking, where I sit', quip: 'My favourite section. It is about me.', items: () => [
      {id: 'fav-pick', label: 'Pick a favourite', hint: genie.favourite ? 'Now: ' + genie.favourite.label : 'Then hold me to open it', stay: true, run: () => genie.pickFavourite()},
      {id: 'fav-open', label: 'Open favourite', hint: genie.favourite?.label, off: genie.favourite ? undefined : 'Pick one first.', run: () => genie.openFavourite()},
      ...chats.map(([id, label, hint]) => ({id: 'talk-' + id, label, hint, on: genie.chat === id, stay: true, run: () => genie.setChat(id)})),
      {id: 'unpark', label: 'Usual spot', hint: 'Drag me to any edge. This puts me back', run: () => genie.park(null)},
    ]},
    {id: 'stop', label: 'Stop', hint: 'Everything that is running', quip: 'The big red one. Careful. Or not. It is your button.', danger: true, run: stop},
  ]
}
