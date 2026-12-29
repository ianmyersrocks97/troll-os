import assert from 'node:assert/strict'
import {mkdir,readFile,writeFile,copyFile} from 'node:fs/promises'
import {join,resolve} from 'node:path'
import {pathToFileURL} from 'node:url'
import {build} from 'vite'
import {chromium} from 'playwright'

const root=resolve(import.meta.dirname,'..')
const out=resolve(process.env.GORE_PROOF ?? join(root,'artifacts/browser'))
await mkdir(out,{recursive:true})
const result=await build({root,configFile:false,envDir:false,publicDir:false,logLevel:'warn',
  build:{write:false,minify:false,lib:{entry:join(root,'test/browser-fixture.js'),name:'GoreFixture',formats:['iife']}}})
const chunk=[result].flat().flatMap(r=>r.output).find(c=>c.type==='chunk')
await writeFile(join(out,'fixture.js'),chunk.code)
await copyFile(join(root,'dist/troll-gore.iife.js'),join(out,'troll-gore.iife.js'))
await writeFile(join(out,'fixture.html'),`<!doctype html><meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src 'self' 'wasm-unsafe-eval'; style-src 'unsafe-inline'; connect-src 'none'">
<title>Troll OS Gore Test</title><body><script src="./fixture.js"></script></body>`)

const browser=await chromium.launch({channel:'chrome',args:['--use-angle=d3d11','--enable-gpu','--ignore-gpu-blocklist','--disable-background-networking']})
try {
  const page=await browser.newPage({offline:true,viewport:{width:960,height:540}})
  page.setDefaultTimeout(60000)
  const errors=[],requests=[],record={}
  page.on('request',r=>requests.push(r.url()))
  page.on('pageerror',e=>{ console.error(e); errors.push(e.message) })
  page.on('console',m=>{
    if(m.type()==='warning' || m.type()==='error') console.log(m.text().slice(0,2600))
    if(m.type()==='error') errors.push(m.text())
  })
  await page.goto(pathToFileURL(join(out,'fixture.html')).href)
  assert.ok(requests.every(url=>!url.endsWith('troll-gore.iife.js')))
  async function phase(name,...args) {
    const r=await page.evaluate(([name,args])=>GoreCheck[name](...args),[name,args])
    record[name]=r
    await writeFile(join(out,'web-gore.json'),JSON.stringify({model:await page.evaluate(()=>GoreCheck.model),requests,record},null,2))
    await page.screenshot({path:join(out,name+'.png')})
    console.log(name,JSON.stringify(r))
    assert.ok(!r.glError)
    assert.deepEqual(r.failures ?? [],[])
    assert.deepEqual(r.policy ?? [],[])
    assert.deepEqual(errors,[])
    return r
  }
  const boot=await phase('activate')
  assert.deepEqual(boot.before,{bundle:'undefined',globalThree:'undefined'})
  assert.deepEqual(boot.after,{bundle:'object',globalThree:'undefined'})
  assert.ok(boot.webgl)
  const fastFirst=process.env.GORE_FAST_FIRST==='1'
  let originalGibs,gibs
  if(fastFirst) {
    gibs=await phase('gibs')
    originalGibs=await phase('baselineGibs')
  } else {
    originalGibs=await phase('baselineGibs')
    gibs=await phase('gibs')
  }
  const budget=1000/60
  record.performance={order:fastFirst?'prepared first':'baseline first',budgetMs:budget,initialLoadMs:boot.loadedMs,
    baselineReadyMs:originalGibs.firstReadyMs,preparedReadyMs:gibs.firstReadyMs,
    baselineMisses:originalGibs.impactFrameMs.filter(ms=>ms>budget).length,
    preparedMisses:gibs.impactFrameMs.filter(ms=>ms>budget).length,
    baselinePeakMs:Math.max(...originalGibs.impactFrameMs),preparedPeakMs:Math.max(...gibs.impactFrameMs)}
  assert.equal(originalGibs.liveGibs,10)
  assert.equal(originalGibs.preparedGibs,0)
  assert.equal(gibs.preparedGibs,10)
  assert.equal(gibs.liveGibs,0)
  assert.equal(gibs.counts.length,10)
  assert.ok(gibs.counts.every(v=>v>=10&&v<=30))
  assert.ok(gibs.peak.fragments>0 && gibs.peak.preparedBytes>0 && gibs.peak.preparedBytes<320*1024 && gibs.peak.fragments<=60)
  assert.equal(gibs.expired.fragments,0)
  assert.equal(gibs.expired.fragmentBytes,0)
  const cuts=await phase('pressAndCut')
  assert.ok(cuts.carved && cuts.woundedGroups>1)
  assert.equal(cuts.slicePieces,2)
  assert.deepEqual(cuts.beforeSimulation,cuts.clean)
  const drag=await phase('drag')
  assert.equal(drag.grabbed,1)
  assert.equal(drag.released,0)
  assert.equal(drag.tear?.type,'tear')
  assert.ok(drag.afterInk.mass>0)
  assert.notEqual(drag.afterInk.hash,drag.beforeInk.hash)
  let payload
  try { payload=await readFile(join(root,'artifacts/unity/haunt_ar.json'),'utf8') }
  catch(error) {
    if(error.code!=='ENOENT') throw error
    payload=JSON.stringify({event:'gore_trigger',type:'splatter',position:[0,1.2,0],normal:[0,1,0],force:12.5,source:'haunt_ar'})
  }
  const bridge=await phase('bridge',payload.trimStart())
  assert.equal(bridge.accepted,true)
  assert.equal(bridge.echoCount,0)
  assert.ok(bridge.idleSeconds>9)
  assert.ok(bridge.after.red>bridge.before.red+20)
  assert.ok(bridge.lens.clusters.length>=3 && bridge.lens.wetEdge>=15)
  const runoff=await phase('lensRunoff')
  assert.notEqual(runoff.screen.hash,bridge.after.hash)
  const finished=await phase('teardown')
  assert.equal(finished.clear.stats.fragmentBytes,0)
  assert.equal(finished.clear.stats.preparedBytes,0)
  assert.equal(finished.clear.stats.fragments,0)
  assert.equal(finished.clear.stats.fluidTargets,0)
  assert.deepEqual(finished.after,finished.baseline)
  assert.ok(requests.every(url=>url.startsWith('file:')))
} finally { await browser.close() }
