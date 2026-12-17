// Stage coordinates cover [-1.6,1.6]. Both grids have fixed storage, independent
// of device pixel ratio. Sampling is a read only operation on the finished frame.
const {min,max,round,floor,abs,sin}=Math
const clip=(n,limit)=>max(-limit,min(limit,n))
const side=25, stride=side-1, cells=side*side, scale=stride/3.2

export class Membrane {
  height=new Float32Array(cells)
  speed=new Float32Array(cells)
  energy=0
  clear(){
    this.height.fill(0);this.speed.fill(0);this.energy=0
  }
  impulse(x,y,amount){
    const u=x*scale+stride*.5,v=y*scale+stride*.5
    const i=round(u),j=round(v)
    for(let a=max(1,i-1);a<=min(side-2,i+1);a++){
      for(let b=max(1,j-1);b<=min(side-2,j+1);b++){
        const index=a+b*side
        const weight=max(0,1-((a-u)**2+(b-v)**2)*.44)
        this.speed[index]=clip(this.speed[index]+amount*weight,24)
      }
    }
    this.energy=1
  }
  // Damped wave equation with pinned edges. At h<=1/120 the highest
  // propagation speed gives a Courant number below .19 in either axis.
  advance(h,cloth){
    if(!this.energy||h===0)return
    const z=this.height,v=this.speed
    const tx=cloth?135:475,ty=cloth?325:475
    const drag=1-h*(cloth?5.6:3.8)
    for(let y=1;y<side-1;y++){
      const stop=(y+1)*side-1
      for(let i=y*side+1;i<stop;i++){
        const xForce=z[i-1]+z[i+1]-2*z[i]
        const yForce=z[i-side]+z[i+side]-2*z[i]
        v[i]=clip(v[i]*drag+h*(tx*xForce+ty*yForce-z[i]*11),24)
      }
    }
    let energy=0
    for(let i=side;i<cells-side;i++){
      z[i]=clip(z[i]+v[i]*h,1.3)
      energy=max(energy,abs(z[i]),abs(v[i])*.05)
    }
    this.energy=energy
    if(energy<.001)this.clear()
  }
  read(x,y){
    if(!this.energy||abs(x)>=1.6||abs(y)>=1.6)return 0
    const u=x*scale+stride*.5,v=y*scale+stride*.5
    const i=min(stride-1,floor(u)),j=min(stride-1,floor(v)),index=i+j*side
    const a=u-i,b=v-j,z=this.height
    return (1-b)*(z[index]*(1-a)+z[index+1]*a)+b*(z[index+side]*(1-a)+z[index+side+1]*a)
  }
}

const inkSide=65,mid=32,step=20,count=12
const dots=()=>new Float32Array(count)

// Ballistic sprites are rasterized once per step. No particle iteration or
// allocations happen in the glyph loop, even for a rapid sequence of touches.
export class Flecks {
  x=dots();y=dots();vx=dots();vy=dots();life=dots()
  ink=new Float32Array(inkSide*inkSide)
  active=false
  cursor=0
  clear(){
    this.life.fill(0);this.ink.fill(0);this.active=false;this.cursor=0
  }
  emit(kind,x,y,vx,vy,power){
    const water=kind==='water',fire=kind==='fire'
    if(!water&&!fire&&kind!=='crystal')return
    const amount=water?10:fire?7:5
    for(let n=0;n<amount;n++){
      const i=this.cursor
      this.cursor=(i+1)%count
      const sign=n%2?1:-1
      const variety=((n*7+i*3)%13)/13
      const spread=sign*(.35+.85*variety)
      this.x[i]=x+spread*(water?.22:fire?.28:.41)
      this.y[i]=y-.06-.29*variety
      this.vx[i]=spread*(fire?.45:1.26)+.18*vx
      this.vy[i]=-(fire?1.4:water?2.5:1.8)*(.84+.5*power-.3*variety)+min(0,vy*.13)
      this.life[i]=.59+.34*variety
    }
    this.active=true
  }
  advance(h,kind){
    if(!this.active)return
    const fire=kind==='fire'
    const gravity=fire?-.75:kind==='water'?6.9:4.6
    for(let i=0;i<count;i++){
      if(this.life[i]<=0)continue
      this.life[i]-=h
      this.vy[i]+=gravity*h
      this.y[i]+=this.vy[i]*h
      this.x[i]+=(this.vx[i]+(fire?.38*sin(i*4+this.life[i]*17):0))*h
    }
  }
  raster(kind){
    if(!this.active)return
    this.active=false
    const pixels=this.ink,crystal=kind==='crystal',fire=kind==='fire'
    pixels.fill(0)
    for(let i=0;i<count;i++){
      if(this.life[i]<=0)continue
      this.active=true
      const x=mid+this.x[i]*step,y=mid+this.y[i]*step
      const fade=min(1,this.life[i]*4)
      const r=crystal?2.4:fire?1.32:1.7
      for(let j=max(0,round(y)-3);j<=min(inkSide-1,round(y)+3);j++){
        for(let k=max(0,round(x)-3);k<=min(inkSide-1,round(x)+3);k++){
          const a=k-x,b=j-y
          const d=crystal?abs(a+.42*b)+.65*abs(b):a*a+(fire?.46:.74)*b*b
          const value=max(0,1-d/(crystal?r:r*r))*fade
          const index=k+j*inkSide
          pixels[index]=max(pixels[index],value)
        }
      }
    }
  }
  read(x,y){
    if(!this.active||abs(x)>1.6||abs(y)>1.6)return 0
    return this.ink[round(x*step+mid)+round(y*step+mid)*inkSide]
  }
}
