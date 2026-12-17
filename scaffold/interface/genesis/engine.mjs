import {layoutGrid,atlas,stableGlyph,variantOf,ditherOf,edgeId,h01} from 'city/renderer/grid.ts'
import {palette} from 'city/tokens/index.ts'
import {Contact,materials} from './touch.mjs'
import {field,buds} from './fields.mjs'
import {scene} from './scenery.mjs'
import {flight,sentence,progress} from './words.mjs'
import forms from './shapes.json'

const kinds=Object.fromEntries(forms.map(s=>[s.on,s]))
const {abs,min,max,round,cos,sin,PI}=Math
const clamp=x=>max(0,min(1,x))
const letters='iltrxuvncoaeMWHQ'
const colors={
  violet:['#241633','#43245d','#683693','#9854c6','#b67ced','#d9b3fc','#f0d8ed','#fff3d9'],
  city:['#270f22','#53112e','#861337','#be1d4a','#ef3b62','#ff8891','#ffc4b5','#fff3d9'],
  neighborhood:['#26172a','#473047','#6b4134','#93602d','#c78c3e','#f2ba57','#ffda86','#fff3d9'],
  space:['#171633','#1e3450','#165364','#288591','#56bdc5','#82e2ea','#b4e5ed','#fff3d9'],
  greek:['#261627','#443022','#72521d','#ae7a27','#df9f38','#ffc95d','#f4dc9c','#fff3d9']
}
const remap={water:'space',fire:'city',paper:'neighborhood',crystal:'space'}
function sizeGrid(canvas){
  const w=max(1,canvas.clientWidth),h=max(1,canvas.clientHeight)
  const dpr=min(2,max(1.5,devicePixelRatio||1))
  // The stage is a cropped window, not a landscape phone. Keep glyphs legible.
  const g=layoutGrid(w,h,dpr,Math.max(w<600?1.45:1,w/Math.max(h,1)*.71))
  // LayoutGrid already enforces the two hard limits at scale 1.
  if(g.cols*g.rows>36000||g.cols>360)throw Error('Grid exceeds budget')
  return g
}

// Turn City atlas ink into masks once, then tint glyphs in a cached sheet.
// A sheet is a font cache. Every scene, character, rim and spark is a cell.
async function ink(){
  const image=new Image()
  image.src=__ATLAS__
  await image.decode()
  const a=document.createElement('canvas')
  a.width=atlas.width;a.height=atlas.height
  const ctx=a.getContext('2d',{willReadFrequently:true})
  ctx.drawImage(image,0,0)
  const data=ctx.getImageData(0,0,a.width,a.height)
  for(let i=0;i<data.data.length;i+=4)data.data[i+3]=Math.min(255,data.data[i]*1.37)
  ctx.putImageData(data,0,0)
  return a
}
function tint(mask,tones,w,h){
  const a=document.createElement('canvas')
  a.width=atlas.cols*w;a.height=11*h*tones.length
  const c=a.getContext('2d')
  c.imageSmoothingQuality='high'
  for(let i=0;i<tones.length;i++){
    for(let n=0;n<110;n++){
      const x=n%atlas.cols,y=Math.floor(n/atlas.cols)
      c.drawImage(mask,x*24+1,y*36+1,22,34,x*w,(i*11+y)*h,w,h)
    }
  }
  c.globalCompositeOperation='source-in'
  const gradient=c.createLinearGradient(0,0,0,a.height)
  tones.forEach((s,i)=>{gradient.addColorStop(i/tones.length,s);gradient.addColorStop((i+1)/tones.length,s)})
  c.fillStyle=gradient;c.fillRect(0,0,a.width,a.height)
  return a
}
const literal=g=>g.charCodeAt(0)-17
function item(g,shade){return g+110*min(7,max(0,shade))}
const toText=g=>g<11?atlas.ramp[g]:g<15?atlas.edges[g-11]:String.fromCharCode(g+17)

export async function engine(canvas,settings,done){
  const mask=await ink()
  const ctx=canvas.getContext('2d',{alpha:false})
  const contact=new Contact(),events=[],sample={}
  let layout,sheet,tones,background,history,cells,noise,dither
  let mode=kinds.rest,previous=mode,transition=0,last=0,sceneTime=-1
  let key='',sentenceText='',marks=null,started=0,amount=0,filter='',speaking=0
  let lastActivity=performance.now(),pending=0,needs=true,raf=0,draws=0
  function resize(){
    const g=sizeGrid(canvas)
    if(layout&&g.width===layout.width&&g.height===layout.height)return
    layout=g
    canvas.width=g.width;canvas.height=g.height
    const n=g.cols*g.rows
    background=new Uint16Array(n);cells=new Uint16Array(n)
    history=new Int16Array(n).fill(-1)
    noise=Float32Array.from({length:n},(_,i)=>variantOf(i%g.cols,Math.floor(i/g.cols)))
    dither=Float32Array.from({length:n},(_,i)=>ditherOf(i%g.cols,Math.floor(i/g.cols)))
    if(marks)marks=sentence(sentenceText,g.cols,g.rows)
    key='';sceneTime=-1;needs=true
  }
  const observer=new ResizeObserver(()=>{resize();wake(false)})
  observer.observe(canvas)
  function wake(active=true){
    if(active)lastActivity=performance.now()
    needs=true
    if(!raf)raf=requestAnimationFrame(loop)
  }
  function signal(type,data={}){
    const next=type==='custom'?data.shape:kinds[type]
    if(!next)return false
    if(type==='progress'||type==='steps'){
      if(progress(data.value)===null)return false
      amount=data.value
    }
    if(type==='speak')speaking=clamp((data.rate||0)/22)
    if(marks&&type!=='materialize'){marks=null;sentenceText=''}
    if(type==='menu')filter=data.filter||''
    if(next!==mode){
      previous=mode;mode=next;transition=performance.now()
      history.fill(-1)
    }
    canvas.dataset.shape=mode.id
    wake()
    return true
  }
  function words(text){
    marks=sentence(text,layout.cols,layout.rows);sentenceText=text
    started=performance.now()
    signal('materialize')
  }
  function frame(now){
    const {width,height,cols,rows,cw,ch}=layout
    const {look,contrast,reduced}=settings()
    const {material,mood,ramp}=look
    const theme=remap[material]||mood
    const stamp=[theme,mood,contrast,cw,ch].join('/')
    if(stamp!==key){
      tones=colors[theme].slice()
      if(contrast){tones[3]=tones[5];tones[5]='#ffffff';tones[6]='#ffffff'}
      sheet=tint(mask,tones,cw,ch);key=stamp;sceneTime=-1
    }
    const t=reduced?0:now/1000
    const dt=last?max(0,(now-last)/1000):0
    contact.step(dt,events.splice(0),material)
    const bgTime=mood==='city'?Math.floor(t*3):0
    if(bgTime!==sceneTime){
      sceneTime=bgTime;background.fill(0)
      scene(cols,rows,mood,t,(x,y,g,s)=>{
        if(x>=0&&y>=0&&x<cols&&y<rows)background[x+y*cols]=item(literal(g),s)
      })
    }
    const ratio=width/height
    const radius=min(cols*.385,rows*ch/cw*.44)
    const midX=cols*.5,midY=rows*.5
    const scale=ch/cw
    const shape=mode.field, menu=shape==='buds'
    const phase=reduced?1:clamp((now-transition)/(menu?305:mode===kinds.listen?115:460))
    const step=phase*phase*(3-2*phase)
    const h=__HEADS__[mode.head]
    const seed=h?h[1]/h[0]:.54
    const mat=materials[material]
    cells.set(background)
    const points=mode.points
    const activeWord=sentenceText.replace(/[^ -~]/g,'').replaceAll(' ','')
    const minY=menu?0:max(0,Math.floor(midY-radius*1.6/scale))
    const maxY=menu?rows:min(rows,Math.ceil(midY+radius*1.6/scale))
    for(let row=minY;row<maxY;row++){
      const y=(row+.5-midY)*scale/radius
      for(let col=0;col<cols;col++){
        const x=(col+.5-midX)/radius
        if(!menu&&abs(x)>1.6)continue
        const i=col+row*cols,n=noise[i]
        contact.sample(x,y,t,material,sample)
        const a=sample.x,b=sample.y
        let q
        if(menu)q=buds((col+.5)/cols,(row+.5)/rows,t,ratio,filter,step)
        else if(points)q=0
        else{
          q=field(shape,a,b,t,n,speaking,amount,seed)
          if(step<1&&previous.field!=='buds'&&!previous.points){
            const old=field(previous.field,a,b,t,n,speaking,amount,seed)
            q=q*step+old*(1-step)
          }
        }
        if(q<.045){history[i]=-1;continue}
        const light=clamp(q*(.91+.2*n+sample.density))
        const id=stableGlyph(light*10+dither[i]*.49,n,history[i])
        history[i]=id
        let glyph=id
        if(!id)continue
        if(ramp==='letters')glyph=literal(letters[min(letters.length-1,Math.floor((light*.85+n*.15)*letters.length))])
        else if(ramp!=='symbols'){
          const band=mat.levels[min(3,Math.floor(light*4))]
          if(activeWord.length&&light>.4)glyph=literal(activeWord[(col+row*7)%activeWord.length])
          else if(light<.25&&n>.28)glyph=edgeId(a,-b)
          else if(material!=='jelly'||n<.46)glyph=literal(band[Math.floor(n*band.length)])
          else if(n>.72)glyph=literal('HEXiGENieOS'[Math.floor(n*110)%11])
        }
        cells[i]=item(glyph,Math.floor(light*7.8))
      }
    }
    if(points){
      for(const [x,y] of points){
        const cx=round(midX+x*radius),cy=round(midY+y*radius/scale)
        for(let j=-1;j<2;j++)for(let i=-2;i<3;i++){
          if(cx+i>=0&&cx+i<cols&&cy+j>=0&&cy+j<rows)cells[cx+i+(cy+j)*cols]=item(literal(i===0?'@':'*'),7-abs(i)-abs(j))
        }
      }
    }
    ctx.fillStyle=palette.void;ctx.fillRect(0,0,width,height)
    for(let i=0;i<cells.length;i++){
      const cell=cells[i]
      if(!cell||cell%110===15)continue
      const x=i%cols,y=Math.floor(i/cols)
      const fly=step<1&&!menu&&cell!==background[i]?sin(step*PI):0
      ctx.drawImage(sheet,cell%10*cw,Math.floor(cell/10)*ch,cw,ch,
        round((x+fly*(noise[i]-.5)*9)*cw),round((y+fly*dither[i]*3)*ch),cw,ch)
    }
    if(marks){
      const p=reduced?1:clamp((now-started)/3400)
      ctx.font='bold '+max(ch,14)+'px JetBrains,monospace'
      ctx.textBaseline='top';ctx.fillStyle='#fff6db'
      for(const m of flight(marks,p))ctx.fillText(m.g,m.x*cw,m.y*ch,cw*m.w)
      if(p===1){const final=marks.map(m=>m.g).join('');marks=null;sentenceText='';done(final)}
    }
    last=now;draws++
  }
  function loop(now){
    raf=0
    const {reduced}=settings()
    const fps=now-lastActivity>30000?15:layout.width<900?30:60
    if(needs||now-last>=1000/fps-1){needs=false;frame(now)}
    if(!raf&&(!reduced||needs||events.length||marks))raf=requestAnimationFrame(loop)
  }
  resize();signal('rest')
  return {signal,words,wake,contact(e){events.push(e);wake()},
    get shape(){return mode.id},
    get stats(){return {cols:layout.cols,rows:layout.rows,draws,shape:mode.id}},
    text(){return Array.from({length:layout.rows},(_,y)=>Array.from(cells.subarray(y*layout.cols,(y+1)*layout.cols),c=>toText(c%110)).join('').trimEnd()).join('\n')},
    dispose(){observer.disconnect();cancelAnimationFrame(raf);contact.clear()}}
}
