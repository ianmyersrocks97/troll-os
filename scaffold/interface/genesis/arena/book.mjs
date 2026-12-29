// The Grimoire: gods, fights, workshop, places, settings. Plain page elements, so a keyboard and a screen reader can use all of it.
import {PANTHEON_ROSTER, GODS, loadoutFor} from './roster.mjs'
import {SPELLS} from './spell-fx.mjs'
import {TITANS, SEVERITIES} from './clips.mjs'
import {CATALOG, catalogItem} from './forge/catalog.mjs'

/** el('button.main', {onclick, ...}, 'text' | node | [..]) */
export function el(spec, props = {}, kids = []) {
  const [tag, ...classes] = spec.split('.'), node = document.createElement(tag)
  if (classes.length) node.className = classes.join(' ')
  for (const [k, v] of Object.entries(props)) k in node && k !== 'list' ? node[k] = v : node.setAttribute(k, v)
  node.append(...[kids].flat().filter(k => k !== null && k !== undefined && k !== false))
  return node
}
const HANDS = {PALM_OPEN: 'open palm', FIST_CLENCH: 'fist', PINCH_DRAG: 'pinch and drag', INDEX_MIDDLE_CROSS: 'crossed fingers', TWO_HAND_CLASP: 'clasped hands', FORWARD_FLICK: 'flick forward', PALM_PUSH_OUT: 'push the palm out',
  TWO_FINGER_POINT: 'two fingers', CLAP_IMPACT: 'clap', MOLD_TWO_HANDS: 'mould with both hands', INDEX_POINT: 'point', PINCH_OPEN: 'open the pinch'}
export const gestureText = s => `${HANDS[s.primeGesture]}, then ${HANDS[s.releaseGesture]}`
export const duration = s => s === null || s === undefined ? 'measuring' : s < 1 ? 'under a second' : s < 90 ? Math.round(s) + ' s' : s < 5400 ? Math.round(s / 60) + ' min' : (s / 3600).toFixed(1) + ' h'
const KIND = {info: 'Information', warning: 'Warning', critical: 'Critical', memory: 'Memory'}

export function createBook({root, tabs, page, app}) {
  let open = 'gods', god = 'zeus', timer = null
  const pick = (label, options, value, onchange) => el('label.pick', {}, [label, el('select', {onchange: e => onchange(e.target.value)}, options.map(([v, t]) => el('option', {value: v, selected: v === value}, t)))])
  const flip = (label, hint, checked, onchange) => el('label.flip', {}, [el('input', {type: 'checkbox', checked, onchange: e => onchange(e.target.checked, e.target)}), el('span', {}, [label, el('small', {}, hint)])])
  const fight = {titan: 'brute', severity: 'warning', foe: 'titan'}
  let detail = 'draft', night = false
  const PAGES = {
    gods: ['Gods', () => {
      const g = PANTHEON_ROSTER[god], mine = app.unlocked.has(god)
      return [
        el('ul.gods', {}, GODS.map(id => { const b = el('button' + (app.unlocked.has(id) ? '' : '.shut'), {type: 'button', ariaPressed: String(id === god), onclick: () => { god = id; draw(); page.querySelector('[aria-pressed=true]')?.focus() }}, PANTHEON_ROSTER[id].name); b.style.setProperty('--c', SPELLS[(id === 'genie' ? loadoutFor('genie') : PANTHEON_ROSTER[id].abilities)[0].id][0]); return el('li', {}, b) })),
        el('h2', {}, g.name), el('p', {}, g.osDomain + '.'),
        el('ul.list', {}, (god === 'genie' ? [...loadoutFor('genie'), ...g.abilities] : g.abilities).map(s => el('li', {}, [el('b', {}, s.name), el('small', {}, s.description), el('small', {}, `By hand: ${gestureText(s)}. By voice: ${s.chantKeywords.join(', ')}.`)]))),
        el('div.row', {}, [
          mine ? el('button.main', {type: 'button', onclick: () => app.wear(god)}, god === 'genie' ? 'Use Trollie’s own spells' : `Let Trollie cast as ${g.name}`) : el('button.main', {type: 'button', onclick: () => app.teach(god)}, 'Teach me'),
          god !== 'genie' && el('button', {type: 'button', onclick: () => app.gear(god)}, 'Watch the arming'),
          mine && god !== 'genie' && el('button', {type: 'button', onclick: () => app.teach(god)}, 'Lesson again'),
        ]),
        app.unlocked.size < GODS.length && el('button.quiet', {type: 'button', onclick: () => { app.openAll(); draw() }}, `Skip the lessons, open all ${GODS.length}`),
      ]
    }],
    fights: ['Fights', () => [
      el('h2', {}, 'Set up a fight'), el('p', {}, 'A rehearsal, not a real alert.'),
      pick('God', GODS.map(id => [id, PANTHEON_ROSTER[id].name]), god, v => { god = v }),
      pick('Against', [...Object.entries(TITANS).map(([id, t]) => [id, t.name]), ['hypermodern', 'Chrome adversary']], fight.foe === 'titan' ? fight.titan : 'hypermodern', v => { fight.foe = v === 'hypermodern' ? v : 'titan'; if (v !== 'hypermodern') fight.titan = v }),
      pick('Colour', SEVERITIES.map(s => [s, KIND[s]]), fight.severity, v => { fight.severity = v }),
      el('div.row', {}, [el('button.main', {type: 'button', onclick: () => app.fight({god, ...fight})}, 'Fight'), el('button', {type: 'button', onclick: () => app.visit(fight.titan, fight.severity)}, 'Fight it myself'), el('button', {type: 'button', onclick: () => app.demoHeavy(god, fight)}, 'Show stills mode')]),
      el('h3', {}, 'Recorded'),
      flip('Rehearse while I am away', 'After a minute without a touch the gods fight each other’s monsters, and the fight is kept.', app.settings.rehearse, v => app.set('rehearse', v)),
      el('ul.list', {}, app.clips.length ? app.clips.slice(-12).reverse().map(c => el('li', {}, [el('b', {}, `${PANTHEON_ROSTER[c.clip.god].name} and the ${c.clip.foe === 'titan' ? TITANS[c.clip.titan].name : 'Chrome adversary'}`), el('small', {}, `${Math.round(c.clip.seconds)} s, ${c.clip.outcome === 'victory' ? 'won' : 'contained'}`),
        el('div.row', {}, [el('button', {type: 'button', onclick: () => app.replay(c.clip)}, 'Play'), el('button', {type: 'button', onclick: () => app.saveClip(c.clip)}, 'Save file'), el('button', {type: 'button', onclick: () => app.film(c.clip)}, 'Film it'), el('button', {type: 'button', onclick: () => app.stills(c.clip)}, 'Four stills'), el('button.quiet', {type: 'button', onclick: async () => { await app.forget(c.id); draw() }}, 'Delete')])])) : el('li', {}, el('small', {}, 'Nothing yet. Every fight you watch to the end is kept here.'))),
      el('label', {}, [el('small', {}, 'Open a .replay.json file '), el('input', {type: 'file', accept: '.json,application/json', onchange: e => e.target.files[0] && app.openClip(e.target.files[0])})]),
    ]],
    build: ['Workshop', () => {
      const items = app.yard.queue.getSnapshot(), busy = items.filter(i => ['QUEUED', 'BUILDING'].includes(i.status))
      return [
        el('h2', {}, 'Workshop'), el('p', {}, 'Golem builds and Pele shapes land, on this computer’s processor. The times are its own speed, measured.'),
        pick('Finish', [['draft', 'Quick'], ['fine', 'Fine'], ['museum', 'Museum']], detail, v => { detail = v; draw() }),
        flip('Tonight instead', 'Waits until 23:00, while this page stays open.', night, v => { night = v }),
        el('div.goods', {}, CATALOG.flatMap(c => [el('div', {}, [c.name, el('small', {}, duration(app.yard.speed ? app.estimate(c.id, detail) : null))]), el('div', {}, el('button', {type: 'button', ariaLabel: 'Build ' + c.name, onclick: () => { app.order(c.id, {detail, overnight: night}); draw() }}, 'Build'))])),
        busy.length > 0 && el('h3', {}, 'Waiting and building'),
        busy.length > 0 && el('ul.list', {}, busy.map(i => el('li', {}, [el('b', {}, i.name), el('small', {}, i.status === 'BUILDING' ? `${Math.floor(i.progress * 100)} %, ${duration(i.cumulativeEtaSec)} left` : i.startsAt ? 'Starts at 23:00' : `Ready in ${duration(i.cumulativeEtaSec)}`),
          el('div.row', {}, [i.startsAt && el('button', {type: 'button', onclick: () => { app.yard.queue.buildNow(i.id); draw() }}, 'Build now'), el('button.quiet', {type: 'button', onclick: () => { app.yard.queue.cancel(i.id); draw() }}, 'Cancel')])]))),
        app.yard.built.size > 0 && el('h3', {}, 'Standing in the yard'),
        app.yard.built.size > 0 && el('ul.list', {}, [...app.yard.built.values()].map(b => el('li', {}, [el('b', {}, catalogItem(b.catalogId).name), el('div.row', {}, [el('button', {type: 'button', onclick: () => app.visitBuild(b)}, 'Go and look'), el('button.quiet', {type: 'button', onclick: async () => { await app.clearBuild(b.id); draw() }}, 'Clear away')])]))),
        items.some(i => i.status === 'FAILED') && el('p', {}, 'Failed: ' + items.filter(i => i.status === 'FAILED').map(i => `${i.name} (${i.reason})`).join(', ')),
      ]
    }],
    places: ['Places', () => [
      el('h2', {}, 'Places'),
      el('div.row', {}, [el('button', {type: 'button', onclick: () => app.goTo('CITY_PLAZA')}, 'City'), el('button', {type: 'button', onclick: () => app.goTo('TOWNIE_MEADOW')}, 'Townie Meadow'), el('button', {type: 'button', onclick: () => app.goTo('YARD')}, 'Building yard')]),
      el('h3', {}, 'Hero City'), el('p', {}, 'Your garage, a city without an end, and trouble in its streets.'), el('button.main', {type: 'button', onclick: () => app.heroCity(!app.inHero)}, app.inHero ? 'Leave the city' : 'Open the garage'),
      el('h3', {}, 'Worlds'), el('p.now', {}, app.trip ? `You are in ${app.trip.name}.` : 'You are in your own world.'),
      el('p', {}, 'Iris carries you to a world from its number. A friend gives you theirs; yours is below.'),
      el('form.row', {onsubmit: e => { e.preventDefault(); const n = e.target.elements.seed.value.trim(); if (/^\d{1,9}$/.test(n)) app.jump({seed: +n, name: 'World ' + n}); else app.say('A world number has up to nine digits.') }}, [el('input', {name: 'seed', inputMode: 'numeric', placeholder: '77', ariaLabel: 'World number', style: 'width:110px;background:#2b1a4d;border:1px solid var(--line);border-radius:9px;padding:8px 10px'}), el('button.main', {}, 'Jump'), app.trip && el('button', {type: 'button', onclick: () => app.jump(null)}, 'Fly home')]),
      el('dl.nums', {}, [el('dt', {}, 'Your world'), el('dd', {}, String(app.home))]),
      el('div.row', {}, el('button', {type: 'button', onclick: () => app.newWorld()}, 'Let Pele make me another')),
      el('h3', {}, 'Off duty'), el('div.row', {}, [['bench', 'A sit-down'], ['five', 'Well done'], ['still', 'Quiet'], ['work', 'Side by side']].map(([k, t]) => el('button', {type: 'button', onclick: () => app.offDuty(k)}, t))),
    ]],
    set: ['Settings', () => {
      const s = app.settings, m = app.numbers()
      const mix = el('output', {}, Math.round(s.structuralMix*100)+'%')
      return [
        el('h2', {}, 'Settings'),
        flip(app.inHero ? 'Fight with my body' : 'Cast with my hands', app.camera.installed ? 'Uses the camera. The picture never leaves this page; only points of the hands or body are read.' : 'The hand model is not in this build.', app.handsOn, async (v, box) => { box.checked = await app.setHands(v) }),
        flip('Chant out loud', app.hive.live ? 'Uses the microphone and the speech model on this computer.' : 'Needs the Coordinator. Until then, type the word next to the spells.', app.earOn, async (v, box) => { box.checked = await app.setEar(v) }),
        flip('Sound', 'All of it is made on the spot.', s.sound, v => app.set('sound', v)),
        flip('Calm', 'No camera shake, no flashes, no slow motion.', s.calm, v => app.set('calm', v)),
        el('label', {}, [
          'Material patterns ', mix,
          el('input', {type:'range', 'aria-label':'Material patterns', min:'0',max:'1',step:'.05',
            value:String(s.structuralMix), style:'display:block;width:100%;accent-color:currentColor',
            oninput(e) {
              const value = +e.target.value
              mix.textContent = Math.round(value*100)+'%'
              app.set('structuralMix',value)
            }}),
          el('small', {}, 'Set to zero for fine symbols or the classic grid.'),
        ]),
        flip('Fine symbols', 'Turn off for the classic grid when patterns are at zero.', s.fineSymbols, v => app.set('fineSymbols', v)),
        flip('Light graphics', 'For phones and small graphics chips. The page starts again.', s.lean ?? app.stage.lean, v => { app.set('lean', v); location.reload() }),
        flip('Show real jobs as fights', app.hive.live ? 'When HIVE starts a job, a god takes it on.' : 'Needs the Coordinator.', s.jobs, v => app.set('jobs', v)),
        el('h3', {}, 'Now'),
        el('dl.nums', {}, m.flatMap(([k, v]) => [el('dt', {}, k), el('dd', {}, v)])),
        el('h3', {}, 'Keys'), el('dl.nums', {}, [['Walk', 'W A S D'], ['Choose a spell', '1 to 6'], ['Cast', 'left mouse, or Space'], ['Look', 'right mouse, or Q E'], ['Nearer, farther', 'wheel'], ['Pocket Troll Menu', 'M'], ['Spell book', 'G'], ['Reset', 'R'], ['Stop', 'Esc']].flatMap(([k, v]) => [el('dt', {}, k), el('dd', {}, v)])),
        el('h3', {}, 'Made with'), el('p', {}, 'Three.js (MIT), JetBrains Mono (OFL), $P recogniser (BSD)' + (app.camera.installed ? ', MediaPipe (Apache 2.0)' : '') + '. The licences are inside this file.'),
      ]
    }],
  }
  function draw() {
    const top = page.scrollTop, focused = page.contains(document.activeElement) ? [...page.querySelectorAll('button,input,select')].indexOf(document.activeElement) : -1
    page.replaceChildren(...PAGES[open][1]().flat().filter(Boolean))
    page.scrollTop = top
    if (focused >= 0) page.querySelectorAll('button,input,select')[focused]?.focus({preventScroll: true})
  }
  const buttons = Object.entries(PAGES).map(([id, [name]]) => el('button', {type: 'button', role: 'tab', id: 'tab-' + id, onclick: () => api.show(id)}, name))
  tabs.append(...buttons)
  tabs.addEventListener('keydown', e => { const d = {ArrowRight: 1, ArrowLeft: -1}[e.key]; if (!d) return; e.preventDefault(); const i = (Object.keys(PAGES).indexOf(open) + d + buttons.length) % buttons.length; api.show(Object.keys(PAGES)[i]); buttons[i].focus() })
  const api = {
    get open() { return !root.hidden }, get page() { return open }, set god(id) { god = id },
    show(id = open) {
      open = id; root.hidden = false
      buttons.forEach((b, i) => { const on = Object.keys(PAGES)[i] === id; b.ariaSelected = String(on); b.tabIndex = on ? 0 : -1 })
      page.setAttribute('aria-labelledby', 'tab-' + id); page.scrollTop = 0; draw()
      clearInterval(timer); timer = setInterval(() => { if (open === 'set' && !root.hidden) { const now = app.numbers(); page.querySelectorAll('dl.nums')[0]?.querySelectorAll('dd').forEach((d, i) => { d.textContent = now[i][1] }) } }, 1000)
    },
    hide() { root.hidden = true; clearInterval(timer) },
    refresh() { if (!root.hidden) draw() },
  }
  return api
}
