// The one adapter between the glyph orb and the owner's touch-physics boards
// (ruling R7, slot M04). The board owns the physics: when ripples are born,
// their strength, the drag spacing, the trail and the hold. This file only
// feeds it pointer events, advances its clock and reads its state back so the
// glyph renderer can draw the result (rule G-01: the orb stays glyphs).
// Swap the provider by adding it to PROVIDERS; nothing else changes.
import {jelly,gashWidth} from './vendor/coach-portal/portal-board-jelly.mjs'
import {HOLD} from './hold-settings.mjs'

export const PROVIDERS={jelly}
const {exp,sin,cos,hypot,min,max}=Math

// The board's wobble is a GLSL function with its constants inlined as
// literals. Read those literals from the vendored shader text, so the CPU
// sampler below cannot drift from the board. A missing one is an error.
export function boardConstants(board=jelly){
  const s=board.vertexDecls,num=(re,name)=>{
    const m=s.match(re)
    if(!m)throw Error('Board shader changed: '+name)
    return m.slice(1).map(Number)
  }
  const [dentRad]=num(/rad=uDentRadius\*([\d.]+)/,'dent radius')
  const [dentAmt]=num(/h=uDent\*([\d.]+)\*t\.z/,'dent amount')
  const [maxAge]=num(/age>([\d.]+)\)continue/,'ripple age')
  const [decay,spread]=num(/exp\(-age\*([\d.]+)\)\*exp\(-dn\*([\d.]+)\)/,'ripple decay')
  const [k,w]=num(/phase=dn\*([\d.]+)-age\*([\d.]+)/,'ripple phase')
  const [slosh]=num(/dir\*env\*([\d.]+)\*cs/,'slosh')
  return Object.freeze({dentRad,dentAmt,maxAge,decay,spread,k,w,slosh})
}

// A minimal stand-in for the three.js objects the board's init touches. The
// board then runs headless: no WebGL, no scene graph, and its visual extras
// (bubbles, steam) take their own no-op path because InstancedMesh is absent.
const vec=n=>({x:0,y:0,z:0,w:0,set(...a){['x','y','z','w'].slice(0,n).forEach((k,i)=>this[k]=a[i]);return this}})
function headless(){
  class Vector2{constructor(x=0,y=0){Object.assign(this,vec(2));this.x=x;this.y=y}}
  class Vector4{constructor(x=0,y=0,z=0,w=0){Object.assign(this,vec(4));this.set(x,y,z,w)}}
  class Box3{constructor(){this.max={x:-Infinity,y:-Infinity,z:-Infinity}}
    union(b){for(const k of 'xyz')this.max[k]=max(this.max[k],b.max[k]);return this}}
  class DirectionalLight{constructor(){this.position=vec(3)}}
  return {Vector2,Vector4,Box3,DirectionalLight}
}

// Stage coordinates are in displayed orb radii with y down. The board's face
// is 0..1 with v down; its shader face space is y up. Face = the 2×2 square.
const FACE={min:[-1,-1],size:[2,2]}
const toUV=(x,y)=>[min(1,max(0,(x+1)/2)),min(1,max(0,(y+1)/2))]

export function createSkin({provider='jelly',vibrate=globalThis.navigator?.vibrate?.bind(globalThis.navigator),now=()=>performance.now()}={}){
  const board=Object.hasOwn(PROVIDERS,provider)?PROVIDERS[provider]:null
  if(!board)throw Error('Unknown touch provider '+provider)
  const C=boardConstants(board)
  const uniforms=Object.fromEntries(Object.entries(board.uniforms).map(([k,v])=>[k,{value:v.value}]))
  uniforms.uTime={value:0}
  const start=now()
  let ready=false,pending=[],down=null,haptic=true,unitPx=100
  const stats={provider,presses:0,releases:0,snaps:0,vibrations:0,ripples:0,lastInputMs:null}
  // The board keeps its ripples, trail, drag spacing and hold in its own
  // state. A fresh init is the one way to bring all of it to rest.
  let generation=0
  const boot=()=>{
    const mine=++generation
    return (async()=>{
      // The board reads prefers-reduced-motion once, at init, and then drops
      // its ripples. The hold decides motion itself (Settings can override
      // the system, and the skin is not fed at all when motion is off), so the
      // board always starts with motion on (SF-G4-4).
      const own=Object.getOwnPropertyDescriptor(globalThis,'matchMedia')
      globalThis.matchMedia=()=>({matches:false})
      // init reads it synchronously, so the stand-in is gone before anything else runs.
      let started
      try{
        started=board.init({THREE:headless(),uniforms,material:{},scene:{add(){}},
          mesh:{isMesh:true,geometry:{computeBoundingBox(){},boundingBox:{max:{x:1,y:1,z:.2}}}},
          face:{w:2,h:2},toWorld:(u,v)=>[(u*2-1)*unitPx,(v*2-1)*unitPx],wake(){}})
      }finally{if(own)Object.defineProperty(globalThis,'matchMedia',own);else delete globalThis.matchMedia}
      await started
      if(mine!==generation)return
      ready=true
      for(const e of pending.splice(0))apply(e)
    })()
  }
  let init=boot()
  function apply(e){
    const t=now()
    if(e.type==='down'){
      const [u,v]=toUV(e.x,e.y)
      down={u,v,t0:t};board.press(1,u,v);stats.presses++
    }else if(e.type==='move'&&down){
      const [u,v]=toUV(e.x,e.y)
      board.move(1,u,v,down.u,down.v);down.u=u;down.v=v
    }else if((e.type==='up'||e.type==='cancel')&&down){
      board.release(1,down.u,down.v);stats.releases++
      // The dent is held by the finger; on release the skin snaps back at
      // once. That is the moment of the one haptic tick (interaction 2).
      if(e.type==='up'&&haptic){
        stats.snaps++
        if(typeof vibrate==='function'){try{if(vibrate(HOLD.haptic.tickMs))stats.vibrations++}catch{}}
      }
      down=null
    }
    stats.lastInputMs=t
  }
  return {
    ready:()=>init,
    // Back to rest, silently: no release ripple, no tick, no trail, no hold.
    reset(){
      down=null;pending.length=0;ready=false
      board.dispose?.()
      uniforms.uRipple.value=[];uniforms.uTrail.value=[];uniforms.uTrailN.value=0
      init=boot()
      return init
    },
    // Read-only snapshot for tests and the debug readout; not used per frame.
    get stats(){return {...stats,ripples:uniforms.uRipple.value.filter(r=>r.w>0&&uniforms.uTime.value-r.z<C.maxAge).length,down:!!down}},
    get down(){return !!down},
    get pending(){return pending.length},
    get constants(){return C},
    // Cheap per-frame test: is anything on the skin moving right now?
    live(){
      if(!ready)return false
      if(down)return true
      const time=uniforms.uTime.value
      for(const r of uniforms.uRipple.value)if(r.w>0&&time-r.z>=0&&time-r.z<=C.maxAge)return true
      return false
    },
    set haptic(on){haptic=!!on},get haptic(){return haptic},
    set unit(px){if(px>0)unitPx=px},
    // Input applies in the same call: never waits for a frame or tilt smoothing.
    input(events){for(const e of events){if(ready)apply(e);else pending.push(e)}},
    // Advance the board's clock as its own host does (uTime from a start time).
    step(frameNow=now()){
      if(!ready)return false
      const dt=min(1/30,max(0,(frameNow-start)/1000-uniforms.uTime.value))
      uniforms.uTime.value=(frameNow-start)/1000
      return board.step(dt,frameNow)
    },
    // The board's jellyField, sampled at one stage point. Transcribed from the
    // board's GLSL (JELLY_FIELD) with the constants read above, plus the
    // host's finger dent (portal-board-glb fillTouches + uDent knobs).
    field(x,y,out={dx:0,dy:0,dz:0,gx:0,gy:0}){
      out.dx=out.dy=out.dz=out.gx=out.gy=0
      if(!ready)return out
      const px=x,py=-y,time=uniforms.uTime.value,fw=FACE.size[0]
      if(down){
        const cx=FACE.min[0]+down.u*FACE.size[0],cy=FACE.min[1]+(1-down.v)*FACE.size[1]
        const vx=px-cx,vy=py-cy,dd=hypot(vx,vy),rad=HOLD.jelly.dentRadius*C.dentRad
        if(dd<rad){
          const s=1-dd/rad,f=s*s*(3-2*s),h=HOLD.jelly.dent*C.dentAmt
          out.dz-=h*f*f
          if(dd>1e-4){const g=h*12*f*s*(1-s)/rad;out.gx+=vx/dd*g;out.gy+=vy/dd*g}
        }
      }
      for(const r of uniforms.uRipple.value){
        if(r.w<=0)continue
        const age=time-r.z
        if(age<0||age>C.maxAge)continue
        const cx=FACE.min[0]+r.x*FACE.size[0],cy=FACE.min[1]+(1-r.y)*FACE.size[1]
        const vx=px-cx,vy=py-cy,dist=hypot(vx,vy),dn=dist/fw
        const env=r.w*exp(-age*C.decay)*exp(-dn*C.spread),phase=dn*C.k-age*C.w,sn=sin(phase),cs=cos(phase)
        out.dz+=env*sn
        if(dist>1e-4){
          const ux=vx/dist,uy=vy/dist,t=min(1,max(0,dn/.1)),sm=t*t*(3-2*t)
          out.dx+=ux*env*C.slosh*cs*sm;out.dy+=uy*env*C.slosh*cs*sm
          const g=env*(C.k*cs-C.spread*sn)/fw
          out.gx+=ux*g;out.gy+=uy*g
        }
      }
      out.dy=-out.dy;out.gy=-out.gy // back to stage y-down
      return out
    },
    // Glyph rendering of the result: shift the lookup by the slosh and light
    // the cell by the slope toward a light at (lx, ly) (stage axes). True if it moved.
    displace(x,y,sample,lx=-.6,ly=-.8,scratch={}){
      const f=this.field(x,y,scratch)
      if(!f.dx&&!f.dy&&!f.dz)return false
      sample.x-=f.dx;sample.y-=f.dy
      sample.density=(sample.density||0)+(f.gx*lx+f.gy*ly)*HOLD.jelly.light+f.dz*HOLD.jelly.heave
      return true
    },
    // The board's own trail (its lit gash), in stage radii: newest last.
    // width is the gash width now, from the board's gashWidth, in radii.
    trail(){
      const out=[]
      this.eachTrail((x,y,width,age,back)=>out.push({x,y,age,back,width}))
      return out
    },
    // The same points with no allocation, for the per-frame painter.
    trailCount(){return ready?uniforms.uTrailN.value:0},
    // Is any part of the gash still lit (width above zero)?
    trailLive(){
      const n=ready?uniforms.uTrailN.value:0,time=uniforms.uTime.value,pts=uniforms.uTrail.value
      for(let i=0;i<n;i++)if(gashWidth(time-pts[i].z)>0)return true
      return false
    },
    eachTrail(fn){
      const n=ready?uniforms.uTrailN.value:0,time=uniforms.uTime.value,pts=uniforms.uTrail.value
      for(let i=0;i<n;i++){const p=pts[i];fn(p.x*2-1,p.y*2-1,gashWidth(time-p.z)*2,time-p.z,p.w)}
    },
    dispose(){board.dispose?.()}
  }
}
