import {layoutGrid,atlas,stableGlyph,variantOf,ditherOf,edgeId,h01} from 'city/renderer/grid.ts'
import {palette} from 'city/tokens/index.ts'
import {Contact,materials,MaterialField} from './touch.mjs'
import {field,buds} from './fields.mjs'
import {scene} from './scenery.mjs'
import {flight,sentence,progress,formation,formationMix} from './words.mjs'
import {inkPage,STRIDE} from './ink-page.mjs'
import forms from './shapes.json'
import {simpleClock} from './controls.mjs'
const portraits=__PORTRAITS__
const headSizes=__HEADS__
function portraitField(p,x,y){
  if(!p)return 0
  const X=(x*.47+.5)*p.width,Y=(y*.47+.5)*p.height
  const i=Math.floor(X),j=Math.floor(Y)
  if(i<0||i>=p.width||j<0||j>=p.height)return 0
  const v=p.rows[j].charCodeAt(i)-48
  return v>0?.3+.7*v/9:0
}

const kinds=Object.fromEntries(forms.map(s=>[s.on,s]))
const {abs,min,max,round,cos,sin,PI}=Math
const clamp=x=>max(0,min(1,x))
const letters='iltrxuvncoaeMWHQ'
const colors={
  violet:['#301945','#673287','#9857c9','#b578e4','#cd92ff','#ecc1ff','#ffdfdc','#fff5df'],
  city:['#270f22','#53112e','#861337','#be1d4a','#ef3b62','#ff8891','#ffc4b5','#fff3d9'],
  neighborhood:['#26172a','#473047','#6b4134','#93602d','#c78c3e','#f2ba57','#ffda86','#fff3d9'],
  space:['#171633','#1e3450','#165364','#288591','#56bdc5','#82e2ea','#b4e5ed','#fff3d9'],
  fire:['#270f22','#6d1430','#a51e38','#e32e41','#ff6940','#ffb723','#ffe082','#fff4ce'],
  paper:['#291832','#47314c','#705670','#9c8587','#c6ad96','#e0cbb2','#f8e5c9','#fff8e2'],
  greek:['#261627','#443022','#72521d','#ae7a27','#df9f38','#ffc95d','#f4dc9c','#fff3d9']
}
const remap={water:'space',fire:'fire',paper:'paper',crystal:'space'}
function sizeGrid(canvas,compact){
  const w=max(1,canvas.clientWidth),h=max(1,canvas.clientHeight)
  const dpr=min(2,max(compact?1.5:1,devicePixelRatio||1))
  // The stage is a cropped window, not a landscape phone. Keep glyphs legible.
  const base=layoutGrid(w,h,dpr,1)
  const preferred=w<170?2.6:w<340?3.7:w<600?4.9:Math.min(8,Math.max(5.2,h/80))
  const g=layoutGrid(w,h,dpr,Math.max(1,dpr*preferred/base.cw))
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
function item(g,shade){return g+STRIDE*min(7,max(0,shade))}
const toText=g=>g<11?atlas.ramp[g]:g<15?atlas.edges[g-11]:String.fromCharCode(g+17)

export async function engine(canvas,settings,done){
  const mask=await ink()
  const ctx=canvas.getContext('2d',{alpha:false})
  const contact=new Contact(),surface=new MaterialField(),events=[],sample={}
  let layout,sheet,tones,background,history,cells,noise,dither,backdrop
  let mode=kinds.rest,previous=mode,transition=0,last=0,sceneTime=-1
  let key='',sentenceText='',marks=null,started=0,amount=0,filter='',speaking=0
  let activeFPS=60,targetFPS=60,lastDrawMs=0,lastDrawShape=null,lastDrawPhase=0
  let lastActivity=performance.now(),needs=true,raf=0,draws=0
  let selected=null,mediaMode='',pressKey='',inkClock='',clockRows=[],detail=1,slow=0
  let extended=null,disposed=false,wordShape,form,wordInk=[],overlay=[],pageState='measuring'
  function wordPlan(){
    const {cols,rows}=layout
    marks=sentence(sentenceText,cols,rows,{shape:wordShape})
    form=new Float32Array(cols*rows)
    for(const {x,y,q} of formation(marks))form[x+y*cols]=q
    wordInk=marks.map(m=>/^[!-~]$/.test(m.g)?literal(m.g):extended?.id(m.g)).filter(Boolean)
  }
  function resize(){
    activeFPS=matchMedia('(max-width: 850px)').matches?30:60
    const g=sizeGrid(canvas,activeFPS===30)
    if(layout&&g.width===layout.width&&g.height===layout.height)return
    layout=g;backdrop=null
    canvas.width=g.width;canvas.height=g.height
    const n=g.cols*g.rows
    background=new Uint16Array(n);cells=new Uint16Array(n)
    history=new Int16Array(n).fill(-1)
    noise=Float32Array.from({length:n},(_,i)=>variantOf(i%g.cols,Math.floor(i/g.cols)))
    dither=Float32Array.from({length:n},(_,i)=>ditherOf(i%g.cols,Math.floor(i/g.cols)))
    if(marks)wordPlan()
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
    if(type==='dial')pressKey=data.key||''
    if(type==='show'){
      if(!Number.isInteger(data.index)||!portraits[data.index])return false
      selected=portraits[data.index]
    }
    mediaMode=type
    if(type==='custom')wordShape=data.shape
    else if(!['listen','materialize'].includes(type))wordShape=undefined
    if(marks&&type!=='materialize'){marks=null;form=null;sentenceText='';wordInk=[];overlay=[]}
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
    sentenceText=text;wordPlan()
    started=performance.now()
    signal('materialize')
  }
  function frame(now){
    const {width,height,cols,rows,cw,ch}=layout
    const {look,contrast,reduced,meaning,page}=settings()
    const {mood,ramp}=look
    const material=meaning?.active&&page!=='forge'?
      meaning.links[({progress:'saved',acting:'busy',think:'busy',speak:'stream',sleep:'private',
        code:'document',rest:'idle'})[mediaMode]]||look.material:look.material
    const theme=remap[material]||mood
    const stamp=[theme,mood,contrast,cw,ch].join('/')
    if(stamp!==key){
      tones=colors[theme].slice()
      if(contrast){tones[3]=tones[5];tones[5]='#ffffff';tones[6]='#ffffff'}
      sheet=tint(mask,tones,cw,ch);key=stamp;sceneTime=-1
    }
    extended?.resize(cw,ch,tones)
    const t=reduced?0:now/1000
    const dt=last?max(0,(now-last)/1000):0
    const inputs=events.splice(0)
    contact.step(dt,inputs,material,reduced)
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
    const drawShape=mode.id,shape=mode.field,menu=shape==='buds'
    const phase=reduced?1:clamp((now-transition)/(menu?305:mode===kinds.listen?115:460))
    const step=phase*phase*(3-2*phase)
    const h=headSizes[mode.head]
    if(shape==='timepiece'){
      const d=new Date(),key=d.toTimeString().slice(0,5)
      if(key!==inkClock){inkClock=key;clockRows=simpleClock(d).split('\n')}
    }
    const seed=h?h[1]/h[0]:.54
    const mat=materials[material]
    const body=shape==='blob'&&material!=='jelly'&&surface.prepare(contact,material,t,cols,rows,radius,scale,detail)
    cells.set(background)
    const points=mode.points
    const p=reduced?1:clamp((now-started)/3400)
    const mix=marks?formationMix(p):0
    const activeWord=wordInk
    const minY=menu||mix?0:max(0,Math.floor(midY-radius*1.6/scale))
    const maxY=menu||mix?rows:min(rows,Math.ceil(midY+radius*1.6/scale))
    for(let row=minY;row<maxY;row++){
      const y=(row+.5-midY)*scale/radius
      for(let col=0;col<cols;col++){
        const x=(col+.5-midX)/radius
        if(!menu&&!mix&&abs(x)>1.6)continue
        const i=col+row*cols,n=noise[i]
        if(body)surface.sample(i,x,y,sample)
        else if(detail===1||!(col%2)||!col||contact.down||menu)contact.sample(x,y,t,material,sample)
        else sample.x+=1/radius
        const a=sample.x,b=sample.y
        let q
        if(menu)q=buds((col+.5)/cols,(row+.5)/rows,t,ratio,filter,step)
        else if(points)q=0
        else if(shape==='portrait')q=portraitField(selected,a,b+.055*sin(t*1.4))
        else{
          q=body?sample.q:field(shape,a,b,t,n,speaking,amount,seed)
          if(step<1&&previous.field!=='buds'&&!previous.points){
            const old=field(previous.field,a,b,t,n,speaking,amount,seed)
            q=q*step+old*(1-step)
          }
        }
        if(shape==='timepiece'&&abs(a)<.71&&abs(b)<.24){
          const Y=Math.floor((b+.24)/.48*5),X=Math.floor((a+.71)/1.42*clockRows[0].length)
          if(clockRows[Y]?.[X]==='#')q=1
        }
        if(shape==='keypad'){
          const xKey=round(a/.59),yKey=round(b/.50+1.5)
          const g='123456789*0#'[xKey+1+yKey*3]
          if(g&&abs(xKey)<2&&abs(a-xKey*.59)<.54/radius&&abs(b-(yKey-1.5)*.5)<.56*scale/radius){
            cells[i]=item(literal(g),7);continue
          }
          if(g===pressKey&&q)q=1
        }
        if(!menu&&!points&&sample.exterior>0)q=max(q,sample.exterior)
        if(mix)q=q*(1-mix)+form[i]*mix
        if(q<.045){history[i]=-1;continue}
        const light=clamp(Math.pow(q,.88)*(.94+.2*n+sample.density))
        const id=stableGlyph(light*10+dither[i]*.49,n,history[i])
        history[i]=id
        let glyph=id
        if(!id)continue
        if(ramp==='letters')glyph=extended?.choose('letters',light,n)||literal(letters[min(letters.length-1,Math.floor((light*.85+n*.15)*letters.length))])
        else if(ramp==='symbols')glyph=extended?.choose('symbols',light,n)||literal('.:-=+*#%@'[min(8,Math.floor(light*9))])
        else if(ramp!=='symbols'){
          const band=mat.levels[min(3,Math.floor(light*4))]
          if(activeWord.length&&light>.4)glyph=activeWord[(col+row*7)%activeWord.length]
          else if(extended&&material==='jelly'&&n<.22)glyph=extended.choose(n<.08?'symbols':'letters',light,n*4.5)||id
          else if(light<.25&&n>.28)glyph=edgeId(a,-b)
          else if(material!=='jelly'||n<.46)glyph=literal(band[Math.floor(n*band.length)])
          else if(n>.72)glyph=literal('HEXiGENieOS'[Math.floor(n*110)%11])
        }
        if(ramp==='mixed'&&!menu&&!points&&!activeWord.length&&sample.glyph)glyph=literal(sample.glyph)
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
    if(!contrast&&mood==='violet'){
      // Cache opaque underpaint only on desktop. Bound the extra RGBA
      // surface to 16 MiB and release it on resize, theme or contrast change.
      const cache=activeFPS===60&&width*height<=4194304
      if(!cache||!backdrop){
        let base=ctx
        if(cache){
          backdrop=document.createElement('canvas')
          backdrop.width=width;backdrop.height=height
          base=backdrop.getContext('2d',{alpha:false})
          if(!base){backdrop=null;base=ctx}
        }
        const air=base.createRadialGradient(width/2,height/2,0,width/2,height/2,min(width,height)*.50)
        air.addColorStop(0,'#291134');air.addColorStop(.6,'#180d21');air.addColorStop(1,palette.void)
        base.fillStyle=air;base.fillRect(0,0,width,height)
      }
      if(cache&&backdrop)ctx.drawImage(backdrop,0,0)
    }else{
      backdrop=null
      ctx.fillStyle=contrast?'#000':palette.void;ctx.fillRect(0,0,width,height)
    }
    for(let i=0;i<cells.length;i++){
      const cell=cells[i],id=cell%STRIDE,shade=Math.floor(cell/STRIDE)
      if(!cell||id===15)continue
      const x=i%cols,y=Math.floor(i/cols)
      const fly=step<1&&!menu&&cell!==background[i]?sin(step*PI):0
      const dx=round((x+fly*(noise[i]-.5)*9)*cw),dy=round((y+fly*dither[i]*3)*ch)
      if(id>=110)extended.paint(ctx,id,shade,dx,dy,cw,ch)
      else ctx.drawImage(sheet,id%10*cw,(Math.floor(id/10)+11*shade)*ch,cw,ch,dx,dy,cw,ch)
    }
    if(marks){
      ctx.font='bold '+ch+'px JetBrains,monospace'
      ctx.textBaseline='middle';ctx.fillStyle='#fff6db'
      overlay=flight(marks,p)
      for(const m of overlay){
        if(/^\s+$/u.test(m.g))continue
        ctx.fillText(m.g,m.x*cw,(m.y+.5)*ch,cw*m.w)
      }
      if(p===1){
        const final=marks.map(m=>m.g).join('')
        marks=null;form=null;overlay=[];wordInk=[];sentenceText='';done(final)
      }
    }
    // A completed word flight can signal a different mode inside this frame.
    lastDrawShape=drawShape;lastDrawPhase=phase
    last=now;draws++
  }
  function loop(now){
    raf=0
    const {reduced}=settings()
    const fps=targetFPS=now-lastActivity>30000?15:activeFPS
    if(needs||now-last>=1000/fps-1){
      needs=false
      const tick=performance.now()
      frame(now)
      const spent=lastDrawMs=performance.now()-tick
      slow=spent>1000/fps*.88?min(12,slow+1):max(0,slow-.25)
      if(slow>=6)detail=2
      if(!slow)detail=1
    }
    if(!raf&&(!reduced||needs||events.length||marks))raf=requestAnimationFrame(loop)
  }
  resize();signal('rest')
  // Startup and taps stay available while the extended page measures the real face.
  inkPage(__GLYPHS__).then(page=>{
    if(disposed)return
    extended=page;pageState=page?'ready':'core'
    if(marks)wordPlan()
    wake(false)
  }).catch(()=>{pageState='core'})
  return {signal,words,wake,contact(e){events.push(e);wake()},
    get shape(){return mode.id},
    get stats(){return {cols:layout.cols,rows:layout.rows,draws,lastDrawMs,lastDrawShape,lastDrawPhase,targetFPS,shape:mode.id,physicsStride:detail,
      glyphPage:pageState,extended:extended?.size||0,owners:overlay.length}},
    get portraits(){return portraits.length},
    text(){
      const {cols,rows}=layout
      const raw=Array.from(cells,c=>c%STRIDE>=110?extended.text(c%STRIDE):toText(c%STRIDE))
      for(const m of overlay){
        if(/^\s+$/u.test(m.g))continue
        const i=round(m.x)+round(m.y)*cols
        raw[i]=m.g
        if(m.w===2)raw[i+1]=''
      }
      return Array.from({length:rows},(_,y)=>raw.slice(y*cols,(y+1)*cols).join('').trimEnd()).join('\n')
    },
    dispose(){disposed=true;observer.disconnect();cancelAnimationFrame(raf);contact.clear()}}
}
