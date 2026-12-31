import {screenVertex, paper, windowGlow, ascii, hybrid, impact, realistic, dof} from './shaders.js'
import {createClouds, cloudCompose} from './clouds.js'
import {createStructure} from '../../../../scaffold/interface/genesis/arena/ascii/structure.mjs'
import {createProfiles, glyphUniforms} from '../../../../scaffold/interface/genesis/arena/ascii/profiles.mjs'
import {createPixels} from '../../../../scaffold/interface/genesis/arena/pixels/index.mjs'
import {pressDefaults, syncRealmAtlas} from '../../../../scaffold/interface/genesis/arena/ascii/sheet.mjs'

export const palettes = Object.freeze({
  parchment: ['#242534','#745051','#bd754b','#efba71','#fff2cc'],
  eclipse: ['#1a0f33','#43235c','#923556','#e65453','#ffd1a6'],
  fjord: ['#121d38','#204066','#367789','#87baa6','#f9edc5']
})
const clamp = (n,min,max) => Math.max(min,Math.min(max,n))

export const RenderMode=Object.freeze({
  STANDARD:'standard',ASCII_MULTISCALE:'ascii',PIXEL_ART_3D:'pixel',
  RIPPED_PAPER:'paper',HYBRID_MASK:'hybrid',AAA_REALISTIC:'realistic'
})
export function modeChanges(change,current='standard') {
  // Old callers can request a look with a boolean, but never stack looks.
  // Normalize old names here so an alias cannot secretly turn the pixel
  // camera, shadow or wind adjustments on behind another mode.
  const {pixelMode,hybridMask,'3dPixelArt':pixel3d,aaaRealistic,...request}=change
  let mode=request.mode
  if(!Object.values(RenderMode).includes(mode)) {
    if(pixelMode==='off')mode='standard'
    else if(change.realistic || aaaRealistic)mode='realistic'
    else if(pixelMode==='hybrid' || change.hybrid || hybridMask)mode='hybrid'
    else if(pixelMode==='pixel' || change.pixelArt || pixel3d)mode='pixel'
    else if(change.paper)mode='paper'
    else if(change.ascii)mode='ascii'
    else if(change[current==='pixel'?'pixelArt':current]===false ||
      current==='pixel' && pixel3d===false || current==='hybrid' && hybridMask===false ||
      current==='realistic' && aaaRealistic===false) mode='standard'
    else mode=current
  }
  return {...request,mode,ascii:mode==='ascii',paper:mode==='paper',pixelArt:mode==='pixel',hybrid:mode==='hybrid',realistic:mode==='realistic'}
}

export function createEffects(T,renderer,{lean=false,depthRange=34,sun=[-.14,.32,-.93],glyphs=null}={}) {
  const profiles = glyphs ?? createProfiles(T)
  const pixels = createPixels(T,renderer,{lean,sun})
  const v = value => ({value})
  const options = {paper:false,ascii:false,clouds:false,impact:false,pixelArt:false,hybrid:false,realistic:false}
  const uniforms = {
    ...pressDefaults(T), ...glyphUniforms(T), uStructuralMix:v(0),
    warmLight:v(null), asciiLayer:v(null),paperLayer:v(null),pixelLayer:v(null),crop:v(new T.Vector4()),
    keepColor:v(null),hasMarks:v(false),
    source:v(null), resolution:v(new T.Vector2()), clockTime:v(0), encodeColor:v(false),
    debugMode:v(0), ortho:v(false), nearPlane:v(.1), farPlane:v(700),
    rayScale:v(new T.Vector4()), viewUp:v(new T.Vector3()), cloudSemantics:v(false),
    skyStrips:v(true), paperShadow:v(.68), moonlight:v(false),
    zBuffer:v(null),
    depthRange:v(depthRange), bands:v(6), fiber:v(3.5),
    palette:v(Array.from({length:5},()=>new T.Vector3())),
    cloudSize:v(new T.Vector2()), cloudMap:v(null),shafts:v(null),depthFade:v(4),
    sunDirection:v(new T.Vector3(...sun).normalize()),sunUV:v(new T.Vector2()),sunVisible:v(0),
    sunViewDir:v(new T.Vector3(...sun).normalize()), cameraWorldPos:v(new T.Vector3()),
    invViewProj:v(new T.Matrix4()), prevViewProj:v(new T.Matrix4()), hasPrevMatrix:v(false),
    aaaShadows:v(.85), aaaReflections:v(.78), aaaAtmosphere:v(.75), motionBlur:v(.55), aaaNight:v(0),
    dofStrength:v(0), dofFocus:v(10), dofRange:v(12), dofResolvedFocus:v(10),
    impactFrame:v(0), focus:v(new T.Vector2(.5,.5)),threshold:v(.48),crimson:v(false)
  }
  let dofAutoFocus = true, dofUserTouched = false, liveFocusTarget = 10, motionBlurBase = .55, reducedMotion = false
  const currViewProj = new T.Matrix4(), invWorld = new T.Matrix4(), viewRot = new T.Matrix3()
  let impactLength = 3, nextFrame = 0, current = 0, inactive = false
  let gBuffer,clouds,paletteName='parchment',mode=RenderMode.STANDARD,lastGrid=null
  const screen = new T.Scene(), projection = new T.Camera(), triangle = new T.BufferGeometry()
  triangle.setAttribute('position', new T.Float32BufferAttribute([-1,-1,0, 3,-1,0, -1,3,0],3))
  const fs = new T.Mesh(triangle,null)
  fs.frustumCulled = false
  screen.add(fs)
  const passes = new Map(), chain = new Map()
  const pass = (name,fragmentShader,defines={}) => new T.ShaderMaterial({
    name, vertexShader:screenVertex, fragmentShader, glslVersion:T.GLSL3, defines,
    uniforms, blending:T.NoBlending, toneMapped:false, depthWrite:false, depthTest:false
  })
  const shaders = {clouds:cloudCompose,windowGlow,paper,ascii,hybrid,impact,realistic,dof}
  function draw(material,target) {
    fs.material = material
    renderer.setRenderTarget(target)
    renderer.render(screen,projection)
  }
  function setPalette(name) {
    const colors = typeof name==='string' ? palettes[name] : name
    if (!Array.isArray(colors) || colors.length!==5 || colors.some(c=>typeof c !== 'string' || !/^#[\da-f]{6}$/i.test(c))) return false
    colors.forEach((c,i) => {
      const rgb = Number.parseInt(c.slice(1),16)
      uniforms.palette.value[i].set(rgb>>16,(rgb>>8)&255,rgb&255).multiplyScalar(1/255)
    })
    paletteName = typeof name==='string' ? name : 'custom'
    return true
  }
  setPalette('parchment')
  const target = (w,h,depth=false) => new T.WebGLRenderTarget(w,h,{
    depthBuffer:depth, ...(depth ? {depthTexture:new T.DepthTexture(w,h,T.UnsignedIntType)} : {})
  })
  function buffer(name,w,h) {
    let t=chain.get(name)
    if(!t) chain.set(name,t=target(w,h))
    else t.setSize(w,h)
    return t
  }
  function releaseStage(name) {
    const t = chain.get(name)
    if (!t) return
    if (uniforms.source.value === t.texture) uniforms.source.value = null
    chain.delete(name)
    t.dispose()
  }
  function releaseClouds() {
    clouds?.dispose()
    clouds = uniforms.cloudMap.value = uniforms.shafts.value = null
  }
  // Detach r187's per-resource listeners with the old context. Keeping a
  // wrapper across restore makes the next toggle delete stale GL handles.
  function loseContext() {
    releaseClouds()
    uniforms.hasPrevMatrix.value = false
    for (const name of [...chain.keys()]) {
      releaseStage(name)
      if (uniforms[name]) uniforms[name].value = null
    }
    pixels.release()
    gBuffer?.dispose()
    gBuffer = uniforms.surfaces.value = uniforms.coordinates.value = uniforms.features.value = null
  }
  renderer.domElement?.addEventListener?.('webglcontextlost', loseContext)
  const hasDof = () => uniforms.dofStrength.value > .004
  function trimStages(print) {
    // The host may supply a final print even in standard mode. Keep capacity
    // for enabled impact frames so a hit never reallocates an idle target.
    const passes = Number(options.clouds) + Number(print || mode !== RenderMode.STANDARD) + Number(hasDof()) + Number(options.impact)
    if (passes < 2) releaseStage('stage0')
    if (passes < 3) releaseStage('stage1')
  }
  function releaseUnused() {
    trimStages(uniforms.hasMarks.value)
    if(!options.impact) nextFrame=current=0
    if(!options.realistic) uniforms.hasPrevMatrix.value=false
    if(!options.ascii && !options.hybrid) {
      uniforms.tRealmAtlas.value?.dispose()
      uniforms.tRealmAtlas.value=null
    }
    if(!options.ascii && !options.hybrid && !glyphs) {
      profiles.dispose()
      uniforms.typeCases.value=uniforms.msdf.value=uniforms.patterns.value=uniforms.profiles.value=null
    }
    if(!options.clouds) releaseClouds()
    if(!options.ascii && !options.paper && !options.realistic && !hasDof() && !pixels.active && !options.clouds) {
      gBuffer?.dispose()
      gBuffer=uniforms.surfaces.value=uniforms.coordinates.value=uniforms.features.value=null
    }
    if(!pixels.active) lastGrid=null
    const anyActive = Object.values(options).some(Boolean) || hasDof()
    if(!anyActive) {
      uniforms.zBuffer.value=uniforms.source.value=uniforms.keepColor.value=null
    }
    for(const [name,t] of chain) {
      if(!anyActive || (!options.hybrid && name.endsWith('Layer')) ||
         (name==='warmLight' && !options.ascii && !options.hybrid)) {
        t.dispose()
        chain.delete(name)
        if(uniforms[name]) uniforms[name].value=null
      }
    }
  }
  function configure(change) {
    const prevMode = mode
    const changes=modeChanges(change,mode)
    mode=changes.mode
    let release=false
    for(const k of Object.keys(options)) if(typeof changes[k]==='boolean') {
      if(options[k] && !changes[k]) release=true
      options[k]=changes[k]
    }
    if (mode !== prevMode) {
      if (mode === RenderMode.AAA_REALISTIC && !dofUserTouched && !Number.isFinite(changes.dofStrength)) {
        uniforms.dofStrength.value = .35
      } else if (prevMode === RenderMode.AAA_REALISTIC && !dofUserTouched && !Number.isFinite(changes.dofStrength)) {
        uniforms.dofStrength.value = 0
        release = true
      }
      if (mode !== RenderMode.AAA_REALISTIC) uniforms.hasPrevMatrix.value = false
    }
    profiles.configure(changes)
    pixels.configure(changes)
    for(const [key,a,b] of [['aaaShadows',0,1],['aaaReflections',0,1],['aaaAtmosphere',0,1],['aaaNight',0,1],['dofFocus',1.2,80],['dofRange',1.5,45]]) {
      if(Number.isFinite(changes[key])) uniforms[key].value = clamp(changes[key],a,b)
    }
    if(Number.isFinite(changes.motionBlur)) {
      motionBlurBase = clamp(changes.motionBlur,0,1)
      uniforms.motionBlur.value = reducedMotion ? 0 : motionBlurBase
    }
    if(Number.isFinite(changes.dofStrength)) {
      const prevDof = hasDof()
      uniforms.dofStrength.value = clamp(changes.dofStrength,0,1)
      dofUserTouched = true
      if(prevDof && !hasDof()) release = true
    }
    if(typeof changes.dofAutoFocus==='boolean') dofAutoFocus = changes.dofAutoFocus
    if(typeof changes.reducedMotion==='boolean') {
      reducedMotion = changes.reducedMotion
      uniforms.motionBlur.value = reducedMotion ? 0 : motionBlurBase
    }
    if(Number.isFinite(changes.focusDistance)) liveFocusTarget = clamp(changes.focusDistance,1.2,85)
    if(release) releaseUnused()
    if(changes.palette) setPalette(changes.palette)
    if(typeof changes.skyStrips==='boolean') uniforms.skyStrips.value=changes.skyStrips
    if(typeof changes.moonlight==='boolean') uniforms.moonlight.value=changes.moonlight
    for(const [key,a,b] of [['fiber',2,5],['depthRange',1,2500],['threshold',.05,.95],['depthFade',.05,32],['paperShadow',0,1]]) {
      if(Number.isFinite(changes[key])) uniforms[key].value = clamp(changes[key],a,b)
    }
    if(Number.isFinite(changes.bands)) uniforms.bands.value = Math.round(clamp(changes.bands,5,8))
    if(typeof changes.fineSymbols==='boolean') uniforms.uFineSymbols.value=changes.fineSymbols
    if(Number.isFinite(changes.structuralMix)) uniforms.uStructuralMix.value = clamp(changes.structuralMix,0,1)
    if(Number.isFinite(changes.cell)) {
      const size = Math.round(clamp(changes.cell,5,32))
      if(size!==uniforms.uAsciiCell.value.x) {
        uniforms.tRealmAtlas.value?.dispose()
        uniforms.tRealmAtlas.value=null
        uniforms.uAsciiCell.value.set(size,Math.round(1.5*size))
      }
    }
    if(Number.isFinite(changes.frames)) impactLength = Math.round(clamp(changes.frames,2,4))
    if(changes.accent) uniforms.crimson.value = changes.accent==='crimson'
    if(Number.isInteger(changes.debug)) uniforms.debugMode.value = clamp(changes.debug,0,12)
    if(Array.isArray(changes.sun) && changes.sun.length===3 && changes.sun.every(Number.isFinite) && Math.hypot(...changes.sun)>.001)
      uniforms.sunDirection.value.set(...changes.sun).normalize()
  }
  function trigger(uv={x:.5,y:.5}) {
    if(inactive || !options.impact || !Number.isFinite(uv.x) || !Number.isFinite(uv.y)) return false
    uniforms.focus.value.set(clamp(uv.x,0,1),clamp(uv.y,0,1))
    nextFrame = 1
    return true
  }
  const active = () => !inactive && (options.clouds || mode!==RenderMode.STANDARD || hasDof() || nextFrame>0)
  const savedViewport = new T.Vector4(), savedScissor = new T.Vector4()
  function scoped(fn) {
    const target = renderer.getRenderTarget(), auto = renderer.autoClear
    const scissor = renderer.getScissorTest()
    renderer.getViewport(savedViewport)
    renderer.getScissor(savedScissor)
    try {
      renderer.autoClear = false
      if(scissor) renderer.setScissorTest(false)
      return fn()
    } finally {
      renderer.autoClear = auto
      renderer.setRenderTarget(target)
      if(!target) {
        renderer.setViewport(savedViewport)
        renderer.setScissor(savedScissor)
        renderer.setScissorTest(scissor)
      }
    }
  }

  function prepareFrame(camera,scene,width,height) {
    const frame=pixels.prepare(camera,scene,width,height)
    if(frame) {
      const {baseWidth,baseHeight,scale,factor}=frame
      lastGrid={baseWidth,baseHeight,scale,factor}
    }
    return frame
  }
  // A single geometry pass feeds all techniques. Hybrid samples three
  // independent candidates, keeping a single copy of the original lighting.
  function composite(scene,camera,source,depth,w,h,encoded,into,print,structure,frame,inFront) {
    const u = uniforms
    u.resolution.value.set(w,h)
    u.nearPlane.value = camera.near
    u.farPlane.value = camera.far
    u.ortho.value = !!camera.isOrthographicCamera
    const p = camera.projectionMatrix.elements, m = camera.matrixWorld.elements
    u.rayScale.value.set(1/p[0],1/p[5],p[8],p[9])
    u.viewUp.value.set(m[1],m[5],m[9])
    u.cameraWorldPos.value.set(m[12],m[13],m[14])
    if (options.realistic) {
      invWorld.copy(camera.matrixWorld).invert()
      viewRot.setFromMatrix4(invWorld)
      u.sunViewDir.value.copy(u.sunDirection.value).applyMatrix3(viewRot).normalize()
      currViewProj.multiplyMatrices(camera.projectionMatrix, invWorld)
      u.invViewProj.value.copy(currViewProj).invert()
      u.motionBlur.value = reducedMotion ? 0 : motionBlurBase
    }
    const desiredFocus = dofAutoFocus ? liveFocusTarget : u.dofFocus.value
    u.dofResolvedFocus.value += (desiredFocus - u.dofResolvedFocus.value) * .22
    u.cloudSemantics.value = options.clouds
    u.source.value = source
    u.encodeColor.value = !encoded
    u.zBuffer.value = depth
    u.keepColor.value=source
    u.crop.value.set(1,1,0,0)
    if (u.hasMarks.value !== Boolean(print)) trimStages(Boolean(print))
    u.hasMarks.value=Boolean(print)
    const portablePress = !print && (options.ascii || options.hybrid)
    const outW = frame?.outputWidth ?? w, outH = frame?.outputHeight ?? h
    const g=structure
    if(g) {
      u.surfaces.value=g.textures[1]
      u.coordinates.value=g.textures[3]
      u.features.value=u.zBuffer.value=g.textures[2]
    } else if(mode!==RenderMode.STANDARD) throw Error('A material look needs the lit scene MRT')
    const projected=u.uStructuralMix.value>0
    if(portablePress && !projected) {
      syncRealmAtlas(T,u,u.uAsciiCell.value.x,u.uAsciiCell.value.y)
      if(u.uFineSymbols.value) profiles.bindInk(u,camera)
    }
    if((portablePress && projected) || options.hybrid) profiles.bind(u,camera,g,u.uAsciiCell.value.x/8)
    if(portablePress && !projected && u.uFineSymbols.value) {
      // Native hosts supply their existing bloom. The village gathers
      // only the visible luminous panes, once at one sixth resolution.
      const t=buffer('warmLight',Math.ceil(w/6),Math.ceil(h/6))
      renderPass('windowGlow',t)
      u.warmLight.value=t.texture
    }
    if(options.clouds) {
      clouds ??= createClouds(T,renderer,lean,uniforms,pass)
      clouds.render(camera,w,h,draw)
    }
    current=nextFrame
    u.impactFrame.value=current
    function renderPass(name,out) {
      if(name==='print') print(u.source.value,out,options.clouds ? u.cloudMap.value : null)
      else if(name==='pixel') {
        if(!pixels.resolve({frame,source:u.source.value,depth,structure:g,target:out,
          encoded:!u.encodeColor.value,inFront,keepCoverage:!!print})) throw Error('Pixel source and geometry dimensions disagree')
      } else {
        const surface=name==='ascii' && projected
        const key=surface?'surfaceAscii':name
        if(!passes.has(key)) passes.set(key,pass(key,shaders[name],surface?{STRUCTURAL_ASCII:1}:{}))
        draw(passes.get(key),out)
      }
    }
    const list=[]
    if(options.clouds) list.push('clouds')
    // Exactly one style resolve. Hybrid alone reads multiple candidates.
    switch(mode) {
      case RenderMode.ASCII_MULTISCALE: list.push(print?'print':'ascii');break
      case RenderMode.RIPPED_PAPER: list.push('paper');break
      case RenderMode.PIXEL_ART_3D: list.push('pixel');break
      case RenderMode.HYBRID_MASK: list.push('hybrid');break
      case RenderMode.AAA_REALISTIC: list.push('realistic');break
      default: if(print) list.push('print')
    }
    if(hasDof()) list.push('dof')
    if(current) list.push('impact')
    for(let i=0;i<list.length;i++) {
      const k=list[i], last=i===list.length-1
      if(k==='pixel' || k==='hybrid' || k==='impact') u.resolution.value.set(outW,outH)
      if(k==='pixel' || k==='hybrid') {
        const paddedW=frame.baseWidth*frame.scale, paddedH=frame.baseHeight*frame.scale
        u.crop.value.set(outW/paddedW,outH/paddedH,frame.offsetX/paddedW,frame.offsetY/paddedH)
      }
      if(k==='hybrid') {
        // All three outputs sample the same exposure and unmodified source.
        u.resolution.value.set(w,h)
        const candidate=(name,kind,width=w,height=h)=>{
          const t=buffer(name,width,height)
          renderPass(kind,t)
          u[name].value=t.texture
        }
        candidate('asciiLayer',print?'print':'ascii')
        candidate('paperLayer','paper')
        candidate('pixelLayer','pixel',outW,outH)
        u.resolution.value.set(outW,outH)
      }
      const dim=u.resolution.value
      const out=last ? into : buffer('stage'+(i%2),dim.x,dim.y)
      renderPass(k,out)
      if(!last) { u.source.value=out.texture; u.encodeColor.value=false }
    }
    if(options.realistic) {
      u.prevViewProj.value.copy(currViewProj)
      u.hasPrevMatrix.value = true
    }
    if(nextFrame) nextFrame = current<impactLength ? current+1 : 0
    return list.length>0
  }
  const size=new T.Vector2()
  return {
    configure,trigger,setPalette,prepareFrame,
    setFrameHints({focusDistance, isNight, reduced} = {}) {
      if (Number.isFinite(focusDistance)) liveFocusTarget = clamp(focusDistance, 1.2, 85)
      if (typeof isNight === 'boolean') uniforms.aaaNight.value = isNight ? 1 : 0
      if (typeof reduced === 'boolean') {
        reducedMotion = reduced
        uniforms.motionBlur.value = reducedMotion ? 0 : motionBlurBase
      }
    },
    get active() { return active() },
    get mode() { return mode },
    get frozen() { return nextFrame>0 },
    get structureTarget() { return gBuffer?.target },
    get status() {
      const pixel=pixels.status
      return {...options,...profiles.status,...pixel,mode,dither:!!pixel.dither,grid:lastGrid,
        impactFrame:current, frames:impactLength, palette:paletteName, bands:uniforms.bands.value,
        accent:uniforms.crimson.value?'crimson':'cyan',threshold:uniforms.threshold.value,
        skyStrips:uniforms.skyStrips.value, paperShadow:uniforms.paperShadow.value, moonlight:uniforms.moonlight.value,
        fineSymbols:uniforms.uFineSymbols.value,
        fiber:uniforms.fiber.value, cell:uniforms.uAsciiCell.value.x, structuralMix:uniforms.uStructuralMix.value,
        aaaShadows:uniforms.aaaShadows.value, aaaReflections:uniforms.aaaReflections.value,
        aaaAtmosphere:uniforms.aaaAtmosphere.value, motionBlur:motionBlurBase,
        dofStrength:uniforms.dofStrength.value, dofFocus:uniforms.dofFocus.value,
        dofRange:uniforms.dofRange.value, dofAutoFocus, dofResolvedFocus:uniforms.dofResolvedFocus.value,
        debug:uniforms.debugMode.value}
    },
    tick(dt) {
      if(!nextFrame) current = 0
      if(dt>0 && !nextFrame) {
        pixels.tick(dt)
        uniforms.clockTime.value=(uniforms.clockTime.value+dt)%3600
      }
    },
    apply({world,camera,color,depth,width,height,encoded=true,into=null,print=null,structure=null,frame=null,inFront=null}) {
      return active() && scoped(()=>composite(world,camera,color,depth,width,height,encoded,into,print,structure,frame,inFront))
    },
    render(world,camera,into=null) {
      if(!active()) return false
      return scoped(()=>{
        renderer.getDrawingBufferSize(size)
        const width=into?.width ?? size.x, height=into?.height ?? size.y
        const frame=prepareFrame(camera,world,width,height)
        try {
          const w=frame?.width ?? width, h=frame?.height ?? height
          const g=(gBuffer ??= createStructure(T,renderer)).capture(world,camera,w,h)
          return composite(world,camera,g.textures[0],g.textures[2],w,h,false,into,null,g,frame,null)
        } finally { frame?.restore() }
      })
    },
    dispose() {
      if(inactive) return
      inactive=true
      renderer.domElement?.removeEventListener?.('webglcontextlost', loseContext)
      pixels.dispose()
      for(const k of Object.keys(options)) options[k]=false
      releaseUnused()
      for(const p of passes.values()) p.dispose()
      passes.clear()
      fs.removeFromParent()
      triangle.dispose()
    }
  }
}
