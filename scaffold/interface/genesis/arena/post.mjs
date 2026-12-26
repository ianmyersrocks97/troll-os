// From the drawn world to the screen: corners darken, titans become characters, light blooms, the trip through hyperspace happens,
// and last of all the whole picture is cut in characters, with the engraving of the Home Room (spatial/ink.mjs).
// Ported from Ian's AsciiTitanPass.ts: one lookup per cell, no buffer copies, nothing PowerVR dislikes.
// Added: titans are hidden by what stands in front of them (the draft drew them over everything).
import * as THREE from 'spatial-three'
import {REALM_ASCII_RAMP, REALM_EDGE_STROKES, REALM_ASCII_GLYPHS, ASCII_MATERIAL_ROWS, REALM_PRESS_FRAGMENT, pickRealmEdgeStroke} from './realm-ascii-shader.mjs'
export {REALM_ASCII_RAMP, REALM_EDGE_STROKES, REALM_ASCII_GLYPHS, ASCII_MATERIAL_ROWS, REALM_PRESS_FRAGMENT, pickRealmEdgeStroke}

// Dark to light, then the broken ones, then what spells throw about.
export const RAMP = ' .:-=+*#%@', BROKEN = '01xF!#', LOOSE = '{}[]<>/\\&$?01+*'
const GLYPHS = RAMP + BROKEN + LOOSE, COLS = 8, ROWS = 4

/** All characters on one small picture, brightness only. */
export async function glyphAtlas() {
  await document.fonts.load('700 48px Glyph').catch(() => {})
  const c = document.createElement('canvas'), g = c.getContext('2d')
  c.width = COLS * 48; c.height = ROWS * 64
  g.fillStyle = '#000'; g.fillRect(0, 0, c.width, c.height)
  g.fillStyle = '#fff'; g.font = '700 54px Glyph, monospace'; g.textAlign = 'center'; g.textBaseline = 'middle'
  ;[...GLYPHS].forEach((ch, i) => g.fillText(ch, (i % COLS + .5) * 48, (Math.floor(i / COLS) + .53) * 64))
  const t = new THREE.CanvasTexture(c)
  t.generateMipmaps = false; t.minFilter = THREE.LinearFilter; t.flipY = false
  return t
}
export const GLYPH = /* glsl */`
uniform sampler2D tAtlas;
float glyph(float i,vec2 q){vec2 c=vec2(mod(i,${COLS}.),floor(i/${COLS}.));return textureLod(tAtlas,(c+clamp(q,.02,.98))/vec2(${COLS}.,${ROWS}.),0.).r;}`

/** Every printable character at the exact size of a cell, light ones first. */
function inkSheet(cw, ch) {
  const SS = 4, w = cw * SS, h = ch * SS, N = 95, c = document.createElement('canvas'), g = c.getContext('2d', {willReadFrequently: true})
  c.width = w * N; c.height = h
  g.fillStyle = '#fff'; g.font = `700 ${Math.round(h * .98)}px Glyph, monospace`; g.textAlign = 'center'; g.textBaseline = 'alphabetic'
  for (let i = 0; i < N; i++) g.fillText(String.fromCharCode(32 + i), (i + .5) * w, h * .8, w * .96)
  const from = g.getImageData(0, 0, c.width, h).data, cells = Array.from({length: N}, (_, i) => {
    const px = new Uint8Array(cw * ch)
    let ink = 0
    for (let y = 0; y < ch; y++) for (let x = 0; x < cw; x++) {
      let a = 0
      for (let v = 0; v < SS; v++) for (let u = 0; u < SS; u++) a += from[((y * SS + v) * c.width + i * w + x * SS + u) * 4 + 3]
      ink += a; px[y * cw + x] = Math.min(255, a / (SS * SS) * 1.65)
    }
    return {i, px, ink}
  }).sort((a, b) => a.ink - b.ink || a.i - b.i)
  const data = new Uint8Array(cw * ch * N)
  cells.forEach((cell, n) => data.set(cell.px, n * cw * ch))          // one character above the other
  const t = new THREE.DataTexture(data, cw, ch * N, THREE.RedFormat)
  t.unpackAlignment = 1; t.needsUpdate = true
  const at = ch => cells.findIndex(cell => cell.i === ch.charCodeAt(0) - 32)
  return {texture: t, strokes: new THREE.Vector4(at('|'), at('-'), at('/'), at('\\'))}
}
function realmAsciiSheet(cw, ch) {
  // Multi-row material symbol atlas: 6 material rows x 16 glyphs (12 density ramp + 4 edge strokes)
  // Supersampled at higher cell resolution so near (1.25x), mid (1.0x), and far (0.68x) depth LODs all render razor-sharp!
  const cellW = Math.max(8, Math.round(cw * 1.4)), cellH = Math.max(12, Math.round(ch * 1.4))
  const SS = 3, w = cellW * SS, h = cellH * SS
  const rows = ASCII_MATERIAL_ROWS
  const N = REALM_ASCII_GLYPHS.length
  const R = rows.length
  const c = document.createElement('canvas'), g = c.getContext('2d', {willReadFrequently: true})
  c.width = w * N; c.height = h * R
  g.fillStyle = '#000'; g.fillRect(0, 0, c.width, c.height)
  g.fillStyle = '#fff'; g.font = `700 ${Math.round(h * .88)}px Glyph, "JetBrains Mono", monospace`
  g.textAlign = 'center'; g.textBaseline = 'middle'
  for (let r = 0; r < R; r++) {
    const glyphs = rows[r].ramp + rows[r].edges
    for (let i = 0; i < N; i++) {
      g.fillText(glyphs[i] ?? ' ', (i + .5) * w, (r + .53) * h, w * .94)
    }
  }
  const from = g.getImageData(0, 0, c.width, c.height).data
  const data = new Uint8Array(cellW * N * cellH * R)
  for (let r = 0; r < R; r++) {
    for (let i = 0; i < N; i++) {
      for (let y = 0; y < cellH; y++) for (let x = 0; x < cellW; x++) {
        let a = 0
        for (let v = 0; v < SS; v++) for (let u = 0; u < SS; u++) {
          a += from[(((r * cellH + y) * SS + v) * c.width + (i * cellW + x) * SS + u) * 4]
        }
        data[(r * cellH + y) * (cellW * N) + i * cellW + x] = Math.min(255, Math.round(a / (SS * SS) * 1.45))
      }
    }
  }
  const t = new THREE.DataTexture(data, cellW * N, cellH * R, THREE.RedFormat)
  t.unpackAlignment = 1; t.minFilter = THREE.NearestFilter; t.magFilter = THREE.NearestFilter; t.generateMipmaps = false; t.needsUpdate = true
  return {texture: t, count: N, rampCount: REALM_ASCII_RAMP.length, rows: R}
}
/** One row per material, 12 density characters + 4 edge strokes, large and with mipmaps: for characters printed on moving cloth, which turn and shrink with it. */
function printSheet() {
  const w = 40, h = 64, rows = ASCII_MATERIAL_ROWS, N = REALM_ASCII_GLYPHS.length, R = rows.length
  const c = document.createElement('canvas'), g = c.getContext('2d', {willReadFrequently: true})
  c.width = w * N; c.height = h * R
  g.fillStyle = '#000'; g.fillRect(0, 0, c.width, c.height)
  g.fillStyle = '#fff'; g.font = `700 ${Math.round(h * .92)}px Glyph, "JetBrains Mono", monospace`
  g.textAlign = 'center'; g.textBaseline = 'middle'
  rows.forEach(({ramp, edges}, r) => [...ramp + edges].forEach((ch, i) => g.fillText(ch, (i + .5) * w, (r + .53) * h, w * .92)))
  const from = g.getImageData(0, 0, c.width, c.height).data, data = new Uint8Array(c.width * c.height)
  for (let i = 0; i < data.length; i++) data[i] = from[i * 4]
  const t = new THREE.DataTexture(data, c.width, c.height, THREE.RedFormat)
  t.unpackAlignment = 1; t.minFilter = THREE.LinearMipmapLinearFilter; t.magFilter = THREE.LinearFilter; t.generateMipmaps = true; t.anisotropy = 4; t.needsUpdate = true
  return {texture: t, count: N, rampCount: REALM_ASCII_RAMP.length, rows: R}
}
export const looseGlyph = n => RAMP.length + BROKEN.length + Math.floor(n * LOOSE.length)

const quad = 'varying vec2 vUv;void main(){vUv=uv;gl_Position=vec4(position.xy,0.,1.);}'
export function createPost(renderer, {lean, atlas, shared}) {
  const type = THREE.HalfFloatType, target = (o = {}) => new THREE.WebGLRenderTarget(4, 4, {type, depthBuffer: false, ...o})
  const scene = target({depthBuffer: true, samples: lean ? 0 : 4, depthTexture: new THREE.DepthTexture(4, 4, THREE.UnsignedIntType)})
  const titans = target({depthBuffer: true})
  const LEVELS = lean ? 3 : 5, down = Array.from({length: LEVELS}, () => target()), up = Array.from({length: LEVELS - 1}, () => target())
  const done = target({type: THREE.UnsignedByteType}), uRes = {value: new THREE.Vector2()}, uLens = {value: new THREE.Vector4()}
  const pass = (fragmentShader, uniforms, extra) => new THREE.ShaderMaterial({vertexShader: quad, fragmentShader, uniforms, depthTest: false, depthWrite: false, ...extra})
  const bright = pass(`varying vec2 vUv;uniform sampler2D t;uniform vec2 px;uniform float first;
void main(){vec3 c=texture2D(t,vUv).rgb*.25;for(int i=0;i<4;i++){vec2 o=vec2(i<2?-1.:1.,mod(float(i),2.)*2.-1.);c+=texture2D(t,vUv+o*px).rgb*.1875;}
if(first>.5){c=min(c,vec3(12.));float l=max(c.r,max(c.g,c.b));c*=smoothstep(.85,1.9,l);}gl_FragColor=vec4(c,1.);}`, {t: {value: null}, px: {value: new THREE.Vector2()}, first: {value: 0}})
  const spread = pass(`varying vec2 vUv;uniform sampler2D t,below;uniform vec2 px;
void main(){vec3 c=texture2D(below,vUv).rgb*4.;for(int x=-1;x<=1;x++)for(int y=-1;y<=1;y++)if(x!=0||y!=0)c+=texture2D(below,vUv+vec2(x,y)*px).rgb*(x==0||y==0?2.:1.);
gl_FragColor=vec4(c/16.*.85+texture2D(t,vUv).rgb*.6,1.);}`, {t: {value: null}, below: {value: null}, px: {value: new THREE.Vector2()}})
  const {uTime, uDomain, uDomainColor} = shared
  const look = {uWarp: {value: 0}, uHeat: {value: 0}, uHaze: {value: 0}, uSlow: {value: 0}, uFlash: {value: 0}, uSpellPullout: {value: 0.0}, uHeroPullout: {value: 0.0}, uRingPullout: {value: 0.75}, uCell: {value: new THREE.Vector2(8, 13)}, uSplit: {value: new THREE.Vector4(0, 0, 0, 0)}}
  const final = pass(GLYPH + /* glsl */`
varying vec2 vUv;uniform sampler2D tScene,tTitan,tGlow,tDepth;uniform vec4 uLens;uniform vec2 uRes,uCell;uniform float uTime,uWarp,uHeat,uHaze,uSlow,uFlash,uDomain,uSpellPullout,uHeroPullout,uRingPullout;uniform vec3 uDomainColor;uniform vec4 uSplit;
float h(vec2 p){p=fract(p*vec2(123.34,456.21));p+=dot(p,p+45.32);return fract(p.x*p.y);}
float n2(vec2 p){vec2 i=floor(p),f=fract(p);f=f*f*(3.-2.*f);return mix(mix(h(i),h(i+vec2(1,0)),f.x),mix(h(i+vec2(0,1)),h(i+vec2(1,1)),f.x),f.y);}
float near1(vec2 p){return uLens.x-uLens.y*textureLod(tDepth,p,0.).r;}
// Depth alone tells corners from edges: one over the distance is straight along any flat face, so what bends is a corner or an edge.
float relief(vec2 p){float i0=near1(p);if(i0<uLens.w)return 0.;float d=1./i0,sum=0.,turn=h(p*uRes)*3.1416;
 for(int i=0;i<${lean ? 3 : 7};i++){float k=(float(i)+.6)/${lean ? 3 : 7}.,a=turn+float(i)*2.4;vec2 o=vec2(cos(a),sin(a))*clamp(uLens.z*i0*k,1.5,${lean ? 40 : 90}.)/uRes;
  float bend=((near1(p+o)+near1(p-o))*.5-i0)*d*d/(.12+k*.5);sum+=clamp(bend,-1.,1.)/(1.+max(0.,abs(bend)-1.5)*.8);}
 return sum/${lean ? 3 : 7}.*(1.-smoothstep(60.,220.,d));}
vec3 tone(vec3 x){x*=.82;return clamp((x*(2.51*x+.03))/(x*(2.43*x+.59)+.14),0.,1.);}
void main(){
 vec2 mid=vUv-.5,uv=vUv,asp=vec2(uRes.x/uRes.y,1.);float r=length(mid*asp);
 // A cleave: the picture itself is cut and slips along the line.
 if(uSplit.w>.001){float s=dot(mid*asp,uSplit.xy)-uSplit.z;uv+=vec2(-uSplit.y,uSplit.x)/asp*sign(s)*uSplit.w*.05;}
 // Coming down through the air, everything shakes.
 uv+=(vec2(n2(vec2(uTime*31.,3.)),n2(vec2(7.,uTime*29.)))-.5)*.022*uHeat;
 vec4 scSample=texture2D(tScene,uv);
 vec3 c=vec3(0.);float text=0.;
 if(uWarp>.001){for(int i=0;i<10;i++){float k=1.-uWarp*.085*float(i)*(.6+r);c+=texture2D(tScene,.5+(uv-.5)*k).rgb;}c*=.1;}
 else c=scSample.rgb;
 if(uWarp<.15){float e=relief(uv)*(1.-uWarp/.15);c*=e>0.?1./(1.+e*2.6):1.-e*.45;}
 vec2 px=uv*uRes,id=floor(px/uCell),q=fract(px/uCell);vec4 t=texture2D(tTitan,(id+.5)*uCell/uRes);
 if(t.a>.4){float lum=max(t.r,max(t.g,t.b)),broken=clamp((1.-t.a)*2.,0.,1.);vec3 tint=t.rgb/max(lum,.001);
  float ink=h(id+floor(uTime*3.+h(id)*7.));float level=pow(clamp(lum,0.,1.),.7)*${RAMP.length - 1}.;float pick=clamp(floor(level+ink*.7),1.,${RAMP.length - 1}.);
  if(ink>.975-broken*.7)pick=${RAMP.length}.+floor(h(id+.7)*${BROKEN.length}.);
  text=1.;float g=glyph(pick,vec2(q.x,1.-q.y));vec4 body=texture2D(tTitan,uv);float shade=max(body.r,max(body.g,body.b));
  c=mix(mix(min(c,1.)*.06,tint*(.008+pow(max(shade,.0001),2.2)*.85),smoothstep(.2,.45,body.a)),tint*(.1+pow(max(lum,.0001),1.6)*3.),g*step(broken,h(id+3.3)+.12));}
 vec3 glowCol=texture2D(tGlow,uv).rgb;
 c+=glowCol*.26;
 if(uWarp>.001){float a=atan(mid.y*asp.y,mid.x*asp.x),k=a*70.;float id2=floor(k),s=h(vec2(id2,1.)),v=fract(s*7.-uTime*(1.2+s*2.)*uWarp+log(r+.02)*.35);
  float line=smoothstep(.5,.0,abs(fract(k)-.5))*step(.35,s)*smoothstep(.0,.35,v)*smoothstep(1.,.5,v)*smoothstep(.02,.3,r);
  vec3 hue=mix(vec3(.55,.75,1.),mix(vec3(1.,.6,.9),vec3(.5,1.,.85),h(vec2(id2,4.))),.6);c=mix(c,c*.25,uWarp)+hue*line*uWarp*2.6+vec3(.75,.85,1.)*pow(max(0.,1.-r*2.2),3.)*uWarp*1.6;}
 if(uHeat>.001){float a=atan(mid.y,mid.x),f=n2(vec2(a*5.,r*5.-uTime*7.))*.6+n2(vec2(a*13.,r*9.-uTime*13.))*.4;float edge=smoothstep(.22,.75,r+f*.3*uHeat);
  vec3 fire=mix(vec3(.55,.1,.03),vec3(1.,.52,.12),smoothstep(.2,.6,f));fire=mix(fire,vec3(1.,.86,.45),smoothstep(.55,.85,f));c=mix(c,fire*1.7,edge*uHeat*.9);}
 c=mix(c,vec3(.95,.85,.76)*1.5,uHaze);
 float grey=dot(c,vec3(.3,.55,.15));c=mix(c,mix(vec3(grey),c,.55)*vec3(.86,.93,1.22),uSlow*.7);
 c*=1.-smoothstep(.45,1.05,r)*(.42+uSlow*.3);c+=uFlash*vec3(1.,.95,.88);
 c=tone(c);c=mix(c*12.92,1.055*pow(c,vec3(1./2.4))-.055,step(.0031308,c));
 float glowEnergy=clamp(max(glowCol.r,max(glowCol.g,glowCol.b))*1.45,0.,1.);
 float heroPull=uWarp>.01?0.:(smoothstep(.65,.45,scSample.a)*smoothstep(.28,.36,scSample.a))*uHeroPullout;
 float ringPull=uWarp>.01?0.:smoothstep(.30,.22,scSample.a)*uRingPullout;
 float pull=clamp(max(max(glowEnergy*uSpellPullout,heroPull),ringPull),0.,1.);
 float asciiKeep=text>.5?0.:mix(1.,.06,pull);
 gl_FragColor=vec4(c+(h(px)-.5)/180.,asciiKeep);}`,
  {tScene: {value: scene.texture}, tTitan: {value: titans.texture}, tGlow: {value: (up[0] ?? down[0]).texture}, tAtlas: {value: atlas}, tDepth: {value: scene.depthTexture}, uLens, uRes, uTime, uDomain, uDomainColor, ...look})
  // The last step. Every pixel keeps its own colour; the character of its cell cuts deep into the dark and hardly marks what is lit.
  // In Level 1 Realms (uRealmAscii > 0.5), switches cleanly to screen-space locked high-contrast ASCII mode with true black falloff,
  // per-realm shadow tint, luminance-to-glyph ramp (' .:-=+*#%@') + directional edge strokes ('|-/\'), and subtle color quantization.
  // Titans are characters already (alpha 0) and stay as they are.
  const realmAsciiState = {enabled: false, cellW: 6, cellH: 9, spellPullout: 0.0, heroPullout: 0.0, ringPullout: 0.75}
  let lastRatio = 1
  const press = pass(REALM_PRESS_FRAGMENT, {
    uWarp: look.uWarp,
    tDone: {value: done.texture},
    tGlow: {value: (up[0] ?? down[0]).texture},
    tInk: {value: null},
    tRealmAtlas: {value: null},
    tScene: {value: scene.texture},
    tDepth: {value: scene.depthTexture},
    uLens,
    uRes,
    uInk: {value: new THREE.Vector2()},
    uAsciiCell: {value: new THREE.Vector2(6, 9)},
    uDepthLod: {value: new THREE.Vector2(14.0, 44.0)},
    uStroke: {value: null},
    uRealmAscii: {value: 0},
    uBlackThreshold: {value: 0.045},
    uContrast: {value: 1.25},
    uColorQuantize: {value: 12.0},
    uGlyphCount: {value: REALM_ASCII_RAMP.length},
    uAtlasTotal: {value: REALM_ASCII_GLYPHS.length},
    uMaterialRows: {value: ASCII_MATERIAL_ROWS.length},
    uTime,
    uAtmosFog: {value: 0.42},
    uShadowTint: {value: new THREE.Color(0x07060c)},
    uFogColor: {value: new THREE.Color(0x161b33)},
  })
  const mesh = new THREE.Mesh(new THREE.PlaneGeometry(2, 2), final), flat = new THREE.Scene(), eye = new THREE.Camera()
  mesh.frustumCulled = false
  flat.add(mesh)
  function draw(material, into) { mesh.material = material; renderer.setRenderTarget(into); renderer.render(flat, eye) }
  const clear = new THREE.Color(0, 0, 0)
  function syncRealmAtlas(ratio) {
    lastRatio = ratio
    const aw = Math.max(4, Math.round(realmAsciiState.cellW * ratio))
    const ah = Math.max(6, Math.round(realmAsciiState.cellH * ratio))
    const aCell = press.uniforms.uAsciiCell.value
    if (!press.uniforms.tRealmAtlas.value || aCell.x !== aw || aCell.y !== ah) {
      const sheet = realmAsciiSheet(aw, ah)
      press.uniforms.tRealmAtlas.value?.dispose()
      press.uniforms.tRealmAtlas.value = sheet.texture
      press.uniforms.uGlyphCount.value = sheet.rampCount
      press.uniforms.uAtlasTotal.value = sheet.count
      press.uniforms.uMaterialRows.value = sheet.rows
      aCell.set(aw, ah)
    }
  }
  let prints = null
  return {
    look, depth: scene.depthTexture, size: uRes,
    get glyphSheet() { return prints ??= printSheet() },
    setRealmAscii({enabled, shadowTint, fogColor, atmosFog, depthNear, depthFar, blackThreshold, contrast, colorQuantize, cellWidth, cellHeight, spellPullout, heroPullout, ringPullout} = {}) {
      if (enabled !== undefined) {
        realmAsciiState.enabled = Boolean(enabled)
        press.uniforms.uRealmAscii.value = realmAsciiState.enabled ? 1 : 0
      }
      if (shadowTint) press.uniforms.uShadowTint.value.set(shadowTint)
      if (fogColor) press.uniforms.uFogColor.value.set(fogColor)
      if (Number.isFinite(atmosFog)) press.uniforms.uAtmosFog.value = Math.max(0, Math.min(1, atmosFog))
      if (Number.isFinite(depthNear) && depthNear > 1) press.uniforms.uDepthLod.value.x = depthNear
      if (Number.isFinite(depthFar) && depthFar > press.uniforms.uDepthLod.value.x) press.uniforms.uDepthLod.value.y = depthFar
      if (Number.isFinite(blackThreshold)) press.uniforms.uBlackThreshold.value = blackThreshold
      if (Number.isFinite(contrast)) press.uniforms.uContrast.value = contrast
      if (Number.isFinite(colorQuantize)) press.uniforms.uColorQuantize.value = colorQuantize
      if (Number.isFinite(cellWidth) && cellWidth >= 4) realmAsciiState.cellW = cellWidth
      if (Number.isFinite(cellHeight) && cellHeight >= 6) realmAsciiState.cellH = cellHeight
      if (Number.isFinite(spellPullout)) {
        realmAsciiState.spellPullout = Math.max(0, Math.min(1, spellPullout))
        look.uSpellPullout.value = realmAsciiState.spellPullout
      }
      if (Number.isFinite(heroPullout)) {
        realmAsciiState.heroPullout = Math.max(0, Math.min(1, heroPullout))
        look.uHeroPullout.value = realmAsciiState.heroPullout
      }
      if (Number.isFinite(ringPullout)) {
        realmAsciiState.ringPullout = Math.max(0, Math.min(1, ringPullout))
        look.uRingPullout.value = realmAsciiState.ringPullout
      }
      if (realmAsciiState.enabled || press.uniforms.tRealmAtlas.value) syncRealmAtlas(lastRatio)
    },
    getRealmAscii() {
      return {
        enabled: realmAsciiState.enabled,
        cellWidth: realmAsciiState.cellW,
        cellHeight: realmAsciiState.cellH,
        blackThreshold: press.uniforms.uBlackThreshold.value,
        contrast: press.uniforms.uContrast.value,
        colorQuantize: press.uniforms.uColorQuantize.value,
        shadowTint: '#' + press.uniforms.uShadowTint.value.getHexString(),
        spellPullout: realmAsciiState.spellPullout,
        heroPullout: realmAsciiState.heroPullout,
        ringPullout: realmAsciiState.ringPullout,
      }
    },
    resize(w, h, ratio) {
      uRes.value.set(w, h)
      look.uCell.value.set(Math.round((lean ? 7 : 6.5) * ratio), Math.round((lean ? 11 : 10.5) * ratio))
      const cw = Math.max(5, Math.round((lean ? 4.2 : 5.5) * ratio)), ch = Math.max(8, Math.round((lean ? 6.5 : 8.5) * ratio)), cell = press.uniforms.uInk.value
      if (cell.x !== cw || cell.y !== ch) { const sheet = inkSheet(cw, ch); press.uniforms.tInk.value?.dispose(); press.uniforms.tInk.value = sheet.texture; press.uniforms.uStroke.value = sheet.strokes; cell.set(cw, ch) }
      syncRealmAtlas(ratio)
      done.setSize(w, h); scene.setSize(w, h); titans.setSize(Math.ceil(w / 2), Math.ceil(h / 2))
      down.forEach((t, i) => t.setSize(Math.max(2, w >> i + 1), Math.max(2, h >> i + 1)))
      up.forEach((t, i) => t.setSize(Math.max(2, w >> i + 1), Math.max(2, h >> i + 1)))
    },
    render(world, monsters, camera, into = null, viewmodel = null) {
      renderer.setRenderTarget(scene); renderer.setClearColor(clear, 1); renderer.clear(); renderer.render(world, camera)
      if (viewmodel?.visible && viewmodel.scene && viewmodel.camera) {
        renderer.clearDepth()
        renderer.render(viewmodel.scene, viewmodel.camera)
      }
      renderer.setRenderTarget(titans); renderer.setClearColor(clear, 0); renderer.clear()
      if (monsters.children.some(m => m.visible)) renderer.render(monsters, camera)
      let from = scene.texture, w = uRes.value.x, h = uRes.value.y
      const h0 = h
      down.forEach((t, i) => { Object.assign(bright.uniforms.t, {value: from}); bright.uniforms.px.value.set(1 / w, 1 / h); bright.uniforms.first.value = i ? 0 : 1; draw(bright, t); from = t.texture; w = t.width; h = t.height })
      for (let i = up.length - 1; i >= 0; i--) {
        const below = i === up.length - 1 ? down[i + 1] : up[i + 1]
        spread.uniforms.t.value = down[i].texture; spread.uniforms.below.value = below.texture; spread.uniforms.px.value.set(1 / below.width, 1 / below.height)
        draw(spread, up[i])
      }
      const {near, far} = camera
      uLens.value.set(1 / near, (far - near) / (near * far), camera.projectionMatrix.elements[5] * h0 * .5 * .9, 1 / (far * .98))   // .9 m around each point
      draw(final, done); draw(press, into)
    },
    dispose() { press.uniforms.tInk.value?.dispose(); press.uniforms.tRealmAtlas.value?.dispose(); prints?.texture.dispose(); for (const t of [scene, titans, done, ...down, ...up]) t.dispose(); scene.depthTexture.dispose(); for (const m of [bright, spread, final, press]) m.dispose(); mesh.geometry.dispose() },
  }
}
