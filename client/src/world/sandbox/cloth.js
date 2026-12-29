// Simulated capes and banners use the shared surface press.
export const CLOTH_CELL_PX = 7        // tallest a weave character gets, in CSS pixels (a near world cell is 11)
const LADDER = Math.SQRT2               // character sizes step by this, so they stay put on the cloth while you walk
const STEP = 1 / 60, ITER = 5, ACTIVE_M = 48, CLOSE_M = 16, DAMP = .982, GRAVITY = 9.8

const clamp = (v, a, b) => v < a ? a : v > b ? b : v

/** Which character size (metres on the cloth) to print at a distance, and how far the next size up has faded in. */
export function clothCell(distance, pxPerMetreAtOne, cellPx = CLOTH_CELL_PX) {
  const want = cellPx * Math.max(.2, distance) / Math.max(1, pxPerMetreAtOne), level = Math.log(want) / Math.log(LADDER), floor = Math.floor(level)
  return {cell: LADDER ** floor, blend: clamp((level - floor - .7) / .3, 0, 1)}
}

/** cols x rows nodes, node 0 at the top left. Top row is pinned. Pure numbers, no three.js. */
export function createClothSim({cols, rows, width, height, stiff = 1, gather = 1}) {
  const n = cols * rows, p = new Float32Array(n * 3), q = new Float32Array(n * 3), pins = new Float32Array(cols * 3), links = []
  const at = (x, y) => y * cols + x, sx = width / (cols - 1), sy = height / (rows - 1), diag = Math.hypot(sx, sy)
  for (let y = 0; y < rows; y++) for (let x = 0; x < cols; x++) {
    if (y + 1 < rows) links.push([at(x, y), at(x, y + 1), sy, 1])
    if (x + 1 < cols) links.push([at(x, y), at(x + 1, y), sx, 1])
    if (x + 1 < cols && y + 1 < rows) links.push([at(x, y), at(x + 1, y + 1), diag, .35], [at(x + 1, y), at(x, y + 1), diag, .35])
    // One whole fold stays gathered, a little looser towards the hem: this is what keeps the folds running down the cloth.
    if (gather < 1 && x + 4 < cols) links.push([at(x, y), at(x + 4, y), sx * 4 * Math.min(1, gather * (1.02 + .3 * y / rows)), .5])
    if (y + 2 < rows) links.push([at(x, y), at(x, y + 2), sy * 2, .12 * stiff])
  }
  const count = links.length, A = Int32Array.from(links, l => l[0] * 3), B = Int32Array.from(links, l => l[1] * 3), REST = Float32Array.from(links, l => l[2]), WA = new Float32Array(count), WB = new Float32Array(count)
  links.forEach(([a, b, , s], i) => { const wa = a < cols ? 0 : 1, wb = b < cols ? 0 : 1, sum = wa + wb || 1; WA[i] = wa * s / sum; WB[i] = wb * s / sum })
  const TOP = Math.sqrt(GRAVITY * height) * STEP   // the push that swings a cloth this long out to about 60 degrees; harder blows go no further, so a cape never flies flat
  const FAST = clamp(TOP * .9, .035, .14)          // nor does a wearer who spins round on his heel
  let time = 0, placed = false
  const sim = {
    cols, rows, width, height, p, q, pins, count: n,
    /** Hang it straight down from the pins. */
    settle() {
      for (let y = 0; y < rows; y++) for (let x = 0; x < cols; x++) { const i = at(x, y) * 3; p[i] = q[i] = pins[x * 3]; p[i + 1] = q[i + 1] = pins[x * 3 + 1] - y * sy; p[i + 2] = q[i + 2] = pins[x * 3 + 2] }
      placed = true
    },
    impulse(x, y, z, radius, push) {
      for (let i = cols * 3; i < n * 3; i += 3) {
        const dx = p[i] - x, dy = p[i + 1] - y, dz = p[i + 2] - z, d = Math.hypot(dx, dy, dz)
        if (d >= radius) continue
        const k = push * (1 - d / radius) * STEP / (d || 1)
        const mx = p[i] - q[i] + dx * k, my = p[i + 1] - q[i + 1] + dy * k * .3, mz = p[i + 2] - q[i + 2] + dz * k, cut = Math.min(1, TOP / (Math.hypot(mx, my, mz) || 1))
        q[i] = p[i] - mx * cut; q[i + 1] = p[i + 1] - my * cut; q[i + 2] = p[i + 2] - mz * cut
      }
    },
    /** wind: [x, y, z] m/s2; bodies: [{x, y, z, r}] that cloth cannot enter. */
    step(wind, bodies, floorY) {
      if (!placed) sim.settle()
      // Teleported or respawned: carry the whole cloth along instead of snapping it across the city.
      if (Math.hypot(pins[0] - p[0], pins[1] - p[1], pins[2] - p[2]) > .4) sim.settle()
      time += STEP
      for (let i = cols * 3; i < n * 3; i += 3) {
        const node = i / 3, u = node % cols / cols, v = Math.floor(node / cols) / rows
        const gust = .55 + .45 * Math.sin(time * 1.7 + u * 3.1 + v * 2.2) + .35 * Math.sin(time * 4.3 - u * 6 + v * 5)
        for (let a = 0; a < 3; a++) {
          const speed = clamp((p[i + a] - q[i + a]) * DAMP, -FAST, FAST), acc = wind[a] * gust * (.3 + v) - (a === 1 ? GRAVITY : 0)
          q[i + a] = p[i + a]; p[i + a] += speed + acc * STEP * STEP
        }
      }
      for (let k = 0; k < ITER; k++) {
        p.set(pins)
        for (let l = 0; l < count; l++) {
          const i = A[l], j = B[l], dx = p[j] - p[i], dy = p[j + 1] - p[i + 1], dz = p[j + 2] - p[i + 2], d = Math.sqrt(dx * dx + dy * dy + dz * dz) + 1e-6
          const f = (d - REST[l]) / d, a = f * WA[l], b = f * WB[l]
          p[i] += dx * a; p[i + 1] += dy * a; p[i + 2] += dz * a
          p[j] -= dx * b; p[j + 1] -= dy * b; p[j + 2] -= dz * b
        }
        for (const o of bodies) for (let i = cols * 3; i < n * 3; i += 3) {
          const dx = p[i] - o.x, dy = p[i + 1] - o.y, dz = p[i + 2] - o.z, d2 = dx * dx + dy * dy + dz * dz
          if (d2 >= o.r * o.r) continue
          const d = Math.sqrt(d2) || 1e-6, f = o.r / d
          p[i] = o.x + dx * f; p[i + 1] = o.y + dy * f; p[i + 2] = o.z + dz * f
        }
      }
      if (Number.isFinite(floorY)) for (let i = cols * 3; i < n * 3; i += 3) if (p[i + 1] < floorY) p[i + 1] = floorY
    },
  }
  return sim
}

/** Gathers a wide cloth onto a short rail: folds of four threads, deep enough that the top edge keeps its true length. */
export const pleatDepth = (cols, clothWidth, rail) => Math.sqrt(Math.max(0, clothWidth ** 2 - rail ** 2)) / (cols - 1)

export function createClothSystem({THREE, scene, ground = null, lean = false}) {
  const group = new THREE.Group(), all = [], wind = [0, 0, 0]
  group.name = 'cloth'; scene.add(group)
  let left = 0, clock = 0, turn = 0

  function add({cols, rows, width, height, colour, pin, bodies = () => [], visible = () => true, windScale = 1, gather = 1}) {
    const sim = createClothSim({cols, rows, width, height, gather}), n = sim.count, g = new THREE.BufferGeometry()
    const uv = new Float32Array(n * 2), index = []
    for (let i = 0; i < n; i++) { uv[i * 2] = i % cols / (cols - 1); uv[i * 2 + 1] = 1 - Math.floor(i / cols) / (rows - 1) }
    for (let y = 0; y + 1 < rows; y++) for (let x = 0; x + 1 < cols; x++) { const a = y * cols + x; index.push(a, a + cols, a + 1, a + 1, a + cols, a + cols + 1) }
    const position = new THREE.BufferAttribute(new Float32Array(n * 3), 3).setUsage(THREE.DynamicDrawUsage)
    g.setAttribute('position', position)
    g.setAttribute('normal', new THREE.BufferAttribute(new Float32Array(n * 3), 3).setUsage(THREE.DynamicDrawUsage))
    g.setAttribute('uv', new THREE.BufferAttribute(uv, 2))
    g.setIndex(index)
    const material = new THREE.MeshLambertMaterial({color: colour, side: THREE.DoubleSide})
    material.userData.surface = 'Canvas Tent / Sail'
    const mesh = new THREE.Mesh(g, material)
    mesh.userData.semanticUV = true
    mesh.frustumCulled = false; mesh.castShadow = mesh.receiveShadow = !lean; group.add(mesh)
    const item = {sim, mesh, pin, bodies, visible, windScale, centre: new THREE.Vector3(), ready: false,
      dispose() { mesh.removeFromParent(); g.dispose(); material.dispose(); all.splice(all.indexOf(item), 1) }}
    item.write = () => {
      position.array.set(sim.p); position.needsUpdate = true
      g.computeVertexNormals()
    }
    all.push(item)
    return item
  }

  const v = new THREE.Vector3(), w = new THREE.Vector3(), side = new THREE.Vector3(), back = new THREE.Vector3()
  return {
    group, all, add,
    /** A cape from shoulder to shoulder. root: a posed pack (J_Bip_ bones). It is gathered at the top, so it falls in folds. */
    addCape(root, {colour = '#b3122e', length = .84, full = 1.6, visible = () => root.visible} = {}) {
      const bone = name => root.getObjectByName('J_Bip_' + name), [L, R, neck, chest, hips, foot] = ['L_UpperArm', 'R_UpperArm', 'C_Neck', 'C_UpperChest', 'C_Hips', 'L_Foot'].map(bone)
      if (!L || !R || !neck || !hips || !foot) return null
      root.updateMatrixWorld(true)
      const span = L.getWorldPosition(v).distanceTo(R.getWorldPosition(w)), tall = neck.getWorldPosition(v).y - foot.getWorldPosition(w).y, girth = (root.userData.girth || .13) * root.scale.y
      const knees = ['L_LowerLeg', 'R_LowerLeg'].map(bone).filter(Boolean), solid = [chest ?? neck, hips, ...knees], cols = 17, rows = lean ? 11 : 15, spots = solid.map(() => ({x: 0, y: 0, z: 0, r: 0}))
      return add({cols, rows, width: span * full, height: tall * length, colour, visible, windScale: .55, gather: .94 / full,
        pin(pins) {
          L.getWorldPosition(v); R.getWorldPosition(w); side.subVectors(v, w); const wide = span * .94; side.normalize(); back.set(side.z, 0, -side.x).normalize()   // his own left x up = his front; the cape hangs behind
          neck.getWorldPosition(v).lerp(w.copy((chest ?? neck).getWorldPosition(w)), .25)
          const flat = root.getWorldDirection(w); if (back.dot(flat) > 0) back.negate()
          for (let x = 0; x < cols; x++) {
            const u = x / (cols - 1) * 2 - 1, pleat = (Math.sin(x * Math.PI / 2) + 1) * pleatDepth(cols, span * full, wide)
            pins[x * 3] = v.x + side.x * -u * wide * .5 + back.x * (girth * (.95 - .75 * u * u) + pleat)
            pins[x * 3 + 1] = v.y - u * u * wide * .2 + span * .16
            pins[x * 3 + 2] = v.z + side.z * -u * wide * .5 + back.z * (girth * (.95 - .75 * u * u) + pleat)
          }
        },
        bodies() { solid.forEach((b, i) => { b.getWorldPosition(v); Object.assign(spots[i], {x: v.x, y: v.y, z: v.z, r: girth * (i < 2 ? 1.3 : 1.05)}) }); return spots }})
    },
    /** A banner from a pole. yaw: which way it faces. */
    addBanner({x, y, z, yaw = 0, width = 1.6, height = 3.8, colour = '#b3122e', visible}) {
      const cols = 17, rows = lean ? 13 : 17, dx = Math.cos(yaw), dz = -Math.sin(yaw)
      return add({cols, rows, width: width * 1.5, height, colour, visible, gather: 1 / 1.5, pin(pins) {
        for (let i = 0; i < cols; i++) { const u = i / (cols - 1) - .5, pleat = Math.sin(i * Math.PI / 2) * pleatDepth(cols, width * 1.5, width); pins[i * 3] = x + dx * u * width + -dz * pleat; pins[i * 3 + 1] = y - (1 - Math.cos(i * Math.PI / 2)) * .02; pins[i * 3 + 2] = z + dz * u * width + dx * pleat }
      }})
    },
    /** A blow, a spell or somebody shoving through. */
    impulse(at, radius = 3, push = 6) { for (const c of all) if (c.ready) c.sim.impulse(at.x, at.y, at.z, radius, push) },
    /** walkers: [{x, y, z, r}] everybody who may brush against a banner. */
    update(dt, eye, {walkers = [], frozen = false} = {}) {
      if (!frozen) clock += dt
      left = Math.min(left + (frozen ? 0 : dt), STEP * 3)
      const steps = Math.floor(left / STEP + 1e-6); left -= steps * STEP
      const breeze = 1.1 + .8 * Math.sin(clock * .37) + .5 * Math.sin(clock * 1.13 + 2)
      turn++
      for (const [order, c] of all.entries()) {
        const shown = c.visible(); c.mesh.visible = shown
        if (!shown) { c.ready = false; continue }
        c.pin(c.sim.pins)
        c.centre.set(c.sim.pins[0], c.sim.pins[1] - c.sim.height * .5, c.sim.pins[2])
        const away = c.centre.distanceTo(eye)
        // Far cloth is worked at every third frame, one step at a time: slower swaying, which nobody can tell from there.
        const mine = away < CLOSE_M ? steps : (turn + order) % 3 ? 0 : Math.min(1, steps)
        if (c.ready && c.drawn && (away > ACTIVE_M || !mine)) continue
        if (!c.ready) { c.sim.settle(); c.ready = true; for (let i = 0; i < 40; i++) c.sim.step([0, 0, 0], c.bodies()) }
        else if (mine) {
          const own = c.bodies(), near = own.length ? own : walkers.filter(o => Math.hypot(o.x - c.centre.x, o.z - c.centre.z) < 4)
          wind[0] = breeze * 1.9 * c.windScale; wind[1] = 0; wind[2] = breeze * 1.3 * c.windScale
          const floor = ground ? ground(c.centre.x, c.centre.z) + .03 : NaN
          for (let i = 0; i < mine; i++) c.sim.step(wind, near, floor)
        }
        c.write(); c.drawn = true
      }
    },
    dispose() { for (const c of [...all]) c.dispose(); group.removeFromParent() },
  }
}
