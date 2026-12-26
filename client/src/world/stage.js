// One drawing context for every zoom level. Reuses the arena's last step (corner shading, bloom, the engraving in characters).
import * as THREE from 'spatial-three'
import {createPost, glyphAtlas} from '../../../scaffold/interface/genesis/arena/post.mjs'
import {isLean} from '../../../scaffold/interface/genesis/arena/stage.mjs'
import {NOISE} from '../../../scaffold/interface/genesis/arena/world.mjs'
import {createFallback2DStage} from './stage2d.js'
import {attachStageLifecycle} from './stage-lifecycle.js'
export {THREE, NOISE, attachStageLifecycle}

export const SUN = new THREE.Vector3(.45, .62, .5).normalize()
/** Grain, wear and dark joints for anything built by hand. at: where the pattern lives, in metres. */
export function detail(material, {uniforms = {}, vertex = '', fragment, head = ''}) {
  material.customProgramCacheKey = () => vertex + head + fragment + Object.keys(uniforms)      // or three.js takes them all for one shader
  material.onBeforeCompile = s => {
    Object.assign(s.uniforms, uniforms)
    const own = Object.keys(uniforms).map(k => `uniform ${uniforms[k].value?.isColor ? 'vec3' : 'float'} ${k};`).join('')
    s.vertexShader = s.vertexShader.replace('#include <common>', `#include <common>\nvarying vec3 vAt,vIn;${own}${head}`)
      .replace('#include <begin_vertex>', `#include <begin_vertex>\nvIn=position;vec4 wAt=vec4(position,1.);\n#ifdef USE_INSTANCING\nwAt=instanceMatrix*wAt;\n#endif\nvAt=(modelMatrix*wAt).xyz;${vertex}`)
    s.fragmentShader = s.fragmentShader.replace('#include <common>', `#include <common>\nvarying vec3 vAt,vIn;${own}${head.replace(/attribute[^;]*;/g, '')}` + NOISE)
      .replace('#include <emissivemap_fragment>', '#include <emissivemap_fragment>\n' + fragment)
  }
  return material
}
export const label = (text, {w = 512, h = 128, size = 44, colour = '#fbf1e4', back = '#150a28', middle = false} = {}) => {
  const c = Object.assign(document.createElement('canvas'), {width: w, height: h}), t = new THREE.CanvasTexture(c)
  t.colorSpace = THREE.SRGBColorSpace
  t.write = (...lines) => {
    const g = c.getContext('2d')
    if (!g) return
    g.fillStyle = back; g.fillRect(0, 0, w, h); g.fillStyle = colour; g.textBaseline = 'middle'
    lines = lines.filter(Boolean)
    lines.forEach((l, i) => { const s = i ? size * .62 : size; g.font = `700 ${s}px Glyph, monospace`; g.textAlign = middle ? 'center' : 'left'; g.fillText(String(l), middle ? w / 2 : size * .4, h * (i + .5) / lines.length, w - size * .8) })
    t.needsUpdate = true
  }
  t.write(text)
  return t
}

const SKIES = {tree: ['#0c1030', '#3a2a70', '#c0709a', '#ffbf86'], realm: ['#0a0a20', '#231a4c', '#5a3a80', '#ffd9a0'], base: ['#040714', '#101433', '#2d234a', '#9c6c78']}
export function createPlace(kind, lean, shared = null) {
  const scene = new THREE.Scene(), [zenith, high, low, glow] = SKIES[kind].map(c => ({value: new THREE.Color(c)})), time = {value: 0}
  const uDomain = shared?.uDomain ?? {value: 0}
  const uDomainColor = shared?.uDomainColor ?? {value: new THREE.Color('#9f7bff')}
  const sky = new THREE.Mesh(new THREE.SphereGeometry(360, 32, 20), new THREE.ShaderMaterial({side: THREE.BackSide, depthWrite: false, uniforms: {zenith, high, low, glow, uSun: {value: SUN}, uTime: time, uDomain, uDomainColor},
    vertexShader: 'varying vec3 d;void main(){d=normalize(position);vec4 p=projectionMatrix*mat4(mat3(modelViewMatrix))*vec4(position,1.);gl_Position=p.xyww;}',
    fragmentShader: NOISE + `varying vec3 d;uniform vec3 zenith,high,low,glow,uSun,uDomainColor;uniform float uTime,uDomain;
void main(){vec3 n=normalize(d);float y=n.y*.5+.5;vec3 c=mix(low,high,smoothstep(.46,.66,y));c=mix(c,zenith,smoothstep(.6,.95,y));c=mix(c,low*.35,smoothstep(.5,.2,y));
 float s=max(dot(n,uSun),0.);c+=glow*(pow(s,6.)*.4+pow(s,300.)*3.);
 // Luminous celestial moon & eclipse corona (Unlit Night atmosphere) tinted by biome glow
 vec3 moonDir=normalize(vec3(-.14,.30,-.94));float md=dot(n,moonDir);
 float moonDisc=smoothstep(.9935,.9955,md);float moonHalo=pow(max(md,0.),48.)*.95+pow(max(md,0.),14.)*.28;
 float crater=fbm(n.xy*42.+3.1);vec3 moonTint=mix(vec3(.82,.92,1.),glow,.48);
 c+=moonTint*(moonHalo*.75+moonDisc*(.68+.45*crater));
 // Layered drifting night clouds & atmospheric horizon mist
 vec2 p=n.xz/(abs(n.y)+.22);float w=smoothstep(.44,.84,fbm(p*1.7+vec2(uTime*.007,-uTime*.003)))*smoothstep(.0,.22,abs(n.y));
 c=mix(c,mix(low,glow,.48),w*.52);
 float horizonFog=exp(-abs(n.y)*9.5);c=mix(c,mix(low,glow,.35)*.85,horizonFog*.38);
 vec2 g=n.xz/(1.+abs(n.y))*170.;float st=h21(floor(g)+step(0.,n.y)*9.);c+=step(.970,st)*smoothstep(.22,.0,length(fract(g)-.5))*smoothstep(.54,.82,y)*(1.-w)*(.75+.25*sin(uTime*2.+st*40.));
 if(uDomain>.001){float a=atan(n.z,n.x),r=acos(clamp(n.y,-1.,1.));vec3 v=vec3(.012,.008,.03)+uDomainColor*.05;
  for(int i=0;i<5;i++){float f=float(i);float rr=.22+f*.3;float band=smoothstep(.055,.045,abs(r-rr));float k=a*(12.+f*8.)/6.2832+uTime*(mod(f,2.)*2.-1.)*.12;
   vec2 cell=vec2(fract(k),(r-rr)/.09+.5);float id2=h21(vec2(floor(k),f));vec2 q=floor(cell*5.);float on=step(.45,h21(q+id2*31.))*step(.1,cell.x)*step(cell.x,.9);
   v+=uDomainColor*band*on*(1.1-f*.14);v+=uDomainColor*smoothstep(.006,.0,abs(abs(r-rr)-.055))*.9;}
  v+=uDomainColor*pow(max(n.y,0.),6.)*.9+uDomainColor*fbm(n.xz*4.+uTime*.05)*.1;
  c=mix(c,v,smoothstep(0.,1.,clamp(uDomain*2.2-(1.-n.y)*.6,0.,1.)));}
 gl_FragColor=vec4(c,0.48);}`}))
  sky.renderOrder = -10; sky.frustumCulled = false
  const sun = new THREE.DirectionalLight('#ffdcb4', 2.9), fill = new THREE.HemisphereLight('#b3a4e8', '#3a2c48', 1.5)
  sun.position.copy(SUN).multiplyScalar(90); sun.castShadow = !lean
  sun.shadow.mapSize.set(2048, 2048); sun.shadow.bias = -.0006; sun.shadow.normalBias = .05
  const reach = kind === 'base' ? 68 : kind === 'tree' ? 26 : 16
  Object.assign(sun.shadow.camera, {left: -reach, right: reach, top: reach, bottom: -reach, near: 5, far: 240})
  scene.add(sky, sun, sun.target, fill)
  scene.fog = new THREE.FogExp2(new THREE.Color(SKIES[kind][1]), kind === 'base' ? .0055 : .005)
  return {scene, sky, sun, fill, time, skyUniforms: {zenith, high, low, glow}}
}

export function setPlaceSky(place, colors, fogDensity) {
  if (!place?.skyUniforms || !Array.isArray(colors) || colors.length < 4) return
  place.skyUniforms.zenith.value.set(colors[0])
  place.skyUniforms.high.value.set(colors[1])
  place.skyUniforms.low.value.set(colors[2])
  place.skyUniforms.glow.value.set(colors[3])
  if (place.scene?.fog) {
    place.scene.fog.color.set(colors[1])
    if (Number.isFinite(fogDensity)) place.scene.fog.density = fogDensity
  }
}

export async function createStage({canvas, onFrame, onLost}) {
  const gl = canvas.getContext('webgl2', {antialias: false, alpha: false, powerPreference: 'high-performance'})
  if (!gl) return createFallback2DStage({canvas, onFrame, onLost, THREE})
  const lean = isLean(gl, null), renderer = new THREE.WebGLRenderer({canvas, context: gl})
  renderer.autoClear = false; renderer.outputColorSpace = THREE.LinearSRGBColorSpace
  renderer.shadowMap.enabled = !lean; renderer.shadowMap.type = THREE.PCFShadowMap
  const shared = {uTime: {value: 0}, uDomain: {value: 0}, uDomainColor: {value: new THREE.Color('#9f7bff')}}
  const atlas = await glyphAtlas()
  const camera = new THREE.PerspectiveCamera(55, 1, .08, 700), post = createPost(renderer, {lean, atlas, shared}), none = new THREE.Scene()
  let ratio = Math.min(devicePixelRatio || 1, lean ? 1.25 : 1.5), slow = 0, fps = 60, settled = false, view = null, titans = null, viewmodel = null
  function resize() {
    const w = Math.max(2, Math.round(innerWidth * ratio)), h = Math.max(2, Math.round(innerHeight * ratio))
    renderer.setSize(w, h, false); camera.aspect = w / h; camera.updateProjectionMatrix(); post.resize(w, h, ratio); titans?.resize(w, h); viewmodel?.resize?.(w / h)
  }
  const draw = () => { if (view) post.render(view, titans?.scene ?? none, camera, null, viewmodel) }
  function stepFrame(now, last) {
    const real = Math.min(.1, Math.max(.001, (now - last) / 1000))
    fps += (1 / real - fps) * .05
    slow = settled && real > 1 / 42 && !document.hidden ? slow + real : Math.max(0, slow - real * 2)
    if (slow > 2 && ratio > .7) { ratio = Math.max(.7, ratio * .85); slow = 0; resize() }
    shared.uTime.value += Math.min(real, .05)
    onFrame(Math.min(real, .05)); draw()
  }
  function lightPlace(place) {
    place.envTarget?.dispose?.()
    const pm = new THREE.PMREMGenerator(renderer), s = new THREE.Scene()
    s.add(place.sky.clone())
    place.envTarget = pm.fromScene(s, 0, .1, 400)
    place.scene.environment = place.envTarget.texture
    place.scene.environmentIntensity = place.envIntensity ?? .45
    pm.dispose()
  }
  const lifecycle = attachStageLifecycle({
    canvas,
    gl,
    renderer,
    resize,
    frame: stepFrame,
    onLost,
    onLightPlace: lightPlace,
  })
  addEventListener('resize', () => { if (!gl.isContextLost()) resize() })
  resize()
  return {renderer, camera, post, atlas, shared, lean, is2D: false, mode: 'webgl2', draw, resize,
    /** While the bodies are still loading, a slow picture says nothing about the card. */
    settle() { settled = true },
    /** A small light room for metal and glass, taken from a place's own sky. */
    light(place) { lifecycle.trackPlace(place); lightPlace(place) },
    show(scene) { view = scene; renderer.shadowMap.needsUpdate = true }, set titans(t) { titans = t; resize() },
    set viewmodel(vm) { viewmodel = vm; if (vm) vm.resize?.(camera.aspect || 16 / 9) },
    get viewmodel() { return viewmodel },
    set2dSnapshot() {},
    pick2d() { return null },
    pick2dRealm() { return null },
    /** Under memory pressure shadows stand still too (never overrides user's Still choice). */
    freeze(on) { lifecycle.setPressureFreeze(on) },
    pause() { lifecycle.pause() },
    yield() { return lifecycle.yield() },
    resume() { return lifecycle.resume() },
    setTier(next) { return lifecycle.setTier(next) },
    start() { lifecycle.start() },
    get running() { return lifecycle.running },
    get yielded() { return lifecycle.yielded },
    get contextLost() { return lifecycle.contextLost },
    get tier() { return lifecycle.tier },
    get back() { return lifecycle.back },
    get fps() { return fps },
    get ratio() { return ratio }}
}
