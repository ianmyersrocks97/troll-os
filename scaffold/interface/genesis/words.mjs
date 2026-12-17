// Only the string explicitly submitted to the word engine enters a plan.
// A mark owns one complete grapheme for the whole flight, even when it is wide.
import firebird from './shapes/firebird.json' with {type:'json'}

const segmenter=new Intl.Segmenter('en',{granularity:'grapheme'})
const wide=/[\u1100-\u115F\u2329\u232A\u2E80-\uA4CF\uA960-\uA97C\uAC00-\uD7A3\uF900-\uFAFF\uFE10-\uFE19\uFE30-\uFE6F\uFF01-\uFF60\uFFE0-\uFFE6\u{16FE0}-\u{18DFF}\u{1AFF0}-\u{1B2FF}\u{20000}-\u{3FFFF}]/u
const emoji=/[\ufe0f\u20e3\p{Emoji_Presentation}]/u
export const cellsWide=g=>wide.test(g)||emoji.test(g)?2:1
const {min,max,floor,round,abs,cos,sin}=Math
const bound=(x,end=1)=>min(end,max(0,x))
const ease=t=>t*t*(3-2*t)
const phaseOf=t=>typeof t==='number'&&!Number.isNaN(t)?bound(t):0
const still=Object.freeze({x:0,y:0})
const plans=new WeakMap()
const approved=new WeakSet()
const own=(o,k)=>Object.getOwnPropertyDescriptor(o,k)?.value

export function loadShape(value){
  if(approved.has(value))return value
  const id=value&&typeof value==='object'&&own(value,'id')
  const raw=id&&own(value,'points')
  if(typeof id!=='string'||!/^[-a-z0-9]{1,32}$/.test(id)||
     !Array.isArray(raw)||!raw.length||raw.length>2048)throw Error('Choose a shape with 1 to 2048 points.')
  const points=[]
  for(let i=0;i<raw.length;i++){
    const point=own(raw,i)
    if(!Array.isArray(point)||point.length!==2)throw Error('Each point needs two coordinates between -1 and 1.')
    const x=own(point,0),y=own(point,1)
    if(!Number.isFinite(x)||!Number.isFinite(y)||abs(x)>1||abs(y)>1)
      throw Error('Each point needs two coordinates between -1 and 1.')
    points.push(Object.freeze([x,y]))
  }
  const shape=Object.freeze({id,field:'points',on:'custom',motion:'pulse',points:Object.freeze(points)})
  approved.add(shape)
  return shape
}
const bird=loadShape(firebird)

function groupsOf(text){
  const marks=[],groups=[]
  let word=-1,run
  for(const {segment:g,index} of segmenter.segment(text)){
    const space=/^\s/u.test(g),lineBreak=/[\r\n\u2028\u2029]/u.test(g)
    if(!run||space||run.space){
      if(!space)word++
      run={space,lineBreak,items:[],width:0}
      groups.push(run)
    }
    const w=cellsWide(g),id=max(0,word)
    const m={g,glyph:g,index,owner:marks.length,word:id,sourceWord:id,w,
      fg:7-id%3,bg:0,layer:'overlay',vx:0,vy:0,velocity:still}
    marks.push(m);run.items.push(m);run.width+=w
  }
  return {marks,groups}
}

// Prefer a readable measure. Try all available columns before compressing
// lines on screens that physically cannot accommodate the submitted text.
function layout(marks,groups,cols,rows,wrap){
  const widths=[0]
  let x=0,y=0
  const next=()=>{x=0;widths[++y]=0}
  for(const run of groups){
    if(run.lineBreak){
      const m=run.items[0]
      m.x=min(x,wrap-m.w);m.y=y
      widths[y]=max(widths[y],m.x+m.w)
      next();continue
    }
    if(!run.space&&run.width<=wrap&&x+run.width>wrap)next()
    for(const m of run.items){
      if(x+m.w>wrap){
        // A separator at the margin stays with the preceding line. It still
        // has an owner, even when there is no spare column for blank ink.
        if(run.space){m.x=wrap-m.w;m.y=y;continue}
        next()
      }
      m.x=x;m.y=y
      x+=m.w;widths[y]=x
    }
  }
  if(widths.length>rows&&wrap<cols)return layout(marks,groups,cols,rows,cols)
  const top=floor((rows-widths.length)/2)
  for(const m of marks){
    m.x=bound(m.x+floor((cols-widths[m.y])/2),cols-m.w)
    m.y=top>=0?top+m.y:round(m.y*(rows-1)/(widths.length-1))
  }
}

// Only the shipped points have known topology. Uploaded shapes remain a
// bounded point cloud, even if their chosen name happens to be "firebird".
const outlines=[
  [0,1,3,2],[3,10,5,9],[5,7,6,8],
  [3,9,11,13,15,17,19,21,23,25,4],
  [3,10,12,14,16,18,20,22,24,26,4]
]
function raster(shape,cols,rows){
  const mask=new Uint8Array(cols*rows)
  const put=(x,y,q)=>{
    if(x>=0&&x<cols&&y>=0&&y<rows){
      const i=x+y*cols
      mask[i]=max(q,mask[i])
    }
  }
  const builtIn=shape===bird||shape.id===bird.id&&shape.points.length===bird.points.length&&
    shape.points.every(([x,y],i)=>x===bird.points[i][0]&&y===bird.points[i][1])
  const halfX=min((cols-1)*.47,max(1,rows-1)*1.12)
  const halfY=min((rows-1)*.47,halfX/2.12)
  const xy=shape.points.map(([x,y])=>[round((cols-1)/2+x*halfX),round((rows-1)/2+y*halfY)])
  if(!builtIn){
    for(const [x,y] of xy)for(let i=-2;i<=2;i++)for(let j=-1;j<=1;j++)
      put(x+i,y+j,90-abs(i)*19-abs(j)*21)
    return mask
  }
  function connect(a,b,tone){
    const [x0,y0]=xy[a],[x1,y1]=xy[b]
    const steps=max(1,abs(x1-x0),abs(y1-y0))
    for(let i=0;i<=steps;i++)put(round(x0+(x1-x0)*i/steps),round(y0+(y1-y0)*i/steps),tone)
  }
  for(const path of outlines){
    const edges=path.map((a,i)=>[a,path[(i+1)%path.length]])
    for(const [a,b] of edges)connect(a,b,82)
    const ys=path.map(i=>xy[i][1])
    for(let y=min(...ys);y<max(...ys);y++){
      const cuts=[]
      for(const [a,b] of edges){
        const [x0,y0]=xy[a],[x1,y1]=xy[b]
        if((y0>y)!==(y1>y))cuts.push(x0+(x1-x0)*(y-y0)/(y1-y0))
      }
      cuts.sort((a,b)=>a-b)
      for(let i=1;i<cuts.length;i+=2){
        for(let x=Math.ceil(cuts[i-1]);x<=cuts[i];x++)
          put(x,y,34+round(19*abs(sin(x*.33+y*.85))))
      }
    }
  }
  for(const [a,b] of [[0,6],[9,19],[10,20],[9,21],[10,22],[9,23],[10,24],[9,25],[10,26]])connect(a,b,67)
  return mask
}

// Grow the perimeter only when the text needs more ink. One visit per cell,
// including the case of a single plotted point on an extremely narrow screen.
function spread(mask,cols,count){
  const queue=new Uint16Array(mask.length)
  let start=0,end=0
  for(let i=0;i<mask.length;i++)if(mask[i])queue[end++]=i
  const target=min(mask.length,Math.ceil(count*1.32))
  const put=i=>{
    if(!mask[i]){mask[i]=23;queue[end++]=i}
  }
  while(start<end&&end<target){
    const i=queue[start++]
    if(i%cols)put(i-1)
    if(i%cols!==cols-1)put(i+1)
    if(i>=cols)put(i-cols)
    if(i+cols<mask.length)put(i+cols)
  }
}

// Allocate the longest words first so short words cannot fragment the only
// horizontal span large enough for an intact run. Source order never changes.
function assign(mask,groups,cols){
  const spans=[]
  for(let i=0;i<mask.length;){
    if(!mask[i]){i++;continue}
    const start=i
    do{i++}while(i<mask.length&&i%cols&&mask[i])
    spans.push({start,end:i,next:start})
  }
  const runs=groups.slice().sort((a,b)=>Number(a.space)-Number(b.space)||b.width-a.width)
  for(const run of runs){
    let remaining=run.width,index=0
    const offset=floor((run.items[0].owner*.61803398875+.47)%1*spans.length)
    while(index<run.items.length){
      let best,room=0
      for(let i=0;i<spans.length;i++){
        const span=spans[(offset+i)%spans.length],available=span.end-span.next
        if(available>room){best=span;room=available}
        if(available>=remaining)break
      }
      const first=run.items[index]
      if(room<first.w){
        // If a display has fewer usable slots than owners, share a plotted
        // location. Never truncate a cluster or lose its original position.
        const anchor=spans[(offset+index)%spans.length].start
        first.tx=min(cols-first.w,anchor%cols);first.ty=floor(anchor/cols)
        for(let k=0;k<first.w;k++)mask[first.ty*cols+first.tx+k]||=23
        remaining-=first.w;index++
        continue
      }
      while(index<run.items.length&&run.items[index].w<=room){
        const mark=run.items[index++]
        mark.tx=best.next%cols;mark.ty=floor(best.next/cols)
        best.next+=mark.w;room-=mark.w;remaining-=mark.w
      }
      if(room&&!run.space)best.next++
    }
  }
}

// Soft separators at a full margin and compressed rows may share a proposed
// slot. Give visible double-width owners first choice. When there is room,
// move a conflict to the closest free run instead of overwriting an owner.
function separate(marks,cols,rows,mask){
  const x=mask?'tx':'x',y=mask?'ty':'y'
  const used=new Uint8Array(cols*rows)
  const fits=(i,w)=>i>=0&&i+w<=used.length&&i%cols+w<=cols&&!used[i]&&(w===1||!used[i+1])
  const order=marks.slice().sort((a,b)=>Number(/^\s/u.test(a.g))-Number(/^\s/u.test(b.g))||b.w-a.w)
  for(const m of order){
    let i=m[y]*cols+m[x]
    if(!fits(i,m.w)){
      for(let d=1;d<used.length;d++){
        if(fits(i+d,m.w)){i+=d;break}
        if(fits(i-d,m.w)){i-=d;break}
      }
      m[x]=i%cols;m[y]=floor(i/cols)
    }
    for(let k=0;k<m.w;k++){
      used[i+k]=1
      if(mask)mask[i+k]||=23
    }
  }
}

function curve(m,cols,rows,seed,count){
  const width=cols-m.w,height=rows-1
  const hash=Math.imul((seed^m.owner)>>>0,0x9e3779b1)>>>0
  const angle=hash/4294967296*Math.PI*2
  // A cubic inside the grid is bounded by the convex hull of its four controls.
  // The controls spiral toward the center before the last bend into the shape.
  const a=.5+.49*cos(angle),b=.5+.49*sin(angle)
  const c=.5+.39*cos(angle+2.16),d=.5+.39*sin(angle+2.16)
  return {x1:.24*m.x+.76*width*a,y1:.24*m.y+.76*height*b,
    x2:.24*m.tx+.76*width*c,y2:.24*m.ty+.76*height*d,
    width,height,delay:.11*m.owner/max(1,count-1)}
}

export function sentence(text,cols,rows,{shape=bird,seed=0}={}){
  if(typeof text!=='string'||text.length>480||!Number.isSafeInteger(cols)||!Number.isSafeInteger(rows)||
     cols<2||rows<1||cols*rows>36000)throw Error('Sentence or layout too large')
  if(!Number.isInteger(seed)||seed<0||seed>0xffffffff)throw Error('Seed must be an unsigned 32-bit integer.')
  const target=loadShape(shape)
  const {marks,groups}=groupsOf(text)
  const cells=[]
  if(marks.length){
    layout(marks,groups,cols,rows,min(cols,54))
    separate(marks,cols,rows)
    const mask=raster(target,cols,rows)
    spread(mask,cols,marks.reduce((n,m)=>n+m.w,0))
    assign(mask,groups,cols)
    separate(marks,cols,rows,mask)
    for(let i=0;i<mask.length;i++)if(mask[i])cells.push(Object.freeze({x:i%cols,y:floor(i/cols),q:mask[i]/100}))
  }
  const curves=marks.map(m=>curve(m,cols,rows,seed,marks.length))
  for(const m of marks)Object.freeze(m)
  plans.set(marks,{curves,cells:Object.freeze(cells)})
  return Object.freeze(marks)
}

function planOf(marks){
  const plan=plans.get(marks)
  if(!plan)throw Error('Use the original sentence plan.')
  return plan
}

export const formation=marks=>planOf(marks).cells
const arrive=.42
export function formationMix(phase){
  const t=phaseOf(phase)
  return ease(bound((min(t,1-t)-.16)/(arrive-.16)))
}

function cubic(a,b,c,d,u,v,extent){
  return bound(v*v*v*a+3*v*v*u*b+3*v*u*u*c+u*u*u*d,extent)
}
function derivative(a,b,c,d,u,v,rate){
  return 3*rate*(v*v*(b-a)+2*v*u*(c-b)+u*u*(d-c))
}

export function flight(marks,phase){
  const {curves}=planOf(marks)
  const t=phaseOf(phase),leg=min(t,1-t)
  if(leg===0)return marks
  return Object.freeze(marks.map((m,i)=>{
    const p=curves[i],duration=arrive-p.delay
    const local=bound((leg-p.delay)/duration)
    if(!local)return m
    if(local===1)return Object.freeze({...m,x:m.tx,y:m.ty})
    const u=ease(local),v=1-u
    const rate=(t<.5?1:-1)*6*local*(1-local)/duration
    const x=cubic(m.x,p.x1,p.x2,m.tx,u,v,p.width)
    const y=cubic(m.y,p.y1,p.y2,m.ty,u,v,p.height)
    const vx=derivative(m.x,p.x1,p.x2,m.tx,u,v,rate)
    const vy=derivative(m.y,p.y1,p.y2,m.ty,u,v,rate)
    return Object.freeze({...m,x,y,vx,vy,velocity:Object.freeze({x:vx,y:vy})})
  }))
}

export function progress(value){
  return typeof value==='number'&&Number.isFinite(value)&&value>=0&&value<=1?Math.round(value*100):null
}
