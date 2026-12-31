// One lit MRT capture, shared by every look. Only ASCII and the explicitly
// masked Hybrid branch call the Symbols resolve.
import {worldStyle} from '../genie/pantheon-world.mjs'
import * as THREE from 'spatial-three'
import {pressDefaults, syncRealmAtlas} from './ascii/sheet.mjs'
import {createStructure} from './ascii/structure.mjs'
import {createProfiles, glyphUniforms} from './ascii/profiles.mjs'
import {REALM_ASCII_RAMP, REALM_EDGE_STROKES, REALM_ASCII_GLYPHS, ASCII_MATERIAL_ROWS, REALM_PRESS_FRAGMENT, SCENE_UV, pickRealmEdgeStroke} from './realm-ascii-shader.mjs'
import {createMaterialLookRunner, DEFAULT_LOOK_ID, LOOK_AMT_DEFAULT, LOOK_SIZE_DEFAULT, normalizeLookId, isNativeAsciiLook, clampLookAmt, clampLookSize, defaultLookSize} from './materials/lbf-looks.mjs'
export {REALM_ASCII_RAMP, REALM_EDGE_STROKES, REALM_ASCII_GLYPHS, ASCII_MATERIAL_ROWS, REALM_PRESS_FRAGMENT, pickRealmEdgeStroke}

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
const quad = 'varying vec2 vUv;void main(){vUv=uv;gl_Position=vec4(position.xy,0.,1.);}'
export function createPost(renderer, {lean, shared}) {
  const type = THREE.HalfFloatType, target = (o = {}) => new THREE.WebGLRenderTarget(4, 4, {type, depthBuffer: false, ...o})
  const capture=createStructure(THREE,renderer)
  const scene=capture.target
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
  const look = {uWarp: {value: 0}, uHeat: {value: 0}, uHaze: {value: 0}, uSlow: {value: 0}, uFlash: {value: 0}, uCell: {value: new THREE.Vector2(8, 13)}, uSplit: {value: new THREE.Vector4(0, 0, 0, 0)}}
  const final = pass(/* glsl */`
varying vec2 vUv;uniform sampler2D tScene,tTitan,tGlow,tDepth;uniform vec4 uLens;uniform vec2 uRes,uCell;uniform float uTime,uWarp,uHeat,uHaze,uSlow,uFlash,uDomain;uniform vec3 uDomainColor;uniform vec4 uSplit;
float h(vec2 p){p=fract(p*vec2(123.34,456.21));p+=dot(p,p+45.32);return fract(p.x*p.y);}
float n2(vec2 p){vec2 i=floor(p),f=fract(p);f=f*f*(3.-2.*f);return mix(mix(h(i),h(i+vec2(1,0)),f.x),mix(h(i+vec2(0,1)),h(i+vec2(1,1)),f.x),f.y);}
${SCENE_UV}
// Keep terminal dither and relief direction stable when a driver recompiles
// its floating-point shader. The pixel grid, unlike interpolated UV, is exact.
float pixelNoise() {
  uvec2 p=uvec2(gl_FragCoord.xy);
  uint k=(p.x*1597334677u)^(p.y*3812015801u);
  k=(k^(k>>16u))*2246822519u;
  k=k^(k>>13u);
  return float(k&16777215u)*(1./16777216.);
}
float near1(vec2 p){float z=textureLod(tDepth,p,0.).r;return z>0.?1./z:0.;}
// Depth alone tells corners from edges: one over the distance is straight along any flat face, so what bends is a corner or an edge.
float relief(vec2 p){float i0=near1(p);if(i0<uLens.w)return 0.;float d=1./i0,sum=0.,turn=pixelNoise()*3.1416;
 for(int i=0;i<${lean ? 3 : 7};i++){float k=(float(i)+.6)/${lean ? 3 : 7}.,a=turn+float(i)*2.4;vec2 o=vec2(cos(a),sin(a))*clamp(uLens.z*i0*k,1.5,${lean ? 40 : 90}.)/uRes;
  float bend=((near1(p+o)+near1(p-o))*.5-i0)*d*d/(.12+k*.5);sum+=clamp(bend,-1.,1.)/(1.+max(0.,abs(bend)-1.5)*.8);}
 return sum/${lean ? 3 : 7}.*(1.-smoothstep(60.,220.,d));}
vec3 tone(vec3 x){x*=.82;return clamp((x*(2.51*x+.03))/(x*(2.43*x+.59)+.14),0.,1.);}
void main(){
 vec2 mid=vUv-.5,uv=sceneUV(vUv),asp=vec2(uRes.x/uRes.y,1.);float r=length(mid*asp);
 vec4 scSample=texture2D(tScene,uv);
 vec3 c=vec3(0.);float text=0.;
 if(uWarp>.001){for(int i=0;i<10;i++){float k=1.-uWarp*.085*float(i)*(.6+r);c+=texture2D(tScene,.5+(uv-.5)*k).rgb;}c*=.1;}
 else c=scSample.rgb;
 if(uWarp<.15){float e=relief(uv)*(1.-uWarp/.15);c*=e>0.?1./(1.+e*2.6):1.-e*.45;}
 vec4 body=texture2D(tTitan,uv);
 text=step(.4,body.a);
 c=mix(c,body.rgb,smoothstep(.02,.45,body.a));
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
 float asciiKeep=text>.5?0.:1.;
 gl_FragColor=vec4(c+(pixelNoise()-.5)/180.,asciiKeep);}`,
  {tScene: {value: scene.texture}, tTitan: {value: titans.texture}, tGlow: {value: (up[0] ?? down[0]).texture}, tDepth: {value: scene.textures[2]}, uLens, uRes, uTime, uDomain, uDomainColor, ...look})
  // The last step. Every pixel keeps its own colour; the character of its cell cuts deep into the dark and hardly marks what is lit.
  // One surface-space press for both Symbols and the 300 structural alphabets.
  // Titans, pre-printed cloth and the player's viewmodel keep their own ink.
  const glyphs = createProfiles(THREE)
  let outputWidth=4, outputHeight=4, pixelRatio=1
  const realmAsciiState = {enabled: false, cellW: 6, cellH: 9, structuralMix: 0}
  const lookState = {id: DEFAULT_LOOK_ID, amt: LOOK_AMT_DEFAULT, size: LOOK_SIZE_DEFAULT}
  // The display-space pass runs after tone mapping and before the DOM HUD.
  const retro = pass(/* glsl */`
    varying vec2 vUv;
    uniform sampler2D sourceImage;
    uniform vec2 uRes;
    uniform int mode;
    uniform float amount, gridSize;
    const float bayer[16] = float[16](0.,8.,2.,10.,12.,4.,14.,6.,3.,11.,1.,9.,15.,7.,13.,5.);
    void main() {
      vec2 grid = floor(gl_FragCoord.xy / gridSize);
      ivec2 tile = ivec2(mod(grid, 4.));
      float bias = (bayer[tile.y * 4 + tile.x] + .5) / 16.;
      vec3 raw = texture2D(sourceImage, vUv).rgb;
      vec3 color;
      if (mode == 1) {
        vec2 dx = vec2(1.25 * gridSize / uRes.x, 0.);
        vec3 phosphor = vec3(texture2D(sourceImage,vUv+dx).r,raw.g,texture2D(sourceImage,vUv-dx).b);
        float light = dot(raw,vec3(.213,.715,.072));
        color = (phosphor * vec3(.54,1.,1.) + light * vec3(.12,.38,.23)) * (1. - .28 * mod(grid.y,2.));
      } else if (mode == 2) {
        color = vec3(step(bias, dot(raw,vec3(.213,.715,.072))));
      } else {
        color = floor(clamp(raw,0.,1.) * 31. + bias) / 31.;
      }
      gl_FragColor = vec4(mix(raw, color, min(1.,amount)), 1.);
    }`, {sourceImage: {value: null}, uRes, mode: {value: 0}, amount: {value: 1}, gridSize: {value: 1}})
  const lookRunner = createMaterialLookRunner(THREE, renderer)
  const press = pass(REALM_PRESS_FRAGMENT, {
    uWarp: look.uWarp, uHeat: look.uHeat, uSplit: look.uSplit,
    tDone: {value: done.texture},
    tKeep: {value: done.texture},
    tGlow: {value: (up[0] ?? down[0]).texture},
    tInk: {value: null},
    tScene: {value: scene.texture},
    tDepth: {value: scene.depthTexture},
    ...glyphUniforms(THREE),
    features: {value: scene.textures[2]},
    coordinates: {value: scene.textures[3]},
    uLens,
    uRes,
    uInk: {value: new THREE.Vector2()},
    ...pressDefaults(THREE),
    uStroke: {value: null},
    uRealmAscii: {value: 0},
    uTime,
  })
  let combined
  function releasePress() {
    glyphs.dispose()
    press.uniforms.msdf.value=null
    combined?.dispose()
    combined=null
  }
  function preparePress(camera,g) {
    if (!realmAsciiState.enabled || lookState.id !== 'ascii') {
      if (combined) releasePress()
      return
    }
    if (realmAsciiState.structuralMix === 0) {
      if (combined) releasePress()
      if (press.uniforms.uFineSymbols.value) {
        press.uniforms.surfaces.value=g.textures[1]
        glyphs.bindInk(press.uniforms,camera)
      }
      syncRealmAtlas(THREE, press.uniforms,
        Math.max(4, Math.round(realmAsciiState.cellW * pixelRatio)),
        Math.max(6, Math.round(realmAsciiState.cellH * pixelRatio)))
      return
    }
    combined ??= pass(REALM_PRESS_FRAGMENT,{
      ...press.uniforms,...glyphUniforms(THREE),
      uStructuralMix: {value:1},
      cloudSemantics: {value:false}, cloudMap: {value:null},
    }, {defines: {STRUCTURAL_ASCII: 1}})
    const u=combined.uniforms
    glyphs.bind(u,camera,g,realmAsciiState.cellW/6)
    u.uStructuralMix.value=realmAsciiState.structuralMix
  }
  function print(source,into,cloudMap) {
    if (retro.uniforms.mode.value) {
      retro.uniforms.sourceImage.value = source
      draw(retro, into)
      return
    }
    if (!isNativeAsciiLook(lookState.id)) {
      lookRunner.render({id: lookState.id, srcTexture: source, width: done.width, height: done.height,
        amt: lookState.amt, size: lookState.size, into})
      return
    }
    if (combined) {
      combined.uniforms.cloudSemantics.value = Boolean(cloudMap)
      combined.uniforms.cloudMap.value = cloudMap
    }
    press.uniforms.tDone.value = source
    draw(combined ?? press, into)
  }
  const mesh = new THREE.Mesh(new THREE.PlaneGeometry(2, 2), final), flat = new THREE.Scene(), eye = new THREE.Camera()
  mesh.frustumCulled = false
  flat.add(mesh)
  function draw(material, into) { mesh.material = material; renderer.setRenderTarget(into); renderer.render(flat, eye) }
  const clear = new THREE.Color(0, 0, 0)
  function sizeTargets(w,h) {
    if(uRes.value.x===w && uRes.value.y===h) return
    uRes.value.set(w,h)
    done.setSize(w,h)
    scene.setSize(w,h)
    titans.setSize(Math.ceil(w/2),Math.ceil(h/2))
    down.forEach((t,i)=>t.setSize(Math.max(2,w >> i+1),Math.max(2,h >> i+1)))
    up.forEach((t,i)=>t.setSize(Math.max(2,w >> i+1),Math.max(2,h >> i+1)))
  }
  return {
    look,glyphs,depth:scene.depthTexture,size:uRes,
    get structureTarget(){return scene},
    prepareScene:capture.prepare,
    setLook({id, amt, size} = {}) {
      const prevId = lookState.id
      if (id !== undefined) {
        const style = worldStyle(id)
        retro.uniforms.mode.value = style?.uniforms.filter ?? 0
        lookState.id = retro.uniforms.mode.value ? id : normalizeLookId(style?.lookId ?? id)
        if (!retro.uniforms.mode.value && !isNativeAsciiLook(lookState.id)) lookRunner.prepare(lookState.id)
      }
      if (amt !== undefined) lookState.amt = clampLookAmt(amt)
      if (size !== undefined) lookState.size = clampLookSize(size)
      else if (lookState.id !== prevId) lookState.size = defaultLookSize(lookState.id)
      retro.uniforms.amount.value = lookState.amt
      retro.uniforms.gridSize.value = lookState.size
      return {...lookState}
    },
    getLook() { return {...lookState} },
    setRealmAscii({enabled, shadowTint, fogColor, atmosFog, depthNear, depthFar, blackThreshold, contrast, colorQuantize, cellWidth, cellHeight, structuralMix, fineSymbols} = {}) {
      if (typeof fineSymbols === 'boolean') press.uniforms.uFineSymbols.value = fineSymbols
      if (Number.isFinite(structuralMix)) realmAsciiState.structuralMix = Math.min(1, Math.max(0, structuralMix))
      if (enabled !== undefined) {
        realmAsciiState.enabled = Boolean(enabled)
        press.uniforms.uRealmAscii.value = realmAsciiState.enabled ? 1 : 0
      }
      if (combined && !realmAsciiState.enabled) releasePress()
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
    },
    getRealmAscii() {
      return {
        enabled: realmAsciiState.enabled,
        fineSymbols: press.uniforms.uFineSymbols.value,
        structuralMix: realmAsciiState.structuralMix,
        structuralActive: !!combined && realmAsciiState.structuralMix>0,
        surfaceProjection: !!combined,
        cellWidth: realmAsciiState.cellW,
        cellHeight: realmAsciiState.cellH,
        blackThreshold: press.uniforms.uBlackThreshold.value,
        contrast: press.uniforms.uContrast.value,
        colorQuantize: press.uniforms.uColorQuantize.value,
        shadowTint: '#' + press.uniforms.uShadowTint.value.getHexString(),
      }
    },
    resize(w, h, ratio) {
      pixelRatio=ratio
      outputWidth=w
      outputHeight=h
      sizeTargets(w,h)
      look.uCell.value.set(Math.round((lean ? 7 : 6.5) * ratio), Math.round((lean ? 11 : 10.5) * ratio))
      const cw = Math.max(5, Math.round((lean ? 4.2 : 5.5) * ratio)), ch = Math.max(8, Math.round((lean ? 6.5 : 8.5) * ratio)), cell = press.uniforms.uInk.value
      if (cell.x !== cw || cell.y !== ch) { const sheet = inkSheet(cw, ch); press.uniforms.tInk.value?.dispose(); press.uniforms.tInk.value = sheet.texture; press.uniforms.uStroke.value = sheet.strokes; cell.set(cw, ch) }
    },
    render(world, monsters, camera, into = null, viewmodel = null, effects = null) {
      const frame=effects?.prepareFrame?.(camera,world,into?.width ?? outputWidth,into?.height ?? outputHeight)
      try {
        sizeTargets(frame?.width ?? outputWidth,frame?.height ?? outputHeight)
        const snap = lookState.amt && worldStyle(lookState.id)?.uniforms.snap
        if (snap) capture.snap.value.set(snap / lookState.size, snap * done.height / done.width / lookState.size)
        else capture.snap.value.set(0, 0)
        renderer.setClearColor(clear,1)
        const g=capture.capture(world,camera,done.width,done.height)
        if(viewmodel?.visible && viewmodel.scene && viewmodel.camera) {
          capture.capture(viewmodel.scene,viewmodel.camera,done.width,done.height,{viewmodel:true})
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
        draw(final, done)
        preparePress(camera,g)
        if (effects?.active && effects.apply({
          world,camera,color:done.texture,print,structure:g,frame,
          depth:g.textures[2],width:done.width,height:done.height,into
        })) renderer.setRenderTarget(into)
        else print(done.texture,into,null)
      } finally {
        frame?.restore()
      }
    },
    dispose() {
      releasePress()
      capture.dispose()
      lookRunner.dispose()
      press.uniforms.tInk.value?.dispose()
      press.uniforms.tRealmAtlas.value?.dispose()
      for(const t of [titans,done,...down,...up]) t.dispose()
      for(const m of [bright,spread,final,press,retro]) m.dispose()
      mesh.geometry.dispose()
    },
  }
}
