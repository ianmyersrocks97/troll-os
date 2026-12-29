import * as T from 'spatial-three'
import {createPixels} from '../../scaffold/interface/genesis/arena/pixels/index.mjs'
import {createStructure} from '../../scaffold/interface/genesis/arena/ascii/structure.mjs'

const width=960, height=540
const renderer=new T.WebGLRenderer({antialias:false,preserveDrawingBuffer:true})
renderer.setSize(width,height)
renderer.shadowMap.enabled=true
renderer.shadowMap.type=T.PCFShadowMap
renderer.outputColorSpace=T.LinearSRGBColorSpace
document.body.style.margin=0
document.body.append(renderer.domElement)
const gl=renderer.getContext()
const device=gl.getExtension('WEBGL_debug_renderer_info')
const scene=new T.Scene()
scene.background=new T.Color('#618dac')
const perspective=new T.PerspectiveCamera(48,width/height,.1,100)
const ortho=new T.OrthographicCamera(-6.4,6.4,3.6,-3.6,.1,100)
const sun=new T.DirectionalLight('#fff1d7',2)
sun.position.set(-6,7,4)
sun.shadow.mapSize.set(256,256)
sun.shadow.camera.left=-10
sun.shadow.camera.right=10
sun.shadow.camera.bottom=-10
sun.shadow.camera.top=10
sun.shadow.camera.updateProjectionMatrix()
sun.castShadow=true
scene.add(sun,sun.target,new T.HemisphereLight('#ddecff','#61709c',1.6))
const box=new T.BoxGeometry()
function item(name,color,at,size,lit=true) {
  const material=lit ? new T.MeshStandardMaterial({color,roughness:.92}) : new T.MeshBasicMaterial({color})
  const mesh=new T.Mesh(box,material)
  mesh.name=name
  mesh.position.set(...at)
  mesh.scale.set(...size)
  mesh.receiveShadow=true
  mesh.castShadow=true
  scene.add(mesh)
  return mesh
}
item('flagstone', '#78725c', [0,-.14,0], [26,.2,20])
item('rough fieldstone wall','#997764',[-2.9,1.36,0],[3.15,2.72,1.5])
item('wooden shake shingles','#734134',[-2.9,2.77,0],[3.5,.37,1.9]).rotation.z=.12
item('wooden door','#664a3f',[-2.9,.77,.79],[.7,1.54,.12])
for(let i=0;i<4;i++) item('mossy rock','#7dd837',[-3.8+i*.54,.88+i*.15,.802],[.44,.018,.03],false)
const pool=item('Calm Lake Ripples','#3c7893',[1.7,.012,1.35],[4.8,.08,4.8],false)
pool.castShadow=false
item('marble pillar','#deb486',[2.9,1.2,.2],[.6,2.4,.6])
item('iron fence','#313450',[3.55,1.1,.38],[.035,2.2,.08],false)
const graphic=item('authored graphic','#ffffff',[.18,1.5,.8],[1.75,2.8,.16],false)
function textureAt(mesh,colors,select) {
  const side=64, image=new Uint8Array(side*side*4)
  for(let y=0;y<side;y++) for(let x=0;x<side;x++)
    image.set([...colors[select(x,y)],255],4*(x+y*side))
  const texture=new T.DataTexture(image,side,side)
  texture.needsUpdate=true
  mesh.material.map=texture
}
textureAt(graphic,[[191,47,144],[20,169,170],[227,162,61],[82,47,136]],(x,y)=>(Math.floor(x/3)+Math.floor(y/5))%4)
const grassCard=item('Tall Meadow Grass','#ffffff',[-3.85,.48,1.45],[1.25,.82,.06],false)
textureAt(grassCard,[[12,47,16],[40,104,32],[111,193,58]],(x,y)=>(Math.floor(x/4)+Math.floor(y/9))%3)
const mossCard=item('Mossy Boulders','#ffffff',[-2.07,.46,1.43],[1.02,.78,.06],false)
textureAt(mossCard,[[39,42,50],[103,106,109],[102,177,42]],(x,y)=>(Math.floor(x/6)^Math.floor(y/4))%3)
const crystal=new T.Mesh(new T.IcosahedronGeometry(.52,0),new T.MeshStandardMaterial({color:'#b585ae',flatShading:true}))
crystal.position.set(1.65,2.1,-.3)
scene.add(crystal)
const wing=item('dragon wing','#795b9d',[.4,3.2,-.3],[1.8,.42,.6])
wing.rotation.z=.40
const windTime={value:.149}
const wind=new T.Mesh(new T.PlaneGeometry(1.4,.6),new T.ShaderMaterial({
  uniforms:{uTime:windTime},
  vertexShader:'uniform float uTime; void main(){vec3 p=position;p.x+=uTime*.2;gl_Position=projectionMatrix*modelViewMatrix*vec4(p,1.);}',
  fragmentShader:'void main(){gl_FragColor=vec4(.1,.4,.14,1.);}'
}))
wind.userData.pixelWind=true
wind.position.set(3.95,.5,1.3)
scene.add(wind)
const pixel=createPixels(T,renderer,{lean:location.hash==='#lean',sun:[-6,7,4]})
const structure=createStructure(T,renderer)
const foreground=new T.DataTexture(new Uint8Array([255,0,0,0,0,0,0,0]),2,1,T.RedFormat)
foreground.needsUpdate=true
const foreTarget=new T.WebGLRenderTarget(1,1,{depthTexture:new T.DepthTexture(1,1,T.UnsignedIntType)})
const foreScene=new T.Scene(), foreCamera=new T.OrthographicCamera(-1,1,1,-1,.05,10)
const foreQuad=new T.Mesh(new T.PlaneGeometry(.91,.66),new T.MeshBasicMaterial())
foreQuad.position.set(-.48,-.35,-1)
foreScene.add(foreQuad)
const native=new Uint8Array(width*height*4)
const output=new Uint8Array(width*height*4)
const previous=new Map()
function hash(data) {
  let h=2166136261
  for(let i=0;i<data.length;i++) h=Math.imul(h^data[i],16777619)
  return (h>>>0).toString(16)
}
function colors(data) {
  return new Set(Array.from({length:data.length/4},(_,i)=>data[i*4]*65536+data[i*4+1]*256+data[i*4+2])).size
}
function changed(a,b) {
  if(!a || !b) return null
  let hit=0, distinct=0, difference=0
  for(let i=0;i<a.length;i+=4) {
    const d=Math.abs(a[i]-b[i])+Math.abs(a[i+1]-b[i+1])+Math.abs(a[i+2]-b[i+2])
    if(d>3) hit++
    if(d>24) distinct++
    difference+=d
  }
  return {percent:100*hit/(a.length/4), distinctPercent:100*distinct/(a.length/4), mean:difference/a.length*4/3}
}
function contrast(mesh,camera,scale) {
  const world=mesh.position.clone()
  world.z+=mesh.scale.z*.51
  const mid=world.clone().project(camera)
  world.x+=mesh.scale.x*.34
  world.y+=mesh.scale.y*.34
  const corner=world.project(camera)
  const xMin=Math.max(0,Math.ceil((mid.x+1-Math.abs(corner.x-mid.x))*width/(2*scale))*scale)
  const xMax=Math.min(width-scale,Math.floor((mid.x+1+Math.abs(corner.x-mid.x))*width/(2*scale))*scale)
  const yMin=Math.max(0,Math.ceil((mid.y+1-Math.abs(corner.y-mid.y))*height/(2*scale))*scale)
  const yMax=Math.min(height-scale,Math.floor((mid.y+1+Math.abs(corner.y-mid.y))*height/(2*scale))*scale)
  let tested=0, sharp=0, spread=0
  const luma=(x,y)=>{
    const i=(x+y*width)*4
    return .2126*output[i]+.7152*output[i+1]+.0722*output[i+2]
  }
  for(let y=yMin;y<yMax;y+=scale) for(let x=xMin;x<xMax;x+=scale) {
    const here=luma(x,y), edge=Math.max(Math.abs(here-luma(x+scale,y)),Math.abs(here-luma(x,y+scale)))
    tested++
    spread+=edge
    if(edge>16) sharp++
  }
  return {tested,sharp,mean:spread/Math.max(tested,1)}
}
function readGeometry(g,frame) {
  const point=graphic.position.clone()
  point.z+=graphic.scale.z*.5
  point.applyMatrix4(frame.cameraView)
  const expectedDepth=-point.z
  point.applyMatrix4(frame.projection)
  const x=Math.floor((point.x+1)*frame.width*.5), y=Math.floor((point.y+1)*frame.height*.5)
  const packed=new Uint16Array(4)
  const read=(px,py,index)=>{
    renderer.readRenderTargetPixels(g,px,py,1,1,packed,undefined,index)
    return Array.from(packed,T.DataUtils.fromHalfFloat)
  }
  return {
    surface:read(x,y,1), depth:read(x,y,2), sky:read(4,frame.height-4,2), expectedDepth,
    float:g.textures.every(t=>t.type===T.HalfFloatType && t.format===T.RGBAFormat)
  }
}
function capture(label,settings={},motion=0,useMask=false,dt=0) {
  const camera=settings.testOrtho ? ortho : perspective
  const drift=typeof motion==='number' ? motion : motion.x
  const turn=typeof motion==='number' ? 0 : motion.yaw
  camera.position.set(.61+drift,1.75,8)
  camera.lookAt(.61+drift+turn,1.28,0)
  const before=camera.projectionMatrix.clone()
  const inverse=camera.projectionMatrixInverse.clone()
  windTime.value=settings.testWindTime ?? .149
  const marker=wind.material.uniforms.uTime
  sun.target.position.set(.033,.012,.021)
  sun.position.set(-6+.033,7+.012,4+.021)
  graphic.userData.visualLayer=useMask==='authored' ? 'standard' : undefined
  graphic.userData.emissiveVfx=useMask==='emissive'
  renderer.setRenderTarget(null)
  renderer.render(scene,camera)
  gl.readPixels(0,0,width,height,gl.RGBA,gl.UNSIGNED_BYTE,native)
  const shadow=sun.shadow.map, shadowPose=sun.shadow.matrix.clone()
  pixel.configure({pixelArt:true,...settings})
  pixel.tick(dt)
  const shadowAuto=renderer.shadowMap.autoUpdate
  const shadowNeeds=renderer.shadowMap.needsUpdate
  if(!previous.size) renderer.shadowMap.autoUpdate=false
  const t0=performance.now()
  const frame=pixel.prepare(camera,scene,width,height)
  let stepped, shadowSnap, g, geometry
  try {
    stepped=wind.material.uniforms.uTime.value
    g=structure.capture(scene,camera,frame.width,frame.height)
    shadowSnap=[sun.shadow.matrix.elements[12]*sun.shadow.mapSize.x,sun.shadow.matrix.elements[13]*sun.shadow.mapSize.y]
    geometry=readGeometry(g,frame)
    if(useMask==='foreground') {
      foreTarget.setSize(frame.width,frame.height)
      renderer.setRenderTarget(foreTarget)
      renderer.render(foreScene,foreCamera)
    }
  } finally {
    frame.restore()
  }
  const stateTarget=renderer.getRenderTarget(), stateCull=renderer.getScissorTest(), stateAuto=renderer.autoClear
  const ok=pixel.resolve({frame,structure:g,encoded:false,
    mask:useMask===true ? foreground : null,inFront:useMask==='foreground' ? foreTarget.depthTexture : null})
  const restored=camera.projectionMatrix.equals(before) && camera.projectionMatrixInverse.equals(inverse) &&
    wind.material.uniforms.uTime===marker && sun.shadow.map===shadow && sun.shadow.matrix.equals(shadowPose) &&
    renderer.getRenderTarget()===stateTarget && renderer.getScissorTest()===stateCull && renderer.autoClear===stateAuto &&
    renderer.shadowMap.needsUpdate===shadowNeeds && renderer.shadowMap.autoUpdate===(previous.size ? shadowAuto : false)
  renderer.shadowMap.autoUpdate=shadowAuto
  renderer.setRenderTarget(null)
  gl.readPixels(0,0,width,height,gl.RGBA,gl.UNSIGNED_BYTE,output)
  const sampleMS=performance.now()-t0
  const markers={r:0,g:0,b:0,greenNonzero:0,wing:0,moss:0}
  let split=0, panSplit=0
  const correction=pixel.status.pixelPanOffset
  const pan=Array.isArray(correction) ? correction.map(Math.round) : correction && frame.ortho ?
    [Math.round(frame.shift.x*width/2),Math.round(frame.shift.y*height/2)] : [0,0]
  for(let y=0;y<height;y++) for(let x=0;x<width;x++) {
    const i=4*(x+y*width), j=4*(x-x%frame.scale+(y-y%frame.scale)*width)
    if(output[i]!==output[j] || output[i+1]!==output[j+1] || output[i+2]!==output[j+2]) split++
    const anchor=(v,offset)=>Math.max(0,v-((v+offset)%frame.scale+frame.scale)%frame.scale)
    const k=4*(anchor(x,pan[0])+anchor(y,pan[1])*width)
    if(output[i]!==output[k] || output[i+1]!==output[k+1] || output[i+2]!==output[k+2]) panSplit++
    if(output[i]>220) markers.r++
    if(output[i+1]>220) markers.g++
    if(output[i+1]>2) markers.greenNonzero++
    if(output[i+2]>100) markers.b++
    if(output[i+2]>output[i+1]+20 && output[i]>80) markers.wing++
    if(output[i+1]>output[i]*1.4 && output[i+1]>output[i+2]*1.4 && output[i+1]>80) markers.moss++
  }
  const referenceX=(frame.cameraView.elements[12]*frame.projection.elements[0]/(frame.ortho ? 1 : pixel.status.snapDistance) +
    frame.projection.elements[frame.ortho ? 12 : 8]*(frame.ortho ? 1 : -1)+1)*frame.baseWidth*.5-.5
  const sample={
    frame:[frame.width,frame.height],logical:[frame.baseWidth,frame.baseHeight],scale:frame.scale,
    colors:colors(output),nativeColors:colors(native),hash:hash(output),nativeHash:hash(native),markers,
    split,panSplit,pan,stepped,shadowSnap,restored,ok,sampleMS,glError:gl.getError(),shift:frame.shift.toArray(),referenceX,
    shadowNative:[shadowPose.elements[12]*sun.shadow.mapSize.x,shadowPose.elements[13]*sun.shadow.mapSize.y],
    geometry,
    contrast:{moss:contrast(mossCard,camera,frame.scale),grass:contrast(grassCard,camera,frame.scale),stripes:contrast(graphic,camera,frame.scale)},
    previous:changed(output,previous.get(label)?.output),baselineChange:changed(native,previous.get(label)?.native)
  }
  previous.set(label,{output:output.slice(),native:native.slice()})
  return sample
}

function floatContract() {
  const test=createPixels(T,renderer)
  const world=new T.Scene(), view=new T.OrthographicCamera(-1,1,1,-1,.1,10)
  const triangle=new T.BufferGeometry().setAttribute('position',new T.Float32BufferAttribute([-1,-1,0,3,-1,0,-1,3,0],3))
  const material=new T.ShaderMaterial({glslVersion:T.GLSL3,depthTest:false,depthWrite:false,
    vertexShader:'void main(){gl_Position=vec4(position,1.);}',
    fragmentShader:`layout(location=0)out vec4 color; layout(location=1)out vec4 surface;
      layout(location=2)out vec4 depth; layout(location=3)out vec4 uv;
      void main(){float x=gl_FragCoord.x; color=x>640.?vec4(.65,.60,.56,1.):vec4(.33,.29,.20,1.);
      surface=vec4(-.3,.2,.93,x<160.?-2.:21.);
      float mask=x<160.?4.:x<320.?8.:x<480.?1.:0.;
      depth=vec4(x>640.?0.:2.75,mask,.65,0.);uv=vec4(x/960.,gl_FragCoord.y/540.,0.,0.);}`
  })
  const mesh=new T.Mesh(triangle,material)
  mesh.frustumCulled=false
  world.add(mesh)
  const g=new T.WebGLRenderTarget(1,1,{count:4,type:T.HalfFloatType,depthBuffer:false,
    minFilter:T.NearestFilter,magFilter:T.NearestFilter})
  function sample(x) {
    const bytes=new Uint8Array(4)
    gl.readPixels(x,270,1,1,gl.RGBA,gl.UNSIGNED_BYTE,bytes)
    return [...bytes]
  }
  try {
    test.configure({pixelArt:true,pixelPalette:32,cloudShadowStrength:0,lineDarken:1,orthoSnap:false})
    const frame=test.prepare(view,world,width,height)
    try {
      g.setSize(frame.width,frame.height)
      renderer.setRenderTarget(g)
      renderer.render(world,view)
    } finally { frame.restore() }
    renderer.setRenderTarget(null)
    const ok=test.resolve({frame,structure:g,encoded:true})
    const emissive=sample(90), skipAll=sample(240), skipAscii=sample(410), ordinary=sample(570), sky=sample(900)
    test.configure({lineDarken:.55,pixelPalette:'off',shadeStrength:0,creaseBrighten:1})
    test.resolve({frame,structure:g,encoded:true})
    const edge=sample(641)
    test.configure({pixelDebug:1})
    test.resolve({frame,structure:g,encoded:true})
    return {ok,emissive,skipAll,skipAscii,ordinary,sky,edge,skyDepth:sample(900),linearDepth:sample(570),glError:gl.getError()}
  } finally {
    test.dispose(); g.dispose(); triangle.dispose(); material.dispose()
  }
}
globalThis.pixelCheck={
  model:device ? gl.getParameter(device.UNMASKED_RENDERER_WEBGL) : gl.getParameter(gl.RENDERER),
  revision:T.REVISION,capture,floatContract,
  dispose(){ pixel.dispose(); structure.dispose(); foreTarget.dispose(); renderer.dispose() }
}
