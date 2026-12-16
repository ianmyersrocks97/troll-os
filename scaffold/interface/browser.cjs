const {chromium}=require('playwright')
const assert=require('node:assert/strict')
;(async()=>{
 const browser=await chromium.launch({channel:'chrome',headless:true,args:['--disable-gpu','--disable-background-networking','--disable-extensions']})
 try{
 const page=await browser.newPage({offline:true,reducedMotion:'reduce'})
 const errors=[]
 page.on('pageerror',e=>errors.push(e.message))
 page.on('request',r=>{if(!r.url().startsWith('file:'))errors.push(r.url())})
 page.setDefaultTimeout(3000)
 await page.goto(require('node:url').pathToFileURL(process.cwd()+'/HexGenie.html').href)
 const buttons=page.locator('nav button')
 assert.equal(await buttons.count(),6)
 for(const width of [390,1200]){
 await page.setViewportSize({width,height:844})
 for(const plain of [true,false]){
 await page.locator('#plain').setChecked(plain)
 await buttons.first().focus()
 for(let i=0;i<6;i++){
 await page.keyboard.press('Enter')
 assert.equal(await page.locator('#title').innerText(),await buttons.nth(i).innerText())
 await page.keyboard.press('ArrowRight')
 }
 assert.equal(await page.evaluate(()=>document.body.scrollWidth<=innerWidth),true)
 }
 }
 await buttons.first().click()
 assert.match(await page.locator('#detail').innerText(),/G1.*blocked/)
 await page.locator('#time').press('Home')
 assert.doesNotMatch(await page.locator('#detail').innerText(),/Gate 1/)
 await page.locator('#time').press('End')
 assert.match(await page.locator('#detail').innerText(),/Gate 1/)
 const rects=()=>buttons.evaluateAll(bs=>bs.map(b=>b.getBoundingClientRect().toJSON()))
 const before=await rects()
 await page.selectOption('#level','pantheon')
 for(const id of ['plan','image','sound'])await page.selectOption('#role',id)
 assert.match(await page.innerText('#pose'),/Apollo/)
 assert.deepEqual(await rects(),before)
 await page.selectOption('#level','butler')
 assert.match(await page.innerText('#pose'),/Butler/)
 await page.evaluate(()=>{
   const orb=document.querySelector('#pose'),menu=document.querySelector('#wheel')
   const original=window.setTimeout
   try{
     for(let i=0;i<100;i++){
       let tick
       window.setTimeout=cb=>{tick=cb;return 1}
       const set=orb.setPointerCapture
       orb.setPointerCapture=()=>{}
       orb.dispatchEvent(new PointerEvent('pointerdown',{isPrimary:true,button:0}))
       orb.setPointerCapture=set
       tick()
       if(!menu.open)throw Error('hold failed')
       document.dispatchEvent(new PointerEvent('pointerup',{isPrimary:true}))
       if(menu.open||document.activeElement!==orb)throw Error('focus after hold')
     }
   }finally{window.setTimeout=original}
 })
 await page.keyboard.press('F2')
 await page.keyboard.press('ArrowRight')
 await page.keyboard.press('Enter')
 assert.equal(await page.innerText('#title'),'Forge')
 await page.click('#menu')
 await page.keyboard.press('Escape')
 assert.equal(await page.evaluate(()=>document.activeElement.id),'menu')
 await page.selectOption('#recording',{index:1})
 await page.click('#route')
 assert.match(await page.innerText('#detail'),/STOP .*Expected RGBA/)
 await page.click('#route')
 assert.match(await page.innerText('#detail'),/Attempt 2 .*done/)
 await page.selectOption('#recording',{index:0})
 await page.selectOption('#recording',{index:1})
 await page.click('#route')
 await page.selectOption('#depth',{index:1})
 assert.match(await page.innerText('#detail'),/Failed attempts \/ 1/)
 await page.selectOption('#depth',{index:2})
 await page.check('#template')
 assert.match(await page.innerText('#detail'),/ILLUSTRATIVE/)
 await page.selectOption('#depth',{index:3})
 assert.match(await page.innerText('#detail'),/Expected RGBA/)
 await page.selectOption('#recording',{index:0})
 await buttons.nth(1).click()
 const initial=await rects()
 for(let i=1;i<=6;i++){
   await page.selectOption('#filter',{index:i})
   assert.match(await page.innerText('#detail'),/Fixture/)
   assert.deepEqual(await rects(),initial)
 }
 await page.selectOption('#tab',{label:'Inspector'})
 assert.match(await page.innerText('#detail'),/HIVE-437 v1.0.0/)
 assert.match(await page.innerText('#detail'),/site.preview \/ package/)
 await page.selectOption('#tab',{label:'Recipe book'})
 assert.match(await page.innerText('#detail'),/1. Replace exporter/)
 await page.check('#plain')
 await page.selectOption('#tab',{label:'Workbench'})
 await page.selectOption('#target',{label:'Alpha'})
 const original=await page.innerText('#detail')
 assert.match(original,/Expected RGBA, received RGB/)
 await page.check('#collapse')
 await page.uncheck('#collapse')
 assert.equal(await page.innerText('#detail'),original)
 await page.check('#replace')
 assert.doesNotMatch(await page.innerText('#detail'),/incompatible/)
 await page.uncheck('#replace')
 assert.equal(await page.innerText('#detail'),original)
 await buttons.first().click()
 assert.match(await page.innerText('#stage'),/blocked .*CPU admission/)
 assert.match(await page.innerText('#source'),/2000 ms old/)
 // MORE
 assert.deepEqual(errors,[])
 console.log('PASS offline Chrome | 390 + 1200 | keyboard | plain | replay | zero remote requests')
 }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1})
