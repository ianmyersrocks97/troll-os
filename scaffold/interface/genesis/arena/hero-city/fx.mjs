// Sparks, dust, rings, beams, brackets and rifts: two draw calls for everything that is thrown about, two more for the rifts.
// Solid bits are real little blocks, so they also show in front of the monsters, which are laid over the picture afterwards.
import * as THREE from 'spatial-three'
import {parts} from './kit.mjs'

const PUFF = 0, RING = 1, FLARE = 2, BEAM = 3, STREAK = 4, SHELL = 5
const V = (x = 0, y = 0, z = 0) => new THREE.Vector3(x, y, z)

export function createFx({kit, group, views, lean, floor}) {
  const BITS = lean ? 220 : 620, QUADS = lean ? 90 : 220, keep = kit.keep
  const batch = kit.batch(parts().slab(1, 1, 1, 0, 0, 0, '#fff', {paint: 3, rough: .8}).bake(), BITS + 64, {shadow: false})
  group.add(batch.mesh)
  const bits = Array.from({length: BITS}, () => ({life: 0, p: V(), v: V()})), m = new THREE.Matrix4(), q = new THREE.Quaternion(), s = V(), up = V(0, 1, 0), dir = V(), e = new THREE.Euler(), c = new THREE.Color()
  let nextBit = 0, nextQuad = 0, solid = 0, shown = 0
  // ---- flat things: place, size, colour, kind; premultiplied, so smoke and light share one draw call
  const plane = keep(new THREE.PlaneGeometry(1, 1)), attr = (name, n) => { const a = new THREE.InstancedBufferAttribute(new Float32Array(QUADS * n), n); a.setUsage(THREE.DynamicDrawUsage); plane.setAttribute(name, a); return a }
  const at = attr('at', 3), to = attr('to', 3), look = attr('look', 4), tone = attr('tone', 4)
  const sheet = keep(new THREE.InstancedMesh(plane, keep(new THREE.ShaderMaterial({
    transparent: true, depthWrite: false, side: THREE.DoubleSide, blending: THREE.CustomBlending, blendSrc: THREE.OneFactor, blendDst: THREE.OneMinusSrcAlphaFactor,
    uniforms: {uTime: kit.uniforms.uTime},
    vertexShader: `attribute vec3 at,to;attribute vec4 look,tone;varying vec2 vUv;flat varying vec4 vTone,vLook;
void main(){vUv=uv*2.-1.;vTone=tone;vLook=look;float kind=look.w,size=look.x;vec3 p;vec3 right=vec3(viewMatrix[0][0],viewMatrix[1][0],viewMatrix[2][0]),up=vec3(viewMatrix[0][1],viewMatrix[1][1],viewMatrix[2][1]);
if(kind==1.)p=at+vec3(position.x,0.,position.y)*size*2.;
else if(kind==3.||kind==4.){vec3 a=at,b=to,d=normalize(b-a),side=normalize(cross(d,cameraPosition-a));p=mix(a,b,position.y+.5)+side*position.x*size*2.;}
else p=at+(right*position.x+up*position.y)*size*2.;
gl_Position=size>0.?projectionMatrix*viewMatrix*vec4(p,1.):vec4(2.,2.,2.,1.);
// Round things are tested as if they stood in front of themselves, so the ground does not cut them.
if(kind==0.||kind==5.||kind==1.)vTone.a*=smoothstep(.25,1.5,distance(cameraPosition,at)/max(size,.01));      // nothing fills the whole picture
if(size>0.&&(kind==0.||kind==2.||kind==5.)){vec4 near=projectionMatrix*viewMatrix*vec4(p+normalize(cameraPosition-p)*min(size,distance(cameraPosition,p)*.6),1.);gl_Position.z=near.z/near.w*gl_Position.w;}}`,
    fragmentShader: `uniform float uTime;varying vec2 vUv;flat varying vec4 vTone,vLook;
float h(vec2 p){p=fract(p*vec2(123.34,456.21));p+=dot(p,p+45.32);return fract(p.x*p.y);}
float n(vec2 p){vec2 i=floor(p),f=fract(p);f=f*f*(3.-2.*f);return mix(mix(h(i),h(i+vec2(1,0)),f.x),mix(h(i+vec2(0,1)),h(i+vec2(1,1)),f.x),f.y);}
void main(){float kind=vLook.w,r=length(vUv),a=0.,solid=0.,t=vLook.y;vec3 c=vTone.rgb;
if(kind==0.){float k=n(vUv*2.4+vLook.z*31.)*.6+n(vUv*5.+vLook.z*17.+t)*.4;a=smoothstep(1.,.25,r+(k-.5)*.9)*vTone.a;solid=1.;c*=.6+.7*k-vUv.y*-.18;}
else if(kind==1.||kind==5.){float w=mix(.2,.035,t);a=smoothstep(1.,1.-w*.4,r)*smoothstep(1.-w*2.6,1.-w*.5,r);a=(a+smoothstep(1.,.0,r)*.03*(1.-t))*vTone.a;}
else if(kind==2.){a=pow(max(0.,1.-r),2.4)+max(0.,1.-abs(vUv.x*vUv.y)*60.)*pow(max(0.,1.-r),3.)*.8;a*=vTone.a;}
else if(kind==3.){float y=vUv.y*.5+.5,x=abs(vUv.x);a=(exp(-x*x*9.)*.35+exp(-x*x*90.)*.9)*pow(1.-y,1.15)*smoothstep(0.,.012,y)*(.72+.28*sin(y*60.-uTime*7.))*vTone.a;}
else{float x=abs(vUv.x);a=(1.-x)*(1.-x)*smoothstep(0.,.5,vUv.y*.5+.5)*vTone.a;}
if(a<.004)discard;gl_FragColor=vec4(c*a,a*solid);}`})), QUADS))
  sheet.frustumCulled = false; sheet.renderOrder = 5
  for (let i = 0; i < QUADS; i++) sheet.setMatrixAt(i, m.identity())
  group.add(sheet)
  const quads = Array.from({length: QUADS}, () => ({life: 0, p: V(), v: V(), to: V(), c: new THREE.Color()})), BEAMS = 4             // the first four are kept for beacons
  function quad(kind, p, {size = 1, grow = size, life = .4, colour = '#fff', power = 1, alpha = 1, v = null, to = null} = {}) {
    for (let n = 0; n < QUADS; n++) { nextQuad = nextQuad + 1 < QUADS ? nextQuad + 1 : BEAMS; const o = quads[nextQuad]; if (o.life > 0 && n < QUADS - 1) continue
      o.kind = kind; o.p.copy(p); o.size = size; o.grow = grow; o.life = o.full = life; o.c.set(colour).multiplyScalar(power); o.alpha = alpha; v ? o.v.copy(v) : o.v.set(0, 0, 0); to ? o.to.copy(to) : o.to.set(0, 0, 0); o.seed = Math.random(); return o }
  }
  function bit(p, v, {size = .12, life = 1, colour = '#8a7f8c', power = 0, g = 18, drag = .4} = {}) {
    const o = bits[nextBit = (nextBit + 1) % BITS]
    o.p.copy(p); o.v.copy(v); o.size = size; o.life = o.full = life; o.g = g; o.drag = drag; o.power = power; o.turn = Math.random() * 6; o.i = nextBit
    batch.tint(nextBit, power ? '#111' : colour); batch.light(nextBit, power ? c.set(colour).multiplyScalar(power) : '#000')
  }
  const tmp = V(), tmp2 = V(), rnd = k => (Math.random() - .5) * 2 * k
  // ---- rifts
  let warm = 4
  const discs = [0, 1].map(n => {
    const mat = keep(new THREE.ShaderMaterial({side: THREE.DoubleSide, uniforms: {uTime: kit.uniforms.uTime, tView: {value: views.rifts[n]?.texture ?? null}, uSize: {value: new THREE.Vector2(1, 1)}, uTone: {value: new THREE.Color(n ? '#ff8a2a' : '#45d8ff')}, uFull: {value: lean ? 0 : 1}, uPlain: {value: 0}},
      vertexShader: 'varying vec2 vUv;void main(){vUv=uv*2.-1.;gl_Position=projectionMatrix*modelViewMatrix*vec4(position,1.);}',
      fragmentShader: `uniform sampler2D tView;uniform vec2 uSize;uniform vec3 uTone;uniform float uTime,uFull,uPlain;varying vec2 vUv;
void main(){float r=length(vUv),a=atan(vUv.y,vUv.x),w=.035*sin(a*5.+uTime*4.)+.025*sin(a*9.-uTime*6.);if(r>.93+w)discard;
vec3 swirl=uTone*(.16+.5*pow(r,3.)+.18*sin(a*3.+r*12.-uTime*5.));vec3 c=uFull*(1.-uPlain)>.5?texture2D(tView,gl_FragCoord.xy/uSize).rgb*1.05:swirl;
float rim=smoothstep(.72,.9+w,r);c=mix(c,uTone*(2.2+1.5*sin(a*14.+uTime*9.)*.5)+vec3(1.)*smoothstep(.86,.93,r),rim);gl_FragColor=vec4(c,1.);}`}))
    const d = new THREE.Mesh(keep(new THREE.CircleGeometry(1, 48)), mat)
    d.position.y = -50; d.scale.set(1.5, 2.1, 1); d.frustumCulled = false; group.add(d)     // drawn under the ground for a few frames, so its program is there before the first rift
    return d
  })
  const api = {
    discs, quad, bit, PUFF, RING, FLARE, BEAM, STREAK, SHELL,
    /** A fist lands. power 1 is a jab, 3 brings houses down. */
    hit(p, way, power = 1, colour = '#ffd9a0') {
      quad(FLARE, p, {size: .45 + power * .3, grow: .15, life: .12, colour, power: 2.2}); quad(SHELL, p, {size: .2, grow: .7 + power * .7, life: .24, colour, power: 1.3})
      const n = Math.round((lean ? 5 : 9) * power)
      for (let k = 0; k < n; k++) bit(p, tmp.copy(way).multiplyScalar(4 + Math.random() * 8 * power).add(tmp2.set(rnd(5), 2 + Math.random() * 5, rnd(5))), {size: .035 + Math.random() * .05, life: .28 + Math.random() * .3, colour, power: 5, g: 14})
    },
    /** Something heavy meets the ground or a wall. */
    burst(p, size = 3, colour = '#6e6474') {
      const n = Math.round((lean ? 5 : 11) * Math.min(3, size / 3))
      for (let k = 0; k < n; k++) { const a = Math.random() * 6.3; quad(PUFF, tmp.copy(p).add(tmp2.set(Math.cos(a) * size * .3, size * .1 + Math.random() * size * .2, Math.sin(a) * size * .3)), {size: size * .28, grow: size * (.55 + Math.random() * .4), life: .7 + Math.random() * .9, colour, power: .36, alpha: .6, v: tmp2.set(Math.cos(a) * size * .9, .5 + Math.random() * size * .25, Math.sin(a) * size * .9)}) }
      for (let k = 0; k < n; k++) bit(p, tmp.set(rnd(size * 1.7), 3 + Math.random() * size * 1.5, rnd(size * 1.7)), {size: .1 + Math.random() * .035 * size, life: 1 + Math.random() * .8, colour: '#4a434f'})
    },
    /** A ring that runs over the ground. */
    ring: (p, size, colour, life = .6, power = 1.6) => quad(RING, tmp.copy(p).setY(p.y + .08), {size: size * .12, grow: size, life, colour, power}),
    shell: (p, size, colour, life = .35, power = 1.5) => quad(SHELL, p, {size: size * .15, grow: size, life, colour, power}),
    flare: (p, size, colour, life = .2, power = 3) => quad(FLARE, p, {size, grow: size * .3, life, colour, power}),
    streak: (a, b, width, colour, life = .22, power = 2.4) => quad(STREAK, a, {size: width, grow: 0, life, colour, power, to: b}),
    puff: (p, size, colour = '#7a7080', life = .8, v = null) => quad(PUFF, p, {size: size * .4, grow: size, life, colour, power: .5, alpha: .4, v}),
    sparks(p, n, colour, speed = 6, power = 5) { for (let k = 0; k < n; k++) bit(p, tmp.set(rnd(speed), Math.random() * speed, rnd(speed)), {size: .03 + Math.random() * .04, life: .3 + Math.random() * .4, colour, power}) },
    /** For this frame only: solid glowing boxes (brackets, balls of fire, hands). */
    block(x, y, z, w, h, d, colour, power = 3, yaw = 0, pitch = 0) { if (solid >= 64) return; const i = BITS + solid++; batch.set(i, m.compose(tmp.set(x, y, z), q.setFromEuler(e.set(pitch, yaw, 0, 'YXZ')), s.set(w, h, d))); batch.tint(i, '#111'); batch.light(i, c.set(colour).multiplyScalar(power)) },
    beam(x, z, height, width, colour, power, k) { const o = quads[k]; o.life = 1; o.full = 1; o.hold = true; o.kind = BEAM; o.p.set(x, 0, z); o.to.set(x, height, z); o.size = o.grow = width; o.c.set(colour).multiplyScalar(power); o.alpha = 1; o.v.set(0, 0, 0) },
    shift(x, z) { for (const o of [...bits, ...quads]) { o.p.x += x; o.p.z += z; if (o.to) { o.to.x += x; o.to.z += z } } for (const d of discs) { d.position.x += x; d.position.z += z } },
    clear() { for (const o of [...bits, ...quads]) o.life = 0 },
    update(dt) {
      if (warm && !--warm) for (const d of discs) if (d.position.y < -20) d.visible = false
      for (let i = 0; i < BITS; i++) {
        const o = bits[i]
        if (o.life <= 0) { if (!o.off) { batch.hide(i); o.off = true } continue }
        o.off = false; o.life -= dt; o.v.y -= o.g * dt; o.v.multiplyScalar(Math.exp(-dt * o.drag)); o.p.addScaledVector(o.v, dt)
        const low = floor(o.p.x, o.p.z) + o.size * .5
        if (o.p.y < low) { o.p.y = low; o.v.y = Math.abs(o.v.y) * .35; o.v.x *= .6; o.v.z *= .6 }
        const k = Math.min(1, o.life / o.full * 3) * o.size, l = o.v.length()
        if (o.power && l > .5) { q.setFromUnitVectors(up, dir.copy(o.v).divideScalar(l)); s.set(k, k + l * .035, k) } else { q.setFromEuler(e.set(o.turn + (l > .6 ? o.life * 7 : 0), o.turn * 2, 0)); s.set(k, k * .8, k * 1.2) }
        batch.set(i, m.compose(o.p, q, s))
      }
      for (let i = solid; i < shown; i++) batch.hide(BITS + i)
      shown = solid; solid = 0
      quads.forEach((o, i) => {
        if (o.life <= 0) { look.setX(i, 0); return }
        if (o.hold) o.hold = false; else o.life -= dt
        const t = Math.min(1, Math.max(0, 1 - o.life / o.full)), ease = 1 - (1 - t) ** 3
        o.p.addScaledVector(o.v, dt); if (o.kind === PUFF) o.v.multiplyScalar(Math.exp(-dt * 2.6))
        at.setXYZ(i, o.p.x, o.p.y, o.p.z); to.setXYZ(i, o.to.x, o.to.y, o.to.z); look.setXYZW(i, Math.max(.0001, o.size + (o.grow - o.size) * ease), t, o.seed ?? 0, o.kind); tone.setXYZW(i, o.c.r, o.c.g, o.c.b, o.alpha * (o.kind === BEAM ? Math.min(1, o.life * 2) : 1 - t * t))
      })
      for (const a of [at, to, look, tone]) a.needsUpdate = true
    },
  }
  return api
}
