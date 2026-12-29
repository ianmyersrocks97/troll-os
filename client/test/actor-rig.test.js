import assert from 'node:assert/strict'
import {readFileSync,existsSync} from 'node:fs'
import {join} from 'node:path'
import {pathToFileURL} from 'node:url'
import test from 'node:test'
import {bindActor,poseMonster} from '../src/world/sandbox/actor-rig.js'
import {MONSTER_ARCHETYPES} from '../src/world/sandbox/gta-monsters.js'
import {coachLegs} from '../src/world/sandbox/coaches.js'
import {loadBody} from '../src/world/sandbox/still-body.js'
import life from '../src/world/sandbox/life-lock.json' with {type:'json'}

const three = join(process.env.CITY_ROOT || 'D:/hive-work/city-pin-b42edd3','node_modules/three')
const T = await import(pathToFileURL(join(three,'build/three.module.js')))
const {GLTFLoader} = await import(pathToFileURL(join(three,'examples/jsm/loaders/GLTFLoader.js')))
const arena = join(import.meta.dirname,'../../scaffold/interface/genesis/arena')
const read = file => Uint8Array.from(readFileSync(file)).buffer
const weights = read(join(import.meta.dirname,'../src/world/sandbox/actor-weights.bin'))
const loader = new GLTFLoader()

test('all shipped enemies and coaches bind to their own LOD and deform under gameplay poses',async()=>{
  const roster=Object.keys(MONSTER_ARCHETYPES)
  const coaches=Object.keys(life.bodies).filter(k=>k.startsWith('coach-'))
  const styles={}
  for (const key of [...roster,...coaches]) {
    const coach=key.startsWith('coach-'), id=coach ? key.slice(6) : key
    let file=join(arena,'bodies',(coach ? key : 'foe-'+id)+'.glb')
    if (!existsSync(file)) file=join(arena,'monsters',id+'.glb')
    const g=await loadBody({THREE:T,loader,bytesOf:()=>read(file),id})
    const mesh=bindActor(T,g,new T.MeshBasicMaterial(),id,coach ? coachLegs(id) : 2,()=>weights)
    const style=mesh.userData.rigStyle
    styles[style]=(styles[style] || 0)+1
    const v=new T.Vector3(), ref=new T.Vector3(), p=g.attributes.position
    const check=rest=>{
      mesh.updateMatrixWorld(true)
      mesh.computeBoundingBox()
      const bounds=mesh.boundingBox
      assert.ok(bounds.min.y>-.4 && bounds.max.y<1.5,key+' invalid bounds '+JSON.stringify(bounds))
      let max=0
      for (let i=0;i<p.count;i++) {
        mesh.getVertexPosition(i,v)
        max=Math.max(max,v.distanceTo(ref.fromBufferAttribute(p,i)))
      }
      assert.ok(rest ? max<1e-5 : max>.003,key+' movement '+max)
    }
    check(true)
    mesh.poseActor(1,.9,0,0,0)
    check(false)
    mesh.poseActor(1,0,.8,0,.2)
    check(false)
    mesh.poseActor(1,0,0,1,.2)
    check(false)
    if (id==='m-wolf') {
      const feet=[46,50].map(i=>mesh.skeleton.bones[i].getWorldPosition(new T.Vector3()))
      const twin=bindActor(T,g,mesh.material,id,2,()=>weights)
      assert.notEqual(twin.skeleton,mesh.skeleton)
      for (const [i,k] of [46,50].entries())
        assert.ok(feet[i].distanceTo(twin.skeleton.bones[k].getWorldPosition(v))<.0001,'grounded hock')
      twin.skeleton.dispose()
    }
    mesh.skeleton.dispose(); mesh.material.dispose(); g.dispose()
  }
  assert.deepEqual([roster.length,coaches.length,styles.soma,styles.stalker,styles.cerberus,styles['m-hound'],styles['m-bat']],[46,30,32,1,1,1,1])
})

test('attack peak lines up with damage and airborne guard, aim, throw and stun remain independent',()=>{
  let pose
  const m={mesh:{poseActor:(...args)=>{pose=args}},phase:1,gait:{y:0},hurt:0,attackT:.34}
  poseMonster(m,.016)
  assert.ok(pose[2]>.8 && !pose[3])
  m.attackT=.48
  poseMonster(m,.016)
  assert.equal(pose[3],1)
  for (const [mode,index] of Object.entries({wind:2,coil:2,rush:3,clash:3,stun:4,thrown:4,guard:5,aim:5})) {
    m.sky={mode}; poseMonster(m,.016)
    assert.ok(pose[index]>.5 && pose[6]===1,mode)
  }
  m.sky.mode='chase'; poseMonster(m,.016); assert.ok(pose[3]>.9)
  poseMonster(m,.3); assert.equal(pose[3],0)
})
