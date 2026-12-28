// Who the hero fights: gangs at their crimes, bruisers, three flying monsters, one the size of a street. ladder.mjs says how many; here is what they do.
// Nobody strikes without a warning first (a wind-up, a red glow), and only two strike at the same time.
import * as THREE from 'spatial-three'
import {rng} from '../clips.mjs'
import {CELL, DIRS, KERB, cellAt, crimeSpot} from './maze.mjs'
import {pushOut} from './drive.mjs'
import {turnTo} from './crowd.mjs'
import {INK} from './kit.mjs'

const V = (x = 0, y = 0, z = 0) => new THREE.Vector3(x, y, z), G = 22
export const KINDS = Object.freeze({
  small: {hp: 2, size: 1, speed: 5.4, reach: 1.9, ring: 2.7, wind: .6, hurt: 7, r: .5, tall: 1.7, knock: 1, score: 100},
  big: {hp: 6, size: 1.72, speed: 4, reach: 3.3, ring: 3.6, wind: .85, hurt: 16, r: 1, tall: 3, knock: .62, score: 400},
  titan: {hp: 8, size: 12, hurt: 20, r: 3.6, score: 1500}, kaiju: {hp: 36, size: 66, hurt: 24, r: 9, score: 10000},
})
const FLYERS = ['camazotz', 'queen', 'leviathan'], GIANT = 'demon'
const CRIMES = ['A toll-booth robbery', 'A street brawl', 'Space Trolls shaking down squares', 'A noodle heist', 'Somebody is kicking in a shop', 'A snack-jacking']
// Weak points in the giant's own height: x, y, z forward.
export const PARTS = Object.freeze([{name: 'left knee', at: [.075, .25, .12]}, {name: 'right knee', at: [-.075, .25, .12]}, {name: 'chest', at: [0, .64, .17]}, {name: 'head', at: [0, .9, .16]}])

export function createFoes({maze, town, crowd, figures, fx, ladder, titans, stage, hero, tell, lean}) {
  const r = rng(maze.seed ^ 0xf0e5), list = [], crimes = [], shots = [], waves = [], tmp = V(), way = V(), at = V()
  let gone = false, wait = 1.5, story = 0, coming = 0, order = 0
  const flat = (a, b) => Math.hypot(a.x - b.x, a.z - b.z)
  const mark = f => { f.p.set(f.x, f.y + f.tall * .56, f.z); return f }

  // ---- arriving
  function person(kind, x, z, {drop = 0, crime = null, yaw = 0} = {}) {
    const k = KINDS[kind], style = kind === 'big' ? 'bruiser' : r() < .5 ? 'goon' : 'alien', fig = figures.add(style, Math.floor(r() * 9), k.size * (.94 + r() * .12))
    if (!fig) return null
    const f = {kind, k, fig, style, hp: k.hp, x, y: drop || KERB, z, vx: 0, vy: 0, vz: 0, yaw, mood: drop ? 'air' : 'busy', time: r() * 2, next: 1 + r() * 2, spin: 0, r: k.r, tall: k.tall, alive: true, p: V(), crime, n: order++, dropped: !!drop, bank: 0}
    fig.yaw = yaw; crime?.foes.push(f); list.push(f); ladder.arrived(kind); mark(f)
    return f
  }
  async function monster(kind, id, x, y, z) {
    coming++
    try {
      const t = await titans.summon(id, kind === 'kaiju' ? 'critical' : ['memory', 'info', 'warning'][list.length % 3])
      if (gone) return t.dispose()
      const k = KINDS[kind], f = {kind, k, t, hp: k.hp, x, y, z, vx: 0, vy: 0, vz: 0, yaw: Math.atan2(hero.x - x, hero.z - z), mood: 'enter', time: 0, next: 2.5 + r() * 2, r: k.r, tall: k.size, alive: true, p: V(), n: order++, angle: Math.atan2(z - hero.z, x - hero.x), tone: t.severity}
      t.root.scale.setScalar(k.size); stage.scene.add(t.blob)
      if (kind === 'kaiju') f.parts = PARTS.map((part, i) => ({kind: 'part', name: part.name, spec: part.at, hp: k.hp / PARTS.length, max: k.hp / PARTS.length, r: 3.4, alive: true, p: V(), whole: f, x: 0, y: 0, z: 0, i}))
      list.push(f); pose(f, 0)
      return f
    } finally { coming-- }
  }
  function crime(kind, count, from = hero) {
    const spot = crimeSpot(maze, from.x, from.z, from.yaw, hero.inCar ? 2 : 1, r), c = {...spot, foes: [], title: CRIMES[story++ % CRIMES.length], age: 0, kind}
    for (let n = 0; n < count; n++) { const a = n / count * 6.3 + r(), l = kind === 'big' ? 0 : 1.2 + r() * 1.8; person(kind, spot.x + Math.cos(a) * l, spot.z + Math.sin(a) * l, {crime: c, yaw: r() * 6}) }
    if (c.foes.length) { crimes.push(c); tell('say', kind === 'big' ? 'Something big is tearing up the street ahead.' : `${c.title}, ${hero.inCar ? 'two blocks' : 'one block'} ahead.`) }
  }

  /** A place in the street, a good way off, that the hero can see: a giant behind a tower frightens nobody. */
  function clearing() {
    let pick = null, most = -1
    const eye = V(hero.x, Math.max(6, hero.y + 2), hero.z)
    for (let n = 0; n < 48; n++) {
      const a = n * 2.4, l = 62 + n % 4 * 10, x = hero.x + Math.cos(a) * l, z = hero.z + Math.sin(a) * l, free = town.clear(eye, at.set(x, 40, z), 1) + town.clear(eye, at.set(x, 16, z), 1) + (maze.road(x, z) ? .6 : 0) + (-Math.sin(hero.yaw) * Math.cos(a) - Math.cos(hero.yaw) * Math.sin(a)) * .3
      if (free > most) { most = free; pick = {x, z} }
    }
    return pick
  }

  // ---- blows. power 1..3; way: unit vector
  function throwIt(f, dir, speed, lift) { Object.assign(f, {mood: 'air', time: 0, vx: dir.x * speed, vz: dir.z * speed, vy: lift, spin: 0, hits: 0}) }
  function over(f) {
    f.alive = false
    tell('score', f.k.score); ladder.beaten(f.kind)
    if (f.crime && f.crime.foes.every(o => !o.alive)) { crimes.splice(crimes.indexOf(f.crime), 1); tell('safe', f.crime) }
  }
  /** Returns true when that was the last blow. */
  function strike(f, power, dir, launch = false) {
    if (!f.alive) return false
    if (f.kind === 'part') {
      const w = f.whole
      f.hp -= power; w.hurt = 1; tell('heat', .03)
      if (f.hp > 0) return false
      f.alive = false; w.hp = w.parts.reduce((n, p) => n + Math.max(0, p.hp), 0)
      fx.burst(f.p, 12, '#ff9a5a'); fx.shell(f.p, 26, '#ffd9a0', .6, 2.2); fx.sparks(f.p, 40, '#ff8a3a', 22, 6); tell('shake', 1)
      Object.assign(w, {mood: 'stagger', time: 0})
      if (w.parts.some(p => p.alive)) tell('say', `The ${f.name} gives way.`)
      else { over(w); Object.assign(w, {mood: 'dying', time: 0}); tell('slow', .3, 1.6); tell('say', 'Down it comes!') }
      return true
    }
    f.hp -= power
    if (f.t) {
      f.hurt = 1; Object.assign(f, {mood: 'thrown', time: 0, vx: dir.x * (30 + power * 14), vy: dir.y * 26 + 3, vz: dir.z * (30 + power * 14)}); f.t.tint(f.tone)
      if (f.hp > 0) return false
      over(f); f.mood = 'dying'; f.time = 0; tell('slow', .4, .7)
      return true
    }
    f.fig.hurt = 1; f.fig.glow = 0; f.fig.heat = null
    if (f.hp <= 0 || launch) throwIt(f, dir, (13 + power * 6) * f.k.knock * (f.hp <= 0 ? 1.15 : 1), 4.5 + power * 1.6 + Math.max(0, dir.y) * 8)
    else Object.assign(f, {mood: 'reel', time: 0, vx: dir.x * 5 * f.k.knock, vz: dir.z * 5 * f.k.knock})
    if (f.crime) for (const o of f.crime.foes) if (o.mood === 'busy') o.mood = 'come'
    if (f.hp > 0) return false
    over(f)
    return true
  }
  function shoot(from, to, {speed = 17, size = .3, hurt = 7, colour = INK.lime, g = 0, wide = 0} = {}) {
    way.copy(to).sub(from); const l = way.length() || 1
    way.divideScalar(l)
    if (g) way.multiplyScalar(speed).setY(way.y + g * l / speed / 2); else way.multiplyScalar(speed)
    way.x += (r() - .5) * wide; way.z += (r() - .5) * wide
    shots.push({p: from.clone(), v: way.clone(), life: 5, size, hurt, colour, g, mine: false, trail: 0})
  }

  // ---- on the street
  function person1(f, dt, time) {
    const {k, fig} = f, dx = hero.x - f.x, dz = hero.z - f.z, l = Math.hypot(dx, dz) || 1, want = Math.atan2(-dx, -dz), high = hero.y - f.y > 3
    f.time += dt
    let speed = 0
    const go = (tx, tz, v) => { const a = tx - f.x, b = tz - f.z, m = Math.hypot(a, b); if (m < .2) return; const s = Math.min(v, m / Math.max(dt, .001)); f.x += a / m * s * dt; f.z += b / m * s * dt; f.yaw = turnTo(f.yaw, Math.atan2(-a, -b), dt * 9); speed = s }
    if (f.mood === 'busy') {
      fig.pose = f.kind === 'big' ? f.time % 2.6 < .5 ? 'smash' : f.time % 2.6 < 1.3 ? 'raise' : 'guard' : ['jeer', 'kick', 'guard', 'jeer', 'hook'][Math.floor(f.time / .55 + f.n) % 5]
      if (f.kind === 'big' && f.time % 2.6 < dt) { fx.ring(at.set(f.x, f.y, f.z), 4, '#ffb070', .5); fx.burst(at, 1.6) }
      if (!hero.inCar && l < 26) f.mood = 'come'
    } else if (f.mood === 'come') {
      if (hero.inCar || l > 60) { if (f.crime) go(f.crime.x + Math.cos(f.n) * 2, f.crime.z + Math.sin(f.n) * 2, 3); if (speed === 0) f.mood = 'busy' }
      else {
        const others = list.filter(o => o.fig && (o.mood === 'wind' || o.mood === 'strike')).length, a = f.n * 2.4 + time * .25, ring = f.next < .6 ? k.ring : k.ring + 2.6
        const tx = hero.x + Math.cos(a) * ring, tz = hero.z + Math.sin(a) * ring
        if (Math.hypot(tx - f.x, tz - f.z) > .5) go(tx, tz, k.speed * (l > 9 ? 1.25 : .75))
        if (l < 8) f.yaw = turnTo(f.yaw, want, dt * 10)
        f.next -= dt
        if (f.next < 0 && others < 2 && !hero.down) {
          if (!high && l < k.ring + 1.6) { f.mood = 'wind'; f.time = 0; f.ranged = false }
          else if (f.style !== 'goon' && l > 5 && l < 30) { f.mood = 'wind'; f.time = 0; f.ranged = true }
        }
      }
      fig.pose = speed > .6 ? 'run' : 'guard'; fig.pace = speed
    } else if (f.mood === 'wind') {
      fig.pose = f.kind === 'big' || f.ranged ? 'raise' : 'guard'; fig.glow = Math.min(1, f.time / k.wind); fig.heat = '#ff2a1a'; f.yaw = turnTo(f.yaw, want, dt * 8)
      if (f.time > k.wind) {
        f.mood = 'strike'; f.time = 0; f.done = false; f.side = r() < .5
        if (f.ranged) { shoot(tmp.set(f.x, f.y + f.tall * .8, f.z), at.set(hero.x, hero.y + 1.1, hero.z), {colour: f.fig.set.glow, size: .28 * k.size, hurt: k.hurt, speed: 17}); f.done = true }
      }
    } else if (f.mood === 'strike') {
      fig.pose = f.ranged ? 'cast' : f.kind === 'big' ? 'smash' : f.side ? 'cross' : 'kick'; fig.glow = Math.max(0, fig.glow - dt * 6)
      if (!f.ranged && f.time < .16) { f.x -= Math.sin(f.yaw) * 8.5 * dt; f.z -= Math.cos(f.yaw) * 8.5 * dt }
      if (!f.done && f.time > .13) {
        f.done = true
        if (f.kind === 'big') { fx.ring(at.set(f.x - Math.sin(f.yaw) * 1.5, f.y, f.z - Math.cos(f.yaw) * 1.5), 4.4, '#ff9a5a', .45); fx.burst(at, 2.2); tell('shake', .35) }
        const front = (dx * -Math.sin(f.yaw) + dz * -Math.cos(f.yaw)) / l
        if (l < k.reach && front > .2 && !high) hero.hurt(k.hurt, -Math.sin(f.yaw), -Math.cos(f.yaw), f.kind === 'big' ? 11 : 4)
      }
      if (f.time > .5) { f.mood = 'come'; f.next = 1.2 + r() * 2.2; fig.glow = 0; fig.heat = null }
    } else if (f.mood === 'reel') {
      fig.pose = 'reel'; const slow = Math.exp(-dt * 6); f.x += f.vx * dt; f.z += f.vz * dt; f.vx *= slow; f.vz *= slow
      if (f.time > .42) { f.mood = 'come'; f.next = .5 + r() }
    } else if (f.mood === 'air') {
      fig.pose = f.dropped ? 'land' : 'tumble'; f.vy -= G * dt; f.x += f.vx * dt; f.y += f.vy * dt; f.z += f.vz * dt
      const v = Math.hypot(f.vx, f.vz)
      if (!f.dropped) { fig.spin -= dt * Math.min(9, v * .5); f.yaw = v > 2 ? turnTo(f.yaw, Math.atan2(f.vx, f.vz), dt * 12) : f.yaw; if (v > 9 && (f.trail = (f.trail ?? 0) - dt) < 0) { f.trail = .045; fx.puff(tmp.set(f.x, f.y + 1, f.z), .7 * k.size, '#8a7f96', .5) } }
      const boxes = town.near(f.x, f.z, f.r + 1).filter(b => b.h > f.y + .5), hit = pushOut(f, f.r, boxes), into = hit ? -(f.vx * hit.nx + f.vz * hit.nz) : 0
      if (into > 1) {
        at.set(f.x - hit.nx * f.r, f.y + 1, f.z - hit.nz * f.r); fx.burst(at, 1.5 + into * .12); tell('shake', Math.min(.7, into * .03))
        if (into > 13 && !hit.box.fixed && town.collapse(hit.box, f.x, f.z, into * .5, f.y + 2)) { f.vx *= .45; f.vz *= .45; tell('wreck', hit.box) }
        else { f.vx += hit.nx * into * 1.4; f.vz += hit.nz * into * 1.4 }
        if (into > 7 && f.alive) f.hp = Math.max(1, f.hp - 1)
      }
      for (const o of list) if (o !== f && o.fig && o.alive && o.mood !== 'air' && v > 8 && !f.dropped && Math.hypot(o.x - f.x, o.z - f.z) < 1.3 && Math.abs(o.y - f.y) < 2) strike(o, 1, tmp.set(f.vx / v, .2, f.vz / v), true)
      const low = town.floor(f.x, f.z, f.y)
      if (f.y <= low) {
        f.y = low
        if (f.dropped) { f.dropped = false; f.mood = 'come'; f.next = 1; f.vx = f.vz = 0; fx.ring(at.set(f.x, low, f.z), 6, '#ffb070', .6); fx.burst(at, 3); tell('shake', .6) }
        else if (f.vy < -6 && v > 6) { f.vy *= -.35; f.vx *= .7; f.vz *= .7; fx.puff(at.set(f.x, low + .2, f.z), 1.3) }
        else { f.mood = 'down'; f.time = 0; fig.spin = 0; f.vy = 0; fx.puff(at.set(f.x, low + .2, f.z), 1.6 * k.size) }
      }
    } else if (f.mood === 'down') {
      fig.pose = 'down'; f.x += f.vx * dt; f.z += f.vz * dt; f.vx *= Math.exp(-dt * 5); f.vz *= Math.exp(-dt * 5)
      if (!f.alive && f.time > .7) { fx.sparks(tmp.set(f.x, f.y + .4, f.z), 14, f.fig.set.glow, 4, 4); fx.puff(tmp, 1.7 * k.size, f.fig.set.glow, .6); f.out = true }
      else if (f.time > 1) { f.mood = 'come'; f.next = .8 }
    } else if (f.mood === 'merge') {
      fig.pose = 'tumble'; const t = Math.min(1, f.time / .55); f.x += (f.to.x - f.x) * t * .3; f.z += (f.to.z - f.z) * t * .3; f.y += (f.to.y - f.y) * t * .3; fig.spin += dt * 14; fig.glow = t; fig.heat = '#ffffff'
      if (t >= 1) f.out = true
    }
    if (f.mood !== 'air' && f.mood !== 'merge') {
      const low = town.floor(f.x, f.z, f.y); f.y += (low - f.y) * Math.min(1, dt * 14)
      if (f.y > low + .6) { f.mood = 'air'; f.vx = f.vy = f.vz = 0 }
      pushOut(f, f.r, town.near(f.x, f.z, f.r + .5).filter(b => b.h > f.y + 1))
      for (const o of list) if (o !== f && o.fig && o.n < f.n && o.mood !== 'air') { const a = f.x - o.x, b = f.z - o.z, m = Math.hypot(a, b), d = f.r + o.r; if (m < d && m > .01) { f.x += a / m * (d - m) * .5; f.z += b / m * (d - m) * .5 } }
    }
    Object.assign(fig, {x: f.x, y: f.y, z: f.z, yaw: f.yaw})
    if (f.alive && flat(f, hero) > 185) { f.out = true; f.alive = false; ladder.left(f.kind); if (f.crime && f.crime.foes.every(o => !o.alive)) crimes.splice(crimes.indexOf(f.crime), 1) }
    mark(f)
  }

  // ---- monsters: they stand on f.y with their feet; the shape itself is bent by titan.mjs
  function pose(f, dt) {
    const n = f.t.now, S = f.k.size
    f.hurt = Math.max(0, (f.hurt ?? 0) - dt * 2.4); n.hurt = f.hurt
    f.t.root.position.x = f.x; f.t.root.position.z = f.z; f.t.root.rotation.y = f.yaw
    f.t.update(() => f.y + .1)
    const g = town.ground(f.x, f.z), away = Math.max(0, 1 - (f.y - g) / 55)
    f.t.blob.position.set(f.x, g + .06, f.z); f.t.blob.scale.setScalar(S * .34); f.t.blob.material.uniforms.k.value *= away
    f.p.set(f.x, f.y + S * .5, f.z)
    if (!f.parts) return
    const c = Math.cos(f.yaw), s = Math.sin(f.yaw)
    for (const p of f.parts) {                   // the same lean as in the shader, or the marks would float off
      const [x, y, z] = p.spec, a = -(n.slam * .62 - n.raise * .2 - n.hurt * .42) * y * .8, y1 = Math.cos(a) * y + Math.sin(a) * z, z1 = -Math.sin(a) * y + Math.cos(a) * z
      p.p.set(f.x + (x * c + z1 * s) * S, f.y + y1 * S, f.z + (-x * s + z1 * c) * S)
      p.x = p.p.x; p.y = p.p.y; p.z = p.p.z
    }
  }
  const smash = (f, reach, force) => { for (const b of town.near(f.x, f.z, reach).slice()) if (!b.fixed && b.h > f.y + 2 && town.collapse(b, f.x, f.z, force, f.y + 5)) tell('wreck', b, true) }
  function flyer(f, dt, time) {
    const n = f.t.now, l = Math.hypot(hero.x - f.x, hero.z - f.z) || 1, face = Math.atan2(hero.x - f.x, hero.z - f.z)
    f.time += dt; n.walk = .5; n.step += dt * 5
    const glide = (x, y, z, v) => { const k = 1 - Math.exp(-dt * 2.2); way.set(x - f.x, y - f.y, z - f.z); const m = way.length(); if (m > v) way.multiplyScalar(v / m); f.vx += (way.x - f.vx) * k; f.vy += (way.y - f.vy) * k; f.vz += (way.z - f.vz) * k }
    if (f.mood === 'enter' || f.mood === 'orbit') {
      f.angle += dt * .32; const R = 25 + (f.n % 3) * 5
      let y = Math.max(9, hero.y - 5 + (f.n % 3) * 4 + Math.sin(time * .9 + f.n) * 2)
      for (const b of town.near(f.x, f.z, 5)) y = Math.max(y, b.h < hero.y + 26 ? b.h + 2 : 0)
      glide(hero.x + Math.cos(f.angle) * R, y, hero.z + Math.sin(f.angle) * R, f.mood === 'enter' ? 40 : 20)
      f.yaw = turnTo(f.yaw, face, dt * 3); n.raise += (.25 + .2 * Math.sin(time * 3 + f.n) - n.raise) * dt * 4; n.slam *= Math.exp(-dt * 5)
      if (f.mood === 'enter' && f.time > 2) f.mood = 'orbit'
      f.next -= dt
      if (f.mood === 'orbit' && f.next < 0 && !hero.down && list.filter(o => o.t && /wind|charge/.test(o.mood)).length < 1) { f.mood = 'wind'; f.time = 0; f.charge = r() < .6 || l < 15; f.t.tint('critical') }
    } else if (f.mood === 'wind') {
      glide(f.x, f.y, f.z, 4); f.yaw = turnTo(f.yaw, face, dt * 5); n.raise += (1 - n.raise) * Math.min(1, dt * 7)
      if (f.time > .95) {
        f.mood = 'charge'; f.time = 0; f.done = false; f.fired = 0
        way.set(hero.x + hero.vx * .25 - f.x, hero.y + 1 - f.y - f.k.size * .5, hero.z + hero.vz * .25 - f.z).normalize(); f.dir = way.clone()
      }
    } else if (f.mood === 'charge') {
      n.raise *= Math.exp(-dt * 9); n.slam += (1 - n.slam) * Math.min(1, dt * 12)
      if (f.charge) {
        const v = 52 * Math.min(1, f.time * 5); f.vx = f.dir.x * v; f.vy = f.dir.y * v; f.vz = f.dir.z * v
        if (!f.done && Math.hypot(f.x - hero.x, f.y + f.k.size * .5 - hero.y - 1, f.z - hero.z) < f.r + 1.6) { f.done = true; hero.hurt(f.k.hurt, f.dir.x, f.dir.z, 20) }
        if (f.y < 6) smash(f, 2.5, 9)
      } else if (f.fired < 3 && f.time > f.fired * .24) { f.fired++; shoot(tmp.copy(f.p).addScaledVector(f.dir, f.r), at.set(hero.x + hero.vx * .4, hero.y + 1, hero.z + hero.vz * .4), {speed: 34, size: 1.1, hurt: 10, colour: '#ff7a2c', wide: 3}); fx.flare(tmp, 4, '#ff9a4a', .25) }
      if (f.time > (f.charge ? 1.25 : .9)) { f.mood = 'orbit'; f.next = 2.2 + r() * 2.4; f.t.tint(f.tone); f.angle = Math.atan2(f.z - hero.z, f.x - hero.x) }
    } else if (f.mood === 'thrown' || f.mood === 'dying') {
      const k = Math.exp(-dt * 1.7); f.vx *= k; f.vz *= k; f.vy = f.vy * k - (f.mood === 'dying' ? 16 * dt : 0)
      const mid = {x: f.x, z: f.z}, hit = pushOut(mid, f.r, town.near(f.x, f.z, f.r + 1).filter(b => b.h > f.y + 3)), v = Math.hypot(f.vx, f.vz)
      if (hit && v > 9 && town.collapse(hit.box, f.x, f.z, v * .3, f.y + 5)) { fx.burst(tmp.set(f.x - hit.nx * 3, f.y + 6, f.z - hit.nz * 3), 7); tell('shake', .8); tell('wreck', hit.box); f.vx *= .6; f.vz *= .6; if (f.alive) { f.hp = Math.max(1, f.hp - 1); f.hurt = 1 } }
      if (f.mood === 'dying') { n.shatter = Math.min(1, f.time / 1.5); if (f.time < 1.2 && r() < dt * 14) fx.sparks(tmp.copy(f.p).add(at.set(r() * 6 - 3, r() * 6 - 3, r() * 6 - 3)), 7, '#ff9a4a', 8, 5); if (f.time > 1.7) f.out = true }
      else if (f.time > .95) { f.mood = 'orbit'; f.next = Math.min(f.next, 1.5); f.angle = Math.atan2(f.z - hero.z, f.x - hero.x) }
    } else if (f.mood === 'merge') { n.shatter = Math.min(.9, f.time * 1.4); way.set(f.to.x - f.x, f.to.y - f.y, f.to.z - f.z).multiplyScalar(3); f.vx = way.x; f.vy = way.y; f.vz = way.z; if (f.time > .7) f.out = true }
    f.x += f.vx * dt; f.y = Math.max(town.ground(f.x, f.z) + .4, f.y + f.vy * dt); f.z += f.vz * dt
    pose(f, dt)
  }
  function giant(f, dt) {
    const n = f.t.now, dx = hero.x - f.x, dz = hero.z - f.z, l = Math.hypot(dx, dz) || 1, face = Math.atan2(dx, dz), limp = f.parts.slice(0, 2).filter(p => !p.alive).length
    f.time += dt
    if (f.mood === 'enter') { n.grow = Math.min(1, f.time / 2.6); f.y = 0; if (f.time > .6) smash(f, 5, 12); if (r() < dt * 12) fx.burst(tmp.set(f.x + (r() - .5) * 26, 0, f.z + (r() - .5) * 26), 7); tell('shake', .3); if (f.time > 3) f.mood = 'walk' }
    else if (f.mood === 'walk') {
      f.yaw = turnTo(f.yaw, face, dt * .7); n.raise *= Math.exp(-dt * 3); n.slam *= Math.exp(-dt * 3)
      const v = l > 34 ? 7.5 - limp * 2 : 0, before = Math.floor(n.step / Math.PI)
      n.walk += ((v ? 1 : .15) - n.walk) * dt * 2; n.step += dt * (v ? 2.3 : .8)
      f.x += Math.sin(f.yaw) * v * dt; f.z += Math.cos(f.yaw) * v * dt
      if (v && Math.floor(n.step / Math.PI) !== before) { tell('shake', .3); fx.burst(tmp.set(f.x, 0, f.z), 8); fx.ring(tmp, 18, '#9a8fa8', .7, .6) }
      smash(f, 6.5, 13)
      f.next -= dt
      if (f.next < 0 && !hero.down) { f.mood = 'wind'; f.time = 0; f.move = l > 62 ? 'hurl' : hero.y > 7 ? r() < .7 ? 'swipe' : 'hurl' : r() < .75 ? 'stomp' : 'hurl'; n.side = r() < .5 ? -1 : 1 }
    } else if (f.mood === 'wind') {
      f.yaw = turnTo(f.yaw, face, dt * 1.1); n.raise += (1 - n.raise) * Math.min(1, dt * 3.6); n.bind = Math.min(1, f.time)
      if (f.time > 1.15) { f.mood = 'blow'; f.time = 0; f.done = false }
    } else if (f.mood === 'blow') {
      n.raise *= Math.exp(-dt * 8); n.slam += (1 - n.slam) * Math.min(1, dt * 10); n.bind = 0
      if (!f.done && f.time > .2) {
        f.done = true
        const ax = f.x + Math.sin(f.yaw) * 20, az = f.z + Math.cos(f.yaw) * 20
        if (f.move === 'stomp') { waves.push({x: ax, z: az, r: 3, done: false}); fx.burst(tmp.set(ax, 0, az), 14); fx.ring(tmp, 80, '#ffb070', 2.3, 2.2); tell('shake', 1); for (const b of town.near(ax, az, 12).slice(0, 2)) if (town.collapse(b, ax, az, 14, 4)) tell('wreck', b, true) }
        if (f.move === 'swipe') { const reach = Math.hypot(hero.x - ax, hero.z - az); tell('shake', .5); fx.streak(tmp.set(f.x + Math.cos(f.yaw) * 22 * n.side, f.y + 44, f.z - Math.sin(f.yaw) * 22 * n.side), at.set(ax, f.y + 16, az), 7, '#ff6a4a', .35, 1.4); if (reach < 21 && hero.y < 52) hero.hurt(f.k.hurt, Math.sin(f.yaw), Math.cos(f.yaw), 26) }
        if (f.move === 'hurl') for (let k = 0; k < 3; k++) shoot(tmp.set(f.x + Math.sin(f.yaw) * 14 + (k - 1) * 7, f.y + 42, f.z + Math.cos(f.yaw) * 14), at.set(hero.x + hero.vx * .7, hero.y + 1, hero.z + hero.vz * .7), {speed: 40, size: 2.2, hurt: 14, colour: '#ff6a2c', g: 9, wide: 8})
      }
      if (f.time > 1.1) { f.mood = 'walk'; f.next = 1.8 + r() * 1.8 }
    } else if (f.mood === 'stagger') { n.raise *= Math.exp(-dt * 6); n.slam *= Math.exp(-dt * 6); n.bind = 0; f.hurt = Math.max(f.hurt, 1 - f.time / 2.4); f.y = -Math.sin(Math.min(1, f.time / 2.4) * Math.PI) * 5; if (f.time > 2.4) { f.y = 0; f.mood = 'walk'; f.next = .8 } }
    else if (f.mood === 'dying') {
      n.shatter = Math.min(1, f.time / 3.4); f.hurt = 1; f.y = -f.time * 2.5
      if (f.time < 3.2 && r() < dt * 16) { tmp.set(f.x + (r() - .5) * 30, 5 + r() * 55, f.z + (r() - .5) * 30); fx.burst(tmp, 6, '#6a5058'); fx.sparks(tmp, 12, '#ff8a4a', 16, 5); fx.shell(tmp, 9, '#ffb070', .4, 1.2) }
      if (f.time > 1 && f.time - dt <= 1) { smash(f, 13, 15); fx.ring(tmp.set(f.x, 0, f.z), 90, '#ffd9a0', 2.4, 2.4) }
      tell('shake', .4); if (f.time > 3.7) f.out = true
    }
    pose(f, dt)
  }
  const api = {
    list, crimes, shots, waves, strike, shoot,
    /** Everything that can be locked onto now. */
    targets() { const out = []; for (const f of list) if (f.alive && f.mood !== 'merge' && f.mood !== 'enter') { if (f.parts) out.push(...f.parts.filter(p => p.alive)); else out.push(f) } return out },
    get giant() { return list.find(f => f.parts && f.alive) },
    get count() { return list.length + shots.length },
    /** Is a blow about to land? Then a dodge now is a counter. */
    get danger() {
      return list.some(f => f.fig ? (f.mood === 'wind' && !f.ranged && f.time > f.k.wind - .38 || f.mood === 'strike' && !f.done) && flat(f, hero) < f.k.reach + 2.4 : f.mood === 'charge' && !f.done && Math.hypot(f.p.x - hero.x, f.p.y - hero.y, f.p.z - hero.z) < 24 || f.parts && f.mood === 'blow' && !f.done && f.move === 'swipe') ||
        shots.some(s => !s.mine && s.p.distanceTo(hero.mid) < s.v.length() * .3) || waves.some(w => !w.done && Math.abs(Math.hypot(w.x - hero.x, w.z - hero.z) - w.r) < 11)
    },
    scares() { const out = crimes.map(c => ({x: c.x, z: c.z, r: 15})); for (const f of list) out.push({x: f.x, z: f.z, r: f.parts ? 46 : f.t ? 18 : f.mood === 'air' ? 12 : 9}); return out },
    /** The picture is too slow: fewer, larger. */
    merge() {
      if (coming) return null                                      // one is still on its way: it has no place to merge from
      const m = ladder.merge()
      if (!m) return null
      const taken = list.filter(f => f.kind === m.kind && f.alive), to = V(taken.reduce((n, f) => n + f.x, 0) / taken.length, 7, taken.reduce((n, f) => n + f.z, 0) / taken.length)
      for (const f of taken) Object.assign(f, {alive: false, mood: 'merge', time: 0, to})
      crimes.length = 0
      fx.shell(to, 14, '#ffffff', .8, 2.6); fx.ring(to.clone().setY(.2), 20, '#c9a0ff', .9, 2)
      for (let k = 0; k < m.make; k++) { const a = k * 2.4; m.give === 'big' ? person('big', to.x + Math.cos(a) * 2.5, to.z + Math.sin(a) * 2.5, {drop: 9 + k * 4}) : (ladder.arrived(m.give), monster(m.give, m.give === 'titan' ? FLYERS[k % 3] : GIANT, to.x, m.give === 'titan' ? 16 : 0, to.z)) }
      return m
    },
    shift(x, z) { for (const f of [...list, ...crimes, ...waves]) { f.x += x; f.z += z; if (f.to) { f.to.x += x; f.to.z += z } } for (const s of shots) { s.p.x += x; s.p.z += z } },
    warm: () => Promise.all([...FLYERS, GIANT].map(id => titans.warm(id))),
    update(dt, time, slow) {
      wait -= dt
      const want = coming ? 0 : ladder.want(slow)
      if (want > 0 && wait <= 0 && !hero.away) {
        if (ladder.stage === 'small' && crimes.length < 2) { crime('small', Math.min(want, 5, 3 + Math.floor(r() * 3))); wait = 4 }
        else if (ladder.stage === 'big') { if (hero.inCar) { if (!crimes.length) crime('big', 1) } else { const a = r() * 6.3, spot = {x: hero.x + Math.cos(a) * 9, z: hero.z + Math.sin(a) * 9}; pushOut(spot, 1.2, town.near(spot.x, spot.z, 2)); person('big', spot.x, spot.z, {drop: 26}); if (ladder.alive.big === 1) tell('say', 'The big ones have noticed you.') } wait = 2.6 }
        else if (ladder.stage === 'titan') { const a = r() * 6.3; ladder.arrived('titan'); monster('titan', FLYERS[(ladder.cleared.titan + ladder.alive.titan) % 3], hero.x + Math.cos(a) * 80, 60, hero.z + Math.sin(a) * 80); wait = .9 }
        else if (ladder.stage === 'kaiju') { const s = clearing(); ladder.arrived('kaiju'); monster('kaiju', GIANT, s.x, 0, s.z); wait = 5 }
      }
      for (const f of list.slice()) { if (f.fig) person1(f, dt, time); else if (f.parts) giant(f, dt); else flyer(f, dt, time) }
      for (let i = list.length - 1; i >= 0; i--) if (list[i].out) { const f = list[i]; f.fig?.remove(); f.t?.dispose(); list.splice(i, 1) }
      for (let i = shots.length - 1; i >= 0; i--) {
        const s = shots[i]
        s.life -= dt; s.v.y -= s.g * dt; s.p.addScaledVector(s.v, dt)
        fx.block(s.p.x, s.p.y, s.p.z, s.size, s.size, s.size, s.colour, 4, time * 7 + i, time * 5)
        if ((s.trail -= dt) < 0) { s.trail = .035; fx.flare(s.p, s.size * 1.7, s.colour, .2, 1.6) }
        const b = town.near(s.p.x, s.p.z, s.size * .5).find(b => b.h > s.p.y), foe = s.mine && api.targets().find(t => t.p.distanceTo(s.p) < t.r + s.size + .4), me = !s.mine && !hero.inCar && s.p.distanceTo(hero.mid) < .75 + s.size * .6
        if (foe) strike(foe, 2, tmp.copy(s.v).normalize(), true)
        if (me && !hero.hurt(s.hurt, s.v.x / s.v.length(), s.v.z / s.v.length(), 5)) continue       // slipped past
        if (foe || me || b || s.p.y < town.ground(s.p.x, s.p.z) || s.life < 0) { fx.hit(s.p, tmp.set(0, 1, 0), .6 + s.size * .7, s.colour); if (s.size > 1) { fx.burst(s.p, 4); if (b && s.size > 2 && town.collapse(b, s.p.x - s.v.x, s.p.z - s.v.z, 8, s.p.y)) tell('wreck', b, true) } shots.splice(i, 1) }
      }
      for (let i = waves.length - 1; i >= 0; i--) {
        const w = waves[i], before = w.r, l = Math.hypot(hero.x - w.x, hero.z - w.z)
        w.r += dt * 33
        for (let k = 0; k < (lean ? 1 : 3); k++) { const a = r() * 6.3; if (r() < dt * 30) fx.puff(tmp.set(w.x + Math.cos(a) * w.r, .4, w.z + Math.sin(a) * w.r), 2.4, '#a08a98', .6) }
        if (!w.done && l < w.r && l >= before - 1) { w.done = true; if (hero.y < 2.4 && !hero.inCar) hero.hurt(18, (hero.x - w.x) / (l || 1), (hero.z - w.z) / (l || 1), 15) }
        for (const c of crowd.cars) if (!c.out && c.mood !== 'loose') { const m = Math.hypot(c.x - w.x, c.z - w.z); if (m < w.r && m >= before) crowd.knock(c, (c.x - w.x) / m * 9, 9, (c.z - w.z) / m * 9) }
        if (w.r > 78) waves.splice(i, 1)
      }
      for (const c of crimes) c.age += dt
    },
    dispose() { gone = true; for (const f of list) { f.fig?.remove(); f.t?.dispose() } list.length = crimes.length = shots.length = waves.length = 0 },
  }
  return api
}
