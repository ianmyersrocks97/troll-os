// One drawing context for every zoom level. Reuses the arena's last step (corner shading, bloom, the engraving in characters).
import * as THREE from 'spatial-three'
import {createPost} from '../../../scaffold/interface/genesis/arena/post.mjs'
import {isLean} from '../../../scaffold/interface/genesis/arena/stage.mjs'
import {NOISE} from '../../../scaffold/interface/genesis/arena/world.mjs'
import {createFallback2DStage} from './stage2d.js'
import {normalizeViewMode} from './fp25d-renderer.js'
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

const SKIES = {tree: ['#10153d', '#3e2d82', '#d066a8', '#ffcf86'], realm: ['#0d0d2b', '#281e5c', '#6a3e94', '#ffe0a8'], base: ['#0e1530', '#1d2852', '#384574', '#ffd898']}
export function createPlace(kind, lean, shared = null) {
  const scene = new THREE.Scene(), [zenith, high, low, glow] = SKIES[kind].map(c => ({value: new THREE.Color(c)})), time = {value: 0}
  const uDomain = shared?.uDomain ?? {value: 0}
  const uDomainColor = shared?.uDomainColor ?? {value: new THREE.Color('#9f7bff')}
  const nowH = new Date().getHours() + new Date().getMinutes() / 60
  const uCelestialMode = {value: (nowH < 6 || nowH >= 18.5) ? 1.0 : 0.0} // 0 = Sun (day), 1 = Moon (night)
  const sky = new THREE.Mesh(new THREE.SphereGeometry(360, 32, 20), new THREE.ShaderMaterial({side: THREE.BackSide, depthWrite: false, uniforms: {zenith, high, low, glow, uSun: {value: SUN}, uTime: time, uDomain, uDomainColor, uCelestialMode},
    vertexShader: 'varying vec3 d;void main(){d=normalize(position);vec4 p=projectionMatrix*mat4(mat3(modelViewMatrix))*vec4(position,1.);gl_Position=p.xyww;}',
    fragmentShader: NOISE + `varying vec3 d;uniform vec3 zenith,high,low,glow,uSun,uDomainColor;uniform float uTime,uDomain,uCelestialMode;
void main(){vec3 n=normalize(d);float y=n.y*.5+.5;
 float isNight=smoothstep(.2,.8,uCelestialMode);
 // Crisp vibrant Day sky (rich azure blue + warm golden horizon) vs crisp deep-blue Night sky
 // Keeps regular colors rich & natural while letting physical city neon signs & streetlamps pop as accents!
 vec3 dayLow=mix(low*1.1,vec3(.48,.76,.96),.75);
 vec3 dayHigh=mix(high*1.1,vec3(.18,.50,.90),.75);
 vec3 dayZen=mix(zenith*1.15,vec3(.08,.24,.64),.75);
 vec3 cLow=mix(dayLow,low*1.05,isNight);
 vec3 cHigh=mix(dayHigh,high*1.05,isNight);
 vec3 cZen=mix(dayZen,zenith*1.08,isNight);
 vec3 c=mix(cLow,cHigh,smoothstep(.44,.66,y));c=mix(c,cZen,smoothstep(.60,.94,y));c=mix(c,cLow*.48,smoothstep(.5,.18,y));
 // Gentle warm sunset/city horizon glow (no flat neon wash over the sky)
 float neonBand=exp(-abs(n.y)*9.0);
 vec3 horizTint=mix(vec3(1.,.78,.46),vec3(.38,.52,.88),isNight);
 c+=mix(glow,horizTint,.65)*neonBand*(isNight>.5?.10:.14);
 // Time-of-day Celestial Orb: Golden Sun (day) OR Crisp Luminous Moon (night)
 vec3 orbDir=normalize(vec3(-.14,.32,-.93));float od=dot(n,orbDir);
 float orbDisc=smoothstep(.9950,.9966,od);
 float orbHalo=pow(max(od,0.),64.)*.58+pow(max(od,0.),18.)*.16;
 float crater=fbm(n.xy*42.+3.1);
 vec3 sunCol=mix(vec3(1.,.82,.38),vec3(1.,.64,.30),.25);
 vec3 moonCol=mix(vec3(.78,.92,1.),vec3(.92,.96,1.),.45);
 vec3 orbColor=mix(sunCol*(1.05+.12*crater),moonCol*(.78+.30*crater),isNight);
 c+=mix(sunCol,moonCol,isNight)*orbHalo*(isNight>.5?.58:.82)+orbColor*orbDisc*(isNight>.5?.95:1.15);
 // Layered drifting clouds & clean atmospheric horizon mist
 vec2 p=n.xz/(abs(n.y)+.22);float w=smoothstep(.44,.84,fbm(p*1.7+vec2(uTime*.007,-uTime*.003)))*smoothstep(.0,.22,abs(n.y));
 c=mix(c,mix(cLow,vec3(.88,.92,1.),isNight>.5?.16:.34),w*.44);
 vec2 g=n.xz/(1.+abs(n.y))*170.;float st=h21(floor(g)+step(0.,n.y)*9.);
 c+=step(.968,st)*smoothstep(.22,.0,length(fract(g)-.5))*smoothstep(.54,.82,y)*(1.-w)*(.75+.25*sin(uTime*2.+st*40.))*mix(.25,1.0,isNight);
 if(uDomain>.001){float a=atan(n.z,n.x),r=acos(clamp(n.y,-1.,1.));vec3 v=vec3(.012,.008,.03)+uDomainColor*.05;
  for(int i=0;i<5;i++){float f=float(i);float rr=.22+f*.3;float band=smoothstep(.055,.045,abs(r-rr));float k=a*(12.+f*8.)/6.2832+uTime*(mod(f,2.)*2.-1.)*.12;
   vec2 cell=vec2(fract(k),(r-rr)/.09+.5);float id2=h21(vec2(floor(k),f));vec2 q=floor(cell*5.);float on=step(.45,h21(q+id2*31.))*step(.1,cell.x)*step(cell.x,.9);
   v+=uDomainColor*band*on*(1.1-f*.14);v+=uDomainColor*smoothstep(.006,.0,abs(abs(r-rr)-.055))*.9;}
  v+=uDomainColor*pow(max(n.y,0.),6.)*.9+uDomainColor*fbm(n.xz*4.+uTime*.05)*.1;
  c=mix(c,v,smoothstep(0.,1.,clamp(uDomain*2.2-(1.-n.y)*.6,0.,1.)));}
 gl_FragColor=vec4(c,0.48);}`}))
  sky.renderOrder = -10; sky.frustumCulled = false
  sky.userData.wizardIgnore = sky.userData.skipStructure = true
  const sun = new THREE.DirectionalLight('#fff2dc', uCelestialMode.value > 0.5 ? 2.45 : 3.35), fill = new THREE.HemisphereLight('#a8d4ff', '#4c4054', uCelestialMode.value > 0.5 ? 1.55 : 2.15)
  sun.position.copy(SUN).multiplyScalar(90); sun.castShadow = !lean
  sun.shadow.mapSize.set(2048, 2048); sun.shadow.bias = -.0006; sun.shadow.normalBias = .05
  const reach = kind === 'base' ? 68 : kind === 'tree' ? 26 : 16
  Object.assign(sun.shadow.camera, {left: -reach, right: reach, top: reach, bottom: -reach, near: 5, far: 240})
  scene.add(sky, sun, sun.target, fill)
  scene.fog = new THREE.FogExp2(new THREE.Color(SKIES[kind][1]), kind === 'base' ? .0042 : .0045)
  return {scene, sky, sun, fill, time, skyUniforms: {zenith, high, low, glow, uCelestialMode}}
}

export function setPlaceTimeOfDay(place, isNight) {
  if (!place?.skyUniforms?.uCelestialMode) return
  place.skyUniforms.uCelestialMode.value = isNight ? 1.0 : 0.0
  place.sun.intensity = isNight ? 2.45 : 3.35
  place.fill.intensity = isNight ? 1.55 : 2.15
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

// Startup, theme changes and context restoration relight several places in
// the same turn. Reuse the generator's shaders and scratch targets only then.
export function createPlaceLighting(renderer, Generator = THREE.PMREMGenerator) {
  let pending = null
  function release() {
    const old = pending
    pending = null
    old?.dispose()
  }
  function lightPlace(place) {
    if (!pending) {
      const current = pending = new Generator(renderer)
      queueMicrotask(() => { if (pending === current) release() })
    }
    try {
      const sky = new THREE.Scene()
      sky.add(place.sky.clone())
      const next = pending.fromScene(sky, 0, .1, 400)
      place.scene.environment = next.texture
      place.scene.environmentIntensity = place.envIntensity ?? .45
      place.envTarget?.dispose?.()
      place.envTarget = next
    } catch (error) {
      release()
      throw error
    }
  }
  return {lightPlace, release}
}

export async function createStage({canvas, onFrame, onLost}) {
  const qs = typeof globalThis.location?.search === 'string' ? new URLSearchParams(globalThis.location.search) : null
  const modeParam = qs?.get('mode')
  const forceCpu = qs?.get('cpu') === '1' || modeParam === '2d' || modeParam === '25d' || modeParam === 'fp2d' || modeParam === 'fp25d' || modeParam === 'topdown'
  const initialViewMode = normalizeViewMode(modeParam)
  if (forceCpu) return createFallback2DStage({canvas, onFrame, onLost, THREE, initialViewMode})
  const gl = canvas.getContext('webgl2', {antialias: false, alpha: false, powerPreference: 'high-performance'})
  if (!gl) return createFallback2DStage({canvas, onFrame, onLost, THREE, initialViewMode})
  // WebGL2 alone does not guarantee renderable half float attachments.
  // A canvas that acquired WebGL cannot be reused as a 2D canvas.
  if(!(gl.getExtension('EXT_color_buffer_float') || gl.getExtension('EXT_color_buffer_half_float')) ||
      gl.getParameter(gl.MAX_DRAW_BUFFERS)<4 || gl.getParameter(gl.MAX_COLOR_ATTACHMENTS)<4) {
    const fresh=canvas.cloneNode(false)
    canvas.replaceWith(fresh)
    gl.getExtension('WEBGL_lose_context')?.loseContext()
    return createFallback2DStage({canvas:fresh, onFrame, onLost, THREE, initialViewMode})
  }
  const lean = isLean(gl, null), renderer = new THREE.WebGLRenderer({canvas, context: gl})
  renderer.autoClear = false; renderer.outputColorSpace = THREE.LinearSRGBColorSpace
  renderer.shadowMap.enabled = !lean; renderer.shadowMap.type = THREE.PCFShadowMap
  const shared = {uTime: {value: 0}, uDomain: {value: 0}, uDomainColor: {value: new THREE.Color('#9f7bff')}}
  const camera = new THREE.PerspectiveCamera(55, 1, .08, 700), post = createPost(renderer, {lean, shared}), none = new THREE.Scene()
  let ratio = Math.min(devicePixelRatio || 1, lean ? 1.25 : 1.5), slow = 0, fps = 60, settled = false, view = null, titans = null, viewmodel = null, frozen = false
  function resize() {
    const w = Math.max(2, Math.round(innerWidth * ratio)), h = Math.max(2, Math.round(innerHeight * ratio))
    renderer.setSize(w, h, false); camera.aspect = w / h; camera.updateProjectionMatrix(); post.resize(w, h, ratio)
    viewmodel?.resize?.(camera.aspect)
  }
  let spellcraft = null, gore = null, customDraw = null
  function draw() {
    if (!view) return
    if (customDraw) { customDraw(renderer, view, camera); return }
    if (!spellcraft) return post.render(view, titans?.scene ?? none, camera, null, viewmodel)
    const hands = spellcraft.enabled.build || spellcraft.enabled.spells
    spellcraft.withCamera(() => post.render(view, titans?.scene ?? none, camera, null,
      hands ? null : viewmodel, spellcraft.effects))
    if(gore?.active)gore.composite()
  }
  function stepFrame(now, last) {
    const real = Math.min(.1, Math.max(.001, (now - last) / 1000))
    fps += (1 / real - fps) * .05
    slow = settled && real > 1 / 42 && !document.hidden ? slow + real : Math.max(0, slow - real * 2)
    if (slow > 2 && ratio > .7) { ratio = Math.max(.7, ratio * .85); slow = 0; resize() }
    shared.uTime.value += Math.min(real, .05)
    onFrame(Math.min(real, .05)); draw()
  }
  const {lightPlace, release} = createPlaceLighting(renderer)
  canvas.addEventListener('webglcontextlost', release)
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
  return {renderer, camera, post, shared, lean, is2D: false, mode: 'webgl2', draw, resize,
    /** While the bodies are still loading, a slow picture says nothing about the card. */
    settle() { settled = true },
    get settled() { return settled },
    setCanStart(fn) { lifecycle.setCanStart(fn) },
    /** A small light room for metal and glass, taken from a place's own sky. */
    light(place) { lifecycle.trackPlace(place); lightPlace(place) },
    show(scene) { view = scene; renderer.shadowMap.needsUpdate = true }, set titans(t) { titans = t; resize() },
    set viewmodel(vm) { viewmodel = vm; if (vm) vm.resize?.(camera.aspect || 16 / 9) },
    get viewmodel() { return viewmodel },
    set spellcraft(suite) { spellcraft = suite },
    set gore(fx) { gore = fx },
    set customDraw(fn) { customDraw = fn },
    get customDraw() { return customDraw },
    set2dSnapshot() {},
    pick2d() { return null },
    pick2dRealm() { return null },
    /** Under memory pressure shadows stand still too (never overrides user's Still choice). */
    freeze(on) { frozen = on; lifecycle.setPressureFreeze(on) },
    pause() { lifecycle.pause() },
    yield() { release(); return lifecycle.yield() },
    resume() { return lifecycle.resume() },
    setTier(next) { if (next === 'headless') release(); return lifecycle.setTier(next) },
    start() { lifecycle.start() },
    get running() { return lifecycle.running },
    get yielded() { return lifecycle.yielded },
    get contextLost() { return lifecycle.contextLost },
    get tier() { return lifecycle.tier },
    get back() { return lifecycle.back },
    get fps() { return fps },
    get ratio() { return ratio }}
}
