// Stage 1B pure tests: no DOM, no network, no model. Run: node --test photo-task.test.mjs
// Photo bytes are the real fixtures in fixtures/photos (written by Pillow,
// see make-fixtures.py); hostile files are built here byte by byte.
import {test} from 'node:test'
import assert from 'node:assert/strict'
import {readFileSync} from 'node:fs'
import {sniff,inspect,readParams,defaultParams,plan,safeBase,outName,zip,crc32} from './photo-ops.mjs'
import {createRecord,addEvent,setParams,setMode,keepVersion,restoreVersion,readRecord,toLines,revoke,authorize,MODES} from './task-record.mjs'
import {memoryStore,openStore,DELETE} from './task-store.mjs'
import {createRunner,inKey,outKey} from './task-batch.mjs'
import {rubMask,frameLayout} from './photo-view.mjs'
import {readTool,describeParams,teachAsk,storageWords,liveControlAction} from './photo-task.mjs'
import {PHOTO} from './photo-settings.mjs'

const fx=name=>new Uint8Array(readFileSync(new URL('fixtures/photos/'+name,import.meta.url)))
const enc=s=>new TextEncoder().encode(s)

test('Type is read from content, not from the name: SVG, HTML, GIF, HEIC and text are refused',()=>{
  assert.equal(sniff(fx('orient1.jpg')).type,'jpeg')
  assert.equal(sniff(fx('plain-300x200.png')).type,'png')
  assert.equal(sniff(fx('plain-320x240.webp')).type,'webp')
  assert.match(sniff(enc('<svg xmlns="http://www.w3.org/2000/svg"><script>alert(1)</script></svg>')).refused,/SVG/)
  assert.match(sniff(enc('\ufeff  \n<!doctype html><img src=x onerror=alert(1)>')).refused,/SVG and web pages/)
  assert.match(sniff(enc('GIF89a....')).refused,/GIF/)
  assert.match(sniff(new Uint8Array([0,0,0,24,0x66,0x74,0x79,0x70,0x68,0x65,0x69,0x63])).refused,/HEIC/)
  assert.match(sniff(enc('just text')).refused,/not a JPEG/)
  assert.match(sniff(new Uint8Array()).refused,/not a JPEG/)
})

test('Real JPEG bytes: EXIF orientation and GPS are found; display size swaps for a quarter turn',()=>{
  const six=inspect(fx('orient6.jpg'))
  assert.deepEqual([six.ok,six.stored.width,six.stored.height,six.width,six.height,six.orientation,six.gps],[true,64,48,48,64,6,true])
  assert.ok(six.metadata.includes('EXIF'))
  const three=inspect(fx('orient3.jpg'))
  assert.deepEqual([three.width,three.height,three.orientation],[64,48,3])
  assert.equal(inspect(fx('orient8.jpg')).orientation,8)
  const big=inspect(fx('photo-1200x900.jpg'))
  assert.deepEqual([big.width,big.height,big.orientation,big.gps],[1200,900,1,true])
  const png=inspect(fx('plain-300x200.png'))
  assert.deepEqual([png.width,png.height,png.gps],[300,200,false])
  assert.ok(png.metadata.includes('tEXt'),'the PNG text note is seen, so it can be said that it is left out')
  const webp=inspect(fx('plain-320x240.webp'))
  assert.deepEqual([webp.width,webp.height],[320,240])
})

test('Hostile headers: huge claimed sizes, cut-off and corrupt files are refused before decoding',()=>{
  // A 33-byte PNG that claims 60000 × 60000.
  const png=fx('plain-300x200.png').slice(0,33)
  new DataView(png.buffer).setUint32(16,60000);new DataView(png.buffer).setUint32(20,60000)
  assert.match(inspect(png).reason,/megapixels/)
  // 9000 × 9000 is within a side but over 50 MP.
  new DataView(png.buffer).setUint32(16,9000);new DataView(png.buffer).setUint32(20,9000)
  assert.match(inspect(png).reason,/megapixels/)
  assert.match(inspect(fx('plain-300x200.png').slice(0,14)).reason,/PNG header/)
  // JPEG cut before its frame header, and one with a zero segment length.
  assert.equal(inspect(fx('orient1.jpg').slice(0,40)).ok,false)
  assert.equal(inspect(new Uint8Array([0xff,0xd8,0xff,0xe0,0,0,0,0])).ok,false)
  assert.equal(inspect(new Uint8Array([0xff,0xd8,0xff,0xda,0,4,0,0])).ok,false)
  // EXIF with an offset that points outside the file reads as no EXIF, not a crash.
  const j=fx('orient6.jpg').slice()
  const at=[...j].findIndex((v,i)=>v===0x45&&j[i+1]===0x78&&j[i+2]===0x69&&j[i+3]===0x66)
  new DataView(j.buffer).setUint32(at+6+4,0x7fffffff,j[at+6]===0x49)
  const r=inspect(j)
  assert.deepEqual([r.ok,r.orientation,r.gps],[true,1,false])
  assert.match(inspect(enc('RIFF\0\0\0\0WEBPXXXX')).reason,/WebP header/)
  assert.match(inspect(new Uint8Array(1e6).fill(0x41)).reason,/not a JPEG/)
})

test('Settings are read strictly: no prototype keys, no coercion, no out-of-range values',()=>{
  const ok=readParams({fit:'long',size:1600,format:'jpeg',quality:.86,enlarge:false,crop:null})
  assert.equal(ok.size,1600)
  for(const bad of [
    {fit:'constructor',size:10,format:'jpeg'},{fit:'long',size:'1600',format:'jpeg'},{fit:'long',size:1600.5,format:'jpeg'},
    {fit:'long',size:1600,format:'svg'},{fit:'long',size:9000,format:'png'},{fit:'percent',size:0,format:'png'},
    {fit:'long',size:1600,format:'jpeg',quality:2},{fit:'long',size:1600,format:'jpeg',__proto__:{x:1},extra:1},
    {fit:'long',size:1600,format:'jpeg',crop:{left:.5,top:0,width:.6,height:1}},
    {fit:'long',size:1600,format:'jpeg',crop:{left:0,top:0,width:1,height:1,constructor:1}},
    Object.create({fit:'long',size:1600,format:'jpeg'}),null,[],'x'
  ])assert.throws(()=>readParams(bad),undefined,JSON.stringify(bad))
})

test('The plan is exact: long edge, width, height, percent, crop, no enlarging unless asked',()=>{
  const src={width:4032,height:3024}
  const q=o=>readParams({...PHOTO.defaults,...o})
  assert.deepEqual([plan(src,q({size:1600})).width,plan(src,q({size:1600})).height],[1600,1200])
  assert.deepEqual([plan({width:3024,height:4032},q({size:1600})).width,plan({width:3024,height:4032},q({size:1600})).height],[1200,1600])
  assert.equal(plan(src,q({fit:'width',size:1000})).height,750)
  assert.equal(plan(src,q({fit:'height',size:1000})).width,1333)
  assert.deepEqual([plan(src,q({fit:'percent',size:25})).width,plan(src,q({fit:'percent',size:25})).height],[1008,756])
  const small=plan({width:640,height:480},q({size:1600}))
  assert.deepEqual([small.width,small.height,small.kept],[640,480,true])
  const big=plan({width:640,height:480},q({size:1600,enlarge:true}))
  assert.deepEqual([big.width,big.height,big.kept],[1600,1200,false])
  const c=plan(src,q({size:500,crop:{left:.25,top:.25,width:.5,height:.5}}))
  assert.deepEqual(c.crop,{x:1008,y:756,w:2016,h:1512});assert.deepEqual([c.width,c.height],[500,375])
  // A 1 × 1 crop of a tiny photo never makes a zero-pixel image.
  const t=plan({width:3,height:3},q({fit:'percent',size:1,crop:{left:.9,top:.9,width:.1,height:.1}}))
  assert.ok(t.width>=1&&t.height>=1&&t.crop.x+t.crop.w<=3&&t.crop.y+t.crop.h<=3)
  assert.equal(plan({width:8000,height:6000},q({fit:'percent',size:200,enlarge:true})).tooBig,true)
})

test('Output names are only text: no path, control or reserved characters',()=>{
  assert.equal(safeBase('../../etc/passwd'),'etcpasswd')
  assert.equal(safeBase('C:\\Users\\a\\IMG 0001.JPG'),'CUsersaIMG 0001')
  assert.equal(safeBase('con.jpg'),'photo')
  assert.equal(safeBase('\u202ejpg.exe'),'jpg')
  assert.equal(safeBase('...'),'photo')
  assert.equal(safeBase('x'.repeat(500)+'.png').length,60)
  assert.equal(outName('IMG.HEIC.jpg',{width:1600,height:1200},'webp'),'IMG.HEIC-1600x1200.webp')
})

test('The results ZIP is valid: walking its central directory gives every entry back with a matching CRC and unique names',()=>{
  const a=fx('orient1.jpg'),b=fx('plain-300x200.png')
  const parts=zip([{name:'a.jpg',bytes:a},{name:'a.jpg',bytes:b},{name:'ü.png',bytes:b}],new Date(2026,11,17,10,0,0))
  const all=new Uint8Array(parts.reduce((s,x)=>s+x.length,0));let o=0;for(const x of parts){all.set(x,o);o+=x.length}
  const v=new DataView(all.buffer)
  const end=all.length-22
  assert.equal(v.getUint32(end,true),0x06054b50);assert.equal(v.getUint16(end+10,true),3)
  let at=v.getUint32(end+16,true)
  const names=[]
  for(let k=0;k<3;k++){
    assert.equal(v.getUint32(at,true),0x02014b50)
    const n=v.getUint16(at+28,true),off=v.getUint32(at+42,true),size=v.getUint32(at+24,true),crc=v.getUint32(at+16,true)
    const name=new TextDecoder().decode(all.subarray(at+46,at+46+n));names.push(name)
    const ln=v.getUint16(off+26,true),data=all.subarray(off+30+ln,off+30+ln+size)
    assert.equal(crc32(data),crc,name)
    // A stored entry is its own bytes.
    assert.deepEqual(data,[a,b,b][k])
    at+=46+n
  }
  assert.deepEqual(names,['a.jpg','a-2.jpg','ü.png'])
  assert.equal(crc32(enc('123456789')),0xcbf43926,'the standard CRC-32 check value')
})

test('Task record: the eight parts, append-only events, corrections after a result, versions restore',()=>{
  const r=createRecord({goal:'Resize\u0000 a very long name '+'x'.repeat(300),params:defaultParams(),now:1})
  for(const k of ['goal','preferences','inputs','authorized','events','outputs','corrections','recovery'])assert.ok(k in r,k)
  assert.equal(r.goal.length,PHOTO.records.nameMax);assert.doesNotMatch(r.goal,/\u0000/)
  assert.equal(setParams(r,{...r.inputs.params,size:1200},2),true)
  assert.equal(r.corrections.length,0,'a change before any result is not a correction')
  keepVersion(r,'export',3)
  r.outputs.push({name:'x.jpg',width:1200,height:900})
  assert.equal(setParams(r,{...r.inputs.params,size:800},4),true)
  assert.deepEqual(r.corrections.map(c=>[c.field,c.from,c.to]),[['size',1200,800]])
  assert.equal(setParams(r,{...r.inputs.params},5),false,'no change, no event')
  assert.equal(restoreVersion(r,1,6),true);assert.equal(r.inputs.params.size,1200)
  assert.equal(restoreVersion(r,99,7),false)
  assert.throws(()=>addEvent(r,'constructor',{}))
  const seqs=r.events.map(e=>e.seq);assert.deepEqual(seqs,[...seqs].sort((a,b)=>a-b));assert.equal(new Set(seqs).size,seqs.length)
  authorize(r,'store-copy','x');assert.equal(revoke(r,'store-copy',8),1);assert.equal(revoke(r,'store-copy',9),0)
  assert.equal(readRecord(JSON.parse(JSON.stringify(r))).id,r.id)
  const lines=toLines(r).trim().split('\n').map(l=>JSON.parse(l))
  assert.equal(lines.length,1+r.events.length);assert.equal(lines[0].events,undefined)
})

test('Mode switching keeps the work: four modes, any order, settings and files survive',()=>{
  const r=createRecord({params:defaultParams()})
  r.inputs.files.push({id:'f',name:'a.jpg',bytes:1,width:10,height:10})
  setParams(r,{...r.inputs.params,size:900,format:'webp'})
  const before=JSON.stringify(r.inputs)
  for(const m of ['do','teach','reuse','show','do','reuse','teach'])setMode(r,m)
  assert.equal(JSON.stringify(r.inputs),before)
  assert.equal(r.mode,'teach');assert.equal(r.recovery.mode,'teach')
  assert.equal(r.events.filter(e=>e.kind==='mode').length,7)
  assert.equal(setMode(r,'teach'),false);assert.equal(setMode(r,'__proto__'),false)
  assert.deepEqual(MODES,['do','show','teach','reuse'])
})

test('Damaged records are refused on read, never half-used',()=>{
  const good=JSON.parse(JSON.stringify(createRecord({params:defaultParams()})))
  for(const f of [r=>{r.v=2},r=>{r.mode='x'},r=>{r.inputs.params.size=-1},r=>{r.events.push({seq:1.5,at:0,kind:'created',data:{}})},
    r=>{r.events[0].kind='eval'},r=>{r.inputs.files.push({id:'a'})},r=>{r.run={state:'running',items:[{id:'i',status:'??'}],params:defaultParams()}},r=>{r.goal='x'.repeat(500)}]){
    const r=structuredClone(good);f(r)
    assert.throws(()=>readRecord(r),/Invalid|range|settings|crop/)
  }
})

test('The event log is capped: the newest events stay and the count of dropped ones is kept',()=>{
  const r=createRecord({params:defaultParams()})
  for(let i=0;i<PHOTO.records.maxEvents+50;i++)addEvent(r,'params',{i})
  assert.equal(r.events.length,PHOTO.records.maxEvents)
  assert.equal(r.trimmed,51)
  assert.equal(r.events.at(-1).seq,PHOTO.records.maxEvents+51)
  assert.equal(r.events[0].seq,52)
})

test('Local Control only cancels active creation jobs and never revokes an intent',()=>{
  assert.equal(liveControlAction({kind:'audio',recovery:{step:'recorded'}}),null)
  for(const state of ['queued','running'])assert.equal(liveControlAction({kind:'intent',state}),'cancel')
  for(const state of ['done','cancelled','failed','paused','revoked',undefined])assert.equal(liveControlAction({kind:'intent',state}),null)
  assert.equal(liveControlAction({kind:'intent',state:'done',run:{state:'running'}}),null)
  assert.equal(liveControlAction({kind:'photo'}),'revoke')
  assert.equal(liveControlAction({kind:'photo',authorized:[{revoked:125}]}),null)
})

test('Tools are read strictly',()=>{
  const t=readTool({v:1,id:'tool-1',name:'Web size',params:defaultParams(),editable:['size','format'],cover:false,created:1})
  assert.deepEqual(t.editable,['size','format'])
  assert.equal(t.tileId,null,'old tools keep their own settings without a name-based link')
  assert.equal(readTool({...t,tileId:'tile-123-abc'}).tileId,'tile-123-abc')
  for(const tileId of [42,{},'../other','tile-/bad','tile-'+'x'.repeat(60)])assert.throws(()=>readTool({...t,tileId}))
  for(const bad of [{...t,name:''},{...t,name:'x'.repeat(61)},{...t,editable:['constructor']},{...t,cover:'yes'},{...t,params:{fit:'long'}},null])
    assert.throws(()=>readTool(bad))
  assert.equal(describeParams(defaultParams()),'Resize to long edge 1600 px · JPEG 86% · no crop')
})

// A batch store whose writes can be made to fail, to stand in for a page closed mid-transaction.
function batchFixture(n=6){
  const store=memoryStore()
  let calls=0,crashAt=-1
  const work=async(blob,item)=>{calls++;if(calls===crashAt)throw Object.assign(Error('crash'),{crash:true});return {blob:new Blob([item.id]),name:item.id+'.jpg',width:10,height:10}}
  const r=createRecord({kind:'batch',params:defaultParams()})
  r.run={tool:'t',toolName:'T',params:defaultParams(),state:'paused',items:Array.from({length:n},(_,i)=>({id:'i'+i,name:'p'+i+'.jpg',bytes:1,width:20,height:20,status:'pending',out:null}))}
  return {store,r,work,set crashAt(v){crashAt=v},get calls(){return calls}}
}
async function seed(f){await f.store.put('tasks',f.r.id,f.r);for(const it of f.r.run.items)await f.store.put('blobs',inKey(f.r.id,it.id),new Blob(['in']))}

test('Gate: an interrupted batch resumes after a restart with no duplicate exports',async()=>{
  const f=batchFixture(6);await seed(f)
  // First page: pause after two items (pause lands after the item in hand).
  let a=createRunner({store:f.store,work:async(...x)=>{const o=await f.work(...x);if(f.calls===2)a.pause();return o}})
  assert.equal(await a.run(f.r.id),'paused')
  let rec=await f.store.get('tasks',f.r.id)
  assert.deepEqual(rec.run.items.map(i=>i.status),['done','done','pending','pending','pending','pending'])
  // "Restart": a new runner over the same store, as a reloaded page has.
  // Its first commit fails as a page closing mid-write would: nothing lands.
  const realUpdate=f.store.update
  let failOnce=true
  f.store.update=async(s,k,fn,extra)=>{if(extra?.length&&failOnce){failOnce=false;throw Error('page closed')}return realUpdate(s,k,fn,extra)}
  const b=createRunner({store:f.store,work:f.work})
  assert.equal(await b.run(f.r.id),'failed')
  rec=await f.store.get('tasks',f.r.id)
  assert.equal(rec.run.items.filter(i=>i.status==='done').length,2,'the failed write left that item pending')
  // A second restart finishes the job.
  const c=createRunner({store:f.store,work:f.work})
  assert.equal(await c.run(f.r.id),'done')
  rec=await f.store.get('tasks',f.r.id)
  assert.deepEqual(rec.run.items.map(i=>i.status),Array(6).fill('done'))
  const outs=await f.store.keys('blobs','out/'+f.r.id+'/')
  assert.equal(outs.length,6,'one result per photo');assert.equal(new Set(outs).size,6)
  assert.equal(rec.outputs.length,6,'one output entry per photo')
  const exported=rec.events.filter(e=>e.kind==='exported').map(e=>e.data.item)
  assert.deepEqual([...exported].sort(),rec.run.items.map(i=>i.id).sort(),'each photo exported exactly once')
  assert.ok(rec.events.some(e=>e.kind==='batch-pause')&&rec.events.some(e=>e.kind==='batch-resume')&&rec.events.some(e=>e.kind==='batch-done'))
  // Running a finished batch again writes nothing.
  assert.equal(await createRunner({store:f.store,work:f.work}).run(f.r.id),'done')
  assert.equal((await f.store.get('tasks',f.r.id)).outputs.length,6)
})

test('Two runners on one batch (two tabs) still export each photo once',async()=>{
  const f=batchFixture(5);await seed(f)
  const a=createRunner({store:f.store,work:f.work}),b=createRunner({store:f.store,work:f.work})
  await Promise.all([a.run(f.r.id),b.run(f.r.id)])
  const rec=await f.store.get('tasks',f.r.id)
  assert.equal(rec.outputs.length,5)
  assert.equal(rec.events.filter(e=>e.kind==='exported').length,5)
  assert.ok(f.calls>=5)
})

test('A photo that fails is marked failed with its reason; the rest still export; a missing copy fails cleanly',async()=>{
  const f=batchFixture(4);await seed(f)
  f.crashAt=2
  await f.store.del('blobs',inKey(f.r.id,'i3'))
  assert.equal(await createRunner({store:f.store,work:f.work}).run(f.r.id),'done')
  const rec=await f.store.get('tasks',f.r.id)
  assert.deepEqual(rec.run.items.map(i=>i.status),['done','failed','done','failed'])
  assert.match(rec.run.items[3].reason,/removed/)
  assert.equal((await f.store.keys('blobs','out/')).length,2)
  assert.equal(outKey('a','b'),'out/a/b')
})

test('A run already active is not started twice; pause of another batch is ignored',async()=>{
  const f=batchFixture(3);await seed(f)
  const a=createRunner({store:f.store,work:f.work})
  const first=a.run(f.r.id)
  assert.equal(await a.run(f.r.id),'running')
  assert.equal(await a.run('other'),'busy')
  a.pause('other')
  assert.equal(await first,'done')
})

test('Rub mask: pointer, keys and the switch stripe reveal cells; clear brings it to rest',()=>{
  const m=rubMask(24,18)
  assert.ok(m.rub(.5,.5)>0);const n=m.count
  assert.equal(m.rub(.5,.5),0,'rubbing the same place reveals nothing new')
  assert.equal(m.rub(-1,.5),0);assert.equal(m.rub(NaN,NaN),0)
  m.clear();assert.equal(m.count,0)
  for(let i=0;i<24;i++)m.nextStripe()
  assert.equal(m.count,24*18)
  m.nextStripe();assert.equal(m.count,0,'one more press starts over')
  assert.ok(n>0)
})

test('Glyph frame layout: whole cells, picture inside the frame and never stretched',()=>{
  for(const [w,a] of [[390,.75],[1180,1.333],[300,4],[700,.1]]){
    const L=frameLayout(w,a,{font:14,maxHeight:500})
    assert.ok(L.width<=w);assert.ok(L.image.x>=L.cw-1e-9&&L.image.y>=L.ch-1e-9)
    assert.ok(L.image.x+L.image.w<=L.width-L.cw+1e-6&&L.image.y+L.image.h<=L.height-L.ch+1e-6)
    assert.ok(Math.abs(L.image.h/L.image.w-a)<1e-9,'aspect kept')
  }
})

test('Resume pressed while a pause is landing keeps the run going to the end',async()=>{
  const f=batchFixture(4);await seed(f)
  const a=createRunner({store:f.store,work:f.work})
  const first=a.run(f.r.id)
  a.pause(f.r.id)
  assert.equal(await a.run(f.r.id),'running')
  assert.equal(await first,'done')
  assert.equal((await f.store.get('tasks',f.r.id)).outputs.length,4)
})

test('Hold tilt setting: absent stays absent (old settings), a boolean is kept, anything else is refused',async()=>{
  const {readHoldPrefs}=await import('./orb-hold.mjs')
  const base={mode:'lean3d',reading:'plain',target:'large',haptic:false,shift:.003}
  assert.equal(Object.hasOwn(readHoldPrefs(JSON.stringify(base)),'tilt'),false)
  assert.equal(readHoldPrefs(JSON.stringify({...base,tilt:false})).tilt,false)
  for(const tilt of ['no',0,null])assert.throws(()=>readHoldPrefs(JSON.stringify({...base,tilt})))
})

// ---- Gate 2 (stage1b-gate1 review) ----

// A small stand-in for IndexedDB: writes are staged and land only when the
// transaction completes, as in the real thing; failPut(store) makes a put throw
// as a full disk does.
function fakeIDB(failPut=()=>false){
  const data=new Map()
  const db={objectStoreNames:{contains:()=>true},createObjectStore(){},close(){},
    transaction(){
      const writes=[]
      let pending=0
      const t={done:false,error:null,
        abort(){if(t.done)throw Error('finished');t.done=true;queueMicrotask(()=>t.onabort?.())}}
      const finish=()=>{if(t.done||pending)return;t.done=true;for(const [k,v] of writes)v===undefined?data.delete(k):data.set(k,v);queueMicrotask(()=>t.oncomplete?.())}
      const later=()=>setTimeout(finish,0)
      t.objectStore=s=>({
        get(k){pending++;const r={};queueMicrotask(()=>{r.result=data.get(s+'/'+k);pending--;r.onsuccess?.();later()});return r},
        put(v,k){if(failPut(s))throw new DOMException('Quota exceeded','QuotaExceededError');writes.push([s+'/'+k,v]);later()},
        delete(k){writes.push([s+'/'+k,undefined]);later()}
      })
      later()
      return t
    }}
  return {idb:{open(){const req={result:db};queueMicrotask(()=>req.onsuccess());return req}},data}
}

test('B6: a write that fails inside a transaction rejects, throws nothing past the caller, and stores nothing',{timeout:5000},async()=>{
  const f=fakeIDB(s=>s==='blobs')
  const store=await openStore('t',f.idb)
  // The record and its photo bytes together: the bytes cannot be stored, so the record is not stored either.
  await assert.rejects(store.update('tasks','a',()=>({x:1}),[{s:'blobs',k:'b',v:1}]),/Quota/)
  await assert.rejects(store.writeAll([{s:'tasks',k:'a',v:1},{s:'blobs',k:'b',v:1}]),/Quota/)
  await assert.rejects(store.put('blobs','b',1),/Quota/)
  assert.equal(f.data.size,0,'nothing was stored')
  // Writes that can land do land, together.
  await store.writeAll([{s:'tasks',k:'a',v:1},{s:'tasks',k:'c',v:2}])
  assert.deepEqual([...f.data.keys()],['tasks/a','tasks/c'])
  await store.writeAll([{s:'tasks',k:'a',del:true}])
  assert.deepEqual([...f.data.keys()],['tasks/c'])
  assert.match(storageWords(new DOMException('q','QuotaExceededError'),'Not exported'),/^Not exported: this device has no room left for it\. Free space/)
})

test('B2/B4 store: writeAll in memory applies a list of puts and deletes across stores',async()=>{
  const m=memoryStore()
  await m.put('blobs','orig/t/1',1);await m.put('blobs','out/t/1',2);await m.put('tasks','t',{a:1})
  await m.writeAll([{s:'blobs',k:'orig/t/1',del:true},{s:'blobs',k:'out/t/1',del:true},{s:'tasks',k:'t',v:{a:2}}])
  assert.deepEqual(await m.keys('blobs'),[]);assert.deepEqual(await m.get('tasks','t'),{a:2})
})

test('SF-1B-3: two runners that reach the end together log one batch-done',async()=>{
  const f=batchFixture(4);await seed(f)
  const a=createRunner({store:f.store,work:f.work}),b=createRunner({store:f.store,work:f.work})
  await Promise.all([a.run(f.r.id),b.run(f.r.id)])
  const rec=await f.store.get('tasks',f.r.id)
  assert.equal(rec.run.state,'done')
  assert.equal(rec.events.filter(e=>e.kind==='batch-done').length,1)
})

test('SF-1B-6: EXIF in PNG (eXIf) turns the size and reports the place; WebP EXIF reports the place (Chrome does not turn WebP)',()=>{
  const png=inspect(new Uint8Array(readFileSync(new URL('fixtures/photos/orient6.png',import.meta.url))))
  assert.deepEqual([png.stored.width,png.stored.height,png.width,png.height,png.orientation,png.gps],[80,60,60,80,6,true])
  const webp=inspect(new Uint8Array(readFileSync(new URL('fixtures/photos/orient6.webp',import.meta.url))))
  assert.deepEqual([webp.width,webp.height,webp.orientation,webp.gps,webp.metadata],[80,60,1,true,['EXIF']])
  // A damaged eXIf chunk reads as no EXIF, never as a crash.
  const bad=new Uint8Array(readFileSync(new URL('fixtures/photos/orient6.png',import.meta.url)))
  const at=Buffer.from(bad).indexOf('eXIf');bad[at+4]=0x00;bad[at+5]=0x00
  const r=inspect(bad);assert.equal(r.ok,true);assert.equal(r.orientation,1)
})

test('SF-1B-7: Teach me asks for the side the settings do not give',()=>{
  const land={w:1200,h:900},port={w:900,h:1200}
  assert.equal(teachAsk({fit:'long'},land),'height')
  assert.equal(teachAsk({fit:'long'},port),'width','a portrait photo: the long edge is the height, so ask the width')
  assert.equal(teachAsk({fit:'width'},port),'height')
  assert.equal(teachAsk({fit:'height'},land),'width')
  assert.equal(teachAsk({fit:'percent'},port),'height')
})

test('B2: a tool remembers which task its cover came from; a cover-less tool has none',()=>{
  const base={v:1,id:'tool-1',name:'T',params:defaultParams(),editable:['size'],created:1}
  assert.equal(readTool({...base,cover:true,coverFrom:'t-1'}).coverFrom,'t-1')
  assert.equal(readTool({...base,cover:false,coverFrom:'t-1'}).coverFrom,null)
  assert.equal(readTool({...base,cover:true}).coverFrom,null,'tools saved before gate 2 read as from no task')
  for(const coverFrom of [5,{},'x'.repeat(65)])assert.throws(()=>readTool({...base,cover:true,coverFrom}))
})

test('SF-1B-8: a tiny working copy is shown at most twice its size, centred, and the frame shrinks to it',()=>{
  const big=frameLayout(600,.75,{cw:8,ch:18}),small=frameLayout(600,.75,{cw:8,ch:18,maxWidth:80})
  assert.equal(small.image.w,80);assert.equal(small.image.h,60)
  assert.ok(small.rows<big.rows,'the frame is no taller than the picture needs')
  assert.ok(Math.abs(small.image.x+small.image.w/2-small.width/2)<1,'centred')
  assert.deepEqual(frameLayout(600,.75,{cw:8,ch:18,maxWidth:Infinity}),big)
})

// ---- gate 3: the database is the truth; every write is read-modify-write in one step
test('Gate 3 store: update reads extra values in the same step, deletes with DELETE, decides extra writes from the stored value, and writes nothing when fn declines',async()=>{
  const m=memoryStore()
  await m.put('tasks','a',{n:1});await m.put('tools','k',{name:'K'});await m.put('blobs','x',1)
  let seen
  const next=await m.update('tasks','a',(cur,tool)=>{seen=[cur,tool];return {n:cur.n+1}},(nx,cur)=>[{s:'blobs',k:'from-'+cur.n+'-to-'+nx.n,v:1}],{with:[['tools','k']]})
  assert.deepEqual(seen,[{n:1},{name:'K'}]);assert.deepEqual(next,{n:2})
  assert.deepEqual((await m.keys('blobs')).sort(),['from-1-to-2','x'])
  assert.equal(await m.update('tasks','a',()=>undefined,[{s:'blobs',k:'never',v:1}]),undefined)
  assert.deepEqual(await m.keys('blobs','never'),[],'declined: no extra writes either')
  await m.update('tools','k',()=>DELETE,[{s:'blobs',k:'x',del:true}])
  assert.equal(await m.get('tools','k'),undefined);assert.deepEqual(await m.keys('blobs','x'),[])
  await m.put('tools','z',{});assert.deepEqual(await m.clear(),{tasks:1,tools:1})
  assert.deepEqual([await m.keys('tasks'),await m.keys('tools'),await m.keys('blobs')],[[],[],[]])
})

test('Gate 3 store: purge removes, from what is stored, a task’s originals, results, the covers of tools made from it and the copies of batches run on its photo; other tasks keep theirs',async()=>{
  const m=memoryStore()
  const task=(id,extra={})=>({id,kind:'photo',inputs:{files:[{id:'f',stored:true}]},...extra})
  await m.put('tasks','T',task('T'));await m.put('tasks','U',task('U'))
  await m.put('tasks','R',task('R',{kind:'batch',run:{from:'T',items:[]}}))
  await m.put('tasks','S',task('S',{kind:'batch',run:{from:'U',items:[]}}))
  for(const k of ['orig/T/f','out/T/1','out/T/2','orig/U/f','orig/R/f','out/R/f','orig/S/f','cover/k1','cover/k2','cover/k3'])await m.put('blobs',k,1)
  await m.put('tools','k1',{id:'k1',cover:true,coverFrom:'T'});await m.put('tools','k2',{id:'k2',cover:true,coverFrom:'U'});await m.put('tools','k3',{id:'k3',cover:true,coverFrom:'T'})
  const strip=r=>({...r,inputs:{files:r.inputs.files.map(f=>({...f,stored:false}))}})
  const res=await m.purge('T',{keep:strip,strip})
  assert.deepEqual([res.found,res.orig,res.out.sort(),res.covers.map(t=>t.id).sort(),res.runs],[true,['orig/T/f'],['out/T/1','out/T/2'],['k1','k3'],[{id:'R',keys:['orig/R/f','out/R/f']}]])
  assert.deepEqual((await m.keys('blobs')).sort(),['cover/k2','orig/S/f','orig/U/f'],'only what other tasks hold is left')
  assert.deepEqual([(await m.get('tools','k1')).cover,(await m.get('tools','k1')).coverFrom,(await m.get('tools','k2')).coverFrom],[false,null,'U'])
  assert.equal((await m.get('tasks','T')).inputs.files[0].stored,false,'keep: the record stays, marked')
  assert.equal((await m.get('tasks','R')).inputs.files[0].stored,false,'the batch run on its photo is marked too')
  // Without keep the record goes; a second purge finds nothing and removes nothing more.
  assert.equal((await m.purge('U')).found,true);assert.equal(await m.get('tasks','U'),undefined)
  assert.deepEqual((await m.keys('blobs')).sort(),['orig/S/f'])
  assert.deepEqual((await m.purge('U')).found,false)
})

test('Gate 3 record: rev is a whole number from 0, and a batch’s source task is text or null',()=>{
  const r=createRecord({kind:'photo',params:defaultParams()})
  assert.equal(r.rev,0)
  for(const bad of [-1,1.5,'2',null])assert.throws(()=>readRecord({...structuredClone(r),rev:bad}),undefined,'rev '+bad)
  const old=structuredClone(r);delete old.rev;assert.doesNotThrow(()=>readRecord(old),'records from before gate 3 have no rev')
  const b=createRecord({kind:'batch',params:defaultParams()})
  b.run={tool:'t',toolName:'T',params:defaultParams(),state:'paused',items:[]}
  for(const ok of [undefined,null,'t-1'])assert.doesNotThrow(()=>readRecord({...structuredClone(b),run:{...b.run,...(ok===undefined?{}:{from:ok})}}))
  assert.throws(()=>readRecord({...structuredClone(b),run:{...b.run,from:7}}))
})

test('Gate 3 runner: a batch deleted or emptied in another tab says gone or removed, never done; a pause that lands on a deleted batch says gone; a result whose copy was removed is not kept',async()=>{
  let f=batchFixture(2);await seed(f)
  await f.store.del('tasks',f.r.id)
  assert.equal(await createRunner({store:f.store,work:f.work}).run(f.r.id),'gone')
  f=batchFixture(2);f.r.inputs.files=f.r.run.items.map(i=>({id:i.id,name:i.name,stored:false}));await seed(f)
  assert.equal(await createRunner({store:f.store,work:f.work}).run(f.r.id),'removed')
  // Deleted while the first photo is being made, with a pause pressed: gone, and its result is not written.
  f=batchFixture(3);await seed(f)
  let a=createRunner({store:f.store,work:async(...x)=>{const o=await f.work(...x);a.pause();await f.store.del('tasks',f.r.id);return o}})
  assert.equal(await a.run(f.r.id),'gone')
  assert.deepEqual(await f.store.keys('blobs','out/'),[])
  // The copy of the photo in hand is removed meanwhile: that result is dropped, and the run stops as removed.
  f=batchFixture(2);f.r.inputs.files=f.r.run.items.map(i=>({id:i.id,name:i.name,stored:true}));await seed(f)
  const b=createRunner({store:f.store,work:async(...x)=>{const o=await f.work(...x);const r=await f.store.get('tasks',f.r.id);for(const x of r.inputs.files)x.stored=false;await f.store.put('tasks',f.r.id,r);return o}})
  assert.equal(await b.run(f.r.id),'removed')
  assert.deepEqual(await f.store.keys('blobs','out/'),[],'no result kept from a removed copy')
  // Completed in another tab while this runner is mid-item and paused: stays done with one batch-done.
  f=batchFixture(3);await seed(f)
  let c
  c=createRunner({store:f.store,work:async(...x)=>{const o=await f.work(...x);c.pause(f.r.id);await createRunner({store:f.store,work:f.work}).run(f.r.id);return o}})
  assert.equal(await c.run(f.r.id),'done')
  let rec=await f.store.get('tasks',f.r.id)
  assert.equal(rec.run.state,'done')
  assert.equal(rec.events.filter(e=>e.kind==='batch-pause').length,0)
  assert.equal(rec.events.filter(e=>e.kind==='batch-done').length,1)
  assert.equal(await createRunner({store:f.store,work:f.work}).run(f.r.id),'done')
  assert.equal((await f.store.get('tasks',f.r.id)).events.filter(e=>e.kind==='batch-done').length,1)
  // An error after another tab finished never regresses state back to paused.
  f=batchFixture(2);await seed(f)
  let ranOther=false
  const d=createRunner({store:f.store,work:async(...x)=>{const o=await f.work(...x);await createRunner({store:f.store,work:f.work}).run(f.r.id);ranOther=true;return o},onChange(){if(ranOther){ranOther=false;throw Error('boom')}}})
  await d.run(f.r.id)
  rec=await f.store.get('tasks',f.r.id)
  assert.equal(rec.run.state,'done')
  assert.equal(rec.events.filter(e=>e.kind==='batch-failed').length,0)
})
