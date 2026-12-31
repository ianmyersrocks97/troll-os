// A disposable loopback process, isolated browser profiles and synthetic saves.
// Never accept an existing server here. Production smoke tests still protect saves.
import assert from 'node:assert/strict'
import {createServer} from 'node:net'
import {spawn} from 'node:child_process'
import {once} from 'node:events'
import {createInterface} from 'node:readline'
import {createHash} from 'node:crypto'
import {mkdir,mkdtemp,readFile,writeFile,unlink,rmdir} from 'node:fs/promises'
import {join,resolve} from 'node:path'
import {pathToFileURL} from 'node:url'
import {cityRequire,pinned} from '../../scaffold/interface/grid05a/build.mjs'
import {at} from '../src/world/room.js'

pinned('package-lock.json')
const root=resolve(import.meta.dirname,'../..')
const html=join(root,'client/WorldTree.local.html')
const folder=resolve(process.env.SUITE_PROOF || 'artifacts/visual-suite/isolated-room')
await mkdir(folder,{recursive:true})
const temporary=await mkdtemp(join(folder,'private-'))
const state=join(temporary,'boxworld_state.json')
const report={sessions:0,loads:0,protectedSmokes:[],errors:[]}
const allocator=createServer()
allocator.listen(0,'127.0.0.1')
await once(allocator,'listening')
const {port}=allocator.address()
await new Promise(done=>allocator.close(done))
const endpoint=new URL('http://127.0.0.1:'+port+'/?sandbox=1')
let child,browser
async function start(){
  assert(!child)
  child=spawn(process.env.BOX_PYTHON||'python',['-B','services/telemetry_daemon.py','--state',state,'--port',String(port)],
    {cwd:root,stdio:['ignore','ignore','pipe'],windowsHide:true})
  const stderr=createInterface({input:child.stderr})
  await new Promise((resolve,reject)=>{
    const timer=setTimeout(()=>reject(Error('Daemon startup timeout')),30000)
    const fail=()=>{clearTimeout(timer); reject(Error('Daemon failed to bind its own port'))}
    child.once('error',fail)
    child.once('exit',fail)
    stderr.on('line',line=>{
      if(!line.includes('World Tree: '+endpoint.origin+'/'))return
      clearTimeout(timer)
      child.off('exit',fail)
      child.off('error',fail)
      resolve()
    })
  })
  report.sessions++
}
async function stop(){
  if(!child)return
  if(child.exitCode===null && child.signalCode===null) {
    const exit=once(child,'exit')
    child.kill()
    await exit
  }
  child=null
}
async function verifyPage(){
  const res=await fetch(endpoint,{redirect:'error'})
  assert.equal(res.status,200)
  assert.match(res.headers.get('cache-control'),/no-store/)
  const data=Buffer.from(await res.arrayBuffer())
  const first=data.indexOf('<meta name="hg-telemetry"'),last=data.indexOf('">\n',first)+3
  assert(first>0 && first<4096 && last>first)
  const hash=createHash('sha256').update(data.subarray(0,first)).update(data.subarray(last)).digest('hex')
  assert.equal(hash,createHash('sha256').update(await readFile(html)).digest('hex'))
  report.servedHtml=hash
}
async function protectedSmoke(touch){
  const out=join(folder,touch?'http-touch':'http-desktop')
  const smoke=spawn(process.execPath,['client/test/box-release.e2e.mjs'],{cwd:root,
    stdio:'ignore',windowsHide:true,env:{...process.env,WORLD_URL:endpoint.href,BOX_TOUCH:touch?'1':'0',SUITE_PROOF:out}})
  const [code]=await once(smoke,'exit')
  assert.equal(code,0,'Production loopback smoke failed')
  assert(JSON.parse(await readFile(join(out,'release.json'))).pass)
  report.protectedSmokes.push(touch?'touch':'desktop')
}
async function profile(online=true){
  if(online)assert(child && child.exitCode===null)
  const url=online?new URL(endpoint):pathToFileURL(html)
  url.hash='dev'
  url.searchParams.set('sandbox','1')
  const page=await browser.newPage({offline:!online,viewport:{width:1024,height:640}})
  page.on('pageerror',e=>report.errors.push(e.name))
  await page.route(/^https?:/,route=>{
    if(online && new URL(route.request().url()).origin===endpoint.origin)return route.continue()
    report.errors.push('unexpected network')
    return route.abort()
  })
  await page.addInitScript(()=>{
    if(navigator.mediaDevices)Object.defineProperty(navigator.mediaDevices,'getUserMedia',{value:async()=>{
      throw new DOMException('Test camera disabled','NotAllowedError')
    }})
  })
  page.setDefaultTimeout(30000)
  await page.goto(url.href,{waitUntil:'domcontentloaded',timeout:180000})
  await ready(page,online)
  return page
}
async function ready(page,online){
  await page.waitForFunction(online=>window.ready && dev.level==='base' && dev.link.open===online,online,{timeout:180000})
  report.loads++
}
const edit=async(page,x)=>{
  await page.evaluate(async x=>{
    const {room,keeper}=dev
    room.run({cmd:'block.set',x,y:15,z:19,block:'glow'})
    await keeper.save()
  },x)
}
const contains=(page,x)=>page.evaluate(index=>dev.room.blocks[index]===10,at(x,15,19))
const hasConflict=page=>page.locator('[data-keep="1"]').waitFor({state:'attached'})
const closeProfile=page=>page.context().close()
try{
  await start()
  await verifyPage()
  await protectedSmoke(false)
  await protectedSmoke(true)
  browser=await cityRequire('playwright').chromium.launch({channel:'chrome',
    args:['--disable-background-networking','--disable-extensions','--use-angle=d3d11','--enable-gpu','--ignore-gpu-blocklist']})
  const first=await profile()
  assert(!await contains(first,19))
  await edit(first,19)
  assert(await first.evaluate(()=>!dev.keeper.dirty && dev.room.rev>0))
  await closeProfile(first)
  await stop()
  await start()
  const second=await profile()
  assert(await contains(second,19),'Fresh profile must read saved block after restart')
  report.persisted=true
  await stop()
  await second.waitForFunction(()=>!dev.link.open)
  await edit(second,20)
  assert(await second.evaluate(()=>dev.keeper.dirty))
  await start()
  await second.waitForFunction(()=>dev.link.open && !dev.keeper.dirty)
  const other=await profile()
  assert(await contains(other,20))
  report.reconnected=true
  await edit(second,21)
  await edit(other,22)
  await hasConflict(other)
  assert(await contains(other,22))
  assert(!await contains(other,21))
  await other.locator('[data-keep="1"] button.main').evaluate(button=>button.click())
  await other.waitForFunction(()=>!document.querySelector('[data-keep="1"]'))
  assert(await contains(other,21))
  assert(!await contains(other,22))
  report.explicitChoice=true
  await closeProfile(other)
  await closeProfile(second)
  await stop()
  const file=await profile(false)
  await edit(file,24)
  await file.reload({waitUntil:'domcontentloaded',timeout:180000})
  await ready(file,false)
  assert(await contains(file,24))
  report.fileReload=true
  await closeProfile(file)
  assert.deepEqual(report.errors,[])
  report.pass=true
}finally{
  await browser?.close()
  await stop()
  // Only the files created by our own child in the fresh, private directory.
  for(const path of [state,join(temporary,'boxworld_state.previous.json'),join(temporary,'telemetry_session.json')]){
    try{await unlink(path)}catch(err){if(err.code!=='ENOENT')throw err}
  }
  await rmdir(temporary)
  await writeFile(join(folder,'isolated-room.json'),JSON.stringify(report,null,2)+'\n')
}
console.log(JSON.stringify(report))
