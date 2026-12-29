import * as T from 'spatial-three'
import {createSuite} from '../index.js'
import {installSuiteControls} from '../controls.js'
import {offlineHands} from '../camera.js'
import {createVillage} from './village.js'

const el = id=>document.getElementById(id)
const canvas=el('field'),notice=el('notice')
const dev=location.hash.includes('dev')
const lean=location.search.includes('lean') || (navigator.maxTouchPoints>0 && Math.min(screen.width,screen.height)<1024)
const reduced=matchMedia('(prefers-reduced-motion: reduce)').matches
function run() {
  const renderer=new T.WebGLRenderer({canvas,antialias:!lean,powerPreference:lean?'default':'high-performance',preserveDrawingBuffer:dev})
  renderer.shadowMap.enabled=!lean
  renderer.shadowMap.type=T.PCFShadowMap
  const scene=new T.Scene(), camera=new T.PerspectiveCamera(60,1,.055,180)
  const village=createVillage(T,scene,lean),view=el('view'),stick=el('stick'),knob=el('knob')
  const keys=new Set(),stickAxis=new T.Vector2(),dir=new T.Vector3(),walk=new T.Vector3(),feet=new T.Vector3()
  const eye=1.72,spawn=new T.Vector3(.5,eye,9.45),start=new T.Vector3(-2.98,2.33,-.22)
  const pos=new T.Vector3(),look=new T.Quaternion()
  let night=false,overview=false,controls,raf,clock=0,last=performance.now(),running=true
  let yaw=0,pitch=0
  camera.rotation.order='YXZ'
  function aim(at) {
    camera.lookAt(at)
    yaw=camera.rotation.y
    pitch=camera.rotation.x
    camera.updateMatrixWorld()
  }
  camera.position.copy(spawn)
  aim(start)
  const suite=createSuite({
    THREE:T,renderer,camera,scene,lean,reduced,depthRange:32,sun:[-.28,.4,-.93],
    onChange:msg=>controls?.say(msg),
    move(to) {
      if(overview || !village.canStand(to.x,to.z)) return false
      camera.position.copy(to)
      camera.position.y+=eye
      return true
    }
  })
  const hands=offlineHands(suite,msg=>controls?.say(msg))
  function step() {
    camera.getWorldDirection(dir)
    dir.y=0
    dir.normalize()
    feet.copy(camera.position)
    feet.y=0
    // Stop short of buildings even though no intermediate pose is drawn.
    let max=0
    for(let i=1;i<=24;i++) {
      walk.copy(feet).addScaledVector(dir,i*.25)
      if(!village.canStand(walk.x,walk.z)) break
      max=i*.25
    }
    return max>=.75 && suite.flashStep(walk.copy(feet).addScaledVector(dir,max),feet)
  }
  function dayToggle() {
    night=!night
    village.lighting(night)
    controls.configure({moonlight:night})
    return night
  }
  suite.configure({mode:'ascii',build:true,spells:true,flash:true,clouds:true,cell:lean?6:7})
  suite.wizard.setPiece('chair')
  controls=installSuiteControls({suite,canvas,step,...hands,dayToggle,standalone:true,
    onToggle:state=>{if(!state.spells && !state.build) hands.stop()}
  })
  function changeView() {
    overview=!overview
    if(overview) {
      pos.copy(camera.position)
      look.copy(camera.quaternion)
      camera.position.set(13.4,12.1,17.5)
      aim(new T.Vector3(-1.2,1,-3))
    } else {
      camera.position.copy(pos)
      camera.quaternion.copy(look)
      yaw=camera.rotation.y
      pitch=camera.rotation.x
    }
    camera.updateMatrixWorld()
    view.setAttribute('aria-pressed',String(overview))
    view.querySelector('span').textContent=overview?'Return':'Overlook'
    stick.hidden=overview
  }
  view.addEventListener('click',changeView)
  function fit() {
    const w=innerWidth,h=innerHeight
    const budget=lean?1050000:3850000
    renderer.setPixelRatio(Math.min(devicePixelRatio,lean?1.45:1.75,Math.sqrt(budget/(w*h))))
    renderer.setSize(w,h,false)
    camera.aspect=w/h
    camera.fov=w/h<.9?73:60
    camera.updateProjectionMatrix()
  }
  addEventListener('resize',fit)
  fit()
  addEventListener('keydown',e=>{
    if(e.altKey || e.metaKey || e.ctrlKey || /INPUT|SELECT|TEXTAREA/.test(e.composedPath()[0]?.tagName)) return
    if(!e.repeat && e.code==='KeyV') changeView()
    keys.add(e.code)
    if(e.code.startsWith('Arrow')) e.preventDefault()
  })
  addEventListener('keyup',e=>keys.delete(e.code))
  addEventListener('blur',()=>{keys.clear();stopStick();drag=null})
  let drag=null,stickId=null
  function rotate(x,y) {
    if(suite.frozen) return
    yaw+=x
    pitch=T.MathUtils.clamp(pitch+y,-1.48,1.43)
    camera.rotation.set(pitch,yaw,0,'YXZ')
    camera.updateMatrixWorld()
  }
  canvas.addEventListener('contextmenu',e=>e.preventDefault())
  canvas.addEventListener('pointerdown',e=>{
    if(e.button===2) { controls.run('restyle');return }
    if(e.button!==0 || drag) return
    canvas.setPointerCapture(e.pointerId)
    drag={id:e.pointerId,x:e.clientX,y:e.clientY,travel:0}
  })
  canvas.addEventListener('pointermove',e=>{
    if(drag?.id!==e.pointerId) return
    const x=e.clientX-drag.x,y=e.clientY-drag.y
    drag.x=e.clientX;drag.y=e.clientY
    drag.travel+=Math.hypot(x,y)
    const rate=2.35/Math.max(480,Math.min(innerWidth,innerHeight))
    rotate(-x*rate,-y*rate)
  })
  canvas.addEventListener('pointerup',e=>{
    if(drag?.id!==e.pointerId) return
    if(drag.travel<5) {
      const active=suite.state
      if(active.spells && (active.wizard.charging || !active.build || active.wizard.tool==='palm')) controls.run('charge')
      else if(active.build) controls.run('place')
    }
    drag=null
  })
  canvas.addEventListener('lostpointercapture',()=>{drag=null})
  function moveStick(e) {
    if(e.pointerId!==stickId) return
    const rect=stick.getBoundingClientRect()
    const rad=rect.width*.31
    stickAxis.set((e.clientX-rect.left-rect.width*.5)/rad,(e.clientY-rect.top-rect.height*.5)/rad).clampLength(0,1)
    knob.style.transform=`translate(${stickAxis.x*rad}px,${stickAxis.y*rad}px)`
  }
  function stopStick() {
    stickId=null
    stickAxis.set(0,0)
    knob.style.transform=''
  }
  stick.addEventListener('pointerdown',e=>{
    if(stickId!==null) return
    stick.setPointerCapture(e.pointerId)
    stickId=e.pointerId
    moveStick(e)
  })
  stick.addEventListener('pointermove',moveStick)
  stick.addEventListener('lostpointercapture',stopStick)
  const axis=(a,b)=>Number(keys.has(a))-Number(keys.has(b))
  function input(dt) {
    if(controls.busy) return
    const dx=axis('ArrowLeft','ArrowRight'),dy=axis('ArrowUp','ArrowDown')
    if(dx || dy) rotate(dx*1.65*dt,dy*1.4*dt)
    if(overview) return
    const f=axis('KeyW','KeyS')-stickAxis.y, r=axis('KeyD','KeyA')+stickAxis.x
    if(!f && !r) return
    const speed=(keys.has('ShiftLeft')?6.4:3.6)*dt/Math.max(1,Math.hypot(f,r))
    const p=camera.position
    const x=p.x+(r*Math.cos(yaw)-f*Math.sin(yaw))*speed
    const z=p.z-(f*Math.cos(yaw)+r*Math.sin(yaw))*speed
    if(village.canStand(x,p.z)) p.x=x
    if(village.canStand(p.x,z)) p.z=z
  }
  function draw(dt) {
    if(!suite.frozen) {
      input(dt)
      if(!reduced) clock+=dt
      village.update(clock)
    }
    suite.update(dt)
    suite.render()
    controls.tick()
  }
  function frame(t) {
    if(!running) return
    draw(Math.min(.075,Math.max(0,(t-last)/1000)))
    last=t
    raf=requestAnimationFrame(frame)
  }
  function pause() {running=false;cancelAnimationFrame(raf)}
  function resume() {if(!running){running=true;last=performance.now();raf=requestAnimationFrame(frame)}}
  if(dev) window.spellcraft={T,suite,controls,camera,renderer,scene,village,step,aim,draw,pause,resume,hands}
  addEventListener('pagehide',e=>{
    pause()
    hands.stop()
    if(!e.persisted){controls.dispose();suite.dispose();renderer.dispose()}
  })
  addEventListener('pageshow',e=>{if(e.persisted) resume()})
  addEventListener('visibilitychange',()=>{if(document.hidden) hands.stop()})
  frame(last)
  notice.hidden=true
}
try {run()} catch(e) {
  notice.textContent='Windmill Hollow needs WebGL 2. '+e.message
  throw e
}