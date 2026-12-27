// Charter: 1A, 3A, 3B, 4B, M4 (HANDSFREE_LEVEL = H0).
// Stage 1B, "one task becomes a tool". The Photo page (items 7–10) and the
// Local control page (item 11). One task record drives all four modes.
// On file:// runs offline with IndexedDB (task-store.mjs) and zero network;
// on loopback HTTP with HIVE Coordinator mirrors tasks/batches/Forge tiles to HIVE SQLite + DBOS.
//
// One owner, one reset: rest(reason) is the only way the page's in-flight
// state comes to rest (the rub pointer, the rub mask and brush, the preview
// timer and any preview being drawn, the viewer's pending frame, an open
// confirmation). Every exit reaches it: page change, motion or contrast
// change, mode switch, the tab hiding, pointercancel or lost capture, a width
// resize, and Escape (which goes home, a page change). It calls
// engine.cancel(), so a rub stroke or a preview begun before the exit is stale
// and dropped. Blur of the photo ends a pointer stroke and hides the keyboard
// brush, but keeps what was revealed, so a keyboard user can tab to the buttons.
// The batch runner is a job, not a gesture: exits do not stop it; Pause does.
//
// The database is the truth; another tab can change it at any time. One write
// path: commit() reads the stored record inside the write's own transaction,
// applies this action to it (a change of the stored state, never a
// replacement by this tab's copy), writes it with any photo bytes, and only then takes the
// written record as the tab's task. Each write raises the record's rev. An
// action whose meaning depends on what this tab saw (export, keep a version,
// a tool cover, Run on this photo) checks that against the stored state in
// the same transaction and, if another tab changed it, writes nothing, says
// so and shows the stored state. Deletes and revokes decide what to remove
// from the database inside one transaction (task-store purge). Tabs tell each
// other of every write (BroadcastChannel) and reload from the database.
// Focus is restored by identity after any redraw: the control with the same
// key, else the next one in the same list, else the notice.
import {PHOTO} from './photo-settings.mjs'
import {inspect,readParams,defaultParams,plan,decode,render,outName,safeBase,zip,sha256,FITS,FORMATS} from './photo-ops.mjs'
import {createRecord,addEvent,authorize,revoke,setParams,setMode,keepVersion,restoreVersion,readRecord,toLines,newId,cleanName,doneCount,MODES,MODE_NAMES} from './task-record.mjs'
import {memoryStore,openStore,DELETE} from './task-store.mjs'
import {createRunner,inKey} from './task-batch.mjs'
import {createViewer} from './photo-view.mjs'
import {el,p,h,row,button,choice,say,download,fileActionsAllowed,store as keep,restored} from './controls.mjs'

const KB=n=>n<1024*1024?(n/1024).toFixed(n<10240?1:0)+' KB':(n/1048576).toFixed(1)+' MB'
const FIT_NAMES={long:'Long edge (px)',width:'Width (px)',height:'Height (px)',percent:'Percent'}
const EDITABLE=['size','format','quality','crop']
// The connected worker has lower decode limits than the browser-only editor.
const LIVE_INPUT={maxBytes:16*1024*1024,maxPixels:20e6}
export function liveControlAction(task){
  if(task.kind==='audio')return null
  if(task.kind==='intent')return ['queued','running'].includes(task.state??task.run?.state)?'cancel':null
  if(task.recovery?.revoked||task.run?.state==='revoked'||task.authorized?.some(a=>a.revoked!=null))return null
  return 'revoke'
}
const plural=(n,word)=>n+' '+word+(n===1?'':'s')
// FNV-1a over the settings: the same edit of the same photo is one export.
const hashOf=s=>{let x=0x811c9dc5;for(let i=0;i<s.length;i++){x^=s.charCodeAt(i);x=Math.imul(x,16777619)}return (x>>>0).toString(36)}
// A storage failure in plain words, with what the person can do about it.
export const storageWords=(e,what='Not saved')=>what+(e?.name==='QuotaExceededError'?': this device has no room left for it.':': this browser could not store it.')+
  ' Free space by deleting tasks or results on Local control, then try again.'
export function readTool(t){
  if(t===null||typeof t!=='object'||t.v!==1||typeof t.id!=='string'||t.id.length>64||typeof t.name!=='string'||!t.name||t.name.length>PHOTO.records.toolNameMax)throw Error('Invalid tool')
  if(!Array.isArray(t.editable)||t.editable.some(k=>!EDITABLE.includes(k))||typeof t.cover!=='boolean')throw Error('Invalid tool')
  // coverFrom: the task whose photo the cover was made from (revoking that task removes the cover).
  const from=Object.hasOwn(t,'coverFrom')?t.coverFrom:null
  if(from!==null&&(typeof from!=='string'||from.length>64))throw Error('Invalid tool')
  const tileId=Object.hasOwn(t,'tileId')?t.tileId:null
  if(tileId!==null&&(typeof tileId!=='string'||!/^tile-[a-zA-Z0-9_-]{1,59}$/.test(tileId)))throw Error('Invalid Forge tile ID')
  return {v:1,id:t.id,tileId,name:t.name,params:readParams(t.params),editable:[...new Set(t.editable)],cover:t.cover,coverFrom:t.cover?from:null,created:+t.created||0}
}
// Prose for the readouts, from the real numbers.
export function describeParams(q){
  const fit=q.fit==='percent'?q.size+'%':(q.fit==='long'?'long edge ':q.fit+' ')+q.size+' px'
  return 'Resize to '+fit+' · '+q.format.toUpperCase()+(q.format==='png'?'':' '+Math.round(q.quality*100)+'%')+
    (q.crop?' · crop '+Math.round(q.crop.width*100)+'% × '+Math.round(q.crop.height*100)+'%':' · no crop')+(q.enlarge?' · may enlarge':'')
}
// The side Teach me asks for: never the one the settings already give.
export function teachAsk(q,c){
  const ask=q.fit==='width'?'height':q.fit==='height'?'width':q.fit==='long'?(c.w>=c.h?'height':'width'):'height'
  return ask
}
const ORIENT={1:'upright',2:'mirrored',3:'upside down',4:'mirrored upside down',5:'turned and mirrored',6:'turned a quarter right',7:'turned and mirrored',8:'turned a quarter left'}

export function createPhoto({doc=globalThis.document,view=globalThis}={}){
  let api=null,engine=null,db=memoryStore(),storeNote='',rec=null,tools=[],runner=null
  let original=null   // {blob,bitmap,info} for rec's photo
  let working=null    // {blob,bitmap,plan,key}
  let viewer=null,nodes={},previewTimer=0,previewToken=0,rubbing=null,pickToken=0,exporting=null,asking=null,covers=[]
  let goneGoal='',lastSpot=null,bc=null,controlRefill=null
  const resets=Object.create(null),coverCount={opened:0,closed:0}
  const onPhoto=()=>api?.state.page==='photo'
  const reading=()=>doc.documentElement.dataset.hgReading==='plain'?'plain':'standard'
  const liveCoord=()=>!!api?.coordinator?.isLive?.()
  let liveTasks=[],liveTiles=[],liveControlBox=null,liveChain=Promise.resolve(),snapshotToken=0
  const liveTaskIds=new Map()
  const serializeLive=fn=>{liveChain=liveChain.then(fn,fn);return liveChain}
  async function ensureLiveTask(source){
    if(!liveCoord())return null
    // A second photo is a separate task. Never append its files to the last task in a snapshot.
    if(liveTaskIds.has(source.id))return liveTaskIds.get(source.id)
    const linked=liveTasks.find(t=>t.kind==='photo'&&t.id===source.coordinatorTaskId)
    if(linked)return linked.id
    const res=await api.coordinator.createTask({
      goal:source.goal,
      mode:source.mode,
      role_id:'image',
      params:source.inputs.params,
      kind:'photo',
    })
    const id=res.task.id
    const saved=await db.update('tasks',source.id,r=>r&&({...r,coordinatorTaskId:id}))
    if(!saved)throw Error('The photo task was deleted before it could be linked.')
    liveTaskIds.set(source.id,id)
    return id
  }
  const mirror=(source,fields)=>serializeLive(async()=>api.coordinator.patchTask(await ensureLiveTask(source),fields))
  async function syncLiveSnapshot(redrawTiles=true){
    if(!liveCoord())return
    const token=++snapshotToken
    try{
      const snap=await api.coordinator.snapshot()
      if(token!==snapshotToken)return
      liveTasks=snap.tasks||[]
      liveTiles=snap.tiles||[]
      if(onPhoto()){
        renderBatches()
        if(redrawTiles&&(shownMode||rec?.mode)==='reuse'&&nodes.section?.isConnected){
          if(renderedTileIds!==liveTiles.map(t=>t.id).join(','))renderMode()
          else updateTileStatus()
        }
      }
      if(liveControlBox?.isConnected)renderLiveControlSection(liveControlBox)
    }catch{}
  }
  let renderedTileIds=''
  function tileStatus(tile){
    const tested=liveTasks.some(t=>(t.tile_id===tile.id||t.id===tile.source_task_id)&&t.run?.state==='done'&&t.outputs?.length&&
      t.run.items?.every(item=>item.status==='done')&&
      JSON.stringify(readParams(t.run.params))===JSON.stringify(readParams(tile.params)))
    return (tested?'Exported with these saved settings':'No completed export with these saved settings')+' · '+tile.id
  }
  function updateTileStatus(){
    for(const node of nodes.section.querySelectorAll('[data-tile-status]')){
      const tile=liveTiles.find(t=>t.id===node.dataset.tileStatus)
      if(tile)node.textContent=tileStatus(tile)
    }
  }

  // ---- the one write path for the open task
  let chain=Promise.resolve()
  const serial=job=>{const step=chain.then(job);chain=step.catch(()=>{});return step}
  // Tasks this tab has read or written. One that has since gone from storage
  // was deleted elsewhere (another tab): it is never written back to life.
  const known=new Set()
  const CHOSEN=Symbol('chosen elsewhere')
  // fn changes the stored record (return false: nothing to do). need(stored,
  // ...also) returns why this action no longer fits the stored state, or
  // nothing. target is the tab's task, or a new task to create. Returns true
  // (written), null (nothing to do) or false (not written; the reason has been
  // said, so a caller adds nothing over it).
  function commit(fn,{extra=[],need=null,also=[],adopt=null,what='Not saved',target=rec}={}){
    return serial(async()=>{
      if(!target)return null
      const id=target.id
      let outcome='none',why=null,stored=null,next
      try{
        next=await db.update('tasks',id,(cur,...more)=>{
          let r
          if(cur===undefined){if(known.has(id)){outcome='gone';return}r=structuredClone(target)}
          else{try{r=readRecord(structuredClone(cur))}catch{outcome='bad';return}stored=structuredClone(r)}
          const m=need?.(r,...more)
          if(m){outcome='refused';why=m;return}
          if(fn(r,...more)===false){outcome='none';return}
          r.rev=(cur?.rev??0)+1;outcome='ok'
          return r
        },r=>typeof extra==='function'?extra(r):extra,{with:also})
      }catch(e){say(storageWords(e,what));return false}
      if(outcome==='gone'){if(rec?.id===id)gone();say('This task was deleted in another tab or window: nothing was saved.');return false}
      if(outcome==='bad'){say('This task’s stored record is damaged: nothing was saved.');return false}
      if(outcome==='refused'){
        if(stored&&rec?.id===id&&stored.rev!==rec.rev)take(stored)
        if(why!==CHOSEN)say(why)
        return why===CHOSEN?CHOSEN:false
      }
      if(outcome==='none'){if(stored&&rec?.id===id&&stored.rev!==rec.rev)take(stored);return null}
      known.add(id)
      if(adopt)adopt(next)
      else if(rec?.id===id)take(next,false)
      tell({task:id})
      return true
    })
  }
  // The stored record becomes the tab's task. A photo removed or replaced
  // elsewhere is let go here, and the replacement read from storage.
  function take(next,redraw=true){
    const was=original?.info,f=next.inputs.files[0]
    rec=next;keep('photoTask',next.id);known.add(next.id)
    const same=!!was&&!!f&&f.stored&&f.id===was.id
    if(!same&&was){drop();if(onPhoto())redraw=true}
    if(!same&&f?.stored)loadOriginal(next).then(()=>{if(original&&rec===next)redrawPhoto()})
    if(redraw)redrawPhoto()
  }
  // This tab's task was deleted elsewhere: say it plainly, and offer a new one.
  function gone(){
    goneGoal=rec?.goal||'This task'
    drop();rec=null;keep('photoTask',null)
    redrawPhoto()
  }
  async function loadOriginal(r){
    const f=r.inputs.files[0]
    if(!f?.stored)return
    const blob=await db.get('blobs',inKey(r.id,f.id)).catch(()=>null)
    let bitmap=null
    if(blob)try{bitmap=await decode(blob)}catch{}
    if(!bitmap)return
    if(rec?.id!==r.id||rec.inputs.files[0]?.id!==f.id||original){bitmap.close?.();return}
    original={blob,bitmap,info:f}
  }
  // ---- tabs tell each other what changed; each reloads from storage
  const tell=m=>{try{bc?.postMessage(m)}catch{}}
  function heard(m){
    if(view.__noSync||!m||typeof m!=='object')return
    if(m.all||(m.task&&m.task===rec?.id))reloadTask()
    if(m.all||m.tool||m.task)refreshTools().then(changed=>{if(changed&&onPhoto()&&(shownMode||rec?.mode)==='reuse')renderMode()})
    if(onPhoto())renderBatches()
    controlRefill?.()
  }
  function reloadTask(){
    return serial(async()=>{
      const id=rec?.id
      if(!id)return
      const r=await db.get('tasks',id).catch(()=>null)
      if(rec?.id!==id)return
      if(r===undefined||r===null){if(known.has(id)){gone();say('This task was deleted in another tab or window.')}return}
      let ok;try{ok=readRecord(r)}catch{return}
      if(ok.rev!==rec.rev)take(ok)
    })
  }
  let toolsKey=''
  async function refreshTools(){
    const ok=[]
    for(const t of await db.all('tools').catch(()=>[]))try{ok.push(readTool(t))}catch{}
    tools=ok.sort((a,b)=>b.created-a.created)
    const k=JSON.stringify(tools.map(t=>[t.id,t.cover,t.tileId]))
    const changed=k!==toolsKey;toolsKey=k
    return changed
  }
  function closeCovers(){for(const b of covers){b.close?.();coverCount.closed++}covers=[]}

  // ---- focus by identity: a redraw never leaves the person on nothing
  const FOCUSABLE='button,input:not([type=file]),select,textarea,summary,[tabindex="0"]'
  const keyOf=e=>e.dataset?.key||(e.closest?.('[data-item]')?.dataset.item||'')+'|'+(e.getAttribute('aria-label')||e.textContent||'').trim().slice(0,80)
  const usable=e=>!e.disabled&&!e.hidden&&e.getClientRects().length>0
  const focusables=root=>[...root.querySelectorAll(FOCUSABLE)].filter(usable)
  function spotOf(e){
    const root=doc.getElementById('content')
    if(!e||!root?.contains(e))return null
    const list=e.closest('[data-list]'),all=list?focusables(list):[],i=all.indexOf(e)
    return {key:keyOf(e),list:list?.dataset.list??null,after:i<0?[]:all.slice(i+1).map(keyOf),before:i<0?[]:all.slice(0,i).reverse().map(keyOf)}
  }
  function land(spot){
    const a=doc.activeElement
    if(!spot||(a&&a!==doc.body&&a.isConnected))return
    const root=doc.getElementById('content'),now=root?focusables(root):[]
    const find=k=>now.find(e=>keyOf(e)===k)
    const to=find(spot.key)||spot.after.map(find).find(Boolean)||spot.before.map(find).find(Boolean)
    if(to)return to.focus()
    // Nothing near is left: the notice, which says what happened.
    const n=doc.getElementById('notice')
    if(n){n.tabIndex=-1;n.focus()}
  }
  const settle=()=>land(lastSpot)
  // Every list and section redraw goes through here, background ones too.
  function swap(box,kids){box.replaceChildren(...kids);settle()}
  function redrawPhoto(){
    const content=doc.getElementById('content')
    if(!onPhoto()||!content)return
    viewer?.release();closeAsk()
    content.replaceChildren(...panel())
    settle()
  }

  // ---- the one reset
  function rest(reason){
    resets[reason]=(resets[reason]||0)+1
    rubbing=null
    clearTimeout(previewTimer);previewTimer=0;previewToken++
    viewer?.reset()
    nodes.showOriginal?.setAttribute('aria-pressed','false')
    closeAsk()
    engine?.cancel()
  }
  let wasOn=false,wasCalm=false,wasContrast=false,wasPage=null
  function sync(){
    const on=onPhoto(),calm=!!api?.state.reduced,contrast=!!api?.state.contrast,page=api?.state.page??null
    if(page!==wasPage){closeAsk();wasPage=page;if(page!=='photo')closeCovers()}
    if(wasOn!==on||(on&&(wasCalm!==calm||wasContrast!==contrast))){
      rest(wasOn!==on?'page':wasCalm!==calm?'motion':'contrast')
      // Still on Photo: the working copy is drawn again from the current state.
      if(on&&wasOn)schedulePreview()
    }
    wasOn=on;wasCalm=calm;wasContrast=contrast
  }
  function transient(){
    return {rubbing:!!rubbing,revealed:viewer?.stats.revealed??0,original:viewer?.stats.original??false,cursor:viewer?.stats.cursor??false,
      previewTimer:!!previewTimer,frame:viewer?.stats.raf??false,asking:!!asking,exporting:!!exporting}
  }

  // ---- confirmation before anything is deleted: in the page, in glyph
  // chrome, one at a time. "Keep it" has focus, so Enter keeps. Any exit
  // closes it (rest, a page change, the tab hiding).
  function closeAsk(){
    if(!asking)return
    const a=asking;asking=null
    // The batch list waits while a question is open in it: refresh it now.
    const held=nodes.batch?.contains?.(a.box)
    a.box.remove()
    if(held)queueMicrotask(renderBatches)
  }
  function ask(trigger,{title,lose,yes,act,after=()=>{}}){
    // The page moved on while the question was being worded: ask nothing.
    if(!trigger.isConnected)return
    closeAsk()
    const holder=trigger.closest('.row')||trigger
    // Where the person was: focus comes back to it, or to the next item, after the redraw.
    const spot=spotOf(trigger)
    const keepIt=button('Keep it',()=>{closeAsk();lastSpot=spot;if(trigger.isConnected)trigger.focus();else settle()},'primary')
    const go=button(yes,async()=>{
      if(go.disabled)return
      go.disabled=keepIt.disabled=true
      let res
      try{res=await act()}catch(e){res={ok:false,message:storageWords(e,'Nothing was deleted')}}
      if(asking?.box===box)closeAsk()
      lastSpot=spot
      say(res.message)
      await after()
      settle()
    },'danger')
    const box=el('fieldset',{className:'hold-frame photo-confirm','aria-label':title},el('legend',{},title),p(lose),row(keepIt,go))
    box.setAttribute('role','group')
    holder.after(box)
    asking={box}
    keepIt.focus()
    lastSpot=spot
  }

  // ---- storage and recovery
  async function open(){
    try{db=await openStore()}catch{db=memoryStore();storeNote='Local storage is unavailable: tasks last for this session only.'}
    await refreshTools()
    runner=createRunner({store:db,work,onChange:batchChanged})
    if(db.kind==='indexeddb'&&typeof view.BroadcastChannel==='function'){bc=new view.BroadcastChannel('hexgenie-tasks');bc.onmessage=e=>heard(e.data)}
    const id=restored('photoTask',s=>{const v=JSON.parse(s);if(typeof v!=='string')throw 0;return v},null)
    if(id)await load(id,false)
    if(liveCoord())await syncLiveSnapshot()
    // A batch that was running when the page closed is interrupted, not lost.
    const waiting=(await records()).filter(r=>r.kind==='batch'&&r.run.state!=='done'&&r.inputs.files.some(f=>f.stored))
    return waiting.length?'An unfinished batch is waiting on Photo: '+doneCount(waiting[0].run)+' of '+waiting[0].run.items.length+' exported.':''
  }
  async function records(){
    const out=[]
    for(const r of await db.all('tasks').catch(()=>[]))try{out.push(readRecord(r))}catch{}
    return out.sort((a,b)=>b.updated-a.updated)
  }
  async function load(id,show=true){
    const r=await db.get('tasks',id).catch(()=>null)
    let ok=null
    try{ok=r&&readRecord(r)}catch{}
    if(!ok||ok.kind!=='photo'){keep('photoTask',null);return false}
    drop();rec=ok;goneGoal='';keep('photoTask',rec.id);known.add(rec.id)
    await commit(x=>{addEvent(x,'opened',{at:'recovery',mode:x.recovery.mode,step:x.recovery.step})})
    if(!rec||rec.id!==ok.id)return false
    await loadOriginal(rec)
    if(show)redrawPhoto()
    return true
  }
  function drop(){previewToken++;viewer?.release();original?.bitmap?.close?.();working?.bitmap?.close?.();original=working=null}
  const draft=()=>createRecord({goal:'Resize a photo',params:defaultParams(),preferences:{reading:reading()}})
  // A task in memory only, until its first change is written.
  function fresh(){
    drop()
    goneGoal=''
    rec=draft()
    keep('photoTask',rec.id)
    return rec
  }

  // ---- choosing a photo: untrusted bytes, checked by content
  async function choose(file){
    if(!file)return
    // Only the latest pick counts: an earlier one still decoding is dropped.
    const mine=++pickToken
    if(file.size>PHOTO.input.maxBytes)return say('That file is '+KB(file.size)+'. The limit is '+KB(PHOTO.input.maxBytes)+'.')
    const bytes=new Uint8Array(await file.arrayBuffer())
    const info=inspect(bytes)
    if(!info.ok)return say(info.reason)
    let bitmap
    try{bitmap=await decode(file)}catch{return mine===pickToken&&say('This photo could not be decoded. It may be damaged.')}
    const hash=await sha256(bytes)
    if(mine!==pickToken){bitmap.close?.();return}
    const id=newId('f'),name=cleanName(file.name,300)||'photo'
    const f={id,name,type:info.type,bytes:file.size,width:bitmap.width,height:bitmap.height,orientation:info.orientation,gps:info.gps,
      metadata:info.metadata,sha256:hash,stored:true,decoderAgrees:bitmap.width===info.width&&bitmap.height===info.height}
    // The record and the stored copy are written together, or neither is. A
    // task that has no photo yet takes it; one that has a photo (here, or
    // chosen in another tab meanwhile) is kept, and the photo opens as a new task.
    const put=r=>{
      r.inputs.files=[f]
      r.goal=cleanName('Resize '+name)
      authorize(r,'read-file',name);authorize(r,'store-copy',name)
      addEvent(r,'photo',{name,width:f.width,height:f.height,type:f.type,orientation:f.orientation,gps:f.gps})
      r.recovery.step='edit'
    }
    const opts=target=>({target,extra:r=>[{s:'blobs',k:inKey(r.id,id),v:file}],need:r=>r.inputs.files.length?CHOSEN:null,
      adopt:r=>{drop();rec=r;goneGoal='';keep('photoTask',r.id);original={blob:file,bitmap,info:r.inputs.files[0]}},what:'This photo was not opened'})
    let ok=await commit(put,opts(rec&&!rec.inputs.files.length?rec:draft()))
    if(ok===CHOSEN)ok=await commit(put,opts(draft()))
    if(ok!==true){bitmap.close?.();return}
    if(liveCoord()){
      const source=rec
      await serializeLive(async()=>{
        const tid=await ensureLiveTask(source)
        await api.coordinator.patchTask(tid,{goal:source.goal,mode:source.mode,params:source.inputs.params})
        await api.coordinator.uploadFile(tid,f.name,bytes)
        await syncLiveSnapshot()
      }).catch(e=>say('Opened in this browser. Coordinator upload failed. '+e.message))
    }
    redrawPhoto()
    api.signal('steps','Photo ready. The original stays untouched.',{value:.5})
  }

  // ---- the working copy, redrawn after each change
  function schedulePreview(){
    clearTimeout(previewTimer)
    previewTimer=setTimeout(preview,PHOTO.previewDelayMs)
  }
  async function preview(){
    previewTimer=0
    if(!original||!rec||!onPhoto())return
    const token=++previewToken,ticket=engine.generation,params=rec.inputs.params
    const pl=plan(original.bitmap,params),key=hashOf(original.info.sha256+JSON.stringify(params))
    if(working?.key===key)return showWorking()
    if(pl.tooBig){working?.bitmap?.close?.();working=null;viewer?.set({original:original.bitmap,rect:pl.crop,working:null});return readouts('The result would be '+pl.width+' × '+pl.height+': larger than this device handles. Choose a smaller size.')}
    let blob,bitmap
    try{blob=await render(original.bitmap,pl,params);bitmap=await decode(blob)}
    catch(e){if(token!==previewToken||ticket!==engine.generation)return;return readouts(e.message)}
    // Stale: another change, an exit, or another page since this began.
    if(token!==previewToken||ticket!==engine.generation||!onPhoto()){bitmap.close?.();return}
    working?.bitmap?.close?.()
    working={blob,bitmap,plan:pl,key}
    showWorking()
  }
  function showWorking(){
    viewer?.title('Working copy · '+working.plan.width+' × '+working.plan.height)
    viewer?.set({original:original.bitmap,rect:working.plan.crop,working:working.bitmap})
    readouts()
  }
  // Every readout is drawn from the task and the working copy as they are now.
  function readouts(problem=''){
    if(!nodes.before)return
    const f=original?.info,q=rec?.inputs.params||defaultParams(),gone=rec?.inputs.files[0]
    nodes.before.textContent=f?'Original · '+f.name+' · '+f.width+' × '+f.height+' '+f.type.toUpperCase()+' · '+KB(f.bytes)+
      (f.orientation!==1?' · stored '+ORIENT[f.orientation]+', shown upright':'')+(f.gps?' · has a location (GPS)':''):
      gone&&!gone.stored?'Stored original removed: '+gone.name+' ('+gone.width+' × '+gone.height+'). Choose a photo to work on it again.':'No photo yet.'
    nodes.after.textContent=problem||(working?'Working copy · '+working.plan.width+' × '+working.plan.height+' '+q.format.toUpperCase()+' · '+KB(working.blob.size)+
      (working.plan.kept?' · kept at its size (enlarging is off)':'')+' · pixels only: location, camera details and all other metadata are left out'+
      (q.format==='png'?'':' (the browser adds its own standard sRGB colour profile to a '+q.format.toUpperCase()+')'):'')
    if(nodes.effects&&f){
      const pl=plan(original.bitmap,q)
      nodes.effects.textContent=f.width+' × '+f.height+' → '+pl.width+' × '+pl.height+' · '+describeParams(q)
    }
    if(nodes.summary)nodes.summary.textContent=describeParams(q)
    // Controls that cannot act are off, not silently live.
    for(const b of nodes.compare||[])b.disabled=!working
    for(const b of nodes.needPhoto||[])b.disabled=!original
    stamp()
    // A control turned off under the person's focus: put them somewhere real.
    settle()
  }

  // What this tab made from (its photo, its settings) against what is stored now.
  function changedPhoto(r,verb){
    const f=r.inputs.files[0]
    return !f||!original||f.id!==original.info.id||!f.stored?'This task’s photo was removed or replaced in another tab or window, so nothing was '+verb+'. It now shows what is stored.':null
  }
  const changedParams=(r,params,verb)=>JSON.stringify(r.inputs.params)!==JSON.stringify(params)?
    'This task’s settings were changed in another tab or window, so nothing was '+verb+'. It now shows the stored settings: check them and try again.':null

  // ---- exports: a stored result under a fixed key, then a download
  // One export at a time: a second tap while one is being made waits for it.
  function exportNow(why='export'){
    if(!exporting)exporting=exportOnce(why).finally(()=>{exporting=null})
    return exporting
  }
  async function exportOnce(why){
    if(!original||!rec){say('Choose a photo first.');return false}
    clearTimeout(previewTimer);previewTimer=0
    const params=rec.inputs.params,pl=plan(original.bitmap,params),key='out/'+rec.id+'/'+hashOf(original.info.sha256+JSON.stringify(params))
    if(pl.tooBig){say('Choose a smaller size first.');return false}
    let blob=await db.get('blobs',key).catch(()=>null)
    const name=outName(original.info.name,pl,params.format)
    if(!blob){
      blob=await render(original.bitmap,pl,params)
      const info={inputId:original.info.id,name,type:blob.type,bytes:blob.size,width:pl.width,height:pl.height,key}
      const ok=await commit(r=>{
        r.outputs.push({id:newId('o'),...info,at:Date.now()})
        addEvent(r,'exported',{name,width:pl.width,height:pl.height})
        keepVersion(r,why);r.recovery.step='exported'
      },{extra:[{s:'blobs',k:key,v:blob}],what:'Not exported',need:r=>changedPhoto(r,'exported')||changedParams(r,params,'exported')})
      // Nothing was stored, so nothing is downloaded: the task still says no export.
      if(!ok){if(onPhoto())schedulePreview();return false}
      say('Exported '+name+'.')
    }else say('Same settings as an earlier export: downloading that result again.')
    download(name,blob,blob.type)
    api.signal('progress','Exported '+name+'.',{value:1})
    if(onPhoto()){renderMode();schedulePreview()}
    return true
  }

  // ---- the rub: pointer, keys and switch give the same reveal
  function bindViewer(v){
    const c=v.canvas
    c.onpointerdown=e=>{
      if(e.button!==0||!working)return
      e.preventDefault();c.focus({preventScroll:true})
      try{c.setPointerCapture(e.pointerId)}catch{}
      rubbing={id:e.pointerId,gen:engine.generation}
      const s=v.share(e);if(s)v.rubAt(s[0],s[1])
    }
    c.onpointermove=e=>{
      if(!rubbing||rubbing.id!==e.pointerId||rubbing.gen!==engine.generation)return
      const s=v.share(e);if(s){v.rubAt(s[0],s[1]);stamp()}
    }
    c.onpointerup=e=>{if(rubbing?.id===e.pointerId){rubbing=null;stamp()}}
    c.onpointercancel=c.onlostpointercapture=e=>{if(rubbing?.id===e.pointerId)rest('pointercancel')}
    // Arrows move the brush and reveal under it; Space reveals where it is.
    const d={ArrowLeft:[-1,0],ArrowRight:[1,0],ArrowUp:[0,-1],ArrowDown:[0,1],' ':[0,0],Spacebar:[0,0]}
    c.onkeydown=e=>{
      if(!working||!Object.hasOwn(d,e.key))return
      e.preventDefault();v.moveCursor(...d[e.key]);stamp()
    }
    // Leaving the photo ends a stroke and hides the brush; what was revealed stays.
    c.onblur=()=>{if(rubbing)rest('blur');else v.hideCursor()}
  }
  function stamp(){
    if(!nodes.rubState||!viewer)return
    nodes.rubState.textContent=!working?'Nothing to compare yet: choose a photo first.':viewer.stats.original?'Original showing everywhere.':
      viewer.stats.revealed?'Original showing in '+viewer.stats.revealed+' of '+viewer.stats.cells+' cells.':'Working copy showing everywhere.'
  }
  // A name field says when it is at its limit, so a cut name is never a surprise.
  function limited(input,max){
    const note=el('p',{className:'quiet photo-limit','aria-live':'polite'})
    const check=()=>{note.textContent=input.value.length>=max?'At the '+max+'-character limit: a longer name is cut here.':''}
    input.addEventListener('input',check);check()
    return note
  }

  // ---- page
  function panel(){
    nodes={};shownMode=null
    const pick=el('input',{type:'file',accept:'image/jpeg,image/png,image/webp',hidden:true,'aria-label':'Choose a photo'})
    pick.onchange=()=>{const f=pick.files?.[0];pick.value='';choose(f).catch(e=>say(e.message))}
    const chooseButton=fileActionsAllowed()?button(original?'Choose another photo':'Choose a photo',()=>pick.click(),original?'':'primary'):button('Choose a photo · unavailable',()=>{})
    chooseButton.dataset.key='choose'
    viewer=createViewer({doc,label:'Your photo inside a glyph frame. Rubbed parts show the untouched original.'})
    bindViewer(viewer)
    if(!original)viewer.note(rec?.inputs.files[0]&&!rec.inputs.files[0].stored?'Stored original removed':'No photo yet')
    const name=el('input',{value:rec?.goal||'Resize a photo',maxLength:PHOTO.records.nameMax,'aria-label':'Task name'})
    name.onchange=async()=>{
      if(!rec)fresh()
      const g=cleanName(name.value)
      if(g&&g!==rec.goal){
        const source=rec
        const ok=await commit(r=>{addEvent(r,'renamed',{});r.goal=g})
        if(ok&&liveCoord())mirror(source,{goal:g}).catch(e=>say(e.message))
      }
      // The task may be gone now (deleted in another tab): show what is true.
      if(name.isConnected)name.value=rec?.goal??'Resize a photo'
    }
    nodes.before=el('p',{className:'quiet',id:'photoBefore'})
    nodes.after=el('p',{id:'photoAfter','aria-live':'polite'})
    nodes.rubState=el('p',{className:'quiet',id:'photoRub','aria-live':'polite'})
    const showOriginal=button('Show original',()=>{const on=viewer.original(showOriginal.getAttribute('aria-pressed')!=='true');showOriginal.setAttribute('aria-pressed',String(on));stamp()})
    const compare=row(showOriginal,
      button('Rub a stripe',()=>{viewer.stripe();stamp()}),
      button('Clear rub',()=>{rest('clear');if(original)schedulePreview();stamp()}))
    nodes.showOriginal=showOriginal;showOriginal.setAttribute('aria-pressed','false')
    nodes.compare=[...compare.children]
    nodes.modes=row(...MODES.map(m=>{const b=button(MODE_NAMES[m],()=>switchMode(m));b.dataset.mode=m;b.setAttribute('aria-pressed',String((rec?.mode||'show')===m));return b}))
    nodes.modes.setAttribute('aria-label','Mode')
    nodes.section=el('div',{id:'photoMode'})
    nodes.batch=el('div',{id:'photoBatch'});nodes.batch.dataset.list='batches'
    renderMode()
    renderBatches()
    if(original)schedulePreview()
    readouts()
    // Tools saved in another tab since this tab last looked.
    refreshTools().then(changed=>{if(changed&&nodes.section&&(shownMode||rec?.mode)==='reuse')renderMode()})
    const goneNote=goneGoal?[el('div',{className:'hold-frame photo-gone',id:'photoGone'},
      p('“'+goneGoal+'” was deleted in another tab or window. Nothing of it is stored here any more.'),
      row(button('Start a new task',()=>{fresh();redrawPhoto();say('New task. Choose a photo to begin.')},'primary')))]:[]
    return [
      ...goneNote,
      p(reading()==='plain'?'Pick a photo. Make a smaller copy. Your photo is not changed.':'Choose a photo and make a resized copy. The original is kept untouched on this device; every change is made to a working copy.'),
      ...(storeNote?[p(storeNote,'quiet')]:[]),
      el('label',{className:'line photo-name'},'Task',name),limited(name,PHOTO.records.nameMax),
      row(chooseButton,pick),
      nodes.modes,
      viewer.canvas,
      nodes.before,nodes.after,
      h('Before and after'),
      p(reading()==='plain'?'Rub the photo to see the old one under your finger. Keys: pick the photo, use the arrows and Space.':'Rub the photo to see the untouched original under your finger. Keyboard: focus the photo, then the arrow keys move the brush and Space reveals under it. A switch can use the buttons.','quiet'),
      compare,nodes.rubState,
      nodes.section,
      h('Batches'),nodes.batch,
      row(button('Local control',()=>api.navigate('control'))),
      p(liveCoord()?'Loopback HIVE Coordinator active · SQLite HIVE Store + DBOS durable batches + zero external egress. Revoke any task on Local control.':'Stored only in this browser (IndexedDB “hexgenie-tasks”). No network is used. Delete any task, photo, result or tool on Local control.','quiet')
    ]
  }
  // A mode button is an exit: in-flight state rests at once; the work stays.
  // Commit pending field changes before showing the next mode. A failed
  // write shows the task's own mode again.
  let shownMode=null
  async function switchMode(m){
    if(!rec)fresh()
    if(!MODES.includes(m))return
    rest('mode')
    const source=rec
    await chain
    if(source.id!==rec?.id)return
    showMode(m)
    if(original)schedulePreview()
    const ok=await commit(r=>r.mode===m?false:setMode(r,m))
    if(ok===true&&liveCoord())await mirror(source,{mode:m}).catch(e=>say(e.message))
    if(!ok&&shownMode===m&&rec?.mode!==m)showMode(rec?.mode||'show')
  }
  function showMode(m){
    shownMode=m
    if(!nodes.modes)return
    for(const b of nodes.modes.children)b.setAttribute('aria-pressed',String(b.dataset.mode===m))
    renderMode()
    if(working)showWorking()
  }
  async function change(next){
    if(!rec)fresh()
    // A format selection can follow a size edit before IndexedDB has committed it.
    // Only apply the fields this control changed to the latest stored settings.
    const source=rec
    const delta=Object.fromEntries(Object.entries(next).filter(([k,v])=>v!==source.inputs.params[k]))
    let ok,params
    try{ok=await commit(r=>{
      if(!setParams(r,{...r.inputs.params,...delta}))return false
      params=r.inputs.params
    })}catch(e){say(e.message);return renderMode()}
    // Not saved: the fields go back to what is stored, so they never show an unsaved value.
    if(ok===false)return renderMode()
    if(!ok)return
    if(ok===true&&liveCoord())mirror(source,{params}).catch(e=>say(e.message))
    readouts();schedulePreview()
  }
  // Editing controls, shared by Show me and the tool editor. Handlers read the
  // current settings through get(), never a copy taken when they were built.
  // A fit or format change alters which controls exist: rebuild(label) redraws
  // them and puts focus back on the control that was used.
  function controls(get,set,only=null,rebuild=()=>{}){
    const want=k=>!only||only.includes(k),q=get()
    const size=el('input',{type:'number',value:q.size,min:1,max:8192,step:1,'aria-label':'Size',inputMode:'numeric'})
    size.onchange=()=>{const c=get(),n=Math.round(+size.value),[lo,hi]=c.fit==='percent'?PHOTO.limits.percent:PHOTO.limits.side
      if(!(n>=lo&&n<=hi)){say('Choose a size from '+lo+' to '+hi+'.');size.value=c.size;return}set({...c,size:n})}
    const out=[]
    if(want('size')){
      out.push(choice('Fit',q.fit,FITS.map(f=>[f,FIT_NAMES[f]]),async v=>{await set({...get(),fit:v,size:v==='percent'?50:PHOTO.defaults.size});rebuild('Fit')}))
      out.push(el('label',{className:'line'},q.fit==='percent'?'Size (%)':'Size (px)',size))
      const big=el('input',{type:'checkbox',checked:q.enlarge,'aria-label':'Allow enlarging'});big.onchange=()=>set({...get(),enlarge:big.checked})
      out.push(el('label',{className:'line'},'Allow enlarging',big))
    }
    if(want('format'))out.push(choice('Format',q.format,FORMATS.map(f=>[f,f.toUpperCase()]),async v=>{await set({...get(),format:v});rebuild('Format')}))
    if(want('quality')&&q.format!=='png'){
      const steps=['0.6','0.75','0.86','0.92','1']
      if(!steps.includes(String(q.quality)))steps.push(String(q.quality))
      out.push(choice('Quality',String(q.quality),steps.map(v=>[v,Math.round(+v*100)+'%']),v=>set({...get(),quality:+v})))
    }
    if(want('crop')){
      const fields=['left','top','width','height'].map(k=>[k,el('input',{type:'number',min:0,max:100,step:1,value:Math.round(((q.crop||{left:0,top:0,width:1,height:1})[k])*100),'aria-label':'Crop '+k+' (%)'})])
      const show=c=>{for(const [k,f] of fields)f.value=Math.round(((c||{left:0,top:0,width:1,height:1})[k])*100)}
      const apply=()=>{
        const c=Object.fromEntries(fields.map(([k,f])=>[k,Math.max(0,Math.min(100,Math.round(+f.value||0)))/100]))
        c.width=Math.min(c.width,1-c.left);c.height=Math.min(c.height,1-c.top)
        if(c.width<=0||c.height<=0)return say('Choose a crop with some width and height.')
        const crop=c.left===0&&c.top===0&&c.width===1&&c.height===1?null:c
        set({...get(),crop});show(crop)
      }
      // The trail tool's frame (Stage 1A) is a share of the stage square: the
      // part inside the stage becomes the same share of the photo.
      const fromHold=()=>{
        const t=api.hold?.stats?.tool
        if(!t)return say('No crop frame yet. Trace one on Hold the orb first.')
        const l=Math.max(0,t.left),tp=Math.max(0,t.top),r=Math.min(1,t.left+t.width),b=Math.min(1,t.top+t.height)
        if(r-l<=0||b-tp<=0)return say('That crop frame lies outside the stage.')
        const crop={left:l,top:tp,width:r-l,height:b-tp}
        set({...get(),crop});show(crop)
      }
      out.push(el('fieldset',{className:'hold-frame'},el('legend',{},'Crop (% of the photo)'),
        ...fields.map(([k,f])=>el('label',{className:'line'},k[0].toUpperCase()+k.slice(1)+' %',f)),
        row(button('Apply crop',apply),button('Use the crop frame from Hold',fromHold),button('No crop',()=>{set({...get(),crop:null});show(null)}))))
    }
    return out
  }
  const refocus=label=>doc.querySelector('#photoMode [aria-label="'+label+'"]')?.focus()
  function renderMode(){
    if(!nodes.section)return
    if(asking&&nodes.section.contains(asking.box))closeAsk()
    closeCovers()
    const m=shownMode||rec?.mode||'show',q=rec?.inputs.params||defaultParams(),s=nodes.section
    nodes.effects=nodes.summary=null;nodes.needPhoto=[]
    const needs=b=>{nodes.needPhoto.push(b);return b}
    const kids=[h(MODE_NAMES[m])]
    if(m==='do'){
      nodes.summary=p(describeParams(q))
      nodes.summary.id='photoSummary'
      kids.push(nodes.summary,
        row(needs(button('Do it',()=>exportNow('do it').catch(e=>say(e.message)),'primary')),
          ...[1080,1600,2048].map(n=>button('Long edge '+n,()=>change({...(rec?.inputs.params||defaultParams()),fit:'long',size:n})))),
        p(original?'One tap makes the copy and saves it.':'Choose a photo first.','quiet'))
    }else if(m==='show'){
      nodes.effects=el('p',{id:'photoEffects'})
      kids.push(nodes.effects,...controls(()=>rec?.inputs.params||defaultParams(),change,null,l=>{renderMode();refocus(l)}),
        row(needs(button('Export',()=>exportNow().catch(e=>say(e.message)),'primary')),
          button('Keep this version',async()=>{
            if(!rec)fresh()
            const params=rec.inputs.params
            if(await commit(r=>{keepVersion(r,'kept')},{need:r=>changedParams(r,params,'kept')}))say('Version '+rec.versions.at(-1).n+' kept.')
          })))
    }else if(m==='teach')kids.push(...teach(q))
    else kids.push(...reuse(q,needs))
    const kept=rec?.outputs.filter(o=>!o.removed)??[]
    if(rec?.outputs.length)kids.push(p('Exports in this task: '+rec.outputs.length+(kept.length<rec.outputs.length?' ('+(rec.outputs.length-kept.length)+' removed from this device)':'')+' · last '+rec.outputs.at(-1).name,'quiet'))
    swap(s,kids)
    readouts()
  }

  // ---- Teach me: the real numbers of this photo, and a prediction first
  function teach(q){
    const f=original?.info,src=f?{width:f.width,height:f.height}:{width:4000,height:3000}
    const pl=plan(src,q),c=pl.crop,plain=reading()==='plain'
    const edge=q.fit==='long'?Math.max(c.w,c.h):q.fit==='width'?c.w:q.fit==='height'?c.h:null
    const k=pl.scale,ask=teachAsk(q,c),truth=ask==='height'?pl.height:pl.width,side=ask==='height'?c.h:c.w
    // Steps are numbered as they are shown: a step left out leaves no gap.
    let n=0
    const step=text=>p(plain?text[0]:(++n)+' · '+text[1])
    const lines=[
      f?null:p('Example numbers: no photo chosen.','quiet'),
      step(['Your photo is '+src.width+' × '+src.height+' pixels'+(q.crop?'. The crop keeps '+c.w+' × '+c.h+'.':'.'),
        'Your photo is '+src.width+' × '+src.height+' pixels'+(q.crop?', and the crop keeps '+c.w+' × '+c.h+'.':'.')]),
      step(edge!==null?['You want '+q.size+' px. Every side is multiplied by '+q.size+' ÷ '+edge+'.',
        'The '+(q.fit==='long'?'long edge':q.fit)+' is '+edge+' px and you asked for '+q.size+', so every side is multiplied by '+q.size+' ÷ '+edge+' = '+(q.size/edge).toFixed(4)+'.']
        :['Every side is multiplied by '+q.size+'%.','Every side is multiplied by '+q.size+'% = '+(q.size/100).toFixed(4)+'.']),
      pl.kept?step(['That would make it bigger, and enlarging is off, so it keeps its size.','That would enlarge the photo. Enlarging is off, so it keeps its size: the factor is 1.']):null
    ].filter(Boolean)
    const guess=el('input',{type:'number',min:1,step:1,'aria-label':'Your prediction ('+ask+' in px)'})
    const answer=el('p',{id:'teachAnswer','aria-live':'polite'})
    const check=async()=>{
      const g=Math.round(+guess.value)
      if(!g)return answer.textContent='Type a number first.'
      const right=g===truth
      answer.textContent=(right?'Yes. ':'Not quite: ')+side+' × '+k.toFixed(4)+' = '+(side*k).toFixed(2)+', rounded to '+truth+' px.'
      if(rec)await commit(r=>{addEvent(r,'prediction',{right})})
    }
    return [...lines,
      el('label',{className:'line'},(plain?'Guess the new ':'Predict the new ')+ask+' (px)',guess),
      row(button('Check',check)),answer,
      step(['Saving keeps only the picture. Where it was taken is not saved.',
        'Saving writes pixels only. EXIF (with any location), XMP, the photo’s colour profile, comments and PNG text are not copied; a JPEG or WebP gets the browser’s own standard sRGB profile. A turned photo is saved upright.'])]
  }

  // ---- Make this reusable: a named tool with editable inputs and a cover
  function reuse(q,needs){
    const name=el('input',{maxLength:PHOTO.records.toolNameMax,value:'Resize to '+(q.fit==='percent'?q.size+'%':q.size+' px'),'aria-label':'Tool name'})
    const boxes=EDITABLE.map(k=>{const b=el('input',{type:'checkbox',checked:k!=='crop'});return [k,b]})
    const cover=el('input',{type:'checkbox',checked:!!working,disabled:!working})
    const pl=original&&plan(original.bitmap,q)
    const preview=el('p',{id:'toolPreview'},pl?'On this photo: '+original.info.width+' × '+original.info.height+' → '+pl.width+' × '+pl.height+'. '+describeParams(q)+'.':describeParams(q)+'. Choose a photo to see its effect.')
    const saveTool=async()=>{
      const n=cleanName(name.value,PHOTO.records.toolNameMax)
      if(!n)return say('Name the tool first.')
      const source=rec
      const t=readTool({v:1,id:newId('tool'),name:n,params:q,editable:boxes.filter(([,b])=>b.checked).map(([k])=>k),cover:cover.checked&&!!working,coverFrom:rec?.id??null,created:Date.now()})
      const extra=[{s:'tools',k:t.id,v:t}]
      if(t.cover)extra.push({s:'blobs',k:'cover/'+t.id,v:await coverOf(working.bitmap)})
      // The tool, its cover and the task's event in one transaction; a cover
      // only from a photo that is still stored (not revoked in another tab).
      if(source){
        const ok=await commit(r=>{addEvent(r,'tool-saved',{tool:t.id,name:n})},{target:source,extra,what:'The tool was not saved',
          need:r=>changedParams(r,t.params,'saved')||(t.cover&&changedPhoto(r,'saved'))})
        if(ok!==true)return
      }else{
        try{await db.update('tools',t.id,()=>t)}catch(e){return say(storageWords(e,'The tool was not saved'))}
        tell({tool:t.id})
      }
      let notice='Tool “'+n+'” saved on this device.'
      if(liveCoord()&&source){
        try{
          // Save in the mirror queue, fenced to the same snapshot used for the local tool.
          const {tile}=await serializeLive(async()=>{
            const tid=await ensureLiveTask(source)
            await api.coordinator.patchTask(tid,{goal:source.goal,mode:'reuse',params:t.params})
            return api.coordinator.saveTile(tid,n,t.editable,t.params)
          })
          if(!tile?.id||JSON.stringify(readParams(tile.params))!==JSON.stringify(t.params))throw Error('The Coordinator did not confirm these settings.')
          await db.update('tools',t.id,cur=>cur&&readTool({...cur,tileId:tile.id}))
          tell({tool:t.id})
          await syncLiveSnapshot(false)
          notice='Tool “'+n+'” saved as a HIVE Forge tile.'
        }catch(e){notice+=' Could not link a Forge tile. '+e.message}
      }
      await refreshTools()
      renderMode()
      say(notice)
    }
    const save=button('Save tool',async()=>{
      if(save.disabled)return
      save.disabled=true
      try{await saveTool()}catch(e){say(e.message)}finally{save.disabled=false}
    },'primary')
    // Show a mirrored tool once. A fresh browser can edit and preview the Coordinator copy too.
    const linked=new Map(tools.filter(t=>t.tileId).map(t=>[t.tileId,t]))
    const tiles=liveCoord()?liveTiles:[]
    renderedTileIds=tiles.map(t=>t.id).join(',')
    const rows=tiles.map(tile=>{
      const local=linked.get(tile.id)
      return toolRow(local||readTool({...tile,tileId:tile.id,cover:false}),needs,tile,!local)
    })
    const ids=new Set(tiles.map(t=>t.id))
    for(const t of tools)if(!ids.has(t.tileId))rows.push(toolRow(t,needs))
    const list=toolList(rows.length?rows:[p('No tools yet.','quiet')])
    if(liveCoord())list.id='hiveForgeTiles'
    return [p('Turn this edit into a tool you can run on one photo or a whole folder.','quiet'),
      el('label',{className:'line photo-name'},'Tool name',name),limited(name,PHOTO.records.toolNameMax),preview,
      el('fieldset',{className:'hold-frame'},el('legend',{},'Inputs you can change each run'),...boxes.map(([k,b])=>el('label',{className:'line'},k[0].toUpperCase()+k.slice(1),b))),
      el('label',{className:'line'},'Use this result as the cover',cover),
      row(save),h('Your tools'),list]
  }
  function toolList(kids){const d=el('div',{className:'photo-tools'},...kids);d.dataset.list='tools';return d}
  async function coverOf(bitmap){
    const s=PHOTO.coverPx/Math.max(bitmap.width,bitmap.height)
    const pl={width:Math.max(1,Math.round(bitmap.width*s)),height:Math.max(1,Math.round(bitmap.height*s)),crop:{x:0,y:0,w:bitmap.width,h:bitmap.height}}
    return render(bitmap,pl,{format:'png'})
  }
  function toolRow(t,needs,tile=null,remoteOnly=false){
    const box=el('div',{className:'photo-tool'})
    box.dataset.item=t.id
    const fields=Object.assign(Object.create(null),{params:t.params})
    const editBox=el('div',{})
    const build=label=>{editBox.replaceChildren(...controls(()=>fields.params,q=>{
      fields.params=readParams(q)
      box.querySelector('.photo-tool-sum').textContent=describeParams(fields.params)+' (this run)'
      if(selection)previewSelection()
    },t.editable,build));if(label)editBox.querySelector('[aria-label="'+label+'"]')?.focus()}
    if(t.editable.length)build()
    // Folded away: a phone shows each tool in a few lines until its inputs are wanted.
    const edit=t.editable.length?[el('details',{className:'photo-tool-edit'},el('summary',{},'Change inputs for this run (the saved tool keeps its settings)'),editBox)]:[]
    const pickFiles=el('input',{type:'file',multiple:true,accept:'image/jpeg,image/png,image/webp',hidden:true,'aria-label':'Choose photos for '+t.name})
    const pickFolder=el('input',{type:'file',multiple:true,webkitdirectory:true,hidden:true,'aria-label':'Choose a folder for '+t.name})
    const plans=el('div',{className:'photo-plan'})
    let selection=null
    const cancel=()=>{selection=null;swap(plans,[])}
    const previewSelection=()=>{
      const {files,name,source}=selection
      const pending=el('div',{})
      swap(plans,[pending])
      prepare(t,fields.params,files,pending,name,source,cancel).catch(e=>say(e.message))
    }
    const chosen=(files,name=null,source=null)=>{selection={files,name,source};previewSelection()}
    pickFiles.onchange=()=>{const f=[...pickFiles.files||[]];pickFiles.value='';chosen(f)}
    pickFolder.onchange=()=>{const f=[...pickFolder.files||[]];pickFolder.value='';chosen(f)}
    const kids=[]
    if(t.cover){
      const cv=createViewer({doc,label:'Cover of '+t.name,focusable:false});cv.canvas.classList.add('photo-cover')
      db.get('blobs','cover/'+t.id).then(b=>b&&decode(b)).then(bm=>{
        if(!bm)return
        coverCount.opened++
        if(!cv.canvas.isConnected){bm.close?.();coverCount.closed++;return}
        covers.push(bm);cv.set({original:bm,rect:{x:0,y:0,w:bm.width,h:bm.height},working:bm})
      }).catch(()=>{})
      kids.push(cv.canvas)
    }
    kids.push(el('b',{},t.name),el('p',{className:'quiet photo-tool-sum'},describeParams(t.params)))
    if(tile){
      box.dataset.tileId=tile.id
      const status=p(tileStatus(tile),'quiet')
      status.dataset.tileStatus=tile.id
      kids.push(status)
      if(fileActionsAllowed()){
        const pick=el('input',{type:'file',multiple:true,accept:'image/jpeg,image/png,image/webp',hidden:true,'aria-label':'Run tile '+tile.name})
        pick.onchange=async()=>{
          const files=[...(pick.files||[])];pick.value=''
          if(!files.length)return
          try{
            const params=fields.params===t.params?undefined:fields.params
            const result=await api.coordinator.runTile(tile.id,files,'Tile: '+tile.name,params)
            if(!result?.task)throw Error('The Coordinator has not started the batch.')
            await syncLiveSnapshot()
            say('Started Forge tile “'+tile.name+'” on '+plural(files.length,'photo')+'.')
          }catch(e){say(e.message)}
        }
        kids.push(pick,row(button('Run Forge tile on photos…',()=>pick.click(),'primary')))
      }
    }
    const del=button(tile?'Delete browser copy':'Delete tool',()=>askDeleteTool(t,del,renderMode))
    kids.push(...edit,
      row(needs(button('Run on this photo',()=>original&&rec?chosen([original.blob],original.info.name,{task:rec.id,file:original.info.id}):say('Choose a photo first.'))),
        fileActionsAllowed()?button(tile?'Preview photos…':'Run on photos…',()=>pickFiles.click()):button('Photos · unavailable',()=>{}),
        fileActionsAllowed()?button(tile?'Preview a folder…':'Run on a folder…',()=>pickFolder.click()):button('Folder · unavailable',()=>{}),
        ...(remoteOnly?[]:[del])),
      pickFiles,pickFolder,plans)
    box.append(...kids)
    return box
  }
  function askDeleteTool(t,trigger,after){
    ask(trigger,{title:'Delete tool?',yes:'Delete tool',after,
      lose:'Deletes the tool “'+t.name+'”'+(t.cover?' and its cover picture':'')+' from this browser. Batches it already ran keep their photos and results.',
      act:()=>deleteTool(t.id)})
  }
  // Preview of effects before anything runs: header sizes only, no decode.
  async function prepare(t,params,files,out,forcedName,source,cancel){
    const list=files.filter(f=>f&&typeof f.size==='number').slice(0,PHOTO.input.batchFiles)
    const items=[],lines=[]
    let total=0
    for(const f of list){
      const name=cleanName(forcedName||f.webkitRelativePath||f.name,300)||'photo'
      const limits=liveCoord()?LIVE_INPUT:PHOTO.input
      if(f.size>limits.maxBytes){lines.push(name+' · refused: larger than '+KB(limits.maxBytes));continue}
      const info=inspect(new Uint8Array(await f.slice(0,Math.min(f.size,1<<20)).arrayBuffer()))
      if(!info.ok){lines.push(name+' · refused: '+info.reason);continue}
      if(info.width*info.height>limits.maxPixels){lines.push(name+' · refused: larger than '+(limits.maxPixels/1e6)+' megapixels');continue}
      if(total+f.size>PHOTO.input.batchBytes){lines.push(name+' · refused: the batch is full');continue}
      const pl=plan(info,params)
      if(pl.tooBig){lines.push(name+' · refused: result too large');continue}
      total+=f.size
      items.push({id:newId('i'),name,bytes:f.size,type:info.type,width:info.width,height:info.height,status:'pending',file:f})
      lines.push(name+' · '+info.width+' × '+info.height+' → '+pl.width+' × '+pl.height+(pl.kept?' (kept: no enlarging)':'')+(info.gps?' · location removed':''))
    }
    if(files.length>list.length)lines.push((files.length-list.length)+' more not taken: the limit is '+PHOTO.input.batchFiles+' photos.')
    if(!out.isConnected)return // another selection or edit replaced this plan during header inspection
    const start=button('Start batch ('+items.length+')',async()=>{
      if(start.disabled)return
      start.disabled=true
      const ok=await startBatch(t,params,items,out,source).catch(e=>{say(e.message);return false})
      if(ok&&out.isConnected)cancel()
      if(!ok&&start.isConnected)start.disabled=false
    },'primary')
    start.disabled=!items.length
    swap(out,[h('Preview of effects'),p(describeParams(params),'quiet'),el('pre',{className:'photo-lines'},lines.join('\n')||'No photos.'),row(start,button('Cancel',cancel))])
  }
  async function startBatch(t,params,items,out,source=null){
    if(liveCoord()){
      try{
        if(source){
          const stored=await db.get('tasks',source.task)
          const file=stored?.inputs?.files?.[0]
          if(!file?.stored||file.id!==source.file)throw Error('This photo was removed or replaced. Choose it again to start a batch.')
        }
        let createdTask
        if(t.tileId){
          const upFiles=[]
          for(const it of items)upFiles.push({name:it.name,bytes:new Uint8Array(await it.file.arrayBuffer())})
          const r=await api.coordinator.runTile(t.tileId,upFiles,'Run “'+t.name+'” on '+plural(items.length,'photo'),params)
          createdTask=r.task
        }else{
          const cr=await api.coordinator.createTask({goal:'Run “'+t.name+'” on '+plural(items.length,'photo'),mode:'reuse',role_id:'craft',params,kind:'batch'})
          const tid=cr.task.id
          for(const it of items)await api.coordinator.uploadFile(tid,it.name,new Uint8Array(await it.file.arrayBuffer()))
          const sr=await api.coordinator.startBatch(tid)
          createdTask=sr.task
        }
        if(!createdTask)throw Error('The Coordinator has not started the batch.')
        swap(out,[])
        await syncLiveSnapshot()
        renderBatches()
        return !!createdTask
      }catch(e){say(e.message);return false}
    }
    const r=createRecord({kind:'batch',goal:'Run “'+t.name+'” on '+plural(items.length,'photo'),params,preferences:{reading:reading()}})
    // Copies first, so the run can resume after a restart without the folder.
    for(const it of items){
      authorize(r,'read-file',it.name);authorize(r,'store-copy',it.name)
      r.inputs.files.push({id:it.id,name:it.name,type:it.type,bytes:it.bytes,width:it.width,height:it.height,stored:true})
    }
    // from: the task whose photo this batch copied (Run on this photo). Revoking that task removes this copy too.
    r.run={tool:t.id,toolName:t.name,params,state:'paused',from:source?.task??null,items:items.map(({file,...i})=>({...i,out:null}))}
    // The record and every copy in one transaction: no copies left behind on a
    // full disk. The tool must still exist, and a photo from a task must still
    // be stored there (not deleted or revoked in another tab), read in the same transaction.
    let why=null
    const check=(cur,tool,src)=>{
      if(cur!==undefined)return
      if(!tool){why='The tool “'+t.name+'” was deleted in another tab or window: the batch was not started.';return}
      const f=src?.inputs?.files?.[0]
      if(source&&!(f&&f.id===source.file&&f.stored)){why='This photo was removed or replaced in another tab or window: the batch was not started.';return}
      return r
    }
    try{await db.update('tasks',r.id,check,items.map(it=>({s:'blobs',k:inKey(r.id,it.id),v:it.file})),{with:[['tools',t.id],...(source?[['tasks',source.task]]:[])]})}
    catch(e){say(storageWords(e,'The batch was not started'));return false}
    if(why){say(why);if(source)reloadTask();return false}
    tell({task:r.id})
    swap(out,[])
    renderBatches()
    runBatch(r.id)
    return true
  }
  async function runBatch(id){
    setTimeout(renderBatches,0)
    const res=await runner.run(id)
    if(res==='busy')say('Another batch is running. Pause it or let it finish first.')
    else if(res==='gone')say('This batch was deleted in another tab or window.')
    else if(res==='removed')say('The batch stopped: its stored photos were removed.')
    else if(res==='failed'){const r=await db.get('tasks',id).catch(()=>null);say('The batch stopped: '+(r?.events?.findLast?.(e=>e.kind==='batch-failed')?.data.reason||'a photo could not be saved')+'.')}
    else if(res==='done')say('Batch done.')
    renderBatches()
    return res
  }
  async function work(blob,item,params){
    const bitmap=await decode(blob)
    try{
      const pl=plan(bitmap,params)
      return {blob:await render(bitmap,pl,params),name:outName(item.name.split('/').pop(),pl,params.format),width:pl.width,height:pl.height}
    }finally{bitmap.close?.()}
  }
  let batchQueued=false
  function batchChanged(){
    if(batchQueued)return
    batchQueued=true
    queueMicrotask(async()=>{
      batchQueued=false
      const run=runner.active&&await db.get('tasks',runner.active).catch(()=>null)
      if(run?.run&&(onPhoto()||!api.state.page)){const d=doneCount(run.run);api.signal('progress','Batch · '+d+' of '+run.run.items.length+' exported.',{value:d/run.run.items.length})}
      if(runner.active)tell({task:runner.active})
      if(onPhoto())renderBatches()
    })
  }
  async function renderBatches(){
    const box=nodes.batch
    if(!box)return
    // A confirmation open in this list holds it still until it is answered.
    if(asking&&box.contains(asking.box))return
    const list=(await records()).filter(r=>r.kind==='batch').slice(0,PHOTO.records.page)
    if(box!==nodes.batch||(asking&&box.contains(asking.box)))return
    const kids=list.length?list.map(batchRow):[p('No batches yet. Make a tool in “Make this reusable”, then run it.','quiet')]
    if(liveCoord()){
      const hiveBatches=liveTasks.filter(t=>t.kind==='batch')
      const hBox=el('div',{id:'hiveBatches'})
      if(!hiveBatches.length)hBox.append(p('No Coordinator DBOS batches yet.','quiet'))
      else{
        for(const t of hiveBatches){
          const runItems=t.run?.items||[],done=runItems.filter(i=>i.status==='done').length,st=t.run?.state||'idle'
          const btns=[]
          if(st==='running')btns.push(button('Pause',async()=>{await api.coordinator.pauseBatch(t.id);await syncLiveSnapshot()}))
          else if(st!=='done'&&st!=='revoked')btns.push(button(done?'Resume':'Start',async()=>{await api.coordinator.resumeBatch(t.id);await syncLiveSnapshot()},'primary'))
          if(st!=='revoked')btns.push(button('Revoke',async()=>{await api.coordinator.revokeTask(t.id);await syncLiveSnapshot()}))
          for(const o of (t.outputs||[])){
            if(o.removed)continue
            btns.push(button('Download '+o.name,async()=>{
              const dl=await api.coordinator.downloadOutput(t.id,o.id)
              download(o.name,dl.blob,dl.type)
            }))
          }
          const card=el('div',{className:'photo-batch'},
            el('strong',{},t.goal+' · '+t.id),
            el('pre',{className:'photo-bar'},bar(done,runItems.length)+' '+done+' / '+runItems.length+' exported · '+st),
            row(...btns))
          card.dataset.hiveTask=t.id
          hBox.append(card)
        }
      }
      swap(box,[h('HIVE Coordinator DBOS batches'),hBox,...(list.length?[h('Browser-local batches'),...kids]:[])])
      return
    }
    swap(box,kids)
  }
  const bar=(d,n)=>{const w=20,f=n?Math.round(w*d/n):0;return '['+'#'.repeat(f)+'-'.repeat(w-f)+']'}
  const results=r=>r.run.items.filter(i=>i.status==='done'&&i.out&&!i.out.removed).length
  function batchRow(r){
    const d=doneCount(r.run),n=r.run.items.length,failed=r.run.items.filter(i=>i.status==='failed').length,kept=results(r)
    const live=runner.active===r.id,copies=r.inputs.files.some(f=>f.stored)
    const state=live?(runner.stopping?'pausing after this photo':'running'):r.run.state==='done'?'done':!copies?'stored photos removed':d||r.events.some(e=>e.kind==='batch-start')?'paused':'not started'
    const kids=[el('b',{},r.goal),el('pre',{className:'photo-bar'},bar(d,n)+' '+d+' / '+n+' exported'+(failed?' · '+failed+' failed':'')+(kept<d?' · '+(d-kept)+' results removed':'')+' · '+state)]
    const buttons=[]
    // Pause, Start and Resume are one control in turn: focus stays on it.
    if(live)buttons.push(button('Pause',()=>{runner.pause(r.id);renderBatches()}))
    else if(r.run.state!=='done'&&copies)buttons.push(button(d?'Resume':'Start',()=>runBatch(r.id),'primary'))
    if(buttons[0])buttons[0].dataset.key=r.id+'|run'
    if(kept){const b=button('Download results ('+kept+')',()=>downloadRun(r.id).catch(e=>say(e.message)));b.dataset.key=r.id+'|download';buttons.push(b)}
    if(!live){const del=button('Delete batch',()=>askForget(r,del,renderBatches));buttons.push(del)}
    kids.push(row(...buttons))
    const box=el('div',{className:'photo-batch'},...kids)
    box.dataset.run=box.dataset.item=r.id
    return box
  }
  async function downloadRun(id){
    const r=await db.get('tasks',id).catch(()=>null)
    if(!r?.run)return say('This batch is no longer on this device (deleted in another tab or window): nothing to download.')
    const files=[]
    for(const it of r.run.items)if(it.status==='done'&&it.out&&!it.out.removed){const b=await db.get('blobs',it.out.key);if(b)files.push({name:it.out.name,bytes:new Uint8Array(await b.arrayBuffer())})}
    if(!files.length)return say('No results are stored for this batch.')
    download(safeBase(r.run.toolName)+'-results.zip',new Blob(zip(files),{type:'application/zip'}),'application/zip')
  }

  // ---- deleting and revoking: each returns {ok, message}, and only that is shown.
  // What to remove is decided from the database inside the deleting
  // transaction (task-store purge), never from this tab's lists. holdings()
  // only words the question; the answer reports what was really removed.
  async function holdings(id){
    const [orig,out,all,tasks]=await Promise.all([db.keys('blobs','orig/'+id+'/'),db.keys('blobs','out/'+id+'/'),db.all('tools').catch(()=>[]),db.all('tasks').catch(()=>[])])
    return {orig,out,covers:all.filter(t=>t&&t.cover===true&&t.coverFrom===id),runs:tasks.filter(r=>r?.run?.from===id&&r.inputs?.files?.some(f=>f.stored))}
  }
  const holdText=({orig,out,covers,runs=[]})=>[plural(orig.length,'stored photo'),plural(out.length,'result')].concat(covers.length?[plural(covers.length,'tool cover')]:[],
    runs.length?[plural(runs.length,'batch')+' run on this photo (its copy and results)']:[]).join(', ')
  const refuseRunning=(id,verb)=>runner.active===id?{ok:false,message:'This batch is running. Pause it first: nothing was '+verb+'.'}:null
  // A record whose stored bytes are being removed: the record stays, marked so.
  function stripRun(cur){
    const r=readRecord(structuredClone(cur))
    for(const f of r.inputs.files)f.stored=false
    for(const o of r.outputs)o.removed=true
    if(r.run){for(const it of r.run.items)if(it.out)it.out.removed=true;if(r.run.state==='running')r.run.state='paused'}
    revoke(r,'store-copy');revoke(r,'read-file')
    r.rev=(cur.rev??0)+1
    return r
  }
  // After a removal: nothing derived from the photos stays open in this tab either.
  async function letGo(id,kept=null){
    closeCovers()
    if(rec?.id===id){if(kept)take(kept);else{drop();rec=null;keep('photoTask',null);goneGoal=''}}
    await refreshTools()
    tell({task:id,tool:true})
  }
  function forget(id){
    return serial(async()=>{
      const no=refuseRunning(id,'deleted');if(no)return no
      const res=await db.purge(id,{strip:stripRun})
      await letGo(id)
      if(!res.found)return {ok:false,message:'This task is no longer on this device (deleted in another tab or window).'}
      return {ok:true,message:'Deleted the task and '+holdText(res)+'.'}
    })
  }
  function removeCopies(id){
    return serial(async()=>{
      const no=refuseRunning(id,'removed');if(no)return no
      // Applied to the stored record inside the purge: every stored byte made
      // from this task's photos goes (originals, results, tool covers); the record stays.
      const res=await db.purge(id,{keep:stripRun,strip:stripRun})
      await letGo(id,res.kept)
      if(!res.found)return {ok:false,message:'This task is no longer on this device (deleted in another tab or window).'}
      return {ok:true,message:'Removed '+holdText(res)+' from this device. The record stays (names, sizes, settings and events); Delete task removes it too.'}
    })
  }
  function deleteTool(id){
    return serial(async()=>{
      let was=null
      await db.update('tools',id,cur=>{if(!cur)return;was=cur;return DELETE},[{s:'blobs',k:'cover/'+id,del:true}])
      closeCovers()
      await refreshTools()
      tell({tool:id})
      if(!was)return {ok:false,message:'This tool is no longer on this device (deleted in another tab or window).'}
      return {ok:true,message:'Deleted the tool “'+was.name+'”.'}
    })
  }
  function forgetAll(){
    return serial(async()=>{
      if(runner.active)return {ok:false,message:'A batch is running. Pause it first: nothing was deleted.'}
      const n=await db.clear()
      closeCovers();drop();rec=null;tools=[];toolsKey='';goneGoal='';keep('photoTask',null);known.clear()
      tell({all:true})
      return {ok:true,message:'Deleted everything: '+plural(n.tasks,'task')+' with their photos and results, and '+plural(n.tools,'tool')+'.'}
    })
  }
  async function askForget(r,trigger,after){
    const held=await holdings(r.id)
    ask(trigger,{title:r.kind==='batch'?'Delete batch?':'Delete task?',yes:r.kind==='batch'?'Delete batch':'Delete task',after,
      lose:'Deletes “'+r.goal+'”: its record, '+holdText(held)+'.'+(held.out.length?' Download the results first if you want them.':''),
      act:()=>forget(r.id)})
  }
  async function askRemove(r,trigger,after){
    const held=await holdings(r.id)
    ask(trigger,{title:'Remove stored photos?',yes:'Remove stored photos',after,
      lose:'Removes '+holdText(held)+' from this browser. The record stays: file names, sizes, settings and events. '+(r.kind==='batch'?'The batch cannot run again.':'The task cannot export again until you choose a photo.'),
      act:()=>removeCopies(r.id)})
  }

  // ---- Local control (item 11)
  let shown=PHOTO.records.page
  function renderLiveControlSection(target){
    if(!target)return
    const rows=[]
    rows.push(h('HIVE Coordinator tasks ('+liveTasks.length+')'))
    if(!liveTasks.length)rows.push(p('No HIVE tasks stored yet.','quiet'))
    for(const t of liveTasks){
      const action=liveControlAction(t)
      const actRow=row()
      if(action){
        const cancel=action==='cancel'
        const act=button(cancel?'Cancel creation':'Revoke task',async()=>{
          if(act.disabled)return
          act.disabled=true
          try{
            if(cancel)await api.coordinator.cancelIntent(t.id)
            else await api.coordinator.revokeTask(t.id)
            say(cancel?'Cancellation requested for '+t.id+'.':'Revoked '+t.id+'.')
          }catch(e){say(e.message)}
          finally{await syncLiveSnapshot();act.disabled=false}
        })
        actRow.append(act)
      }
      const elRow=el('div',{className:'hold-frame'},
        el('strong',{},t.goal+' ('+t.id+')'),
        p('Mode: '+t.mode+' · Role: '+t.role_id+' · Outputs: '+(t.outputs?.length||0)+(t.kind==='audio'?' · Completed audio export':t.kind==='intent'?' · '+(t.state??t.run?.state??'unknown'):action?'':' · REVOKED'),'quiet'),
        actRow)
      elRow.dataset.hiveTask=t.id
      rows.push(elRow)
    }
    rows.push(h('Forge tiles ('+liveTiles.length+')'))
    if(!liveTiles.length)rows.push(p('No Forge tiles stored yet.','quiet'))
    for(const tl of liveTiles){
      rows.push(el('div',{className:'hold-frame'},el('strong',{},tl.name+' ('+tl.id+')'),p(describeParams(readParams(tl.params)),'quiet')))
    }
    target.replaceChildren(...rows)
  }
  function control(){
    const box=el('div',{id:'controlTasks'},p('Reading local records…','quiet'))
    const toolBox=el('div',{id:'controlTools'})
    liveControlBox=liveCoord()?el('div',{id:'liveControlTasks'},p('Reading HIVE Coordinator records…','quiet')):null
    box.dataset.list='tasks';toolBox.dataset.list='tools'
    const usage=el('p',{className:'quiet',id:'controlUsage'})
    const measure=()=>navigator.storage?.estimate?.().then(e=>{usage.textContent='Space used by this page: '+KB(e.usage||0)+(e.quota?' of '+KB(e.quota)+' allowed':'')+'.'}).catch(()=>{})
    const holdView=api.hold?.stats?.view
    const tilt=el('input',{type:'checkbox',checked:api.hold?.tiltAllowed!==false})
    tilt.onchange=()=>{
      const saved=api.hold?.allowTilt?.(tilt.checked)
      say((tilt.checked?'Tilt sensor allowed on Hold.':'Tilt sensor off. Hold uses the pointer and buttons.')+(saved===false?' This setting lasts for this session only: it could not be saved.':''))
    }
    // Every redraw of this page reads storage again; another tab's change redraws it too.
    const refill=()=>Promise.all([fill(box),fillTools(toolBox),measure(),...(liveCoord()?[syncLiveSnapshot()]:[])])
    controlRefill=()=>box.isConnected?refill():Promise.resolve()
    refill()
    const all=button('Delete all tasks, photos and tools',async()=>{
      const [n,k]=await Promise.all([db.keys('tasks'),db.keys('tools')])
      ask(all,{title:'Delete everything?',yes:'Delete everything',after:refill,
        lose:'Deletes '+plural(n.length,'task')+', every stored photo and result, and '+plural(k.length,'tool')+' from this browser.',
        act:forgetAll})
    })
    return [
      p('What your tasks use on this device, and how to take it back.'),
      h('Device'),p(liveCoord()?'Loopback HIVE Coordinator · HIVE SQLite Store + DBOS Transact · zero external egress. Browser profile cache also uses '+(db.kind==='indexeddb'?'IndexedDB “hexgenie-tasks”.':'memory.'):'This browser, on this device. Tasks, photos and tools are stored here only: '+(db.kind==='indexeddb'?'IndexedDB database “hexgenie-tasks” in this browser profile.':'memory, for this session only (local storage is unavailable).')),usage,
      h('Model'),p('None. Every photo step runs locally (in-page canvas or local host Pillow worker). No language model is loaded or called.'),
      h('Network'),p(liveCoord()?'Loopback only ('+api.coordinator.baseUrl+') with per-session X-HG-Token and strict CSP connect-src self. Zero external egress.':'None. This page’s security policy allows no connection of any kind, so nothing can be sent.'),
      h('Sensors'),p('Photo tasks use no camera, microphone or motion sensor.'),
      p('Hold the orb can read the tilt sensor'+(holdView?.source==='sensor'?' (reading it now).':'.'),'quiet'),
      el('label',{className:'line'},'Allow the tilt sensor on Hold',tilt),
      ...(liveControlBox?[liveControlBox]:[]),
      h('Files and tasks'),box,
      h('Tools'),toolBox,
      h('Delete everything'),
      row(all)
    ]
  }
  // Drawn at once from what this tab knows, then again if storage says otherwise.
  async function fillTools(box){
    drawTools(box)
    if(await refreshTools())drawTools(box)
  }
  function drawTools(box){
    if(asking&&box.contains(asking.box))return
    if(!tools.length)return swap(box,[p('No tools yet.','quiet')])
    swap(box,tools.map(t=>{
      const del=button('Delete tool',()=>askDeleteTool(t,del,()=>fillTools(box)))
      const r=el('div',{className:'photo-tool'},el('b',{},t.name),p(describeParams(t.params)+(t.cover?' · has a cover picture':''),'quiet'),row(del))
      r.dataset.tool=r.dataset.item=t.id
      return r
    }))
  }
  async function fill(box){
    const all=await records()
    // A question open in the list holds it still until it is answered.
    if(asking&&box.contains(asking.box))return
    if(!all.length)return swap(box,[p('No tasks yet.','quiet')])
    // Rows that were open stay open across the redraw.
    const open=new Set([...box.querySelectorAll('details[open]')].map(d=>(d.dataset.task||'')+(d.classList.contains('photo-versions')?'/v':'')))
    const list=all.slice(0,shown)
    const more=all.length>shown?[row(button('Show '+Math.min(PHOTO.records.page,all.length-shown)+' more',()=>{shown+=PHOTO.records.page;fill(box)}))]:[]
    swap(box,[p(all.length+' task'+(all.length===1?'':'s')+', newest first.','quiet'),...list.map(r=>taskRow(r,box,open)),...more])
  }
  function taskRow(r,box,open=new Set()){
    const files=r.inputs.files,stored=files.filter(f=>f.stored).length,kept=r.outputs.filter(o=>!o.removed).length
    const sum=el('summary',{},r.goal)
    const again=()=>controlRefill?.()??fill(box)
    const detail=[
      p((r.kind==='batch'?'Batch · '+doneCount(r.run)+' of '+r.run.items.length+' exported':'Photo task · '+MODE_NAMES[r.mode]+' · '+plural(r.outputs.length,'export'))+
        (kept<r.outputs.length?' ('+(r.outputs.length-kept)+' removed from this device)':'')+' · changed '+new Date(r.updated).toLocaleString()),
      p('Files read: '+(files.length?files.slice(0,5).map(f=>f.name+' ('+f.width+' × '+f.height+', '+KB(f.bytes)+(f.stored?', copy kept here':', copy removed')+')').join('; ')+(files.length>5?'; and '+(files.length-5)+' more':''):'none'),'quiet'),
      p('Allowed: '+(r.authorized.length?[...new Set(r.authorized.map(a=>a.action+(a.revoked?' (revoked)':'')))].join(', '):'nothing yet'),'quiet'),
      p('Events: '+(r.trimmed+r.events.length)+' · last: '+r.events.slice(-3).map(e=>e.kind).join(', '),'quiet')
    ]
    const acts=[]
    if(r.kind==='photo')acts.push(button('Open',async()=>{if(await load(r.id,false))api.navigate('photo');else{say('This task could not be opened: it is no longer on this device.');again()}}))
    acts.push(button('Export record (JSON lines)',()=>download(safeBase(r.goal)+'.jsonl',toLines(r),'application/x-ndjson')))
    if(stored||kept){const rm=button('Remove stored photos',()=>askRemove(r,rm,again));acts.push(rm)}
    const del=button('Delete task',()=>askForget(r,del,again));acts.push(del)
    // Every kept version, newest first (up to the 20 a task keeps).
    const versions=r.kind==='photo'?[...r.versions].reverse().map(v=>button('Restore version '+v.n+' · '+describeParams(v.params),async()=>{
      if(rec?.id!==r.id&&!await load(r.id,false)){say('This task is no longer on this device: nothing was restored.');return again()}
      const ok=await commit(x=>restoreVersion(x,v.n))
      if(ok===null)say('Version '+v.n+' is no longer kept: nothing was restored.')
      if(!ok)return again()
      working?.bitmap?.close?.();working=null
      api.navigate('photo');say('Version '+v.n+' restored.')
    })):[]
    const vers=versions.length?el('details',{className:'photo-versions'},el('summary',{},'Versions ('+versions.length+')'),...versions.map(b=>row(b))):null
    if(vers){vers.dataset.task=r.id;if(open.has(r.id+'/v'))vers.open=true}
    const node=el('details',{className:'photo-task'},sum,...detail,row(...acts),...(vers?[vers]:[]))
    node.dataset.task=node.dataset.item=r.id
    if(open.has(r.id))node.open=true
    return node
  }

  return {
    panel,control,sync,open,switchMode,refreshLive:syncLiveSnapshot,
    bind(a){
      api=a;engine=a.engine
      // Where focus is, by identity, so a redraw can put it back. A question's
      // own buttons do not count: ask() keeps the spot of the button that asked.
      doc.addEventListener('focusin',e=>{if(!e.target.closest?.('.photo-confirm')){const s=spotOf(e.target);if(s)lastSpot=s}})
      doc.addEventListener('pointerdown',e=>{if(!e.target.closest?.(FOCUSABLE))lastSpot=null},true)
      doc.addEventListener('visibilitychange',()=>{if(doc.hidden)closeAsk();if(!onPhoto())return;if(doc.hidden)rest('hidden');else if(original)schedulePreview()})
      let width=view.innerWidth
      view.addEventListener?.('resize',()=>{if(view.innerWidth!==width){width=view.innerWidth;if(onPhoto()){rest('resize');if(original)schedulePreview()}}})
      sync()
    },
    // Tests and diagnostics: counts and states only, never photo content.
    get stats(){return {gone:goneGoal||null,task:rec?{id:rec.id,rev:rec.rev??0,mode:rec.mode,files:rec.inputs.files.length,outputs:rec.outputs.length,events:rec.events.length,versions:rec.versions.length,params:rec.inputs.params,step:rec.recovery.step}:null,
      original:original?{width:original.bitmap.width,height:original.bitmap.height}:null,
      working:working?{width:working.plan.width,height:working.plan.height,bytes:working.blob.size,type:working.blob.type}:null,
      viewer:viewer?{...viewer.stats,zoom:viewer.zoom}:null,transient:transient(),resets:{...resets},running:runner?.active??null,store:db.kind,tools:tools.length,covers:{...coverCount,shown:covers.length},status:PHOTO.status}},
    // The test hook reads stored bytes through the page, as the person would download them.
    async blob(key){const b=await db.get('blobs',key);return b?new Uint8Array(await b.arrayBuffer()):null},
    async keys(prefix=''){return db.keys('blobs',prefix)},
    records,
    get store(){return db}
  }
}
