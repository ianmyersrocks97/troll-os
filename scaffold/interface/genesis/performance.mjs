// Reproduce a local, software-only viewport run. No server, persistent
// browser profile, alterable clock, generated build or application patch.
import {createHash} from 'node:crypto'
import {lstatSync,mkdirSync,readFileSync,writeFileSync} from 'node:fs'
import {join,resolve,dirname,basename} from 'node:path'
import {pathToFileURL} from 'node:url'
import {setTimeout as delay} from 'node:timers/promises'
import {cityRequire} from '../grid05a/build.mjs'

const output=resolve('D:/hive-work/genesis-checks-1217/performance')
const source=resolve(import.meta.dirname,'HexGenieOS.html')
const screens=[
  {name:'desktop',width:1440,height:900,dpr:1,touch:false,fps:60},
  {name:'phone',width:390,height:844,dpr:2,touch:true,fps:30},
  {name:'watch',width:240,height:240,dpr:2,touch:true,fps:30}
]
const materials=['water','cloth','fire','crystal']
const destinations=[['settings','tune'],['messages','daily'],['phone','daily'],['clock','daily']]
const hash=data=>createHash('sha256').update(data).digest('hex')
const round=x=>Number.isFinite(x)?Number(x.toFixed(2)):null
function need(ok,message){if(!ok)throw Error(message)}

function regular(path){
  const st=lstatSync(path)
  need(st.isFile()&&!st.isSymbolicLink()&&st.nlink===1&&st.size>0&&st.size<4e6,'Expected a regular local desk file')
  return readFileSync(path)
}
function freeze(input){
  mkdirSync(output,{recursive:true})
  for(let dir=output;dir!==dirname(dir);dir=dirname(dir)){
    const st=lstatSync(dir)
    need(st.isDirectory()&&!st.isSymbolicLink(),'Invalid performance scratch directory')
  }
  need(input===source||dirname(input)===output&&/^HexGenieOS-[\da-f]{12}\.html$/.test(basename(input)),
    'Use the standalone desk or a frozen benchmark copy')
  const data=regular(input),sha256=hash(data)
  const file=join(output,'HexGenieOS-'+sha256.slice(0,12)+'.html')
  if(input!==source)need(input===file,'Snapshot name does not match the content')
  need(['genieStats','targetFPS','lastDrawMs'].every(k=>data.includes(k)),'This build lacks public performance counters')
  if(input!==file){
    try{writeFileSync(file,data,{flag:'wx'})}
    catch(e){if(e.code!=='EEXIST')throw e}
  }
  need(hash(regular(file))===sha256,'Altered performance snapshot')
  return {file,sha256,bytes:data.length}
}

// Samples observe requestAnimationFrame callbacks. Only a change in the
// application's own draw counter counts as a render.
function observe(){
  const b=window.deskProbe={frames:[],events:[],launches:[],marks:{},first:{},faults:0}
  const now=()=>performance.now()
  let opening
  const byId=id=>document.getElementById(id)
  function stamp(type){
    const s=window.genieStats
    b.events.push({type,t:now(),visibility:document.visibilityState,draws:s?.draws??0})
  }
  for(const event of ['freeze','resume','visibilitychange'])document.addEventListener(event,()=>stamp(event))
  for(const event of ['keydown','pointerdown','pointerup','pointercancel']){
    window.addEventListener(event,e=>{
      if(event==='keydown'&&!['Escape','F2'].includes(e.key))return
      if(e.key==='F2'&&!document.body.dataset.page){
        opening={start:now(),draws:window.genieStats.draws}
        b.launches.push(opening)
      }
      stamp(e.key||event)
    },true)
  }
  window.addEventListener('click',e=>{
    if(!opening||opening.activation)return
    const bud=e.target.closest?.('#genie-ring [data-place]')
    if(!bud)return
    opening.activation=now()
    opening.place=bud.dataset.place
    opening.beforePanel=window.genieStats.draws
  },true)
  window.addEventListener('click',()=>{
    if(opening?.activation&&!opening.dom&&document.body.dataset.page===opening.place&&
        !byId('surface').hidden&&document.activeElement===byId('title'))opening.dom=now()
  })
  function visible(el){
    const r=el.getBoundingClientRect()
    return r.right>0&&r.left<innerWidth&&r.bottom>0&&r.top<innerHeight&&r.width>0&&r.height>0
  }
  function panels(s){
    if(!opening||opening.tail)return
    if(!opening.menu&&!byId('genie-ring').hidden){
      opening.menu=now()
      opening.inMenuFocus=byId('genie-ring').contains(document.activeElement)
    }
    if(!opening.dom)return
    if(!opening.usable&&s.draws>opening.beforePanel){
      const panel=byId('surface')
      const control=byId('content').querySelector('select,textarea,button,#localTime')
      if(!control||control.disabled||!control.getClientRects().length||!panel.getClientRects().length)return
      opening.titleInView=visible(byId('title'))
      opening.controlInView=visible(control)
      opening.focused=document.activeElement===byId('title')
      opening.usable=now()
    }else if(opening.usable&&!opening.paintOpportunity)opening.paintOpportunity=now()
    if(opening.paintOpportunity&&!document.querySelector('.travelling'))opening.tail=now()
  }
  function sample(ts){
    const s=window.genieStats
    if(s?.draws){
      const t=now()
      if(!b.first.draw)b.first.draw=t
      if(!b.first.page&&s.glyphPage!=='measuring'){
        b.first.page=t;b.first.glyphPage=s.glyphPage;b.first.extended=s.extended
      }
      if(!Number.isFinite(s.lastDrawMs)||!Number.isFinite(s.draws)||!s.targetFPS||!s.rows||!s.cols)b.faults++
      if(b.frames.length>=20000){b.faults++;return}
      b.frames.push([t,ts,s.draws,s.lastDrawMs,s.targetFPS,s.cols,s.rows,s.physicsStride])
      panels(s)
    }
    requestAnimationFrame(sample)
  }
  const observer=new MutationObserver(()=>{
    if(document.body?.dataset.ready!=='true'||!window.genieStats)return
    observer.disconnect()
    b.first.ready=now()
    requestAnimationFrame(sample)
  })
  observer.observe(document,{attributes:true,attributeFilter:['data-ready'],subtree:true})
}

function series(values){
  const v=values.slice().sort((a,b)=>a-b)
  const pct=q=>round(v[Math.max(0,Math.ceil(v.length*q)-1)])
  return {p50:pct(.5),p95:pct(.95),p99:pct(.99),max:pct(1)}
}
function summarize(frames,start,end,target){
  const points=frames.filter(f=>f[0]>=start&&f[0]<=end)
  need(points.length>=2,'Insufficient frame observations')
  const a=points[0],b=points.at(-1),elapsed=b[0]-a[0],draws=b[2]-a[2]
  const committed=points.filter((x,i)=>i>0&&x[2]!==points[i-1][2])
  const gaps=committed.slice(1).map((f,i)=>f[0]-committed[i][0])
  const expected=1000/target
  return {elapsedMs:round(elapsed),draws,drawFPS:round(draws*1000/elapsed),targetFPS:target,
    observedTargets:[...new Set(points.map(x=>x[4]))],rafFPS:round((points.length-1)*1000/(b[1]-a[1])),
    drawMs:series(committed.map(f=>f[3])),intervalMs:series(gaps),
    absoluteResidualMs:series(gaps.map(ms=>Math.abs(ms-expected))),
    lateIntervals:gaps.filter(ms=>ms>expected*1.5).length,intervalCount:gaps.length,
    unsampledDraws:draws-committed.length,coarseFrames:committed.filter(f=>f[7]===2).length,
    maxCells:Math.max(...points.map(f=>f[5]*f[6])),maxCols:Math.max(...points.map(f=>f[5]))}
}

const phases=async(page,key)=>page.evaluate(k=>{deskProbe.marks[k]=performance.now()},key)
const wait=async(page,fn,timeout=6000)=>page.waitForFunction(fn,undefined,{timeout})
async function command(page,text){
  await page.fill('#command',text)
  await page.press('#command','Enter')
}
async function panels(page){
  for(const [place,section] of destinations){
    await page.keyboard.press('F2')
    await wait(page,()=>!!deskProbe.launches.at(-1)?.menu)
    await page.focus('#do-'+section)
    await page.keyboard.press('Enter')
    await page.focus('#do-page-'+place)
    need(await page.evaluate(()=>document.activeElement.dataset.place)===place,'Cannot focus '+place+' by keyboard')
    await page.keyboard.press('Enter')
    await wait(page,()=>!!deskProbe.launches.at(-1)?.tail)
    need(await page.evaluate(()=>document.body.dataset.page)===place,'Wrong keyboard destination')
    await page.keyboard.press('Escape')
    await wait(page,()=>document.activeElement.id==='heart'&&genieStats.shape==='breathe')
    await delay(160)
  }
}
async function contact(page,cdp,profile,kind){
  await command(page,'forge')
  await page.getByLabel('Material',{exact:true}).selectOption(kind)
  await command(page,'home')
  await wait(page,()=>!document.body.dataset.page&&genieStats.shape==='breathe')
  await delay(580)
  const rect=await page.locator('#stage').boundingBox()
  const r=Math.min(rect.width*.385,rect.height*.44)
  const cx=rect.x+rect.width/2,cy=rect.y+rect.height/2
  const move=async(action,x,y)=>{
    if(profile.touch){
      await cdp.send('Input.dispatchTouchEvent',{type:{down:'touchStart',move:'touchMove',up:'touchEnd'}[action],
        touchPoints:action==='up'?[]:[{id:1,x,y}]})
    }else if(action==='move')await page.mouse.move(x,y)
    else if(action==='down')await page.mouse.down()
    else await page.mouse.up()
  }
  if(!profile.touch)await move('move',cx,cy-r*.17)
  await phases(page,kind+'Start')
  const start=performance.now()
  await move('down',cx,cy-r*.17)
  // Sample the same bounded figure-eight at ~25 input events per second.
  // Never queue a burst of events to compensate for a slow machine.
  let moves=0
  while(true){
    const elapsed=performance.now()-start
    if(elapsed>=1550)break
    const a=elapsed/1550*Math.PI*2+.18
    await move('move',cx+r*.57*Math.sin(a),cy+r*(.28*Math.sin(2*a)-.17))
    moves++
    await delay(Math.max(1,40-(performance.now()-start-elapsed)))
  }
  await move('up')
  await phases(page,kind+'Up')
  await delay(1850)
  await phases(page,kind+'End')
  need(await page.evaluate(()=>genieStats.shape==='breathe'&&!document.body.dataset.page),'Unexpected menu during drag')
  return moves
}

async function profileRun(browser,url,profile,smoke){
  const {width,height,touch,dpr}=profile
  const page=await browser.newPage({viewport:{width,height},deviceScaleFactor:dpr,isMobile:touch,hasTouch:touch,
    offline:true,serviceWorkers:'block',reducedMotion:'no-preference',acceptDownloads:false})
  const errors=[]
  try{
    page.setDefaultTimeout(9000)
    page.on('pageerror',()=>errors.push('page error'))
    page.on('console',m=>{if(m.type()==='error')errors.push('console error')})
    page.on('popup',()=>errors.push('unexpected popup'))
    page.on('websocket',()=>errors.push('unexpected socket'))
    await page.route('**/*',route=>{
      const address=route.request().url()
      if(address===url||/^(blob|data):/.test(address))return route.continue()
      errors.push('non-local request');return route.abort()
    })
    await page.addInitScript(observe)
    const begin=performance.now()
    await page.goto(url,{waitUntil:'load'})
    const loadWall=performance.now()-begin
    await wait(page,()=>!!deskProbe.first.draw)
    const drawWall=performance.now()-begin
    if(!smoke)await wait(page,()=>!!deskProbe.first.page,28000)
    const ready=await page.evaluate(()=>({
      ...deskProbe.first,load:performance.getEntriesByType('navigation')[0]?.loadEventEnd,
      innerWidth,innerHeight,dpr:devicePixelRatio,offline:!navigator.onLine,hidden:document.hidden,
      ready:deskProbe.first.ready,cols:genieStats.cols,rows:genieStats.rows,
      cssWidth:document.querySelector('canvas').clientWidth,cssHeight:document.querySelector('canvas').clientHeight
    }))
    need(ready.offline&&!ready.hidden,'Expected visible offline page')
    const load={wallLoadMs:round(loadWall),wallFirstDrawObservedMs:round(drawWall),...ready}
    await page.keyboard.press('Escape')
    await phases(page,'home')
    // Real elapsed time. No virtual clock, accelerated timers or injected wake.
    await delay(smoke?1350:33800)
    await phases(page,'homeEnd')
    await panels(page)
    await delay(300)
    // Attach after navigation. Opening a raw CDP session before a file: load
    // can clear Chrome's Playwright offline override for that document.
    const cdp=await page.context().newCDPSession(page)
    // Headless Playwright forces focused/visible tabs. A lifecycle freeze
    // request can succeed without actually stopping a single frame. Instead,
    // measure a real main-thread stall with Chrome's debugger in this context.
    await phases(page,'prePause')
    await cdp.send('Debugger.enable')
    let pause
    try{
      const halted=new Promise(resolve=>cdp.once('Debugger.paused',()=>resolve(true)))
      const stalled=page.evaluate(()=>{
        const start=performance.now(),draws=genieStats.draws
        debugger
        return {started:start,ended:performance.now(),draws,drawDelta:genieStats.draws-draws}
      })
      let timer
      try{
        const hit=await Promise.race([halted,stalled.then(()=>false),
          new Promise(resolve=>{timer=setTimeout(()=>resolve(false),5000)})])
        need(hit,'Chrome did not confirm renderer pause')
        await delay(1100)
        await cdp.send('Debugger.resume')
        pause=await stalled
      }finally{clearTimeout(timer)}
    }finally{await cdp.send('Debugger.disable')}
    await page.evaluate(s=>{deskProbe.pause=s},pause)
    await phases(page,'resumed')
    await delay(1150)
    await phases(page,'resumeEnd')
    const moves={}
    for(const kind of smoke?['water']:materials)moves[kind]=await contact(page,cdp,profile,kind)
    await page.emulateMedia({reducedMotion:'reduce'})
    await wait(page,()=>document.documentElement.dataset.hgMotion==='reduce')
    await delay(500)
    await phases(page,'paused')
    await delay(1350)
    await phases(page,'pauseEnd')
    await page.keyboard.press('F2')
    await wait(page,()=>!!deskProbe.launches.at(-1)?.menu)
    await page.keyboard.press('Escape')
    await wait(page,()=>genieStats.shape==='breathe')
    await delay(450)
    await phases(page,'pausedAgain')
    await delay(850)
    await phases(page,'pauseAgainEnd')
    await page.emulateMedia({reducedMotion:'no-preference'})
    await wait(page,()=>document.documentElement.dataset.hgMotion==='full')
    await phases(page,'restart')
    await delay(1200)
    await phases(page,'restartEnd')
    need(await page.evaluate(()=>!navigator.onLine),'Lost offline mode')
    const raw=await page.evaluate(()=>deskProbe)
    need(!raw.faults&&page.url()===url&&errors.length===0,'Invalid counters or browser errors '+errors.join(', '))
    const result=analyze(raw,profile,smoke,load,moves,pause)
    return {result,raw}
  }finally{await page.context().close()}
}

function analyze(raw,profile,smoke,load,moves,pause){
  const {frames,events,marks:m,launches}=raw
  const slice=(from,to,fps=profile.fps)=>summarize(frames,from,to,fps)
  const paused=slice(m.paused,m.pauseEnd)
  const pausedAfterInput=slice(m.pausedAgain,m.pauseAgainEnd)
  const restarted=slice(m.restart,m.restartEnd)
  const firstWake=frames.find(f=>f[0]>m.homeEnd&&f[4]===profile.fps&&f[2]>launches[0].draws)
  const idle=frames.find(f=>f[0]>m.home&&f[0]<m.homeEnd&&f[4]===15)
  const home=slice(m.home+250,smoke?m.homeEnd:m.home+29600)
  const fallback=idle&&m.homeEnd-idle[0]>700?slice(idle[0]+80,m.homeEnd,15):null
  const anchor=events.find(e=>e.type==='Escape')
  const delayMs=idle?round(idle[0]-anchor.t):null
  const launch=launches.slice(0,4).map(l=>({
    place:l.place,menuFrameMs:round(l.menu-l.start),activationToDOMMs:round(l.dom-l.activation),
    activationToUsableMs:round(l.usable-l.activation),keyToUsableMs:round(l.usable-l.start),
    keyToPaintOpportunityMs:round(l.paintOpportunity-l.start),keyToAnimationEndMs:round(l.tail-l.start),
    keyboard:l.focused&&l.inMenuFocus,titleInView:l.titleInView,controlInView:l.controlInView
  }))
  const interactions={}
  for(const [kind,dispatchedMoves] of Object.entries(moves)){
    const start=m[kind+'Start'],up=m[kind+'Up'],end=m[kind+'End']
    const pointer=events.filter(e=>e.t>=start&&e.t<=end&&e.type.startsWith('pointer')).map(e=>e.type)
    need(pointer.join('/')==='pointerdown/pointerup','Missing or canceled '+kind+' pointer contact')
    interactions[kind]={dispatchedMoves,drag:slice(start,up),release:slice(up+50,end)}
  }
  const maxCells=Math.max(...frames.map(f=>f[5]*f[6])),maxCols=Math.max(...frames.map(f=>f[5]))
  const afterPause=slice(m.resumed,m.resumeEnd)
  const blockedMs=round(pause.ended-pause.started)
  const restartFrame=frames.find(f=>f[0]>=pause.ended&&f[2]>pause.draws)
  const restartMs=restartFrame?round(restartFrame[0]-pause.ended):null
  const checks={
    cellCap:maxCells<=36000&&maxCols<=360,
    fullCadenceSelected:home.observedTargets.length===1&&home.observedTargets[0]===profile.fps,
    idleCadenceSelected:smoke?null:!!fallback&&delayMs>=29950&&delayMs<30750&&fallback.observedTargets.every(t=>t===15),
    wakeAfterIdle:smoke?null:!!firstWake,
    keyboardPanels:launch.length===4&&launch.every((l,i)=>l.keyboard&&l.place===destinations[i][0]),
    panelTime:launch.length===4&&launch.every(l=>l.keyToUsableMs!==null&&l.keyToUsableMs<=400),
    reducedStop:paused.draws===0&&pausedAfterInput.draws===0,
    reducedInputAndRestart:launches[4]?.menu>0&&restarted.draws>0,
    rendererPauseAndRestart:blockedMs>=1050&&pause.drawDelta===0&&afterPause.draws>0&&restartMs!==null
  }
  return {viewport:profile,load,maxCells,maxCols,home,
    idle:{transitionMs:delayMs,cadence:fallback,wakeAfterF2Ms:firstWake?round(firstWake[0]-launches[0].start):null},
    launch,interactions,rendererPause:{kind:'Chrome debugger',blockedMs,draws:pause.drawDelta,restartMs,afterPause},
    reduced:{paused,pausedAfterInput,restarted},checks}
}

async function main(){
  const args=process.argv.slice(2),smoke=args.includes('--smoke')
  const paths=args.filter(a=>a!=='--smoke')
  need(paths.length<=1,'Usage: node performance.mjs [frozen desk HTML] [--smoke]')
  const snapshot=freeze(paths[0]?resolve(paths[0]):source)
  const url=pathToFileURL(snapshot.file).href
  const started=new Date().toISOString()
  const prefix=(smoke?'smoke-':'run-')+snapshot.sha256.slice(0,12)+'-'+started.replace(/\D/g,'')
  const report=join(output,prefix+'.json')
  const scratch=join(output,prefix+'-tmp')
  mkdirSync(scratch)
  // Process-local scratch for the disposable Chrome profile and artifacts.
  process.env.TEMP=process.env.TMP=process.env.TMPDIR=scratch
  const launch=performance.now()
  const browser=await cityRequire('playwright').chromium.launch({channel:'chrome',headless:true,
    args:['--disable-gpu','--disable-background-networking','--disable-component-update','--disable-extensions','--disable-sync']})
  const summary={schema:1,started,mode:smoke?'smoke':'full',snapshot,browser:browser.version(),
    platform:process.platform,node:process.version,headless:true,gpuDisabled:true,offline:true,
    launchWallMs:round(performance.now()-launch),profiles:[]}
  console.log('Frozen desk',snapshot.sha256)
  try{
    for(const profile of screens){
      console.log('Measuring',profile.name)
      const {raw,result}=await profileRun(browser,url,profile,smoke)
      const bytes=JSON.stringify(raw)+'\n'
      const filename=prefix+'-'+profile.name+'.json'
      writeFileSync(join(output,filename),bytes,{flag:'wx'})
      result.samples={filename,sha256:hash(bytes)}
      summary.profiles.push(result)
      console.log(JSON.stringify({name:profile.name,home:result.home.drawFPS,idle:result.idle.cadence?.drawFPS,
        cells:result.maxCells,panels:result.launch.map(p=>p.keyToUsableMs),checks:result.checks}))
    }
  }finally{await browser.close()}
  need(hash(regular(snapshot.file))===snapshot.sha256,'Frozen desk changed during the run')
  summary.ended=new Date().toISOString()
  writeFileSync(report,JSON.stringify(summary,null,2)+'\n',{flag:'wx'})
  console.log('Measured',report)
  if(summary.profiles.some(p=>Object.values(p.checks).includes(false)))process.exitCode=1
}

if(process.argv[1]===import.meta.filename)await main()
