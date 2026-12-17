import {Membrane,Flecks} from './touch-waves.mjs'

const {min,max,abs,sqrt,sin,cos,floor,round,ceil,exp}=Math
const clip=(n,limit=1)=>max(-limit,min(limit,n))
const unit=n=>max(0,min(1,n))
const finite=n=>Number.isFinite(n)?n:0
const ease=x=>x*x*(3-2*x)
const ridge=(d,scale)=>max(0,1-abs(d)*scale)
const bump=x=>1/(1+x*x)
const fold=x=>abs(x-round(x))
const distance=(x,y)=>sqrt(x*x+y*y)

// Whole-surface grip is separate from deformation under a fingertip. Damping
// governs release, so even identical input velocities have different outcomes.
export const dynamics={
  jelly:{spring:83,drag:7.8,grip:.30},
  water:{spring:55,drag:7.4,grip:.19},
  paper:{spring:178,drag:22,grip:.48},
  cloth:{spring:60,drag:8.1,grip:.25},
  fire:{spring:96,drag:13,grip:.16},
  crystal:{spring:218,drag:15,grip:.54}
}

export class Contact {
  wave=new Membrane()
  flecks=new Flecks()
  constructor(){this.clear()}
  clear(){
    this.x=this.y=this.vx=this.vy=this.press=this.pressRate=this.force=0
    this.tx=this.ty=this.anchorX=this.anchorY=this.split=this.pinch=0
    this.tugX=this.tugY=this.rootX=this.rootY=this.pull=this.tear=0
    this.launchX=this.launchY=this.kick=this.burst=this.release=0
    this.axisX=1;this.axisY=0;this.nx=0;this.ny=1
    this.down=this.reduced=false
    this.age=10
    this.kind='jelly'
    this.wave.clear();this.flecks.clear()
  }

  step(delta,inputs,material='jelly',reduced=false){
    const kind=typeof material==='string'&&Object.hasOwn(dynamics,material)?material:'jelly'
    const {spring,drag,grip}=dynamics[kind]
    const dt=min(.06,max(0,finite(delta)))
    const ripples=kind==='water'||kind==='cloth'
    if(this.kind!==kind||reduced){
      this.wave.clear()
      this.flecks.clear()
      this.kick=this.burst=this.release=0
    }
    this.kind=kind
    if(Array.isArray(inputs))for(const e of inputs){
      if(!e||typeof e!=='object')continue
      if(e.type==='cancel'){this.clear();this.kind=kind;continue}
      if(e.type==='down'){
        if(!Number.isFinite(e.x)||!Number.isFinite(e.y))continue
        this.down=true
        this.anchorX=clip(e.x);this.anchorY=clip(e.y)
        const radius=distance(this.anchorX,this.anchorY)
        this.nx=radius>.32?-this.anchorX/radius:0
        this.ny=radius>.32?-this.anchorY/radius:1
        this.tx=this.ty=this.pinch=this.split=this.age=this.release=this.kick=0
        this.axisX=1;this.axisY=0
        if(!reduced){
          if(ripples)this.wave.impulse(this.anchorX,this.anchorY,16)
          this.flecks.emit(kind,this.anchorX,this.anchorY,0,0,.76)
          this.burst=1
        }
      }else if(this.down&&e.type==='move'){
        if(Number.isFinite(e.x)&&Number.isFinite(e.y)){
          const dx=clip(e.x-this.anchorX,1.28),dy=clip(e.y-this.anchorY,1.28)
          const travel=distance(dx-this.tx,dy-this.ty)
          this.tx=dx;this.ty=dy
          if(!reduced&&travel>.002){
            if(ripples)this.wave.impulse(clip(e.x,1.35),clip(e.y,1.35),min(10,travel*54))
            this.burst=min(1,this.burst+travel*1.9)
          }
        }
        this.pinch=clip(finite(e.pinch),1.4)
        const xx=clip(finite(e.axisX),4),yy=clip(finite(e.axisY),4)
        const len=distance(xx,yy)
        if(len>.001){
          this.axisX=xx/len;this.axisY=yy/len
        }
      }else if(this.down&&e.type==='up'){
        const vx=clip(finite(e.vx),5),vy=clip(finite(e.vy),5)
        const speed=distance(vx,vy)
        const fingerX=clip(this.anchorX+this.tx,1.35),fingerY=clip(this.anchorY+this.ty,1.35)
        this.down=false;this.age=0
        this.x=.65*this.tx+.35*this.x;this.y=.65*this.ty+.35*this.y
        this.tx=this.ty=this.pinch=0
        this.vx=clip(this.vx*.32+vx,6);this.vy=clip(this.vy*.32+vy,6)
        this.launchX=speed?vx/speed:0;this.launchY=speed?vy/speed:0
        this.kick=unit(speed/4)
        this.release=max(.22,this.press,this.kick)
        if(!reduced){
          if(ripples)this.wave.impulse(fingerX,fingerY,-12-this.kick*6)
          this.flecks.emit(kind,fingerX,fingerY,vx,vy,.28+this.kick*.72)
          this.burst=max(this.burst,this.release)
        }
      }
    }
    this.reduced=Boolean(reduced)
    if(!this.down&&this.age===10)return this
    if(reduced){
      // A held pose has no simulated elapsed time, travel trails or oscillation.
      // This is independent of how many resize/repaint requests the OS sends.
      if(!this.down){
        this.clear();this.kind=kind;this.reduced=true
        return this
      }
      this.vx=this.vy=this.pressRate=this.age=0
      this.x=this.tx;this.y=this.ty;this.press=1;this.split=this.pinch
    }else{
      const steps=max(1,ceil(dt*120)),h=dt/steps
      for(let i=0;i<steps;i++){
        this.vx=clip(this.vx+((this.tx-this.x)*spring-this.vx*drag)*h,10)
        this.vy=clip(this.vy+((this.ty-this.y)*spring-this.vy*drag)*h,10)
        this.x=clip(this.x+this.vx*h,1.45)
        this.y=clip(this.y+this.vy*h,1.45)
        const goal=this.down?1:0
        this.pressRate=clip(this.pressRate+((goal-this.press)*390-this.pressRate*(this.down?30:16))*h,16)
        this.press=max(-.26,min(1.06,this.press+this.pressRate*h))
        this.split+=(this.pinch-this.split)*min(1,h*(this.down?22:12))
        this.burst*=1-4.6*h
        if(ripples)this.wave.advance(h,kind==='cloth')
        this.flecks.advance(h,kind)
      }
      this.flecks.raster(kind)
      this.age=min(10,this.age+dt)
      if(!this.down&&this.age>=3.5){
        this.clear();this.kind=kind
        return this
      }
    }
    // Low stretch elongates continuously. Beyond the threshold the inverse
    // map separates into two lobes and preserves a thin bridge along the axis.
    this.tear=ease(unit((this.split-.42)/.51))
    const single=1-unit(abs(this.split)*1.6)
    this.tugX=(this.down?.65*this.tx+.35*this.x:this.x)*single
    this.tugY=(this.down?.65*this.ty+.35*this.y:this.y)*single
    this.pull=unit(distance(this.tugX,this.tugY))
    const throwDistance=this.kick*sin(this.age*8.2)*exp(-this.age*4.7)*.45
    this.rootX=this.tugX*grip+this.launchX*throwDistance
    this.rootY=this.tugY*grip+this.launchY*throwDistance
    this.force=unit(max(abs(this.press),this.pull,abs(this.split),this.release*exp(-this.age*2.7)))
    return this
  }

  // Return an inverse deformation, a light adjustment and optional ink outside
  // the main silhouette. Reuse the caller's object for every glyph.
  sample(x,y,t,kind,out){
    x=clip(finite(x),4);y=clip(finite(y),4)
    t=this.reduced?0:clip(finite(t),1e7)
    out.glyph=''
    if(kind==='jelly'&&this.force===0){
      out.x=x;out.y=y;out.density=out.exterior=0
      return out
    }
    let X=x-this.rootX,Y=y-this.rootY
    let density=0,extra=this.flecks.read(x,y)
    const torn=this.tear,s=this.split
    if(abs(s)>.001){
      const a=this.axisX,b=this.axisY
      const u=X*a+Y*b,v=-X*b+Y*a
      const stretch=clip(s,.42)
      if(torn&&abs(u)<.76){
        const width=.061+.17*u*u
        extra=max(extra,torn*.81*ridge(v,1/width))
      }
      const along=(u-(u<0?-1:1)*.67*torn)/(1+stretch*.50-.72*torn)
      const across=v/(1-stretch*.23-.28*torn)
      X=along*a-across*b;Y=along*b+across*a
    }

    const ax=x-this.anchorX-this.tugX,ay=y-this.anchorY-this.tugY
    const p=this.press*(1-torn)*(1-.66*this.pull)
    const r2=ax*ax+ay*ay,local=bump(4.3*r2)
    const grip=local*(1-torn)
    const f=this.force
    const tx=this.tugX,ty=this.tugY
    let dx=tx*.63*grip,dy=ty*.63*grip
    switch(kind){
      case 'jelly':{
        // Resolve the contact into inward and tangential components, so a
        // press on a side dents that side instead of always denting the top.
        const nx=this.nx,ny=this.ny
        const across=ax*ny-ay*nx,along=ax*nx+ay*ny
        const depth=X*nx+Y*ny
        const indent=bump(6*across*across+2.6*max(0,along-.08)**2)
        const dent=p*(.52*indent-.14*depth)
        const bulge=p*.19*(X*ny-Y*nx)*bump(depth*depth)
        dx+=nx*dent+ny*bulge;dy+=ny*dent-nx*bulge
        density=p*(.15*bump(15*across*across)-.23*local)
        if(this.pull>.23){
          // Material stretches from the body to a rounded tip under the finger.
          const px=this.anchorX+tx-this.rootX,py=this.anchorY+ty-this.rootY
          const l2=max(.02,px*px+py*py),dot=X*px+Y*py
          const u=unit(dot/l2)
          const d=distance(X-u*px,Y-u*py)
          const width=.135+.25*(1-u)**2+.12*u**6
          const tension=unit((this.pull-.23)*1.8)*(this.down?1:max(0,1-this.age*5))
          const narrow=ease(unit((dot/sqrt(l2)-.07)*1.85))*tension*1.55
          dx-=X*narrow;dy-=Y*narrow
          extra=max(extra,unit((width-d)*13)*tension*(.79-.09*u))
        }
        if(!this.down&&this.age<1.25){
          const amp=this.release*max(0,1-this.age*.84)
          if(this.kick&&this.age<.6){
            const u=-(X*this.launchX+Y*this.launchY),v=X*this.launchY-Y*this.launchX
            if(u>.68&&u<1.58&&abs(v)<.55){
              const lane=round(v*7)
              const trail=ridge(v-lane/7,31)*ridge(fold(u*9+lane*.47+this.age*5),2.8)
              extra=max(extra,trail*this.kick*(1-this.age/.6)*.85)
            }
          }
          const radius=distance(X,Y)
          const ring=ridge(radius-.88-this.age*.39,23)
          extra=max(extra,ring*amp*unit(abs(X)-.19)*.76)
        }
        break
      }
      case 'water':{
        const wave=this.wave.read(x,y)
        const crest=bump(19*(abs(ax)-.48)**2)
        // A shallow basin rises on both sides of the depressed surface.
        const ripple=sin(12*X+t*2.5+Y*2)
        const surface=unit((.70-Y)*1.32)
        dy+=.33-.46*Y+.039*ripple+.25*wave+p*(.34*local-.61*crest)*surface
        dx+=.035*sin(9*Y+t*1.7)+.18*p*X
        density=.09*cos(28*Y+t*3)+.52*wave+.16*crest*p
        if(extra>.2)out.glyph=extra>.7?'@':'o'
        const r=distance(X-.2*this.anchorX,(Y-.53)*2.65)
        if(p>.05){
          const skirt=.58*ridge(r-1.02,24)+.35*ridge(r-1.21,30)
          extra=max(extra,p*skirt)
          if(skirt>.08)out.glyph='~'
          const bead=unit(1-((abs(ax)-.69)**2+(ay+.29)**2)*186)
          if(bead>.08){extra=max(extra,p*bead);out.glyph='o'}
        }
        if(!this.reduced&&this.age<1.25){
          const ring=ridge(r-.53-this.age*1.12,19)+.66*ridge(r-.23-this.age*1.12,21)
          extra=max(extra,ring*max(0,1-this.age*.8)*.79)
        }
        break
      }
      case 'cloth':{
        const wave=this.wave.read(x,y)
        const sag=max(0,1-X*X)
        const fold=sin(10*X+2.4*Y+1.05*sin(t*1.56+3.3*Y)+wave*1.6+tx*1.5+X*(.9+p*.7)*cos(Y*2.4))
        const drape=bump(5*ax*ax)*(1-.56*unit(Y+.1))
        dx+=.056*fold+.034*cos(t+Y*7+wave)+.058*wave+.10*p*X
        dy+=.20*sag-.12+.078*fold+.19*wave+p*(.46*drape+.10*local+.037*fold)
        density=.25*fold+.105*cos(24*X+4*Y+t*.63)+.26*wave
        if(fold>.65)out.glyph=Y>.2?'o':'0'
        else if(fold<-.50)out.glyph=fold<-.84?'|':':'
        break
      }
      case 'paper':{
        // Intersected folds have flat slopes and sharp creases. The irregular
        // left edge shrinks in small bites while the sheet is compressed.
        const u=fold(1.53*X+.71*Y+.36*tx),v=fold(1.47*Y-.68*X-.33*ty)
        const crease=min(abs(ax+.53*ay),abs(ax-.73*ay),abs(ay-.17*ax))
        const edge=unit((-X-.42)*4)
        const tornEdge=edge*(.12*fold(19*Y)+.18*fold(6*Y+tx))
        dx+=tornEdge+(.16+.19*p)*(u-v)+.22*p*ax*local
        dy+=(.15+.38*p)*(u+v-.45)+p*(.36*local-.08*ridge(crease,9))
        density=(u-v)*.74+.32*ridge(min(u,v),17)+p*(.36*ridge(crease,22)-.19*local)
        if(min(u,v)<.055)out.glyph=u<v?'/':'\\'
        else if(u-v>.12)out.glyph='/'
        else if(v-u>.22)out.glyph='.'
        break
      }
      case 'fire':{
        // Vertical phase rises over time. The last sideways impulse tips the
        // flame and a short heat pulse lifts new tongues from the contact.
        const rise=unit(.62-Y)
        const gust=this.launchX*this.kick*max(0,1-this.age*2.4)
        const lean=X-.14*rise*tx-.35*rise*gust
        const flick=sin(12*lean+2.4*Y+4.8*t)+.58*cos(21*lean+Y*5+7.2*t)
        const flame=max(0,.5+.45*flick)
        const funnel=bump(8*ax*ax)
        dx+=rise*(.068*sin(Y*6+t*4)+.15*tx+.36*gust)+.20*p*ax*funnel
        dy+=.19-.075*Y-rise*(.55+.35*this.burst+.14*f)*flame*flame+p*(.36*local+.16*rise*funnel)
        density=.20*sin(18*lean+Y*7+t*6)+.17*rise*flame+.18*this.burst*local+.23*p*local-.14*p*rise*funnel
        if(extra>.18)out.glyph=extra>.55?'*':'+'
        break
      }
      case 'crystal':{
        // An octagonal silhouette and triangular cells maintain straight
        // edges. At contact each facet offsets as a unit along its normal.
        const a=1.62*X+.74*Y+.18,b=1.90*Y-.95*X+.12
        const u=a-floor(a),v=b-floor(b),sign=u+v>1?1:-1
        const left=min(u,1-u),right=min(v,1-v),base=abs(u+v-1)*.71
        const edge=min(left,right,base)
        const face=floor(a)*.94+floor(b)*1.62+sign*.96
        const shape=max(abs(X)+.12*abs(Y),abs(Y)+.14*abs(X),.72*(abs(X)+abs(Y)))
        const flatten=1-(.72+max(0,shape-.59)*1.42)*shape/max(.001,distance(X,Y))
        const stress=p*.15+this.burst*.075
        dx=dx*.43+X*flatten+stress*cos(face)
        dy=dy*.43+Y*flatten+stress*sin(face)+p*.09
        density=.22*sin(face)-.14+.97*ridge(edge,14)-stress*.64
        if(edge<.05)out.glyph=edge===base?'-':edge===left?'/':'\\'
        else if(sign===1)out.glyph='\\'
        if(p>.2){
          const chipY=abs(Y)-.48-(X*Y>0?.13:-.11)
          const chipX=abs(X)-.87-.15*p-(Y>0?.07:-.04)
          const chip=unit(1-(abs(chipX+.46*chipY)+.55*abs(chipY))*9.1)
          extra=max(extra,chip*p)
        }
        if(extra>.1)out.glyph=extra>.58?'#':sign>0?'/':'\\'
        break
      }
    }
    out.x=clip(X-dx,4);out.y=clip(Y-dy,4)
    out.density=clip(density,.68)
    out.exterior=unit(extra)
    return out
  }
}
