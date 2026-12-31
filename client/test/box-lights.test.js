import test from 'node:test'
import assert from 'node:assert/strict'
import {registerHooks} from 'node:module'
import {pathToFileURL} from 'node:url'
import {join} from 'node:path'
import {createRoom} from '../src/world/room.js'

const city=process.env.CITY_ROOT||'D:/hive-work/city-pin-b42edd3'
const aliases={'spatial-three':'build/three.module.js','spatial-loader':'examples/jsm/loaders/GLTFLoader.js'}
const hooks=registerHooks({resolve(key,ctx,next){
  return next(aliases[key]?pathToFileURL(join(city,'node_modules/three',aliases[key])).href:key,ctx)
}})
const T=await import('spatial-three')
const {createBase,createNearestLights}=await import('../src/world/base.js')
const {createBlocks}=await import('../src/world/blocks3d.js')
hooks.deregister()

test('Nearest lamps match a stable full sort, including equal distances and competing heights',()=>{
  const seed=Array.from({length:20502},(_,i)=>({
    x:i%64+.5,y:8+2*(Math.floor(i/4096)%5),z:Math.floor(i/64)%64+.5,power:.4,colour:i
  }))
  for(const [count,spatial] of [[16,false],[1,true],[3,true]]){
    const nearest=createNearestLights(count,spatial)
    for(const eye of [{x:32,y:5.6,z:45},{x:32.5,y:16,z:32.5},{x:-40,y:5.6,z:-11}]){
      for(const n of [0,2,18,4096,seed.length,6,0]){
        const entries=seed.slice(0,n)
        const d=o=>(o.x-eye.x)**2+(spatial?(o.y-eye.y)**2:0)+(o.z-eye.z)**2
        const reference=entries.slice().sort((a,b)=>d(a)-d(b)).slice(0,count)
        nearest.reset(eye)
        for(const v of entries)nearest.add(v.x,v.y,v.z,v.power,v.colour)
        assert.deepEqual(nearest.items.map(({distance,...item})=>item),reference)
      }
    }
  }
})

test('Air receives day/night lamp uniforms while the independent 3D lights retain their cadence',()=>{
  const eye=new T.Vector3(32,5.6,45)
  const room=createRoom()
  const stage={camera:new T.PerspectiveCamera(72,16/9,.08,700)}
  stage.camera.position.copy(eye)
  const base=createBase({room,stage,lean:false})
  const moving=eye.clone()
  moving.colour='#ff1111'
  base.lamps=()=>[moving]
  const blocks=createBlocks({room,lean:false})
  const tick=dt=>base.update(dt,eye,{speed:0,still:'all'})
  const pointLights=base.scene.children.filter(o=>o.isPointLight && o.distance===13)
  assert.equal(pointLights.length,3)
  base.changed(null)
  const check=night=>{
    base.setTimeOfDay(night?'night':'day')
    tick(.016)
    blocks.build()
    const list=[
      ...base.cityNeon.lampHeads.map(l=>({x:l.x+22,y:l.y+4,z:l.z-20,power:night?.55:.2,colour:l.colour})),
      ...blocks.lanterns.map(l=>({x:l.x,y:l.y,z:l.z,power:.4,colour:'#ffc27a'}))
    ]
    list.sort((a,b)=>(a.x-eye.x)**2+(a.z-eye.z)**2-(b.x-eye.x)**2-(b.z-eye.z)**2)
    const u=base.air.uniforms
    list.slice(0,16).forEach((l,i)=>{
      assert.deepEqual(u.uLampAt.value[i].toArray(),[l.x,l.y,l.z,l.power])
      assert.equal(u.uLampCol.value[i].getHex(),new T.Color(l.colour).getHex())
    })
  }
  check(false)
  const first=pointLights[0]
  assert.equal(first.position.x,32)
  assert.equal(first.color.getHex(),0xff1111)
  moving.x+=.25
  tick(.1)
  assert.equal(first.position.x,32)
  tick(.21)
  assert.equal(first.position.x,32.25)
  const {command}=room.run({cmd:'block.set',x:32,y:8,z:45,block:'glow'})
  base.changed(command)
  check(true)
})
