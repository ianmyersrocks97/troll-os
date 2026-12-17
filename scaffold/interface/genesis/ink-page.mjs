import {measureGlyphs,CORE_IDS,CELL} from './glyphs.mjs'

// Keep the 110 pinned City ids intact. Three high bits hold shade, leaving
// room for the optional font page even at the 4096-glyph admission limit.
export const STRIDE=8192
// SF-5: order by the build-time outline area of the pinned font when given
// (areas[i] for cps[i]); measured coverage is the fallback for other fonts.
export function bands(measured,areas=null){
  const letters=[],symbols=[]
  measured.cps.forEach((cp,i)=>{
    if(!measured.ok[i])return
    const g=String.fromCodePoint(cp)
    const bucket=/^\p{L}$/u.test(g)?letters:/^[\p{S}\p{P}]$/u.test(g)?symbols:null
    if(bucket)bucket.push(i)
  })
  const ink=areas&&areas.length===measured.cps.length?areas:measured.coverage
  const sort=values=>Uint16Array.from(values.sort((a,b)=>ink[a]-ink[b]||a-b),i=>CORE_IDS+i)
  return {letters:sort(letters),symbols:sort(symbols)}
}

export async function inkPage(staged){
  const page=await measureGlyphs(staged,{maxMs:20000,sliceMs:5,ss:2})
  if(!page.complete)return null
  const look=bands(page,staged.a),mask=document.createElement('canvas')
  mask.width=page.canvas.width;mask.height=page.canvas.height
  const c=mask.getContext('2d',{willReadFrequently:true})
  c.drawImage(page.canvas,0,0)
  const pixels=c.getImageData(0,0,mask.width,mask.height)
  for(let k=0;k<pixels.data.length;k+=4)pixels.data[k+3]=Math.min(255,pixels.data[k]*1.37)
  c.putImageData(pixels,0,0)
  let w=0,h=0,tones=null
  // One lazy, size-bounded tint per shade, invalidated on resize or palette change.
  const sheets=new Map()
  function sheet(shade){
    if(sheets.has(shade))return sheets.get(shade)
    const dest=document.createElement('canvas')
    dest.width=page.cols*w;dest.height=page.rows*h
    const ctx=dest.getContext('2d')
    ctx.imageSmoothingQuality='high'
    ctx.drawImage(mask,0,0,dest.width,dest.height)
    ctx.globalCompositeOperation='source-in'
    ctx.fillStyle=tones[shade];ctx.fillRect(0,0,dest.width,dest.height)
    sheets.set(shade,dest)
    return dest
  }
  return {
    size:page.count-page.rejected.length,
    text(id){return String.fromCodePoint(page.cps[id-CORE_IDS])},
    id(s){
      const cp=s.codePointAt(0)
      if(String.fromCodePoint(cp)!==s)return 0
      return page.lookup(cp)?.id||0
    },
    choose(ramp,q,n){
      const set=look[ramp]
      if(!set?.length)return 0
      const density=Math.min(.999,Math.max(0,.04+q*.91+(n-.5)*.17))
      return set[Math.floor(density*set.length)]
    },
    resize(cw,ch,palette){
      const x=Math.min(CELL.w,cw),y=Math.min(CELL.h,ch)
      if(x===w&&y===h&&tones===palette)return
      w=x;h=y;tones=palette;sheets.clear()
    },
    paint(ctx,id,shade,x,y,cw,ch){
      const i=id-CORE_IDS
      ctx.drawImage(sheet(shade),i%page.cols*w,Math.floor(i/page.cols)*h,w,h,x,y,cw,ch)
    }
  }
}
