// Interaction 1, a living window. Device tilt (pitch and roll, yaw ignored)
// or the desktop pointer moves a virtual viewpoint around the fixed orb.
// The tilt reading is the owner's createTiltLook (slot M03), vendored
// unchanged; this file adds the neutral pose, recentring, smoothing, the
// pointer fallback and pausing when hidden. It never moves DOM controls.
import {createTiltLook} from './vendor/coach-portal/character-phone-sensor.mjs'
import {HOLD} from './hold-settings.mjs'

const {exp,sign,abs,min,max}=Math
const clamp=x=>min(1,max(-1,x))
// Ease into full travel: smooth, not a hard ramp, near the end of the range.
export const ease=v=>{const a=min(1,abs(v));return sign(v)*a*a*(3-2*a)}

// allow(): whether the tilt sensor may be read (Local control can switch it off).
export function createLivingWindow({view=globalThis,doc=view?.document,onChange=()=>{},knobs=HOLD.tilt,allow=()=>true}={}){
  const tilt=createTiltLook(view,{gain:1,maxDeg:knobs.maxDeg,deadDeg:knobs.deadDeg,recentreS:knobs.recentreS})
  const target={x:0,y:0},current={x:0,y:0}
  let source='none',sensorAt=-Infinity,frozen=false,running=false,last=null,recentres=0
  const stamp=()=>view?.performance?.now?.()??Date.now()
  function aim(x,y,from,force=false){
    if(frozen&&!force)return
    target.x=clamp(x);target.y=clamp(y);source=from;onChange()
  }
  const orientation=e=>{
    if(!allow())return
    const r=tilt.read(e,stamp())
    if(!r)return
    sensorAt=stamp()
    aim(ease(r.x),ease(r.y),'sensor')
  }
  const pointer=e=>{
    if(e.pointerType&&e.pointerType!=='mouse')return
    if(stamp()-sensorAt<1000||!view.innerWidth)return
    const g=knobs.pointerGain
    aim((e.clientX/view.innerWidth*2-1)*g,(1-e.clientY/view.innerHeight*2)*g,'pointer')
  }
  function recentre(){
    tilt.reset();recentres++
    target.x=target.y=0
    onChange()
  }
  const rotated=()=>recentre()
  const visibility=()=>{if(doc?.hidden)stop();else{recentre();start()}}
  function start(){
    if(running)return
    running=true;last=null
    view.addEventListener?.('deviceorientation',orientation,{passive:true})
    view.addEventListener?.('pointermove',pointer,{passive:true})
  }
  // Pause sensor work when hidden: no listeners, no smoothing steps.
  function stop(){
    if(!running)return
    running=false
    view.removeEventListener?.('deviceorientation',orientation)
    view.removeEventListener?.('pointermove',pointer)
  }
  const screenOrientation=view?.screen?.orientation
  let attached=false
  function attach(){
    if(attached)return
    attached=true
    doc?.addEventListener?.('visibilitychange',visibility)
    if(screenOrientation?.addEventListener)screenOrientation.addEventListener('change',rotated)
    else view.addEventListener?.('orientationchange',rotated)
    if(!doc?.hidden)start()
  }
  // Detached: no listeners and the view back at rest, so nothing wakes the
  // engine on pointer moves (reduced motion, still mode, other pages).
  function detach(){
    attached=false;frozen=false
    target.x=target.y=current.x=current.y=0;source='none'
    stop()
    doc?.removeEventListener?.('visibilitychange',visibility)
    screenOrientation?.removeEventListener?.('change',rotated)
    view.removeEventListener?.('orientationchange',rotated)
  }
  return {
    attach,detach,recentre,
    // iOS asks in a tap. Android Chrome and desktop need no prompt.
    async request(){
      const api=view?.DeviceOrientationEvent
      if(typeof api?.requestPermission!=='function')return true
      try{return await api.requestPermission()==='granted'}catch{return false}
    },
    // Keyboard and switch path: set the lean directly, -1..1 on each axis.
    // An explicit choice, so it is never blocked by a frozen pointer drag.
    lean(x,y){if(attached)aim(x,y,'keys',true)},
    // Freeze the view while a precise control is dragged (Master 4).
    freeze(on){frozen=!!on},
    get running(){return running},
    get attached(){return attached},
    get frozen(){return frozen},
    get source(){return source},
    get recentres(){return recentres},
    get target(){return {...target}},
    // Frame-time-aware damping toward the target (time constant smoothMs).
    step(now=stamp()){
      if(!running){last=null;return false}
      const dt=last===null?0:max(0,now-last);last=now
      const k=1-exp(-dt/knobs.smoothMs)
      current.x+=(target.x-current.x)*k;current.y+=(target.y-current.y)*k
      if(abs(target.x-current.x)<1e-4)current.x=target.x
      if(abs(target.y-current.y)<1e-4)current.y=target.y
      return current.x!==target.x||current.y!==target.y
    },
    get x(){return current.x},get y(){return current.y}
  }
}
