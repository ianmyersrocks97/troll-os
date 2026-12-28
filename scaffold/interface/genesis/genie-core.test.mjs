// node --test genie-core.test.mjs. Pure: no browser, no network.
import {test} from 'node:test'
import assert from 'node:assert/strict'
import {readFileSync,readdirSync,mkdtempSync,writeFileSync,rmSync} from 'node:fs'
import {join} from 'node:path'
import {tmpdir} from 'node:os'
import {readShapeFile,toFile,createLibrary,readEvent,nextState,createBus,readScript,play,splitAllowed,
  MOTIONS,STATES,TRIGGERS,LOW_CONFIDENCE} from './genie-core.mjs'
import {ringLayout,lobes,buds,split,motionPick,frameField,faceMarks,FIELDS,RING} from './fields.mjs'

const json=path=>JSON.parse(readFileSync(new URL(path,import.meta.url)))
const forms=json('shapes.json')
const recording=id=>readScript(json('recordings/'+id+'.json'))
const twelve=['breathe','perk','shrug','laugh-ripple','node-graph','split-compare','timeline','ring','path','compass','mini-window','mini-playfield']
const now=fn=>{fn();return 0}
const replay=async(bus,script)=>play(script,(e,o)=>bus.emit(e,o),{timer:now,clear:()=>{}}).done

test('check 2: the twelve shapes fire from a recorded event script, with no direct shape call',async()=>{
  const bus=createBus(createLibrary(forms))
  const fired=[]
  bus.on(e=>{if(e.shape)fired.push(e.shape.id);assert.equal(e.origin,'mock')})
  const results=await replay(bus,recording('twelve-shapes'))
  assert.ok(results.every(r=>r.ok),JSON.stringify(results.filter(r=>!r.ok)))
  for(const id of twelve)assert.ok(fired.includes(id),'missing '+id)
  assert.equal(bus.state,'idle')
})

test('check 2: a shape file dropped in a folder loads at run time and fires from its own event',async()=>{
  const dir=mkdtempSync(join(tmpdir(),'hg-shapes-'))
  try{
    writeFileSync(join(dir,'confetti.json'),JSON.stringify({id:'confetti',family:'express',source:'frames',ramp:'symbols',motion:'glitch',
      on:'celebrate',fps:2,frames:[[' .:. ','.:#:.',' .:. '],['  #  ',' #@# ','  #  ']]}))
    writeFileSync(join(dir,'bad.json'),JSON.stringify({id:'Bad Name',family:'express',source:'field',field:'blob',ramp:'mixed',motion:'hash'}))
    const library=createLibrary(forms),bus=createBus(library),fired=[]
    bus.on(e=>e.shape&&fired.push(e.shape.id))
    const refused=await replay(bus,recording('pack-shape'))
    assert.equal(refused[0].ok,false,'Unknown trigger is refused before the file exists')
    const outcome=readdirSync(dir).map(name=>{try{return library.add(JSON.parse(readFileSync(join(dir,name)))).id}catch(e){return 'refused'}})
    assert.deepEqual(outcome.sort(),['confetti','refused'])
    const results=await replay(bus,recording('pack-shape'))
    assert.ok(results.every(r=>r.ok))
    assert.deepEqual(fired,['breathe','confetti','breathe'])
    // Persisted form reloads into a fresh library: a new session, still no rebuild.
    const again=createLibrary(forms,library.added().map(toFile))
    assert.deepEqual(again.trigger('celebrate'),library.trigger('celebrate'))
  }finally{rmSync(dir,{recursive:true})}
})

test('BLOB-08: every built-in and shipped shape is a spec §5 data file',()=>{
  assert.equal(new Set(forms.map(f=>f.on)).size,forms.length)
  for(const raw of [...forms,json('shapes/firebird.json')]){
    const s=readShapeFile(raw)
    for(const key of ['id','family','source','ramp','motion','material','hold'])assert.ok(s[key],raw.id+' '+key)
    assert.deepEqual(readShapeFile(toFile(s)),s)
  }
  for(const id of twelve)assert.ok(forms.some(f=>f.id===id))
  const ok={id:'x',family:'explain',source:'field',field:'graph',ramp:'mixed',motion:'flow'}
  for(const [bad,msg] of [[{...ok,family:'chat'},/family/],[{...ok,motion:'spin'},/motion/],[{...ok,field:'eval'},/field/],
    [{...ok,source:'points',points:[[2,0]]},/coordinates/],[{...ok,source:'frames',frames:[['<script>']]},/Frame rows/],
    [{...ok,on:'Explain'},/trigger/],[{...ok,hold:5},/hold/],[[ok],/one JSON object/]])
    assert.throws(()=>readShapeFile(bad),msg)
  const library=createLibrary(forms)
  assert.throws(()=>library.add({...ok,id:'breathe'}),/built in/)
  assert.throws(()=>library.add({...ok,on:'rest'}),/built-in/)
  assert.throws(()=>library.add({...ok,on:'progress'}),/built-in/)
  const library2=createLibrary(forms,[{...ok,id:'bad id'},ok])
  assert.equal(library2.rejected.length,1)
  assert.equal(library2.added().length,1)
})

test('event contract: real values only, labels cleaned, unknown fields dropped',()=>{
  const known=t=>Object.hasOwn(TRIGGERS,t)
  const e=readEvent({type:'progress',value:.42,label:'Indexing\u0007 photos',position:'overseer',confidence:.9,secret:'x'},known)
  assert.deepEqual({...e},{type:'progress',value:.42,label:'Indexing photos',position:'overseer',confidence:.9})
  for(const bad of [null,[],{type:'eval'},{type:'progress'},{type:'progress',value:1.5},{type:'progress',value:NaN},
    {type:'speaking',value:-1},{type:'idle',confidence:2},{type:'idle',label:'x'.repeat(161)},{type:'idle',position:'Zeus!'},
    {type:'split',value:1},{type:'split',value:2.5}])
    assert.throws(()=>readEvent(bad,known))
  const bus=createBus(createLibrary(forms))
  assert.equal(bus.emit({type:'idle'},'hive').ok,true,'HIVE coordinator source is wired')
  assert.equal(bus.emit({type:'idle'},'untrusted').ok,false,'Untrusted sources remain rejected')
})

test('BLOB-06: ten states with transition rules',()=>{
  assert.deepEqual(STATES,['idle','listening','thinking','speaking','acting','showing','unsure','error','sleeping','waking'])
  for(const s of STATES)for(const t of STATES){
    const to=nextState(s,t)
    if(s==='sleeping')assert.equal(to,['waking','error','sleeping'].includes(t)?t:null)
    else assert.equal(to,t==='waking'?null:t)
  }
  assert.equal(nextState('idle','progress'),'acting')
  assert.equal(nextState('idle','explain'),'showing')
  assert.equal(nextState('idle','progress',LOW_CONFIDENCE-.01),'unsure')
  assert.equal(nextState('idle','progress',LOW_CONFIDENCE),'acting')
})

test('BLOB-06: a sleeping Trollie refuses work until it wakes',async()=>{
  const bus=createBus(createLibrary(forms)),states=[]
  bus.on(e=>states.push(e.state))
  const r=await replay(bus,recording('sleep-rules'))
  assert.deepEqual(r.map(x=>x.ok),[true,false,true,true])
  assert.match(r[1].reason,/sleeping/)
  assert.deepEqual(states,['sleeping','waking','showing'])
})

test('BLOB-11/12: progress values are real and low confidence reads unsure',async()=>{
  const bus=createBus(createLibrary(forms)),seen=[]
  bus.on(e=>seen.push([e.shape.id,e.state,e.value,e.confidence]))
  await replay(bus,recording('low-confidence'))
  assert.deepEqual(seen,[['ring','unsure',.3,.1],['ring','acting',.3,.95]])
})

test('BLOB-15: only the Pantheon tier splits, one lobe per active position, and merges back',async()=>{
  assert.equal(splitAllowed('butler'),false)
  assert.equal(splitAllowed('genie'),false)
  assert.equal(splitAllowed('pantheon'),true)
  for(const tier of ['butler','pantheon']){
    const bus=createBus(createLibrary(forms),{allow:e=>e.type==='split'&&!splitAllowed(tier)?'One body at this tier.':null}),fired=[]
    bus.on(e=>fired.push(e.shape.id))
    const r=await replay(bus,recording('pantheon-split'))
    assert.deepEqual(fired,tier==='pantheon'?['pantheon-split','breathe']:['breathe'])
    assert.equal(r[0].ok,tier==='pantheon')
  }
  // Count separate bodies in the split field.
  const bodies=count=>{
    const N=120,on=(i,j)=>split(i/N*2.4-1.2,j/N*2.4-1.2,0,count)>.3,seen=new Set()
    let parts=0
    for(let i=0;i<N;i++)for(let j=0;j<N;j++){
      if(!on(i,j)||seen.has(i*N+j))continue
      parts++
      const stack=[[i,j]]
      while(stack.length){
        const [a,b]=stack.pop()
        if(a<0||b<0||a>=N||b>=N||seen.has(a*N+b)||!on(a,b))continue
        seen.add(a*N+b);stack.push([a+1,b],[a-1,b],[a,b+1],[a,b-1])
      }
    }
    return parts
  }
  for(const n of [2,3,5,7])assert.equal(bodies(n),n)
})

test('MENU-07: seven lobes per ring, more on a second ring, launch set unchanged',()=>{
  assert.deepEqual(lobes.map(l=>l.slice(0,3).map(v=>typeof v==='number'?+v.toFixed(3):v)),
    [['settings',.5,.185],['messages',.218,.5],['phone',.782,.5],['clock',.5,.815]])
  for(let n=1;n<=RING*2;n++){
    const rings=ringLayout(Array.from({length:n},(_,i)=>'p'+i))
    assert.equal(rings.filter(l=>l[3]===0).length,Math.min(n,RING))
    assert.equal(rings.filter(l=>l[3]===1).length,Math.max(0,n-RING))
    for(const [,x,y] of rings)assert.ok(x>.04&&x<.96&&y>.04&&y<.96)
    for(const a of rings)for(const b of rings)if(a!==b)assert.ok(Math.hypot(a[1]-b[1],a[2]-b[2])>.12,'lobes overlap at '+n)
    // Every lobe is drawn: the field is solid at each lobe centre.
    for(const [key,x,y] of rings)assert.ok(buds(x,y,0,1,'',1,rings)>.3,key+' of '+n)
  }
  assert.throws(()=>ringLayout(Array.from({length:15},(_,i)=>'p'+i)),/two rings/)
})

test('REN-04: the seven City motion modes pick glyphs, and only animated ones change with time',()=>{
  // Same checkout as build.mjs. The list must match City's ORIENT exactly.
  const city=readFileSync(join(process.env.CITY_ROOT||'C:/Repos/hexgenie-city','src/renderer/materials.ts'),'utf8').match(/ORIENT = \[([^\]]+)\]/)[1]
  assert.deepEqual(city.split(',').map(s=>s.trim().replaceAll("'",'')),[...MOTIONS])
  for(const m of MOTIONS){
    let changed=false
    for(let col=0;col<40;col++)for(const t of [0,.37,1.9,4.2]){
      const k=1+col%3,i=motionPick(m,k,(col*.137)%1,t,col,col*3%7,.3,-.4)
      assert.ok(Number.isInteger(i)&&i>=0&&i<k,m)
      if(i!==motionPick(m,k,(col*.137)%1,0,col,col*3%7,.3,-.4))changed=true
    }
    assert.equal(changed,['flow','wind','ripple','pulse','glitch'].includes(m),m)
  }
  assert.ok(FIELDS.includes('split'))
})

test('frames source samples its rows and steps frames at its fps',()=>{
  const s=readShapeFile({id:'f',family:'express',source:'frames',ramp:'mixed',motion:'hash',fps:2,frames:[['@ ',' .'],['  ','  ']]})
  assert.equal(frameField(s,-.5,-.5,0),1)
  assert.equal(frameField(s,.5,-.5,0),0)
  assert.equal(frameField(s,.5,.5,0),1/9)
  assert.equal(frameField(s,-.5,-.5,.6),0)
  assert.equal(frameField(s,2,2,0),0)
})

test('SF-1: a prototype key never becomes a state or a trigger',()=>{
  assert.equal(nextState('idle','constructor'),'showing')
  assert.ok(STATES.includes(nextState('idle','toString')))
  const lib=createLibrary(forms)
  assert.throws(()=>lib.add({id:'proto',family:'express',source:'field',field:'blob',ramp:'mixed',motion:'pulse',on:'constructor'}),/cannot be "constructor"/)
  const bus=createBus(lib)
  assert.equal(bus.emit({type:'constructor'},'device').ok,false)
  assert.equal(bus.state,'idle')
})

test('SF-4: the bus resets to idle',()=>{
  const bus=createBus(createLibrary(forms))
  assert.equal(bus.emit({type:'sleeping'},'mock').ok,true)
  assert.equal(bus.emit({type:'explain'},'device').ok,false)
  bus.reset()
  assert.equal(bus.state,'idle')
  assert.equal(bus.emit({type:'explain'},'device').ok,true)
})

test('the forty Trollie sheet forms load, keep their ASCII faces, and never shadow a built-in trigger',()=>{
  const sheet=json('genie-forms.json').map(readShapeFile),lib=createLibrary(forms)
  assert.equal(sheet.length,40)
  assert.equal(new Set(sheet.map(s=>s.id)).size,40)
  for(const s of sheet){
    assert.ok(!lib.trigger(s.on)&&!STATES.includes(s.on),s.on)
    assert.deepEqual(readShapeFile(toFile(s)),s)
    const marks=faceMarks(s.face)
    assert.equal(marks.map(m=>m.g).join(''),s.face.rows.join('').replaceAll(' ',''),s.id)
    for(const m of marks)assert.ok(Math.abs(m.x)<1&&Math.abs(m.y)<1,s.id)
    const ink=s.frames[0].join('').replaceAll(' ','').length
    assert.ok(ink>250,s.id+' has a body')
  }
  const joy=toFile(sheet[0])
  assert.throws(()=>readShapeFile({...joy,face:{rows:['<img onerror>'],box:[0,0,1,1]}}),/Face/)
  assert.throws(()=>readShapeFile({...joy,face:{rows:['^ ^'],box:[1,0,0,1]}}),/box/)
})
