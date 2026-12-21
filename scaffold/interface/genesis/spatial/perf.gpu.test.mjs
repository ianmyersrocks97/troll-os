// Real-GPU frame-time check for the Home Room. Runs only with HG_GPU=1 on a host
// with a hardware GPU; every GPU test otherwise reports skipped (NOT_RUN).
// Thresholds below are PROPOSED, not gates: a miss is recorded as MISSED_PROPOSED
// in the evidence JSON and printed. Hard failures: software renderer, page error,
// WebGL context loss, a tier that fails to render (mode, visible canvas pixels, room
// frame counter), or a CSP console error.
// Timing: every transition number is an OBSERVED state timing, sampled on the
// recorder's animation-frame callbacks, so it carries one frame of uncertainty.
import assert from 'node:assert/strict'
import {execFile} from 'node:child_process'
import {mkdirSync,mkdtempSync,rmSync,writeFileSync} from 'node:fs'
import {tmpdir} from 'node:os'
import {basename,join,resolve} from 'node:path'
import {after,test} from 'node:test'
import {pathToFileURL} from 'node:url'
import {promisify} from 'node:util'
import {cityRequire} from '../../grid05a/build.mjs'

const run=promisify(execFile)
const GPU=process.env.HG_GPU==='1'
const SKIP='NOT_RUN: set HG_GPU=1 on a host with a hardware GPU'
// Absolute first: a relative HG_ATLAS_HTML would otherwise resolve against whatever cwd node has.
const html=process.env.HG_ATLAS_HTML?pathToFileURL(resolve(process.env.HG_ATLAS_HTML)):new URL('../Pantheon.local.html',import.meta.url)
const outDir=resolve(process.env.HG_SPATIAL_TEST_DIR||tmpdir())
const LIMITS={restP95:16.7,transP95:33.4,transitionMs:350,longFrame:33.4}
const TIERS=['3D','2.5D','2D','Extreme ASCII']
const REST_MS=2000,TRANS_MS=1500

// Zero-match guard: node --test exits 0 when a name pattern matches nothing. Fire only
// when the --test-name-pattern / --test-skip-pattern flags select none of this file's
// tests AND no body ran. An interrupted run, or a pattern that selects tests which then
// did not start, is not a "no match" and is left to the runner.
const registered=[]
let started=0
const reg=name=>{registered.push(name);return name}
const toRx=s=>{const m=/^\/(.*)\/([a-z]*)$/s.exec(s);return m?new RegExp(m[1],m[2]):new RegExp(s.replace(/[/\\^$*+?.()|[\]{}]/g,'\\$&'),'i')}
const flagValues=f=>{
  const out=[],a=process.execArgv
  for(let i=0;i<a.length;i++){if(a[i]===f&&a[i+1]!==undefined)out.push(a[++i]);else if(a[i].startsWith(f+'='))out.push(a[i].slice(f.length+1))}
  return out.map(toRx)
}
function selectedCount(){
  const inc=flagValues('--test-name-pattern'),skip=flagValues('--test-skip-pattern')
  return registered.filter(n=>(!inc.length||inc.some(r=>r.test(n)))&&!skip.some(r=>r.test(n))).length
}
process.on('exit',()=>{if(!started&&selectedCount()===0){console.error('ZERO_TESTS_RAN: the test name pattern matched nothing');process.exitCode=1}})

const evidence={schema:'hg-spatial-perf-gpu/2',gpu:GPU,startedAt:new Date().toISOString(),limits:LIMITS,
  timing:{kind:'observed shown/idle state timings, sampled on the recorder animation-frame callbacks',
    samplingUncertainty:'one animation frame (see sampleFrameMs per window; about 16.7 ms on this 60 Hz display)',
    note:'observedShownMs = click until a recorder frame first saw the target state with a new room frame; observedIdleMs = click until a recorder frame first saw the room idle after that. Neither is a paint-to-paint latency.'},
  renderer:null,rest:{},tierSwitch:{},zoom:{},calm:{},vram:{baselineMiB:null,peakMiB:null,afterMiB:null,samples:[]},
  chromeProfileDir:null,chromeGpuProcess:[],chromeOwnPids:[],chromeLeftoverAfterClose:[],chromeStillOwnedAfterKill:[],
  chromeForeignBefore:[],chromeForeignAfter:[],chromeForeignMissingAfter:[],
  tierPixels:{},loaf:{supported:null},problems:[],missedProposed:[],notes:[]}
let ctx,page,sampler,profileDir,samples=[]

async function vram(){
  try{
    const {stdout}=await run('nvidia-smi',['--query-gpu=memory.used','--format=csv,noheader,nounits'])
    return Number(stdout.trim().split(/\r?\n/)[0])
  }catch(e){return null}
}
async function computeApps(){
  try{return (await run('nvidia-smi',['--query-compute-apps=pid,used_memory','--format=csv,noheader'])).stdout.trim().split(/\r?\n/).filter(Boolean)}
  catch(e){return ['nvidia-smi error: '+e.message.slice(0,80)]}
}

// ---- Chrome process ownership: only a process whose command line carries THIS run's exact profile dir.
const norm=s=>s.replace(/\\/g,'/').toLowerCase()
function ownsProfile(cmd,dir){
  const n=norm(cmd),d=norm(dir)
  for(let i=n.indexOf(d);i>=0;i=n.indexOf(d,i+1)){
    const before=n[i-1],after=n[i+d.length]
    // not a longer/shorter sibling name: ...-abc must not match ...-abcd or x-...-abc
    if((before===undefined||/[\s"'=]/.test(before))&&(after===undefined||/[\s"'/]/.test(after)))return true
  }
  return false
}
// All chrome.exe processes (read-only query); null when the lookup itself failed.
async function chromeProcs(){
  try{
    const {stdout}=await run('powershell',['-NoProfile','-Command',
      "Get-CimInstance Win32_Process -Filter \"Name='chrome.exe'\" | ForEach-Object { \"$($_.ProcessId)|$($_.CommandLine)\" }"],{maxBuffer:32e6})
    return stdout.split(/\r?\n/).filter(l=>/^\d+\|/.test(l)).map(l=>{const i=l.indexOf('|');return {pid:l.slice(0,i),cmd:l.slice(i+1)}})
  }catch(e){evidence.notes.push('chrome process lookup failed: '+e.message.slice(0,100));return null}
}
const split=(procs,dir)=>({own:procs.filter(p=>ownsProfile(p.cmd,dir)),foreign:procs.filter(p=>!ownsProfile(p.cmd,dir))})
async function ownGpuPids(){
  const procs=await chromeProcs()
  return procs?split(procs,profileDir).own.filter(p=>/--type=gpu-process/.test(p.cmd)).map(p=>p.pid):[]
}

function miss(name,value,limit){
  const m={name,value,limit,flag:'MISSED_PROPOSED'}
  evidence.missedProposed.push(m)
  console.log('MISSED_PROPOSED',name,value,'>',limit)
}
function stats(ts){
  const iv=[];for(let i=1;i<ts.length;i++)iv.push(ts[i]-ts[i-1])
  if(!iv.length)return {count:0}
  const s=[...iv].sort((a,b)=>a-b),q=p=>s[Math.min(s.length-1,Math.ceil(p*s.length)-1)]
  const r=x=>Math.round(x*100)/100
  return {count:iv.length,p50:r(q(.5)),p95:r(q(.95)),max:r(s.at(-1)),over33_4:iv.filter(x=>x>LIMITS.longFrame).length}
}

let booted=false
// Lazy: a name pattern that matches nothing must not launch Chrome.
async function boot(){
  booted=true
  const {chromium}=cityRequire('playwright')
  evidence.vram.baselineMiB=await vram()
  mkdirSync(outDir,{recursive:true})
  // A fresh profile per launch: every Chrome process of this run carries this exact path.
  profileDir=mkdtempSync(join(outDir,'chrome-profile-'))
  evidence.chromeProfileDir=profileDir
  const before=await chromeProcs()
  evidence.chromeForeignBefore=before?split(before,profileDir).foreign.map(p=>p.pid):[]
  ctx=await chromium.launchPersistentContext(profileDir,{channel:'chrome',headless:process.env.HG_GPU_HEADED!=='1',
    args:['--disable-background-networking','--disable-extensions','--ignore-gpu-blocklist','--enable-gpu-rasterization'],
    offline:true,serviceWorkers:'block',reducedMotion:'no-preference',viewport:{width:1132,height:780}})
  page=ctx.pages()[0]??await ctx.newPage()
  page.setDefaultTimeout(25_000)
  page.on('pageerror',e=>evidence.problems.push('pageerror: '+e.message.slice(0,200)))
  page.on('console',m=>{if(m.type()==='error')evidence.problems.push('console: '+m.text().slice(0,200))})
  await page.addInitScript(()=>{
    const original=HTMLCanvasElement.prototype.getContext
    window.stageGL=[];window.csp=[];window.lost=0
    document.addEventListener('securitypolicyviolation',e=>window.csp.push(e.violatedDirective),true)
    document.addEventListener('webglcontextlost',()=>window.lost++,true)
    HTMLCanvasElement.prototype.getContext=function(kind){
      const gl=original.apply(this,arguments)
      if(kind==='webgl2'&&gl&&!window.stageGL.includes(gl))window.stageGL.push(gl)
      return gl
    }
    // Count how often page code schedules a frame; the recorder uses the original.
    const raf=window.requestAnimationFrame.bind(window)
    window.__raf=raf;window.__rafCalls=0
    window.requestAnimationFrame=cb=>{window.__rafCalls++;return raf(cb)}
  })
  await page.goto(html.href)
  await page.waitForSelector('body[data-ready="true"]')
  await page.evaluate(()=>document.fonts.ready)
  await page.waitForFunction(()=>{const g=window.genieRoom;return g&&g.idle&&g.frames>2&&g.source==='glb-full'},null,{timeout:40_000})
  samples=[]
  sampler=setInterval(async()=>{const v=await vram();if(v!==null)samples.push(v)},500)
}
after(async()=>{
  clearInterval(sampler)
  if(ctx){
    evidence.chromeOwnPids=(await chromeProcs()||[]).filter(p=>ownsProfile(p.cmd,profileDir)).map(p=>p.pid)
    evidence.vram.peakMiB=Math.max(...samples,evidence.vram.baselineMiB??0)
    evidence.vram.samples=samples
    // The browser handle first; process termination only for leftovers carrying the exact profile path.
    try{await ctx.close()}catch(e){evidence.notes.push('context close: '+e.message.slice(0,100))}
    let procs=await chromeProcs()
    evidence.chromeLeftoverAfterClose=procs?split(procs,profileDir).own.map(p=>p.pid):[]
    for(const pid of evidence.chromeLeftoverAfterClose){try{process.kill(Number(pid))}catch{}}
    await new Promise(r=>setTimeout(r,2500))
    procs=await chromeProcs()
    if(procs){
      const {own,foreign}=split(procs,profileDir)
      evidence.chromeStillOwnedAfterKill=own.map(p=>p.pid)
      evidence.chromeForeignAfter=foreign.map(p=>p.pid)
      evidence.chromeForeignMissingAfter=evidence.chromeForeignBefore.filter(pid=>!evidence.chromeForeignAfter.includes(pid))
    }
    evidence.vram.afterMiB=await vram()
    // Remove only the profile this run created.
    if(profileDir&&basename(profileDir).startsWith('chrome-profile-')&&resolve(profileDir).startsWith(outDir))
      try{rmSync(profileDir,{recursive:true,force:true})}catch(e){evidence.notes.push('profile cleanup: '+e.message.slice(0,100))}
  }
  evidence.finishedAt=new Date().toISOString()
  if(booted){
    mkdirSync(outDir,{recursive:true})
    const file=join(outDir,`perf-gpu-${evidence.startedAt.replace(/[:.]/g,'-')}-${process.pid}.json`)
    writeFileSync(file,JSON.stringify(evidence,null,2))
    console.log('EVIDENCE',file)
  }
})

// One recorder, in the page. action: what to trigger at t0 (none = rest window).
// Condition checks are fixed code, not eval, so page CSP is irrelevant.
const record=spec=>page.evaluate(spec=>new Promise(resolve=>{
  const raf=window.__raf,ts=[],loaf=[]
  let po=null
  try{po=new PerformanceObserver(l=>{for(const e of l.getEntries())if(e.duration>50)loaf.push(Math.round(e.duration))})
    po.observe({type:'long-animation-frame',buffered:false})}catch{po=null}
  const f0=window.genieRoom?.frames??0,raf0=window.__rafCalls
  const zoomNow=()=>document.querySelector('.roomComposition')?.dataset.zoom
  const act={
    tier:v=>[...document.querySelectorAll('#homeRoom button')].find(b=>b.textContent.trim()===v).click(),
    treeLink:()=>document.querySelector('.roomLeft button').click(),
    picker:i=>{const b=document.querySelectorAll('.roomPickers button');b[i<0?b.length+i:i].click()},
    back:()=>[...document.querySelectorAll('.roomRail button')].filter(b=>b.offsetParent&&b.textContent.trim().startsWith('←')).at(-1).click(),
    notes:()=>[...document.querySelectorAll('#homeRoom button')].find(b=>b.getAttribute('aria-label')==='Open Notes').click(),
  }
  const shown={tier:g=>g?.actual===spec.value&&!g.reason,zoom:()=>zoomNow()===spec.value}
  let t0=performance.now(),shownAt=null,doneAt=null,maxCost=0
  if(spec.action)act[spec.action](spec.arg)
  const tick=t=>{
    ts.push(t)
    const g=window.genieRoom
    if(g&&g.ms>maxCost)maxCost=g.ms
    const now=performance.now()
    if(spec.shown&&shownAt===null&&g&&g.frames>f0&&shown[spec.shown](g))shownAt=now-t0
    if(spec.shown&&doneAt===null&&shownAt!==null&&g.idle)doneAt=now-t0
    if(t-t0<spec.ms)raf(tick)
    else{
      po?.disconnect()
      const g2=window.genieRoom
      resolve({ts,loaf,shownAt,doneAt,maxCost,roomFrames:(g2?.frames??0)-f0,rafCalls:window.__rafCalls-raf0,
        loafSupported:po!==null,mode:g2?.actual,source:g2?.source,reason:g2?.reason,idle:g2?.idle,zoom:zoomNow()})
    }
  }
  raf(tick)
}),spec)
function summarize(r){
  const st=stats(r.ts)
  return {...st,sampleFrameMs:st.p50,roomFrames:r.roomFrames,maxRenderMs:r.roomFrames?Math.round(r.maxCost*100)/100:null,
    loafOver50ms:r.loaf,observedShownMs:r.shownAt&&Math.round(r.shownAt),observedIdleMs:r.doneAt&&Math.round(r.doneAt),
    actual:r.mode,source:r.source,reason:r.reason,zoom:r.zoom}
}
function judge(label,s,p95Limit,transition){
  if(s.p95>p95Limit)miss(label+' p95 ms',s.p95,p95Limit)
  if(transition){
    const d=s.observedIdleMs??s.observedShownMs
    if(d===null||d===undefined||d>LIMITS.transitionMs)miss(label+' observed transition ms (idle, else shown; +/- one frame)',d??'not reached',LIMITS.transitionMs)
  }
}
// Visible output of the room right now: the printed #roomCanvas pixels plus the room's own markers.
const probe=()=>page.evaluate(()=>{
  const c=document.getElementById('roomCanvas'),v=document.getElementById('homeRoom')
  const s=document.createElement('canvas');s.width=c.width;s.height=c.height
  const x=s.getContext('2d',{willReadFrequently:true});x.drawImage(c,0,0)
  const d=x.getImageData(0,0,s.width,s.height).data
  let h=2166136261,lit=0
  for(let i=0;i<d.length;i+=4){
    if(d[i]+d[i+1]+d[i+2]>60)lit++
    h=Math.imul(h^(d[i]|d[i+1]<<8|d[i+2]<<16),16777619)
  }
  return {mode:v?.dataset.mode,source:v?.dataset.source,markerFrames:Number(v?.dataset.frames),canvasW:c.width,canvasH:c.height,
    litPx:lit,litPct:Math.round(lit/(d.length/4)*10000)/100,hash:(h>>>0).toString(16)}
})
// The tier must show itself: marker says the tier, canvas is not blank.
function assertVisible(tier,p){
  assert.equal(p.mode,tier,tier+': #homeRoom data-mode is '+p.mode)
  assert.ok(p.markerFrames>0,tier+': #homeRoom data-frames is '+p.markerFrames)
  assert.ok(p.litPx>0&&p.litPct>=0.5,tier+': canvas looks blank ('+p.litPct+'% lit)')
}
async function guard(){
  const g=await page.evaluate(()=>({lost:window.lost,csp:window.csp,gl:window.stageGL.length}))
  assert.equal(g.lost,0,'WebGL context lost')
  assert.deepEqual(g.csp,[],'CSP violation')
  const csp=evidence.problems.filter(p=>/content security policy|csp/i.test(p))
  assert.deepEqual(csp,[],'CSP console error')
  const err=evidence.problems.filter(p=>p.startsWith('pageerror'))
  assert.deepEqual(err,[],'page error')
}
const gated=(name,fn)=>test(reg(name),{timeout:180_000},async t=>{
  started++
  if(!GPU){t.skip(SKIP);return}
  if(!booted)await boot()
  await fn(t)
  await guard()
})

// Always runs (no Chrome, no GPU): a Chrome with another profile path is never "ours".
test(reg('profile matcher selects only this run\'s Chrome'),()=>{
  started++
  const d='D:\\ev\\chrome-profile-abc'
  const mine=[`"C:\\Chrome\\chrome.exe" --user-data-dir="${d}" --type=gpu-process`,
    `chrome.exe --user-data-dir=${d} --remote-debugging-pipe`,
    `chrome.exe --crash-dumps-dir=${d}\\Crashpad --type=renderer`]
  const foreign=['"C:\\Chrome\\chrome.exe" --user-data-dir="D:\\ev\\chrome-profile-abcd" --type=gpu-process',
    '"C:\\Chrome\\chrome.exe" --user-data-dir="D:\\other\\chrome-profile-abc"',
    '"C:\\Chrome\\chrome.exe" --user-data-dir="C:\\Users\\u\\AppData\\Local\\Temp\\playwright_chromiumdev_profile-1" --type=gpu-process',
    '"C:\\Chrome\\chrome.exe" --user-data-dir="D:\\ev\\xchrome-profile-abc"',
    '"C:\\Chrome\\chrome.exe"']
  mine.forEach(c=>assert.ok(ownsProfile(c,d),'should own: '+c))
  foreign.forEach(c=>assert.ok(!ownsProfile(c,d),'must not own: '+c))
  const procs=[...mine,...foreign].map((cmd,i)=>({pid:String(i),cmd}))
  assert.deepEqual(split(procs,d).own.map(p=>p.pid),['0','1','2'])
  assert.deepEqual(split(procs,d).foreign.map(p=>p.pid),['3','4','5','6','7'])
})

gated('renderer is the hardware GPU, not a software rasterizer',async()=>{
  // Contexts are recorded in creation order and the room disposes (and loses) its first renderer when the
  // god slice mounts, so index 0 is not the live one. Judge every live context; report the first connected one.
  const r=await page.evaluate(()=>{
    const info=gl=>{
      const e=gl.getExtension('WEBGL_debug_renderer_info')
      return {renderer:e?gl.getParameter(e.UNMASKED_RENDERER_WEBGL):null,vendor:e?gl.getParameter(e.UNMASKED_VENDOR_WEBGL):null,
        version:gl.getParameter(gl.VERSION),connected:gl.canvas.isConnected}
    }
    const live=window.stageGL.filter(gl=>!gl.isContextLost()).map(info)
    return {recorded:window.stageGL.length,live,...(live.find(c=>c.connected)??live[0]??{renderer:null,vendor:null,version:null})}
  })
  evidence.renderer=r
  console.log('RENDERER',r.renderer)
  assert.ok(r.live.length,'no live WebGL2 context ('+r.recorded+' recorded, all lost)')
  assert.ok(r.renderer,'no WEBGL_debug_renderer_info')
  // Every live context must be classifiable: a null/empty renderer string cannot pass as "not software".
  r.live.forEach((c,i)=>assert.ok(typeof c.renderer==='string'&&c.renderer.trim().length>0,'live context #'+i+' (connected='+c.connected+') exposes no renderer string; cannot classify it'))
  r.live.forEach((c,i)=>assert.doesNotMatch(c.renderer,/swiftshader|llvmpipe|basic render|software/i,'software renderer on live context #'+i+': '+c.renderer))
  evidence.chromeGpuProcess=await ownGpuPids()
  evidence.computeAppsDuring=await computeApps()
  evidence.chromeGpuPidListedInComputeApps=evidence.chromeGpuProcess.some(pid=>evidence.computeAppsDuring.some(l=>l.split(',')[0].trim()===pid))
})

gated('each tier at rest',async()=>{
  for(const tier of TIERS){
    if(tier!=='3D'){
      await page.evaluate(v=>[...document.querySelectorAll('#homeRoom button')].find(b=>b.textContent.trim()===v).click(),tier)
      await page.waitForFunction(v=>window.genieRoom?.actual===v&&window.genieRoom.idle,tier,{timeout:25_000})
    }
    await page.waitForTimeout(1000)
    const s=summarize(await record({ms:REST_MS}))
    evidence.rest[tier]=s
    assert.equal(s.actual,tier,tier+' did not render as itself: '+s.reason)
    // Rest may legitimately draw zero frames; the visible output must still be this tier's.
    const p=await probe()
    evidence.tierPixels[tier]=p
    assertVisible(tier,p)
    judge('rest '+tier,s,LIMITS.restP95,false)
  }
  const hashes=TIERS.map(t=>evidence.tierPixels[t].hash)
  assert.equal(new Set(hashes).size,TIERS.length,'tiers are not visually distinct (canvas hashes '+hashes.join(',')+')')
  // leave the room on 3D for the transition tests
  await page.evaluate(()=>[...document.querySelectorAll('#homeRoom button')].find(b=>b.textContent.trim()==='3D').click())
  await page.waitForFunction(()=>window.genieRoom?.actual==='3D'&&window.genieRoom.idle,null,{timeout:25_000})
})

gated('each tier switch',async()=>{
  const order=['2.5D','2D','Extreme ASCII','3D']
  let from='3D'
  for(const to of order){
    await page.waitForTimeout(800)
    const before=await probe()
    const s=summarize(await record({ms:TRANS_MS,action:'tier',arg:to,shown:'tier',value:to}))
    const after=await probe()
    s.pixels={before:before.hash,after:after.hash,litPct:after.litPct,markerFrames:after.markerFrames,source:after.source}
    evidence.tierSwitch[from+' -> '+to]=s
    assert.equal(s.actual,to,'tier '+to+' failed to render: '+s.reason)
    assert.ok(s.roomFrames>0,'tier '+to+': room frame counter did not advance after the switch')
    assert.ok(s.observedShownMs!==null,'tier '+to+': target state never observed')
    assertVisible(to,after)
    assert.notEqual(after.hash,before.hash,'tier '+from+'->'+to+': canvas output did not change')
    judge('tier '+from+'->'+to,s,LIMITS.transP95,true)
    from=to
  }
})

gated('each zoom transition',async()=>{
  const steps=[
    ['Z2->Z0','treeLink','Z0'],['Z0->Z1','picker','Z1',0],['Z1->Z3','picker','Z3',-1],
    ['Z3->Z1','back','Z1'],['Z1->Z0','back','Z0'],['Z0->Z2','treeLink','Z2'],
    ['Z2->Z3 (direct jump)','notes','Z3'],['Z3->Z2','treeLink','Z2'],
  ]
  for(const [name,action,value,arg] of steps){
    await page.waitForTimeout(800)
    const s=summarize(await record({ms:TRANS_MS,action,arg,shown:'zoom',value}))
    evidence.zoom[name]=s
    assert.equal(s.zoom,value,name+' did not reach '+value)
    assert.ok(!s.reason&&s.actual,name+' rendering failed: '+s.reason)
    judge('zoom '+name,s,LIMITS.transP95,true)
  }
  evidence.notes.push('Z1<->Z2 has no direct UI edge: the chain goes Z2->Z0->Z1->Z3->Z1->Z0->Z2 plus Z2<->Z3 direct. Zoom measured on the 3D tier only.')
})

gated('page goes calm after it settles',async()=>{
  for(const tier of TIERS){
    await page.evaluate(v=>[...document.querySelectorAll('#homeRoom button')].find(b=>b.textContent.trim()===v).click(),tier)
    await page.waitForFunction(v=>window.genieRoom?.actual===v,tier,{timeout:25_000})
    await page.waitForTimeout(2500)
    // No recorder here: it would itself keep scheduling frames.
    const a=await page.evaluate(()=>({f:window.genieRoom.frames,idle:window.genieRoom.idle,raf:window.__rafCalls}))
    await page.waitForTimeout(3000)
    const b=await page.evaluate(()=>({f:window.genieRoom.frames,idle:window.genieRoom.idle,raf:window.__rafCalls}))
    evidence.calm[tier]={roomFramesIn3s:b.f-a.f,pageRafCallsIn3s:b.raf-a.raf,idleBefore:a.idle,idleAfter:b.idle,
      stopsScheduling:b.raf-a.raf===0&&b.f-a.f===0}
    if(!evidence.calm[tier].stopsScheduling)console.log('NOTE keeps rendering after settle:',tier,JSON.stringify(evidence.calm[tier]))
  }
})

gated('long-animation-frame availability',async()=>{
  evidence.loaf.supported=await page.evaluate(()=>PerformanceObserver.supportedEntryTypes.includes('long-animation-frame'))
  const all=[...Object.values(evidence.rest),...Object.values(evidence.tierSwitch),...Object.values(evidence.zoom)]
  evidence.loaf.totalOver50ms=all.flatMap(s=>s.loafOver50ms)
  evidence.loaf.max=Math.max(0,...evidence.loaf.totalOver50ms)
})
