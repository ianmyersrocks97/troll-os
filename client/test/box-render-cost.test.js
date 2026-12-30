import test from 'node:test'
import assert from 'node:assert/strict'
import {registerHooks} from 'node:module'
import {pathToFileURL} from 'node:url'
import {join} from 'node:path'
import {createWizardTargets} from '../src/world/suite/wizard/targets.js'
import {createAmbientBugs} from '../src/world/sandbox/ambient-critters.js'
import {createRoom} from '../src/world/room.js'

const city=process.env.CITY_ROOT||'D:/hive-work/city-pin-b42edd3'
const aliases={'spatial-three':'build/three.module.js','spatial-loader':'examples/jsm/loaders/GLTFLoader.js'}
const hooks=registerHooks({resolve(key,ctx,next){
  return next(aliases[key]?pathToFileURL(join(city,'node_modules/three',aliases[key])).href:key,ctx)
}})
const T=await import('spatial-three')
const {createBase,BASE_WORLD_SPOTS}=await import('../src/world/base.js')
const {createBlocks}=await import('../src/world/blocks3d.js')
const {createPlaceLighting}=await import('../src/world/stage.js')
hooks.deregister()

test('Lighting shares only same-turn scratch resources and preserves live skies on failure',async()=>{
  const generators=[]
  class Generator {
    constructor(){this.closed=0;this.calls=0;generators.push(this)}
    fromScene(scene){
      this.calls++
      if(scene.children[0].name==='broken')throw Error('capture failed')
      return {texture:{name:scene.children[0].name},closed:0,dispose(){this.closed++}}
    }
    dispose(){this.closed++}
  }
  const lighting=createPlaceLighting({},Generator)
  const places=['tree','realm','base'].map(name=>({sky:Object.assign(new T.Object3D(),{name}),scene:{}}))
  for(const p of places)lighting.lightPlace(p)
  assert.equal(generators.length,1)
  assert.equal(generators[0].calls,3)
  assert.equal(new Set(places.map(p=>p.scene.environment)).size,3)
  assert.deepEqual(places.map(p=>p.scene.environment.name),['tree','realm','base'])
  await Promise.resolve()
  assert.equal(generators[0].closed,1)
  const p=places[0],original=p.envTarget
  p.sky.name='broken'
  assert.throws(()=>lighting.lightPlace(p),/capture failed/)
  assert.equal(generators[1].closed,1)
  assert.equal(p.scene.environment,original.texture)
  assert.equal(original.closed,0)
  p.sky.name='changed'
  p.envIntensity=.8
  original.dispose=()=>{assert.equal(p.scene.environment.name,'changed');original.closed++}
  lighting.lightPlace(p)
  assert.equal(p.scene.environmentIntensity,.8)
  assert.equal(original.closed,1)
  lighting.release()
  lighting.lightPlace(p)
  assert.equal(generators[2].closed,1)
  assert.equal(generators[3].closed,0)
  await Promise.resolve()
  assert(generators.every(g=>g.closed===1))
})

function drawables(group){
  const found=[]
  group.traverseVisible(o=>{if(o.isMesh)found.push(o)})
  return found
}
const cameraAt=({x,y,z,yaw,pitch})=>{
  const cam=new T.PerspectiveCamera(72,16/9,.08,700)
  cam.position.set(x,y+1.6,z)
  cam.rotation.set(pitch,yaw,0,'YXZ')
  cam.updateMatrixWorld()
  return cam
}
for(const lean of [false,true])test('City transforms, local picks, collapse and camera bounds, lean='+lean,()=>{
  const base=createBase({room:createRoom(),lean})
  const {cityNeon:neon,billboards,arenaWorld}=base
  neon.update(0)
  base.scene.updateMatrixWorld(true)
  assert.equal(neon.towerCount,21)
  assert.equal(neon.lampHeads.length,12)
  assert.equal(neon.bannerSpots.length,20)
  const bars=drawables(neon.root)
  assert.equal(bars.length,153)
  const batches=bars.filter(b=>b.isInstancedMesh)
  assert.equal(batches.length,63)
  assert.equal(batches.reduce((n,b)=>n+b.count,0),310)
  const cables=batches.filter(b=>b.material.userData.surface==='Fiber Optic Cables')
  assert.equal(cables.length,8)
  assert(cables.every(m=>m.count===6))
  const cam=cameraAt(BASE_WORLD_SPOTS.city)
  const targets=createWizardTargets(T,neon.root,cam,lean)
  // Trace each bar on a sign by its own normal. The individual hit remains
  // addressable even where two tubes overlap or touch the backing plate.
  const frame=batches.find(b=>b.count>=6 && b.material.userData.preserveTexture)
  const center=new T.Vector3(),normal=new T.Vector3(),m=new T.Matrix4()
  for(let id=0;id<frame.count;id++){
    frame.getMatrixAt(id,m)
    m.premultiply(frame.matrixWorld)
    center.setFromMatrixPosition(m)
    normal.set(0,0,1).transformDirection(m)
    const from=center.clone().addScaledVector(normal,2)
    const hit=targets.trace(from,normal.clone().negate(),4,.01,false,h=>h.object===frame && h.instanceId===id)
    assert.equal(hit?.instanceId,id)
    assert(hit.normal.dot(normal)>.999)
  }
  const tower=arenaWorld.getCitySkyscrapers()[0]
  const mount=neon.root.getObjectByName('city-neon-tower-0')
  arenaWorld.pieces.state[tower.sampleIdx]=1
  neon.update(0)
  assert.equal(mount.visible,false)
  arenaWorld.pieces.state[tower.sampleIdx]=0
  neon.update(0)
  assert.equal(mount.visible,true)
  neon.setTimeOfDay(true)
  const night=frame.material.emissiveIntensity
  neon.setTimeOfDay(false)
  assert(frame.material.emissiveIntensity<night)

  const supports=drawables(billboards.root).filter(b=>b.isInstancedMesh)
  assert.equal(supports.length,20)
  assert.equal(supports.reduce((n,b)=>n+b.count,0),247)
  for(const b of supports){
    assert(b.frustumCulled && b.boundingSphere?.radius>0)
    assert.equal(b.castShadow,!lean)
    for(let i=0;i<b.count;i++){
      b.getMatrixAt(i,m)
      for(const x of [-.5,.5])for(const y of [-.5,.5])for(const z of [-.5,.5]){
        const point=new T.Vector3(x,y,z).applyMatrix4(m)
        assert(b.boundingSphere.distanceToPoint(point)<1e-5)
      }
    }
  }
  const bounds=new T.Frustum()
  const visible=c=>{
    bounds.setFromProjectionMatrix(new T.Matrix4().multiplyMatrices(c.projectionMatrix,c.matrixWorldInverse))
    return supports.filter(b=>bounds.intersectsObject(b))
  }
  for(const [spot,count] of Object.entries({homestead:15,city:8,meadow:1}))
    assert.equal(visible(cameraAt(BASE_WORLD_SPOTS[spot])).length,count)
  const visibleFromCity=visible(cam)
  const sun=base.place.sun
  sun.target.position.copy(cam.position)
  sun.position.copy(cam.position).add(new T.Vector3(40,56,45))
  base.scene.updateMatrixWorld(true)
  sun.shadow.updateMatrices(sun)
  assert(visible(sun.shadow.camera).some(s=>!visibleFromCity.includes(s)))
  const released=new Set()
  for(const b of batches)b.addEventListener('dispose',()=>released.add(b))
  neon.dispose()
  assert.equal(released.size,batches.length)
})

for(const lean of [false,true])test('Frozen insects only invalidate matrices on terrain change, lean='+lean,()=>{
  let height=1
  const create=()=>createAmbientBugs({THREE:T,scene:new T.Scene(),ground:(x,z)=>height+(x-z)*.125,lean,seed:1229})
  const bugs=create()
  const [body,wing]=bugs.group.children
  const versions=()=>[body.instanceMatrix.version,wing.instanceMatrix.version]
  const matrix=()=>new T.Matrix4().fromArray(body.instanceMatrix.array)
  bugs.update(0,true)
  assert(matrix().determinant()>0)
  const start=versions(),y=matrix().elements[13]
  for(let i=0;i<120;i++)bugs.update(1/60,true)
  bugs.setPalette('#008040','#ffaa00')
  bugs.update(0)
  assert.deepEqual(versions(),start)
  height=2
  bugs.update(1/30,true)
  assert(Math.abs(matrix().elements[13]-y-1)<1e-5)
  assert.deepEqual(versions(),start.map(v=>v+1))
  const control=create()
  bugs.update(.25)
  control.update(.25)
  bugs.group.children.forEach((o,i)=>assert.deepEqual(o.instanceMatrix.array,control.group.children[i].instanceMatrix.array))
})

test('Block update ranges follow visible prefixes through replace, growth, shrink and empty',()=>{
  const room=createRoom()
  const blocks=createBlocks({room,lean:false})
  const check=()=>{
    blocks.build()
    const mesh=blocks.group.children[0]
    const attributes=[mesh.instanceMatrix,mesh.instanceColor,mesh.geometry.getAttribute('aKind')]
    for(const attr of attributes)assert.deepEqual(attr.updateRanges,mesh.count?[{start:0,count:mesh.count*attr.itemSize}]:[])
    return mesh
  }
  assert.equal(check().count,5346)
  for(const y of [8,10,12,14,16])room.run({cmd:'block.fill',x0:0,z0:0,y0:y,x1:63,z1:63,y1:y,block:'glow'})
  const big=check()
  assert.equal(big.count,25500)
  assert.equal(blocks.lanterns.length,20482)
  room.blocks.fill(0)
  assert.equal(check().count,0)
  for(const x of [1,4,7]){
    room.run({cmd:'block.set',x,y:12,z:14,block:'glow'})
    assert.equal(check(),big)
  }
  assert.equal(blocks.lanterns.length,3)
  const targets=createWizardTargets(T,blocks.group,new T.PerspectiveCamera(),false)
  const trace=()=>targets.trace(new T.Vector3(4.5,16,14.5),new T.Vector3(0,-1,0),7)
  assert.equal(trace().instanceId,1)
  room.run({cmd:'block.set',x:1,y:12,z:14,block:null})
  check()
  assert.equal(trace().instanceId,0)
  assert.equal(big.geometry.getAttribute('aKind').array[0],10)
})

test('Clearing an undrawn edit skips all render layers and keeps the next block pickable',()=>{
  const room=createRoom(),blocks=createBlocks({room,lean:false})
  blocks.build()
  const mesh=blocks.group.children[0]
  const camera=new T.PerspectiveCamera()
  mesh.layers.enable(5)
  const active=mesh.layers.mask
  const fill=()=>room.run({cmd:'block.set',x:3,y:12,z:14,block:'glow'})
  fill()
  blocks.build()
  const attributes=[mesh.instanceMatrix,mesh.instanceColor,mesh.geometry.getAttribute('aKind')]
  assert(attributes.every(a=>a.updateRanges.length===1))
  room.blocks.fill(0)
  blocks.build()
  blocks.build()
  assert.equal(mesh.count,0)
  assert.equal(mesh.layers.mask,0)
  assert(attributes.every(a=>a.updateRanges.length===0))
  assert.equal(blocks.lanterns.length,0)
  // Populate the normal pick cache while empty. It must see the first new
  // block immediately, without a camera move or an explicit invalidation.
  const targets=createWizardTargets(T,blocks.group,camera,false)
  const trace=()=>targets.trace(new T.Vector3(3.5,16,14.5),new T.Vector3(0,-1,0),7)
  assert.equal(trace(),null)
  fill()
  blocks.build()
  assert.equal(mesh.layers.mask,active)
  assert.equal(mesh.count,1)
  assert.equal(trace()?.instanceId,0)
  assert.equal(blocks.lanterns.length,1)
  for(const a of attributes)assert.deepEqual(a.updateRanges,[{start:0,count:a.itemSize}])
})
