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
const pixels = new Uint8Array(width*height*4), read = new Uint8Array(4)
const digest = data => {
  let h = 2166136261
  for (let i=0;i<data.length;i++) h = Math.imul(h^data[i],16777619)
  return (h>>>0).toString(16)
}
function surface(x,y,z) {
  const p = new T.Vector3(x,y,z).project(camera)
  renderer.readRenderTargetPixels(suite.effects.structureTarget,
    Math.floor((p.x+1)*width/2),Math.floor((p.y+1)*height/2),1,1,read)
  return Array.from(read)
}
function capture(settings={},dt=.016) {
  suite.configure(settings)
  suite.update(dt)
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
  return {hash:digest(pixels),colors:colors.size,bright,ids,glError:gl.getError(),frame:suite.state.impactFrame,
    restored:brick.material===original && scene.background.isColor && renderer.getRenderTarget()===null}
}
globalThis.check = {suite,capture,renderer,scene,camera,gl,model:info?gl.getParameter(info.UNMASKED_RENDERER_WEBGL):gl.getParameter(gl.RENDERER)}

// All cells share a constant light color. Geometry and table rows drive the
// strokes. Relighting may recolor the ink but may never replace a glyph.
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
  grid.configure({ascii:true,cell:8})
  const fields=()=>new Uint8Array(960*720*4)
  const data=fields(),coords=fields(),before=fields(),after=fields(),retiled=fields()
  const readOutput=to=>{grid.render(target);renderer.readRenderTargetPixels(target,0,0,960,720,to)}
  readOutput(before)
  const g=grid.effects.structureTarget
  renderer.readRenderTargetPixels(g,0,0,960,720,data,undefined,0)
  renderer.readRenderTargetPixels(g,0,0,960,720,coords,undefined,1)
  const failures=[],blank=[],wrongUV=[]
  for(let i=0;i<300;i++) {
    const x=48*(i%20),y=48*Math.floor(i/20),offset=4*((y+24)*960+x+24)
    if(data[offset]!==i%200 || data[offset+1]!==1+Math.floor(i/200)) failures.push(i+1)
    const u=coords[offset]+coords[offset+2]/256,v=coords[offset+1]+coords[offset+3]/256
    if(Math.abs(u-(i%2?.51:i%20+.51))>.012 || Math.abs(v-(i%2?.51:Math.floor(i/20)+.51))>.012) wrongUV.push(i+1)
    let strokes=0
    for(let py=y;py<y+48;py++) for(let px=x;px<x+48;px++)
      strokes+=Number(before[(py*960+px)*4]>80)
    if(strokes===0) blank.push(i+1)
  }
  // No legacy alpha marks on these meshes. A native cell still needs the
  // matched alphabet when it sits next to a structural one.
  const native=fields(), half=fields(), stone=fields()
  grid.configure({structuralMix:0})
  readOutput(native)
  for(const tile of tiles) tile.userData.semanticId=1
  readOutput(stone)
  for(const tile of tiles) delete tile.userData.semanticId
  grid.configure({structuralMix:.5})
  readOutput(half)
  let nativeCells=0, patternCells=0, splitCells=0
  const familyChanges=[0,0,0,0,0,0]
  for(let y=0;y<720;y+=12) for(let x=0;x<960;x+=8) {
    const material=materials[Math.floor(y/48)*20+Math.floor(x/48)]
    let classic=true, pattern=true, sameStone=true
    for(let dy=0;dy<12;dy++) for(let dx=0;dx<8;dx++) {
      const p=((y+dy)*960+x+dx)*4
      if(native[p]!==stone[p]) sameStone=false
      if(half[p]!==native[p]) classic=false
      if(half[p]!==before[p]) pattern=false
    }
    if(!sameStone) familyChanges[material.family]++
    if(!classic && !pattern) splitCells++
    else if(!classic) patternCells++
    else if(!pattern) nativeCells++
  }
  grid.configure({structuralMix:1})
  paint.color.set(0x727272)
  readOutput(after)
  const uv=face.attributes.uv
  for(let k=0;k<uv.count;k++) uv.setXY(k,uv.getX(k)*2.1+.168,uv.getY(k)+.43)
  uv.needsUpdate=true
  readOutput(retiled)
  let wrongStrokes=0,recolored=0,shiftedUV=0,shiftedWorld=0
  for(let p=0;p<960*720;p++){
    const ink=before[p*4]>80,darker=after[p*4]>80
    if(ink!==darker) wrongStrokes++
    if(ink&&before[p*4]!==after[p*4]) recolored++
    if(darker!==(retiled[p*4]>80)) {
      if(Math.floor(p%960/48)%2) shiftedUV++
      else shiftedWorld++
    }
  }
  grid.dispose()
  paint.dispose()
  face.dispose()
  target.dispose()
  return {failures,blank,wrongUV,wrongStrokes,recolored,shiftedUV,shiftedWorld,
    nativeCells,patternCells,splitCells,familyChanges,glError:gl.getError()}
}
globalThis.check.catalogProbe=catalogProbe
