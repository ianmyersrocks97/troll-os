// The workers' bodies and their way through the blocks. What they do is decided in townie.js.
import {THREE, detail} from './stage.js'
import {W, D} from './room.js'
import {createTownie, assign} from './townie.js'
import {CRATES} from './plans.js'
import {colourOf} from './gods.js'

/** Steps from everywhere to one cell, one block up or down at a time. */
export function wayTo(room, goal, heights) {
  const far = new Int32Array(W * D).fill(-1), gx = Math.floor(goal.x), gz = Math.floor(goal.z), line = [gz * W + gx]
  far[line[0]] = 0
  for (let i = 0; i < line.length; i++) {
    const c = line[i], x = c % W, z = (c - x) / W
    for (const [a, b] of [[1, 0], [-1, 0], [0, 1], [0, -1]]) {
      const u = x + a, v = z + b, n = v * W + u
      if (u < 0 || v < 0 || u >= W || v >= D || far[n] >= 0 || heights[n] < 0 || Math.abs(heights[n] - heights[c]) > 1) continue
      far[n] = far[c] + 1; line.push(n)
    }
  }
  return far
}
/** Where one can stand, seen from the turf up: the lowest free place two blocks high. */
export function groundMap(room) {
  const h = new Int8Array(W * D)
  for (let z = 0; z < D; z++) for (let x = 0; x < W; x++) { let y = 1; while (y < 9 && !(room.solid(x, y - 1, z) && !room.solid(x, y, z) && !room.solid(x, y + 1, z))) y++; h[z * W + x] = y < 9 ? y : -1 }
  return h
}

export function createCrew({scene, room, lean, onState}) {
  const N = lean ? 5 : 8, geo = {}, grain = o => detail(new THREE.MeshStandardMaterial({roughness: .8, ...o}), {fragment: 'diffuseColor.rgb*=.8+.35*h21(floor(vIn.xy*22.)+floor(vIn.z*22.)*3.);'})
  const box = (w, h, d) => geo[[w, h, d]] ??= new THREE.BoxGeometry(w, h, d), skin = grain({color: '#e0a987'}), dark = grain({color: '#3b2b4d'}), wood = grain({color: '#a06f42'}), eye = new THREE.MeshBasicMaterial({color: '#160c22'})
  let heights = null, ways = new Map()
  const bots = Array.from({length: N}, (_, i) => {
    const bot = createTownie({id: i, onState}), root = new THREE.Group(), coat = grain({color: `hsl(${i * 47 + 20}, 45%, 42%)`}), hat = grain({color: '#fff'})
    // Local box UVs keep the weave attached to small moving workers. The
    // face and eyes are identity cues, even on a half-meter figure.
    coat.userData.semanticId = 142
    hat.userData.semanticId = 141
    dark.userData.semanticId = 155
    wood.userData.semanticId = 13
    skin.userData.preserveTexture = eye.userData.preserveTexture = true
    skin.userData.gridSymbols = eye.userData.gridSymbols = true
    const add = (g, m, x, y, z, to = root) => {
      const b = new THREE.Mesh(g, m)
      b.userData.semanticUV = true
      b.position.set(x,y,z)
      b.castShadow = !lean
      to.add(b)
      return b
    }
    const limb = (x, y, w, h, m) => { const p = new THREE.Group(); p.position.set(x, y, 0); add(box(w, h, w), m, 0, -h / 2, 0, p); root.add(p); return p }
    const legs = [limb(-.13, .42, .18, .42, dark), limb(.13, .42, .18, .42, dark)], arms = [limb(-.34, .88, .15, .44, coat), limb(.34, .88, .15, .44, coat)]
    add(box(.5, .5, .3), coat, 0, .67, 0); add(box(.42, .4, .38), skin, 0, 1.13, 0); add(box(.5, .08, .5), hat, 0, 1.36, 0); add(box(.34, .2, .32), hat, 0, 1.48, 0)
    add(box(.06, .08, .02), eye, -.1, 1.14, .195); add(box(.06, .08, .02), eye, .1, 1.14, .195)
    const tool = new THREE.Group(); add(box(.05, .5, .05), wood, 0, -.45, .2, tool); add(box(.3, .13, .13), dark, 0, -.45, .46, tool); arms[1].add(tool); tool.children[0].rotation.x = Math.PI / 2
    const crate = add(box(.42, .42, .42), wood, 0, .8, .42), alarm = new THREE.Mesh(new THREE.CylinderGeometry(.09, .3, 14, 8, 1, true), new THREE.MeshBasicMaterial({color: '#ff3b5c', transparent: true, opacity: .4, side: THREE.DoubleSide, depthWrite: false}))
    alarm.position.y = 8.6; root.add(alarm)
    const rest = {x: 27 + i % 4 * 2.6, z: 38.5 + Math.floor(i / 4) * 2.4}
    root.position.set(rest.x, 4, rest.z); scene.add(root)
    const hit = new THREE.Mesh(box(.9, 1.7, .9), new THREE.MeshBasicMaterial({visible: false})); hit.position.y = .85; hit.userData.bot = bot; root.add(hit)
    return Object.assign(bot, {root, pos: root.position.clone(), legs, arms, tool, crate, alarm, hat, hit, rest, stride: 0, moving: false, stand: {x: Math.cos(i * 2.4) * 1.5, z: Math.sin(i * 2.4) * 1.5}})
  })
  const ground = (x, z) => { const n = Math.min(D - 1, Math.max(0, Math.floor(z))) * W + Math.min(W - 1, Math.max(0, Math.floor(x))); return heights[n] < 0 ? 4 : heights[n] }
  /** One step towards a place; true once there. No way through the blocks: straight on, over them. */
  function go(bot, to, dt, speed) {
    const p = bot.pos, dx = to.x - p.x, dz = to.z - p.z, d = Math.hypot(dx, dz)
    if (d < .35) { bot.moving = false; return true }
    const key = Math.floor(to.x) + ',' + Math.floor(to.z)
    if (!ways.has(key)) { if (ways.size > 40) ways.clear(); ways.set(key, wayTo(room, to, heights)) }
    const far = ways.get(key), x = Math.floor(p.x), z = Math.floor(p.z), here = far[z * W + x]
    let tx = to.x, tz = to.z
    if (here > 1) { let best = here; for (const [a, b] of [[1, 0], [-1, 0], [0, 1], [0, -1]]) { const u = x + a, v = z + b, n = u < 0 || v < 0 || u >= W || v >= D ? -1 : far[v * W + u]; if (n >= 0 && n < best) { best = n; tx = u + .5; tz = v + .5 } } }
    const ex = tx - p.x, ez = tz - p.z, e = Math.hypot(ex, ez) || 1, s = Math.min(e, speed * dt)
    p.x += ex / e * s; p.z += ez / e * s; bot.turn = Math.atan2(ex, ez); bot.moving = true
    return false
  }
  return {
    bots, relay() { heights = groundMap(room); ways.clear() }, ground,
    assign(jobs, slots) { assign(bots, jobs, Math.min(slots, N)) },
    busy: () => bots.filter(b => b.job && b.state !== 'BLOCKED').length,
    update(dt, {speed, eye, still}) {
      for (const b of bots) {
        b.moving = false
        const at = p => ({x: p.x + b.stand.x * (p === CRATES ? .4 : 1), z: p.z + b.stand.z * (p === CRATES ? .4 : 1)})
        b.step(dt, {crates: CRATES, go: (p, h) => go(b, at(p), h, speed)})
        if (b.state === 'IDLE') go(b, b.rest, dt, speed * .6)
        const p = b.pos, y = ground(p.x, p.z), d = p.distanceTo(eye)
        p.y += (y - p.y) * Math.min(1, dt * 14)
        b.crate.visible = b.carrying && (b.state === 'DEPOSIT' || b.moving); b.alarm.visible = b.state === 'BLOCKED'
        // Under memory pressure a distant one goes on working (pos) but is not drawn moving (root).
        if (still === 'all' || still === 'far' && d > 12) continue
        b.root.position.copy(p)
        const works = b.state === 'WORK' && !b.moving && b.job.state === 'running'
        b.stride += dt * (b.moving ? speed * 3.4 : 1.6)
        if (!b.moving && b.job && b.state === 'WORK') b.turn = Math.atan2(b.job.site.x - p.x, b.job.site.z - p.z)
        if (!b.moving && ['REPORT', 'BLOCKED', 'IDLE'].includes(b.state) && d < 14) b.turn = Math.atan2(eye.x - p.x, eye.z - p.z)
        if (b.turn !== undefined) b.root.rotation.y += Math.atan2(Math.sin(b.turn - b.root.rotation.y), Math.cos(b.turn - b.root.rotation.y)) * Math.min(1, dt * 9)
        const s = Math.sin(b.stride), swing = b.moving ? .7 : 0
        b.legs[0].rotation.x = s * swing; b.legs[1].rotation.x = -s * swing
        b.arms[0].rotation.x = b.crate.visible ? -1.3 : b.state === 'BLOCKED' ? -2.7 + s * .2 : -s * swing; b.arms[1].rotation.x = b.crate.visible ? -1.3 : works ? -1.5 + Math.abs(Math.sin(b.stride * 3.2)) * 1.4 : b.state === 'REPORT' ? -2.6 + Math.sin(b.stride * 5) * .3 : s * swing
        b.recoil = Math.max(0,(b.recoil || 0)-dt*3.5)
        b.root.rotation.x = -.28*b.recoil
        b.root.rotation.z = .12*b.recoil
        b.tool.visible = b.state === 'WORK'
        if (b.job) b.hat.color.set(colourOf(b.job.god))
      }
    },
  }
}
