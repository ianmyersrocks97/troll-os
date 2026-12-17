// Single contact adapter. Inputs are stage coordinates in [-1,1] and seconds.
// Reuse the City's material ramps. Its shader motion alone has no contact state.
import {MATERIALS} from 'city/renderer/materials.ts'
const {max,min,sin,cos,abs,exp,sqrt}=Math
const clip=(v,n=1)=>max(-n,min(n,v))
export const materials={
  jelly:{levels:['.:','o0','Q8','M@W'],orient:'normal',spring:72,drag:7},
  water:{...MATERIALS.water,spring:41,drag:4.6},
  paper:{levels:['.\'','-+','/\\','%#M'],orient:'hash',spring:132,drag:18},
  cloth:{...MATERIALS.fabric,spring:38,drag:6.4},
  fire:{...MATERIALS.energy,spring:80,drag:10},
  crystal:{...MATERIALS.glass,spring:195,drag:13}
}
export class Contact {
  constructor(){this.clear()}
  clear(){
    this.x=this.y=this.vx=this.vy=this.press=this.force=this.age=0
    this.tx=this.ty=this.anchorX=this.anchorY=this.split=this.pinch=0
    this.down=false
    this.age=10
  }
  step(delta,inputs,material='jelly'){
    const dt=clip(max(0,delta),.06)
    for(const e of inputs){
      if(e.type==='cancel'){this.clear();continue}
      if(e.type==='down'){
        this.down=true;this.anchorX=clip(e.x);this.anchorY=clip(e.y)
        this.tx=this.ty=this.pinch=0;this.age=0
      }
      if(this.down&&e.type==='move'){
        this.tx=clip(e.x-this.anchorX);this.ty=clip(e.y-this.anchorY)
        this.pinch=clip(e.pinch||0)
      }
      if(this.down&&e.type==='up'){
        this.down=false;this.age=0
        this.tx=this.ty=this.pinch=0
        this.vx+=clip(e.vx||0,4);this.vy+=clip(e.vy||0,4)
      }
    }
    const {spring,drag}=materials[material]
    const sub=max(1,Math.ceil(dt*120)),h=dt/sub
    for(let i=0;i<sub;i++){
      this.vx+=((this.tx-this.x)*spring-this.vx*drag)*h
      this.vy+=((this.ty-this.y)*spring-this.vy*drag)*h
      this.x=clip(this.x+this.vx*h,1.3);this.y=clip(this.y+this.vy*h,1.3)
      this.press+=((this.down?1:0)-this.press)*(1-exp(-h*(this.down?28:7)))
      this.split+=(this.pinch-this.split)*(1-exp(-h*14))
    }
    this.age+=dt
    this.force=max(abs(this.x),abs(this.y),this.press,exp(-this.age*3))
    return this
  }
  sample(x,y,t,kind,out){
    const ax=x-this.anchorX,ay=y-this.anchorY
    const r=sqrt(ax*ax+ay*ay)
    const p=this.press, f=this.force
    const local=exp(-r*r*2.1), w=.23+.65*local
    let dx=this.x*w+this.split*clip(x*5)*.48,dy=this.y*w,density=0
    switch(kind){
      case 'jelly':
        dy+=p*.31*local;dx+=p*x*.15;dy-=p*y*.17
        break
      case 'water':{
        const wave=sin(20*r-this.age*13)*exp(-abs(r-this.age*1.3)*3)
        dy+=.035*sin(x*8+t*2)+f*wave*.21
        density=.11*cos(32*y+t*3)+wave*f*.42
        break
      }
      case 'paper':{
        const fold=abs((x+y*.6)*3-Math.round((x+y*.6)*3))
        dy+=(.3-fold)*(.12+p*.56)*local
        density=(fold-.22)*.85+p*.26*local
        break
      }
      case 'cloth':
        dy+=sin(9*x+2*y+t)*(.045+.17*f)+.08*p*(1-x*x)
        dx+=cos(5*x+6*y+t)*.055
        density=sin(x*27+y*3)*.15
        break
      case 'fire':{
        const flame=sin(x*13+t*3+2*y)+sin(x*19-y*5+t*5)*.5
        dy-=max(0,-y+.22)*(.19+.22*f)*flame
        dx+=.07*sin(y*7+t*4)
        density=.17*sin(x*17+y*4+t*6)+p*local*.22
        break
      }
      case 'crystal':{
        const u=x*3.2+y*1.3,v=y*3.2-x*1.7
        const a=u-Math.floor(u),b=v-Math.floor(v)
        density=(a+b>1?.14:-.14)+(abs(a+b-1)<.055?.31:0)
        dx+=Math.sign(x)*.085*f;dy+=Math.sign(y)*.085*f
        break
      }
    }
    out.x=x-dx;out.y=y-dy;out.density=density
  }
}
