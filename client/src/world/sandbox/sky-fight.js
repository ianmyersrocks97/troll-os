// Sky Fist: flying and fighting in the air, after the aerial arena fighters. Rules only: no three.js, no drawing, so node can test it.
// It exists between the spell that lifts him off and the sign that sets him down. Outside that time nothing here runs and nothing is locked on.
// A foe is a monster of gta-monsters.js ({x, y, z, vx, vy, vz, arch}) or a bare point {x, y, z} (glitch, Kraken), which can be hit but not thrown.
export const KI = 100, CEILING = 58, REACH = 2.5
export const COST = Object.freeze({behind: 14, vanish: 16, dodge: 12, block: 6, blast: 4, beam: 22, boost: 9})
const clamp = (v, lo, hi) => Math.min(hi, Math.max(lo, v)), CHEST = 1.2
export const centre = f => ({x: f.x, y: f.y + (f.arch ? f.arch.height * .5 : 0), z: f.z})
export const girth = f => f.arch ? Math.max(.5, f.arch.height * .26) : f.tall ? 4.6 : .5
/** What a blow at the end of a string does, by the way he leans into it. */
export const finisherFor = ({strafe = 0, ahead = 0, rise = 0}) => rise > .4 ? 'up' : rise < -.4 || ahead < -.4 ? 'down' : strafe < -.4 ? 'gut' : strafe > .4 ? 'sweep' : 'knock'

/** p: his feet, moved by whoever calls step() except when he vanishes. hurt(foe, damage) tells whether it fell.
 *  smash(at, radius, force) knocks buildings about and says how many blocks broke. fits(x, y, z): is there room for him.
 *  onHit(foe, damage): a blow got through. fx(name, at, more): everything to see and hear. */
export function createSkyFight({p, ground, enemies, hurt, smash = () => 0, fits = () => true, onHit = () => {}, fx = () => {}, say = () => {}, random = Math.random}) {
  const v = {x: 0, y: 0, z: 0}, shots = []
  let on = false, ki = KI, mode = 'free', t = 0, run = null, lock = null, lost = 0, combo = 0, since = 9, stop = 0, was = {}, input = {}
  let charge = 0, aiming = 0, guardT = 9, safe = 0, prey = null, preyT = 0, clash = null, tapped = -9, clock = 0, crash = 0, turnFast = false, leader = null, blows = 0
  const body = () => ({x: p.x, y: p.y + CHEST, z: p.z})
  const to = (a, b) => { const x = b.x - a.x, y = b.y - a.y, z = b.z - a.z, d = Math.hypot(x, y, z) || 1e-6; return {x: x / d, y: y / d, z: z / d, d} }
  const near = f => REACH + girth(f), gap = f => to(body(), centre(f)).d
  const set = (m, o = null) => { mode = m; t = 0; run = o }
  const go = (d, speed) => { v.x = d.x * speed; v.y = d.y * speed; v.z = d.z * speed }
  const mood = (f, m, secs = 0) => { if (f?.arch) { f.sky = {...f.sky, mode: m, left: secs, t: 0} } }
  const spend = n => ki >= n && (ki -= n, true)

  // ---------------------------------------------------------------- whom he is locked on
  function sense() {
    const eye = body(), look = input.look ?? {x: 0, y: 0, z: -1}
    let best = null, least = Infinity
    for (const f of enemies()) { const d = to(eye, centre(f)), a = 1 - (d.x * look.x + d.y * look.y + d.z * look.z); if (d.d < 60 && d.d * (1 + a) < least) { least = d.d * (1 + a); best = f } }
    if (best && best !== lock) { turnFast = false; fx('lock', centre(best)) }
    return lock = best
  }
  function next() {
    const list = enemies().filter(f => gap(f) < 60).sort((a, b) => gap(a) - gap(b))
    fx('sense', body()); lost = 0
    if (list.length) { lock = list[(list.indexOf(lock) + 1) % list.length]; fx('lock', centre(lock)) }
    return lock
  }
  /** Through a wall, or thrown out of sight: the eye lets go and has to find it again. */
  const loosen = secs => { if (lock) { lock = null; lost = secs } }

  // ---------------------------------------------------------------- blows he deals
  /** Behind it, in no time. False when there is no room to stand. */
  function vanish(f) {
    const c = centre(f), way = Math.hypot(f.vx ?? 0, f.vy ?? 0, f.vz ?? 0) > 6 ? to({x: 0, y: 0, z: 0}, {x: f.vx, y: f.vy, z: f.vz}) : to(body(), c), r = near(f) * .92
    const at = {x: c.x + way.x * r, y: Math.min(CEILING, c.y + way.y * r - CHEST), z: c.z + way.z * r}
    at.y = Math.max(at.y, ground(at.x, at.z) + .6)
    if (!fits(at.x, at.y, at.z)) return false
    const departed = {x:p.x, y:p.y, z:p.z}
    fx('vanish', body()); p.x = at.x; p.y = at.y; p.z = at.z; go(way, 0); fx('vanish', body(), {departed})
    safe = .3; lock = f; lost = 0; turnFast = true; set('free')
    if (f.arch) f.sky = {...f.sky, back: .7}
    return true
  }
  function finish(f, how, damage = 2, name = null) {
    const d = to(body(), centre(f)), flat = Math.hypot(d.x, d.z) || 1, e = {x: d.x / flat, z: d.z / flat}, k = f.arch ? clamp(3.6 / f.arch.height, .4, 1) : 0
    const down = hurt(f, damage, d)
    combo = 0; since = 0; stop = f.arch ? .17 : .05                // the world waits while the fist goes out (arm-moves.js), then bites
    fx('boom', centre(f), {dir: how === 'up' ? {x: 0, y: 1, z: 0} : how === 'down' ? {x: 0, y: -1, z: 0} : d, how, power: damage, foe: f}); fx('hands', null, {n: how === 'up' ? 3 : how === 'gut' ? 2 : 1, heavy: true})
    if (name) say(name)
    if (!f.arch || down) { prey = null; return }
    if (how === 'gut') { f.vx = f.vy = f.vz = 0; mood(f, 'stun', 1.4); return }
    const push = {knock: [d.x * 34, d.y * 24 + 5, d.z * 34], up: [e.x * 6, 34, e.z * 6], down: [e.x * 7, -40, e.z * 7], sweep: [-e.z * 26 + e.x * 9, 4, e.x * 26 + e.z * 9]}[how]
    f.vx = push[0] * k; f.vy = push[1] * k; f.vz = push[2] * k
    mood(f, 'thrown'); prey = f; preyT = 1.7
  }
  function blow(f) {
    if (f.sky?.mode === 'guard' && !(f.sky.back > 0)) { since = 0; fx('block', centre(f)); fx('hands', null, {n: 1 + combo % 2}); return 'blocked' }
    combo = since < .95 ? combo + 1 : 1; since = 0
    if (combo >= 4) { finish(f, finisherFor(input)); return 'finisher' }
    const down = hurt(f, 1, to(body(), centre(f)))
    fx('hit', centre(f), {foe: f}); fx('hands', null, {n: 1 + (combo + 1) % 2})
    if (f.arch && !down) { f.vx = f.vy = f.vz = 0; if (++blows % 7 === 6 && random() < .5) mood(f, 'guard', 1.1); else mood(f, 'stun', .42) }
    return 'light'
  }
  function smashBlow(f, k) { if (f.sky?.mode === 'guard') say('Guard broken!'); finish(f, finisherFor(input), 2 + Math.round(3 * k)) }
  /** He flies at it and does something when he is there. kind: snap (free, short), home (costs ki), chase (free, after a throw). */
  function fly(kind, f, then = null) { lock = f; lost = 0; set(kind, {f, then}) }

  function attack() {
    if (!on) return null
    if (clash) { clash.power += .062; fx('hands', null, {n: 1 + ++clash.n % 2}); fx('hit', clash.at); return 'clash' }
    if (mode === 'knock' || since < .12 || mode === 'behind') return null
    const f = lock ?? (lost > 0 ? null : sense())
    if (!f) return 'air'
    // The very moment its fist comes: for nothing, and it is he who stands behind it.
    if (f.sky?.mode === 'wind' && f.sky.left < .2 && vanish(f)) { finish(f, finisherFor(input), 3, 'Super counter!'); return 'counter' }
    if (prey === f && preyT > 0) {
      if (ki >= COST.vanish && vanish(f)) { ki -= COST.vanish; finish(f, finisherFor(input)); return 'pinball' }
      fly('chase', f, () => finish(f, finisherFor(input))); return 'chase'
    }
    const d = gap(f)
    if (d <= near(f) + .5) return blow(f)
    fly(d < 15 ? 'snap' : 'home', f, () => blow(f))
    return mode
  }
  /** A pellet, or a beam when he held it. */
  function shoot(k) {
    const from = body(), look = input.look ?? {x: 0, y: 0, z: -1}, f = lock
    if (k > .4 && spend(COST.beam)) {
      if (f && (f.sky?.mode === 'aim')) return struggle(f, 'beam')
      const at = f ? centre(f) : {x: from.x + look.x * 40, y: Math.max(ground(from.x + look.x * 40, from.z + look.z * 40) + .5, from.y + look.y * 40), z: from.z + look.z * 40}
      fx('beam', from, {to: at}); stop = .05; smash(at, 3, 13)
      if (f) finish(f, 'knock', 3)
      return
    }
    if (!spend(COST.blast)) return fx('empty', from)
    const at = f ? null : {x: from.x + look.x * 32, y: Math.max(ground(from.x + look.x * 32, from.z + look.z * 32) + .3, from.y + look.y * 32), z: from.z + look.z * 32}, d = f ? gap(f) : 32
    const shot = {f, at, left: d / 62}
    shots.push(shot); fx('shot', from, {to: () => shot.f ? centre(shot.f) : shot.at, secs: shot.left}); fx('hands', null, {n: 1 + shots.length % 2})
  }

  // ---------------------------------------------------------------- two forces meet
  function struggle(f, kind) { clash = {f, kind, power: .5, n: 0, t: 0, at: null}; set('free'); lock = f; charge = aiming = 0; mood(f, 'clash'); say(kind === 'beam' ? 'Beam clash! Punch, punch, punch!' : 'Fist clash! Punch, punch, punch!') }
  function wrestle(dt) {
    const f = clash.f, a = body(), b = centre(f)
    if (!enemies().includes(f)) { clash = null; return }
    clash.t += dt; clash.power -= dt * clamp(.16 + (f.arch?.height ?? 2) * .018, .16, .34)
    const k = clamp(clash.power, 0, 1); clash.at = {x: a.x + (b.x - a.x) * k, y: a.y + (b.y - a.y) * k, z: a.z + (b.z - a.z) * k}
    go({x: 0, y: 0, z: 0}, 0); fx('clash', clash.at, {from: a, to: b, kind: clash.kind})
    if (clash.power < 1 && clash.power > 0 && clash.t < 6) return
    const won = clash.power >= .5; clash = null
    if (won) finish(f, 'knock', 4, 'You win the clash!')
    else { mood(f, 'chase'); f.sky.cd = 1.5; onHit(f, f.arch?.damage ?? 1); knock(to(centre(f), body()), 30) }
  }

  // ---------------------------------------------------------------- blows he takes
  function knock(d, speed) { set('knock'); go({x: d.x, y: d.y * .35, z: d.z}, speed); v.y += 1.5; combo = 0; charge = aiming = 0; prey = null; fx('knock', body()) }
  function recover() { set('free'); v.x *= .15; v.y *= .15; v.z *= .15; safe = .25; fx('recover', body()); return true }
  /** kind: jab, rush or beam. What became of it. */
  function struck(f, kind) {
    if (!on || safe > 0 || mode === 'behind' || clash) return 'miss'
    if (input.guard && guardT < .24 && ki >= COST.dodge && vanish(f)) {
      ki -= COST.dodge
      const war = f.sky.war = (f.sky.war ?? 0) + 1
      if (war < 4 && random() < .5) {                        // it does the same to him, each time faster
        const d = to(centre(f), body()), c = body(), r = near(f)
        f.x = c.x + d.x * r; f.z = c.z + d.z * r; f.y = Math.max(ground(f.x, f.z), c.y - f.arch.height * .5)
        fx('vanish', centre(f)); mood(f, 'wind', Math.max(.26, .46 - war * .06)); say(`Vanish war ×${war}!`)
      } else { mood(f, 'stun', .9); f.sky.war = 0 }
      return 'dodge'
    }
    const d = to(centre(f), body())
    if (input.guard && kind !== 'rush' && spend(COST.block)) { go(d, 7); fx('block', body()); return 'block' }
    onHit(f, f.arch?.damage ?? 1)
    if (charge > .15 && kind === 'jab') return 'armour'
    knock(d, kind === 'jab' ? 15 : 30)
    if (f.sky) f.sky.cd = 2.6 + random()                       // his turn now: he gets back up before it comes again
    return 'hit'
  }

  // ---------------------------------------------------------------- one step of him. dt is his own time.
  function step(dt, now) {
    input = now; clock += dt; t += dt; since += dt; guardT = now.guard ? was.guard ? guardT + dt : 0 : 9
    safe = Math.max(0, safe - dt); preyT = Math.max(0, preyT - dt); crash -= dt
    const list = enemies(), pressed = n => now[n] && !was[n], let_go = n => !now[n] && was[n]
    if (lock && (!list.includes(lock) || gap(lock) > 75)) lock = null
    if (lost > 0) { if ((lost -= dt) <= 0) sense() } else if (!lock && list.length) sense()
    for (let i = shots.length - 1; i >= 0; i--) {
      const s = shots[i]; if ((s.left -= dt) > 0) continue
      shots.splice(i, 1)
      const at = s.f ? centre(s.f) : s.at
      if (!s.f) smash(at, 1.8, 8); else if (list.includes(s.f)) { const busy = ['aim', 'wind', 'coil'].includes(s.f.sky?.mode); if (s.f.sky?.mode !== 'guard' && !hurt(s.f, 1, to(body(), at)) && busy) mood(s.f, 'stun', .6) }
      fx('pop', at)
    }
    if (clash) { wrestle(dt); was = {...now}; return out() }

    if (mode === 'knock') {
      if (pressed('dash') || now.rise > 0 && !(was.rise > 0) && t > .12) recover()
    } else {
      if (pressed('dash')) {
        const twice = clock - tapped < .3; tapped = clock
        if (prey && preyT > 0 && list.includes(prey)) { const f = prey; fly('chase', f, () => finish(f, finisherFor(input))) }
        else if (twice && lock && spend(COST.behind)) { const c = centre(lock), b = body(); set('behind', {f: lock, a: Math.atan2(b.x - c.x, b.z - c.z), r: Math.hypot(b.x - c.x, b.z - c.z), y: p.y, side: now.strafe < 0 ? -1 : 1}); fx('dash', b) }
        else if (now.strafe || now.ahead < 0) side(now.strafe, now.ahead)
        else fly('home', lock)
      }
      if (now.lean && now.lean !== was.lean) side(now.lean, 0)
      if (let_go('dash') && mode === 'home' && !run.then) set('free')
      if (now.heavy) { if (!charge) fx('hands', null, {n: 1, ready: true}); const c = charge; charge = Math.min(1, charge + dt / .8); if (charge >= 1 && c < 1) fx('full', body()) }
      else if (charge) { const k = charge, f = lock; charge = 0; if (f && gap(f) < near(f) + 4 + 12 * k) gap(f) <= near(f) + .5 ? smashBlow(f, k) : fly('snap', f, () => smashBlow(f, k)); else fx('hands', null, {n: 1, heavy: true}) }
      if (now.shot) aiming += dt; else if (aiming) { const k = aiming; aiming = 0; shoot(k) }
    }
    move(dt, now)
    const floor = ground(p.x, p.z) + .6
    if (p.y + v.y * dt < floor) v.y = Math.max(v.y, (floor - p.y) / Math.max(dt, .008) * .25)
    if (p.y > CEILING) v.y = Math.min(v.y, 0)
    ki = clamp(ki + dt * (now.charge && mode === 'free' ? 36 : mode === 'free' ? 5 : 0), 0, KI)
    if (now.charge && mode === 'free') fx('aura', body(), {dt})
    was = {...now}
    return out()
  }
  /** A short burst. Whoever is just swinging or taking aim at him loses him. */
  function side(strafe, ahead) {
    const r = input.right, l = input.look, d = {x: r.x * strafe + l.x * ahead, y: l.y * ahead, z: r.z * strafe + l.z * ahead}, n = Math.hypot(d.x, d.y, d.z) || 1
    set('dash', {d: {x: d.x / n, y: d.y / n, z: d.z / n}}); fx('dash', body())
    for (const f of enemies()) if (f.sky && ['wind', 'aim', 'rush'].includes(f.sky.mode)) f.sky.miss = .55
  }
  function plough(speed) {
    if (speed < 20 || crash > 0) return 0
    crash = .08
    const s = Math.hypot(v.x, v.y, v.z) || 1, at = {x: p.x + v.x / s * 1.6, y: p.y + CHEST, z: p.z + v.z / s * 1.6}, n = smash(at, 2.6, 11)
    if (n) fx('through', at)
    return n
  }
  function move(dt, now) {
    if (mode === 'knock') {
      const k = Math.exp(-1.5 * dt); v.x *= k; v.y *= k; v.z *= k
      if (plough(Math.hypot(v.x, v.y, v.z)) > 2) loosen(1.1)
      if (t > 1.15) set('free')
    } else if (mode === 'dash') {
      go(run.d, 30 * (1 - t * 2)); if (t > .2) set('free')
    } else if (mode === 'behind') {
      const {f, a, r, y, side: s} = run, k = Math.min(1, t / .34), e = k * k * (3 - 2 * k), c = centre(f), q = a + Math.PI * e * s, far = Math.max(r, near(f) * 1.5) * (1 - e) + near(f) * .9 * e, high = y + (Math.max(c.y - CHEST, ground(c.x, c.z) + .6) - y) * e
      const w = Math.max(dt, .004); v.x = clamp((c.x + Math.sin(q) * far - p.x) / w, -90, 90); v.z = clamp((c.z + Math.cos(q) * far - p.z) / w, -90, 90); v.y = clamp((high - p.y) / w, -60, 60)
      fx('speed', body(), {v, dt})
      if (k >= 1) { go(v, 0); set('free'); if (f.arch) { f.sky = {...f.sky, back: 1}; if (f.sky.mode !== 'thrown') mood(f, 'stun', .5) } }
    } else if (mode === 'home' || mode === 'snap' || mode === 'chase') {
      const f = run.f, fast = mode === 'chase' ? 58 : mode === 'snap' ? 36 : Math.min(48, 22 + t * 60), b = body()
      if (f && !enemies().includes(f)) { set('free'); return }
      if (mode === 'home' && !spend(COST.boost * dt)) { say('Out of ki. Hold E to charge.'); set('free'); return }
      const d = f ? to(b, centre(f)) : {...now.look, d: 99}
      if (f && d.d <= near(f) + .35) {
        const then = run.then, how = mode; go(d, 0); set('free')
        if (then) then(); else if (f.sky?.mode === 'rush') struggle(f, 'rush'); else if (how === 'home') { hurt(f, 1, d); stop = .06; fx('boom', centre(f), {dir: d, how: 'knock', power: 1, foe: f}); if (f.arch) { f.vx = d.x * 16; f.vy = 4; f.vz = d.z * 16; mood(f, 'thrown'); prey = f; preyT = 1.2 } }
        return
      }
      go(d, f ? Math.min(fast, (d.d - near(f)) / Math.max(dt, .004) + 2) : fast)
      if (p.y < ground(p.x + d.x * 3, p.z + d.z * 3) + 1) v.y = Math.max(v.y, 7)        // over a hill, not into it
      fx('speed', b, {v, dt}); plough(fast)
      if (p.y - ground(p.x, p.z) < 3.2) fx('dust', {x: p.x, y: ground(p.x, p.z) + .1, z: p.z})
      if (t > 2.6) set('free')
    } else {
      const slow = charge || now.guard || now.charge ? .35 : 1, sx = now.strafe * 11 * slow, az = now.ahead * 14 * slow
      const w = {x: now.right.x * sx + now.look.x * az, y: now.look.y * az + now.rise * 9 * slow + Math.sin(clock * 1.7) * .22, z: now.right.z * sx + now.look.z * az}
      if (lock && gap(lock) <= near(lock) && now.ahead > 0) { w.x -= now.look.x * az; w.y -= now.look.y * az; w.z -= now.look.z * az }
      const k = Math.min(1, dt * (now.strafe || now.ahead || now.rise ? 7 : 3.2)); v.x += (w.x - v.x) * k; v.y += (w.y - v.y) * k; v.z += (w.z - v.z) * k
      // Left and right go round it, at the same distance.
      if (lock && now.strafe && !now.ahead) { const d = to(body(), centre(lock)); if (d.d > near(lock)) { const pull = (v.x * now.right.x + v.z * now.right.z) ** 2 / d.d * dt; v.x += d.x * pull; v.z += d.z * pull } }
    }
  }
  function out() {
    const close = lock && gap(lock) < near(lock) + 2
    return {v, look: lock ? centre(lock) : null, fast: turnFast, fov: clash ? 60 : {home: 94, chase: 98, snap: 86, behind: 92, knock: 84, dash: 84}[mode] ?? (input.charge || charge ? 82 : close ? 66 : 74), bank: mode === 'dash' || mode === 'behind' ? -(input.strafe || input.lean || run?.side || 0) * 9 : -(input.strafe || 0) * 3}
  }

  // ---------------------------------------------------------------- one monster in the air. True: it was moved here.
  function pilot(m, dt) {
    if (!on) { m.sky = null; return false }
    const c = centre(m), b = body(), d = to(c, b)
    if (d.d > 95) { m.sky = null; return false }
    const s = m.sky ??= {mode: 'chase', left: 0, t: 0, cd: .8 + random() * 1.4}, h = m.arch.height, low = ground(m.x, m.z)
    s.t += dt; s.left -= dt; s.cd = (s.cd ?? 1) - dt; s.back = Math.max(0, (s.back ?? 0) - dt); s.miss = Math.max(0, (s.miss ?? 0) - dt)
    m.pose = {pitch: 0, roll: 0}
    if (!s.back && s.mode !== 'thrown') { const want = Math.atan2(d.x, d.z); m.yaw += Math.atan2(Math.sin(want - m.yaw), Math.cos(want - m.yaw)) * Math.min(1, dt * 7) }
    const drift = (vx, vy, vz, k = 5) => { const e = Math.min(1, dt * k); m.vx += (vx - m.vx) * e; m.vy += (vy - m.vy) * e; m.vz += (vz - m.vz) * e }
    const hangs = () => drift(0, 0, 0, 6)
    switch (s.mode) {
      case 'thrown': {
        const k = Math.exp(-.95 * dt), speed = Math.hypot(m.vx, m.vy, m.vz); m.vx *= k; m.vy = m.vy * k - 5 * dt; m.vz *= k
        m.pose = {pitch: -.9, roll: s.t * 9}
        if (speed > 12 && (s.crash = (s.crash ?? 0) - dt) <= 0) {
          s.crash = .08
          if (smash(c, 1.6 + h * .3, speed * .5)) { fx('through', c); if (!s.wall) { s.wall = true; if (hurt(m, 1, d)) return false; if (lock === m && random() < .35) loosen(.8) } }
        }
        if (speed < 7 && s.t > .25 || s.t > 1.7) { s.mode = 'chase'; s.cd = .6 + random() * .7; s.wall = false; s.war = 0 }
        break
      }
      case 'stun': case 'guard': hangs(); m.pose = s.mode === 'guard' ? {pitch: .3, roll: 0} : {pitch: -.35, roll: Math.sin(s.t * 40) * .12}; if (s.left <= 0) { s.mode = 'chase'; s.cd = .5 + random() * .6 } break
      case 'clash': hangs(); m.pose.pitch = .35; if (!clash) s.mode = 'chase'; break
      case 'wind':                                                // the arm goes back: time to dodge, block or counter
        hangs(); m.pose.pitch = -.4
        if (s.left <= 0) { fx('swing', c, {foe: m}); s.mode = 'chase'; s.cd = 1.7 + random() * 1.3; if (!(s.miss > 0) && d.d < near(m) + 1.2) struck(m, 'jab') }
        break
      case 'coil': hangs(); m.pose.pitch = -.5; fx('gather', c, {dt, foe: m}); if (s.left <= 0) { s.mode = 'rush'; s.t = 0; s.way = d; fx('dash', c) } break
      case 'rush': {
        if (!(s.miss > 0)) { const e = Math.min(1, dt * 6); s.way = to({x: 0, y: 0, z: 0}, {x: s.way.x + (d.x - s.way.x) * e, y: s.way.y + (d.y - s.way.y) * e, z: s.way.z + (d.z - s.way.z) * e}) }
        m.vx = s.way.x * 34; m.vy = s.way.y * 34; m.vz = s.way.z * 34; m.pose.pitch = 1.1
        if (d.d < near(m) + 1 && !(s.miss > 0)) { if (mode === 'home') { struggle(m, 'rush'); break } s.mode = 'chase'; s.cd = 1.4; m.vx *= .1; m.vy *= .1; m.vz *= .1; struck(m, 'rush') } else if (s.t > 1.3) { s.mode = 'chase'; s.cd = 1 }
        break
      }
      case 'aim':                                                 // it gathers light; where it aims is fixed a moment before it fires
        hangs(); m.pose.pitch = -.25; fx('gather', c, {dt, foe: m, beam: true})
        if (s.left > .28 || !s.at) s.at = b
        if (s.left <= 0) { const wide = to(s.at, b).d; fx('foebeam', c, {to: s.at, foe: m}); s.at = null; s.mode = 'chase'; s.cd = 2 + random(); if (wide < 2.6 && !(s.miss > 0)) struck(m, 'beam') }
        break
      default: {
        // One comes at him, the others circle and wait, or it would be a brawl nobody can read.
        // The one he looks at has the first turn; what he cannot see keeps its distance.
        if (lock?.arch && lock.sky?.mode !== 'thrown') leader = lock
        else if (!enemies().includes(leader) || leader.sky?.mode === 'thrown') leader = m
        const mine = leader === m, fast = m.arch.speed * 1.5 + 5, q = m.phase * .16 + (m.uid?.length ?? 0) + (m.x * 7 % 3)
        if (mine) {
          if (d.d > near(m) + .4) { const k = Math.min(fast, (d.d - near(m)) * 3 + 1); drift(d.x * k, clamp(d.y * d.d * 2.5, -fast, fast), d.z * k) } else drift(0, d.y * d.d * 2, 0, 8)
          if (s.cd <= 0) {
            if (d.d < near(m) + 1) { s.mode = 'wind'; s.left = .52 }
            else if (d.d > 13) { const beam = random() < .42; s.mode = beam ? 'aim' : 'coil'; s.left = beam ? 1.15 : .5; s.at = null }
            if (s.cd < -3) leader = null
          }
        } else {
          const r = 11 + h, x = b.x + Math.sin(q) * r - c.x, y = b.y + 2 + Math.sin(q * 2.3) * 3 - c.y, z = b.z + Math.cos(q) * r - c.z; drift(clamp(x * 1.6, -fast, fast), clamp(y * 1.6, -fast, fast), clamp(z * 1.6, -fast, fast), 3)
          if (s.cd <= 0) { s.cd = 2.5 + random() * 3; if (random() < .3 && d.d > 8 && !clash) { s.mode = 'aim'; s.left = 1.3; s.at = null } }
        }
        m.pose.pitch = clamp(Math.hypot(m.vx, m.vz) * .03, 0, .5)
      }
    }
    m.x += m.vx * dt; m.y += m.vy * dt; m.z += m.vz * dt
    const floor = ground(m.x, m.z)
    if (m.y < floor) {
      if (s.mode === 'thrown' && m.vy < -10) { fx('crater', {x: m.x, y: floor, z: m.z}, {power: clamp(-m.vy / 34, .4, 1.2), foe: m}); m.vy *= -.3; m.vx *= .4; m.vz *= .4; if (hurt(m, 2, d)) return false; stop = Math.max(stop, .06) } else m.vy = Math.max(0, m.vy)
      m.y = floor
    }
    return true
  }

  return {
    get on() { return on }, get ki() { return ki }, get mode() { return mode }, get lock() { return lock }, get lost() { return lost > 0 }, get clash() { return clash }, get charge() { return charge }, get prey() { return preyT > 0 ? prey : null }, get combo() { return combo },
    /** Real seconds in; how fast everything runs right now. A heavy blow holds the picture for a few frames. */
    pace(real) { if (stop <= 0) return 1; stop -= real; return .03 },
    takeOff() { if (on) return false; on = true; ki = KI; set('free'); go({x: 0, y: 1, z: 0}, 24); lock = null; lost = .5; combo = 0; since = 9; was = {}; fx('takeoff', body()); return true },
    /** The only way down. After this nothing tracks anybody. */
    land() { if (!on) return false; on = false; for (const f of enemies()) if (f.sky) f.sky = null; set('free'); lock = prey = clash = leader = null; lost = preyT = charge = aiming = stop = 0; shots.length = 0; fx('land', body()); return true },
    attack, step, pilot, next, struck,
  }
}
