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
 // MORE
 assert.deepEqual(errors,[])
 console.log('PASS offline Chrome | 390 + 1200 | keyboard | plain | replay | zero remote requests')
 }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1})
