import {screenVertex, paper, ascii, impact} from './shaders.js'
import {createClouds, cloudCompose} from './clouds.js'
import {createStructure} from '../../../../scaffold/interface/genesis/arena/ascii/structure.mjs'
import {catalogTextures} from '../../../../scaffold/interface/genesis/arena/ascii/semantic.mjs'
import {pressDefaults, realmAsciiSheet} from '../../../../scaffold/interface/genesis/arena/ascii/sheet.mjs'

export const palettes = Object.freeze({
  parchment: ['#242534','#745051','#bd754b','#efba71','#fff2cc'],
  eclipse: ['#1a0f33','#43235c','#923556','#e65453','#ffd1a6'],
  fjord: ['#121d38','#204066','#367789','#87baa6','#f9edc5']
})
const clamp = (n,min,max) => Math.max(min,Math.min(max,n))

export function createEffects(T,renderer,{lean=false,depthRange=34,sun=[-.14,.32,-.93]}={}) {
  const v = value => ({value})
  const options = {paper:false,ascii:false,clouds:false,impact:false}
  const uniforms = {
    ...pressDefaults(T), tRealmAtlas:v(null), uStructuralMix:v(1),
    source:v(null), resolution:v(new T.Vector2()), clockTime:v(0), encodeColor:v(false),
    debugMode:v(0), ortho:v(false), nearPlane:v(.1), farPlane:v(700),
    rayScale:v(new T.Vector4()), viewUp:v(new T.Vector3()), cloudSemantics:v(false),
    skyStrips:v(true), paperShadow:v(.68), moonlight:v(false),
    surfaces:v(null), coordinates:v(null), zBuffer:v(null), font:v(null), patterns:v(null),
    depthRange:v(depthRange), bands:v(6), fiber:v(3.5), uAsciiCell:v(new T.Vector2(8,12)),
    palette:v(Array.from({length:5},()=>new T.Vector3())),
    cloudSize:v(new T.Vector2()), cloudMap:v(null),shafts:v(null),depthFade:v(4),
    sunDirection:v(new T.Vector3(...sun).normalize()),sunUV:v(new T.Vector2()),sunVisible:v(0),
    impactFrame:v(0), focus:v(new T.Vector2(.5,.5)),threshold:v(.48),crimson:v(false)
  }
  let impactLength = 3, nextFrame = 0, current = 0, inactive = false
  let worldTarget, gBuffer, clouds, catalog, paletteName = 'parchment'
  const screen = new T.Scene(), projection = new T.Camera(), triangle = new T.BufferGeometry()
  triangle.setAttribute('position', new T.Float32BufferAttribute([-1,-1,0, 3,-1,0, -1,3,0],3))
  const fs = new T.Mesh(triangle,null)
  fs.frustumCulled = false
  screen.add(fs)
  const passes = new Map(), chain = []
  const pass = (name,fragmentShader,defines={}) => new T.ShaderMaterial({
    name, vertexShader:screenVertex, fragmentShader, glslVersion:T.GLSL3, defines,
    uniforms, blending:T.NoBlending, toneMapped:false, depthWrite:false, depthTest:false
  })
  const shaders = {clouds:cloudCompose,paper,ascii,impact}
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
  function release(which) {
    if(which==='impact') nextFrame = current = 0
    if(which==='ascii') {
      uniforms.tRealmAtlas.value?.dispose()
      uniforms.tRealmAtlas.value = null
      catalog?.dispose()
      catalog = uniforms.font.value = uniforms.patterns.value = null
    }
    if(which==='clouds') {
      clouds?.dispose()
      clouds = uniforms.cloudMap.value = uniforms.shafts.value = null
    }
    if(!options.ascii && !options.paper) {
      gBuffer?.dispose()
      gBuffer = uniforms.surfaces.value = uniforms.coordinates.value = null
    }
    if(!Object.values(options).some(Boolean)) {
      worldTarget?.dispose()
      worldTarget = null
      for(const t of chain) t.dispose()
      chain.length = 0
      uniforms.zBuffer.value = uniforms.source.value = null
    }
  }
  function configure(changes) {
    for(const key of Object.keys(options)) if(typeof changes[key]==='boolean' && options[key]!==changes[key]) {
      options[key] = changes[key]
      if(!options[key]) release(key)
    }
    if(changes.palette) setPalette(changes.palette)
    if(typeof changes.skyStrips==='boolean') uniforms.skyStrips.value=changes.skyStrips
    if(typeof changes.moonlight==='boolean') uniforms.moonlight.value=changes.moonlight
    for(const [key,a,b] of [['fiber',2,5],['depthRange',1,2500],['threshold',.05,.95],['depthFade',.05,32],['paperShadow',0,1]]) {
      if(Number.isFinite(changes[key])) uniforms[key].value = clamp(changes[key],a,b)
    }
    if(Number.isFinite(changes.bands)) uniforms.bands.value = Math.round(clamp(changes.bands,5,8))
    if(Number.isFinite(changes.structuralMix)) uniforms.uStructuralMix.value = clamp(changes.structuralMix,0,1)
    if(Number.isFinite(changes.cell)) {
      const size = Math.round(clamp(changes.cell,5,32))
      if(size !== uniforms.uAsciiCell.value.x) {
        uniforms.uAsciiCell.value.set(size,Math.round(1.5*size))
        uniforms.tRealmAtlas.value?.dispose()
        uniforms.tRealmAtlas.value = null
      }
    }
    if(Number.isFinite(changes.frames)) impactLength = Math.round(clamp(changes.frames,2,4))
    if(changes.accent) uniforms.crimson.value = changes.accent==='crimson'
    if(Number.isInteger(changes.debug)) uniforms.debugMode.value = clamp(changes.debug,0,7)
    if(Array.isArray(changes.sun) && changes.sun.length===3 && changes.sun.every(Number.isFinite) && Math.hypot(...changes.sun)>.001)
      uniforms.sunDirection.value.set(...changes.sun).normalize()
  }
  function trigger(uv={x:.5,y:.5}) {
    if(inactive || !options.impact || !Number.isFinite(uv.x) || !Number.isFinite(uv.y)) return false
    uniforms.focus.value.set(clamp(uv.x,0,1),clamp(uv.y,0,1))
    nextFrame = 1
    return true
  }
  const active = () => !inactive && (options.clouds || options.paper || options.ascii || nextFrame>0)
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
  // Host-provided print participates in the same chain. Share its structure
  // buffer with the paper and cloud passes, then apply impact frames last.
  function composite(scene,camera,source,depth,w,h,encoded,into,print,structure) {
    const u = uniforms
    u.resolution.value.set(w,h)
    u.nearPlane.value = camera.near
    u.farPlane.value = camera.far
    u.ortho.value = !!camera.isOrthographicCamera
    const p = camera.projectionMatrix.elements, m = camera.matrixWorld.elements
    u.rayScale.value.set(1/p[0],1/p[5],p[8],p[9])
    u.viewUp.value.set(m[1],m[5],m[9])
    u.cloudSemantics.value = options.clouds
    u.source.value = source
    u.encodeColor.value = !encoded
    u.zBuffer.value = depth
    const portablePress = !print && options.ascii
    if(structure || options.paper || portablePress || (options.clouds && !depth)) {
      const g = structure ?? (gBuffer ??= createStructure(T,renderer)).render(scene,camera,w,h,portablePress)
      u.surfaces.value = g.textures[0]
      u.coordinates.value = g.textures[1]
      u.zBuffer.value = g.depthTexture
    }
    if(portablePress) {
      const cell = u.uAsciiCell.value
      u.tRealmAtlas.value ??= realmAsciiSheet(T,cell.x,cell.y).texture
      catalog ??= catalogTextures(T)
      u.font.value = catalog.font
      u.patterns.value = catalog.types
    }
    if(options.clouds) {
      clouds ??= createClouds(T,renderer,lean,uniforms,pass)
      clouds.render(camera,w,h,draw)
    }
    current = nextFrame
    u.impactFrame.value = current
    const list = ['clouds','paper',print?'print':'ascii','impact']
      .filter(k=>k==='print' || (k==='impact' ? current!==0 : options[k]))
    for(let i=0;i<list.length;i++) {
      const k = list[i]
      const last = i===list.length-1
      const out = last ? into : (chain[i%2] ??= target(w,h))
      if(!last) out.setSize(w,h)
      if(k==='print') print(u.source.value,out,options.clouds ? u.cloudMap.value : null)
      else {
        if(!passes.has(k)) passes.set(k,pass(k,shaders[k]))
        draw(passes.get(k),out)
      }
      if(!last) { u.source.value = out.texture; u.encodeColor.value = false }
    }
    if(nextFrame) nextFrame = current < impactLength ? current+1 : 0
    return true
  }
  const size = new T.Vector2()
  return {
    configure,trigger,setPalette,
    get active() { return active() },
    get frozen() { return nextFrame>0 },
    get structureTarget() { return gBuffer?.target },
    get status() {
      return {...options, impactFrame:current, frames:impactLength, palette:paletteName, bands:uniforms.bands.value,
        accent:uniforms.crimson.value?'crimson':'cyan',threshold:uniforms.threshold.value,
        skyStrips:uniforms.skyStrips.value, paperShadow:uniforms.paperShadow.value, moonlight:uniforms.moonlight.value,
        fiber:uniforms.fiber.value, cell:uniforms.uAsciiCell.value.x, structuralMix:uniforms.uStructuralMix.value,
        debug:uniforms.debugMode.value}
    },
    tick(dt) {
      if(!nextFrame) current = 0
      if(dt>0 && !nextFrame) uniforms.clockTime.value = (uniforms.clockTime.value + dt)%3600
    },
    apply({world,camera,color,depth,width,height,encoded=true,into=null,print=null,structure=null}) {
      return active() && scoped(()=>composite(world,camera,color,depth,width,height,encoded,into,print,structure))
    },
    render(world,camera,into=null) {
      if(!active()) return false
      return scoped(()=>{
        renderer.getDrawingBufferSize(size)
        const w = into?.width ?? size.x, h = into?.height ?? size.y
        worldTarget ??= target(w,h,true)
        worldTarget.setSize(w,h)
        renderer.setRenderTarget(worldTarget)
        renderer.clear()
        renderer.render(world,camera)
        return composite(world,camera,worldTarget.texture,worldTarget.depthTexture,w,h,false,into)
      })
    },
    dispose() {
      if(inactive) return
      inactive = true
      for(const k of Object.keys(options)) { options[k] = false; release(k) }
      for(const p of passes.values()) p.dispose()
      passes.clear()
      fs.removeFromParent()
      triangle.dispose()
    }
  }
}
