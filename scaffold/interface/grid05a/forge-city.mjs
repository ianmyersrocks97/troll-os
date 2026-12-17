import {buildCard,cityRequire} from './build.mjs'
import {connect} from './forge.mjs'
import {setTimeout as delay} from 'node:timers/promises'
import assert from 'node:assert/strict'
const test=process.argv.includes('--test')
const textOnly=process.argv.includes('--text')
const html=textOnly?(await import('./text-view.mjs')).textView():await buildCard()
const browser=await cityRequire('playwright').chromium.launch({
  headless:test,args:['--use-gl=angle','--use-angle=swiftshader','--enable-unsafe-swiftshader','--disable-background-networking']
})
try{
  const page=await browser.newPage({offline:true,serviceWorkers:'block',reducedMotion:'reduce'})
  const requests=[]
  await page.route('**/*',r=>{requests.push(r.request().url());return r.abort()})
  await page.setContent(html)
  await page.evaluate(async()=>{await window.cardReady})
  const poll=await connect(page,test?process.argv[3]:undefined)
  if(test){
    assert.equal(await poll(),true)
    assert.equal(await poll(),false)
    const caption=await page.locator('#caption').innerText()
    assert.match(caption,/POSEIDON \/ LIVE \/ CPU\n! Failed/)
    assert.doesNotMatch(caption,/\.png|\.jpg|[a-f0-9]{32}/)
    if(textOnly){
      assert.equal(await page.locator('canvas').count(),0)
      assert.equal(await page.getByRole('status').filter({hasText:'POSEIDON'}).count(),1)
    }
    assert.deepEqual(requests,[])
    console.log('PASS City / real local failed batch / repeated event suppressed / no filenames or requests')
  }else{
    if(!textOnly)await page.locator('nav').evaluate(node=>{node.hidden=true;node.style.display='none'})
    await page.locator('output').evaluate(node=>{node.value='Waiting for a Forge job'})
    while(!page.isClosed()){
      try{await poll()}catch{
        if(page.isClosed())break
        // The connection hides stale content and restores it only after verification.
      }
      await delay(500)
    }
  }
}finally{await browser.close()}
