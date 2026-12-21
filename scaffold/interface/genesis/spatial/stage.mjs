// One presentation scheduler. It wakes for input, resize, pose, or a fresh
// board. The 3D camera stays continuous, only the actor is stepped.
import {createPress,sizeFor} from './ink.mjs'
import {drawRelief} from './relief.mjs'
import {drawReel} from './scene-reel.mjs'
import {drawLinks} from './navigation.mjs'
import {createSpace} from './space.mjs'
import {createActorClock,cadenceFor,POSE_MS} from './actor-clock.mjs'

const clamp=x=>Math.max(-1,Math.min(1,x))
// Leave time for the last glyph pass and display scheduling within the
// 350 ms ready-to-ready target. The camera itself uses the shorter interval.
const travelMs=265
export function createStage(canvas,read,report){
  const press=createPress(canvas)
  let space=null, raf=0, frames=0, dead=false, lost=false, failed=false
  let drag=null, reset=null, suspended=false, entering=0
  const actor=createActorClock()
  let previous=0,beatTimer=0,spin=null
  const tilt={x:0,y:0}
  let display=null,dragged=false
  function invalidate(){
    if(!dead&&!raf&&!document.hidden&&!suspended)raf=requestAnimationFrame(paint)
  }
  // Discrete presses need one frame. Let a drag, held key or continuous
  // camera move coalesce via RAF so it cannot flood the render queue.
  function flushPress(){
    if(!raf)return
    cancelAnimationFrame(raf)
    paint(performance.now())
  }
  function fallback(reason){
    failed=true
    if(!lost){space?.dispose();space=null}
    return reason
  }
  function paint(now){
    raf=0
    if(dead||document.hidden||suspended||!canvas.isConnected)return
    const box=canvas.getBoundingClientRect()
    if(box.width<1||box.height<1)return
    const start=performance.now(),s=read(),graph=s.nodes
    if(s.reduced||s.calm||s.stopped){entering=0;reset=null;actor.stop();spin=null}
    clearTimeout(beatTimer);beatTimer=0
    const entrance=entering?Math.pow(Math.max(0,1-Math.max(0,now-entering)/travelMs),2):0
    if(entrance>0)invalidate()
    else entering=0
    let actual=s.style,reason=''
    if(reset){
      const t=Math.max(0,Math.min(1,(now-reset.time)/285))
      const d=(1-t)**3
      tilt.x=reset.x*d;tilt.y=reset.y*d
      if(t<1)invalidate();else reset=null
    }
    if(s.style==='3D'){
      if(!space&&!failed&&!lost){
        try{
          space=createSpace({invalidate,
            onLost(){lost=true;invalidate()},
            onRestored(){lost=false;failed=false;invalidate()}})
        }catch{reason=fallback('3D unavailable')}
      }
      if(!space||lost||failed){
        reason=lost?'3D interrupted':reason||'3D unavailable'
        actual='2.5D'
      }
    }
    const reel=s.focus==='scenes'
    if(!reel||actual==='2D'||actual==='Extreme ASCII')spin=null
    let turn=0
    if(spin){
      const t=Math.max(0,Math.min(1,(now-spin.start)/320))
      turn=spin.step*(1-t)**3
      if(t<1)invalidate()
      else spin=null
    }
    const view={...s,turn,entrance,style:actual,aspect:box.width/box.height}
    const cadence=cadenceFor(actual)
    const beat=actor.beat(now,cadence)
    if((actual==='3D'||actual==='2.5D')&&actor.active(now)){
      // Wake only for a new actor exposure. Camera and buttons are never
      // quantized to this clock and may invalidate us at any time. Past the
      // pose window the clock returns no delay and nothing is scheduled.
      const wait=actor.delay(performance.now(),cadence)
      if(wait!==null)beatTimer=setTimeout(()=>{beatTimer=0;invalidate()},wait)
      if(actual==='2.5D'){
        view.heldPose=beat===0?previous:beat===1&&s.emotion!==0?0:s.emotion
        view.lift=[3,6,-9,-4,1,0][beat]??0
      }
    }
    const stable=actual==='2D'||actual==='Extreme ASCII'
    const angle=stable?{x:0,y:0}:tilt
    press.resize(sizeFor(box.width,box.height,actual,s.detail))
    const c=press.ctx
    c.setTransform(c.canvas.width/1200,0,0,c.canvas.height/675,0,0)
    c.fillStyle='#060411';c.fillRect(0,0,1200,675)
    let anchors,source='illustration',triangles=0,drawCalls=0
    if(actual==='3D'){
      try{
        const poseSeconds=s.reduced||s.calm||s.stopped?0:actor.seconds(now)
        const result=space.render(c,view,angle,graph,poseSeconds)
        ;({anchors,source,triangles,drawCalls}=result)
        if(source==='local-fallback')reason='Local sculpture · pack unavailable'
      }catch{
        reason=fallback('3D interrupted')
        actual=view.style='2.5D'
      }
    }
    if(reel&&actual!=='3D'){
      anchors=drawReel(c,view,angle)
      source='scene-plates'
    }else if(actual!=='3D'){
      if(actual==='2.5D'&&s.relief)source='baked-pose'
      // For a detail shot change the virtual framing, never stretch a drawing.
      c.save()
      if(!graph&&(s.focus!=='wide'||s.workspace)){
        const spot=s.workspace?.target||s.focus
        const p={prop:[1003,323,1.88],guide:[282,307,1.23],tree:[678,304,1.49],book:[611,514,3]}[spot]
        const z=p[2]*(1-entrance*.16)
        c.translate(600+(s.workspace?.orbit||0)*195,337)
        c.scale(z,z)
        c.translate(-p[0],-p[1])
      }
      anchors=drawRelief(c,view,angle,graph?'overview':'home')
      c.restore()
    }
    if(graph&&actual!=='3D')anchors=drawLinks(c,graph,angle)
    const info=press.print({palette:s.palette,contrast:s.contrast,entrance,reuse:stable,extreme:actual==='Extreme ASCII',
      exposure:reel?1.46:actual==='3D'?1:1.12})
    display={actual,anchors,graph,reel}
    report({actual,reason,source,frames:++frames,...info,triangles,drawCalls,
      ms:performance.now()-start},anchors)
  }

  const observer=new ResizeObserver(invalidate)
  observer.observe(canvas)
  function visibility(){
    drag=null
    if(document.hidden)pause()
    else if(!dead&&!read().stopped)resume()
  }
  function pause(){
    suspended=true
    if(raf)cancelAnimationFrame(raf)
    clearTimeout(beatTimer);beatTimer=0
    raf=0;drag=null;reset=spin=null;entering=0;actor.stop()
  }
  function resume(){suspended=false;invalidate()}
  function canMove(){
    const s=read()
    return !s.stopped&&(s.style==='3D'||s.style==='2.5D')
  }
  function set(x,y){
    tilt.x=clamp(x);tilt.y=clamp(y);reset=null;invalidate()
  }
  function centre(animate=true){
    const s=read()
    if(animate&&!s.reduced&&!s.calm&&canMove()&&(tilt.x||tilt.y)){
      reset={...tilt,time:performance.now()};invalidate()
    }else set(0,0)
  }
  canvas.onpointerdown=e=>{
    dragged=false
    if(!canMove()||e.button!==0||drag)return
    try{canvas.setPointerCapture(e.pointerId)}catch{return}
    drag={id:e.pointerId,x:e.clientX,y:e.clientY,u:tilt.x,v:tilt.y}
    reset=null
  }
  canvas.onpointermove=e=>{
    if(!drag||drag.id!==e.pointerId||!canMove())return
    if(!dragged&&Math.hypot(e.clientX-drag.x,e.clientY-drag.y)<5)return
    dragged=true
    set(drag.u+(e.clientX-drag.x)/(canvas.clientWidth*.38),
      drag.v+(e.clientY-drag.y)/(canvas.clientHeight*.45))
  }
  canvas.onpointerup=canvas.onpointercancel=canvas.onlostpointercapture=e=>{
    if(e.pointerId===drag?.id)drag=null
  }
  canvas.onkeydown=e=>{
    if(!canMove())return
    const vectors={ArrowLeft:[-.18,0],ArrowRight:[.18,0],ArrowUp:[0,-.18],ArrowDown:[0,.18]}
    const delta=vectors[e.key]
    if(delta){
      set(tilt.x+delta[0],tilt.y+delta[1])
      if(!e.repeat)flushPress()
      e.preventDefault()
    }
    if(e.key==='Home'){centre();e.preventDefault()}
  }
  document.addEventListener('visibilitychange',visibility)
  function pick(event){
    if(dead||suspended||dragged||!display)return
    const b=canvas.getBoundingClientRect()
    const x=(event.clientX-b.left)/b.width,y=(event.clientY-b.top)/b.height
    const {graph,actual,anchors,reel}=display
    if(reel&&actual!=='3D'){
      return Object.keys(anchors).find(k=>{
        const [cx,cy,dx,dy]=anchors[k]
        return Math.abs(x-cx)<dx&&Math.abs(y-cy)<dy
      })
    }
    if(graph){
      let best=null,d=44
      for(const [id,p] of Object.entries(anchors)){
        const dist=Math.hypot((p[0]-x)*b.width,(p[1]-y)*b.height)
        if(dist<d){d=dist;best=id}
      }
      return best
    }
    if(actual==='3D')return space?.pick(x,y)
    for(const [id,w,h,offset] of [['book',.079,.094,-.045],['prop',.108,.199,-.13],
      ['guide',.166,.362,-.33],['tree',.161,.302,0]]){
      const p=anchors[id]
      if(p&&Math.hypot((x-p[0])/w,(y-p[1]-offset)/h)<=1)return id
    }
  }
  return {
    invalidate,centre,pause,resume,pick,
    turn(step){
      const s=read()
      spin=s.focus==='scenes'&&Math.abs(step)===1&&!s.reduced&&!s.calm&&!s.stopped?
        {start:performance.now(),step}:null
      invalidate()
      if(s.style==='2D'||s.style==='Extreme ASCII')flushPress()
    },
    visit(){
      spin=null
      centre(false)
      const s=read()
      entering=s.reduced||s.calm||s.stopped?0:performance.now()
    },
    beginPose(from){
      const s=read()
      previous=from
      if(s.reduced||s.calm||s.stopped)actor.stop()
      else actor.begin(performance.now(),s.style==='3D'?POSE_MS['3D']:POSE_MS.other)
      invalidate()
    },
    retry(){
      // A lost context might never emit webglcontextrestored. Keep the same
      // workspace and tilt, but replace that renderer on an explicit retry.
      if(lost){space?.dispose();space=null;lost=false}
      failed=false
      space?.retry()
      invalidate()
    },
    rebind(){
      // Recreate the room WebGL context after a sibling slice canvas so the
      // room renderer stays the last context, matching existing loss tests.
      if(dead)return
      space?.dispose();space=null
      lost=false;failed=false
      invalidate()
    },
    get idle(){return !raf&&!beatTimer},
    inspect:press.inspect,
    text:()=>press.frame?press.text():'',
    dispose(){
      dead=true
      pause();observer.disconnect()
      document.removeEventListener('visibilitychange',visibility)
      space?.dispose();space=null
      canvas.onclick=canvas.onpointerdown=canvas.onpointermove=canvas.onpointerup=canvas.onpointercancel=canvas.onlostpointercapture=canvas.onkeydown=null
    }
  }
}
