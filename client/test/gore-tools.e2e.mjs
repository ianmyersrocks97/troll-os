// Real pointer input on the practice extras moved from the F8 impact room:
// craters in the block, limb pulls, floor smears and cuts on the aimed limb.
import {protectRoom} from './protect-room.mjs'
import assert from 'node:assert/strict'
import {mkdir,writeFile} from 'node:fs/promises'
import {join,resolve} from 'node:path'
import {pathToFileURL} from 'node:url'
import {cityRequire} from '../../scaffold/interface/grid05a/build.mjs'

const {chromium}=cityRequire('playwright')
const target=new URL(process.env.WORLD_URL || pathToFileURL(resolve(import.meta.dirname,'../WorldTree.local.html')))
target.searchParams.set('sandbox','1')
target.hash='dev'
const out=resolve(process.env.SUITE_PROOF || 'artifacts/visual-suite/gore-tools')
await mkdir(out,{recursive:true})
const browser=await chromium.launch({channel:'chrome',args:['--use-angle=d3d11','--ignore-gpu-blocklist','--disable-background-networking','--disable-extensions']})
const result={errors:[],runs:{}}
try {
  for(const touch of [false,true]) {
    const page=await browser.newPage({viewport:{width:1152,height:720},offline:target.protocol==='file:',reducedMotion:'reduce',hasTouch:touch})
    await protectRoom(page,target)
    page.setDefaultTimeout(60_000)
    page.on('pageerror',e=>result.errors.push(e.message.slice(0,300)))
    page.on('console',m=>{if((m.type()==='error'||/GL_INVALID|WebGL: INVALID|Physics setup failed/.test(m.text())) && !m.text().includes('favicon.ico'))result.errors.push(m.text().slice(0,300))})
    await page.goto(target.href,{waitUntil:'domcontentloaded',timeout:180_000})
    await page.waitForFunction(()=>window.ready||window.failed,null,{timeout:150_000})
    await page.waitForFunction(()=>window.dev?.level==='base' && dev.stage.post.look.uWarp.value<.001)
    // A live room opens where the player last stood. Use the standard spot.
    await page.evaluate(()=>dev.player.put(null));await page.waitForTimeout(800)
    const run=result.runs[touch?'touch':'mouse']={}
    const panel=page.locator('#fx-panel'), button=key=>panel.locator('[data-gore="'+key+'"]')
    const status=()=>page.evaluate(()=>dev.gore.status)
    const open=async()=>{if(!await panel.isVisible())await page.keyboard.press('F7')}
    const shut=async()=>{if(await panel.isVisible())await page.keyboard.press('Escape')}
    const spawn=async()=>{await open();await button('spawn').click();await page.waitForFunction(()=>!dev.gore.status.busy)}
    // Screen pixels of a named part, or of a floor spot beside the dummy.
    const at=(name,dx=0,dz=0)=>page.evaluate(([name,dx,dz])=>{
      const root=dev.base.scene.getObjectByName('Gore demonstration dummy'), camera=dev.stage.camera
      const p=root.position.clone()
      if(name)dev.base.scene.getObjectByName(name).getWorldPosition(p)
      else {
        const f=camera.getWorldDirection(root.position.clone());f.y=0;f.normalize()
        p.x+=f.x*dz-f.z*dx;p.z+=f.z*dz+f.x*dx
      }
      camera.updateMatrixWorld()
      p.project(camera)
      return [(p.x+1)*innerWidth/2,(1-p.y)*innerHeight/2]
    },[name,dx,dz])
    const lookAt=(name,x=0)=>page.evaluate(([name,x])=>{
      const {player,stage,base}=dev, p=base.scene.getObjectByName(name).localToWorld(player.eye.clone().set(x,0,0))
      const d=p.sub(stage.camera.position)
      player.pitch=Math.atan2(d.y,Math.hypot(d.x,d.z))
      player.yaw=Math.atan2(-d.x,-d.z)
    },[name,x])
    const cdp=touch?await page.context().newCDPSession(page):null
    const press=async(from,to)=>{
      const steps=12,mid=i=>[from[0]+(to[0]-from[0])*i/steps,from[1]+(to[1]-from[1])*i/steps]
      if(touch){
        const send=(type,p)=>cdp.send('Input.dispatchTouchEvent',{type,touchPoints:p?[{x:p[0],y:p[1]}]:[]})
        await send('touchStart',from)
        for(let i=1;i<=steps;i++){await send('touchMove',mid(i));await page.waitForTimeout(30)}
        const pulling=(await status()).pulling
        await send('touchEnd')
        return pulling
      }
      await page.mouse.move(...from);await page.mouse.down()
      for(let i=1;i<=steps;i++){await page.mouse.move(...mid(i));await page.waitForTimeout(30)}
      const pulling=(await status()).pulling
      await page.mouse.up()
      return pulling
    }
    const red=()=>page.evaluate(()=>{
      const {stage}=dev, gl=stage.renderer.getContext();stage.draw()
      const w=gl.drawingBufferWidth,h=gl.drawingBufferHeight,b=new Uint8Array(4*w*h)
      gl.readPixels(0,0,w,h,gl.RGBA,gl.UNSIGNED_BYTE,b)
      let n=0
      for(let i=0;i<b.length;i+=4)n+=Number(b[i]>40 && b[i]>b[i+1]*1.8 && b[i]>b[i+2]*1.55)
      return n
    })
    await open()
    await panel.locator('[data-mode=standard]').click()
    await panel.locator('[data-gore-panel] summary').click()
    await spawn()
    assert.equal((await status()).block,true,'Block stands beside the dummy')
    await page.screenshot({path:join(out,(touch?'touch':'mouse')+'-controls.png')})

    // Grab off: the same drag must stay with the camera.
    await shut()
    if(touch){
      const yaw=await page.evaluate(()=>dev.player.yaw)
      assert.equal(await press(await at('left arm'),[200,300]),false)
      assert.notEqual(await page.evaluate(()=>dev.player.yaw),yaw,'Look still works')
      await lookAt('dummy torso');await page.waitForTimeout(100)
    }
    await open();await button('grab').click()
    assert.equal(await button('grab').getAttribute('aria-pressed'),'true')
    await shut()

    // Floor smear. Look down so the floor in front of the dummy is in view.
    await lookAt('left leg');await page.waitForTimeout(150)
    run.before=await red()
    const a=await at(null,-.9,-.75), b=await at(null,.9,-.75)
    run.floor=await press(a,b)
    assert.equal(run.floor,true,'Floor drag holds')
    await page.waitForTimeout(200)
    run.smear=await red()
    await page.screenshot({path:join(out,(touch?'touch':'mouse')+'-smear.png')})
    assert.ok(run.smear>run.before+300,'Trail visible '+run.before+' '+run.smear)
    assert.equal((await status()).pulling,false,'Release ends the trail')

    // Pull an arm off sideways.
    await lookAt('dummy torso');await page.waitForTimeout(150)
    const arm=await at('left arm')
    const emitted=(await status()).emitted
    assert.equal(await press(arm,[arm[0]<576?arm[0]-260:arm[0]+260,arm[1]-60]),true,'Limb is held')
    run.torn=await page.evaluate(()=>dev.base.scene.getObjectByName('left arm').parent.name)
    assert.equal(run.torn,'Gore effects','Arm came off')
    assert.ok((await status()).emitted>emitted)
    await page.screenshot({path:join(out,(touch?'touch':'mouse')+'-pull.png')})

    // Slice takes the aimed limb and leaves the torso standing.
    await lookAt('right arm',.3);await page.waitForTimeout(150)
    await open();await button('slice').click()
    run.slice=await page.evaluate(()=>['right arm','dummy torso'].map(n=>dev.base.scene.getObjectByName(n).visible))
    assert.deepEqual(run.slice,[false,true])

    // Several craters stay in the block. Fracture then breaks it, not the dummy.
    await lookAt('Gore training block');await page.waitForTimeout(150)
    const count=()=>page.evaluate(()=>dev.base.scene.getObjectByName('Gore training block').geometry.attributes.position.count)
    let last=await count()
    for(let i=0;i<3;i++){
      await page.evaluate(i=>{dev.player.pitch+=[0,.05,-.1][i]},i);await page.waitForTimeout(120)
      await button('carve').click()
      assert.equal((await status()).feedback,'Crater cut')
      const next=await count();assert.notEqual(next,last);last=next
    }
    await page.waitForTimeout(300)
    await page.screenshot({path:join(out,(touch?'touch':'mouse')+'-craters.png')})
    await button('gib').click()
    run.gib=await page.evaluate(()=>[dev.gore.status.block,dev.base.scene.getObjectByName('dummy torso').visible])
    assert.deepEqual(run.gib,[false,true])

    // New dummy restores both. Clear removes the block and the Grab mode.
    await spawn()
    assert.equal((await status()).block,true)
    assert.deepEqual(await page.evaluate(()=>['left arm','right arm'].map(n=>dev.base.scene.getObjectByName(n).visible)),[true,true])
    if(!touch){
      // Locked view: hold the head at the reticle and look away.
      await shut();await lookAt('dummy head');await page.waitForTimeout(150)
      if(!await page.evaluate(()=>dev.gore.grabbing)){await open();await button('grab').click();await shut()}
      run.locked=await page.evaluate(()=>{
        const held=dev.gore.grab(0,0);dev.gore.update(1/60)
        for(let i=0;i<20;i++){dev.player.yaw+=.04;dev.stage.camera.rotation.y+=.04;dev.gore.update(1/60)}
        const off=dev.base.scene.getObjectByName('dummy head').parent.name
        dev.gore.drop()
        return [held,off,dev.gore.status.grabbed]
      })
      assert.deepEqual(run.locked,[true,'Gore effects',0])
    }
    await open();await button('off').click()
    assert.deepEqual(await page.evaluate(()=>[dev.gore.active,dev.gore.grabbing,!!dev.base.scene.getObjectByName('Gore training block')]),[false,false,false])
    // Monsters & NPCs accept the same hold.
    await button('actors').click();await page.waitForFunction(()=>dev.gore.status.actors && !dev.gore.status.busy)
    await button('grab').click()
    assert.equal(await page.evaluate(()=>dev.gore.grabbing),true)
    await button('off').click()
    await page.close()
  }
  assert.deepEqual(result.errors,[])
  result.pass=true
} finally {
  await writeFile(join(out,'tools.json'),JSON.stringify(result,null,2)+'\n')
  console.log(JSON.stringify(result))
  await browser.close()
}
