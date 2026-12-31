// One presentation scheduler. It wakes for input, resize, pose, or a fresh
// board. The 3D camera stays continuous, only the actor is stepped.
import {createPress,sizeFor} from './ink.mjs'
import {drawRelief} from './relief.mjs'
import {drawReel} from './scene-reel.mjs'
import {drawLinks} from './navigation.mjs'
import {createSpace} from './space.mjs'
import {createActorClock,createBreathBudget,cadenceFor,POSE_MS,CADENCE,LIFE_MS,stepBreathe} from './actor-clock.mjs'
import {DOLLY_MS} from './tree-fx.mjs'

const clamp=x=>Math.max(-1,Math.min(1,x))
export function createStage(canvas,read,report,cues={}){
  const press=createPress(canvas)
  let space=null, raf=0, frames=0, dead=false, lost=false, failed=false
  let drag=null, reset=null, suspended=false, entering=0
  const actor=createActorClock(),breathBudget=createBreathBudget()
  let previous=0,beatTimer=0,spin=null
  let born=0,awake=0,lifeTimer=0,breathLevel=0,breathAt=0 // breathing: since when, until when, eased level, next exposure
  const tilt={x:0,y:0}
  let display=null,dragged=false
  let quiet=false,settled=false,whole=0,spent=0       // only he moved; the last print was a whole, still 3D view
  function invalidate(){
    quiet=false
    request()
  }
  function actorMoved(){
    if(!raf)quiet=true
    request()
  }
  function request(){
    if(!dead&&!raf&&!document.hidden&&!suspended)raf=requestAnimationFrame(paint)
  }
  // He breathes for a while after someone was here, then settles so the room can sleep.
  function wake(now=performance.now()){
    if(now>=awake)born=now
    breathBudget.reset()
    awake=now+LIFE_MS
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
    if(space?.offline)lost=true        // the browser's own notice is on its way, and it may restore him
    if(!lost){space?.dispose();space=null}
    queueMicrotask(()=>dead||cues.onShow?.())       // whatever was playing went with it
    return reason
  }
  function paint(now){
    raf=0
    const only=quiet
    quiet=false
    if(dead||document.hidden||suspended||!canvas.isConnected)return
    const box=canvas.getBoundingClientRect()
    if(box.width<1||box.height<1)return
    const start=performance.now(),s=read(),graph=s.nodes
    if(s.style!=='3D')space?.end()
    if(s.reduced||s.calm||s.stopped){entering=0;reset=null;actor.stop();spin=null}
    clearTimeout(beatTimer);clearTimeout(lifeTimer);beatTimer=lifeTimer=0
    const entrance=entering?Math.pow(Math.max(0,1-Math.max(0,now-entering)/DOLLY_MS),2):0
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
          space=createSpace({invalidate,...cues,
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
    const cadence=cadenceFor(actual),alive=actual==='3D'&&!!space?.alive
    const beat=actor.beat(now,cadence)
    if((actual==='3D'||actual==='2.5D')&&actor.active(now)){
      // Wake only for a new actor exposure. Camera and buttons are never
      // quantized to this clock and may invalidate us at any time. Past the
      // pose window the clock returns no delay and nothing is scheduled.
      const wait=actor.delay(performance.now(),cadence)
      if(wait!==null)beatTimer=setTimeout(()=>{beatTimer=0;alive?actorMoved():invalidate()},wait)
      if(actual==='2.5D'){
        view.heldPose=beat===0?previous:beat===1&&s.emotion!==0?0:s.emotion
        view.lift=[3,6,-9,-4,1,0][beat]??0
      }
    }
    const stable=actual==='2D'||actual==='Extreme ASCII'
    const angle=stable?{x:0,y:0}:tilt
    // Same cells, smaller type while the picture moves: under half the pixels. The
    // frame that ends the move is always printed at full size. A set beatTimer means
    // the actor has another exposure coming.
    const still=s.reduced||s.calm||s.stopped
    const moving=(drag&&dragged)||reset||spin||(beatTimer&&!alive)||entrance>0||alive&&!still&&space.sweeping(now)
    const size=sizeFor(box.width,box.height,actual,s.detail)
    view.cols=size.cols;view.rows=size.rows
    press.resize(moving?{...size,cw:4,ch:6}:size,still)
    // When nothing but him has moved, draw and engrave only the part of the view he is in.
    const partly=only&&settled&&!moving&&alive&&!space.fading
    if(partly&&space.reading){          // the graphics card is behind: let it finish, then draw his latest pose
      if(!beatTimer)lifeTimer=setTimeout(()=>{lifeTimer=0;actorMoved()},16)
      return
    }
    settled=partly
    if(!partly)whole++
    const view3d=whole
    const c=press.ctx
    c.setTransform(c.canvas.width/1200,0,0,c.canvas.height/675,0,0)
    if(!partly){c.fillStyle='#060411';c.fillRect(0,0,1200,675)}
    let anchors,source='illustration',triangles=0,drawCalls=0,glyph,absent=[]
    if(actual==='3D'){
      try{
        const showPart=(area,pixels,drawn)=>{
          if(dead||suspended||view3d!==whole)return           // a whole view has been drawn since
          const from=performance.now(),info=press.print({palette:s.palette,contrast:s.contrast,exposure:1,area,patch:pixels})
          report({actual:'3D',reason:'',frames:++frames,...info,...drawn,ms:performance.now()-from+spent},display.anchors)
        }
        // A still room shows the finished gesture.
        const breathDt=breathAt?Math.max(0,now-breathAt):0
        breathAt=now
        awake=breathBudget.deadline(now,awake,breathLevel,
          partly&&!still&&!space.moving&&!actor.active(now),document.activeElement?.id==='command')
        breathLevel=still?0:stepBreathe({level:breathLevel,now,born,awake,dtMs:breathDt})
        const result=space.render(c,view,angle,graph,still?.75:actor.seconds(now),still?null:
          {now,partly:partly&&showPart,breathing:(now-born)/1000,breathe:breathLevel})
        if(result.arrived)wake(now)
        settled=result.alive&&!moving
        // Neither breathing nor walking in counts as unfinished work: idle ignores this timer.
        // The exposure after his last breath draws him still; then nothing is scheduled.
        if(result.alive&&!still&&!beatTimer&&(space.moving||now<awake))
          lifeTimer=setTimeout(()=>{lifeTimer=0;actorMoved()},Math.max(4,1000/(space.moving?CADENCE.walk:CADENCE['3D'])-(performance.now()-now)))
        if(partly){spent=performance.now()-start;return}
        ;({anchors,source,triangles,drawCalls,glyph,absent=[]}=result)
        if(source==='board-relief')reason='Board drawing · pack unavailable'
        if(source==='local-fallback'){
          reason='Board drawing on its way · pack unavailable'
          // With the drawing gone too, nobody stands here to turn around.
          if(s.artError){
            reason='Guide figure unavailable'
            actual=view.style='2.5D'
            source='illustration'
          }
        }
      }catch{
        reason=fallback('3D interrupted')
        actual=view.style='2.5D'
      }
    }
    if(reel&&actual!=='3D'){
      anchors=drawReel(c,view,angle)
      source='scene-plates'
    }else if(actual!=='3D'){
      absent=s.images?[]:actual==='2.5D'&&s.relief?['prop']:['guide','prop']      // a star stands where a drawing is missing
      if(actual==='2.5D'&&s.images)source='board-portrait'
      else if(actual==='2.5D'&&s.relief)source='baked-pose'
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
    const info=press.print({palette:s.palette,contrast:s.contrast,entrance:glyph??entrance,reuse:stable,extreme:actual==='Extreme ASCII',plate:actual!=='3D'||reel,
      exposure:reel?1.46:actual==='3D'?1:1.12,calm:still})
    display={actual,anchors,graph,reel}
    report({actual,reason,source,absent,frames:++frames,...info,triangles,drawCalls,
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
    space?.end()
    if(raf)cancelAnimationFrame(raf)
    clearTimeout(beatTimer);clearTimeout(lifeTimer);beatTimer=lifeTimer=0
    awake=0;breathLevel=0;breathAt=0
    raf=0;drag=null;reset=spin=null;entering=0;actor.stop()
  }
  function resume(){suspended=false;wake();invalidate()}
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
    wake()
    if(drag)return                       // a second finger: the first still owns the move, and its last frame
    dragged=false
    if(!canMove()||e.button!==0)return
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
    if(e.pointerId!==drag?.id)return
    drag=null
    if(dragged)invalidate()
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
      wake()
      spin=null
      centre(false)
      const s=read()
      entering=s.reduced||s.calm||s.stopped?0:performance.now()
    },
    beginPose(from){
      wake()
      const s=read()
      previous=from
      if(s.reduced||s.calm||s.stopped)actor.stop()
      else actor.begin(performance.now(),s.style==='3D'?POSE_MS['3D']:POSE_MS.other)
      invalidate()
    },
    // Show only: 'task', or 'hand' to another guide. False when there is nobody on the stage who could do it.
    perform(kind,guide){
      const s=read()
      if(suspended||s.reduced||s.calm||s.stopped||s.style!=='3D'||!space?.perform(kind,guide,s))return false
      wake();invalidate()
      return true
    },
    // Let `guide` walk in for the one who stands there. False: nobody can walk, the room changes at once.
    bring(guide){
      const s=read()
      if(suspended||s.reduced||s.calm||s.stopped||s.style!=='3D'||!space?.bring(guide,s))return false
      wake();invalidate()
      return true
    },
    // End whatever plays and show the settled room now: a Stop may allow no later frame.
    finish(){
      if(!space?.moving)return space?.end()
      space.end()
      if(raf)cancelAnimationFrame(raf)
      quiet=false
      paint(performance.now())
    },
    retry(){
      // A lost context might never emit webglcontextrestored. Keep the same
      // workspace and tilt, but replace that renderer on an explicit retry.
      if(lost){space?.dispose();space=null;lost=false}
      failed=false
      space?.retry()
      invalidate()
    },
    get idle(){return !raf&&!beatTimer},
    get cast(){return {held:space?.held??0,moving:!!space?.moving}},   // 3D packs in memory; whether anybody performs
    get asleep(){return !raf&&!beatTimer&&!lifeTimer&&!space?.reading},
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
