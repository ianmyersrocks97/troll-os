import {buildCard,cityRequire} from './build.mjs'
import {writeFileSync} from 'node:fs'
import assert from 'node:assert/strict'

// Bake only the empty street. All receipt text stays in the desk projection.
const html=await buildCard()
const browser=await cityRequire('playwright').chromium.launch({args:[
  '--use-gl=angle','--use-angle=swiftshader','--enable-unsafe-swiftshader','--disable-background-networking'
]})
try {
  const page=await browser.newPage({offline:true,serviceWorkers:'block'})
  await page.setContent(html)
  const scenes=await page.evaluate(async()=>{
    const {show,draw,grid,gl}=await window.cardReady
    show(false)
    if(grid.occupied.some(Boolean))throw Error('Unexpected overlay')
    return [0,1,2].map(t=>{
      draw(t)
      return gl.canvas.toDataURL('image/webp',0.95).split(',')[1]
    })
  })
  assert.equal(new Set(scenes).size,3)
  scenes.forEach((image,i)=>writeFileSync(new URL('street-'+i+'.webp',import.meta.url),Buffer.from(image,'base64'),{flag:'wx'}))
} finally {await browser.close()}
