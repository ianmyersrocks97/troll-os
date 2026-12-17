// Board 05. Build one glyph-density field per frame. The existing Contact
// supplies spring displacement, membrane samples, particles and the tear axis.
// Coordinates are glyph radii around the center, with y increasing downward.
const {abs,min,max,round,floor,ceil,sin,cos,sqrt,PI}=Math
const unit=v=>min(1,max(0,v))
const clip=(v,r)=>min(r,max(-r,v))
const bump=x=>1/(1+x*x)
const frac=x=>x-floor(x)
const finite=n=>Number.isFinite(n)?n:0
const glyphs=Array.from({length:128},(_,n)=>n>=33&&n<=126?String.fromCharCode(n):'')
const tau=2*PI
function grain(i){
  let h=Math.imul(i+19,0x9e3779b1)
  h=Math.imul(h^(h>>>16),0x7feb352d)
  return ((h^(h>>>15))>>>0)/4294967296
}

export class MaterialField {
  level=new Float32Array(0)
  glyph=new Uint8Array(0)
  vx=new Float32Array(36)
  vy=new Float32Array(36)
  count=0

  prepare(contact,kind,time,cols,rows,radius,scale,detail=1){
    this.count=0
    if(!Number.isInteger(cols)||!Number.isInteger(rows)||cols<1||rows<1||
       cols>360||cols*rows>36000||!Number.isFinite(radius)||radius<.1||radius>360||
       !Number.isFinite(scale)||scale<.25||scale>8||!contact?.flecks||!contact.wave)return false
    if(kind!=='water'&&kind!=='cloth'&&kind!=='paper'&&kind!=='fire'&&kind!=='crystal')return false
    const count=this.count=cols*rows
    if(this.level.length<count){
      this.level=new Float32Array(count)
      this.glyph=new Uint8Array(count)
    }else{
      this.level.fill(0,0,count);this.glyph.fill(0,0,count)
    }
    this.contact=contact;this.kind=kind
    this.cols=cols;this.rows=rows
    this.radius=radius;this.scale=scale
    this.t=contact.reduced?0:clip(finite(time),1e7)
    this.stride=detail===2&&!contact.down?2:1
    const rx=clip(contact.rootX,.34),ry=clip(contact.rootY,.27)
    this.x0=(cols-1)*.5+rx*radius
    this.y0=(rows-1)*.5+ry*radius/scale
    this.w=radius*(1-.55*abs(rx)-.028*contact.pull)
    this.h=radius/scale*(1-.59*abs(ry)-.028*contact.pull)
    this.tx=clip(contact.tugX,1);this.ty=clip(contact.tugY,1)
    this.p=clip(contact.press,1)*(1-contact.tear)*(1-.4*contact.pull)
    this.ax=clip(contact.anchorX+this.tx-rx,.9)
    this.ay=clip(contact.anchorY+this.ty-ry,.92)
    if(kind==='water')this.water()
    else if(kind==='cloth')this.cloth()
    else if(kind==='fire')this.fire()
    else if(kind==='paper')this.paper()
    else this.crystal()
    return true
  }

  sample(i,x,y,out){
    out.x=x=clip(finite(x),4);out.y=y=clip(finite(y),4)
    out.q=out.exterior=out.density=0;out.glyph=''
    if(!Number.isInteger(i)||i<0||i>=this.count)return out
    const c=this.contact
    let extra=c.flecks.read(x,y)
    if(abs(c.split)>.001){
      const a=c.axisX,b=c.axisY,s=clip(c.split,.42),torn=c.tear
      const u=x*a+y*b,v=-x*b+y*a
      if(torn&&abs(u)<.78)extra=max(extra,.83*torn*unit(1-abs(v)/(.065+.17*u*u)))
      const along=(u-(u<0?-1:1)*.68*torn)/(1+.5*s-.72*torn)
      const across=v/(1-.23*s-.28*torn)
      const col=round((this.cols-1)*.5+(along*a-across*b)*this.radius)
      const row=round((this.rows-1)*.5+(along*b+across*a)*this.radius/this.scale)
      i=col>=0&&col<this.cols&&row>=0&&row<this.rows?row*this.cols+col:-1
    }
    if(i>=0){
      out.q=this.level[i];out.glyph=glyphs[this.glyph[i]]
    }
    out.exterior=extra
    if(extra>out.q)out.glyph=this.kind==='water'?(extra>.56?'@':'o'):
      this.kind==='fire'?(extra>.55?'*':'+'):this.kind==='crystal'?'/':'-'
    return out
  }

  // Raster primitives work entirely in glyph cells. Offstage marks are clipped.
  mark(x,y,q,g){
    const col=round(this.x0+x*this.w),row=round(this.y0+y*this.h)
    if(col<0||col>=this.cols||row<0||row>=this.rows)return
    const i=col+row*this.cols
    if(q>=this.level[i]){
      this.level[i]=unit(q);this.glyph[i]=g.charCodeAt(0)
    }
  }

  drop(x,y,r,q,sign=1){
    const rows=max(1,round(r*this.h))
    for(let j=-rows;j<=rows;j++){
      const v=j/rows
      const span=max(0,round(.69*r*sqrt(1-v*v)*this.w))
      for(let k=-span;k<=span;k++){
        const glint=k<0&&j<0
        const g=glint?'@':j===-rows?'o':j===rows?'u':k===span?')':k===-span?'(':'0'
        this.mark(x+k/this.w-sign*r*v*.22,y+v*r,q*(glint?1:.84),g)
      }
    }
  }

  // A spreading crown rises out of the back of a pool. The nested ellipses
  // cross the foreground only where the corresponding wave reaches the lip.
  water(){
    const {t,p,tx,ty,ax,contact:c,cols,rows,w,h,x0,y0,stride}=this
    const sway=.035*sin(t*2.4)+tx*.16
    const phase=sin(t*2.1)
    for(let j=0;j<rows;j++){
      const y=(j-y0)/h
      if(y<-.99||y>.97)continue
      const pool=(y-.51)*3.04
      const height=.51-y
      const lift=unit(height*.85)
      const center=sway*lift+.38*tx*lift+p*.26*ax
      const bend=sin(13*y+t*2.4)
      const width=(.28+.044*sin(6*lift+.82))*(1-lift)+.042+.14*bump(13*(height-.015))
      const lip=.062+.144*lift+.62*lift*lift+.17*lift*p
      for(let i=0;i<cols;i+=stride){
        const x=(i-x0)/w
        if(abs(x)>1.29)continue
        const k=i+j*cols,rnd=grain(k)
        const wave=c.wave.read(x,y)
        const side=x<center?-1:1
        const u=abs(x-center)+.018*bend+.048*wave
        const rx=x-.12*ax*p
        const radial=sqrt(rx*rx+pool*pool)
        const edge=unit((1.03-radial)*9)
        let q=0,g='.'
        if(radial<1.08){
          const shimmer=sin(y*51-t*2+sin(x*6-t))
          q=edge*(.16+.11*shimmer+.13*wave+.11*rnd)
          g=shimmer>.23?'~':rnd>.45?'-':'.'
        }
        // Two tapering sheets curve outward. The split between them follows
        // the contact position, while the transmitted wave wrinkles each rim.
        if(height>-.09&&height<1.45){
          const jet=height+.11*ty-.09*side*sin(2.3*t)-.24*p+.11*wave
          const notch=p*.096*bump(5*(x-ax))
          const d=(u-lip)/max(.028,width-.025*p-notch)
          const fin=abs(u-lip*.64-.028*bend)
          const foam=unit((1.22-jet)*13)*unit((1.13-abs(d))*5.8)
          const fork=unit((.096-fin)*15)*unit((.82-jet-.51*notch)*11)
          const body=max(foam,fork)*unit((height+.14-.25*u*u)*9)
          if(body>.05){
            const glint=.5+.5*cos(4*d+12*y+t*3+side*.7)
            const l=body*(.455+.18*glint+.11*(1-lift)+.07*wave+.07*rnd+.057*sin(33*height-t*3))
            if(l>q){
              q=l
              g=body<.4?':':abs(d)>.83?'o':glint>.8?'@':glint>.48?'0':rnd>.45?'o':'8'
            }
          }
        }
        if(radial>.34&&radial<1.27){
          const pos=radial+.025*sin(9*x+6*y-t*2)+.047*wave
          const band=abs(frac((pos+.025*phase)*4.6)-.5)
          const ring=unit((.22-band)*7)*(.48+.26*rnd+.09*cos(x*7+t))
          if(ring>q){
            q=ring
            g=abs(rx)>radial*.85?'o':rnd>.55?'~':'-'
          }
        }
        if(q>0){
          this.level[k]=unit(q);this.glyph[k]=g.charCodeAt(0)
          if(stride===2&&i+1<cols){this.level[k+1]=this.level[k];this.glyph[k+1]=this.glyph[k]}
        }
      }
    }
    for(let a=0;a<4;a++){
      const r=.53+.211*a+.025*sin(2*t+a)
      const count=ceil(tau*r*w)
      for(let i=0;i<count;i++){
        const angle=i*tau/count,front=sin(angle)
        if(front<0&&a<2||a>1&&i%9<2)continue
        const x=r*cos(angle),y=.52+r*.314*front
        const glitter=.5+.5*sin(angle*11-2.5*t+a)
        this.mark(x+.12*p*ax,y+.02*c.wave.read(x,y),.59+.24*glitter,
          abs(front)<.28?'o':glitter>.78?'8':glitter>.4?'~':':')
      }
    }
    for(let i=0;i<30;i++){
      const s=i<15?-1:1
      const z=(i%15)/14
      const x=s*(.45+z*.58)+sway*.41+tx*.29
      const y=.10-.72*z+.22*z*z-.26*p-.085*sin(t*2.6+i*.71)
      if(i%5!==1)this.mark(x,y,.48+.25*grain(i+5),i%4===0?'o':i%3===0?':':'.')
    }
    for(let i=0;i<29;i++){
      const side=i%2?1:-1
      const f=frac(i*.618+t*.23)
      const x=side*(.46+grain(i)*.54+.062*p+f*.075)+sway*.62+tx*.17
      const y=-.12-.83*(1-(2*f-1)**2)*(.57+.43*grain(i+21))-.08*p
      if(i%3===0)this.drop(x,y,.043+.021*grain(i+5),.87,side)
      else this.mark(x,y,.4+.35*grain(i+47),i%3===1?'o':i%4===1?'0':'*')
    }
    this.drop(sway*.6+p*.33*ax,-.48+.16*sin(t*2.3)-.14*p,.082,.90)
  }

  // The top seam is held by two high points. Rows of stitches follow curved
  // catenaries between them, while long pleats open toward the scalloped hem.
  cloth(){
    const {t,p,tx,ty,ax,contact:c,cols,rows,w,h,x0,y0,stride}=this
    const billow=sin(t*1.65)
    for(let j=0;j<rows;j++){
      const y=(j-y0)/h
      if(y< -1.08||y>1.04)continue
      const lower=unit((y+.83)*.63)
      const drift=.055*sin(t*1.6+y*3.4)+.12*tx*(1-lower)
      const span=.78+.29*lower+.037*sin(y*5.5+t*1.95)
      for(let i=0;i<cols;i+=stride){
        const x=(i-x0)/w
        if(abs(x)>1.33)continue
        const k=i+j*cols,rnd=grain(k)
        const wave=c.wave.read(x,y)
        const hold=bump((x-ax)*3.5)
        const u=(x-drift-.056*wave-.47*hold*tx*(1-lower))/span
        const rim=abs(u)
        if(rim>1.03)continue
        const rise=cos(u*5.12+.17*billow-.14*tx)
        const top=-.52+.236*rise+.074*u*u+.65*unit((rim-.79)*4.72)**2
          +hold*(.27*p+.56*ty)+.038*billow+.12*wave
        const pleat=16.2*u+1.65*sin(4.65*y-2.5*u+.82*billow)+.74*cos(5.4*y+6.3*u)+1.15*wave+.24*cos(t*.95+5.4*u)
        const light=.5+.5*cos(pleat)
        const bottom=.68+.085*cos(10*u+t*.71)+.105*light+.043*billow+.16*hold*ty-.055*rim
        if(y<top||y>bottom)continue
        const fall=(y-top)/max(.05,bottom-top)
        const hem=min(fall,1-fall)
        const sheet=cos(8.5*u+1.4*lower+.76*billow)+.32*sin(31*u+3*y)
        const stitch=frac(fall*12.8-.15*light+.041*sheet)
        const crest=unit(1-abs(stitch-.44)*4)
        const ridge=unit((.055-hem)*23)
        const swag=unit(1-rim*1.65)*(1-fall)
        const lift=light*(.31-.14*swag)+sheet*.061+.057*wave+.15*swag*cos(32*fall-.16*light)
        const q=.29+lift+.104*crest+.052*rnd+.15*ridge+.056*(1-fall)
        let g=light<.056?'|':light<.18?':':light<.34?(sin(pleat)>0?'/':'\\'):light<.51?'u':light<.73?'o':light<.88?'0':'@'
        if(stitch<.25&&light>.11)g=stitch<.12?'o':'0'
        if(swag>.22&&light<.34)g=crest>.34?'o':'u'
        if(hem<.026)g=fall>.5?'w':'@'
        this.level[k]=unit(q);this.glyph[k]=g.charCodeAt(0)
        if(stride===2&&i+1<cols){this.level[k+1]=this.level[k];this.glyph[k+1]=this.glyph[k]}
      }
    }
  }

  // Curved thermal plumes share a bed of coals. Their outer curls overlap at
  // low heat, leaving red fringes around each independent gold core.
  fire(){
    const {t,p,tx,ty,ax,contact:c,cols,rows,w,h,x0,y0,stride}=this
    const gust=c.kick*c.launchX*max(0,1-c.age*2.4)
    for(let j=0;j<rows;j++){
      const y=(j-y0)/h
      if(y< -1.1||y>.91)continue
      const lift=.72-y
      const bed=unit(1-abs(y-.44)*2.65)
      for(let i=0;i<cols;i+=stride){
        const x=(i-x0)/w,k=i+j*cols,rnd=grain(k)
        if(abs(x)>1.07||abs(x)>.60+bed*.36)continue
        const edge=unit((.8-y-.35*x*x)*9)
        const warmth=.4+.16*sin(21*x-t*3)+.095*rnd
        this.level[k]=unit(bed*warmth*edge);this.glyph[k]=rnd>.48?42:43
        if(stride===2&&i+1<cols){this.level[k+1]=this.level[k];this.glyph[k+1]=this.glyph[k]}
      }
      if(lift<0)continue
      for(let a=0;a<12;a++){
        const base=(a-5.5)*.146
        const sign=base<0?-1:1
        const press=p*bump((base-ax)*4.6)
        const flutter=sin(t*3.45+a*5.24)+.42*cos(t*6.46-a*2.84)
        const reach=.81+(.82-abs(base))*.71+.33*grain(a*19+8)+.11*flutter
          +.15*c.burst-.53*press+.17*p-.15*ty
        const v=(lift-.22*base*base)/max(.32,reach)
        if(v<0||v>1)continue
        const bend=sin(v*8.7+t*3.9+a*2.22)+.48*sin(v*15+t*6.1-2.2*a)
        const drift=.136*sign*v+.16*press*sign+.074*bend+.045*sin(8*v+t*3)
        const center=base+drift+v*(.41*tx+.51*gust)
        const spread=.018+(.161+.054*cos(v*8.5+a*1.23+t*3.2))*(1-v*v)
        const left=max(0,ceil(x0+(center-spread)*w))
        const right=min(cols-1,floor(x0+(center+spread)*w))
        for(let i=left;i<=right;i+=stride){
          const k=i+j*cols,rnd=grain(k)
          const d=abs((i-x0)/w-center)/spread
          const hot=unit(1-d*d)
          const heat=.28+.16*rnd+.067*flutter+.095*(1-v)+.376*hot*(1-.68*v)+.093*c.burst
          const q=unit(heat-.11*abs(base)-.046*abs(bend))
          if(q<=this.level[k])continue
          const g=d>.89?'.':q>.81?'@':q>.72?'#':q>.61?'%':q>.52?'*':rnd>.6?'+':bend>0?'{':'}'
          this.level[k]=q;this.glyph[k]=g.charCodeAt(0)
          if(stride===2&&i+1<cols){this.level[k+1]=q;this.glyph[k+1]=this.glyph[k]}
        }
      }
    }
    for(let i=0;i<86;i++){
      const life=frac(i*.473+t*(.45+.23*grain(i+80)))
      const height=.22+life*(1.22+.42*grain(i))
      const drift=.17*sin(5*life+t+i*1.2)+.11*sin(9*life-2*t)
      const x=(grain(i+40)-.5)*1.98+drift*.63+life*(.23*tx+.32*gust)
      const y=.54-height
      const q=.27+.48*grain(i+60)+.09*c.burst
      if(y> -1.06){
        this.mark(x,y,q,i%7===1?'#':i%4===0?'*':'+')
        if(i%4===0)this.mark(x-.018*drift,y+.045,q*.64,'.')
      }
    }
  }

  vertex(i,x,y){
    this.vx[i]=this.x0+x*this.w
    this.vy[i]=this.y0+y*this.h
  }

  // Facet rasterizer with a discrete hatch direction on each plane. Screen
  // bounds are clipped before the inner loop, including a partly visible shard.
  triangle(a,b,c,tone,stroke){
    const ax=this.vx[a],ay=this.vy[a],bx=this.vx[b],by=this.vy[b],cx=this.vx[c],cy=this.vy[c]
    const area=(bx-ax)*(cy-ay)-(cx-ax)*(by-ay)
    if(abs(area)<.01)return
    const left=max(0,ceil(min(ax,bx,cx))),right=min(this.cols-1,floor(max(ax,bx,cx)))
    const top=max(0,ceil(min(ay,by,cy))),bottom=min(this.rows-1,floor(max(ay,by,cy)))
    const abx=(bx-ax)/area,aby=(by-ay)/area,acx=(cx-ax)/area,acy=(cy-ay)/area
    const crystal=this.kind==='crystal',back=stroke==='\\'
    const code=stroke.charCodeAt(0)
    for(let y=top;y<=bottom;y++){
      for(let x=left;x<=right;x++){
        const u=(x-ax)*acy-(y-ay)*acx
        const v=(y-ay)*abx-(x-ax)*aby
        if(u<-.00001||v<-.00001||u+v>1.00001)continue
        const i=x+y*this.cols,rnd=grain(i)
        const h=(x+(back?-y:y)*2+3*a+area%23+128)%7
        const bevel=min(u,v,1-u-v)
        const dark=h<1.8&&bevel>.07
        let q=tone+.098*(rnd-.5)+(bevel<.043?.09:0)
        let g=code
        if(crystal){
          if(dark&&tone<.7){q*=.61;g=58}
          else if(bevel<.06&&rnd>.52)g=43
          else if(tone>.74&&rnd>.23)g=rnd>.71?64:35
        }else{
          if(dark){q*=.74;g=rnd<.4?46:58}
          else if(tone>.65&&rnd>.27)g=rnd>.85?64:rnd>.56?35:77
          else if(tone<.38&&rnd<.32)g=46
        }
        this.level[i]=unit(q);this.glyph[i]=g
      }
    }
  }

  seam(a,b,q,spark=false){
    const x=this.vx[a],y=this.vy[a],dx=this.vx[b]-x,dy=this.vy[b]-y
    const steps=max(1,ceil(max(abs(dx),abs(dy))))
    const code=abs(dy)<abs(dx)*.28?45:abs(dx)<.25*abs(dy)?124:dx*dy<0?47:92
    for(let s=0;s<=steps;s++){
      const i=round(x+dx*s/steps),j=round(y+dy*s/steps)
      if(i<0||i>=this.cols||j<0||j>=this.rows)continue
      const k=i+j*this.cols
      const end=s===0||s===steps
      this.level[k]=unit(q+(end?.08:.064*(grain(k)-.5)))
      this.glyph[k]=end&&spark?42:end?43:q>.82&&s%3!==0?35:code
    }
  }

  paper(){
    const {ax,ay,p,tx,ty,t,contact:c}=this
    const squeeze=p*.17+c.pull*.07
    const rustle=sin(t*1.5)
    for(let i=0;i<30;i++){
      const x=paperX[i],y=paperY[i]
      const lock=bump(3.9*((x-ax)**2+(y-ay)**2))
      const ridge=grain(i+183)-.5
      this.vertex(i,x+tx*lock*.31-squeeze*x*lock+p*.12*ridge+.013*rustle*ridge,
        y+ty*lock*.34+.39*p*lock+p*ridge*.19+rustle*.03*sin(x*6+.6))
    }
    for(let j=0;j<4;j++)for(let i=0;i<5;i++){
      const k=i+j*6
      const a=k,b=k+1,d=k+6,e=k+7
      const turn=grain(k+7)>.48
      const light=grain(k+6)*.19+.715+(i===2?.044:0)-.11*squeeze
      const shadow=grain(k+24)*.21+.36+.032*rustle
      this.triangle(a,b,turn?e:d,turn?light:shadow,turn?'/':'\\')
      this.triangle(d,e,turn?a:b,turn?shadow:light,turn?'\\':'/')
    }
    for(let j=0;j<4;j++)for(let i=0;i<5;i++){
      const k=i+j*6,turn=grain(k+7)>.48
      if(!j)this.seam(k,k+1,.94)
      if(j===3)this.seam(k+6,k+7,.79)
      if(i===4)this.seam(k+1,k+7,.88)
      if(i===0)this.seam(k,k+6,.76)
      this.seam(turn?k:k+1,turn?k+7:k+6,.78+.19*grain(k+64))
      if(grain(k+3)>.57)this.seam(k,k+1,.86)
    }
    // Overlapping flap in the foreground. Its long edge crosses the short,
    // randomly oriented creases of the crumple underneath it.
    this.triangle(24,9,10,.84,'/')
    this.triangle(24,10,19,.31,'/')
    this.triangle(19,10,16,.69,'\\')
    this.seam(24,9,.94);this.seam(9,10,.97)
    this.seam(24,10,.77);this.seam(19,10,.92);this.seam(19,16,.68)
    // Ragged fibres along one torn edge, with a few lifted slivers below it.
    for(let j=0;j<this.rows;j++){
      let i=j*this.cols
      const stop=i+this.cols
      while(i<stop&&!this.level[i])i++
      if(i>=stop)continue
      const nib=floor((.035+.14*grain(j+37))*this.w)
      const start=max(j*this.cols,i-nib)
      for(let k=start;k<i;k++){
        this.level[k]=.44+.49*grain(k+37)
        this.glyph[k]=k%4===0?39:k%3===0?45:47
      }
    }
    for(let i=0;i<9;i++){
      const x=-1.02+2.03*grain(i+13),y=.74+.15*grain(i+18)
      this.vertex(30,x-.06,y);this.vertex(31,x,y-.055);this.vertex(32,x+.08,y)
      this.triangle(30,31,32,.58,'/')
      this.seam(30,31,.86);this.seam(31,32,.68)
    }
  }

  // Five-point cross section with a two-plane termination. Each crystal
  // responds as a single rigid piece, even when neighboring pieces separate.
  prism(bx,by,tx,ty,r,light,phase){
    const {p,ax,contact:c}=this
    const side=bx<ax?-1:1
    const influence=bump((tx-ax)*2.8)
    const stress=.18*p+.11*c.burst
    const offset=side*stress*(.55+.68*influence)
    bx+=offset*.37;tx+=offset*.80+.09*this.tx
    by+=.11*p*influence;ty+=.46*p*influence+.12*this.ty
    const dx=tx-bx,dy=ty-by,d=max(.01,sqrt(dx*dx+dy*dy))
    const u=-dy*r/d,v=dx*r/d
    this.vertex(0,tx,ty)
    this.vertex(1,bx+.72*dx-u,by+.72*dy-v)
    this.vertex(2,bx+.51*dx+.16*u,by+.51*dy+.16*v)
    this.vertex(3,bx+.68*dx+u,by+.68*dy+v)
    this.vertex(4,bx+.12*dx-.88*u,by+.12*dy-.88*v)
    this.vertex(5,bx-.05*dx+.21*u,by-.05*dy+.21*v)
    this.vertex(6,bx+.1*dx+.8*u,by+.1*dy+.8*v)
    this.vertex(7,bx+.33*dx-.93*u,by+.33*dy-.93*v)
    const flash=.055*cos(this.t*1.1+phase)
    this.triangle(1,4,5,.43+light,'/')
    this.triangle(1,2,5,.51+light,'/')
    this.triangle(2,3,5,.27+light,'\\')
    this.triangle(3,5,6,.21+light,'\\')
    this.triangle(0,1,2,.87+flash,'/')
    this.triangle(0,2,3,.45+light+flash,'\\')
    this.seam(4,1,.59);this.seam(4,5,.52)
    this.seam(5,6,.45);this.seam(6,3,.59)
    this.seam(0,1,.93,true);this.seam(0,3,.82)
    this.seam(0,2,.84);this.seam(1,2,.94);this.seam(2,3,.76)
    this.seam(2,5,.77);this.seam(7,2,.65+flash)
    this.mark(tx,ty,1,'*')
  }

  crystal(){
    this.prism(-.19,.54,-.54,-.78,.295,.06,4)
    this.prism(.01,.52,.09,-.60,.271,-.03,2)
    this.prism(-.65,.69,-1.04,-.07,.267,.03,3)
    this.prism(.34,.60,.68,-.91,.42,.035,1)
    this.prism(.63,.69,1.02,-.30,.236,-.02,6)
    this.prism(-.36,.72,-.13,-.33,.378,.017,5)
    this.prism(.04,.79,.52,-.09,.36,.09,7)
    const p=this.p
    for(let i=0;i<13;i++){
      const sign=i%2?1:-1
      const x=sign*(.45+.61*grain(i+38)+.19*p)
      const y=i<7?.76+.16*grain(i+9):-.42-.56*grain(i+46)-p*.08
      const r=.049+.033*grain(i+71)+.023*p
      this.vertex(0,x+sign*.66*r,y-r)
      this.vertex(1,x-.62*r,y)
      this.vertex(2,x+.61*r,y-.15*r)
      this.vertex(3,x-sign*.66*r,y+r)
      this.triangle(0,1,2,.8,'/');this.triangle(1,2,3,.48,'\\')
      this.seam(1,0,.85);this.seam(2,3,.58)
    }
  }
}

// Authored irregular folds. Each pair of adjacent rows forms one strip of
// paper with independent mountain and valley creases.
const paperX=[
  -.94,-.57,-.26,.06,.51,.85,
  -.77,-.49,-.11,.19,.56,1.02,
  -.98,-.68,-.31,.06,.50,.86,
  -.88,-.52,-.22,.20,.64,1.04,
  -1.04,-.58,-.17,.21,.50,.91
]
const paperY=[
  -.29,-.68,-.64,-.36,-.76,-.47,
  -.07,-.39,-.22,-.27,-.36,-.14,
  .14,.03,-.15,.10,-.05,.08,
  .35,.49,.22,.38,.25,.48,
  .62,.56,.77,.54,.69,.61
]
