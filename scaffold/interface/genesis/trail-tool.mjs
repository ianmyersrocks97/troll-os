// Interaction 3, a trail that becomes a tool. A traced arc through the orb
// becomes the edge of a tool; the first tool is the photo crop frame (step 9
// needs it). The orb supplies the letters: the lit cells under the arc are
// pulled out, the word engine (words.mjs sentence + formation) allots them to
// the frame edge, and they fly there. Pure: no DOM, works on a cell buffer.
import {sentence,loadShape} from './words.mjs'
import {HOLD} from './hold-settings.mjs'

const {min,max,round,floor,abs,hypot}=Math
const clamp=(x,a,b)=>min(b,max(a,x))
const ease=t=>t*t*(3-2*t)

// Arc points are stage coordinates (orb radii, y down), as the engine's contact events.
export function createArc(){
  const points=[]
  return {
    add(x,y){
      if(!Number.isFinite(x)||!Number.isFinite(y))return
      const p=points.at(-1)
      if(!p||hypot(x-p[0],y-p[1])>=.02)points.push([x,y])
      if(points.length>512)points.splice(0,points.length-512)
    },
    clear(){points.length=0},
    get points(){return points.map(p=>[...p])}
  }
}

// The crop frame is the box the arc spans, kept on the stage, never smaller
// than minSize on a side. Coordinates in stage radii; null for a tap.
export function cropFrame(points,{minSize=HOLD.trail.minSize,minPoints=HOLD.trail.minPoints,limit=1.3}={}){
  if(!Array.isArray(points)||points.length<minPoints)return null
  let x0=Infinity,y0=Infinity,x1=-Infinity,y1=-Infinity
  for(const [x,y] of points){x0=min(x0,x);y0=min(y0,y);x1=max(x1,x);y1=max(y1,y)}
  const grow=(a,b)=>{const c=(a+b)/2,h=max(b-a,minSize)/2;return [c-h,c+h]}
  ;[x0,x1]=grow(x0,x1);[y0,y1]=grow(y0,y1)
  const fit=(a,b)=>{const s=a<-limit?-limit-a:b>limit?limit-b:0;return [clamp(a+s,-limit,limit),clamp(b+s,-limit,limit)]}
  ;[x0,x1]=fit(x0,x1);[y0,y1]=fit(y0,y1)
  return Object.freeze({x0,y0,x1,y1})
}
// The frame as shares of the stage square, for the photo crop and for text.
export const frameShares=f=>f&&Object.freeze({left:(f.x0+1)/2,top:(f.y0+1)/2,width:(f.x1-f.x0)/2,height:(f.y1-f.y0)/2})

// Stage radii to cells and back, the same mapping the engine draws with.
const toCell=(x,y,L)=>[round(L.midX+x*L.radius-.5),round(L.midY+y*L.radius/L.scale-.5)]
export function frameCells(f,L){
  const [c0,r0]=toCell(f.x0,f.y0,L),[c1,r1]=toCell(f.x1,f.y1,L)
  const a=clamp(min(c0,c1),0,L.cols-1),b=clamp(max(c0,c1),0,L.cols-1)
  const t=clamp(min(r0,r1),0,L.rows-1),d=clamp(max(r0,r1),0,L.rows-1)
  const out=[]
  for(let c=a;c<=b;c++)out.push([c,t])
  for(let r=t+1;r<=d;r++)out.push([b,r])
  for(let c=b-1;c>=a&&d>t;c--)out.push([c,d])
  for(let r=d-1;r>t&&b>a;r--)out.push([a,r])
  return out
}
// words.mjs rasters a point shape into the grid centred with these half
// extents (its raster()). Mirror them so frame cells map to shape points;
// tests check the formation lands on the frame.
function shapeOf(cells,cols,rows){
  const halfX=min((cols-1)*.47,max(1,rows-1)*1.12),halfY=min((rows-1)*.47,halfX/2.12)
  const step=max(1,cells.length/2048)
  const points=[]
  for(let i=0;i<cells.length&&points.length<2048;i+=step){
    const [c,r]=cells[floor(i)]
    points.push([clamp((c-(cols-1)/2)/halfX,-1,1),clamp((r-(rows-1)/2)/halfY,-1,1)])
  }
  return loadShape({id:'crop-frame',points})
}

// Build the pull: take the lit cells under the arc (glyph ids kept, so the
// orb's own letters travel, extended glyphs included). The word engine's
// sentence() segments them into marks (graphemes, cell widths, its limits);
// the marks are spaced evenly round the frame edge, starting top left.
// The edge and the landed letters are drawn at full light (shade 7) with one
// cleared cell on each side of the edge, so the frame reads inside the orb.
export function planTool(points,cells,L,{textOf,item,literal,stride}){
  const frame=cropFrame(points)
  if(!frame)return null
  const taken=new Map()
  let length=0
  for(let i=1;i<points.length;i++){
    const [ax,ay]=points[i-1],[bx,by]=points[i],n=max(1,Math.ceil(hypot(bx-ax,by-ay)*L.radius))
    for(let k=0;k<=n;k++){
      const [c,r]=toCell(ax+(bx-ax)*k/n,ay+(by-ay)*k/n,L)
      if(c<0||r<0||c>=L.cols||r>=L.rows)continue
      const i2=c+r*L.cols,v=cells[i2],g=v&&textOf(v)
      // Any visible glyph, one grapheme, and the sentence stays within 480 units.
      if(typeof g==='string'&&/^\S$/u.test(g)&&!taken.has(i2)&&length+g.length<=480){taken.set(i2,v);length+=g.length}
    }
  }
  const edge=frameCells(frame,L)
  const sources=[...taken].map(([i,v])=>({i,v,x:i%L.cols,y:floor(i/L.cols)}))
  const text=sources.map(s=>textOf(s.v)).join('')
  const marks=text?sentence(text,L.cols,L.rows,{shape:shapeOf(edge,L.cols,L.rows)}):[]
  const n=min(marks.length,sources.length)
  const flights=[]
  for(let k=0;k<n;k++){
    const [tx,ty]=edge[floor((k+.5)*edge.length/n)%edge.length]
    flights.push({from:[sources[k].x,sources[k].y],to:[tx,ty],v:sources[k].v,land:item(sources[k].v%stride,7)})
  }
  const onEdge=new Set(edge.map(([c,r])=>c+r*L.cols)),band=[]
  for(const [c,r] of edge)for(let dr=-1;dr<=1;dr++)for(let dc=-1;dc<=1;dc++){
    const x=c+dc,y=r+dr,i=x+y*L.cols
    if(x>=0&&y>=0&&x<L.cols&&y<L.rows&&!onEdge.has(i))band.push(i)
  }
  return Object.freeze({frame,edge,band:[...new Set(band)],sources,flights,text,cols:L.cols,rows:L.rows,
    edgeCell:item(literal('+'),7),hCell:item(literal('-'),7),vCell:item(literal('|'),7)})
}

// Paint one frame of the tool into the cell buffer. p: 0..1 flight progress.
// Pulled cells leave the orb at once; letters fly on a raised arc; the edge
// glyphs close the frame as the letters land. A buffer of another size than
// the one the tool was planned on is left untouched (the caller re-plans).
export function paintTool(tool,cells,p,cols=tool?.cols,rows=tool?.rows){
  if(!tool||cols!==tool.cols||rows!==tool.rows||cells.length<cols*rows)return false
  for(const s of tool.sources)cells[s.i]=0
  const e=ease(clamp(p,0,1))
  if(e>=.5){
    const drawn=min(tool.edge.length,Math.ceil((e-.5)*2*tool.edge.length))
    if(drawn===tool.edge.length)for(const i of tool.band)cells[i]=0
    for(let k=0;k<drawn;k++){
      const [c,r]=tool.edge[k],prev=tool.edge[k-1],next=tool.edge[k+1]
      const corner=prev&&next&&prev[0]!==next[0]&&prev[1]!==next[1]
      const v=corner||k===0?tool.edgeCell:(prev&&prev[1]===r)||(next&&next[1]===r)?tool.hCell:tool.vCell
      cells[c+r*cols]=v
    }
  }
  for(const f of tool.flights){
    const x=round(f.from[0]+(f.to[0]-f.from[0])*e),lift=4*e*(1-e)*min(6,abs(f.to[0]-f.from[0])*.15)
    const y=round(f.from[1]+(f.to[1]-f.from[1])*e-lift)
    if(x>=0&&y>=0&&x<cols&&y<rows)cells[x+y*cols]=e>=1?f.land:f.v
  }
  return true
}
