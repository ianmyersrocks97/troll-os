import test from 'node:test'
import assert from 'node:assert/strict'
import * as THREE from 'three'
import {createGoreSystem,isWatertight} from '../src/index.ts'
import {createHiveGoreBridge,parseGoreEvent} from '../src/network/HiveGoreReceiver.ts'
import {makeDummy} from '../src/fixtures/Dummy.ts'

const evt={event:'gore_trigger',type:'splatter',position:[0,1,0],normal:[0,1,0],force:12.5,source:'haunt_ar'}

test('HIVE schema rejects malformed and re-echoed messages',()=>{
  const got=[], sent=[]
  const {receive,emit,dispose}=createHiveGoreBridge({
    sendEvent:e=>sent.push(e),onRemote:e=>got.push(e)
  })
  assert.deepEqual(parseGoreEvent(JSON.stringify(evt)),evt)
  for(const bad of [{...evt,force:-1},{...evt,force:Infinity},{...evt,normal:[0,0,0]},
    {...evt,position:[1,2]},{...evt,normal:[1,'2',3]},{...evt,extra:true},'{}','[1,2,3]','x'.repeat(4097)])
    assert.equal(receive(bad),false)
  assert.equal(receive(evt),true)
  assert.equal(receive({...evt,source:'troll_os'}),false)
  assert.equal(sent.length,0)
  assert.deepEqual(emit({type:'tear',position:[1,2,3],normal:[0,1,0],force:4}),{
    event:'gore_trigger',type:'tear',position:[1,2,3],normal:[0,1,0],force:4,source:'troll_os'
  })
  assert.equal(got.length,1)
  assert.equal(sent.length,1)
  dispose()
  assert.equal(receive(evt),false)
})

test('manifold validation welds UV seams and rejects an open sheet',()=>{
  const closed=new THREE.BoxGeometry(), open=new THREE.PlaneGeometry()
  assert.equal(isWatertight(closed),true)
  assert.equal(isWatertight(open),false)
  closed.dispose();open.dispose()
})

test('the dummy slices, creates true Voronoi fragments, and tears through Rapier',async()=>{
  const scene=new THREE.Scene(), errors=[], events=[]
  const gore=await createGoreSystem({THREE,scene,onError:e=>errors.push(e.message),onEvent:e=>events.push(e),fragmentTTL:.28})
  try {
    const position=[0,1.16,0],normal=[1,0,0]
    let dummy=gore.spawnDummy()
    assert.equal(dummy.watertight,true)
    assert.equal(gore.stats.limbs,6)
    assert.equal(gore.trigger({type:'slice',position,normal,force:12,target:dummy.id}).pieces,2)
    gore.clear()
    dummy=gore.spawnDummy()
    const pieces=gore.trigger({type:'gib',position,normal,force:12,gibCount:10,target:dummy.id}).pieces
    assert.ok(pieces>=10 && pieces<=30)
    assert.ok(gore.stats.fragmentBytes>0)
    for(let i=0;i<27;i++) gore.update(1/60)
    assert.equal(gore.stats.fragments,0)
    assert.equal(gore.stats.fragmentBytes,0)
    dummy=gore.spawnDummy()
    gore.setHands([{id:'left',pinching:true,position:[-.6,1.16,.025]}])
    gore.update(1/60)
    assert.equal(gore.stats.grabbed,1)
    gore.setHands([{id:'left',pinching:true,position:[-1.8,1.54,.18]}])
    gore.update(1/60)
    assert.ok(events.some(e=>e.type==='tear' && e.source==='troll_os'))
    gore.setHands([])
    assert.equal(gore.stats.grabbed,0)
    assert.deepEqual(errors,[])
  } finally { gore.dispose() }
  assert.equal(scene.children.length,0)
  assert.equal(gore.stats.fragmentBytes,0)
})

test('refreshing a practice target reuses its bank and retires only that target’s debris',async()=>{
  const scene=new THREE.Scene()
  const caller=makeDummy(THREE,scene,[3,0,0])
  const gore=await createGoreSystem({THREE,scene})
  try {
    const prop=gore.register({mesh:caller.mesh})
    const normal=[1,0,0],position=[0,1.16,0],force=12
    assert.equal(gore.trigger({type:'slice',target:prop.id,position:[3,1.16,0],normal,force}).pieces,2)
    const externalBytes=gore.stats.fragmentBytes
    let target=gore.spawnDummy()
    const bank=gore.stats.preparedBytes
    assert.ok(bank>0)
    for(let i=1;i<=10;i++){
      assert.equal(gore.trigger({type:'gib',target:target.id,position,normal,force}).pieces,12)
      assert.equal(gore.stats.fragments,14)
      target=gore.spawnDummy({replacePieces:true})
      assert.equal(gore.stats.preparedGibs,i)
      assert.equal(gore.stats.preparedBytes,bank)
      assert.equal(gore.stats.fragments,2)
      assert.equal(gore.stats.fragmentBytes,externalBytes)
      assert.equal(gore.stats.registered,2)
      assert.equal(gore.stats.limbs,6)
    }
    gore.clear()
    assert.equal(gore.stats.preparedBytes,0)
    assert.equal(gore.stats.fragments,0)
  } finally { gore.dispose();caller.dispose() }
})

test('clear restores visibility on a caller-owned gibbed rig',async()=>{
  const scene=new THREE.Scene()
  const caller=makeDummy(THREE,scene,[0,0,0])
  const gore=await createGoreSystem({THREE,scene})
  try {
    const {id}=gore.register({mesh:caller.mesh,limbs:caller.limbs})
    assert.ok(gore.trigger({type:'gib',target:id,position:[0,1.16,0],normal:[1,0,0],force:12}).pieces>=10)
    assert.ok(caller.limbs.every(limb=>!limb.object.visible))
    gore.clear()
    assert.ok(caller.limbs.every(limb=>limb.object.visible))
    assert.equal(caller.root.parent,scene)
  } finally { gore.dispose();caller.dispose() }
})

test('only an unchanged demo torso with its exact scale and piece count uses the bounded baked bank',async()=>{
  const scene=new THREE.Scene()
  const failures=[]
  const gore=await createGoreSystem({THREE,scene,onError:e=>failures.push(e.message)})
  function hit(dummy,gibCount=12) {
    return gore.trigger({type:'gib',target:dummy.id,position:[0,1.16,0],normal:[1,0,0],force:12,gibCount}).pieces
  }
  try {
    const demo=gore.spawnDummy()
    demo.root.rotation.y=.43
    assert.equal(hit(demo),12)
    assert.equal(gore.stats.preparedGibs,1)
    assert.equal(gore.stats.fragmentBytes,0)
    assert.ok(gore.stats.preparedBytes>0 && gore.stats.preparedBytes<320*1024)
    const resized=gore.spawnDummy()
    resized.mesh.scale.x*=1.07
    assert.equal(hit(resized),12)
    assert.equal(gore.stats.preparedGibs,1)
    assert.equal(gore.stats.liveGibs,1)
    const differentCount=gore.spawnDummy()
    assert.equal(hit(differentCount,11),11)
    assert.equal(gore.stats.preparedGibs,1)
    assert.equal(gore.stats.liveGibs,2)
    gore.clear()
    assert.equal(gore.stats.preparedBytes,0)
    assert.equal(gore.stats.fragmentBytes,0)
    assert.deepEqual(failures,[])
  } finally { gore.dispose() }
})
