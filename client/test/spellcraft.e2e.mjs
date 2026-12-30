// Real offline bundles, real GPU and UI events. No physical camera is accessed.
import assert from 'node:assert/strict'
import {join,resolve} from 'node:path'
import {mkdir,writeFile} from 'node:fs/promises'
import {pathToFileURL} from 'node:url'
import {cityRequire,pinned} from '../../scaffold/interface/grid05a/build.mjs'
import {GODS} from '../../scaffold/interface/genesis/arena/roster.mjs'

pinned('package-lock.json')
const {chromium}=cityRequire('playwright')
const browser=await chromium.launch({channel:'chrome',args:['--disable-background-networking','--disable-extensions',
  '--use-angle=d3d11','--enable-gpu','--ignore-gpu-blocklist']})
const out=resolve(process.env.SUITE_PROOF || 'artifacts/visual-suite/ui')
await mkdir(out,{recursive:true})
const errors=[],requests=[],report={}
async function open(file,viewport,touch=false) {
  const page=await browser.newPage({viewport,hasTouch:touch,isMobile:touch,deviceScaleFactor:touch?2:1,
    offline:true,reducedMotion:touch?'reduce':'no-preference'})
  page.setDefaultTimeout(15000)
  page.on('pageerror',e=>{console.log(e.stack);errors.push(e.message)})
  page.on('request',r=>{if(/^https?:/.test(r.url())) requests.push(r.url())})
  page.on('console',m=>{
    if(m.type()==='error' && !/^INFO: Created TensorFlow Lite XNNPACK delegate for CPU\.$/.test(m.text())){
      console.log(m.text().slice(0,900)); errors.push(m.text().slice(0,300))
    }
  })
  await page.addInitScript(()=>{
    window.fakeMedia=[]
    Object.defineProperty(navigator.mediaDevices,'getUserMedia',{value:async()=>{
      const streamCanvas=document.createElement('canvas')
      streamCanvas.width=640;streamCanvas.height=480
      const stream=streamCanvas.captureStream(20)
      const ctx=streamCanvas.getContext('2d')
      ctx.fillStyle='gray';ctx.fillRect(0,0,640,480)
      fakeMedia.push({stream,streamCanvas})
      return stream
    }})
  })
  await page.goto(pathToFileURL(resolve(import.meta.dirname,'..',file+'.local.html')).href+'#dev',{timeout:180000})
  await page.waitForFunction(file=>file==='Spellcraft'?window.spellcraft && document.querySelector('#notice').hidden:
    window.ready || window.failed,file,{timeout:120000})
  assert.equal(await page.evaluate(()=>fakeMedia.length),0)
  return page
}
const snap=(page,title)=>page.screenshot({path:join(out,title+'.png')})
const hit=(page,key,where='.hot')=>page.locator(where+' [data-action="'+key+'"]').click()
const gameplaySwitches=['build','spells','impact','flash','clouds']
async function selectMode(page,mode,{touch=false,inBox=false}={}) {
  const panel=page.locator('#fx-panel'), choice=panel.locator(`[data-mode=${mode}]`)
  if(touch) await choice.tap()
  else await choice.click()
  const current=await page.evaluate(inBox=>{
    const suite=inBox ? dev.suite : spellcraft.suite
    return {mode:suite.state.mode,ascii:suite.enabled.ascii,paper:suite.enabled.paper}
  },inBox)
  assert.deepEqual(current,{mode,ascii:mode==='ascii',paper:mode==='paper'})
  assert.deepEqual(await panel.locator('[data-mode][aria-pressed=true]').evaluateAll(nodes=>nodes.map(n=>n.dataset.mode)),[mode])
}
const tick=(page,n=1,seconds=.05)=>page.evaluate(([n,seconds])=>{
  for(let i=0;i<n;i++) spellcraft.draw(seconds)
  if(spellcraft.renderer.getContext().getError()) throw Error('GL error')
},[n,seconds])
const aim=(page,x,y,z)=>page.evaluate(p=>{
  spellcraft.aim(new spellcraft.T.Vector3(...p));spellcraft.draw(.075);spellcraft.draw(.075)
},[x,y,z])
const state=page=>page.evaluate(()=>spellcraft.suite.state)
const pause=page=>page.evaluate(()=>spellcraft.pause())
async function checkBounds(page,selector) {
  const invalid=await page.locator(selector).evaluateAll(nodes=>nodes.flatMap(n=>{
    const box=n.getBoundingClientRect()
    if(!box.width || !box.height) return []
    const x=box.x+box.width/2,y=box.y+box.height/2,top=n.getRootNode().elementFromPoint(x,y)
    return box.x<-.5 || box.y<-.5 || box.right>innerWidth+.5 || box.bottom>innerHeight+.5 ||
      (top!==n && !n.contains(top)) ? [n.dataset.action || n.id || n.textContent] : []
  }))
  assert.deepEqual(invalid,[],selector+' must be visible and tappable')
}
// Exercise the actual fine shader with controlled light, depth and rotation.
// The same quad stays centered throughout. Read back both diagnostics and ink.
async function fineProbe(page) {
  const result=await page.evaluate(()=>{
    const {T,renderer,suite}=spellcraft
    const size=128, output=new T.WebGLRenderTarget(size,size)
    const scene=new T.Scene(), camera=new T.OrthographicCamera(-1,1,1,-1,.05,100)
    const paint=new T.MeshBasicMaterial(), mesh=new T.InstancedMesh(new T.PlaneGeometry(4,4),paint,1)
    mesh.userData.symbolGrain=true
    scene.add(mesh)
    suite.configure({clouds:false})
    const bytes=new Uint8Array(size*size*4)
    function sample(id,z,angle,debug,color=0xb9b9b9) {
      mesh.userData.semanticId=id
      paint.color.setHex(color)
      camera.position.z=z
      mesh.setMatrixAt(0,new T.Matrix4().makeRotationZ(angle))
      mesh.instanceMatrix.needsUpdate=true
      suite.configure({debug})
      suite.effects.render(scene,camera,output)
      renderer.readRenderTargetPixels(output,0,0,size,size,bytes)
      let sum=0,lo=255,hi=0
      for(let i=0;i<bytes.length;i+=4) {
        sum+=bytes[i]
        lo=Math.min(lo,bytes[i+1])
        hi=Math.max(hi,bytes[i+1])
      }
      return {red:sum/(size*size),spread:hi-lo,blue:bytes[2]}
    }
    const left=sample(1,5,-.75,12), right=sample(1,5,.75,12), far=sample(1,30,.75,12)
    mesh.userData.symbolGrain=false
    const wall=sample(11,5,.75,12), grass=sample(62,5,0,12), boards=sample(13,5,0,12)
    const light=sample(11,5,0,0), shadow=sample(11,5,0,0,0x262626)
    suite.configure({debug:0,clouds:true})
    output.dispose();mesh.dispose();mesh.geometry.dispose();paint.dispose()
    return {left,right,far,wall,grass,boards,light,shadow}
  })
  assert.ok(result.right.red-result.left.red>100,'Opposite pitches rotate the roof in opposite directions')
  assert.ok(Math.abs(result.wall.red-127.5)<1,'Wall strokes stay upright')
  assert.ok(result.boards.red>250,'Planks run along the front of Box World blocks')
  assert.ok(result.grass.spread>45,'Meadow strokes fan out')
  assert.ok(result.far.blue<result.right.blue*.8,'Distant glyphs use a smaller pitch')
  assert.ok(result.light.red>result.shadow.red*2,'Shadow changes the rendered ink')
  report.fine=result
}
async function lab(){
  const p=await open('Spellcraft',{width:1360,height:850})
  const cmd=key=>p.keyboard.press(key)
  await pause(p)
  await tick(p,3)
  assert.equal((await state(p)).mode,'ascii')
  assert.equal((await state(p)).fineSymbols,true)
  await snap(p,'village')
  await fineProbe(p)
  await tick(p)
  await checkBounds(p,'.standalone .top button, .hot button, .work button')
  assert.equal((await state(p)).impact,false)
  await hit(p,'wand')
  await tick(p,5)
  assert.equal((await state(p)).wizard.tool,'wand')
  await snap(p,'wand')
  for(const [i,name] of ['truss','timber','plaster','stone'].entries()){
    await cmd('r')
    assert.equal((await state(p)).wizard.selected,true)
    await checkBounds(p,'.radial button')
    if(i===0) await snap(p,'selector')
    await hit(p,name,'.radial')
    await tick(p,4)
    const status=(await state(p)).wizard
    assert.equal(status.finishes,1,'only one style on a surface')
    assert.equal(status.undoCount,i+1)
    if(name==='stone') await snap(p,'restyle')
  }
  for(let i=0;i<4;i++) await cmd('u')
  assert.equal((await state(p)).wizard.finishes,0)
  await cmd('3')
  assert.equal((await state(p)).wizard.tool,'hammer')
  for(const name of ['chair','table','wall','stairs']){
    const [x,y,z]=name==='wall'?[-2.98,2.33,-.22]:[.48,.03,5.37]
    await aim(p,x,y,z)
    const st=(await state(p)).wizard
    assert.equal(st.piece,name)
    await tick(p,5)
    if(name==='stairs') await snap(p,'ghost')
    await hit(p,'place','.work')
    if (!(await state(p)).wizard.placements) {
      await snap(p,'blocked-'+name)
      console.log(await p.evaluate(()=>{
        const {T,camera,scene,controls}=spellcraft,ray=new T.Raycaster()
        ray.setFromCamera({x:0,y:0},camera)
        return {notice:controls.host.shadowRoot.querySelector('.toast').textContent,
          at:camera.position.toArray(),hits:ray.intersectObjects(scene.children,true)
            .filter(h=>h.object.name.startsWith('Village ')||h.object.name==='Turf')
            .slice(0,4).map(h=>[h.object.name,h.face.normal.toArray().join(','),h.point.toArray().join(',')])}
      }))
    }
    assert.equal((await state(p)).wizard.placements,1,'place '+name)
    await tick(p,4)
    await snap(p,name)
    await hit(p,'undo','.work')
    assert.equal((await state(p)).wizard.placements,0)
    await cmd('b')
  }
  await aim(p,-2.98,2.33,-.22)
  await cmd('1')
  await cmd('5')
  await tick(p,1,.01)
  const size=()=>p.evaluate(()=>spellcraft.scene.getObjectByName('Wizard charged pinch orb').scale.x)
  const small=await size()
  await tick(p,12,.075)
  assert.ok(await size()>2*small)
  assert.equal((await state(p)).wizard.charging,true)
  await snap(p,'charge')
  await hit(p,'charge')
  assert.equal((await state(p)).wizard.projectiles,1)
  await tick(p,14)
  assert.equal((await state(p)).wizard.projectiles,0)
  await cmd('4')
  await tick(p,17,.075)
  const count=(await state(p)).wizard.rocks
  assert.ok(count>=3)
  await snap(p,'summon')
  await hit(p,'charge')
  await tick(p,3)
  await hit(p,'charge')
  assert.equal((await state(p)).wizard.rocks,count-1)
  assert.equal((await state(p)).wizard.projectiles,1)
  await tick(p,15)
  await hit(p,'tune','.top')
  for(const key of ['build','spells']) await p.locator('[data-switch='+key+']').uncheck()
  assert.deepEqual((await p.locator('#fx-panel [data-switch]').evaluateAll(nodes=>nodes.map(n=>n.dataset.switch))).sort(),[...gameplaySwitches].sort())
  await selectMode(p,'paper')
  await p.locator('[data-setting=palette]').selectOption('eclipse')
  await p.locator('[data-setting=bands]').press('End')
  await p.locator('[data-setting=fiber]').press('Home')
  await cmd('Escape')
  await tick(p)
  assert.equal((await state(p)).bands,8)
  assert.equal((await state(p)).fiber,2)
  await snap(p,'eclipse')
  await cmd('v')
  await tick(p)
  await snap(p,'overlook')
  await cmd('F7')
  await selectMode(p,'ascii')
  await p.locator('[data-setting=cell]').press('Home')
  await cmd('F7')
  await tick(p)
  await snap(p,'ascii-overlook')
  assert.equal((await state(p)).cell,5)
  await cmd('F7')
  await p.locator('[data-switch=impact]').check()
  await p.locator('[data-setting=accent]').selectOption('crimson')
  await p.locator('[data-setting=frames]').press('Home')
  await cmd('Escape')
  await tick(p)
  await snap(p,'ascii')
  await hit(p,'day','.top')
  await tick(p)
  assert.equal((await state(p)).clouds,true)
  assert.equal((await state(p)).moonlight,true)
  await snap(p,'ascii-night')
  await cmd('i')
  assert.equal(await p.evaluate(()=>spellcraft.suite.frozen),true)
  for(const frame of [1,2,0]){ await tick(p,1,1/60);assert.equal((await state(p)).impactFrame,frame); await snap(p,'ink-'+frame) }
  await cmd('v')
  await aim(p,.5,1.72,-6)
  const fovs=await p.evaluate(()=>{
    const {suite,camera,step,draw}=spellcraft
    const original=camera.fov
    const from=camera.position.clone()
    if(!step()) throw Error('Could not step')
    const mid=camera.position.clone(), peak=suite.withCamera(()=>camera.fov)
    const out=camera.fov
    draw(.075)
    const half=suite.withCamera(()=>camera.fov)
    draw(.075)
    return [original,peak,out,half,suite.withCamera(()=>camera.fov),from.distanceTo(mid),mid.distanceTo(camera.position)]
  })
  assert.deepEqual(fovs,[60,72,60,63,60,6,0])
  await hit(p,'tune','.top')
  await hit(p,'reset','.panel')
  await tick(p)
  assert.equal(await p.evaluate(()=>Object.values(spellcraft.suite.enabled).some(Boolean)),false)
  assert.equal(await p.evaluate(()=>spellcraft.suite.effects.structureTarget==null),true)
  await cmd('Escape')
  await hit(p,'day','.top')
  assert.equal((await state(p)).clouds,false,'Daybreak cannot reactivate disabled passes')
  await tick(p)
  report.lab={finishes:4,placementTypes:4,orbiting:count,fovs,impactFrames:[1,2,0]}
  await p.close()
}
async function mobile(){
  const p=await open('Spellcraft',{width:390,height:844},true)
  await pause(p)
  await tick(p,4)
  assert.equal((await state(p)).lean,true)
  for(const [width,height,mode] of [[390,844,'paper'],[320,640,'ascii'],[844,390,'standard']]){
    await p.setViewportSize({width,height})
    await p.evaluate(()=>new Promise(done=>requestAnimationFrame(()=>done())))
    await tick(p,3)
    await snap(p,'touch-'+width)
    await checkBounds(p,'.standalone .top button, .hot button, .work button')
    await checkBounds(p,'#view, #stick')
    await p.locator('.top [data-action=tune]').tap()
    await selectMode(p,mode,{touch:true})
    await tick(p,1)
    await p.locator('.panel [data-action=close]').tap()
  }
  await p.setViewportSize({width:390,height:844})
  await p.locator('.hot [data-action=hammer]').tap()
  assert.equal((await state(p)).wizard.tool,'hammer')
  await aim(p,.5,1.72,-8)
  const z=()=>p.evaluate(()=>spellcraft.camera.position.z)
  const origin=await z()
  await p.locator('.hot [data-action=flash]').tap()
  assert.ok(await z()<origin-3)
  assert.equal(await p.evaluate(()=>spellcraft.suite.withCamera(()=>spellcraft.camera.fov)),73)
  report.mobile={widths:[390,320,844],reducedMotion:true}
  await p.close()
}
async function box(){
  const p=await open('WorldTree',{width:1220,height:795})
  assert.equal(await p.evaluate(()=>dev.level),'tree')
  assert.equal(await p.evaluate(()=>dev.suiteControls.host.hidden),true)
  const press=()=>p.evaluate(()=>dev.stage.post.getRealmAscii())
  const rendered=()=>p.evaluate(()=>new Promise(done=>requestAnimationFrame(()=>requestAnimationFrame(()=>done()))))
  await rendered()
  assert.equal((await press()).surfaceProjection,false,'Tree starts on the screen grid')
  assert.equal((await press()).enabled,true)
  await p.keyboard.press('h')
  await p.waitForFunction(()=>dev.level==='base')
  await rendered()
  const flags=()=>p.evaluate(()=>dev.suite.enabled)
  assert.deepEqual(Object.entries(await flags()).filter(([,v])=>v).map(([k])=>k),['ascii'])
  assert.equal((await press()).surfaceProjection,false,'Box World uses the same grid')
  assert.equal((await press()).enabled,true)
  await p.keyboard.press('p')
  await rendered()
  assert.equal((await press()).enabled,false)
  assert.equal((await flags()).ascii,false)
  await p.keyboard.press('p')
  await rendered()
  assert.equal((await flags()).ascii,true)
  await p.keyboard.press('F7')
  await selectMode(p,'ascii',{inBox:true})
  const mix=p.locator('[data-setting=structuralMix]')
  await mix.fill('0')
  await rendered()
  assert.equal((await press()).structuralMix,0)
  assert.equal((await press()).enabled,true)
  assert.equal((await flags()).ascii,true,'Zero mix uses screen-space Symbols in ASCII mode')
  const fine=p.locator('[data-setting=fineSymbols]')
  assert.equal(await fine.isChecked(),true)
  await fine.locator('..').click()
  assert.equal((await press()).fineSymbols,false)
  assert.equal((await press()).structuralActive,false)
  await p.locator('[data-setting=cell]').fill('9')
  assert.equal((await press()).cellWidth,9)
  await mix.fill('0.45')
  await rendered()
  assert.equal((await press()).structuralMix,.45)
  assert.equal(await fine.isDisabled(),true)
  assert.equal((await press()).structuralActive,true)
  await p.locator('[data-setting=cell]').fill('6')
  for(const name of gameplaySwitches) await p.locator('[data-switch='+name+']').check()
  assert.deepEqual(Object.keys(await flags()).sort(),[...gameplaySwitches,'ascii','paper'].sort())
  await selectMode(p,'paper',{inBox:true})
  assert.ok(Object.entries(await flags()).filter(([key])=>gameplaySwitches.includes(key)).every(([,value])=>value))
  await selectMode(p,'ascii',{inBox:true})
  await hit(p,'wand','.inline-hot')
  await p.keyboard.press('Escape')
  await p.evaluate(()=>new Promise(done=>requestAnimationFrame(()=>requestAnimationFrame(()=>done()))))
  assert.equal(await p.evaluate(()=>dev.suite.state.wizard.tool),'wand')
  assert.equal((await press()).structuralActive,true)
  await snap(p,'worldtree')
  await p.keyboard.press('F7')
  const before=await p.evaluate(()=>({...dev.player.p}))
  await hit(p,'flash','.inline-hot')
  const after=await p.evaluate(()=>({...dev.player.p}))
  assert.ok(Math.hypot(after.x-before.x,after.z-before.z)>.5)
  await hit(p,'reset','.panel')
  await p.keyboard.press('Escape')
  assert.ok(Object.values(await flags()).every(v=>!v))
  await snap(p,'original')
  // The host's shared tracking worker also instantiates pose and face models.
  await hit(p,'camera','.top')
  await p.waitForFunction(()=>dev.suite.enabled.spells || !document.querySelector('#spellcraft').shadowRoot.querySelector('[data-action=camera]').textContent.includes('Starting'),null,{timeout:60000})
  if(!(await flags()).spells) throw Error(JSON.stringify(await p.evaluate(()=>({
    status:dev.suiteControls.host.shadowRoot.querySelector('.toast').textContent.slice(0,250),
    stream:fakeMedia.map(s=>s.stream.active),
    templates:[...document.querySelectorAll('template[id^="mp-"]')].map(t=>[t.id,t.content.textContent.length])
  }))))
  await hit(p,'tune','.top')
  await hit(p,'reset','.panel')
  assert.equal(await p.evaluate(()=>fakeMedia.length),1)
  assert.equal(await p.evaluate(()=>fakeMedia[0].stream.getTracks()[0].readyState),'ended')
  await p.keyboard.press('Escape')
  assert.equal(await p.evaluate(()=>dev.stage.renderer.getContext().getError()),0)
  await p.evaluate(()=>dev.go('tree'))
  assert.equal(await p.evaluate(()=>dev.suiteControls.host.hidden),true)
  await rendered()
  assert.equal((await press()).structuralActive,false)
  await p.keyboard.press('m')
  for (const id of ['here','arcane','print-on','looks']) await p.locator('#do-'+id).click()
  const patterns=p.getByRole('slider',{name:'Material patterns'})
  const lookFine=p.getByRole('checkbox',{name:/Fine symbols at zero/})
  await patterns.fill('0')
  assert.equal(await lookFine.isEnabled(),true)
  await lookFine.check()
  assert.equal((await press()).fineSymbols,true)
  await lookFine.uncheck()
  await patterns.fill('0.6')
  assert.equal(await lookFine.isDisabled(),true)
  await rendered()
  assert.equal((await press()).structuralActive,true)
  assert.equal((await press()).structuralMix,.6)
  await patterns.fill('1')
  await p.evaluate(()=>{dev.panels.close();dev.go('realm','odin')})
  await rendered()
  assert.equal((await press()).structuralActive,true)
  assert.equal(await p.evaluate(()=>dev.stage.renderer.getContext().getError()),0)
  const realms=await p.evaluate(async ids=>{
    const result=[]
    for(const god of ids) {
      dev.go('realm',god)
      await new Promise(done=>requestAnimationFrame(()=>requestAnimationFrame(()=>done())))
      const press=dev.stage.post.getRealmAscii()
      if(!press.structuralActive || dev.stage.renderer.getContext().getError() || dev.realm.god!==god)
        throw Error('Symbols failed in '+god)
      result.push(god)
    }
    return result
  },GODS)
  assert.deepEqual(realms,GODS)
  await p.evaluate(()=>{dev.go('tree');dev.act.patternMix(.45)})
  await p.reload({timeout:180000})
  await p.waitForFunction(()=>window.ready || window.failed,null,{timeout:120000})
  assert.equal((await press()).structuralMix,.45,'Pattern mix survives a cold reload')
  assert.equal((await press()).fineSymbols,false,'Classic grid choice survives a cold reload')
  await p.evaluate(()=>dev.act.lookReset())
  assert.equal((await press()).fineSymbols,true)
  assert.equal((await press()).structuralMix,0)
  report.box={switches:gameplaySwitches.length,flashFrom:before,flashTo:after,sharedCameraReleased:true,sharedSymbols:['tree','base','realm'],realms:realms.length,preferenceRestored:true}
  await p.close()
}
try {
  if(!process.env.SUITE_PART || process.env.SUITE_PART==='lab') await lab()
  if(!process.env.SUITE_PART || process.env.SUITE_PART==='mobile') await mobile()
  if(!process.env.SUITE_PART || process.env.SUITE_PART==='box') await box()
  assert.deepEqual(requests,[])
  assert.deepEqual(errors,[])
  console.log(JSON.stringify(report))
  await writeFile(join(out,(process.env.SUITE_PART || 'hosts')+'.json'),JSON.stringify({report,errors,requests},null,2))
} finally {await browser.close()}
