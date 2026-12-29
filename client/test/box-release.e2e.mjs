// Rollout check. Use the same URL, launcher, keys and buttons a player uses.
// No dev hash, test APIs, camera permissions or editing the saved room.
import assert from 'node:assert/strict'
import {mkdir,writeFile} from 'node:fs/promises'
import {join,resolve} from 'node:path'
import {pathToFileURL} from 'node:url'
import {cityRequire,pinned} from '../../scaffold/interface/grid05a/build.mjs'
import {protectRoom} from './protect-room.mjs'

pinned('package-lock.json')
const {chromium}=cityRequire('playwright')
const url=new URL(process.env.WORLD_URL || pathToFileURL(resolve(import.meta.dirname,'../WorldTree.local.html')))
const local=url.protocol==='file:'
assert.ok(local || (url.protocol==='http:' && ['localhost','127.0.0.1'].includes(url.hostname)))
url.searchParams.set('sandbox','1')
url.hash=''
const out=resolve(process.env.SUITE_PROOF || 'artifacts/visual-suite/release')
await mkdir(out,{recursive:true})
const touch=process.env.BOX_TOUCH==='1'
const result={url:url.href,touch,modes:[],errors:[],offsite:[],camera:0}
const browser=await chromium.launch({channel:'chrome',args:['--disable-background-networking','--disable-extensions',
  '--use-angle=d3d11','--enable-gpu','--ignore-gpu-blocklist']})
try {
  const device=touch ? {viewport:{width:390,height:844},hasTouch:true,isMobile:true,deviceScaleFactor:2} :
    {viewport:{width:1280,height:800}}
  const page=await browser.newPage({offline:local,...device,reducedMotion:'reduce'})
  const hit=locator=>touch ? locator.tap() : locator.click()
  page.setDefaultTimeout(45000)
  page.setDefaultNavigationTimeout(180000)
  await protectRoom(page,url)
  page.on('pageerror',err=>result.errors.push(err.name))
  page.on('console',m=>{
    if(/GL_INVALID|WebGL: INVALID|Failed to compile|WebGLProgram: Shader Error/.test(m.text()))result.errors.push('WebGL error')
  })
  await page.route(/^https?:/,route=>{
    const u=new URL(route.request().url())
    if(u.origin===url.origin)return route.continue()
    result.offsite.push(u.origin)
    return route.abort()
  })
  await page.exposeFunction('noCamera',()=>{result.camera++})
  await page.addInitScript(()=>{
    if(navigator.mediaDevices)Object.defineProperty(navigator.mediaDevices,'getUserMedia',{value:async()=>{
      await window.noCamera()
      throw new DOMException('Camera disabled for test','NotAllowedError')
    }})
  })
  const ready=async()=>{
    await page.waitForFunction(()=>window.ready || window.failed,null,{timeout:180000})
    const boot=await page.evaluate(()=>({ready:!!window.ready,dev:!!window.dev,meta:!!document.querySelector('meta[name=hg-telemetry]'),
      loaded:!!window.TrollOSGore,visible:document.getElementById('view')?.getBoundingClientRect().width>100}))
    assert.deepEqual(boot,{ready:true,dev:false,meta:!local,loaded:false,visible:true})
    return boot
  }
  const f7=page.locator('[data-action=tune]'),panel=page.locator('#fx-panel')
  const enabled=()=>panel.locator('[data-mode][aria-pressed=true]').getAttribute('data-mode')
  const art=async file=>page.screenshot({path:join(out,file),timeout:65000})
  await page.goto(url.href,{waitUntil:'domcontentloaded'})
  result.direct=await ready()
  await hit(f7)
  for(const id of ['standard','paper','pixel','hybrid','ascii']){
    const choice=panel.locator('[data-mode='+id+']')
    await hit(choice)
    assert.equal(await enabled(),id)
    assert.equal(await panel.locator('[data-mode][aria-pressed=true]').count(),1)
    result.modes.push(await choice.innerText())
  }
  assert.equal(await panel.locator('[data-setting=structuralMix]').inputValue(),'0')
  const fine=panel.locator('[data-setting=fineSymbols]')
  assert.equal(await fine.isChecked(),true)
  await hit(fine.locator('..'))
  assert.equal(await fine.isChecked(),false)
  await panel.locator('[data-setting=structuralMix]').fill('0.75')
  assert.equal(await fine.isDisabled(),true)
  await page.keyboard.press('Escape')
  await panel.waitFor({state:'hidden'})
  await page.keyboard.press('F7')
  await hit(panel.locator('[data-gore-panel] summary'))
  const actors=panel.locator('[data-gore=actors]')
  assert.equal(await actors.getAttribute('aria-pressed'),'false')
  await hit(actors)
  await panel.locator('[data-gore=actors][aria-pressed=true]').waitFor()
  result.actorMode=await panel.locator('[data-gore-status]').textContent()
  assert.equal(result.actorMode,'Monsters & NPCs')
  await hit(panel.locator('[data-gore=spawn]'))
  await panel.locator('[data-gore-status]').filter({hasText:/^Ready$/}).waitFor()
  assert.equal(await actors.getAttribute('aria-pressed'),'false')
  result.actionsFit=await panel.evaluate(node=>{
    const bottom=node.getBoundingClientRect().bottom,top=node.querySelector('.heading').getBoundingClientRect().bottom
    return Array.from(node.querySelectorAll('.gore-actions button')).filter(button=>{
      const r=button.getBoundingClientRect()
      return r.width>0 && r.height>0 && r.top>=top-1 && r.bottom<=bottom+1
    }).length
  })
  await art('effects.png')
  assert.equal(result.actionsFit,5,'All five actions must be visible as soon as the dummy spawns')
  await hit(panel.locator('[data-gore=gib]'))
  await panel.locator('[data-gore-status]').filter({hasText:/12 fragments/}).waitFor()
  result.fracture=await panel.locator('[data-gore-status]').textContent()
  await hit(panel.locator('[data-gore=off]'))
  assert.equal(await panel.locator('[data-gore-status]').textContent(),'Off')
  await page.reload({waitUntil:'domcontentloaded'})
  result.restart=await ready()
  await hit(f7)
  assert.equal(await enabled(),'ascii')
  assert.equal(await panel.locator('[data-setting=structuralMix]').inputValue(),'0.75')
  assert.equal(await panel.locator('[data-gore-status]').textContent(),'Off')
  await panel.locator('[data-setting=structuralMix]').fill('0')
  assert.equal(await fine.isChecked(),false)
  await hit(fine.locator('..'))
  result.fineRestored=await fine.isChecked()
  assert.equal(result.fineRestored,true)
  await hit(panel.locator('[data-action=close]'))
  await page.waitForFunction(()=>!document.getElementById('cover'))
  await art('sandbox.png')
  const lobby=new URL(url)
  lobby.searchParams.delete('sandbox')
  await page.goto(lobby.href,{waitUntil:'domcontentloaded'})
  result.lobby=await ready()
  assert.equal(await f7.isVisible(),false)
  await page.keyboard.press('h')
  await f7.waitFor()
  await page.keyboard.press('F7')
  await panel.waitFor()
  result.fromLobby=await enabled()
  assert.equal(result.fromLobby,'ascii')
  assert.deepEqual(result.errors,[])
  assert.deepEqual(result.offsite,[])
  assert.equal(result.camera,0)
  result.pass=true
  console.log(JSON.stringify(result))
} finally {
  await writeFile(join(out,'release.json'),JSON.stringify(result,null,2)+'\n')
  await browser.close()
}
