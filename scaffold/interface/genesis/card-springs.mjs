// Interaction 18, a connected surface. Pull one card and its neighbours yield
// a little, less with each step away; on release every card springs home from
// the velocity it has at that moment. Pure: offsets in pixels, time in seconds.
import {HOLD} from './hold-settings.mjs'

const {abs,min,max,pow}=Math
export function createCards(count,knobs=HOLD.cards){
  if(!Number.isInteger(count)||count<1||count>64)throw Error('Card count must be 1 to 64')
  const x=new Float64Array(count),y=new Float64Array(count),vx=new Float64Array(count),vy=new Float64Array(count)
  let held=-1,hx=0,hy=0,still=false
  const settled=()=>{for(let i=0;i<count;i++)if(abs(x[i])>.05||abs(y[i])>.05||abs(vx[i])>.5||abs(vy[i])>.5)return false;return true}
  return {
    count,
    get held(){return held},
    set still(on){still=!!on},
    // Pull card i to an offset; velocity is the pointer's, kept for release.
    pull(i,dx,dy,velX=0,velY=0){
      if(i<0||i>=count)return
      held=i;hx=dx;hy=dy;x[i]=dx;y[i]=dy;vx[i]=velX;vy[i]=velY
      if(still)for(let j=0;j<count;j++)if(j!==i){x[j]=hx*pow(knobs.coupling,abs(j-i));y[j]=hy*pow(knobs.coupling,abs(j-i));vx[j]=vy[j]=0}
    },
    // Everything home now, no motion (page change, hidden, reduced motion).
    reset(){held=-1;hx=hy=0;x.fill(0);y.fill(0);vx.fill(0);vy.fill(0)},
    release(){
      held=-1
      if(still){x.fill(0);y.fill(0);vx.fill(0);vy.fill(0)}
    },
    // A switch or Enter: one tug with no hold. Card i and its neighbours are
    // displaced by coupling ^ distance at once and all spring home from there,
    // so the keyboard shows the same yield-and-return as a pointer pull.
    tug(i,dx,dy){
      if(i<0||i>=count)return
      held=-1
      if(still)return
      for(let j=0;j<count;j++){const s=pow(knobs.coupling,abs(j-i));x[j]=dx*s;y[j]=dy*s;vx[j]=vy[j]=0}
    },
    // Advance springs. A held card follows the pointer; the others aim at a
    // share of its offset (coupling ^ distance) or, after release, at home.
    step(dt){
      // Still: no spring motion. Cards sit at their pulled pose or at home.
      if(still){
        if(held<0){x.fill(0);y.fill(0)}
        vx.fill(0);vy.fill(0)
        return false
      }
      const h=1/120
      for(let left=min(.1,max(0,dt));left>1e-9;left-=h){
        const s=min(h,left)
        for(let i=0;i<count;i++){
          if(i===held)continue
          const share=held<0?0:pow(knobs.coupling,abs(i-held))
          const ax=knobs.stiffness*(hx*share-x[i])-knobs.damping*vx[i]
          const ay=knobs.stiffness*(hy*share-y[i])-knobs.damping*vy[i]
          vx[i]+=ax*s;vy[i]+=ay*s;x[i]+=vx[i]*s;y[i]+=vy[i]*s
        }
      }
      if(held<0&&settled()){x.fill(0);y.fill(0);vx.fill(0);vy.fill(0);return false}
      return true
    },
    offset(i){return {x:x[i],y:y[i],vx:vx[i],vy:vy[i]}}
  }
}
