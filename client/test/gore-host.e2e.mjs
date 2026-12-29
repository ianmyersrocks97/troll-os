// Full release path, including the optional binary, scene, controls, MRT
// wrap/restore, opt-in loopback events and a cold reload with no side effects.
import {protectRoom} from './protect-room.mjs'
import assert from 'node:assert/strict'
import {mkdir,readFile,writeFile} from 'node:fs/promises'
import {join,resolve} from 'node:path'
import {pathToFileURL} from 'node:url'
import {cityRequire,pinned} from '../../scaffold/interface/grid05a/build.mjs'

pinned('package-lock.json')
const {chromium}=cityRequire('playwright')
const target=new URL(process.env.WORLD_URL || pathToFileURL(resolve(import.meta.dirname,'../WorldTree.local.html')))
const live=target.protocol==='http:'
assert.ok(target.protocol==='file:' || (live && ['localhost','127.0.0.1'].includes(target.hostname)))
target.searchParams.set('sandbox','1')
target.hash='dev'
const out=resolve(process.env.SUITE_PROOF || 'artifacts/visual-suite/gore-host')
await mkdir(out,{recursive:true})
const unityEvent=process.env.UNITY_EVENT ? (await readFile(process.env.UNITY_EVENT,'utf8')).replace(/^\ufeff/,'').trim() :
  JSON.stringify({event:'gore_trigger',type:'splatter',position:[0,1.16,0],normal:[0,.25,-1],force:12,source:'haunt_ar'})
const browser=await chromium.launch({channel:'chrome',args:['--use-angle=d3d11','--ignore-gpu-blocklist',
  '--disable-background-networking','--disable-extensions']})
const result={live,unityExport:!!process.env.UNITY_EVENT,errors:[],states:{}}
try {
  const page=await browser.newPage({viewport:{width:1152,height:720},offline:!live,reducedMotion:'reduce'})
  await protectRoom(page,target)
  page.setDefaultTimeout(75_000)
  page.on('pageerror',e=>result.errors.push(e.message.slice(0,340)))
  page.on('console',m=>{
    if(m.type()==='error'||/GL_INVALID|WebGL: INVALID|Dummy setup failed/.test(m.text())){
      const message=m.text().replaceAll(/token=[^\s"']+/g,'[redacted]').slice(0,500)
      if(message.includes('favicon.ico'))return
      result.errors.push(message)
      console.log(message)
    }
  })
  await page.addInitScript(()=>{
    window.cameraRequests=0
    if(navigator.mediaDevices)Object.defineProperty(navigator.mediaDevices,'getUserMedia',{value:async()=>{
      cameraRequests++;throw Error('No camera should be requested')
    }})
  })
  const panel=page.locator('#fx-panel')
  const button=key=>panel.locator('[data-gore="'+key+'"]')
  const status=()=>page.evaluate(()=>dev.gore.status)
  const ready=async()=>{
    await page.waitForFunction(()=>window.ready||window.failed,null,{timeout:150_000})
    await page.waitForFunction(()=>window.dev?.level==='base' && dev.stage.post.look.uWarp.value<.001)
    // A live room opens where the player last stood. Use the standard spot.
    await page.evaluate(()=>dev.player.put(null));await page.waitForTimeout(800)
    assert.deepEqual(await page.evaluate(()=>[!!window.TrollOSGore,dev.gore.active,dev.link.gore.readyState,cameraRequests]),[false,false,3,0])
  }
  await page.goto(target.href,{waitUntil:'domcontentloaded',timeout:180_000})
  await ready()
  await page.keyboard.press('F7')
  await panel.locator('[data-mode=standard]').click()
  await panel.locator('[data-gore-panel] summary').click()
  await button('spawn').scrollIntoViewIfNeeded()
  await page.screenshot({path:join(out,'controls.png')})
  const spawn=async()=>{
    await button('spawn').click()
    await page.waitForFunction(()=>!dev.gore.status.busy)
    const s=await status()
    assert.ok(s.active && s.block && s.registered===2 && s.limbs===6,JSON.stringify(s))
    return s
  }
  result.states.spawn=await spawn()
  if(live){
    // The raw Unity payload goes over a separate authenticated peer on the
    // same socket service. Session data never leaves the browser context.
    await page.waitForFunction(()=>dev.link.gore.readyState===1)
    await page.evaluate(()=>new Promise((resolve,reject)=>{
      const meta=JSON.parse(document.querySelector('meta[name="hg-telemetry"]').content)
      const peer=window.peer=new WebSocket('ws://'+location.host+'/?token='+encodeURIComponent(meta.token))
      const messages=window.messages=[]
      peer.onopen=()=>peer.send(JSON.stringify({type:'gore_subscribe',source:'haunt_ar'}))
      peer.onmessage=({data})=>{
        const value=JSON.parse(data)
        if(value.type==='gore_subscription' && value.active)resolve()
        if(value.event==='gore_trigger')messages.push(value.type)
      }
      peer.onerror=()=>reject(Error('Local peer unavailable'))
    }))
  }
  const pixels=()=>page.evaluate(()=>{
    const {stage}=dev, gl=stage.renderer.getContext()
    stage.draw()
    const w=gl.drawingBufferWidth,h=gl.drawingBufferHeight,b=new Uint8Array(4*w*h)
    gl.readPixels(0,0,w,h,gl.RGBA,gl.UNSIGNED_BYTE,b)
    let red=0,white=0
    for(let i=0;i<b.length;i+=4){
      red+=Number(b[i]>40 && b[i]>b[i+1]*1.8 && b[i]>b[i+2]*1.55)
      if(i<w*h*1.44 && Math.min(b[i],b[i+1],b[i+2])>210)white++
    }
    if(white>w*h*.08)throw Error('Unstained floor is painting white over the world')
    if(gl.getError())throw Error('WebGL error in live scene')
    return red
  })
  await page.keyboard.press('Escape')
  // Idle longer than the overlay TTL before the first impact. This used
  // to advance a new splatter by all of the idle time on its first frame.
  result.idleSeconds=await page.evaluate(()=>{
    for(let i=0;i<600;i++)dev.gore.update(1/60)
    return 600/60
  })
  await page.screenshot({path:join(out,'dummy.png')})
  result.before=await pixels()
  if(live) {
    await page.evaluate(data=>peer.send(data),unityEvent)
    await page.waitForFunction(()=>dev.gore.status.received===1)
    assert.equal((await status()).emitted,0)
  } else await page.evaluate(()=>dev.gore.action('splatter'))
  await page.evaluate(()=>{for(let i=0;i<6;i++)dev.gore.update(1/60)})
  result.after=await pixels()
  await page.screenshot({path:join(out,'splatter.png')})
  console.log('red pixels',result.before,result.after)
  assert.ok(result.after>result.before+100)
  await page.keyboard.press('F7')
  for(const type of ['tear','slice','carve','gib']){
    if(type!=='tear')await spawn()
    await button(type).click()
    const s=result.states[type]=await status()
    console.log(type,JSON.stringify(s))
    if(type==='tear')assert.equal(s.feedback,'Limb released')
    if(type==='slice')assert.equal(s.fragments,2)
    if(type==='carve')assert.equal(s.feedback,'Wound cut')
    if(type==='gib')assert.ok(s.fragments>=10 && s.fragments<=30)
  }
  if(live){
    await page.waitForFunction(()=>messages.includes('gib'))
    result.returned=await page.evaluate(()=>{peer.close();return messages})
    assert.deepEqual(result.returned,['tear','slice','splatter','gib'])
  }
  // Feed 21 already-mirrored landmarks through the actual Box World grip
  // adapter. Pick a live arm on its rendered position and pull it sideways.
  result.states.refreshed=await spawn()
  assert.equal(result.states.refreshed.preparedGibs,1,'New dummy kept its prepared bank')
  assert.equal(result.states.refreshed.fragments,0,'New dummy retired the broken target')
  assert.equal(result.states.refreshed.fluidTargets,2)
  result.states.landmarks=await page.evaluate(()=>{
    const {gore,base,stage}=dev
    const root=base.scene.getObjectByName('Gore demonstration dummy')
    const arm=root.getObjectByName('left arm')
    const projected=arm.getWorldPosition(arm.position.clone()).project(stage.camera)
    const middle=.5/stage.camera.aspect
    function pinch(x){
      const px=(x+1)*.5,py=(1-projected.y)*middle
      const lm=Array.from({length:21},()=>({x:px,y:py,z:0}))
      lm[0].y+=.15
      for(const k of [5,9,13,17])lm[k].y+=.075
      gore.hands({middle,handLandmarks:{left:lm}})
      gore.update(1/60)
    }
    const before=gore.status.emitted
    pinch(projected.x)
    const grabbed=gore.status.grabbed
    pinch(projected.x>0?.96:-.96)
    gore.hands(null)
    return {grabbed,released:gore.status.grabbed===0,detached:arm.parent!==root,events:gore.status.emitted-before}
  })
  assert.deepEqual(result.states.landmarks,{grabbed:1,released:true,detached:true,events:1})

  // Exercise the normal first-person controls with the panel closed.
  // There is a bot on the same sight line in the default room.
  await spawn()
  await page.keyboard.press('Escape')
  assert.ok(await page.evaluate(()=>!!dev.gore.aim()),'Spawn within reach and under the reticle')
  await page.keyboard.press('c')
  await page.waitForFunction(()=>dev.gore.status.feedback==='Splatter',null,{timeout:5000})
  result.states.punch=await status()
  await page.keyboard.press('e')
  await page.waitForFunction(()=>dev.gore.status.fragments===2,null,{timeout:5000})
  result.states.use=await status()
  await page.keyboard.press('F7')
  for(const mode of ['paper','pixel','hybrid','ascii']){
    await panel.locator('[data-mode='+mode+']').click()
    assert.ok((await status()).active)
    await pixels()
  }
  await button('off').click()
  assert.deepEqual(await page.evaluate(()=>[dev.gore.active,dev.link.gore.readyState,cameraRequests]),[false,3,0])
  await spawn()
  await panel.locator('[data-action=reset]').click()
  assert.equal((await status()).active,false)
  await page.reload({waitUntil:'domcontentloaded',timeout:180_000})
  await ready()
  assert.deepEqual(result.errors,[])
  result.pass=true
} finally {
  await writeFile(join(out,'host.json'),JSON.stringify(result,null,2)+'\n')
  await browser.close()
}
