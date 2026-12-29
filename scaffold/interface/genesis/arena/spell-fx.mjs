// What a spell looks like and what it does to the world. One recipe per spell; the recipes share a few well-made parts.
import * as THREE from 'spatial-three'
import {INK_BLEND} from './ink.mjs'
import {NOISE} from './world.mjs'
import {STONE, TRIM, WALL} from './layout.mjs'
import {createAdversary, MOVES, samplePose} from './brawler.mjs'

const SPARKS = 14000, V = (x = 0, y = 0, z = 0) => new THREE.Vector3(x, y, z), UP = V(0, 1, 0), WHITE = new THREE.Color('#fff')
const COMMON = 'varying vec2 vUv;varying vec3 vN,vW,vP;uniform vec3 colour,second;uniform float uTime,k,seed,fade;float pw(float a,float b){return pow(max(a,0.),b);}' + NOISE
const VERT = 'varying vec2 vUv;varying vec3 vN,vW,vP;void main(){vUv=uv;vP=position;vec4 w=modelMatrix*vec4(position,1.);vW=w.xyz;vN=normalize(mat3(modelMatrix)*normal);gl_Position=projectionMatrix*viewMatrix*w;}'
// k runs 0..1 over the part's life, fade is its strength.
const LOOKS = {
  ball: 'float f=1.-abs(dot(normalize(vN),normalize(cameraPosition-vW)));float n=fbm(vP.xy*5.+uTime*2.+seed)*fbm(vP.yz*6.-uTime*1.5);float a=pw(f,2.)*1.5+n*1.8+.12;gl_FragColor=vec4(mix(second,colour,clamp(f+n,0.,1.))*a*fade,1.);',
  core: 'float f=abs(dot(normalize(vN),normalize(cameraPosition-vW)));gl_FragColor=vec4((colour*.9+vec3(1.)*pw(f,5.)*.7)*f*fade*1.9,1.);',
  wave: 'float n=vnoise(vec2(vUv.x*60.+seed,vUv.y*3.-uTime*5.));float a=pw(1.-vUv.y,2.4)*(.45+n)*fade;gl_FragColor=vec4(mix(colour,second,vUv.y)*a*1.8,1.);',
  beam: 'float f=abs(dot(normalize(vN),normalize(cameraPosition-vW)));float n=fbm(vec2(vUv.x*6.+seed,vUv.y*9.-uTime*7.));float ends=smoothstep(0.,.05,vUv.y)*smoothstep(1.,.93,vUv.y);gl_FragColor=vec4(mix(colour,second,n)*(pw(f,1.5)*1.4+n*1.6)*fade*ends,1.);',
  dome: 'vec2 q=vec2(atan(vP.z,vP.x)*3.82,vP.y*7.);q.x+=step(.5,fract(q.y*.5))*.5;vec2 c=abs(fract(q)-.5);float line=smoothstep(.42,.49,max(c.x,c.y));float f=1.-abs(dot(normalize(vN),normalize(cameraPosition-vW)));float sweep=smoothstep(.12,.0,abs(vP.y-fract(uTime*.5+seed)));gl_FragColor=vec4((colour*(line*.5+pw(f,2.5)*.9)+second*sweep*.7)*fade*smoothstep(-.02,.12,vP.y),1.);',
  slash: 'vec2 p=vUv*2.-1.;float r=length(p),a=atan(p.y,p.x);float body=smoothstep(.98,.9,r)*smoothstep(.55,.95,r+abs(a)*.16);float tip=smoothstep(1.35,.5,abs(a));float run=smoothstep(k*3.4-1.1,k*3.4-1.7,abs(a)-1.4);gl_FragColor=vec4((colour*body*1.6+vec3(1.)*smoothstep(.06,.0,abs(r-.94))*1.2)*tip*fade,1.);',
  eye: 'vec2 p=vUv*2.-1.;float r=length(p*vec2(1.,1.35)),lid=smoothstep(.95,.85,abs(p.y)*1.9+p.x*p.x*.9);float iris=smoothstep(.5,.46,r),pupil=smoothstep(.2,.17,r),ring=smoothstep(.05,.0,abs(r-.36));float feather=smoothstep(1.,.2,length(p))*.25*(.6+.4*sin(atan(p.y,p.x)*34.));vec3 c=second*feather+lid*(colour*(1.-iris)*.25+second*iris*(.8+.5*sin(atan(p.y,p.x)*22.))+colour*ring*2.);c*=1.-pupil*.95;gl_FragColor=vec4(c*fade,1.);',
  water: 'float foam=smoothstep(.8,1.05,vUv.y+fbm(vec2(vUv.x*24.,uTime*2.))*.3);float n=fbm(vec2(vUv.x*20.,vUv.y*5.-uTime*3.));gl_FragColor=vec4((mix(colour*.75,mix(colour,second,.5),n)*(.55+vUv.y*.9)+second*foam*.9)*fade,1.);',
  // A bright narrow bolt runs through a softer halo.
  bolt: 'float x=abs(vUv.y*2.-1.);gl_FragColor=vec4((colour*pw(1.-x,1.6)*1.1+vec3(1.)*pw(1.-x,14.)*1.3)*fade,1.);',
}

// colour, second colour, the caster's move
export const SPELLS = Object.freeze({
  'genie.cleave': ['#ff4668', '#ffd9df', 'slash'], 'genie.blue': ['#3f8cff', '#b8f3ff', 'thrust'], 'genie.purple': ['#a14bff', '#ff8af0', 'hurl'], 'genie.domain': ['#a884ff', '#ffd08a', 'raise'],
  'genie.mimic_echo': ['#6ff0da', '#ffe19a', 'clap'], 'genie.tool_morph': ['#6ff0da', '#ffe19a', 'hold'],
  'zeus.keraunos_chain': ['#9fc6ff', '#fff3b8', 'hurl'], 'zeus.aegis_domain': ['#7aa7ff', '#ffe28a', 'raise'], 'hera.peacock_vigil': ['#38d6b0', '#6a6bff', 'point'],
  'golem.clay_sculpt': ['#d88b56', '#ffd7a1', 'hold'], 'golem.monolith_raise': ['#e0a368', '#ffe6bf', 'raise'], 'pele.caldera_forge': ['#ff6a1f', '#ffd35c', 'smash'], 'pele.magma_trench': ['#ff5316', '#ffc04a', 'slash'],
  'loki.illusion_splice': ['#5dff9b', '#e9ffd2', 'slash'], 'loki.mirror_still': ['#a8ffcf', '#ffffff', 'point'], 'apollo.solar_chord': ['#ffc23d', '#fff2b8', 'clap'], 'brigid.hearth_quill': ['#ff9a55', '#ffe9c8', 'point'],
  'ganesh.obstacle_breaker': ['#ffae3b', '#ff5d8a', 'smash'], 'thoth.emerald_index': ['#2fe08a', '#d7ffe6', 'point'], 'odin.raven_recall': ['#8fa3ff', '#dfe6ff', 'raise'], 'merlin.void_equation': ['#a45cff', '#ff6fc1', 'hurl'],
  'iris.rainbow_jump': ['#ff8fd8', '#8fe9ff', 'raise'], 'athena.aegis_loom': ['#ffd982', '#9fd8ff', 'clap'], 'hephaestus.anvil_compile': ['#ff8a2b', '#ffe7a8', 'smash'], 'wukong.clone_strike': ['#ffc93d', '#fff1b0', 'cross'],
  'anubis.feather_scale': ['#ffcf5a', '#8ff0ff', 'hold'], 'cerberus.three_head_lock': ['#ff3b5c', '#ffb199', 'smash'], 'prometheus.stolen_fire': ['#ff7a1a', '#ffe46b', 'thrust'],
  'poseidon.tidal_surge': ['#2bb8ff', '#c8fbff', 'thrust'], 'poseidon.trident_fracture': ['#35d6e8', '#e8ffff', 'smash'], 'hermes.wind_blade': ['#a6ffe4', '#ffffff', 'slash'], 'daedalus.labyrinth': ['#e3b46a', '#fff0cf', 'raise'],
  'gaia.root_mend': ['#66e06a', '#eaffb0', 'raise'], 'atlas.bedrock_brace': ['#7fd0ff', '#ffe3a6', 'raise'],
})
const SURFACE = {
  ball: 'Plasma / Energy Beam', core: 'Crystal Ball Mist', wave: 'Shockwave Ring',
  beam: 'Laser Sight / Beam', dome: 'Forcefield / Hex Shield', slash: 'Electric Arc / Tesla',
  eye: 'Eyeball / Iris', water: 'Splash Crown', bolt: 'Storm Lightning Bolt',
}
const RAINBOW = ['#ff5a6e', '#ff9d42', '#ffe05a', '#5fe88a', '#55b9ff', '#a77bff']

export function createSpellFX({stage, hooks}) {
  const {scene, world, shared, post, clock} = stage, {uTime} = shared
  const group = new THREE.Group(), parts = new Set(), waits = [], shapes = {
    ball: new THREE.IcosahedronGeometry(1, 5), tube: new THREE.CylinderGeometry(1, 1, 1, 20, 1, true).translate(0, .5, 0).rotateX(Math.PI / 2), dome: new THREE.SphereGeometry(1, 40, 20, 0, Math.PI * 2, 0, Math.PI / 2), quad: new THREE.PlaneGeometry(2, 2)}
  scene.add(group)
  const lamps = [0, 1].map(() => { const l = new THREE.PointLight('#fff', 0, 70, 1.6); group.add(l); return l })
  let lamp = 0, domain = null
  const ground = world.ground, floor = (x, z, h = 0) => V(x, ground(x, z) + h, z)

  // ---- sparks: light and dust moved entirely by the graphics card
  const sg = new THREE.BufferGeometry(), from = new Float32Array(SPARKS * 3), speed = new Float32Array(SPARKS * 3), born = new Float32Array(SPARKS * 4).fill(-99), paint = new Float32Array(SPARKS * 4)
  const age = {value: 0}     // sparks are born by this clock, so they must also age by it
  for (const [n, a, s] of [['position', from, 3], ['speed', speed, 3], ['born', born, 4], ['paint', paint, 4]]) sg.setAttribute(n, new THREE.BufferAttribute(a, s))
  const tall = {value: 800}, sparks = new THREE.Points(sg, new THREE.ShaderMaterial({transparent: true, depthWrite: false, ...INK_BLEND, uniforms: {uTime: age, tall},
    vertexShader: `attribute vec3 speed;attribute vec4 born,paint;uniform float uTime,tall;varying vec4 c;varying float g;void main(){float t=uTime-born.x,k=t/born.y;c=vec4(paint.rgb,1.-k);g=paint.a;
vec3 p=position+speed*(1.-exp(-t*1.7))/1.7;p.y-=born.w*t*t*.5;p+=vec3(sin(t*5.+position.x*9.),cos(t*4.+position.y*7.),sin(t*4.5+position.z*8.))*.09;vec4 v=modelViewMatrix*vec4(p,1.);gl_Position=projectionMatrix*v;gl_PointSize=(k<0.||k>=1.)?0.:clamp(born.z*tall/-v.z*(g<1.?1.-k*.4:.7+k*1.6),tall*.0065,tall*.042);}`,
    fragmentShader: `varying vec4 c;varying float g;
void main(){
 if(c.a<=0.||c.a>1.)discard;
 float seed=fract(g),dust=step(1.,g);vec2 q=gl_PointCoord-.5;
 float a=(seed-.5)*(2.+(1.-c.a)*7.);
 q=mat2(cos(a),-sin(a),sin(a),cos(a))*q;
 float r=length(q*mix(vec2(1.,2.4+seed),vec2(1.),dust));
 float soft=1.-smoothstep(mix(.13,.05,dust),.49,r);
 float energy=soft*c.a*mix(.8+1.25*c.a,.55,dust);
 if(energy<.015)discard;
 gl_FragColor=vec4(c.rgb*energy,clamp(energy,0.,1.));
}`}))
  sparks.userData.emissiveVfx = true
  sparks.userData.surface = 'Floating Embers / Sparks'
  sparks.frustumCulled = false
  group.add(sparks)
  let next = 0, touched = [Infinity, -1]
  const tone = new THREE.Color()
  function spark(p, v, colour, {life = 1.2, size = .34, fall = 5, dust = 0} = {}) {
    const i = next; next = (next + 1) % SPARKS
    from.set([p.x, p.y, p.z], i * 3); speed.set([v.x, v.y, v.z], i * 3); born.set([age.value = clock.time, life, size, fall], i * 4)
    tone.set(colour); paint.set([tone.r, tone.g, tone.b, Math.random() * .999 + dust], i * 4)
    touched = [Math.min(touched[0], i), Math.max(touched[1], i)]
  }
  function burst(at, n, colour, {force = 9, rise = .6, spread = .3, ...rest} = {}) {
    const count = stage.lean ? Math.ceil(n * .55) : Math.ceil(n * 2.6)
    const p = V(), v = V(), pale = new THREE.Color(colour).lerp(WHITE, .5)
    for (let i = 0; i < count; i++) {
      v.set(Math.random() - .5, (Math.random() - .3) * (1 + rise), Math.random() - .5).normalize().multiplyScalar(force * (.28 + Math.random() * 1.15))
      p.copy(at).addScaledVector(v, spread / Math.max(.2, force))
      const tier = i % 5
      const sz = tier === 0 ? (rest.size ?? .34) * 1.45 : tier === 1 ? (rest.size ?? .34) * .68 : (rest.size ?? .34)
      const fall = tier === 2 ? -1.4 : (rest.fall ?? 5)
      spark(p, v, tier === 0 ? pale : colour, {...rest, size: sz * .78, fall, life: (rest.life ?? 1.35) * (.55 + Math.random())})
    }
  }
  function swirl(at, r, n, colour, second = '#ffffff', {rise = 3.2, life = 1.4, size = .38} = {}) {
    const count = stage.lean ? Math.ceil(n / 2) : n
    for (let i = 0; i < count; i++) {
      const a = (i / count) * Math.PI * 2 + Math.random() * .4
      const rr = r * (.35 + Math.random() * .75)
      const p = V(at.x + Math.cos(a) * rr, at.y + (Math.random() - .3) * 1.4, at.z + Math.sin(a) * rr)
      const v = V(-Math.sin(a) * 6.5, rise * (.4 + Math.random()), Math.cos(a) * 6.5)
      spark(p, v, i % 3 === 0 ? second : colour, {life: life * (.6 + Math.random() * .7), size: size * (.75 + Math.random() * .55), fall: -1.1})
    }
  }

  /** Whatever breaks, by a spell, a fist or a falling neighbour, scatters fragments of its own colour and leaves dust. */
  function debris() {
    const broken = world.broken
    if (!broken?.length) return
    const each = Math.min(stage.lean ? 5 : 14, Math.ceil((stage.lean ? 500 : 2200) / broken.length)), p = V(), v = V(), pos = world.pieces.pos, size = world.pieces.size
    for (const id of broken) {
      const o = id * 3, tint = world.tintOf(id)
      for (let i = 0; i < each; i++) {
        const dust = i % 4 === 3 ? 1 : 0
        p.set(pos[o] + (Math.random() - .5) * size[o], pos[o + 1] + (Math.random() - .5) * size[o + 1], pos[o + 2] + (Math.random() - .5) * size[o + 2])
        v.set(Math.random() - .5, Math.random() * .8, Math.random() - .5).multiplyScalar(dust ? 2.2 : 8)
        spark(p, v, tint, dust ? {life: 2 + Math.random() * 2, size: .5, fall: -.35, dust} : {life: .7 + Math.random() * 1.1, size: .2 + Math.random() * .22, fall: 9})
      }
    }
    broken.length = 0
  }

  // ---- parts
  const paintOf = (look, colour, second) => new THREE.ShaderMaterial({transparent: true, depthWrite: false, side: THREE.DoubleSide, ...INK_BLEND, vertexShader: VERT, fragmentShader: COMMON + 'void main(){' + LOOKS[look] + 'gl_FragColor.rgb*=smoothstep(.6,7.,distance(cameraPosition,vW));float energy=max(gl_FragColor.r,max(gl_FragColor.g,gl_FragColor.b));if(energy<.008)discard;gl_FragColor.a=clamp(energy*1.8,0.,1.);}',
    uniforms: {uTime, colour: {value: new THREE.Color(colour)}, second: {value: new THREE.Color(second)}, k: {value: 0}, fade: {value: 1}, seed: {value: Math.random() * 50}}})
  // One of each look, too small to see, drawn with the first pictures: its shader is ready before the first spell, and stays.
  const warm = Object.keys(LOOKS).map(look => { const m = new THREE.Mesh(shapes.quad, paintOf(look, '#fff', '#fff')); m.scale.setScalar(1e-6); m.frustumCulled = false; group.add(m); return m })
  let warming = 8
  function part(shape, look, colour, secs, tick, {second = '#ffffff', fade = k => 1 - k} = {}) {
    const m = paintOf(look, colour, second)
    const own = typeof shape !== 'string', mesh = new THREE.Mesh(own ? shape : shapes[shape], m)
    mesh.frustumCulled = false
    mesh.userData.emissiveVfx = true
    mesh.userData.surface = SURFACE[look]
    group.add(mesh)
    const p = {mesh, age: 0, secs, tick, fade, own, end() { mesh.removeFromParent(); m.dispose(); if (own) mesh.geometry.dispose(); parts.delete(p) }}
    tick?.(0, mesh, 0)
    parts.add(p)
    return p
  }
  function object(mesh, secs, tick, end) {                        // a solid thing for a while
    group.add(mesh)
    const p = {mesh, age: 0, secs, tick, end() { mesh.removeFromParent(); end?.(); parts.delete(p) }}
    tick(0, mesh, 0); parts.add(p)
    return p
  }
  const later = (s, f) => waits.push({at: clock.time + s, f})
  const flash = (at, colour, power = 400) => { const l = lamps[lamp++ % 2]; l.position.copy(at); l.position.y += 1.5; l.color.set(colour); l.intensity = power }
  const ease = k => 1 - (1 - k) ** 3
  const ball = (at, r, colour, secs, o = {}) => part('ball', o.look ?? 'ball', colour, secs, (k, m) => { m.position.copy(o.path ? o.path(k) : at); m.scale.setScalar(r * (o.grow ? o.grow(k) : ease(Math.min(1, k * 3)))) }, o)
  function ring(at, r, colour, secs = .9, {height = 2.4, second = '#ffffff', shrink = false} = {}) {
    const N = 72, g = new THREE.CylinderGeometry(1, 1, 1, N, 1, true), pos = g.attributes.position
    return part(g, 'wave', colour, secs, k => {
      const R = r * (shrink ? 1 - ease(k) : ease(k)) + .05, h = height * (1 - k * .6)
      for (let i = 0; i < pos.count; i++) { const a = g.attributes.uv.getX(i) * Math.PI * 2, x = at.x + Math.cos(a) * R, z = at.z + Math.sin(a) * R; pos.setXYZ(i, x, ground(x, z) - .1 + g.attributes.uv.getY(i) * h, z) }
      pos.needsUpdate = true
    }, {second, fade: k => 1.4 * (1 - k)})
  }
  function beam(a, b, r, colour, secs, {second = '#ffffff', grow = .18} = {}) {
    const d = b.clone().sub(a), l = d.length()
    return part('tube', 'beam', colour, secs, (k, m) => { m.position.copy(a); m.lookAt(b); const w = r * Math.min(1, k * 9) * (1 - Math.max(0, k - .6) * 2.4); m.scale.set(Math.max(.01, w), Math.max(.01, w), l * Math.min(1, k / grow)) }, {second, fade: k => 1.6 * (1 - Math.max(0, k - .55) * 2.2)})
  }
  function bolt(a, b, colour, secs = .4, {wild = .12, width = .22, slow = false, bend = 0} = {}) {
    const N = 26, g = new THREE.PlaneGeometry(1, 1, N, 1), pos = g.attributes.position, d = b.clone().sub(a), l = d.length(), side = V().crossVectors(d, UP).normalize(), lift = V().crossVectors(side, d).normalize(), p = V(), w = V(), eye = V()
    let old = -1, offs = []
    return part(g, 'bolt', colour, secs, (k, m, age) => {
      const now = slow ? 0 : Math.floor(age * 24)
      if (now !== old) { old = now; offs = Array.from({length: N + 1}, (_, i) => { const s = i === 0 || i === N ? 0 : wild * l; return [(Math.random() - .5) * s, (Math.random() - .5) * s] }) }
      const shown = slow ? Math.min(1, k * 2.2) : 1
      for (let i = 0; i <= N; i++) {
        const t = i / N * shown
        p.copy(a).addScaledVector(d, t).addScaledVector(side, offs[i][0]).addScaledVector(lift, offs[i][1] + Math.sin(t * Math.PI) * bend * l)
        w.crossVectors(d, eye.copy(stage.camera.position).sub(p)).setLength(width * 3 * Math.min(1, eye.length() / 12) * (slow ? 1 - t * .5 : 1))
        pos.setXYZ(i, p.x + w.x, p.y + w.y, p.z + w.z); pos.setXYZ(i + N + 1, p.x - w.x, p.y - w.y, p.z - w.z)
      }
      pos.needsUpdate = true
    }, {fade: k => 2.2 * (1 - k * k)})
  }
  const dome = (at, r, colour, secs, second = '#ffffff') => part('dome', 'dome', colour, secs, (k, m) => { m.position.copy(at); m.scale.setScalar(r * ease(Math.min(1, k * 5))); m.rotation.y = k * 2 }, {second, fade: k => 1.3 * Math.min(1, (1 - k) * 4)})
  const slash = (at, look, r, colour, secs, roll, path) => part('quad', 'slash', colour, secs, (k, m) => { m.position.copy(path ? path(k) : at); m.up.set(0, 1, 0); m.lookAt(look); m.rotateX(-Math.PI / 2); m.rotateZ(-Math.PI / 2); m.rotateX(roll); m.scale.setScalar(r) }, {fade: k => 2 * (1 - k)})
  /** Everything that breaks goes through here, so foes and buildings feel the same blow. */
  function hit(at, r, force, extra = {}) {
    const broke = force ? world.pieces.blast(at.x, at.y, at.z, r, force) : 0
    hooks.hit({at, r, force, broke, ...extra})
    hooks.shake(Math.min(1, force / 26 + r / 50))
  }
  const crater = (at, r, depth, hot = 0) => world.crater(at.x, at.z, r, depth, hot)
  function column(x, z, w, h, n, tint, kind = STONE, yaw = 0) {
    const y = ground(x, z) - .4
    return Array.from({length: n}, (_, j) => ({x, y: y + h * (j + .5), z, w, h, d: w, yaw, base: j === 0, key: [0, j, 0], kind, tint}))
  }
  /** Close the sky: rings of runes, slow time, and when it opens everything inside takes the blow. */
  function closeSky(colour, secs, end) { domain = {left: secs, end, shut: 1}; shared.uDomainColor.value.set(colour); hooks.slow(.4, secs) }

  const facing = (a, b) => V().subVectors(b, a).setY(0).normalize(), sideOf = d => V(-d.z, 0, d.x)
  function purple(x, colour, second, size = 1) {
    const d = facing(x.from, x.at), end = x.from.clone().addScaledVector(d, 62), y = x.from.y
    ball(x.from, 1.5 * size * x.power, colour, 1.25, {second, path: k => x.from.clone().addScaledVector(d, Math.max(0, k - .22) * 78).setY(y + .4), grow: k => Math.min(1, k * 6)})
    ball(x.from, .8 * size * x.power, second, 1.25, {look: 'core', path: k => x.from.clone().addScaledVector(d, Math.max(0, k - .22) * 78).setY(y + .4), grow: k => Math.min(1, k * 6)})
    for (let i = 0; i < 12; i++) later(.27 + i * .075, () => {
      const p = x.from.clone().addScaledVector(d, 3 + i * 4.9), prev = x.from.clone().addScaledVector(d, Math.max(1, i * 4.9 - 2))
      p.y = Math.max(ground(p.x, p.z) + 1.4, y)
      hit(p, 4.6 * size * x.power, 13 * x.power, {beam: true})
      world.dig([prev.x, prev.z], [p.x, p.z], 2.6 * size * x.power, 2.4, .3)
      burst(p, 46, colour, {force: 13, spread: 1.2}); swirl(p, 3.8 * size, 28, colour, second, {rise: 2.5, life: 1.2}); if (i % 2 === 0) { flash(p, colour, 700); ring(p, 7.5, colour, .65, {second}) }
    })
    return end
  }

  const RECIPES = {
    'genie.cleave'(x, c, s) {
      const [a, b] = x.line ?? [x.at.clone().addScaledVector(sideOf(facing(x.from, x.at)), -13).setY(x.at.y + 6), x.at.clone().addScaledVector(sideOf(facing(x.from, x.at)), 13).setY(x.at.y + .5)]
      const along = b.clone().sub(a), look = facing(x.from, x.at), n = V().crossVectors(along, look).normalize()
      const eye = stage.camera, p = a.clone().project(eye), q = b.clone().project(eye), sx = (q.x - p.x) * eye.aspect, sy = q.y - p.y, l = Math.hypot(sx, sy) || 1
      const nx = -sy / l, ny = sx / l
      post.look.uSplit.value.set(nx, ny, (p.x * eye.aspect * nx + p.y * ny) / 2, 1)
      bolt(a, b, c, .5, {wild: .004, width: .5}); bolt(a, b, '#ffffff', .35, {wild: 0, width: .16})
      const mid = a.clone().lerp(b, .5)
      const broke = world.pieces.cut([a.x, a.y, a.z], [b.x, b.y, b.z], n.toArray(), 40)
      hooks.hit({at: mid, r: along.length() / 2 + 3, force: 12 * x.power, cut: true, broke}); hooks.shake(.5)
      for (let i = 0; i < 18; i++) burst(a.clone().lerp(b, i / 17), 16, c, {force: 8, rise: 1.2, life: 1.5})
      swirl(mid, 5.5, 44, c, s, {rise: 2.2, life: 1.4})
    },
    'genie.blue'(x, c, s) {
      const at = x.at.clone().setY(Math.max(x.at.y, ground(x.at.x, x.at.z)) + 2.5)
      ball(at, 2.6 * x.power, c, 1, {second: s, grow: k => k < .7 ? 1 - k * .8 : (k - .7) * 14})
      for (let i = 0; i < 12; i++) later(i * .05, () => { world.pieces.pull(at.x, at.y, at.z, 13 * x.power, 60, .05); if (i % 2 === 0) swirl(at, 5.2, 22, c, s, {rise: 1.4, life: .85}) })
      later(.68, () => { hit(at, 9 * x.power, 17 * x.power); ring(at, 13 * x.power, c, .8, {second: s}); burst(at, 220, c, {force: 19, spread: 1.4}); swirl(at, 8, 60, c, s, {rise: 3.8, life: 1.6}); flash(at, c, 400); crater(at, 4, 1.4) })
    },
    'genie.purple': (x, c, s) => purple(x, c, s),
    'genie.domain'(x, c) { shatter(x, c, 8) },
    'genie.mimic_echo'(x, c) { burst(x.from, 60, c, {force: 5}); const id = hooks.echo(); if (id && RECIPES[id] && !id.startsWith('genie.')) later(.35, () => run(id, {...x, power: x.power * .9})); else later(.35, () => run('genie.blue', x)) },
    'genie.tool_morph'(x, c) { burst(x.from, 90, c, {force: 4, fall: -1}); hooks.morph() },
    'zeus.keraunos_chain'(x, c, s) {
      const sky = x.from.clone().add(V(4, 46, -4)), targets = [x.at.clone().add(V(0, 2, 0)), ...hooks.targets().map(t => t.clone())].slice(0, 4), d = facing(x.from, x.at)
      while (targets.length < 4) targets.push(x.at.clone().addScaledVector(sideOf(d), (targets.length % 2 ? 1 : -1) * 9).addScaledVector(d, targets.length * 3).add(V(0, 1.5, 0)))
      bolt(sky, x.from, s, .5, {width: .5}); flash(x.from, c, 900)
      let last = x.from.clone()
      targets.forEach((t, i) => later(.22 + i * .17, () => {
        const a = last; last = t
        bolt(a, t, c, .55, {width: .42}); bolt(a, t, '#ffffff', .4, {width: .14, wild: .16}); bolt(t.clone().add(V((Math.random() - .5) * 14, 40, (Math.random() - .5) * 14)), t, c, .35, {width: .55})
        for (let j = 0; j < 3; j++) bolt(t, floor(t.x + (Math.random() - .5) * 12, t.z + (Math.random() - .5) * 12), s, .3, {width: .1, wild: .2})
        hit(t, 5.5 * x.power, 13 * x.power); burst(t, 60, s, {force: 13, life: .7}); ring(t, 6, c, .5); flash(t, c, 500); crater(t, 2.2, .7, .5)
      }))
    },
    'zeus.aegis_domain'(x, c, s) { shatter(x, c, 6); for (let i = 0; i < 9; i++) later(.6 + i * .55, () => { const p = floor(x.at.x + (Math.random() - .5) * 30, x.at.z + (Math.random() - .5) * 30); bolt(p.clone().add(V(3, 50, 0)), p, c, .4, {width: .6}); flash(p, s, 900); burst(p, 24, s) }) },
    'hera.peacock_vigil'(x, c, s) {
      for (let i = 0; i < 9; i++) {
        const a = (i - 4) / 9 * 2.6, back = facing(x.at, x.from), at = x.from.clone().add(V(0, 5 + Math.cos(a) * 3.4, 0)).addScaledVector(sideOf(back), Math.sin(a) * 6)
        part('quad', 'eye', c, 5, (k, m) => { m.position.copy(at).y += Math.sin(k * 14 + i) * .16; m.lookAt(k > .15 && k < .9 ? stage.camera.position : x.at); m.scale.setScalar(1.35 * Math.min(1, k * 12) * Math.min(1, (1 - k) * 8)) }, {second: s, fade: () => 1.5})
        later(.5 + i * .12, () => { burst(at, 14, c, {force: 3}); if (i % 3 === 0) beam(at, x.at, .16, c, 1.4, {second: s}) })
      }
      later(.8, () => { ring(x.at, 8, c, 1.4, {second: s}); hit(x.at, 6, 0, {watch: true}) })
    },
    'golem.clay_sculpt'(x, c, s) {
      const p = x.at, hand = []
      for (const [dx, dz, w, n, h] of [[0, 0, 2.6, 2, 1.5], [-.95, .1, .75, 4, 1.4], [-.3, 0, .8, 5, 1.35], [.4, 0, .8, 5, 1.3], [1.05, .1, .7, 4, 1.25], [1.7, .9, .7, 3, 1.2]]) hand.push(column(p.x + dx, p.z + dz, w, h, n, '#b57a52', STONE, .2))
      hand.forEach(b => world.raise(b)); burst(floor(p.x, p.z, 1), 120, c, {force: 7}); ring(p, 6, c, .9, {second: s}); hit(floor(p.x, p.z, 2), 4, 4 * x.power, {grab: true}); hooks.sculpt()
    },
    'golem.monolith_raise'(x, c, s) {
      const d = facing(x.from, x.at), r = sideOf(d)
      for (let i = -2; i <= 2; i++) later(Math.abs(i) * .12, () => { const p = x.at.clone().addScaledVector(r, i * 3.1); world.raise(column(p.x, p.z, 1.9, 1.7, 5 - Math.abs(i), '#c0a284', TRIM, Math.atan2(d.x, d.z))); burst(floor(p.x, p.z, .5), 34, c, {force: 6}); ring(p, 3.5, c, .7, {second: s}); hooks.shake(.35) })
      later(.3, () => hooks.hit({at: x.at, r: 5, force: 11 * x.power}))
    },
    'pele.caldera_forge'(x, c, s) {
      flash(x.at, c, 500); hooks.shake(.6)
      for (let i = 0; i < 5; i++) later(i * .12, () => { crater(x.at, 9, -.75, .1); crater(x.at, 5.5, 1.5, .35); burst(floor(x.at.x, x.at.z, 1), 70, i % 2 ? s : c, {force: 15, rise: 2.4, fall: 13, life: 1.8, size: .45}); flash(x.at, c, 533) })
      later(.35, () => { hit(floor(x.at.x, x.at.z, 1), 8 * x.power, 18 * x.power); ring(x.at, 15, c, 1.2, {second: s, height: 4}) })
      for (let i = 0; i < 22; i++) later(.7 + i * .11, () => burst(floor(x.at.x, x.at.z, .6), 12, Math.random() < .5 ? c : s, {force: 9, rise: 3, fall: 9, life: 1.6}))
    },
    'pele.magma_trench'(x, c, s) {
      const [a, b] = x.line ? x.line.map(p => p.clone()) : [x.from.clone().addScaledVector(facing(x.from, x.at), 3), x.at.clone().addScaledVector(facing(x.from, x.at), 10)]
      for (let i = 0; i < 14; i++) later(i * .055, () => { const p = a.clone().lerp(b, i / 14), q = a.clone().lerp(b, (i + 1) / 14); world.dig([p.x, p.z], [q.x, q.z], 2.1, 2.2, 1); const g = floor(q.x, q.z, .4); burst(g, 26, i % 2 ? c : s, {force: 8, rise: 2, fall: 10}); flash(g, c, 700); if (i % 3 === 1) hit(g.clone().setY(g.y + 1.5), 4 * x.power, 11 * x.power) })
    },
    'loki.illusion_splice'(x, c, s) {
      RECIPES['genie.cleave'](x, c, s)
      later(.3, () => RECIPES['genie.cleave']({...x, line: undefined, at: x.at.clone().add(V(0, 2, 0)), from: x.from.clone().add(V(3, 0, 3))}, s, c))
    },
    'loki.mirror_still'(x, c) { post.look.uFlash.value = 1.6; hooks.slow(.02, 1.3); dome(x.at, 7, c, 1.2); later(.02, () => hooks.still()) },
    'apollo.solar_chord'(x, c, s) {
      ball(x.from, 1.1, c, 1.3, {second: s, look: 'core'})
      for (let i = 0; i < 5; i++) later(.1 + i * .24, () => { ring(x.from, 11 + i * 3, i % 2 ? s : c, 1.1, {second: s, height: 2 + i * .8}); const p = x.from.clone().lerp(x.at, Math.min(1, .3 + i * .2)); hit(p.setY(ground(p.x, p.z) + 1.5), (4 + i * .8) * x.power, 9 * x.power); burst(p, 30, c, {force: 8, fall: -2}); flash(p, c, 800) })
    },
    'brigid.hearth_quill'(x, c, s) {
      const words = 'once upon a clear draft ', d = x.at.clone().sub(x.from), r = sideOf(facing(x.from, x.at))
      for (let i = 0; i < 70; i++) later(i * .013, () => { const t = i / 70, p = x.from.clone().addScaledVector(d, t).addScaledVector(r, Math.sin(t * 13) * 1.7); p.y += Math.sin(t * Math.PI) * 4 + Math.cos(t * 13) * .5; for (let j = 0; j < 3; j++) spark(p, V((Math.random() - .5) * .5, .3 + j * .3, (Math.random() - .5) * .5), j ? c : s, {life: 2.2, size: .5 - j * .1, fall: -.2}) })
      later(.95, () => { ring(x.at, 7, c, .8, {second: s}); burst(x.at.clone().add(V(0, 1.5, 0)), 110, c, {force: 8, fall: -1, life: 2}); hit(x.at, 5 * x.power, 9 * x.power); crater(x.at, 3, .2, .8); flash(x.at, c, 900) })
    },
    'ganesh.obstacle_breaker'(x, c, s) {
      const top = x.at.clone().add(V(0, 24, 0))
      ball(top, 3.2 * x.power, c, .75, {second: s, path: k => top.clone().lerp(x.at, Math.max(0, k - .25) ** 3 / .42), grow: k => Math.min(1, k * 5)})
      later(.66, () => { hit(floor(x.at.x, x.at.z, 1), 10 * x.power, 21 * x.power); ring(x.at, 18, c, 1, {second: s, height: 4}); ring(x.at, 11, s, .7); burst(floor(x.at.x, x.at.z, 1), 170, c, {force: 17}); crater(x.at, 6, 2.2); flash(x.at, c, 733) })
    },
    'thoth.emerald_index'(x, c, s) {
      dome(floor(x.at.x, x.at.z), 9, c, 2.6, s)
      for (let i = 0; i < 26; i++) later(i * .07, () => { const w = (i / 26 - .5) * 18; for (let j = 0; j < 12; j++) { const p = floor(x.at.x + w, x.at.z + (j / 11 - .5) * 17, .3 + Math.random() * 5); spark(p, V(0, .5, 0), j % 4 ? c : s, {life: 1, size: .42, fall: -.4}) } })
      later(1.5, () => { ring(x.at, 10, c, .9, {second: s}); hit(x.at.clone().setY(ground(x.at.x, x.at.z) + 2), 5 * x.power, 8 * x.power, {watch: true}) })
    },
    'odin.raven_recall'(x, c, s) {
      const wing = new THREE.MeshStandardMaterial({color: '#0d0e19', roughness: .5, metalness: .4, emissive: c, emissiveIntensity: .25, side: THREE.DoubleSide}), tri = (...p) => { const g = new THREE.BufferGeometry(); g.setAttribute('position', new THREE.Float32BufferAttribute(p, 3)); g.computeVertexNormals(); return g }
      const body = new THREE.ConeGeometry(.16, 1.2, 5).rotateX(Math.PI / 2), wg = tri(0, 0, .3, 1.5, .1, .1, .2, 0, -.35, 1.5, .1, .1, 1.2, 0, -.5, .2, 0, -.35)
      let left = 2
      for (const w of [1, -1]) {
        const bird = new THREE.Group(), wings = [1, -1].map(q => { const m = new THREE.Mesh(wg, wing); m.scale.x = q; bird.add(m); return m }), r = sideOf(facing(x.from, x.at)), was = V()
        bird.add(new THREE.Mesh(body, wing)); bird.scale.setScalar(1.5)
        object(bird, 2.6, (k, m, age) => {
          was.copy(m.position)
          const t = k < .5 ? ease(k * 2) : 1 - ease((k - .5) * 2), a = k * 13 * w
          m.position.lerpVectors(x.from, x.at, t).addScaledVector(r, w * Math.sin(t * Math.PI) * 5 + Math.sin(a) * 1.6 * t); m.position.y += 2.5 + Math.sin(t * Math.PI) * 4 + Math.cos(a) * t
          if (age) m.lookAt(m.position.clone().multiplyScalar(2).sub(was))
          wings.forEach((v, i) => { v.rotation.z = Math.sin(age * 17) * .75 * (i ? -1 : 1) })
          if (Math.random() < .8) spark(m.position, V((Math.random() - .5), -.3, (Math.random() - .5)), Math.random() < .3 ? s : c, {life: 1.1, size: .38, fall: .6})
        }, () => { if (!--left) { wing.dispose(); body.dispose(); wg.dispose() } })
      }
      later(1.15, () => { hit(x.at.clone().add(V(0, 2, 0)), 5 * x.power, 12 * x.power); burst(x.at.clone().add(V(0, 2.5, 0)), 90, c, {force: 9}); ring(x.at, 7, c, .7, {second: s}); flash(x.at, c, 700) })
    },
    'merlin.void_equation'(x, c, s) {
      const r = sideOf(facing(x.from, x.at)), meet = x.from.clone().add(V(0, 1.2, 0)).addScaledVector(facing(x.from, x.at), 2)
      for (const [w, col] of [[1, '#3f8cff'], [-1, '#ff3f55']]) ball(meet, .95, col, .8, {second: '#ffffff', path: k => meet.clone().addScaledVector(r, w * 5 * (1 - k * k)).add(V(0, Math.sin(k * 6 + w) * .8, 0)), grow: k => Math.min(1, k * 5)})
      later(.78, () => { flash(meet, c, 533); burst(meet, 90, c, {force: 10}); purple({...x, from: meet}, c, s, 1.15) })
    },
    'iris.rainbow_jump'(x) { RAINBOW.forEach((c, i) => { bolt(x.from, x.from.clone().addScaledVector(facing(x.from, x.at), 34).add(V(0, 8 + i * .7, 0)), c, 2, {wild: 0, width: .42, slow: true, bend: .28}); later(i * .08, () => ring(x.from, 5 + i, c, 1)) }); later(1, () => hooks.jump()) },
    'athena.aegis_loom'(x, c, s) {
      const n = 12, h = 7, ps = Array.from({length: n}, (_, i) => { const a = i / n * Math.PI * 2; return floor(x.at.x + Math.cos(a) * 5.5, x.at.z + Math.sin(a) * 5.5, .2) })
      ps.forEach((p, i) => later(i * .06, () => { const top = ps[(i + 5) % n].clone().add(V(0, h, 0)); bolt(p, top, i % 2 ? c : s, 1.9, {wild: 0, width: .09, slow: true}); bolt(p, p.clone().add(V(0, h, 0)), c, 1.9, {wild: 0, width: .07, slow: true}); burst(p, 8, c, {force: 3}) }))
      later(1.25, () => { ring(x.at, 7, s, .6, {shrink: true, height: h}); hit(x.at.clone().add(V(0, 2, 0)), 6 * x.power, 14 * x.power, {bind: true}); burst(x.at.clone().add(V(0, 2.5, 0)), 100, c, {force: 9}); flash(x.at, c, 333) })
    },
    'hephaestus.anvil_compile'(x, c, s) {
      const hammer = new THREE.Group(), steel = new THREE.MeshStandardMaterial({color: '#2a2730', metalness: .9, roughness: .35, emissive: c, emissiveIntensity: .9}), wood = new THREE.MeshStandardMaterial({color: '#5b3a28', roughness: .8}), gs = [new THREE.BoxGeometry(2.6, 2.6, 4.6), new THREE.CylinderGeometry(.32, .38, 10, 8), new THREE.BoxGeometry(2.9, 2.9, .5)]
      const head = new THREE.Mesh(gs[0], steel), shaft = new THREE.Mesh(gs[1], wood), d = facing(x.from, x.at), foot = x.at.clone().addScaledVector(d, -8.6)
      head.position.y = 9.4; shaft.position.y = 5; for (const z of [2.2, -2.2]) { const b = new THREE.Mesh(gs[2], steel); b.position.set(0, 9.4, z); hammer.add(b) }
      hammer.add(head, shaft); hammer.traverse(o => { o.castShadow = !stage.lean })
      object(hammer, 1.7, (k, m) => { m.position.copy(foot).y = ground(x.at.x, x.at.z) + .6; m.rotation.set(0, Math.atan2(d.x, d.z), 0); m.rotateX(k < .3 ? -.7 * ease(k / .3) : k < .4 ? -.7 + 2.27 * ((k - .3) / .1) ** 2 : 1.57); m.scale.setScalar(Math.min(1, k * 9) * Math.min(1, (1 - k) * 7)); steel.emissiveIntensity = k > .38 ? 3.5 * (1 - k) + .4 : .9 }, () => { steel.dispose(); wood.dispose(); gs.forEach(g => g.dispose()) })
      later(.68, () => { hit(floor(x.at.x, x.at.z, 1), 8 * x.power, 20 * x.power); crater(x.at, 4.5, 1.8, .9); ring(x.at, 13, c, .8, {second: s, height: 3}); burst(floor(x.at.x, x.at.z, 1), 200, s, {force: 19, fall: 14, life: 1}); flash(x.at, c, 800) })
    },
    'wukong.clone_strike'(x, c, s) {
      const moves = ['cross', 'kick', 'uppercut', 'hook', 'lunge', 'elbow']
      for (let i = 0; i < 6; i++) later(i * .14, () => {
        const clone = createAdversary({colour: c, ghost: true}), a = i / 6 * Math.PI * 2 + .4, start = floor(x.at.x + Math.cos(a) * 9, x.at.z + Math.sin(a) * 9), end = floor(x.at.x + Math.cos(a) * 1.7, x.at.z + Math.sin(a) * 1.7)
        burst(start.clone().add(V(0, 1, 0)), 30, c, {force: 5})
        let struck = false
        object(clone.root, 1.15, k => {
          const t = Math.min(1, k / .42)
          clone.root.position.lerpVectors(start, end, ease(t)).y += Math.sin(t * Math.PI) * 3.4; clone.root.rotation.y = Math.atan2(x.at.x - start.x, x.at.z - start.z)
          clone.pose(k < .36 ? samplePose('arrive', Math.min(.3, k)) : samplePose(moves[i], Math.min(1, (k - .36) / .5))); clone.fade(Math.min(1, (1 - k) * 5))
          if (k > .58 && !struck) { struck = true; hit(x.at.clone().add(V(0, 1.5, 0)), 3 * x.power, 7 * x.power); burst(x.at.clone().add(V(0, 1.6, 0)), 34, s, {force: 9, life: .6}); flash(x.at, c, 500) }
        }, () => { burst(clone.root.position.clone().add(V(0, 1.2, 0)), 34, c, {force: 4}); clone.dispose() })
      })
    },
    'anubis.feather_scale'(x, c, s) {
      const gold = new THREE.MeshStandardMaterial({color: '#e0a83c', metalness: .95, roughness: .22, emissive: c, emissiveIntensity: .25}), light = new THREE.MeshStandardMaterial({color: '#fff', emissive: s, emissiveIntensity: 1.6}), g = [new THREE.CylinderGeometry(.12, .2, 7, 10), new THREE.CylinderGeometry(.07, .07, 7, 8).rotateZ(Math.PI / 2), new THREE.SphereGeometry(1.1, 20, 8, 0, Math.PI * 2, Math.PI * .62, Math.PI * .38), new THREE.SphereGeometry(.4, 14, 10), new THREE.CylinderGeometry(.02, .02, 2.6, 5), new THREE.ConeGeometry(.22, 1.5, 4), new THREE.OctahedronGeometry(.6)]
      const scale = new THREE.Group(), beamBar = new THREE.Group(), pans = [1, -1].map(w => { const p = new THREE.Group(), dish = new THREE.Mesh(g[2], gold); dish.position.y = -2; gold.side = THREE.DoubleSide; for (const q of [-.8, 0, .8]) { const l = new THREE.Mesh(g[4], gold); l.position.set(q / 2, -1.2, 0); l.rotation.z = q * .32; p.add(l) } p.add(dish); const load = new THREE.Mesh(w > 0 ? g[5] : g[6], light); load.position.y = -2.1; p.add(load); p.position.x = w * 3.4; return p })
      beamBar.add(new THREE.Mesh(g[1], gold), ...pans); beamBar.position.y = 7
      const post1 = new THREE.Mesh(g[0], gold), knob = new THREE.Mesh(g[3], gold); post1.position.y = 3.5; knob.position.y = 7.3; scale.add(post1, knob, beamBar)
      const d = facing(x.from, x.at), at = floor(x.at.x - d.x * 1, x.at.z - d.z * 1)
      object(scale, 3.4, k => { scale.position.copy(at); scale.rotation.y = Math.atan2(d.x, d.z); scale.scale.setScalar(ease(Math.min(1, k * 6)) * Math.min(1, (1 - k) * 8)); const t = Math.sin(k * 16) * .28 * Math.max(0, 1 - k * 1.7); beamBar.rotation.z = t; pans.forEach(p => { p.rotation.z = -t }) }, () => { gold.dispose(); light.dispose(); g.forEach(o => o.dispose()) })
      burst(at.clone().add(V(0, 3, 0)), 90, c, {force: 6, fall: -1})
      later(2.2, () => { ring(at, 9, s, 1, {second: c}); beam(at.clone().add(V(0, 22, 0)), at, 1.1, s, .9, {second: c}); hit(at.clone().add(V(0, 1.5, 0)), 5.5 * x.power, 11 * x.power, {weigh: true}); flash(at, s, 1400) })
    },
    'cerberus.three_head_lock'(x, c, s) {
      const iron = new THREE.MeshStandardMaterial({color: '#23202c', metalness: .9, roughness: .4, emissive: c, emissiveIntensity: .7}), bar = new THREE.CylinderGeometry(.14, .14, 9, 6).translate(0, 4.5, 0), hoop = new THREE.TorusGeometry(1, .035, 8, 40).rotateX(Math.PI / 2)
      // Held by a part that outlives all three cages, so a clear() in between frees them too.
      object(new THREE.Group(), 4.4, () => {}, () => { iron.dispose(); bar.dispose(); hoop.dispose() })
      for (let j = 0; j < 3; j++) later(j * .24, () => {
        const cage = new THREE.Group(), r = 6.2 - j * 1.5, n = 14 - j * 3
        for (let i = 0; i < n; i++) { const a = i / n * Math.PI * 2, b = new THREE.Mesh(bar, iron); b.position.set(Math.cos(a) * r, 0, Math.sin(a) * r); cage.add(b) }
        for (const y of [2.2, 5, 8]) { const h = new THREE.Mesh(hoop, iron); h.scale.set(r, 3, r); h.position.y = y; cage.add(h) }
        const at = floor(x.at.x, x.at.z)
        object(cage, 3.6, (k, m) => { m.position.copy(at).y += 26 * (1 - Math.min(1, k * 11)) ** 2 - .4; m.rotation.y = (j % 2 ? 1 : -1) * k * .5; m.scale.setScalar(Math.min(1, (1 - k) * 10)); iron.emissiveIntensity = .7 + Math.sin(clock.time * 9) * .4 })
        later(.33, () => { hooks.shake(.5); ring(x.at, r + 3, c, .7, {second: s}); burst(at, 60, c, {force: 9}); hooks.hit({at: x.at, r: r + 1, force: j === 2 ? 12 * x.power : 0, bind: true}); flash(at, c, 900) })
      })
    },
    'prometheus.stolen_fire'(x, c, s) {
      const d = x.at.clone().sub(x.from)
      for (let i = 0; i < 46; i++) later(i * .022, () => { for (let j = 0; j < (stage.lean ? 3 : 9); j++) { const v = d.clone().multiplyScalar(1.55 + Math.random() * .3).add(V((Math.random() - .5) * 7, Math.random() * 4, (Math.random() - .5) * 7)); spark(x.from, v, [c, s, '#ff3a12'][j % 3], {life: .9 + Math.random() * .5, size: .55, fall: -1.5}) } })
      beam(x.from, x.at, .7, c, 1.1, {second: s})
      for (let i = 0; i < 5; i++) later(.35 + i * .16, () => { const p = floor(x.at.x + (Math.random() - .5) * 4, x.at.z + (Math.random() - .5) * 4, 1); hit(p, 4.2 * x.power, 9 * x.power, {fire: true}); crater(p, 3, .25, .9); burst(p, 44, s, {force: 9, rise: 2, fall: -2}); flash(p, c, 366) })
    },
    'poseidon.tidal_surge'(x, c, s) {
      const d = facing(x.from, x.at), r = sideOf(d), N = 46, M = 10, g = new THREE.PlaneGeometry(1, 1, N, M), pos = g.attributes.position, W = 30
      part(g, 'water', c, 2.1, (k, m, age) => {
        for (let i = 0; i < pos.count; i++) {
          const u = g.attributes.uv.getX(i) - .5, v = g.attributes.uv.getY(i), h = 7 * Math.sin(Math.min(1, k * 1.25) * Math.PI) * (1 - Math.abs(u) ** 3 * 5) + .1, run = k * 46 - 3 - Math.abs(u) * 7
          const curl = v * v * 3.4 - (1 - v) * 5, bx = x.from.x + d.x * (run + curl) + r.x * u * W, bz = x.from.z + d.z * (run + curl) + r.z * u * W
          pos.setXYZ(i, bx, ground(bx, bz) + Math.sin(v * 2) * h + Math.sin(u * 40 + age * 9) * .2 * v, bz)
        }
        pos.needsUpdate = true; g.computeVertexNormals()
      }, {second: s, fade: k => 1.25 * Math.min(1, (1 - k) * 3)}).mesh.material.blending = THREE.NormalBlending
      for (let i = 0; i < 10; i++) later(.2 + i * .15, () => { for (const w of [-9, 0, 9]) { const p = x.from.clone().addScaledVector(d, 3 + i * 3.4).addScaledVector(r, w); p.y = ground(p.x, p.z) + 1.5; hit(p, 5 * x.power, 6.5 * x.power, {water: true}); burst(p.setY(p.y + 3), 16, s, {force: 7, rise: 1.5, fall: 12}) } })
    },
    'poseidon.trident_fracture'(x, c, s) {
      const d = facing(x.from, x.at)
      ring(x.from, 6, c, .6, {second: s}); flash(x.from, c, 900)
      for (const w of [-.34, 0, .34]) { const q = d.clone().applyAxisAngle(UP, w); let last = x.from.clone().addScaledVector(q, 2); for (let i = 0; i < 11; i++) later(.08 + i * .06, () => { const p = x.from.clone().addScaledVector(q, 4 + i * 2.6).addScaledVector(sideOf(q), (Math.random() - .5) * 1.6), y = floor(p.x, p.z, .4); world.dig([last.x, last.z], [p.x, p.z], 1.7, 2.3); last = p; burst(y, 16, c, {force: 8, rise: 2, fall: 12}); if (i % 3 === 2) { hit(y.setY(y.y + 1), 3.6 * x.power, 12 * x.power); bolt(y, y.clone().add(V(0, 7, 0)), s, .4, {width: .3}) } }) }
    },
    'hermes.wind_blade'(x, c, s) {
      const d = facing(x.from, x.at)
      for (let i = 0; i < 9; i++) later(i * .075, () => { const q = d.clone().applyAxisAngle(UP, (i % 5 - 2) * .11), a = x.from.clone().add(V(0, .4 + (i % 3) * .5, 0)), end = a.clone().addScaledVector(q, x.from.distanceTo(x.at) + 6); slash(a, end, 2.1, i % 2 ? c : s, .55, (i % 3 - 1) * .8, k => a.clone().lerp(end, k)); later(.36, () => { const p = a.clone().lerp(end, .82); hit(p, 3 * x.power, 8 * x.power); burst(p, 18, c, {force: 10, life: .5, fall: 0}) }) })
    },
    'daedalus.labyrinth'(x, c, s) {
      for (let j = 0; j < 3; j++) later(j * .28, () => {
        const r = 4 + j * 3.2, n = Math.round(r * 2.6), gap = Math.floor(Math.random() * n), blocks = []
        for (let i = 0; i < n; i++) if (i !== gap) { const a = i / n * Math.PI * 2, px = x.at.x + Math.cos(a) * r, pz = x.at.z + Math.sin(a) * r, y = ground(px, pz) - .4; for (let l = 0; l < 3; l++) blocks.push({x: px, y: y + l * 1.15 + .57, z: pz, w: .8, h: 1.15, d: 2 * Math.PI * r / n * 1.02, yaw: -a, base: l === 0, key: [i, l, 0], kind: l === 2 ? TRIM : WALL, tint: l === 2 ? '#c9a873' : '#94826f'}) }
        world.raise(blocks); ring(x.at, r + 1, c, .9, {second: s}); hooks.shake(.4); burst(floor(x.at.x, x.at.z, 1), 40, c, {force: r * 2})
      })
      later(.4, () => hooks.hit({at: x.at, r: 6, force: 5 * x.power, bind: true}))
    },
    'gaia.root_mend'(x, c, s) {
      for (let i = 0; i < 12; i++) later(i * .05, () => { const a = i / 12 * Math.PI * 2, e = floor(x.at.x + Math.cos(a) * (8 + i % 3 * 3), x.at.z + Math.sin(a) * (8 + i % 3 * 3), .2); bolt(floor(x.at.x, x.at.z, .1), e, i % 2 ? c : '#8a6a3a', 1.8, {wild: .05, width: .26, slow: true, bend: .12}); later(.6, () => burst(e, 14, s, {force: 3, fall: -1.4, life: 1.8})) })
      ring(x.at, 18, c, 1.6, {second: s, height: 1.6}); world.mend(x.at.x, x.at.z, 20 * x.power); hooks.mend(x.at, 20 * x.power)
    },
    'atlas.bedrock_brace'(x, c, s) {
      for (let i = 0; i < 6; i++) later(i * .07, () => { const a = i / 6 * Math.PI * 2, p = V(x.from.x + Math.cos(a) * 6, 0, x.from.z + Math.sin(a) * 6); world.raise(column(p.x, p.z, 1.7, 1.6, 4, '#8f98b4', STONE, a)); burst(floor(p.x, p.z, .5), 20, c); hooks.shake(.3) })
      later(.5, () => { dome(floor(x.from.x, x.from.z), 8.5, c, 3, s); ring(x.from, 15, c, 1, {second: s}); hit(floor(x.from.x, x.from.z, 1).addScaledVector(facing(x.from, x.at), 9), 5 * x.power, 15 * x.power); hooks.brace() })
    },
  }
  function shatter(x, c, secs) {
    closeSky(c, x.held ? 1.2 : secs * .6, () => {
      post.look.uFlash.value = .7; flash(x.at, c, 600); ring(x.at, 34, c, 1.5, {height: 4}); hit(floor(x.at.x, x.at.z, 2), 19 * Math.min(1.4, x.power), 15 * x.power, {domain: true}); burst(floor(x.at.x, x.at.z, 4), 420, c, {force: 28, life: 2})
    })
  }
  function run(id, x) { const [c, s] = SPELLS[id]; RECIPES[id]({power: 1, ...x}, c, s); post.look.uFlash.value = Math.max(post.look.uFlash.value, .1) }

  // ---- what the hand holds before it lets go
  let held = null
  return {
    group, burst, ring, ball, beam, bolt, dome, flash, later, spark, part, object, hit, floor,
    prime(id, hand) {
      this.cancel()
      const [c, s] = SPELLS[id]
      held = {id, c, s, hand, at: null, from: null, orb: ball(hand(V()), .42, c, Infinity, {second: s, path: () => hand(V()), grow: () => .8 + Math.sin(clock.time * 8) * .12 + (held?.power ?? 0) * .35}), ring: ring(V(), 1, c, Infinity), power: 0, trail: null}
      held.ring.fade = () => .9; held.orb.fade = () => 1.3
      held.ring.tick = null
      if (id === 'genie.domain' || id === 'zeus.aegis_domain') { shared.uDomainColor.value.set(c); held.domain = true }
      if (id === 'genie.blue') held.star = ball(V(), 1.7, c, Infinity, {second: s, path: () => held?.at ? held.at.clone().add(V(0, 2.5, 0)) : V(0, -50, 0), grow: () => 1 + Math.sin(clock.time * 11) * .08})
      if (held.star) held.star.fade = () => 1.5
    },
    steer(at, power = 0) { if (held) { held.at = at.clone(); held.from ??= at.clone(); held.power = power } },
    cancel() { if (!held) return; for (const p of [held.orb, held.ring, held.star, held.trail]) p?.end(); held = null },
    release(id, x) { const line = held && (id === 'genie.cleave' || id === 'loki.illusion_splice' || id === 'pele.magma_trench') && held.from && held.at && held.from.distanceTo(held.at) > 3 ? [held.from.clone(), held.at.clone()] : undefined; const was = !!held?.domain; this.cancel(); run(id, {...x, line: x.line ?? line, held: was}) },
    cast: run, closeSky,
    get closed() { return shared.uDomain.value },
    clear() { this.cancel(); waits.length = 0; for (const p of [...parts]) p.end(); domain = null; shared.uDomain.value = 0; born.fill(-99); sg.attributes.born.needsUpdate = true },
    update(dt, real) {
      tall.value = post.size.value.y * .9; age.value = clock.time
      debris()
      if (warming && !--warming) for (const m of warm) m.visible = false
      for (let i = waits.length - 1; i >= 0; i--) if (waits[i].at <= clock.time) { const [w] = waits.splice(i, 1); w.f() }
      for (const p of [...parts]) {
        p.age += dt
        const k = p.secs === Infinity ? 0 : p.age / p.secs
        if (k >= 1) { p.end(); continue }
        p.tick?.(k, p.mesh, p.age)
        const u = p.mesh.material?.uniforms
        if (u?.fade) { u.k.value = k; u.fade.value = p.fade(k) }
      }
      if (held) {
        const at = held.at
        if (at) {                                                 // the ring on the ground where it will land
          const g = held.ring.mesh.geometry, pos = g.attributes.position, R = 1.6 + Math.sin(clock.time * 6) * .15 + held.power
          for (let i = 0; i < pos.count; i++) { const a = g.attributes.uv.getX(i) * Math.PI * 2, x = at.x + Math.cos(a) * R, z = at.z + Math.sin(a) * R; pos.setXYZ(i, x, ground(x, z) + g.attributes.uv.getY(i) * 1.1, z) }
          pos.needsUpdate = true
          if (held.star) world.pieces.pull(at.x, at.y + 2.5, at.z, 11, 46, dt)
          if ((held.id === 'genie.cleave' || held.id === 'loki.illusion_splice' || held.id === 'pele.magma_trench') && held.from.distanceTo(at) > .5) { held.trail?.end(); held.trail = bolt(held.from, at, held.c, Infinity, {wild: 0, width: .1}); held.trail.fade = () => 2 }
        }
        const p = held.hand(V()), a = Math.random() * 6.28, r = 1.4 + Math.random()
        spark(p.clone().add(V(Math.cos(a) * r, (Math.random() - .5) * 2, Math.sin(a) * r)), V(-Math.cos(a) * r * 1.6, 0, -Math.sin(a) * r * 1.6), held.c, {life: .6, size: .22, fall: 0})
      }
      if (domain) { domain.left -= real; if (domain.left <= 0) { const end = domain.end; domain = null; end() } }
      const want = domain || held?.domain ? 1 : 0
      shared.uDomain.value += (want - shared.uDomain.value) * (1 - Math.exp(-real * (want ? 2.6 : 7)))
      if (shared.uDomain.value < .004) shared.uDomain.value = 0
      for (const l of lamps) l.intensity *= Math.exp(-dt * 7)
      post.look.uFlash.value *= Math.exp(-real * 5); post.look.uSplit.value.w *= Math.exp(-dt * 3.2)
      if (touched[1] >= 0) { for (const n of ['position', 'speed', 'born', 'paint']) { const a = sg.attributes[n]; a.clearUpdateRanges(); a.addUpdateRange(touched[0] * a.itemSize, (touched[1] - touched[0] + 1) * a.itemSize); a.needsUpdate = true } touched = [Infinity, -1] }
    },
    recipes: Object.keys(RECIPES),
    dispose() { this.clear(); group.removeFromParent(); for (const g of Object.values(shapes)) g.dispose(); for (const m of warm) m.material.dispose(); sg.dispose(); sparks.material.dispose() },
  }
}
