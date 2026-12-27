// A local file test. All fixtures are per-context. A missing or damaged
// presentation asset must never change the selected workspace or add a route.
import assert from 'node:assert/strict'
import {readFileSync} from 'node:fs'
import {after,before,test} from 'node:test'
import {pathToFileURL} from 'node:url'
import {cityRequire} from '../../grid05a/build.mjs'
import {EMOTIONS,PALETTES} from './boards.mjs'

const html=process.env.HG_ATLAS_HTML?pathToFileURL(process.env.HG_ATLAS_HTML):new URL('../Pantheon.local.html',import.meta.url)
const {chromium}=cityRequire('playwright')
let browser
before(async()=>{
  browser=await chromium.launch({channel:'chrome',args:['--disable-background-networking','--disable-extensions',
    '--use-angle=swiftshader','--enable-unsafe-swiftshader']})
})
after(()=>browser?.close())
const btn=(p,name)=>p.getByRole('button',{name,exact:true})
const room=p=>p.locator('#homeRoom')
const stage=p=>p.locator('#roomCanvas')
const info=p=>p.evaluate(()=>window.genieRoom)
async function wait(p,{actual,source,after=0}={}){
  await p.waitForFunction(({actual,source,after})=>{
    const m=window.genieRoom,s=document.getElementById('homeRoom')?.dataset
    return m?.idle&&m.frames>after&&s.art!=='loading'&&s.relief!=='loading'&&
      (!actual||m.actual===actual)&&(!source||m.source===source)
  },{actual,source,after},{timeout:25_000})
  return info(p)
}
async function stamp(p) {
  return stage(p).evaluate(c=>{
    const src=c.getContext('2d').getImageData(0,0,c.width,c.height).data
    let checksum=17,lit=0
    for(let i=0;i<src.length;i+=28){
      checksum=Math.imul(checksum^src[i]^src[i+2]<<8,16777619)
      if(src[i]+src[i+1]+src[i+2]>140)lit++
    }
    return {checksum,lit}
  })
}
async function open(t,{desk=false,block3D=false,reduced=true,width=1132,height=780,touch=false}={}){
  const ctx=await browser.newContext({offline:true,serviceWorkers:'block',hasTouch:touch,
    reducedMotion:reduced?'reduce':'no-preference',viewport:{width,height}})
  const p=await ctx.newPage()
  const problems=[]
  p.on('request',r=>{if(/^(https?|wss?):/i.test(r.url()))problems.push('external request')})
  p.on('console',m=>{if(m.type()==='error')problems.push(m.text().slice(0,156))})
  p.on('pageerror',e=>problems.push(e.message))
  p.on('websocket',()=>problems.push('websocket'))
  t.after(async()=>{await ctx.close();assert.deepEqual(problems,[])})
  await p.addInitScript(block=>{
    const original=HTMLCanvasElement.prototype.getContext
    window.stageGL=[]
    // The room's own renderer, picked by the mark createSpace puts on its canvas, never by creation order.
    window.roomGL=()=>window.stageGL.filter(gl=>gl.canvas.dataset.roomStage==='3d')
    window.noGL=block
    window.csp=[]
    document.addEventListener('securitypolicyviolation',e=>window.csp.push(e.violatedDirective))
    HTMLCanvasElement.prototype.getContext=function(kind,options){
      if(kind==='webgl2'&&window.noGL)return null
      const gl=original.apply(this,arguments)
      if(kind==='webgl2'&&gl&&!window.stageGL.includes(gl))window.stageGL.push(gl)
      return gl
    }
  },block3D)
  p.setDefaultTimeout(18_000)
  await p.goto(html.href+(desk?'#desk':''))
  await p.waitForSelector('body[data-ready="true"]')
  await p.evaluate(()=>document.fonts.ready)
  return p
}

test('verified GLB, actual WebGL loss, same-place recovery, lean rig and unavailable GL', {timeout:120_000},async t=>{
  const p=await open(t)
  const first=await wait(p,{actual:'3D',source:'glb-full'})
  assert.ok(first.triangles>0&&first.drawCalls>0&&first.distinct>30)
  await btn(p,'Open Notes').click()
  const before=await wait(p,{actual:'3D',after:first.frames})
  await btn(p,'Show source').click()
  assert.equal(await p.evaluate(()=>document.activeElement.id),'orchard-scan')
  assert.equal(await p.locator('#orchard-scan img').evaluate(n=>n.complete&&n.naturalWidth>0),true)
  assert.equal(await p.locator('.roomProof blockquote').innerText(),'ORCHARD DELIVERY\nINVOICE 235')
  const shot=await stamp(p)
  assert.ok(shot.lit>100)
  assert.equal(await p.evaluate(()=>{
    const gl=window.roomGL().at(-1)
    window.loss=gl?.getExtension('WEBGL_lose_context')
    if(!window.loss)return false
    window.loss.loseContext()
    return true
  }),true)
  const interrupted=await wait(p,{actual:'2.5D',source:'board-portrait',after:before.frames})
  assert.match(interrupted.reason,/interrupt/)
  assert.equal(await p.locator('.roomComposition').getAttribute('data-slot'),'slot:place:P05')
  assert.notEqual((await stamp(p)).checksum,shot.checksum)
  await p.evaluate(()=>window.loss.restoreContext())
  const recovered=await wait(p,{actual:'3D',source:'glb-full',after:interrupted.frames})
  assert.equal(recovered.reason,'')
  assert.equal((await stamp(p)).checksum,shot.checksum,'restored materials, camera and glyphs agree')
  // This time no restore event is sent. The user's Retry must build a new
  // renderer, retain the selected page and match the previous image.
  const contexts=await p.evaluate(()=>{window.loss.loseContext();return window.roomGL().length})
  const lostAgain=await wait(p,{actual:'2.5D',source:'board-portrait',after:recovered.frames})
  await btn(p,'Retry 3D').click()
  const rebuilt=await wait(p,{actual:'3D',source:'glb-full',after:lostAgain.frames})
  assert.equal(rebuilt.reason,'')
  assert.equal(await p.evaluate(()=>window.roomGL().length),contexts+1)
  assert.equal(await p.locator('.roomComposition').getAttribute('data-slot'),'slot:place:P05')
  assert.equal((await stamp(p)).checksum,shot.checksum)
  await btn(p,'Display settings').click()
  await p.getByLabel('Detail',{exact:true}).selectOption('Lean')
  await btn(p,'Close Display').click()
  const lean=await wait(p,{actual:'3D',source:'glb-lean',after:recovered.frames})
  assert.ok(lean.triangles<recovered.triangles)
  assert.equal(await p.locator('.roomComposition').getAttribute('data-slot'),'slot:place:P05')
  assert.deepEqual(await p.evaluate(()=>window.csp),[])

  const n=await open(t,{block3D:true})
  const f=await wait(n,{actual:'2.5D',source:'board-portrait'})
  assert.match(f.reason,/unavailable/)
  await btn(n,'Open Notes').click()
  await n.evaluate(()=>{window.noGL=false})
  await btn(n,'Retry 3D').click()
  await wait(n,{actual:'3D',source:'glb-full'})
  assert.equal(await n.locator('.roomComposition').getAttribute('data-slot'),'slot:place:P05')
})

test('missing or damaged local art keeps the same guide, accessible navigation and plain text', {timeout:90_000},async t=>{
  const p=await open(t,{desk:true})
  assert.equal(await room(p).count(),0)
  await p.evaluate(()=>{
    document.getElementById('poseidon-full').content.textContent='AA=='
    document.getElementById('relief-poseidon-scenes').remove()
    document.getElementById('pose-relief-poseidon').remove()
  })
  await btn(p,'Home Room').click()
  const first=await wait(p,{actual:'2.5D',source:'illustration'})
  assert.match(first.reason,/figure unavailable/)
  assert.equal(await room(p).getAttribute('data-guide'),'poseidon')
  assert.equal(await room(p).getAttribute('data-art'),'missing')
  assert.equal(await room(p).getAttribute('data-relief'),'missing')
  await btn(p,'2.5D').click()
  await wait(p,{actual:'2.5D',source:'illustration'})
  assert.ok((await stamp(p)).lit>100)
  await btn(p,'Open Notes').click()
  await p.locator('[data-zoom=Z3][data-slot="slot:place:P05"]').waitFor()
  await btn(p,'Home Room').click()
  await btn(p,'Next guide').click()
  await wait(p,{actual:'2.5D',source:'board-portrait'})
  assert.equal(await room(p).getAttribute('data-guide'),'daedalus')
  assert.equal(await room(p).getAttribute('data-art'),'ready')
  assert.deepEqual(await p.evaluate(()=>window.csp),[])
})

test('the lens follows real cells, printable exports match the grid and all palettes change the picture', {timeout:90_000},async t=>{
  const p=await open(t,{width:390,height:844,touch:true})
  await wait(p,{source:'glb-full'})
  await btn(p,'Extreme ASCII').tap()
  const extreme=await wait(p,{actual:'Extreme ASCII'})
  assert.ok(extreme.cols>=200&&extreme.rows>70)
  const hashes=new Set()
  const frame=room(p).locator('.roomSymbols')
  for(const name of PALETTES){
    const pre=await info(p)
    await btn(frame,name).tap()
    const painted=await wait(p,{actual:'Extreme ASCII',after:pre.frames})
    assert.equal(await btn(frame,name).getAttribute('aria-pressed'),'true')
    assert.ok(painted.distinct>5,name)
    hashes.add((await stamp(p)).checksum)
  }
  assert.equal(hashes.size,PALETTES.length)
  await stage(p).tap({position:{x:85,y:77}})
  const lens=room(p).locator('.roomLens')
  await lens.waitFor()
  const read=()=>p.locator('.roomLensReadout').innerText()
  assert.match(await read(),/^U\+[0-9A-F]{4} · \d+, \d+$/)
  const x0=Number((await read()).split(' · ')[1].split(',')[0])
  await stage(p).focus()
  await p.keyboard.press('ArrowRight')
  assert.equal(Number((await read()).split(' · ')[1].split(',')[0]),x0+1)
  await p.keyboard.press('Escape')
  assert.ok(await lens.isHidden())
  assert.ok(await room(p).isVisible())
  const ready=p.waitForEvent('download')
  await btn(p,'Save .txt').tap()
  const file=await ready
  const text=readFileSync(await file.path(),'utf8')
  assert.equal(file.suggestedFilename(),'pantheon-poseidon.txt')
  assert.match(text,/^[\x20-\x7e\n]+$/)
  const lines=text.split('\n')
  assert.equal(lines.pop(),'')
  assert.equal(lines.length,extreme.rows)
  assert.ok(lines.every(l=>l.length===extreme.cols))
  assert.ok(text.trim().length>1000)
  assert.deepEqual(await p.evaluate(()=>window.csp),[])
})

test('pointer and keyboard move the room, Stop survives hiding, the original menu and panel links work', {timeout:120_000},async t=>{
  const p=await open(t,{reduced:false})
  const first=await wait(p,{actual:'3D',source:'glb-full'})
  const before=await stamp(p)
  const b=await stage(p).boundingBox()
  await p.mouse.move(b.x+b.width*.37,b.y+b.height*.47)
  await p.mouse.down()
  await p.mouse.move(b.x+b.width*.61,b.y+b.height*.49,{steps:4})
  await p.mouse.up()
  await wait(p,{after:first.frames})
  assert.notEqual((await stamp(p)).checksum,before.checksum)
  assert.equal(await p.locator('.roomComposition').getAttribute('data-zoom'),'Z2')
  await stage(p).focus()
  const tilted=await info(p)
  await p.keyboard.press('Home')
  const reset=await wait(p,{after:tilted.frames})
  await btn(p,'2.5D').click()
  const b0=await wait(p,{actual:'2.5D',source:'board-portrait',after:reset.frames})
  const fixed=await stamp(p)
  await stage(p).press('ArrowRight')
  const b1=await wait(p,{after:b0.frames})
  assert.notEqual((await stamp(p)).checksum,fixed.checksum)
  await p.getByLabel('Expression',{exact:true}).selectOption('6')
  await btn(p,'Stop').click()
  await p.getByText('Motion stopped',{exact:true}).waitFor()
  const stopped=await info(p)
  assert.ok(stopped.idle&&stopped.frames>=b1.frames)
  await p.evaluate(()=>{
    for(const hidden of [true,false]){
      Object.defineProperty(document,'hidden',{value:hidden,configurable:true})
      document.dispatchEvent(new Event('visibilitychange'))
    }
    delete document.hidden
  })
  await p.setViewportSize({width:1080,height:760})
  await p.waitForTimeout(870)
  assert.equal((await info(p)).frames,stopped.frames)
  await btn(p,'Resume view').click()
  await wait(p,{after:stopped.frames})
  await p.keyboard.press('F2')
  assert.equal(await p.locator('#genie-ring button:visible').count(),11)
  assert.equal(await p.evaluate(()=>document.activeElement.parentElement.id),'genie-ring')
  // The ring lies over the room; the room stays. Escape closes the ring, a second one the room.
  assert.ok(await info(p))
  await p.keyboard.press('Escape')
  assert.equal(await p.locator('body').getAttribute('data-page'),'room')
  await p.keyboard.press('Escape')
  await btn(p,'Home Room').click()
  await wait(p,{actual:'2.5D'})
  assert.equal(await room(p).getAttribute('data-pose'),'Confusion')
  await btn(p,'Open Notes').click()
  await p.locator('[data-zoom=Z3][data-slot="slot:place:P05"]').waitFor()
  await p.keyboard.press('Escape')
  await btn(p,'Home Room').click()
  await wait(p,{actual:'2.5D'})
  await p.locator('[data-zoom=Z2][data-slot="slot:place:P01"]').waitFor()
  assert.equal(await room(p).getAttribute('data-pose'),'Confusion')
  await room(p).locator('.roomOpen').click()
  await p.locator('body[data-page=photo]').waitFor()
  assert.equal(await info(p),null)
  await p.keyboard.press('Escape')
  assert.equal(await p.locator('body').getAttribute('data-page'),'')
  await p.locator('#command').fill('ascii')
  await p.locator('#go').click()
  await wait(p,{actual:'Extreme ASCII'})
})

test('the 3D scene reel is pickable and the selected panel survives style changes, wraparound, and graphics loss',
  {timeout:120_000},async t=>{
  const p=await open(t,{width:1240,height:830,touch:true})
  await wait(p,{source:'glb-full'})
  await btn(p,'View scene').tap()
  const start=await wait(p,{actual:'3D',source:'scene-reel'})
  assert.ok(start.triangles>100)
  const surface=stage(p),box=await surface.boundingBox()
  await surface.tap({position:{x:box.width*.5,y:box.height*.755}})
  await wait(p,{source:'scene-reel',after:start.frames})
  const current=()=>room(p).getAttribute('data-scene')
  assert.equal(await current(),'5')
  const reef=await stamp(p)
  await surface.press('ArrowRight')
  await wait(p)
  assert.notEqual((await stamp(p)).checksum,reef.checksum)
  await p.evaluate(()=>window.roomGL().at(-1).getExtension('WEBGL_lose_context').loseContext())
  await wait(p,{actual:'2.5D',source:'scene-plates'})
  assert.equal(await current(),'5')
  await btn(p,'Retry 3D').tap()
  await wait(p,{actual:'3D',source:'scene-reel'})
  for(const name of ['2.5D','2D','Extreme ASCII']){
    await btn(p,name).tap()
    await wait(p,{actual:name,source:'scene-plates'})
    assert.equal(await current(),'5')
  }
  await btn(p,'Next guide').tap()
  await wait(p,{source:'scene-plates'})
  assert.equal(await room(p).getAttribute('data-guide'),'daedalus')
  assert.equal(await current(),'3')
  for(const n of ['2','1','10']){
    await btn(p,'Previous scene').tap()
    await wait(p)
    assert.equal(await current(),n)
  }
  await btn(p,'← Full room').tap()
  await wait(p,{actual:'Extreme ASCII',source:'illustration'})
  assert.equal(await current(),'10')
  assert.ok(await btn(p,'Open Notes').isVisible())
  assert.deepEqual(await p.evaluate(()=>window.csp),[])
})

test('one complete expression preview restores the starting pose, Stop latches and reduced motion advances by hand',
  {timeout:120_000},async t=>{
  const p=await open(t,{reduced:false,width:390,height:844,touch:true})
  await wait(p,{source:'glb-full'})
  await btn(p,'2.5D').tap()
  await wait(p,{actual:'2.5D',source:'board-portrait'})
  await room(p).evaluate(section=>{
    window.played=[]
    new MutationObserver(()=>{
      const value=section.dataset.pose
      if(value!==window.played.at(-1))window.played.push(value)
    }).observe(section,{attributes:true,attributeFilter:['data-pose']})
  })
  await btn(p,'Play poses').tap()
  assert.equal((await info(p)).idle,false)
  await btn(p,'End preview').waitFor()
  await p.waitForFunction(()=>document.getElementById('homeRoom').dataset.playing==='false',null,{timeout:45_000})
  await wait(p)
  assert.deepEqual(await p.evaluate(()=>window.played),[...EMOTIONS.slice(1),EMOTIONS[0]])
  await btn(p,'Play poses').tap()
  await btn(p,'Stop').tap()
  await btn(p,'Resume view').waitFor()
  const frozen=await info(p)
  const frozenPose=await room(p).getAttribute('data-pose')
  assert.equal(await p.locator('.roomModes').evaluate(n=>n.inert),true)
  assert.equal(await p.locator('.roomFilm').evaluate(n=>n.inert),true)
  await p.locator('#command').fill('ascii')
  await p.locator('#go').click()
  await p.waitForTimeout(1700)
  assert.equal((await info(p)).frames,frozen.frames)
  assert.equal(await room(p).getAttribute('data-pose'),frozenPose)
  assert.equal(await room(p).getAttribute('data-style'),'2.5D')
  await p.keyboard.press('Escape')
  await btn(p,'Home Room').tap()
  await btn(p,'Resume view').waitFor()
  await p.reload()
  await btn(p,'Resume view').waitFor()
  await p.emulateMedia({reducedMotion:'reduce'})
  await btn(p,'Resume view').tap()
  await wait(p,{actual:'2.5D'})
  await btn(p,'Next pose').tap()
  await wait(p)
  assert.equal(await room(p).getAttribute('data-pose'),'Joy')
  assert.equal(await room(p).getAttribute('data-playing'),'false')
  assert.equal(await p.locator('.roomModes').evaluate(n=>n.inert),false)
  assert.equal(await btn(p,'Play poses').count(),0)
  assert.deepEqual(await p.evaluate(()=>window.csp),[])
})

test('the input stream zooms with + and -, Pause stops, and arrows, Home and typing keep their owners', {timeout:90_000},async t=>{
  const p=await open(t)
  await wait(p)
  const zoom=()=>p.locator('.roomComposition').getAttribute('data-zoom')
  assert.equal(await room(p).getAttribute('data-proposals'),'0')
  await stage(p).focus()
  await p.keyboard.press('-')
  await p.locator('[data-zoom=Z0]').waitFor()
  assert.equal(await p.locator('#command').inputValue(),'') // the key did not leak into the command line
  await p.keyboard.press('+')
  await p.locator('[data-zoom=Z2]').waitFor()
  await btn(p,'Open Notes').click()
  await p.locator('[data-zoom=Z3][data-slot="slot:place:P05"]').waitFor()
  await stage(p).focus()
  await p.keyboard.press('-')
  await p.locator('[data-zoom=Z2]').waitFor()
  await p.keyboard.press('+')
  assert.equal(await zoom(),'Z2') // Home Room is the deepest view without a selection
  const before=await info(p)
  await p.keyboard.press('ArrowRight')
  await p.keyboard.press('Home')
  assert.equal(await zoom(),'Z2')
  await wait(p,{after:before.frames})
  await p.keyboard.press('Pause')
  await p.getByText('Motion stopped',{exact:true}).waitFor()
  await btn(p,'Resume view').focus() // the stage is inert while stopped
  await p.keyboard.press('-')
  assert.equal(await zoom(),'Z2') // stopped: view events wait for Resume view
  assert.equal(await p.locator('#command').inputValue(),'')
  assert.equal(await room(p).getAttribute('data-proposals'),'0')
  await btn(p,'Resume view').click()
  await stage(p).focus()
  await p.keyboard.type('p-')
  assert.equal(await p.locator('#command').inputValue(),'p-') // other characters still reach the command line
  assert.equal(await zoom(),'Z2')
})

// Keep every pack from opening until window.release() is called.
const hold=p=>p.evaluate(()=>{
  const digest=crypto.subtle.digest.bind(crypto.subtle),gate=new Promise(open=>{window.release=open})
  crypto.subtle.digest=async(...a)=>{await gate;return digest(...a)}
})
const named=(p,anchor)=>p.locator(`#homeRoom [data-anchor=${anchor}]`)

test('a second finger never leaves a quiet stage coarse', {timeout:90_000},async t=>{
  const p=await open(t,{reduced:false})
  await wait(p,{actual:'3D',source:'glb-full'})
  await btn(p,'2.5D').click();await wait(p,{actual:'2.5D'})      // nobody breathes here: no later frame can hide a missing one
  const width=()=>stage(p).evaluate(c=>c.width),full=await width()
  const finger=(type,id,x)=>stage(p).evaluate((c,{type,id,x})=>{
    const b=c.getBoundingClientRect()
    c.setPointerCapture=()=>{}
    c.dispatchEvent(new PointerEvent(type,{pointerId:id,button:0,clientX:b.left+b.width*x,clientY:b.top+b.height*.4,bubbles:true}))
  },{type,id,x})
  await finger('pointerdown',1,.3);await finger('pointermove',1,.4)
  await p.waitForFunction(w=>document.getElementById('roomCanvas').width<w,full)
  await finger('pointerdown',2,.6);await finger('pointerup',2,.6)
  await p.waitForTimeout(300)
  assert.ok(await width()<full,'the first finger still holds the stage')
  await finger('pointerup',1,.4)
  await p.waitForFunction(w=>document.getElementById('roomCanvas').width===w,full,{timeout:5_000})
})

test('while a pack opens nobody stands under another name, and coming back ends as loaded', {timeout:90_000},async t=>{
  const p=await open(t)
  const first=await wait(p,{actual:'3D',source:'glb-full'})
  await hold(p)
  await btn(p,'Next guide').click()
  const pending=await wait(p,{actual:'3D',source:'loading',after:first.frames})
  assert.deepEqual(pending.absent,['guide','prop'])
  assert.equal(await named(p,'guide').count(),0);assert.equal(await named(p,'prop').count(),0)
  assert.ok(pending.triangles<first.triangles,'Poseidon is not drawn')
  await btn(p,'Previous guide').click()
  const back=await wait(p,{actual:'3D',source:'glb-full',after:pending.frames})
  assert.deepEqual(back.absent,[]);assert.equal(back.reason,'')
  assert.equal(await named(p,'guide').innerText(),'◇\nPoseidon')
  await p.evaluate(()=>window.release())
})

test('switching motion off while the next guide is on his way does not lend his name to the one who stands there', {timeout:90_000},async t=>{
  const p=await open(t,{reduced:false})
  await wait(p,{actual:'3D',source:'glb-full'})
  await p.waitForFunction(()=>window.genieRoom.asleep,null,{timeout:40_000})
  await hold(p)
  await btn(p,'Next guide').click()
  await p.waitForTimeout(300)
  assert.equal(await room(p).getAttribute('data-guide'),'poseidon')
  await p.emulateMedia({reducedMotion:'reduce'})
  await p.waitForFunction(()=>document.getElementById('homeRoom').dataset.guide==='daedalus')
  const pending=await wait(p,{actual:'3D',source:'loading'})
  assert.deepEqual(pending.absent,['guide','prop'])
  await p.evaluate(()=>window.release())
  const here=await wait(p,{actual:'3D',source:'glb-full',after:pending.frames})
  assert.deepEqual(here.absent,[]);assert.equal(await named(p,'guide').innerText(),'◇\nDaedalus')
})

test('choosing a scene while the next guide is on his way empties his place until he walks in', {timeout:90_000},async t=>{
  const p=await open(t,{reduced:false})
  await wait(p,{actual:'3D',source:'glb-full'})
  await p.waitForFunction(()=>window.genieRoom.asleep,null,{timeout:40_000})
  const full=(await info(p)).triangles
  await hold(p)
  await btn(p,'Next guide').click()
  await btn(p,'Next scene').click()
  assert.equal(await room(p).getAttribute('data-guide'),'daedalus')
  await p.waitForFunction(()=>window.genieRoom.source==='loading')
  const pending=await info(p)
  assert.deepEqual(pending.absent,['guide','prop']);assert.ok(pending.triangles<full,'Poseidon is not drawn')
  assert.equal(await btn(p,'Inspect guide').isDisabled(),true)
  await p.evaluate(()=>window.release())
  await p.waitForFunction(()=>window.genieRoom.source==='glb-full'&&!window.genieRoom.moving&&window.genieRoom.asleep,null,{timeout:60_000})
  assert.deepEqual((await info(p)).absent,[]);assert.equal(await named(p,'guide').innerText(),'◇\nDaedalus')
  assert.equal(await btn(p,'Inspect guide').isDisabled(),false)
})

test('the pedestal is named for the picture shown', {timeout:90_000},async t=>{
  const p=await open(t)
  const first=await wait(p,{actual:'3D',source:'glb-full'})
  await btn(p,'Next guide').click()
  await wait(p,{actual:'3D',source:'glb-full',after:first.frames})
  assert.equal(await named(p,'prop').innerText(),'◇\nWinged calipers')
  await p.evaluate(()=>window.roomGL().at(-1).getExtension('WEBGL_lose_context').loseContext())
  await wait(p,{actual:'2.5D'})
  assert.equal(await named(p,'prop').innerText(),'◇\nFeathered wings')
})

test('a later guide offers only what is there: no pack, then no drawing, then no pose either', {timeout:120_000},async t=>{
  const gone=['atlas-full','relief-atlas-scenes','pose-relief-atlas']
  const expected=[
    {actual:'3D',source:'board-relief',absent:['prop']},
    {actual:'2.5D',source:'baked-pose',absent:['prop']},
    {actual:'2.5D',source:'illustration',absent:['guide','prop']}]
  for(const [i,want] of expected.entries()){
    const p=await open(t,{desk:true})
    assert.equal(await p.evaluate(ids=>ids.filter(id=>{const n=document.getElementById(id);n?.remove();return n}).length,gone.slice(0,i+1)),i+1)
    await btn(p,'Home Room').click()
    await wait(p,{actual:'3D',source:'glb-full'})
    await btn(p,'Previous guide').click()
    const s=await wait(p,want)
    assert.deepEqual(s.absent,want.absent)
    for(const anchor of ['guide','prop'])assert.equal(await named(p,anchor).count(),want.absent.includes(anchor)?0:1,anchor)
    assert.equal(await btn(p,'Inspect guide').isDisabled(),want.absent.includes('guide'))
    if(i){
      assert.equal(s.reason,'Guide figure unavailable')
      assert.match(await room(p).innerText(),/Guide figure unavailable/)
    }
  }
})
