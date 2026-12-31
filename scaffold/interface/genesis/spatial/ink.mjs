// One fixed-cell compositor for geometry, illustrated planes, and the text export.
// The scene is drawn at the resolution of the page. Each cell's symbol is chosen
// from a 2x4 reduction of it. The engraved press then inks that symbol with the
// colour under each pixel, as on Ian's boards; the other palettes use one pigment
// per cell. The scene's full-colour buffer is never attached to the page.
import {filterPixels, worldStyle} from '../genie/pantheon-world.mjs'
import {createScreenRippleOverlay} from '../genie/style-ripple.mjs'
import {expand} from '../glyphs.mjs'

const ASCII = "  ..:,-~^+=i!|/\\?rcv)(<>*xzsaoe%#&$8B@"
const MOSAIC = ' ▘▝▀▖▌▞▛▗▚▐▜▄▙▟█'
const dots = [1,8,2,16,4,32,64,128]
const atlasCache = new Map()
// Read the background word in the host's byte order. All ink is opaque.
const paperColour = new Uint32Array(Uint8Array.of(6,5,13,255).buffer)[0]
const clamp = (v,a,b)=>Math.min(Math.max(v,a),b)
// The look of Ian's boards, as one table over the light of a pixel and the ink of
// its symbol. Blacks are crushed, the middle opens, highlights roll off. The symbol
// cuts deep into dark cloth and barely marks a lit face. `gutter` darkens the last
// row and column of a cell, again least where it is bright. Board art already
// carries its own engraving, so `plate` cuts it more gently.
const engraving=(exposure,plate)=>{
  // Fixed point: cut is in 1/256ths, gutter in 1/64ths.
  const cut=new Uint16Array(65536),gutter=new Uint8Array(256)
  for(let i=1;i<256;i++){
    const v=i/255*exposure,lit=Math.min(1,v*1.25)
    const gain=236*(1-Math.exp(-2.3*Math.pow(v,1.42)))/(1-Math.exp(-2.3))/i
    const bite=(.86-.56*lit)*(plate?.55:1)
    gutter[i]=64*((plate?.72:.5)+(plate?.2:.34)*lit)
    for(let m=0;m<256;m++)cut[i<<8|m]=256*gain*(1-bite*(1-m/255))
  }
  return {cut,gutter}
}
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
  let atlas,frame,paper,filtered,scene,counts,background,seen,low,previous=null,active=null,tone=null,toneAt=''
  let worn='',overlay=null
  // The room wears another world style than at its last print: the picture still on the canvas goes to the page's
  // wave as the old one. The engraving in `paper` is not touched, and a repaint meanwhile needs to know nothing.
  function restyle(calm){
    if(canvas.id!=='roomCanvas')return
    const now=document.documentElement?.dataset?.worldStyle??''
    if(now===worn)return
    const old=worldStyle(worn),fromId=worn||'default'
    worn=now
    if(!counts||calm)return
    overlay??=createScreenRippleOverlay({doc:canvas.ownerDocument})
    // The stylesheet has already put the new filter on the canvas, so the old picture brings its own.
    overlay.trigger({fromId,toId:now||'default',source:canvas,filter:old&&!old.uniforms.filter?old.cssFilter:'none'})
  }
  function resize(size,calm=false){
    const {cols,rows,cw,ch}=size
    if(frame&&frame.cols===cols&&frame.rows===rows&&frame.cw===cw&&frame.ch===ch)return
    if(![cols,rows,cw,ch].every(k=>Number.isInteger(k)&&k>0)||cols>360||
      cols*rows>36000||cw>12||ch>18)throw Error('Spatial grid out of bounds')
    restyle(calm)                       // a new size wipes the canvas
    source.width=canvas.width=cols*cw;source.height=canvas.height=rows*ch
    low=new Uint8ClampedArray(cols*rows*32)
    atlas=makeAtlas(cw,ch,staged)
    frame={...size,ids:new Uint16Array(cols*rows),ascii:new Uint8Array(cols*rows)}
    filtered=null
    paper=out.createImageData(canvas.width,canvas.height)
    background=new Uint32Array(paper.data.buffer)
    scene=counts=null
    seen=new Uint8Array(atlas.chars.length)
    previous=active=null
  }

  // Average the page-resolution scene down to two columns by four rows per cell.
  function reduce(full,[x0,y0,x1,y1]){
    const {cols,rows,cw,ch}=frame,W=cols*cw,half=cw>>1
    const cuts=[0,1,2,3,4].map(i=>Math.round(i*ch/4))
    for(let y=y0;y<y1;y++)for(let v=0;v<4;v++){
      const top=y*ch+cuts[v],end=y*ch+cuts[v+1]
      let o=(y*4+v)*cols*8+x0*8
      for(let x=x0;x<x1;x++)for(let u=0;u<2;u++,o+=4){
        const left=x*cw+u*half,right=u?(x+1)*cw:left+half
        // Red and blue sum side by side in one word, green in another.
        let rb=0,g=0
        for(let py=top;py<end;py++)for(let i=py*W+left,e=py*W+right;i<e;i++){const p=full[i];rb+=p&0xff00ff;g+=p>>8&255}
        const n=(end-top)*(right-left)
        low[o]=(rb&0xffff)/n;low[o+1]=g/n;low[o+2]=(rb>>>16)/n;low[o+3]=255
      }
    }
    return low
  }

  const l=new Float32Array(8),coverage=new Float64Array(256)
  function print({palette='Engraved',contrast=false,exposure=1,entrance=0,extreme=false,plate=false,reuse=false,area=null,patch=null,calm=false}={}){
    restyle(calm)
    const {cols,rows,cw,ch,ids,ascii}=frame
    // area [x0,y0,x1,y1] in cells: only that part of the scene has changed since the last print, to the pixels in patch.
    if(!counts)area=null
    const box=area??[0,0,cols,rows],[x0,y0,x1,y1]=box,W=cols*cw
    const part=area?patch:new Uint32Array(ctx.getImageData(0,0,W,rows*ch).data.buffer)
    if(area)for(let y=0,w=(x1-x0)*cw;y<(y1-y0)*ch;y++)scene.set(part.subarray(y*w,y*w+w),(y0*ch+y)*W+x0*cw)
    else scene=part
    const ink=scene,src=reduce(ink,box),stride=cols*8
    const {masks,index,ramp,tile}=atlas
    const pixels=paper.data,dw=canvas.width*4
    const braille=palette==='Braille',mosaic=palette==='Mosaic',classic=palette==='ASCII'
    const enamel=!extreme&&!contrast&&!braille&&!mosaic&&!classic
    const pigment=1
    const wash=contrast?0:mosaic?.05:classic?.065:.152
    if(enamel&&toneAt!==exposure+'/'+plate){tone=engraving(exposure,plate);toneAt=exposure+'/'+plate}
    for(let i=0;i<coverage.length;i++)coverage[i]=i*(pigment/255)+wash
    // Retain one static stage only. Moving cameras, entrance effects and
    // the tray of small thumbnails always take the full repaint path.
    const keep=reuse&&entrance===0
    const words=keep?new Uint32Array(src.slice().buffer):null
    // Two engraved scenes can share a reduction and still differ in detail: never reuse those.
    const last=keep&&!enamel&&previous&&previous.contrast===contrast&&previous.palette===palette&&
      previous.extreme===extreme&&previous.exposure===exposure?previous.words:null
    previous=null
    if(!last&&!area)background.fill(paperColour)
    if(!active)active=new Uint8Array(cols*rows)
    seen.fill(0)
    let used=0,distinct=0
    for(let y=y0;y<y1;y++)for(let x=x0;x<x1;x++){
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
      active[n]=mean>15?1:0
      const pix=y*ch*dw+x*cw*4
      if(id===0){
        if(area||last&&past)for(let iy=0;iy<ch;iy++){
          const start=(pix+iy*dw)/4
          background.fill(paperColour,start,start+cw)
        }
        continue
      }
      // Each impression carries the light of its cell. Reserve a faint tint
      // on the paper so fine features stay readable at phone scale.
      const dissolve=entrance&&key<entrance*195?.47:1
      const boost=exposure*(contrast?2.18:1.56)*clamp((mean-11)/64,.12,1.0)*
        (braille?1.33:mosaic?.81:1)*dissolve
      if(enamel){
        // Carve: exaggerate each pixel against its cell, bead the contours, and leave
        // the gutter between cells dark so the weave stays regular.
        // One integer pass: this runs for every pixel of the stage.
        const {cut,gutter}=tone,carve=plate?282:346,flat=(256-carve)/8
        const mr=r*flat|0,mg=g*flat|0,mb=b*flat|0
        const bead=(edge>34?Math.min(1.7,1+(edge-34)/110):1)*dissolve*256|0
        let k=id*tile,at=(y*ch*cols+x)*cw
        for(let iy=0;iy<ch;iy++,at+=cols*cw){
          const rim=iy===ch-1
          for(let ix=0;ix<cw;ix++){
            const p=ink[at+ix]
            const pr=mr+carve*(p&255)>>8,pg=mg+carve*(p>>8&255)>>8,pb=mb+carve*(p>>16&255)>>8
            let L=pr*77+pg*153+pb*26>>8
            L=L<0?0:L>255?255:L
            let a=cut[L<<8|masks[k++]]*bead>>8
            if(rim||ix===cw-1)a=a*gutter[L]>>6
            let R=6+((pr*205+L*54>>8)*a>>8),G=5+((pg*205+L*44>>8)*a>>8),B=11+((pb*205+L*61>>8)*a>>8)
            R=R>255?255:R<0?0:R;G=G>255?255:G<0?0:G;B=B>255?255:B<0?0:B
            background[at+ix]=0xff000000|B<<16|G<<8|R
          }
        }
        continue
      }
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
    // Never filter the cached engraving itself. A repeated partial redraw must not
    // darken scanlines or alter the text export, lens data, or gallery thumbnails.
    const mode=canvas.id==='roomCanvas' && worldStyle(document.documentElement?.dataset.worldStyle)?.uniforms.filter
    if(mode){
      filtered??=out.createImageData(canvas.width,canvas.height)
      const left=x0*cw,right=x1*cw,top=y0*ch,bottom=y1*ch
      if(area)for(let y=top;y<bottom;y++){
        const start=y*dw+left*4,end=y*dw+right*4
        filtered.data.set(pixels.subarray(start,end),start)
      }
      else filtered.data.set(pixels)
      filterPixels(filtered,mode,left,top,right,bottom)
    }else filtered=null
    const output=filtered??paper
    if(area)out.putImageData(output,0,0,x0*cw,y0*ch,(x1-x0)*cw,(y1-y0)*ch)
    else out.putImageData(output,0,0)
    if(keep)previous={words,contrast,palette,extreme,exposure}
    if(area){                            // the totals are of the whole view, also when only a part was printed
      used=distinct=0
      seen.fill(0)
      for(let n=0;n<ids.length;n++){
        used+=active[n]
        if(!seen[ids[n]]){seen[ids[n]]=1;distinct++}
      }
    }
    counts={used,distinct}
    return {cols,rows,...counts}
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
