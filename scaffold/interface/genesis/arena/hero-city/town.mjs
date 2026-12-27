// The town as a thing you can drive through, stand on and break: lots, houses, signs, lamps, the garage, and houses coming down.
import * as THREE from 'spatial-three'
import {rng} from '../clips.mjs'
import {createPieces, FIXED, MOVING, RESTING} from '../pieces.mjs'
import {N, CELL, WORLD, ROAD, EDGE, KERB, DIRS, mod, wrapDelta, cellAt} from './maze.mjs'
import {pushOut} from './drive.mjs'
import {HOUSES, fracture, mesh as faces} from './blocks.mjs'
import {parts, INK} from './kit.mjs'
import {wallMaterial, rubbleMaterial, streetMaterial, PIECES} from './street.mjs'

const BLADES = ['TROLL', 'NOODLE', 'ARCADE', 'HOTEL', 'SNACKS', 'RAMEN', 'KARAOKE', 'LAMPS', 'HIVE', 'PAWN', 'TACOS', 'CINEMA', 'GYM 24H', 'BAR', 'HEX', 'ROBOTS'], SHOPS = ['HEX COLA', 'TROLL MART', 'NOODLE BAR', 'OPEN 24H', 'TROLL & GO', 'SQUARE MEALS', 'ALIEN DINER', 'LAMP REPAIR']
const BOARDS = [['DRIVE', 'FOREVER'], ['3 TROLLS', 'FOR 2'], ['HEX COLA', 'NOW WITH HEX'], ['KAIJU COVER?', 'ASK US FIRST'], ['STAY', 'SQUARE'], ['TROLLS WELCOME', 'FEES APPLY'], ['SMASHED?', 'WE REBUILD'], ['HERO GARAGE', 'NO QUESTIONS']]
const GLOW = [INK.cyan, INK.pink, INK.gold, INK.crimson, INK.lime, INK.violet, INK.orange]
const SKINS = ['#5b2f27', '#6d4436', '#3f3047', '#4c4a5e', '#6b5a4c', '#2f4148', '#59424f', '#39324c', '#73604f']

function signAtlas() {                           // red: letters and tubes, green: the plate behind
  const c = document.createElement('canvas'), g = c.getContext('2d'), rects = {blade: [], shop: [], board: []}
  c.width = c.height = 2048
  g.fillStyle = '#000'; g.fillRect(0, 0, 2048, 2048); g.textAlign = 'center'; g.textBaseline = 'middle'
  const plate = (list, x, y, w, h, style) => { list.push([x / 2048, 1 - (y + h) / 2048, w / 2048, h / 2048]); g.fillStyle = `rgb(0,${style % 3 === 0 ? 70 : 24},0)`; g.fillRect(x + 3, y + 3, w - 6, h - 6); g.lineWidth = 7; g.strokeStyle = '#f00'; if (style % 4 !== 1) g.strokeRect(x + 13, y + 13, w - 26, h - 26) }
  const write = (text, x, y, most, size) => { g.font = `700 ${size}px Glyph, monospace`; const w = g.measureText(text).width; if (w > most) g.font = `700 ${Math.floor(size * most / w)}px Glyph, monospace`; g.fillStyle = '#f00'; g.fillText(text, x, y) }
  BLADES.forEach((t, i) => { const x = i % 16 * 128; plate(rects.blade, x, 0, 128, 768, i); const step = Math.min(118, 700 / t.length); [...t].forEach((ch, k) => write(ch, x + 64, 384 + (k - (t.length - 1) / 2) * step, 96, Math.min(104, step * 1.02))) })
  SHOPS.forEach((t, i) => { const x = i % 4 * 512, y = 768 + Math.floor(i / 4) * 128; plate(rects.shop, x, y, 512, 128, i); write(t, x + 256, y + 68, 440, 84) })
  BOARDS.forEach(([a, b], i) => {
    const x = i % 4 * 512, y = 1024 + Math.floor(i / 4) * 256, r = rng(i + 40)
    plate(rects.board, x, y, 512, 256, i * 3)
    for (let k = 0; k < 9; k++) { g.fillStyle = `rgba(${i % 2 ? 90 : 0},${60 + r() * 120},0,.35)`; g.beginPath(); g.arc(x + 40 + r() * 430, y + 30 + r() * 196, 12 + r() * 46, 0, 7); g.fill() }
    write(a, x + 256, y + 94, 440, 98); write(b, x + 256, y + 186, 430, 58)
  })
  const t = new THREE.CanvasTexture(c)
  t.anisotropy = 8
  return {texture: t, rects}
}

export function createTown({kit, maze, lean, mirror, onFall = () => {}}) {
  const r = rng(maze.seed ^ 0x70e7), group = new THREE.Group(), houses = [], cells = Array.from({length: N * N}, () => []), {keep, uFocus} = kit
  const has = (i, j, d) => maze.has(i, j, d)

  // ---- lots
  const fill = (x, z, w, d, sides, more = {}) => {
    const down = Math.sin(x / WORLD * Math.PI * 2 + 1) * Math.cos(z / WORLD * Math.PI * 2) * .5 + .5, tall = r() < .11
    const h = more.h ?? Math.round((10 + 17 * down * r() + r() * 13 + (tall ? 18 + 22 * r() : 0)) / 3.5) * 3.5 + 5.9
    const shape = more.shape ?? (h > 38 ? 1 + Math.floor(r() * 2) : h > 21 ? Math.floor(r() * 4) : r() < .85 ? 0 : 3), gap = .12 + r() * .35
    houses.push({id: houses.length, shape, x, z, w: w - gap, d: d - gap, h, seed: r(), style: Math.floor(r() * 4), share: .22 + r() * .4, neon: r() < .42 ? .2 + r() * .8 : 0, skin: SKINS[Math.floor(r() * SKINS.length)], sides, signs: [], standing: true, back: 0, hw: (w - gap) / 2, hd: (d - gap) / 2, nx: 0, nz: 0})
  }
  const cuts = (n, size) => { const c = Array.from({length: n}, () => .8 + r() * .5), sum = c.reduce((a, b) => a + b); let at = -size / 2; return c.map(x => { const w = x / sum * size, m = at + w / 2; at += w; return [m, w] }) }
  const plazas = []
  let garage = null
  for (let j = 0; j < N && !garage; j++) for (let i = 0; i < N && !garage; i++) for (let d = 0; d < 4; d++) if (!has(i, j, d) && has(i, j, (d + 2) % 4)) { garage = {i, j, d}; break }
  for (let j = 0; j < N; j++) for (let i = 0; i < N; i++) {
    const cx = (i + .5) * CELL, cz = (j + .5) * CELL, size = CELL - 2 * EDGE, open = [has(i, j, 1), has(i + 1, j, 2), has(i, j + 1, 1), has(i, j, 2)]     // which sides of this block face a street
    const cols = cuts(r() < .45 ? 3 : 2, size)
    cols.forEach(([x, w], a) => { const rows = cuts(r() < .4 ? 3 : 2, size); rows.forEach(([z, d], b) => fill(cx + x, cz + z, w, d, [b === 0 && open[0], a === cols.length - 1 && open[1], b === rows.length - 1 && open[2], a === 0 && open[3]])) })
    for (const d of [1, 2]) {                    // a closed arm is built over, or left as a small square
      if (has(i, j, d)) continue
      const x = i * CELL + DIRS[d][0] * CELL / 2, z = j * CELL + DIRS[d][1] * CELL / 2, ends = d === 1 ? [3, 1] : [0, 2], wide = 2 * EDGE
      const isGarage = garage && (garage.i === i && garage.j === j && garage.d === d || mod(garage.i + DIRS[garage.d][0], N) === i && mod(garage.j + DIRS[garage.d][1], N) === j && (garage.d + 2) % 4 === d)
      const piece = (from, to, side) => { const m = (from + to) / 2, l = to - from, s = [0, 0, 0, 0]; if (side >= 0) s[side] = true; d === 1 ? fill(x + m, z, l, wide, s, {end: true}) : fill(x, z + m, wide, l, s) }
      if (isGarage) { const front = garage.d === d ? 0 : 1; front ? piece(-size / 2, size / 2 - 18, ends[0]) : piece(-size / 2 + 18, size / 2, ends[1]); continue }
      if (r() < .24) { plazas.push([x, z]); continue }
      const m = (r() - .5) * 8
      piece(-size / 2, m, ends[0]); piece(m, size / 2, ends[1])
    }
  }
  const solids = houses.slice()                    // houses, and walls that never fall
  const wall = (x, z, hw, hd, h, more = {}) => { const b = {x: mod(x, WORLD), z: mod(z, WORLD), hw, hd, h, standing: true, fixed: true, nx: 0, nz: 0, ...more}; solids.push(b); return b }
  // The garage: a bay behind a door that opens onto the crossing.
  const out = DIRS[(garage.d + 2) % 4], gx = garage.i * CELL + DIRS[garage.d][0] * EDGE, gz = garage.j * CELL + DIRS[garage.d][1] * EDGE, gyaw = Math.atan2(out[0], out[1])
  const place = (x, z) => [gx + out[1] * x + out[0] * z, gz - out[0] * x + out[1] * z]           // garage metres to the town's
  const bay = (x, z, w, d, h) => { const [a, b] = place(x, z), turned = Math.abs(out[0]) > .5; return wall(a, b, (turned ? d : w) / 2, (turned ? w : d) / 2, h) }
  bay(-9, -9, 7, 18, 9.5); bay(9, -9, 7, 18, 9.5); bay(0, -16.4, 11, 3.2, 9.5)
  const doorWall = bay(0, -.35, 11, .4, 5)
  for (const b of solids) {
    b.x = mod(b.x, WORLD); b.z = mod(b.z, WORLD)
    for (let j = cellAt(b.z - b.hd); j <= cellAt(b.z + b.hd); j++) for (let i = cellAt(b.x - b.hw); i <= cellAt(b.x + b.hw); i++) cells[mod(j, N) * N + mod(i, N)].push(b)
  }
  const found = []
  /** Standing walls round a place, each with its nearest copy in nx, nz. The list is reused. */
  function near(x, z, reach) {
    found.length = 0
    for (let j = cellAt(z - reach); j <= cellAt(z + reach); j++) for (let i = cellAt(x - reach); i <= cellAt(x + reach); i++) for (const b of cells[mod(j, N) * N + mod(i, N)]) {
      if (!b.standing || found.includes(b)) continue
      b.nx = x + wrapDelta(b.x - x); b.nz = z + wrapDelta(b.z - z)
      if (Math.abs(b.nx - x) < b.hw + reach && Math.abs(b.nz - z) < b.hd + reach) found.push(b)
    }
    return found
  }
  const ground = (x, z) => maze.road(x, z) ? 0 : KERB
  /** What is under your feet: street, pavement, or a roof you are above. */
  function floor(x, z, y) {
    let top = ground(x, z)
    for (const b of near(x, z, .3)) if (b.h <= y + 1.2 && b.h > top) top = b.h
    return top
  }
  /** How far a look goes before a wall: 0..1 of the way. */
  function clear(from, to, fat = .3) {
    const dx = to.x - from.x, dy = to.y - from.y, dz = to.z - from.z
    let first = 1
    for (const b of near((from.x + to.x) / 2, (from.z + to.z) / 2, Math.hypot(dx, dz) / 2 + 1)) {
      let a = 0, c = 1
      for (const [o, d, low, high] of [[from.x, dx, b.nx - b.hw - fat, b.nx + b.hw + fat], [from.y, dy, -1, b.h + fat], [from.z, dz, b.nz - b.hd - fat, b.nz + b.hd + fat]]) {
        if (Math.abs(d) < 1e-6) { if (o < low || o > high) c = -1; continue }
        const p = (low - o) / d, q = (high - o) / d
        a = Math.max(a, Math.min(p, q)); c = Math.min(c, Math.max(p, q))
      }
      if (a < c) first = Math.min(first, a)
    }
    return first
  }

  // ---- houses
  const walls = wallMaterial(kit, lean), geometry = data => {
    const g = keep(new THREE.BufferGeometry())
    for (const [name, n] of [['position', 3], ['normal', 3], ['wall', 4], ['inner', 1]]) g.setAttribute(name, new THREE.Float32BufferAttribute(data[name], n))
    return g
  }
  const count = [0, 0, 0, 0], batches = HOUSES.map(({solids}, k) => {
    const g = geometry(faces(solids)), n = houses.filter(b => b.shape === k).length, m = new THREE.InstancedMesh(g, walls.main, Math.max(1, n))
    g.setAttribute('look', new THREE.InstancedBufferAttribute(new Float32Array(Math.max(1, n) * 4), 4)); g.setAttribute('skin', new THREE.InstancedBufferAttribute(new Float32Array(Math.max(1, n) * 3), 3))
    m.frustumCulled = false; m.castShadow = m.receiveShadow = !lean
    if (walls.shadow) m.customDepthMaterial = walls.shadow
    group.add(m); keep(m)
    return m
  })
  const matrix = new THREE.Matrix4(), none = new THREE.Matrix4().makeScale(0, 0, 0), still = new THREE.Quaternion(), v = new THREE.Vector3(), s3 = new THREE.Vector3(), colour = new THREE.Color()
  const stand = b => { batches[b.shape].setMatrixAt(b.slot, matrix.compose(v.set(b.x, 0, b.z), still, s3.set(b.w, b.h, b.d))); batches[b.shape].instanceMatrix.needsUpdate = true }
  for (const b of houses) {
    b.slot = count[b.shape]++; b.look = [b.seed, b.style, b.share, b.neon]
    const {look, skin} = batches[b.shape].geometry.attributes
    look.setXYZW(b.slot, ...b.look); colour.set(b.skin); skin.setXYZ(b.slot, colour.r, colour.g, colour.b)
    stand(b)
  }

  // ---- signs
  const atlas = signAtlas(), signs = []
  keep(atlas.texture)
  const hang = (house, kind, k, x, y, z, w, h, yaw, tone) => { house?.signs.push(signs.length); signs.push({kind, k, x, y, z, w, h, yaw, tone}) }
  for (const b of houses) b.sides.forEach((open, side) => {
    if (!open || b.h < 9) return
    const [dx, dz] = DIRS[side], wide = dx ? b.d : b.w, off = dx ? b.hw : b.hd, along = (t, o) => [b.x + dx * (off + o) - dz * t, b.z + dz * (off + o) + dx * t], tone = GLOW[Math.floor(r() * GLOW.length)], faceOut = Math.atan2(dx, dz)
    if (r() < .62) { const h = Math.min(b.h - 6.5, 6 + r() * 5), t = (r() < .5 ? -1 : 1) * (wide / 2 - 1.4), [x, z] = along(t, .95); if (h > 3.5) hang(b, 'blade', Math.floor(r() * 16), x, 5.6 + h / 2, z, h / 6 * 1.05, h, faceOut + Math.PI / 2, tone) }
    if (r() < .34 && wide > 9) { const [x, z] = along(0, .3); hang(b, 'shop', Math.floor(r() * 8), x, 5.9, z, 6.4, 1.6, faceOut, tone) }
    const end = b.w > 20 || b.d > 20              // the far end of a street: a big board everybody drives towards
    if (b.h < 27 && (end || r() < .16)) { const [x, z] = along(0, -1.2); hang(b, 'board', Math.floor(r() * 7), x, b.h + 3.4, z, 11, 5.5, faceOut, tone) }
    else if (end) { const [x, z] = along(0, .35); hang(b, 'board', Math.floor(r() * 7), x, 12, z, 13, 6.5, faceOut, tone) }
  })
  { const [x, z] = place(0, .35); hang(null, 'board', 7, x, 7.3, z, 8.4, 4.2, gyaw, INK.gold) }
  const plate = keep(new THREE.BoxGeometry(1, 1, 1)), signMesh = keep(new THREE.InstancedMesh(plate, keep(new THREE.ShaderMaterial({fog: true,
    uniforms: THREE.UniformsUtils.merge([THREE.UniformsLib.fog, {}]),
    vertexShader: `attribute vec4 rect;attribute vec3 tone;uniform vec2 uFocus;varying vec2 vUv;varying vec3 vTone;varying float vFront,vSeed;varying vec2 vRect;
#include <fog_pars_vertex>
void main(){mat4 w=instanceMatrix;w[3].xz=uFocus+mod(w[3].xz-uFocus+${WORLD / 2}.,${WORLD}.)-${WORLD / 2}.;vUv=rect.xy+uv*rect.zw;vRect=uv;vTone=tone;vFront=abs(normal.z);vSeed=fract(instanceMatrix[3].x*.137+instanceMatrix[3].z*.071);
vec4 mvPosition=viewMatrix*w*vec4(position,1.);gl_Position=projectionMatrix*mvPosition;
#include <fog_vertex>
}`,
    fragmentShader: `uniform sampler2D tSigns;uniform float uTime;varying vec2 vUv,vRect;varying vec3 vTone;varying float vFront,vSeed;
#include <fog_pars_fragment>
void main(){vec2 t=texture2D(tSigns,vUv).rg;float buzz=vSeed>.86?step(.25,fract(sin(floor(uTime*11.+vSeed*50.))*43.7)):vSeed>.7?.82+.18*sin(uTime*3.+vSeed*40.):1.;
vec3 c=mix(vec3(.012,.01,.02)+vTone*t.g*.55,mix(vTone,vec3(1.),.28)*2.7*buzz,smoothstep(.25,.7,t.r));gl_FragColor=vec4(vFront>.5?c:vec3(.02),1.);
#include <fog_fragment>
}`})), signs.length))
  Object.assign(signMesh.material.uniforms, {uFocus, uTime: kit.uniforms.uTime, tSigns: {value: atlas.texture}})
  const rect = new Float32Array(signs.length * 4), tone = new Float32Array(signs.length * 3)
  const showSign = i => { const q = signs[i]; signMesh.setMatrixAt(i, matrix.compose(v.set(q.x, q.y, q.z), new THREE.Quaternion().setFromAxisAngle(new THREE.Vector3(0, 1, 0), q.yaw), s3.set(q.w, q.h, .22))) }
  signs.forEach((q, i) => { rect.set(atlas.rects[q.kind][q.k], i * 4); colour.set(q.tone); tone.set([colour.r, colour.g, colour.b], i * 3); showSign(i) })
  plate.setAttribute('rect', new THREE.InstancedBufferAttribute(rect, 4)); plate.setAttribute('tone', new THREE.InstancedBufferAttribute(tone, 3))
  signMesh.frustumCulled = false; group.add(signMesh)

  // ---- streets
  const sheet = new THREE.Mesh(keep(new THREE.PlaneGeometry(1100, 1100).rotateX(-Math.PI / 2)), streetMaterial(kit, maze, {lean, mirror, wrap: false}))
  sheet.receiveShadow = !lean; sheet.frustumCulled = false
  const kerbs = []
  { const half = CELL / 2 - ROAD, c = 2.6, shape = new THREE.Shape()
    shape.moveTo(-half + c, -half); shape.lineTo(half - c, -half); shape.absarc(half - c, -half + c, c, -Math.PI / 2, 0); shape.lineTo(half, half - c); shape.absarc(half - c, half - c, c, 0, Math.PI / 2)
    shape.lineTo(-half + c, half); shape.absarc(-half + c, half - c, c, Math.PI / 2, Math.PI); shape.lineTo(-half, -half + c); shape.absarc(-half + c, -half + c, c, Math.PI, Math.PI * 1.5)
    const stone = streetMaterial(kit, maze, {lean, mirror, wrap: true}), closed = []
    for (let j = 0; j < N; j++) for (let i = 0; i < N; i++) for (const d of [1, 2]) if (!has(i, j, d)) closed.push([i * CELL + DIRS[d][0] * CELL / 2, j * CELL + DIRS[d][1] * CELL / 2, d === 1 ? 0 : Math.PI / 2])
    const block = keep(new THREE.InstancedMesh(keep(new THREE.ExtrudeGeometry(shape, {depth: KERB + .2, bevelEnabled: false, curveSegments: 5}).rotateX(-Math.PI / 2).translate(0, -.2, 0)), stone, N * N))
    const over = keep(new THREE.InstancedMesh(keep(new THREE.BoxGeometry(CELL - 2 * ROAD, KERB + .2, 2 * ROAD + 2 * c).translate(0, KERB / 2 - .1, 0)), stone, closed.length))
    for (let n = 0; n < N * N; n++) block.setMatrixAt(n, matrix.makeTranslation((n % N + .5) * CELL, 0, (Math.floor(n / N) + .5) * CELL))
    closed.forEach(([x, z, yaw], n) => over.setMatrixAt(n, matrix.makeRotationY(yaw).setPosition(x, 0, z)))
    for (const m of [block, over]) { m.frustumCulled = false; m.receiveShadow = !lean; group.add(m); kerbs.push(m) } }
  group.add(sheet)

  // ---- lamps, trees, small things
  const lamps = [], trees = [], small = [], lights = []
  for (let j = 0; j < N; j++) for (let i = 0; i < N; i++) for (const d of maze.exits(i, j)) {
    const [dx, dz] = DIRS[d], rx = -dz, rz = dx, at = (a, b) => [i * CELL + dx * a + rx * b, j * CELL + dz * a + rz * b]
    lamps.push([...at(20, 9), Math.atan2(-rx, -rz)])
    if (r() < .5) trees.push([...at(27, 9.8), r() * 6, .8 + r() * .4])
    if (r() < .35) trees.push([...at(14.5, 9.9), r() * 6, .75 + r() * .4])
    if (r() < .7) small.push([...at(16.8 + r() * 1.5, 9.1), Math.atan2(-rx, -rz)])
    if (maze.degree(i, j) > 2) lights.push([...at(13.3, -8.7), Math.atan2(dx, dz), d % 2])
  }
  for (const [x, z] of plazas) for (let k = 0; k < 7; k++) trees.push([x + (r() - .5) * 26, z + (r() - .5) * 16, r() * 6, 1 + r() * .6])
  const iron = {metal: .6, rough: .45}, spread = (batch, list, light) => { list.forEach(([x, z, yaw, size = 1], i) => { batch.put(i, x, KERB, z, yaw, size); if (light) batch.light(i, light) }); group.add(batch.mesh); return batch }
  spread(kit.batch(parts().tube(.07, .11, 6.4, 0, 3.2, 0, '#17151f', {...iron, sides: 8}).tube(.2, .24, .5, 0, .25, 0, '#17151f', {...iron, sides: 8}).slab(.09, .09, 2.1, 0, 6.35, .95, '#17151f', iron).slab(.3, .1, .8, 0, 6.34, 1.75, '#17151f', iron).slab(.22, .05, .68, 0, 6.27, 1.75, '#ffb56a', {glow: 7}).slab(.03, 1.5, .55, 0, 4.4, .36, INK.crimson, {glow: .35}).bake(), lamps.length), lamps)
  { const k = parts().tube(.09, .17, 2.6, 0, 1.3, 0, '#2a1c1a', {sides: 7, rough: .95}).slab(1.5, .08, 1.5, 0, .02, 0, '#100d10'), q = rng(5)
    for (let n = 0; n < 9; n++) { const a = q() * 6.3, l = q() * .95; k.ball(.62 + q() * .42, Math.cos(a) * l, 2.7 + q() * 1.5, Math.sin(a) * l, ['#8b2f52', '#a13f63', '#6d2745'][n % 3], {fine: 1, rough: 1}) }
    for (let n = 0; n < 22; n++) { const a = q() * 6.3, b = q() * 1.2 - .1; k.slab(.05, .05, .05, Math.cos(a) * 1.5 * Math.cos(b), 3.3 + Math.sin(b) * 1.35, Math.sin(a) * 1.5 * Math.cos(b), '#ffc98a', {glow: 5}) }
    spread(kit.batch(k.bake(), trees.length), trees) }
  spread(kit.batch(parts().tube(.24, .2, .8, -.9, .4, 0, '#232a33', {...iron, sides: 10}).tube(.26, .26, .06, -.9, .83, 0, '#3b4552', {...iron, sides: 10}).box(1.5, .07, .42, .7, .45, -.1, '#4a2f26').slab(.07, .43, .36, .1, .22, -.1, '#17151f', iron).slab(.07, .43, .36, 1.3, .22, -.1, '#17151f', iron).tube(.12, .15, .62, -1.7, .31, .2, '#a01d28', {rough: .4}).ball(.13, -1.7, .64, .2, '#a01d28', {rough: .4, fine: 1}).bake(), small.length), small)
  const signal = spread(kit.batch(parts().tube(.06, .09, 4.6, 0, 2.3, 0, '#17151f', {...iron, sides: 8}).box(.4, 1.05, .3, 0, 4.4, .1, '#0c0b10').ball(.13, 0, 4.4, .24, '#fff', {glow: 6, paint: 2, fine: 1}).slab(.34, .34, .06, 0, 3.3, .1, '#fff', {glow: 1.6, paint: 2}).bake(), lights.length), lights)
  const axisGreen = t => Math.floor(t / 9) % 2, amber = t => t % 9 > 7.6
  let shown = -1

  // ---- the garage
  const shell = parts(), dark = '#191722', mid = '#2a2638', haz = '#d99a1f'
  for (const s of [-1, 1]) {
    shell.slab(7, 9.5, 18, s * 9, 4.75, -9, mid, {rough: .8}); shell.slab(.12, .16, 12.5, s * 5.42, 4.55, -7.4, '#fff', {glow: 2.8, paint: 2}); shell.slab(.06, .5, 13, s * 5.44, .4, -7.6, haz, {glow: .12}); shell.slab(.1, .1, 12.5, s * 5.4, .1, -7.4, '#fff', {glow: 1.6, paint: 2})
    for (let k = 0; k < 4; k++) { shell.box(.5, 1.5, 1.5, s * 5.1, .9, -12.6 + k * 2.3, k % 2 ? '#7a1c30' : '#1f4650', {metal: .4, rough: .4}); for (let n = 0; n < 3; n++) shell.slab(.04, .03, 1.1, s * 4.83, .5 + n * .4, -12.6 + k * 2.3, '#c9c9d6', iron) }
    for (let k = 0; k < 9; k++) shell.slab(.07, .3 + (k * 7 % 5) * .13, .08, s * 5.4, 2.6, -13 + k * 1.05, '#b9bac8', {metal: .95, rough: .25})
    shell.slab(.08, .9, 9.2, s * 5.46, 2.6, -8.8, '#12101a'); shell.slab(.34, 5.1, .5, s * 5.5, 2.55, -.1, haz, {glow: .5}); shell.slab(.12, 5.2, .12, s * 5.75, 2.6, .1, '#fff', {glow: 3, paint: 2})
  }
  shell.slab(11, 9.5, 3.2, 0, 4.75, -16.4, mid); shell.slab(11.2, 4.4, 15, 0, 7.3, -7.5, dark); shell.slab(25.4, .5, 18.4, 0, 9.7, -9, '#15131d'); shell.slab(11.3, .12, .12, 0, 5.2, .1, '#fff', {glow: 3, paint: 2})
  shell.slab(11, .1, 15, 0, .14, -7.4, '#14131c', {metal: .5, rough: .14}); shell.tube(3.2, 3.2, .06, 0, .19, -7.2, '#0b0a11', {metal: .8, rough: .2, sides: 48})
  shell.add(new THREE.TorusGeometry(3.25, .045, 6, 64).rotateX(Math.PI / 2), '#fff', {glow: 2.6, paint: 2, at: [0, .22, -7.2]})
  for (let k = 0; k < 4; k++) { shell.slab(6.4, .08, .22, 0, 5.02, -2.4 - k * 3.2, '#fff1dc', {glow: 4.2}); shell.slab(6.8, .1, .4, 0, 5.07, -2.4 - k * 3.2, dark) }
  shell.slab(3.4, 1.9, .1, 0, 3, -14.75, '#0a1420'); for (let k = 0; k < 6; k++) shell.slab(.22, .3 + (k * 5 % 4) * .28, .04, -1.2 + k * .48, 2.5 + (k * 5 % 4) * .14, -14.68, k % 2 ? INK.cyan : INK.pink, {glow: 1.7})
  // The street side: lit ribs and two wall washers, so that the way home can be seen from the far end.
  for (const s of [-1, 1]) {
    for (let k = 0; k < 5; k++) { shell.box(.34, 8.9, .3, s * (6.4 + k * 1.35), 4.5, .12, '#5a4a78', {rough: .6, glow: .07}); shell.slab(.95, 7.6, .06, s * (7.07 + k * 1.35), 4.6, .03, k % 2 ? '#6e2741' : '#2c4f5e', {rough: .7, glow: .1}) }
    shell.slab(6.6, .14, .2, s * 9.2, 9.1, .22, '#fff', {glow: 2.2, paint: 2}); shell.slab(6.6, .1, .2, s * 9.2, .5, .22, '#ffb56a', {glow: 2.4})
    shell.tube(.5, .5, 1.2, s * 11, 10.5, -6, '#2f2a3d', {metal: .5, sides: 14}); shell.box(3, 1.3, 2.2, s * 7, 10.6, -11, '#2f2a3d', {metal: .4})
  }
  shell.slab(2.6, .9, .7, 3.6, .6, -13.9, '#5c2430', {rough: .5}); shell.slab(2.4, .9, .7, -3.7, .6, -13.9, '#24323d', {rough: .5})
  const shellBatch = kit.batch(shell.bake(), 1), panels = parts()
  for (let k = 0; k < 7; k++) { panels.box(10.9, .68, .12, 0, .36 + k * .71, 0, k % 2 ? '#3a3448' : '#443d54', {metal: .5, rough: .4}); if (k === 4) for (let n = 0; n < 5; n++) panels.slab(1.3, .34, .14, -4 + n * 2, .36 + k * .71, 0, '#fff', {glow: .9, paint: 2}) }
  panels.slab(10.9, .16, .16, 0, .08, 0, haz, {glow: .4})
  const door = kit.batch(panels.bake(), 1)
  shellBatch.put(0, gx, 0, gz, gyaw); group.add(shellBatch.mesh, door.mesh)
  let opened = 0, wanted = 0
  const setDoor = k => { const [x, z] = place(0, -.35); door.put(0, x, .16 + k * 4.7, z, gyaw); doorWall.standing = k < .8 }
  setDoor(0)
  const neon = c => { shellBatch.light(0, c); door.light(0, c) }
  neon(INK.cyan)

  // ---- houses coming down
  const SLOTS = lean ? 3 : 6, broken = HOUSES.map(({solids}, k) => { const cutUp = fracture(solids, 16 + k % 2 * 2, 31 + k), data = faces(cutUp), g = geometry(data); g.setAttribute('piece', new THREE.Float32BufferAttribute(data.piece, 1)); g.setAttribute('mid', new THREE.Float32BufferAttribute(data.mid, 3)); return {g, ...data} })
  const rubble = createPieces(SLOTS * PIECES, ground)
  const slots = Array.from({length: SLOTS}, () => {
    const look = rubbleMaterial(kit, lean), m = new THREE.Mesh(broken[0].g, look.main)
    m.visible = false; m.frustumCulled = false; m.castShadow = m.receiveShadow = !lean
    if (look.shadow) m.customDepthMaterial = look.shadow
    group.add(m)
    return {look, m, ids: rubble.add(Array.from({length: PIECES}, (_, k) => ({x: 0, y: -50, z: 0, w: 1, h: 1, d: 1, key: [k * 2, 0, 0]})), {hidden: true}), house: null, n: 0, age: 0, calm: 0, sink: 0}
  })
  rubble.dirty.clear()
  // One heap is drawn deep under the garage for the first frames: its programs are made then, not when the first house falls.
  let warm = 4
  slots[0].m.visible = true; slots[0].look.uniforms.uSink.value = 99
  const was = new Float32Array(SLOTS * PIECES * 3), gone = []
  const free = slot => { slot.house = null; slot.m.visible = false; for (const i of slot.ids) { rubble.state[i] = FIXED; rubble.moving.delete(i); rubble.pos[i * 3 + 1] = -50 } }
  /** Bring a house down away from a blow. */
  function collapse(b, fromX, fromZ, force = 9, y = 6) {
    if (!b || b.fixed || !b.standing) return false
    b.standing = false; b.back = 38
    batches[b.shape].setMatrixAt(b.slot, none); batches[b.shape].instanceMatrix.needsUpdate = true
    for (const i of b.signs) signMesh.setMatrixAt(i, none)
    signMesh.instanceMatrix.needsUpdate = true
    gone.push(b)
    const slot = slots.find(s => !s.house) ?? slots.reduce((a, c) => c.age > a.age ? c : a), kind = broken[b.shape], {pos, rot, size} = rubble
    free(slot)
    Object.assign(slot, {house: b, n: kind.mids.length, age: 0, calm: 0, sink: 0})
    slot.m.geometry = kind.g; slot.m.visible = true
    slot.look.uniforms.uSize.value.set(b.w, b.h, b.d); slot.look.uniforms.uLook.value.set(...b.look); slot.look.uniforms.uSkin.value.set(b.skin); slot.look.uniforms.uSink.value = 0
    const nx = fromX + wrapDelta(b.x - fromX), nz = fromZ + wrapDelta(b.z - fromZ), away = Math.hypot(nx - fromX, nz - fromZ) || 1, ux = (nx - fromX) / away, uz = (nz - fromZ) / away
    slot.ids.forEach((id, k) => {
      if (k >= slot.n) return
      const [mx, my, mz] = kind.mids[k], [sx, sy, sz] = kind.sizes[k], o = id * 3
      pos.set([nx + mx * b.w, my * b.h, nz + mz * b.d], o); size.set([sx * b.w * .8, sy * b.h * .8, sz * b.d * .8], o); rot.set([0, 0, 0, 1], id * 4)
      const low = Math.exp(-Math.max(0, my * b.h - y) / 9), kick = force * (.35 + low), spread = 2.2
      rubble.loosen(id, ux * kick + mx * spread * 2.5, low * force * .3 + 1, uz * kick + mz * spread * 2.5, .55 + low * .5)
    })
    onFall(b, nx, nz, ux, uz)
    return true
  }
  function crumble(dt, life) {
    if (!rubble.moving.size && slots.every(s => !s.house)) return
    was.set(rubble.pos)
    rubble.step(dt)
    rubble.dirty.clear()
    for (const i of rubble.moving) {              // pieces against walls that still stand, never against each other
      const o = i * 3, p = {x: rubble.pos[o], z: rubble.pos[o + 2]}, y = rubble.pos[o + 1], rad = Math.min(rubble.size[o], rubble.size[o + 2]) * .35
      if (y < -20) continue
      const hit = pushOut(p, rad, near(p.x, p.z, rad).filter(b => b.h > y - rad))
      if (!hit) continue
      const vx = (rubble.pos[o] - was[o]) / dt, vz = (rubble.pos[o + 2] - was[o + 2]) / dt, into = -(vx * hit.nx + vz * hit.nz)
      rubble.pos[o] += Math.max(-1, Math.min(1, p.x - rubble.pos[o])); rubble.pos[o + 2] += Math.max(-1, Math.min(1, p.z - rubble.pos[o + 2]))
      if (into > .5) rubble.loosen(i, hit.nx * into * 1.35, 0, hit.nz * into * 1.35, .1)
    }
    for (const slot of slots) {
      if (!slot.house) continue
      slot.age += dt
      const resting = slot.ids.slice(0, slot.n).every(i => rubble.state[i] !== MOVING)
      if (resting || slot.age > 5) slot.calm += dt
      if (slot.calm > life) slot.look.uniforms.uSink.value = slot.sink += dt * 7
      if (slot.sink > 8) { free(slot); continue }
      const {uPos, uRot} = slot.look.uniforms
      slot.ids.forEach((id, k) => { uPos.value[k].fromArray(rubble.pos, id * 3); uRot.value[k].fromArray(rubble.rot, id * 4) })
    }
  }
  return {
    group, houses, solids, near, ground, floor, clear, collapse, neon, axisGreen, amber, hidden: [sheet, ...kerbs],
    garage: {x: gx, z: gz, yaw: gyaw, out, place, cell: garage, get open() { return opened }, door(k) { wanted = k }},
    /** Somebody walks or drives through rubble. */
    shove(x, z, reach, force) {
      for (const slot of slots) if (slot.house) for (const i of slot.ids.slice(0, slot.n)) {
        const o = i * 3, dx = rubble.pos[o] - x, dz = rubble.pos[o + 2] - z, l = Math.hypot(dx, dz)
        if (l < reach + rubble.size[o] * .3 && rubble.pos[o + 1] < 5 && rubble.state[i] === RESTING) rubble.loosen(i, dx / (l || 1) * force, force * .25, dz / (l || 1) * force, .5)
      }
    },
    get falling() { return slots.reduce((n, s) => n + (s.house ? s.n : 0), 0) },
    shift(x, z) { for (let i = 0; i < rubble.count; i++) { rubble.pos[i * 3] += x; rubble.pos[i * 3 + 2] += z } },
    update(dt, focus, time, life = 3.4) {
      uFocus.value.set(focus.x, focus.z); sheet.position.set(focus.x, 0, focus.z)
      if (opened !== wanted) { opened += Math.sign(wanted - opened) * Math.min(Math.abs(wanted - opened), dt * .85); setDoor(opened * opened * (3 - 2 * opened)) }
      const now = axisGreen(time) * 2 + (amber(time) ? 1 : 0)
      if (now !== shown) { shown = now; lights.forEach(([, , , axis], i) => signal.light(i, axis === axisGreen(time) ? amber(time) ? '#ff9a1a' : '#1fff7a' : '#ff1c24')) }
      if (warm && !--warm && !slots[0].house) slots[0].m.visible = false
      crumble(Math.min(dt, 1 / 30), life)
      for (let k = gone.length - 1; k >= 0; k--) {  // rebuilt behind the fog, never in sight
        const b = gone[k]
        b.back -= dt
        if (b.back > 0 || Math.hypot(wrapDelta(b.x - focus.x), wrapDelta(b.z - focus.z)) < 170) continue
        b.standing = true; stand(b); for (const i of b.signs) showSign(i)
        signMesh.instanceMatrix.needsUpdate = true; gone.splice(k, 1)
      }
    },
  }
}
