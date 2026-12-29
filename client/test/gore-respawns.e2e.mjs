// Repeat New dummy inside one Box World session. Keep room saves and local
// test splatters inside the test browser. The relay has its own live test.
import {protectRoom} from './protect-room.mjs'
import assert from 'node:assert/strict'
import {mkdir,writeFile} from 'node:fs/promises'
import {resolve} from 'node:path'
import {pathToFileURL} from 'node:url'
import {execFileSync} from 'node:child_process'
import {cityRequire,pinned} from '../../scaffold/interface/grid05a/build.mjs'
pinned('package-lock.json')
const {chromium}=cityRequire('playwright')
const url=new URL(process.env.WORLD_URL || pathToFileURL(resolve(import.meta.dirname,'../WorldTree.local.html')))
assert.ok(url.protocol==='file:' || url.protocol==='http:' && ['localhost','127.0.0.1'].includes(url.hostname))
url.searchParams.set('sandbox','1')
url.hash='dev'
const out=resolve(process.env.SUITE_PROOF || 'artifacts/visual-suite/respawns')
await mkdir(out,{recursive:true})
const gpu=()=>{try{return parseFloat(execFileSync('nvidia-smi',['--query-gpu=memory.used','--format=csv,noheader,nounits'],{windowsHide:true,encoding:'utf8'}))}catch{return null}}
const result={url:url.href,deviceBeforeMiB:gpu(),errors:[],passes:[]}
const browser=await chromium.launch({channel:'chrome',args:['--disable-background-networking','--disable-extensions','--use-angle=d3d11','--enable-gpu','--ignore-gpu-blocklist']})
try{
 const page=await browser.newPage({offline:url.protocol==='file:',viewport:{width:1280,height:720}})
 await protectRoom(page,url)
 await page.addInitScript(()=>{
   const send=WebSocket.prototype.send
   WebSocket.prototype.send=function(msg){
     if(typeof msg==='string')try{if(JSON.parse(msg)?.event==='gore_trigger')return}catch{}
     return send.call(this,msg)
   }
 })
 page.on('pageerror',e=>result.errors.push(e.name))
 await page.goto(url.href,{waitUntil:'domcontentloaded',timeout:180000})
 await page.waitForFunction(()=>window.dev?.level==='base' && window.ready && dev.stage.post.look.uWarp.value<.001,null,{timeout:150000})
 result.pre=await page.evaluate(async()=>{
  const {stage,suiteControls}=dev
  suiteControls.configure({mode:'standard'})
  const g=stage.renderer.getContext(),e=g.getExtension('WEBGL_debug_renderer_info')
  window.raf=()=>new Promise(done=>requestAnimationFrame(done))
  window.mem=()=>({...stage.renderer.info.memory,programs:stage.renderer.info.programs.length,glError:g.getError()})
  stage.resume()
  // Two 120-frame sweeps let the initial Symbols wrappers retire before
  // measuring the stable Standard scene.
  for(let i=0;i<255;i++)await raf()
  return {device:g.getParameter(e?e.UNMASKED_RENDERER_WEBGL:g.RENDERER),...mem()}
 })
 for(let i=0;i<=10;i++){
   const record=await page.evaluate(async ({index,settle})=>{
     const {gore}=dev
     const start=performance.now()
     if(!await gore.action('spawn'))throw Error('Failed to spawn')
     if(gore.status.fragments || gore.status.limbs!==6 || gore.status.grabbed)throw Error('Fresh dummy still owns old debris or a grip')
     const ready=performance.now()-start
     for(let i=0;i<settle;i++)await raf()
     const begin=performance.now()
     gore.action('gib')
     const trigger=performance.now()-begin
     const times=[await raf()]
     const firstCallback=performance.now()-begin
     for(let i=1;i<92;i++)times.push(await raf())
     const tail=times.slice(2).map((t,i)=>t-times[i+1]).sort((a,b)=>a-b)
     const active={...mem(),fragments:gore.status.fragments,prepared:gore.status.preparedGibs,fluidTargets:gore.status.fluidTargets}
     return {index,ready,trigger,settle,firstCallback,firstFrame:times[1]-times[0],worst:tail.at(-1),
       fps:Math.round(10000*tail.length/(times.at(-1)-times[1]))/10,p95:tail[85],active}
   },{index:i,settle:!i&&process.env.GORE_IDLE==='1'?260:12})
   record.deviceAfterMiB=gpu()
   if(!i)result.warmup=record
   else result.passes.push(record)
   console.log(i,record.fps,record.ready,JSON.stringify(record.active),record.deviceAfterMiB)
   assert.equal(record.active.fragments,12)
   assert.equal(record.active.prepared,i+1)
   assert.equal(record.active.glError,0)
   if(!i && process.env.GORE_IDLE==='1') {
     // The long-aim run is a hardware regression check. Catch deferred
     // driver compilation on the first or subsequent frames of the burst.
     assert.ok(Math.max(record.firstCallback,record.firstFrame,record.worst)<250,'Visible first-use shader stall')
   }
   if(i>1)for(const k of ['geometries','textures','programs'])
     assert.ok(record.active[k]<=result.passes[0].active[k]+1,'Resource growth in '+k)
 }
 result.post=await page.evaluate(async()=>{dev.gore.stop();for(let i=0;i<45;i++)await raf();return {...mem(),active:dev.gore.active}})
 result.deviceAfterMiB=gpu()
 const median=key=>{const t=result.passes.map(p=>p[key]).sort((a,b)=>a-b);return (t[4]+t[5])/2}
 result.medianFPS=median('fps')
 result.medianReadyMs=median('ready')
 result.medianTriggerMs=median('trigger')
 result.maxDeviceMiB=Math.max(...result.passes.map(p=>p.deviceAfterMiB),result.deviceAfterMiB)
 assert.deepEqual(result.errors,[])
 assert.equal(result.post.active,false)
 assert.equal(result.post.glError,0)
 for(const k of ['geometries','textures'])assert.equal(result.post[k],result.pre[k],k+' after cleanup')
 assert.ok(result.post.programs<=result.pre.programs,'Extra material programs after cleanup')
 if(result.deviceBeforeMiB && result.maxDeviceMiB)assert.ok(result.maxDeviceMiB-result.deviceBeforeMiB<3072)
 result.pass=true
}finally{
 await browser.close()
 await writeFile(out+'/respawns.json',JSON.stringify(result,null,2)+'\n')
}
