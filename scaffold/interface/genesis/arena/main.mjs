// The Arcane Arena: a place of the Home Room with its own page. This file only connects the parts and listens to the player.
import * as THREE from 'spatial-three'
import {GLTFLoader} from 'spatial-loader'
import {createStage} from './stage.mjs'
import {createTitans} from './titan.mjs'
import {createCast} from './cast.mjs'
import {createSpellFX, SPELLS} from './spell-fx.mjs'
import {createMorph, FORMS} from './genie-morph.mjs'
import {createEye} from './camera.mjs'
import {createTheatre} from './theatre.mjs'
import {createDirector} from './director.mjs'
import {createSpellFSM} from './spell-fsm.mjs'
import {createSound} from './sound.mjs'
import {createHandCamera, createEar} from './senses.mjs'
import {connectHive, checkCall} from './hive.mjs'
import {createYard} from './yard.mjs'
import {createBook, el, gestureText, duration} from './book.mjs'
import {createHeroCity} from './hero-city/index.mjs'
import {createHeroPanel} from './hero-panel.mjs'
import {openStore} from './forge/store.mjs'
import {estimateSec} from './forge/bake.mjs'
import {PANTHEON_ROSTER, GODS, loadoutFor, spellById, godOfSpell} from './roster.mjs'
import {bakeClip, readClip, castIssue, nextRehearsal} from './clips.mjs'
import {ZONES, YARD} from './layout.mjs'
import {createGenie} from '../genie/index.mjs'
import {readCoordinatorMeta} from '../coordinator-client.mjs'
import {createFlat} from './flat.mjs'

const $ = id => document.getElementById(id), V = (x = 0, y = 0, z = 0) => new THREE.Vector3(x, y, z)
const bytesOf = id => { const t = $(id); if (!t) throw Error('Missing part: ' + id); return Uint8Array.from(atob(t.innerHTML), c => c.charCodeAt(0)).buffer }
const recall = (k, otherwise) => { try { return JSON.parse(localStorage.getItem('arena.' + k)) ?? otherwise } catch { return otherwise } }
const keep = (k, v) => { try { localStorage.setItem('arena.' + k, JSON.stringify(v)) } catch { /* a private window forgets */ } }

async function main() {
  if (!document.createElement('canvas').getContext('webgl2')) return createFlat()
  const canvas = $('view'), cover = t => { $('cover-line').textContent = t }
  const settings = {fineSymbols: true, sound: true, calm: matchMedia('(prefers-reduced-motion: reduce)').matches, rehearse: false, jobs: true, lean: null, ...recall('settings', {})}
  if (settings.symbolsVersion !== 2) {
    settings.structuralMix = 0
    settings.symbolsVersion = 2
  }
  let home = recall('world', 0), trip = null, zone = recall('zone', 'TOWNIE_MEADOW'), hero = null, ready = false
  if (!Number.isInteger(home) || home < 0) home = 0
  if (!Object.hasOwn(ZONES, zone)) zone = 'TOWNIE_MEADOW'
  const store = await openStore(), sound = createSound()
  sound.on = settings.sound
  const stage = await createStage({canvas, seed: home, lean: settings.lean, onFrame: frame, onLost: () => { if (!director.suspended) { say('The graphics card took a break.'); setTimeout(() => stage.resume(), 600) } }})
  const {world, clock, shared} = stage, ground = world.ground
  stage.post.setRealmAscii({structuralMix: settings.structuralMix, fineSymbols: settings.fineSymbols})
  settings.structuralMix = stage.post.getRealmAscii().structuralMix
  stage.zoneSpot = () => ({x: ZONES[zone].at[0], z: ZONES[zone].at[1] + (zone === 'CITY_PLAZA' ? 9 : 0)})
  cover('Waking Trollie')
  const eye = createEye(stage), titans = createTitans({GLTFLoader, bytesOf, post: stage.post, sunDirection: world.sun.position.clone().normalize(), shared})
  stage.titans = titans
  eye.calm = settings.calm
  const cast = createCast({GLTFLoader, bytesOf, stage}), morph = createMorph({stage})
  let lastCast = null, lesson = null, wearing = recall('wearing', 'genie'), selected = 0, slowFor = 0
  const unlocked = new Set([...GODS.filter(g => PANTHEON_ROSTER[g].defaultUnlocked), ...recall('unlocked', []).filter(g => GODS.includes(g))])
  if (!unlocked.has(wearing)) wearing = 'genie'

  let linked = false, hive = {live: false}

  // ---- captions
  let hush = 0
  function say(text, secs = 3.2) { $('say').textContent = text; $('say').classList.add('on'); clearTimeout(hush); hush = setTimeout(() => $('say').classList.remove('on'), secs * 1000) }

  const fx = createSpellFX({stage, hooks: {
    hit(h) { if (theatre.struck(h) === 'felled') { sound.play('fall'); say('Down it goes.'); helper.react('ko') } yard?.struck(h); if (h.force > 0) sound.play(h.force > 14 ? 'slam' : 'hit') },
    shake: k => eye.shake(k), targets: () => theatre.targets(), slow(k, secs) { if (!settings.calm) { clock.want = k; slowFor = secs } },
    echo: () => lastCast, morph() { const names = [null, ...Object.keys(FORMS)]; theatre.fold(names[(names.indexOf(morph.form) + 1) % names.length]) },
    still: () => app.snapshot(), sculpt() { if (!director.job && !theatre.fighting) { book.show('build') } }, mend() { yard?.reset() }, brace() { say('Atlas holds. Stand behind him.') },
    jump() { if (!theatre.fighting) app.jump(trip ? null : {seed: 1 + Math.floor(Math.random() * 9998), name: 'a stranger’s world'}) },
  }})
  const theatre = createTheatre({stage, cast, titans, fx, eye, morph, say, sound: n => sound.play(n), away: () => !!hero})
  const genie = await cast.call('genie')
  genie.root.visible = true; genie.armed = false
  let yard = null
  const spot = () => { const z = ZONES[zone]; return {x: z.at[0], z: z.at[1] + (zone === 'CITY_PLAZA' ? 9 : 0), yaw: z.yaw} }
  function stand(at = spot()) { genie.place(at.x, at.z, at.yaw + Math.PI); eye.yaw = at.yaw; eye.pitch = .13; eye.target.copy(genie.pos); eye.follow(true) }
  stand()

  // ---- the director decides, the theatre plays
  let stillUrls = []
  const director = createDirector({
    onMode(_, d) { truth(); if (d.lost) say(d.reason) },
    onStill(still, job) {
      const f = $('still'), img = f.querySelector('img')
      f.hidden = false; f.classList.remove('move'); void f.offsetWidth; if (!settings.calm) f.classList.add('move')
      img.src = still.url; img.alt = still.caption
      f.querySelector('figcaption').replaceChildren(still.caption, el('small', {}, job.demo ? 'Demonstration. The 3D is switched off and its graphics memory is free.' : `${job.text}. The 3D is switched off so the job has the whole graphics card.`))
    },
    onSuspend(off) { if (off) { stage.yield() } else { $('still').hidden = true; resumed = stage.resume() } },
    onDefeat: () => Promise.all([resumed, bout]),
    onPresent: job => theatre.present({god: job.god, label: job.text, gift3d: job.mesh}),
    onLesson() {}, onLaunch() {}, onEntry: () => journey, onTouchdown() {},
  })
  let resumed = Promise.resolve(), bout = null, journey = null, pending = null, timers = []
  const soon = (f, ms) => { timers.push(setTimeout(f, ms)) }     // forgotten by calm(): a stopped scene has no afterthoughts
  function truth() {
    const t = $('truth'), job = director.job
    t.classList.toggle('live', hive.live && linked)
    const what = job ? job.live ? 'Live job' : job.label ?? 'Demonstration' : hive.live && linked ? 'HIVE connected' : 'Offline'
    t.replaceChildren(el('b', {}, what), job ? `: ${job.text}` : hive.live && linked ? '' : ': the fights here are rehearsals')
  }

  // ---- spells
  const fsm = createSpellFSM(e => {
    const id = e.spell, spell = spellById(id)
    if (e.type === 'PRIME') {
      if (morph.form) theatre.fold(null)
      fx.prime(id, out => genie.root.visible ? genie.hands(out).add(V(0, .1, 0)) : out.copy(genie.pos).setY(genie.pos.y + 1.3))
      genie.stance = 'hold'; sound.play('prime')
    }
    if (e.type === 'PRIME' || e.type === 'CHANNEL') {
      const at = eye.aim(e.aim.x, e.aim.y)
      fx.steer(at, e.power - 1)
      if (id === 'genie.cleave' || id === 'loki.illusion_splice') at.y += 1.2
      genie.face(at); clock.want = settings.calm ? 1 : e.timeScale; slowFor = Infinity
    }
    if (e.type === 'CANCEL') { fx.cancel(); genie.stance = null; clock.want = 1; slowFor = 0 }
    if (e.type === 'RELEASE') {
      genie.stance = null; clock.want = 1; slowFor = 0
      const at = eye.aim(e.aim.x, e.aim.y), from = genie.hands(V())
      at.y += 1
      genie.act(SPELLS[id][2], {from: .34, travel: false})
      fx.release(id, {from, at, power: e.power}); sound.play('cast')
      if (!id.startsWith('genie.mimic')) lastCast = id
      say(e.power > 1 ? `${spell.name}, ×${e.power}` : spell.name, 1.8)
      if (lesson?.spell.id === id) learned()
    }
  })
  const loadout = () => lesson ? [lesson.spell] : wearing === 'genie' ? [...loadoutFor('genie'), ...PANTHEON_ROSTER.genie.abilities] : loadoutFor(wearing)
  function castAt(id, aim = {x: .5, y: .52}, chant) { const t = performance.now(); if (chant) fsm.chant(chant, t); if (!fsm.press(id, t, aim)) return false; fsm.steer(aim, t + 1); soon(() => { if (fsm.active === id) fsm.letGo(performance.now(), aim) }, 240); return true }
  function slots() {
    const set = loadout()
    selected = Math.min(selected, set.length - 1)
    fsm.setLoadout(set, performance.now())
    $('who').replaceChildren(el('small', {}, lesson ? 'Learning from' : wearing === 'genie' ? 'Casting as' : 'Trollie casts as'), el('b', {}, PANTHEON_ROSTER[lesson?.god ?? wearing].name))
    $('slots').replaceChildren(...set.map((s, i) => {
      const b = el('button', {type: 'button', ariaPressed: String(i === selected), title: s.description}, [el('b', {}, s.name), el('small', {}, `“${s.chantKeywords[0]}”`), el('kbd', {}, String(i + 1))])
      b.style.setProperty('--c', SPELLS[s.id][0])
      // Hold a spell and drag to aim it, let go to loose it. A tap or Enter casts it straight ahead.
      let down = null
      b.addEventListener('pointerdown', e => { select(i); if (e.pointerType === 'mouse') return; down = {x: e.clientX, y: e.clientY, far: false}; b.setPointerCapture(e.pointerId); fsm.press(s.id, performance.now(), {x: .5, y: .5}) })
      b.addEventListener('pointermove', e => { if (!down) return; if (Math.hypot(e.clientX - down.x, e.clientY - down.y) > 14) down.far = true; if (down.far) fsm.steer({x: e.clientX / innerWidth, y: Math.max(.08, e.clientY / innerHeight - .16)}, performance.now()) })
      const up = e => { if (!down) return; const {far} = down; down = null; e.type === 'pointercancel' ? fsm.cancel(performance.now()) : fsm.letGo(performance.now(), far ? undefined : {x: .5, y: .52}) }
      b.addEventListener('pointerup', up); b.addEventListener('pointercancel', up)
      b.addEventListener('click', e => { select(i); if (e.detail === 0) castAt(s.id) })
      return b
    }))
  }
  function select(i) { selected = i;[...$('slots').children].forEach((b, n) => { b.ariaPressed = String(n === i) }) }
  $('chant').addEventListener('submit', e => { e.preventDefault(); const w = $('word').value; $('word').value = ''; if (w) heard([w.trim().toLowerCase()]) })
  function heard(words, when = performance.now()) {
    if (hero) return                                               // the spells stay in the arena; “stop” comes another way
    for (const w of words) {
      fsm.chant(w, when)
      if (fsm.active) return
      const s = loadout().find(s => s.chantKeywords.includes(w)) ?? [...unlocked].flatMap(g => [...PANTHEON_ROSTER[g].abilities]).find(s => s.chantKeywords.includes(w))
      if (!s) continue
      if (!loadout().includes(s)) { wearing = godOfSpell(s.id); slots() }
      return castAt(s.id, undefined, w)
    }
    say(`Nobody answers to “${words.join(' ')}”.`)
  }

  // ---- jobs, clips, tools
  const clips = (await store.all('clips').catch(() => [])).flatMap(c => { try { return [{id: c.id, clip: readClip(c.text)}] } catch { return [] } })
  async function keepClip(clip) {
    const text = JSON.stringify(clip)
    if (clips.some(c => JSON.stringify(c.clip) === text)) return
    const id = 'clip_' + Date.now()
    clips.push({id, clip}); await store.put('clips', id, {id, text}).catch(() => {})
    while (clips.length > 60) await app.forget(clips[0].id)
    book.refresh()
  }
  const busy = () => !!pending || !!director.job || theatre.fighting || director.mode !== 'SANDBOX_LIVE_3D'
  async function watch(clip, opts) { const done = await theatre.play(clip, {zone, ...opts}); if (done && !opts?.job) { await keepClip(clip) } return done }
  async function stillsOf(clip) {
    const saved = await store.get('stills', clip.god).catch(() => null)
    if (saved?.length === 4) return saved
    const made = await theatre.stills(clip, zone)
    if (made) await store.put('stills', clip.god, made).catch(() => {})
    return made || []
  }
  async function takeOn(job, over = {}) {                         // a job becomes a fight, or four pictures when it needs the card
    const c = {...castIssue(job), ...over}
    const clip = bakeClip({god: c.god, foe: c.foe, titan: c.titan ?? undefined, severity: c.severity, seed: [...job.id].reduce((a, ch) => a * 31 + ch.charCodeAt(0) >>> 0, 7)})
    const heavy = job.heavy ?? c.heavy, mine = pending = {id: job.id}
    bout = null
    let list = []
    if (heavy) list = await stillsOf(clip).catch(() => [])         // no pictures: the fight is shown live
    if (pending !== mine) return null                              // stopped, or the job ended while its pictures were made
    pending = null
    if (heavy) { for (const u of stillUrls) URL.revokeObjectURL(u); stillUrls = list.map(s => URL.createObjectURL(s.blob)) }
    const next = {...job, god: c.god, heavy: heavy && list.length > 0, stills: list.map((s, i) => ({url: stillUrls[i], caption: s.caption, ms: s.ms}))}
    director.battle(next); truth()
    if (!next.heavy) { say(`${PANTHEON_ROSTER[c.god].name} takes “${job.text}”.`, 4); bout = theatre.play(clip, {zone, hold: () => director.job?.id === job.id && director.mode === 'LIVE_COMBAT'}) }
    return next
  }
  async function onJob(job) {
    if (job.what === 'start' && settings.jobs && !busy() && !hero) await takeOn({...job, live: true})
    else if (pending?.id === job.id) { if (job.what === 'done' || job.what === 'lost') { pending = null; theatre.stop(); after(); say(job.what === 'done' ? `“${job.text}” is done.` : `“${job.text}” did not finish (${job.reason}).`) } }
    else if (director.job?.id === job.id) {
      if (job.what === 'done') settled(await director.finish()); else if (job.what === 'lost') { director.abandon(`“${job.text}” did not finish (${job.reason}).`); theatre.stop() }
    }
  }
  const settled = ok => { if (ok) { theatre.stop(); after() } }     // false: something newer is on, leave it alone
  function after() { director.rest(); eye.follow(); genie.busy = false }
  hive = connectHive({onJob, onTool: (tool, args) => run(tool, args), onStop: () => app.stop('Stopped'),
    onSpeechRevoked: () => app.setEar(false), onLink(v) { linked = v; truth() }})
  /** The six tools. Same checks for a page script, an MCP client and HIVE. They change the picture and nothing else. */
  function run(tool, raw = {}) {
    const {args} = checkCall(tool, raw)
    if (hero) app.heroCity(false)
    switch (tool) {
      case 'pantheon.reset_arena': app.reset(); break
      case 'pantheon.cast_spell': { if (morph.form && args.spell !== 'genie.tool_morph') theatre.fold(null); const id = args.spell, at = args.at ? V(...args.at) : eye.aim(.5, .5).add(V(0, 1, 0)); if (args.at) at.y = Math.max(at.y, ground(at.x, at.z) + 1); genie.face(at); genie.act(SPELLS[id][2], {from: .3, travel: false}); fx.cast(id, {from: genie.hands(V()), at, power: 1}); sound.play('cast'); say(spellById(id).name, 1.8); break }
      case 'pantheon.genie_morph': theatre.fold(args.form === 'avatar' ? null : args.form); break
      case 'pantheon.queue_world_build': app.order(args.item, {count: args.count ?? 1, overnight: args.overnight ?? false}); break
      case 'pantheon.play_victory_present': app.calm(); director.battle({id: 'tool', god: args.god ?? 'iris', text: args.label, label: 'On request'}); director.finish().then(settled); break
      case 'pantheon.set_scene_state': {
        const god = args.god ?? 'athena'
        if (args.state === 'live_sandbox') app.stop()
        if (args.state === 'gearing_up') app.gear(god)
        if (args.state === 'transition') app.offDuty('bench', god === 'genie' ? undefined : [god])
        if (args.state === 'freeze_frame_stills') app.demoHeavy(god, {}, 'Stills')
        if (args.state === 'victory_present') run('pantheon.play_victory_present', {label: 'Done', god})
      }
    }
    return {ok: true, tool}
  }

  function learned() {
    const {god} = lesson
    lesson = null; $('lesson').hidden = true
    unlocked.add(god); keep('unlocked', [...unlocked]); wearing = god; keep('wearing', god)
    sound.play('learn'); say(PANTHEON_ROSTER[god].mentorLesson.completionRewardText, 5)
    cast.on(god)?.feel(1); cast.on(god)?.act('cheer')
    soon(() => { if (director.mode === 'MENTOR_TEACH_ARRIVAL') { const a = cast.on(god); if (a) { a.busy = false; a.root.visible = false; fx.burst(a.pos.clone().add(V(0, 1.2, 0)), 90, SPELLS[PANTHEON_ROSTER[god].abilities[0].id][0], {force: 5}) } after() } }, 2600)
    slots(); book.refresh()
  }
  function save(blob, name) { const a = el('a', {href: URL.createObjectURL(blob), download: name}); a.click(); setTimeout(() => URL.revokeObjectURL(a.href), 20_000) }
  let gpu = null
  const app = {
    stage, unlocked, clips, settings, say, gods: GODS, get hive() { return hive }, get home() { return home }, get trip() { return trip }, get yard() { return yard }, 
    estimate: (id, detail) => estimateSec({id, detail}, yard.speed),
    set(k, v) {
      settings[k] = v
      keep('settings', settings)
      if (k === 'sound') sound.on = v
      if (k === 'calm') { eye.calm = v; if (hero) hero.city.calm = v }
      if (k === 'structuralMix' || k === 'fineSymbols') stage.post.setRealmAscii({[k]:v})
    },
    openAll() { GODS.forEach(g => unlocked.add(g)); keep('unlocked', GODS) },
    wear(god) { if (lesson) endLesson(); wearing = god; selected = 0; keep('wearing', god); slots(); sound.play('gear'); if (genie.root.visible) fx.ring(genie.pos, 3, SPELLS[loadout()[0].id][0], .8) },
    async teach(god) {
      app.calm(); if (matchMedia('(max-width:760px)').matches) book.hide()
      director.teach(god)
      const L = PANTHEON_ROSTER[god].mentorLesson, spell = spellById(L.practiceSpellId)
      lesson = {god, spell}; selected = 0; slots()
      const box = $('lesson')
      box.querySelector('h2').textContent = PANTHEON_ROSTER[god].name; box.querySelector('.says').textContent = `“${L.introDialogue}”`
      box.querySelector('.how').textContent = handsOn ? `Try it: ${gestureText(spell)}.` : `Try it: ${matchMedia('(pointer: coarse)').matches ? 'hold the spell below, drag to aim, let go' : 'press the left button in the world, aim, let go'}. Or say “${spell.chantKeywords[0]}”.`
      box.hidden = false
      await theatre.teach(god)
    },
    async gear(god) { app.calm(); director.gearUp(god); if (await theatre.gearUp(god)) after() },
    async fight(o) { app.calm(); const clip = bakeClip({...o, titan: o.foe === 'titan' ? o.titan : undefined, seed: Math.floor(Math.random() * 2 ** 31)}); if (matchMedia('(max-width:760px)').matches) book.hide(); if (await watch(clip)) { theatre.stop(); after() } },
    async replay(clip) { app.calm(); if (await watch(clip)) { theatre.stop(); after() } },
    async visit(titan, severity) { app.calm(); await theatre.visit(titan, severity) },
    async demoHeavy(god, o = {}, text = 'A film, being rendered') {
      app.calm()
      const id = 'demo' + Date.now()
      const job = await takeOn({id, text, demo: true, heavy: true}, {god, ...(o.foe ? {foe: o.foe, titan: o.foe === 'titan' ? o.titan : null, severity: o.severity} : {})})
      if (!job) return
      setTimeout(async () => { if (director.job?.id === id && await director.finish()) { theatre.stop(); after() } }, 12_000)
    },
    async offDuty(kind, ids = []) { app.calm(); const others = GODS.filter(g => g !== 'genie' && !ids.includes(g)), pair = [...ids]; while (pair.length < 2) pair.push(others.splice(Math.floor(Math.random() * others.length), 1)[0]); director.offDuty(pair, 60_000); if (await theatre.offDuty(pair, kind)) { theatre.stop(); after() } },
    saveClip(clip) { save(new Blob([JSON.stringify(clip)], {type: 'application/json'}), `${clip.god}-${clip.seed}.replay.json`) },
    async openClip(file) { try { if (file.size > 40_000) throw Error('Not a replay file'); const clip = readClip(await file.text()); await keepClip(clip); app.replay(clip) } catch (e) { say(e instanceof SyntaxError ? 'Not a replay file' : e.message) } },
    async film(clip) {
      const type = ['video/webm;codecs=vp9', 'video/webm'].find(t => globalThis.MediaRecorder?.isTypeSupported(t))
      if (!type) return say('This browser cannot record.')
      app.calm()
      const stream = canvas.captureStream(30), rec = new MediaRecorder(stream, {mimeType: type, videoBitsPerSecond: 9e6}), parts = []
      rec.ondataavailable = e => e.data.size && parts.push(e.data); rec.start(1000)
      let done = false
      try { done = await theatre.play(clip, {zone}) } finally { await new Promise(r => { rec.onstop = r; rec.stop() }); stream.getTracks().forEach(t => t.stop()) }
      if (done) { save(new Blob(parts, {type: 'video/webm'}), `${clip.god}-${clip.seed}.webm`); say('Filmed.'); theatre.stop(); after() }
    },
    async stills(clip) { app.calm(); const made = await theatre.stills(clip, zone); theatre.stop(); if (made) { await store.put('stills', clip.god, made).catch(() => {}); made.forEach((s, i) => save(s.blob, `${clip.god}-${i + 1}.webp`)); say('Four stills, saved.') } },
    async snapshot() { try { save(await stage.still(1920, 'image/png'), 'arena.png') } catch { /* no picture this time */ } },
    async forget(id) { const i = clips.findIndex(c => c.id === id); if (i >= 0) clips.splice(i, 1); await store.remove('clips', id) },
    order(id, o) { const made = yard.order(id, o); if (made.length && !busy()) say(o?.overnight ? 'Put on tonight’s list.' : `${PANTHEON_ROSTER[made[0].assignedGodId].name} starts on it. ${duration(made.at(-1).cumulativeEtaSec ?? yard.queue.getSnapshot().find(i => i.id === made.at(-1).id)?.cumulativeEtaSec)}.`); return made },
    visitBuild(b) { app.calm(); genie.place(b.spot.x - 1.5, b.spot.z + b.r + 2); genie.face(V(b.spot.x, 0, b.spot.z)); eye.yaw = .25; eye.far = 5 + b.r * 1.4; eye.follow(true) },
    async clearBuild(id) { if (await yard.clear(id)) lay(home) },
    goTo(name) { app.calm(); if (name === 'YARD') { stand({x: YARD.x + 9, z: YARD.z + 5, yaw: -2.3}); return } zone = name; keep('zone', name); director.setZone(name); stand(); say(ZONES[name].name, 1.6) },
    async jump(to) {                                              // null: home again
      app.calm()
      const next = to ?? {seed: home, name: 'your own world'}
      document.activeElement?.blur()
      journey = theatre.jump({arrive: async () => { trip = to ? next : null; lay(next.seed) }})
      director.jump({...next})
      const ok = await journey
      if (ok) { say(to ? `You are in ${next.name}.` : 'Home.', 4); after(); book.refresh() } else if ((trip?.seed ?? home) !== world.seed) lay(trip?.seed ?? home)
    },
    async newWorld() { app.calm(); const pele = await cast.call('pele'); pele.root.visible = true; pele.place(genie.pos.x + 2, genie.pos.z - 2, eye.yaw + Math.PI); pele.act('smash'); fx.cast('pele.caldera_forge', {from: pele.pos.clone(), at: pele.pos.clone().add(V(0, 0, -9))}); soon(() => { home = 1 + Math.floor(Math.random() * 999_999); keep('world', home); trip = null; stage.post.look.uFlash.value = 2.4; fx.clear(); lay(home); pele.root.visible = false; stand(); say(`World ${home}.`, 4); book.refresh() }, 1500) },
    reset() { if (lesson) endLesson(); theatre.stop(); fx.clear(); world.reset(); yard.reset(); after(); say('As it was.', 1.4) },
    /** Leave whatever is on, keep the world as it is. */
    calm() { timers.forEach(clearTimeout); timers = []; pending = bout = null; fsm.cancel(performance.now()); if (hero) app.heroCity(false); if (lesson) endLesson(); if (director.job) director.abandon(''); theatre.stop(); after() },
    stop(text) { app.calm(); sound.hush(); yard?.queue.stopAll(); app.setHands(false); app.setEar(false); app.set('rehearse', false); if (text) say(text, 1.6); book.refresh() },
    /** The city takes the stage: everything of the arena is put away, and comes back as it was. */
    heroCity(on) {
      if (on === !!hero) return
      if (on) {
        app.calm(); book.hide(); app.setHands(false); fx.clear(); genie.root.visible = false; yard.group.visible = false
        const city = createHeroCity({stage, titans, bytesOf, seed: (trip?.seed ?? home) + 11})
        city.enter(); city.calm = settings.calm
        hero = createHeroPanel({root: $('hero'), hero: city, say, sound: n => sound.play(n), leave: () => app.heroCity(false)})
        $('hero').hidden = false; canvas.focus({preventScroll: true})
      } else {
        const {city} = hero
        app.setHands(false); hero.close(); hero = null; city.dispose()
        genie.root.visible = true; yard.group.visible = !trip; stand()
      }
      document.body.classList.toggle('hero', on)
      book.refresh()
    },
    get inHero() { return !!hero },
    get handsOn() { return handsOn }, get earOn() { return ear.on },
    async setHands(v) {
      if (!v) { camera.stop(); handsOn = false; $('hand').hidden = true; return false }
      say('Opening the camera')
      const r = await camera.start(hero ? 'pose' : 'hand')
      handsOn = !!r.ok; $('hand').hidden = !handsOn
      say(handsOn ? hero ? 'Stand back until your hips are in the picture. Punch, and lean to slip.' : 'Show me your hands.' : `No camera: ${r.error ?? r.status}`)
      return handsOn
    },
    async setEar(v) {
      if (!v) { ear.stop(); return false }
      if (!hive.live) { say('Voice needs the Coordinator. Type the word instead.'); return false }
      try { if (!await ear.start(() => [...new Set([...loadout(), ...[...unlocked].flatMap(g => PANTHEON_ROSTER[g].abilities)].flatMap(s => s.chantKeywords))].slice(0, 80))) return false; say('Listening. The first word can take a minute to be understood.', 5); return true } catch (e) { ear.stop(); say('No microphone: ' + e.message); return false }
    },
    numbers() {
      const m = stage.memory(), w = world.stats()
      return [['Frames a second', stage.running ? stage.fps.toFixed(0) : '3D off'], ['Picture', `${canvas.width} × ${canvas.height}`], ['Loose stones', `${w.moving} of ${w.blocks}`], ['Textures, shapes', `${m.textures}, ${m.geometries}`],
        ['Graphics memory', gpu?.ok ? `${(gpu.used_mib / 1024).toFixed(1)} of ${(gpu.total_mib / 1024).toFixed(1)} GB` : hive.live ? 'unknown' : 'needs the Coordinator'], ['Workshop speed', yard?.speed ? `${(yard.speed / 1e6).toFixed(1)} M samples/s` : 'measuring'], ['Kept on this PC', store.persistent ? 'yes' : 'no, private window']]
    },
    run,
  }
  function endLesson() { lesson = null; $('lesson').hidden = true; slots() }
  $('lesson').querySelector('button').onclick = () => { app.calm() }
  function lay(seed) { fx.clear(); stage.dawn(seed); yard.group.visible = !trip; if (!trip) yard.relay(); yard.reset() }

  let handsOn = false
  const handView = $('hand').getContext('2d')
  const camera = createHandCamera({onFrame: f => { if (!hero && director.mode !== 'FREEZE_FRAME_COMBAT') fsm.update(f) }, onBody: (points, ms) => hero?.pose(points, ms), onPoints(hands) {
    handView.clearRect(0, 0, 160, 120); handView.fillStyle = fsm.active ? '#ffc27a' : '#6ff0da'
    for (const h of hands) for (const [x, y] of h) handView.fillRect(x * 160 - 1.5, y * 120 - 1.5, 3, 3)
  }})
  app.camera = camera
  const ear = createEar({health: signal => hive.speechHealth(signal), send: (b, signal) => hive.chant(b, signal),
    onWords: heard, onStop: () => app.stop('Stopped'), onError: e => say('Voice: ' + e.message)})
  const book = createBook({root: $('grimoire'), tabs: document.querySelector('[role=tablist]'), page: $('page'), app})
  let yardWas = '', touched = performance.now()        // before the yard: a queue kept from last time speaks up while it is still being made
  yard = await createYard({stage, store, fx, workerSource: forgeWorkerSource, say, onQueue(items) {
    const list = items.filter(i => ['QUEUED', 'BUILDING'].includes(i.status)), now = list.find(i => i.status === 'BUILDING')
    $('works').hidden = !now
    if (now) $('works').replaceChildren(el('p', {}, now.name), el('progress', {max: 1, value: now.progress}), el('small', {}, `${duration(now.cumulativeEtaSec)} left${list.length > 1 ? `, ${list.length - 1} more after it` : ''}`))
    if (book.open && book.page === 'build' && items.map(i => i.id + i.status).join() !== yardWas) book.refresh()
    yardWas = items.map(i => i.id + i.status).join()
  }, async onDone(item, result) {
    book.refresh()
    if (busy() || hero || trip || lesson) return say(`${item.name} is ready in the yard.`)
    if (performance.now() - touched > 45_000 || eye.busy) return
    const mesh = result.heights ? null : await yard.copy(item.id)
    director.battle({id: item.id, god: item.assignedGodId, text: item.name, mesh, label: 'Made here'}); const ok = await director.finish(); mesh?.geometry.dispose(); mesh?.material.dispose(); settled(ok)
  }})

  // ---- the player's hands on keys, mouse and glass
  const keys = new Set(), walk = {x: 0, y: 0}
  const typing = () => /^(INPUT|SELECT|TEXTAREA)$/.test(document.activeElement?.tagName ?? '') && !['checkbox','range'].includes(document.activeElement.type)
  for (const n of ['pointerdown', 'pointermove', 'keydown', 'wheel']) addEventListener(n, () => { touched = performance.now(); sound.wake(); if (rehearsing) { rehearsing = false; theatre.stop(); after() } }, {passive: true, capture: true})
  addEventListener('keydown', e => {
    if (e.key === 'Escape') { if (helper.ring.open) helper.ring.close(true); else if (book.open && !typing()) { book.hide(); $('genie').focus({preventScroll: true}) } else halt(); return }
    if (typing() || e.ctrlKey || e.metaKey || e.altKey) return
    const k = e.key.toLowerCase()
    if (k === ' ' && document.activeElement?.closest('button,input,select,a')) return   // Space belongs to the control that has the focus
    if (hero?.key(e, true)) return
    keys.add(k)
    if (e.repeat) return
    if (k === 'r') app.reset()
    if (k === 'g') { helper.ring.close(); toggleBook() }
    if (k === 'm') { keys.clear(); helper.ring.open ? helper.ring.close(true) : helper.openRing() }
    if (k === 'p') {
      const cur = stage.post.getRealmAscii()
      stage.post.setRealmAscii({enabled: !cur.enabled})
      say(!cur.enabled ? 'High-contrast 6×9 ASCII enabled.' : 'Engraved press mode enabled.', 2000)
    }
    if (/^[1-6]$/.test(k) && loadout()[+k - 1]) select(+k - 1)
    if (k === ' ') { e.preventDefault(); castAt(loadout()[selected].id) }
  })
  addEventListener('keyup', e => { keys.delete(e.key.toLowerCase()); hero?.key(e, false) })
  addEventListener('blur', () => { keys.clear(); hero?.release(); fsm.cancel(performance.now()) })
  function halt() { app.stop('Stopped'); if (hive.live) hive.stop().catch(e => say('HIVE did not hear Stop: ' + e.message)) }
  const toggleBook = () => { book.open ? book.hide() : book.show(); if (book.open) $('page').focus({preventScroll: true}) }
  $('who').onclick = () => book.show('gods')

  // ---- the Genie who is the menu; the hero called Genie is another one
  const turn = page => () => { if (hero) app.heroCity(false); book.show(page); $('page').focus({preventScroll: true}) }
  const helper = createGenie({place: 'arena',
    onWorldStyle: style => stage.post.setLook({id: style?.id ?? 'ascii', amt: 1, calm: settings.calm}), lean: stage.lean, spot: {side: 'left', k: .28}, still: () => settings.calm, busy: () => theatre.fighting || !!hero || !!lesson,
    size: () => { const m = Math.min(innerWidth, innerHeight); return Math.min(140, Math.max(84, m * .17)) },
    menu: {title: 'Arcane Arena', live: !!readCoordinatorMeta(), stop: halt, own: () => [
      {id: 'gods', label: 'Spell book', hint: 'Gods, spells, lessons', quip: 'I can read. Mostly the pictures.', run: turn('gods')},
      {id: 'fights', label: 'Fights', hint: 'Set one up, play one back', quip: 'I will do the commentary.', run: turn('fights')},
      {id: 'build', label: 'Workshop', hint: 'What Golem can build', quip: 'I will hold the hammer. Emotionally.', run: turn('build')},
      {id: 'places', label: 'Places', hint: 'Where you stand', items: () => [
        ...Object.entries(ZONES).map(([k, z]) => ({id: 'zone-' + k, label: z.name, on: !hero && k === zone, run: () => app.goTo(k)})), {id: 'zone-YARD', label: 'Building yard', run: () => app.goTo('YARD')},
        {id: 'worlds', label: 'Other worlds', hint: 'Jump, or make a new one', run: turn('places')}]},
      {id: 'city', label: hero ? 'Leave Hero City' : 'Hero City', hint: 'The endless city', quip: 'Capes on!', run: () => app.heroCity(!hero)},
      {id: 'set', label: 'Arena settings', hint: 'Sound, camera, voice', run: turn('set')},
      {id: 'reset', label: 'Reset', key: 'R', hint: 'Every brick back in its place', quip: 'We were never here.', off: hero ? 'Not in Hero City.' : undefined, run: () => app.reset()}]},
    onPoke(page) { helper.react('poke'); page ? turn(page)() : helper.openRing() },
    onRing(on) { clock.still = on; keys.clear(); if (on) { book.hide(); fsm.cancel(performance.now()) } }})
  const fingers = new Map()
  let turning = null, casting = false, pinch = 0
  const at = e => ({x: e.clientX / innerWidth, y: e.clientY / innerHeight})
  canvas.addEventListener('contextmenu', e => e.preventDefault())
  canvas.addEventListener('pointerdown', e => {
    canvas.focus({preventScroll: true}); canvas.setPointerCapture(e.pointerId); fingers.set(e.pointerId, e)
    if (hero?.pointer('down', e)) return
    if (hero || e.pointerType !== 'mouse' || e.button !== 0) { turning = {x: e.clientX, y: e.clientY}; if (fingers.size === 2) { const [a, b] = [...fingers.values()]; pinch = Math.hypot(a.clientX - b.clientX, a.clientY - b.clientY) } }
    else if (!eye.busy || lesson) { casting = true; fsm.press(loadout()[selected].id, performance.now(), at(e)) }
  })
  canvas.addEventListener('pointermove', e => {
    if (fingers.has(e.pointerId)) fingers.set(e.pointerId, e)
    if (hero?.pointer('move', e)) return
    if (casting) return fsm.steer(at(e), performance.now())
    if (!turning) return
    if (fingers.size === 2) { const [a, b] = [...fingers.values()], d = Math.hypot(a.clientX - b.clientX, a.clientY - b.clientY); if (pinch) eye.zoom(pinch / d); pinch = d; return }
    const dx = (e.clientX - turning.x) * .006, dy = (e.clientY - turning.y) * .004
    if (hero) { hero.look(dx, dy) } else eye.turn(dx, dy)
    turning = {x: e.clientX, y: e.clientY}
  })
  const lift = e => { fingers.delete(e.pointerId); hero?.pointer('up', e); if (casting) { casting = false; e.type === 'pointercancel' ? fsm.cancel(performance.now()) : fsm.letGo(performance.now(), at(e)) } if (!fingers.size) turning = null; else { const f = [...fingers.values()][0]; turning = {x: f.clientX, y: f.clientY} } }
  canvas.addEventListener('pointerup', lift); canvas.addEventListener('pointercancel', lift)
  canvas.addEventListener('wheel', e => { e.preventDefault(); if (!hero) eye.zoom(Math.exp(e.deltaY * .001)) }, {passive: false})
  if (matchMedia('(pointer: coarse)').matches) {
    const s = $('stick'), knob = s.firstElementChild, move = e => { const r = s.getBoundingClientRect(), x = (e.clientX - r.x) / r.width * 2 - 1, y = (e.clientY - r.y) / r.height * 2 - 1, l = Math.max(1, Math.hypot(x, y)); walk.x = x / l; walk.y = y / l; knob.style.translate = `${walk.x * 32}px ${walk.y * 32}px` }
    s.hidden = false
    s.addEventListener('pointerdown', e => { s.setPointerCapture(e.pointerId); move(e) }); s.addEventListener('pointermove', e => { if (s.hasPointerCapture(e.pointerId)) move(e) })
    const off = () => { walk.x = walk.y = 0; knob.style.translate = '' }
    s.addEventListener('pointerup', off); s.addEventListener('pointercancel', off)
  }

  // ---- every frame
  let rehearsing = false, quiet = false
  function steer(real) {
    let x = walk.x + (keys.has('d') || keys.has('arrowright') ? 1 : 0) - (keys.has('a') || keys.has('arrowleft') ? 1 : 0), y = walk.y + (keys.has('s') || keys.has('arrowdown') ? 1 : 0) - (keys.has('w') || keys.has('arrowup') ? 1 : 0)
    if (keys.has('q')) eye.turn(real * -1.6, 0)
    if (keys.has('e')) eye.turn(real * 1.6, 0)
    return {x, y}
  }
  function frame(dt, real) {
    if (!ready) return
    if (slowFor !== Infinity && slowFor > 0) { slowFor -= real; if (slowFor <= 0) clock.want = 1 }
    const {x, y} = steer(real), l = Math.hypot(x, y)
    if (hero) { hero.input.move.x = x; hero.input.move.y = -y; hero.update(dt, real); world.update(dt, hero.focus); return }
    if (l > .15 && !eye.busy && !fsm.active) {
      if (morph.form) theatre.fold(null)
      const s = Math.sin(eye.yaw), c = Math.cos(eye.yaw), wx = (x * c + y * s) / l, wz = (y * c - x * s) / l, v = (keys.has('shift') ? 7.5 : 4) * Math.min(1, l)
      genie.look = null
      genie.go(Math.max(-112, Math.min(112, genie.pos.x + wx * 2)), Math.max(-112, Math.min(112, genie.pos.z + wz * 2)), v)
    } else if (genie.goal && !eye.busy) { genie.goal = null }
    if (quiet !== (eye.busy && !lesson)) document.body.classList.toggle('quiet', quiet = eye.busy && !lesson)
    theatre.update(dt); cast.update(dt); morph.update(dt); yard.update(dt)
    eye.target.lerp(genie.pos, 1 - Math.exp(-real * 12)); eye.update(real)
    fx.update(dt, real); world.update(dt, eye.busy ? stage.camera.position.clone().lerp(genie.pos, .6) : genie.pos)
    world.tread([...cast.all().filter(a => a.root.visible).map(a => ({x: a.pos.x, z: a.pos.z, r: 1.1})), ...(cast.foe ? [{x: cast.foe.pos.x, z: cast.foe.pos.z, r: 1}] : []), ...(theatre.titan ? [{x: theatre.titan.root.position.x, z: theatre.titan.root.position.z, r: theatre.titan.tall * .3}] : [])].slice(0, 4))
    if (settings.rehearse && !rehearsing && !busy() && !lesson && !eye.busy && real && performance.now() - touched > 60_000 && !document.hidden) { rehearsing = true; const clip = nextRehearsal(clips.map(c => c.clip), Date.now() >>> 0); say(`Rehearsal: ${PANTHEON_ROSTER[clip.god].name}`); theatre.play(clip, {zone}).then(async ok => { if (ok) { await keepClip(clip); world.reset(); theatre.stop(); after() } touched = performance.now() - 45_000; rehearsing = false }) }
  }
  setInterval(async () => { if (hive.live && !document.hidden) gpu = await hive.gpu().catch(() => null) }, 5000)

  addEventListener('pagehide', e => { app.setEar(false); if (!e.persisted) { yard.dispose(); hive.close(); app.setHands(false) } })

  slots(); truth()
  ready = true
  stage.start()
  // A page script or an MCP host in this page may call the same six tools.
  Object.defineProperty(window, 'pantheon', {value: Object.freeze({call: run, tools: Object.freeze(['set_scene_state', 'play_victory_present', 'queue_world_build', 'genie_morph', 'cast_spell', 'reset_arena'].map(t => 'pantheon.' + t))})})
  if (location.hash === '#dev') window.dev = {helper, spells: Object.keys(SPELLS), app, stage, theatre, cast, fx, eye, morph, director, world, fsm, bakeClip, genie, titans, heard, get yard() { return yard }, job: onJob}
  $('cover').classList.add('gone'); setTimeout(() => { $('cover').hidden = true }, 1000)
  window.ready = true
  setTimeout(() => helper.talk('hello'), 7000)
  if (!recall('met', false)) { keep('met', true); say(matchMedia('(pointer: coarse)').matches ? 'Drag a spell to aim it, let go to cast. Slide to look round.' : 'Left mouse casts. Right mouse looks. W A S D walks.', 6) }
}
main().catch(e => { console.error(e); $('cover').hidden = false; $('cover').classList.remove('gone'); $('cover-line').textContent = 'The arena could not open: ' + e.message; window.failed = true })
