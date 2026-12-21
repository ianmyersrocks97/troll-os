// WebGL2 is a source for the same glyph compositor as the lower projections.
// It is never used for the six physics boards, and never owns an animation loop.
import * as THREE from 'spatial-three'
import {GLTFLoader} from 'spatial-loader'
import {bindContextRecovery} from '../powervr-agui-adapter.mjs'
import {createTemple} from './temple.mjs'
import {createGuide} from './guide.mjs'
import {createOrrery} from './orrery.mjs'
import {branchLayout,chartFx} from './navigation.mjs'
import {chartIdentity, pruneCharts} from './chart-cache.mjs'
import {progressOf, createFlow, applyStep, glyphAmount} from './tree-fx.mjs'
import {createReel} from './scene-reel.mjs'
import {loadGuidePack} from './pack.mjs'
import {drawHorizon} from './relief.mjs'

async function readGuide(lean){
  const id=lean?'poseidon-lean':'poseidon-full'
  const text=document.getElementById(id)?.content.textContent
  if(!text||text.length>5600000)throw Error('Guide unavailable')
  const bytes=Uint8Array.fromBase64?Uint8Array.fromBase64(text):Uint8Array.from(atob(text),c=>c.charCodeAt(0))
  return loadGuidePack(THREE,GLTFLoader,bytes.buffer)
}

const projected=(pos,camera)=>{
  const p=pos.clone().project(camera)
  return [(p.x+1)/2,(1-p.y)/2]
}

export function createSpace({invalidate,onLost,onRestored}){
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
  const guideAnchor=new THREE.Vector3(-2.33,.86,1.14)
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
    c.fillStyle='#080410bc';c.fillRect(0,0,1200,675)
    c.drawImage(canvas,0,0,1200,675)
    glyphNow=glyphAmount(entrance,fx)
    return Object.fromEntries(Object.entries(chart.anchors).map(([id,p])=>[id,projected(p,chartCamera)]))
  }
  const detach=bindContextRecovery(canvas,{onLost,onRestored})
  let actor,room,serial=0,key='',source='sculpture',w=0,h=0,closed=false

  function putActor(asset){
    if(actor){scene.remove(actor.root);actor.dispose()}
    actor=asset
    actor.root.position.set(-2.32,.18,1.07)
    actor.root.rotation.y=.11
    scene.add(actor.root)
  }
  function prepare({guide,detail}){
    const god=guide.id,lean=detail==='Lean'
    const variant=god+'-'+lean
    if(variant===key)return
    const ticket=++serial
    key=variant
    room?.dispose()
    room=createTemple(THREE,{god,lean})
    scene.add(room.root)
    putActor(createGuide(THREE,{god,lean}))
    source='sculpture'
    if(god==='poseidon'){
      source='loading'
      readGuide(lean).then(loaded=>{
        if(ticket!==serial||closed){loaded.dispose();return}
        putActor(loaded)
        source=lean?'glb-lean':'glb-full'
        invalidate()
      }).catch(()=>{
        if(ticket!==serial||closed)return
        source='local-fallback'
        invalidate()
      })
    }
  }

  function render(c,s,tilt,graph,poseSeconds){
    frame++
    if(closed||gl.isContextLost())throw Error('Renderer offline')
    prepare(s)
    const targetW=c.canvas.width,targetH=c.canvas.height
    if(w!==targetW||h!==targetH){
      renderer.setSize(w=targetW,h=targetH,false)
    }
    const aspect=s.aspect
    warmCharts(s.world,aspect)
    const view=s.focus
    viewingReel=view==='scenes'&&!!s.images
    if(reel&&reel.image!==s.images?.prints){reel.dispose();reel=null}
    if(viewingReel){
      reel??=createReel(THREE,s.guide,s.images.prints)
      reel.draw(renderer,s,tilt)
      drawHorizon(c,{...s,images:null},tilt.x,tilt.y,true)
      c.drawImage(canvas,0,0,1200,675)
      return {anchors:{},source:'scene-reel',triangles:renderer.info.render.triangles,drawCalls:renderer.info.render.calls}
    }
    const isTree=graph!==null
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
    actor.pose(s.emotion,poseSeconds)
    renderer.render(scene,camera)
    drawHorizon(c,s,tilt.x,tilt.y,true)
    c.drawImage(canvas,0,0,1200,675)
    let anchors={guide:projected(guideAnchor,camera)}
    for(const [name,pos] of Object.entries(room.anchors))anchors[name]=projected(pos,camera)
    let triangles=renderer.info.render.triangles,drawCalls=renderer.info.render.calls
    if(graph){
      anchors=drawChart(c,graph,tilt,aspect,s.entrance)
      triangles+=renderer.info.render.triangles
      drawCalls+=renderer.info.render.calls
    }
    return {anchors,source,triangles,drawCalls,glyph:graph?glyphNow:undefined}
  }

  const ray=new THREE.Raycaster()
  const zones=[
    ['book',new THREE.Box3(new THREE.Vector3(-.6,1.17,.5),new THREE.Vector3(.82,1.69,1.76))],
    ['prop',new THREE.Box3(new THREE.Vector3(2.29,.3,-.13),new THREE.Vector3(4,4.15,1.01))],
    ['tree',new THREE.Box3(new THREE.Vector3(-.88,1.16,-.88),new THREE.Vector3(2.22,5.01,.82))]
  ]
  function pick(x,y){
    if(!actor||closed)return
    if(viewingReel)return reel?.pick(x,y)
    ray.setFromCamera({x:x*2-1,y:1-y*2},camera)
    const hit=ray.intersectObject(actor.root,true)[0]
    const point=new THREE.Vector3()
    let best=hit?.distance??Infinity,name=hit?'guide':null
    for(const [id,box] of zones){
      if(!ray.ray.intersectBox(box,point))continue
      const distance=point.distanceTo(ray.ray.origin)
      if(distance<best){best=distance;name=id}
    }
    return name
  }
  function dispose(){
    if(closed)return
    closed=true
    serial++
    detach()
    actor?.dispose()
    room?.dispose()
    for(const item of charts.values())item.dispose()
    charts.clear()
    chart=null
    reel?.dispose()
    scene.clear()
    renderer.dispose()
    if(!gl.isContextLost())renderer.forceContextLoss()
    canvas.width=canvas.height=1
  }
  return {render,dispose,pick,retry(){if(source==='local-fallback')key=''}}
}
