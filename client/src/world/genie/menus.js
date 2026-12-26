// BlobMenuRegistry: everything the old top bar and the row under it could do, and where it lives now.
// An item is {id, label, key?, hint?, quip?, on?, danger?, stay?, run}. quip is what he says when you point at it.
/** act: what a hand can do. get(): how things stand now. open(page): he turns into that page. */
export function createBlobMenuRegistry({act, get, open}) {
  const spot = (id, label, hint, quip) => ({id: 'spot-' + id, label, hint, quip, run: () => act.spot(id)})
  const PAGES = {
    genie: () => ({title: 'What do you need?', groups: [{items: [
      {id: 'travel', label: 'Travel', key: 'G', hint: 'Tree, realms, base, city', quip: 'Road trip! I call the front. I am the front.', run: () => open('zones')},
      {id: 'world', label: 'World', hint: 'Biome, sun, Wanted, build', quip: 'Seven biomes. I packed for none of them.', run: () => open('world')},
      {id: 'shop', label: 'Workshop', key: 'B', hint: 'Chairs, rooms, temples', quip: 'I will hold the hammer. Emotionally.', run: () => open('shop')},
      {id: 'arcane', label: 'Arcane', key: 'V', hint: 'The look of everything', quip: 'Makeover time. Not me. I am perfect.', run: () => open('arcane')},
      {id: 'wire', label: 'Wire', key: 'L', hint: 'Logs, events, commands', quip: 'My diary. Mostly numbers.', run: () => open('wire')},
      {id: 'settings', label: 'Settings', hint: 'Save, sound, camera, keys', quip: 'Knobs! I love knobs.', run: () => open('menu')},
      get().level === 'realm' && {id: 'realm', label: get().realmName + '’s desk', hint: 'Queue and overrides', quip: 'Shh. Gods at work.', run: () => open('realm')},
      get().home && {id: 'home', label: 'Home Room', hint: 'Back to where you came from', quip: 'I live there too. I live everywhere. Rent is wild.', run: act.home},
      {id: 'stop', label: 'Stop all', hint: 'Every open job, and HIVE', quip: 'The big red one. Careful. Or not. It is your button.', danger: true, stay: true, run: act.stopAll},
    ].filter(Boolean)}]}),
    travel: () => ({groups: [
      {title: 'How far out', items: [
        {id: 'tree', label: 'Tree', key: 'T', hint: 'The whole World Tree', on: get().level === 'tree', quip: 'Big tree. Tiny me. Great view.', run: () => act.go('tree')},
        {id: 'realm-go', label: 'Realm', key: 'N', hint: 'One god’s place', on: get().level === 'realm', quip: 'Wipe your feet. Gods notice.', run: () => act.go('realm')},
        {id: 'base', label: 'My base', key: 'H', hint: 'Home', on: get().level === 'base', quip: 'Home! I left the lights on. All of them.', run: () => act.go('base')}]},
      {title: 'Around your base', items: [
        spot('homestead', 'Base', 'The homestead', 'Your couch misses you.'),
        spot('city', 'City', 'City Plaza', 'City! Look both ways. Then look at me.'),
        spot('meadow', 'Wilds', 'The wilderness', 'Four-legged coaches out there. They count reps in hooves.')]},
    ]}),
    world: () => { const s = get(); return {title: 'World', groups: [
      {title: 'Biome', key: 'K', items: s.biomes.map(b => ({id: 'biome-' + b.id, label: b.name, on: b.id === s.biome, stay: true, quip: 'New sky, who dis.', run: () => act.biome(b.id)}))},
      {title: 'Right now', items: [
        {id: 'time', label: s.night ? '☾ Moon' : '☀ Sun', key: 'J', hint: s.night ? 'Bring the sun out' : 'Bring the moon out', stay: true, quip: 'I can do that. I know a guy. It is me.', run: act.time},
        {id: 'wanted', label: s.wanted, hint: s.mobs ? `${s.mobs} after you. Clear it` : 'Nobody is after you', on: s.stars > 0, stay: true, quip: 'I saw nothing. I am an excellent liar.', run: act.calm},
        {id: 'build', label: s.building ? 'Build: on' : 'Build: off', hint: 'Lay and break blocks', on: s.building, quip: 'Blocks! Do not eat them. I checked.', run: act.build},
        {id: 'mend', label: 'Mend', key: 'Shift R', hint: 'Put the city back together', stay: true, quip: 'We were never here.', run: act.mend}]},
    ]} },
    arcane: () => {
      const s = get()
      const looks = Array.isArray(s.looks) ? s.looks : []
      const groups = Array.isArray(s.lookGroups) ? s.lookGroups : []
      const activeLook = s.lookId ?? (s.ascii ? 'ascii' : 'engraved')
      const lookSections = groups.map(g => {
        const items = looks
          .filter(l => l.group === g.id && l.id !== 'ascii' && l.id !== 'engraved')
          .map(l => ({
            id: 'look-' + l.id,
            label: l.name,
            hint: l.hint,
            on: activeLook === l.id,
            stay: true,
            quip: l.id === 'original' ? 'Raw 3D. No filter, all attitude.' : `${l.name} — straight from the filter lab.`,
            run: () => act.look(l.id),
          }))
        return items.length ? {title: g.label, key: g.id === 'native' ? '[ ]' : undefined, items} : null
      }).filter(Boolean)
      return {title: 'Arcane', groups: [
        {title: 'Style', key: 'V', items: s.themes.map(t => ({id: 'theme-' + t.id, label: t.label, on: t.id === s.theme, stay: true, quip: 'Ooh. Does it come in purple?', run: () => act.theme(t.id)}))},
        {title: 'Print', key: 'P', items: [
          {id: 'print-on', label: 'Symbols', hint: 'High-contrast ASCII', on: activeLook === 'ascii', stay: true, quip: 'My people.', run: () => act.print(true)},
          {id: 'print-off', label: 'Engraved', hint: 'The old press', on: activeLook === 'engraved', stay: true, quip: 'Vintage. Like me, but quieter.', run: () => act.print(false)}]},
        ...lookSections,
      ]}
    },
    chat: () => ({groups: [{title: 'How much I talk', items: [['lots', 'A lot', 'As nature intended'], ['some', 'Sometimes', 'I will try'], ['news', 'Only the news', 'Rude, but fine']].map(([id, label, hint]) =>
      ({id: 'chat-' + id, label, hint, on: get().chat === id, stay: true, quip: id === 'news' ? 'Say it to my face. This one :)' : 'Best choice you made all day.', run: () => act.chat(id)}))}]}),
  }
  return {pages: Object.keys(PAGES), page: name => PAGES[name]?.() ?? null}
}
