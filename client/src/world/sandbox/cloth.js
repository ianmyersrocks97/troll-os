// Cloth whose characters are printed on the cloth itself: they hang, fold, tilt and swing with it instead of sitting on the screen grid.
// At rest it is a dense dark weave; where it swings out, larger bright characters surface along the hem (Ian's castle clip).
// One solver (Verlet, distance constraints) for capes and banners. post.mjs passes these pixels through because alpha >= CLOTH_ALPHA_MIN.
import {CLOTH_ALPHA} from '../../../../scaffold/interface/genesis/arena/realm-ascii-shader.mjs'

export const CLOTH_CELL_PX = 5.4        // tallest a weave character gets, in CSS pixels (a near world cell is 11)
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
          const speed = clamp((p[i + a] - q[i + a]) * DAMP, -.14, .14), acc = wind[a] * gust * (.3 + v) - (a === 1 ? GRAVITY : 0)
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

const HEAD = /* glsl */`
varying vec2 vWeave;uniform sampler2D tWeave,tGlyphs;uniform vec2 uClothSize;uniform vec4 uGlyphGrid;uniform float uCell,uBlend;
float cHash(vec2 p){p=fract(p*vec2(123.34,456.21));p+=dot(p,p+45.32);return fract(p.x*p.y);}
// One printed layer. The state of the cloth is read at the middle of the cell, so a character is never cut in half by a shadow.
vec3 weave(vec2 m,float cell,float facing,out float seed){
 vec2 size=vec2(cell*.6,cell),id=floor(m/size),q=fract(m/size);seed=cHash(id);
 vec4 s=texture2D(tWeave,clamp((id+.5)*size/uClothSize,.001,.999));
 return vec3(s.x*facing,s.y,s.z);}
float stamp(vec2 m,float cell,float level){
 vec2 size=vec2(cell*.6,cell),q=fract(m/size);float i=clamp(floor(level*uGlyphGrid.z),1.,uGlyphGrid.z-1.);
 vec2 g=(vec2(i,uGlyphGrid.w)+clamp(q,.04,.96))/uGlyphGrid.xy,k=1./(size*uGlyphGrid.xy);
 return min(1.,textureGrad(tGlyphs,g,dFdx(m)*k,dFdy(m)*k).r*1.25);}
float layer(vec2 m,float cell,float facing,out float swing){float seed;vec3 s=weave(m,cell,facing,seed);swing=s.y;
 return stamp(m,cell,clamp(.30+.42*s.z+.26*s.x+(seed-.5)*.24+s.y*.25,.12,.99));}
`
const BODY = /* glsl */`
{float facing=gl_FrontFacing?1.:-1.;vec2 m=vWeave*uClothSize;vec4 here=texture2D(tWeave,vWeave);float swing,swing2;
 float ink=mix(layer(m,uCell,facing,swing),layer(m,uCell*${LADDER.toFixed(5)},facing,swing2),uBlend);
 float fold=clamp(here.x*facing,-1.,1.),shade=mix(.09,1.1,smoothstep(-.75,.9,fold));
 // The body is plain shaded cloth: velvet, dark face-on and lit along the folds. Symbols cannot carry folds this soft, so the weave is only a hint.
 float graze=pow(1.-abs(dot(normalize(vNormal),normalize(vViewPosition))),2.2);
 vec3 lit=(outgoingLight*.2+diffuseColor.rgb*(.015+.1*here.z*here.z+.2*graze))*shade*mix(1.08,.72,vWeave.y);
 vec3 cloth=lit*mix(.86,1.18,ink);
 // Symbols live where the cloth moves and where it ends: hem first, then the crests of the folds.
 float big=uCell*2.,seed;vec3 s=weave(m,big,facing,seed);float hem=smoothstep(.55,1.,vWeave.y),end=smoothstep(.93,.985,vWeave.y);
 float rise=max(smoothstep(seed*.8+.16,seed*.8+.4,s.y*(.35+.95*hem)+max(fold,0.)*.12*s.y),end*step(.35,seed));
 float mark=stamp(m,big,.5+.49*seed),top=mark*rise;
 if(vWeave.y>.975&&mark<.35)discard;   // frayed: the last row is only symbols
 vec3 pale=mix(lit*3.+diffuseColor.rgb*.55,vec3(luminance(lit)*1.4+.34),.34);
 outgoingLight=mix(cloth*(1.-.2*rise),pale,top);}
#include <opaque_fragment>
gl_FragColor.a=${CLOTH_ALPHA.toFixed(2)};`

/** glyphs: post.glyphSheet() -> {texture, count, rows, rampCount}; row 4 is the cloth and character alphabet. */
function clothMaterial(THREE, colour, uniforms) {
  const m = new THREE.MeshLambertMaterial({color: colour, side: THREE.DoubleSide})
  m.onBeforeCompile = s => {
    Object.assign(s.uniforms, uniforms)
    s.vertexShader = s.vertexShader.replace('#include <common>', '#include <common>\nattribute vec2 weaveUv;varying vec2 vWeave;').replace('#include <begin_vertex>', '#include <begin_vertex>\nvWeave=weaveUv;')
    s.fragmentShader = s.fragmentShader.replace('#include <common>', '#include <common>\n' + HEAD).replace('#include <opaque_fragment>', BODY)
  }
  m.customProgramCacheKey = () => 'printed-cloth-2'
  m.userData.asciiMaterialKind = 'cloth'
  return m
}

/** Gathers a wide cloth onto a short rail: folds of four threads, deep enough that the top edge keeps its true length. */
export const pleatDepth = (cols, clothWidth, rail) => Math.sqrt(Math.max(0, clothWidth ** 2 - rail ** 2)) / (cols - 1)

export function createClothSystem({THREE, scene, glyphs = null, sunDirection = null, ground = null, lean = false}) {
  const group = new THREE.Group(), all = [], blank = new THREE.DataTexture(new Uint8Array([255]), 1, 1, THREE.RedFormat)
  group.name = 'cloth'; scene.add(group); blank.needsUpdate = true
  const sheet = glyphs ?? {texture: blank, count: 1, rows: 1, rampCount: 2}
  const grid = new THREE.Vector4(sheet.count, sheet.rows, sheet.rampCount, Math.min(4, sheet.rows - 1))
  const sun = (sunDirection ?? new THREE.Vector3(.45, .62, .5)).clone().normalize(), wind = [0, 0, 0]
  let left = 0, clock = 0, turn = 0

  function add({cols, rows, width, height, colour, pin, bodies = () => [], visible = () => true, windScale = 1, gather = 1}) {
    const sim = createClothSim({cols, rows, width, height, gather}), n = sim.count, g = new THREE.BufferGeometry()
    const uv = new Float32Array(n * 2), index = [], state = new Float32Array(n * 4), swing = new Float32Array(n)
    for (let i = 0; i < n; i++) { uv[i * 2] = i % cols / (cols - 1); uv[i * 2 + 1] = Math.floor(i / cols) / (rows - 1) }
    for (let y = 0; y + 1 < rows; y++) for (let x = 0; x + 1 < cols; x++) { const a = y * cols + x; index.push(a, a + cols, a + 1, a + 1, a + cols, a + cols + 1) }
    const normal = new Float32Array(n * 3), position = new THREE.BufferAttribute(new Float32Array(n * 3), 3).setUsage(THREE.DynamicDrawUsage)
    g.setAttribute('position', position); g.setAttribute('normal', new THREE.BufferAttribute(normal, 3).setUsage(THREE.DynamicDrawUsage)); g.setAttribute('weaveUv', new THREE.BufferAttribute(uv, 2)); g.setIndex(index)
    // Half floats: linear filtering of 32-bit floats is an extension phones often lack.
    const half = new Uint16Array(n * 4), map = new THREE.DataTexture(half, cols, rows, THREE.RGBAFormat, THREE.HalfFloatType)
    map.minFilter = map.magFilter = THREE.LinearFilter
    const uniforms = {tWeave: {value: map}, tGlyphs: {value: sheet.texture}, uGlyphGrid: {value: grid}, uClothSize: {value: new THREE.Vector2(width, height)}, uCell: {value: .04}, uBlend: {value: 0}}
    const material = clothMaterial(THREE, colour, uniforms), mesh = new THREE.Mesh(g, material)
    mesh.frustumCulled = false; mesh.castShadow = mesh.receiveShadow = !lean; group.add(mesh)
    const item = {sim, mesh, uniforms, state, swing, pin, bodies, visible, windScale, centre: new THREE.Vector3(), ready: false,
      dispose() { mesh.removeFromParent(); g.dispose(); material.dispose(); map.dispose(); all.splice(all.indexOf(item), 1) }}
    item.write = () => {
      const {p, q} = sim
      position.array.set(p); position.needsUpdate = true
      g.computeVertexNormals()
      const nn = g.attributes.normal.array, cell = width / (cols - 1)
      for (let i = 0; i < n; i++) {
        const x = i % cols, y = Math.floor(i / cols), a = (x ? i - 1 : i) * 3, b = (x + 1 < cols ? i + 1 : i) * 3, k = i * 3, edge = !x || x + 1 === cols
        // Fold: how far the thread stands out from its neighbours, along the normal. + is a crest seen from the front.
        const out = edge ? 0 : ((p[k] - (p[a] + p[b]) / 2) * nn[k] + (p[k + 1] - (p[a + 1] + p[b + 1]) / 2) * nn[k + 1] + (p[k + 2] - (p[a + 2] + p[b + 2]) / 2) * nn[k + 2]) / cell
        // Swing: how fast it moves and how far it has left the plumb line under its own pin.
        const speed = Math.hypot(p[k] - q[k], p[k + 1] - q[k + 1], p[k + 2] - q[k + 2]) / STEP, off = Math.hypot(p[k] - p[x * 3], p[k + 2] - p[x * 3 + 2]) / height
        const want = clamp(speed * .34 + Math.max(0, off - .16) * 1.5, 0, 1)
        swing[i] += (want - swing[i]) * (want > swing[i] ? .35 : .06)
        const light = Math.abs(nn[k] * sun.x + nn[k + 1] * sun.y + nn[k + 2] * sun.z)
        state[i * 4] = clamp(out * 3.2, -1, 1); state[i * 4 + 1] = swing[i]; state[i * 4 + 2] = light; state[i * 4 + 3] = 1
      }
      for (let i = 0; i < half.length; i++) half[i] = THREE.DataUtils.toHalfFloat(state[i])
      map.needsUpdate = true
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
    /** walkers: [{x, y, z, r}] everybody who may brush against a banner. pxPerMetreAtOne: how many pixels one metre covers from one metre away. */
    update(dt, eye, {walkers = [], pxPerMetreAtOne = 600, ratio = 1, frozen = false} = {}) {
      clock += dt; left = Math.min(left + (frozen ? 0 : dt), STEP * 3)
      const steps = Math.floor(left / STEP + 1e-6); left -= steps * STEP
      const breeze = 1.1 + .8 * Math.sin(clock * .37) + .5 * Math.sin(clock * 1.13 + 2)
      turn++
      for (const [order, c] of all.entries()) {
        const shown = c.visible(); c.mesh.visible = shown
        if (!shown) { c.ready = false; continue }
        c.pin(c.sim.pins)
        c.centre.set(c.sim.pins[0], c.sim.pins[1] - c.sim.height * .5, c.sim.pins[2])
        const away = c.centre.distanceTo(eye)
        const {cell, blend} = clothCell(away, pxPerMetreAtOne, CLOTH_CELL_PX * ratio)
        c.uniforms.uCell.value = cell; c.uniforms.uBlend.value = blend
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
    dispose() { for (const c of [...all]) c.dispose(); blank.dispose(); group.removeFromParent() },
  }
}
