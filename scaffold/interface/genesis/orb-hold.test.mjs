// Stage 1A pure tests: no DOM, no network, no model. Run: node --test orb-hold.test.mjs
// Set HG_UPDATE_SNAPSHOTS=1 once to rewrite snapshots/hold-crop-frame.txt.
import {test} from 'node:test'
import assert from 'node:assert/strict'
import {createHash} from 'node:crypto'
import {readFileSync,writeFileSync} from 'node:fs'
import {HOLD} from './hold-settings.mjs'
import {createSkin,boardConstants} from './touch-skin.mjs'
import {createLivingWindow,ease} from './living-window.mjs'
import {MODES,shifter,createPoseCache,poseIndex,poseKey,createGovernor} from './motion-modes.mjs'
import {createArc,cropFrame,frameShares,frameCells,planTool,paintTool} from './trail-tool.mjs'
import {createCards} from './card-springs.mjs'
import {readHoldPrefs,createHold} from './orb-hold.mjs'

const here=new URL('.',import.meta.url)
const sha=b=>createHash('sha256').update(b).digest('hex')

test('Vendored owner files match the hashes recorded in NOTICE.md',()=>{
  const notice=readFileSync(new URL('vendor/coach-portal/NOTICE.md',here),'utf8')
  const rows=[...notice.matchAll(/^\| `([\w.-]+\.mjs)`[^\n]*?`([0-9a-f]{64})`/gm)]
  assert.equal(rows.length,11)
  for(const [,name,hash] of rows)assert.equal(sha(readFileSync(new URL('vendor/coach-portal/'+name,here))),hash,name)
  assert.match(readFileSync(new URL('vendor/coach-portal/portal-board-jelly.mjs',here),'utf8'),/AGPL-3\.0-or-later/)
})

test('The jelly constants are read from the owner board shader, not restated',()=>{
  assert.deepEqual({...boardConstants()},{dentRad:1.4,dentAmt:2.6,maxAge:2,decay:1.7,spread:1.8,k:12,w:10.5,slosh:.5})
  assert.throws(()=>boardConstants({vertexDecls:'void main(){}'}),/Board shader changed/)
})

// The board stamps ripples with performance.now(), so the skin runs on it too.
function clockSkin(opts={}){
  const calls=[]
  const skin=createSkin({vibrate:ms=>{calls.push(ms);return true},...opts})
  return {skin,calls,tick:()=>skin.step(performance.now())}
}

test('Gate: touch works with every model unloaded and applies at once',async()=>{
  const realFetch=globalThis.fetch
  globalThis.fetch=()=>{throw Error('network used')}
  try{
    const {skin,tick}=clockSkin()
    await skin.ready()
    tick()
    skin.input([{type:'down',x:.2,y:-.1}])
    // Same call, no frame and no tilt step in between: the dent is already there.
    const f=skin.field(.2,-.1)
    assert.ok(f.dz<-.05,'dent under the finger '+f.dz)
    assert.equal(skin.stats.down,true)
    tick()
    assert.ok(skin.stats.ripples>=1,'board spawned a press ripple')
    skin.input([{type:'move',x:.6,y:-.1}]);tick()
    const sample={x:.4,y:-.1,density:0}
    skin.displace(.4,-.1,sample)
    assert.ok(sample.x!==.4||sample.density!==0,'glyph lookup moved by the jelly field')
    assert.ok(skin.trail().length>=2,'the board keeps its own lit trail')
  }finally{globalThis.fetch=realFetch}
})

test('One haptic tick lands on snap-back, never on cancel, never twice',async()=>{
  const {skin,calls,tick}=clockSkin()
  await skin.ready()
  skin.input([{type:'down',x:0,y:0},{type:'move',x:.5,y:0},{type:'up',vx:2}]);tick()
  assert.deepEqual(calls,[HOLD.haptic.tickMs])
  skin.input([{type:'up'}]);tick()
  skin.input([{type:'down',x:0,y:0},{type:'cancel'}]);tick()
  assert.deepEqual(calls,[HOLD.haptic.tickMs])
  skin.haptic=false
  skin.input([{type:'down',x:0,y:0},{type:'up'}])
  assert.deepEqual(calls,[HOLD.haptic.tickMs])
  const silent=createSkin({vibrate:undefined})
  await silent.ready()
  assert.doesNotThrow(()=>silent.input([{type:'down',x:0,y:0},{type:'up'}]))
  assert.equal(silent.stats.snaps,1);assert.equal(silent.stats.vibrations,0)
})

function fakeView(){
  const on=new Map(),orient=new Map()
  const add=m=>(type,fn)=>{(m.get(type)??m.set(type,new Set()).get(type)).add(fn)}
  const del=m=>(type,fn)=>m.get(type)?.delete(fn)
  let now=0
  const doc={hidden:false,addEventListener:add(on),removeEventListener:del(on)}
  const view={document:doc,innerWidth:1000,innerHeight:800,performance:{now:()=>now},
    screen:{orientation:{angle:0,addEventListener:add(orient),removeEventListener:del(orient)}},
    addEventListener:add(on),removeEventListener:del(on)}
  const fire=(m,type,e)=>{for(const fn of m.get(type)??[])fn(e)}
  return {view,doc,
    tilt:(beta,gamma,alpha=0)=>fire(on,'deviceorientation',{beta,gamma,alpha,timeStamp:now}),
    pointer:(x,y)=>fire(on,'pointermove',{clientX:x,clientY:y,pointerType:'mouse'}),
    rotate:()=>fire(orient,'change',{}),
    visibility:hidden=>{doc.hidden=hidden;fire(on,'visibilitychange',{})},
    advance:ms=>{now+=ms},
    count:type=>on.get(type)?.size??0}
}

test('Living window: neutral pose at entry, pitch and roll only, tremor ignored, eased travel',()=>{
  const f=fakeView(),w=createLivingWindow({view:f.view,doc:f.doc})
  w.attach()
  f.tilt(40,0)                       // entry pose, however the phone is held
  assert.deepEqual(w.target,{x:0,y:0})
  f.tilt(40,.3)                      // under the 0.4° tremor band
  assert.deepEqual(w.target,{x:0,y:0})
  f.tilt(40,0,90)                    // yaw only: ignored
  assert.deepEqual(w.target,{x:0,y:0})
  f.tilt(40,HOLD.tilt.maxDeg+8)      // past full travel: clamped
  assert.equal(Math.abs(w.target.x),1)
  f.tilt(40,HOLD.tilt.maxDeg/2)
  assert.ok(Math.abs(w.target.x)>0&&Math.abs(w.target.x)<.5,'eased: half the tilt gives less than half the travel')
  assert.equal(ease(.5),.5);assert.ok(ease(.25)<.25)
  f.tilt(40+HOLD.tilt.maxDeg,0)
  assert.ok(Math.abs(w.target.y)>.9,'pitch drives y')
})

test('Living window: about 70 ms of frame-time-aware smoothing, recentring, pausing when hidden',()=>{
  const f=fakeView(),w=createLivingWindow({view:f.view,doc:f.doc})
  w.attach();w.step(0)
  w.lean(1,0)
  w.step(HOLD.tilt.smoothMs)
  assert.ok(Math.abs(w.x-(1-Math.exp(-1)))<1e-9,'one time constant reaches 63%')
  // The same span in two frames lands at the same place: frame-time aware.
  const g=createLivingWindow({view:fakeView().view});g.attach();g.step(0);g.lean(1,0);g.step(35);g.step(70)
  assert.ok(Math.abs(g.x-w.x)<1e-9)
  f.rotate();assert.deepEqual(w.target,{x:0,y:0});assert.equal(w.recentres,1)
  w.lean(.5,.5);f.visibility(true)
  assert.equal(w.running,false);assert.equal(f.count('deviceorientation'),0,'no sensor work while hidden')
  assert.equal(w.step(500),false)
  f.visibility(false)
  assert.equal(w.running,true);assert.deepEqual(w.target,{x:0,y:0});assert.equal(w.recentres,2)
  w.lean(1,1);w.recentre();assert.deepEqual(w.target,{x:0,y:0})
  // A card drag freezes the pointer view; an explicit lean (keys, switch) still works (PB-SF10).
  w.freeze(true);f.pointer(1000,0);assert.deepEqual(w.target,{x:0,y:0},'pointer frozen while a card drags')
  w.lean(1,0);assert.deepEqual(w.target,{x:1,y:0},'a lean button is never blocked by the freeze');w.freeze(false)
  // Detached (other page, reduced motion, still): no listeners and the view at rest (PB-B2).
  w.detach();assert.equal(f.count('pointermove'),0);assert.equal(f.count('deviceorientation'),0);assert.deepEqual(w.target,{x:0,y:0})
  assert.equal(w.x,0);w.lean(1,1);assert.deepEqual(w.target,{x:0,y:0},'a detached window ignores leans')
})

test('Living window: desktop pointer fallback, yielding to a live sensor',()=>{
  const f=fakeView(),w=createLivingWindow({view:f.view,doc:f.doc})
  w.attach()
  f.pointer(1000,0)
  assert.deepEqual(w.target,{x:1,y:1});assert.equal(w.source,'pointer')
  f.tilt(30,0);f.advance(200);f.pointer(0,800)
  assert.equal(w.source,'sensor','pointer ignored while the sensor is live')
  f.advance(1200);f.pointer(500,400)
  assert.equal(w.source,'pointer');assert.deepEqual(w.target,{x:0,y:0})
})

const L={cols:160,rows:60,width:1080,midX:80,midY:30,radius:44,scale:2}
test('Full 3D moves the foremost glyphs 0.6% of width, the rim least, the backdrop opposite',()=>{
  const s=shifter('full3d',{x:1,y:0},L)
  const centre=L.midX+L.midY*L.cols,rim=L.midX+43+L.midY*L.cols
  assert.ok(Math.abs(s(centre,true,4).dx-HOLD.tilt.shift*L.width)<.1)
  assert.ok(s(rim,true,4).dx<1)
  assert.ok(s(0,false,1).dx<0)
  assert.equal(s(rim-1,true,4).shade+s(L.midX-43+L.midY*L.cols,true,4).shade,1,'rim light on one side only')
  assert.equal(shifter('still',{x:1,y:1},L),null)
  assert.equal(shifter('full3d',{x:0,y:0},L),null)
})

test('Authored 2.5D layers move +6, +2 and -2 px at full tilt on a 1080-wide canvas',()=>{
  const s=shifter('authored25d',{x:1,y:-1},L)
  assert.deepEqual([s(5,true,7).dx,s(5,true,3).dx,s(5,false,3).dx],[6,2,-2])
  assert.equal(s(5,true,7).dy,-6)
  assert.equal(shifter('authored25d',{x:1,y:0},{...L,width:540})(5,true,7).dx,3)
})

test('Baked 2.5D poses: 10 per second in a 24-pose cycle, cached by character and action',()=>{
  assert.deepEqual([0,.09,.1,2.39,2.4].map(t=>poseIndex(t)),[0,0,1,23,0])
  const c=createPoseCache(2),base={character:'breathe',action:'rest',material:'jelly',ramp:'mixed',mood:'violet',contrast:false,cols:3,rows:1}
  const k=pose=>poseKey({...base,pose})
  assert.notEqual(poseKey({...base,pose:1}),poseKey({...base,action:'speak',pose:1}))
  const cells=Uint16Array.of(1,2,3)
  c.set(k(0),cells);cells[0]=9
  assert.deepEqual([...c.get(k(0))],[1,2,3],'a pose is a copy')
  c.set(k(1),cells);c.get(k(0));c.set(k(2),cells)
  assert.equal(c.get(k(1)),undefined,'least recently used dropped');assert.ok(c.get(k(0)))
  assert.deepEqual(c.stats,{poses:2,hits:3,bakes:3})
})

test('Governor steps down under sustained pressure, never to still, and recovers to the chosen mode',()=>{
  const g=createGovernor({chosen:'full3d'}),slow=40,fast=4
  let t=0
  const run=(ms,span)=>{for(const end=t+span;t<end;t+=16)g.frame(ms,t)}
  run(fast,3000);assert.equal(g.active,'full3d')
  run(slow,1000);assert.equal(g.active,'full3d','a short burst does not step down')
  run(slow,1000);assert.equal(g.active,'lean3d')
  run(slow,4000);assert.equal(g.active,'authored25d')
  run(slow,8000);assert.equal(g.active,'authored25d','automatic steps stop above still')
  run(fast,12000);assert.equal(g.active,'full3d')
  g.choose('lean3d');run(fast,8000);assert.equal(g.active,'lean3d','the choice is the ceiling')
  g.choose('still');run(slow,4000);assert.equal(g.active,'still')
  assert.throws(()=>g.choose('fast'))
  assert.deepEqual(MODES,['full3d','lean3d','authored25d','still'])
})

// A deterministic orb of letters for cell-buffer tests.
const STRIDE=200,item=(g,s)=>g+STRIDE*s,literal=g=>g.charCodeAt(0)-17,textOf=c=>String.fromCharCode(c%STRIDE+17)
function orbCells(T){
  const cells=new Uint16Array(T.cols*T.rows),word='HEXGENIEOS'
  for(let r=0;r<T.rows;r++)for(let c=0;c<T.cols;c++){
    const x=(c+.5-T.midX)/T.radius,y=(r+.5-T.midY)*T.scale/T.radius
    if(x*x+y*y<1)cells[c+r*T.cols]=item(literal(word[(c+r*3)%word.length]),4)
  }
  return cells
}
const text=(cells,T)=>Array.from({length:T.rows},(_,r)=>Array.from(cells.slice(r*T.cols,(r+1)*T.cols),c=>c?textOf(c):' ').join('').trimEnd()).join('\n')

test('Trail tool: a tap makes no tool; the frame keeps a minimum size and stays on stage',()=>{
  assert.equal(cropFrame([[0,0]]),null)
  const f=cropFrame([[0,0],[.01,0],[.02,.01]])
  assert.ok(f.x1-f.x0>=HOLD.trail.minSize-1e-9&&f.y1-f.y0>=HOLD.trail.minSize-1e-9)
  const edge=cropFrame([[1.2,1.2],[1.5,1.25],[1.6,1.5]])
  assert.ok(edge.x1<=1.3&&edge.y1<=1.3)
  assert.deepEqual({...frameShares({x0:-1,y0:-1,x1:0,y1:1})},{left:0,top:0,width:.5,height:1})
  const a=createArc();a.add(0,0);a.add(.001,0);a.add(.5,0);a.add(NaN,0)
  assert.equal(a.points.length,2)
})

test('Snapshot: a traced arc pulls orb letters out and reassembles them as a crop frame',()=>{
  const T={cols:64,rows:24,midX:32,midY:12,radius:20,scale:2}
  const cells=orbCells(T),before=text(cells,T)
  const arc=[[-.6,-.5],[-.3,-.35],[0,-.1],[.3,.2],[.55,.45]]
  const tool=planTool(arc,cells,T,{textOf,item,literal,stride:STRIDE})
  assert.ok(tool.sources.length>=8,'letters taken from the orb')
  // The orb supplies the letters: what flies is exactly what was pulled.
  assert.deepEqual(tool.flights.map(f=>f.v).sort(),tool.sources.map(s=>s.v).sort())
  // The word engine lands every letter on or beside the frame edge.
  const edge=new Set(frameCells(tool.frame,T).map(([c,r])=>c+','+r))
  for(const f of tool.flights){
    const near=[-3,-2,-1,0,1,2,3].some(dc=>[-2,-1,0,1,2].some(dr=>edge.has((f.to[0]+dc)+','+(f.to[1]+dr))))
    assert.ok(near,'landing '+f.to+' is beside the frame')
  }
  // Pulled cells leave the orb at once: early in the flight most sources are empty.
  const mid=cells.slice();paintTool(tool,mid,.25)
  assert.ok(tool.sources.filter(s=>mid[s.i]===0).length>tool.sources.length/2,'sources emptied early')
  const done=cells.slice();paintTool(tool,done,1)
  const snap=text(done,T)
  const file=new URL('snapshots/hold-crop-frame.txt',here)
  if(process.env.HG_UPDATE_SNAPSHOTS)writeFileSync(file,snap+'\n')
  assert.equal(snap+'\n',readFileSync(file,'utf8'))
  assert.notEqual(snap,before)
  assert.equal(text(cells,T),before,'painting never edits the source buffer')
})

test('Connected surface: neighbours yield less with distance and spring home from their own velocity',()=>{
  const c=createCards(5)
  c.pull(2,60,0,900,0)
  for(let i=0;i<40;i++)c.step(1/60)
  const off=[0,1,2,3,4].map(i=>c.offset(i).x)
  assert.equal(off[2],60)
  assert.ok(off[1]>off[0]&&off[3]>off[4]&&off[1]>0&&off[0]>0,'yield falls off: '+off.map(v=>v.toFixed(1)))
  assert.ok(Math.abs(off[1]-off[3])<1e-9,'symmetric')
  c.release()
  const v=c.offset(2).vx
  c.step(1/240)
  assert.ok(c.offset(2).x>60,'the released card first carries on with its own velocity '+v)
  let n=0;while(c.step(1/60)&&n<600)n++
  assert.ok(n<600,'settles');assert.deepEqual([0,1,2,3,4].map(i=>c.offset(i).x),[0,0,0,0,0])
  const s=createCards(3);s.still=true;s.pull(0,30,0);assert.ok(s.offset(1).x>0);s.release();assert.equal(s.offset(0).x,0)
  assert.throws(()=>createCards(0))
})

test('Hold settings are validated; every tuning value is labelled proposed',()=>{
  assert.equal(HOLD.status,'proposed')
  assert.deepEqual(readHoldPrefs(JSON.stringify({mode:'lean3d',reading:'plain',target:'large',haptic:false,shift:.003})),
    {mode:'lean3d',reading:'plain',target:'large',haptic:false,shift:.003})
  for(const bad of [{mode:'fast'},{mode:'still',reading:'x',target:'large',haptic:true,shift:.006},{mode:'still',reading:'plain',target:'large',haptic:true,shift:.5}])
    assert.throws(()=>readHoldPrefs(JSON.stringify(bad)))
  assert.deepEqual([HOLD.tilt.deadDeg,HOLD.tilt.maxDeg,HOLD.tilt.smoothMs,HOLD.tilt.shift,HOLD.layers.front,HOLD.layers.middle,HOLD.layers.dust],[.4,11,70,.006,6,2,-2])
})

// ---- Gate 3 fixes (stage1a-gate2 review). Each fails on the gate-2 code. ----
test('PB-SF5: prototype names are not touch providers',()=>{
  for(const provider of ['constructor','toString','__proto__','hasOwnProperty'])
    assert.throws(()=>createSkin({provider}),/Unknown touch provider/,provider)
})

test('PB-B3: a switch or Enter tug moves the neighbours too, and every card springs home',()=>{
  const c=createCards(5)
  c.tug(2,36,0)
  assert.equal(c.held,-1)
  const off=[0,1,2,3,4].map(i=>c.offset(i).x)
  assert.ok(off[1]>5&&off[3]>5&&off[0]>1&&off[4]>1,'neighbours yield at once: '+off.map(v=>v.toFixed(1)))
  c.step(1/60);assert.ok(c.offset(1).x>0,'still displaced on the next frame')
  let n=0;while(c.step(1/60)&&n<600)n++
  assert.ok(n<600,'the loop ends');assert.deepEqual([0,1,2,3,4].map(i=>c.offset(i).x),[0,0,0,0,0])
  c.pull(0,18,0);c.reset();assert.equal(c.held,-1);assert.equal(c.step(1/60),false,'reset leaves nothing running')
})

test('PB-B2: under reduced motion cards never spring; they snap and the loop stops',()=>{
  const c=createCards(5);c.still=true
  c.pull(2,60,0,900,0);assert.ok(c.offset(1).x>0,'the pulled pose shows at once')
  assert.equal(c.step(1/60),false,'no running loop while held')
  c.release();assert.equal(c.step(1/60),false);assert.deepEqual([0,1,2,3,4].map(i=>c.offset(i).x),[0,0,0,0,0])
  const m=createCards(3);m.pull(1,40,0,500,0);m.release();m.still=true
  assert.equal(m.step(1/60),false,'switching to reduced mid-spring stops it');assert.equal(m.offset(1).x,0)
  m.tug(1,36,0);assert.equal(m.offset(0).x,0,'a tug is not animated under reduced motion')
})

const T3={cols:64,rows:24,midX:32,midY:12,radius:20,scale:2}
const ARC=[[-.6,-.5],[-.3,-.35],[0,-.1],[.3,.2],[.55,.45]]
test('PB-SF1: the crop edge and landed letters draw at full light inside a cleared band',()=>{
  const cells=orbCells(T3),tool=planTool(ARC,cells,T3,{textOf,item,literal,stride:STRIDE})
  const done=cells.slice();paintTool(tool,done,1)
  for(const [c,r] of tool.edge)assert.equal(Math.floor(done[c+r*T3.cols]/STRIDE),7,'edge '+c+','+r)
  for(const i of tool.band)assert.equal(done[i],0,'band cell '+i+' cleared')
  assert.ok(tool.band.length>tool.edge.length,'a band on both sides')
  // Letters are spread round the whole edge, not bunched on one row.
  const rows=new Set(tool.flights.map(f=>f.to[1])),colsSeen=new Set(tool.flights.map(f=>f.to[0]))
  assert.ok(rows.size>=4&&colsSeen.size>=4,'spread: '+rows.size+' rows, '+colsSeen.size+' columns')
  const edge=new Set(tool.edge.map(([c,r])=>c+','+r))
  for(const f of tool.flights)assert.ok(edge.has(f.to.join(',')),'lands on the edge')
})

test('PB-SF2: extended glyphs (letters and symbols ramps) are pulled too',()=>{
  const cells=orbCells(T3),wide=c=>c%STRIDE>=110?'█':textOf(c)
  for(let i=0;i<cells.length;i++)if(cells[i])cells[i]=item(120,4)
  const tool=planTool(ARC,cells,T3,{textOf:wide,item,literal,stride:STRIDE})
  assert.ok(tool.sources.length>=8,'extended glyphs taken: '+tool.sources.length)
  assert.equal(tool.flights.length,tool.sources.length)
  assert.equal(Math.floor(tool.flights[0].land/STRIDE),7);assert.equal(tool.flights[0].land%STRIDE,120)
  // Blank or space glyphs never fly; a long pull stays within the word engine's 480 limit.
  const blank=planTool(ARC,cells,T3,{textOf:()=>' ',item,literal,stride:STRIDE});assert.equal(blank.sources.length,0)
  const pair=planTool(ARC,cells,T3,{textOf:()=>'𝔸',item,literal,stride:STRIDE});assert.ok(pair.text.length<=480)
})

test('PB-B1: a tool planned on one grid never paints a buffer of another size',()=>{
  const cells=orbCells(T3),tool=planTool(ARC,cells,T3,{textOf,item,literal,stride:STRIDE})
  const other=new Uint16Array(80*30).fill(7),copy=other.slice()
  assert.equal(paintTool(tool,other,1,80,30),false)
  assert.deepEqual(other,copy,'nothing written')
  assert.equal(paintTool(tool,cells.slice(),1,T3.cols,T3.rows),true)
})

test('PB-SF7: the pose key changes with everything that changes the orb pass',()=>{
  const base={character:'breathe',action:'rest',material:'jelly',ramp:'mixed',mood:'violet',contrast:false,cols:80,rows:54,pose:3}
  const k=poseKey(base)
  for(const [field,v] of [['lobes',4],['fray',.4],['portrait',2],['amount',.5],['key','5'],['speaking',.7]])
    assert.notEqual(poseKey({...base,[field]:v}),k,field)
})

// A DOM just big enough for createHold().bind(); the hold page is driven by a fake api.
function fakeHold(page){
  const node=()=>({style:{},dataset:{},setAttribute(){},append(){},addEventListener(){},dispatchEvent(){}})
  globalThis.document??={createElement:node,getElementById:()=>null}
  const f=fakeView();f.doc.body=node();f.doc.documentElement={dataset:{}};f.doc.querySelectorAll=()=>[]
  let calls=0
  const skin={haptic:true,unit:0,step(){calls++},live:()=>false,trailLive:()=>false,trailCount:()=>0,eachTrail(){calls++},
    trail(){calls++;return []},input(){calls++},reset(){},get down(){return false},get pending(){return 0},get stats(){calls++;return {}}}
  const hold=createHold({doc:f.doc,view:f.view,skin})
  const queue=[]
  const engine={generation:0,wake(){},contact(e,gen=engine.generation){queue.push({...e,gen})},cancel(){engine.generation++;queue.length=0},
    get touch(){return {down:false,queued:queue.length,generation:engine.generation}}}
  const api={state:{page,reduced:false},engine,heart:null}
  hold.bind(api)
  return {hold,api,f,queue,calls:()=>calls}
}
const CTX={cols:40,rows:20,cw:9,midX:20,midY:10,radius:8,scale:2,now:0,reduced:false,stride:STRIDE,item,literal,textOf}
test('PB-SF6 + PB-SF3: no per-frame skin allocation; other pages never touch the skin',()=>{
  const home=fakeHold('')
  for(let i=0;i<5;i++){home.hold.hooks.time(1);home.hold.hooks.input([{type:'down',x:0,y:0}]);home.hold.hooks.paint(new Uint16Array(800),CTX)}
  assert.equal(home.calls(),0,'Home: no skin step, input (so no vibrate) or trail')
  const page=fakeHold('hold'),cells=new Uint16Array(800)
  for(let i=0;i<5;i++)page.hold.hooks.paint(cells,CTX)
  assert.equal(page.calls(),0,'hold page, idle: no trail() copies or stats snapshots per frame')
  page.hold.hooks.input([{type:'down',x:0,y:0}])
  assert.equal(page.calls(),1,'on the hold page the skin does get the touch')
})

test('PB-B2: the living window listens only on the hold page with motion on',()=>{
  const {hold,api,f}=fakeHold('hold')
  assert.equal(f.count('pointermove'),1,'attached on the hold page')
  api.state.reduced=true;hold.sync();assert.equal(f.count('pointermove'),0,'reduced: detached')
  api.state.reduced=false;hold.sync();assert.equal(f.count('pointermove'),1)
  api.state.page='';hold.sync();assert.equal(f.count('pointermove'),0,'other page: detached')
  assert.equal(f.count('deviceorientation'),0)
})

test('SF-G3-2: under reduced motion frame times never step the governor or rewrite the motion line',()=>{
  const {hold,api}=fakeHold('hold')
  const start=hold.stats.active
  api.state.reduced=true;hold.sync()
  for(let t=0;t<12000;t+=16)hold.hooks.frame(40,t)
  assert.equal(hold.stats.active,start,'no step while calm');assert.equal(hold.stats.steps,0)
  api.state.reduced=false;hold.sync()
  for(let t=12000;t<16000;t+=16)hold.hooks.frame(40,t)
  assert.notEqual(hold.stats.active,start,'with motion on, the same pressure does step down')
})

test('G4-B1: rest() reaches the engine: the contact is cancelled, the queue dropped, and later events of that gesture are stale',()=>{
  const {hold,api,f,queue}=fakeHold('hold')
  hold.pointer({type:'down',x:0,y:0},api.engine.generation)
  hold.pointer({type:'move',x:.3,y:0},api.engine.generation)
  assert.equal(queue.length,2)
  const gen=api.engine.generation
  f.visibility(true)
  assert.equal(api.engine.generation,gen+1,'the generation moved on');assert.equal(queue.length,0,'queued events dropped')
  assert.equal(hold.stats.owner,'idle')
  hold.pointer({type:'move',x:.5,y:0},gen);hold.pointer({type:'up'},gen)
  assert.equal(queue.length,0,'the interrupted pointer no longer reaches the engine')
})

test('G4-B2: one owner: a pointer down cancels a pending tap, whose timer then never fires',async()=>{
  const {hold,api,queue}=fakeHold('hold')
  hold.tap()
  assert.equal(hold.stats.owner,'tap');assert.equal(hold.stats.transient.tapTimer,true)
  hold.pointer({type:'down',x:.2,y:0},api.engine.generation)
  assert.deepEqual(queue.map(e=>e.type),['down','cancel','down'],'the tap is cancelled before the pointer takes over')
  assert.equal(hold.stats.owner,'pointer');assert.equal(hold.stats.transient.tapTimer,false)
  await new Promise(r=>setTimeout(r,300))
  assert.deepEqual(queue.map(e=>e.type),['down','cancel','down'],'no tap up arrives during the drag')
  hold.pointer({type:'up'},api.engine.generation)
  assert.equal(hold.stats.owner,'idle')
})

test('SF-G4-1: the governor steps only on Hold, the lower motion line follows it, and other pages get the chosen mode back',()=>{
  const {hold,api,f}=fakeHold('')
  const line={textContent:''};f.doc.querySelectorAll=()=>[line]
  for(let t=0;t<12000;t+=16)hold.hooks.frame(40,t)
  assert.equal(hold.stats.active,'full3d','no step on Home');assert.equal(hold.stats.steps,0)
  api.state.page='hold';hold.sync()
  for(let t=12000;t<16000;t+=16)hold.hooks.frame(40,t)
  assert.notEqual(hold.stats.active,'full3d','steps down on Hold')
  assert.equal(line.textContent,'Motion: '+{lean3d:'Lean 3D',authored25d:'Authored 2.5D'}[hold.stats.active]+'.','.hold-motion-now follows the step')
  api.state.page='';hold.sync()
  assert.equal(hold.stats.active,'full3d','leaving Hold restores the chosen mode')
})

test('SF-G4-2: hiding the tab off Hold resets nothing',()=>{
  const {hold,f}=fakeHold('')
  f.visibility(true);f.visibility(false)
  assert.equal(hold.stats.resets.hidden,undefined)
})
