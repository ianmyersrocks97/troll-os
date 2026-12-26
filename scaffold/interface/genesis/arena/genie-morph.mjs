// Genie folds into tools: a cloud of characters flies from one shape to the next, and the shape turns solid when it has settled.
import * as THREE from 'spatial-three'
import {GLYPH, looseGlyph} from './post.mjs'
import {INK_BLEND} from './ink.mjs'
import {rng} from './clips.mjs'

const N = 3600
const cyl = (r0, r1, h, n = 20) => new THREE.CylinderGeometry(r0, r1, h, n), box = (w, h, d) => new THREE.BoxGeometry(w, h, d), ballOf = (r, a = 20, b = 14) => new THREE.SphereGeometry(r, a, b), torus = (r, t, arc = Math.PI * 2) => new THREE.TorusGeometry(r, t, 10, 40, arc)
const lathe = pts => new THREE.LatheGeometry(pts.map(([x, y]) => new THREE.Vector2(x, y)), 28)
const at = (g, x, y, z, rx = 0, ry = 0, rz = 0) => g.rotateX(rx).rotateY(ry).rotateZ(rz).translate(x, y, z)
/** Each tool stands on y=0 and is one to one and a half metres big. */
export const FORMS = Object.freeze({
  bench: () => [at(box(2, .14, .7), 0, .82, 0), at(box(2, .05, .62), 0, .3, 0), ...[[-.85, -.25], [.85, -.25], [-.85, .25], [.85, .25]].map(([x, z]) => at(box(.12, .8, .12), x, .4, z)), at(box(.26, .2, .3), .7, .98, .1), at(cyl(.03, .03, .5), .7, 1, .32, 0, 0, Math.PI / 2), at(torus(.17, .03), -.5, .92, 0, Math.PI / 2)],
  anvil: () => [at(cyl(.42, .5, .5, 10), 0, .25, 0), at(box(.42, .3, .34), 0, .64, 0), at(box(1.05, .26, .42), 0, .9, 0), at(new THREE.ConeGeometry(.2, .6, 16), .8, .92, 0, 0, 0, -Math.PI / 2), at(box(.3, .12, .5), -.42, .56, 0)],
  lens: () => [at(torus(.52, .07), 0, 1.15, 0), at(ballOf(.47).scale(1, 1, .16), 0, 1.15, 0), at(cyl(.05, .07, .75), 0, .35, 0), at(cyl(.34, .4, .08), 0, .04, 0), at(torus(.62, .02), 0, 1.15, 0, 0, .7)],
  buckler: () => [at(lathe([[0, .2], [.22, .18], [.3, .1], [.62, .06], [.78, 0], [.8, -.04], [.76, -.05], [.3, .02], [0, .08]]), 0, .95, 0, Math.PI / 2), at(torus(.55, .03), 0, .95, .09), ...Array.from({length: 8}, (_, i) => at(ballOf(.05, 8, 6), Math.cos(i * .785) * .68, .95 + Math.sin(i * .785) * .68, .05))],
  fork: () => [at(cyl(.06, .07, .75), 0, .4, 0), at(ballOf(.1), 0, .05, 0), at(torus(.24, .06, Math.PI), 0, 1, 0, 0, 0, Math.PI), at(cyl(.055, .05, .75), .24, 1.36, 0), at(cyl(.055, .05, .75), -.24, 1.36, 0)],
  wheel: () => [at(cyl(.62, .56, .1, 32), 0, .82, 0), at(cyl(.1, .14, .7), 0, .45, 0), at(cyl(.5, .52, .12, 32), 0, .12, 0), at(lathe([[0, 0], [.2, 0], [.3, .12], [.28, .3], [.16, .42], [.2, .5], [.15, .48], [.1, .4], [0, .1]]), 0, .87, 0)],
  hammer: () => [at(cyl(.06, .08, 1.15), 0, .58, 0), at(box(.75, .36, .36), 0, 1.24, 0), at(box(.1, .42, .42), .38, 1.24, 0), at(box(.1, .42, .42), -.38, 1.24, 0), at(torus(.09, .025), 0, .12, 0, Math.PI / 2)],
  orb: () => [at(ballOf(.52, 28, 20), 0, 1.1, 0), at(torus(.72, .03), 0, 1.1, 0, 1.2, .3), at(torus(.8, .02), 0, 1.1, 0, .4, 1), at(lathe([[0, 0], [.34, 0], [.3, .08], [.1, .14], [.12, .34], [.26, .5], [.2, .52], [0, .4]]), 0, 0, 0)],
  rod: () => [at(cyl(.05, .07, 2), 0, 1.1, 0), at(cyl(.5, .6, .2, 6), 0, .1, 0), at(new THREE.OctahedronGeometry(.17), 0, 2.2, 0), ...[.8, 1.2, 1.6].map(y => at(torus(.14, .03), 0, y, 0, Math.PI / 2))],
  lyre: () => [at(torus(.45, .06, Math.PI * 1.25), 0, .75, 0, 0, 0, Math.PI * .87), at(cyl(.045, .045, .95), 0, 1.35, 0, 0, 0, Math.PI / 2), at(cyl(.04, .05, .6), .42, 1.1, 0, 0, 0, -.1), at(cyl(.04, .05, .6), -.42, 1.1, 0, 0, 0, .1), ...[-.2, -.07, .07, .2].map(x => at(cyl(.009, .009, 1, 5), x, .85, 0)), at(cyl(.3, .36, .1), 0, .1, 0)],
  desk: () => [at(box(1.3, .08, .8), 0, .95, 0, .28), at(box(1.2, .5, .1), 0, .6, -.28), at(box(.1, .9, .6), -.6, .45, 0), at(box(.1, .9, .6), .6, .45, 0), at(cyl(.06, .07, .14), .45, 1.08, -.24), at(new THREE.ConeGeometry(.05, .6, 5), .47, 1.36, -.25, 0, 0, -.3)],
  chest: () => [at(box(1.1, .5, .7), 0, .3, 0), at(cyl(.35, .35, 1.1, 24), 0, .56, 0, 0, 0, Math.PI / 2), at(box(.16, .22, .08), 0, .52, .37), ...[-.4, .4].map(x => at(box(.08, .56, .74), x, .3, 0)), at(cyl(.03, .03, .8), .3, 1.3, 0), at(cyl(.025, .025, .6), .3, 1.7, 0, 0, 0, Math.PI / 2)],
  scale: () => [at(cyl(.04, .06, 1.5), 0, .8, 0), at(cyl(.35, .42, .1), 0, .05, 0), at(cyl(.03, .03, 1.4), 0, 1.5, 0, 0, 0, Math.PI / 2), ...[-.65, .65].flatMap(x => [at(lathe([[0, 0], [.26, .06], [.3, .12], [.27, .12], [0, .04]]), x, .85, 0), at(cyl(.01, .01, .6, 5), x - .12, 1.2, 0, 0, 0, -.2), at(cyl(.01, .01, .6, 5), x + .12, 1.2, 0, 0, 0, .2)]), at(ballOf(.09), 0, 1.6, 0)],
})
// Which tool he becomes beside each god: Ian's genieSupportForm, as one of the shapes above.
export const BESIDE = Object.freeze({genie: 'bench', zeus: 'rod', hera: 'lens', golem: 'wheel', pele: 'orb', loki: 'lens', apollo: 'lyre', brigid: 'desk', ganesh: 'bench', thoth: 'desk', odin: 'chest', merlin: 'desk', iris: 'orb', athena: 'wheel',
  hephaestus: 'anvil', sun_wukong: 'rod', anubis: 'scale', cerberus: 'buckler', prometheus: 'orb', poseidon: 'lens', hermes: 'fork', daedalus: 'hammer', gaia: 'rod', atlas: 'buckler'})

function merged(list) {                                          // one mesh, and points spread evenly over its skin
  const parts = list.map(g => g.index ? g.toNonIndexed() : g), n = parts.reduce((a, g) => a + g.attributes.position.count, 0), p = new Float32Array(n * 3), q = new Float32Array(n * 3)
  let o = 0
  for (const g of parts) { p.set(g.attributes.position.array, o); q.set(g.attributes.normal.array, o); o += g.attributes.position.array.length; g.dispose() }
  const g = new THREE.BufferGeometry()
  g.setAttribute('position', new THREE.BufferAttribute(p, 3)); g.setAttribute('normal', new THREE.BufferAttribute(q, 3))
  return g
}
export function scatter(p, count, seed = 5) {
  const tris = p.length / 9, sums = new Float32Array(tris), r = rng(seed), out = new Float32Array(count * 3)
  let total = 0
  for (let i = 0; i < tris; i++) {
    const o = i * 9, ax = p[o + 3] - p[o], ay = p[o + 4] - p[o + 1], az = p[o + 5] - p[o + 2], bx = p[o + 6] - p[o], by = p[o + 7] - p[o + 1], bz = p[o + 8] - p[o + 2]
    sums[i] = total += Math.hypot(ay * bz - az * by, az * bx - ax * bz, ax * by - ay * bx)
  }
  for (let i = 0; i < count; i++) {
    const want = r() * total
    let a = 0, b = tris - 1
    while (a < b) { const m = a + b >> 1; sums[m] < want ? a = m + 1 : b = m }
    let u = r(), v = r()
    if (u + v > 1) { u = 1 - u; v = 1 - v }
    for (let k = 0; k < 3; k++) out[i * 3 + k] = p[a * 9 + k] + (p[a * 9 + 3 + k] - p[a * 9 + k]) * u + (p[a * 9 + 6 + k] - p[a * 9 + k]) * v
  }
  return out
}

export function createMorph({stage}) {
  const {uTime} = stage.shared, root = new THREE.Group(), cache = new Map(), n = stage.lean ? N / 3 : N
  const g = new THREE.BufferGeometry(), a = new THREE.BufferAttribute(new Float32Array(n * 3), 3), b = new THREE.BufferAttribute(new Float32Array(n * 3), 3), kind = new Float32Array(n * 2)
  for (let i = 0; i < n; i++) kind.set([looseGlyph(Math.random()), Math.random()], i * 2)
  g.setAttribute('position', a); g.setAttribute('goal', b); g.setAttribute('kind', new THREE.BufferAttribute(kind, 2))
  const u = {uTime, tAtlas: {value: stage.atlas}, k: {value: 1}, show: {value: 0}, tall: stage.post.size}
  const dots = new THREE.Points(g, new THREE.ShaderMaterial({transparent: true, depthWrite: false, ...INK_BLEND, uniforms: u,
    vertexShader: 'attribute vec3 goal;attribute vec2 kind;uniform float uTime,k,show;uniform vec2 tall;varying float c,s;void main(){c=kind.x;s=kind.y;float t=smoothstep(kind.y*.45,kind.y*.45+.55,k),mid=sin(t*3.1416);vec3 p=mix(position,goal,t);float a=mid*2.6+uTime*.15*0.;p.xz=mat2(cos(a),-sin(a),sin(a),cos(a))*p.xz*(1.+mid*.7);p.y+=mid*(.35+kind.y*.7);p+=normalize(goal+.001)*sin(uTime*2.+kind.y*40.)*.012;vec4 v=modelViewMatrix*vec4(p,1.);gl_Position=projectionMatrix*v;gl_PointSize=show<.01?0.:clamp((.05+mid*.05)*tall.y/-v.z*1.4,2.,40.);}',
    fragmentShader: GLYPH + 'uniform float show;varying float c,s;void main(){float g=glyph(floor(c+.5),gl_PointCoord);if(g<.25)discard;gl_FragColor=vec4(mix(vec3(.25,.95,.82),vec3(1.,.78,.4),step(.72,s))*g*show*1.35,2.5);}'}))
  dots.frustumCulled = false
  const skin = new THREE.MeshStandardMaterial({color: '#1f5b63', emissive: '#1fb7a6', emissiveIntensity: .18, metalness: .65, roughness: .28, transparent: true, opacity: 0})
  skin.onBeforeCompile = s => { s.fragmentShader = s.fragmentShader.replace('#include <emissivemap_fragment>', '#include <emissivemap_fragment>\nfloat rim=pow(1.-abs(dot(normalize(vNormal),normalize(vViewPosition))),2.5);totalEmissiveRadiance+=vec3(1.,.72,.32)*rim*.9;') }
  const solid = new THREE.Mesh(new THREE.BufferGeometry(), skin)
  solid.castShadow = !stage.lean; solid.visible = false
  root.add(dots, solid); stage.scene.add(root)
  function shape(name) {
    if (!Object.hasOwn(FORMS, name)) throw Error('Unknown form: ' + name)
    if (!cache.has(name)) { const mesh = merged(FORMS[name]()); cache.set(name, {mesh, points: scatter(mesh.attributes.position.array, n)}) }
    return cache.get(name)
  }
  let form = null
  // A standing figure, for the moment when he leaves or takes his own shape again.
  const figure = scatter(merged([at(ballOf(.16), 0, 1.72, 0), at(cyl(.2, .3, .7), 0, 1.25, 0), at(cyl(.3, .06, 1), 0, .5, 0), at(cyl(.06, .05, .7), .35, 1.2, 0, 0, 0, .5), at(cyl(.06, .05, .7), -.35, 1.2, 0, 0, 0, -.5)]).attributes.position.array, n)
  return {
    root, get form() { return form }, get busy() { return u.k.value < 1 },
    become(name) {                                               // null: he is himself again
      a.array.set(form ? shape(form).points : figure); b.array.set(name ? shape(name).points : figure)
      a.needsUpdate = b.needsUpdate = true; u.k.value = 0; u.show.value = 1
      form = name; solid.visible = false
      if (name) solid.geometry = shape(name).mesh
    },
    update(dt) {
      if (u.k.value < 1) u.k.value = Math.min(1, u.k.value + dt / .95)
      const settled = u.k.value >= 1
      u.show.value += ((settled ? form ? .34 : 0 : 1) - u.show.value) * (1 - Math.exp(-dt * (settled ? 3 : 9)))
      solid.visible = !!form && u.k.value > .7
      skin.opacity = form ? Math.min(1, Math.max(0, (u.k.value - .7) / .3)) : 0
      skin.transparent = skin.opacity < 1; dots.visible = u.show.value > .01
    },
    dispose() { root.removeFromParent(); g.dispose(); dots.material.dispose(); skin.dispose(); for (const c of cache.values()) c.mesh.dispose() },
  }
}
