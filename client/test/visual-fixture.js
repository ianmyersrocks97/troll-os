import * as T from 'spatial-three'
import {materials} from '../../scaffold/interface/genesis/arena/ascii/semantic.mjs'
import {createSuite} from '../src/world/suite/index.js'

const renderer = new T.WebGLRenderer({preserveDrawingBuffer:true, antialias:false, alpha:false})
document.body.style.margin = 0
document.body.append(renderer.domElement)
const width = 864, height = 540
renderer.setSize(width,height)
const gl = renderer.getContext()
const info = gl.getExtension('WEBGL_debug_renderer_info')
const scene = new T.Scene(), camera = new T.PerspectiveCamera(52,width/height,.08,160)
camera.position.set(0,1.8,8)
camera.lookAt(0,1.95,0)
scene.background = new T.Color('#6598cb')
const light = new T.DirectionalLight('#ffedcb',2.35)
light.position.set(-4,7,4)
scene.add(light,new T.HemisphereLight('#e5f5ff','#756353',1.6))
const box = new T.BoxGeometry()
function add(name,x,y,z,w,h,d,color) {
  const m = new T.Mesh(box,new T.MeshStandardMaterial({color}))
  m.name = name
  m.scale.set(w,h,d)
  m.position.set(x,y,z)
  scene.add(m)
  return m
}
add('turf',0,-.06,0,50,.12,46,'#62974e')
const brick = add('red brick',-2.75,1.38,0,2.9,2.76,1.95,'#be5e45')
add('slate roof',-2.75,2.9,0,3.27,.35,2.25,'#435575').rotation.z=.15
add('wooden door',-2.9,.92,1.02,.91,1.84,.18,'#7f4b3c')
add('Pop-Up Book Tab Hinge',.3,1.25,.32,1.05,2.5,.8,'#55ddec')
const special = add('brick',2.2,1.05,0,1.8,2.1,.88,'#fff1ed')
const map = new T.DataTexture(new Uint8Array([255,0,156,255,0,213,211,255,0,213,211,255,255,0,156,255]),2,2)
map.needsUpdate=true
map.wrapS=map.wrapT=T.RepeatWrapping
map.repeat.set(5,5)
special.material.map = map
const tower = add('dungeon brick',4,1.6,-3,1.42,3.2,.95,'#847468')
const instances = new T.InstancedMesh(box.clone(),new T.MeshBasicMaterial({color:'#dfbe7f'}),3)
instances.geometry.setAttribute('aKind',new T.InstancedBufferAttribute(new Float32Array([1,6,8]),1))
for(let i=0;i<3;i++) instances.setMatrixAt(i,new T.Matrix4().makeTranslation(i-1,0.5,4))
scene.add(instances)
const original = brick.material
const suite = createSuite({THREE:T,renderer,scene,camera,depthRange:15,lean:location.hash==='#lean'})
const pixels = new Uint8Array(width*height*4), read = new Uint16Array(4)
const half=T.DataUtils.fromHalfFloat
let worldDraws=0
brick.onBeforeRender=()=>{worldDraws++}
const digest = data => {
  let h = 2166136261
  for (let i=0;i<data.length;i++) h = Math.imul(h^data[i],16777619)
  return (h>>>0).toString(16)
}
function surface(x,y,z) {
  const p = new T.Vector3(x,y,z).project(camera)
  const at=i=>{renderer.readRenderTargetPixels(suite.effects.structureTarget,
    Math.floor((p.x+1)*width/2),Math.floor((p.y+1)*height/2),1,1,read,undefined,i)
    return Array.from(read,half)}
  const normal=at(1),features=at(2)
  return [normal[3],features[1],features[0],Math.hypot(...normal.slice(0,3))]
}
function capture(settings={},dt=.016) {
  suite.configure(settings)
  suite.update(dt)
  worldDraws=0
  suite.render()
  gl.readPixels(0,0,width,height,gl.RGBA,gl.UNSIGNED_BYTE,pixels)
  const colors = new Set()
  let bright=0
  for(let i=0;i<pixels.length;i+=4) {
    if(pixels[i]>200) bright++
    if(colors.size<2048) colors.add(pixels[i]*65536+pixels[i+1]*256+pixels[i+2])
  }
  let ids=null
  if(suite.enabled.ascii) ids = [[-1.78,1.3,1],[.3,1.9,.72],[2,1.05,.44],[4,2.94,-2.53],
    [-1,.5,4.5],[0,.5,4.5],[1,.5,4.5]].map(p=>surface(...p))
  return {hash:digest(pixels),worldDraws,colors:colors.size,bright,ids,glError:gl.getError(),frame:suite.state.impactFrame,
    restored:brick.material===original && scene.background.isColor && renderer.getRenderTarget()===null}
}
globalThis.check = {suite,capture,renderer,scene,camera,gl,model:info?gl.getParameter(info.UNMASKED_RENDERER_WEBGL):gl.getParameter(gl.RENDERER)}

// All cells share a constant light color. Geometry and table rows drive the
// motif. Relighting selects a different weight without moving the cells.
function catalogProbe(){
  const catalogScene=new T.Scene(), ortho=new T.OrthographicCamera(0,20,15,0,.05,10)
  ortho.position.z=3
  const face=new T.PlaneGeometry(1,1),paint=new T.MeshBasicMaterial({color:0xfcfcfc})
  const grid=createSuite({THREE:T,scene:catalogScene,camera:ortho,renderer})
  const target=new T.WebGLRenderTarget(960,720)
  const tiles=[]
  for(let i=0;i<300;i++) {
    const item=new T.Mesh(face,paint)
    tiles.push(item)
    item.name=materials[i].name
    item.position.set(i%20+.5,Math.floor(i/20)+.5,0)
    item.userData.semanticUV=i%2===1
    catalogScene.add(item)
  }
  grid.configure({ascii:true,cell:8,structuralMix:1})
  const fields=()=>new Uint8Array(960*720*4)
  const data=new Uint16Array(960*720*4),coords=new Uint16Array(data.length)
  const before=fields(),after=fields(),retiled=fields(),locked=fields(),relit=fields()
  const readOutput=to=>{grid.render(target);renderer.readRenderTargetPixels(target,0,0,960,720,to)}
  readOutput(before)
  const coverage=fields(), grayCoverage=fields()
  grid.configure({debug:8})
  readOutput(coverage)
  grid.configure({debug:5})
  readOutput(locked)
  const g=grid.effects.structureTarget
  renderer.readRenderTargetPixels(g,0,0,960,720,data,undefined,1)
  renderer.readRenderTargetPixels(g,0,0,960,720,coords,undefined,3)
  const failures=[],blank=[],wrongUV=[]
  for(let i=0;i<300;i++) {
    const x=48*(i%20),y=48*Math.floor(i/20),offset=4*((y+24)*960+x+24)
    if(half(data[offset+3])!==i) failures.push(i+1)
    if(Math.abs(half(coords[offset])-.51)>.012 || Math.abs(half(coords[offset+1])-.51)>.012) wrongUV.push(i+1)
    let strokes=0
    for(let py=y;py<y+48;py++) for(let px=x;px<x+48;px++)
      strokes+=Number(coverage[(py*960+px)*4]>80)
    if(strokes===0) blank.push(i+1)
  }
  // A tiny patch of plaster, snow or a wide plank can legitimately be empty.
  // Exercise every glyph set again over a larger surface with gaps disabled.
  const sparse=blank.splice(0)
  for(const tile of tiles) tile.userData.semanticUV=true
  const uv=face.attributes.uv, original=uv.array.slice()
  for(let i=0;i<uv.count;i++) uv.setXY(i,uv.getX(i)*6+.13,uv.getY(i)*6+.25)
  uv.needsUpdate=true
  for(let row=0;row<300;row++) grid.configure({glyphOverride:{row,density:1}})
  grid.configure({debug:8})
  const large=fields()
  readOutput(large)
  for(let i=0;i<300;i++) {
    const x=48*(i%20),y=48*Math.floor(i/20)
    let strokes=0
    for(let py=y;py<y+48;py++) for(let px=x;px<x+48;px++) strokes+=Number(large[(py*960+px)*4]>80)
    if(strokes===0) blank.push(i+1)
  }
  uv.array.set(original)
  uv.needsUpdate=true
  tiles.forEach((tile,i)=>tile.userData.semanticUV=i%2===1)
  grid.configure({resetGlyph:'all'})
  // No legacy alpha marks on these meshes. A native cell still needs the
  // matched alphabet when it sits next to a structural one.
  const native=fields(), halfMix=fields(), stone=fields()
  // Isolate the projected six-family endpoint. Exactly zero switches to the screen grid.
  grid.configure({structuralMix:Number.EPSILON})
  readOutput(native)
  for(const tile of tiles) tile.userData.semanticId=1
  readOutput(stone)
  for(const tile of tiles) delete tile.userData.semanticId
  grid.configure({structuralMix:.5})
  readOutput(halfMix)
  // At a transition, each real octave may independently choose a different
  // character. Outside transitions both endpoints must remain recognizable.
  const familyChanges=[0,0,0,0,0,0]
  let fromNative=0,fromPattern=0,blended=0
  for(let y=0;y<720;y++) for(let x=0;x<960;x++) {
    const row=Math.floor(y/48)*20+Math.floor(x/48), p=(y*960+x)*4
    if(native[p]!==stone[p]) familyChanges[materials[row].family]++
    if(native[p]===coverage[p])continue
    if(halfMix[p]===native[p])fromNative++
    else if(halfMix[p]===coverage[p])fromPattern++
    else blended++
  }
  grid.configure({structuralMix:1,debug:0})
  paint.color.set(0x727272)
  readOutput(after)
  grid.configure({debug:5})
  readOutput(relit)
  grid.configure({debug:8})
  readOutput(grayCoverage)
  for(let k=0;k<uv.count;k++) uv.setXY(k,uv.getX(k)*2.1+.168,uv.getY(k)+.43)
  uv.needsUpdate=true
  readOutput(retiled)
  let weightChanges=0,recolored=0,shiftedUV=0,shiftedWorld=0
  for(let p=0;p<960*720;p++){
    const ink=coverage[p*4]>80,darker=grayCoverage[p*4]>80
    if(coverage[p*4]!==grayCoverage[p*4]) weightChanges++
    if(ink&&before[p*4]!==after[p*4]) recolored++
    if(darker!==(retiled[p*4]>80)) {
      if(Math.floor(p%960/48)%2) shiftedUV++
      else shiftedWorld++
    }
  }
  const disposeListeners=()=>paint._listeners?.dispose?.length ?? 0
  const listeners=[disposeListeners()]
  paint.dispose()
  listeners.push(disposeListeners())
  readOutput(retiled)
  listeners.push(disposeListeners())
  grid.dispose()
  listeners.push(disposeListeners())
  paint.dispose()
  face.dispose()
  target.dispose()
  const drift=[0,0,0,0],maxDrift=[0,0,0,0]
  for(let p=0;p<locked.length;p++){
    const e=Math.abs(locked[p]-relit[p])
    if(e)drift[p%4]++
    maxDrift[p%4]=Math.max(maxDrift[p%4],e)
  }
  return {listeners,drift,maxDrift,failures,blank,sparse,wrongUV,weightChanges,recolored,shiftedUV,shiftedWorld,
    projectionStable:digest(locked)===digest(relit),fromNative,fromPattern,blended,familyChanges,glError:gl.getError()}
}
globalThis.check.catalogProbe=catalogProbe

// Verify the physical projection against CPU ray intersections on tilted meshes.
// Use odd camera offsets to avoid a result that only works at the view center.
function projectionProbe() {
  const width=768,height=480, target=new T.WebGLRenderTarget(width,height)
  const scene=new T.Scene(), cam=new T.PerspectiveCamera(53,width/height,.1,900)
  const face=new T.PlaneGeometry(18,14)
  const mesh=new T.Mesh(face,new T.MeshBasicMaterial({color:0xfcd997}))
  mesh.userData.semanticId=6
  scene.add(mesh)
  const kit=createSuite({THREE:T,renderer,scene,camera:cam,lean:location.hash==='#lean'})
  const frame=new Uint8Array(width*height*4), ray=new T.Raycaster()
  function read() {
    kit.render(target)
    renderer.readRenderTargetPixels(target,0,0,width,height,frame)
  }
  kit.configure({mode:'ascii',debug:5,structuralMix:1,cell:8})
  let tests=0,maxError=0,uvTests=0
  const pair=new T.Vector2()
  const differences=(a,b)=>Math.abs((a-b)-Math.round(a-b))
  function compare(authored) {
    mesh.userData.semanticUV=authored
    read()
    for(let y=15;y<height;y+=51) for(let x=23;x<width;x+=63) {
      pair.set(2*(x+.5)/width-1,2*(y+.5)/height-1)
      ray.setFromCamera(pair,cam)
      const hit=ray.intersectObject(mesh,false)[0]
      if(!hit) continue
      const p=hit.point, n=hit.normal.transformDirection(mesh.matrixWorld)
      const [u,v]=authored ? [hit.uv.x,hit.uv.y] :
        Math.abs(n.y)>Math.max(Math.abs(n.z),Math.abs(n.x)) ? [p.x,-Math.sign(n.y)*p.z] :
        Math.abs(n.x)>Math.abs(n.z) ? [-Math.sign(n.x)*p.z,p.y] : [Math.sign(n.z)*p.x,p.y]
      const at=(y*width+x)*4
      maxError=Math.max(maxError,differences(u,frame[at]/255),differences(v,frame[at+1]/255))
      tests++
      if(authored)uvTests++
    }
  }
  for(const [i,rot] of [[0,[.22,.51,.25]],[1,[-1.03,.18,.18]],[2,[.11,1.02,.1]]]) {
    mesh.rotation.set(...rot)
    cam.position.set(.7-i*.43,.85,.95*i+6)
    cam.lookAt(.2,-.1,0)
    compare(false)
    compare(true)
  }
  mesh.rotation.set(0,0,0)
  mesh.userData.semanticUV=false
  mesh.scale.set(60,60,60)
  kit.configure({debug:8})
  const distance=[], profile=materials[5]
  for(const z of [2,5,10,12,14,16,18,21,22,24,32,64,128,256]) {
    cam.position.set(0,0,z)
    cam.lookAt(0,0,0)
    read()
    const at=(height/2*width+width/2)*4
    const expectedFootprint=2*z/(cam.projectionMatrix.elements[5]*height)
    const sizeX=profile.glyphScale*profile.glyphAspect[0], sizeY=profile.glyphScale*profile.glyphAspect[1]
    const expected=Math.log2(expectedFootprint*Math.max(7/sizeX,8.5/sizeY))
    let ink=0
    for(let p=0;p<frame.length;p+=4) if(frame[p]>90) ink++
    distance.push({z,lod:frame[at+1]*16/255-8,expected,ink})
  }
  cam.position.set(0,0,9)
  read()
  const normal=digest(frame)
  kit.configure({glyphOverride:{row:4,scale:.1,density:0}})
  read()
  const neighbor=digest(frame)
  kit.configure({glyphOverride:{row:5,scale:.72,density:1}})
  read()
  const edited=digest(frame)
  kit.configure({glyphOverride:{row:5,density:0}})
  read()
  const solidDensity=frame[(height/2*width+width/2)*4+2]/255
  const sparse=materials.findIndex(m=>m.density<.92)
  mesh.userData.semanticId=sparse+1
  kit.configure({glyphOverride:{row:sparse,density:0}})
  read()
  let leakedInk=0
  for(let i=0;i<frame.length;i+=4) if(frame[i]>0) leakedInk++
  mesh.userData.semanticId=6
  kit.configure({resetGlyph:'all'})
  read()
  const restored=digest(frame)

  // Record the literal stroke chosen for each edge, including the half
  // of the quads whose implicit derivatives reach across a depth jump.
  kit.configure({debug:10})
  mesh.scale.set(.18,.18,1)
  mesh.position.set(.04,.08,0)
  const strokes=[]
  for(const angle of [0,Math.PI/4]){
    mesh.rotation.z=angle
    read()
    const histogram={},ink={}
    let interior=0,misdirected=0,compared=0
    const pixel=2*cam.position.z/(cam.projectionMatrix.elements[5]*height)
    const ca=Math.cos(angle), sa=Math.sin(angle)
    for(let y=0;y<height;y++) for(let x=0;x<width;x++){
      const at=4*(x+y*width), code=frame[at]
      if(!code)continue
      histogram[code]=(histogram[code]||0)+1
      const u=(x+.5-width/2)*pixel-mesh.position.x,v=(y+.5-height/2)*pixel-mesh.position.y
      const toSide=Math.abs(Math.abs(ca*u+sa*v)-9*mesh.scale.x)
      const toTop=Math.abs(Math.abs(ca*v-sa*u)-7*mesh.scale.y)
      if(Math.abs(toSide-toTop)>pixel*3){
        const want=toSide<toTop ? (angle?92:124) : (angle?47:45)
        compared++
        if(code!==want)misdirected++
      }
      if(frame[at+1]>60)ink[code]=(ink[code]||0)+1
      if(Math.abs(x-width/2)<30 && Math.abs(y-height/2)<30)interior++
    }
    strokes.push({histogram,ink,interior,misdirected,compared})
  }
  kit.dispose()
  target.dispose()
  face.dispose()
  mesh.material.dispose()
  return {tests,uvTests,maxError,distance,strokes,normal,neighbor,edited,solidDensity,leakedInk,restored,glError:gl.getError()}
}
globalThis.check.projectionProbe=projectionProbe

function hybridProbe() {
  // Sample a large brick face. Every assignment must update on the next
  // frame even when the camera, light and material instances stay unchanged.
  const view=new T.Scene(), cam=new T.PerspectiveCamera(58,1.5,.1,80)
  cam.position.z=6
  const surface=new T.Mesh(new T.PlaneGeometry(20,20),new T.MeshBasicMaterial({color:0x906535}))
  surface.userData.semanticId=6
  view.add(surface)
  const target=new T.WebGLRenderTarget(720,480)
  const kit=createSuite({THREE:T,renderer,scene:view,camera:cam})
  kit.configure({mode:'hybrid',debug:9})
  const read=new Uint8Array(4)
  function pixel() {
    kit.render(target)
    renderer.readRenderTargetPixels(target,360,240,1,1,read)
    return [...read].slice(0,3)
  }
  const layers={}
  for(const layer of ['auto','ascii','paper','pixel','standard']) {
    kit.configure({hybridLayer:{row:5,layer}})
    layers[layer]=pixel()
  }
  surface.userData.visualLayer='paper'
  layers.object=pixel()
  surface.userData.skipEffects=true
  layers.skip=pixel()
  const g=kit.effects.structureTarget, colors=new Uint16Array(4)
  surface.visible=false
  pixel()
  renderer.readRenderTargetPixels(g,360,240,1,1,colors,undefined,2)
  kit.dispose()
  target.dispose()
  surface.material.dispose()
  surface.geometry.dispose()
  return {layers,cleared:[...colors],glError:gl.getError()}
}
globalThis.check.hybridProbe=hybridProbe
