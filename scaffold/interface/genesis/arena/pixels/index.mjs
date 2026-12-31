import {materials} from '../ascii/semantic.mjs'
import {pixelGrid, snapProjection, snapShadow, stepWind} from './frame.mjs'
import {fullscreen, resolveShader, presentShader} from './shaders.mjs'
import {paletteTexture, pixelPalette32, pixelPalette64} from './palette.mjs'

export {pixelPalette32, pixelPalette64}

const clamp = (x,min,max) => Math.min(max,Math.max(min,x))
const shadows = renderer => renderer.shadowMap
const EYE = [-.14,.56,-.83]
const PALETTES = Object.freeze({32:pixelPalette32, 64:pixelPalette64})

function integerTexture(T, data, width) {
  const tex = new T.DataTexture(data,width,1,T.RGBAIntegerFormat,T.UnsignedByteType)
  tex.internalFormat = 'RGBA8UI'
  tex.needsUpdate = true
  return tex
}

function catalogInfo(T) {
  const data = new Uint8Array(512*4)
  for (let i=0;i<512;i++) {
    const m = materials[i]
    data[i*4] = Math.round(clamp(m?.featureStrength ?? m?.pixel?.featureStrength ?? .5,0,1)*255)
    data[i*4+1] = m?.family === 1 ? 1 : m?.family === 2 ? 2 : 0
  }
  return integerTexture(T,data,512)
}

export function createPixels(T,renderer,{lean=false,sun=EYE}={}) {
  const u = value => ({value})
  const options = {
    pixelArt:false, hybrid:false, pixelHeight:270,
    supersample:2, texels:24, celBands:3, dither:0, pixelPalette:'off',
    featureStrength:.85, waterStrength:1, shadeStrength:.84, snap:true,
    snapDistance:8, orthoSnap:true, pixelPanOffset:false, pixelDebug:0,
    lineDarken:.55, angleZScale:.8, creaseBrighten:1.25,
    cloudShadowStrength:.18, cloudShadowSpeed:.65
  }
  const uniforms = {
    source:u(null), surfaceInfo:u(null), depthInfo:u(null), materialInfo:u(null),
    paletteLut:u(null), resolved:u(null), protectMask:u(null), foregroundDepth:u(null), sourceSize:u(new T.Vector2()),
    logicalSize:u(new T.Vector2()), outputOrigin:u(new T.Vector2()), sourceOrigin:u(new T.Vector2()),
    _PixelPanOffset:u(new T.Vector2()),
    projection:u(new T.Matrix4()), cameraWorld:u(new T.Matrix4()), cameraView:u(new T.Matrix4()),
    lens:u(new T.Vector4()), planes:u(new T.Vector2()), sun:u(new T.Vector3(...sun).normalize()),
    texels:u(options.texels), clockStep:u(0), clockTime:u(0), strength:u(options.featureStrength),
    waterStrength:u(options.waterStrength), shadeStrength:u(options.shadeStrength), dither:u(options.dither),
    lineDarken:u(options.lineDarken), angleZScale:u(options.angleZScale), creaseBrighten:u(options.creaseBrighten),
    cloudShadowStrength:u(options.cloudShadowStrength), cloudShadowSpeed:u(options.cloudShadowSpeed),
    bands:u(options.celBands), debug:u(0), scale:u(1),
    hasMask:u(false), encoded:u(false), ortho:u(false), hasPalette:u(false),
    reversed:u(false), hasForeground:u(false), keepCoverage:u(false), preserveAlpha:u(false)
  }
  const viewport = new T.Vector4(), drawingBuffer = new T.Vector2()
  const screen = new T.Scene(), triangle = new T.BufferGeometry(), camera = new T.Camera()
  triangle.setAttribute('position',new T.Float32BufferAttribute([-1,-1,0,3,-1,0,-1,3,0],3))
  const mesh = new T.Mesh(triangle)
  mesh.material.dispose()
  mesh.frustumCulled = false
  screen.add(mesh)
  const atlases = new Map(), materialsBySS = new Map()
  let clockTime=0, disposed=false, palette=null, low=null, catalog=null, present=null
  let paletteColors=null
  const makeMaterial = (name,shader,defines) => new T.ShaderMaterial({
    name, defines, vertexShader:fullscreen, fragmentShader:shader, glslVersion:T.GLSL3,
    uniforms, blending:T.NoBlending, toneMapped:false, depthWrite:false, depthTest:false
  })
  const releaseAtlases = () => {
    for (const a of atlases.values()) {
      a.map?.dispose()
      a.mapPass?.dispose()
    }
    atlases.clear()
  }
  function release() {
    low?.dispose(); low=null
    palette?.dispose(); palette=null
    catalog?.dispose(); catalog=null
    uniforms.resolved.value = uniforms.paletteLut.value = uniforms.materialInfo.value = null
    uniforms.source.value = uniforms.surfaceInfo.value = uniforms.depthInfo.value = null
    uniforms.protectMask.value = uniforms.foregroundDepth.value = null
    releaseAtlases()
  }
  const active = () => !disposed && (options.pixelArt || options.hybrid)
  function setPalette(value) {
    const choice = value === null || value === false ? 'off' : value
    const colors = PALETTES[choice] ?? choice
    if (colors !== 'off' && (!Array.isArray(colors) || ![32,64].includes(colors.length) ||
      colors.some(c => typeof c !== 'string' || !/^#[0-9a-f]{6}$/i.test(c)))) return false
    if (colors === 'off' && paletteColors === null || Array.isArray(colors) &&
      paletteColors && colors.length === paletteColors.length && colors.every((c,i)=>c===paletteColors[i])) return true
    palette?.dispose()
    palette = null
    paletteColors = colors === 'off' ? null : [...colors]
    options.pixelPalette = Array.isArray(choice) ? 'custom' : String(choice)
    return true
  }
  function configure(changes) {
    const wasActive = active()
    for (const key of ['pixelArt','hybrid','snap','orthoSnap','pixelPanOffset'])
      if (typeof changes[key] === 'boolean') options[key] = changes[key]
    if (Array.isArray(changes.pixelPanOffset) && changes.pixelPanOffset.length===2 &&
        changes.pixelPanOffset.every(Number.isFinite)) options.pixelPanOffset=[...changes.pixelPanOffset]
    if ('3dPixelArt' in changes && typeof changes['3dPixelArt'] === 'boolean') options.pixelArt=changes['3dPixelArt']
    if (typeof changes.hybridMask === 'boolean') options.hybrid=changes.hybridMask
    if (changes.pixelMode === 'off' || changes.pixelMode === 'pixel' || changes.pixelMode === 'hybrid') {
      options.pixelArt = changes.pixelMode === 'pixel'
      options.hybrid = changes.pixelMode === 'hybrid'
    }
    if ([270,360].includes(changes.pixelHeight)) options.pixelHeight=changes.pixelHeight
    if ([2,4].includes(changes.supersample)) options.supersample=changes.supersample
    if ([3,4].includes(changes.celBands)) options.celBands=changes.celBands
    if (Object.hasOwn(changes,'pixelPalette')) setPalette(changes.pixelPalette)
    if (typeof changes.dither === 'boolean') options.dither=Number(changes.dither)
    for (const [key,min,max] of [['texels',16,32],['dither',0,1],['featureStrength',0,1],
      ['waterStrength',0,1],['shadeStrength',0,1],['snapDistance',.5,128],['pixelDebug',0,7],
      ['lineDarken',0,1],['angleZScale',0,4],['creaseBrighten',1,2],
      ['cloudShadowStrength',0,.7],['cloudShadowSpeed',0,8]]) {
      if (Number.isFinite(changes[key])) options[key]=clamp(changes[key],min,max)
    }
    if (Array.isArray(changes.sun) && changes.sun.length===3 && changes.sun.every(Number.isFinite) && Math.hypot(...changes.sun)>.001)
      uniforms.sun.value.set(...changes.sun).normalize()
    if (wasActive && !active()) release()
  }
  function prepare(cam,scene,outputWidth,outputHeight) {
    if (!active()) return null
    if (!Number.isFinite(outputWidth) || !Number.isFinite(outputHeight)) {
      renderer.getDrawingBufferSize(drawingBuffer)
      outputWidth=drawingBuffer.x
      outputHeight=drawingBuffer.y
    }
    outputWidth=Math.max(1,Math.floor(outputWidth))
    outputHeight=Math.max(1,Math.floor(outputHeight))
    const grid = pixelGrid(outputWidth,outputHeight,options.pixelHeight)
    const factor = grid.baseWidth*options.supersample>renderer.capabilities.maxTextureSize ||
      grid.baseHeight*options.supersample>renderer.capabilities.maxTextureSize ? 2 : options.supersample
    const saved = [], wasShadowDirty = shadows(renderer).needsUpdate
    let restored = false
    const orthographic = Boolean(cam.isOrthographicCamera)
    const snap = options.snap && (!orthographic || options.orthoSnap)
    const matrices = snapProjection(T,cam,outputWidth,outputHeight,grid,options.snapDistance,snap)
    function restore() {
      if (restored) return
      restored=true
      for (let i=saved.length-1;i>=0;i--) saved[i]()
      matrices.restore()
      shadows(renderer).needsUpdate=wasShadowDirty
    }
    try {
      const seen = new Set()
      scene?.traverseVisible(o=>{
        stepWind(o,saved)
        if (o.isDirectionalLight && options.snap) {
          seen.add(o)
          snapShadow(o,atlases,shadows(renderer),saved)
        }
      })
      for (const [light,atlas] of atlases) {
        if (seen.has(light)) continue
        atlas.map?.dispose(); atlas.mapPass?.dispose()
        atlases.delete(light)
      }
      return {...grid,...matrices,restore,outputWidth,outputHeight,
        near:cam.near,far:cam.far,ortho:orthographic,
        width:grid.baseWidth*factor,height:grid.baseHeight*factor,factor}
    } catch(error) {
      restore()
      throw error
    }
  }
  function draw(material,target) {
    mesh.material=material
    renderer.setRenderTarget(target)
    renderer.render(screen,camera)
  }
  function scoped(run) {
    const target = renderer.getRenderTarget(), face = renderer.getActiveCubeFace(), mip = renderer.getActiveMipmapLevel()
    const auto = renderer.autoClear
    renderer.getViewport(viewport)
    try {
      renderer.autoClear = false
      return run()
    } finally {
      renderer.autoClear = auto
      renderer.setRenderTarget(target,face,mip)
    }
  }
  function resolve({
    frame,structure,source=structure?.textures?.[0],target=null,
    encoded=false,mask=null,inFront=null,keepCoverage=false,preserveAlpha=false
  }) {
    if (!active() || !frame || !source || structure?.textures?.length!==4) return false
    const [, surfaces, depths] = structure.textures
    if (surfaces.type!==T.HalfFloatType || depths.type!==T.HalfFloatType) return false
    const dimensions = source.image
    if (dimensions?.width!==frame.width || dimensions?.height!==frame.height ||
        structure.width!==frame.width || structure.height!==frame.height) return false
    return scoped(()=>{
      const ur = uniforms
      catalog ??= catalogInfo(T)
      if (paletteColors && !palette) palette=paletteTexture(T,paletteColors)
      ur.materialInfo.value=catalog
      ur.paletteLut.value=palette
      ur.hasPalette.value=Boolean(palette)
      ur.source.value=source
      ur.surfaceInfo.value=surfaces
      ur.depthInfo.value=depths
      ur.sourceSize.value.set(frame.width,frame.height)
      ur.logicalSize.value.set(frame.baseWidth,frame.baseHeight)
      ur.sourceOrigin.value.set(frame.offsetX,frame.offsetY)
      ur.projection.value.copy(frame.projection)
      ur.cameraWorld.value.copy(frame.cameraWorld)
      ur.cameraView.value.copy(frame.cameraView)
      const p = frame.projection.elements
      ur.lens.value.set(1/p[0],1/p[5],p[frame.ortho?12:8],p[frame.ortho?13:9])
      ur.planes.value.set(frame.near,frame.far)
      ur.ortho.value=frame.ortho
      ur.encoded.value=encoded
      ur.reversed.value=Boolean(renderer.capabilities.reversedDepthBuffer)
      ur.texels.value=options.texels
      ur.clockStep.value=Math.floor(clockTime*8)/8
      ur.clockTime.value=clockTime
      ur.strength.value=options.featureStrength
      ur.waterStrength.value=options.waterStrength
      ur.shadeStrength.value=options.shadeStrength
      ur.dither.value=options.dither
      ur.lineDarken.value=options.lineDarken
      ur.angleZScale.value=options.angleZScale
      ur.creaseBrighten.value=options.creaseBrighten
      ur.cloudShadowStrength.value=options.cloudShadowStrength
      ur.cloudShadowSpeed.value=options.cloudShadowSpeed
      ur.bands.value=options.celBands
      ur.debug.value=Math.round(options.pixelDebug)
      let resolveMaterial = materialsBySS.get(frame.factor)
      if (!resolveMaterial) {
        resolveMaterial=makeMaterial('Dominant world texel',resolveShader,{SS:frame.factor,MOBILE:lean?1:0})
        materialsBySS.set(frame.factor,resolveMaterial)
      }
      low ??= new T.WebGLRenderTarget(1,1,{
        minFilter:T.NearestFilter,magFilter:T.NearestFilter,depthBuffer:false,stencilBuffer:false
      })
      low.texture.name='Resolved square pixels'
      low.setSize(frame.baseWidth,frame.baseHeight)
      draw(resolveMaterial,low)
      ur.resolved.value=low.texture
      ur.protectMask.value=mask
      ur.hasMask.value=Boolean(mask)
      ur.foregroundDepth.value=inFront
      ur.hasForeground.value=Boolean(inFront)
      ur.scale.value=frame.scale
      const pan = ur._PixelPanOffset.value, offset = options.pixelPanOffset
      if (Array.isArray(offset)) pan.set(Math.round(offset[0]),Math.round(offset[1]))
      else if (offset && frame.ortho) pan.set(Math.round(frame.shift.x*frame.baseWidth*frame.scale*.5),
        Math.round(frame.shift.y*frame.baseHeight*frame.scale*.5))
      else pan.set(0,0)
      ur.keepCoverage.value=keepCoverage
      ur.preserveAlpha.value=preserveAlpha
      // The target viewport is expressed in physical pixels. For the default
      // framebuffer only, Three exposes the host viewport in CSS units.
      const actual = target?.viewport ?? viewport
      const ratio = target ? 1 : renderer.getPixelRatio()
      ur.outputOrigin.value.set(Math.floor(actual.x*ratio),Math.floor(actual.y*ratio))
      present ??= makeMaterial('Integer pixel art presentation',presentShader,{})
      draw(present,target)
      return true
    })
  }
  return {
    configure, setPalette, prepare, resolve, release,
    tick(dt) {
      if (Number.isFinite(dt) && dt>0) clockTime=(clockTime+dt)%4096
    },
    get active() { return active() },
    get status() {
      const offset = options.pixelPanOffset
      return {...options,pixelPanOffset:Array.isArray(offset) ? [...offset] : offset}
    },
    get resolvedTarget() { return low },
    dispose() {
      if (disposed) return
      disposed=true
      release()
      for (const material of materialsBySS.values()) material.dispose()
      materialsBySS.clear()
      present?.dispose()
      triangle.dispose()
    }
  }
}
