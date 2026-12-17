// SF-5: a build-time ink measure for the hash-pinned TrueType font. Each
// glyph's filled outline area (font units squared, rounded) comes straight
// from its glyf contours, so the order is the same on every machine and every
// load. The browser still measures and draws each glyph (REN-06); only the
// order of the extended ramp comes from here.
import {parseFont} from './glyphs.mjs'

function tables(bytes){
  const d=new DataView(bytes.buffer,bytes.byteOffset,bytes.byteLength),t={}
  for(let i=0,n=d.getUint16(4);i<n;i++){
    const o=12+16*i
    t[String.fromCharCode(bytes[o],bytes[o+1],bytes[o+2],bytes[o+3])]=d.getUint32(o+8)
  }
  return {d,t,longLoca:d.getInt16(t.head+50)===1}
}

// Signed area of one TrueType contour: straight edges by the shoelace sum,
// each quadratic segment adds 2/3 of its control triangle.
function contourArea(pts){
  const n=pts.length
  if(n<2)return 0
  // Expand implied on-curve midpoints between consecutive off-curve points.
  const seq=[]
  for(let i=0;i<n;i++){
    const p=pts[i],q=pts[(i+1)%n]
    seq.push(p)
    if(!p.on&&!q.on)seq.push({x:(p.x+q.x)/2,y:(p.y+q.y)/2,on:true})
  }
  let start=seq.findIndex(p=>p.on)
  if(start<0)return 0
  const ring=[...seq.slice(start),...seq.slice(0,start)]
  let area=0,prev=ring[0]
  const cross=(a,b)=>a.x*b.y-b.x*a.y
  for(let i=1;i<=ring.length;i++){
    const p=ring[i%ring.length]
    if(p.on){area+=cross(prev,p);prev=p;continue}
    const end=ring[(i+1)%ring.length]
    area+=cross(prev,end)+2/3*(cross(prev,p)+cross(p,end)-cross(prev,end))
    prev=end;i++
  }
  return area/2
}

export function outlineArea(bytes,gid,font=tables(bytes),depth=0){
  const {d,t,longLoca}=font
  const loca=g=>longLoca?d.getUint32(t.loca+4*g):2*d.getUint16(t.loca+2*g)
  const at=t.glyf+loca(gid),end=t.glyf+loca(gid+1)
  if(end<=at||depth>4)return 0
  const contours=d.getInt16(at)
  if(contours>=0){
    const ends=[];for(let i=0;i<contours;i++)ends.push(d.getUint16(at+10+2*i))
    const count=contours?ends[contours-1]+1:0
    let o=at+10+2*contours;o+=2+d.getUint16(o)
    const flags=[]
    while(flags.length<count){const f=bytes[o++];flags.push(f);if(f&8){let r=bytes[o++];while(r--)flags.push(f)}}
    const read=(short,same)=>{
      const out=[];let v=0
      for(const f of flags){
        if(f&short){const b=bytes[o++];v+=f&same?b:-b}
        else if(!(f&same)){v+=d.getInt16(o);o+=2}
        out.push(v)
      }
      return out
    }
    const xs=read(2,16),ys=read(4,32)
    let area=0,first=0
    for(const last of ends){
      const pts=[];for(let i=first;i<=last;i++)pts.push({x:xs[i],y:ys[i],on:!!(flags[i]&1)})
      area+=contourArea(pts);first=last+1
    }
    return Math.abs(area)
  }
  // Composite: sum the parts, scaled by each transform's determinant.
  let o=at+10,area=0,more=true
  while(more){
    const flags=d.getUint16(o),part=d.getUint16(o+2);o+=4
    o+=flags&1?4:2
    let a=1,b=0,c=0,e=1
    const f2=()=>{const v=d.getInt16(o)/16384;o+=2;return v}
    if(flags&8)a=e=f2()
    else if(flags&0x40){a=f2();e=f2()}
    else if(flags&0x80){a=f2();b=f2();c=f2();e=f2()}
    area+=outlineArea(bytes,part,font,depth+1)*Math.abs(a*e-b*c)
    more=!!(flags&0x20)
  }
  return area
}

// One rounded area per codepoint, in the order given.
export function inkAreas(fontBytes,cps){
  const bytes=fontBytes instanceof Uint8Array?fontBytes:new Uint8Array(fontBytes)
  const font=parseFont(bytes),t=tables(bytes)
  return Array.from(cps,cp=>Math.round(outlineArea(bytes,font.gidOf(cp),t)))
}
