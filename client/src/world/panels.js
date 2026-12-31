// Everything that is text: receipts, the workshop, a realm's console, the wire (level 2) and the menu. It decides nothing; it calls `act`.
import {estimateSec} from '../../../scaffold/interface/genesis/arena/forge/bake.mjs'
import {catalogItem} from '../../../scaffold/interface/genesis/arena/forge/catalog.mjs'
import {GODS, PANTHEON_ROSTER, nameOf, colourOf} from './gods.js'
import {STRATA, ZONES, ZONE_BY_ID, getConnectionsForZone, stagesOf} from './zones.js'
import {THEMES, THEME_IDS} from './themes.js'
import {BLOCKS} from './room.js'
import {isOpen} from './jobs.js'
import {buildTierControls, renderCustomizerPanel} from './sandbox/tier-surface.js'

export const $ = id => document.getElementById(id)
/** el('button.main', {onclick}, 'text', child…): text is always text, never markup. */
export function el(what, props = {}, ...kids) {
  const [tag, ...cls] = what.split('.'), n = document.createElement(tag)
  if (cls.length) n.className = cls.join(' ')
  for (const [k, v] of Object.entries(props)) {
    if (v === undefined || v === null) continue
    if (k.startsWith('--')) n.style.setProperty(k, v)
    else if (/^(aria|role|data)/.test(k)) n.setAttribute(k, v)
    else n[k] = v
  }
  n.append(...kids.flat().filter(k => k !== null && k !== undefined && k !== false))
  return n
}
const time = s => s === null || s === undefined ? 'not measured yet' : s < 1 ? 'under a second' : s < 90 ? `about ${Math.round(s)} s` : s < 5400 ? `about ${Math.round(s / 60)} min` : `about ${(s / 3600).toFixed(1)} h`
const diffLines = list => el('pre', {}, ...(list?.length ? list : ['nothing changed']).map(l => el(l[0] === '+' ? 'ins' : l[0] === '-' ? 'del' : 'span', {}, l + '\n')))
const num = n => (n ?? 0).toLocaleString('en')
/** What happened, for somebody who writes no code. */
export function plain(j) {
  const who = nameOf(j.god)
  if (j.state === 'failed') return `${who} could not finish ${j.title}: ${j.reason || 'no reason was given'}.`
  if (j.source === 'hive') return `HIVE finished “${j.title}”${j.steps.length ? `, ${j.steps.length} steps` : ''}.`
  const s = (j.ms / 1000).toFixed(1)
  return `${j.title} is ${j.order.cmd === 'order.temple' ? `open. Walk through it to reach ${who}` : j.order.cmd === 'order.room' ? 'built, with a lantern inside' : 'finished and stands where you wanted it'}. This PC worked ${s} seconds on it.`
}

/** genie: he is the window every page is shown in, and his ring is the menu. menus: what is in it (genie/menus.js). */
export function createPanels({act, jobs, get, genie, menus}) {
  const side = $('side'), state = {open: null, job: null, tab: 'Log', god: 'golem', zone: null, detail: 'draft', temple: 'zeus', text: '{"cmd": "block.set", "x": 32, "y": 5, "z": 41, "block": "gold"}', answer: ''}
  let live = []
  const button = (text, onclick, o = {}) => el('button' + (o.main ? '.main' : ''), {type: 'button', onclick, title: o.title}, text)
  const tidy = p => p?.catch?.(e => api.say(e.message))
  function controls(j) {
    if (j.kind === 'audio') return []
    const b = [], does = f => () => tidy(Promise.resolve().then(f).then(paint))
    if (j.kind === 'intent' && j.state === 'done' && j.raw?.outputs?.length) b.push(button('Save file', does(() => jobs.save(j)), {main: true}))
    if (j.kind !== 'intent' && j.source === 'hive' && isOpen(j) && !j.draft) b.push(j.paused ? button('Resume', does(() => jobs.resume(j))) : button('Pause', does(() => jobs.pause(j)), {title: 'HIVE stops after the step it is on'}))
    if (j.kind !== 'intent' && (j.state === 'failed' || j.state === 'cancelled' && j.source === 'forge')) b.push(button('Try again', does(() => jobs.retry(j)), {main: true}))
    if (isOpen(j)) b.push(button('Cancel', does(() => jobs.cancel(j))))
    if (j.state === 'failed') b.push(button('Let it go', does(() => jobs.forget(j))))
    return b
  }
  const line = j => {
    const bar = el('progress', {max: 1}), small = el('small')
    const fresh = () => {
      bar.value = j.state === 'done' ? 1 : j.progress; bar.hidden = !isOpen(j)
      small.textContent = [`${j.draft && isOpen(j) ? 'not started yet' : j.paused ? 'paused' : j.state}${j.state === 'running' ? ` ${Math.round(j.progress * 100)} %` : ''}`, isOpen(j) && j.source === 'forge' ? time(j.eta) : '', j.reason ?? '', j.source === 'hive' ? 'HIVE' : 'workshop'].filter(Boolean).join(' · ')
    }
    fresh(); live.push(fresh)
    return el('li', {}, el('b', {}, j.title), small, bar, el('div.row', {}, ...controls(j), button('Look inside', () => api.wire(j))))
  }
  const list = (some, none) => some.length ? el('ul', {}, ...some.map(line)) : el('p', {}, none)
  const gods = (now, pick, only = GODS) => el('ul.gods', {}, ...only.map(g => el('li', {}, el('button', {type: 'button', '--c': colourOf(g), 'aria-pressed': g === now, onclick: () => pick(g)}, nameOf(g)))))
  /** Text that keeps growing; the page follows it only while he is at its end. */
  const follow = f => {
    const pre = el('pre')
    let was = null
    const fresh = () => { const t = f(); if (t === was) return; const low = was !== null && side.scrollHeight - side.scrollTop - side.clientHeight < 90; was = pre.textContent = t; if (low) side.scrollTop = side.scrollHeight }
    fresh(); live.push(fresh)
    return pre
  }
  const LOGS = {
    Log: j => [follow(() => (j ? j.lines : jobs.list.flatMap(x => x.lines.map(l => [l, x.title])).sort((a, b) => a[0] < b[0] ? -1 : 1).slice(-120).map(([l, t]) => `${l.slice(0, 12)}  [${t}]${l.slice(12)}`)).join('\n') || 'No job has run yet.')],
    Events: j => [el('p', {}, 'Raw messages as they arrive: this PC’s telemetry, and HIVE’s event stream while it is connected.'),
      follow(() => [j?.raw && JSON.stringify(j.raw, null, 1).slice(0, 6000), jobs.stream.slice(-30).join('\n') || '(no HIVE events)', get().last ? JSON.stringify(get().last, null, 1) : '(no telemetry)'].filter(Boolean).join('\n\n'))],
    'Tree diff': j => [el('p', {}, j ? 'What this job changed in the tree of the world.' : 'The last changes in the tree of the world.'), diffLines(j ? j.diff : get().diffs.flat().slice(-80))],
    Scene: () => {
      const box = el('textarea', {value: state.text, spellcheck: false, 'aria-label': 'Scene command', oninput: e => { state.text = e.target.value }}), out = el('pre', {}, state.answer)
      const run = () => { try { const r = act.run(JSON.parse(state.text)); state.answer = r?.diff ? r.diff.slice(0, 12).join('\n') || 'Nothing to change.' : 'Done.' } catch (e) { state.answer = e.message } out.textContent = state.answer }
      return [el('p', {}, 'One JSON command. The world changes at once, and it can be undone.'), box, el('div.row', {}, button('Run', run, {main: true}), button('Undo', act.undo)), out,
        el('h3', {}, 'What was run'), follow(() => get().commands.slice(-14).map(c => JSON.stringify(c).slice(0, 220)).join('\n') || '(nothing yet)'),
        el('h3', {}, 'Commands'), el('pre', {}, 'block.set  block.fill\nthing.put  thing.remove\npin.put  pin.remove\ntemple.close\norder.furniture  order.temple  order.room\nview.go {"level": "tree|realm|base", "god": "golem"}\n\nblocks: ' + BLOCKS.filter(Boolean).map(b => b.id).join(' '))]
    },
  }
  /** Pages of the Genie's own menu: groups of buttons. */
  const offer = groups => groups.flatMap(({title, key, items}) => [title && el('h3', {}, title, key && el('kbd', {}, key)), el('div.offer', {}, ...items.map(i => el('button' + (i.danger ? '.danger' : ''), {type: 'button', id: 'do-' + i.id, 'aria-pressed': i.on === undefined ? undefined : i.on, onpointerenter: i.quip && (e => { if (e.pointerType === 'mouse') genie.react('quip', {line: i.quip}) }),
    onclick() { const page = state.open; i.run(); if (state.open === page) i.stay ? paint() : api.close() }}, el('b', {}, i.label), i.key && el('kbd', {}, i.key), i.hint && el('small', {}, i.hint))))])
  const PAGES = {
    looks() {
      const m = menus.page('arcane'), s = get()
      const amtVal = Number.isFinite(s.lookAmt) ? s.lookAmt : 1
      const sizeVal = Number.isFinite(s.lookSize) ? s.lookSize : 1
      const sizeT = Math.max(0, Math.min(1, (Math.log2(Math.max(0.25, Math.min(4, sizeVal))) + 2) / 4))
      const amtOut = el('small', {}, `Strength: ${Math.round(amtVal * 100)}%`)
      const sizeOut = el('small', {}, `Material Size: ${sizeVal.toFixed(2)}×`)
      const fine = el('input', {type:'checkbox', checked:s.fineSymbols, disabled:s.structuralMix>0,
        onchange:e=>act.fineSymbols(e.target.checked)})
      const mixOut = el('small', {}, `Material patterns ${Math.round(100 * (s.structuralMix ?? 0))}%`)
      const tune = el('div.zone-card.look-tune', {},
        el('div.row', {},
          el('b', {}, `Active look: ${s.lookName || 'Symbols'}`),
          button('Prev', () => act.lookStep?.(-1)),
          button('Next', () => act.lookStep?.(1)),
          button('Reset', () => act.lookReset?.()),
        ),
        el('label.slider-row', {},
          amtOut,
          el('input', {
            type: 'range', min: '0', max: '2', step: '0.05', value: String(amtVal),
            oninput: e => { const v = +e.target.value; amtOut.textContent = `Strength: ${Math.round(v * 100)}%`; act.lookTune?.({amt: v}) },
          }),
        ),
        el('label.slider-row', {},
          sizeOut,
          el('input', {
            type: 'range', min: '0', max: '1', step: '0.01', value: String(sizeT),
            oninput: e => { const sz = +(2 ** (4 * (+e.target.value) - 2)).toFixed(2); sizeOut.textContent = `Material Size: ${sz.toFixed(2)}×`; act.lookTune?.({size: sz}) },
          }),
        ),
        s.lookId === 'ascii' && !s.is2D && el('label.slider-row', {},
          mixOut,
          el('input', {
            type: 'range', 'aria-label': 'Material patterns', min: '0', max: '1', step: '0.05', value: String(s.structuralMix ?? 0),
            oninput: e => {
              const v = +e.target.value
              mixOut.textContent = `Material patterns ${Math.round(100 * v)}%`
              fine.disabled = v>0
              act.patternMix?.(v)
            },
          }),
        ),
        s.lookId === 'ascii' && !s.is2D && el('label', {}, fine, ' Fine symbols at zero pattern mix'),
        s.boxLooks && el('div.row', {}, ...s.boxLooks.map(([id,label])=>button(label,()=>act.boxLook(id)))),
      )
      return [m.title, tune, ...offer(m.groups)]
    },
    shop() {
      const have = get(), detail = el('select', {'aria-label': 'Detail', onchange: e => { state.detail = e.target.value; e.target.blur(); paint() }}, ...['draft', 'fine', 'museum'].map(d => el('option', {value: d, selected: d === state.detail}, d)))
      const cost = item => time(jobs.speed ? estimateSec({id: item, detail: state.detail}, jobs.speed) : null), order = o => () => act.run({...o, detail: state.detail})
      const good = (name, item, o) => el('li.good', {}, el('div', {}, el('b', {}, name), el('small', {}, cost(item))), button('Build', order(o)))
      if (have.closed.length && !have.closed.includes(state.temple)) state.temple = have.closed[0]
      return ['Workshop', el('p', {}, 'This PC computes everything here while you watch. It is finished when the work is, not when a clock runs out.'), el('div.row', {}, 'Detail', detail),
        el('h3', {}, 'Furniture'), el('p', {}, 'It goes where the crosshair last was.'), el('ul', {}, ...['chair', 'table', 'lamp', 'bench', 'statue'].map(i => good(catalogItem(i).name, i, {cmd: 'order.furniture', item: i}))),
        el('h3', {}, 'Another room'), have.wing ? el('ul', {}, good(have.wing, 'lamp', {cmd: 'order.room'})) : el('p', {}, 'The house has all three wings, or they are being built.'),
        el('h3', {}, 'Temple portals'), el('p', {}, 'Walk through one and you are in that god’s realm.'),
        ...(have.closed.length ? [gods(state.temple, g => { state.temple = g; paint() }, have.closed), el('ul', {}, good(`Temple of ${nameOf(state.temple)}`, 'arch', {cmd: 'order.temple', god: state.temple}))] : [el('p', {}, 'All 24 stand.')]),
        el('h3', {}, 'Instruments'), el('p', {}, 'Live readings to stand in your base. None is there until you put it there.'), el('div.row', {}, ...have.meters.map(([m, name]) => button(name, () => act.meter(m)))),
        el('h3', {}, 'In the queue'), list(jobs.list.filter(j => j.source === 'forge' && (isOpen(j) || j.state === 'failed')), 'Nothing is being built.')]
    },
    sandbox() {
      const s = get()
      if (!s.layoutStore || !s.perfGovernor) {
        return ['Sandbox', el('p', {}, 'Sandbox layout controls are unavailable in this view.')]
      }
      return renderCustomizerPanel({
        layoutStore: s.layoutStore,
        governor: s.perfGovernor,
        focusEngine: s.focusEngine,
        onBringToLife: act.bringToLife,
        onExport: act.exportLayout,
        onOpenCardDeck: s.openCardDeck ?? null,
        onSay: (m, ms) => api.say(m, ms),
      })
    },
    zones() {
      const z = state.zone ? ZONE_BY_ID[state.zone] : null
      const stratumOf = tier => STRATA.find(s => s.id === tier)
      const zState = z ? get().zoneState?.(z.id) : null
      const dio = zState?.diorama
      const conns = z ? getConnectionsForZone(z.id) : []
      const stages = z ? stagesOf(z.id, get().stages) : []
      let zoneMeta = null
      if (z && (z.entranceName || z.culture)) {
        zoneMeta = el('small')
        const freshZone = () => {
          const st = get().zoneState?.(z.id)?.interaction
          zoneMeta.textContent = [z.culture, z.entranceName ? `Entrance: ${z.entranceName}` : '', st?.state].filter(Boolean).join(' · ')
        }
        freshZone(); live.push(freshZone)
      }
      return ['Travel', ...offer(menus.page('travel').groups),
        el('h3', {}, 'World Tree Zones'),
        el('div.row', {},
          button('Overview (Whole Tree)', () => { state.zone = null; act.overview?.(); paint() }, {main: !z}),
          ...THEME_IDS.map(id => button(THEMES[id].label, () => { act.theme?.(id); paint() }, {main: get().theme === id})),
        ),
        z && el('div.zone-card', {},
          el('span.stratum-tag', {}, `${stratumOf(z.tier)?.label ?? z.tier} · ${stratumOf(z.tier)?.yLabel ?? ''}`),
          el('h3', {}, `${z.name}: ${z.subtitle}`),
          el('p', {}, z.osFunction),
          zoneMeta,
          stages.length > 0 && el('ul', {'aria-label': 'What improves itself here'}, ...stages.map(s => el('li', {}, el('b', {}, s.stage), ` · ${s.title}`))),
          el('small', {}, 'Visual preview only: OS module not connected here.'),
          el('div.row', {}, button(z.hook.label, () => { act.zoneAction?.(z.id, z.hook.action); paint() }, {main: true})),
          dio && el('div.scene-strip', {},
            button('Prev', () => { act.zoneScene?.(z.id, -1); paint() }),
            el('small', {}, `${dio.title} (${dio.sceneIndex}/${dio.total})`),
            button('Next', () => { act.zoneScene?.(z.id, 1); paint() }),
          ),
          el('h3', {}, 'Mapped Pantheon Gods'),
          gods(null, x => act.go('realm', x), z.gods),
          el('h3', {}, 'Connected Locations'),
          el('div.zones-list', {}, ...conns.map(c => {
            const otherId = c.from === z.id ? c.to : c.from
            const other = ZONE_BY_ID[otherId]
            return button(`${other?.name ?? otherId}`, () => { state.zone = otherId; act.focusZone?.(otherId); paint() }, {title: c.label})
          })),
        ),
        ...STRATA.map(st => {
          const listInTier = ZONES.filter(item => item.tier === st.id)
          if (!listInTier.length) return null
          return el('div', {},
            el('h3', {}, `${st.label} (${st.yLabel})`),
            el('div.zones-list', {}, ...listInTier.map(item =>
              el('button', {type: 'button', 'aria-pressed': item.id === state.zone, onclick: () => { state.zone = item.id; act.focusZone?.(item.id); paint() }},
                el('span', {}, `${item.name} · ${item.subtitle}`),
                ...stagesOf(item.id, get().stages).map(s => el('small', {}, `${s.stage}: ${s.title}`)),
                el('small', {}, item.gods.map(nameOf).join(', ')),
              ),
            )),
          )
        }),
      ]
    },
    realm() {
      const g = state.god, r = PANTHEON_ROSTER[g], mine = jobs.of(g), dio = get().realmBackdrop?.(), roomInfo = get().realmRoom?.()
      let roomCard = null
      if (roomInfo) {
        const tag = el('span.stratum-tag')
        const sub = el('small')
        const freshRoom = () => {
          const ri = get().realmRoom?.() ?? roomInfo
          tag.textContent = [ri.culture, ri.interaction?.state].filter(Boolean).join(' · ')
          sub.textContent = `Entrance: ${ri.entranceName}${ri.interaction?.cue ? ': ' + ri.interaction.cue : ''}`
        }
        freshRoom(); live.push(freshRoom)
        roomCard = el('div.zone-card', {},
          tag,
          el('h3', {}, roomInfo.roomName),
          sub,
          el('small', {}, 'Visual preview only: OS module not connected here.'),
          el('div.row', {},
            button('Preview Workstation', () => { act.realmAction?.('workstation'); freshRoom() }, {main: true}),
            button('Trigger Entrance', () => { act.realmAction?.('entrance'); freshRoom() }),
          ),
        )
      }
      return [nameOf(g), el('p', {}, r.epithet ?? r.title ?? r.role ?? ''), el('div.row', {}, button('Fly to the tree', () => act.go('tree', g)), button('My base', () => act.go('base'))),
        roomCard,
        dio && el('div.scene-strip', {},
          button('Prev', () => { act.realmScene?.(-1); paint() }),
          el('small', {}, `Backdrop: ${dio.title} (${dio.sceneIndex}/${dio.total})`),
          button('Next', () => { act.realmScene?.(1); paint() }),
        ),
        el('h3', {}, 'Queue and overrides'), el('p', {}, 'What you press here goes straight to the job. ' + (!jobs.hive ? 'HIVE is not connected: this page was not opened by the Coordinator.' : jobs.live ? 'HIVE is connected.' : 'HIVE does not answer.')),
        list(mine, `${nameOf(g)} has nothing to do.`), mine.some(isOpen) && button(`Cancel everything ${nameOf(g)} has open`, () => { for (const j of mine.filter(isOpen)) tidy(jobs.cancel(j)) }),
        el('h3', {}, 'Other realms'), gods(g, x => act.go('realm', x))]
    },
    wire() {
      const j = state.job
      return [j ? j.title : 'The wire', el('p', {}, j ? 'The raw view of one job.' : 'The raw view of every job.'), j && el('div.row', {}, ...controls(j), button('Every job', () => api.wire(null))),
        el('div', {role: 'tablist'}, ...Object.keys(LOGS).map(t => el('button', {type: 'button', role: 'tab', 'aria-selected': t === state.tab, onclick: () => { state.tab = t; paint() }}, t))), el('div', {role: 'tabpanel'}, ...LOGS[state.tab](j))]
    },
    menu() {
      const s = get(), keys = (...rows) => el('dl', {}, ...rows.flatMap(([k, t]) => [el('dt', {}, k), el('dd', {}, t)])), flip = (on, name, small, f) => el('label.flip', {}, el('input', {type: 'checkbox', checked: on, onchange: e => f(e.target.checked)}), el('div', {}, name, small && el('small', {}, small)))
      return ['Settings', el('p.now', {}, s.saved), el('div.row', {}, button('Save to a file', act.download), button('Load a file', act.upload), button('Undo', act.undo)),
        el('h3', {}, 'Environment Theme'), el('div.row', {}, ...THEME_IDS.map(id => button(THEMES[id].title, () => { act.theme?.(id); paint() }, {main: s.theme === id}))),
        el('h3', {}, 'Compute Tier'), el('div.row', {},
          button('Full 3D', () => act.computeTier?.('full'), {main: s.computeTier === 'full'}),
          button('Freeze 3D (Still)', () => act.computeTier?.('still'), {main: s.computeTier === 'still'}),
          button('Release GPU (Headless)', () => act.computeTier?.('headless'), {main: s.computeTier === 'headless'})),
        s.computeNote && el('p', {}, s.computeNote),
        ...(s.perfGovernor ? [el('h3', {}, 'Visual Tier (Hybrid Governor)'), buildTierControls({doc: document, governor: s.perfGovernor, onSay: (m, ms) => api.say(m, ms), compact: true})] : []),
        el('h3', {}, 'Lean and fight with the camera'), flip(s.camera, 'Use the webcam', s.cameraNote, act.camera), flip(s.sound, 'Sound', null, act.sound), ...offer(menus.page('chat').groups),
        el('h3', {}, 'Keys'), keys(['T N H', 'Tree, realm, my base'], ['M', 'Me. Open and close'], ['G V P', 'Travel and zones, switch theme, symbols or engraved'], ['[ ] \\', 'Cycle all 27 art filters, or A/B clean vs filter'], ['K J', 'In your base: next biome, sun or moon'], ['Tab Q C', 'Punch or spells, cast, punch'], ['W A S D', 'Walk. Shift runs, Space jumps'], ['Mouse', 'Look. Left breaks or strikes, right places'], ['1 to 0', 'Choose a block, or turn the wheel'], ['E', 'Use what you look at'], ['R', 'Take away furniture or a pin'], ['U', 'Undo'], ['Z X', 'Lean left, lean right'], ['F', 'Hold to guard. After 0.3 s you are in a fight'], ['B L', 'Workshop, wire'], ['Esc', 'Close me, mouse back']),
        el('h3', {}, 'Fights'), el('p', {}, 'In a fight, time runs only as fast as you do. Hold an open palm to the camera for 0.6 s to set where your head rests. Turn your head more than 10° to circle what you are locked on.'),
        el('p', {}, 'The Kraken comes when graphics memory is above 85 %. Beating it is for the trophy. Only closing a program frees memory.'),
        el('h3', {}, 'The camera'), el('p', {}, 'Weave three or four signs and you see yourself from behind; five or more, and the camera goes up over the spell. The last enemy falls in slow motion. Punch again to be back in your own eyes. Reduced motion in your system settings keeps it all in first person.'),
        el('h3', {}, 'Flying and fighting: Sky Fist'), el('p', {}, 'Press 9, or show one hand with thumb and little finger out. In the air you are locked on to whoever you fight. Press 0, or press both open hands down with the fingers pointing at the floor, and you land: then nothing is locked on.'),
        keys(['W A S D', 'Fly where you look, circle your target'], ['Space X', 'Up, down'], ['Shift', 'With A S D: sidestep, shakes off a blow. Held: rocket at the target. Twice: round to its back'], ['Left', 'Punch. Fourth blow throws: Space up, X down, A stuns, D sweeps. Again while it flies: vanish behind it'], ['Right', 'Hold and let go: smash, breaks a guard'], ['C', 'Energy shot. Held: beam'], ['E', 'Hold to charge ki'], ['F', 'Guard. In the last moment: vanish behind it'], ['R', 'Next target']),
        el('h3', {}, 'Voices'), el('p', {}, 'Handoffs are written, not spoken: this build has no recorded lines.')]
    },
  }
  const fields = () => [...side.querySelectorAll('button,select,input,textarea')]
  function paint() {
    if (!PAGES[state.open]) return
    if (['intent','audio'].includes(state.job?.kind) && !jobs.list.includes(state.job)) state.job = null
    const top = side.scrollTop, focus = fields().indexOf(document.activeElement)
    live = []
    const [title, ...body] = PAGES[state.open]()
    side.replaceChildren(el('button.shut', {type: 'button', 'aria-label': 'Close', onclick: e => api.close(!e.detail)}, '×'), el('button.back', {type: 'button', onclick: () => genie.openRing(['here'])}, '< back'), el('h2', {}, title), ...body.filter(Boolean))
    side.scrollTop = top; if (focus >= 0) fields()[focus]?.focus({preventScroll: true})
  }
  setInterval(() => live.forEach(f => f()), 250)
  const RINGS = {genie: [], world: ['here', 'world'], arcane: ['here', 'arcane']}, hide = () => { side.inert = true; side.classList.remove('on'); live = [] }
  const api = {
    state, paint, get open() { return state.open },
    /** What is in his ring opens there, everything else as a window. */
    show(name, o = {}) { if (RINGS[name]) return genie.openRing(RINGS[name]); if (genie.ring.open) genie.ring.close(); Object.assign(state, o); const fresh = state.open !== name; state.open = name; side.inert = false; side.scrollTop = 0; paint(); if (fresh) { side.classList.remove('on'); void side.offsetWidth } side.classList.add('on'); genie.open(name); side.focus({preventScroll: true}); act.opened(true) },
    /** The ring came or went: it takes the place of the window. */
    ring(on) { if (on) { state.open = 'genie'; hide() } else if (state.open === 'genie') state.open = null; act.opened(!!state.open) },
    toggle(name) { state.open === name ? api.close() : api.show(name, name === 'wire' ? {job: null} : {}) },
    /** home: closed with a key, so the focus goes back to him. */
    close(home = false) { if (!state.open) return; if (genie.ring.open) return genie.ring.close(home); state.open = null; hide(); genie.open(null); act.opened(false); if (home) $('genie').focus({preventScroll: true}) },
    wire(j) { api.show('wire', {job: j}) },
    /** The queue changed: the page that shows it is laid anew, but never under somebody's typing. */
    fresh() { if (state.open && !['menu', 'genie'].includes(state.open) && !(state.open === 'wire' && state.tab === 'Scene') && document.activeElement?.tagName !== 'SELECT') paint() },
    /** News comes out of the Genie's mouth. */
    say(text, ms = 4200) { genie.say(text, ms) },
    receipt(j) {
      if (j.kind === 'intent' || j.kind === 'audio') return
      const li = el('li', {'--c': j.state === 'failed' ? 'var(--rose)' : colourOf(j.god)}), off = () => li.remove(), pin = (w, t) => button(t, () => { if (act.pin(j, w)) off() })
      const raw = j.source === 'hive' ? `[HIVE task ${j.hiveId}]` : `[worker bake ${j.item} --seed ${j.seed} --detail ${j.order.detail}]\n[${num(j.samples)} samples, ${num(j.triangles)} triangles]`
      li.append(el('details', {}, el('summary', {}, plain(j)), el('pre', {}, raw), diffLines(j.diff), el('div.row', {}, el('small', {}, 'Pin to base:'), pin('dial', 'Dial'), pin('monitor', 'Monitor'), pin('button', 'Button')), el('div.row', {}, button('Look inside', () => api.wire(j)))), el('button.shut', {type: 'button', 'aria-label': 'Put this receipt away', onclick: off}, '×'))
      const all = $('receipts'); all.prepend(li); [...all.children].filter(c => !c.dataset.keep).slice(3).forEach(c => c.remove())          // an open question stays
    },
    fight(f) {
      $('fight').hidden = !f; if (!f) return
      const [name, bar] = $('fight').children
      name.textContent = f.name; $('fight').classList.toggle('sky', !!f.note); bar.hidden = f.hp === null; bar.value = f.hp ?? 0; $('hearts').textContent = '♥'.repeat(f.hearts); $('pace').textContent = f.note ?? `time ×${f.pace.toFixed(2)}`
    },
  }
  return api
}

/** Names floating over things: at most seven, the nearest. */
export function createTags(root) {
  const pool = Array.from({length: 7}, () => { const d = el('div', {hidden: true}, el('span'), el('small')); root.append(d); return d })
  let p = null
  return (list, camera) => {
    p ??= camera.position.clone()
    const seen = []
    for (const t of list) { const d = p.set(t.x, t.y, t.z).distanceTo(camera.position); p.project(camera); if (p.z < 1 && Math.abs(p.x) < .98 && Math.abs(p.y) < .9 && d < (t.far ?? 40)) seen.push([d - (t.first ?? 0), p.x, p.y, t]) }
    seen.sort((a, b) => a[0] - b[0])
    pool.forEach((d, i) => {
      d.hidden = !seen[i]; if (!seen[i]) return
      const [, x, y, t] = seen[i], text = [t.text, t.small, t.bad].join('|')
      if (d.was !== text) { d.was = text; d.firstChild.textContent = t.text; d.lastChild.textContent = t.small ?? ''; d.lastChild.hidden = !t.small; d.className = t.bad ? 'bad' : ''; d.style.setProperty('--c', t.colour ?? 'var(--line)') }
      d.style.transform = `translate(${((x * .5 + .5) * innerWidth).toFixed(1)}px,${((-y * .5 + .5) * innerHeight).toFixed(1)}px) translate(-50%,-100%)`
    })
  }
}
