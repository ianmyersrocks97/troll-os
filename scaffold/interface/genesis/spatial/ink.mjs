// One fixed-cell compositor for geometry, illustrated planes, and the text export.
// Input is 2x4 samples per cell. The scene's full-colour buffer is never attached
// to the page. The final image is made of impressions from a measured glyph atlas.
import {expand} from '../glyphs.mjs'

const ASCII = "  ..:,-~^+=i!|/\\?rcv)(<>*xzsaoe%#&$8B@"
const MOSAIC = ' ▘▝▀▖▌▞▛▗▚▐▜▄▙▟█'
const dots = [1,8,2,16,4,32,64,128]
const atlasCache = new Map()
// Read the background word in the host's byte order. All ink is opaque.
const paperColour = new Uint32Array(Uint8Array.of(6,5,13,255).buffer)[0]
const clamp = (v,a,b)=>Math.min(Math.max(v,a),b)
const lum=(r,g,b)=>(r*3+g*6+b)*.1
const step=(arr,t)=>arr[clamp(t*arr.length|0,0,arr.length-1)]

export function sizeFor(width,height,style,detail='Fine'){
  const dense=style==='Extreme ASCII'
  const aspect=clamp(width/Math.max(height,1),.65,3.5)
  const pitch = detail==='Bold'?9.5:detail==='Lean'?7.4:dense?2.9:4.15
  const min=detail==='Fine'?Math.min(width*(dense?.57:.36),dense?224:148):1
  let cols=Math.floor(Math.min(360,Math.max(1,min,Math.round(width/pitch))))
  cols=Math.min(cols,Math.floor(Math.sqrt(36000*aspect/.7)))
  const rows=Math.max(1,Math.min(Math.floor(36000/cols),Math.round(cols*.7/aspect)))
  return {cols,rows,cw:detail==='Bold'?10:dense?5:6,ch:detail==='Bold'?14:dense?7:9}
}

export function braille(bits){
  let cp=0x2800
  for(let i=0;i<8;i++)if(bits&1<<i)cp+=dots[i]
  return String.fromCharCode(cp)
}

function glyphBank(staged){
  const {cps}=expand(staged)
  const sorted=Array.from(cps,(cp,i)=>({cp,ink:staged.a[i]}))
    .filter(({cp})=>cp>=0x370 && cp<0x400 || cp>=0x2190 && cp<0x2580 || cp>=0x25a0 && cp<0x2800)
    .sort((a,b)=>a.ink-b.ink||a.cp-b.cp).map(({cp})=>String.fromCodePoint(cp))
  return Array.from(new Set([...ASCII,...sorted,...MOSAIC,...Array.from({length:256},(_,i)=>braille(i))]))
}

function makeAtlas(cw,ch,staged){
  const key=cw+'x'+ch
  if(atlasCache.has(key))return atlasCache.get(key)
  const chars=glyphBank(staged)
  const tile=cw*ch,ss=4,sheet=document.createElement('canvas')
  const cols=32,rows=Math.ceil(chars.length/cols)
  sheet.width=cw*ss*cols
  sheet.height=ch*ss*rows
  const ctx=sheet.getContext('2d',{willReadFrequently:true})
  const w=cw*ss,h=ch*ss
  ctx.font='700 '+Math.round(h*.98)+'px JetBrains, monospace'
  ctx.textBaseline='alphabetic'
  ctx.textAlign='center'
  ctx.fillStyle='#fff'
  chars.forEach((g,i)=>{
    const x=i%cols*w,y=(i/cols|0)*h
    ctx.save()
    ctx.beginPath();ctx.rect(x,y,w,h);ctx.clip()
    if(g.charCodeAt(0)>=0x2800&&g.charCodeAt(0)<=0x28ff){
      // JetBrains Mono Bold lacks braille. Draw the eight dot positions directly
      // so platform fallback fonts never disturb the grid.
      const b=g.charCodeAt(0)-0x2800
      for(let p=0;p<8;p++)if(b&dots[p]){
        ctx.beginPath()
        ctx.arc(x+(.26+.48*(p%2))*w,y+(.14+.24*(p>>1))*h,h*.092,0,2*Math.PI)
        ctx.fill()
      }
    }else if(MOSAIC.includes(g)){
      const mask=MOSAIC.indexOf(g)
      for(let b=0;b<4;b++)if(mask&1<<b)ctx.fillRect(x+b%2*w/2+1,y+(b>>1)*h/2+1,w/2-2,h/2-2)
    }else ctx.fillText(g,x+w*.5,y+h*.84,w*.96)
    ctx.restore()
  })
  const ink=ctx.getImageData(0,0,sheet.width,sheet.height).data
  const masks=new Uint8Array(chars.length*tile)
  const index=Object.create(null),ramp=[]
  chars.forEach((char,i)=>{
    let weight=0
    index[char]=i
    for(let y=0;y<ch;y++)for(let x=0;x<cw;x++){
      const start=((i%cols*cw+x)*ss+((i/cols|0)*ch+y)*ss*sheet.width)*4+3
      let a=0
      for(let v=0;v<ss;v++)for(let u=0;u<ss;u++)a+=ink[start+4*(v*sheet.width+u)]
      weight+=a
      masks[tile*i+y*cw+x]=Math.min(255,a/(ss*ss)*1.65)
    }
    if(weight>0&&char.charCodeAt(0)<0x2800&&!MOSAIC.includes(char))ramp.push([weight,i])
  })
  const ordered=ramp.sort(([a],[b])=>a-b).map(([,i])=>i)
  const atlas={chars,index,masks,tile,ramp:ordered,blocks:Array.from(MOSAIC,c=>index[c]),
    braille:Array.from({length:256},(_,i)=>index[braille(i)])}
  if(atlasCache.size>=4)atlasCache.delete(atlasCache.keys().next().value)
  atlasCache.set(key,atlas)
  return atlas
}

export function terminalText(frame){
  const {cols,rows,ascii}=frame
  if(!Number.isInteger(cols)||!Number.isInteger(rows)||cols<1||cols>360||rows<1||
    cols*rows>36000||ascii?.length!==cols*rows)throw Error('Invalid glyph frame')
  const lines=[]
  for(let y=0;y<rows;y++){
    let line=''
    for(let x=0;x<cols;x++){
      const cp=ascii[y*cols+x]
      line+=cp>=32&&cp<=126?String.fromCharCode(cp):'?'
    }
    lines.push(line)
  }
  return lines.join('\n')+'\n'
}

// Every static cell owns two columns by four rows of source samples.
// Compare all eight RGBA words. A small highlight can change the chosen
// character even when the average light stays the same.
function sameCell(a,b,i,stride){
  return a[i]===b[i]&&a[i+1]===b[i+1]&&
    a[i+stride]===b[i+stride]&&a[i+stride+1]===b[i+stride+1]&&
    a[i+stride*2]===b[i+stride*2]&&a[i+stride*2+1]===b[i+stride*2+1]&&
    a[i+stride*3]===b[i+stride*3]&&a[i+stride*3+1]===b[i+stride*3+1]
}

export function createPress(canvas,staged=__GLYPHS__){
  const out=canvas.getContext('2d',{alpha:false})
  const source=document.createElement('canvas')
  const ctx=source.getContext('2d',{willReadFrequently:true})
  let atlas,frame,paper,background,seen,previous=null,active=null
  function resize(size){
    const {cols,rows,cw,ch}=size
    if(frame&&frame.cols===cols&&frame.rows===rows&&frame.cw===cw&&frame.ch===ch)return
    if(![cols,rows,cw,ch].every(k=>Number.isInteger(k)&&k>0)||cols>360||
      cols*rows>36000||cw>12||ch>18)throw Error('Spatial grid out of bounds')
    source.width=cols*2;source.height=rows*4
    canvas.width=cols*cw;canvas.height=rows*ch
    atlas=makeAtlas(cw,ch,staged)
    frame={...size,ids:new Uint16Array(cols*rows),ascii:new Uint8Array(cols*rows)}
    paper=out.createImageData(canvas.width,canvas.height)
    background=new Uint32Array(paper.data.buffer)
    seen=new Uint8Array(atlas.chars.length)
    previous=active=null
  }

  const l=new Float32Array(8),coverage=new Float64Array(256)
  function print({palette='Engraved',contrast=false,exposure=1,entrance=0,extreme=false,reuse=false}={}){
    const {cols,rows,cw,ch,ids,ascii}=frame
    const src=ctx.getImageData(0,0,cols*2,rows*4).data,stride=cols*8
    const {masks,index,ramp,tile}=atlas
    const pixels=paper.data,dw=canvas.width*4
    const braille=palette==='Braille',mosaic=palette==='Mosaic',classic=palette==='ASCII'
    const enamel=!extreme&&!contrast&&!braille&&!mosaic&&!classic
    const pigment=enamel?.64:1
    const wash=contrast?0:mosaic?.05:classic?.065:enamel?.44:.152
    for(let i=0;i<coverage.length;i++)coverage[i]=i*(pigment/255)+wash
    // Retain one static stage only. Moving cameras, entrance effects and
    // the tray of small thumbnails always take the full repaint path.
    const keep=reuse&&entrance===0
    const words=keep?new Uint32Array(src.buffer,src.byteOffset,src.length/4):null
    const last=keep&&previous&&previous.contrast===contrast&&previous.palette===palette&&
      previous.extreme===extreme&&previous.exposure===exposure?previous.words:null
    previous=null
    if(!last)background.fill(paperColour)
    if(keep&&!active)active=new Uint8Array(cols*rows)
    seen.fill(0)
    let used=0,distinct=0
    for(let y=0;y<rows;y++)for(let x=0;x<cols;x++){
      const offset=y*stride*4+x*8,n=y*cols+x
      const past=ids[n]
      if(last&&sameCell(words,last,offset/4,cols*2)){
        used+=active[n]
        if(!seen[past]){seen[past]=1;distinct++}
        continue
      }
      let r=0,g=0,b=0,hi=0,lo=255,peak=offset
      for(let j=0;j<8;j++){
        const i=offset+(j>>1)*stride+(j%2)*4
        const light=l[j]=lum(src[i],src[i+1],src[i+2])
        if(light>hi){hi=light;peak=i}
        if(light<lo)lo=light
        r+=src[i];g+=src[i+1];b+=src[i+2]
      }
      const base=lum(r,g,b)/8, edge=hi-lo
      const key=((x*997+y*3371)^(n*1277+n*n))&255
      const mean=(base*.76+hi*.24)*exposure
      const value=clamp((mean-6)/229,0,1)
      const t=Math.min(1,Math.sqrt(value)*1.11+(key/255-.5)*.087)
      const asciiChar=mean<16?' ':step(ASCII,Math.max(.06,t))
      ascii[n]=asciiChar.charCodeAt(0)
      let id=0
      if(mean>15){
        used++
        if(braille){
          let bits=0
          const threshold=Math.max(9,base*.79)
          for(let i=0;i<8;i++)if(l[i]>threshold && (edge>16||((key+i*157)&255)<t*335))bits|=1<<i
          id=atlas.braille[bits||4]
        }else if(mosaic){
          const m=Math.max(9,base*.95)
          id=atlas.blocks[(l[0]+l[2]>=m*2?1:0)|(l[1]+l[3]>=m*2?2:0)|
            (l[4]+l[6]>=m*2?4:0)|(l[5]+l[7]>=m*2?8:0)]
        }else if(classic)id=index[asciiChar]
        else if(edge>53&&edge>base*.68&&(key&3)!==0){
          const dx=l[0]-l[1]+l[2]-l[3]+l[4]-l[5]+l[6]-l[7]
          const dy=2*(l[0]+l[1]-l[6]-l[7])
          id=index[Math.abs(dx)>Math.abs(dy)*1.85?'┃': Math.abs(dy)>Math.abs(dx)*1.85?'━': dx*dy>0?'╱':'╲']
        }else id=step(ramp,Math.max(.035,t*.91+((key*97%251)/251-.5)*.22))
      }
      ids[n]=id
      if(!seen[id]){seen[id]=1;distinct++}
      if(keep)active[n]=mean>15?1:0
      const pix=y*ch*dw+x*cw*4
      if(id===0){
        if(last&&past)for(let iy=0;iy<ch;iy++){
          const start=(pix+iy*dw)/4
          background.fill(paperColour,start,start+cw)
        }
        continue
      }
      // Each impression carries the light of its cell. Reserve a faint tint
      // on the paper so fine features stay readable at phone scale.
      const dissolve=entrance&&key<entrance*195?.47:1
      const boost=exposure*(contrast?2.18:enamel?1.33:1.56)*clamp((mean-11)/64,.12,1.0)*
        (braille?1.33:mosaic?.81:1)*dissolve
      r=(r*.095+src[peak]*.24)*boost
      g=(g*.095+src[peak+1]*.24)*boost
      b=(b*.095+src[peak+2]*.24)*boost
      // A common shoulder preserves bronze/violet hues at specular peaks.
      const high=Math.max(r,g,b)
      if(high>212){
        const a=(212+80*(high-212)/(high-132))/high
        r*=a;g*=a;b*=a
      }
      let k=id*tile
      for(let iy=0;iy<ch;iy++){
        let j=pix+iy*dw
        for(let ix=0;ix<cw;ix++,j+=4){
          const a=coverage[masks[k++]]
          pixels[j]=6+r*a;pixels[j+1]=5+g*a;pixels[j+2]=13+b*a
        }
      }
    }
    out.putImageData(paper,0,0)
    if(keep)previous={words,contrast,palette,extreme,exposure}
    return {cols,rows,used,distinct}
  }

  // Lens reads only this frame's chosen symbols and pigments. It never
  // expands source images or draws a raw camera sample to the display.
  function inspect(x,y,radius=5){
    if(!frame)return null
    const {cols,rows,ids,cw,ch}=frame
    const col=clamp(Math.floor(x*cols),0,cols-1)
    const row=clamp(Math.floor(y*rows),0,rows-1)
    const cells=[]
    for(let dy=-radius;dy<=radius;dy++){
      for(let dx=-radius;dx<=radius;dx++){
        const cx=col+dx,cy=row+dy
        if(cx<0||cx>=cols||cy<0||cy>=rows)continue
        const glyph=atlas.chars[ids[cy*cols+cx]]
        let r=0,g=0,b=0
        for(let j=0;j<ch;j++){
          let i=((cy*ch+j)*cols+cx)*cw*4
          for(let u=0;u<cw;u++,i+=4){
            r=Math.max(r,paper.data[i]);g=Math.max(g,paper.data[i+1]);b=Math.max(b,paper.data[i+2])
          }
        }
        cells.push({dx,dy,glyph,r,g,b})
      }
    }
    return {col,row,cols,rows,glyph:atlas.chars[ids[row*cols+col]],cells}
  }
  return {ctx,resize,print,inspect,get frame(){return frame},text:()=>terminalText(frame)}
}
