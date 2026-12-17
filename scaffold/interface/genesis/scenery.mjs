import {h01} from 'city/renderer/grid.ts'

// Board scenes use the same character coordinates and 24-bit seeded hash as
// the City atlas. Compose once, then emit at most one printable glyph per cell.
const {min,max,floor,round,ceil,abs,sin,cos,sqrt,PI}=Math
const clamp=(n,a,b)=>min(b,max(a,n))
const pick=(s,x,y,salt)=>s[floor(h01(x,y,salt)*s.length)]
const pack=(g,tone)=>g.charCodeAt(0)|(tone<<7)
const cache=new Map()
const moods=['violet','city','neighborhood','space','greek']

function layer(w,h){
  const cells=new Uint16Array(w*h)
  function put(x,y,g,tone){
    if(x<0||x>=w||y<0||y>=h)return
    cells[y*w+x]=g===' '?0:pack(g,tone)
  }
  function text(x,y,s,tone){
    for(let i=0;i<s.length;i++)if(s[i]!==' ')put(x+i,y,s[i],tone)
  }
  function line(x0,y0,x1,y1,g,tone){
    const n=max(1,abs(x0-x1),abs(y0-y1))
    for(let j=0;j<=n;j++)put(round(x0+(x1-x0)*j/n),round(y0+(y1-y0)*j/n),g,tone)
  }
  return {w,h,cells,put,text,line}
}

// Leave an open elliptical window for the sentence and the central menu.
function quiet(x,y,w,h){
  const a=((x+.5)/w-.5)/.218,b=((y+.5)/h-.446)/.20
  return a*a+b*b<1
}

function stars({w,h,put},density,bright){
  for(let i=0;i<floor(w*h*density);i++){
    const x=floor(h01(i,4,7)*w),y=floor(h01(i,7,12)*h)
    const n=h01(i,5,14)
    if(bright&&n>.975&&w>58&&h>20){
      put(x-1,y,'-',2);put(x+1,y,'-',2)
      put(x,y-1,"'",2);put(x,y+1,'.',2)
    }
    put(x,y,n>.965?'*':n>.84?'+':'.',bright?(n>.965?6:n>.84?4:n>.60?3:2):n>.90?2:1)
  }
}

function tower(board,x,width,base,height,hero){
  const {put,text}=board
  const y=base-height,mid=x+floor(width/2),right=x+width-1
  const section=(a,b,top,bottom,lit)=>{
    text(a,top,'+'+'-'.repeat(max(0,b-a-1))+'+',lit)
    for(let j=top+1;j<=bottom;j++){
      put(a,j,'|',lit);put(b,j,'|',max(2,lit-1))
      const cornice=hero&&(j-top)%6===0&&b-a>5
      for(let i=a+1;i<b;i++){
        const noise=h01(i,j,135)
        const pane=(i-a)%3!==0
        if(cornice)put(i,j,'=',lit-1)
        else if(!pane&&hero)put(i,j,'|',2)
        else put(i,j,noise>.81?'#':noise>.55?':':noise>.26?'.':' ',noise>.81?lit+1:noise>.55?3:1)
      }
    }
  }
  section(x,right,y,base,hero?5:3)
  if(hero){
    section(x+1,right-1,y-3,y-1,4)
    section(x+2,right-2,y-5,y-4,4)
    put(mid,y-6,'|',5);put(mid,y-7,'|',4);put(mid,y-8,'+',6)
  }else if(width>=6){
    text(x+1,y-1,'[_]',3);put(right-1,y-1,'|',4)
  }
}

function bridge({w,h,put,text},ground){
  const left=round(w*.29),right=w-1-left
  const span=right-left,deck=ground-1
  const rise=max(1,min(floor(span/4),round(h*.108),deck-2-round(h*.67)))
  for(let i=0;i<=span;i++){
    const u=i/span,arch=4*u*(1-u),x=left+i
    const roof=deck-1-round(arch*rise)
    if(i%3===0)for(let y=roof+1;y<deck;y++)put(x,y,'|',3)
    else for(let y=roof+1;y<deck;y++)put(x,y,' ',1)
    put(x,roof,u<.24?'/':u>.76?'\\':'_',5)
    put(x,roof-1,u<.27?'/':u>.73?'\\':'-',4)
    put(x,deck,'=',5)
    put(x,ground,i%5===0?'|':'-',3)
  }
  for(const x of [left,right]){
    text(x-1,deck-3,'+-+',5)
    text(x-1,deck-2,'|:|',4);text(x-1,deck-1,'|:|',4)
    put(x,deck-4,'*',6)
  }
}

function city(board){
  const {w,h,cells,put,text}=board
  const water=clamp(round(h*.11),2,9),shore=h-water-1
  // Distant roofline, then staggered towers and stepped antenna crowns.
  for(let x=0;x<w;){
    const width=3+floor(h01(x,44,71)*4)
    const y=shore-2-floor(h01(x,66,73)*max(2,h*.10))
    for(let j=y;j<shore;j++)for(let i=0;i<width;i++)
      put(x+i,j,j===y?'_':i===0?'|':pick('.. :',x+i,j,17),j===y?3:2)
    x+=width
  }
  for(const side of [0,1]){
    for(let x=0;x<w*.34;){
      const width=clamp(round(w*(.027+.024*h01(x,side,23))),4,13)
      const height=round(h*(.23+.235*h01(x,side,33))*(1-x/w*1.74))
      tower(board,side?w-x-width:x,width,shore-1,max(3,height),false)
      x+=width+1
    }
    if(w>=52&&h>=24){
      const width=clamp(round(w*.055),7,15)
      const mid=round(w*(side?.84:.115))
      const height=round(h*(side?.33:.39))
      tower(board,mid-floor(width/2),width,shore-1,height,true)
    }
  }
  bridge(board,shore-1)
  text(0,shore,'='.repeat(w),4)
  // Trace reflected light beneath the building that emitted it.
  for(let dy=1;dy<=water;dy++){
    for(let x=0;x<w;x++){
      const k=h01(x,dy,55)
      const shift=round(sin(x*.17+dy*1.9)*1.6)
      const source=cells[(shore-2*dy+1)*w+clamp(x+shift,0,w-1)]>>7
      if(k<.21+dy/water*.18)continue
      const tone=clamp(source-floor(dy/water*2)+(k>.74?1:0),1,5)
      put(x,shore+dy,k>.92?'~':source>=4?pick('=-:',x,dy,1):pick('..--',x,dy,2),tone)
    }
  }
}

// Each stream stops at the nearest roof. Its head descends at a stable
// integer rate with a dim tail, separated from the next head by a dark gap.
function streams({w,h,cells}){
  const lanes=[]
  let last=-1
  for(let x=0;x<w;x++){
    const u=abs((x+.5)/w-.5)*2
    if(h01(x,9,5)>.24+.56*u&&x-last<4)continue
    last=x
    let end=round(h*(.13+.55*u)*(.7+.4*h01(x,3,61)))
    end=min(h,end)
    for(let y=0;y<end;y++){
      if(cells[y*w+x]||quiet(x,y,w,h)){end=y;break}
    }
    if(end<2)continue
    const length=max(2,ceil(end*(.39+.29*h01(x,5,62))))
    lanes.push({x,end,length,period:ceil(length*1.71),rate:h01(x,4,78)>.7?2:1,
      offset:floor(h01(x,5,7)*(end+length))})
  }
  return {lanes,ink:new Uint32Array(lanes.reduce((s,l)=>s+l.end,0)),tick:-1,count:0}
}

function rain(layer,w,tick){
  layer.tick=tick;layer.count=0
  for(const {x,end,length,period,rate,offset} of layer.lanes){
    const head=tick*rate+offset+period*2
    for(let y=0;y<end;y++){
      const k=(head-y)%period
      if(k>=length)continue
      const level=k===0?5:k===1?4:1+floor(3*(1-k/length))
      const g=h01(x,y,floor((head-y)/period))<.5?'0':'1'
      layer.ink[layer.count++]=((x+y*w)<<10)|pack(g,level)
    }
  }
}

function tree({put},x,base,height){
  const r=max(2,round(height*.34)),cy=base-height+r
  for(let y=cy-r-1;y<=cy+r;y++)for(let i=-r-2;i<=r+2;i++){
    const u=i/(r+.8),v=(y-cy)/r
    const n=h01(x+i,y,41)
    const edge=u*u+v*v
    if(edge>1+.42*n)continue
    const g=pick("*+.o#'",x+i,y,312)
    put(x+i,y,g,edge>.73?4:2+floor(n*3))
  }
  for(let i=0;i<=base-cy;i++){
    put(x,base-i,'|',5)
    if(height>9)put(x-1,base-i,'|',3)
  }
  for(let i=1;i<=r;i++){
    put(x-i,cy+2-floor(i*.68),'\\',5)
    put(x+i,cy+2-floor(i*.68),'/',4)
  }
  put(x-1,base,'/',4);put(x+1,base,'\\',4)
}

function cottage({put,text},x,base,width,seed){
  const rise=clamp(floor(width*.19)+seed%2,2,6)
  const wall=clamp(round(width*.23)-(seed%3),3,7)
  const eave=base-wall,tip=x+rise,top=eave-rise,right=x+width-1
  const chimney=right-rise-2
  if(width>=14){
    text(chimney,top-2,'[]',5);text(chimney,top-1,'||',4)
    put(chimney,top-3,'~',2);put(chimney+1,top-4,"'",1)
  }
  for(let y=0;y<=rise;y++){
    const a=tip-y,b=tip+1+y,end=right-rise+y
    for(let i=a;i<=end;i++){
      const roof=i>b
      put(i,top+y,roof?((i+y)%4===0?'/':'-'):' ',roof?3:1)
    }
    put(a,top+y,'/',6);put(b,top+y,'\\',5);put(end,top+y,'\\',4)
  }
  text(x,eave,'_'.repeat(width),4)
  if(rise>2)text(tip-1,eave-1,'[+]',5)
  if(width>=19&&rise>=4&&seed%2){
    text(right-10,eave-3,'/\\',6)
    text(right-11,eave-2,'/--\\',5)
    text(right-11,eave-1,'|[]|',5)
  }
  for(let y=eave+1;y<=base;y++){
    for(let i=x;i<=right;i++)put(i,y,i===x||i===right?'|':y===base?'_':' ',4)
  }
  const door=x+floor(width*(seed%2?.58:.46))
  text(door-1,base-2,'+-+',4)
  text(door-1,base-1,'|o|',5)
  text(door-1,base,'|_|',4)
  const window=(i,y)=>{
    text(i,y,'[ ]',4)
    put(i+1,y,h01(i,seed,62)>.32?'#':'+',6)
    if(wall>=5&&y===base-2)text(i,y-1,'[+]',4)
  }
  if(width>=11)window(x+1,base-2)
  if(width>=13)window(right-3,base-2)
  if(wall>=6)for(let i=x+2;i<=right-3;i+=5)window(i,base-4)
}

function neighborhood(board){
  const {w,h,put,text}=board
  stars(board,.018,true)
  const ground=h-clamp(round(h*.08),2,5)
  for(let x=0;x<w;x++){
    const ridge=ground-round((.055+.031*sin(x*.23)+.02*cos(x*.091))*h)-2
    put(x,ridge,pick(".*'o",x,ridge,5),2)
    for(let y=ground;y<h;y++)put(x,y,y===ground?'=':pick('.,..  ',x,y,11),y===ground?3:1)
    if(x%3===0){put(x,ground-2,'+',4);put(x,ground-1,'|',4)}
    else put(x,ground-1,'-',3)
  }
  const lots=clamp(round(w/41),w>=60?2:1,5)
  const available=(w-2)/lots
  for(let i=0;i<lots;i++){
    const x=round(1+i*available)
    const width=clamp(floor(min(h*.55,available*.63))-i%3,11,30)
    const right=i>=lots/2
    const gap=available-width
    const crown=clamp(round(h*(i===0?.29:.21+.08*h01(i,w,31))),5,19)
    const treeX=x+round(right?available-gap*.31-1:gap*.31)
    tree(board,treeX,ground-1,crown)
    cottage(board,x+round(gap*(right?.23:.77)),ground-1,width,i)
  }
  // A gap in the rails and a path widening toward the viewer.
  const gate=lots>1?round(1+floor(lots/2)*available):round(w*.25)
  text(gate-2,ground-1,'|   |',4)
  for(let x=gate-1;x<=gate+1;x++){
    put(x,ground-1,' ',0);put(x,ground-2,' ',0)
  }
  for(let y=ground;y<h;y++){
    const radius=2+y-ground
    put(gate-radius,y,'/',3);put(gate+radius,y,'\\',3)
    for(let i=1-radius;i<radius;i++)put(gate+i,y,pick(' .,_',i,y,101),2)
  }
}

function planet({put},x,y,r,ring,moon){
  // Respect the atlas' 1.5:1 cell height. The rear orbit is hidden by the
  // shaded sphere and the front ellipse crosses it again in the foreground.
  const orbit=front=>{
    const n=ceil(r*7)
    for(let i=-n;i<=n;i++){
      const t=i/n,dx=t*r*1.98
      const dy=-dx*.25+(front?1:-1)*r*.37*sqrt(max(0,1-t*t))
      const g=abs(t)>.96?(front===(t>0)?'/':'\\'):front?'=':'-'
      put(x+round(dx),y+round(dy/1.5),g,front?5:3)
      if(front&&r>5)put(x+round(dx),y+round(dy/1.5)+1,'.',3)
    }
  }
  if(ring)orbit(false)
  for(let j=-ceil(r/1.5);j<=ceil(r/1.5);j++)for(let i=-r;i<=r;i++){
    const u=i/r,v=j*1.5/r,d=u*u+v*v
    if(d>1)continue
    const z=sqrt(1-d)
    const light=clamp(-.55*u-.56*v+.42*z,0,1)
    const stripe=moon?h01(i,j,93)*.30:.18*cos(j*1.55+i*.13)
    let tone=clamp(floor(light*3.4+stripe*4.4)+1,1,5)
    if(moon){
      const pit=min(abs(Math.hypot(u+.52,v+.54)-.137),abs(Math.hypot(u+.07,v+.81)-.08),
        abs(Math.hypot(u-.12,v+.62)-.058))
      if(pit<.034)tone=1
      else if(pit<.064)tone=5
    }
    const rim=d>1-1.7/r
    const g=rim?abs(v)>.78?'=':u*v>0?'/':'\\':moon?pick("..:;o%#",i,j,74):' ..:o#'[tone]
    put(x+i,y+j,g,rim?max(tone,4):tone)
  }
  if(ring)orbit(true)
}

function space(board){
  const {w,h,put,line}=board
  stars(board,.057,true)
  // Diffuse depth behind the sharper stars. The nebula follows a bowed band.
  for(let x=0;x<w;x++){
    const u=x/w-.5,axis=h*(.063+1.7*u*u+.032*sin(x*.16))
    const spread=max(1.5,h*.095)
    for(let y=max(0,floor(axis-spread));y<=min(h-1,ceil(axis+spread));y++){
      const weight=1-abs(y-axis)/spread,noise=h01(x,y,402)
      if(noise<weight*.23)put(x,y,noise>.16?'+':'.',noise>.14?3:2)
    }
  }
  // Small edge-on spiral galaxy, using independent arm and inter-arm samples.
  const ax=round(w*.153),ay=round(h*.23)
  const r=clamp(round(min(w*.12,h*.28)),3,22)
  for(let i=-r;i<=r;i++)for(let j=-r;j<=r;j++){
    const u=i/r,v=(1.6*j+i*.51)/r,d=sqrt(u*u+v*v)
    if(d>1)continue
    const arm=cos(2*Math.atan2(v,u)+11*d)
    const noise=h01(i,j,75)
    if(d<.2||noise<(.43+.38*arm)*(1-d*.75))
      put(ax+i,ay+j,d<.18?'*':arm>.52?'+':'.',d<.2?6:arm>.4?4:2)
  }
  for(const turn of [0,PI])for(let i=1;i<=r*6;i++){
    const progress=i/(r*6),angle=turn+progress*PI*2.2
    const dx=progress*r*cos(angle)
    const dy=(.77*progress*r*sin(angle)-dx*.51)/1.6
    put(ax+round(dx),ay+round(dy),progress<.16?'*':progress<.57?'+':'.',progress<.16?6:progress<.72?4:3)
  }
  const constellation=[[.68,.13],[.735,.17],[.79,.09],[.85,.165],[.92,.14],[.956,.225]]
    .map(([u,v])=>[round(u*w),round(v*h)])
  for(let i=1;i<constellation.length;i++){
    const [x,y]=constellation[i-1],[xx,yy]=constellation[i]
    line(x,y,xx,yy,abs(yy-y)<2?'-':yy>y?'\\':'/',2)
  }
  for(const [x,y] of constellation)put(x,y,'*',6)
  const saturn=clamp(round(min(w*.068,h*.13)),2,14)
  planet(board,round(w*.154),round(h*.72),saturn,true,false)
  planet(board,round(w*.89),round(h*.41),max(2,round(saturn*.51)),false,false)
  const moon=clamp(round(min(w*.345,h*.58)),5,52)
  planet(board,round(w*.945),h+round(moon*.19),moon,false,true)
  if(w>75)planet(board,round(w*.34),round(h*.88),max(2,round(saturn*.43)),false,true)
}

const mirrors={'/':'\\','\\':'/','(':')',')':'(','[':']',']':'[','<':'>','>':'<','{':'}','}':'{'}
function greek({w,h,put}){
  const mid=(w-1)/2,half=floor(mid)
  const both=(x,y,g,tone)=>{
    if(x>mid)return
    const other=w-1-x
    if(x===other&&mirrors[g])g='|'
    put(x,y,g,tone);put(other,y,mirrors[g]||g,tone)
  }
  const text=(x,y,s,tone)=>{for(let i=0;i<s.length;i++)both(x+i,y,s[i],tone)}
  const tiny=w<36||h<17
  const levels=tiny?1:h>=30?5:3
  const podium=h-levels-1,top=h>26?round(h*.055):0
  const width=tiny?min(4,max(1,floor(w*.14))):clamp(round(w*.087),6,15)
  const x=w>=44?1:0
  if(tiny){
    for(let y=0;y<podium;y++){
      if(y===0||y===podium-1)text(x,y,'='.repeat(width),5)
      else if(y===1)text(x,y,'@==@'.slice(0,width),4)
      else text(x,y,'|:||'.slice(0,width),3)
    }
  }else{
    const cap='='.repeat(width)
    text(x,top,cap,5)
    text(x,top+1,'/='+'-'.repeat(width-4)+'=\\',5)
    text(x,top+2,'(@)'+'='.repeat(width-6)+'(@)',6)
    text(x+1,top+3,'-'.repeat(width-2),5)
    for(let y=top+4;y<podium-3;y++){
      for(let i=1;i<width-1;i++)both(x+i,y,i%2?'|':':',i===1||i===width-2?5:i%2?4:2)
    }
    text(x+1,podium-3,'-'.repeat(width-2),5)
    text(x,podium-2,'/'+'_'.repeat(width-2)+'\\',4)
    text(x,podium-1,cap,5)
  }

  // Two branches grow from a tied center. Leaf and stem strokes mirror as
  // glyphs, so a left-facing slash becomes a right-facing slash on the far side.
  const height=podium-top-2
  if(height>=6&&w>=21){
    const reach=max(3,mid-x-width-(tiny?1:4))
    let previous=half
    for(let j=0;j<=height;j++){
      const y=podium-1-j,a=j/height
      const stem=round(mid-reach*sqrt(max(0,1-(a*1.85-1)**2)))
      for(let i=min(previous,stem);i<=max(previous,stem);i++)
        both(i,y,stem===previous?'|':j<height*.53?'\\':'/',4)
      if(j>0&&j%2===0){
        const lower=j<height*.53
        both(stem-1,y,lower?'\\':'/',5)
        both(stem+1,y-1,lower?'/':'\\',5)
        if(!tiny){
          both(stem-2,y-1,'<',4);both(stem+2,y-1,'>',4)
          if(w>=95){
            both(stem-3,y-1,lower?'\\':'/',5)
            both(stem-4,y-2,lower?'\\':'/',4)
            both(stem+3,y-2,lower?'/':'\\',5)
            both(stem+4,y-3,"'",4)
          }
        }
      }
      previous=stem
    }
    if(!tiny){
      text(half-3,podium-1,'<o=@',6)
      text(half-3,podium,'//',4)
      for(let i=1;i<=max(2,floor(w/32));i++)both(half-3*i,top+1+round(i*.28),i===1?'*':'.',3)
    }
  }
  // Continuous key frieze with a mirrored seam below the ribbon.
  const key=levels===5?['========','+-----+ ','| +--+| ','+-+  |+-','========']:
    levels===3?['======','[=][=]','======']:['=-[]-=']
  for(let j=0;j<levels;j++){
    const pattern=key[j]
    for(let i=0;i<=half;i++)both(i,h-levels+j,pattern[i%pattern.length],j===0||j===levels-1?4:5)
  }
}

function miniature(board,mood){
  const {w,h,put,text}=board
  if(mood==='city'){
    for(let x=0;x<w;x+=4){
      const height=max(1,round(h*(.17+.22*abs(2*x/w-1))))
      for(let y=h-height;y<h;y++)text(x,y,y===h-height?'+-+':'|:|',3)
      if(x%8===0)put(x+1,h-height-1,'+',5)
    }
    text(0,h-1,'='.repeat(w),4)
  }else if(mood==='space'){
    stars(board,.08,true)
    planet(board,round(w*.18),round(h*.73),clamp(floor(w*.07),1,3),true,false)
    put(floor(w*.84),floor(h*.19),'*',5)
  }else if(mood==='neighborhood'){
    stars(board,.018,false)
    for(const x of [0,w-8]){
      text(x,h-4,'  /\\',5);text(x,h-3,' /__\\_',4)
      text(x,h-2,' |+|_|',5);text(x,h-1,'-+-+-+-',3)
    }
    if(w>=19)tree(board,round(w*.29),h-1,4)
  }
}

function bake(w,h,mood){
  const b=layer(w,h)
  if(mood==='violet')stars(b,.014,false)
  else if(mood==='greek')greek(b)
  else if(w<36||h<18)miniature(b,mood)
  else if(mood==='city')city(b)
  else if(mood==='neighborhood')neighborhood(b)
  else space(b)
  const streaks=mood==='city'?streams(b):null
  let count=0
  for(let i=0;i<b.cells.length;i++){
    if(!b.cells[i])continue
    if(quiet(i%w,floor(i/w),w,h))b.cells[i]=0
    else count++
  }
  const ink=new Uint32Array(count)
  for(let i=0,n=0;i<b.cells.length;i++)if(b.cells[i])ink[n++]=(i<<10)|b.cells[i]
  return {w,h,ink,streaks}
}

function emit(ink,n,w,put){
  for(let i=0;i<n;i++){
    const cell=ink[i],index=cell>>>10
    put(index%w,floor(index/w),String.fromCharCode(cell&127),(cell>>>7)&7)
  }
}

// The engine calls this only on resize, palette change or the City's 3 Hz
// clock. Keep a single latest geometry per mood, including the rain buffer.
export function scene(cols,rows,mood,time,put){
  if(!Number.isSafeInteger(cols)||!Number.isSafeInteger(rows)||cols<1||rows<1||cols*rows>36000)return
  if(!moods.includes(mood))mood='violet'
  let record=cache.get(mood)
  if(!record||record.w!==cols||record.h!==rows){
    record=bake(cols,rows,mood)
    cache.set(mood,record)
  }
  emit(record.ink,record.ink.length,cols,put)
  if(record.streaks){
    const tick=Number.isFinite(time)?floor(clamp(time,0,1e9)*3):0
    if(record.streaks.tick!==tick)rain(record.streaks,cols,tick)
    emit(record.streaks.ink,record.streaks.count,cols,put)
  }
}
