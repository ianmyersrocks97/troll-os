// Four motion modes (Master Part 1, "Motion is part of the experience").
// One renderer, one set of controls; the mode only changes how cells move.
//   full3d       viewpoint orbits the fixed orb; depth comes from the orb's own
//                surface, foremost glyphs shift most, a rim catches the light
//   lean3d       same silhouette, contact and timing; physics sampled every
//                second column and the background frozen first
//   authored25d  poses baked from the 3D glyph render at a stop-motion rate,
//                cached by character and action; three flat layers at
//                display cadence (+6, +2, -2 px at full tilt on 1080 wide)
//   still        immediate state changes, no motion (the engine's reduced path)
import {HOLD} from './hold-settings.mjs'

export const MODES=Object.freeze(['full3d','lean3d','authored25d','still'])
export const MODE_LABELS=Object.freeze({full3d:'Full 3D',lean3d:'Lean 3D',authored25d:'Authored 2.5D',still:'Reduced or still'})
const {sqrt,max,min,floor}=Math

// 2.5D stop-motion time: a cycle of distinct poses at a fixed pose rate.
export function poseIndex(seconds,{fps,cycle}=HOLD.poses){return floor(max(0,seconds)*fps)%cycle}
export function poseTime(seconds,knobs=HOLD.poses){return poseIndex(seconds,knobs)/knobs.fps}

// Baked poses: copies of the cell buffer, least recently used dropped first.
export function createPoseCache(limit=HOLD.poses.cacheMax){
  const map=new Map()
  let hits=0,bakes=0
  return {
    get(key){
      const v=map.get(key)
      if(v){map.delete(key);map.set(key,v);hits++}
      return v
    },
    set(key,cells){
      bakes++
      map.delete(key);map.set(key,Uint16Array.from(cells))
      while(map.size>limit)map.delete(map.keys().next().value)
    },
    clear(){map.clear()},
    get size(){return map.size},
    get stats(){return {poses:map.size,hits,bakes}}
  }
}
// Everything that changes the orb pass is in the key (lobes, fray, portrait,
// progress, keypad key, speaking rate), so a pose is never reused wrongly.
export const poseKey=({character,action,material,ramp,mood,contrast,cols,rows,pose,lobes=0,fray=0,portrait=-1,amount=0,key='',speaking=0})=>
  [character,action,material,ramp,mood,contrast?'c':'n',cols+'x'+rows,pose,lobes,fray,portrait,amount,key,speaking].join('|')

// Per-frame cell offsets in canvas pixels. Returns null when nothing moves.
// view: {x, y} in -1..1. Cells are addressed by index into the cell buffer.
export function shifter(mode,view,{cols,width,midX,midY,radius,scale},knobs=HOLD){
  // Under a 0.2% lean nothing visibly moves; skip the per-cell work.
  if(mode==='still'||!view||Math.abs(view.x)<.002&&Math.abs(view.y)<.002)return null
  const out={dx:0,dy:0,shade:0}
  if(mode==='authored25d'){
    const L=knobs.layers,k=width/L.canvas
    const front=[view.x*L.front*k,view.y*L.front*k],middle=[view.x*L.middle*k,view.y*L.middle*k],dust=[view.x*L.dust*k,view.y*L.dust*k]
    return (i,body,shade)=>{
      const o=!body?dust:shade>=6?front:middle
      out.dx=o[0];out.dy=o[1];out.shade=0
      return out
    }
  }
  // Full and lean 3D: the viewpoint moves around the target at the orb centre.
  // A cell's depth is the orb surface height under it, so the front moves most
  // and the rim least; the backdrop sits behind the target and drifts opposite.
  const px=knobs.tilt.shift*width
  const lx=-view.x,ly=-view.y
  return (i,body,shade)=>{
    out.shade=0
    if(!body){out.dx=view.x*px*knobs.tilt.dust;out.dy=view.y*px*knobs.tilt.dust;return out}
    const x=(i%cols+.5-midX)/radius,y=(floor(i/cols)+.5-midY)*scale/radius,r2=x*x+y*y
    const z=r2<1?sqrt(1-r2):0
    out.dx=view.x*px*z;out.dy=view.y*px*z
    // A delicate rim reflection follows the virtual light.
    if(r2>.62&&r2<1.12&&(x*lx+y*ly)/sqrt(r2)>.55)out.shade=1
    return out
  }
}

// Step down under sustained frame pressure, recover when stable. The person's
// choice is the ceiling; automatic steps never go below authored 2.5D.
export function createGovernor({chosen='full3d',knobs=HOLD.governor}={}){
  let ceiling=chosen,active=chosen,since=null,calmSince=null
  const ring=new Float32Array(knobs.windowFrames)
  let n=0,count=0,steps=[]
  return {
    choose(mode){if(!MODES.includes(mode))throw Error('Unknown motion mode');ceiling=active=mode;since=calmSince=null;n=count=0},
    get chosen(){return ceiling},
    get active(){return active},
    get steps(){return steps.slice()},
    share(){let s=0;for(let i=0;i<count;i++)if(ring[i]>knobs.budgetMs)s++;return count?s/count:0},
    frame(ms,now){
      ring[n]=ms;n=(n+1)%ring.length;count=min(ring.length,count+1)
      const share=this.share(),floorIndex=MODES.indexOf('authored25d')
      const a=MODES.indexOf(active),c=MODES.indexOf(ceiling)
      if(share>knobs.slowShare){
        calmSince=null;since??=now
        if(now-since>=knobs.stepDownMs&&a<floorIndex&&a>=0){
          active=MODES[a+1];steps.push({at:now,to:active,share});since=null;n=count=0
        }
      }else{
        since=null
        if(a>c&&share<=knobs.slowShare/4){
          calmSince??=now
          if(now-calmSince>=knobs.recoverMs){active=MODES[a-1];steps.push({at:now,to:active,share});calmSince=null}
        }else calmSince=null
      }
      return active
    }
  }
}
