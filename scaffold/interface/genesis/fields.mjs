// Density fields are sampled at glyph centers. No path or image is painted.
const {sin,cos,abs,exp,sqrt,atan2,max,min,pow,PI}=Math
const d=(x,y)=>sqrt(x*x+y*y)
const soft=(distance,radius)=>max(0,min(1,(radius-distance)*10))
const orb=(x,y,r)=>soft(d(x,y),r)*(.55+.45*max(0,1-d(x+.15*r,y+.35*r)/r))
const ridge=(x,w)=>max(0,1-abs(x)/w)
const turn=PI*2
export const lobes=[['settings',.5,.185],['messages',.218,.5],['phone',.782,.5],['clock',.5,.815]]

export function buds(u,v,t,ratio,filter,opening){
  const k=.16+.84*opening
  const x=u-.5,y=v-.5
  let intensity=orb(x*ratio,y,.12+.03*sin(t*2)+.19*(1-k))
  for(const [id,cx,cy] of lobes){
    const X=(cx-.5)*k,Y=(cy-.5)*k
    const s=filter&&id.startsWith(filter)?1.12:1
    const rx=(X?.179:.159)*s,ry=(Y?.13:.137)*s
    const dx=(x-X)/rx,dy=(y-Y)/ry
    const z=d(dx,dy)+.025*sin(atan2(dy,dx)*6+t*3)
    const w=sin(t*3+z*9)*.08
    const rim=(.33+ridge(z-.86,.22)*.63+w)*soft(z,1)
    const tube=X?abs(y)/.039:abs(x)*ratio/.039
    const along=X?x/X:y/Y
    const neck=along>=0&&along<1?max(0,1-tube*(.65+sin(PI*along))):0
    intensity=max(intensity,(filter&&!id.startsWith(filter)?.26:1)*rim,.68*neck)
  }
  return intensity
}

export function field(kind,x,y,t,n,power,amount,seed){
  let q=x,r=y
  switch(kind){
    case 'orbit': {
      const c=cos(t*.5),s=sin(t*.5)
      const X=x*c+y*s,Y=y*c-x*s
      const phi=atan2(Y,X),r=d(X,Y)
      const ball=orb(X,Y,.55+.065*sin(6*phi+t*1.8)+.05*cos(4*phi-3*t))
      if(ball>.01)return ball*(.88+.12*cos(17*X-11*Y+t))
      const xx=.86*x,yy=.86*y
      let rings=0
      for(const k of [-1,1]){
        const angle=atan2(yy+k*xx*.47,xx*.38)
        const orbit=abs(d(xx,.1*xx+2.7*(yy+k*xx*.47))-1)
        const satellite=.5+.5*cos(angle*k-t*1.14)
        if(orbit<.056&&sin(angle*29+t)>.1)rings=max(rings,.36+satellite*.63)
        if(satellite>.997)rings=max(rings,ridge(orbit,.14))
      }
      return rings
    }
    case 'weave': {
      const r=d(x,y),a=atan2(y,x)+t
      const winding=cos(3*a+7*r)
      return max(orb(x,y,.36)*(1-.24*sin(t*3)),ridge(r-.64-.17*winding,.15)*(.77+.19*sin(9*a)))
    }
    case 'timepiece': {
      const rad=d(x,y),a=atan2(y,x)
      return max(ridge(rad-.87,.1)*(.65+.25*cos(a*3)),abs(sin(6*a))<.1?ridge(rad-.66,.13):0)
    }
    case 'keypad':{
      const ix=Math.round(x/.59),iy=Math.round(y/.50+1.5)
      if(abs(ix)>1||iy<0||iy>3)return 0
      const r=d(x-ix*.59,y-(iy-1.5)*.50)
      return ridge(r-.175,.075)*.82
    }
    case 'graph': {
      const v=abs(x)
      const a=max(orb(x,y+.72,.24),orb(v-.7,y-.53,.24))
      const b=max(v<.7?ridge(y-.53,.055):0,y>-.72&&y<.54?ridge(v-(y+.72)*.56,.065):0)
      return max(a,b*(.47+.36*sin(11*y+8*x-3*t)))
    }
    case 'pair':return max(orb(x+.56,y,.46),orb(x-.56,y,.46)*.7,abs(y)<.68?ridge(x,.025):0)
    case 'line':return abs(x)<1?max(ridge(y,.038)*.5,orb((x+1)%.5-.25,y,.135)):0
    case 'ring': {
      const angle=(atan2(y,x)+turn+PI/2)%turn/turn
      return ridge(d(x,y)-.78,.14)*(angle<amount?1:.19)
    }
    case 'path':return abs(x)<1?ridge(y-.37*sin(x*6),.11)*(x<=amount*2-1?1:.22):0
    case 'compass': {
      const a=atan2(y,x)-t*.37
      const radius=d(x,y)
      return max(ridge(radius-.88,.023)*.65,soft(abs(sin(a)*radius),.18*(1-radius)+.04)*(cos(a)>0?1:.52))
    }
    case 'window': {
      if(abs(x)>1||abs(y)>.72)return 0
      return max(abs(x)>.94||abs(y)>.655||abs(y+.43)<.03?1:0,
        y>-.29&&y<.5&&x>-.77&&x<.32+.32*cos(y*18)&&cos(y*33)>.7?.65:0)
    }
    case 'play': {
      const z=(t*.45)%1
      const player=orb(x+1-z*2,y-.36+.77*sin(PI*z),.107)
      return max(player,abs(x)<1&&abs(x)>.33&&y>.48&&y<.67?.9:0,
        abs(x)<.33&&abs(y-.78+abs(sin(x*25))*.22)<.055?.7:0)
    }
    case 'spiral': {
      const rad=d(x,y)
      const swirl=cos(atan2(y,x)*6+rad*13+t*2)
      return soft(rad,1.13)*(.12+.87*pow(.5+.5*swirl,3))*(1-.62*rad)
    }
    case 'sleep': q=x*.92;r=(y-.24)*2.1;break
    case 'perk':q=x*1.17;r=(y+.08)*.81;break
    case 'shrug':{
      const fray=max(0,min(1,(d(x,y)-.46)*2))
      q=x*(.86+fray*(n-.5)*.66)
      r=(y+.18*cos(4*x))*1.27+(n-.5)*fray*.58+.06*sin(y*35+t*4)
      if(fray>.6&&cos(x*21-4*y+2*t+n*21)>.43)return 0
      break
    }
    case 'wave':r=y/(.76+(.14+power*.47)*(.56+.44*sin(25*x+9*t))*(.3+n));break
  }
  const angle=atan2(r,q)
  const pulse=sin(1.6*t)
  const wave=.112*sin(3*angle+t*1.15)+.068*cos(5*angle-1.21*t)+.035*sin(7*angle+.75*t)
  const len=d(q*(.94+seed*.08),r*(1.07+.055*pulse))
  const rad=.852+.04*pulse+wave
  const u=len/rad
  if(u>1.07)return 0
  const z=sqrt(max(0,1-u*u))
  const spec=exp(-((q+.25)**2+(r+.24)**2)*6.8)
  const edge=pow(1-z,2)*.38
  const light=.22+.49*z-.16*r+.38*spec+edge+.08*sin(11*q+4*r+2*t)
  return max(0,light)*soft(u,1.045)
}
