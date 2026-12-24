// Hero City: a garage, a town without an end, and trouble in it. This file is the hero, the car and the rules; what they need is next door.
// Used by the arena page as one more place; it borrows the stage (renderer, sky, fog, post) and gives everything back in leave().
import * as THREE from 'spatial-three'
import {rng} from '../clips.mjs'
import {createKit, INK} from './kit.mjs'
import {createMaze, WORLD} from './maze.mjs'
import {createTown} from './town.mjs'
import {createViews} from './mirror.mjs'
import {createCar, createAutopilot, pushOut} from './drive.mjs'
import {createCrowd, turnTo} from './crowd.mjs'
import {createFigures} from './figures.mjs'
import {createFx} from './fx.mjs'
import {createFoes} from './foes.mjs'
import {createLadder, createFrameBudget, FLOOR} from './ladder.mjs'
import {createAbilities, ABILITIES} from './abilities.mjs'
import {createPoseCombat} from './pose-combat.mjs'
import {readSigil, SIGIL_CASTS} from './sigil.mjs'
import {createView} from './view.mjs'
import {GARAGE, PAINTS, NEONS, buildBody, buildWheel, buildRoof, wheelPlaces, roofPlace} from './car-model.mjs'

const V = (x = 0, y = 0, z = 0) => new THREE.Vector3(x, y, z), clamp = (x, a, b) => Math.min(b, Math.max(a, x)), number = x => Number.isFinite(x) ? x : 0
const REACH = 8, REACH_AIR = 35, DASH = .12, STOP = .07           // lock-on metres on foot and in the air, seconds to get there, seconds of hit-stop
const COMBO = [['jab', 1, .2], ['cross', 1, .2], ['hook', 1, .22], ['kick', 1.5, .28], ['upper', 2, .34]]
const TITLE = {GARAGE: 'Make it yours, then drive out', AUTOPILOT: 'The town drives by. Any input takes the wheel', DRIVE: 'Beacons are trouble. Ram it or step out', BRAWL: 'Punch, slip, push', FLIGHT: 'You can fly now', KAIJU: 'Break the knees, the chest and the head'}

export function createHeroCity({stage, titans, seed = 11}) {
  const listeners = new Map(), focus = V(), input = {move: {x: 0, y: 0}, look: {x: 0, y: 0}, boost: false, brake: false, up: false, down: false}
  const chosen = {body: 'meridian', paint: 'crimson', wheels: 'turbine', neon: 'cyan', roof: 'siren'}
  const emit = (event, data) => { for (const fn of listeners.get(event) ?? []) fn(data) }
  let w = null, score = 0

  function build() {
    const {scene, camera, renderer, world, post, clock, lean, shared} = stage
    const saved = {place: world.place.visible, fov: camera.fov, near: camera.near, clock: clock.want, fog: world.fog.density, sun: world.sun.intensity, shadow: ['left', 'right', 'top', 'bottom'].map(k => world.sun.shadow.camera[k]), look: ['uWarp', 'uFlash', 'uHeat', 'uHaze'].map(k => post.look[k].value), split: post.look.uSplit.value.clone(), env: scene.environmentIntensity}
    const kit = createKit({uTime: shared.uTime, lean}), maze = createMaze(seed), views = createViews({renderer, scene, lean}), group = new THREE.Group(), random = rng(seed ^ 0xa57)
    const town = createTown({kit, maze, lean, mirror: views, onFall: fell}), fx = createFx({kit, group, views, lean, floor: town.ground}), figures = createFigures({kit, group, capacity: lean ? 320 : 460})
    const ladder = createLadder(), budget = createFrameBudget({floor: lean ? FLOOR.lean : FLOOR.desktop, rest: 20}), skills = createAbilities(), body = createPoseCombat(), crowd = createCrowd({kit, maze, town, lean, group})
    const view = createView({camera, town, look: post.look}), pilot = createAutopilot({maze, random}), out = town.garage.out
    const tmp = V(), tmp2 = V(), dir = V(), at = V()
    let mode = '', time = 0, warm = 4, stop = 0, slowFor = 0, slowTo = 1, door = 0, parking = 0, waiting = 0, target = null, said = '', prompt = '', odd = false, sitBack = false, bodyLean = 0, dive = 0, wasUp = false, stageSeen = 'small', tierSeen = 1
    group.add(town.group); scene.add(group); world.place.visible = false
    world.fog.density = .0068; world.sun.intensity = 1.25; scene.environmentIntensity = .5
    if (!lean) { Object.assign(world.sun.shadow.camera, {left: -85, right: 85, top: 85, bottom: -85}); world.sun.shadow.camera.updateProjectionMatrix() }
    // Two lights that travel: headlamps, and whatever glows nearest.
    const beam = new THREE.SpotLight('#ffe2b8', 0, 46, .52, .7, 1.1), glow = new THREE.PointLight('#5fe0ea', 0, 15, 1.6)
    if (!lean) group.add(beam, beam.target, glow)

    // ---- the hero
    const fig = figures.add('hero', 0, 1.04)
    const hero = {
      x: 0, y: 0, z: 0, vx: 0, vy: 0, vz: 0, yaw: 0, mood: 'free', time: 0, health: 100, calm: 0, safe: 0, counter: 0, combo: 0, since: 9, flying: false, inCar: true, away: true, down: false, mid: V(), queue: null, land: 0,
      /** A blow lands on the hero. False when it was slipped. */
      hurt(amount, dx, dz, force) {
        if (hero.down || hero.away) return true
        if (hero.safe > 0) { if (hero.counter <= 0) countered(); return false }
        hero.health = Math.max(0, hero.health - amount * (hero.inCar ? .4 : 1)); hero.calm = 0
        view.shake(.3 + amount * .02); emit('shake', .3 + amount * .02); view.flash = .1
        if (hero.inCar) { car.vx += dx * force * .4; car.vz += dz * force * .4; if (hero.health <= 0) { hero.health = 20; say('The car has had enough.'); eject() } return true }
        fig.hurt = 1; fx.hit(tmp.copy(hero.mid), tmp2.set(dx, .2, dz), .7, '#ff5a4a')
        hero.vx = dx * force; hero.vz = dz * force; if (force > 9) hero.vy = Math.max(hero.vy, 5)
        hero.mood = 'reel'; hero.time = 0; hero.queue = null
        if (hero.health <= 0) { hero.mood = 'ko'; hero.down = true; hero.flying = false; target = null; slow(.35, 1); say('Knocked out. Squares do not stay down.') }
        return true
      },
    }
    const say = text => { if (text !== said || warm > 0) { said = text; emit('say', text) } }
    const slow = (to, seconds) => { if (view.calm) return; slowTo = to; slowFor = seconds; clock.want = to }
    const tell = (what, a, b) => {
      if (what === 'say') say(a)
      if (what === 'shake') { view.shake(a); emit('shake', a) }
      if (what === 'score') { score += a; ladder.warm(.03) }
      if (what === 'heat') ladder.warm(a)
      if (what === 'slow') slow(a, b)
      if (what === 'wreck') { ladder.warm(b ? 0 : .035); score += b ? 0 : 50 }
      if (what === 'safe') { hero.health = Math.min(100, hero.health + 20); score += 250; ladder.warm(.08); if (ladder.stage === 'small') say('The street is safe. Somebody hands you a noodle: +20 health.') }
    }
    const foes = createFoes({maze, town, crowd, figures, fx, ladder, titans, stage, hero, tell, lean})
    if (!lean) foes.warm().catch(e => console.warn('Hero City: ' + e.message))
    function fell(b, x, z, ux, uz) {
      for (let k = 0; k < (lean ? 2 : 5); k++) fx.burst(tmp.set(x + (Math.random() - .5) * b.w, 1 + Math.random() * b.h * .4, z + (Math.random() - .5) * b.d), 6, '#5d5262')
      const l = Math.hypot(x - hero.x, z - hero.z); view.shake(Math.max(0, .8 - l / 70)); emit('shake', Math.max(0, .8 - l / 70))
    }

    // ---- the car
    const car = createCar({near: town.near, onHit(speed, box, boost) {
      if (speed > 6) { view.shake(speed / 45); emit('shake', speed / 45); fx.sparks(tmp.set(car.x - Math.sin(car.yaw) * 2.2, .7, car.z - Math.cos(car.yaw) * 2.2), 10, '#ffc070', 7) }
      if (box.fixed || speed < (boost ? 26 : 34) || !town.collapse(box, car.x, car.z, speed * .36, 3)) return false
      tell('wreck', box); stop = STOP; return true
    }})
    const shapes = new Map(), wear = {}, dial = {body: null, wheels: null, roof: null}, m4 = new THREE.Matrix4(), part = new THREE.Matrix4(), turn = new THREE.Matrix4()
    function shape(key, count, make) { if (!shapes.has(key)) { const b = kit.batch(make(), count); group.add(b.mesh); shapes.set(key, b) } return shapes.get(key) }
    function dress() {
      const next = {body: shape('body ' + chosen.body, 1, () => buildBody(chosen.body)), wheels: shape(`wheels ${chosen.body} ${chosen.wheels}`, 4, () => buildWheel(chosen.body, chosen.wheels)), roof: shape('roof ' + chosen.roof, 1, () => buildRoof(chosen.roof))}
      for (const [k, b] of Object.entries(next)) { if (dial[k] && dial[k] !== b) dial[k].mesh.visible = false; b.mesh.visible = true; dial[k] = b; for (let i = 0; i < (k === 'wheels' ? 4 : 1); i++) { b.tint(i, PAINTS[chosen.paint]); b.light(i, NEONS[chosen.neon]) } }
      wear.wheels = wheelPlaces(chosen.body); wear.roof = roofPlace(chosen.body)
      town.neon(chosen.neon === 'off' ? INK.ivory : NEONS[chosen.neon])
    }
    function drawCar() {
      const low = mode === 'GARAGE' ? .22 : town.floor(car.x, car.z, 0)
      car.y += (low - car.y) * .3
      m4.copy(kit.matrix(car.x, car.y, car.z, car.yaw)); part.copy(m4).multiply(turn.copy(kit.matrix(0, .02 + Math.sin(time * 31) * .003 * Math.min(1, Math.abs(car.speed) / 10), 0, 0, car.pitch, car.roll)))
      dial.body.set(0, part); dial.roof.set(0, part.multiply(turn.makeTranslation(...wear.roof)))
      wear.wheels.forEach((p, i) => dial.wheels.set(i, part.copy(m4).multiply(turn.copy(kit.matrix(...p, i < 2 ? -car.steer * .45 : 0, -car.spin, 0)))))
      const fx1 = -Math.sin(car.yaw), fz1 = -Math.cos(car.yaw)
      beam.position.set(car.x + fx1 * 2, .95, car.z + fz1 * 2); beam.target.position.set(car.x + fx1 * 22, -.6, car.z + fz1 * 22); beam.intensity = mode === 'GARAGE' ? 0 : 60
      if (hero.inCar) { glow.color.set(chosen.neon === 'off' ? '#ffd9a0' : NEONS[chosen.neon]); glow.position.set(car.x, .35, car.z); glow.intensity = chosen.neon === 'off' ? 0 : mode === 'GARAGE' ? 14 : 9; if (mode === 'GARAGE' && !door) { const [x, z] = town.garage.place(2.4, -3.6); glow.position.set(x, 3.6, z); glow.color.set('#ffe6cc'); glow.intensity = 46 } }
    }

    // ---- modes
    function enterMode(next) {
      if (mode === next) return
      const before = mode
      mode = next; prompt = TITLE[next]
      if (next === 'AUTOPILOT') { pilot.join(car); view.orbitFrom(car.yaw + .9); view.off = 0 }
      if (next === 'DRIVE') { view.off = 0; if (before === 'AUTOPILOT') view.pitch = .16 }
      emit('mode', next)
    }
    const onFoot = () => !hero.inCar
    const fightMode = () => foes.giant ? 'KAIJU' : hero.flying ? 'FLIGHT' : 'BRAWL'
    function eject() {
      if (mode === 'GARAGE' || onFoot()) return false
      const rx = Math.cos(car.yaw), rz = -Math.sin(car.yaw), side = town.near(car.x - rx * 2.6, car.z - rz * 2.6, .8).length ? 1 : -1, v = Math.max(0, car.speed)
      Object.assign(hero, {inCar: false, away: false, x: car.x + rx * 2.3 * side, y: .9, z: car.z + rz * 2.3 * side, yaw: car.yaw, mood: 'free', vy: 9.5, vx: -Math.sin(car.yaw) * v * .75 + rx * side * 3, vz: -Math.cos(car.yaw) * v * .75 + rz * side * 3, queue: null, land: 1, safe: .5, counter: 0})
      fig.hidden = false; fig.yaw = hero.yaw; view.yaw = car.yaw + view.off * (mode === 'DRIVE' ? 1 : 0); view.pitch = .2; parking = 1; pilot.join(car)
      fx.shell(tmp.set(hero.x, 1.4, hero.z), 2.6, INK.cyan, .35, 2)
      const near = foes.targets().filter(t => t.p.distanceTo(tmp) < 45).sort((a, b) => a.p.distanceTo(tmp) - b.p.distanceTo(tmp))[0]
      target = near ?? null
      enterMode(fightMode()); return true
    }
    function board() {                           // on foot: the car comes to the hero, wherever it was left
      if (hero.down) return false
      if (Math.hypot(car.x - hero.x, car.z - hero.z) > 7) {
        const stand = {x: hero.x, z: hero.z, yaw: hero.yaw}; pilot.join(stand); const way = pilot.route, [x, z] = way[1], [a, b] = way[3]
        fx.burst(tmp.set(car.x, .5, car.z), 3); car.place(x, z, Math.atan2(-(a - x), -(b - z))); fx.shell(tmp.set(x, 1, z), 6, chosen.neon === 'off' ? '#ffffff' : NEONS[chosen.neon], .5, 2.4); fx.ring(tmp.setY(.1), 9, INK.cyan, .7)
      }
      Object.assign(hero, {inCar: true, flying: false, mood: 'free', vx: 0, vy: 0, vz: 0}); fig.hidden = true; target = null; parking = 0
      enterMode('DRIVE'); return true
    }

    // ---- targets
    const reach = () => hero.flying ? REACH_AIR : REACH
    const range = t => Math.max(0, Math.hypot(t.p.x - hero.x, hero.flying ? t.p.y - hero.y - 1 : 0, t.p.z - hero.z) - t.r)
    const alive = t => t && t.alive && foes.targets().includes(t)
    const above = t => !hero.flying && t.p.y - t.r - hero.y > 3.4          // out of reach from the street
    function best(limit, wide = -.2) {
      let pick = null, low = Infinity
      const fx1 = -Math.sin(view.yaw), fz1 = -Math.cos(view.yaw)
      for (const t of foes.targets()) { const l = range(t); if (l > limit || above(t)) continue; const dx = t.p.x - hero.x, dz = t.p.z - hero.z, m = Math.hypot(dx, dz) || 1, front = (dx * fx1 + dz * fz1) / m; if (front < wide && l > 3) continue; const s = l * (1.6 - front) + (t.kind === 'part' ? t.i : 0); if (s < low) { low = s; pick = t } }
      return pick
    }
    function lock() {
      const all = foes.targets().filter(t => range(t) < (t.kind === 'part' ? 200 : foes.giant ? 14 : hero.flying ? 110 : 40)).sort((a, b) => a.kind === 'part' && b.kind === 'part' ? a.i - b.i : range(a) - range(b))
      if (!all.length) { target = null; return false }
      const n = all.indexOf(target)
      if (n >= 0 && all.length === 1) target = null
      else target = n < 0 ? all.includes(target = best(200, .1)) ? target : all[0] : all[(n + 1) % all.length]
      if (target?.kind === 'part') say('Locked: ' + target.name)
      return true
    }

    // ---- fists
    function punch(hand, power = 1) {
      if (hero.inCar || hero.down) return false
      if (hero.mood === 'reel' && hero.time < .22 || (hero.mood === 'strike' || hero.mood === 'dash')) { hero.queue = {hand, power}; return true }
      if (!alive(target)) target = null
      const t = target && range(target) < reach() && !above(target) ? target : best(reach(), hero.flying ? .2 : -.4)
      hero.combo = hero.since < .95 ? (hero.combo + 1) % COMBO.length : 0
      let [pose, force, rest] = COMBO[hero.combo]
      if (hand === 'left' && pose === 'cross') pose = 'jab'
      if (hand === 'right' && pose === 'jab') pose = 'cross'
      if (hero.counter > 0) { pose = 'upper'; force = 2.6; rest = .34; hero.combo = 4; hero.counter = 0 }
      hero.blow = {pose, force: force * clamp(power, .8, 2), rest, t, hand, launch: force >= 2}
      hero.from = V(hero.x, hero.y, hero.z); hero.time = 0; hero.since = 0
      if (t) {
        dir.set(t.p.x - hero.x, hero.flying ? t.p.y - 1 - hero.y : 0, t.p.z - hero.z); const l = dir.length() || 1
        dir.divideScalar(l); hero.yaw = Math.atan2(-dir.x, -dir.z); hero.gap = Math.max(0, l - t.r - .62); hero.dir = dir.clone(); hero.span = hero.gap > 1.2 ? DASH : .045; hero.mood = 'dash'
        if (target === null && t.kind !== 'small') target = t
        if (hero.gap > 2.5) { fx.ring(tmp.set(hero.x, hero.y, hero.z), hero.flying ? 3 : 2, INK.cyan, .3); fx.streak(tmp.set(hero.x, hero.y + 1, hero.z), tmp2.copy(tmp).addScaledVector(dir, hero.gap), hero.flying ? .8 : .45, INK.cyan, .26, 2.2) }
      } else { hero.dir = V(-Math.sin(hero.yaw), 0, -Math.cos(hero.yaw)); hero.gap = .8; hero.span = .08; hero.mood = 'dash' }
      return true
    }
    function land() {                            // the fist arrives
      const {t, force, pose, launch} = hero.blow
      hero.mood = 'strike'; hero.time = 0; hero.vx = hero.dir.x * 2; hero.vz = hero.dir.z * 2; if (hero.flying) hero.vy = hero.dir.y * 2
      if (!t || !t.alive) return
      const heavy = launch || t.kind === 'titan' || t.kind === 'part'
      dir.copy(hero.dir); if (pose === 'upper' && !hero.flying) dir.y = .45
      tmp.set(hero.x + hero.dir.x * .9, hero.y + 1.35 + (hero.flying ? hero.dir.y * .8 : 0), hero.z + hero.dir.z * .9)
      fx.hit(tmp, dir, t.kind === 'part' ? 3 : force * (heavy ? 1.3 : 1), heavy ? '#ffe6b0' : '#ffd08a')
      if (heavy) { fx.shell(tmp, 3.2 + force * 1.1, '#bfe9ff', .34, .9); view.flash = .09 }
      const last = foes.strike(t, force, dir, launch)
      stop = heavy || last ? STOP * 1.6 : STOP; view.shake(heavy ? .62 : .34); emit('shake', heavy ? .62 : .34); ladder.warm(.006)
      if (last && target === t) target = foes.giant ? foes.targets()[0] ?? null : best(reach() * 1.6, -1)
      if (launch && last && t.kind === 'small') slow(.35, .28)
    }
    function countered() { hero.counter = ABILITIES.dodge.counter; slow(.35, .5); say('Slipped it. Counter!'); fx.shell(hero.mid, 2.4, '#ffffff', .3, 1.6) }
    function dodge(side) {
      if (hero.inCar || hero.down || !skills.cast('dodge', []).ok) return false
      const danger = foes.danger, c = Math.cos(hero.flying || !alive(target) ? view.yaw : hero.yaw), s = Math.sin(hero.flying || !alive(target) ? view.yaw : hero.yaw)
      Object.assign(hero, {mood: 'dodge', time: 0, safe: ABILITIES.dodge.safe, side, queue: null}); hero.dir = V(c * side, 0, -s * side)
      fx.streak(tmp.copy(hero.mid), tmp2.copy(hero.mid).addScaledVector(hero.dir, 3), .5, '#a9d8ff', .2, 1)
      if (danger) countered()
      return true
    }

    // ---- powers
    const aimWay = into => { const c = Math.cos(view.pitch); into.set(-Math.sin(view.yaw) * (hero.flying ? c : 1), hero.flying ? -Math.sin(view.pitch) + .06 : 0, -Math.cos(view.yaw) * (hero.flying ? c : 1)); const l = Math.hypot(input.move.x, input.move.y); if (l > .3) { const x = input.move.x / l, y = input.move.y / l, s = Math.sin(view.yaw), k = Math.cos(view.yaw); into.set(x * k - y * s, hero.flying ? into.y * y : 0, -x * s - y * k) } return into.normalize() }
    function cast(name) {
      if (mode === 'GARAGE' || hero.down) return false
      if (hero.inCar && (name === 'blink' || name === 'fly')) { say('Step out first.'); return false }
      const tags = [...(ladder.flight ? ['flight'] : []), ...(hero.mood === 'reel' ? ['stunned'] : [])], c = skills.cast(name, tags)
      if (!c.ok) { if (c.reason === 'locked') say('Flight comes when the big ones have fallen, or when the town is hot enough.'); return false }
      ladder.warm(c.heat)
      const from = hero.inCar ? V(car.x, .9, car.z) : hero.mid.clone(), way = hero.inCar ? V(-Math.sin(car.yaw), 0, -Math.cos(car.yaw)) : aimWay(V())
      if (name === 'blink') {
        const to = from.clone().addScaledVector(way, c.reach), k = Math.max(0, town.clear(from, to, .6) - .03), l = c.reach * k
        fx.flare(from, 2.2, '#b48cff', .3); fx.shell(from, 2.4, '#b48cff', .35, 2); fx.sparks(from, 18, '#b48cff', 5)
        hero.x += way.x * l; hero.y += way.y * l; hero.z += way.z * l; hero.y = Math.max(hero.y, town.floor(hero.x, hero.z, hero.y)); hero.safe = Math.max(hero.safe, .2); hero.mood = 'free'
        const end = V(hero.x, hero.y + 1, hero.z); fx.streak(from, end, .7, '#b48cff', .35, 2); fx.flare(end, 2.6, '#d9c4ff', .3); fx.shell(end, 3, '#b48cff', .4, 2)
      }
      if (name === 'push') {
        hero.pose = {name: 'cast', left: .35}; if (!hero.inCar) hero.yaw = Math.atan2(-way.x, -way.z)
        for (let k = 0; k < 3; k++) { const p = from.clone().addScaledVector(way, 2 + k * 4); fx.shell(p, 2.4 + k * 1.7, '#8fd4ff', .32 + k * .09, 1.5) }
        fx.ring(tmp.copy(from).setY(town.ground(from.x, from.z)), 13, '#8fd4ff', .5)
        for (let k = 0; k < 16; k++) fx.puff(tmp.copy(from).addScaledVector(way, 1 + Math.random() * 3).setY(.4), 1.6, '#8a86a8', .7, tmp2.copy(way).multiplyScalar(10 + Math.random() * 14).add({x: Math.random() * 8 - 4, y: 1, z: Math.random() * 8 - 4}))
        const inside = (x, y, z, r) => { tmp.set(x, y, z).sub(from); const l = tmp.length(); return l < c.reach + r && tmp.dot(way) / (l || 1) > .45 }
        for (const t of foes.targets()) if (inside(t.p.x, hero.flying ? t.p.y : from.y, t.p.z, t.r) && !(above(t))) foes.strike(t, 1, tmp2.copy(way).setY(way.y + .12), true)
        for (const s of foes.shots) if (!s.mine && inside(s.p.x, s.p.y, s.p.z, 2)) { s.mine = true; s.v.copy(way).multiplyScalar(38); s.g = 0; s.life = 3 }
        for (const o of crowd.cars) if (!o.out && inside(o.x, from.y, o.z, 1)) crowd.knock(o, way.x * 19, 8, way.z * 19)
        const wall = town.near(from.x + way.x * 7, from.z + way.z * 7, 1).find(b => !b.fixed && b.h > from.y); if (wall && town.collapse(wall, from.x, from.z, 11, from.y)) tell('wreck', wall)
        town.shove(from.x + way.x * 6, from.z + way.z * 6, 7, 13); view.shake(.45); emit('shake', .45)
      }
      if (name === 'dash') {
        if (hero.inCar) { car.vx += way.x * 17; car.vz += way.z * 17; fx.ring(from.setY(.2), 5, '#ffb45a', .4); return true }
        Object.assign(hero, {mood: 'rush', time: 0, dir: way, safe: .3, touched: new Set()}); hero.yaw = Math.atan2(-way.x, -way.z); fx.ring(tmp.set(hero.x, hero.y, hero.z), 5, '#ffb45a', .4); fx.shell(from, 3, '#ffb45a', .3, 2)
      }
      if (name === 'portal') openRift(from, way, c)
      if (name === 'fly') { hero.flying = !hero.flying; hero.vy = hero.flying ? 11 : hero.vy; if (hero.flying) { fx.ring(tmp.set(hero.x, hero.y, hero.z), 7, '#ffe0a0', .6); fx.burst(tmp, 3) } enterMode(fightMode()) }
      return true
    }

    // ---- rifts: in at one, out at the other, once
    const rift = {left: 0, open: 0, wide: 1, a: null, b: null, seen: new Map()}
    function openRift(from, way, c) {
      const big = hero.inCar, start = big ? Math.max(16, car.speed * .9) : 5, tall = big ? 2.7 : 2.1
      let end = null
      for (let l = c.reach + start; l > start + 8 && !end; l -= 3) { const x = from.x + way.x * l, z = from.z + way.z * l; if (!town.near(x, z, big ? 3 : 1.6).length && (!big || maze.road(x, z))) end = V(x, 0, z) }
      if (!end) { end = from.clone().addScaledVector(way, -12); if (town.near(end.x, end.z, 1.6).length) { say('No room for a rift here.'); return } }
      const a = from.clone().addScaledVector(way, start), free = town.clear(from, a, .3)
      a.copy(from).addScaledVector(way, Math.max(2.2, start * free - (free < 1 ? .4 : 0)))
      const yaw = Math.atan2(way.x, way.z), low = hero.flying ? hero.y + 1 : 0
      ;[[a, yaw + Math.PI], [end, yaw]].forEach(([p, y], n) => { const d = fx.discs[n]; p.y = hero.flying ? low + (n ? way.y * c.reach : 0) : town.ground(p.x, p.z) + tall * .98; p.y = Math.max(p.y, tall); d.position.copy(p); d.rotation.set(0, y, 0); d.visible = true; fx.ring(p.clone().setY(town.ground(p.x, p.z)), 5, n ? '#ff8a2a' : '#45d8ff', .8) })
      Object.assign(rift, {left: c.lasts, open: 0, wide: big ? 2.6 : 1.55, tall}); rift.seen.clear()
    }
    const local = V()
    function through(key, o, rad, moved) {       // o: x, y, z, vx, vy, vz, yaw
      if (rift.left <= 0) return
      for (const n of [0, 1]) {
        const d = fx.discs[n], e = fx.discs[1 - n]
        local.set(o.x, o.y, o.z); d.updateMatrixWorld(); local.applyMatrix4(turn.copy(d.matrixWorld).invert())
        const id = key + n, before = rift.seen.get(id); rift.seen.set(id, local.z)
        if (before === undefined || !(before > 0 && local.z <= 0) || local.x ** 2 + local.y ** 2 > (1 + rad) ** 2) continue
        const spin = e.rotation.y - d.rotation.y + Math.PI, c = Math.cos(spin), s = Math.sin(spin)
        local.set(-local.x, local.y, .25); e.updateMatrixWorld(); local.applyMatrix4(e.matrixWorld)
        const vx = o.vx * c + o.vz * s, vz = -o.vx * s + o.vz * c
        o.x = local.x; o.z = local.z; o.y = local.y; o.vx = vx; o.vz = vz; moved(spin); rift.seen.delete(key + '0'); rift.seen.delete(key + '1')
        fx.shell(tmp.set(o.x, o.y + .5, o.z), 4, n ? '#45d8ff' : '#ff8a2a', .4, 2)
        return
      }
    }

    // ---- one frame of the hero on foot or in the air
    function moveHero(dt, real) {
      hero.time += dt; hero.since += dt; hero.calm += dt; hero.safe = Math.max(0, hero.safe - dt); hero.counter = Math.max(0, hero.counter - real)
      if (hero.calm > 4) hero.health = Math.min(100, hero.health + dt * 6)
      const mx = number(input.move.x), my = number(input.move.y), push = Math.min(1, Math.hypot(mx, my)), s = Math.sin(view.yaw), c = Math.cos(view.yaw), boxes = () => town.near(hero.x, hero.z, 1).filter(b => b.h > hero.y + .7)
      let pose = null
      const steer = (speed, sharp) => {
        const climb = hero.flying ? (input.up ? 1 : 0) - (input.down ? 1 : 0) : 0, fy = hero.flying ? -Math.sin(view.pitch) * my : 0, k = 1 - Math.exp(-dt * sharp)
        hero.vx += ((mx * c - my * s) * speed - hero.vx) * k; hero.vz += ((-mx * s - my * c) * speed - hero.vz) * k
        if (hero.flying) hero.vy += (fy * speed + climb * speed * .7 - hero.vy) * k
        if (push > .15) { const want = alive(target) && !hero.flying && range(target) < 9 && !input.boost ? Math.atan2(hero.x - target.p.x, hero.z - target.p.z) : Math.atan2(-hero.vx, -hero.vz); hero.yaw = turnTo(hero.yaw, want, dt * 11) }
        else if (alive(target)) hero.yaw = turnTo(hero.yaw, Math.atan2(hero.x - target.p.x, hero.z - target.p.z), dt * 9)
      }
      if (hero.mood === 'free') {
        steer(hero.flying ? input.boost ? 47 : 21 : (input.boost ? 13 : 7.6), hero.flying ? 4.2 : 13)
        if (hero.queue && hero.since > .03) { const q = hero.queue; hero.queue = null; punch(q.hand, q.power) }
      } else if (hero.mood === 'dash') {
        const {t} = hero.blow, k = Math.min(1, hero.time / hero.span), ease = 1 - (1 - k) ** 2
        if (t?.alive) { tmp.set(t.p.x - hero.from.x, hero.flying ? t.p.y - 1 - hero.from.y : 0, t.p.z - hero.from.z); const l = tmp.length() || 1; hero.dir.copy(tmp).divideScalar(l); hero.gap = Math.max(0, l - t.r - .62) }
        hero.x = hero.from.x + hero.dir.x * hero.gap * ease; hero.z = hero.from.z + hero.dir.z * hero.gap * ease; if (hero.flying) hero.y = hero.from.y + hero.dir.y * hero.gap * ease
        pose = k > .35 ? hero.blow.pose : 'guard'; hero.vx = hero.vz = 0; if (hero.flying) hero.vy = 0
        if (k >= 1) land()
      } else if (hero.mood === 'strike') {
        pose = hero.blow.pose; hero.vx *= Math.exp(-dt * 8); hero.vz *= Math.exp(-dt * 8); if (hero.flying) hero.vy *= Math.exp(-dt * 8)
        if (hero.time > hero.blow.rest * (hero.queue ? .55 : 1)) { hero.mood = 'free'; hero.since = Math.min(hero.since, .3) }
      } else if (hero.mood === 'dodge') {
        pose = hero.side < 0 ? 'slipL' : 'slipR'; const v = 17 * Math.max(0, 1 - hero.time / .3); hero.vx = hero.dir.x * v; hero.vz = hero.dir.z * v
        if (hero.time > .27) hero.mood = 'free'
      } else if (hero.mood === 'rush') {
        pose = 'fly'; const v = ABILITIES.dash.reach / .3; hero.vx = hero.dir.x * v; hero.vz = hero.dir.z * v; if (hero.flying) hero.vy = hero.dir.y * v; else hero.vy = 0
        if (Math.random() < .8) fx.streak(tmp.copy(hero.mid).addScaledVector(hero.dir, -3.2), tmp2.copy(hero.mid), .6, '#ffb45a', .25, 1.6)
        for (const t of foes.targets()) if (!hero.touched.has(t) && t.p.distanceTo(hero.mid) < t.r + 1.8) { hero.touched.add(t); foes.strike(t, 1.5, tmp.copy(hero.dir).setY(hero.dir.y + .15), true); fx.hit(hero.mid, hero.dir, 2); stop = STOP; view.shake(.5) }
        if (hero.time > .3) { hero.mood = 'free'; hero.vx *= .2; hero.vz *= .2; hero.vy *= .2 }
      } else if (hero.mood === 'reel') {
        pose = 'reel'; const k = Math.exp(-dt * 4); hero.vx *= k; hero.vz *= k; if (hero.flying) hero.vy *= k
        if (hero.time > .38) hero.mood = 'free'
      } else if (hero.mood === 'ko') {
        pose = 'down'; const k = Math.exp(-dt * 4); hero.vx *= k; hero.vz *= k; post.look.uHaze.value = clamp((hero.time - 1.1) * 2, 0, .9)
        if (hero.time > 1.7) { Object.assign(hero, {health: 100, down: false, mood: 'free', safe: 1.5}); score = Math.max(0, score - 200); view.cut(); board(); say('The car found you. Back to it.') }
      }
      if (!hero.flying) hero.vy -= 24 * dt
      if (hero.mood !== 'dash') { hero.x += hero.vx * dt; hero.y += hero.vy * dt; hero.z += hero.vz * dt }
      const speed = Math.hypot(hero.vx, hero.vz), wall = pushOut(hero, .45, boxes()), into = wall ? -(hero.vx * wall.nx + hero.vz * wall.nz) : 0
      if (into > 26 && hero.y > 1 && town.collapse(wall.box, hero.x, hero.z, into * .34, hero.y)) { tell('wreck', wall.box); stop = STOP; hero.vx *= .7; hero.vz *= .7; fx.burst(hero.mid, 5) }
      else if (into > 0) { hero.vx += wall.nx * into; hero.vz += wall.nz * into }
      const low = town.floor(hero.x, hero.z, hero.y)
      if (hero.flying) {
        if (hero.y > 130) hero.y = 130
        if (hero.y < low + .02) { hero.y = low + .02; if (input.down) { hero.flying = false; hero.vy = 0; enterMode(fightMode()) } else hero.vy = Math.max(0, hero.vy) }
      } else if (hero.y <= low) {
        if (hero.vy < -9) { fx.ring(tmp.set(hero.x, low, hero.z), 3 + -hero.vy * .14, '#d9c4ff', .45); fx.burst(tmp, 1.6); view.shake(Math.min(.5, -hero.vy * .02)); hero.land = .28 }
        else if (hero.land > .5) hero.land = .2
        hero.y = low; hero.vy = 0
      }
      for (const o of crowd.cars) if (!o.out && hero.y < 1.4) { const dx = hero.x - o.x, dz = hero.z - o.z, l = Math.hypot(dx, dz); if (l < 1.7 && l > .01) { hero.x += dx / l * (1.7 - l); hero.z += dz / l * (1.7 - l) } }
      const ground = hero.y <= low + .05
      if (hero.land > 0 && ground) { hero.land -= dt; pose ??= 'land' }
      if (hero.pose) { hero.pose.left -= dt; pose ??= hero.pose.name; if (hero.pose.left <= 0) hero.pose = null }
      if (input.up && !wasUp && !hero.flying && hero.mood === 'free') { if (ladder.flight) cast('fly'); else if (ground) hero.vy = 10 }
      wasUp = input.up
      const fast = Math.hypot(hero.vx, hero.vy, hero.vz)
      fig.pose = pose ?? (hero.flying ? fast > 13 ? 'fly' : 'hover' : !ground ? 'hover' : speed > .7 ? 'run' : foes.list.length && !foes.list.every(f => Math.hypot(f.x - hero.x, f.z - hero.z) > 22) ? 'guard' : 'stand')
      fig.pace = speed; fig.wind = hero.flying ? fast : speed; const roll = hero.flying && fast > 13 ? clamp(mx * .5, -.5, .5) : 0
      dive += ((fig.pose === 'fly' ? -Math.asin(clamp(hero.vy / Math.max(1, fast), -1, 1)) : 0) - dive) * Math.min(1, dt * 7); fig.spin = dive
      fig.lean += (roll + bodyLean * .3 - fig.lean) * Math.min(1, dt * 7)
      if (hero.flying && fast > 34 && Math.random() < .5) fx.streak(tmp.set(hero.x - hero.vx * .12, hero.y + .8 - hero.vy * .12, hero.z - hero.vz * .12), tmp2.set(hero.x, hero.y + .9, hero.z), .25, INK.cyan, .3, 1.2)
      Object.assign(fig, {x: hero.x, y: hero.y, z: hero.z, yaw: hero.yaw}); hero.mid.set(hero.x, hero.y + 1.05, hero.z)
      // The empty car stays in its lane and rolls to a stop.
      parking = Math.max(0, parking - dt * .4); car.update(dt, parking > 0 ? pilot.update(car, dt, 6 + parking * 14) : {brake: true})
    }

    // ---- one frame at the wheel
    function moveCar(dt) {
      const mx = number(input.move.x), my = number(input.move.y)
      if (mode === 'GARAGE') {
        if (door === 0) { const [x, z] = town.garage.place(0, -7.2); car.place(x, z, town.garage.yaw + Math.PI); return }
        if (town.garage.open < .97) return
        car.update(dt, {throttle: .8}); if ((car.x - town.garage.x) * out[0] + (car.z - town.garage.z) * out[1] > 7) { door = 2; enterMode(sitBack ? 'AUTOPILOT' : 'DRIVE') }
        return
      }
      let want
      if (mode === 'AUTOPILOT') {
        if (Math.hypot(mx, my) > .2 || input.boost || input.brake) { enterMode('DRIVE'); say('You have the wheel.') }
        else {
          let gap = Infinity; const fx1 = -Math.sin(car.yaw), fz1 = -Math.cos(car.yaw)
          for (const o of crowd.cars) if (!o.out && o.mood !== 'park') { const dx = o.x - car.x, dz = o.z - car.z, f = dx * fx1 + dz * fz1; if (f > 0 && f < 26 && Math.abs(dx * -fz1 + dz * fx1) < 2) gap = Math.min(gap, f - 3) }
          waiting = gap < 9 ? waiting + dt : 0
          if (waiting > 5) gap = Infinity        // nobody waits for ever behind a stopped car
          want = pilot.update(car, dt, gap)
        }
      }
      want ??= {steer: mx, throttle: my, boost: input.boost, brake: input.brake}
      car.update(dt, want)
      const v = Math.hypot(car.vx, car.vz)
      if (v > 5) {
        for (const o of crowd.cars) if (!o.out && o.mood !== 'loose') { const dx = o.x - car.x, dz = o.z - car.z; if (dx * dx + dz * dz > 14) continue; const l = Math.hypot(dx, dz) || 1, side = Math.abs(dx * -Math.cos(car.yaw) + dz * Math.sin(car.yaw)); if (side > 2 && l > 2.4) continue; crowd.knock(o, car.vx * .9 + dx / l * 6, Math.min(11, v * .32), car.vz * .9 + dz / l * 6); fx.hit(tmp.set((car.x + o.x) / 2, .9, (car.z + o.z) / 2), tmp2.set(dx / l, .3, dz / l), 1.6, '#ffc070'); car.vx *= .82; car.vz *= .82; view.shake(.45); emit('shake', .45); stop = STOP * .7 }
        if (v > 8) for (const f of foes.list) if (f.fig && f.alive && f.mood !== 'air' && Math.hypot(f.x - car.x, f.z - car.z) < 2.5 + f.r * .4) { tmp2.set(car.vx / v, .25, car.vz / v); foes.strike(f, f.kind === 'small' ? 2 : 1.5, tmp2, true); fx.hit(tmp.set(f.x, 1, f.z), tmp2, 2); stop = STOP; view.shake(.5); car.vx *= f.kind === 'big' ? .6 : .9; car.vz *= f.kind === 'big' ? .6 : .9 }
        town.shove(car.x - Math.sin(car.yaw) * 2, car.z - Math.cos(car.yaw) * 2, 2, v * .5)
      }
      if (car.skid > .35 || want.boost && v > 20) { const bx = Math.sin(car.yaw) * 2.2, bz = Math.cos(car.yaw) * 2.2; if (Math.random() < .55) fx.puff(tmp.set(car.x + bx, .3, car.z + bz), 1.1 + car.skid, '#8c8599', .7); if (want.boost) { fx.flare(tmp.set(car.x + bx * 1.12, .5, car.z + bz * 1.12), .9, chosen.neon === 'off' ? '#ffb45a' : NEONS[chosen.neon], .1, 2.4) } }
      Object.assign(hero, {x: car.x, y: 0, z: car.z, vx: car.vx, vz: car.vz, yaw: car.yaw}); hero.mid.set(car.x, 1, car.z); fig.hidden = true
      hero.calm += dt; if (hero.calm > 4) hero.health = Math.min(100, hero.health + dt * 6)
      if (door === 2 && Math.hypot(car.x - town.garage.x, car.z - town.garage.z) > 24) { door = 3; town.garage.door(0) }
    }
    /** Anybody who meets a rift this frame. */
    function rifts(dt) {
      if (rift.left <= 0) return
      rift.left -= dt; rift.open = Math.min(1, rift.open + dt * 3.4)
      const k = Math.min(rift.open, rift.left * 3); fx.discs.forEach(d => { d.scale.set(rift.wide * k, rift.tall * k, 1) })
      if (rift.left <= 0) { fx.discs.forEach(d => { d.visible = false }); return }
      if (hero.inCar) { const o = {x: car.x, y: rift.tall, z: car.z, vx: car.vx, vz: car.vz}; through('car', o, 0, spin => { car.x = o.x; car.z = o.z; car.yaw += spin; car.vx = o.vx; car.vz = o.vz; view.cut(); if (mode === 'AUTOPILOT') pilot.join(car); view.yaw += spin }) }
      else { const o = {x: hero.x, y: hero.y + 1.05, z: hero.z, vx: hero.vx, vz: hero.vz}; through('hero', o, 0, spin => { hero.x = o.x; hero.z = o.z; hero.y = Math.max(town.ground(o.x, o.z), o.y - 1.05); hero.vx = o.vx; hero.vz = o.vz; hero.yaw += spin; view.yaw += spin; view.cut(); if (hero.mood === 'dash') { hero.mood = 'free' } if (hero.mood === 'rush') hero.dir.set(-Math.sin(hero.yaw), hero.dir.y, -Math.cos(hero.yaw)) }) }
      for (const f of foes.list) if (f.fig) { const o = {x: f.x, y: f.y + 1, z: f.z, vx: f.vx, vz: f.vz}; through('f' + f.n, o, .1, spin => { f.x = o.x; f.z = o.z; f.y = Math.max(0, o.y - 1); f.vx = o.vx; f.vz = o.vz; f.yaw += spin }) }
      for (const s of foes.shots) { s.key ??= 's' + Math.random(); const o = {x: s.p.x, y: s.p.y, z: s.p.z, vx: s.v.x, vz: s.v.z}; through(s.key, o, 0, () => { s.p.set(o.x, o.y, o.z); s.v.x = o.vx; s.v.z = o.vz; s.mine = true }) }
    }
    function rebase() {                          // numbers stay small however far the road goes
      const x = Math.abs(hero.x) > 4 * WORLD ? -Math.round(hero.x / WORLD) * WORLD : 0, z = Math.abs(hero.z) > 4 * WORLD ? -Math.round(hero.z / WORLD) * WORLD : 0
      if (!x && !z) return
      hero.x += x; hero.z += z; car.x += x; car.z += z; hero.mid.x += x; hero.mid.z += z; if (hero.from) { hero.from.x += x; hero.from.z += z }
      town.garage.x += x; town.garage.z += z; rift.seen.clear()
      for (const o of [town, crowd, foes, fx, pilot, view]) o.shift(x, z)
    }
    function marks() {                           // solid blocks: brackets round the target, cores in the weak points, beacons
      const giant = foes.giant, spin = time * 2
      if (giant) for (const p of giant.parts) if (p.alive) { tmp.copy(camera.position).sub(p.p).normalize().multiplyScalar(Math.min(5.5, camera.position.distanceTo(p.p) * .3)).add(p.p); const k = Math.min(1.7, .35 + camera.position.distanceTo(p.p) * .022) * (1 + Math.sin(time * 5 + p.i) * .15); fx.block(tmp.x, tmp.y, tmp.z, k, k, k, p === target ? '#ffe08a' : '#ff5a3a', 3.6, spin, .8); if (Math.random() < .08) fx.flare(tmp, 5, '#ff7a4a', .4, 1.4) }
      if (!alive(target)) { target = null; return }
      const far = camera.position.distanceTo(target.p), s = target.kind === 'part' ? 3.6 : target.kind === 'titan' ? 4.4 : target.r * .55 + .62, w1 = Math.max(.035, far * .0035), l = s * .5
      tmp.copy(camera.position).sub(target.p).normalize(); at.copy(target.p).addScaledVector(tmp, target.kind === 'part' ? 5.8 : target.r + (target.t ? 3 : 0)); const yaw = Math.atan2(tmp.x, tmp.z), rx = Math.cos(yaw), rz = -Math.sin(yaw), tone = hero.counter > 0 ? '#ffffff' : range(target) < reach() && !above(target) ? '#ffcf5a' : '#7fd8ff'
      for (const a of [-1, 1]) for (const b of [-1, 1]) { fx.block(at.x + rx * a * (s - l / 2), at.y + b * s * 1.15, at.z + rz * a * (s - l / 2), l, w1, w1, tone, 3, yaw); fx.block(at.x + rx * a * s, at.y + b * (s * 1.15 - l / 2), at.z + rz * a * s, w1, l, w1, tone, 3, yaw) }
    }
    const spots = []                             // what cars stop for
    dress(); hero.away = true; fig.hidden = true
    { const [x, z] = town.garage.place(0, -7.2); car.place(x, z, town.garage.yaw + Math.PI); car.y = .22; Object.assign(hero, {x, z, yaw: car.yaw}) }
    crowd.settle(hero); enterMode('GARAGE'); view.pitch = .16; view.orbitFrom(town.garage.yaw + .7); view.cut()

    return {
      get mode() { return mode }, foes, ladder, town, crowd, car, hero, view, fx, figures, budget, kit, maze, views, pilot,
      get target() { return target }, set target(t) { target = t },
      punch, dodge, lock, cast, eject, board, dress, body,
      act(name) {
        if (name === 'drive_out') { if (mode === 'GARAGE') { if (door) return false; door = 1; town.garage.door(1); hero.away = false; say('Doors up.'); return true } return onFoot() ? board() : mode === 'AUTOPILOT' ? (enterMode('DRIVE'), true) : false }
        if (name === 'autopilot') { if (mode === 'GARAGE') { sitBack = true; return this.act('drive_out') || door === 1 } if (onFoot() && !board()) return false; if (mode === 'AUTOPILOT') enterMode('DRIVE'); else { input.boost = input.brake = false; enterMode('AUTOPILOT'); say('Autopilot. Sit back.') } return true }
        if (name === 'eject') return onFoot() ? board() : eject()
        if (name === 'punch_left' || name === 'punch_right') return punch(name.slice(6))
        if (name === 'dodge_left' || name === 'dodge_right') return dodge(name === 'dodge_left' ? -1 : 1)
        if (name === 'lock') return !hero.inCar && lock()
        return Object.hasOwn(ABILITIES, name) && name !== 'dodge' && cast(name)
      },
      pose(landmarks, ms) { const e = body.read(landmarks, ms); bodyLean = e.lean; for (const p of e.punches) punch(p.hand, p.power); if (e.dodge) dodge(e.dodge === 'left' ? -1 : 1); return e },
      update(dt, real) {
        warm = Math.max(0, warm - real)
        if (slowFor > 0) { slowFor -= real; if (slowFor <= 0) clock.want = 1 }
        stop = Math.max(0, stop - real); const step = stop > 0 ? dt * .04 : dt
        time += step; skills.tick(step)
        if (!hero.down) view.turn(number(input.look.x) * real * 2.7, number(input.look.y) * real * 1.9)
        const ox = hero.x, oy = hero.y, oz = hero.z
        if (hero.inCar) moveCar(step); else moveHero(step, real)
        if (hero.mood !== 'ko' && post.look.uHaze.value > 0) post.look.uHaze.value = Math.max(0, post.look.uHaze.value - real * 1.6)
        rifts(step)
        const moved = [hero.x - ox, hero.y - oy, hero.z - oz], jumped = Math.hypot(...moved) > 9
        foes.update(step, time, budget.below || warm > 0 && time > 5)
        if (ladder.tick(step)) { say(`Round ${ladder.round}. New night, new trouble.`); emit('ladder', {stage: ladder.stage, tier: 1, round: ladder.round}) }
        if (ladder.stage !== stageSeen) {
          stageSeen = ladder.stage; warm = 1.5
          if (stageSeen === 'big') say('The small ones ran to fetch the big ones.')
          if (stageSeen === 'titan') say('Something with wings is coming. You can fly now.')
          if (stageSeen === 'kaiju') say('The ground is moving. That is not an earthquake.')
          if (stageSeen === 'done') { score += 5000; say('The town still stands. Most of it.'); target = null }
          emit('ladder', {stage: stageSeen, tier: ladder.tier, round: ladder.round})
        }
        if (onFoot() && !hero.down) enterMode(fightMode())
        spots.length = 0; spots.push({x: car.x, z: car.z, l: 5.6}); if (onFoot() && hero.y < 2) spots.push({x: hero.x, z: hero.z, l: 3}); for (const f of foes.list) if (f.y < 3) spots.push({x: f.x, z: f.z, l: 5})
        const scares = foes.scares(), v = Math.hypot(car.vx, car.vz); if (v > 6) scares.push({x: car.x + car.vx * .35, z: car.z + car.vz * .35, r: 3.2 + v * .06}); if (stop > 0 && onFoot()) scares.push({x: hero.x, z: hero.z, r: 12})
        crowd.update(step, time, hero, scares, spots, camera.position)
        rebase()
        drawCar(); figures.update(step)
        if (!hero.inCar) { glow.position.set(hero.x + Math.sin(view.yaw), hero.y + 2.4, hero.z + Math.cos(view.yaw)); glow.intensity = 5; glow.color.set('#ffd9b8') }
        foes.crimes.slice(0, 3).forEach((c, k) => { const l = Math.hypot(c.x - hero.x, c.z - hero.z); if (!hero.away) fx.beam(c.x, c.z, 70, 1.1 + l * .012, c.kind === 'big' ? '#ff8a2a' : '#ff3a5a', Math.min(1.5, .25 + l * .012), k); if (l > 12 && Math.random() < real * 1.6) fx.ring(tmp.set(c.x, .2, c.z), 7, '#ff5a6a', 1) })
        town.update(step, hero, time, budget.below ? 1.2 : 3.4)
        view.update(real, {mode, x: hero.inCar ? car.x : hero.x, y: hero.y, z: hero.inCar ? car.z : hero.z, yaw: car.yaw, speed: hero.inCar ? Math.abs(car.speed) : Math.hypot(hero.vx, hero.vy, hero.vz), flying: hero.flying, cars: hero.inCar || hero.y > 9 ? null : crowd.cars, target: alive(target) ? target.p : null, garage: town.garage, ...(jumped ? {} : {dx: moved[0], dy: moved[1], dz: moved[2]})})
        // Who has just come out has the way out between them and the camera: not drawn until the camera is past it.
        if (rift.left > 0) for (const d of fx.discs) { const nx = Math.sin(d.rotation.y), nz = Math.cos(d.rotation.y), side = p => (p.x - d.position.x) * nx + (p.z - d.position.z) * nz; d.visible = !(side(camera.position) * side(hero.inCar ? car : hero) < 0 && d.position.distanceTo(camera.position) < 14) }
        marks(); fx.update(step)
        // The sun's box moves in steps of its own dots, so shadows do not crawl.
        focus.set(Math.round(hero.x / 4) * 4, 0, Math.round(hero.z / 4) * 4)
        views.resize(post.size.value.x, post.size.value.y)
        fx.discs.forEach(d => { d.material.uniforms.uSize.value.copy(post.size.value) })
        odd = !odd
        if (!budget.below || odd) views.street(camera, [...town.hidden, ...fx.discs])
        if (rift.left > 0 && !lean) [0, 1].forEach(n => { const a = fx.discs[n], b = fx.discs[1 - n]; a.updateMatrixWorld(); b.updateMatrixWorld(); const near = a.position.distanceTo(camera.position) < 90; if (near) views.rift(n, camera, plain(a), plain(b), [a, b]) })
        // They merge only before the hero's eyes, and not again before the new ones have had their fight.
        if (warm <= 0 && !document.hidden && budget.push(real) && onFoot()) { const m = foes.merge(); if (m) { say(m.give === 'big' ? 'They pile up into something bigger.' : 'They melt together. Oh no.'); emit('ladder', {stage: ladder.stage, tier: ladder.tier, round: ladder.round, merged: m}) } }
      },
      hud() {
        const here = hero.inCar ? car : hero, dirOf = o => { const a = Math.atan2(-(o.x - here.x), -(o.z - here.z)) - view.yaw; return Math.round(-Math.atan2(Math.sin(a), Math.cos(a)) * 100) / 100 }
        const t = alive(target) ? target : null
        return {
          mode, tier: ladder.tier, stage: ladder.stage, round: ladder.round, heat: Math.round(ladder.heat * 100) / 100, health: Math.round(hero.health), score, prompt, flight: ladder.flight, flying: hero.flying, speed: Math.round(hero.inCar ? Math.abs(car.speed) * 3.6 : Math.hypot(hero.vx, hero.vy, hero.vz) * 3.6),
          combo: hero.since < 1 ? hero.combo + 1 : 0, counter: hero.counter > 0, cleared: {...ladder.cleared}, alive: {...ladder.alive},
          target: t && {name: t.name ?? {small: 'Gang', big: 'Bruiser', titan: 'Flying titan'}[t.kind], kind: t.kind, health: Math.max(0, t.hp) / (t.max ?? t.k.hp), distance: Math.round(range(t)), inReach: range(t) < reach() && !above(t)},
          cooldowns: skills.resting, crimes: foes.crimes.map(c => ({dir: dirOf(c), distance: Math.round(Math.hypot(c.x - here.x, c.z - here.z)), title: c.title, kind: c.kind})),
          fps: Math.round(budget.fps), entities: foes.count + crowd.folk.length + crowd.cars.length + town.falling,
        }
      },
      dispose() {
        foes.dispose(); scene.remove(group); kit.dispose(); views.dispose(); beam.dispose(); glow.dispose()
        world.place.visible = saved.place; camera.fov = saved.fov; camera.updateProjectionMatrix(); clock.want = saved.clock; world.fog.density = saved.fog; world.sun.intensity = saved.sun; scene.environmentIntensity = saved.env
        ;['left', 'right', 'top', 'bottom'].forEach((k, i) => { world.sun.shadow.camera[k] = saved.shadow[i] }); world.sun.shadow.camera.updateProjectionMatrix()
        ;['uWarp', 'uFlash', 'uHeat', 'uHaze'].forEach((k, i) => { post.look[k].value = saved.look[i] }); post.look.uSplit.value.copy(saved.split)
      },
    }
  }
  const one = new THREE.Vector3(1, 1, 1), flat = [new THREE.Matrix4(), new THREE.Matrix4()], quat = new THREE.Quaternion(), where = new THREE.Vector3(), size = new THREE.Vector3()
  let flip = 0
  const plain = disc => { disc.matrixWorld.decompose(where, quat, size); return flat[flip = 1 - flip].compose(where, quat, one) }      // where it stands, without how wide it is

  return {
    input, focus,
    enter() { if (w) return; w = build() },
    leave() { if (!w) return; w.dispose(); w = null },
    update(dt, realDt) { w?.update(dt, realDt) },
    /** True when it did something. */
    act(name) {
      if (typeof name !== 'string') return false
      if (name.startsWith('customize:')) {
        const [, part, value] = name.split(':')
        if (!Object.hasOwn(GARAGE, part) || !GARAGE[part].includes(value)) return false
        chosen[part] = value; w?.dress()
        return true
      }
      return w?.act(name) ?? false
    },
    /** cast: false when the sign was read but the power is not ready. */
    sigil(points) { const s = readSigil(points); return s && {...s, cast: !!w?.act(SIGIL_CASTS[s.name])} },
    pose(landmarks, ms) { return w?.pose(landmarks, ms) ?? null },
    /** A drag on the picture, in radians like the arena's own camera; input.look is for a stick (-1..1). */
    look(dx, dy) { w?.view.turn(dx, dy) },
    set calm(on) { if (w) w.view.calm = !!on },
    hud() { return {...(w?.hud() ?? {mode: null}), garage: {parts: GARAGE, chosen: {...chosen}}} },
    on(event, fn) { if (!listeners.has(event)) listeners.set(event, new Set()); listeners.get(event).add(fn); return () => listeners.get(event).delete(fn) },
    dispose() { this.leave(); listeners.clear() },
    get inside() { return w },
  }
}
