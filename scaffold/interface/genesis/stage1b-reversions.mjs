// Stage 1B reversion proofs: each test must FAIL when the behaviour it guards
// is broken. Copies scaffold/interface (and the receipts the build reads) to a
// temporary folder, breaks one thing at a time there, rebuilds if the test
// runs in the browser, runs only that test, and restores the file. The
// worktree is never edited.
//   node stage1b-reversions.mjs [filter] > reversions.txt
import {cpSync,mkdtempSync,readFileSync,writeFileSync,rmSync} from 'node:fs'
import {tmpdir} from 'node:os'
import {join,dirname} from 'node:path'
import {fileURLToPath} from 'node:url'
import {spawnSync} from 'node:child_process'

const here=dirname(fileURLToPath(import.meta.url))
const root=mkdtempSync(join(tmpdir(),'stage1b-rev-'))
cpSync(join(here,'..'),join(root,'scaffold','interface'),{recursive:true,filter:s=>!/[\\/](\.claude-flow|node_modules)([\\/]|$)/.test(s)})
cpSync(join(here,'..','..','..','receipts'),join(root,'receipts'),{recursive:true})
const dir=join(root,'scaffold','interface','genesis')
const run=(args,ms,env={})=>spawnSync(process.execPath,args,{cwd:dir,encoding:'utf8',timeout:ms,env:{...process.env,...env}})

const PURE='photo-task.test.mjs',WEB='photo-task.browser.test.mjs',TABS='photo-task.tabs.browser.test.mjs'
// [id, file, find, replace, test file, test name pattern, second edit, env for the test run]
const BREAKS=[
  ['sniff-content','photo-ops.mjs',"if(b.length>=3&&at(0,0xff,0xd8,0xff))","if(true)",PURE,'Type is read from content'],
  ['exif-orientation','photo-ops.mjs',"out.orientation=v>=1&&v<=8?v:1","out.orientation=1",PURE,'Real JPEG bytes'],
  ['header-pixel-cap','photo-ops.mjs',"||width*height>PHOTO.input.maxPixels)","){}if(0)",PURE,'Hostile headers'],
  ['params-unknown-key','photo-ops.mjs',"for(const k of Object.keys(v))if(!['fit','size','format','quality','enlarge','crop'].includes(k))throw Error('Unknown setting')","",PURE,'Settings are read strictly'],
  ['plan-no-enlarge','photo-ops.mjs',"const kept=s>1&&!params.enlarge","const kept=false",PURE,'The plan is exact'],
  ['name-reserved','photo-ops.mjs',"return /^(con|prn|aux|nul|com\\d|lpt\\d)$/i.test(base)||!base?'photo':base","return !base?'photo':base",PURE,'Output names are only text'],
  ['zip-crc','photo-ops.mjs',"const nb=enc.encode(name),data=f.bytes,crc=crc32(data)","const nb=enc.encode(name),data=f.bytes,crc=0",PURE,'The results ZIP is valid'],
  ['record-corrections','task-record.mjs',"if(rec.outputs.length)for(const k of changed)rec.corrections.push({at:now,field:k,from:before[k],to:after[k]})","",PURE,'Task record: the eight parts'],
  ['mode-keeps-mode','task-record.mjs',"rec.mode=rec.recovery.mode=mode","rec.recovery.mode=mode",PURE,'Mode switching keeps the work'],
  ['record-files-checked','task-record.mjs',"for(const f of r.inputs.files)if(!isObj(f)||!str(f.id,64)||!str(f.name,300)||!num(f.bytes)||!num(f.width)||!num(f.height))bad()","",PURE,'Damaged records are refused'],
  ['event-cap','task-record.mjs',"rec.events.splice(0,rec.events.length-PHOTO.records.maxEvents)","0",PURE,'The event log is capped'],
  ['tool-editable-strict','photo-task.mjs',"t.editable.some(k=>!EDITABLE.includes(k))||","",PURE,'Tools are read strictly'],
  ['batch-pause','task-batch.mjs',"pause(id){if(active&&(!id||active.id===id))active.stop=true}","pause(id){}",PURE,'Gate: an interrupted batch'],
  ['batch-pending-check','task-batch.mjs',"if(!it||it.status!=='pending')return undefined","if(!it)return undefined",PURE,'Two runners on one batch'],
  ['batch-missing-copy','task-batch.mjs',"if(!input)throw Error('The stored copy was removed.')","",PURE,'A photo that fails is marked failed'],
  ['batch-busy','task-batch.mjs',"if(active.id!==id)return 'busy'","if(active.id!==id)return 'running'",PURE,'A run already active'],
  ['rub-mask-once','photo-view.mjs',"if(!m.cells[i]&&hypot(c-cx,r-cy)<=radius){m.cells[i]=1;n++}","if(hypot(c-cx,r-cy)<=radius){m.cells[i]=1;n++}",PURE,'Rub mask'],
  ['frame-no-stretch','photo-view.mjs',"if(h>boxH){h=boxH;w=h/aspect}","if(h>boxH){h=boxH}",PURE,'Glyph frame layout'],
  ['resume-while-pausing','task-batch.mjs',"active.stop=false;return 'running'","return 'running'",PURE,'Resume pressed while a pause'],
  ['tilt-absent','orb-hold.mjs',"if(Object.hasOwn(v,'tilt'))out.tilt=v.tilt","out.tilt=v.tilt!==false",PURE,'Hold tilt setting'],
  ['B6-store-try','task-store.mjs','catch(e){try{t.abort()}catch{};return rej(e)}','catch(e){throw e}',PURE,'B6: a write that fails'],
  ['writeAll-memory','task-store.mjs',"for(const [m,w,v] of plan)w.del?m.delete(w.k):m.set(w.k,v)","for(const [m,w,v] of plan)w.del?0:m.set(w.k,v)",PURE,'B2/B4 store'],
  ['SF-1B-3-done-once','task-batch.mjs',"if(r.run.state==='done'||r.run.items.some(i=>i.status==='pending'))return undefined;","",PURE,'SF-1B-3'],
  ['SF-1B-6-png-exif','photo-ops.mjs',"if(type==='eXIf'&&has(b,i+8,len)){const e=exifBlock(b,i+8,i+8+len);orientation=e.orientation;gps=gps||e.gps}","",PURE,'SF-1B-6'],
  ['SF-1B-6-webp-gps','photo-ops.mjs',"if(type==='EXIF'&&has(b,i+8,len)){gps=gps||exifBlock(b,i+8,i+8+len).gps;break}","",PURE,'SF-1B-6'],
  ['SF-1B-7-ask','photo-task.mjs',"q.fit==='long'?(c.w>=c.h?'height':'width')","q.fit==='long'?'height'",PURE,'SF-1B-7'],
  ['B2-cover-from','photo-task.mjs',"coverFrom:t.cover?from:null","coverFrom:from",PURE,'B2: a tool remembers'],
  ['SF-1B-8-cap','photo-view.mjs',"let w=min(innerW,maxWidth),h=w*aspect","let w=innerW,h=w*aspect",PURE,'SF-1B-8'],

  ['exif-upright','photo-ops.mjs',"{imageOrientation:'from-image'}","{imageOrientation:'flipY'}",WEB,'EXIF orientation on real JPEG bytes'],
  ['exact-size','photo-ops.mjs',"const c=canvasOf(p.width,p.height),x=c.getContext('2d')","const c=canvasOf(p.width+1,p.height),x=c.getContext('2d')",WEB,'Resize and export are exact'],
  ['untrusted-refused','photo-task.mjs',"    if(!info.ok)return say(info.reason)\n    let bitmap","    let bitmap",WEB,'Untrusted files'],
  ['modes-keep-work','photo-task.mjs',"const ok=await commit(r=>r.mode===m?false:setMode(r,m))","const ok=await commit(r=>{setMode(r,m);r.inputs.params=defaultParams()})",WEB,'Four modes on one task'],
  ['space-key','photo-task.mjs',"' ':[0,0],Spacebar:[0,0]","x:[0,0]",WEB,'Before and after under a rubbing finger'],
  ['blur-keeps-reveal','photo-task.mjs',"c.onblur=()=>{if(rubbing)rest('blur');else v.hideCursor()}","c.onblur=()=>rest('blur')",WEB,'Before and after under a rubbing finger'],
  ['rest-resets-viewer','photo-task.mjs',"    viewer?.reset()\n    nodes.showOriginal","    nodes.showOriginal",WEB,'Exit matrix'],
  ['stale-preview-drop','photo-task.mjs',"    if(token!==previewToken||ticket!==engine.generation||!onPhoto()){bitmap.close?.();return}\n","",WEB,'A preview being drawn when the page is left'],
  ['same-frame-gen','photo-task.mjs',"if(!rubbing||rubbing.id!==e.pointerId||rubbing.gen!==engine.generation)return","if(!rubbing||rubbing.id!==e.pointerId)return",WEB,'Same frame',
    ["    rubbing=null\n    clearTimeout(previewTimer)","    clearTimeout(previewTimer)"]],
  ['gate-pause','task-batch.mjs',"pause(id){if(active&&(!id||active.id===id))active.stop=true}","pause(id){}",WEB,'Gate: a tool made from the task'],
  ['revoke-originals','task-store.mjs','...[...orig,...out].map(k=>({s:\'blobs\',k,del:true})),','...[...out].map(k=>({s:\'blobs\',k,del:true})),',WEB,'Local control: device'],
  ['records-paged','photo-task.mjs',"const list=all.slice(0,shown)","const list=all",WEB,'Five hundred records'],
  ['name-capped','photo-task.mjs',"maxLength:PHOTO.records.nameMax,'aria-label':'Task name'})\n    name.onchange=async()=>{\n      if(!rec)fresh()\n      const g=cleanName(name.value)\n","'aria-label':'Task name'})\n    name.onchange=async()=>{\n      if(!rec)fresh()\n      const g=name.value.trim()||'x'\n",WEB,'An empty task'],
  ['no-draw-loop','photo-view.mjs',"    draws++\n  }","    draws++\n    request()\n  }",WEB,'Reduced motion and high contrast'],
  ['double-export','photo-task.mjs',"if(!exporting)exporting=exportOnce(why)","exporting=exportOnce(why)",WEB,'Double taps'],
  ['double-start','photo-task.mjs',"      if(start.disabled)return\n      start.disabled=true\n","",WEB,'Double taps'],
  ['SF-1B-1-pick-token','photo-task.mjs',"    if(mine!==pickToken){bitmap.close?.();return}\n","",WEB,'Double taps'],
  ['B2-results','task-store.mjs','...[...orig,...out].map(k=>({s:\'blobs\',k,del:true})),','...[...orig].map(k=>({s:\'blobs\',k,del:true})),',WEB,'B2: Remove stored photos'],
  ['B2-covers','task-store.mjs','    ...covers.flatMap(t=>[{s:\'tools\',k:t.id,v:{...t,cover:false,coverFrom:null}},{s:\'blobs\',k:\'cover/\'+t.id,del:true}])]','    ]',WEB,'B2: Remove stored photos'],
  ['B2-flags','photo-task.mjs','    for(const o of r.outputs)o.removed=true\n','',WEB,'B2: Remove stored photos'],
  ['B3-focus-after','photo-task.mjs','  function swap(box,kids){box.replaceChildren(...kids);settle()}','  function swap(box,kids){box.replaceChildren(...kids)}',WEB,'B3: every delete',['      await after()\n      settle()','      await after()']],
  ['B3-no-confirm','photo-task.mjs',"const del=button('Delete tool',()=>askDeleteTool(t,del,()=>fillTools(box)))","const del=button('Delete tool',()=>deleteTool(t.id).then(()=>fillTools(box)))",WEB,'B3: every delete'],
  ['B3-safe-focus','photo-task.mjs',"    asking={box}\n    keepIt.focus()","    asking={box}\n    go.focus()",WEB,'B3: every delete'],
  ['B3-hidden-closes','photo-task.mjs',"if(doc.hidden)closeAsk();","",WEB,'B3: every delete'],
  ['B3-exit-closes','photo-task.mjs','if(page!==wasPage){closeAsk();wasPage=page;','if(page!==wasPage){wasPage=page;',WEB,'B3: every delete'],
  ['B4-refuse-running','photo-task.mjs',"runner.active===id?{ok:false,message:'This batch is running. Pause it first: nothing was '+verb+'.'}:null","null",WEB,'B4: delete'],
  ['B4-overwrite','photo-task.mjs','      lastSpot=spot\n      say(res.message)','      lastSpot=spot\n      say(res.ok?res.message:\'Task deleted.\')',WEB,'B4: delete'],
  ['B5-summary','photo-task.mjs',"    if(nodes.summary)nodes.summary.textContent=describeParams(q)\n","",WEB,'B5: Do it presets'],
  ['B5-disabled','photo-task.mjs',"    for(const b of nodes.compare||[])b.disabled=!working\n","",WEB,'B5: Do it presets'],
  ['B5-viewer-guard','photo-view.mjs',"stripe(){if(!after)return;","stripe(){",WEB,'B5: Do it presets'],
  ['B5-numbering','photo-task.mjs',"p(plain?text[0]:(++n)+' · '+text[1])","p(plain?text[0]:(n=n===2&&!pl.kept?4:n+1)+' · '+text[1])",WEB,'B5: Do it presets'],
  ['B6-browser-store','task-store.mjs','catch(e){try{t.abort()}catch{};return rej(e)}','catch(e){throw e}',WEB,'B6: a full disk'],
  ['B6-in-place','photo-task.mjs','if(fn(r,...more)===false){outcome=\'none\';return}','if(fn(r,...more)===false){outcome=\'none\';return};if(rec?.id===id)fn(rec,...more)',WEB,'B6: a full disk'],
  ['B6-no-download','photo-task.mjs',"      if(!ok){if(onPhoto())schedulePreview();return false}\n","",WEB,'B6: a full disk'],
  ['B6-batch-atomic','photo-task.mjs',"catch(e){say(storageWords(e,'The batch was not started'));return false}","catch(e){throw e}",WEB,'B6: a full disk'],
  ['SF-1B-4-all-versions','photo-task.mjs',"[...r.versions].reverse()","r.versions.slice(-5).reverse()",WEB,'SF-1B-4'],
  ['SF-1B-4-no-resurrect','photo-task.mjs','if(cur===undefined){if(known.has(id)){outcome=\'gone\';return}r=structuredClone(target)}','if(cur===undefined){r=structuredClone(target)}',WEB,'SF-1B-4'],
  ['SF-1B-5-webp','photo-task.mjs',"(q.format==='png'?'':' (the browser","(q.format!=='jpeg'?'':' (the browser",WEB,'SF-1B-5 and SF-1B-6'],
  ['SF-1B-5-tools','photo-task.mjs','    if(!tools.length)return swap(box,[p(\'No tools yet.\',\'quiet\')])','    return swap(box,[p(\'No tools yet.\',\'quiet\')])',WEB,'SF-1B-5 and SF-1B-6'],
  ['SF-1B-6-preview','photo-ops.mjs',"if(type==='eXIf'&&has(b,i+8,len)){const e=exifBlock(b,i+8,i+8+len);orientation=e.orientation;gps=gps||e.gps}","",WEB,'SF-1B-5 and SF-1B-6'],
  ['SF-1B-2-cover-tab','photo-view.mjs',"canvas.tabIndex=focusable?0:-1","canvas.tabIndex=0",WEB,'SF-1B-2, -7 and -8'],
  ['SF-1B-2-cover-close','photo-task.mjs',"for(const b of covers){b.close?.();coverCount.closed++}","for(const b of covers){}",WEB,'SF-1B-2, -7 and -8'],
  ['SF-1B-7-browser','photo-task.mjs',"q.fit==='long'?(c.w>=c.h?'height':'width')","q.fit==='long'?'height'",WEB,'SF-1B-2, -7 and -8'],
  ['SF-1B-8-zoom','photo-view.mjs',"const widest=after?after.width*MAX_ZOOM:before?beforeRect.w*MAX_ZOOM:Infinity","const widest=Infinity",WEB,'SF-1B-2, -7 and -8'],
  ['SF-1B-8-limit-note','photo-task.mjs',"note.textContent=input.value.length>=max?","note.textContent=false?",WEB,'SF-1B-2, -7 and -8'],
  ['SF-1B-8-frame-ink','photo-view.mjs',"    x.fillStyle=c.ink\n    for(let i=0;i<cols;i++){","    x.fillStyle=c.edge\n    for(let i=0;i<cols;i++){",WEB,'SF-1B-2, -7 and -8'],
  ['SF-1B-8-task-input','photo-task.css',".photo-name input{max-width:none;flex:1 1 60%}","",WEB,'SF-1B-2, -7 and -8'],
  ['G3-commit-stale','photo-task.mjs','else{try{r=readRecord(structuredClone(cur))}catch{outcome=\'bad\';return}stored=structuredClone(r)}','else{r=structuredClone(target);stored=structuredClone(r)}',TABS,'G2-B2'],
  ['G3-commit-stale-matrix','photo-task.mjs','else{try{r=readRecord(structuredClone(cur))}catch{outcome=\'bad\';return}stored=structuredClone(r)}','else{r=structuredClone(target);stored=structuredClone(r)}',TABS,'Gate 3 matrix',null,{HX_PAIRS:'export:size,export:name,saveTool:mode'}],
  ['G3-purge-reads-tools','task-store.mjs','reads.tools.result,derived.map','[],derived.map',TABS,'G2-B1'],
  ['G3-purge-derived','task-store.mjs','  if(strip)for(const [r,keys] of derived){','  if(0)for(const [r,keys] of derived){',TABS,'G2-B1'],
  ['G3-ask-await','photo-task.mjs','  function swap(box,kids){box.replaceChildren(...kids);settle()}','  function swap(box,kids){box.replaceChildren(...kids)}',TABS,'G2-B3'],
  ['G3-land-fallback','photo-task.mjs','    if(n){n.tabIndex=-1;n.focus()}','',TABS,'G2-B3'],
  ['G3-land-identity','photo-task.mjs','const to=find(spot.key)||spot.after.map(find).find(Boolean)||spot.before.map(find).find(Boolean)','const to=null',TABS,'Focus walk'],
  ['G3-gone-refused','photo-task.mjs','if(cur===undefined){if(known.has(id)){outcome=\'gone\';return}r=structuredClone(target)}','if(cur===undefined){r=structuredClone(target)}',TABS,'G2-B4'],
  ['G3-sync-off','photo-task.mjs','if(view.__noSync||!m||typeof m!==\'object\')return','return',TABS,'Sync'],
  ['G3-export-need','photo-task.mjs','need:r=>changedPhoto(r,\'exported\')||changedParams(r,params,\'exported\')})','})',TABS,'Gate 3 matrix',null,{HX_PAIRS:'size:export,revoke:export,restoreVersion:export'}],
  ['G3-batch-source','photo-task.mjs','      if(source&&!(f&&f.id===source.file&&f.stored)){why=','      if(0){why=',TABS,'Gate 3 matrix',null,{HX_PAIRS:'revoke:run,deleteTask:run'}],
  ['G3-batch-tool','photo-task.mjs','      if(!tool){why=','      if(0){why=',TABS,'Gate 3 matrix',null,{HX_PAIRS:'deleteTool:run,deleteAll:run'}],
  ['G3-tool-need','photo-task.mjs','need:r=>t.cover&&changedPhoto(r,\'saved\')?','need:r=>false?',TABS,'Gate 3 matrix',null,{HX_PAIRS:'revoke:saveTool,deleteTask:saveTool,deleteAll:saveTool'}],
  ['G3-runner-stored','task-batch.mjs','          if(r.inputs.files.find(f=>f.id===item.id)?.stored===false)return undefined\n','',PURE,'Gate 3 runner'],
  ['G3-runner-pause-gone','task-batch.mjs','let res=\'gone\'\n          await mark(id,r=>{\n            if(r.run.state===\'done\'){res=\'done\';return undefined}\n            res=\'paused\'','let res=\'paused\'\n          await mark(id,r=>{\n            if(r.run.state===\'done\'){res=\'done\';return undefined}\n            res=\'paused\'',PURE,'Gate 3 runner'],
  ['G3-runner-pause-done','task-batch.mjs','            if(r.run.state===\'done\'){res=\'done\';return undefined}\n            res=\'paused\'','            res=\'paused\'',PURE,'Gate 3 runner'],
  ['G3-runner-pause-done-matrix','task-batch.mjs','            if(r.run.state===\'done\'){res=\'done\';return undefined}\n            res=\'paused\'','            res=\'paused\'',TABS,'Gate 3 matrix',null,{HX_PAIRS:'resume:pause'}],
  ['G3-runner-gone','task-batch.mjs','      if(!at?.run)return \'gone\'\n','',PURE,'Gate 3 runner'],
  ['G3-store-with','task-store.mjs','const reads=[[s,k],...also].map(','const reads=[[s,k]].map(',TABS,'Gate 3 matrix',null,{HX_PAIRS:'deleteTool:run,revoke:run'}],
  ['G3-store-with-memory','task-store.mjs','next=fn(cur,...also.map(([a,b])=>copy(of(a).get(b))))','next=fn(cur)',PURE,'Gate 3 store: update'],
  ['G3-store-purge-covers','task-store.mjs','const coverFrom=(tools,id)=>tools.filter(t=>t&&t.cover===true&&t.coverFrom===id)','const coverFrom=()=>[]',PURE,'Gate 3 store: purge'],
  ['G3-record-rev','task-record.mjs','if(Object.hasOwn(r,\'rev\')&&!(Number.isInteger(r.rev)&&r.rev>=0))bad()','',PURE,'Gate 3 record'],
  ['G3-SF-1','photo-task.mjs','    if(!trigger.isConnected)return\n    closeAsk()','    closeAsk()',TABS,'G2-SF-1'],
  ['G3-SF-2','photo-task.mjs','    if(ok===false)return renderMode()\n','',TABS,'G2-SF-2'],
  ['G3-SF-3','photo-task.mjs','if(trigger.isConnected)trigger.focus();else settle()},\'primary\')','if(trigger.isConnected)trigger.focus();else settle()})',TABS,'G2-SF-3'],
  ['G3-SF-4','photo-task.mjs','  async function letGo(id,kept=null){\n    closeCovers()','  async function letGo(id,kept=null){',TABS,'G2-SF-4',['if(page!==wasPage){closeAsk();wasPage=page;if(page!==\'photo\')closeCovers()}','if(page!==wasPage){closeAsk();wasPage=page}']],
  ['G3-SF-5-usage','photo-task.mjs','const refill=()=>Promise.all([fill(box),fillTools(toolBox),measure()])','const refill=()=>Promise.all([fill(box),fillTools(toolBox)])',TABS,'G2-SF-5'],
  ['G3-SF-5-download','photo-task.mjs','    if(!r?.run)return say(\'This batch is no longer on this device','    if(0)return say(\'This batch is no longer on this device',TABS,'G2-SF-5'],
]
const only=process.argv[2]
const esc=s=>s.replace(/[.*+?^${}()|[\]\\]/g,'\\$&')
const rows=[]
for(const [id,file,find,replace,test,pattern,more,env] of BREAKS){
  if(only&&!id.includes(only))continue
  const edits=[[file,find,replace],...(more?[[file,...more]]:[])]
  const saved=new Map()
  let bad=null
  for(const [f,a,b] of edits){
    const path=join(dir,f),src=saved.get(path)??readFileSync(path,'utf8')
    if(!saved.has(path))saved.set(path,src)
    const cur=readFileSync(path,'utf8'),n=cur.split(a).length-1
    if(n!==1){bad='find text occurs '+n+' times in '+f;break}
    writeFileSync(path,cur.replace(a,()=>b))
  }
  let status='NOT_RUN',detail=bad||''
  if(!bad){
    const web=test!==PURE
    const built=web?run(['build.mjs'],120000):{status:0}
    if(built.status!==0){status='NOT_RUN';detail='build failed: '+(built.stderr||'').slice(0,200)}
    else{
      const r=run(['--test','--test-reporter=tap','--test-name-pattern='+esc(pattern),test],1200000,env||{})
      const tests=+(/^# tests (\d+)/m.exec(r.stdout)?.[1]??0),fail=+(/^# fail (\d+)/m.exec(r.stdout)?.[1]??0)
      // Proven: the broken build fails the matching test. A run that matched no test proves nothing.
      status=!tests?'NOT_RUN':fail>0?'PROVEN':'NOT_PROVEN'
      detail=tests+' run, '+fail+' failed'+(r.error?' ('+r.error.code+')':'')
    }
  }
  for(const [path,src] of saved)writeFileSync(path,src)
  rows.push([id,file,test,pattern,status,detail])
  console.log([id,status,file,test,'«'+pattern+'»',detail].join(' | '))
}
// Restored copy rebuilds to the same bytes as the worktree build.
const back=run(['build.mjs'],120000).stdout.trim().split('\n').pop()
console.log('restored build: '+back)
const tally=s=>rows.filter(r=>r[4]===s).length
console.log('PROVEN '+tally('PROVEN')+' · NOT_PROVEN '+tally('NOT_PROVEN')+' · NOT_RUN '+tally('NOT_RUN')+' · of '+rows.length)
rmSync(root,{recursive:true,force:true})
