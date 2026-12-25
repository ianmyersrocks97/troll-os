import {layoutGrid,atlas,stableGlyph,variantOf,ditherOf,edgeId,h01} from 'city/renderer/grid.ts'
import {palette} from 'city/tokens/index.ts'
import {Contact,materials,MaterialField} from './touch.mjs'
import {field,buds,motionPick,formField,faceMarks,lobes} from './fields.mjs'
import {faceForShape,inFaceMask} from './ascii-face.mjs'
import {readShapeFile} from './genie-core.mjs'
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

// A null-prototype table: an event named after an Object.prototype key finds nothing (SF-1).
const kinds=Object.assign(Object.create(null),Object.fromEntries(forms.map(s=>[s.on,readShapeFile(s)])))
const {abs,min,max,round,cos,sin,exp,sqrt,PI}=Math
const clamp=x=>max(0,min(1,x))
const smooth01=x=>{const u=clamp(x);return u*u*(3-2*u)}
const smin=(a,b,k)=>{const h=max(k-abs(a-b),0)/k;return min(a,b)-h*h*k*.25}

// Flowy interconnected ASCII Genie silhouette (used for default jelly `breathe` state,
// leaving non-jelly MaterialField bodies untouched per M2). Pure & deterministic in t.
function genieFlowField(x,y,t,n,seed){
  const breath=.028*sin(t*1.6)
  const bob=-.025*sin(t*1.6)
  const px=x,py=y-bob
  // Smooth-union SDF in normalized -1..1 space: hood/head + flowing torso + side wisps + sinuous tail.
  const headD=Math.hypot(px/(.43+breath+seed*.04),(py+.35)/(.37+breath))-.96
  const torsoX=px-.045*sin(t*1.35)
  const torsoD=Math.hypot(torsoX/.36,(py-.05)/.34)-.95
  let sd=smin(headD,torsoD,.32)
  // Left & right gesturing wisps (connect seamlessly into torso shoulders).
  for(const side of [-1,1]){
    const lift=.055*sin(t*1.85+(side>0?1.35:0))
    const ax=px-side*.49,ay=py+.01-lift
    const c=cos(side*.46),s=sin(side*.46)
    const rx=ax*c-ay*s,ry=ax*s+ay*c
    const armD=Math.hypot(rx/.24,ry/.13)-.95
    sd=smin(sd,armD,.26)
  }
  // Sinuous waving genie tail tapering to a curled tip around y ~ 0.90.
  if(py>.06&&py<1.06){
    const u=clamp((py-.12)/.82)
    const cx=.22*sin(py*4.4-t*2.45)*smooth01(u*1.4)+.11*u*u
    const halfW=max(.045,.28*Math.pow(1-u,.82))
    const tailD=abs(px-cx)/halfW-1+max(0,(py-.92)*8)
    sd=smin(sd,tailD,.28)
  }
  // Subtle reflective obsidian floor echo below the tail (inside the Genie's own box).
  let reflect=0
  if(y>.98&&y<1.26){
    const ry=1.96-y
    const ru=clamp((ry-.12)/.82)
    const rcx=.22*sin(ry*4.4-t*2.45)*smooth01(ru*1.4)+.11*ru*ru
    const rdist=abs(x-rcx+.04*sin(y*34+t*4))/(.32*(1-ru*.55))
    if(rdist<1)reflect=(1-rdist)*(1-(y-.98)/.28)*.34
  }
  if(sd>.18)return reflect
  const body=smooth01((.14-sd)*4.2)
  // Interconnected internal code-flow currents + soft volumetric highlight.
  const current=.80+.18*sin(px*7.2-py*5.8-t*2.3)+.10*cos((px+py)*11+t*1.5)
  const depth=sqrt(max(0,1-clamp((sd+.92)/.96)*clamp((sd+.92)/.96)))
  const spec=exp(-((px+.16)**2+(py+.46)**2)*7.5)*.32
  const rim=smooth01(1-abs(sd+.06)*5.5)*.28
  const q=body*clamp((.24+.46*depth+spec+rim)*current+n*.06)
  return max(q,reflect)
}

// Orbiting ASCII symbols (@ # * O) juggling around the flowy Genie, inside its own box (M5).
const ORBIT_GLYPHS=['@','#','*','O']
function paintGenieOrbitals(cells,{cols,rows,midX,midY,radius,scale,t}){
  const ry=radius/scale
  for(let k=0;k<ORBIT_GLYPHS.length;k++){
    const a=t*1.25+k*PI/2
    const ox=cos(a)*.84
    const oy=-.44+sin(a)*.34+.06*sin(t*2.4+k)
    const c=round(midX+ox*radius),r=round(midY+oy*ry)
    if(c>=1&&c<cols-1&&r>=1&&r<rows-1){
      const id=literal(ORBIT_GLYPHS[k])
      const shade=6+(sin(t*3.5+k*1.7)>0?1:0)
      cells[c+r*cols]=item(id,shade)
      // Subtle 1-cell sparkle halo on alternating neighbors.
      const halo=item(literal('.'),3)
      if(!cells[c-1+r*cols])cells[c-1+r*cols]=halo
      if(!cells[c+1+r*cols])cells[c+1+r*cols]=halo
    }
  }
  // Four gentle drifting code motes strictly inside the Genie box (|x|<=1.1, |y|<=1.0).
  for(let m=0;m<4;m++){
    const u=(t*.18+m*.25)%1
    const mx=(m%2?1:-1)*(.74+.24*sin(t*.9+m*2.1))
    const my=.78-u*1.55
    const c=round(midX+mx*radius),r=round(midY+my*ry)
    if(c>=0&&c<cols&&r>=0&&r<rows&&!cells[c+r*cols]){
      cells[c+r*cols]=item(literal(m%2?'+':'*'),u<.5?4:3)
    }
  }
}

// Owner-approved (2026-12-25 Q4 override) animated violet chamber ambient layer:
// floating pulsing amethyst crystal cluster on the right flank, arcane runes on the left,
// drifting dust motes across the aisles, and subtle obsidian floor shimmer.
// Runs only for mood==='violet' with motion on, strictly deterministic in t, never overwrites
// the Genie or menu labels, and halts completely under Calm / reduced motion / Lean 3D.
function paintVioletChamberAmbient(cells,{cols,rows,midX,midY,radius,scale,t}){
  if(cols<28||rows<14)return
  const put=(c,r,ch,shade)=>{
    if(c<0||c>=cols||r<0||r>=rows)return
    const i=c+r*cols
    if(!cells[i])cells[i]=item(literal(ch),shade)
  }
  // Right flank floating amethyst crystal cluster (inspired by 9445.mp4).
  const rx=round(cols*.86),by=round(rows*.72)
  const bob=round(sin(t*1.6)*1.1)
  const pulse=sin(t*2.4)>.2?5:4
  // Main central crystal spire + two smaller flanking shards.
  const spire=(cx,cy,h,sh)=>{
    put(cx,cy-h,'^',min(7,sh+1))
    for(let k=1;k<h;k++){put(cx-1,cy-h+k,'/',sh);put(cx,cy-h+k,k===1?'*':'|',min(7,sh+1));put(cx+1,cy-h+k,'\\',sh)}
    put(cx-1,cy,'<',sh);put(cx,cy,'+',min(7,sh+1));put(cx+1,cy,'>',sh)
    for(let k=1;k<h;k++){put(cx-1,cy+k,'\\',max(2,sh-1));put(cx,cy+k,':',sh);put(cx+1,cy+k,'/',max(2,sh-1))}
    put(cx,cy+h,'v',max(2,sh-1))
  }
  if(cols>=48&&rows>=20){
    spire(rx,by+bob,2,pulse)
    const sb=round(sin(t*1.9+1.7)*.9)
    put(rx-4,by+1+sb,'/',pulse-1);put(rx-3,by+1+sb,'\\',pulse-1);put(rx-4,by+2+sb,'\\',pulse-2);put(rx-3,by+2+sb,'/',pulse-2)
    const sb2=round(sin(t*1.7+3.1)*.9)
    put(rx+4,by+sb2,'^',pulse);put(rx+4,by+1+sb2,'v',pulse-1)
    // Obsidian floor crystal reflection directly beneath.
    for(let dx=-3;dx<=3;dx++){
      const sh=max(1,3-abs(dx))
      put(rx+dx,min(rows-1,by+5),sin(t*3+dx)>0?'~':'-',sh)
    }
  }
  // Left flank hovering arcane emblem & soft reflection.
  if(cols>=48&&rows>=20){
    const lx=round(cols*.14),ly=round(rows*.72)+round(sin(t*1.4+2.2)*.8)
    put(lx,ly-1,'+',pulse-1);put(lx-1,ly,'<',pulse-1);put(lx,ly,'*',pulse);put(lx+1,ly,'>',pulse-1);put(lx,ly+1,'+',pulse-2)
    for(let dx=-2;dx<=2;dx++)put(lx+dx,min(rows-1,by+5),sin(t*2.5-dx)>0?'~':'.',2)
  }
  // Drifting chamber dust motes across the left & right aisles (clear of the Genie center).
  const motes=12
  for(let m=0;m<motes;m++){
    const side=m%2?-1:1
    const u=(t*(.07+(m%3)*.025)+m/motes)%1
    const fx=.5+side*(.28+((m*17)%19)/100+.03*sin(t*1.1+m*1.7))
    const fy=.92-u*.84
    const c=round(fx*cols),r=round(fy*rows)
    const ch=m%4===0?'*':m%3===0?'+':m%2?'.':':'
    const sh=u>.15&&u<.82?(m%4===0?4:3):2
    put(c,r,ch,sh)
  }
  // Subtle reflective obsidian floor shimmer along the bottom edge.
  const floorRow=rows-1
  for(let k=0;k<cols;k+=5){
    const wave=sin(t*2.1+k*.4)
    if(wave>.25)put(k,floorRow,wave>.7?'~':'-',2)
  }
}

// 2D lightning cleave + floor shockwave overlay during `pantheon-split` transition (<= 460 ms, M5).
function paintSplitLightning(cells,{cols,rows,midX,midY,radius,scale,step,lobeCount,t}){
  const glow=sin(clamp(step/.86)*PI)
  if(glow<.08)return
  const ry=radius/scale
  const put=(c,r,ch,shade)=>{
    if(c>=0&&c<cols&&r>=0&&r<rows)cells[c+r*cols]=item(literal(ch),shade)
  }
  const jag=(k,seed)=>sin(k*2.7+seed*13.1)*2.1+cos(k*5.3-seed*7.7)*1.2
  if(lobeCount<=2){
    // Vertical lightning bolt striking dead center from top to floor.
    const r0=max(0,round(midY-ry*1.08)),r1=min(rows-1,round(midY+ry*1.02))
    const flick=Math.floor(step*12)
    for(let r=r0;r<=r1;r++){
      const off=round(jag(r*.35,flick))
      const c=round(midX+off)
      const ch=off>1?'\\':off<-1?'/':'|'
      put(c,r,ch,7)
      if(glow>.45){put(c-1,r,':',5);put(c+1,r,':',5)}
    }
  }else{
    // Radial lightning forks from center toward each split lobe (N > 2).
    const steps=max(8,round(radius*.75))
    const flick=Math.floor(step*10)
    for(let i=0;i<lobeCount;i++){
      const a=-PI/2+i*PI*2/lobeCount
      const ca=cos(a),sa=sin(a)
      for(let s=1;s<=steps;s++){
        const u=s/steps
        const jitter=jag(u*6,flick+i)*.05*radius
        const c=round(midX+(ca*u*.65*radius)-sa*jitter)
        const r=round(midY+(sa*u*.65*ry)+ca*jitter/scale)
        put(c,r,abs(ca)>abs(sa)?'-':'|',7)
      }
    }
  }
  // Expanding floor shockwave ring + electric sparks.
  const ringR=(.22+.88*step)*radius
  const ringY=midY+ry*(lobeCount<=2?.88:0)
  const ringRY=ringR*(lobeCount<=2?.22:1)/scale
  const segs=36
  for(let i=0;i<segs;i++){
    const a=i*PI*2/segs+t*.6
    const c=round(midX+cos(a)*ringR),r=round(ringY+sin(a)*ringRY)
    put(c,r,i%3===0?'*':i%2?'+':'~',glow>.5?7:5)
  }
}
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
// B-1: menu labels take a colour no lobe glyph uses. In high contrast the lobe
// tops go white, so labels go yellow; otherwise pick the candidate farthest
// from the theme's bright tones. Labels sit in a cleared dark band.
const LABEL_HIGH='#ffff00',LABEL_CANDIDATES=['#ffd166','#7ff0ff','#ff9de2','#b8ff6b']
const rgbOf=h=>[1,3,5].map(i=>parseInt(h.slice(i,i+2),16))
function labelColour(tones,contrast){
  if(contrast)return LABEL_HIGH
  const far=c=>Math.min(...tones.slice(3).map(t=>rgbOf(t).reduce((s,v,i)=>s+(v-rgbOf(c)[i])**2,0)))
  return LABEL_CANDIDATES.reduce((a,b)=>far(b)>far(a)?b:a)
}
const LABEL_CSS_PX=12 // [P] smallest label glyph height in CSS pixels before it is drawn larger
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

// BLOB-10: every morph finishes inside 600 ms.
// [P] listen 115 -> 85 ms (review N-1): headroom under the 150 ms interrupt budget.
const duration=m=>m.field==='buds'?305:m===kinds.listen?85:460
// clock: a fixed animation time in ms (REN-14), so the cell buffer can be
// snapshot-tested. Transitions still run on real time and settle.
export async function engine(canvas,settings,done,{clock=null,hold=null,calmIdleMs=5000}={}){
  const mask=await ink()
  const ctx=canvas.getContext('2d',{alpha:false})
  const contact=new Contact(),surface=new MaterialField(),events=[],sample={}
  let layout,sheet,tones,background,history,cells,noise,dither,backdrop
  let mode=kinds.rest,previous=mode,transition=0,last=0,sceneTime=-1
  let key='',sentenceText='',marks=null,started=0,amount=0,filter='',speaking=0
  let activeFPS=60,targetFPS=60,lastDrawMs=0,lastDrawShape=null,lastDrawPhase=0
  let lastActivity=performance.now(),needs=true,raf=0,draws=0
  let selected=null,mediaMode='',pressKey='',inkClock='',clockRows=[],detail=1,slow=0
  let extended=null,disposed=false,wordShape,form,wordInk=[],overlay=[],faceInk=[],pageState='measuring'
  let queued=null,fray=0,lobeCount=0,labels=[],labelSheet=null,labelKey='',labelInk=''
  // Every queued touch event carries the generation its gesture began in;
  // cancel() bumps it, so nothing from an interrupted gesture is ever applied.
  let generation=0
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
  // queue: automatic events wait for a running morph; at most one waits and
  // the newest replaces it. Direct input never queues and clears the queue.
  // onStart runs when the shape actually starts: at once, or when a queued
  // event leaves the queue. A replaced queued event never runs it (SF-3).
  function signal(type,data={},{queue=false,onStart=null}={}){
    const next=type==='custom'?data.shape:kinds[type]
    if(!next)return false
    if(queue&&!settings().reduced&&performance.now()-transition<duration(mode)){queued={type,data,onStart};wake();return 'queued'}
    queued=null
    if(type==='split'){
      if(!Number.isInteger(data.value)||data.value<2||data.value>12)return false
      lobeCount=data.value
    }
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
    if(type==='custom'&&data.shape.points)wordShape=data.shape
    else if(!['listen','materialize'].includes(type))wordShape=undefined
    if(marks&&type!=='materialize'){marks=null;form=null;sentenceText='';wordInk=[];overlay=[]}
    if(type==='menu')filter=data.filter||''
    // BLOB-12 [P]: below confidence 0.5 the edges fray, more as it falls.
    fray=Number.isFinite(data.confidence)?clamp((.5-data.confidence)/.5):0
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
    if(queued&&(reduced||now-transition>=duration(mode))){const q=queued;queued=null;if(signal(q.type,q.data))q.onStart?.()}
    const {mood}=look
    // A shape file's ramp applies on the mixed surface; a chosen ramp wins.
    const ramp=look.ramp==='mixed'?mode.ramp||'mixed':look.ramp
    const material=hold&&page==='hold'?(hold.material||'jelly'):meaning?.active&&page!=='forge'?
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
    const t=reduced?0:hold?hold.time((clock??now)/1000):(clock??now)/1000
    // A fixed clock is a pure function of time: no physics steps, no hysteresis carried between frames.
    const dt=clock===null&&last?max(0,(now-last)/1000):0
    // Reduced motion draws a still: like a fixed clock, it is a pure function
    // of the scene, with no glyph hysteresis carried in from moving frames.
    if(clock!==null||reduced)history.fill(-1)
    const inputs=events.splice(0).filter(e=>e.gen===generation)
    contact.step(dt,inputs,material,reduced)
    hold?.input(inputs)
    // Lean 3D freezes the moving backdrop first (motion-modes.mjs).
    const bgTime=mood==='city'&&!hold?.lean?Math.floor(t*3):0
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
    const phase=reduced?1:clamp((now-transition)/duration(mode))
    const motion=mode.motion,arg=f=>f==='split'?lobeCount:amount
    const step=phase*phase*(3-2*phase)
    const h=headSizes[mode.head]
    if(shape==='timepiece'){
      const d=new Date(),key=d.toTimeString().slice(0,5)
      if(key!==inkClock){inkClock=key;clockRows=simpleClock(d).split('\n')}
    }
    const seed=h?h[1]/h[0]:.54
    const mat=materials[material]
    const body=shape==='blob'&&material!=='jelly'&&surface.prepare(contact,material,t,cols,rows,radius,scale,detail)
    const flowyGenie=shape==='blob'&&!body
    const activeFace=!menu&&!marks?faceForShape(drawShape,{t,calm:!!settings().calm,reduced,speaking,fray,phase}):null
    const faceMask=activeFace&&!mode.face?activeFace.mask:null
    cells.set(background)
    const points=mode.points
    const p=reduced?1:clamp((now-started)/3400)
    const mix=marks?formationMix(p):0
    const activeWord=wordInk
    const minY=menu||mix?0:max(0,Math.floor(midY-radius*1.6/scale))
    const maxY=menu||mix?rows:min(rows,Math.ceil(midY+radius*1.6/scale))
    // Authored 2.5D replays a pose baked from this same pass (orb-hold.mjs).
    const bake=hold?.bake({shape:drawShape,action:mediaMode,material,ramp,mood,contrast,cols,rows,t,
      lobes:lobeCount,fray,portrait:portraits.indexOf(selected),amount,key:pressKey,speaking,live:contact.down||!!marks||menu||phase<1||!!queued||!!activeWord.length})
    const baked=bake&&hold.poses.get(bake)
    if(baked)cells.set(baked)
    for(let row=baked?maxY:minY;row<maxY;row++){
      const y=(row+.5-midY)*scale/radius
      for(let col=0;col<cols;col++){
        const x=(col+.5-midX)/radius
        if(!menu&&!mix&&abs(x)>1.6)continue
        const i=col+row*cols,n=noise[i]
        if(body)surface.sample(i,x,y,sample)
        else if(detail===1||!(col%2)||!col||contact.down||menu){contact.sample(x,y,t,material,sample);if(hold&&material==='jelly'&&!menu)hold.displace(x,y,sample)}
        else sample.x+=1/radius
        const a=sample.x,b=sample.y
        let q
        if(menu)q=buds((col+.5)/cols,(row+.5)/rows,t,ratio,filter,step)
        else if(points)q=0
        else if(shape==='portrait')q=portraitField(selected,a,b+.055*sin(t*1.4))
        else if(shape==='frames')q=formField(mode,a,b,t)
        else{
          q=body?sample.q:flowyGenie?genieFlowField(a,b,t,n,seed):field(shape,a,b,t,n,speaking,arg(shape),seed)
          if(step<1&&previous.field!=='buds'&&!previous.points){
            const prevFlowy=previous.field==='blob'&&!body
            const old=previous.frames?formField(previous,a,b,t):prevFlowy?genieFlowField(a,b,t,n,seed):field(previous.field,a,b,t,n,speaking,arg(previous.field),seed)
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
        if(fray&&q<.62&&(n*7.31+t*.7)%1<fray*.85)q=0
        // Fixed-size dark face band written before the 2.5D pose cache so the ASCII
        // emoticon is always crisp and cache keys never depend on blink/mouth state (M4, T13).
        if(faceMask&&inFaceMask(faceMask,a,b)){
          const dx=(a-faceMask.cx)/faceMask.rx,dy=(b-faceMask.cy)/faceMask.ry
          if(dx*dx+dy*dy<.68){history[i]=-1;continue}
          q*=.28
        }
        if(q<.045){history[i]=-1;continue}
        const light=clamp(Math.pow(q,.88)*(.94+.2*n+sample.density))
        const id=stableGlyph(light*10+dither[i]*.49,n,history[i])
        history[i]=id
        let glyph=id
        if(!id)continue
        const effectiveMotion=flowyGenie?'flow':motion
        if(mode.face&&ramp==='letters')glyph=literal('XMNHK'[Math.floor(n*4.99)])
        else if(ramp==='letters')glyph=extended?.choose('letters',light,n)||literal(letters[min(letters.length-1,Math.floor((light*.85+n*.15)*letters.length))])
        else if(ramp==='symbols')glyph=extended?.choose('symbols',light,n)||literal('.:-=+*#%@'[min(8,Math.floor(light*9))])
        else if(ramp!=='symbols'){
          const band=mat.levels[min(3,Math.floor(light*4))]
          if(activeWord.length&&light>.4)glyph=activeWord[(col+row*7)%activeWord.length]
          else if(extended&&material==='jelly'&&n<.22)glyph=extended.choose(n<.08?'symbols':'letters',light,n*4.5)||id
          else if(light<.25&&n>.28)glyph=edgeId(a,-b)
          else if(material!=='jelly'||n<.46)glyph=literal(band[motionPick(effectiveMotion,band.length,n,t,col,row,a,b)])
          else if(n>.72)glyph=literal('HEXiGENieOS'[Math.floor(n*110)%11])
        }
        if(ramp==='mixed'&&!menu&&!points&&!activeWord.length&&sample.glyph)glyph=literal(sample.glyph)
        // The Genie sheets stay violet; only the face is white.
        cells[i]=item(glyph,mode.face&&!contrast?min(4,Math.floor(light*4.9)):Math.floor(light*7.8))
      }
    }
    // MENU-04: each lobe's label is spelled in glyphs once it has budded. B-1:
    // the label sits in a cleared band (one empty cell on every side, a clear
    // row above and below, then room for focus brackets), is drawn larger when
    // cells are small, and focus is a pair of glyph brackets, not a CSS box.
    labels=[]
    if(menu&&step>.6){
      const cssCh=ch*(canvas.clientHeight||height)/height
      const s=max(1,min(3,Math.ceil(LABEL_CSS_PX/cssCh)))
      for(const [key,x,y] of lobes){
        const label=key.toUpperCase(),w=label.length*s,g=s
        const c0=max(g+s+1,min(cols-w-g-s-1,round(x*cols-w/2))),r0=max(1,min(rows-s-1,round(y*rows-s/2)))
        // PA-SF1: only the focused label clears room for its brackets, so a
        // small grid keeps the lobe's round edge round.
        const focus=settings().focusPlace===key,pad=focus?g+s+1:1,band=[max(0,c0-pad),min(cols-1,c0+w+pad-1)]
        for(let r=max(0,r0-1);r<=min(rows-1,r0+s);r++)
          for(let c=band[0];c<=band[1];c++)cells[c+r*cols]=0
        labels.push({key,label,col:c0,row:r0,scale:s,width:w,gap:g,band,lit:!filter||key.startsWith(filter),focus})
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
    if(bake&&!baked)hold.poses.set(bake,cells)
    if(mood==='violet'&&!reduced&&!settings().calm&&!hold?.lean&&!menu&&!marks)paintVioletChamberAmbient(cells,{cols,rows,midX,midY,radius,scale,t})
    if(flowyGenie&&!reduced&&!settings().calm&&!marks)paintGenieOrbitals(cells,{cols,rows,midX,midY,radius,scale,t})
    if(shape==='split'&&step<.96&&!reduced&&!settings().calm&&!marks)paintSplitLightning(cells,{cols,rows,midX,midY,radius,scale,step,lobeCount,t})
    hold?.paint(cells,{cols,rows,cw,midX,midY,radius,scale,now,reduced,stride:STRIDE,item,literal,textOf:c=>c%STRIDE>=110?extended?.text(c%STRIDE):toText(c%STRIDE)})
    const shift=reduced?null:hold?.shifter({cols,width,midX,midY,radius,scale,now})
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
      const cell=cells[i],id=cell%STRIDE
      let shade=Math.floor(cell/STRIDE)
      if(!cell||id===15)continue
      const x=i%cols,y=Math.floor(i/cols)
      const fly=step<1&&!menu&&cell!==background[i]?sin(step*PI):0
      let dx=round((x+fly*(noise[i]-.5)*9)*cw),dy=round((y+fly*dither[i]*3)*ch)
      if(shift){const o=shift(i,cell!==background[i],shade);dx+=round(o.dx);dy+=round(o.dy);shade=min(7,shade+o.shade)}
      if(id>=110)extended.paint(ctx,id,shade,dx,dy,cw,ch)
      else ctx.drawImage(sheet,id%10*cw,(Math.floor(id/10)+11*shade)*ch,cw,ch,dx,dy,cw,ch)
    }
    if(labels.length){
      // Tinted at the drawn size, so a larger label stays as crisp as a cell.
      const colour=labelColour(tones,contrast),S=labels[0].scale,lw=cw*S,lh=ch*S,stampL=colour+'/'+lw+'/'+lh
      if(stampL!==labelKey){labelSheet=tint(mask,[colour],lw,lh);labelKey=stampL}
      labelInk=colour
      const glyph=(g,c,r)=>{const id=literal(g);ctx.drawImage(labelSheet,id%10*lw,Math.floor(id/10)*lh,lw,lh,c*cw,r*ch,lw,lh)}
      for(const L of labels){
        ctx.globalAlpha=L.lit?1:.5
        for(let j=0;j<L.label.length;j++)glyph(L.label[j],L.col+j*L.scale,L.row)
        if(L.focus){glyph('[',L.col-L.gap-L.scale,L.row);glyph(']',L.col+L.width+L.gap,L.row)}
      }
      ctx.globalAlpha=1
    }
    faceInk=[]
    if(activeFace&&!marks){
      // Canonical horizontal ASCII emoticon (e.g. :), :(, :p, B^{) rendered inside the
      // Genie's cleared face visor and bent smoothly with pointer contact.
      const fx=mode.face?(mode.face.box[0]+mode.face.box[2])*.5*1.18:activeFace.x
      const fy=mode.face?(mode.face.box[1]+mode.face.box[3])*.5*1.18-.03*sin(t*1.4):activeFace.y
      const fontPx=max(9,round((mode.face?.16:.185)*radius*cw))
      ctx.font='bold '+fontPx+'px JetBrains,monospace'
      ctx.textAlign='center';ctx.textBaseline='middle'
      ctx.fillStyle=contrast?'#ffffff':'#fdf6ff';ctx.globalAlpha=step
      const chars=[...activeFace.text]
      const spacing=.092
      chars.forEach((g,idx)=>{
        const mx=fx+(idx-(chars.length-1)/2)*spacing,my=fy
        contact.sample(mx,my,t,material,sample)
        const x=midX+(2*mx-sample.x)*radius,y=midY+(2*my-sample.y)*radius/scale
        ctx.fillText(g,x*cw,y*ch)
        faceInk.push({g,x,y})
      })
      ctx.globalAlpha=1;ctx.textAlign='start'
    }else if(mode.face&&!marks){
      ctx.font='bold '+max(8,.118*radius*cw)+'px JetBrains,monospace'
      ctx.textAlign='center';ctx.textBaseline='middle';ctx.fillStyle=contrast?'#ffffff':'#fdf6ff';ctx.globalAlpha=step
      for(const m of faceMarks(mode.face,t)){
        // The face bends with the body under a finger.
        contact.sample(m.x,m.y,t,material,sample)
        const x=midX+(2*m.x-sample.x)*radius,y=midY+(2*m.y-sample.y)*radius/scale
        ctx.fillText(m.g,x*cw,y*ch);faceInk.push({g:m.g,x,y})
      }
      ctx.globalAlpha=1;ctx.textAlign='start'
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
    // The spatial stage owns this surface until the next navigation signal.
    if(settings().page==='room')return
    const {reduced,calm}=settings()
    const fps=targetFPS=now-lastActivity>30000?15:activeFPS
    if(needs||now-last>=1000/fps-1){
      needs=false
      const tick=performance.now()
      frame(now)
      const spent=lastDrawMs=performance.now()-tick
      slow=spent>1000/fps*.88?min(12,slow+1):max(0,slow-.25)
      if(slow>=6&&clock===null)detail=2
      if(!slow)detail=1
      if(hold?.lean&&clock===null)detail=2
      hold?.frame(spent,now)
    }
    // HV4-09 Calm contract: with calm on and the idle window past, no active
    // transition/word-flight/pointer-down/queued event, stop scheduling raf so
    // zero frames are drawn while idle. Any wake/signal/contact resumes one
    // redraw then returns to stillness.
    const still=calm&&now-lastActivity>=calmIdleMs&&!needs&&!events.length&&!marks&&!queued&&!contact.down&&performance.now()-transition>=duration(mode)
    if(!raf&&!still&&(!reduced||needs||events.length||marks))raf=requestAnimationFrame(loop)
  }
  resize();signal('rest')
  // Startup and taps stay available while the extended page measures the real face.
  inkPage(__GLYPHS__).then(page=>{
    if(disposed)return
    extended=page;pageState=page?'ready':'core'
    if(marks)wordPlan()
    wake(false)
  }).catch(()=>{pageState='core'})
  // SF-G5-3: an event of an interrupted gesture is dropped here, before it
  // is queued or wakes the engine; the drain still filters as a second guard.
  return {signal,words,wake,contact(e,gen=generation){if(gen!==generation)return false;events.push({...e,gen});wake();return true},
    // An interrupted gesture: the contact lets go at once, queued events are
    // dropped, and any event still to come from that gesture is stale.
    // The glyph hysteresis goes too: it would keep glyphs chosen while bent.
    cancel(){generation++;events.length=0;contact.clear();history?.fill(-1);wake()},
    get generation(){return generation},
    get touch(){return {down:contact.down,queued:events.length,generation}},
    get shape(){return mode.id},
    get current(){return mode},
    get stats(){return {cols:layout.cols,rows:layout.rows,draws,lastDrawMs,lastDrawShape,lastDrawPhase,targetFPS,calm:!!settings().calm,idleStill:!raf,shape:mode.id,physicsStride:detail,
      glyphPage:pageState,extended:extended?.size||0,
      labels:labels.map(({key,col,row,scale,width,gap,band,lit,focus})=>({key,col,row,scale,width,gap,band,lit,focus})),labelColour:labels.length?labelInk:null,cw:layout.cw,ch:layout.ch,owners:overlay.length,
      queued:queued?(queued.type==='custom'?queued.data.shape.id:kinds[queued.type].id):null,fray,lobes:mode.field==='split'?lobeCount:0,motion:mode.motion,clock,scene:sceneTime,face:faceInk.map(m=>m.g).join('')||null}},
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
      for(const m of faceInk){const c=Math.floor(m.x),r=Math.floor(m.y);if(c>=0&&c<cols&&r>=0&&r<rows)raw[c+r*cols]=m.g}
      // A label drawn s times larger reads as one word in its top row.
      for(const L of labels){
        const at=L.row*cols+L.col
        for(let c=0;c<L.width;c++)raw[at+c]=''
        raw[at]=L.label+' '.repeat(L.width-L.label.length) // same row width, word left-aligned
        if(L.focus){raw[at-L.gap-L.scale]='[';raw[at+L.width+L.gap]=']'}
      }
      return Array.from({length:rows},(_,y)=>raw.slice(y*cols,(y+1)*cols).join('').trimEnd()).join('\n')
    },
    dispose(){disposed=true;observer.disconnect();cancelAnimationFrame(raf);contact.clear()}}
}
