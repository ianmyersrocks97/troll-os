import assert from 'node:assert/strict'
import {createHash} from 'node:crypto'
import {buildCard,cityRequire} from './build.mjs'

const html=await buildCard()
const browser=await cityRequire('playwright').chromium.launch({
  headless:true,args:['--use-gl=angle','--use-angle=swiftshader','--enable-unsafe-swiftshader','--disable-background-networking']
})
let reference
try {
  for(const scale of [1,2]){
    const page=await browser.newPage({viewport:{width:960,height:840},deviceScaleFactor:scale,
      offline:true,serviceWorkers:'block',reducedMotion:'reduce'})
    const errors=[]
    page.on('pageerror',e=>errors.push(e.message))
    await page.route('**/*',route=>{errors.push('unexpected request');return route.abort()})
    await page.setContent(html)
    await page.evaluate(()=>window.cardReady.then(()=>true))
    await page.locator('#guide').click()
    await page.locator('#advance').click()
    const shot=await page.screenshot()
    assert.equal(shot.readUInt32BE(16),960*scale)
    assert.equal(shot.readUInt32BE(20),840*scale)
    const result=await page.evaluate(async()=>{
      const {grid,renderer,draw,gl,box}=await window.cardReady
      const glyphs=renderer.readGlyphIds(),card=[]
      for(let y=box.y;y<box.y+box.h;y++)for(let x=box.x;x<box.x+box.w;x++)
        card.push(glyphs[(grid.rows-1-y)*grid.cols+x])
      const samples=[]
      for(let i=0;i<30;i++){
        const t=performance.now()
        draw()
        gl.finish()
        samples.push(performance.now()-t)
      }
      return {card,samples:samples.sort((a,b)=>a-b),caption:document.querySelector('#caption').innerText,
        overflow:document.documentElement.scrollWidth>innerWidth}
    })
    assert.equal(result.overflow,false)
    assert.match(result.caption,/Review result/)
    if(reference){
      assert.deepEqual(result.card,reference.card)
      assert.equal(result.caption,reference.caption)
    }
    reference=result
    assert.deepEqual(errors,[])
    console.log(JSON.stringify({evidence:'synthetic SwiftShader',scale,
      pngSha256:createHash('sha256').update(shot).digest('hex'),
      drawFinishMs:{n:30,p50:result.samples[14],p95:result.samples[28]}}))
    await page.close()
  }
} finally {await browser.close()}
