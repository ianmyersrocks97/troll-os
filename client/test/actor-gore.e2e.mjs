import {protectRoom} from './protect-room.mjs'
import {MONSTER_ARCHETYPES} from '../src/world/sandbox/gta-monsters.js'
import assert from 'node:assert/strict'
import {mkdir,writeFile} from 'node:fs/promises'
import {resolve,join} from 'node:path'
import {pathToFileURL} from 'node:url'
import {cityRequire,pinned} from '../../scaffold/interface/grid05a/build.mjs'
pinned('package-lock.json')
const {chromium}=cityRequire('playwright')
const url=new URL(process.env.WORLD_URL || pathToFileURL(resolve(import.meta.dirname,'../WorldTree.local.html')))
assert.ok(url.protocol==='file:' || url.protocol==='http:' && ['localhost','127.0.0.1'].includes(url.hostname))
url.searchParams.set('sandbox','1')
url.hash='dev'
const out=resolve(process.env.SUITE_PROOF || 'artifacts/actor-gore')
await mkdir(out,{recursive:true})
const browser=await chromium.launch({channel:'chrome',args:['--disable-background-networking','--disable-extensions','--use-angle=d3d11','--ignore-gpu-blocklist']})
const result={errors:[],url:url.href}
try {
  const page=await browser.newPage({offline:url.protocol==='file:',viewport:{width:1280,height:720}})
  await protectRoom(page,url)
  await page.addInitScript(()=>{
    const send=WebSocket.prototype.send
    window.sentHits=0
    WebSocket.prototype.send=function(msg) {
      if(typeof msg==='string')try{if(JSON.parse(msg)?.event==='gore_trigger'){sentHits++;return}}catch{}
      return send.call(this,msg)
    }
  })
  page.on('pageerror',e=>result.errors.push(e.name))
  page.on('console',m=>{if(/Actor effect skipped|GL_INVALID|THREE.WebGLProgram: Shader Error|Physics setup failed/.test(m.text()))result.errors.push(m.text().slice(0,150))})
  page.setDefaultTimeout(100000)
  await page.goto(url.href,{waitUntil:'domcontentloaded',timeout:180000})
  await page.waitForFunction(()=>window.ready && window.dev?.level==='base' && dev.stage.post.look.uWarp.value<.001)
  assert.ok(await page.evaluate(()=>!dev.gore.active && !window.TrollOSGore))
  await page.keyboard.press('F7')
  const panel=page.locator('#fx-panel'),button=key=>panel.locator('[data-gore="'+key+'"]')
  await panel.locator('[data-mode=standard]').click()
  await panel.locator('[data-gore-panel] summary').click()
  await button('actors').click()
  await page.waitForFunction(()=>!dev.gore.status.busy)
  assert.equal(await button('actors').getAttribute('aria-pressed'),'true')
  await page.waitForFunction(()=>dev.base.citizens.agents.some(a=>a.root) && dev.base.coaches.agents.some(a=>a.root.children.length))
  await page.evaluate(()=>{
    const {stage,base,gore}=dev
    stage.pause()
    // Zero wanted stars dismiss live monsters on the next AI frame.
    window.victim=dev.spawnMonster('werewolf')
    victim.root.scale.setScalar(victim.arch.height)
    window.bot=base.crew.bots.at(-1)
    bot.root.position.set(32,4,42)
    window.tick=n=>{for(let i=0;i<n;i++)gore.update(1/60)}
    window.aim=(root,h)=>{
      stage.camera.position.copy(root.position)
      stage.camera.position.y+=h
      stage.camera.position.z+=2.1
      stage.camera.lookAt(root.position.x,root.position.y+h,root.position.z)
      stage.camera.updateMatrixWorld()
    }
    aim(bot.root,.88)
    stage.draw()
  })
  const state=()=>page.evaluate(()=>dev.gore.status)
  const target=await page.evaluate(()=>{const t=dev.gore.actorTarget();return {id:t?.a.id,bot:bot.id,correct:t?.a===bot,at:dev.stage.camera.position.toArray(),clear:dev.base.sightClear(dev.stage.camera.position,bot.root.position.clone().addScalar(.35))}})
  assert.ok(target.correct,JSON.stringify(target))
  for(const type of ['slice','tear','carve','gib','splatter']) {
    const before=await state()
    await button(type).click()
    const after=await state()
    result[type]=after
    assert.equal(after.impacts,before.impacts+1,type)
    assert.equal(after.last,'Crew')
    if(type==='tear')assert.ok(after.limbs>1 && after.feedback==='Limb released')
    if(['slice','gib','carve'].includes(type))assert.ok(after.fragments>=({slice:2,gib:4,carve:1})[type],JSON.stringify(after))
    const drawn=await page.evaluate(()=>{
      const seen=new Set()
      const fragments=dev.base.scene.getObjectByName('Gore effects').children.filter(m=>m.name.startsWith('Actor fragment '))
      for(const f of fragments)f.onAfterRender=()=>seen.add(f)
      tick(15)
      dev.stage.draw()
      return seen.size
    })
    if(type==='slice')assert.equal(drawn,2,'Both cut halves are drawn')
    if(type==='gib' || type==='carve')assert.ok(drawn>0,'Visible debris for '+type)
    if(type==='slice')await page.screenshot({path:join(out,'actor-slice.png')})
    assert.ok(await page.evaluate(()=>{tick(310);return bot.root.visible && !dev.gore.status.registered && !dev.gore.status.fragments}))
  }
  result.grip=await page.evaluate(()=>{
    const middle=.5/dev.stage.camera.aspect, {gore}=dev
    function pinch(x) {
      const lm=Array.from({length:21},()=>({x,y:middle,z:0}))
      lm[0].y+=.15
      for(const k of [5,9,13,17])lm[k].y+=.075
      gore.hands({middle,handLandmarks:{left:lm}})
      tick(1)
    }
    const prev=gore.status.emitted
    pinch(.5)
    const held=gore.status.grabbed
    pinch(.95)
    gore.release()
    tick(200)
    return [held,gore.status.grabbed,gore.status.emitted-prev]
  })
  assert.deepEqual(result.grip,[1,0,1])
  await page.waitForFunction(()=>victim.mesh)
  result.combat=await page.evaluate(()=>{
    const {base,gore,stage}=dev
    const wolf=victim
    if(wolf.dying || wolf.removed)throw Error('Test monster dismissed before combat')
    const test={}
    const snap=()=>{tick(3);stage.draw();return {last:gore.status.last,impacts:gore.status.impacts,fragments:gore.status.fragments,breaks:gore.status.breaks}}
    base.gtaMonsters.strike(wolf,1)
    test.hit=snap()
    base.gtaMonsters.strike(wolf,wolf.hp)
    test.kill=snap()
    const citizen=base.citizens.agents.find(a=>a.root)
    base.citizens.blast(citizen,.01,20)
    test.citizen=snap()
    base.citizens.reset()
    tick(1)
    test.restored=citizen.root.visible
    const coach=base.coaches.agents.find(a=>a.root.children.length)
    base.coaches.blast(coach,.01,12)
    base.coaches.blast(coach,.01,12)
    test.coach=snap()
    base.coaches.reset()
    tick(1)
    test.coachReset=coach.root.visible
    const animal=base.critters.agents[0]
    animal.mesh.position.copy(bot.root.position);animal.mesh.position.y+=.9;animal.mesh.position.z+=.8
    animal.mesh.visible=true
    aim(animal.mesh,0)
    test.animalHit=gore.actorTarget()?.a===animal
    gore.action('gib')
    test.animal=snap()
    animal.mesh.position.x+=10
    test.sent=sentHits
    test.gl=stage.renderer.getContext().getError()
    return test
  })
  const c=result.combat
  console.log(JSON.stringify(c))
  assert.equal(c.hit.fragments,0)
  for(const k of ['kill','citizen','coach','animal'])assert.ok(c[k].fragments>1,k)
  assert.ok(c.restored && c.coachReset && c.animalHit)
  assert.equal(c.sent,0)
  assert.equal(c.gl,0)
  // Spawn every catalog entry after activation, wait for its actual asset
  // and inflict the final blow through the normal Sky Fist damage path.
  await page.evaluate(ids=>{window.wave=ids.map(id=>dev.spawnMonster(id))},Object.keys(MONSTER_ARCHETYPES))
  await page.waitForFunction(()=>wave.every(a=>a.mesh))
  // The imported hand and jaw vertices must move before the destructive snapshot.
  result.poses=await page.evaluate(()=>wave.map(a=>{
    const m=a.mesh
    m.updateMatrixWorld(true)
    m.computeBoundingBox()
    const rest=m.boundingBox.clone()
    m.poseActor(1.3,0,0,1,0)
    m.updateMatrixWorld(true)
    m.computeBoundingBox()
    const box=m.boundingBox
    return {id:a.kind,rig:m.userData.rigStyle,bones:m.skeleton.bones.length,
      changed:rest.min.distanceTo(box.min)+rest.max.distanceTo(box.max)>.00001}
  }))
  assert.deepEqual(result.poses.filter(p=>!p.changed),[])
  assert.equal(result.poses.find(p=>p.id==='m-wolf').bones,52)
  result.wave=await page.evaluate(()=>wave.map(a=>{
    const {gore,base}=dev
    a.root.scale.setScalar(a.arch.height)
    const prev=gore.status.breaks
    const killed=base.gtaMonsters.strike(a,a.hp)
    tick(1)
    return {name:a.kind,fractured:killed && gore.status.breaks===prev+1 && !a.root.visible,parts:gore.status.fragments}
  }))
  assert.deepEqual(result.wave.filter(r=>!r.fractured),[])
  console.log(result.wave.length,'monster types defeated')
  // Use a synthetic blocked worker with no associated job. A real job
  // defeat could trigger a retry. The test profile suppresses room saves.
  result.foes=await page.evaluate(async()=>{
    const {foes,gore,stage,player}=dev
    const blocked={id:'fixture-only',root:bot.root,state:'BLOCKED',t:30}
    foes.haunt([blocked])
    foes.update(.01,player,{guard:()=>true,real:0})
    const forward=stage.camera.position.clone().set(0,0,1)
    function defeat(target,spot) {
      const eye=forward.clone().set(spot.x,spot.y,spot.z-1)
      const prev=gore.status.breaks
      target.hp=1
      foes.strike(eye,forward)
      tick(1)
      return {last:gore.status.last,fractured:gore.status.breaks===prev+1}
    }
    const m=foes.mobs.get(blocked.id)
    const glitch=defeat(m,m)
    await foes.summon(player.p)
    const kraken=defeat(foes.boss,foes.boss.spot)
    return {glitch,kraken}
  })
  assert.deepEqual(result.foes,{glitch:{last:'Glitch',fractured:true},kraken:{last:'Kraken',fractured:true}})
  await button('spawn').click()
  await page.waitForFunction(()=>!dev.gore.status.busy)
  const dummy=await state()
  assert.ok(!dummy.actors && dummy.limbs===6 && dummy.registered===1)
  await button('actors').click()
  await page.waitForFunction(()=>!dev.gore.status.busy)
  assert.equal((await state()).registered,0)
  assert.ok(await page.evaluate(()=>{aim(bot.root,.88);dev.gore.action('tear');return !bot.root.visible}))
  await button('off').click()
  assert.ok(await page.evaluate(()=>bot.root.visible && !dev.gore.active && !dev.base.scene.getObjectByName('Gore effects')))
  assert.deepEqual(result.errors,[])
  console.log('Actor physics passed')
} finally {
  await writeFile(join(out,'actor-gore.json'),JSON.stringify(result,null,2))
  await browser.close()
}
