// WebGL2 is a source for the same glyph compositor as the lower projections.
// It is never used for the six physics boards, and never owns an animation loop.
import * as THREE from 'spatial-three'
import {GLTFLoader} from 'spatial-loader'
import {bindContextRecovery} from '../powervr-agui-adapter.mjs'
import {createTemple} from './temple.mjs'
import {createGuide} from './guide.mjs'
import {createBoardFigure,firstShown} from './board-figure.mjs'
import {createOrrery} from './orrery.mjs'
import {branchLayout,chartFx} from './navigation.mjs'
import {chartIdentity, pruneCharts} from './chart-cache.mjs'
import {progressOf, createFlow, applyStep, glyphAmount} from './tree-fx.mjs'
import {createReel} from './scene-reel.mjs'
import {loadGuidePack} from './pack.mjs'
import {packTemplateId} from './god-mount.mjs'
import {CARVED} from './relief-pack.mjs'
import {drawHorizon} from './relief.mjs'
import {HOME,changePlan,handPlan,splitPlan,taskPlan} from './staging.mjs'
import {createPropFx} from './prop-fx.mjs'
import {createFxChoreo} from './fx-choreo.mjs'
import {createGenieCloud} from './genie-cloud.mjs'
import {resolveGodRoom} from './room-contract.mjs'

async function readGuide(god,lean){
  const id=packTemplateId(god,lean?'Lean':'')
  const text=document.getElementById(id)?.content.textContent
  if(!text||text.length>5600000)throw Error('Guide unavailable')
  const bytes=Uint8Array.fromBase64?Uint8Array.fromBase64(text):Uint8Array.from(atob(text),c=>c.charCodeAt(0))
  return loadGuidePack(THREE,GLTFLoader,bytes.buffer,{god,quality:lean?'lean':'full'})
}

const projected=(pos,camera)=>{
  const p=pos.clone().project(camera)
  return [(p.x+1)/2,(1-p.y)/2]
}

// onTaken(guide, kind): the stage is his from now on; the room must be about him before the next frame.
// onShow(kind): that performance is over and nobody walks.
// Both are told after the frame, never inside it.
export function createSpace({invalidate,onLost,onRestored,onTaken=()=>{},onShow=()=>{}}){
  const canvas=document.createElement('canvas')
  canvas.dataset.roomStage='3d' // marks the room's own context (a god slice or a test may hold others)
  const caps={alpha:true,antialias:true,depth:true,stencil:false,preserveDrawingBuffer:false,powerPreference:'low-power'}
  const gl=canvas.getContext('webgl2',caps)
  if(!gl)throw Error('WebGL2 is unavailable')
  const renderer=new THREE.WebGLRenderer({canvas,context:gl,...caps})
  renderer.setClearColor(0x000000,0)
  renderer.shadowMap.enabled=false
  const scene=new THREE.Scene()
  const camera=new THREE.PerspectiveCamera(30,16/9,.12,70)
  const eye=new THREE.Vector3(),aim=new THREE.Vector3()
  const guideAnchor=new THREE.Vector3(-2.33,.86,1.14),pairAim=new THREE.Vector3(-1.95,2.2,1.6)
  const origin=new THREE.Vector3(0,2.28,0)
  const chartScene=new THREE.Scene()
  const chartCamera=new THREE.PerspectiveCamera(30,1.7,.12,40)
  let chart=null,chartKey='',reel=null,viewingReel=false
  const charts=new Map()
  let glyphNow,frame=0,chartFrame=-1   // chartFrame: last render() that drew a chart
  const flow=createFlow()   // which charts a dolly is pruning/growing, and from what level
  function obtain(nodes,id){
    let item=charts.get(id)
    if(!item){
      item=createOrrery(THREE,nodes)
      item.root.visible=false
      charts.set(id,item)
      chartScene.add(item.root)
    }
    return item
  }
  function bindChart(nodes,id=chartIdentity(nodes)){
    if(chart&&chartKey===id)return
    if(chart)chart.root.visible=false
    const next=obtain(nodes,id)
    next.root.visible=true
    chart=next
    chartKey=id
  }
  function aimChart(tilt,aspect,entrance){
    chartCamera.aspect=aspect
    chartCamera.fov=THREE.MathUtils.radToDeg(2*Math.atan(Math.tan(Math.PI/12)*Math.max(1,1.62/aspect)))
    const yaw=tilt.x*.39,d=10.5+entrance*2.5
    chartCamera.position.set(Math.sin(yaw)*d,-tilt.y*2.9,Math.cos(yaw)*d)
    chartCamera.lookAt(0,0,0)
    chartCamera.updateProjectionMatrix();chartCamera.updateMatrixWorld()
  }
  // Build, compile and upload the World tree charts on a home frame so the
  // later zoom-out does not create geometry on the transition.
  function warmCharts(world,aspect){
    const layouts=world?.regions?.length?[branchLayout(world),...world.regions.map(region=>branchLayout(world,region))]:[]
    // Drop charts from older world data (and their GPU buffers) so the cache stays bounded.
    pruneCharts(charts,new Set(layouts.map(chartIdentity)),chartKey,item=>{chartScene.remove(item.root);item.dispose()})
    const missing=layouts.filter(nodes=>!charts.has(chartIdentity(nodes)))
    if(!missing.length)return
    const keep=chartKey
    for(const nodes of missing){
      bindChart(nodes)
      aimChart({x:0,y:0},aspect,0)
      renderer.compile(chartScene,chartCamera)
      renderer.render(chartScene,chartCamera)
    }
    if(keep&&charts.has(keep)){
      chart=charts.get(keep)
      chartKey=keep
      for(const item of charts.values())item.root.visible=item===chart
    }else{
      if(chart)chart.root.visible=false
      chart=null
      chartKey=''
    }
  }
  // Prune/grow while a dolly runs: the chart being left shrinks into the hub
  // (layout-dissolved branches first), the one entered grows out of it. A dolly
  // started mid-way continues from each chart's current levels (see createFlow).
  // At rest (entrance 0, which reduced motion and effects off force) every other
  // chart is reset and hidden. Factors are only written during a dolly.
  const levelOf=key=>{const item=charts.get(key);return item?.root.visible?item.levels():null}
  // Draw the branches at arm's length, in front of a dimmed view of the
  // temple. Projection uses the same camera as the visible filigree.
  function drawChart(c,nodes,tilt,aspect,entrance){
    const id=chartIdentity(nodes),returning=chartFrame===frame-1   // a view left via Home has no chart to prune
    chartFrame=frame
    const fx=chartFx(id),next=obtain(nodes,id)
    // Before bindChart hides the chart being left, so its levels are still readable.
    const step=flow.frame({key:id,ids:next.ids,progress:progressOf(entrance),fx,returning,levelOf})
    bindChart(nodes,id)
    applyStep(step,key=>charts.get(key),id)
    aimChart(tilt,aspect,entrance)
    renderer.render(chartScene,chartCamera)
    c.fillStyle='#08041078';c.fillRect(0,0,1200,675)
    c.drawImage(canvas,0,0,1200,675)
    glyphNow=glyphAmount(entrance,fx)
    return Object.fromEntries(Object.entries(chart.anchors).map(([id,p])=>[id,projected(p,chartCamera)]))
  }
  const detach=bindContextRecovery(canvas,{onLost(){end();onLost()},onRestored(){pack=null;held=0;onRestored()}})
  // The cast. `lead` is the guide the room is about; `other` is the one leaving, or receiving the work.
  // With the one being loaded there are never more than two packs: `other` goes before a load starts.
  let lead=null,other=null,play=null           // play: the performance under way, {kind, plan, start, ...}
  let room=null,nextRoom=null,roomSwapped=false // the next guide's room waits here until the pedestal may change
  let hidden=true,open=false                   // whether he was out of sight; whether the view is one that can show a walk
  let board=null,key='',source='sculpture',w=0,h=0,closed=false
  let job=null,loading=false                   // the pack that is wanted now; whether one is being opened
  const fx=createPropFx(THREE)
  const fxChoreo=createFxChoreo(THREE)
  const genieCloud=createGenieCloud(THREE)
  scene.add(fx.root,fxChoreo.root,genieCloud.root)
  // Pre-upload fxChoreo and genieCloud GPU buffers & face texture once at startup so
  // first-time Genie / FX visibility never lazily allocates new WebGL buffers (T22).
  if(genieCloud.faceTexture)renderer.initTexture(genieCloud.faceTexture)
  {
    const prevW=canvas.width,prevH=canvas.height
    renderer.setSize(4,4,false)
    genieCloud.update({visible:true,anchor:{x:0,y:-99,z:0},t:0,breathe:0,emotion:0})
    fxChoreo.draw([{kind:'lightning',age:100,at:new THREE.Vector3(0,-99,0),colour:new THREE.Color('#ffffff'),size:.01}],{now:0,reduced:false})
    renderer.render(scene,camera)
    genieCloud.update({visible:false})
    fxChoreo.clear()
    renderer.setSize(prevW,prevH,false)
  }

  function join({key,god,lean,light},asset,alive){
    const skins=new Map()
    asset.root.traverse(node=>{for(const m of [node.material].flat())if(m?.color)skins.set(m,m.color.clone())})
    asset.root.visible=false
    scene.add(asset.root)
    const tone={h:0,s:0,l:0},ink=new THREE.Color(light)
    ink.getHSL(tone);ink.setHSL(tone.h,Math.max(.85,tone.s),.5)     // his light prints pale: the effects need its full colour
    return {key,god,lean,asset,alive,skins,dim:1,light:ink,struck:new Map()}
  }
  function leave(member){
    if(!member)return
    scene.remove(member.asset.root)
    member.asset.dispose()
  }
  // His item may still stand on the pedestal: that must change before his pictures are thrown away.
  function sendOff(){
    dressUp()
    leave(other);other=null
  }
  // The pedestal and the room's own words change together.
  function dressUp(){
    if(!nextRoom||nextRoom.key!==lead.key)return
    useRoom(nextRoom);nextRoom=null
    if(play?.kind==='change')taken(play)
  }
  function dress(member){
    const made=resolveGodRoom(THREE,{god:member.god,lean:member.lean,light:member.light})
    const item=member.alive&&!made.root.userData.relic&&showItem(member.asset.root,made)
    return {...made,key:member.key,god:member.god,item,dispose(){item&&[item.material].flat().forEach(m=>m.dispose());made.dispose()}}
  }
  function useRoom(next){
    if(next===room)return
    fxChoreo.clear(room?.lights)
    if(room){scene.remove(room.root);room.dispose()}
    room=next
    roomSwapped=true
    scene.add(room.root)
  }
  // Take over the stage at once, without a walk.
  function cast(member){
    board?.dispose();board=null
    nextRoom?.dispose();nextRoom=null
    leave(lead);lead=member
    useRoom(dress(member))
  }
  function prepare({guide,detail}){
    const god=guide.id,lean=detail==='Lean',variant=god+'-'+lean
    if(variant===key)return
    key=variant
    if(job&&!job.done&&job.key===variant){                             // the room did not wait for him
      job.bring=false
      if(!job.hand&&!job.splitStage)source='loading'
      return
    }
    if(lead?.alive&&lead.key===variant){                              // he is here already: the room has caught up
      if(job&&!job.done&&!job.bring)job=null
      source=lean?'glb-lean':'glb-full'                               // whatever was being fetched meanwhile
      return
    }
    if(play?.kind==='hand'&&other?.key===variant){            // he has just taken the work: the room is about him now
      [lead,other]=[other,lead]
      return
    }
    if(play?.kind==='split'&&lead?.key===variant)return       // godA has claimed the room after the split
    if(play?.kind!=='change')endPlay()
    const want={key:variant,god,lean,light:guide.light,guide}
    if(!lead)cast(join(want,CARVED.includes(god)?createGuide(THREE,{god,lean}):emptyPlace(),false))
    source='loading'
    ask(want)
  }
  // The user chose `guide`: fetch him while the room stays as it is. The room is told when the stage becomes his.
  function bring(guide,s){
    if(closed||!open||hidden||!lead?.alive)return false
    prepare(s)
    const lean=s.detail==='Lean',want={key:guide.id+'-'+lean,god:guide.id,lean,light:guide.light,guide,bring:true}
    if(play?.kind!=='change')endPlay()
    if(lead.key===want.key){
      job=null
      if(play?.told!==undefined||!play)taken({guide})
    }else if(job&&!job.done&&job.key===want.key)job.bring=true
    else ask(want)
    return true
  }
  // One pack is opened at a time and only the newest wish counts, so quick clicking opens the first and the last.
  function ask(want){
    job=want
    sendOff()
    if(!loading)load()
  }
  async function load(){
    loading=true
    while(job&&!job.done){
      const now=job
      let asset=null
      try{asset=await readGuide(now.god,now.lean)}catch{}
      if(closed||now!==job){asset?.dispose();continue}
      now.done=true
      arrive(now,asset)
      invalidate()
    }
    loading=false
  }
  function arrive(want,asset){
    if(want.splitStage==='A'){
      if(!asset||play?.kind!=='split'){endPlay();return}
      // M11: dispose Genie's pack BEFORE loading godB so at most 2 packs are ever held.
      const savedLean=lead.lean
      leave(lead)
      lead=join(want,asset,true)
      nextRoom?.dispose();nextRoom=dress(lead)
      upload(lead,nextRoom)
      play.stage='loadB'
      ask({key:play.godB.id+'-'+savedLean,god:play.godB.id,lean:savedLean,light:play.godB.light,splitStage:'B',guide:play.godB})
      return
    }
    if(want.splitStage==='B'){
      if(play?.kind!=='split'){asset?.dispose();return}
      if(!asset){dressUp();taken(play);endPlay();return}
      other=join(want,asset,true)
      upload(other)
      const reach=member=>{
        const {root}=member.asset,palm=new THREE.Vector3()
        root.position.set(0,.02,0);root.rotation.y=0
        member.asset.pose(0,0,{act:{name:member===lead?'TAKE':'GIVE',time:.7,weight:1}})
        return member.asset.freeHand(palm).z
      }
      play.stage='run'
      play.plan=splitPlan({reach:reach(lead)+reach(other)+.3})
      return
    }
    if(want.hand){
      if(!asset){taken(play);end();return}                   // the room selects him; his missing pack is reported there
      other=join(want,asset,true)
      nextRoom=dress(other)
      upload(other,nextRoom)
      // The palms should meet: measure how far each of them really reaches.
      const reach=member=>{
        const {root}=member.asset,palm=new THREE.Vector3()
        root.position.set(0,.02,0);root.rotation.y=0
        member.asset.pose(0,0,{act:{name:member===lead?'GIVE':'TAKE',time:.8,weight:1}})
        return member.asset.freeHand(palm).z
      }
      Object.assign(play,{giver:lead,taker:other,plan:handPlan({giver:lead.asset.work,taker:asset.work,reach:reach(lead)+reach(other)+.3})})
      return
    }
    if(!asset){
      const stand=CARVED.includes(want.god)?createGuide(THREE,want):emptyPlace()
      play=null;cast(join(want,stand,false))
      source='local-fallback'
      key=want.key;taken({guide:want.guide})
      return
    }
    source=want.lean?'glb-lean':'glb-full'
    const fresh=join(want,asset,true)
    if(open&&lead.alive&&lead.god!==want.god&&!hidden){
      const {position,rotation}=lead.asset.root
      other=lead;lead=fresh
      nextRoom?.dispose();nextRoom=dress(fresh)
      play={kind:'change',guide:want.guide,plan:changePlan({x:position.x,z:position.z,yaw:rotation.y})}
    }else{
      hidden||=!lead.alive
      play=null;cast(fresh)
      key=want.key;taken({guide:want.guide})
    }
    upload(fresh,nextRoom)
  }
  // Pictures and programs reach the graphics card here, before anybody starts to walk.
  function upload(member,extraRoom=null){
    for(const m of member.skins.keys())for(const field of Object.values(m))if(field?.isTexture)renderer.initTexture(field)
    if(extraRoom&&!extraRoom.root.parent){
      extraRoom.root.visible=false
      scene.add(extraRoom.root)
      renderer.compile(scene,camera)
      scene.remove(extraRoom.root)
      extraRoom.root.visible=true
    }else renderer.compile(scene,camera)
  }
  // Finish whatever is going on, now, in a valid state: the selected guide at his place, in his own room, alone.
  function end(){
    fade=null
    endPlay()
  }
  function endPlay(){
    if((job?.hand||job?.splitStage)&&!job.done)job=null
    const was=play
    if(!was)return
    if(was.kind==='split'&&was.stage!=='loadA'&&lead?.god===was.godA?.id){
      key=lead.key
      dressUp()
      taken(was)
    }
    sendOff()
    play=null
    nextRoom?.dispose();nextRoom=null
    lead?.struck?.clear();fx.draw([]);fxChoreo.clear(room?.lights)
    queueMicrotask(()=>closed||onShow(was.kind))
  }
  function taken(show){
    if(!show||show.told)return
    show.told=true
    queueMicrotask(()=>closed||onTaken(show.guide,show.kind))
  }
  // Show only. 'task': the guide does his work twice. 'hand': he hands it to `guide`, who becomes the lead
  // when the room selects him. 'split': Genie splits into [godA, godB] via vertical lightning strike (<= 2 packs held).
  function perform(kind,guide,s){
    if(!closed&&lead)prepare(s)
    if(closed||!open||hidden||!lead?.alive||!lead.asset.work||key!==lead.key||job&&!job.done)return false
    if(kind==='split'){
      const [godA,godB]=Array.isArray(guide)?guide:[]
      if(lead.god!=='genie'||!godA||!godB||godA.id===godB.id||godA.id==='genie'||godB.id==='genie')return false
      endPlay()
      play={kind:'split',stage:'loadA',guide:godA,godA,godB,plan:null,struckFlash:false,contactFlash:false}
      ask({key:godA.id+'-'+lead.lean,god:godA.id,lean:lead.lean,light:godA.light,splitStage:'A',guide:godA})
      return true
    }
    endPlay()
    if(kind==='task')play={kind,plan:taskPlan(lead.asset.work)}
    else{
      play={kind,guide,plan:null,contactFlash:false}
      ask({key:guide.id+'-'+lead.lean,god:guide.id,lean:lead.lean,light:guide.light,hand:true})
    }
    return true
  }

  // His own item, as large as the pedestal allows. It shares the pack's geometry and pictures, which the guide
  // disposes, but not its material: he may glow or stand in the dark while the pedestal does not.
  function showItem(guide,made){
    let item
    guide.traverse(node=>{if(node.userData.item)item??=node})
    const skin=Array.isArray(item.material)?item.material.map(m=>m.clone()):item.material.clone()
    const copy=new THREE.Mesh(item.geometry,skin)
    const {min,max}=new THREE.Box3().setFromBufferAttribute(item.geometry.attributes.position),size=max.clone().sub(min)
    const scale=Math.min(1.75/size.y,1.15/size.x,1/size.z)
    const [x,y,z]=made.pedestal
    copy.scale.setScalar(scale)
    copy.position.set(x-(min.x+max.x)/2*scale,y-min.y*scale,z-(min.z+max.z)/2*scale)
    made.root.add(copy)
    return copy
  }

  // The guides after the first six were never carved: without their pack only the board drawing can stand there.
  function emptyPlace(){
    const root=new THREE.Group(),figure=new THREE.Group()
    figure.name='Figure';root.add(figure)
    return {root,pose(){},dispose(){root.clear()}}
  }
  // Without a usable 3D pack the board drawing takes the sculpture's place once it has
  // loaded; the sculpture is what remains if it cannot. Poseidon keeps his sculpture.
  function dressActor(s){
    if(s.guide.id==='poseidon'||source!=='local-fallback'&&source!=='board-relief')return
    const image=s.images?.portrait
    if(image&&board?.image!==image){
      board?.dispose()
      board=createBoardFigure(THREE,{guide:s.guide,image})
      lead.asset.root.add(board.root)
      source='board-relief'
    }
    lead.asset.root.getObjectByName('Figure').visible=!board&&!!s.artError
    board?.pose(s.emotion)
  }

  // The painted night behind the temple belongs to the guide. While another guide's picture loads the last one
  // stays, and then it dissolves into the new one instead of flashing.
  const FADE_MS=1100
  let view3d=null,fade=null
  function nightSky(s,tilt){
    const night=document.createElement('canvas');night.width=w;night.height=h
    const c=night.getContext('2d',{willReadFrequently:true})
    c.setTransform(w/1200,0,0,h/675,0,0)
    drawHorizon(c,s,tilt.x,tilt.y,true)
    return night
  }
  function backdrop(s,tilt,life){
    const now={guide:s.guide,scene:s.scene,images:s.images}
    if(life&&view3d?.images&&!s.images&&!s.artError)return {...s,...view3d}
    if(life&&view3d?.images&&s.images&&view3d.guide!==s.guide)
      fade={from:nightSky({...s,...view3d},tilt),to:nightSky(s,tilt),start:life.now,x:tilt.x,y:tilt.y}
    if(fade&&(!life||life.now-fade.start>=FADE_MS||fade.x!==tilt.x||fade.y!==tilt.y||fade.to.width!==w||fade.to.height!==h))fade=null
    view3d=now
    return s
  }
  // Put one of the cast where his cue says, in the light and the pose it says.
  const still={...HOME,walk:0,strides:0,shade:1}
  // The room is about the next guide already and his pack still opens: he who was here must not stand, or glow, under that name.
  const stranger=s=>source==='loading'&&lead.god!==s.guide.id
  // What the room would name but does not show: a pedestal nobody's thing stands on, or a place where the guide is missing.
  function absent(s){
    const figure=lead.asset.root,none=[]
    // On a walk he may be out of sight for a moment. A split is still named after the Genie when only his two halves are left.
    const here=play?.plan?play.kind!=='split'||lead.god===s.guide.id:figure.visible
    if(!here||stranger(s)||!lead.alive&&!board&&!(CARVED.includes(lead.god)&&figure.getObjectByName('Figure')?.visible))none.push('guide')
    if(room.god!==s.guide.id||!room.item&&!room.root.userData.relic)none.push('prop')
    return none
  }
  function place(member,cue,s,seconds,life){
    const {root}=member.asset
    root.visible=!cue.hidden&&cue.shade>.03&&!(member===lead&&stranger(s))
    root.position.set(cue.x,member.alive?.02:.18,cue.z)
    root.rotation.y=cue.yaw
    if(member.dim!==cue.shade){
      member.dim=cue.shade
      for(const [m,colour] of member.skins)m.color.copy(colour).multiplyScalar(cue.shade)
    }
    member.asset.pose(s.emotion,seconds,life?{...life,strides:cue.strides,walk:cue.walk,act:cue.act}:undefined)
    member.asset.glow?.(.6*(cue.glow??0),member.light)
  }
  // The light of this moment: his item's blows, the parcel between two palms, the change on the pedestal,
  // plus promoted choreography FX (lightning cleave, shockwave, mist, high-five convergence).
  const palms=[new THREE.Vector3(),new THREE.Vector3()],blend=new THREE.Color(),fxSpot=new THREE.Vector3(),violet=new THREE.Color('#b79aff')
  function light(cue,pairs,life,s,isTree=false){
    const bursts=[],choreo=[]
    for(const [member,{blows=[]}={}] of pairs)for(const {id,age} of blows){
      const {kind}=member.asset.work,follows=kind==='glow'||kind==='orbit'
      let at=member.struck.get(id)
      if(!at||follows)member.struck.set(id,at=member.asset.itemPoint(at??new THREE.Vector3()))   // sparks stay where the blow fell
      if(kind==='ripple')at.y=.1
      bursts.push({kind,age,at,colour:member.light})
    }
    if(cue.parcel){
      const {way,size,age}=cue.parcel,[a,b]=palms
      play.giver.asset.freeHand(a);play.taker.asset.freeHand(b)
      a.lerp(b,way).y+=.16+.22*Math.sin(Math.PI*way)
      bursts.push({kind:'parcel',age,at:a,size:1.35*size,colour:blend.copy(play.giver.light).lerp(play.taker.light,way)})
    }
    if(cue.contact!=null){
      const mA=play.kind==='split'?lead:play.giver,mB=play.kind==='split'?other:play.taker
      if(mA?.alive&&mB?.alive){
        const [a,b]=palms
        mA.asset.freeHand(a);mB.asset.freeHand(b)
        a.lerp(b,.5).y+=.22
        if(life&&!play.contactFlash){play.contactFlash=true;fxChoreo.triggerFlash(life.now,220)}
        choreo.push({kind:'converge',age:cue.contact,at:a.clone(),colour:blend.copy(mA.light).lerp(mB.light,.5)})
      }
    }
    if(cue.bolt!=null&&play?.plan?.center){
      const {x,z}=play.plan.center
      if(life&&!play.struckFlash){play.struckFlash=true;fxChoreo.triggerFlash(life.now,240)}
      choreo.push({kind:'lightning',age:cue.bolt,at:fxSpot.set(x,0,z).clone(),colour:violet})
    }
    if(cue.shockwave!=null&&play?.plan?.center){
      const {x,z}=play.plan.center
      choreo.push({kind:'shockwave',age:cue.shockwave,at:fxSpot.set(x,0,z).clone(),colour:violet})
    }
    if(cue.mist!=null&&play?.plan?.spots){
      const {godA,godB}=play.plan.spots
      choreo.push({kind:'mist',age:cue.mist,at:new THREE.Vector3(godA.x,0,godA.z),colour:lead?.light??violet})
      choreo.push({kind:'mist',age:cue.mist,at:new THREE.Vector3(godB.x,0,godB.z),colour:other?.light??violet})
    }
    if(cue.spark!=null)bursts.push({kind:'veil',age:cue.spark,life:900,at:room.anchors.prop,colour:(play.taker??lead).light})
    fx.draw(bursts)
    const ambient={enabled:!isTree&&!s?.reduced&&!s?.calm&&s?.focus==='wide',t:life?.breathing??0,breathe:life?.breathe??0,lean:s?.detail==='Lean',colour:lead?.light??violet}
    fxChoreo.draw(choreo,{now:life?.now??0,lights:room?.lights,reduced:!!(s?.reduced||s?.calm),ambient})
  }
  // Pose the whole stage for this moment. Returns whether something began or ended, which wakes the guide's breath.
  function direct(s,isTree,seconds,life){
    let woke=false
    if(lead.alive){
      if(isTree||stranger(s))hidden=true
      else if(hidden){
        hidden=false;woke=true
        if(open&&s.focus==='wide'&&!play)play={kind:'change',plan:changePlan(null)}
      }
    }
    const ambient={enabled:!isTree&&!s?.reduced&&!s?.calm&&s?.focus==='wide',t:life?.breathing??0,breathe:life?.breathe??0,lean:s?.detail==='Lean',colour:lead?.light??violet}
    if(play?.kind==='split'&&!play.plan){
      // Loading godA (stage 'loadA') or godB behind condensed Genie cloud (stage 'loadB').
      const condensing=play.stage==='loadB'
      if(condensing){
        lead.asset.root.visible=false
        genieCloud.update({visible:!isTree,anchor:{x:-1.95,y:.02,z:1.65},yaw:0,t:life?.breathing??0,breathe:1,condense:1,emotion:s.emotion,calm:s.calm,reduced:s.reduced,splitting:true,colour:violet,lean:s.detail==='Lean'})
      }else{
        place(lead,still,s,seconds,life)
        genieCloud.update({visible:!isTree&&lead.asset.root.visible,anchor:lead.asset.root.position,yaw:lead.asset.root.rotation.y,t:life?.breathing??0,breathe:1,condense:.55,emotion:s.emotion,calm:s.calm,reduced:s.reduced,splitting:true,colour:lead.light,lean:s.detail==='Lean'})
      }
      fxChoreo.draw([],{now:life?.now??0,lights:room?.lights,reduced:!!(s?.reduced||s?.calm),ambient})
      return woke
    }
    let cue=null
    if(play?.plan){
      cue=play.plan.at(life.now-(play.start??=life.now))
      if(cue.done||play.kind==='hand'&&!cue.giver&&lead===play.giver){endPlay();cue=null;woke=true}
    }
    if(!cue){
      place(lead,still,s,seconds,life)
      fxChoreo.draw([],{now:life?.now??0,lights:room?.lights,reduced:!!(s?.reduced||s?.calm),ambient})
      genieCloud.update({
        visible:!isTree&&lead.alive&&lead.god==='genie'&&lead.asset.root.visible,
        anchor:lead.asset.root.position,yaw:lead.asset.root.rotation.y,
        t:life?.breathing??0,breathe:life?.breathe??0,condense:0,
        emotion:s.emotion,calm:s.calm,reduced:s.reduced,colour:lead.light,lean:s.detail==='Lean',
      })
      return woke
    }
    if(cue.taken)taken(play)
    if(cue.dress)dressUp()
    const mine=play.kind==='split'?cue.godA:play.kind!=='hand'?cue.lead:lead===play.taker?cue.taker:cue.giver
    const theirs=play.kind==='split'?cue.godB:play.kind!=='hand'?cue.other:lead===play.taker?cue.giver:cue.taker
    place(lead,mine,s,seconds,life)
    if(theirs&&other)place(other,theirs,s,seconds,life)
    else sendOff()
    const showSplitCloud=play.kind==='split'&&(cue.condense??0)>.04
    const showGenieAura=!isTree&&(showSplitCloud||(lead.alive&&lead.god==='genie'&&lead.asset.root.visible))
    genieCloud.update({
      visible:showGenieAura,
      anchor:showSplitCloud?{x:play.plan.center.x,y:.02,z:play.plan.center.z}:lead.asset.root.position,
      yaw:showSplitCloud?0:lead.asset.root.rotation.y,
      t:life?.breathing??0,breathe:showSplitCloud?1:(life?.breathe??0),
      condense:showSplitCloud?cue.condense:0,
      emotion:s.emotion,calm:s.calm,reduced:s.reduced,
      splitting:showSplitCloud,contact:cue.contact!=null,colour:showSplitCloud?violet:lead.light,lean:s.detail==='Lean',
    })
    light(cue,[[lead,mine],...(other?[[other,theirs]]:[])],life,s,isTree)
    return woke
  }

  function render(c,s,tilt,graph,poseSeconds,life=null){
    frame++
    if(closed||gl.isContextLost())throw Error('Renderer offline')
    const view=s.focus,isTree=graph!==null
    open=!!life&&!isTree&&!s.workspace&&(view==='wide'||view==='guide')
    if(play&&(!open||(play.kind==='hand'||play.kind==='split')&&view!=='wide'))end()
    prepare(s)
    dressActor(s)
    const targetW=c.canvas.width,targetH=c.canvas.height
    if(w!==targetW||h!==targetH){
      renderer.setSize(w=targetW,h=targetH,false)
    }
    const aspect=s.aspect
    warmCharts(s.world,aspect)
    viewingReel=view==='scenes'&&!!s.images
    if(reel&&reel.image!==s.images?.prints){reel.dispose();reel=null}
    if(viewingReel){
      reel??=createReel(THREE,s.guide,s.images.prints)
      reel.draw(renderer,s,tilt)
      drawHorizon(c,{...s,images:null},tilt.x,tilt.y,true)
      c.drawImage(canvas,0,0,1200,675)
      return {anchors:{},source:'scene-reel',triangles:renderer.info.render.triangles,drawCalls:renderer.info.render.calls}
    }
    const woke=direct(s,isTree,poseSeconds,life)
    aim.copy(origin)
    let radius=11.35
    if(isTree){aim.set(.68,3.08,.27);radius=8.7}
    else if(view==='guide'){aim.set(-2.32,2.55,1.13);radius=6.82}
    else if(view==='prop'){aim.copy(room.anchors.prop);radius=5.2}
    else if(s.workspace){
      const {target,orbit}=s.workspace
      aim.copy(target==='guide'?guideAnchor:room.anchors[target])
      if(target==='guide')aim.y=2.19
      radius=target==='book'?6.2:target==='tree'?8.6:8
      aim.x+=Math.sin(orbit)*.23
    }
    const near=play?.plan&&play.start!==undefined?play.plan.at(life.now-play.start).near??0:0
    if(near){aim.lerp(pairAim,near);radius+=(8-radius)*near}      // both guides, from a little closer
    radius+=s.entrance*1.9
    const yaw=tilt.x*(isTree?.23:.33)+(s.workspace?.orbit??0)
    const book=s.workspace?.target==='book'&&!isTree
    if(book)radius=3.6+s.entrance*1.3
    eye.set(Math.sin(yaw)*radius,(book?2.69:.72)-tilt.y*1.48,Math.cos(yaw)*radius).add(aim)
    camera.position.copy(eye);camera.lookAt(aim)
    camera.aspect=aspect
    camera.fov=THREE.MathUtils.radToDeg(2*Math.atan(Math.tan(Math.PI/12)*
      Math.max(1,(view==='wide'&&!isTree&&!s.workspace?1.58:1.12)/aspect)))
    camera.updateProjectionMatrix()
    camera.updateMatrixWorld()
    // The World tree shows the living tree behind its chart; the guide steps out of the way.
    const {alive}=lead
    if(isTree||!alive&&source==='loading')lead.asset.root.visible=false      // the carved stand-in is for a missing pack only
    renderer.render(scene,camera)
    roomSwapped=false
    const cells=alive&&!isTree?actorCells(s.cols,s.rows):was=null
    const drawn={source,absent:isTree?[]:absent(s),triangles:renderer.info.render.triangles,drawCalls:renderer.info.render.calls}
    const behind=backdrop(s,tilt,isTree?null:life)
    if(life?.partly){
      if(cells)readCells(cells,{...behind,tiltX:tilt.x,tiltY:tilt.y},(area,pixels)=>life.partly(area,pixels,drawn))
      return {alive:true,arrived:woke}
    }
    sky=null
    if(fade){
      const t=(life.now-fade.start)/FADE_MS
      c.drawImage(fade.from,0,0,1200,675)
      c.globalAlpha=t*t*(3-2*t);c.drawImage(fade.to,0,0,1200,675);c.globalAlpha=1
    }else drawHorizon(c,behind,tilt.x,tilt.y,true)
    c.drawImage(canvas,0,0,1200,675)
    let anchors={guide:projected(guideAnchor,camera)}
    for(const [name,pos] of Object.entries(room.anchors))anchors[name]=projected(pos,camera)
    let triangles=renderer.info.render.triangles,drawCalls=renderer.info.render.calls
    if(graph){
      anchors=drawChart(c,graph,tilt,aspect,s.entrance)
      triangles+=renderer.info.render.triangles
      drawCalls+=renderer.info.render.calls
    }
    return {anchors,source,absent:drawn.absent,triangles,drawCalls,glyph:graph?glyphNow:undefined,alive:alive&&!isTree,arrived:woke}
  }

  // The cells everything that moves covers now or covered last time, as [left, top, right, bottom].
  const spot=new THREE.Vector3()
  let was=null
  function* covered(){
    for(const member of [lead,other])if(member?.alive&&member.asset.root.visible)yield* member.asset.outline(spot)
    yield* fx.outline(spot)
    yield* fxChoreo.outline(spot)
    yield* genieCloud.outline(spot)
  }
  function actorCells(cols,rows){
    let [l,t,r,b]=[1,1,0,0]
    const tall=.5/Math.tan(THREE.MathUtils.degToRad(camera.fov/2))
    for(const [point,radius] of covered()){
      const [x,y]=projected(point,camera),v=radius*tall/point.distanceTo(camera.position),h=v/camera.aspect
      l=Math.min(l,x-h);r=Math.max(r,x+h);t=Math.min(t,y-v);b=Math.max(b,y+v)
    }
    const now=[Math.floor(l*cols),Math.floor(t*rows),Math.ceil(r*cols),Math.ceil(b*rows)].map((v,i)=>Math.max(0,Math.min(i%2?rows:cols,v)))
    const both=was?now.map((v,i)=>i<2?Math.min(v,was[i]):Math.max(v,was[i])):null
    was=now
    return both&&both[2]>both[0]&&both[3]>both[1]?both:null
  }

  // Fetch just those cells without making the page wait for the graphics card: local models
  // may be keeping it busy. The answer comes a moment later, laid over the night sky.
  // Chrome now and then says so a third of a second late, long after the card is done. After LATE_MS we read anyway,
  // which then costs a millisecond. Should such a read really have to wait, the card is busy: be patient again.
  const LATE_MS=50
  let pack=null,held=0,reading=false,sky=null,busy=false
  function readCells([l,t,r,b],s,done){
    const cw=w/s.cols,ch=h/s.rows,x=l*cw,y=t*ch,pw=(r-l)*cw,ph=(b-t)*ch,bytes=pw*ph*4
    gl.bindBuffer(gl.PIXEL_PACK_BUFFER,pack??=gl.createBuffer())
    if(bytes>held)gl.bufferData(gl.PIXEL_PACK_BUFFER,held=bytes,gl.STREAM_READ)
    gl.readPixels(x,h-y-ph,pw,ph,gl.RGBA,gl.UNSIGNED_BYTE,0)
    gl.bindBuffer(gl.PIXEL_PACK_BUFFER,null)
    const fence=gl.fenceSync(gl.SYNC_GPU_COMMANDS_COMPLETE,0)
    gl.flush()
    reading=true
    if(!sky){
      const back=document.createElement('canvas');back.width=w;back.height=h
      const c=back.getContext('2d',{willReadFrequently:true})
      c.setTransform(w/1200,0,0,h/675,0,0);c.fillStyle='#060411';c.fillRect(0,0,1200,675)
      drawHorizon(c,s,s.tiltX,s.tiltY,true)
      sky=new Uint32Array(c.getImageData(0,0,w,h).data.buffer)
    }
    const under=sky,W=w,asked=performance.now()
    const look=()=>{
      if(closed||gl.isContextLost()){reading=false;return}
      const from=performance.now(),late=from-asked>LATE_MS,ready=gl.clientWaitSync(fence,0,0)!==gl.TIMEOUT_EXPIRED
      if(!ready&&(busy||!late)){setTimeout(look,2);return}
      gl.deleteSync(fence)
      const raw=new Uint32Array(pw*ph),out=new Uint32Array(pw*ph)
      gl.bindBuffer(gl.PIXEL_PACK_BUFFER,pack)
      gl.getBufferSubData(gl.PIXEL_PACK_BUFFER,0,raw)
      if(!ready)busy=performance.now()-from>20
      else if(!late)busy=false
      gl.bindBuffer(gl.PIXEL_PACK_BUFFER,null)
      reading=false
      for(let j=0;j<ph;j++)for(let i=0,from=(ph-1-j)*pw,to=j*pw,at=(y+j)*W+x;i<pw;i++){
        const p=raw[from+i],hole=255-(p>>>24)
        if(!hole){out[to+i]=p;continue}
        const q=under[at+i],mix=n=>Math.min(255,(p>>n&255)+((q>>n&255)*hole/255+.5|0))
        out[to+i]=0xff000000|mix(16)<<16|mix(8)<<8|mix(0)
      }
      done([l,t,r,b],out)
    }
    setTimeout(look,1)
  }

  const ray=new THREE.Raycaster()
  function pick(x,y){
    if(!lead||closed||!room)return
    if(viewingReel)return reel?.pick(x,y)
    ray.setFromCamera({x:x*2-1,y:1-y*2},camera)
    const hit=firstShown(ray.intersectObject(lead.asset.root,true))
    const point=new THREE.Vector3()
    let best=hit?.distance??Infinity,name=hit?'guide':null
    for(const [id,box] of Object.entries(room.zones||{})){
      if(!box||!ray.ray.intersectBox(box,point))continue
      const distance=point.distanceTo(ray.ray.origin)
      if(distance<best){best=distance;name=id}
    }
    return name
  }
  function dispose(){
    if(closed)return
    closed=true
    job=null
    detach()
    board?.dispose()
    leave(lead);leave(other)
    room?.dispose();nextRoom?.dispose()
    fx.dispose()
    fxChoreo.dispose()
    genieCloud.dispose()
    for(const item of charts.values())item.dispose()
    charts.clear()
    chart=null
    reel?.dispose()
    scene.clear()
    renderer.dispose()
    if(!gl.isContextLost())renderer.forceContextLoss()
    canvas.width=canvas.height=1
  }
  return {render,dispose,pick,perform,bring,end,
    get moving(){return !!play?.plan||play?.kind==='split'||!!fade||fxChoreo.flashing},
    /** Whether more than the guides changes in the next frame (forces full-frame redraw). */
    get fading(){return !!fade||roomSwapped||fxChoreo.flashing||play?.kind==='split'||(play?.kind==='hand'&&play.start!==undefined&&play.plan?.at(performance.now()-play.start)?.contact!=null)},
    /** Whether the camera itself travels at this moment: only then must the whole view be drawn again. */
    sweeping:now=>play?.start!==undefined&&!!play.plan?.at(now-play.start)?.sweeping,
    get offline(){return !closed&&gl.isContextLost()},
    get alive(){return !!lead?.alive},get reading(){return reading},
    get held(){return [lead,other].filter(m=>m?.alive).length+loading},
    retry(){if(source==='local-fallback'||source==='board-relief')key=''}}
}
