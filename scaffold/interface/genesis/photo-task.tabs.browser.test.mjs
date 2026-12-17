// Stage 1B gate 3: two tabs on one database, and focus after every button.
//   node --test photo-task.tabs.browser.test.mjs   (after build.mjs)
// Two pages of one browser context share one IndexedDB, as two tabs do.
// window.__noSync=true makes a tab deaf to the other's messages: the race in
// which a tab acts on what it last saw, before it hears of a change.
// Software Chrome (GPU off), offline. Not a phone result.
import {after,before,test} from 'node:test'
import assert from 'node:assert/strict'
import {cityRequire} from '../grid05a/build.mjs'

const html=new URL('HexGenieOS.html',import.meta.url)
const fx=name=>new URL('fixtures/photos/'+name,import.meta.url).pathname.replace(/^\/([A-Za-z]:)/,'$1')
const desktop={width:1180,height:820}
const sleep=ms=>new Promise(r=>setTimeout(r,ms))
let browser
before(async()=>{browser=await cityRequire('playwright').chromium.launch({channel:'chrome',
  args:['--disable-gpu','--disable-background-networking','--disable-extensions']})})
after(()=>browser?.close())

// errors: every page error, console error or request, labelled with what was running.
async function context(errors,label=()=>''){
  const ctx=await browser.newContext({offline:true,serviceWorkers:'block',viewport:desktop,acceptDownloads:true})
  await ctx.route('**/*',r=>{
    const url=r.request().url()
    if(url.startsWith(html.href)||/^(blob:|data:)/.test(url))return r.continue()
    errors.push(label()+'Unexpected request '+url.slice(0,60));return r.abort()
  })
  await ctx.addInitScript(()=>{
    const real=window.createImageBitmap
    window.createImageBitmap=async(...a)=>{const d=window.__slowDecode;if(d)await new Promise(r=>setTimeout(r,d));return real(...a)}
    // __slowKeys (ms): a key listing answers late, as a slow disk would (outside a transaction's own steps).
    const gak=IDBObjectStore.prototype.getAllKeys,set=Object.getOwnPropertyDescriptor(IDBRequest.prototype,'onsuccess').set
    IDBObjectStore.prototype.getAllKeys=function(...a){
      const r=gak.apply(this,a),d=window.__slowKeys
      if(d)Object.defineProperty(r,'onsuccess',{configurable:true,set(f){set.call(r,e=>setTimeout(()=>f.call(r,e),d))}})
      return r
    }
    // __quotaTasks: writes to the tasks store fail as a full disk would.
    const put=IDBObjectStore.prototype.put
    IDBObjectStore.prototype.put=function(v,k){if(window.__quotaTasks&&this.name==='tasks')throw new DOMException('Quota exceeded','QuotaExceededError');return put.call(this,v,k)}
    // How often the page measures its space.
    window.__estimates=0
    const est=navigator.storage?.estimate?.bind(navigator.storage)
    if(est)navigator.storage.estimate=()=>{window.__estimates++;return est()}
  })
  ctx.page=async()=>{
    const p=await ctx.newPage()
    p.setDefaultTimeout(15000)
    p.on('pageerror',e=>errors.push(label()+e.message))
    p.on('console',m=>{if(m.type()==='error')errors.push(label()+m.text().slice(0,180))})
    return p
  }
  return ctx
}
const go=async(p,page)=>{await p.fill('#command',page);await p.press('#command','Enter');await p.locator('#title').filter({hasText:page==='photo'?'Photo tool':'Local control'}).waitFor()}
async function load(p,page='photo'){await p.goto(html.href);await p.waitForSelector('body[data-ready="true"]');await go(p,page)}
async function tab(ctx,page='photo'){const p=await ctx.page();await load(p,page);return p}
const frames=(p,n=3)=>p.evaluate(n=>new Promise(r=>{const step=k=>k?requestAnimationFrame(()=>step(k-1)):r();step(n)}),n)
const notice=p=>p.locator('#notice').textContent()
const clearNotice=p=>p.evaluate(()=>{document.getElementById('notice').textContent=''})
const keysOf=(p,pre)=>p.evaluate(k=>geniePhotoApi.keys(k),pre)
const deaf=p=>p.evaluate(()=>{window.__noSync=true})
async function until(p,fn,arg,ms=15000){
  const end=Date.now()+ms
  while(!(await p.evaluate(fn,arg))){if(Date.now()>end)throw Error('until: timed out');await sleep(50)}
}
async function noticeIs(p,re,ms=15000){
  const end=Date.now()+ms
  for(;;){const n=await notice(p);if(re.test(n))return n;if(Date.now()>end)throw Error('notice was: '+JSON.stringify(n)+', wanted '+re);await sleep(40)}
}
const mode=(p,n)=>p.locator('[aria-label=Mode] button',{hasText:n}).click()
async function choose(p,name){
  await p.locator('input[type=file][aria-label="Choose a photo"]').setInputFiles(fx(name))
  await p.waitForFunction(n=>geniePhoto.working&&geniePhoto.transient.previewTimer===false)
  await frames(p)
}
const sizeField=p=>p.getByLabel('Size',{exact:true})
async function setSize(p,n){await sizeField(p).fill(String(n));await sizeField(p).press('Enter');await sizeField(p).blur()}
async function confirm(p,yes){const c=p.locator('.photo-confirm');await c.waitFor();await c.getByRole('button',{name:yes,exact:true}).click();await c.waitFor({state:'detached'})}

// ---- the database itself, read and written from a page (blobs as base64 when asked)
const dump=(p,bytes=false)=>p.evaluate(async bytes=>{
  const db=await new Promise((r,j)=>{const q=indexedDB.open('hexgenie-tasks',1);q.onsuccess=()=>r(q.result);q.onerror=()=>j(q.error)})
  const req=r=>new Promise((res,rej)=>{r.onsuccess=()=>res(r.result);r.onerror=()=>rej(r.error)})
  const b64=b=>new Promise(r=>{const f=new FileReader();f.onload=()=>r(f.result.split(',')[1]);f.readAsDataURL(b)})
  const out={ls:{...localStorage}}
  for(const s of ['tasks','tools','blobs']){
    const st=db.transaction(s).objectStore(s),[keys,vals]=await Promise.all([req(st.getAllKeys()),req(st.getAll())])
    out[s]=await Promise.all(keys.map(async(k,i)=>[k,s!=='blobs'?vals[i]:bytes?{type:vals[i].type,b64:await b64(vals[i])}:null]))
  }
  db.close()
  return out
},bytes)
const restore=(p,d)=>p.evaluate(async d=>{
  const db=await new Promise((r,j)=>{const q=indexedDB.open('hexgenie-tasks',1);q.onsuccess=()=>r(q.result);q.onerror=()=>j(q.error)})
  const t=db.transaction(['tasks','tools','blobs'],'readwrite')
  for(const s of ['tasks','tools','blobs']){const st=t.objectStore(s);st.clear()
    for(const [k,v] of d[s])st.put(s==='blobs'?new Blob([Uint8Array.from(atob(v.b64),c=>c.charCodeAt(0))],{type:v.type}):v,k)}
  await new Promise((r,j)=>{t.oncomplete=r;t.onabort=t.onerror=()=>j(t.error)})
  db.close()
  localStorage.clear();for(const [k,v] of Object.entries(d.ls))localStorage.setItem(k,v)
},d)
const tasksOf=d=>new Map(d.tasks),toolsOf=d=>new Map(d.tools)
// Every stored byte is referred to by a record or a tool, and every reference has its bytes.
function audit(d){
  const have=new Set(d.blobs.map(([k])=>k)),want=new Set()
  for(const [,r] of d.tasks){
    for(const f of r.inputs.files)if(f.stored)want.add('orig/'+r.id+'/'+f.id)
    for(const o of r.outputs)if(!o.removed&&o.key)want.add(o.key)
    for(const i of r.run?.items||[])if(i.out&&!i.out.removed)want.add(i.out.key)
  }
  for(const [,t] of d.tools)if(t.cover)want.add('cover/'+t.id)
  const dangling=[...want].filter(k=>!have.has(k))
  for(const [,t] of d.tools)if(t.cover&&!d.tasks.some(([,r])=>r.id===t.coverFrom))dangling.push('cover/'+t.id+' from a deleted task')
  // Nothing derived from a photo outlives it: a task whose photo was removed or
  // deleted has no live result, no cover made from it, and no batch holding a copy of it.
  const tasks=tasksOf(d),photoGone=id=>{const r=tasks.get(id);return !r||!r.inputs.files.some(f=>f.stored)}
  for(const [,r] of d.tasks){
    if(r.kind==='photo'&&photoGone(r.id)&&r.outputs.some(o=>!o.removed))dangling.push('a live result of '+r.goal+' after its photo was removed')
    if(r.run?.from&&photoGone(r.run.from)&&r.inputs.files.some(f=>f.stored))dangling.push('batch '+r.goal+' still holds a copy of a removed photo')
  }
  for(const [,t] of d.tools)if(t.cover&&photoGone(t.coverFrom))dangling.push('cover of '+t.name+' made from a removed photo')
  return {orphans:[...have].filter(k=>!want.has(k)),dangling}
}
const outputKey=o=>o.key+'@'+o.at
// What the earlier state held that the later one lost, apart from what `deleted` allows.
function lost(was,now,deleted={task:()=>false,tool:()=>false}){
  const out=[],ft=tasksOf(now),fo=toolsOf(now)
  for(const [id,r] of was.tasks){
    const f=ft.get(id)
    if(!f){if(!deleted.task(id,r))out.push('task '+r.goal);continue}
    for(const o of r.outputs)if(!f.outputs.some(x=>outputKey(x)===outputKey(o)))out.push('output '+o.name+' of '+r.goal)
    for(const v of r.versions)if(!f.versions.some(x=>x.n===v.n)&&f.versions.length<20)out.push('version '+v.n+' of '+r.goal)
    const first=f.events[0]?.seq??Infinity
    for(const e of r.events)if(e.seq>=first&&!f.events.some(x=>x.seq===e.seq&&x.kind===e.kind))out.push('event '+e.seq+' '+e.kind+' of '+r.goal)
    for(const it of r.run?.items||[])if(it.status==='done'&&f.run?.items.find(x=>x.id===it.id)?.status!=='done')out.push('done item of '+r.goal)
    if(r.run?.state==='done'&&f.run?.state!=='done')out.push('done state of '+r.goal)
    if(f.events.filter(e=>e.kind==='batch-done').length>1)out.push('duplicate batch-done of '+r.goal)
  }
  for(const [id,t] of was.tools)if(!fo.has(id)&&!deleted.tool(id,t))out.push('tool '+t.name)
  return out
}
// Refused, or nothing to do and said so (an export already made, a batch already done).
const SAID=/another tab or window|nothing was|not started|no longer on this device|Pause it first|stored settings|batch stopped|no longer kept|Same settings as an earlier export/i
// Size and Export live in Show me: a tab showing another mode switches first.
async function show(p){const b=p.locator('[aria-label=Mode] button[data-mode=show]');if(await b.count()&&await b.getAttribute('aria-pressed')!=='true')await b.click()}

// ---- one seeded state, made through the page: task T (exported at 300, version
// 1 kept, now at 320), tool K with a cover from T, a finished batch B and a
// paused batch P (1 of 3 done).
async function seed(ctx){
  const p=await tab(ctx)
  await choose(p,'photo-1200x900.jpg')
  await setSize(p,300);await p.waitForFunction(()=>geniePhoto.task?.params.size===300)
  const dl=p.waitForEvent('download');await p.getByRole('button',{name:'Export',exact:true}).click();await dl
  await p.getByRole('button',{name:'Keep this version'}).click();await noticeIs(p,/^Version \d+ kept/)
  await setSize(p,320);await p.waitForFunction(()=>geniePhoto.task?.params.size===320)
  await mode(p,'Make this reusable');await p.getByLabel('Tool name').fill('K')
  await p.getByRole('button',{name:'Save tool'}).click();await p.locator('.photo-tool').first().waitFor()
  const files=p.locator('.photo-tool input[type=file][multiple]:not([webkitdirectory])').first()
  await files.setInputFiles(['orient1.jpg','orient3.jpg'].map(fx));await p.getByRole('button',{name:'Start batch (2)'}).click()
  await until(p,()=>geniePhotoApi.records().then(r=>r.some(x=>x.kind==='batch'&&x.run.state==='done')))
  await files.setInputFiles(['orient6.jpg','orient8.jpg','orient3.jpg'].map(fx))
  const start=p.getByRole('button',{name:'Start batch (3)'});await start.waitFor()
  await p.evaluate(()=>{window.__slowDecode=700})
  await start.click()
  await p.locator('.photo-batch').getByRole('button',{name:'Pause'}).click()
  await until(p,()=>geniePhotoApi.records().then(r=>r.some(x=>x.kind==='batch'&&x.run.state==='paused'&&x.events.some(e=>e.kind==='batch-pause'))))
  await p.evaluate(()=>{window.__slowDecode=0})
  await until(p,()=>!geniePhoto.running)
  await mode(p,'Show me')
  await sleep(200)
  const d=await dump(p,true),t=d.tasks.map(([,r])=>r)
  const ids={T:t.find(r=>r.kind==='photo').id,K:d.tools[0][0],B:t.find(r=>r.kind==='batch'&&r.run.state==='done').id,P:t.find(r=>r.kind==='batch'&&r.run.state==='paused').id}
  assert.equal(d.tools[0][1].coverFrom,ids.T)
  assert.equal(t.find(r=>r.id===ids.P).run.items.filter(i=>i.status==='done').length,1,'P is paused with 1 of 3 done')
  await p.close()
  return {d,ids}
}

// ---- the actions that write. screen: where the button is; prep: what is
// shown before the other tab acts; act: press it (false: not there, or off);
// did(was,now): its effect is in the database.
const T=ids=>`details.photo-task[data-task="${ids.T}"]`
async function press(loc){
  try{await loc.waitFor({state:'visible',timeout:1500})}catch{return false}
  if(await loc.isDisabled())return false
  try{await loc.click({timeout:1500});return true}catch{return false}
}
async function openRow(p,sel){const d=p.locator(sel);try{await d.waitFor({timeout:3000})}catch{return};if(!await d.evaluate(e=>e.open))await d.locator('> summary').click()}
const photoOf=(d,id)=>tasksOf(d).get(id)
const ACTIONS={
  pick:{screen:'photo',act:async(p)=>{await p.locator('input[type=file][aria-label="Choose a photo"]').setInputFiles(fx('orient6.jpg'));return true},
    did:(was,now)=>now.tasks.some(([,r])=>r.kind==='photo'&&r.inputs.files[0]?.name==='orient6.jpg')},
  size:{screen:'photo',act:async(p,who)=>{await show(p);const f=sizeField(p);if(!await f.count())return false;await setSize(p,who==='one'?260:280);return true},
    did:(was,now,{ids},who)=>photoOf(now,ids.T)?.inputs.params.size===(who==='one'?260:280)},
  mode:{screen:'photo',act:p=>press(p.locator('[aria-label=Mode] button',{hasText:'Teach me'})),did:(was,now,{ids})=>photoOf(now,ids.T)?.mode==='teach'},
  name:{screen:'photo',act:async(p,who)=>{const n=p.getByLabel('Task name');if(!await n.count())return false;await n.fill('Renamed in tab '+who);await n.press('Enter');await n.blur();return true},
    did:(was,now,{ids},who)=>photoOf(now,ids.T)?.goal==='Renamed in tab '+who},
  export:{screen:'photo',act:async p=>{await show(p);return press(p.getByRole('button',{name:'Export',exact:true}))},
    // A new result, made at the size that was stored when it was made.
    did:(was,now,{ids})=>{const a=photoOf(was,ids.T),b=photoOf(now,ids.T);if(!a||!b)return false
      const o=b.outputs.find(o=>!a.outputs.some(x=>outputKey(x)===outputKey(o)));return !!o&&Math.max(o.width,o.height)===a.inputs.params.size}},
  saveTool:{screen:'photo',prep:async p=>{await p.waitForFunction(()=>geniePhoto.working&&geniePhoto.transient.previewTimer===false);await mode(p,'Make this reusable')},
    act:async(p,who)=>{const n=p.getByLabel('Tool name');if(!await n.count())return false;await n.fill('Made in tab '+who);return press(p.getByRole('button',{name:'Save tool'}))},
    did:(was,now,c,who)=>now.tools.some(([,t])=>t.name==='Made in tab '+who)},
  run:{screen:'photo',prep:p=>mode(p,'Make this reusable'),
    act:async(p,who,{ids})=>{if(!await press(p.locator(`.photo-tool[data-item="${ids.K}"]`).getByRole('button',{name:'Run on this photo'})))return false
      return press(p.getByRole('button',{name:'Start batch (1)'}))},
    // A new batch from T's photo, with a tool that existed when it started.
    did:(was,now,{ids})=>now.tasks.some(([id,r])=>r.run?.from===ids.T&&!tasksOf(was).has(id)&&toolsOf(was).has(r.run.tool))},
  pause:{screen:'photo',also:/^Batch done\./,prep:async(p,{ids})=>{await p.evaluate(()=>{window.__slowDecode=6000});await p.locator(`.photo-batch[data-run="${ids.P}"]`).getByRole('button',{name:'Resume'}).click()
      await p.locator(`.photo-batch[data-run="${ids.P}"]`).getByRole('button',{name:'Pause'}).waitFor()},
    act:(p,who,{ids})=>press(p.locator(`.photo-batch[data-run="${ids.P}"]`).getByRole('button',{name:'Pause'})),
    did:(was,now,{ids})=>{const n=r=>r?.events.filter(e=>e.kind==='batch-pause').length??0;return n(photoOf(now,ids.P))>n(photoOf(was,ids.P))}},
  resume:{screen:'photo',also:/^Batch done\./,act:(p,who,{ids})=>press(p.locator(`.photo-batch[data-run="${ids.P}"]`).getByRole('button',{name:'Resume'})),
    did:(was,now,{ids})=>{const n=r=>r?.events.filter(e=>e.kind==='batch-resume').length??0;return n(photoOf(now,ids.P))>n(photoOf(was,ids.P))}},
  revoke:{screen:'control',prep:(p,{ids})=>openRow(p,T(ids)),
    act:async(p,who,{ids})=>{if(!await press(p.locator(T(ids)).getByRole('button',{name:'Remove stored photos'})))return false;await confirm(p,'Remove stored photos');return true},
    did:(was,now,{ids})=>{const r=photoOf(now,ids.T);return !!r&&r.inputs.files.every(f=>!f.stored)}},
  deleteTask:{screen:'control',prep:(p,{ids})=>openRow(p,T(ids)),
    act:async(p,who,{ids})=>{if(!await press(p.locator(T(ids)).getByRole('button',{name:'Delete task'})))return false;await confirm(p,'Delete task');return true},
    did:(was,now,{ids})=>!photoOf(now,ids.T),deletes:{task:(id,c)=>id===c.ids.T}},
  deleteTool:{screen:'control',
    act:async(p,who,{ids})=>{if(!await press(p.locator(`#controlTools [data-item="${ids.K}"]`).getByRole('button',{name:'Delete tool'})))return false;await confirm(p,'Delete tool');return true},
    did:(was,now,{ids})=>!toolsOf(now).has(ids.K),deletes:{tool:(id,c)=>id===c.ids.K}},
  deleteBatch:{screen:'photo',
    act:async(p,who,{ids})=>{if(!await press(p.locator(`.photo-batch[data-run="${ids.B}"]`).getByRole('button',{name:'Delete batch'})))return false;await confirm(p,'Delete batch');return true},
    did:(was,now,{ids})=>!photoOf(now,ids.B),deletes:{task:(id,c)=>id===c.ids.B}},
  deleteAll:{screen:'control',
    act:async p=>{if(!await press(p.getByRole('button',{name:'Delete all tasks, photos and tools'})))return false;await confirm(p,'Delete everything');return true},
    did:(was,now)=>!now.tasks.length&&!now.tools.length,deletes:{task:()=>true,tool:()=>true}},
  restoreVersion:{screen:'control',prep:async(p,{ids})=>{await openRow(p,T(ids));await openRow(p,`details.photo-versions[data-task="${ids.T}"]`)},
    act:(p,who,{ids})=>press(p.locator(`details.photo-versions[data-task="${ids.T}"]`).getByRole('button',{name:/^Restore version 1 /})),
    did:(was,now,{ids})=>photoOf(now,ids.T)?.inputs.params.size===300&&photoOf(now,ids.T).events.some(e=>e.kind==='restored')}
}
const NAMES=Object.keys(ACTIONS)

// A question opens after its counts are read from storage: wait a moment for it.
const asked=p=>p.locator('.photo-confirm').waitFor({timeout:600}).then(()=>true,()=>false)
// Both tabs quiet: no batch running, nothing being asked, every write landed.
async function quiet(...ps){
  for(const p of ps)await p.evaluate(()=>{window.__slowDecode=0})
  const end=Date.now()+30000
  for(;;){
    const busy=await Promise.all(ps.map(p=>p.evaluate(()=>!!geniePhoto.running||geniePhoto.transient.exporting||!!document.querySelector('.photo-confirm'))))
    if(!busy.some(Boolean))break
    if(Date.now()>end)throw Error('quiet: timed out')
    await sleep(80)
  }
  await sleep(300)
}

// One pair: tab one shows Y's screen and goes deaf; tab two does X; tab one does Y.
async function pair(one,two,seeded,x,y){
  const c=seeded,X=ACTIONS[x],Y=ACTIONS[y]
  await restore(two,c.d)
  await Promise.all([load(one,Y.screen),load(two,X.screen)])
  await Y.prep?.(one,c);await deaf(one)
  await quiet(two)
  const s0=await dump(two)
  await X.prep?.(two,c)
  const xActed=await X.act(two,'two',c)
  await quiet(two)
  const sx=await dump(two)
  await clearNotice(one)
  const yActed=await Y.act(one,'one',c)
  await quiet(one,two)
  const f=await dump(two)
  const words=await notice(one),goneShown=await one.locator('#photoGone').count()>0
  const fail=[]
  const {orphans,dangling}=audit(f)
  if(orphans.length)fail.push('orphan blobs '+orphans.join(', '))
  if(dangling.length)fail.push('missing blobs '+dangling.join(', '))
  const del={task:(id,r)=>!!Y.deletes?.task?.(id,c,r),tool:(id,t)=>!!Y.deletes?.tool?.(id,c,t)}
  const loss=lost(sx,f,del)
  if(loss.length)fail.push('lost '+loss.join('; '))
  // Nothing tab two deleted comes back.
  for(const [id,r] of s0.tasks)if(!tasksOf(sx).has(id)&&tasksOf(f).has(id))fail.push('deleted task came back: '+r.goal)
  for(const [id,t] of s0.tools)if(!toolsOf(sx).has(id)&&toolsOf(f).has(id))fail.push('deleted tool came back: '+t.name)
  // Tab two acted on fresh state: its effect landed (or it said why not).
  if(!(xActed&&X.did(s0,sx,c,'two')))fail.push('tab two '+x+' had no effect')
  // Tab one's action: done, or refused with a message. Never a silent nothing.
  const yDid=Y.did(sx,f,c,'one')
  // An action may name one more message that explains its no-op (Resume: "Batch done.").
  const said=SAID.test(words)||!!Y.also?.test(words)
  if(!yDid&&!(said||goneShown))fail.push('tab one '+y+(yActed?' silently did nothing':' found no control and said nothing')+' (notice '+JSON.stringify(words)+')')
  if(process.env.HX_SHOW)console.log('# '+x+'→'+y+': '+(yDid?'done':'refused')+' · '+words)
  return {fail,yDid,refused:!yDid}
}

let seedMemo=null
const seedOnce=()=>seedMemo??=(async()=>{const ctx=await context([]);try{return await seed(ctx)}finally{await ctx.close()}})()
// Work through jobs on HX_WORKERS contexts at once, each with `tabs` pages on the file page.
async function pool(queue,errors,tabs,run,failed,name){
  await Promise.all(Array.from({length:Number(process.env.HX_WORKERS||4)},async()=>{
    let label=''
    const ctx=await context(errors,()=>label),pages=[]
    for(let i=0;i<tabs;i++){const p=await ctx.page();await p.goto(html.href);await p.waitForSelector('body[data-ready="true"]');pages.push(p)}
    for(let job;(job=queue.shift());){
      label=name(job)+': '
      try{await run(pages,job)}catch(e){failed(job,e)}
    }
    await ctx.close()
  }))
}

test('Gate 3 matrix: for every pair of the 15 writing actions, one tab acts on stale state after the other; the database keeps both tabs’ work or refuses with a message, and no blob is left over',{timeout:3_600_000},async()=>{
  const errors=[],seeded=await seedOnce()
  assert.deepEqual(audit(seeded.d),{orphans:[],dangling:[]},'the seed itself is clean')
  const todo=[];for(const x of NAMES)for(const y of NAMES)todo.push([x,y])
  const only=process.env.HX_PAIRS?.split(',').map(s=>s.split(':'))
  const queue=only||todo,results=[]
  await pool(queue,errors,2,async([one,two],[x,y])=>results.push({x,y,...await pair(one,two,seeded,x,y)}),
    ([x,y],e)=>results.push({x,y,fail:['threw '+e.message.split('\n')[0]]}),([x,y])=>x+'→'+y)
  const bad=results.filter(r=>r.fail.length)
  const done=results.filter(r=>r.yDid).length,refused=results.filter(r=>r.refused&&!r.fail.length).length
  console.log('# matrix pairs '+results.length+', tab one done '+done+', refused with a message '+refused+', failed '+bad.length)
  assert.deepEqual({bad:bad.map(r=>r.x+'→'+r.y+': '+r.fail.join(' | ')),errors},{bad:[],errors:[]})
  if(!only)assert.equal(results.length,225)
})

// ---- the three gate-2 reproductions, on one database in two real pages
async function twoTabs(t){
  const errors=[],ctx=await context(errors)
  t.after(async()=>{await ctx.close();assert.deepEqual(errors,[],'no page errors')})
  const {d}=await seedOnce(),p=await ctx.page(),q=await ctx.page()
  await p.goto(html.href);await p.waitForSelector('body[data-ready="true"]')
  await restore(p,d)
  await load(p);await load(q)
  for(const x of [p,q])await x.waitForFunction(()=>geniePhoto.original&&geniePhoto.working)
  return {p,q,ctx,...await seedOnce()}
}

test('G2-B1: Remove stored photos after the other tab made a tool from the task removes that tool’s cover too',async t=>{
  const {p,q,ids}=await twoTabs(t)
  await deaf(p)
  await mode(q,'Make this reusable')
  // A batch run on this photo in tab two: its copy is derived from the photo too.
  await q.locator(`.photo-tool[data-item="${ids.K}"]`).getByRole('button',{name:'Run on this photo'}).click()
  await q.getByRole('button',{name:'Start batch (1)'}).click();await noticeIs(q,/^Batch done/)
  const run=(await dump(q)).tasks.find(([,r])=>r.run?.from===ids.T)[1]
  assert.ok(run.inputs.files[0].stored,'the batch holds a copy of the photo')
  await q.getByLabel('Tool name').fill('Made in tab two')
  await q.getByRole('button',{name:'Save tool'}).click();await noticeIs(q,/saved on this device/)
  const made=(await dump(q)).tools.find(([,t])=>t.name==='Made in tab two')[1]
  assert.equal(made.coverFrom,ids.T);assert.equal(made.cover,true)
  await go(p,'control');await openRow(p,T(ids))
  await p.locator(T(ids)).getByRole('button',{name:'Remove stored photos'}).click()
  assert.match(await p.locator('.photo-confirm').textContent(),/2 tool covers/,'the question counts the cover made in the other tab')
  await confirm(p,'Remove stored photos');await noticeIs(p,/^Removed/)
  const f=await dump(p)
  assert.deepEqual(f.blobs.map(([k])=>k).filter(k=>k.startsWith('cover/')),[],'no cover is left in storage')
  assert.ok(f.tools.every(([,t])=>!t.cover&&!t.coverFrom),'no tool says it has a cover')
  assert.deepEqual(audit(f),{orphans:[],dangling:[]})
  // Run on this photo copied T's photo into a batch: that copy and its results went too.
  const after=tasksOf(f).get(run.id)
  assert.ok(after.inputs.files.every(x=>!x.stored)&&after.run.items.every(i=>!i.out||i.out.removed),'the batch run on the photo lost its copy and result')
  assert.deepEqual((await keysOf(p,'orig/'+run.id+'/')).concat(await keysOf(p,'out/'+run.id+'/')),[])
})

test('G2-B2: an export in one tab, then size, mode and name changes in the other, keep the export, its bytes and the versions',async t=>{
  const {p,q,ids}=await twoTabs(t)
  await deaf(p)
  const was=photoOf(await dump(q),ids.T)
  await setSize(q,500);await q.waitForFunction(()=>geniePhoto.task?.params.size===500)
  const dl=q.waitForEvent('download');await q.getByRole('button',{name:'Export',exact:true}).click();await dl
  const mid=photoOf(await dump(q),ids.T)
  assert.equal(mid.outputs.length,was.outputs.length+1)
  // Tab one never heard: it still shows size 320 and the old outputs.
  assert.equal((await p.evaluate(()=>geniePhoto.task.outputs)),was.outputs.length)
  await setSize(p,260);await p.waitForFunction(()=>geniePhoto.task?.params.size===260)
  await mode(p,'Teach me');await p.waitForFunction(()=>geniePhoto.task?.mode==='teach')
  const n=p.getByLabel('Task name');await n.fill('Renamed in tab one');await n.press('Enter');await n.blur()
  await p.waitForFunction(()=>geniePhoto.task?.events>0)
  await sleep(300)
  const f=await dump(p),r=photoOf(f,ids.T)
  assert.deepEqual(r.outputs.map(outputKey),mid.outputs.map(outputKey),'the other tab’s export is kept')
  assert.deepEqual(r.versions.map(v=>v.n),mid.versions.map(v=>v.n),'the versions are kept')
  assert.deepEqual([r.inputs.params.size,r.mode,r.goal],[260,'teach','Renamed in tab one'],'and this tab’s changes landed on top')
  assert.deepEqual(lost(await (async()=>({...f,tasks:[[ids.T,mid]],tools:[]}))(),f),[])
  assert.deepEqual(audit(f),{orphans:[],dangling:[]},'the export’s bytes are still there and referred to')
  assert.equal(await p.evaluate(()=>geniePhoto.task.outputs),mid.outputs.length,'this tab now shows the stored record')
})

test('G2-B4: a task deleted in another tab, then every control on Photo and Local control in this tab: no error, plain words, nothing written back',{timeout:3_600_000},async()=>{
  const errors=[],{d,ids}=await seedOnce()
  const screens=[['photo','Show me'],['photo','Do it'],['photo','Teach me'],['photo','Make this reusable'],['control',null]]
  const ready=async(p,[page,m])=>{
    await restore(p,d);await load(p,page)
    if(m){await p.waitForFunction(()=>geniePhoto.original&&geniePhoto.working&&geniePhoto.transient.previewTimer===false);await mode(p,m)}
    else{await openRow(p,T(ids));await openRow(p,`details.photo-versions[data-task="${ids.T}"]`)}
    await sleep(150)
  }
  const pick=`e=>[...document.querySelectorAll('#content button,#content input:not([type=file]),#content summary')].filter(e=>!e.disabled&&e.getClientRects().length)`
  const keyOfJs=`e=>e.dataset?.key||(e.closest?.('[data-item]')?.dataset.item||'')+'|'+(e.getAttribute('aria-label')||e.textContent||'').trim().slice(0,80)`
  // Every control in every mode, and on Local control.
  const jobs=[]
  {
    const ctx=await context(errors),p=await ctx.page();await p.goto(html.href);await p.waitForSelector('body[data-ready="true"]')
    for(const s of screens){await ready(p,s)
      for(const c of await p.evaluate(([a,b])=>{const all=eval(a),keyOf=eval(b);return all().map(e=>({key:keyOf(e),tag:e.tagName,type:e.type||''}))},[pick,keyOfJs]))
        if(!/\|(Local control|Show \d+ more)/.test(c.key))jobs.push({s,c})}
    await ctx.close()
  }
  const total=jobs.length,bad=[]
  // Each tried once on a task that is already gone from storage.
  await pool(jobs,errors,2,async([p,q],{s,c})=>{
    p.removeAllListeners('filechooser');p.on('filechooser',fc=>fc.setFiles([]).catch(()=>{}))
    await ready(p,s);await deaf(p);await clearNotice(p)
    await load(q,'control');await openRow(q,T(ids))
    await q.locator(T(ids)).getByRole('button',{name:'Delete task'}).click();await confirm(q,'Delete task')
    await noticeIs(q,/^Deleted the task/)
    const found=await p.evaluate(([a,b,k])=>{const all=eval(a),keyOf=eval(b);const e=all().find(e=>keyOf(e)===k);e?.focus();return !!e},[pick,keyOfJs,c.key])
    if(!found)return bad.push(s.join(' ')+' '+c.key+': not found')
    if(c.tag==='INPUT'&&/text|number|search/.test(c.type)){await p.keyboard.press('Control+A');await p.keyboard.type('77');await p.keyboard.press('Enter')}
    else await p.keyboard.press(c.type==='checkbox'?'Space':'Enter')
    if(await asked(p)){await p.keyboard.press('Tab');await p.keyboard.press('Enter')}
    await quiet(p)
    const f=await dump(p),where=s.join(' ')+' '+c.key+': '
    if(tasksOf(f).has(ids.T))bad.push(where+'the deleted task was written back')
    const a=audit(f);if(a.orphans.length||a.dangling.length)bad.push(where+JSON.stringify(a))
  },({s,c},e)=>bad.push(s.join(' ')+' '+c.key+': threw '+e.message.split('\n')[0]),({s,c})=>s.join(' ')+' '+c.key)
  console.log('# G2-B4 controls tried after a delete elsewhere: '+total)
  assert.deepEqual({bad,errors},{bad:[],errors:[]},'no silent write-back and no page error after any control')
  assert.ok(total>=40,'every control, in every mode: '+total)
})

test('Sync: a tab hears the other’s export at once, and a task deleted elsewhere is said plainly with a way to start again',async t=>{
  const {p,q,ids}=await twoTabs(t)
  const was=await p.evaluate(()=>geniePhoto.task.outputs)
  await setSize(q,500);const dl=q.waitForEvent('download');await q.getByRole('button',{name:'Export',exact:true}).click();await dl
  await p.waitForFunction(n=>geniePhoto.task.outputs===n+1&&geniePhoto.task.params.size===500,was)
  assert.equal(await p.getByLabel('Size',{exact:true}).inputValue(),'500','the other tab’s settings are shown')
  await go(q,'control');await openRow(q,T(ids))
  await q.locator(T(ids)).getByRole('button',{name:'Delete task'}).click();await confirm(q,'Delete task')
  await p.locator('#photoGone').waitFor()
  assert.match(await p.locator('#photoGone').textContent(),/was deleted in another tab or window\. Nothing of it is stored here any more\./)
  assert.equal(await notice(p),'This task was deleted in another tab or window.')
  assert.equal((await p.evaluate(()=>geniePhoto.task)),null)
  await p.getByRole('button',{name:'Start a new task'}).focus();await p.keyboard.press('Enter')
  await p.locator('#photoGone').waitFor({state:'detached'})
  assert.notEqual(await p.evaluate(()=>document.activeElement.tagName),'BODY')
  // Local control in a third view follows too: the row is gone without a reload.
  assert.equal(await q.locator(T(ids)).count(),0)
})

// ---- focus: after every button on Photo and Local control, by keyboard (Enter)
// and by switch (Space), focus is on something real, never on the page body.
test('Focus walk: every button on Photo (four modes) and Local control, by keyboard and by switch, leaves focus on a control or the notice, never BODY',{timeout:3_600_000},async()=>{
  const errors=[],{d,ids}=await seedOnce()
  const screens=[['photo','Show me'],['photo','Do it'],['photo','Teach me'],['photo','Make this reusable'],['control',null]]
  const ready=async(p,[page,m])=>{
    await restore(p,d);await load(p,page)
    if(m){await p.waitForFunction(()=>geniePhoto.original&&geniePhoto.working&&geniePhoto.transient.previewTimer===false);await mode(p,m)}
    else for(const sel of [T(ids),`details.photo-task[data-task="${ids.B}"]`,`details.photo-task[data-task="${ids.P}"]`,`details.photo-versions[data-task="${ids.T}"]`])await openRow(p,sel)
    await sleep(150)
  }
  const keyOfJs=`e=>e.dataset?.key||(e.closest?.('[data-item]')?.dataset.item||'')+'|'+(e.getAttribute('aria-label')||e.textContent||'').trim().slice(0,80)`
  const list=p=>p.evaluate(src=>{const keyOf=eval(src);return [...document.querySelectorAll('#content button,#content summary')].filter(e=>!e.disabled&&e.getClientRects().length).map(keyOf)},keyOfJs)
  const jobs=[]
  {
    const ctx=await context(errors),p=await ctx.page();await p.goto(html.href);await p.waitForSelector('body[data-ready="true"]')
    for(const s of screens){await ready(p,s);for(const k of new Set(await list(p)))for(const how of ['Enter','Space'])jobs.push({s,k,how})}
    await ctx.close()
  }
  const total=jobs.length,bad=[]
  await pool(jobs,errors,1,async([p],{s,k,how})=>{
    p.removeAllListeners('filechooser');p.on('filechooser',fc=>fc.setFiles([]).catch(()=>{}))
    await ready(p,s)
    const found=await p.evaluate(([src,k])=>{const keyOf=eval(src);const e=[...document.querySelectorAll('#content button,#content summary')].find(e=>keyOf(e)===k);if(!e||e.disabled)return false;e.focus();return document.activeElement===e},[keyOfJs,k])
    if(!found)return bad.push(s.join(' ')+' '+k+' '+how+': not found')
    await p.keyboard.press(how)
    // A question: the destructive answer, reached by Tab, by the same key.
    if(await asked(p)){await p.keyboard.press('Tab');await p.keyboard.press(how)}
    await quiet(p)
    const at=await p.evaluate(()=>{const a=document.activeElement;return {tag:a?.tagName,id:a?.id,connected:!!a?.isConnected,text:(a?.textContent||'').trim().slice(0,40)}})
    if(at.tag==='BODY'||!at.connected)bad.push(s.join(' ')+' '+k+' '+how+': focus on '+at.tag)
  },({s,k,how},e)=>bad.push(s.join(' ')+' '+k+' '+how+': threw '+e.message.split('\n')[0]),({s,k,how})=>s.join(' ')+' '+k+' '+how)
  console.log('# focus walk presses '+total+', focus lost '+bad.length)
  assert.deepEqual({bad,errors},{bad:[],errors:[]})
  assert.ok(total>=100,'every button, two ways: '+total)
})

// G2-B3: where focus goes after the three deletes the review named, by keyboard and by pointer.
test('G2-B3: after Delete batch, Remove stored photos and Delete task, focus is on the next item in the list, or the notice; never BODY',async t=>{
  const errors=[],ctx=await context(errors),{d,ids}=await seedOnce()
  t.after(async()=>{await ctx.close();assert.deepEqual(errors,[],'no page errors')})
  const p=await ctx.page();await p.goto(html.href);await p.waitForSelector('body[data-ready="true"]')
  const at=()=>p.evaluate(()=>{const a=document.activeElement;return {tag:a.tagName,id:a.id,text:(a.textContent||'').trim().slice(0,60),list:a.closest('[data-list]')?.dataset.list??null,item:a.closest('[data-item]')?.dataset.item??null}})
  const seen=[]
  for(const how of ['keyboard','pointer']){
    const use=async loc=>{if(how==='keyboard'){await loc.focus();await p.keyboard.press('Enter')}else await loc.click()}
    const yes=async name=>{const c=p.locator('.photo-confirm');await c.waitFor();if(how==='keyboard'){await p.keyboard.press('Tab');await p.keyboard.press('Enter')}else await c.getByRole('button',{name,exact:true}).click();await c.waitFor({state:'detached'})}
    // Delete batch B on Photo: focus moves to the next batch's first button.
    await restore(p,d);await load(p,'photo')
    await use(p.locator(`.photo-batch[data-run="${ids.B}"]`).getByRole('button',{name:'Delete batch'}));await yes('Delete batch')
    await noticeIs(p,/^Deleted the task/);await quiet(p)
    let a=await at();seen.push(['Delete batch',how,a])
    assert.ok(a.list==='batches'&&a.item===ids.P,how+' Delete batch: focus on the next batch, got '+JSON.stringify(a))
    // Remove stored photos on T in Local control: the same row's next button.
    await restore(p,d);await load(p,'control');await openRow(p,T(ids))
    await use(p.locator(T(ids)).getByRole('button',{name:'Remove stored photos'}));await yes('Remove stored photos')
    await noticeIs(p,/^Removed/);await quiet(p)
    a=await at();seen.push(['Remove stored photos',how,a])
    assert.ok(a.item===ids.T&&a.tag==='BUTTON',how+' Remove stored photos: focus stays in that task, got '+JSON.stringify(a))
    // Delete task T: the next record in the list.
    await restore(p,d);await load(p,'control');await openRow(p,T(ids))
    await use(p.locator(T(ids)).getByRole('button',{name:'Delete task'}));await yes('Delete task')
    await noticeIs(p,/^Deleted the task/);await quiet(p)
    a=await at();seen.push(['Delete task',how,a])
    assert.ok(a.tag!=='BODY'&&(a.list||a.id==='notice'),how+' Delete task: focus on the next record or the notice, got '+JSON.stringify(a))
    // The last batch goes: nothing is left in the list, so the notice, which says what was done.
    await restore(p,d);await load(p,'photo')
    for(const id of [ids.B,ids.P]){await use(p.locator(`.photo-batch[data-run="${id}"]`).getByRole('button',{name:'Delete batch'}));await yes('Delete batch');await noticeIs(p,/^Deleted the task/);await quiet(p);await clearNotice(p)}
    a=await at();seen.push(['Delete last batch',how,a])
    assert.equal(a.id,'notice',how+' Delete last batch: focus on the notice, got '+JSON.stringify(a))
  }
  console.log('# focus after deletes '+JSON.stringify(seen.map(([w,h,a])=>w+' '+h+' → '+(a.id||a.tag+' '+a.text))))
})

// ---- gate-2 should-fixes, each failing on the gate-2 code
test('G2-SF-1: Escape while a question is still being prepared leaves nothing asking',async t=>{
  const {p,ids}=await twoTabs(t)
  for(const [page,at,name] of [['photo',`.photo-batch[data-run="${ids.B}"]`,'Delete batch'],['control',null,'Delete all tasks, photos and tools']]){
    await go(p,page)
    await p.evaluate(()=>{window.__slowKeys=500})
    await (at?p.locator(at):p).getByRole('button',{name}).click()
    await p.evaluate(()=>document.dispatchEvent(new KeyboardEvent('keydown',{key:'Escape',bubbles:true})))
    await sleep(900);await p.evaluate(()=>{window.__slowKeys=0})
    assert.equal(await p.locator('.photo-confirm').count(),0,name+': no question appears later')
    assert.equal((await p.evaluate(()=>geniePhoto.transient.asking)),false,name+': nothing is left asking')
  }
})

test('G2-SF-2: a full disk while changing the size puts the field back to the stored value',async t=>{
  const {p}=await twoTabs(t)
  await p.evaluate(()=>{window.__quotaTasks=true})
  await sizeField(p).fill('1600');await sizeField(p).press('Enter');await sizeField(p).blur()
  await noticeIs(p,/full|space/i)
  await p.evaluate(()=>{window.__quotaTasks=false})
  assert.equal(await sizeField(p).inputValue(),'320','the field shows what is stored, not the unsaved 1600')
  assert.equal((await p.evaluate(()=>geniePhoto.task.params.size)),320)
})

test('G2-SF-3: in every question Keep it is the primary button and the destructive one is not',async t=>{
  const {p,ids}=await twoTabs(t)
  await p.locator(`.photo-batch[data-run="${ids.B}"]`).getByRole('button',{name:'Delete batch'}).click()
  const c=p.locator('.photo-confirm');await c.waitFor()
  assert.deepEqual(await c.locator('button').evaluateAll(b=>b.map(x=>[x.textContent,x.classList.contains('primary')])),[['Keep it',true],['Delete batch',false]])
  const look=await c.locator('button').evaluateAll(b=>b.map(x=>{const s=getComputedStyle(x);return s.backgroundColor+'|'+s.borderColor}))
  assert.notEqual(look[0],look[1],'the two do not look alike')
})

test('G2-SF-4: tool covers are closed on Local control after Remove stored photos, Delete tool and Delete everything',async t=>{
  const {p,ids}=await twoTabs(t)
  for(const step of ['revoke','tool','all']){
    await restore(p,(await seedOnce()).d);await load(p);await p.waitForFunction(()=>geniePhoto.original)
    await mode(p,'Make this reusable');await p.waitForFunction(()=>geniePhoto.covers.shown===1)
    await go(p,'control')
    if(step==='revoke'){await openRow(p,T(ids));await p.locator(T(ids)).getByRole('button',{name:'Remove stored photos'}).click();await confirm(p,'Remove stored photos')}
    if(step==='tool'){await p.locator(`#controlTools [data-item="${ids.K}"]`).getByRole('button',{name:'Delete tool'}).click();await confirm(p,'Delete tool')}
    if(step==='all'){await p.getByRole('button',{name:'Delete all tasks, photos and tools'}).click();await confirm(p,'Delete everything')}
    await quiet(p)
    const c=await p.evaluate(()=>geniePhoto.covers)
    assert.equal(c.shown,0,step+': no cover bitmap held');assert.equal(c.opened,c.closed,step+': every opened cover closed')
  }
})

test('G2-SF-5: the photo line agrees with the canvas after a removal; Local control re-measures its space; Download results on a batch deleted elsewhere says so in plain words',async t=>{
  const {p,q,ids}=await twoTabs(t)
  // (3) Download results on a batch another tab deleted.
  await deaf(p)
  await go(q,'photo')
  await q.locator(`.photo-batch[data-run="${ids.B}"]`).getByRole('button',{name:'Delete batch'}).click();await confirm(q,'Delete batch')
  await noticeIs(q,/^Deleted the task/)
  await p.locator(`.photo-batch[data-run="${ids.B}"]`).getByRole('button',{name:/^Download results/}).click()
  assert.equal(await noticeIs(p,/batch/),'This batch is no longer on this device (deleted in another tab or window): nothing to download.')
  // (2) Local control measures again after a removal.
  await p.evaluate(()=>{window.__noSync=false})
  await go(p,'control');await openRow(p,T(ids))
  const n=await p.evaluate(()=>window.__estimates)
  await p.locator(T(ids)).getByRole('button',{name:'Remove stored photos'}).click();await confirm(p,'Remove stored photos')
  await noticeIs(p,/^Removed/);await quiet(p)
  assert.ok(await p.evaluate(n=>window.__estimates>n,n),'Space used is measured again')
  // (1) On Photo the line under the picture says the same as the picture.
  await go(p,'photo');await mode(p,'Show me')
  assert.match(await p.locator('#photoBefore').textContent(),/^Stored original removed: photo-1200x900\.jpg \(1200 × 900\)\. Choose a photo to work on it again\.$/)
})
