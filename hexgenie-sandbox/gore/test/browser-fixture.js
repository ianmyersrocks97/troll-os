import * as T from 'three'
import {EffectComposer} from 'three/addons/postprocessing/EffectComposer.js'
import {RenderPass} from 'three/addons/postprocessing/RenderPass.js'
import {makeDummy} from '../src/fixtures/Dummy.ts'

const width=960,height=540
const renderer=new T.WebGLRenderer({antialias:false,preserveDrawingBuffer:true})
renderer.setPixelRatio(1)
renderer.setSize(width,height)
renderer.outputColorSpace=T.SRGBColorSpace
document.body.style.margin='0'
document.body.append(renderer.domElement)
const gl=renderer.getContext()
const rendererInfo=gl.getExtension('WEBGL_debug_renderer_info')
const scene=new T.Scene()
scene.background=new T.Color('#252e42')
const camera=new T.PerspectiveCamera(48,width/height,.05,110)
camera.position.set(2.7,2.22,5.7)
camera.lookAt(0,1.1,0)
camera.updateMatrixWorld()
const point=new T.DirectionalLight('#ffdbbf',3.3)
point.position.set(3,8,4)
scene.add(point,new T.HemisphereLight('#d6e7ff','#3b152d',1.6))
const floor=new T.Mesh(new T.PlaneGeometry(40,40).rotateX(-Math.PI/2),new T.MeshStandardMaterial({color:'#606068',roughness:.84}))
scene.add(floor)
const composer=new EffectComposer(renderer)
composer.addPass(new RenderPass(scene,camera))
renderer.initRenderTarget(composer.renderTarget1)
renderer.initRenderTarget(composer.renderTarget2)
const read=new Uint8Array(width*height*4)
const sent=[], failures=[], policy=[]
addEventListener('securitypolicyviolation',e=>policy.push(e.violatedDirective+' '+e.blockedURI))
let gore
let steadyFT=[]
function memory() { return {...renderer.info.memory} }
function draw(){ composer.render(1/60) }
function sample(){
  gl.readPixels(0,0,width,height,gl.RGBA,gl.UNSIGNED_BYTE,read)
  let hash=2166136261, red=0
  for(let i=0;i<read.length;i+=4) {
    hash=Math.imul(hash^read[i],16777619)
    hash=Math.imul(hash^read[i+1],16777619)
    hash=Math.imul(hash^read[i+2],16777619)
    if(read[i]>read[i+1]+30 && read[i]>read[i+2]+17) red++
  }
  return {hash:(hash>>>0).toString(16),red}
}
function floorPixel(){
  const pixel=new Uint8Array(4)
  gl.readPixels(50,22,1,1,gl.RGBA,gl.UNSIGNED_BYTE,pixel)
  return [...pixel]
}
function frames(n,{benchmark=false}={}) {
  for(let i=0;i<n;i++) {
    const start=performance.now()
    gore?.update(1/60)
    draw()
    if(benchmark) { gl.finish(); steadyFT.push(performance.now()-start) }
  }
}
const tissuePoint=[0,1.16,0], tissueNormal=[1,0,0]
const before={bundle:typeof globalThis.TrollOSGore,globalThree:typeof globalThis.THREE}
let lensPoint
frames(2)
const baseline=memory()

async function activate() {
  const started=performance.now()
  const script=document.createElement('script')
  script.src='./troll-gore.iife.js'
  await new Promise((resolve,reject)=>{
    script.onload=resolve
    script.onerror=()=>reject(new Error('Could not load the offline Gore asset'))
    document.body.append(script)
  })
  gore=await globalThis.TrollOSGore.createGoreSystem({
    THREE:T,renderer,scene,camera,composer,
    sendEvent:e=>sent.push(e),onError:e=>failures.push(e.message),
    floorSize:16,quality:'lean',maxPieces:60,fragmentTTL:1.15
  })
  return {before,after:{bundle:typeof globalThis.TrollOSGore,globalThree:typeof globalThis.THREE},
    loadedMs:performance.now()-started,webgl:gl instanceof WebGL2RenderingContext,baseline,sceneObjects:scene.children.length,policy}
}
function gibs(prepared=true) {
  gore.clear()
  frames(2)
  const impacts=[], counts=[], prepareMs=[], impactFrameMs=[], impactPhases=[]
  const before=gore.stats
  let previous, firstReadyMs
  for(let i=0;i<10;i++) {
    const setup=performance.now()
    let dummy
    if(prepared) dummy=gore.spawnDummy()
    else {
      previous?.dispose()
      const model=makeDummy(T,scene,[0,0,0])
      dummy=gore.register({mesh:model.mesh,limbs:model.limbs})
      previous={dispose(){dummy.unregister();model.dispose()}}
    }
    prepareMs.push(performance.now()-setup)
    if(i===0) frames(1)
    gl.finish()
    if(i===0) firstReadyMs=performance.now()-setup
    const start=performance.now()
    const result=gore.trigger({type:'gib',target:dummy.id,position:tissuePoint,normal:tissueNormal,force:19,gibCount:12})
    impacts.push(performance.now()-start)
    counts.push(result.pieces)
    const physics=performance.now()
    gore.update(1/60)
    const gpuDraw=performance.now()
    draw()
    const wait=performance.now()
    gl.finish()
    const done=performance.now()
    impactPhases.push({updateMs:gpuDraw-physics,drawMs:wait-gpuDraw,gpuWaitMs:done-wait})
    impactFrameMs.push(performance.now()-start)
    frames(1)
  }
  frames(3)
  const peak={...gore.stats,memory:memory()}
  steadyFT=[]
  frames(45,{benchmark:true})
  const sorted=steadyFT.slice().sort((a,b)=>a-b)
  const steady={meanMs:steadyFT.reduce((a,b)=>a+b)/steadyFT.length,p95Ms:sorted[Math.ceil(sorted.length*.95)-1]}
  frames(38)
  const expired=gore.stats
  const finalFrame=sample()
  previous?.dispose()
  return {counts,impacts,prepareMs,firstReadyMs,impactFrameMs,impactPhases,peak,steady,expired,finalFrame,
    preparedGibs:expired.preparedGibs-before.preparedGibs,liveGibs:expired.liveGibs-before.liveGibs,
    glError:gl.getError(),failures,policy}
}
const baselineGibs=()=>gibs(false)
function pressAndCut() {
  gore.clear()
  draw()
  const clean=floorPixel()
  let dummy=gore.spawnDummy()
  draw()
  const beforeSimulation=floorPixel()
  frames(2)
  const carved=gore.carve({target:dummy.id,position:[.03,1.19,.275],normal:[0,0,1],radius:.21,force:10})
  const woundedGroups=dummy.mesh.geometry.groups.length
  frames(3)
  gore.clear()
  dummy=gore.spawnDummy()
  const ret=gore.trigger({type:'slice',target:dummy.id,position:tissuePoint,normal:tissueNormal,force:11})
  frames(3)
  return {carved,woundedGroups,slicePieces:ret.pieces,clean,beforeSimulation,glError:gl.getError(),failures,policy}
}
function floorInk(stamp) {
  const image=gore.floorTexture
  if(!image) return {mass:0,hash:null}
  const geom=new T.PlaneGeometry(2,2)
  const shader=new T.ShaderMaterial({
    uniforms:{map:{value:image}},
    vertexShader:'varying vec2 p;void main(){p=uv;gl_Position=vec4(position,1.);}',
    fragmentShader:'varying vec2 p;uniform sampler2D map;void main(){gl_FragColor=vec4(texture2D(map,p).rgb,1.);}',
    depthTest:false,depthWrite:false,toneMapped:false
  })
  const draw=new T.Scene()
  const quad=new T.Mesh(geom,shader)
  quad.frustumCulled=false
  draw.add(quad)
  const dst=new T.WebGLRenderTarget(96,96,{depthBuffer:false})
  renderer.setRenderTarget(dst)
  renderer.render(draw,new T.Camera())
  const data=new Uint8Array(96*96*4)
  renderer.readRenderTargetPixels(dst,0,0,96,96,data)
  renderer.setRenderTarget(null)
  geom.dispose();shader.dispose();dst.dispose()
  let mass=0,hash=2166136261
  for(let i=0;i<data.length;i+=4) { mass+=data[i];hash=Math.imul(hash^data[i],16777619) }
  return {mass,hash:(hash>>>0).toString(16),stamp}
}
function drag() {
  gore.clear()
  const dummy=gore.spawnDummy()
  gore.setHands([{id:'pinch',pinching:true,position:[-.6,1.16,.025]}])
  frames(3)
  const grabbed=gore.stats.grabbed
  gore.setHands([{id:'pinch',pinching:true,position:[-1.65,1.32,.14]}])
  frames(4)
  const tear=sent.filter(e=>e.type==='tear').at(-1)
  const beforeInk=floorInk('before')
  for(let i=0;i<29;i++) {
    gore.setHands([{id:'pinch',pinching:true,position:[-1.4+i*.067,.26,.47+i*.031]}])
    frames(1)
  }
  gore.setHands([])
  const afterInk=floorInk('after')
  const released=gore.stats.grabbed
  return {dummy:dummy.id,grabbed,released,tear,beforeInk,afterInk,glError:gl.getError(),failures,policy}
}
function bridge(event) {
  gore.clear()
  gore.spawnDummy()
  const idleTicks=600
  for(let i=0;i<idleTicks;i++) gore.update(1/60)
  draw()
  const before=sample(), outward=sent.length
  lensPoint=new T.Vector3(...JSON.parse(event).position).project(camera)
  const accepted=gore.receive(event)
  frames(1)
  const after=sample()
  const lens=lensClusters()
  return {accepted,before,after,lens,idleSeconds:idleTicks/60,echoCount:sent.length-outward,
    glError:gl.getError(),failures,policy}
}
function lensClusters() {
  const cx=Math.round((lensPoint.x+1)*width*.5),cy=Math.round((lensPoint.y+1)*height*.5)
  const left=cx-124, bottom=cy-65, w=249,h=126
  const mask=new Uint8Array(w*h), todo=[]
  let wetEdge=0
  for(let y=1;y<h-1;y++) for(let x=1;x<w-1;x++) {
    const i=4*(left+x+(bottom+y)*width)
    if(read[i]>read[i+1]+24 && read[i]>read[i+2]+14) {
      mask[x+y*w]=1
      if(Math.abs(read[i]-read[i+4])>10 || Math.abs(read[i]-read[i+4*width])>10) wetEdge++
    }
  }
  const clusters=[]
  for(let start=0;start<mask.length;start++) {
    if(!mask[start]) continue
    let count=0
    mask[start]=0
    todo.push(start)
    while(todo.length) {
      const p=todo.pop()
      count++
      for(const k of [p-1,p+1,p-w,p+w]) if(mask[k]) { mask[k]=0;todo.push(k) }
    }
    if(count>=4) clusters.push(count)
  }
  return {clusters:clusters.sort((a,b)=>b-a),wetEdge}
}
function lensRunoff() {
  frames(19)
  const screen=sample()
  return {screen,lens:lensClusters(),glError:gl.getError(),failures,policy}
}
function teardown() {
  gore.clear()
  frames(2)
  const clear={memory:memory(),stats:gore.stats}
  gore.dispose()
  frames(2)
  return {clear,after:memory(),baseline,glError:gl.getError(),failures,policy}
}
globalThis.GoreCheck={activate,baselineGibs,gibs,pressAndCut,drag,bridge,lensRunoff,teardown,
  model:rendererInfo?gl.getParameter(rendererInfo.UNMASKED_RENDERER_WEBGL):gl.getParameter(gl.RENDERER)}
