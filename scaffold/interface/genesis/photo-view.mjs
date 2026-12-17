// Stage 1B item 9: the person's photo as real pixels inside a glyph frame
// (ruling R1). The frame is drawn in the page font as + - | glyphs on the same
// canvas; nothing else on this canvas is chrome. Rubbing reveals the untouched
// original under the finger; everywhere else shows the working copy.
// The rub mask is a small grid of cells (no per-frame allocation).
import {PHOTO} from './photo-settings.mjs'

const {max,min,floor,round,ceil,hypot}=Math
export function rubMask(cols=PHOTO.rub.cols,rows=1){
  const m={cols,rows,cells:new Uint8Array(cols*rows),count:0,stripe:0,
    resize(c,r){m.cols=c;m.rows=r;m.cells=new Uint8Array(c*r);m.count=0;m.stripe=0},
    clear(){m.cells.fill(0);m.count=0;m.stripe=0},
    // x, y as shares of the photo, 0..1. Returns cells newly revealed.
    rub(x,y,radius=PHOTO.rub.radius){
      if(!(x>=0&&x<=1&&y>=0&&y<=1))return 0
      const cx=x*m.cols-.5,cy=y*m.rows-.5
      let n=0
      for(let r=max(0,floor(cy-radius));r<=min(m.rows-1,ceil(cy+radius));r++)
        for(let c=max(0,floor(cx-radius));c<=min(m.cols-1,ceil(cx+radius));c++){
          const i=c+r*m.cols
          if(!m.cells[i]&&hypot(c-cx,r-cy)<=radius){m.cells[i]=1;n++}
        }
      m.count+=n;return n
    },
    // The switch path: each press reveals the next column, then starts over.
    nextStripe(){
      if(m.stripe>=m.cols){m.clear();return 0}
      let n=0
      for(let r=0;r<m.rows;r++){const i=m.stripe+r*m.cols;if(!m.cells[i]){m.cells[i]=1;n++}}
      m.stripe++;m.count+=n;return n
    }
  }
  m.resize(cols,rows)
  return m
}

// Lay out a frame of whole glyph cells around a picture of aspect a (h / w).
// maxWidth caps the picture's width on screen (a tiny working copy is shown
// at most twice its size, not blown up to fill the frame).
export function frameLayout(cssWidth,aspect,{font=14,maxHeight=Infinity,cw=font*.6,ch=font*1.3,maxWidth=Infinity}={}){
  const cols=max(6,floor(cssWidth/cw))
  const innerW=(cols-2)*cw
  // The picture fits inside the frame, centred, never stretched.
  let w=min(innerW,maxWidth),h=w*aspect
  const rows=max(4,min(ceil(h/ch)+2,floor(maxHeight/ch)))
  const boxH=(rows-2)*ch
  if(h>boxH){h=boxH;w=h/aspect}
  return {cols,rows,cw,ch,width:cols*cw,height:rows*ch,image:{x:cw+(innerW-w)/2,y:ch+(boxH-h)/2,w,h}}
}

export const MAX_ZOOM=2
export function createViewer({doc=globalThis.document,label='Photo',focusable=true}={}){
  const canvas=doc.createElement('canvas')
  canvas.className='photo-view'
  canvas.tabIndex=focusable?0:-1
  canvas.setAttribute('role','img')
  canvas.setAttribute('aria-label',label)
  const mask=rubMask()
  let palette=null,waiting=false,title='',cell=null,before=null,after=null,beforeRect=null,showOriginal=false,cursor=null,layout=null,raf=0,draws=0,note=''
  const colours=()=>{const s=getComputedStyle(doc.documentElement);return {edge:s.getPropertyValue('--edge').trim(),accent:s.getPropertyValue('--accent').trim(),ink:s.getPropertyValue('--muted').trim(),back:s.getPropertyValue('--void').trim()}}
  function draw(){
    raf=0
    const css=canvas.clientWidth
    if(!css)return
    const aspect=after?after.height/after.width:before?beforeRect.h/beforeRect.w:.6
    const font=css<420?13:15,face='bold '+font+'px JetBrains',dpr=min(2,doc.defaultView?.devicePixelRatio||1),tall=doc.defaultView?.innerHeight||800
    // Size the canvas only when its width, the picture or the window changed:
    // a rub stroke redraws into the same buffer.
    // The frame is measured in the page font: until it has loaded, draw again when it has.
    const ready=!doc.fonts||doc.fonts.check(face)
    if(!ready&&!waiting){waiting=true;doc.fonts.load(face).then(()=>{waiting=false;layout=null;request()},()=>{waiting=false})}
    const widest=after?after.width*MAX_ZOOM:before?beforeRect.w*MAX_ZOOM:Infinity
    const key=css+'/'+aspect+'/'+dpr+'/'+tall+'/'+ready+'/'+widest
    if(!layout||layout.key!==key){
      // Whole cells of the page font, measured, so the frame is real glyphs.
      const m=canvas.getContext('2d');m.font='bold '+font+'px JetBrains, ui-monospace, monospace'
      cell=m.measureText('M').width||font*.6
      layout=frameLayout(css,aspect,{font,cw:cell,ch:font*1.35,maxHeight:max(160,tall*.55),maxWidth:widest})
      layout.key=key
      canvas.style.height=layout.height+'px'
      canvas.width=round(layout.width*dpr);canvas.height=round(layout.height*dpr)
    }
    if(!palette)palette=colours()
    const x=canvas.getContext('2d'),c=palette
    // Fill every device pixel: the frame is a fraction of a pixel shorter than the buffer.
    x.setTransform(1,0,0,1,0,0);x.fillStyle=c.back;x.fillRect(0,0,canvas.width,canvas.height)
    x.setTransform(dpr,0,0,dpr,0,0)
    // The frame: glyphs in whole cells.
    x.font='bold '+font+'px JetBrains, ui-monospace, monospace';x.textBaseline='middle';x.textAlign='center'
    const {cols,rows,cw,ch}=layout
    // The frame in the muted ink: the darker edge colour all but vanished at phone size.
    x.fillStyle=c.ink
    for(let i=0;i<cols;i++){
      const g=i===0||i===cols-1?'+':'-'
      x.fillText(g,(i+.5)*cw,ch*.5);x.fillText(g,(i+.5)*cw,(rows-.5)*ch)
    }
    for(let r=1;r<rows-1;r++){x.fillText('|',cw*.5,(r+.5)*ch);x.fillText('|',(cols-.5)*cw,(r+.5)*ch)}
    // The title sits in the top edge, in glyphs: what the picture shows now.
    const label=(showOriginal?'ORIGINAL':mask.count&&after?'WORKING COPY · ORIGINAL WHERE RUBBED':title).slice(0,max(0,cols-6))
    if(label){
      x.fillStyle=c.back;x.fillRect(2*cw,0,(label.length+2)*cw,ch)
      x.fillStyle=c.accent
      for(let i=0;i<label.length;i++)x.fillText(label[i],(3.5+i)*cw,ch*.5)
    }
    const im=layout.image
    if(!before&&!after){
      x.fillStyle=c.ink;x.fillText(note||'No photo yet',layout.width/2,layout.height/2)
    }else{
      x.imageSmoothingEnabled=true;x.imageSmoothingQuality='high'
      const pic=showOriginal||!after?null:after
      if(pic)x.drawImage(pic,im.x,im.y,im.w,im.h)
      else if(before)x.drawImage(before,beforeRect.x,beforeRect.y,beforeRect.w,beforeRect.h,im.x,im.y,im.w,im.h)
      // Rubbed cells show the untouched original.
      if(pic&&before&&mask.count){
        x.save();x.beginPath()
        const sw=im.w/mask.cols,sh=im.h/mask.rows
        for(let i=0;i<mask.cells.length;i++)if(mask.cells[i])x.rect(im.x+(i%mask.cols)*sw,im.y+floor(i/mask.cols)*sh,sw+.5,sh+.5)
        x.clip()
        x.drawImage(before,beforeRect.x,beforeRect.y,beforeRect.w,beforeRect.h,im.x,im.y,im.w,im.h)
        x.restore()
      }
      // The keyboard brush: a glyph mark on its cell, drawn over the picture.
      if(cursor){
        const sw=im.w/mask.cols,sh=im.h/mask.rows,cx=im.x+(cursor.c+.5)*sw,cy=im.y+(cursor.r+.5)*sh
        x.fillStyle=c.back;x.fillRect(cx-cw*.9,cy-ch*.5,cw*1.8,ch)
        x.fillStyle=c.accent;x.fillText('+',cx,cy)
      }
    }
    draws++
  }
  const request=()=>{if(!raf)raf=requestAnimationFrame(draw)}
  const share=e=>{
    if(!layout)return null
    const r=canvas.getBoundingClientRect(),im=layout.image
    return [(e.clientX-r.left-im.x)/im.w,(e.clientY-r.top-im.y)/im.h]
  }
  return {
    canvas,mask,request,share,
    // before: the original bitmap and the crop rectangle in its pixels;
    // after: the working copy's bitmap (or null while it renders).
    set({original=before,rect=beforeRect,working=after}={}){
      palette=null
      before=original;beforeRect=rect;after=working
      const ref=after||(rect&&{width:rect.w,height:rect.h})
      const rows=ref?max(1,min(PHOTO.rub.maxRows,round(mask.cols*ref.height/ref.width))):1
      if(rows!==mask.rows)mask.resize(mask.cols,rows)
      request()
    },
    note(text){note=text;request()},
    title(text){title=String(text).toUpperCase();request()},
    rubAt(x,y){const n=mask.rub(x,y);if(n)request();return n},
    // With no working copy there is nothing to compare: these do nothing.
    stripe(){if(!after)return;mask.nextStripe();request()},
    moveCursor(dc,dr){
      if(!after)return
      cursor=cursor||{c:floor(mask.cols/2),r:floor(mask.rows/2)}
      cursor.c=max(0,min(mask.cols-1,cursor.c+dc));cursor.r=max(0,min(mask.rows-1,cursor.r+dr))
      mask.rub((cursor.c+.5)/mask.cols,(cursor.r+.5)/mask.rows,.6);request()
    },
    original(on){showOriginal=!!on&&!!after;request();return showOriginal},
    hideCursor(){if(cursor){cursor=null;request()}},
    // Shown at more than its own size on screen (a tiny copy, at most MAX_ZOOM).
    get zoom(){return layout&&after?layout.image.w/after.width:null},
    // Back to rest: nothing revealed, no brush, no pending frame.
    // The bitmaps are about to be closed (a photo removed, a page redrawn): hold none, draw nothing more.
    release(){if(raf){cancelAnimationFrame(raf);raf=0};before=after=null},
    reset(){palette=null;mask.clear();cursor=null;showOriginal=false;if(raf){cancelAnimationFrame(raf);raf=0};draw()},
    get stats(){return {revealed:mask.count,cells:mask.cols*mask.rows,original:showOriginal,cursor:!!cursor,raf:!!raf,draws,hasAfter:!!after,hasBefore:!!before,layout:layout&&{cols:layout.cols,rows:layout.rows,image:{...layout.image}}}}
  }
}
