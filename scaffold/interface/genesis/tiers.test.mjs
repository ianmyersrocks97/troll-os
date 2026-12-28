// node --test tiers.test.mjs. The UI harness uses shell.html in a disposable
// offline context. It bundles only this module in memory, with no writes.
import {test,before,after} from 'node:test'
import assert from 'node:assert/strict'
import {createHash} from 'node:crypto'
import {readFileSync} from 'node:fs'
import {pathToFileURL} from 'node:url'
import {cityRequire,pinned} from '../grid05a/build.mjs'
import {tierPreview,selectedTier,memoryPreview} from './tiers.mjs'

test('Plain role projections match the three HIVE slot registry views',()=>{
  const pins={
    butler:'71ae2e36fade502a2981edd901ca3f427992524f0a09e0c198bae410e694591e',
    genie:'528206f158a426c4192f5045bba2af1a595b6cc61caf8db3c9be73ea7e1f233d',
    pantheon:'8be9df171129c9b37db5a6d8e1dbe30a470069a63669288e806123b4a44df1c5'
  }
  for(const [key,pin] of Object.entries(pins)){
    const view=tierPreview(key)
    const projection=[view.level,view.places,view.positions.map(({id,name})=>[id,name])]
    assert.equal(createHash('sha256').update(JSON.stringify(projection)).digest('hex'),pin)
    assert.equal(view.positions.length,view.count)
    assert.throws(()=>{view.positions[0].job='Ready'})
    assert.equal(Object.hasOwn(view,'authority'),false)
  }
  for(const id of ['constructor','__proto__','Butler',null,['genie']])assert.throws(()=>tierPreview(id))
  assert.equal(selectedTier(),'Butler')
})

test('Available RAM must exceed each CPU floor. Free GPU memory is separate.',()=>{
  assert.deepEqual(memoryPreview(),{nanbeige:'unknown',gptoss:'unknown',resident:'unknown'})
  assert.deepEqual(memoryPreview({ram:13,vram:64}),{nanbeige:'short',gptoss:'short',resident:'fit'})
  assert.deepEqual(memoryPreview({ram:13.5,vram:0}),{nanbeige:'fit',gptoss:'short',resident:'short'})
  assert.deepEqual(memoryPreview({ram:23}),{nanbeige:'fit',gptoss:'short',resident:'unknown'})
  assert.deepEqual(memoryPreview({ram:23.25,vram:2.5}),{nanbeige:'fit',gptoss:'fit',resident:'fit'})
  assert.equal(memoryPreview({ram:2,vram:2.5}).resident,'fit')
  assert.equal(memoryPreview({ram:1.99,vram:2.5}).resident,'short')
  assert.equal(memoryPreview({ram:32,vram:2.49}).resident,'short')
  assert.deepEqual(memoryPreview({ram:64,vram:12,handheld:true}),
    {nanbeige:'controller',gptoss:'controller',resident:'controller'})
  for(const ram of [-1,NaN,Infinity,true,'64',{}])assert.throws(()=>memoryPreview({ram}))
  assert.throws(()=>memoryPreview({vram:-1}))
  assert.throws(()=>memoryPreview({handheld:1}))
})

const shell=new URL('shell.html',import.meta.url).href
const read=file=>readFileSync(new URL(file,import.meta.url),'utf8')
const styles=read('surface.css').replace(/@font-face\{[^}]*\}/,'')+'\n'+read('tiers.css')
let browser,script
before(async()=>{
  pinned('package-lock.json')
  const vite=await import(pathToFileURL(cityRequire.resolve('vite')))
  const build=await vite.build({root:import.meta.dirname,configFile:false,envFile:false,publicDir:false,
    logLevel:'error',build:{write:false,minify:false,lib:{entry:import.meta.dirname+'/tiers.mjs',name:'TierExperience',formats:['iife']}}})
  script=[build].flat()[0].output.find(item=>item.type==='chunk').code
  browser=await cityRequire('playwright').chromium.launch({channel:'chrome',
    args:['--disable-gpu','--disable-background-networking','--disable-extensions']})
})
after(async()=>{await browser?.close()})

async function mount(p){
  await p.goto(shell)
  await p.addStyleTag({content:styles})
  await p.addScriptTag({content:script})
  await p.evaluate(()=>{
    document.body.classList.add('open')
    document.querySelector('#surface').hidden=false
    document.documentElement.dataset.hgMotion=matchMedia('(prefers-reduced-motion: reduce)').matches?'reduce':'full'
    window.events=[]
    window.signals=[]
    window.visits=[]
    const update=()=>{document.querySelector('#offline').textContent=TierExperience.selectedTier()}
    document.addEventListener('hexgenie-tier-change',e=>{events.push(e.detail.tier);update()})
    const panel=TierExperience.tierPanel({
      navigate:key=>visits.push(key),
      signal:(name,text,data)=>signals.push([name,text,data?.shape?.id])
    })
    document.querySelector('#content').replaceChildren(...panel)
    update()
  })
}

async function open(t,full=false,width=1180){
  const errors=[]
  const p=await browser.newPage({offline:true,serviceWorkers:'block',reducedMotion:full?'no-preference':'reduce',
    viewport:{width,height:800},hasTouch:width<600,isMobile:width<600})
  t.after(async()=>{await p.context().close();assert.deepEqual(errors,[])})
  p.setDefaultTimeout(3800)
  p.on('pageerror',e=>errors.push(e.message))
  p.on('console',m=>{if(m.type()==='error')errors.push(m.text().slice(0,120))})
  p.on('request',r=>{if(r.url()!==shell)errors.push(r.url().slice(0,50))})
  await mount(p)
  return p
}
const level=(p,name)=>p.getByRole('radio',{name,exact:true})
const click=(p,name)=>p.getByRole('button',{name,exact:true}).click()

test('Keyboard, all levels, downward switch and reduced motion keep controls steady',async t=>{
  const p=await open(t)
  assert.match(await p.textContent('.tierPanel'),/No model or HIVE worker is connected/)
  await level(p,'Butler').focus()
  await p.keyboard.press('ArrowDown')
  assert.equal(await p.textContent('#offline'),'Trollie')
  assert.equal(await p.getByLabel('Position preview').locator('option').count(),12)
  await p.keyboard.press('ArrowDown')
  assert.equal(await p.textContent('#offline'),'Pantheon')
  assert.ok(await p.isHidden('.tierBurst'))
  await p.getByLabel('Position preview').selectOption('S21')
  assert.match(await p.textContent('.tierPanel'),/Compares alternative/)
  await level(p,'Butler').check()
  assert.equal(await p.getByLabel('Position preview').inputValue(),'S01')
  assert.deepEqual(await p.evaluate(()=>events),['Trollie','Pantheon','Butler'])
  assert.equal(await p.evaluate(()=>signals[1][2]),'pantheon-preview')
  assert.deepEqual(await p.evaluate(()=>Object.keys(localStorage)),[])
  for(const label of ['Work','Forge','World map'])await click(p,label)
  assert.deepEqual(await p.evaluate(()=>visits),['work','forge','map'])
})

test('Motion preview can be skipped, replaced, or left to finish',async t=>{
  const p=await open(t,true)
  await level(p,'Trollie').check()
  assert.ok(await p.isVisible('.tierBurst'))
  await click(p,'Skip')
  assert.ok(await p.isHidden('.tierBurst'))
  await level(p,'Pantheon').check()
  await level(p,'Butler').check()
  assert.ok(await p.isHidden('.tierBurst'))
  await level(p,'Pantheon').check()
  await p.locator('.tierBurst').waitFor({state:'hidden'})
  assert.equal(await p.textContent('#offline'),'Pantheon')
})

test('Remember is opt-in. Canceled reset preserves storage, confirmed reset removes only the tier.',async t=>{
  const p=await open(t)
  await level(p,'Pantheon').check()
  await mount(p)
  assert.equal(await p.textContent('#offline'),'Butler')
  await p.evaluate(()=>localStorage.setItem('hexgenie.v1.draft','untouched'))
  await level(p,'Trollie').check()
  await click(p,'Remember')
  await mount(p)
  assert.ok(await level(p,'Trollie').isChecked())
  await level(p,'Pantheon').check()
  p.once('dialog',d=>d.dismiss())
  await click(p,'Remember')
  await mount(p)
  assert.ok(await level(p,'Trollie').isChecked())
  p.once('dialog',d=>d.dismiss())
  await click(p,'Reset view')
  assert.equal(await p.textContent('#offline'),'Trollie')
  p.once('dialog',d=>d.accept())
  await click(p,'Reset view')
  await mount(p)
  assert.equal(await p.textContent('#offline'),'Butler')
  assert.deepEqual(await p.evaluate(()=>Object.keys(localStorage)),['hexgenie.v1.draft'])
  await p.evaluate(()=>localStorage.setItem('hexgenie.v1.tier','{"tier":"admin","grant":true}'))
  await mount(p)
  assert.equal(await p.textContent('#offline'),'Butler')
})

test('Unavailable browser storage never claims a successful save or reset',async t=>{
  const p=await open(t)
  await p.addInitScript(()=>{
    Object.defineProperty(window,'localStorage',{get(){throw new DOMException('Storage disabled','SecurityError')}})
  })
  await mount(p)
  await level(p,'Trollie').check()
  await click(p,'Remember')
  assert.match(await p.textContent('.tierSaved'),/Storage unavailable/)
  p.once('dialog',d=>d.accept())
  await click(p,'Reset view')
  assert.match(await p.textContent('.tierSaved'),/could not be removed/)
  assert.equal(await p.textContent('#offline'),'Trollie')
})

test('Memory examples change only the estimates, never storage or job state',async t=>{
  const p=await open(t,false,390)
  await p.locator('summary').click()
  const ram=p.getByLabel('Available RAM (GiB)'),vram=p.getByLabel('Free VRAM (GiB)')
  await ram.fill('13')
  await vram.fill('16')
  assert.equal(await p.locator('.tier-short').count(),2)
  await ram.fill('24')
  assert.equal(await p.locator('.tier-fit').count(),3)
  await ram.fill('-1')
  assert.match(await p.textContent('.tierFit'),/positive number/)
  await p.getByLabel('Device example').selectOption('handheld')
  assert.ok(await ram.isDisabled()&&await vram.isDisabled())
  assert.match(await p.textContent('.tierFit'),/paired host/)
  await click(p,'Clear example')
  assert.equal(await ram.inputValue(),'')
  assert.equal(await vram.inputValue(),'')
  assert.equal(await p.locator('.tier-unknown').count(),3)
  assert.deepEqual(await p.evaluate(()=>[events,signals,visits,Object.keys(localStorage)]),[[],[],[],[]])
})

test('Phone and watch controls remain on screen with the largest text',async t=>{
  const p=await open(t,false,390)
  await p.evaluate(()=>document.documentElement.style.setProperty('--size','1.3'))
  await p.locator('summary').tap()
  for(const width of [390,320,240]){
    await p.setViewportSize({width,height:width===240?240:680})
    const measures=()=>p.locator('.tierLadder label, .tierPanel select, .tierPanel button:visible').evaluateAll(nodes=>nodes.map(el=>{
      const {x,y,width,height}=el.getBoundingClientRect()
      return [x,y+scrollY,width,height].map(Math.round)
    }))
    const before=await measures()
    await level(p,'Trollie').tap()
    assert.deepEqual(await measures(),before,'Control positions changed at '+width)
    await level(p,'Pantheon').tap()
    assert.deepEqual(await measures(),before,'Control positions changed at '+width)
    assert.equal(await p.evaluate(()=>document.documentElement.scrollWidth),width)
    assert.ok(await p.locator('.tierPanel :is(input,button,select)').evaluateAll(nodes=>
      nodes.every(el=>el.getBoundingClientRect().right<=innerWidth+1)))
    await level(p,'Butler').tap()
  }
})
