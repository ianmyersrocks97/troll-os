// The scenes themselves: arming, fights played from a clip, the four stills, victory and the gift, evenings off, lessons, the long jump.
// director.mjs decides which scene is on; this file makes the actors do it. Every scene checks its ticket, so a stopped one stops at once.
import * as THREE from 'spatial-three'
import {PANTHEON_ROSTER} from './roster.mjs'
import {SPELLS} from './spell-fx.mjs'
import {samplePose, MOVES} from './brawler.mjs'
import {BESIDE} from './genie-morph.mjs'
import {TITANS} from './clips.mjs'
import {TINTS} from './titan.mjs'

const V = (x = 0, y = 0, z = 0) => new THREE.Vector3(x, y, z), UP = V(0, 1, 0)
// Where a fight stands: the god, and how far off the giant waits.
export const RINGS = Object.freeze({CITY_PLAZA: {x: -62, z: 13, yaw: Math.PI, gap: 24}, TOWNIE_MEADOW: {x: 33, z: 9, yaw: Math.PI + .25, gap: 25}})
// Fists need open ground all round for the camera.
const MATS = {CITY_PLAZA: {x: -52, z: 1, yaw: Math.PI}, TOWNIE_MEADOW: {x: 33, z: 27, yaw: Math.PI}}
const HITS = {jab: .42, cross: .48, hook: .5, uppercut: .55, elbow: .5, kick: .48, sweep: .6, lunge: .52}
const STILL_BEATS = [['guard', .5, 0], ['cast', .5, .28], ['stagger', .6, .75], ['cast', .56, .5]]

export function createTheatre({stage, cast, titans, fx, eye, morph, say, sound, away = () => false}) {
  const {world, clock, post} = stage, ground = world.ground
  let ticket = 0, titan = null, fight = null, gift = null
  const waits = []
  const Stopped = class extends Error {}
  const begin = () => { ticket++; for (const w of waits.splice(0)) w.fail(new Stopped()); return ticket }
  const wait = secs => new Promise((done, fail) => waits.push({at: clock.time + secs, done, fail}))
  const guard = mine => { if (mine !== ticket) throw new Stopped() }
  /** Runs a scene; being replaced by another scene is not a failure. */
  const scene = f => async (...args) => { const mine = begin(); try { return await f(mine, ...args) } catch (e) { if (!(e instanceof Stopped)) throw e; return false } }
  const forward = b => V(Math.sin(b.yaw), 0, Math.cos(b.yaw)), sideOf = d => V(-d.z, 0, d.x)

  function clearFoes() { titan?.dispose(); titan = null; cast.foe?.dispose(); fight = null }
  function clearGift() { gift?.removeFromParent(); gift?.traverse(o => { if (o.userData.mine) { o.geometry?.dispose(); o.material?.map?.dispose(); o.material?.dispose() } }); gift = null }
  function leave(except = []) { for (const a of cast.all()) if (!except.includes(a.id)) { a.busy = false; a.stance = null; a.task = null; if (a.id !== 'genie') a.root.visible = false } }
  async function enter(id, mine) { const a = await cast.call(id); guard(mine); a.busy = true; a.armed = true; a.task = null; a.stance = null; a.look = null; a.root.visible = true; return a }
  const genie = () => cast.on('genie')
  function fold(form, x, z) {                                    // Genie becomes a tool at a place, or himself again
    const g = genie()
    if (!g) return
    if (form) {
      if (x === undefined) { x = g.pos.x; z = g.pos.z }
      morph.root.position.set(x, ground(x, z), z); morph.root.rotation.y = g.yaw
      if (morph.form !== form) morph.become(form)
      g.root.visible = false; g.place(x, z)
    } else if (morph.form) { morph.become(null); setTimeout(() => { if (!morph.form && genie() && !away()) genie().root.visible = true }, 650) }
  }

  // ---- shots
  const over = (a, b, side = 1) => (t, e, l) => { const d = V().subVectors(b, a).setY(0).normalize(), r = sideOf(d); e.copy(a).addScaledVector(d, -6.2).addScaledVector(r, side * (3.1 + t * .12)); e.y += 1.9; l.copy(a).lerp(b, .42); l.y = a.y + 4.2; return 58 }
  const wide = (a, b, side = 1) => (t, e, l) => { const d = V().subVectors(b, a).setY(0).normalize(), r = sideOf(d), m = a.clone().lerp(b, .5), w = a.distanceTo(b); e.copy(m).addScaledVector(r, side * w * .92).addScaledVector(d, (t - 2) * -.5); e.y = a.y + w * .2; l.copy(m); l.y = a.y + w * .24; return 52 }
  const hero = (a, side = 1) => (t, e, l) => { const f = forward(a), r = sideOf(f), h = a.head(V()); e.copy(a.pos).addScaledVector(f, 2.7 - t * .06).addScaledVector(r, side * 1.05); e.y = a.pos.y + .75; l.copy(h); l.y -= .28; return 46 }
  const ringside = (a, b) => (t, e, l) => { const m = a.pos.clone().add(b.pos).multiplyScalar(.5), q = Math.atan2(b.pos.x - a.pos.x, b.pos.z - a.pos.z) + 1.35 + Math.sin(t * .32) * .75, d = 4.1 + a.pos.distanceTo(b.pos) * .35; e.set(m.x + Math.sin(q) * d, m.y + 1.25 + Math.sin(t * .5) * .25, m.z + Math.cos(q) * d); l.copy(m); l.y += 1.12; return 44 }
  const close = (a, side = 1, far = 1.35) => (t, e, l) => { const f = forward(a), r = sideOf(f), h = a.head(V()); e.copy(h).addScaledVector(f, far + Math.sin(t * .4) * .06).addScaledVector(r, side * .42); e.y += .06; l.copy(h); l.y += .02; return 34 }

  // ---- the giant
  const chest = () => titan.root.position.clone().add(V(0, titan.tall * .52, 0))
  function moveTitan(dt) {
    const n = titan.now, m = titan.moves
    n.step += dt * 1.9; n.walk += ((m.walk ?? .35) - n.walk) * dt * 3
    n.hurt *= Math.exp(-dt * 2.3)
    if (m.rise !== undefined) { m.rise += dt / 1.7; n.grow = Math.min(1, 1 - (1 - Math.min(1, m.rise)) ** 3); if (m.rise >= 1) delete m.rise }
    if (m.slam !== undefined) {
      const was = m.slam
      m.slam += dt
      const t = m.slam
      n.raise = t < .5 ? Math.sin(t / .5 * Math.PI / 2) : Math.max(0, 1 - (t - .5) / .1); n.slam = t < .5 ? 0 : t < .62 ? (t - .5) / .12 : Math.max(0, 1 - (t - .95) / .8)
      if (was < .62 && t >= .62) m.land?.()
      if (t > 1.8) { delete m.slam; n.raise = n.slam = 0 }
    }
    if (m.back > 0) { const d = Math.min(m.back, dt * 5); m.back -= d; titan.root.position.addScaledVector(V(Math.sin(titan.root.rotation.y), 0, Math.cos(titan.root.rotation.y)), -d) }
    if (m.fall !== undefined) { m.fall += dt / 2.6; n.shatter = Math.min(1, m.fall); n.slam = Math.min(.7, m.fall * 1.4); if (Math.random() < dt * 26) fx.burst(chest().add(V((Math.random() - .5) * 7, (Math.random() - .5) * 9, (Math.random() - .5) * 5)), 22, TINTS[titan.severity], {force: 7, life: 1.8, size: .6}) }
    if (m.bound !== undefined) { m.bound = Math.min(1, m.bound + dt / 1.4); n.bind = m.bound; n.slam = m.bound * .55; n.raise = 0; m.walk = 0; n.grow = 1 - m.bound * .28 }
    titan.update(ground)
  }

  // Bout after bout on one spot would dig a pit: the ground closes under the ring first.
  const level = (...spots) => { for (const p of spots) world.mend(p.x, p.z, 11) }
  /** Play a clip. onBeat(beat) hears each one; resolves true when the last beat has passed. */
  async function stageFight(mine, clip, {zone = 'TOWNIE_MEADOW', seated = false} = {}) {
    await stage.back; guard(mine)                                // no picture can be taken while the card is away
    clearFoes(); clearGift(); fx.clear(); leave(['genie', clip.god])
    const ring = (clip.foe === 'titan' ? RINGS : MATS)[zone], god = await enter(clip.god, mine)
    god.place(ring.x, ring.z, ring.yaw); god.feel(2)
    const f = forward(god), r = sideOf(f), foeAt = god.pos.clone().addScaledVector(f, clip.foe === 'titan' ? ring.gap : 2.1)
    if (clip.foe === 'titan') {
      const t = await titans.summon(clip.titan, clip.severity)
      if (mine !== ticket) { t.dispose(); throw new Stopped() }
      titan = t; stage.scene.add(t.blob); t.moves = {}; t.now.grow = 0
      t.root.position.set(foeAt.x, 0, foeAt.z); t.root.rotation.y = god.yaw + Math.PI; t.update(ground)
      if (clip.god !== 'genie') fold(BESIDE[clip.god], god.pos.x + r.x * 2.6 - f.x * 1.2, god.pos.z + r.z * 2.6 - f.z * 1.2)
    } else {
      const a = cast.adversary(TINTS[clip.severity] === TINTS.warning ? '#48e6ff' : TINTS[clip.severity])
      a.place(foeAt.x, foeAt.z, god.yaw + Math.PI)
      if (clip.god !== 'genie') fold(BESIDE[clip.god], god.pos.x - f.x * 7.5 + r.x * 2, god.pos.z - f.z * 7.5 + r.z * 2)
    }
    level(god.pos, foeAt)
    if (!seated) eye.show(clip.foe === 'titan' ? over(god.pos, titan.root.position) : ringside(god, cast.foe), {now: true})
    return {clip, god, ring, f, r}
  }
  const play = scene(async (mine, clip, opts = {}) => {
    const set = await stageFight(mine, clip, opts)
    return new Promise((done, fail) => {
      fight = {...set, t: 0, i: 0, close: clip.foe !== 'titan', onBeat: opts.onBeat, hold: opts.hold, done, spells: 0}
      waits.push({at: Infinity, done, fail})
    })
  })
  function beat(b) {
    const {god, clip, f, r} = fight, foe = cast.foe
    fight.onBeat?.(b)
    if (clip.foe === 'titan') {
      if (b.do === 'rise') { titan.moves.rise = 0; eye.shake(.5); fx.ring(titan.root.position, 13, TINTS[clip.severity], 1.4, {height: 5}); sound?.('rise'); say?.(`${titan.name} rises`) }
      if (b.do === 'ready') { god.act('gear', {rate: 1.7}).then(() => { if (fight) god.stance = 'ready' }) }
      if (b.do === 'cast') {
        const [, , move] = SPELLS[b.spell]
        fight.spells++
        god.face(titan.root.position); god.act(move, {travel: false})
        eye.show(b.finisher ? hero(god, 1) : fight.spells % 2 ? over(god.pos, titan.root.position, fight.spells % 4 < 2 ? 1 : -1) : wide(god.pos, titan.root.position, fight.spells % 4 ? 1 : -1), {now: true, speed: 5})
        const send = () => { if (!fight) return; const p = titan.root.position; fx.cast(b.spell, {from: god.hands(V()).addScaledVector(f, .6), at: V(p.x, ground(p.x, p.z) + 1.6, p.z), power: b.finisher ? 1.5 : 1}); sound?.('cast') }
        fight.later.push([fight.t + MOVES[move][0] * .5, send])
        if (b.finisher) { clock.want = .3; fight.later.push([fight.t + .5, () => { clock.want = 1; eye.show(wide(god.pos, titan.root.position, 1), {now: true, speed: 3}) }]) }
        say?.(spellName(b.spell))
      }
      if (b.do === 'stagger') { titan.now.hurt = 1; titan.moves.back = 1.6; sound?.('hit') }
      if (b.do === 'slam') { titan.now.side = b.side; titan.moves.slam = 0; const p = god.pos.clone(); titan.moves.land = () => { const at = p.clone().add(V(0, .6, 0)); fx.hit(at, 6.5, 12); fx.ring(at, 12, '#ffd9b0', .8, {height: 3}); fx.burst(at, 90, '#cbb8a8', {force: 13, fall: 16}); world.crater(at.x, at.z, 4, 1); eye.shake(.9); sound?.('slam') }; eye.show(wide(god.pos, titan.root.position, b.side), {now: true, speed: 5}) }
      if (b.do === 'dodge') { god.act('dodge', {travel: false}); fight.slide = {left: 5.4, dir: r.clone().multiplyScalar(b.side)} }
      if (b.do === 'fall') { titan.now.hurt = 1; titan.moves.fall = 0; titan.moves.walk = 0; eye.shake(.8); sound?.('fall') }
      if (b.do === 'bound') { titan.moves.bound = 0; fx.cast('cerberus.three_head_lock', {from: god.hands(V()), at: titan.root.position.clone()}) }
    } else {
      const who = b.who === 'god' ? god : foe, other = b.who === 'god' ? foe : god
      if (b.do === 'arrive') { foe.lift = 16; foe.drop = true; foe.act('arrive', {rate: .9}); sound?.('rise') }
      else if (b.do === 'guard') { god.stance = 'guard' }
      else if (HITS[b.do]) {
        who.act(b.do, {travel: false})
        fight.later.push([fight.t + MOVES[b.do][0] * HITS[b.do], () => {
          const p = b.do === 'kick' || b.do === 'sweep' ? who.pos.clone().lerp(other.pos, .62).add(V(0, b.do === 'kick' ? 1.35 : .35, 0)) : who.hand(V()).lerp(other.pos.clone().add(V(0, 1.4, 0)), .3)
          fx.burst(p, 26, b.who === 'god' ? SPELLS[PANTHEON_ROSTER[clip.god].abilities[0].id][0] : '#7deaff', {force: 6, life: .5, size: .2}); fx.flash(p, '#fff1d0', 26); eye.shake(.32); clock.scale = .06; sound?.('hit')
        }])
      } else if (b.do === 'throw') { god.act('throw', {travel: false}); eye.show(wide(god.pos, foe.pos.clone().addScaledVector(f, 5), 1), {speed: 3}) }
      else if (b.do === 'thrown') { fight.close = false; foe.stance = null; foe.act('thrown').then(() => { if (cast.foe === foe) { foe.stance = null; fx.burst(foe.pos.clone().add(V(0, .6, 0)), 160, '#48e6ff', {force: 9, life: 1.6}); fx.cast('hermes.wind_blade', {from: god.hands(V()), at: foe.pos.clone().add(V(0, .6, 0)), power: .8}); foe.fading = 1 } }); fight.later.push([fight.t + .75, () => { fx.hit(foe.pos.clone().add(V(0, .5, 0)), 4, 13); fx.ring(foe.pos, 8, '#48e6ff', .8); world.crater(foe.pos.x, foe.pos.z, 2.6, .8); eye.shake(.8); sound?.('slam') }]) }
      else if (b.do === 'bound') { fight.close = false; foe.stance = 'bound'; fx.cast('cerberus.three_head_lock', {from: god.hands(V()), at: foe.pos.clone()}) }
      else if (MOVES[b.do]) who.act(b.do, {travel: b.do === 'reel'})
    }
  }
  const spellName = id => Object.values(PANTHEON_ROSTER).flatMap(g => g.abilities).find(a => a.id === id)?.name ?? id
  function runFight(dt) {
    fight.t += dt
    if (fight.hold && !fight.hold()) {                           // the job is done: on to the last blow
      fight.hold = null
      const last = fight.clip.beats.findIndex(b => b.finisher || b.do === 'throw')
      if (last > fight.i) { fight.i = last; fight.t = fight.clip.beats[last].t; fight.later = [] }
    }
    fight.later ??= []
    while (fight.i < fight.clip.beats.length && fight.clip.beats[fight.i].t <= fight.t) {
      const b = fight.clip.beats[fight.i]
      // A real job that is still running: nobody wins yet, the bout goes round again.
      if ((b.finisher || b.do === 'throw') && fight.hold?.()) { fight.i = fight.clip.beats.findIndex(x => x.do === 'cast' || x.t > 1.5); fight.t = fight.clip.beats[fight.i].t; fight.later = []; level(fight.god.pos, titan?.root.position ?? cast.foe.pos); continue }
      fight.i++
      if (b.do === 'end') { const f = fight; fight = null; f.god.stance = null; f.onBeat?.(b); clock.want = 1; const w = waits.findIndex(w => w.done === f.done); if (w >= 0) waits.splice(w, 1); f.done(true); return }
      beat(b)
      if (!fight) return
    }
    fight.later = fight.later.filter(([t, act]) => { if (t > fight.t) return true; act(); return false })
    const {god} = fight, foe = cast.foe
    if (fight.slide?.left > 0) { const d = Math.min(fight.slide.left, dt * 11); fight.slide.left -= d; god.pos.addScaledVector(fight.slide.dir, d) }
    if (foe) {
      if (foe.drop) { foe.lift = Math.max(0, foe.lift - dt * 42); if (foe.lift === 0) { foe.drop = false; fx.hit(foe.pos.clone(), 3, 0); fx.ring(foe.pos, 6, '#48e6ff', .7); world.crater(foe.pos.x, foe.pos.z, 1.8, .4) } }
      if (foe.fading) { foe.fading = Math.max(.001, foe.fading - dt * 1.2); foe.a.fade(foe.fading) }
      if (fight.close) {                                         // they keep to arm's length whatever the footwork
        const d = V().subVectors(foe.pos, god.pos).setY(0), gap = d.length(), fix = (gap - 1.22) * .5 * (1 - Math.exp(-dt * 9))
        d.normalize(); god.pos.addScaledVector(d, fix); foe.pos.addScaledVector(d, -fix)
        const q = dt * .16; for (const b of [god, foe]) b.pos.addScaledVector(sideOf(d), b === god ? q : -q)
        god.face(foe.pos); foe.face(god.pos)
      }
    }
  }

  // ---- the other scenes
  const gearUp = scene(async (mine, id) => {
    clearFoes(); clearGift(); fx.clear(); leave(['genie', id])
    const god = await enter(id, mine), g = genie(), base = g ? g.pos : V(24, 0, 6)
    god.place(base.x + 3, base.z - 2, eye.yaw); god.feel(8)
    fold(BESIDE[id], base.x + 1.2, base.z - 2.6)
    eye.show((t, e, l) => { const a = god.yaw + 1.1 - t * .5; e.set(god.pos.x + Math.sin(a) * 3.6, god.pos.y + .7 + t * .22, god.pos.z + Math.cos(a) * 3.6); l.copy(god.pos); l.y += 1.05; return 44 }, {now: true})
    const [c, s] = SPELLS[PANTHEON_ROSTER[id].abilities[0].id]
    god.act('gear', {rate: .75})
    for (let i = 0; i < 9; i++) {                                // armour of light, plate by plate
      const h = [.3, .6, 1, 1.3, 1.6, 1.3, 1, .6, .3][i], p = god.pos.clone().add(V(0, h, 0))
      fx.ring(god.pos, 2.4, i % 2 ? s : c, .7, {shrink: true, height: .5 + h}); fx.burst(p, 22, c, {force: 2.4, fall: -1.5, life: .9, size: .18, spread: 2}); sound?.('gear')
      await wait(.36); guard(mine)
    }
    god.feel(10); god.stance = 'ready'
    await wait(.7); guard(mine)
    god.stance = null
    return true
  })
  /** gift3d: a mesh to hand over (a finished build), else a lit card with the label. */
  const present = scene(async (mine, {god: id, label, gift3d, line}) => {
    clearFoes(); clearGift(); leave(['genie', id])
    const god = await enter(id, mine)
    fold(null)
    god.stance = null; god.look = null; god.feel(7)
    // Turn to where the light is good and the ground is open.
    god.yaw = Math.PI * .92
    const f = forward(god)
    eye.show((t, e, l) => { e.copy(god.pos).addScaledVector(f, 4 - Math.min(1.3, t * .45)).addScaledVector(sideOf(f), .8); e.y += 1.5; l.copy(god.pos); l.y += 1.35; return 42 }, {now: true})
    god.act('cheer'); fx.ring(god.pos, 9, '#ffd98a', 1.3, {height: 3}); sound?.('win')
    await wait(1.15); guard(mine)
    gift = new THREE.Group(); stage.scene.add(gift)
    if (gift3d) { const b = new THREE.Box3().setFromObject(gift3d), size = b.getSize(V()), k = .85 / Math.max(size.x, size.y, size.z); gift3d.scale.setScalar(k); gift3d.position.set(0, -size.y * k / 2, 0); gift.add(gift3d) }
    else gift.add(card(label))
    const palms = V()
    gift.userData.tick = dt => { god.hands(palms); gift.position.lerp(palms.addScaledVector(f, .25).add(V(0, -.02, 0)), .25); gift.rotation.y = gift3d ? gift.rotation.y + dt * .7 : god.yaw + Math.sin(clock.time) * .12 }
    god.hands(gift.position); gift.scale.setScalar(.01)
    god.act('present', {rate: .8}); fx.burst(gift.position, 60, '#ffd98a', {force: 3, fall: -1})
    god.feel(5)
    say?.(line ?? `${PANTHEON_ROSTER[id].name}: “It is yours.”`, 5)
    eye.show(close(god, .9, 1.9), {speed: 1.8})
    for (let i = 0; i < 20; i++) { gift.scale.setScalar(Math.min(1, (i + 1) / 14)); await wait(.02); guard(mine) }
    god.stance = null
    await wait(2.6); guard(mine)
    god.feel(1); clearGift(); fx.burst(god.hands(V()).add(V(0, .2, 0)), 24, '#ffd98a', {force: 4, size: .2})
    await wait(.6); guard(mine)
    eye.follow()
    return true
  })
  function card(label) {
    const c = document.createElement('canvas'), g = c.getContext('2d')
    c.width = 512; c.height = 640
    const grad = g.createLinearGradient(0, 0, 0, 640); grad.addColorStop(0, '#fff3d6'); grad.addColorStop(1, '#f0cf94')
    g.fillStyle = grad; g.fillRect(0, 0, 512, 640); g.strokeStyle = '#7a4a8a'; g.lineWidth = 8; g.strokeRect(22, 22, 468, 596)
    g.fillStyle = '#40264f'; g.font = '700 40px Glyph, monospace'; g.textAlign = 'center'
    const words = String(label).split(/\s+/), lines = ['']
    for (const w of words) { const next = (lines.at(-1) + ' ' + w).trim(); if (g.measureText(next).width > 420) lines.push(w); else lines[lines.length - 1] = next }
    lines.slice(0, 7).forEach((l, i, all) => g.fillText(l, 256, 330 + (i - (all.length - 1) / 2) * 56, 430))
    g.font = '700 30px Glyph, monospace'; g.fillText('* DONE *', 256, 96); g.fillText('Troll OS', 256, 582)
    const map = new THREE.CanvasTexture(c); map.colorSpace = THREE.SRGBColorSpace; map.anisotropy = 4
    const m = new THREE.Mesh(new THREE.PlaneGeometry(.31, .39), new THREE.MeshStandardMaterial({map, emissive: '#ffffff', emissiveMap: map, emissiveIntensity: .35, side: THREE.DoubleSide, roughness: .7}))
    m.userData.mine = true
    return m
  }
  // Four small evenings; each shows two gods and Genie being useful.
  const offDuty = scene(async (mine, ids, kind) => {
    clearFoes(); clearGift(); fx.clear(); leave(['genie', ...ids])
    const base = stage.zoneSpot(), [a, b] = [await enter(ids[0], mine), await enter(ids[1], mine)]
    const x = base.x, z = base.z
    if (kind === 'bench') {
      if (genie()) { genie().yaw = eye.yaw = .35 }
      fold('bench', x, z)
      a.place(x + 7, z - 5); b.place(x - 7, z - 3); a.armed = b.armed = false
      eye.show((t, e, l) => { e.set(x + 3.4 - t * .12, ground(x, z) + 1.5, z + 5.6); l.set(x, ground(x, z) + 1, z); return 44 }, {now: true})
      await Promise.all([a.go(x + .5, z + .32), b.go(x - .55, z + .95)]); guard(mine)
      a.look = null; a.yaw = .35; a.stance = 'sit'; a.feel(8); b.face(V(x + .5, 0, z)); b.feel(1)
      say?.(`${PANTHEON_ROSTER[ids[0]].name} takes the weight off. Trollie does not mind.`)
      await wait(1.6); guard(mine); await b.act('stretch'); guard(mine); b.feel(7)
      await wait(3); guard(mine)
    } else if (kind === 'five') {
      fold(null); genie()?.place(x + 2.3, z - 1.9, -.6)
      a.place(x + 6, z); b.place(x - 6, z); a.armed = b.armed = false; a.feel(1); b.feel(1)
      eye.show((t, e, l) => { e.set(x, ground(x, z) + 1.4, z + 5 - t * .15); l.set(x, ground(x, z) + 1.25, z); return 46 }, {now: true})
      await Promise.all([a.go(x + .52, z, 2.4), b.go(x - .52, z, 2.4)]); guard(mine)
      a.face(b.pos); b.face(a.pos); await wait(.35); guard(mine)
      a.act('high_five'); b.act('high_five'); await wait(.55); guard(mine)
      fx.burst(V(x, ground(x, z) + 1.75, z), 60, '#ffd98a', {force: 5, life: .8}); fx.flash(V(x, ground(x, z) + 1.8, z), '#ffe2ad', 90); sound?.('hit')
      a.feel(7); b.feel(7); await wait(2.4); guard(mine)
    } else if (kind === 'still') {
      fold('orb', x, z - .2)
      ;[a, b].forEach((g, i) => { g.place(x + (i ? -1.7 : 1.7), z + .4, i ? .7 : -.7); g.armed = false; g.stance = 'meditate'; g.feel(8) })
      eye.show((t, e, l) => { const q = .3 + t * .07; e.set(x + Math.sin(q) * 6, ground(x, z) + 1.7, z + Math.cos(q) * 6); l.set(x, ground(x, z) + 1.05, z); return 42 }, {now: true})
      say?.('Nobody says anything. It is nice.')
      await wait(9); guard(mine)
    } else {                                                     // at work with their own things, side by side
      fold(BESIDE[ids[0]], x + 1.7, z - .5)
      a.place(x + .5, z, .4); b.place(x - 1.6, z + .3, .1)
      a.task = {name: 'WORK', time: 0}; b.task = {name: 'WORK', time: .8}; a.feel(8); b.feel(8)
      eye.show((t, e, l) => { e.set(x - 1.4 + t * .24, ground(x, z) + 1.5, z + 4.6); l.set(x - .3, ground(x, z) + 1.15, z); return 44 }, {now: true})
      await wait(9); guard(mine)
    }
    for (const g of [a, b]) { g.stance = null; g.task = null; g.busy = false }
    fold(null); eye.follow()
    return true
  })
  const teach = scene(async (mine, id) => {
    clearFoes(); clearGift(); fx.clear(); leave(['genie', id])
    const god = await enter(id, mine), g = genie()
    fold(null)
    const at = g.pos.clone().addScaledVector(V(Math.sin(g.yaw), 0, Math.cos(g.yaw)), 2.6), r = sideOf(forward(g))
    god.place(at.x + r.x * 7, at.z + r.z * 7); fx.burst(god.pos.clone().add(V(0, 1.2, 0)), 80, SPELLS[PANTHEON_ROSTER[id].abilities[0].id][0], {force: 6})
    eye.show((t, e, l) => { const m = g.pos.clone().lerp(at, .6); e.copy(m).addScaledVector(r, -4.4); e.y += 1.6; l.copy(m); l.y += 1.2; return 48 }, {now: true})
    await god.go(at.x, at.z, 2.2); guard(mine)
    god.face(g.pos); g.face(god.pos); god.feel(8)
    await wait(.5); guard(mine)
    god.busy = true
    const lesson = PANTHEON_ROSTER[id].abilities.find(a => a.id === PANTHEON_ROSTER[id].mentorLesson.practiceSpellId) ?? PANTHEON_ROSTER[id].abilities[0]
    god.act(SPELLS[lesson.id][2], {rate: .6, travel: false})
    return true
  })

  // Up through a tunnel of light, down through burning air. The figures are those of Ian's own flight: 2.3 s, 3.3 s, 0.28 s.
  const jump = scene(async (mine, {arrive}) => {
    clearFoes(); clearGift(); leave(['genie'])
    const g = genie(), from = stage.camera.position.clone(), look = post.look
    const ramp = async (secs, f) => { const start = performance.now(); for (;;) { const k = Math.min(1, (performance.now() - start) / secs / 1000); f(k); if (k >= 1) return; await wait(0); guard(mine) } }
    try {
      fold('orb'); sound?.('launch')
      eye.show((t, e, l) => { const h = t * t * 26; e.copy(from); e.y += h; l.copy(from); l.y += h + 60; l.z -= 8; return 50 + Math.min(45, t * 24) }, {speed: 9})
      await ramp(1.5, k => { look.uWarp.value = k * k; eye.shake(k * .5) })
      await ramp(2.3, k => { look.uWarp.value = 1; look.uHaze.value = Math.max(0, k * 5 - 4) })
      await arrive(); guard(mine)                                // the other world is laid out behind the haze
      const spot = stage.zoneSpot(), y = ground(spot.x, spot.z)
      g.place(spot.x, spot.z, 0)
      morph.root.position.set(spot.x, y, spot.z)
      sound?.('entry')
      eye.show((t, e, l) => { const k = Math.min(1, t / 3.3), h = (1 - k) ** 3 * 520; e.set(spot.x + 30 * (1 - k), y + 7 + h, spot.z + 12 + 60 * (1 - k)); l.set(spot.x, y + 1 + h * .35, spot.z - 30 * (1 - k)); return 78 - 28 * k }, {now: true, speed: 14})
      await ramp(3.3, k => { look.uWarp.value = Math.max(0, .35 - k); look.uHeat.value = Math.min(1, k * 5) * Math.max(0, 1 - Math.max(0, k - .55) / .4); look.uHaze.value = Math.max(0, 1 - k * 5); eye.shake(look.uHeat.value * .8) })
      const p = V(spot.x, y + .5, spot.z)
      fx.ring(p, 16, '#ffd9a8', 1.1, {height: 4}); fx.burst(p, 150, '#ffd9a8', {force: 14}); eye.shake(.9); sound?.('slam')
      fold(null)
      await wait(.8); guard(mine)
    } finally { look.uWarp.value = look.uHeat.value = look.uHaze.value = 0; if (mine === ticket) eye.follow() }
    return true
  })

  /** Four moments of a fight, drawn once, for the time when the 3D must be off. Nothing here waits for the clock. */
  const stills = scene(async (mine, clip, zone) => {
    const set = await stageFight(mine, clip, {zone, seated: true}), {god, f} = set, foe = cast.foe, out = [], spells = PANTHEON_ROSTER[clip.god].abilities.map(a => a.id).filter(id => id in SPELLS && !['genie.tool_morph', 'genie.mimic_echo', 'iris.rainbow_jump', 'gaia.root_mend'].includes(id))
    world.reset()
    const calm = eye.calm, main = spells[0] ?? 'merlin.void_equation'
    eye.calm = true
    try {
      for (const [i, [what, k, fxTime]] of STILL_BEATS.entries()) {
        const move = what === 'cast' ? SPELLS[main][2] : what === 'stagger' ? 'ready' : 'guard'
        god.stance = null; god.move = null; god.last = samplePose(MOVES[move] ? move : 'guard', k); god.blend = 1
        if (titan) { Object.assign(titan.now, {grow: 1, raise: i === 0 ? .9 : i === 3 ? .5 : 0, slam: 0, hurt: i > 1 ? .8 : 0, step: i * 1.7, walk: .7}); titan.update(ground) }
        else { foe.last = samplePose(['cross', 'block', 'reel', 'thrown'][i], .5); foe.blend = 1; foe.pos.copy(god.pos).addScaledVector(f, i === 3 ? 3.4 : 1.35); god.last = samplePose(['guard', 'kick', 'uppercut', 'throw'][i], [.4, .48, .55, .7][i]) }
        const target = titan ? titan.root.position.clone().setY(ground(titan.root.position.x, titan.root.position.z) + 1.6) : foe.pos.clone().add(V(0, 1.2, 0))
        eye.show([titan ? hero(god, 1) : ringside(god, foe), titan ? over(god.pos, titan.root.position, 1) : ringside(god, foe), titan ? wide(god.pos, titan.root.position, 1) : close(god, 1, 2.6), titan ? over(god.pos, titan.root.position, -1) : ringside(god, foe)][i], {now: true})
        god.pack.pose(2, 1, {breathing: 1, breathe: 1}); god.rig.apply(god.last, 1); god.root.position.copy(god.pos); god.root.rotation.y = god.yaw
        if (foe) { foe.a.pose(foe.last); foe.root.position.copy(foe.pos); foe.root.rotation.y = foe.yaw }
        if (fxTime && (titan || i === 1)) fx.cast(main, {from: god.hands(V()).addScaledVector(f, .6), at: target, power: 1.2})
        else if (!titan) fx.burst(god.pos.clone().lerp(foe.pos, .6).add(V(0, 1.4, 0)), 60, '#7deaff', {force: 7})
        for (let s = 0; s < Math.max(3, fxTime * 30); s++) { clock.time += 1 / 30; stage.shared.uTime.value = clock.time; fx.update(1 / 30, 1 / 30); world.update(1 / 30, god.pos) }
        eye.update(i * 1.4 + .016)
        out.push({blob: await stage.still(1280), caption: what === 'cast' ? spellName(main) : titan ? titan.name : 'Close quarters', ms: 2600})
        guard(mine)
        fx.clear()
      }
    } finally { eye.calm = calm; clearFoes(); world.reset() }
    return out
  })

  return {
    play, gearUp, present, offDuty, teach, jump, stills, fold, spellName,
    get fighting() { return !!fight }, get titan() { return titan },
    targets: () => titan ? [chest(), chest().add(V(titan.tall * .25, -2, 0))] : cast.foe ? [cast.foe.pos.clone().add(V(0, 1.3, 0))] : [],
    /** A spell of the player hit something: a giant that is only visiting takes it. */
    struck({at, r, force}) { if (titan && !fight && force && Math.hypot(at.x - titan.root.position.x, at.z - titan.root.position.z) < r + titan.tall * .3) { titan.now.hurt = 1; titan.life = (titan.life ?? 100) - force * 1.4; titan.moves.back = 1; if (titan.life <= 0 && titan.moves.fall === undefined) { titan.moves.fall = 0; titan.moves.walk = 0; return 'felled' } return 'hurt' } },
    /** A giant to practise on. It wanders after Genie and swings at the ground near him. */
    visit: scene(async (mine, id, severity) => {
      clearFoes(); clearGift(); leave(['genie']); eye.follow()
      const g = genie(), t = await titans.summon(id, severity)
      if (mine !== ticket) { t.dispose(); throw new Stopped() }
      titan = t; stage.scene.add(t.blob); t.moves = {rise: 0}; t.now.grow = 0; t.life = 100; t.visiting = true
      const d = V(-Math.sin(eye.yaw), 0, -Math.cos(eye.yaw)), p = g.pos.clone().addScaledVector(d, 21)
      t.root.position.copy(p); t.root.rotation.y = Math.atan2(-d.x, -d.z); fx.ring(p, 12, TINTS[severity], 1.3, {height: 5}); eye.shake(.5); sound?.('rise'); say?.(`${TITANS[id].name} rises. Hit it with anything.`)
      return true
    }),
    stop() { begin(); clearFoes(); clearGift(); fx.clear(); leave(['genie']); fold(null); clock.want = 1; post.look.uWarp.value = post.look.uHeat.value = post.look.uHaze.value = 0; eye.follow() },
    clearFoes,
    update(dt) {
      for (let i = waits.length - 1; i >= 0; i--) if (waits[i].at <= clock.time) { const [w] = waits.splice(i, 1); w.done(true) }
      if (fight) runFight(dt)
      if (titan) {
        moveTitan(dt)
        if (titan.visiting && titan.moves.fall === undefined) {
          const g = genie(), d = V().subVectors(g.pos, titan.root.position).setY(0), l = d.length(), yaw = Math.atan2(d.x, d.z)
          titan.root.rotation.y += Math.atan2(Math.sin(yaw - titan.root.rotation.y), Math.cos(yaw - titan.root.rotation.y)) * dt
          titan.moves.walk = l > 14 ? 1 : .3
          if (l > 14 && titan.moves.rise === undefined) titan.root.position.addScaledVector(d.normalize(), dt * 1.7)
          titan.next ??= clock.time + 4
          if (clock.time > titan.next && l < 22 && titan.moves.slam === undefined) { titan.next = clock.time + 4 + Math.random() * 3; titan.moves.slam = 0; titan.now.side = Math.random() < .5 ? -1 : 1; const p = titan.root.position.clone().addScaledVector(V().subVectors(g.pos, titan.root.position).setY(0).normalize(), titan.tall * .6); titan.moves.land = () => { p.y = ground(p.x, p.z) + .6; fx.hit(p, 6, 12, {foe: true}); fx.ring(p, 11, '#ffd9b0', .8, {height: 3}); fx.burst(p, 70, '#cbb8a8', {force: 12, fall: 16}); world.crater(p.x, p.z, 3.6, .9); sound?.('slam') } }
        }
        if (titan?.moves.fall > 1.15) { titan.dispose(); titan = null }
      }
      gift?.userData.tick(dt)
    },
    dispose() { begin(); clearFoes(); clearGift() },
  }
}
