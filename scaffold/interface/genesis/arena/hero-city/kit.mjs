// One way to draw everything that is not a street or a house: parts baked into one shape, many copies in one draw call.
// Copies of the town itself are wrapped by the shader round the viewer, so nothing is ever moved by hand and the town never ends.
import * as THREE from 'spatial-three'
import {WORLD} from './maze.mjs'

// MOM Inc. city tokens (city-pin-b42edd3/src/tokens/index.ts), plus what dusk needs.
export const INK = Object.freeze({void: '#090711', aubergine: '#21142f', imperial: '#573477', violet: '#a879dc', crimson: '#d8325f', teal: '#2c7c84', cyan: '#5fe0ea', gold: '#f0b45c', ivory: '#ded6c8', lime: '#9dff6a', orange: '#ff7a2c', pink: '#ff5fc8'})
export const rgb = (c, k = 1) => new THREE.Color(c).multiplyScalar(k)
// Repeats with the town: the lattice is taken round the ring, so the pattern has no seam either.
export const RING = /* glsl */`
float rh(vec2 p){p=fract(p*vec2(123.34,456.21));p+=dot(p,p+45.32);return fract(p.x*p.y);}
float ring(vec2 p,float s){float n=floor(${WORLD.toFixed(1)}*s+.5);vec2 q=p*(n/${WORLD.toFixed(1)}),i=floor(q),f=fract(q);f=f*f*(3.-2.*f);
 return mix(mix(rh(mod(i,n)),rh(mod(i+vec2(1,0),n)),f.x),mix(rh(mod(i+vec2(0,1),n)),rh(mod(i+vec2(1,1),n)),f.x),f.y);}`
const HALF = (WORLD / 2).toFixed(1), FULL = WORLD.toFixed(1)
const WRAP = `uniform vec2 uFocus;mat4 wrapped(mat4 m){m[3].xz=uFocus+mod(m[3].xz-uFocus+${HALF},${FULL})-${HALF};return m;}`
const placed = s => s.replace('#include <project_vertex>', THREE.ShaderChunk.project_vertex.replaceAll('instanceMatrix', 'wim'))
  .replace('#include <worldpos_vertex>', THREE.ShaderChunk.worldpos_vertex.replaceAll('instanceMatrix', 'wim'))
/** Gives a material wrapped copies (or plain ones) and a world position `vAt`. */
export function patch(material, name, uniforms, {wrap = true, head = '', body = '', after = s => s} = {}) {
  material.onBeforeCompile = s => {
    Object.assign(s.uniforms, uniforms)
    s.vertexShader = placed(s.vertexShader.replace('#include <common>', '#include <common>\nvarying vec3 vAt;' + (wrap ? WRAP : '') + head)
      .replace('#include <begin_vertex>', `#include <begin_vertex>\nmat4 wim=${wrap ? 'wrapped(instanceMatrix)' : 'instanceMatrix'};\n${body}\nvAt=(modelMatrix*wim*vec4(transformed,1.)).xyz;`))
    s.fragmentShader = after(s.fragmentShader).replace('#include <common>', '#include <common>\nvarying vec3 vAt;')
  }
  material.customProgramCacheKey = () => 'hero-' + name + wrap
  return material
}
/** Its shadow, bent the same way. */
export const shadowOf = (name, uniforms, options) => patch(new THREE.MeshDepthMaterial(), name + '-shadow', uniforms, {...options, after: s => s})

const WALKING = /* glsl */`
attribute vec2 limb;attribute vec2 gait;mat2 swing(float a){float c=cos(a),s=sin(a);return mat2(c,s,-s,c);}`
const STEPPING = /* glsl */`
if(limb.x>.5){float way=limb.x<1.5||(limb.x>3.5)?1.:-1.,arm=step(2.5,limb.x);float a=sin(gait.x)*gait.y*way*(arm>.5?.8:1.);if(arm>.5&&gait.y>1.)a=-2.5+sin(gait.x*2.+limb.x)*.4;
 transformed.y-=limb.y;transformed.yz=swing(a)*transformed.yz;transformed.y+=limb.y;}
transformed.y+=abs(cos(gait.x))*.05*gait.y;`

export function createKit({uTime, lean}) {
  const owned = [], keep = x => { owned.push(x); return x }, uFocus = {value: new THREE.Vector2()}, uniforms = {uFocus, uTime}, looks = new Map()
  function material(wrap, walk) {
    const key = wrap + ' ' + walk
    if (looks.has(key)) return looks.get(key)
    const head = 'attribute vec3 hue,tint,tint2;attribute vec4 surf;varying vec3 vHue,vTint,vTint2;varying vec4 vSurf;' + (walk ? WALKING : ''), body = 'vHue=hue;vTint=tint;vTint2=tint2;vSurf=surf;' + (walk ? STEPPING : '')
    const main = keep(patch(new THREE.MeshStandardMaterial(), 'kit' + walk, uniforms, {wrap, head, body, after: s => s
      .replace('#include <common>', '#include <common>\nvarying vec3 vHue,vTint,vTint2;varying vec4 vSurf;')
      // surf: metal, rough, glow, what the copy paints (1 its colour, 2 its light, 3 both).
      .replace('#include <color_fragment>', 'float kind=floor(vSurf.w+.5);diffuseColor.rgb=kind==1.||kind==3.?vHue*vTint:vHue;')
      .replace('#include <roughnessmap_fragment>', 'float roughnessFactor=vSurf.y;').replace('#include <metalnessmap_fragment>', 'float metalnessFactor=vSurf.x;')
      .replace('#include <emissivemap_fragment>', `totalEmissiveRadiance+=kind==2.?vTint2*vSurf.z*vHue:kind==3.?vTint2:vHue*vSurf.z;
if(kind==3.)totalEmissiveRadiance+=vTint*vec3(.75,.6,1.)*.55*pow(1.-max(dot(normal,normalize(vViewPosition)),0.),2.5);`)}))
    const shadow = lean ? null : keep(shadowOf('kit' + walk, uniforms, {wrap, head: walk ? WALKING : '', body: walk ? STEPPING : ''}))
    looks.set(key, {main, shadow})
    return looks.get(key)
  }
  const m = new THREE.Matrix4(), q = new THREE.Quaternion(), p = new THREE.Vector3(), s = new THREE.Vector3(), up = new THREE.Vector3(0, 1, 0), none = new THREE.Matrix4().makeScale(0, 0, 0)
  const colour = new THREE.Color(), e = new THREE.Euler(0, 0, 0, 'YXZ')
  return {
    uniforms, uFocus, keep,
    /** One matrix, used again by the next call: place, heading, nose up, roll, size. */
    matrix: (x, y, z, yaw = 0, pitch = 0, roll = 0, size = 1) => m.compose(p.set(x, y, z), q.setFromEuler(e.set(pitch, yaw, roll)), s.setScalar(size)),
    /** Many copies of one baked shape. */
    batch(shape, count, {wrap = true, walk = false, shadow = true} = {}) {
      keep(shape)
      const look = material(wrap, walk), mesh = new THREE.InstancedMesh(shape, look.main, count)
      const own = (name, n) => { const a = new THREE.InstancedBufferAttribute(new Float32Array(count * n), n); shape.setAttribute(name, a); return a }
      const tint = own('tint', 3), tint2 = own('tint2', 3), gait = walk ? own('gait', 2) : null
      tint.array.fill(1)
      mesh.frustumCulled = false; mesh.castShadow = shadow && !lean; mesh.receiveShadow = !lean
      if (look.shadow) mesh.customDepthMaterial = look.shadow
      for (let i = 0; i < count; i++) mesh.setMatrixAt(i, none)
      owned.push(mesh)
      const paint = (a, i, c) => { c?.isColor ? colour.copy(c) : colour.set(c); a.setXYZ(i, colour.r, colour.g, colour.b); a.needsUpdate = true }
      return {
        mesh, gait,
        put(i, x, y, z, yaw = 0, size = 1) { m.compose(p.set(x, y, z), q.setFromAxisAngle(up, yaw), typeof size === 'number' ? s.setScalar(size) : s.set(...size)); mesh.setMatrixAt(i, m); mesh.instanceMatrix.needsUpdate = true },
        set(i, matrix) { mesh.setMatrixAt(i, matrix); mesh.instanceMatrix.needsUpdate = true },
        hide(i) { mesh.setMatrixAt(i, none); mesh.instanceMatrix.needsUpdate = true },
        tint: (i, c) => paint(tint, i, c), light: (i, c) => paint(tint2, i, c),
      }
    },
    dispose() { for (const o of owned) o.dispose() },
  }
}

/** Parts to one shape. Each part: a geometry, colour, {metal, rough, glow, paint, limb: [kind, pivot height], at, turn, size}. */
export function parts() {
  const list = [], e = new THREE.Euler()
  const api = {
    add(geometry, c, {metal = .1, rough = .75, glow = 0, paint = 0, limb = [0, 0], at = [0, 0, 0], turn = [0, 0, 0], size = [1, 1, 1]} = {}) {
      const g = geometry.index ? geometry.toNonIndexed() : geometry
      g.applyMatrix4(new THREE.Matrix4().compose(new THREE.Vector3(...at), new THREE.Quaternion().setFromEuler(e.set(...turn)), new THREE.Vector3(...size)))
      list.push({g, c: new THREE.Color(c), surf: [metal, rough, glow, paint], limb})
      if (g !== geometry) geometry.dispose()
      return api
    },
    box: (w, h, d, x, y, z, c, o = {}) => api.add(bevelled(w, h, d, o.bevel ?? Math.min(w, h, d) * .12), c, {...o, at: [x, y, z]}),
    /** No bevel: for lamps, plates and everything small. */
    slab: (w, h, d, x, y, z, c, o = {}) => api.add(new THREE.BoxGeometry(w, h, d), c, {...o, at: [x, y, z]}),
    tube: (r1, r2, h, x, y, z, c, o = {}) => api.add(new THREE.CylinderGeometry(r1, r2, h, o.sides ?? 10), c, {...o, at: [x, y, z]}),
    ball: (r, x, y, z, c, o = {}) => api.add(new THREE.IcosahedronGeometry(r, o.fine ?? 2), c, {...o, at: [x, y, z]}),
    bake({limbs = false} = {}) {
      const total = list.reduce((n, p) => n + p.g.attributes.position.count, 0), out = new THREE.BufferGeometry(), a = {position: 3, normal: 3, hue: 3, surf: 4, limb: 2}
      for (const [name, n] of Object.entries(a)) a[name] = new THREE.BufferAttribute(new Float32Array(total * n), n)
      let k = 0
      for (const {g, c, surf, limb} of list) {
        const n = g.attributes.position.count
        a.position.array.set(g.attributes.position.array, k * 3); a.normal.array.set(g.attributes.normal.array, k * 3)
        for (let i = k; i < k + n; i++) { a.hue.setXYZ(i, c.r, c.g, c.b); a.surf.setXYZW(i, ...surf); a.limb.setXY(i, ...limb) }
        k += n; g.dispose()
      }
      if (!limbs) delete a.limb
      for (const name in a) out.setAttribute(name, a[name])
      return out
    },
  }
  return api
}
/** A box whose edges catch the light. */
export function bevelled(w, h, d, b) {
  const g = new THREE.BoxGeometry(1, 1, 1, 3, 3, 3).toNonIndexed(), p = g.attributes.position, n = g.attributes.normal, v = new THREE.Vector3(), c = new THREE.Vector3(), half = [w / 2, h / 2, d / 2]
  for (let i = 0; i < p.count; i++) {
    const at = [p.getX(i), p.getY(i), p.getZ(i)].map((x, k) => Math.abs(x) > .4 ? Math.sign(x) * half[k] : Math.sign(x) * (half[k] - b))
    v.set(...at); c.set(...at.map((x, k) => Math.min(half[k] - b, Math.max(b - half[k], x)))); v.sub(c)
    if (v.lengthSq() > 1e-12) { v.normalize(); n.setXYZ(i, v.x, v.y, v.z); c.addScaledVector(v, b) }
    p.setXYZ(i, c.x, c.y, c.z)
  }
  g.deleteAttribute('uv')
  return g
}
