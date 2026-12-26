// Cloth whose characters are printed on the cloth itself: they hang, fold, tilt and swing with it instead of sitting on the screen grid.
// At rest it is a dense dark weave; where it swings out, larger bright characters surface along the hem (Ian's castle clip).
// One solver (Verlet, distance constraints) for capes and banners. post.mjs passes these pixels through because alpha >= CLOTH_ALPHA_MIN.
import {PRINT, printSheetNow} from './printed-body.js'
import {CLOTH_ALPHA} from '../../../../scaffold/interface/genesis/arena/realm-ascii-shader.mjs'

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

const HEAD = /* glsl */`
varying vec2 vWeave;uniform sampler2D tWeave,tGlyphs;uniform vec2 uClothSize;uniform vec4 uGlyphGrid;uniform float uCell,uBlend,uClothTime,uPrintMode;
float cHash(vec2 p){p=fract(p*vec2(123.34,456.21));p+=dot(p,p+45.32);return fract(p.x*p.y);}
// How lit the cloth is at a point, 0 to 1. Nothing is painted darker or lighter by it: it only decides how many symbols lie there.
float clothTone(vec4 s,float facing,float lamp){return clamp(.07+smoothstep(-.85,.9,s.x*facing)*(.30+.46*s.z+lamp)+s.y*.12,0.,1.);}
// One scatter of symbols. Calm cloth keeps them in rows; stirred cloth (s.w) shoves, turns and swaps them until they lie over each other.
void scatter(inout vec3 c,vec2 m,float cell,float layer,float from,float to,float facing,float lamp,vec3 dye,vec3 lightInk){
 vec2 size=vec2(cell*.62,cell),p=m/size-.5+layer*vec2(.37,.53),base=floor(p),gx=dFdx(m),gy=dFdy(m);
 for(int n=0;n<4;n++){
  vec2 id=base+vec2(float(n&1),float(n>>1)),mid=(id+.5-layer*vec2(.37,.53))*size;
  float h=cHash(id+layer*17.),h2=cHash(id.yx+layer*31.+3.);
  vec4 s=texture2D(tWeave,clamp(mid/uClothSize,.001,.999));
  float tone=clothTone(s,facing,lamp),here=smoothstep(from+(to-from)*h,from+(to-from)*h+.07,tone);
  if(here<.01)continue;
  float stir=s.w,a=6.2832*h2+uClothTime*(1.5+3.*h)*step(.05,stir);
  vec2 off=vec2(cos(a),sin(a)*.8)*stir*.42;
  float turn=(h-.5)*(.14*layer+4.2*stir),co=cos(turn),si=sin(turn);mat2 r=mat2(co,-si,si,co);
  vec2 q=r*(m-mid-off*size)/size*(1.06-.22*stir*h2)+.5;
  if(q.x<0.||q.y<0.||q.x>1.||q.y>1.)continue;
  float pick=fract(h2*7.3+floor(uClothTime*7.*h+h2*9.)*.37*step(.3,stir));
  float g=clamp(floor((min(.62,.1+1.1*tone)+.38*pick)*uGlyphGrid.z),1.,uGlyphGrid.z-1.);
  vec2 k=1./(size*uGlyphGrid.xy);
  float ink=min(1.,textureGrad(tGlyphs,(vec2(g,uGlyphGrid.w)+clamp(q,.03,.97))/uGlyphGrid.xy,(r*gx)*k,(r*gy)*k).r*1.35)*here;
  vec3 own=mix(dye*(.62+.5*h),lightInk,clamp(layer*.13+stir*.38*h2*h2+max(0.,tone-.7)*.9,0.,.7));
  c=mix(c*(1.-.45*here*step(.5,layer)*smoothstep(.75,.3,length(q-.5))),own,ink);
 }}
vec3 printed(vec2 m,float cell,float facing,float lamp,vec3 ground,vec3 dye,vec3 lightInk){
 vec3 c=ground;
 scatter(c,m,cell,0.,.02,.42,facing,lamp,dye*.62,lightInk);
 scatter(c,m,cell*1.3,1.,.30,.78,facing,lamp,dye*.95,lightInk);
#ifndef CLOTH_LEAN
 scatter(c,m,cell*1.65,2.,.60,1.12,facing,lamp,dye*1.25,lightInk);
#endif
 return c;}
`
const BODY = /* glsl */`
if(uPrintMode>.5){float facing=gl_FrontFacing?1.:-1.;vec2 m=vWeave*uClothSize;
 vec3 pigment=diffuseColor.rgb;float lamp=min(.45,luminance(outgoingLight)*1.6);
 vec3 ground=pigment*.055+outgoingLight*.03,dye=pigment*.62+outgoingLight*.55,lightInk=mix(pigment*1.5,vec3(luminance(pigment)*.6+.5),.5)*(.7+lamp);
 vec3 c=printed(m,uCell,facing,lamp,ground,dye,lightInk);
 if(uBlend>.01)c=mix(c,printed(m,uCell*${LADDER.toFixed(5)},facing,lamp,ground,dye,lightInk),uBlend);
 // Frayed: the last row has no cloth behind its symbols.
 if(vWeave.y>1.-uCell*1.1/uClothSize.y&&luminance(c)<luminance(ground)*2.2)discard;
 outgoingLight=c;}
#include <opaque_fragment>
if(uPrintMode>.5){gl_FragColor.a=${CLOTH_ALPHA.toFixed(2)};}`

/** glyphs: post.glyphSheet() -> {texture, count, rows, rampCount}; row 4 is the cloth and character alphabet. */
function clothMaterial(THREE, colour, uniforms, lean) {
  const m = new THREE.MeshLambertMaterial({color: colour, side: THREE.DoubleSide})
  if (lean) m.defines = {CLOTH_LEAN: 1}
  m.onBeforeCompile = s => {
    Object.assign(s.uniforms, uniforms)
    s.vertexShader = s.vertexShader.replace('#include <common>', '#include <common>\nattribute vec2 weaveUv;varying vec2 vWeave;').replace('#include <begin_vertex>', '#include <begin_vertex>\nvWeave=weaveUv;')
    s.fragmentShader = s.fragmentShader.replace('#include <common>', '#include <common>\n' + HEAD).replace('#include <opaque_fragment>', BODY)
  }
  m.customProgramCacheKey = () => 'printed-cloth-3' + lean
  m.userData.asciiMaterialKind = 'cloth'
  return m
}

/** Gathers a wide cloth onto a short rail: folds of four threads, deep enough that the top edge keeps its true length. */
export const pleatDepth = (cols, clothWidth, rail) => Math.sqrt(Math.max(0, clothWidth ** 2 - rail ** 2)) / (cols - 1)

export function createClothSystem({THREE, scene, glyphs = null, sunDirection = null, ground = null, lean = false}) {
  const group = new THREE.Group(), all = [], blank = new THREE.DataTexture(new Uint8Array([255]), 1, 1, THREE.RedFormat)
  group.name = 'cloth'; scene.add(group); blank.needsUpdate = true
  const sheet = glyphs ?? printSheetNow() ?? {texture: blank, count: 1, rows: 1, rampCount: 2}
  const grid = new THREE.Vector4(sheet.count, sheet.rows, sheet.rampCount, Math.min(4, sheet.rows - 1))
  const sun = (sunDirection ?? new THREE.Vector3(.45, .62, .5)).clone().normalize(), wind = [0, 0, 0]
  const uClothTime = {value: 0}
  let left = 0, clock = 0, turn = 0

  function add({cols, rows, width, height, colour, pin, bodies = () => [], visible = () => true, windScale = 1, gather = 1}) {
    const sim = createClothSim({cols, rows, width, height, gather}), n = sim.count, g = new THREE.BufferGeometry()
    const uv = new Float32Array(n * 2), index = [], state = new Float32Array(n * 4), swing = new Float32Array(n), stir = new Float32Array(n), push = new Float32Array(n), before = new Float32Array(n * 3)
    for (let i = 0; i < n; i++) { uv[i * 2] = i % cols / (cols - 1); uv[i * 2 + 1] = Math.floor(i / cols) / (rows - 1) }
    for (let y = 0; y + 1 < rows; y++) for (let x = 0; x + 1 < cols; x++) { const a = y * cols + x; index.push(a, a + cols, a + 1, a + 1, a + cols, a + cols + 1) }
    const normal = new Float32Array(n * 3), position = new THREE.BufferAttribute(new Float32Array(n * 3), 3).setUsage(THREE.DynamicDrawUsage)
    g.setAttribute('position', position); g.setAttribute('normal', new THREE.BufferAttribute(normal, 3).setUsage(THREE.DynamicDrawUsage)); g.setAttribute('weaveUv', new THREE.BufferAttribute(uv, 2)); g.setIndex(index)
    // Half floats: linear filtering of 32-bit floats is an extension phones often lack.
    const half = new Uint16Array(n * 4), map = new THREE.DataTexture(half, cols, rows, THREE.RGBAFormat, THREE.HalfFloatType)
    map.minFilter = map.magFilter = THREE.LinearFilter
    const uniforms = {tWeave: {value: map}, tGlyphs: {value: sheet.texture}, uGlyphGrid: {value: grid}, uClothSize: {value: new THREE.Vector2(width, height)}, uCell: {value: .04}, uBlend: {value: 0}, uClothTime, uPrintMode: PRINT.uPrintMode}
    const material = clothMaterial(THREE, colour, uniforms, lean), mesh = new THREE.Mesh(g, material)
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
        // Stir: a change of speed knocks the symbols loose here, and the knock runs on through the cloth as a wave.
        const vx = p[k] - q[k], vy = p[k + 1] - q[k + 1], vz = p[k + 2] - q[k + 2], jolt = Math.hypot(vx - before[k], vy - before[k + 1], vz - before[k + 2]) / STEP
        before[k] = vx; before[k + 1] = vy; before[k + 2] = vz
        const near = (stir[x ? i - 1 : i] + stir[x + 1 < cols ? i + 1 : i] + stir[y ? i - cols : i] + stir[y + 1 < rows ? i + cols : i]) / 4
        push[i] = (push[i] + (near - stir[i]) * .42 + Math.max(0, jolt - .3) * .045 - stir[i] * .03) * .95
        state[i * 4] = clamp(out * 3.2, -1, 1); state[i * 4 + 1] = swing[i]; state[i * 4 + 2] = light
      }
      for (let i = 0; i < n; i++) { stir[i] = clamp(stir[i] + push[i], -1, 1.2); state[i * 4 + 3] = clamp(Math.abs(stir[i]) * 1.15 - .04 + swing[i] * swing[i] * .5 * (i / n) ** 2, 0, 1) }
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
      clock += dt; if (!frozen) uClothTime.value = (uClothTime.value + dt) % 600; left = Math.min(left + (frozen ? 0 : dt), STEP * 3)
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
