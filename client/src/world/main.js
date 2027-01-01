// The World Tree: three zoom levels over one real queue. Level 0 the tree, level 1 a god's realm, level 2 the wire. The base is where he lives.
/* global forgeWorkerSource */
import {THREE, SUN, createStage} from './stage.js'
import {createSuite} from './suite/index.js'
import {embeddedVisionFiles} from './suite/camera.js'
import {installSuiteControls} from './suite/controls.js'
import {createGoreFunction} from './suite/gore-host.js'
import {GLTFLoader} from 'spatial-loader'
import {createTitans} from '../../../scaffold/interface/genesis/arena/titan.mjs'
import {openStore} from '../../../scaffold/interface/genesis/arena/forge/store.mjs'
import {createSound} from '../../../scaffold/interface/genesis/arena/sound.mjs'
import {createRoomAcoustics} from './acoustics.js'
import {catalogItem} from '../../../scaffold/interface/genesis/arena/forge/catalog.mjs'
import {createCoordinatorClient, readCoordinatorMeta} from '../../../scaffold/interface/genesis/coordinator-client.mjs'
import {GODS, bytesOf, nameOf, colourOf} from './gods.js'
import {createTree, SEATS} from './tree.js'
import {createRealm} from './realm.js'
import {THEMES, THEME_IDS, nextTheme, normalizeTheme, readSavedTheme, saveTheme} from './themes.js'
import {GAME_LOOKS, LOOK_GROUPS, LOOK_IDS, getLook, normalizeLookId, nextLookId, isNativeAsciiLook, clampLookAmt, clampLookSize, defaultLookSize, readSavedLook, saveLook} from '../../../scaffold/interface/genesis/arena/materials/lbf-looks.mjs'

import {ZONES, ZONE_BY_ID, stagesOf} from './zones.js'
import {createBase, STARS, BASE_WORLD_SPOTS, BASE_SPELL_LOADOUT, SKY_SPELL, BIOME_ORDER, getBiomeSpec, heatForSpell, formatWantedStars} from './base.js'
import {createPlayer} from './player.js'
import {effectiveViewYaw, pickFp2DBlock} from './fp25d-renderer.js'
import {createFoes} from './foes.js'
import {createSkyFight} from './sandbox/sky-fight.js'
import {createCastCamera, tierFor} from './sandbox/cast-camera.js'
import {createDynamicCamera, CAMERA_PERSPECTIVE} from './sandbox/dynamic-camera.js'
import {HITSTOP} from './sandbox/arm-moves.js'
import {createHoldables, PLACES} from './sandbox/holdables.js'
import {placeToys, toyGeometry} from './sandbox/toys.js'
import {RenderTier, TIER_NAMES, createPerformanceGovernor} from './sandbox/performance-governor.js'
import {ARCHETYPE_MAP, createSectorLayoutStore, resolveArchetypeId} from './sandbox/sector-layout.js'
import {createTierSurface} from './sandbox/tier-surface.js'
import {createSectorPropStage} from './sandbox/archetype-props.js'
import {CharacterState, createDiegeticCharacter, createDiegeticCharacterMesh} from './sandbox/diegetic-character.js'
import {createFocusRefocusManager} from './sandbox/focus-engine.js'
import {createRoom, BLOCKS, METERS} from './room.js'
import {createJobs, checkOrder, isOpen} from './jobs.js'
import {createKeeper} from './keeper.js'
import {createLink, createGovernor} from './link.js'
import {createPanels, createTags, $, el} from './panels.js'
import {createGenie} from '../../../scaffold/interface/genesis/genie/index.mjs'
import {createMorphCrosshairOverlay} from '../../../scaffold/interface/genesis/genie/morph-crosshair.mjs'
import {createBlobMenuRegistry} from './genie/menus.js'
import {CRATES, DESK, planOf, templeCells, templeSite, wingCells} from './plans.js'
import {createHeadLean, createHold, createStanceGate, createClock, createSpeed, createWrists, createCombatCamera, readBody, NO_FACE, PALM_S} from '../input/combatTracker.js'
import {freeHands} from '../input/handGrip.js'
import {createHandSignTracker, SIGN_CATALOG, SPELL_TO_SIGN, isLandingSign} from '../input/handSigns.js'
import {createUnifiedController, PADDLE_KEY_FALLBACKS} from '../input/unifiedController.js'
import {HAUNT_IMPORTS} from './basement/haunt-imports.js'
import {createRogueliteDirector} from './basement/roguelite-director.js'
import {createBasementScene} from './basement/basement-scene.js'
import {createBasementHud} from './basement/basement-hud.js'
import {createTrolleyCinematic} from './basement/trolley-cinematic.js'

const COPY = 'hexgenie-world', BAG = BLOCKS.map((b, i) => [b, i]).filter(([b]) => b).slice(0, 10).concat([[BLOCKS[11], 11]]), touch = matchMedia('(pointer: coarse)').matches
const local = {get() { try { return JSON.parse(localStorage.getItem(COPY)) } catch { return null } }, set(v) { try { localStorage.setItem(COPY, JSON.stringify(v)); return true } catch { return false } }}

async function start() {
  const stage = await createStage({canvas: $('view'), onFrame: frame, onLost: (lost, info) => {
    if (lost) {
      panels?.say(info?.voluntary ? 'Graphics context released for workstation compute. Saved world unchanged.' : 'The graphics card was taken away. The work goes on; the picture comes back by itself.')
    } else {
      panels?.say('The picture is back.')
    }
  }})
  const canvas = $('view')
  const {camera, lean} = stage, store = await openStore(globalThis.indexedDB, 'hexgenie-world'), sound = createSound(), acoustics = createRoomAcoustics()
  acoustics.on = sound.on
  let panels = null, genie = null, meter = '', computeNote = 'Full 3D active. GPU changes only happen when you press a button here.', level = 'tree', T = null, mode = null, handle = null, warp = 0, last = null, shot = null, block = 0, hearts = STARS, hurtAt = 0, pulse = 0, strikeAt = 0, bossArmed = true, tags = [], tagT = 0, readT = 0, realmFocusT = 0, cameraOn = false, cameraNote = 'Your head leans and circles, your fists strike. No picture leaves this page.', body = null, bodyAt = 0, faceless = 0, quake = 0, manualHeadless = false, gpuLeaseActive = false, jobRev = 0, cachedJobRev = -1, cachedOpen = [], cachedWorking = new Set(), cachedBusy = new Set(), lastCapWarned = null, govWarmupUntil = Infinity
  const undo = [], diffs = [], commands = [], blurbs = new Map()

  // ---------------------------------------------------------------- the room and where it is kept
  const room = createRoom(null, done => { base?.changed(done.command); keeper.touched() })
  let base = null, suite = null, suiteControls = null, suiteCamera = false, gore = null
  const link = createLink({onOpen: open => { if (open && handle) keeper.reconcile() }, onData: data => { last = data; T = data?.gpu ? data : null; if (handle) tide() }})
  const file = () => { room.player = level === 'base' || player?.moved ? player.state() : room.player; return room.state() }
  const keeper = createKeeper({room, file, link, local,
    adopt(state) { room.load(state); undo.length = 0; base.changed(null); player.put(room.player); mend(); panels.fresh() },
    ask({theirs, mine}) {
      const pick = f => async () => { if (!await f()) panels.say('The telemetry service does not answer. Try again in a moment.') }
      const li = el('li', {'--c': 'var(--gold)', 'data-keep': '1'}, el('p', {}, 'Your base was also changed somewhere else. Which one should stay?'), el('div.row', {},
        el('button.main', {type: 'button', onclick: pick(theirs)}, 'The other one'), el('button', {type: 'button', onclick: pick(mine)}, 'This one')))
      $('receipts').prepend(li)
      return () => li.remove()
    }})

  // ---------------------------------------------------------------- jobs
  let liveDesks = null
  let watchedDeskId = null
  let liveDeskSyncInflight = null
  let liveDeskSyncQueued = false
  let liveDeskEpoch = 0
  function clearLiveDesks() {
    liveDeskEpoch++
    liveDesks = null
    watchedDeskId = null
    if (panels?.open === 'deskView') panels.fresh()
  }
  function handleGpuLease(ev) {
    if (stage.is2D) return
    if (ev?.phase === 'requested') {
      if (ev?.resync && gpuLeaseActive) return
      gpuLeaseActive = true
      keeper.touched()
      stage.yield()
      computeNote = `GPU yielded cleanly for local ${ev.engine || 'compute'} job. 3D resumes automatically when done.`
      tierSurface?.render()
      if (!ev?.resync) panels?.say(computeNote, 4200)
    } else if (ev?.phase === 'released') {
      if (ev?.resync && !gpuLeaseActive) return
      gpuLeaseActive = false
      if (!manualHeadless && perfGovernor?.getState?.().activeTier === RenderTier.TIER_3D) {
        perfGovernor.resetSamples()
        govWarmupUntil = Math.max(govWarmupUntil, performance.now() + 2500)
        stage.resume().then((ok) => {
          computeNote = ok ? 'Full 3D resumed after local GPU job.' : 'Waiting for graphics context restore.'
          tierSurface?.render()
          if (panels?.open === 'menu') panels.paint()
        })
      } else {
        tierSurface?.render()
      }
    }
  }
  function reconcileDesksFromSnapshot(snap) {
    const desks = snap?.desks
    if (!desks || typeof desks !== 'object') return
    const slots = sectorLayout?.getState?.().slots ?? []
    for (const [aid, d] of Object.entries(desks)) {
      if (!d || typeof d !== 'object') continue
      const matched = slots.find(s => resolveArchetypeId(s.archetype_id) === aid)
      if (!matched) continue
      const nextStatus = d.state === 'RUNNING' ? CharacterState.RUNNING
        : d.state === 'DONE' ? CharacterState.DONE
          : d.state === 'WAITING_FOR_USER' ? CharacterState.WAITING_FOR_USER
            : CharacterState.IDLE
      tierSurface?.setToolStatus?.(matched.tool_id, nextStatus)
      propStage?.setPropStatus?.(matched.tool_id, nextStatus)
      if (nextStatus === CharacterState.RUNNING) {
        const worldAnchor = propStage?.getAnchorWorldPos?.(matched.slot_index)
        if (worldAnchor) {
          diegeticChar?.bindJob?.({
            toolId: matched.tool_id,
            slotIndex: matched.slot_index,
            anchor: worldAnchor,
            verb: d.verb || ARCHETYPE_MAP[aid]?.verb || 'channeling_tapping',
            status: nextStatus,
          })
        }
      }
    }
  }
  async function syncLiveDesks() {
    if (!hive?.isLive?.()) return null
    if (liveDeskSyncInflight) {
      liveDeskSyncQueued = true
      return liveDeskSyncInflight
    }
    const reqEpoch = liveDeskEpoch
    liveDeskSyncInflight = (async () => {
      try {
        const snap = await hive.desksLive()
        if (reqEpoch !== liveDeskEpoch) return null
        liveDesks = snap
        if (typeof snap?.gpu_lease_active === 'boolean' && snap.gpu_lease_active !== gpuLeaseActive) {
          handleGpuLease({type: 'gpu_lease', phase: snap.gpu_lease_active ? 'requested' : 'released', engine: 'resync', resync: true})
        }
        reconcileDesksFromSnapshot(snap)
        if (panels?.open === 'deskView') panels.fresh()
        return liveDesks
      } catch {
        if (reqEpoch === liveDeskEpoch) clearLiveDesks()
        return null
      } finally {
        liveDeskSyncInflight = null
        if (liveDeskSyncQueued) {
          liveDeskSyncQueued = false
          syncLiveDesks()
        }
      }
    })()
    return liveDeskSyncInflight
  }
  function applyDeskBuildEvent(ev) {
    if (!ev || typeof ev !== 'object') return
    syncLiveDesks()
  }
  const jobs = await createJobs({
    store,
    workerSource: forgeWorkerSource,
    onLive: v => { jobRev++; if (v) syncLiveDesks(); else clearLiveDesks(); panels?.fresh() },
    onEvent: (j, what) => { jobRev++; heard(j, what) },
    onStopState: s => unifiedInput?.setStopped?.(s),
    onProfileChanged: clearLiveDesks,
    onDeskChanged: () => syncLiveDesks(),
    onDeskBuild: applyDeskBuildEvent,
    onGpuLease: handleGpuLease,
    mayStart: j => barred(j.order, j.extra.wing, j),
  })
  const built = () => new Set(room.lists.trophies.map(t => /^wing-(\d)$/.exec(t.id)).filter(Boolean).map(m => +m[1])), taken = () => new Set([...built(), ...jobs.list.filter(j => j.extra.wing !== undefined && (isOpen(j) || j.state === 'failed')).map(j => j.extra.wing)])
  const made = new Set(), lookOf = t => [t.item, t.seed, t.detail].join('/')
  const cellsOf = j => j.cells ??= j.order?.cmd === 'order.temple' ? templeCells(j.god) : j.extra.wing !== undefined ? wingCells(j.extra.wing) : []
  const blurb = (god, text, colour) => blurbs.set(god, {text, colour, until: performance.now() + 5500})
  function change(command, by) {
    const r = room.run(command)
    if (stage?.is2D) stage.invalidate?.()
    if (by !== 'quiet') { commands.push(r.command); if (commands.length > 60) commands.shift(); if (r.diff.length) { diffs.push(r.diff); if (diffs.length > 40) diffs.shift() } }
    if (by === 'player' && r.undo) { undo.push(r.undo); if (undo.length > 200) undo.shift() }
    return r
  }
  /** As much of it stands as the work is far. */
  function lay(j, upTo = j.progress) {
    const cells = cellsOf(j), n = Math.floor(cells.length * upTo), from = j.laid ?? 0
    if (n <= from) return
    j.laid = n
    const r = room.run({cmd: 'blocks.lay', cells: cells.slice(from, n)}); (j.diff ??= []).length < 60 && j.diff.push(...r.diff.slice(0, 12))
  }
  function heard(j, what) {
    // Private job details stay in the current task list, never in a HUD
    // bubble, pinned block or a receipt that survives a profile switch.
    if (j.kind === 'intent' || j.kind === 'audio') { j.told = true; return panels?.fresh() }
    if (j.extra.again) { if (what === 'done') finish(j); return panels?.fresh() }
    if (what === 'ordered') { tree.handoff('genie', j.god, colourOf(j.god), () => blurb(j.god, `Got it: ${j.title}`, colourOf(j.god))); blurb('genie', `${j.title}, for ${nameOf(j.god)}`, '#ffc27a') }
    if (what === 'running') blurb(j.god, `Working on ${j.title}`, colourOf(j.god))
    if (what === 'done') { finish(j); tree.handoff(j.god, 'genie', colourOf(j.god), () => blurb('genie', `${j.title} came back`, '#ffc27a')); blurb(j.god, `${j.title} is done`, colourOf(j.god)); sound.play('gear') }
    if (what === 'done' || what === 'failed') genie?.react(what === 'done' ? 'done' : 'fail')
    if (what === 'failed') { blurb(j.god, `Stuck: ${j.reason ?? j.title}`, '#ff5d7c'); panels.say(`${j.title} failed: ${j.reason ?? 'no reason given'}. The worker waits by it.`) }
    const jobToolId = j.tool_id ?? j.extra?.tool_id ?? j.order?.tool_id ?? null
    const activeSlot = jobToolId ? sectorLayout?.getState?.().slots?.find(s => s.tool_id === jobToolId) : null
    if (activeSlot && (what === 'running' || what === 'done' || what === 'failed')) {
      const nextStatus = what === 'running' ? CharacterState.RUNNING : what === 'done' ? CharacterState.DONE : CharacterState.WAITING_FOR_USER
      const verb = ARCHETYPE_MAP[resolveArchetypeId(activeSlot.archetype_id)].verb
      tierSurface?.setToolStatus?.(activeSlot.tool_id, nextStatus)
      propStage?.setPropStatus?.(activeSlot.tool_id, nextStatus)
      const worldAnchor = propStage?.getAnchorWorldPos?.(activeSlot.slot_index)
      if (worldAnchor) diegeticChar?.bindJob?.({toolId: activeSlot.tool_id, slotIndex: activeSlot.slot_index, anchor: worldAnchor, verb, status: nextStatus})
    }
    panels.fresh()
  }
  function finish(j) {
    if (j.source !== 'forge') return
    const {result} = j, id = j.extra.again ?? j.id
    const keepIt = () => { made.add(id); store.put('queue', 'built', [...made]).catch(() => {}); store.put('builds', id, {id, look: lookOf({...j, detail: j.order.detail}), result}).catch(() => panels.say('The browser has no space for this one. It is built again after a reload.')) }
    try {
      if (!j.extra.again) {
        lay(j, 1); j.diff ??= []
        const did = c => j.diff.push(...change(c).diff)
        const y = j.extra.y ?? 4
        // The room decides first; what it refuses is not shown either.
        did({cmd: 'thing.put', id, item: j.item, seed: j.seed, detail: j.order.detail, x: j.site.x, y, z: j.site.z, yaw: j.extra.yaw ?? 0})
        base.wanted.delete(id); base.putThing(room.lists.things.find(t => t.id === id), result); keepIt()
        if (j.order.cmd === 'order.temple') { did({cmd: 'temple.open', god: j.god, x: j.site.x, z: j.site.z}); did({cmd: 'trophy.add', id: 'temple-' + j.god, name: 'Temple of ' + nameOf(j.god), when: Date.now()}) }
        if (j.extra.wing !== undefined) did({cmd: 'trophy.add', id: 'wing-' + j.extra.wing, name: j.title, when: Date.now()})
      } else { const t = room.lists.things.find(t => t.id === id); if (!t || lookOf(t) !== lookOf({...j, detail: j.order.detail})) return; base.putThing(t, result); keepIt() }
      base.burst(new THREE.Vector3(j.site.x, 5.5, j.site.z), '#ffd98a', 40, 3)
    } catch (e) { panels.say(e.message) }
  }
  /** Things the room names but this page has no mesh for: from the store, or built again. */
  async function mend() {
    for (const id of [...base.wanted]) {
      base.wanted.delete(id)
      const kept = await store.get('builds', id).catch(() => null), t = room.lists.things.find(t => t.id === id); if (!t) continue
      try { if (kept?.look === lookOf(t)) { base.putThing(t, kept.result); continue } } catch { /* a damaged copy is built again */ }
      if (!jobs.list.some(j => j.extra.again === id && isOpen(j) && lookOf({...j, detail: j.order.detail}) === lookOf(t))) jobs.order({order: {cmd: ['cottage', 'tower'].includes(t.item) ? 'order.house' : 'order.furniture', item: t.item, detail: t.detail}, item: t.item, title: catalogItem(t.item).name, god: 'golem', site: {x: t.x, z: t.z}, seed: t.seed, extra: {again: id, item: t.item}}).told = true
    }
  }
  /** What stands in the way of this order. self: the job itself, when it is tried again. */
  function barred(o, wing, self) {
    const others = jobs.list.filter(j => j !== self && j.source === 'forge'), held = others.filter(j => isOpen(j) || j.state === 'failed')
    if (o.cmd === 'order.temple' && (room.lists.temples.some(t => t.god === o.god) || held.some(j => j.order.god === o.god))) throw Error(`The temple of ${nameOf(o.god)} stands or is being built`)
    if (wing !== undefined && (built().has(wing) || held.some(j => j.extra.wing === wing))) throw Error('This wing stands or is being built')
    if (!self?.extra.again && room.lists.things.length + others.filter(j => isOpen(j) && !j.extra.again).length >= 80) throw Error('No room for more than 80 things. Take something away first.')
  }
  function order(raw) {
    const o = checkOrder(raw), plan = planOf(o, taken())
    if (!plan) throw Error('The house has all three wings, or they are being built')
    barred(o, plan.wing)
    const spot = plan.site ?? spotAhead(catalogItem(plan.item).foot + 1.2)
    const j = jobs.order({order: o, item: plan.item, title: plan.title ? (o.god ? `Temple of ${nameOf(o.god)}` : plan.title) : catalogItem(plan.item).name, god: plan.god, site: {x: spot.x, z: spot.z}, extra: {item: plan.item, yaw: plan.site ? plan.yaw : player.yaw, wing: plan.wing, y: plan.site ? 4 : spot.y}})
    panels.say(`${j.title}: the work has started.`)
    return j
  }
  /** Where the crosshair rests, or a few steps ahead of him. */
  function spotAhead(least = 2) {
    const hit = shot && Math.hypot(shot.x + .5 - player.p.x, shot.z + .5 - player.p.z) > least * .7 ? shot.before : null
    const x = hit ? hit.x + .5 : player.p.x - Math.sin(player.yaw) * (least + 1), z = hit ? hit.z + .5 : player.p.z - Math.cos(player.yaw) * (least + 1), cx = Math.max(1, Math.min(63, x)), cz = Math.max(1, Math.min(63, z))
    return {x: +cx.toFixed(2), z: +cz.toFixed(2), y: room.top(cx, cz, player.p.y + 1)}
  }
  /** Beside the last one, never inside it. */
  function pinAt() {
    const at = spotAhead(2), rx = Math.cos(player.yaw), rz = -Math.sin(player.yaw)
    for (let i = 0; i < 9; i++) { const k = (i % 2 ? 1 : -1) * Math.ceil(i / 2) * 1.8, x = Math.max(1, Math.min(63, at.x + rx * k)), z = Math.max(1, Math.min(63, at.z + rz * k)); if (room.lists.pins.every(p => Math.hypot(p.x - x, p.z - z) > 1.4)) { at.x = +x.toFixed(2); at.z = +z.toFixed(2); at.y = room.top(x, z, player.p.y + 1); break } }
    return {...at, yaw: +Math.atan2(player.p.x - at.x, player.p.z - at.z).toFixed(3)}
  }

  // ---------------------------------------------------------------- what a hand can do
  let theme = readSavedTheme(globalThis.localStorage)
  if (document.body) document.body.dataset.theme = theme
  let tree = null, realm = null
  function setTheme(id) {
    theme = normalizeTheme(id)
    saveTheme(globalThis.localStorage, theme)
    if (document.body) document.body.dataset.theme = theme
    tree?.setTheme?.(theme)
    realm?.setTheme?.(theme)
    if (!stage.is2D) {
      if (tree?.place) stage.light(tree.place)
      if (realm?.place) stage.light(realm.place)
      if (tree && realm && base) syncPostAscii()
    }
    genie?.ring.fresh(); if (['menu', 'zones'].includes(panels?.open)) panels.paint()
    else panels?.fresh()
    genie?.react('theme')
    return theme
  }
  function focusZone(zoneId) {
    if (!ZONE_BY_ID[zoneId]) return null
    if (level !== 'tree') go('tree')
    const z = tree.focusZone(zoneId)
    if (z) {
      panels.show('zones', {zone: zoneId})
      panels.say(`${z.name}: ${z.subtitle}.`, 3000)
    }
    return z
  }
  const act = {
    run(raw) {
      if (raw?.cmd?.startsWith?.('order.')) return order(raw)
      if (raw?.cmd === 'view.theme') {
        if (!THEME_IDS.includes(raw.theme)) throw Error('view.theme: theme must be ' + THEME_IDS.join(' or '))
        return void setTheme(raw.theme)
      }
      if (raw?.cmd === 'view.look') {
        if (raw.look !== undefined && !LOOK_IDS.includes(raw.look)) throw Error('view.look: look must be one of ' + LOOK_IDS.join(', '))
        return void setLook(raw.look ?? lookId, {amt: raw.amt, size: raw.size, silent: false})
      }
      if (raw?.cmd === 'view.go') {
        if (!['tree', 'realm', 'base'].includes(raw.level) || raw.god !== undefined && !GODS.includes(raw.god)) throw Error('view.go: level is tree, realm or base, god is one of ' + GODS.join(', '))
        if (raw.zone !== undefined && !ZONE_BY_ID[raw.zone]) throw Error('view.go: unknown zone ' + raw.zone)
        go(raw.level, raw.god)
        if (raw.level === 'tree' && raw.zone) focusZone(raw.zone)
        return
      }
      if (['temple.open', 'trophy.add', 'trophy.remove'].includes(raw?.cmd)) throw Error('That one is earned by real work, not typed')
      const r = change(raw, 'player')
      if (raw.cmd === 'thing.put') mend()
      return r
    },
    theme: setTheme,
    focusZone,
    overview() { if (level !== 'tree') go('tree'); tree.whole() },
    zoneAction(zoneId, action) {
      if (tree.triggerZoneAction(zoneId, action)) {
        if (action === 'chime_sound') sound.play('gear')
        acoustics.playCue(zoneId)
        const z = ZONE_BY_ID[zoneId]
        panels.say(`${z?.name ?? zoneId}: ${z?.hook.label ?? 'triggered'} (visual preview).`, 2400)
      }
    },
    realmAction(kind = 'workstation') {
      if (kind === 'workstation') realmFocusT = 0
      else if (kind === 'entrance') realmFocusT = 2.0
      if (realm.triggerRoomAction?.(kind)) {
        const info = realm.getRoomInfo?.()
        if (info?.zoneId) acoustics.playCue(info.zoneId)
        const label = kind === 'entrance' ? (info?.entranceName ?? 'Entrance') : (info?.roomName ?? 'Workstation')
        panels.say(`${label}: triggered (visual preview).`, 2400)
      }
    },
    zoneScene(zoneId, delta) {
      const info = tree.getZoneState(zoneId)?.diorama
      if (!info) return
      const next = ((info.sceneIndex - 1 + delta) % info.total + info.total) % info.total + 1
      tree.setZoneScene(zoneId, next)
    },
    realmScene(delta) { realm.nextBackdropScene(delta) },
    undo() { const c = undo.pop(); if (!c) return panels.say('Nothing to undo.'); try { change(c); mend(); panels.say('Undone.', 1200) } catch (e) { panels.say(e.message) } },
    go, opened(on) {
      if (!on && watchedDeskId) act.watchDesk(watchedDeskId, false).catch(() => {})
      const by = on && panels.open !== 'genie' && level !== 'base' && innerWidth > 900 ? 215 : 0
      by ? camera.setViewOffset(innerWidth, innerHeight, by, 0, innerWidth, innerHeight) : camera.clearViewOffset()
      player.on = level === 'base' && !on
      $('aim').hidden = level !== 'base' || on
      if (!$('aim').hidden) crosshair?.wake?.()
    },
    pin(j, widget) {
      const again = j.order && ['order.furniture', 'order.house'].includes(j.order.cmd) ? j.order : j.source === 'hive' ? {hive: j.hiveId} : null
      if (widget === 'button' && !again) { panels.say(`${j.title} exists once, so there is nothing for a button to repeat.`); return false }
      try { change({cmd: 'pin.put', id: 'pin-' + Date.now().toString(36), widget, source: j.id, title: j.title.replace(/[\p{Cc}]/gu, ' ').slice(0, 60), body: widget === 'button' ? JSON.stringify(again).slice(0, 400) : (j.lines.at(-1) ?? '').replace(/[\p{Cc}]/gu, ' ').slice(0, 400), ...pinAt()}, 'player') } catch (e) { panels.say(e.message); return false }
      panels.say(level === 'base' ? 'Pinned in front of you. R takes it away.' : 'Pinned in your base.'); return true
    },
    meter(source) { change({cmd: 'pin.put', id: 'pin-' + Date.now().toString(36), widget: 'dial', source, title: METER[source][0], body: '', ...pinAt()}, 'player'); panels.say('Pinned in your base.') },
    download() { const a = el('a', {href: URL.createObjectURL(new Blob([JSON.stringify(file())], {type: 'application/json'})), download: 'boxworld_state.json'}); a.click(); setTimeout(() => URL.revokeObjectURL(a.href), 5000) },
    upload() { const i = el('input', {type: 'file', accept: '.json,application/json', onchange: async () => { try { const s = JSON.parse(await i.files[0].text()), test = createRoom(s); if (test.damaged || s?.version !== 1) throw 0; keeper.replace(s); panels.say('Your base is the one from the file.') } catch { panels.say('That file is not a base. Nothing was changed.') } }}); i.click() },
    async camera(on, fromSuite = false) {
      suiteCamera = on && fromSuite
      if (!on) { cam.stop(); clearCameraInput(); cameraNote = 'The camera is off.'; panels.paint(); return }
      if (cameraOn) clearCameraInput()
      faceless = 0
      try { if (await cam.start()) { cameraOn = true; cameraNote = cam.head ? 'On. Hold an open palm for 0.6 s to centre your head.' : 'On: fists, guard and palm. ' + NO_FACE } } catch (e) { cameraOn = false; cameraNote = e.name === 'NotAllowedError' ? 'The browser was not allowed to use the camera.' : e.name === 'NotFoundError' ? 'There is no camera on this PC.' : e.message }
      panels.paint()
    },
    sound(on) { sound.on = on; acoustics.on = on },
    // What only the old top bar and the row under it could do
    spot: teleportSpot,
    basement: () => enterBasement('menu'),
    biome: id => setBiome(id),
    time() { setTimeOfDay(base.isNight ? 'day' : 'night') },
    calm() { base.gtaMonsters.reset(); paintWorldBar(); panels.say('Wanted cleared: peaceful city restored.', 1800); genie.react('calm') },
    build() { if (level !== 'base') go('base'); setBuildMode(!buildMode) },
    mend() { base.resetArena(); paintWorldBar(); panels.say('City, Meadow, citizens & Wanted heat reset.', 1800) },
    viewMode() {
      if (!stage.is2D) return panels.say('CPU view modes apply when running in 2D / ?cpu=1 mode.', 2200)
      const next = stage.cycleViewMode()
      const label = next === 'fp2d' ? '2D Step-Grid FP' : next === 'topdown' ? 'Top-Down Map' : '2.5D First-Person'
      panels.say(`View: ${label}`, 1800)
      if (panels?.open === 'menu') panels.paint()
    },
    print: setPrint,
    look: id => setLook(id),
    lookStep: delta => cycleLook(delta),
    lookTune: opts => setLook(lookId, {...opts, silent: true}),
    lookReset() {
      if (lookId === 'ascii') { structuralMix = 0; fineSymbols = true; glyphWidth = null; saveSymbols() }
      setLook(lookId, {amt: 1, size: defaultLookSize(lookId), silent: true})
    },
    fineSymbols(value) {
      fineSymbols = value
      saveSymbols()
      syncPostAscii()
    },
    patternMix(value) {
      if (Number.isFinite(value)) structuralMix = Math.max(0,Math.min(value,1))
      saveSymbols()
      syncPostAscii()
    },
    boxLook(mode) { if(level==='base') suiteControls?.configure({mode}) },
    setDof(value) { if(level==='base' && Number.isFinite(value)) suiteControls?.configure({dofStrength: value}) },
    setPerspective(next) { return setCameraPerspective(next) },
    togglePerspective() { return setCameraPerspective(dynCam.perspective === CAMERA_PERSPECTIVE.THIRD ? CAMERA_PERSPECTIVE.FIRST : CAMERA_PERSPECTIVE.THIRD) },
    chat(v) { genie.setChat(v) },
    stopAll() { unifiedInput?.setStopped?.(true); jobs.stopAll(); jobs.stopHive().then(() => panels.say('Everything open was stopped.'), e => panels.say('This page’s jobs were stopped. HIVE did not answer: ' + e.message)) },
    async computeTier(next) {
      if (next === 'headless') {
        manualHeadless = true
        keeper.touched()
        const released = stage.yield()
        if (stage.is2D) {
          computeNote = '2D fallback view paused (no WebGL2 GPU context was active). Saved world unchanged.'
        } else if (released) {
          computeNote = 'GPU context released for workstation compute. Saved world unchanged. Measured VRAM delta: NOT_RUN (browser cannot read hardware VRAM directly).'
        } else if (stage.contextLost) {
          computeNote = 'GPU context was already released. Saved world unchanged.'
        } else {
          computeNote = '3D loop paused (browser did not release WebGL2 context). Saved world unchanged.'
        }
        tierSurface.render()
        panels.say(computeNote, 6000)
      } else if (next === 'still') {
        if (!stage.is2D && perfGovernor.getState().activeTier !== RenderTier.TIER_3D) {
          if (perfGovernor.canSelectTier(RenderTier.TIER_3D)) {
            manualHeadless = false
            perfGovernor.setUserPreference(RenderTier.TIER_3D)
          } else {
            computeNote = perfGovernor.getState().capReason || perfGovernor.getState().ceilingReason || '3D is capped by the performance governor.'
            panels.say(computeNote, 4500)
            if (panels?.open === 'menu') panels.paint()
            return
          }
        }
        if (!stage.is2D && gpuLeaseActive) {
          await syncLiveDesks()
          if (gpuLeaseActive) {
            computeNote = 'A local GPU job is currently using the graphics card. 3D will resume when it finishes.'
            panels.say(computeNote, 4500)
            if (panels?.open === 'menu') panels.paint()
            return
          }
        }
        manualHeadless = false
        const ok = await stage.setTier('still')
        const active = Boolean(ok && (stage.is2D || stage.running))
        tierSurface.render()
        computeNote = active ? 'Freeze 3D (Still): shadows paused; saved world unchanged. Note: shadow freeze alone does not free VRAM.' : 'Still waiting for graphics context restore.'
        panels.say(computeNote, 4500)
      } else {
        if (!stage.is2D && perfGovernor.getState().activeTier !== RenderTier.TIER_3D) {
          if (perfGovernor.canSelectTier(RenderTier.TIER_3D)) {
            manualHeadless = false
            perfGovernor.setUserPreference(RenderTier.TIER_3D)
          } else {
            computeNote = perfGovernor.getState().capReason || perfGovernor.getState().ceilingReason || '3D is capped by the performance governor.'
            panels.say(computeNote, 4500)
            if (panels?.open === 'menu') panels.paint()
            return
          }
        }
        if (!stage.is2D && gpuLeaseActive) {
          await syncLiveDesks()
          if (gpuLeaseActive) {
            computeNote = 'A local GPU job is currently using the graphics card. 3D will resume when it finishes.'
            panels.say(computeNote, 4500)
            if (panels?.open === 'menu') panels.paint()
            return
          }
        }
        manualHeadless = false
        const ok = await stage.setTier('full')
        const active = Boolean(ok && (stage.is2D || stage.running))
        tierSurface.render()
        computeNote = active ? 'Full 3D active. Saved world unchanged.' : 'Still waiting for graphics context restore.'
        panels.say(computeNote, 3200)
      }
      if (panels?.open === 'menu') panels.paint()
    },
    bringToLife() {
      const {manifest, anchors} = sectorLayout.bringToLife()
      propStage?.materialize?.({manifest, anchors})
      const next = perfGovernor.setUserPreference('AUTO')
      const msg = `${sectorLayout.getState().label} materialized with ${anchors.length} tool${anchors.length === 1 ? '' : 's'} at ${TIER_NAMES[next.activeTier]} tier.`
      panels?.say(msg, 4500)
      if (next.activeTier === RenderTier.TIER_3D && panels?.open === 'sandbox') panels.close(true)
      else tierSurface.render()
      return {manifest, anchors, tier: next}
    },
    exportLayout(manifest) {
      const blob = new Blob([JSON.stringify(manifest, null, 2)], {type: 'application/json'})
      const url = URL.createObjectURL(blob)
      const a = Object.assign(document.createElement('a'), {href: url, download: `${manifest.sector_id}_layout.json`})
      document.body.append(a); a.click(); a.remove()
      setTimeout(() => URL.revokeObjectURL(url), 1000)
      panels?.say(`Exported ${manifest.sector_id}_layout.json.`, 3200)
    },
    async askPlan(text, clarificationContext = null) {
      if (!hive.isLive()) throw Error('HIVE Coordinator is not connected. Open /world through http://127.0.0.1:8765/world.')
      genie?.react('quip', {line: {text: clarificationContext ? 'Checking your clarification...' : 'Planning locally...', mood: 'grin'}})
      return hive.planIntent(text, 'P0', null, clarificationContext)
    },
    async askConfirm(proposalId, planSha256, modality = 'pointer') {
      if (!hive.isLive()) throw Error('HIVE Coordinator is not connected.')
      const res = await hive.confirmIntent(proposalId, modality, planSha256)
      jobRev++
      syncLiveDesks()
      if (res?.start_confirmation) panels?.say(res.start_confirmation, 5200)
      return res
    },
    async watchDesk(archetypeId, watching) {
      if (!archetypeId) return null
      if (watching && watchedDeskId && watchedDeskId !== archetypeId && hive.isLive()) {
        const prev = watchedDeskId
        watchedDeskId = null
        hive.watchDesk(prev, false).catch(() => {})
      }
      watchedDeskId = watching ? archetypeId : (watchedDeskId === archetypeId ? null : watchedDeskId)
      if (!hive.isLive()) return null
      const res = await hive.watchDesk(archetypeId, watching)
      if (res?.desk) {
        liveDesks ??= {ok: true, watching_desks: [], any_watch_slowdown: false, active_job: null, recent_jobs: [], desks: {}}
        liveDesks.desks[archetypeId] = res.desk
        liveDesks.any_watch_slowdown = Object.values(liveDesks.desks).some(d => d?.watch_slowdown_active)
        if (res.desk.watch_slowdown_active && res.desk.watch_slowdown_note) {
          panels?.say(res.desk.watch_slowdown_note, 5200)
        }
      }
      if (panels?.open === 'deskView') panels.paint()
      return res?.desk ?? null
    },
    openDeskView(archetypeId, deskLabel = null) {
      const id = resolveArchetypeId(archetypeId || 'bookshelf_nook')
      panels?.show('deskView', {deskId: id, deskLabel: deskLabel || ARCHETYPE_MAP[id]?.label || id})
      syncLiveDesks()
      act.watchDesk(id, true).catch(() => {})
    },
    refreshLiveDesks: syncLiveDesks,
  }
  const menus = createBlobMenuRegistry({act, open: name => panels.show(name), get: () => ({
    level, theme, themes: THEME_IDS.map(id => ({id, label: THEMES[id].label})), realmName: nameOf(realm?.god ?? panels.state.god), biomes: BIOME_ORDER.map(id => ({id, name: getBiomeSpec(id).name})), biome: base.biomeId, night: base.isNight,
    stars: base.gtaMonsters.stars, mobs: base.gtaMonsters.count, wanted: formatWantedStars(base.gtaMonsters.stars), building: buildMode, ascii: lookId === 'ascii' && (level === 'realm' ? realm.getAsciiSettings().asciiEnabled : worldAsciiOn), lookId, lookName: activeLookName(), lookAmt, lookSize, boxLooks:level==='base' && suite ? boxLooks : null, structuralMix, looks: GAME_LOOKS, lookGroups: LOOK_GROUPS, chat: genie.chat, is2D: Boolean(stage.is2D), viewMode: stage.viewMode ?? 'fp25d'})})
  // A saved preset may arrive before the tree, realm and panels exist.
  let pantheonWorld = null, crosshair = null
  function activeReticleStyle() {
    const cur = genie?.currentStyle
    if (cur && (cur.morphEntity !== 'default' || cur.presetId !== 'default' || cur.trackA !== 'default' || cur.trackB !== 'default')) return cur
    if (pantheonWorld?.id) return pantheonWorld.id
    if (level === 'base' && boxMode && boxMode !== 'standard') return boxMode
    return lookId ?? 'ascii'
  }
  function syncVisualReticles() {
    const s = activeReticleStyle()
    genie?.setCursorStyle?.(s)
    crosshair?.setStyle?.(s)
  }
  function onWorldStyle(style) {
    pantheonWorld = style
    if (genie) setLook(style?.lookId ?? 'ascii', {amt: 1, size: defaultLookSize(style?.lookId), silent: true, pantheon: true})
    syncVisualReticles()
  }
  genie = createGenie({place: 'tree', onWorldStyle, onStyleChange: () => syncVisualReticles(), menu: {title: 'World Tree', own: () => menus.page('genie').groups[0].items, stop: act.stopAll, live: !!readCoordinatorMeta()}, live: $('say'), lean, about: () => meter, spot: stage.is2D ? {side: 'right', get k() { return level === 'base' ? .4 : .88 }} : null,
    onPoke(page) { sound.wake(); genie.react('poke'); panels.toggle(page ?? 'genie') }, onRing: on => panels.ring(on), rect: () => $('side').getBoundingClientRect(),
    busy: () => level === 'base' && (gate.mode === 'COMBAT' || base.gtaMonsters.count > 0),
    /** Small talk about what is so right now, and only that. */
    facts() {
      const h = new Date().getHours(), open = jobs.list.filter(isOpen).length, out = []
      if (h < 5) out.push('It is the middle of the night. You, me and the crickets. I play all the crickets.')
      else if (h < 10) out.push('Good morning! I have been up since the page loaded.')
      else if (h > 21) out.push('Late shift, huh? I will keep the lights on. I am the light.')
      if (open) out.push(`${open} job${open > 1 ? 's' : ''} in the workshop. I am supervising. Loudly.`)
      if (T?.gpu.vram_total_gb) out.push(`Your graphics card holds ${T.gpu.vram_used_gb.toFixed(1)} GB of dreams right now. A few of them are me.`)
      if (room.lists.things.length) out.push(`You own ${room.lists.things.length} thing${room.lists.things.length > 1 ? 's' : ''} at home. I counted. I sat on all of them.`)
      if (level === 'base') out.push(`${getBiomeSpec(base.biomeId).name}, ${base.isNight ? 'by moonlight' : 'in the sun'}. You pick nice places.`)
      if (level === 'tree') out.push('24 gods on one tree and nobody has asked who waters it.')
      return out
    }})
  // Where Troll OS improves itself: asked now and then, and empty again as soon as there is no answer.
  let stages = []
  const hive = createCoordinatorClient(), askStages = async () => {
    const was = JSON.stringify(stages)
    stages = await hive.showStages().then(r => r.stages, () => [])
    if (JSON.stringify(stages) !== was && panels.open === 'zones') panels.paint()
  }
  const perfGovernor = createPerformanceGovernor({
    bootCapabilities: {
      webgl2: !stage.is2D,
      lean: Boolean(stage.lean),
      deviceMemoryGb: Number.isFinite(globalThis.navigator?.deviceMemory) ? globalThis.navigator.deviceMemory : null,
    },
    storage: globalThis.localStorage,
    onChange: syncVisualTier,
  })
  stage.setCanStart?.(() => stage.is2D || (!gpuLeaseActive && !manualHeadless && perfGovernor.getState().activeTier === RenderTier.TIER_3D))
  const sectorLayout = createSectorLayoutStore({
    storage: globalThis.localStorage,
    onChange: () => {
      syncPropStage()
      tierSurface?.render()
      if (panels?.open === 'sandbox') panels.paint()
    },
  })
  const focusEngine = createFocusRefocusManager({
    layoutStore: sectorLayout,
    storage: globalThis.localStorage,
    onChange: () => {
      tierSurface?.render()
      if (panels?.open === 'sandbox') panels.paint()
    },
  })
  const diegeticChar = createDiegeticCharacter({homePos: {x: 32, y: 4, z: 32}})
  let propStage = null, diegeticMesh = null
  const propRay = new THREE.Raycaster()
  let tierSurface = null
  function syncPropStage() {
    if (!propStage) return
    const st = sectorLayout.getState()
    const anchorMap = new Map(st.anchors.map(a => [a.slot_index, a]))
    const anchors = st.slots.map(slot => ({
      ...slot,
      ...(anchorMap.get(slot.slot_index) ?? {x: 0, y: 0, z: 0, yaw: 0}),
      verb: ARCHETYPE_MAP[resolveArchetypeId(slot.archetype_id)].verb,
    }))
    propStage.materialize({anchors})
    const cs = diegeticChar.getState()
    if (cs.activeToolId) {
      const matched = st.slots.find(s => s.tool_id === cs.activeToolId)
      const nextAnchor = matched ? propStage.getAnchorWorldPos(matched.slot_index) : null
      if (!matched || !nextAnchor) {
        diegeticChar.bindJob({status: CharacterState.IDLE})
      } else {
        const moved = (
          matched.slot_index !== cs.activeSlotIndex ||
          !cs.lookAnchor ||
          Math.hypot(nextAnchor.x - cs.lookAnchor.x, nextAnchor.z - cs.lookAnchor.z) > 0.01 ||
          Math.abs((nextAnchor.yaw ?? 0) - (cs.lookAnchor.yaw ?? 0)) > 0.01
        )
        if (moved) {
          const nextVerb = ARCHETYPE_MAP[resolveArchetypeId(matched.archetype_id)].verb
          diegeticChar.bindJob({
            toolId: matched.tool_id,
            slotIndex: matched.slot_index,
            anchor: nextAnchor,
            verb: nextVerb,
            status: cs.state,
          })
        }
      }
    }
  }
  function openSandboxTool(slot) {
    const aid = resolveArchetypeId(slot.archetype_id)
    act.openDeskView(aid, slot.custom_label)
    panels?.say(`${slot.custom_label}: desk view open. Step status updates live and previews appear as steps complete.`, 4200)
  }
  function syncVisualTier(st) {
    tierSurface?.render()
    if (!stage.is2D) {
      if (st.activeTier === RenderTier.TIER_3D) {
        if (!manualHeadless && !gpuLeaseActive) {
          if (stage.contextLost || stage.yielded) {
            perfGovernor.resetSamples()
            govWarmupUntil = Math.max(govWarmupUntil, performance.now() + 2500)
            stage.resume()
          } else if (!stage.running) {
            perfGovernor.resetSamples()
            govWarmupUntil = Math.max(govWarmupUntil, performance.now() + 2500)
            stage.start()
          }
        }
      } else if (st.activeTier === RenderTier.TIER_2D && mode === 'CRITICAL') {
        // Release WebGL2 VRAM during critical graphics memory pressure instead of pinning textures.
        if (!stage.yielded && !stage.contextLost) stage.yield()
      } else if (stage.running) {
        stage.pause()
      }
    }
    if (st.isManualCapped && st.capReason && st.capReason !== lastCapWarned) {
      lastCapWarned = st.capReason
      panels?.say(st.capReason, 5000)
    } else if (!st.isManualCapped) {
      lastCapWarned = null
    }
    if (panels?.open === 'sandbox' || panels?.open === 'menu') panels.paint()
  }
  tierSurface = createTierSurface({
    root: $('sandbox-surface'),
    governor: perfGovernor,
    layoutStore: sectorLayout,
    autoCover: !stage.is2D,
    isHeadless: () => !stage.is2D && (manualHeadless || gpuLeaseActive),
    onBringToLife: () => act.bringToLife(),
    onEnterBasement: () => enterBasement('sandbox-card'),
    onOpenTool: openSandboxTool,
    onCustomize: () => panels?.show('sandbox'),
    onSay: (m, ms) => panels?.say(m, ms),
  })
  panels = createPanels({act, jobs, genie, menus, get: () => ({stages, meter, theme, lookId, lookName: activeLookName(), lookAmt, lookSize, boxLooks:level==='base' && suite ? boxLooks : null, dofStrength: suite?.state?.dofStrength ?? 0, cameraPerspective: level==='base' ? dynCam?.perspective : null, structuralMix, fineSymbols, is2D: Boolean(stage.is2D), computeTier: stage.tier ?? 'full', computeNote, perfGovernor, layoutStore: sectorLayout, focusEngine, liveDesks: () => liveDesks, watchedDeskId: () => watchedDeskId, openCardDeck: stage.is2D ? () => { tierSurface.setOverlayOpen(true); panels.close(true) } : null, zoneState: id => tree?.getZoneState(id), realmBackdrop: () => realm?.getBackdropInfo(), realmRoom: () => realm?.getRoomInfo?.(), last, diffs, commands, saved: keeper.note, camera: cameraOn, cameraNote, sound: sound.on, built: taken(), wing: planOf({cmd: 'order.room'}, taken())?.title, meters: METERS.map(m => [m, METER[m][0]]), closed: GODS.filter(g => !room.lists.temples.some(t => t.god === g) && !jobs.list.some(j => j.order?.god === g && (isOpen(j) || j.state === 'failed')))})})

  // ---------------------------------------------------------------- places
  const savedLook = readSavedLook(globalThis.localStorage)
  let lookId = savedLook.id, lookAmt = savedLook.amt, lookSize = savedLook.size, lastFilterLook = isNativeAsciiLook(lookId) ? 'anime_cel' : lookId
  let worldAsciiOn = lookId !== 'engraved', spellMode = false, buildMode = false, selectedSpell = 0
  // Pre-grid builds saved 100% projection even when only type size changed.
  const symbolKey = 'hexgenie-worldtree-symbols-v2'
  let structuralMix = 0, fineSymbols = true, glyphWidth = null
  try {
    const prefs = JSON.parse(localStorage.getItem(symbolKey))
    if (typeof prefs?.fineSymbols === 'boolean') fineSymbols = prefs.fineSymbols
    if (Number.isFinite(prefs?.structuralMix)) structuralMix = Math.min(1,Math.max(0,prefs.structuralMix))
    if (Number.isInteger(prefs?.glyphWidth)) glyphWidth = Math.min(9,Math.max(5,prefs.glyphWidth))
  } catch { /* Offline file storage can be unavailable. */ }
  function saveSymbols() {
    try { localStorage.setItem(symbolKey, JSON.stringify({structuralMix,glyphWidth,fineSymbols})) } catch { /* session only */ }
  }
  function asciiTuning() {
    return glyphWidth ? {fineSymbols,structuralMix,cellWidth:glyphWidth,cellHeight:Math.round(glyphWidth*1.5)} : {fineSymbols,structuralMix}
  }
  const boxLooks = [['standard','Standard'],['realistic','AAA Realistic'],['ascii','ASCII Multi-Scale'],['paper','Ripped Paper'],['pixel','3D Pixel Art'],['hybrid','Hybrid Mask']]
  const effectsKey='troll-os-box-effects-v1'
  const tuningKeys=['pixelHeight','supersample','featureStrength','texels','celBands','pixelPalette','dither','orthoSnap','cloudShadowStrength','aaaShadows','aaaReflections','aaaAtmosphere','motionBlur','dofStrength','dofFocus','dofRange','dofAutoFocus']
  let boxMode=null
  function activeLookName() {
    return (level==='base' && boxMode && boxLooks.find(([id])=>id===boxMode)?.[1]) || (pantheonWorld?.uniforms.filter ? pantheonWorld.name : getLook(lookId).name)
  }
  function storeEffects() {
    if(!suite) return
    const st=suite.state
    const tuning=Object.fromEntries(tuningKeys.map(k=>[k,st[k]]))
    try {
      localStorage.setItem(effectsKey,JSON.stringify({...tuning,mode:boxMode,
        perspective:dynCam?.perspective ?? CAMERA_PERSPECTIVE.FIRST,
        pullback:dynCam?.pullback ?? 1.15,
        dynamicFraming:dynCam?.dynamicFraming ?? true,
        glyphOverrides:st.glyphOverrides,hybridLayers:st.hybridLayers}))
    } catch { /* Session-only if storage is blocked. */ }
  }
  function restoreEffects() {
    let st
    try { st=JSON.parse(localStorage.getItem(effectsKey)) } catch { return }
    if(!st || typeof st!=='object') return
    // Only visual settings persist. A reload cannot grant camera access or
    // trigger a spell, an impact, or an action from the saved world.
    suite.configure(Object.fromEntries(tuningKeys.filter(k=>Object.hasOwn(st,k)).map(k=>[k,st[k]])))
    if(st.perspective==='first' || st.perspective==='third') dynCam?.setPerspective(st.perspective)
    if(Number.isFinite(st.pullback) && dynCam) dynCam.pullback=st.pullback
    if(typeof st.dynamicFraming==='boolean' && dynCam) dynCam.dynamicFraming=st.dynamicFraming
    for(const [row,edit] of Object.entries(st.glyphOverrides ?? {}).slice(0,300))
      suite.configure({glyphOverride:{row:Number(row),scale:edit?.scale,density:edit?.density}})
    for(const [row,layer] of Object.entries(st.hybridLayers ?? {}).slice(0,300))
      suite.configure({hybridLayer:{row:Number(row),layer}})
    if(['standard','realistic','paper','pixel','ascii','hybrid'].includes(st.mode) && lookId===hostLook(st.mode)) {
      boxMode=st.mode
      suite.configure({mode:boxMode})
    }
  }
  function hostLook(mode) { return mode==='ascii' || mode==='hybrid' ? 'ascii' : 'original' }
  function leaveBoxMode() {
    if(!suite || !boxMode) return
    boxMode=null
    base?.setAaaLighting?.(false)
    suite.configure({mode:'standard'})
    storeEffects()
  }
  function syncPostAscii() {
    genie?.setWorldSymbols(!!pantheonWorld || lookId==='ascii' || lookId==='engraved')
    syncVisualReticles()
    stage.post?.setLook?.({id: pantheonWorld?.id ?? lookId, amt: lookAmt, size: lookSize, calm: stage.tier === 'still'})
    if (!stage.post?.setRealmAscii) return
    const asciiActive = lookId === 'ascii' && worldAsciiOn
    if (level === 'realm') {
      const s = realm.getAsciiSettings()
      stage.post.setRealmAscii({...s, ...asciiTuning(), enabled: s.enabled && asciiActive})
    } else if (level === 'tree') {
      const s = tree.setAsciiMode(asciiActive)
      stage.post.setRealmAscii({...s, ...asciiTuning()})
    } else {
      const s = base.getAsciiSettings()
      stage.post.setRealmAscii({...s, ...asciiTuning(), enabled: asciiActive})
    }
    if (suite && level === 'base') {
      const nextMode = boxMode ?? (asciiActive?'ascii':'standard')
      suite.configure({mode:nextMode,structuralMix,fineSymbols,
        cell:stage.post.getRealmAscii().cellWidth})
      base?.setAaaLighting?.(nextMode === 'realistic')
      suiteControls?.sync()
    }
  }
  function leavePantheonWorld() {
    if (!pantheonWorld) return
    pantheonWorld = null
    genie.styles.releaseWorld()
  }
  function setLook(id, {amt, size, silent = false, fromEffects = false, pantheon = false} = {}) {
    if (!pantheon && (id !== lookId || !silent || fromEffects)) leavePantheonWorld()
    if(!fromEffects && (id!==lookId || !silent)) leaveBoxMode()
    const prevId = lookId
    // The three extra display passes take Clean 3D as their source.
    lookId = pantheonWorld?.uniforms.filter ? 'original' : normalizeLookId(id)
    if (amt !== undefined) lookAmt = clampLookAmt(amt)
    if (size !== undefined) lookSize = clampLookSize(size)
    else if (lookId !== prevId) lookSize = defaultLookSize(lookId)
    if (!isNativeAsciiLook(lookId)) lastFilterLook = lookId
    if (lookId === 'ascii') worldAsciiOn = true
    else if (lookId === 'engraved') worldAsciiOn = false
    if (!pantheonWorld) saveLook(globalThis.localStorage, {id: lookId, amt: lookAmt, size: lookSize})
    if (level === 'realm' && isNativeAsciiLook(lookId)) realm.setAsciiMode(lookId === 'ascii')
    syncPostAscii()
    if (!silent) {
      const info = getLook(lookId), idx = LOOK_IDS.indexOf(lookId) + 1
      panels.say(`Look: ${info.name} (${idx}/${LOOK_IDS.length}): ${info.hint}.`, 2400)
    }
    genie.ring.fresh(); if (panels.open === 'looks') panels.paint()
    return {id: lookId, amt: lookAmt, size: lookSize}
  }
  function cycleLook(delta = 1) {
    return setLook(nextLookId(lookId, delta))
  }
  /** Symbols, or the engraved press. A realm keeps its own choice. */
  function setPrint(on) {
    leavePantheonWorld()
    leaveBoxMode()
    lookId = on ? 'ascii' : 'engraved'
    saveLook(globalThis.localStorage, {id: lookId, amt: lookAmt, size: lookSize})
    if (level === 'realm') {
      const s = realm.setAsciiMode(on)
      worldAsciiOn = true
      syncPostAscii()
      panels.say(s.diving ? (s.asciiEnabled ? 'Realm ASCII preference on (active after leaving slab view).' : 'Engraved press preference on (active after leaving slab view).') : (s.enabled ? 'Symbols enabled.' : 'Engraved press mode enabled.'), 2000)
    } else {
      worldAsciiOn = on
      syncPostAscii()
      panels.say(on ? 'Symbols enabled.' : 'Engraved press mode enabled.', 2000)
    }
    genie.ring.fresh()
  }
  function destroyVoxelsInBlast(at, radius) {
    if (!Number.isFinite(radius) || radius <= 0.2) return 0
    const r = Math.min(7, radius)
    const x0 = Math.max(0, Math.floor(at.x - r)), x1 = Math.min(63, Math.ceil(at.x + r))
    const y0 = Math.max(1, Math.floor(at.y - r)), y1 = Math.min(19, Math.ceil(at.y + r))
    const z0 = Math.max(0, Math.floor(at.z - r)), z1 = Math.min(63, Math.ceil(at.z + r))
    if (x0 > x1 || y0 > y1 || z0 > z1) return 0
    const cells = []
    for (let y = y0; y <= y1; y++) for (let z = z0; z <= z1; z++) for (let x = x0; x <= x1; x++) {
      const id = room.blocks[(y * 64 + z) * 64 + x]
      if (!id) continue
      const dx = x + 0.5 - at.x, dy = y + 0.5 - at.y, dz = z + 0.5 - at.z
      if (dx * dx + dy * dy + dz * dz <= r * r) cells.push([x, y, z, 0])
    }
    if (!cells.length) return 0
    change({cmd: 'blocks.lay', cells}, 'player')
    base.burst(new THREE.Vector3(at.x, Math.max(4.5, at.y), at.z), '#ff9a55', Math.min(60, 12 + cells.length), 4.5)
    return cells.length
  }
  tree = createTree({lean, initialTheme: theme, onLoaded() { stage.settle(); perfGovernor.resetSamples(); govWarmupUntil = performance.now() + 4000 }})
  realm = createRealm({lean, initialTheme: theme, onAsciiChange(opts) { if (level === 'realm') stage.post?.setRealmAscii?.({...opts, ...asciiTuning(), enabled: opts.enabled && lookId === 'ascii' && worldAsciiOn}) }})
  base = createBase({
    lean, room, onState: step, stage,
    onSpellHit(h) {
      if (level === 'base') {
        suite?.impact(h.at, 'spell')
        dynCam.noteAction(h.at, {intensity: Math.min(1.4, 0.75 + (h.force || 8) * 0.04), duration: 2.6})
        // Combat populations already report their individual blast hits.
        gore?.strike(h.at,true)
        crosshair?.hit({heavy: (h.force || 0) > 14})
      }
      destroyVoxelsInBlast(h.at, Math.min(5.5, (h.r || 4) * 0.6))
      if (h.force > 0) sound.play(h.force > 14 ? 'slam' : 'hit')
    },
    onShake(k) { quake = Math.max(quake, Math.min(1, k || 0.4)) },
    onSay(t) { panels.say(t, 2400) },
    onWantedChange({stars, prev, tier}) {
      paintWorldBar()
      if (stars > prev) {
        sound.play(stars >= 4 ? 'rise' : 'slam')
        panels.say(`Wanted ${formatWantedStars(stars)}: ${tier.label}! Monsters are entering the city!`, 3400)
        genie.react('wanted')
      } else if (stars === 0 && prev > 0) {
        panels.say('Wanted cleared: the city calms down.', 2200)
        genie.react('calm')
      }
    },
    onPlayerHit: blow => blowTaken(blow),
    onMonsterDefeated(m) {
      lastBlow(m)
      crosshair?.hit({heavy: true, kill: true})
      sound.play('win')
      paintWorldBar()
      if (sky.on) hearts = Math.min(STARS, hearts + 1)                       // a win in the air gives him a heart back
      panels.say(`${m.arch.name} shattered!`, 1800)
      genie.react('kill')
    },
  })
  // ---------------------------------------------------------------- what a blow does to the picture, and the dynamic 1P/3P + cast camera
  const film = createCastCamera({clear: (a, b) => base.sightClear(a, b), pullbackScale: 1.55})
  const dynCam = createDynamicCamera({clear: (a, b) => base.sightClear(a, b), initialPerspective: CAMERA_PERSPECTIVE.FIRST, pullback: 1.15, dynamicFraming: true})
  const kick = {roll: 0, pitch: 0, fov: 0}, still3 = () => matchMedia('(prefers-reduced-motion: reduce)').matches, eyeQ = new THREE.Quaternion(), filmM = new THREE.Matrix4(), filmV = new THREE.Vector3(), filmT = new THREE.Vector3(), dynV = new THREE.Vector3(), dynT = new THREE.Vector3(), dynQ = new THREE.Quaternion()
  crosshair = createMorphCrosshairOverlay({host: $('aim'), win: globalThis, doc: document, style: activeReticleStyle(), calm: still3})
  let bite = 0, own3 = 72, slowed = 1
  function setCameraPerspective(next, {silent = false} = {}) {
    const mode = dynCam.setPerspective(next)
    storeEffects()
    suiteControls?.sync()
    paintWorldBar()
    if (!silent) panels.say(mode === CAMERA_PERSPECTIVE.THIRD ? 'Camera: Third Person (dynamic action pullback, floating hands).' : 'Camera: First Person (floating motion-ready hands).', 2000)
    return mode
  }
  /** The fist is there: everything stands still for three frames, the head goes along with it. side: -1 left hand. */
  function impact(side, power = 1) {
    if (power > 1) suite?.impact(null, 'heavy')
    bite = Math.max(bite, HITSTOP * power); base.viewmodel.hold(HITSTOP * power)
    dynCam.noteAction(player.eye.clone().addScaledVector(player.forward, 2.5), {intensity: Math.min(1.25, 0.55 * power), duration: 1.9})
    if (!still3()) { kick.roll = -side * .024 * power; kick.pitch = .014 * power; kick.fov = 3 * power }
  }
  /** It fell. The last one standing, or a giant, falls in slow motion, and flies further. */
  function lastBlow(m) {
    const mid = {get x() { return m.x }, get y() { return m.y + m.arch.height * .4 }, get z() { return m.z }}, dx = m.x - player.p.x, dz = m.z - player.p.z, d = Math.hypot(dx, dz) || 1
    dynCam.noteAction(mid, {intensity: 1.35, duration: 3.0})
    const last = m.arch.kind === 'kaiju' || !foes.list().length && !base.gtaMonsters.active.some(o => o !== m && !o.dying)
    const shown = level === 'base' && player.on && !still3() && base.himself.loaded && film.kill(mid, m.arch.height, last), push = shown ? 17 : 9
    m.fling = {x: dx / d * push, y: shown ? 12 : 3, z: dz / d * push}
    if (!shown) return
    base.himself.act(sky.on ? 'cross' : 'thrust'); warp = Math.max(warp, .3)
    base.skyFx('boom', mid, {dir: {x: dx / d, y: .2, z: dz / d}, power: 5, foe: m}); base.skyFx('through', mid)
  }
  /** Moves the camera smoothly between First Person, Dynamic Action Third Person, and cinematic cast shots. */
  function filming(dt) {
    own3 = camera.fov
    for (const k of ['roll', 'pitch', 'fov']) kick[k] *= Math.exp(-dt * 13)
    camera.rotateZ(kick.roll); camera.rotateX(kick.pitch)
    const liveEnemies = level === 'base' ? [...base.gtaMonsters.active, ...foes.list()] : []
    const castingNow = base.viewmodel.getSequence('left').length + base.viewmodel.getSequence('right').length > 0
    const punchingNow = (performance.now() - punchAt) < 480
    const dyn = level === 'base'
      ? dynCam.step(dt, {
          eye: player.eye,
          forward: player.forward,
          target: player.target || sky.lock || null,
          enemies: liveEnemies,
          flying: sky.on,
          inCombat: gate.mode === 'COMBAT' || base.gtaMonsters.stars > 0 || liveEnemies.length > 0,
          casting: castingNow,
          punching: punchingNow,
          walkSpeed: player.pace?.walk ?? 0,
          baseFov: own3,
          calm: still3(),
        })
      : (dynCam.reset(), null)
    const s = level === 'base' ? film.step(dt, player.eye, player.forward) : (film.stop(), null)
    slowed = s?.time ?? 1; sound.deep = slowed
    eyeQ.copy(camera.quaternion)
    if (dyn && dyn.active) {
      dynV.set(dyn.pos.x, dyn.pos.y, dyn.pos.z)
      dynT.set(dyn.to.x, dyn.to.y, dyn.to.z)
      dynQ.setFromRotationMatrix(filmM.lookAt(dynV, dynT, camera.up))
      camera.position.copy(dynV)
      camera.quaternion.slerpQuaternions(eyeQ, dynQ, dyn.thirdBlend)
    } else if (dyn && dynCam.dynamicFraming && dyn.actionHeat > 0.15) {
      dynV.set(dyn.pos.x, dyn.pos.y, dyn.pos.z)
      dynT.set(dyn.to.x, dyn.to.y, dyn.to.z)
      dynQ.setFromRotationMatrix(filmM.lookAt(dynV, dynT, camera.up))
      camera.quaternion.slerpQuaternions(eyeQ, dynQ, Math.min(0.22, dyn.actionHeat * 0.14))
    }
    if (s) {
      const basePos = camera.position.clone()
      const baseQ = camera.quaternion.clone()
      filmV.set(s.pos.x, s.pos.y, s.pos.z); filmT.set(s.to.x, s.to.y, s.to.z)
      camera.quaternion.setFromRotationMatrix(filmM.lookAt(filmV, filmT, camera.up))
      camera.quaternion.slerpQuaternions(baseQ, camera.quaternion.clone(), s.k)
      camera.position.lerpVectors(basePos, filmV, s.k)
    }
    const showBody = Boolean(s?.body || dyn?.showBody)
    // Hands are ALWAYS floating: FP overlay floating hands in 1P, world-space floating hands in 3P!
    base.viewmodel.hands = !showBody
    base.himself.show(showBody, player.p, player.yaw, dt * slowed, {
      walkSpeed: player.pace?.walk ?? 0,
      pitch: player.pitch,
      flying: sky.on,
      handState: base.viewmodel.getFloatingState(),
    })
    const dynFov = dyn ? dyn.fov : own3
    camera.fov = dynFov + kick.fov + (s ? (s.fov - dynFov) * s.k : 0)
    camera.updateProjectionMatrix()
    suite?.setFrameHints?.({
      focusDistance: s ? Math.hypot(s.to.x - camera.position.x, s.to.y - camera.position.y, s.to.z - camera.position.z) : (dyn?.focusDistance ?? 10),
      isNight: base.isNight,
      reduced: still3(),
    })
  }
  function blowTaken({kind, name, damage}) {
      if (film.tier >= 2) return                                             // nobody hits him while he is not in his own eyes
      if (performance.now() < hurtAt) return
      hurtAt = performance.now() + 550
      player.shake()
      quake = Math.max(quake, kind === 'monster' ? 0.75 : 0.35)
      sound.play(kind === 'monster' ? 'slam' : 'hit')
      hearts -= damage
      genie.react(hearts > 0 ? 'hurt' : 'down')
      if (hearts > 0) {
        panels.say(sky.on ? `${name} got you! Dash to catch yourself.` : `${name} hit you! Guard with F, punch back, or blast with spells.`, 1800)
        return
      }
      hearts = STARS
      setFlight(false)
      base.gtaMonsters.reset()
      paintWorldBar()
      player.put(BASE_WORLD_SPOTS.city)
      panels.say('Knocked out! Wanted stars cleared: back in Troll City.', 3000)
  }
  const player = createPlayer({camera, canvas, room, blocked: () => performance.now() < hurtAt, worldGround: base.worldGround, worldBounds: base.worldBounds})
  const titans = createTitans({GLTFLoader, bytesOf, post: stage.post, sunDirection: SUN, shared: stage.shared}), head = createHeadLean(THREE), gate = createStanceGate(), clock = createClock(), palm = createHold(PALM_S), fists = createWrists(), nod = createSpeed(), show = createTags($('tags')), govern = createGovernor()
  const hold = createHoldables({THREE, scene: base.scene, room, ground: base.worldGround, lean, camera, viewmodel: base.viewmodel, clear: base.sightClear, calm: still3, onSound: n => sound.play(n)})
  stage.titans = titans
  stage.viewmodel = base.viewmodel
  base.viewmodel.visible = false
  let handChainSide = 'right'
  const handSigns = createHandSignTracker({
    onSignConfirmed(evt) {
      base.viewmodel.addRingFactor(evt.side, evt.signId)
      if (evt.spellId === SKY_SPELL.id) setFlight(true)
      else if (evt.spellId) {
        const idx = BASE_SPELL_LOADOUT.findIndex(s => s.id === evt.spellId)
        if (idx >= 0) selectedSpell = idx
      }
      sound.play('tick')
      paintWorldBar()
    },
  })
  const foes = createFoes({scene: base.scene, titans, lean, burst: base.burst, onSay: t => panels.say(t, 2200),
    onHurt() { hearts--; genie.react(hearts > 0 ? 'hurt' : 'down'); player.shake(); sound.play('slam'); quake = 1; if (hearts > 0) return; hearts = STARS; hurtAt = performance.now() + 600; player.put({x: 32, y: 4, z: 45, yaw: 0}); panels.say('You are thrown back to the door. Nothing you own was touched.') },
    onBeaten(what, bot) {
      crosshair?.hit({heavy: true, kill: true})
      sound.play('win'); genie.react('kill')
      if (what === 'boss') { change({cmd: 'trophy.add', id: 'kraken-' + Date.now().toString(36), name: 'Socket Kraken', when: Date.now()}); panels.say('The Kraken falls. The memory is still full: close a program to free it.', 7000) }
      else if (bot.job?.source === 'forge') { const j = bot.job; jobs.retry(j).then(() => panels.say(`The glitch breaks. ${j.title} is tried again.`), e => panels.say(`The glitch breaks. ${e.message}.`)) } else if (bot.job) { panels.say('The glitch breaks. HIVE’s job waits for your word.'); player.on = false; panels.wire(bot.job) }
    }})
  for (const p of [tree.place, realm.place, base.place]) stage.light(p)

  // ---------------------------------------------------------------- Sky Fist: lifts off with the spell, ends with the landing sign
  const SKY_SOUND = {takeoff: 'launch', hit: 'hit', boom: 'slam', vanish: 'tick', dash: 'cast', shot: 'cast', beam: 'slam', foebeam: 'slam', block: 'gear', crater: 'slam', full: 'gear', lock: 'tick', sense: 'prime', pop: 'hit'}
  const landing = createHold(.4)
  let heavy = false, thumb = {}
  const waiting = []
  const sky = createSkyFight({
    p: player.p, ground: base.worldGround, smash: base.smash,
    enemies: () => [...base.gtaMonsters.active.filter(m => !m.dying), ...foes.list()],
    // A foe with a cause of its own (glitch, Kraken) keeps its own rules; a monster takes the blow and is thrown by the fight.
    hurt: (f, damage, d) => { if (f.arch) return base.gtaMonsters.strike(f, damage); foes.strike(player.eye, d); return !foes.list().includes(f) },
    fits: (x, y, z) => x > base.worldBounds.minX + 1 && x < base.worldBounds.maxX - 1 && z > base.worldBounds.minZ + 1 && z < base.worldBounds.maxZ - 1 && [0, 1, 1.7].every(h => !room.solid(Math.floor(x), Math.floor(y + h), Math.floor(z))),
    onHit(f, damage) { if (f.arch) blowTaken({kind: 'monster', name: f.arch.name, damage}) },
    say: t => panels.say(t, 1400),
    fx: skyShow,
  })
  function skyShow(name, at, o) {
      if (name === 'hands') {
        if (o.ready) return
        crosshair?.shoot(o.heavy ? 1.25 : 0.85)
        const land = waiting.splice(0), power = o.heavy ? 1.5 : 1
        base.viewmodel.triggerPunch(o.n, o.heavy ? 1.3 : 1, () => { for (const f of land) f(); if (land.length) impact(o.n === 2 ? -1 : 1, power) })
        return
      }
      // A hit is seen and heard when the fist is there, not when the key goes down.
      if (['hit', 'boom', 'block'].includes(name) && !o?.shown) { waiting.push(() => skyShow(name, at, {...o, shown: true})); return }
      if (name === 'shot' || name === 'beam') crosshair?.shoot(name === 'beam' ? 1.4 : 0.95)
      if (name === 'hit' || name === 'boom' || name === 'pop') crosshair?.hit({heavy: name === 'boom'})
      if (name === 'block') suite?.impact(at, 'parry')
      if (name === 'boom') suite?.impact(at, 'heavy')
      if (name === 'vanish' && o?.departed) suite?.afterStep(o.departed, player.p)
      base.skyFx(name, at, o)
      if (SKY_SOUND[name]) sound.play(SKY_SOUND[name])
      if (['boom', 'crater', 'knock', 'beam'].includes(name)) quake = Math.max(quake, .55)
      if (name === 'hit') genie.react('punch')
  }
  function setFlight(up) {
    if (up === sky.on) return false
    if (up) {
      if (level !== 'base' || !player.on) return false
      hold.dropAll()
      if (stage.is2D || !base.spellFX) { panels.say('Flying needs the 3D picture. This page runs without it.'); return false }
      setSpellMode(false); if (buildMode) setBuildMode(false)
      sky.takeOff()
      player.fly = (dt, hand) => sky.step(dt, {...hand, dash: hand.dash || !!thumb.use, rise: hand.rise || (thumb.jump ? 1 : 0), heavy: heavy || !!thumb.place, guard: handsUp(), lean: Math.abs(head.now.roll) > 9 ? -Math.sign(head.now.roll) : 0})
      base.viewmodel.addRingFactor('right', 'cast_sky_t1'); base.viewmodel.triggerCastRelease('both')
      base.gtaMonsters.addHeat(heatForSpell(SKY_SPELL.id), 'spell:' + SKY_SPELL.id, player.eye)
      panels.say(touch ? 'Sky Fist! Dash, Smash, Punch. Land when you are done.' : 'Sky Fist! Punch, right button smashes, Shift dashes. 0 lands.', 3600); genie.react('fly')
    } else {
      sky.land(); film.stop(); player.fly = null; player.target = null; player.pitch *= .15; heavy = false; thumb = {}
      camera.fov = own3 = level === 'base' ? 72 : 50; camera.updateProjectionMatrix()
      for (const s of ['left', 'right']) { handSigns.lockSign(s, 'idle_open', {emitEvent: false}); base.viewmodel.setHandSign(s, 'land_palms') }
      setTimeout(() => { if (!sky.on) for (const s of ['left', 'right']) base.viewmodel.setHandSign(s, 'idle_open', {confirmPop: false}) }, 900)
      panels.say('Back to the ground. Nothing is locked on.', 1800); genie.react('land')
    }
    const names = up ? {use: 'Dash', place: 'Smash', hit: 'Punch', guard: 'Guard', jump: 'Rise'} : {use: 'Use', place: 'Place', hit: 'Break', guard: 'Guard', jump: 'Jump'}
    for (const b of $('thumbs').children) b.textContent = names[b.dataset.do]
    paintWorldBar()
    return true
  }
  /** A blow of his in the air. Nobody to fight: whoever is in front of him, as on the ground. */
  function skyAttack() { if (film.cancel()) return null; const what = sky.attack(); if (what === 'air') punchAction(); return what }

  function step(bot) {
    const j = bot.job
    if (bot.state === 'REPORT') { j.told = true; panels.receipt(j) }
    if (bot.state === 'BLOCKED') sound.play('hit')
  }
  function clearCameraInput() {
    cameraOn = false
    gore?.release()
    suite?.landmarks(null, performance.now())
    base.viewmodel.clearMotion()
    head.lost()
    nod(null, 0); fists(null, true, 0)
    landing(false, 0); palm(false, 0)
    for (const side of ['left', 'right']) {
      if (body?.handLandmarks?.[side] || handSigns.hands[side].candidateSign) {
        handSigns.lockSign(side, 'idle_open', {emitEvent: false})
      }
    }
    body = null; bodyAt = 0; faceless = 0
  }
  const cam = createCombatCamera({offlineFiles: embeddedVisionFiles(['module','loader','wasm','hand','pose','face']), onHand: (points,ms) => {
    if (level === 'base' && !sky.on && !hold.holds('right')) suite?.landmarks(points,ms)
  }, onEnd: e => { suiteCamera = false; clearCameraInput(); cameraNote = e?.message ?? 'The camera stopped.'; panels.say(cameraNote); if (panels.open === 'menu') panels.paint() }, onBody: seeBody})
  // Keep the normal world, save format, 2D engine and combat controls intact
  // until the player switches on a specific module in Box World.
  if (!stage.is2D) {
    gore = createGoreFunction({THREE,scene:base.scene,camera,renderer:stage.renderer,lean,base,foes,
      prepareScene:stage.post.prepareScene,
      transport:link.gore,
      ground(x,z) {
        if(x<0 || x>=64 || z<0 || z>=64)return base.worldGround(x,z)
        const cx=Math.floor(x),cz=Math.floor(z)
        for(let y=Math.min(19,Math.floor(player.p.y+.35));y>=0;y--)if(room.solid(cx,y,cz))return y+1
        return player.p.y
      },
      changed:()=>suiteControls?.syncGore(),
      onStop(){if(suiteCamera && !suite?.enabled.build && !suite?.enabled.spells)act.camera(false)}
    })
    suite = createSuite({THREE, scene:base.scene, camera, renderer:stage.renderer, lean, depthRange:48, glyphs:stage.post.glyphs,
      reduced:still3(), onChange:msg=>suiteControls?.say(msg),
      onStrike:point=>gore.strike(point),
      move(to) {
        if (sky.on || level !== 'base') return false
        player.put({...to, yaw:player.yaw, pitch:player.pitch})
        camera.position.copy(player.p)
        camera.position.y += 1.6
        return true
      }})
    restoreEffects()
    suiteControls = installSuiteControls({suite, canvas, gore, hostSymbols:true, cameraStatus:()=>cameraOn,
      cameraRig: dynCam,
      onCameraChange(changes) {
        if ('perspective' in changes) {
          paintWorldBar()
          panels.say(dynCam.perspective === CAMERA_PERSPECTIVE.THIRD ? 'Camera: Third Person (dynamic action pullback, floating hands).' : 'Camera: First Person (floating motion-ready hands).', 2000)
        }
        storeEffects()
      },
      onToggle(flags,changes) {
        if (suiteCamera && !flags.build && !flags.spells && !gore.active) act.camera(false)
        if(changes.mode) {
          boxMode=changes.mode
          base?.setAaaLighting?.(boxMode === 'realistic')
          setLook(hostLook(boxMode),{silent:true,fromEffects:true})
          storeEffects()
          return
        }
        if(changes.glyphOverride || changes.hybridLayer || changes.resetGlyph!==undefined ||
          tuningKeys.some(k=>k in changes)) storeEffects()
        if ('fineSymbols' in changes) fineSymbols = suite.state.fineSymbols
        if ('cell' in changes) glyphWidth = suite.state.cell
        if ('structuralMix' in changes) structuralMix = suite.state.structuralMix
        if ('ascii' in changes || 'fineSymbols' in changes || 'structuralMix' in changes || 'cell' in changes) {
          saveSymbols()
          if (flags.ascii && lookId !== 'ascii') return setLook('ascii')
          syncPostAscii()
        }
      },
      async cameraToggle() {
        const start = !cameraOn
        await act.camera(start, true)
        if (!cameraOn) suiteCamera = false
        suiteControls.say(cameraOn ? 'Hand tracking on' : start ? cameraNote : 'Camera off')
      },
      step() {
        if (sky.on || level !== 'base') return false
        const next = new THREE.Vector3(), b = base.worldBounds
        for (let distance=5;distance>=1;distance-=.5) {
          next.copy(player.p).addScaledVector(player.forward,distance)
          if (next.x<=b.minX+1 || next.x>=b.maxX-1 || next.z<=b.minZ+1 || next.z>=b.maxZ-1) continue
          const x = Math.floor(next.x), z = Math.floor(next.z)
          if (x>=0 && x<64 && z>=0 && z<64) {
            let floor = Math.min(19,Math.floor(player.p.y+1))
            while (floor>=0 && !room.solid(x,floor,z)) floor--
            if (floor<0 || room.solid(x,floor+1,z) || room.solid(x,floor+2,z)) continue
            next.y = floor+1
          } else next.y = base.worldGround(next.x,next.z)
          return suite.flashStep(next,player.p)
        }
        return false
      }})
    suiteControls.visible = false
  }
  /** Everything the page does with one look of the camera. */
  function seeBody(b, t, fresh) {
      const dt = Math.min(.2, t - bodyAt); bodyAt = t; body = b; b.speeds = [...fists(b.wrists, fresh, t), 0]
      if (gore?.active) gore.hands(level==='base' && !sky.on ? b : null)
      if (b.matrix) { faceless = 0; head.see(b.matrix); b.speeds[2] = nod({x: b.matrix[12] / 100, y: b.matrix[13] / 100, z: b.matrix[14] / 100}, t) }
      // Out of the picture: a quarter of a second of patience, then the head is back in the middle and nothing goes on turning.
      else { nod(null, t); if (cam.head && (faceless += dt) > .25) head.lost() }
      if (fresh && (sky.on || gate.mode === 'COMBAT') && Math.max(...['left', 'right'].map((s, i) => hold.busy(s) ? 0 : b.speeds[i])) > 2.2) sky.on ? skyAttack() : strike()
      if (landing(sky.on && isLandingSign(b.handLandmarks), dt)) setFlight(false)
      if (palm(b.palm && !hold.busy('left') && !hold.busy('right'), dt)) panels.say(head.recalibrate() ? 'Centred. Your head rests here.' : 'Palm seen, but no head yet.', 1800)
    }

  // ---------------------------------------------------------------- Horror Haunt Basement (non-AR solo roguelite)
  let basementDirector = null, basementScene = null, basementHud = null, trolleyCinematic = null
  let basementReturnSpot = null, basementInCinematic = false, basementKeys = new Set(), basementRefreshT = 0
  function ensureBasement() {
    if (!basementDirector) {
      basementDirector = createRogueliteDirector({
        imports: HAUNT_IMPORTS,
        storage: globalThis.localStorage,
        onChange: st => {
          basementScene?.syncState(st)
          trolleyCinematic?.setPaused?.(Boolean(st.allStopped))
          basementHud?.refresh()
        },
      })
    }
    if (!basementScene) {
      basementScene = createBasementScene({renderer: stage.is2D ? null : stage.renderer, imports: HAUNT_IMPORTS, lean})
    }
    if (!globalThis.hauntDebug) {
      globalThis.hauntDebug = {
        advanceRound: () => {
          const st = basementScene?.advanceRound?.()
          basementHud?.toggleMinimap?.(true)
          basementHud?.refresh?.()
          const mem = stage?.renderer?.info?.memory
          return {
            roundIndex: st?.roundIndex,
            hubState: st?.hubState,
            activeDoors: st?.activeDoors,
            outerCellCount: st?.outerCellCount,
            mutations: st?.mutations?.summary,
            memory: mem ? {geometries: mem.geometries, textures: mem.textures} : null,
          }
        },
        startNextRound: () => {
          const st = basementScene?.startMazeRound?.()
          basementHud?.refresh?.()
          basementHud?.drawMinimap?.()
          return st
        },
        triggerExtraction: () => {
          const st = basementScene?.triggerMazeExtraction?.()
          basementHud?.refresh?.()
          basementHud?.drawMinimap?.()
          return st
        },
        runRebuildCycle: () => {
          const st = basementScene?.runMazeRebuildCycle?.()
          basementHud?.refresh?.()
          basementHud?.drawMinimap?.()
          return st
        },
        toggleMinimap: on => basementHud?.toggleMinimap?.(on),
        getMazeState: () => basementScene?.getMazeState?.() || null,
      }
    }
    if (!basementHud) {
      basementHud = createBasementHud({
        host: document.body,
        imports: HAUNT_IMPORTS,
        director: basementDirector,
        basement: basementScene,
        is2D: Boolean(stage.is2D),
        onOverlayToggle: open => {
          if (open && document.pointerLockElement === canvas) document.exitPointerLock?.()
        },
        onReplayIntro: () => {
          basementHud.hide()
          basementHud.showFloatingStop(true)
          basementInCinematic = true
          document.exitPointerLock?.()
          trolleyCinematic.replay()
        },
        onExit: () => exitBasement(),
        onToast: msg => panels?.say(msg, 3000),
      })
    }
    if (!trolleyCinematic) {
      trolleyCinematic = createTrolleyCinematic({
        host: document.body,
        genie,
        imports: HAUNT_IMPORTS,
        director: basementDirector,
        storage: globalThis.localStorage,
        onBeginRun: () => {
          basementInCinematic = false
          const st = basementDirector.getState()
          if (st.phase === 'IDLE') basementDirector.startRun({hauntType: 'auto'})
          basementScene.syncState(basementDirector.getState())
          basementHud.show()
          canvas.focus()
        },
        onExit: () => exitBasement(),
        onCardChange: () => basementHud?.refresh(),
      })
    }
  }
  function enterBasement(source = 'starter-home') {
    if (level === 'basement') return
    basementReturnSpot = {x: player.p.x, y: player.p.y, z: player.p.z, yaw: player.yaw, pitch: player.pitch, source}
    setFlight(false)
    hold.dropAll()
    panels?.close(true)
    film.stop()
    if (cameraOn || suiteCamera) act.camera(false)
    if (document.pointerLockElement === canvas) document.exitPointerLock?.()
    if (genie?.ring?.open) { while (genie.ring.open) genie.ring.back?.() }
    document.querySelectorAll('.genie-says.on').forEach(el => el.classList.remove('on'))
    ensureBasement()
    basementKeys.clear()
    player.move.x = player.move.z = 0
    level = 'basement'
    basementInCinematic = true
    if (suiteControls) {
      suiteControls.visible = false
      stage.spellcraft = null
      stage.gore = null
      gore?.stop()
      suite?.landmarks?.(null, performance.now())
    }
    base.viewmodel.visible = false
    foes.show(false)
    show([], camera)
    if (!stage.is2D) {
      stage.customDraw = (r, s, c) => basementScene.render(r, c)
    }
    stage.show(basementScene.scene)
    basementScene.resetPlayerPose()
    $('bar').hidden = true
    $('world-bar').hidden = true
    $('aim').hidden = true
    $('receipts').hidden = true
    $('stick').hidden = !touch
    $('thumbs').hidden = true
    $('hint').textContent = ''
    player.on = false
    basementHud.showFloatingStop(true)
    basementHud.refresh()
    trolleyCinematic.setPaused(Boolean(basementDirector?.getState()?.allStopped))
    trolleyCinematic.show({replay: false})
    if (stage.is2D) {
      stage.set2dSnapshot?.({level: 'basement'})
      basementHud.update2dMap()
    }
  }
  function exitBasement() {
    if (level !== 'basement') return
    trolleyCinematic?.close()
    basementHud?.hide()
    basementHud?.showFloatingStop(false)
    basementInCinematic = false
    basementKeys.clear()
    player.move.x = player.move.z = 0
    if (document.pointerLockElement === canvas) document.exitPointerLock?.()
    if (!stage.is2D) stage.customDraw = null
    camera.near = 0.08
    camera.far = 700
    camera.rotation.order = 'YXZ'
    $('receipts').hidden = false
    go('base')
    if (basementReturnSpot) {
      player.put(basementReturnSpot)
    }
    panels?.say('Returned from the Horror Haunt Basement.', 2200)
  }

  function go(to, god) {
    if (level === 'basement' && to !== 'basement') {
      trolleyCinematic?.close()
      basementHud?.hide()
      basementHud?.showFloatingStop(false)
      basementInCinematic = false
      basementKeys.clear()
      player.move.x = player.move.z = 0
      if (!stage.is2D) stage.customDraw = null
      camera.near = 0.08
      camera.far = 700
      $('receipts').hidden = false
    }
    const was = level
    if (to !== 'base') { setFlight(false); hold.dropAll() }
    if (to === 'realm') { realmFocusT = 2.4; realm.enter(god ?? realm.god ?? panels.state.god); panels.state.god = realm.god; realm.list(jobs.of(realm.god)) }
    else realmFocusT = 0
    if (to === 'tree' && god) tree.look(god); else if (to === 'tree') tree.whole()
    if (to !== 'tree') { tree.clearHover?.(); canvas.style.cursor = '' }
    level = to; if (was !== to) { warp = 1; if (!stage.is2D && stage.settled && stage.running) { perfGovernor.resetSamples(); govWarmupUntil = Math.max(govWarmupUntil, performance.now() + 2500) } }
    if (suiteControls) {
      suiteControls.visible = to === 'base'
      stage.spellcraft = to === 'base' ? suite : null
      stage.gore = to === 'base' ? gore : null
      if (to !== 'base') {
        gore.stop()
        suite.landmarks(null,performance.now())
        if (suiteCamera) act.camera(false)
      }
    }
    stage.show({tree: tree.scene, realm: realm.scene, base: base.scene}[to]); foes.show(to === 'base')
    base.viewmodel.visible = to === 'base'
    syncPostAscii()
    film.stop(); dynCam.reset(); slowed = 1; sound.deep = 1; base.viewmodel.hands = !dynCam.isThirdPerson; base.himself.show(false); camera.fov = own3 = to === 'base' ? 72 : 50; camera.up.set(0, 1, 0); camera.updateProjectionMatrix()
    $('bar').hidden = to !== 'base' || !buildMode
    $('world-bar').hidden = to !== 'base'
    $('stick').hidden = $('thumbs').hidden = !touch || to !== 'base'; $('hint').textContent = ''
    if (panels.open === 'realm') { if (to === 'realm') panels.paint(); else panels.close() }
    act.opened(!!panels.open)
    if (to === 'base') { player.moved = true; if (mode === 'CRITICAL') arise() }
    panels.say({tree: 'The World Tree. Click somebody to enter their realm.', realm: `${nameOf(realm.god ?? 'golem')}’s realm. Click a slab to look inside, or ${touch ? 'poke me' : 'press M'} for the desk.`, base: touch ? 'Your world.' : 'Unified World: Build voxels or press Tab / Q to cast spells in Base, City & Meadow.'}[to], 3400)
    if (handle) genie.react('travel', {topic: to, form: to === 'realm' ? 'genie-as-' + realm.god : undefined})
  }

  // ---------------------------------------------------------------- the card's memory
  const pct = () => T?.gpu.vram_used_gb / T?.gpu.vram_total_gb
  function tide() {
    const now = govern(T?.gpu.vram_governor_mode ?? null), g = T?.gpu
    meter = g?.vram_total_gb ? `GPU ${g.vram_used_gb.toFixed(1)} / ${g.vram_total_gb.toFixed(1)} GB${g.temp_c === null ? '' : ` · ${g.temp_c} °C`}${now && now !== 'NORMAL' ? ' · ' + now : ''}` : link.possible ? 'No reading from this PC' : 'Opened as a file: no readings'
    base?.crates(T ? T.storage.vault_crates_filled : null)
    const was = mode; mode = now
    perfGovernor.updateTelemetry({vramGovernorMode: now, vramPct: Number.isFinite(pct()) ? pct() : null})
    if (now === was) return
    stage.freeze(now === 'CRITICAL')
    if (now === 'PRESSURE') panels?.say('Graphics memory is above 75 %. Distant workers stand still to go easy on it; their work goes on.')
    if (now === 'CRITICAL') arise()
    else { bossArmed = true; foes.dismiss(); if (was === 'CRITICAL') panels?.say('Graphics memory is out of danger. The Kraken sinks away.') }
  }
  function arise() {
    if (!bossArmed || !base) return
    if (level !== 'base') return panels.say('Graphics memory is above 85 %. Something rises at your base.', 6000)
    bossArmed = false; sound.play('rise'); quake = 1; genie.react('hurt')
    foes.summon(player.p).catch(e => panels.say(e.message)); panels.say('Graphics memory is above 85 %: the Socket Kraken. Guard with F, strike with a click.', 7000)
  }
  const METER = {
    vram: ['Memory', () => [pct(), T && `${Math.round(pct() * 100)} %`]], heat: ['Arcane heat', () => [T?.gpu.arcane_heat, T && `${T.gpu.temp_c} °C`]], load: ['GPU load', () => T?.gpu.load_pct == null ? [null] : [T.gpu.load_pct / 100, `${T.gpu.load_pct} %`]],
    bots: ['Workers', () => [base.crew.busy() / Math.max(1, slots()), `${base.crew.busy()} of ${slots()}`]], vault: ['Vault', () => [T?.storage.vault_crates_filled / 20, T && `${T.storage.vault_crates_filled} of 20`]], queue: ['Queue', () => { const n = jobs.list.filter(isOpen).length; return [Math.min(1, n / 10), `${n} open`] }],
  }
  function reading(p) {
    if (METERS.includes(p.source)) { const [v, text] = METER[p.source][1](); return {value: Number.isFinite(v) ? v : null, text: Number.isFinite(v) ? text : '?'} }
    const j = jobs.get(p.source)
    if (!j) return {value: null, text: 'past', lines: ['no longer in the queue', ...cut(p.body)]}
    return {value: j.state === 'done' ? 1 : j.progress, text: j.state === 'running' ? Math.round(j.progress * 100) + ' %' : j.state, lines: [j.state, ...j.lines.slice(-3).flatMap(l => cut(l.slice(14)).slice(0, 1))]}
  }
  const cut = s => s ? s.match(/.{1,30}/g) : []
  const slots = () => Math.min(base.crew.bots.length, T?.ram.max_bot_slots ?? 3)

  // ---------------------------------------------------------------- hands
  const aimed = () => {
    const hit = base.look(camera, 5)
    const boxes = propStage?.getHitboxes?.()
    if (!boxes?.length) return hit
    propRay.setFromCamera({x: 0, y: 0}, camera)
    propRay.far = 5
    const found = propRay.intersectObjects(boxes, false)[0]
    if (found?.object?.userData?.sandboxProp && (!hit || found.distance < hit.t)) {
      return {sandboxProp: found.object.userData.sandboxProp, t: found.distance}
    }
    return hit
  }
  function practiceTarget(limit=3.5) {
    if(!gore?.practicing || level!=='base' || sky.on)return null
    const voxel=aimBlock(limit)
    return gore.aim(Math.min(limit,voxel?.t ?? limit))
  }
  function sliceTarget(o,near) {
    if(o?.bot || sky.on)return null
    const actor=gore?.actorTarget()
    return actor && actor.d<(o?.t ?? Infinity) && actor.d<(near?.t ?? Infinity)?actor:null
  }
  let punchAt = 0
  function punchAction() {
    const now = performance.now()
    if (now - punchAt < 240 || level !== 'base' || hold.holds('left') && hold.holds('right')) return {hit: false}
    punchAt = now
    pulse = 0.25
    if (film.cancel()) return {hit: false}
    if (stage.is2D) stage.triggerAction('punch')
    crosshair?.shoot(0.85)
    const combo = base.swing(() => landed(combo))
    return {hit: !!practiceTarget() || base.hasPunchTarget(player.eye, player.forward) || !!gore?.actorTarget(), combo}
  }
  /** His fist is out: a glitch or the Kraken first, then whoever stands before him. */
  function landed(combo) {
    if (level !== 'base') return
    const side = combo === 2 ? -1 : 1, t = player.target, f = t ? new THREE.Vector3(t.x - player.eye.x, t.y - player.eye.y, t.z - player.eye.z).normalize() : player.forward
    if(practiceTarget()) {
      gore.action(combo>=3?'gib':'splatter')
      crosshair?.hit({heavy: combo >= 3, kill: combo >= 3})
      impact(side,combo>=3?1.6:1)
      sound.play(combo>=3?'slam':'hit')
      return
    }
    if (foes.strike(player.eye, f)) { crosshair?.hit({heavy: combo >= 3}); impact(side); sound.play('hit'); genie.react('punch'); return }
    const res = base.punch(player.eye, player.forward)
    if (res.hit) {
      crosshair?.hit({heavy: res.ko || res.killed || combo >= 3, kill: Boolean(res.killed || res.ko)})
      impact(side, res.ko || res.killed || combo >= 3 ? 1.6 : 1)
      sound.play(res.ko || res.killed || res.combo >= 3 ? 'slam' : 'hit')
      paintWorldBar()
      genie.react(res.killed ? 'kill' : res.ko ? 'ko' : 'punch')
      if (res.target === 'citizen') {
        panels.say(res.ko ? `KO! ${res.name} sent flying!` : `Punch ${res.combo}x → ${res.name}`, 1200)
      } else if (res.target === 'monster') {
        panels.say(res.killed ? `${res.name} shattered!` : `Punch ${res.combo}x → ${res.name} (${res.hp} HP)`, 1200)
      }
    } else {
      const actor=gore?.actorTarget()
      if(actor) {
        gore.action(combo>=3?'gib':'splatter',actor)
        crosshair?.hit({heavy: combo >= 3, kill: combo >= 3})
        impact(side)
        sound.play('hit')
        return
      }
      sound.play('cast'); genie.react('miss')
    }
  }
  function strike() {
    const now = performance.now(); if (now - strikeAt < 320 || level !== 'base') return
    strikeAt = now; pulse = .25
    punchAction()
  }
  function castCurrentSpell(spellId = BASE_SPELL_LOADOUT[selectedSpell].id, power = 1) {
    if (level !== 'base' || hold.holds('left') && hold.holds('right')) return false
    film.cancel()
    const signs = base.viewmodel.getSequence('right').length + base.viewmodel.getSequence('left').filter(s => SIGN_CATALOG[s.signId]?.hand_requirement !== 'two_handed').length
    const from = player.eye.clone().addScaledVector(player.forward, 0.9)
    from.y -= 0.25
    const hitVoxel = aimBlock(36)
    let at=practiceTarget(36) ?? gore?.actorTarget(36)?.point
    if (sky.on && sky.lock) at = new THREE.Vector3(sky.lock.x, sky.lock.y + (sky.lock.arch?.height ?? 0) * .5, sky.lock.z)
    else if (!at && hitVoxel) {
      at = new THREE.Vector3(hitVoxel.x + 0.5, hitVoxel.y + 0.5, hitVoxel.z + 0.5)
    } else if (!at) {
      const dist = 22
      at = player.eye.clone().addScaledVector(player.forward, dist)
      const gy = base.worldGround(at.x, at.z)
      if (at.y < gy + 0.5) at.y = gy + 0.5
    }
    const ok = base.castSpell(spellId, {from, at, power})
    if (stage.is2D) stage.triggerAction('cast', {duration: 0.55})
    if (ok) {
      crosshair?.shoot(1.15)
      dynCam.noteAction(at, {intensity: Math.min(1.4, 0.72 + signs * 0.14), duration: 2.6})
      // In Third Person, keep the wide dynamic action pullback unless casting a grand 5+ sign sky spell!
      const allowCastShot = !dynCam.isThirdPerson || signs >= 5
      const tier = allowCastShot && player.on && !still3() && base.himself.loaded ? film.cast(signs, {at}) : 0
      if (tier) base.himself.act(tier > 1 ? 'raise' : 'thrust')
      else if (dynCam.isThirdPerson) base.himself.act('thrust')
      sound.play('cast'); genie.react('cast')
      paintWorldBar()
      const entry = BASE_SPELL_LOADOUT.find(s => s.id === spellId)
      const stars = base.gtaMonsters.stars
      panels.say(`Cast ${entry?.name ?? spellId}${stars > 0 ? ` · Wanted ${formatWantedStars(stars)}` : ''}`, 1600)
    }
    return ok
  }
  function teleportSpot(spotKey) {
    const s = BASE_WORLD_SPOTS[spotKey]
    if (!s) return
    if (level !== 'base') go('base')
    setFlight(false)
    const departed = player.p.clone()
    player.put(s)
    suite?.afterStep(departed,player.p)
    panels.say(`${s.name}: walk freely between Homestead, Troll City & Townie Meadow.`, 2400)
    genie.react('travel', {topic: spotKey})
  }
  function weaveSpellSign(spellIndex, {castImmediately = false} = {}) {
    if (spellIndex < 0 || spellIndex >= BASE_SPELL_LOADOUT.length) return
    selectedSpell = spellIndex
    const entry = BASE_SPELL_LOADOUT[spellIndex]
    const signId = SPELL_TO_SIGN[entry.id] ?? 'elem_fire_t1'
    const spec = SIGN_CATALOG[signId], full = s => hold.holds(s)
    if (full('left') && full('right') || spec?.hand_requirement === 'two_handed' && (full('left') || full('right'))) return
    if (spec?.hand_requirement === 'two_handed') {
      handSigns.lockSign('left', signId, {stanceMode: 'COMBAT', emitEvent: false})
      handSigns.lockSign('right', signId, {stanceMode: 'COMBAT', emitEvent: false})
      base.viewmodel.addRingFactor('left', signId)
      base.viewmodel.addRingFactor('right', signId)
    } else {
      const side = full(handChainSide) ? handChainSide === 'right' ? 'left' : 'right' : handChainSide
      handChainSide = handChainSide === 'right' ? 'left' : 'right'
      handSigns.lockSign(side, signId, {stanceMode: 'COMBAT', emitEvent: false})
      base.viewmodel.addRingFactor(side, signId)
    }
    sound.play('tick')
    paintWorldBar()
    if (castImmediately) castCurrentSpell(entry.id)
  }
  function setSpellMode(next) {
    spellMode = Boolean(next)
    if (spellMode) buildMode = false
    if (level === 'base') $('bar').hidden = !buildMode
    paintWorldBar()
    panels.say(spellMode ? 'Spell Mode: 1–8 weaves Time-Stone rings, LMB or Q unleashes spell!' : 'First-Person GTA Mode: LMB punches, 1–8 weaves Time-Stone rings, Q casts!', 2200)
  }
  function setBuildMode(next) {
    buildMode = Boolean(next)
    if (buildMode) spellMode = false
    if (level === 'base') $('bar').hidden = !buildMode
    paintWorldBar()
    panels.say(buildMode ? 'Build Mode: 1–0 picks voxels, LMB breaks / RMB places.' : 'First-Person Mode: clear hands view (LMB punches, 1–8 weaves rings, Q casts).', 2000)
  }
  function setBiome(biomeId) {
    const res = base.setBiome(biomeId)
    if (!stage.is2D) stage.light(base.place)
    syncPostAscii()
    paintWorldBar()
    panels.say(`Biome: ${res.spec.name}${res.toppers ? ` (${res.toppers} topped skyscrapers, ${res.props} Space Troll flora)` : ' (classic cityscape & meadow)'}`, 2600)
    genie.react('biome', {topic: ['classic', 'ember_forge', 'red_desert'].includes(biomeId) ? biomeId : 'biome'})
    return res
  }
  function setTimeOfDay(mode) {
    const res = base.setTimeOfDay(mode)
    if (!stage.is2D) stage.light(base.place)
    paintWorldBar()
    panels.say(res.isNight ? 'Time: Neon Night (Moon out)' : 'Time: Neon Day (Sun out)', 1800)
    genie.react(res.isNight ? 'night' : 'day')
    return res
  }
  function cycleBiome() {
    const idx = BIOME_ORDER.indexOf(base.biomeId)
    return setBiome(BIOME_ORDER[(idx + 1) % BIOME_ORDER.length])
  }
  const SPELL_SIGIL_GLYPHS = ['✕', '◌', '◎', '✡', '⚡', '△', '▽', '◇']
  function paintWorldBar() {
    genie.ring.fresh()
    const wb = $('world-bar')
    if (!wb) return
    const snap = handSigns.snapshot()
    const seqL = base.viewmodel.getSequence('left')
    const seqR = base.viewmodel.getSequence('right')
    const lColor = SIGN_CATALOG[snap.left.sign]?.color ?? '#68ff9e'
    const rColor = SIGN_CATALOG[snap.right.sign]?.color ?? '#68ff9e'
    wb.replaceChildren(
      el('button', {
        type: 'button',
        className: 'hand-pill' + (seqL.length ? ' locked' : ''),
        '--c': lColor,
        title: 'Left Hand Time-Stone Ring (click to clear)',
        onclick: () => { base.viewmodel.clearRings('left'); handSigns.lockSign('left', 'idle_open', {emitEvent: false}); base.viewmodel.setHandSign('left', 'idle_open', {confirmPop: false}); paintWorldBar() },
      }, `L·${snap.left.label}${seqL.length ? ` ×${seqL.length}` : ''}`),
      el('button', {type: 'button', ariaPressed: String(spellMode), onclick: () => setSpellMode(!spellMode), title: 'Switch Punch vs Spell Cast LMB (Tab)'}, spellMode ? 'Spells' : 'Punch'),
      ...BASE_SPELL_LOADOUT.map((s, i) => el('button', {
        type: 'button',
        ariaPressed: String(i === selectedSpell),
        '--c': s.colour,
        title: `Key ${s.key}: Add ${s.name} (${SPELL_SIGIL_GLYPHS[i]}) to Time-Stone hand rings`,
        onclick: () => weaveSpellSign(i, {castImmediately: false}),
      }, `${s.key}${SPELL_SIGIL_GLYPHS[i]}`)),
      el('button', {type: 'button', ariaPressed: String(sky.on), '--c': SKY_SPELL.colour, onclick: () => setFlight(!sky.on), title: sky.on ? 'Land (0, or both open hands pressed down)' : 'Sky Fist: fly and fight (9, or thumb and little finger out)'}, sky.on ? '0▽ Land' : '9✦ Fly'),
      el('button', {type: 'button', ariaPressed: String(dynCam.isThirdPerson), '--c': '#70f5ff', onclick: () => setCameraPerspective(dynCam.isThirdPerson ? CAMERA_PERSPECTIVE.FIRST : CAMERA_PERSPECTIVE.THIRD), title: 'Switch First Person / Third Person camera (F5)'}, dynCam.isThirdPerson ? '3rd Person' : '1st Person'),
      el('button', {type: 'button', '--c': '#68ff9e', onclick: () => castCurrentSpell(), title: 'Release chained Time-Stone spell (Q)'}, 'Cast Q'),
      el('button', {
        type: 'button',
        className: 'hand-pill' + (seqR.length ? ' locked' : ''),
        '--c': rColor,
        title: 'Right Hand Time-Stone Ring (click to clear)',
        onclick: () => { base.viewmodel.clearRings('right'); handSigns.lockSign('right', 'idle_open', {emitEvent: false}); base.viewmodel.setHandSign('right', 'idle_open', {confirmPop: false}); paintWorldBar() },
      }, `R·${snap.right.label}${seqR.length ? ` ×${seqR.length}` : ''}`),
    )
  }
  paintWorldBar()

  const aimBlock = (far = 6) => {
    if (!stage.is2D) return player.aim(far)
    if (stage.viewMode === 'fp2d') return pickFp2DBlock(room, player.p, player.yaw, far)
    return player.aim(far, effectiveViewYaw(player.yaw, stage.viewMode))
  }
  function hit() {
    if (!sky.on && suite?.enabled.build) return suite.wizard.place()
    if (!sky.on && suite?.enabled.spells) return suiteControls.run('charge')
    if (spellMode) return castCurrentSpell()
    if (sky.on) return skyAttack()
    if (gate.mode === 'COMBAT' || foes.near(player.p) && foes.list().length) return strike()
    // GTA Punch priority: punch whenever a citizen or monster is in reach, OR whenever not actively in Build Mode!
    if (!buildMode || base.hasPunchTarget(player.eye, player.forward)) return punchAction()
    const s = aimBlock(6), o = aimed()
    if (o && (!s || o.t < s.t)) return touch && (o.thing || o.pin) ? remove() : panels.say(o.portal ? 'Walk into it.' : 'R takes it away, E uses it.', 1500)
    if (!s) return punchAction()
    if (s.y < 1) return panels.say('Nothing below this.', 1200)
    const id = room.blocks[(s.y * 64 + s.z) * 64 + s.x]
    crosshair?.shoot(0.7)
    crosshair?.hit({heavy: false})
    change({cmd: 'block.set', x: s.x, y: s.y, z: s.z, block: null}, 'player'); base.burst(new THREE.Vector3(s.x + .5, s.y + .5, s.z + .5), BLOCKS[id].colour, 14, 1.8); sound.play('tick'); genie.react('crack')
  }
  function put() {
    if (!sky.on && suite?.enabled.build) return suiteControls.run('restyle')
    if (sky.on) { heavy = true; return }
    if (gate.mode === 'COMBAT') return
    if (!buildMode) {
      // Right-click in First-Person mode clears active Time-Stone spell rings cleanly
      base.viewmodel.clearRings()
      handSigns.lockSign('left', 'idle_open', {emitEvent: false})
      handSigns.lockSign('right', 'idle_open', {emitEvent: false})
      base.viewmodel.setHandSign('left', 'idle_open', {confirmPop: false})
      base.viewmodel.setHandSign('right', 'idle_open', {confirmPop: false})
      paintWorldBar()
      return
    }
    const s = aimBlock(6); if (!s) return
    const {x, y, z} = s.before, p = player.p
    if (x + 1 > p.x - .3 && x < p.x + .3 && z + 1 > p.z - .3 && z < p.z + .3 && y + 1 > p.y && y < p.y + 1.75) return
    try { change({cmd: 'block.set', x, y, z, block: BAG[block][0].id}, 'player'); sound.play('tick'); genie.react('place') } catch { /* outside the world */ }
  }
  function use({previewOnly = false} = {}) {
    if (stage.is2D) {
      const ent = stage.pickCenterEntity?.({maxDist: 6.5})
      if (!ent) return
      if (ent.kind === 'temple') return go('realm', ent.god)
      if (ent.kind === 'bot') {
        const bot = base.crew.bots.find(b => 'bot-' + b.id === ent.id)
        return bot?.job ? panels.wire(bot.job) : panels.show('shop')
      }
      if (ent.kind === 'pin') {
        const p = room.lists.pins.find(p => p.id === ent.id); if (!p) return
        if (p.widget !== 'button') { const j = jobs.get(p.source); return j ? panels.wire(j) : METERS.includes(p.source) ? panels.show('wire', {job: null, tab: 'Events'}) : panels.say(p.body || p.title) }
        if (previewOnly) { panels.say(`Press E or click to start ${p.title}.`, 2200); return }
        sound.play('gear')
        try { const what = JSON.parse(p.body); if (what.hive) { const j = jobs.get('hive:' + what.hive); if (!j) throw Error('HIVE no longer knows this task'); panels.wire(j) } else order(what) } catch (e) { panels.say(e.message) }
        return
      }
      if (ent.kind === 'thing') { const t = room.lists.things.find(t => t.id === ent.id); if (t) panels.say(`${catalogItem(t.item).name}. R takes it away.`, 2000) }
      return
    }
    if(practiceTarget()) { crosshair?.shoot(0.95); crosshair?.hit({heavy: false}); return gore.action('slice') }
    const o = aimed(), near = hold.near
    const actor=sliceTarget(o,near)
    if(actor) { crosshair?.shoot(0.95); crosshair?.hit({heavy: false}); return gore.action('slice',actor) }
    if (near && (!o || near.t < o.t)) return hold.press()
    if (!o) {
      const hatch = base.nearBasementEntrance(player.p)
      if (hatch) return enterBasement(hatch.id)
      hold.press()                                           // too early for a thing that is on its way
      return
    }
    if (o.portal) return go('realm', o.portal)
    if (o.basementHatch) return enterBasement(o.basementHatch)
    if (o.sandboxProp) return openSandboxTool(o.sandboxProp)
    if (o.bot?.job) return panels.wire(o.bot.job)
    if (o.bot) return panels.show('shop')
    if (o.pin) {
      const p = room.lists.pins.find(p => p.id === o.pin); if (!p) return
      if (p.widget !== 'button') { const j = jobs.get(p.source); return j ? panels.wire(j) : METERS.includes(p.source) ? panels.show('wire', {job: null, tab: 'Events'}) : panels.say(p.body || p.title) }
      if (previewOnly) { panels.say(`Press E or click to start ${p.title}.`, 2200); return }
      const c = base.pins.get(p.id)?.userData.cap; if (c) { c.position.y = .91; setTimeout(() => { c.position.y = .96 }, 180) }
      sound.play('gear')
      try { const what = JSON.parse(p.body); if (what.hive) { const j = jobs.get('hive:' + what.hive); if (!j) throw Error('HIVE no longer knows this task'); panels.wire(j) } else order(what) } catch (e) { panels.say(e.message) }
      return
    }
    if (o.thing) { const t = room.lists.things.find(t => t.id === o.thing); panels.say(`${catalogItem(t.item).name}. R takes it away.`, 2000) }
  }
  function remove() { const o = aimed(), th = o?.thing && room.lists.things.find(t => t.id === o.thing); if (th && room.lists.temples.some(t => t.x === th.x && t.z === th.z)) return panels.say('This one holds a temple portal.'); if (o?.thing) change({cmd: 'thing.remove', id: o.thing}, 'player'); else if (o?.pin) change({cmd: 'pin.remove', id: o.pin}, 'player') }
  const choose = n => { block = (n + BAG.length) % BAG.length; $('bar').querySelectorAll('button').forEach((b, i) => b.setAttribute('aria-pressed', i === block)) }
  $('bar').append(...BAG.map(([b], i) => el('button', {type: 'button', onclick: () => choose(i), '--c': b.colour, title: b.name}, el('kbd', {}, i < 10 ? String((i + 1) % 10) : '-'), el('i'), b.name))); choose(0)

  const typing = e => /^(INPUT|TEXTAREA|SELECT)$/.test(e.target.tagName)
  let guardKey = false, tilt = 0, twist = 0, gpDrivingMove = false
  const unifiedInput = createUnifiedController({
    context: 'everywhere',
    onStop() {
      act.stopAll()
      if (level === 'basement') {
        basementDirector?.allStop()
        trolleyCinematic?.setPaused(true)
        if (document.pointerLockElement === canvas) document.exitPointerLock?.()
        basementHud?.refresh()
      }
      panels?.say('Emergency STOP triggered by controller chord.', 3000)
    },
    onAction(ev) {
      if (ev.action === 'undo_or_prev') act.undo()
      else if (ev.action === 'redo_or_next') cycleLook(1)
      else if (ev.action === 'context_actions') panels?.toggle('genie')
      else if (ev.action === 'toggle_inspector') panels?.toggle('zones')
      else if (ev.action === 'cancel_or_back') { panels?.open ? panels.close(true) : level === 'realm' ? realm.back() : 0 }
      else if (ev.action === 'select_primary') { if (!stage.running) return; if (level === 'base' && player.on) use({previewOnly: true}) }
      else if (ev.action === 'toggle_gesture_bridge') act.camera(!cameraOn)
      else if (ev.action === 'voice_ptt_hold' && ev.phase === 'down') panels?.say('Voice draft active (never auto-runs). Speak or type in Ask Trollie.', 2600)
      else if (ev.action === 'clarify_or_readback') panels?.say(ev.mode === 'edit_draft' ? 'Edit draft mode ready in Ask Trollie (requires Plan Review).' : 'Readback / clarify requested in Ask Trollie.', 2400)
      else if (ev.action === 'pan_view' && ((level === 'base' && player.on) || level === 'basement')) {
        if (!stage.running) return
        if (level === 'basement' && (basementInCinematic || basementHud?.isOverlayOpen || basementDirector?.getState()?.allStopped)) return
        player.move.x = ev.dx
        player.move.z = -ev.dy
        gpDrivingMove = true
      } else if (ev.action === 'orbit_or_scroll') {
        if (!stage.running) return
        if (level === 'basement') {
          if (!basementInCinematic && !basementHud?.isOverlayOpen && !basementDirector?.getState()?.allStopped) {
            basementScene?.turn(ev.dx * 4, ev.dy * 4, 0.015)
          }
        } else if (level === 'base' && player.on) player.turn(ev.dx * 4, ev.dy * 4, 0.015)
        else if (level === 'realm') realm.orbit(-ev.dx * 0.04, ev.dy * 0.03)
        else { tree.eye.yaw -= ev.dx * 0.04; tree.eye.pitch = Math.max(-0.25, Math.min(1.1, tree.eye.pitch + ev.dy * 0.03)) }
      } else if (ev.action === 'zoom_in') {
        if (!stage.running) return
        if (level === 'tree') tree.eye.far = Math.max(3.5, tree.eye.far * (1 - 0.03 * ev.value))
        else if (level === 'realm') realm.onWheel?.(-60 * ev.value)
      } else if (ev.action === 'zoom_out') {
        if (!stage.running) return
        if (level === 'tree') tree.eye.far = Math.min(44, tree.eye.far * (1 + 0.03 * ev.value))
        else if (level === 'realm') realm.onWheel?.(60 * ev.value)
      }
    },
  })
  /** Arms raised for the guard; a hand that has something guards nothing. */
  const raised = () => hold.holds('left') || hold.holds('right') ? null : body?.hands
  /** The guard key, or both fists over the shoulders. */
  function handsUp() { return guardKey || !!(raised() && Number.isFinite(body.shoulders) && body.hands.every(y => y > body.shoulders)) }
  addEventListener('keydown', e => {
    if (!Object.hasOwn(PADDLE_KEY_FALLBACKS, e.code)) return
    e.preventDefault()
    if (!e.repeat) unifiedInput.handleKey(e.code, true, 0)
  }, true)
  addEventListener('keyup', e => {
    if (!Object.hasOwn(PADDLE_KEY_FALLBACKS, e.code)) return
    unifiedInput.handleKey(e.code, false, 0)
  }, true)
  addEventListener('keydown', e => {
    if (Object.hasOwn(PADDLE_KEY_FALLBACKS, e.code)) return
    if (level === 'basement') {
      if ((e.code === 'F9' || e.code === 'Pause') && !e.repeat) {
        e.preventDefault()
        const st = basementDirector?.getState()
        if (st?.allStopped) {
          basementDirector?.resume()
          trolleyCinematic?.setPaused(false)
        } else {
          basementDirector?.allStop()
          trolleyCinematic?.setPaused(true)
          if (document.pointerLockElement === canvas) document.exitPointerLock?.()
        }
        basementHud?.refresh()
        return
      }
      if (basementInCinematic || trolleyCinematic?.isOpen) return
      if (typing(e)) { if (e.key === 'Escape') e.target.blur(); return }
      if (e.code === 'F8') { e.preventDefault(); basementHud?.toggleLab(); return }
      if (e.code === 'KeyI' && !e.repeat) { e.preventDefault(); basementHud?.toggleCard(); return }
      if (e.code === 'KeyM' && !e.repeat) { e.preventDefault(); basementHud?.toggleMinimap(); return }
      if (e.code === 'Escape' && !e.repeat) {
        if (basementHud?.closeOverlays()) return
        if (document.pointerLockElement === canvas) document.exitPointerLock?.()
        return
      }
      if (!e.repeat && !basementHud?.isCardOpen && !basementDirector?.getState()?.allStopped) {
        if (e.code === 'KeyE') {
          if (basementScene?.nearExit()) exitBasement()
          else { basementDirector?.interactObjective(); basementHud?.refresh() }
          return
        }
        if (e.code === 'KeyQ') { basementDirector?.bagSay(); basementHud?.refresh(); return }
        if (e.code === 'KeyR') { basementDirector?.bagJob(); basementHud?.refresh(); return }
        if (e.code === 'Space') {
          e.preventDefault()
          basementScene?.sidestep('left')
          basementDirector?.sidestep('left')
          basementHud?.refresh()
          return
        }
        if (/^Digit[1-5]$/.test(e.code)) {
          const idx = Number(e.code[5]) - 1
          const it = basementDirector?.getState()?.bag?.items?.[idx]
          if (it) {
            if (basementDirector.getState().bag?.heldId === it.instanceId) basementDirector.bagUse(it.instanceId)
            else basementDirector.bagHold(it.instanceId)
            basementHud?.refresh()
          }
          return
        }
      }
      basementKeys.add(e.code)
      if (e.code.startsWith('Arrow')) e.preventDefault()
      return
    }
    // Closing Effects returns keyboard focus to its launcher. Keep its
    // activation keys accessible without swallowing movement, use or punch.
    if (e.target === suiteControls?.host && (suiteControls.busy || e.code==='Space' || e.code==='Enter')) return
    if (typing(e)) { if (e.key === 'Escape') e.target.blur(); return }
    if (e.ctrlKey || e.metaKey || e.altKey) return
    if ((e.code === 'Space' || e.code === 'Enter') && e.target.tagName === 'BUTTON') return
    const k = e.code, once = {
      KeyT: () => go('tree'),
      KeyN: () => go('realm'),
      KeyH: () => go('base'),
      KeyG: () => panels.toggle('zones'),
      KeyV: () => setTheme(nextTheme(theme)),
      KeyP: () => setPrint(!(lookId === 'ascii' && (level === 'realm' ? realm.getAsciiSettings().asciiEnabled : worldAsciiOn))),
      BracketRight: () => cycleLook(1),
      BracketLeft: () => cycleLook(-1),
      Backslash: () => setLook(isNativeAsciiLook(lookId) ? lastFilterLook : 'ascii'),
      KeyK: () => { if (level === 'base') cycleBiome() },
      KeyJ: () => { if (level === 'base') setTimeOfDay(base.isNight ? 'day' : 'night') },
      KeyO: () => { if (stage.is2D && level === 'base') act.viewMode() },
      KeyB: () => panels.toggle('shop'),
      KeyL: () => panels.toggle('wire'),
      KeyM: () => panels.open ? panels.close(true) : panels.show('genie'),
      Escape: () => { panels.open ? panels.close(true) : level === 'realm' ? realm.back() : 0 },
      KeyU: () => act.undo(),
    }, inBase = {
      KeyE: use,
      KeyC: () => punchAction(),
      KeyR: () => { if (e.shiftKey) act.mend(); else remove() },
      KeyQ: () => castCurrentSpell(),
      F5: () => { e.preventDefault(); setCameraPerspective(dynCam.isThirdPerson ? CAMERA_PERSPECTIVE.FIRST : CAMERA_PERSPECTIVE.THIRD) },
      Tab: () => { e.preventDefault(); setSpellMode(!spellMode) },
      Minus: () => choose(10),
    }
    if (level === 'base' && player.on && sky.on && ['KeyE', 'KeyC', 'KeyX', 'KeyR', 'Space'].includes(k) && !(k === 'KeyR' && e.shiftKey)) { if (k === 'KeyR' && !e.repeat) sky.next(); player.keys.add(k); e.preventDefault(); return }
    if (!e.repeat && (once[k] ?? (player.on && inBase[k]))) { (once[k] ?? inBase[k])(); return }
    if (level !== 'base' || !player.on) return
    if (stage.is2D && stage.viewMode === 'fp2d') {
      const stepMap = {KeyW: 'forward', ArrowUp: 'forward', KeyS: 'back', ArrowDown: 'back', KeyA: 'left', KeyD: 'right', ArrowLeft: 'turnLeft', ArrowRight: 'turnRight'}
      if (stepMap[k]) {
        e.preventDefault()
        const moved = stage.stepGrid(stepMap[k], {fineTurn: e.shiftKey})
        player.p.x = moved.x; player.p.z = moved.z; player.yaw = moved.yaw
        if (moved.blocked) panels.say('Wall blocks the way.', 900)
        return
      }
    }
    if (/^Digit\d$/.test(k)) {
      const idx = (+k[5] + 9) % 10
      if (!buildMode && idx > 7) setFlight(idx === 8)
      else if (!buildMode && idx < BASE_SPELL_LOADOUT.length) weaveSpellSign(idx, {castImmediately: false})
      else choose(idx)
    }
    if (k === 'KeyF') guardKey = true
    if (k === 'KeyY') twist = e.shiftKey ? -1 : 1
    if (k === 'KeyZ') tilt = -1; if (k === 'KeyX') tilt = 1
    player.keys.add(k); if (k === 'Space' || k.startsWith('Arrow')) e.preventDefault()
  })
  addEventListener('keyup', e => { basementKeys.delete(e.code); if (Object.hasOwn(PADDLE_KEY_FALLBACKS, e.code)) return; player.keys.delete(e.code); if (e.code === 'KeyF') guardKey = false; if (e.code === 'KeyE') hold.release(); if (e.code === 'KeyY') twist = 0; if (e.code === 'KeyZ' && tilt < 0 || e.code === 'KeyX' && tilt > 0) tilt = 0 })
  addEventListener('blur', () => { basementKeys.clear(); guardKey = heavy = false; thumb = {}; tilt = twist = 0; hold.release(); unifiedInput.clearKeyboard() })
  addEventListener('gamepaddisconnected', e => unifiedInput.disconnectGamepad(e.gamepad?.index))
  addEventListener('pointerup', e => { if (e.button === 2) heavy = false })
  canvas.addEventListener('contextmenu', e => e.preventDefault())
  let drag = null, grip = null
  const letGo = () => { grip = null; gore?.drop() }
  addEventListener('blur', letGo)
  canvas.addEventListener('pointerdown', e => {
    sound.wake(); canvas.focus()
    if (level === 'basement') {
      if (basementInCinematic || basementHud?.isOverlayOpen || basementDirector?.getState()?.allStopped) return
      if (e.pointerType === 'mouse' && !stage.is2D && document.pointerLockElement !== canvas) {
        Promise.resolve(canvas.requestPointerLock?.()).catch(() => {})
        drag = {id: e.pointerId, x: e.clientX, y: e.clientY, far: 0, button: e.button, lock: true}
        return
      }
      if (e.button === 0 && basementDirector) {
        basementDirector.strike()
        basementScene?.triggerDebris(basementScene.bodycam?.getActivePreset()?.hitReaction || 'sparkle_poof')
        basementScene?.onPlayerStrike?.()
        basementHud?.refresh()
      }
      drag = {id: e.pointerId, x: e.clientX, y: e.clientY, far: 0, button: e.button}
      if (document.pointerLockElement !== canvas) {
        try { canvas.setPointerCapture(e.pointerId) } catch { /* ignore */ }
      }
      return
    }
    if (level === 'base' && panels.open) panels.close()
    if (level === 'base' && e.button === 0 && !sky.on && gore?.grabbing) {
      const locked = document.pointerLockElement === canvas
      if (gore.grab(...(locked ? [0, 0] : point(e)))) { grip = e.pointerId; if (!locked) canvas.setPointerCapture(e.pointerId); return }
    }
    if (level === 'base' && e.pointerType === 'mouse' && !stage.is2D) {
      if (document.pointerLockElement !== canvas) { Promise.resolve(canvas.requestPointerLock?.()).catch(() => {}); drag = {id: e.pointerId, x: e.clientX, y: e.clientY, far: 0, lock: true}; return }
      e.button === 0 ? hit() : e.button === 2 && put(); return
    }
    if (level === 'tree') tree.cancelFlight()
    drag = {id: e.pointerId, x: e.clientX, y: e.clientY, far: 0, button: e.button}; canvas.setPointerCapture(e.pointerId)
  })
  document.addEventListener('mousemove', e => {
    if (level !== 'basement') return
    if (basementInCinematic || basementHud?.isOverlayOpen || basementDirector?.getState()?.allStopped) return
    if (document.pointerLockElement !== canvas) return
    const dx = Math.max(-200, Math.min(200, e.movementX || 0))
    const dy = Math.max(-200, Math.min(200, e.movementY || 0))
    basementScene?.turn(dx, dy, 0.0024)
  })
  canvas.addEventListener('pointermove', e => {
    if (grip === e.pointerId) {
      if (!e.buttons) letGo()
      else if (document.pointerLockElement !== canvas) gore.drag(...point(e))
      return
    }
    if (!drag && level === 'tree' && !stage.is2D) {
      const hit = tree.hover(...point(e), camera)
      canvas.style.cursor = hit ? 'pointer' : ''
      return
    }
    if (drag?.id !== e.pointerId || document.pointerLockElement === canvas) return
    if (!e.buttons) { drag = null; return }               // let go outside the page
    const dx = e.clientX - drag.x, dy = e.clientY - drag.y; drag.x = e.clientX; drag.y = e.clientY; drag.far += Math.hypot(dx, dy)
    if (level === 'basement') { basementScene?.turn(dx, dy, 0.0032); return }
    if (level === 'base') player.turn(dx, dy, .005)
    else if (level === 'realm') realm.orbit(-dx * .005, dy * .004)
    else { tree.eye.yaw -= dx * .005; tree.eye.pitch = Math.max(-.25, Math.min(1.1, tree.eye.pitch + dy * .004)) }
  })
  const point = e => [(e.clientX / innerWidth) * 2 - 1, 1 - (e.clientY / innerHeight) * 2]
  canvas.addEventListener('pointerup', e => {
    if (grip === e.pointerId) return letGo()
    const d = drag; drag = null; if (!d || d.far > 6) return
    if (level === 'tree') {
      if (stage.is2D) {
        const g = stage.pick2d(e.clientX, e.clientY)
        if (g) go('realm', g); else if (panels.open) panels.close(); else tree.whole()
      } else {
        const hit = tree.pickTarget(...point(e), camera)
        if (hit?.kind === 'sandbox') { go('base'); genie.react('place'); panels.say('Entering the Sandbox Fun Realm!', 2400) }
        else if (hit?.kind === 'god') go('realm', hit.id)
        else if (hit?.kind === 'zone') focusZone(hit.id)
        else if (panels.open) panels.close()
        else tree.whole()
      }
    }
    if (level === 'realm') {
      const j = stage.is2D ? stage.pick2dRealm(e.clientX, e.clientY) : realm.pick(...point(e), camera)
      if (j) { if (!stage.is2D) realm.dive(j); panels.wire(j) } else { panels.close(); if (!stage.is2D) realm.back() }
    }
    if (level === 'base' && stage.is2D) {
      const picked = stage.pick2dBase?.(e.clientX, e.clientY)
      if (d.button === 0 && picked?.kind === 'toggleView') act.viewMode()
      else if (d.button === 2) put()
      else if (d.button === 0) hit()
    }
  })
  canvas.addEventListener('pointercancel', () => { drag = null; letGo() })
  canvas.addEventListener('wheel', e => { e.preventDefault(); if (level === 'base') choose(block + Math.sign(e.deltaY)); else if (level === 'realm') realm.onWheel(e.deltaY); else { tree.eye.far = Math.max(3.5, Math.min(44, tree.eye.far * (1 + Math.sign(e.deltaY) * .12))) } }, {passive: false})
  const stick = $('stick'), knob = stick.firstChild, steer = e => { const r = stick.getBoundingClientRect(); let x = (e.clientX - r.left) / r.width * 2 - 1, y = (e.clientY - r.top) / r.height * 2 - 1; const n = Math.max(1, Math.hypot(x, y)); x /= n; y /= n; player.move.x = x; player.move.z = -y; knob.style.translate = `${x * 34}px ${y * 34}px` }, rest = () => { player.move.x = player.move.z = 0; knob.style.translate = '' }
  stick.addEventListener('pointerdown', e => { stick.setPointerCapture(e.pointerId); steer(e) }); stick.addEventListener('pointermove', e => stick.hasPointerCapture(e.pointerId) && steer(e)); stick.addEventListener('pointerup', rest); stick.addEventListener('pointercancel', rest)
  $('thumbs').addEventListener('pointerdown', e => { const d = e.target.dataset.do; if (sky.on && ['use', 'place', 'jump'].includes(d)) { thumb[d] = true; addEventListener('pointerup', () => { thumb[d] = false }, {once: true}) } else if (d === 'guard') { guardKey = true; addEventListener('pointerup', () => { guardKey = false }, {once: true}) } else { if (d === 'use') addEventListener('pointerup', () => hold.release(), {once: true}); ({use, place: put, hit, jump: () => player.jump()})[d]?.() } })
  // Clicked with the mouse, a button must not keep the space bar. With the keyboard it stays where it is.
  addEventListener('click', e => { if (e.detail) e.target.closest?.('#bar button, #genie')?.blur() })
  const stopCamera = why => {
    if (!suiteCamera && !cam.on && !cam.pending) return
    act.camera(false)
    if (why) { cameraNote = why; panels.say(why); panels.paint() }
  }
  document.addEventListener('visibilitychange', () => { if (document.hidden) { stopCamera('The camera stopped because this page was hidden. Turn it on again to use it.'); unifiedInput.clearKeyboard(); unifiedInput.pollGamepad(null, 0) } })
  addEventListener('pagehide', e => {
    stopCamera()
    gore?.stop()
    if (!e.persisted) { clearInterval(inputTimer); clearInterval(govTimer); cam.stop(); suiteControls?.dispose(); suite?.dispose(); trolleyCinematic?.dispose(); basementHud?.dispose(); basementScene?.dispose() }
    acoustics.dispose()
    if (handle) keeper.leave()
  })

  // ---------------------------------------------------------------- one picture
  let facing = 0, lastInputAt = performance.now()
  function pollUnifiedInput() {
    if (!handle) return
    unifiedInput.setContext(level === 'base' ? '3d_sandbox' : 'everywhere')
    const nowInput = performance.now(), inputDtMs = Math.min(250, Math.max(0, nowInput - lastInputAt))
    if (inputDtMs <= 0) return
    lastInputAt = nowInput
    const gp = globalThis.navigator?.getGamepads?.()?.find?.(Boolean) ?? null
    if (gp) {
      const hadMove = gpDrivingMove; gpDrivingMove = false
      unifiedInput.pollGamepad(gp, inputDtMs)
      if (hadMove && !gpDrivingMove) { player.move.x = 0; player.move.z = 0 }
    } else {
      if (gpDrivingMove) { player.move.x = 0; player.move.z = 0; gpDrivingMove = false }
      unifiedInput.pollGamepad(null, inputDtMs)
    }
    if (!stage.running && gpDrivingMove) { player.move.x = 0; player.move.z = 0; gpDrivingMove = false }
    unifiedInput.tick(inputDtMs)
  }
  const inputTimer = setInterval(() => {
    if (!stage.running) pollUnifiedInput()
  }, 50)
  const govTimer = setInterval(() => {
    if (handle && !stage.is2D && !stage.running && !document.hidden) {
      const st = perfGovernor.getState()
      if (st.hardwareCeiling < st.staticCeiling) perfGovernor.tick()
    }
  }, 1000)
  function frame(dt) {
    if (!handle) return
    pollUnifiedInput()
    if (level === 'basement') {
      const frozen = Boolean(basementDirector?.getState()?.allStopped || basementInCinematic || basementHud?.isCardOpen)
      if (!frozen && basementScene && (Math.abs(player.move.x) > 0.04 || Math.abs(player.move.z) > 0.04)) {
        const speed = 3.8 * Math.max(0, Math.min(0.05, dt || 0))
        const sinY = Math.sin(basementScene.player.yaw), cosY = Math.cos(basementScene.player.yaw)
        const fx = -sinY, fz = -cosY, rx = cosY, rz = -sinY
        basementScene.resolveExternalMove(
          basementScene.player.x + (fx * player.move.z + rx * player.move.x) * speed,
          basementScene.player.z + (fz * player.move.z + rz * player.move.x) * speed
        )
      }
      const pose = basementScene?.update(dt, {camera, keys: basementKeys, frozen})
      if (!basementInCinematic && !basementHud?.isCardOpen && pose) {
        basementDirector?.step(dt, pose, pose.quat)
        basementHud?.tickClock(dt, frozen)
        if ((basementRefreshT -= dt) <= 0) {
          basementRefreshT = 0.25
          basementHud?.refresh()
        }
      }
      if (stage.is2D) basementHud?.update2dMap()
      return
    }
    if (level === 'base' && suite?.frozen) { suite.update(dt); return }
    const now = performance.now(), still = mode === 'CRITICAL' ? 'all' : mode === 'PRESSURE' ? 'far' : null, frozen = still === 'all'
    warp = Math.max(0, warp - dt * 1.7); stage.post.look.uWarp.value = warp * warp * .8; quake = Math.max(0, quake - dt * 2); stage.post.look.uFlash.value = quake * .12
    if (!cameraOn || !cam.head) head.lean(player.on ? tilt : 0)
    const leaning = head.update(dt)
    const paused = level === 'base' && genie.ring.open                                                                    // under the open ring the fight waits for him
    const held = paused ? 0 : sky.on ? sky.pace(dt) : 1, own = dt * held * (bite > 0 ? .03 : 1) * slowed                   // a heavy blow stops the picture for a few frames
    // Fighting happens only where he stands; elsewhere time is always his own.
    const here = level === 'base', guard = () => handsUp() || Math.abs(leaning.roll) > 7
    const stance = gate.update({hands: raised(), shoulders: body?.shoulders, key: here && guardKey, enemy: here && player.on && foes.near(player.p)}, dt)
    pulse = Math.max(0, pulse - dt)
    const speeds = [pulse > 0 ? 2.4 : 0, (player.pace?.walk ?? 0) / 2.2, Math.min(2, (player.pace?.spin ?? 0) * .5), ...(body?.speeds ?? [])], pace = clock.update(here && !sky.on ? stance : 'SANDBOX', speeds, dt), slow = own * pace
    stage.post.look.uSlow.value += ((here && !sky.on && stance === 'COMBAT' ? 1 - pace : 0) * .55 - stage.post.look.uSlow.value) * Math.min(1, dt * 5)
    bite = Math.max(0, bite - dt); if (here && camera.fov !== own3) camera.fov = own3
    if (here) player.pace = player.update(own, {lean: leaning, combat: stance === 'COMBAT', enemies: foes.list(), cameraOn: cameraOn && cam.head})
    if (here) filming(paused ? 0 : dt); for (const f of waiting.splice(0)) f()
    const heading = here ? player.yaw : level === 'tree' ? tree.eye.yaw : 0, walk = here ? player.pace?.walk ?? 0 : 0, spun = Math.atan2(Math.sin(heading - facing), Math.cos(heading - facing)); facing = heading
    if (Math.abs(spun) > .0004 || walk > .1) genie.drift(Math.abs(spun) < .5 ? spun * 240 : 0, Math.sin(now * .009) * walk * .7)
    if (here) { base.push(player.p); hold.push(player.p); const g = player.on && !sky.on && base.through(player.p); if (g) { player.p.z += player.p.z > 32 ? -2.2 : 2.2; player.p.x += player.p.x > 54 ? -1.5 : player.p.x < 10 ? 1.5 : 0; player.turn(Math.PI / .0022, 0); go('realm', g) } }
    // The workers go on wherever he looks: they follow the queue, not the picture.
    base.crew.assign(jobs.list, slots())
    for (const j of jobs.list) if (isOpen(j) && j.source === 'forge' && !j.extra.again) lay(j)
    base.sites(jobs.list)
    // A thing in reach comes first: a hand that takes or has one is not read for signs.
    if (here) hold.control(paused ? 0 : dt, {seen: body?.handLandmarks, middle: body?.middle, twist, may: player.on && !sky.on && stance !== 'COMBAT' && base.viewmodel.hands})
    if (here && body?.handLandmarks) {
      base.viewmodel.setMotionLandmarks(body.handLandmarks, now)
      for (const s of ['left', 'right']) if (hold.holds(s) && handSigns.hands[s].activeSign !== 'idle_open') handSigns.lockSign(s, 'idle_open', {emitEvent: false})
      handSigns.update(freeHands(body.handLandmarks, hold.busy), dt, {stanceMode: buildMode ? 'SANDBOX' : 'COMBAT'})
    }
    base.update(slow, here ? player.eye : FAR, {speed: 2.4 + 2.4 * (T?.cpu.worker_speed_mult ?? 1), still: here && !paused ? still : 'all', real: paused ? 0 : dt, guard, walkSpeed: player.pace?.walk ?? 0, yaw: player.yaw ?? 0, pitch: player.pitch ?? 0, headLean: leaning, pilot: sky.on ? sky.pilot : null, flying: sky.on ? sky.charge > .05 ? -1 : ['home', 'chase', 'snap'].includes(sky.mode) ? 1 : 0 : null, strafe: player.pace?.side ?? 0})
    if (here) {
      hold.update(slow, player.eye)
      propStage?.update(paused ? 0 : dt)
      diegeticChar.update(paused ? 0 : dt, {cameraPos: camera.position})
      diegeticMesh?.sync(diegeticChar.getState())
      suite?.update(paused ? 0 : dt)
      gore?.update(paused ? 0 : dt)
      suiteControls?.tick()
    }
    foes.haunt(base.crew.bots); foes.update(here ? slow : 0, player, {guard, real: here && !paused ? dt : 0})
    if (cachedJobRev !== jobRev) {
      cachedJobRev = jobRev
      cachedOpen = jobs.list.filter(isOpen)
      cachedWorking = new Set(cachedOpen.filter(j => j.state === 'running').map(j => j.god))
      cachedBusy = new Set(cachedOpen.map(j => j.god))
    }
    const open = cachedOpen, working = cachedWorking, busy = cachedBusy
    if (level === 'tree') tree.update(dt, camera, {working, busy, frozen, telemetry: T})
    if (level === 'realm') {
      if (!frozen && realmFocusT > 0) realmFocusT = Math.max(0, realmFocusT - dt)
      realm.list(jobs.of(realm.god))
      realm.update(dt, camera, {frozen, working: working.has(realm.god), telemetry: T, focused: realmFocusT > 0})
    }
    if (stage.is2D) {
      const botSnaps = base.crew.bots.map(b => ({id: b.id, state: b.state, moving: Boolean(b.moving), job: b.job, yaw: b.root?.rotation?.y ?? 0, root: {position: {x: b.root?.position?.x ?? 44, z: b.root?.position?.z ?? 38}}}))
      const foeSnaps = foes.list().map((f, idx) => {
        const isBoss = f === foes.boss?.spot
        return {id: f.id ?? (isBoss ? 'kraken' : 'glitch-' + idx), isBoss, hp: isBoss ? foes.boss.hp : f.hp, maxHp: isBoss ? 12 : (f.maxHp ?? 3), x: f.x ?? f.spot?.x, z: f.z ?? f.spot?.z}
      })
      stage.set2dSnapshot({
        level, realmGod: realm.god, theme,
        gods: GODS.map(g => ({id: g, name: nameOf(g), colour: colourOf(g), working: working.has(g), busy: busy.has(g)})),
        jobs: jobs.list, room, player: player.p, yaw: player.yaw, pitch: player.pitch,
        bots: botSnaps, foes: foeSnaps, isNight: base.isNight, biome: base.biomeId, hearts, stars: base.gtaMonsters.stars,
        worldBounds: base.worldBounds,
        telemetry: T, mode, frozen: still === 'all',
      })
    }
    if (here) {
      shot = player.on ? aimBlock(7) : shot
      const aimLocked = Boolean(player.target || sky.lock || (!sky.on && (practiceTarget() || gore?.actorTarget())))
      $('aim').classList.toggle('lock', aimLocked)
      crosshair?.setLocked(aimLocked)
    }
    if ((tagT -= dt) < 0) { tagT = .12; tags = names(working, open); if (here) $('hint').textContent = player.on ? hint().replace(/^[ER]  /, k => touch ? '' : k) : '' ; const boss = foes.boss; panels.fight(here && sky.on ? skyBoard() : here && stance === 'COMBAT' ? {name: boss?.hp > 0 ? 'Socket Kraken' : foes.mobs.size ? 'Glitch' : 'On guard', hp: boss?.hp > 0 ? boss.hp / 12 : null, hearts, pace} : null); if (stance !== 'COMBAT' && !sky.on) hearts = STARS }
    show(stage.is2D ? [] : tags, camera)
    if ((readT -= dt) < 0) { readT = .5; if (here) base.read(reading); if (!T) tide(); link.bots(base.crew.busy()) }
    if (handle && !stage.is2D && stage.running && stage.settled && !document.hidden && performance.now() >= govWarmupUntil) perfGovernor.recordFrame(dt * 1000)
  }
  const FAR = new THREE.Vector3(1e4, 0, 1e4)
  function names(working, open) {
    const now = performance.now(), v = new THREE.Vector3()
    for (const [g, b] of blurbs) if (b.until < now) blurbs.delete(g)
    const growth = g => stagesOf(ZONES.find(z => z.primaryGod === g)?.id, stages).map(s => `${s.stage}: ${s.title}`).join(' · ') || null
    if (level === 'tree') return [
      {x: tree.sandboxPortalPos[0], y: tree.sandboxPortalPos[1] + 2.55, z: tree.sandboxPortalPos[2], text: 'Fun Realm · Sandbox', small: 'Click to play', colour: '#70f5ff', first: 32, far: 65},
      ...GODS.map(g => { const b = blurbs.get(g), p = tree.head(g, v); return {x: p.x, y: p.y, z: p.z, text: nameOf(g), small: b?.text ?? (working.has(g) ? open.find(j => j.god === g && j.state === 'running')?.title : growth(g)), colour: b?.colour ?? colourOf(g), first: b ? 40 : working.has(g) ? 20 : growth(g) ? 10 : 0, far: 60} }),
    ]
    if (level === 'realm') return realm.tags()
    // In the air names are the radar.
    if (sky.on) return base.gtaMonsters.active.filter(m => !m.dying).map(m => ({x: m.x, y: m.y + m.arch.height + .5, z: m.z, text: (m === sky.lock ? '◎ ' : '') + m.arch.name, small: `${'■'.repeat(Math.ceil(m.hp / m.maxHp * 6))}${'□'.repeat(6 - Math.ceil(m.hp / m.maxHp * 6))} ${Math.round(Math.hypot(m.x - player.p.x, m.y - player.p.y, m.z - player.p.z))} m`, colour: m === sky.lock ? SKY_SPELL.colour : m.sky?.mode === 'aim' ? '#ff7a5c' : m.arch.eye, first: m === sky.lock ? 99 : 0, far: 80}))
    return [...base.crew.bots.filter(b => b.job).map(b => ({x: b.root.position.x, y: b.root.position.y + 1.85, z: b.root.position.z, text: b.state === 'BLOCKED' ? `Blocked: ${b.job.title}` : b.job.title, small: b.state === 'BLOCKED' ? b.job.reason : b.state === 'WORK' ? b.moving ? 'on the way' : b.job.state === 'queued' ? 'waits for its turn' : `at work, ${Math.round(b.job.progress * 100)} %` : {FETCH: 'fetches wood', DEPOSIT: 'brings it back', REPORT: 'reports'}[b.state], colour: colourOf(b.job.god), bad: b.state === 'BLOCKED', first: b.state === 'BLOCKED' ? 20 : 0, far: 34})),
      ...room.lists.temples.map(t => ({x: t.x, y: 8.2, z: t.z, text: nameOf(t.god), colour: colourOf(t.god), far: 16})), ...[...base.basementEntrances.values()].map(e => ({x: e.x, y: e.y + 1.4, z: e.z, text: e.label, small: 'E enter Horror Haunt', colour: '#68ff9e', far: 14})), ...room.lists.pins.map(p => { const r = p.widget === 'button' ? null : reading(p); return {x: p.x, y: p.y + 2.4, z: p.z, text: p.title, small: r?.text ?? 'press E', far: 7} }),
      ...hold.tags(), {x: 44.5, y: 6.7, z: 36, text: 'Vault', small: T ? `disk ${T.storage.vault_crates_filled * 5} % full` : 'no reading', far: 12}]
  }
  const meterOf = (k, n = 12) => '▮'.repeat(Math.round(k * n)) + '▯'.repeat(n - Math.round(k * n))
  function skyBoard() {
    const f = sky.lock, c = sky.clash
    if (c) return {name: c.kind === 'beam' ? 'Beam clash! Punch!' : 'Fist clash! Punch!', hp: Math.max(0, Math.min(1, c.power)), hearts, pace: 1, note: 'KI ' + meterOf(sky.ki / 100)}
    return {name: f ? f.arch?.name ?? 'Glitch' : sky.lost ? 'Lost sight: R to sense' : 'Clear skies', hp: f?.arch ? f.hp / f.maxHp : null, hearts, pace: 1, note: 'KI ' + meterOf(sky.ki / 100)}
  }
  function hint() {
    if (sky.on) { const m = sky.lock?.sky?.mode; return sky.clash ? 'Punch as fast as you can' : sky.mode === 'knock' ? 'Dash or rise to catch yourself' : sky.prey ? 'Punch: vanish behind it. Dash: chase' : m === 'aim' ? 'It takes aim: sidestep, or answer with a held C' : m === 'wind' ? 'Now: guard to vanish, punch to counter' : m === 'coil' ? 'It is coming: sidestep' : m === 'guard' ? 'It guards: hold and let go a smash' : sky.ki < 15 ? 'Low ki: hold E' : '' }
    if (gate.mode === 'COMBAT') return ''
    if(practiceTarget())return 'E  slice dummy'
    const o = aimed(), n = hold.near
    if(sliceTarget(o,n))return 'E  slice character'
    if (n && (!o || n.t < o.t)) return `E  ${n.verb ?? (n.name === 'dial' ? 'turn' : 'hold')} ${n.proper ? '' : 'the '}${n.name}`
    if (!o || shot && shot.t < o.t - .1) {
      const hatch = base.nearBasementEntrance(player.p)
      return hatch ? `E  enter ${hatch.label || 'Horror Haunt Basement'}` : ''
    }
    return o.portal ? `E  enter ${nameOf(o.portal)}’s realm` : o.basementHatch ? `E  enter ${o.basementLabel || 'Horror Haunt Basement'}` : o.sandboxProp ? `E  open ${o.sandboxProp.custom_label}` : o.bot ? o.bot.job ? 'E  look inside' : 'E  give work' : o.pin ? room.lists.pins.find(p => p.id === o.pin)?.widget === 'button' ? 'E  press' : 'E  look inside' : o.thing ? 'R  take away' : ''
  }

  // ---------------------------------------------------------------- first picture
  for (let i = 0; link.possible && !link.open && i < 25; i++) await new Promise(r => setTimeout(r, 80))
  const {state, broken, sure} = await keeper.open()
  if (state) room.load(state)
  // Finished things nobody owns any more need no space; but only once it is certain which room this is.
  for (const id of await store.get('queue', 'built').catch(() => null) ?? []) !sure || room.lists.things.some(t => t.id === id) ? made.add(id) : store.remove('builds', id).catch(() => {})
  store.put('queue', 'built', [...made]).catch(() => {})
  base.changed(null); player.put(room.player); mend()
  if (!stage.is2D) {
    propStage = createSectorPropStage({THREE, scene: base.scene, origin: {x: 32, y: 4, z: 32}, lean})
    diegeticMesh = createDiegeticCharacterMesh({THREE, scene: base.scene, origin: {x: 32, y: 4, z: 32}, lean})
    hold.furnish(placeToys({free: base.openGround, keep: [...Object.values(BASE_WORLD_SPOTS).map(s => ({...s, r: 2.2})), ...PLACES.map(s => ({...s, r: 1})), {...CRATES, r: 3}, {...DESK, r: 2.5}, {...room.player, r: 1}, ...base.crew.bots.map(b => ({...b.rest, r: .5})), ...GODS.map(g => ({...templeSite(g), r: 5}))]}), toyGeometry({THREE, loader: new GLTFLoader(), bytesOf}))
    base.lamps = () => hold.lamps
  }
  await jobs.restore()
  // Public motion-control bridge so WebXR / external hand-tracking rigs can drive the always-floating hands directly.
  globalThis.trollHandMotion = Object.freeze({
    floating: true,
    setLandmarks: (handLandmarks, ts) => base.viewmodel.setMotionLandmarks(handLandmarks, ts),
    setPose: (side, pose, ts) => base.viewmodel.setExternalHandPose(side, pose, ts),
    clear: (side = null) => base.viewmodel.clearMotion(side),
    getState: () => base.viewmodel.getFloatingState(),
    snapshot: () => base.viewmodel.motion.snapshot(),
    setPerspective: next => setCameraPerspective(next),
    getPerspective: () => dynCam.perspective,
  })
  if (globalThis.location.hash.includes('dev')) globalThis.dev = {enterBasement, exitBasement, get basementDirector() { return basementDirector }, get basementScene() { return basementScene }, get basementHud() { return basementHud }, get trolleyCinematic() { return trolleyCinematic }, basementEntrances: base.basementEntrances, setPantheonStyle: genie.setStyle, crosshair, cursor: genie.cursor, suite, suiteControls, gore, hold, perfGovernor, sectorLayout, tierSurface, propStage, diegeticChar, focusEngine, see: (raw, t, fresh, aspect) => seeBody(readBody(raw, aspect), t, fresh), film, dynCam, setPerspective: setCameraPerspective, handMotion: globalThis.trollHandMotion, sky, setFlight, stage, room, jobs, tree, realm, base, player, aimBlock, foes, panels, genie, menus, act, keeper, gate, clock, head, link, handSigns, unifiedInput, go, strike, punch: punchAction, weaveSpellSign, setBuildMode, setTheme, setLook, cycleLook, focusZone, castSpell: castCurrentSpell, teleport: teleportSpot, setSpellMode, setPrint, setBiome, cycleBiome, setTimeOfDay, syncPostAscii, addHeat: (n, r) => { const t = base.gtaMonsters.addHeat(n, r || 'dev', player.p); paintWorldBar(); return t }, spawnMonster: (k) => base.gtaMonsters.spawn(k, player.p), clearHeat: () => { base.gtaMonsters.reset(); paintWorldBar() }, feed: d => { T = last = d; tide() }, get level() { return level }, get mode() { return mode }, get tags() { return tags }, get theme() { return theme }, get worldAscii() { return worldAsciiOn }, get spellMode() { return spellMode }, get buildMode() { return buildMode }, get biomeId() { return base.biomeId }, get isNight() { return base.isNight }, get wantedStars() { return base.gtaMonsters.stars }, get wantedHeat() { return base.gtaMonsters.heat }}
  if (hive.isLive()) { askStages(); setInterval(askStages, 30_000) }
  const startInBox = new URLSearchParams(globalThis.location.search).get('sandbox')==='1'
  if (pantheonWorld) onWorldStyle(pantheonWorld)
  handle = 1; lastInputAt = performance.now(); keeper.begin(); go(startInBox ? 'base' : 'tree'); warp = 0; tide(); syncPropStage(); tierSurface.render(); if (stage.is2D || perfGovernor.getState().activeTier === RenderTier.TIER_3D) stage.start()
  if (stage.is2D) panels.say('WebGL2 is unavailable here. Showing 2D view; click gods or job cards, and press M or click me for everything else.', 7000)
  if (broken) panels.say(`Your saved base was damaged. ${state ? 'This is the copy from this browser' : 'This is a fresh one'}; the damaged file is kept as ${broken}.`, 12_000)
  $('cover').classList.add('gone'); setTimeout(() => $('cover').remove(), 900)
  genie.talk('hello'); setTimeout(() => genie.talk('hint'), 12_000)
  globalThis.ready = true
}
start().catch(e => { console.error(e); globalThis.failed = true; $('cover-line').textContent = 'It could not start: ' + e.message })
