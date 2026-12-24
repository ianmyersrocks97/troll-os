import assert from 'node:assert/strict'
import {test} from 'node:test'
import {LAUNCH_ROLES} from '../role-registry.mjs'
import {GUIDES, LOCAL_PACK, drawPose, poseRect, STYLES} from './boards.mjs'
import {parseBeat, v2Actions} from './beat.mjs'
import {sizeFor, terminalText, braille} from './ink.mjs'
import {placeMarkers, branchLayout, workspaceShot} from './navigation.mjs'
import {offlineWorld} from './world.mjs'
import {visualSchema} from './emit-schema.mjs'
import schema from './stagebeat-v2.json' with {type:'json'}

test('all 240 scene pairs generate the checked schema and bind only to their own role and relic',()=>{
  assert.deepEqual(visualSchema(LOCAL_PACK),schema)
  assert.equal(LOCAL_PACK.length,240)
  assert.equal(new Set(LOCAL_PACK.map(s=>s.room_id)).size,240)
  assert.deepEqual(new Set(GUIDES.map(g=>g.role).filter(Boolean)),new Set(LAUNCH_ROLES.map(r=>r.id)))
  assert.deepEqual(GUIDES.filter(g=>g.role===null).length,18)
  const base={version:2,dialogue:'',camera_shot:'DESK_MEDIUM',emotion_index:0}
  for(const {god_id,room_id,props} of LOCAL_PACK){
    const opts={pack:LOCAL_PACK,currentRoom:room_id}
    for(const action of v2Actions){
      const fields=action==='SET_MODE'?{mode:'GENIE'}:action==='ADD_PROP'?{prop_id:props[0]}:{}
      const beat={...base,god_id,room_id,action,...fields}
      assert.equal(parseBeat(beat,opts).ok,true)
      const wrong=GUIDES.find(g=>g.id!==god_id)
      assert.equal(parseBeat({...beat,god_id:wrong.id},opts).error,'invalid_binding')
    }
  }
  for(const bad of [[],null,[...LOCAL_PACK,LOCAL_PACK[0]],[{...LOCAL_PACK[0],props:['../../private']}]]){
    assert.throws(()=>visualSchema(bad))
  }
})

test('measured crops stay inside the sheets, including the tips of the raised trident',()=>{
  for(const guide of GUIDES){
    assert.equal(guide.frames.length,10)
    assert.equal(guide.poses.length,10)
    for(const [x,y,w,h] of [...guide.poses,...guide.frames.map(f=>f.uv),guide.relic]){
      assert.ok(x>=0&&y>=0&&w>0&&h>0&&x+w<=1280&&y+h<=720,guide.id)
    }
    assert.deepEqual(poseRect(guide,0),poseRect(guide,8))
    for(const bad of [false,1.5,11,-1,null])assert.throws(()=>poseRect(guide,bad))
  }
  const calls=[]
  drawPose({drawImage:(_, ...rect)=>calls.push(rect)},null,GUIDES[0],7,0,0,230,326)
  assert.deepEqual(calls[1].slice(0,4),[465,337,45,23])
  assert.equal(calls[0][5]+calls[0][7],326)
  assert.equal(calls[1][5],0)
  for(const [,,,,x,y,w,h] of calls)assert.ok(x>=0&&y>=0&&x+w<=230&&y+h<=326)
})

test('label touch boxes stay inside the stage and separate even at 130% and the edges',()=>{
  const world=offlineWorld('greek')
  const clouds=[[[.25,.8],[.48,.76],[.62,.52],[.78,.52]],[[0,0],[0,0],[0,0],[1,1]],
    ...[null,...world.regions].map(branch=>branchLayout(world,branch).map(n=>n.point))]
  for(const [width,height] of [[296,207],[366,240],[1040,580]]){
    for(const points of clouds){
      const sizes=points.map(point=>({point,w:Math.min(width*.29,140),h:46}))
      const boxes=placeMarkers(sizes,width,height)
      for(const [i,b] of boxes.entries()){
        assert.ok(b.x>=b.hw&&b.x+b.hw<=width&&b.y>=b.hh&&b.y+b.hh<=height)
        for(const a of boxes.slice(i+1))
          assert.ok(Math.abs(b.x-a.x)>=b.hw+a.hw||Math.abs(b.y-a.y)>=b.hh+a.hh)
      }
    }
  }
  const shots=[...world.places,...world.domains].map(r=>workspaceShot(r.id)).filter(Boolean)
  assert.equal(new Set(shots.map(s=>JSON.stringify(s))).size,22)
})

test('the cell cap applies to every display size, and only universal text drops wide or control characters',()=>{
  for(const style of STYLES)for(const detail of ['Fine','Lean','Bold']){
    for(const width of [1,199,320,360,844,1440,4096,100000]){
      const {cols,rows}=sizeFor(width,480,style,detail)
      assert.ok(cols>=1&&rows>=1&&cols<=360&&cols*rows<=36000)
    }
  }
  assert.equal(new Set(Array.from({length:256},(_,n)=>braille(n))).size,256)
  assert.equal(braille(1),'⠁')
  assert.equal(braille(2),'⠈')
  const ascii=[0,9,27,32,65,126,127,0x2801,0x4e00,0x1f310]
  assert.equal(terminalText({cols:5,rows:2,ascii}),'??? A\n~????\n')
  assert.throws(()=>terminalText({cols:361,rows:1,ascii:new Uint8Array(361)}))
})
