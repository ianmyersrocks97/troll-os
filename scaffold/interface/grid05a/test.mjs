import {writeFileSync} from 'node:fs'
import assert from 'node:assert/strict'
import {six,matchShape} from '../shape.mts'
import {buildCard,cityRequire,pinned} from './build.mjs'
const html=await buildCard()
const browser=await cityRequire('playwright').chromium.launch({
  headless:!process.argv.includes('--demo'),args:['--use-gl=angle','--use-angle=swiftshader','--enable-unsafe-swiftshader','--disable-background-networking']
})
try {
  const page=await browser.newPage({offline:true,serviceWorkers:'block'})
  const errors=[]
  page.on('pageerror',e=>errors.push(e.message))
  page.on('console',m=>{if(m.type()==='error')errors.push(m.text())})
  await page.route('**/*',route=>{errors.push(route.request().url());return route.abort()})
  await page.setContent(html)
  const atlas=JSON.parse(pinned('src/renderer/atlas.json'))
  const ink=await page.evaluate(async data=>{
    const image=new Image()
    image.src='data:image/png;base64,'+data
    await image.decode()
    const canvas=document.createElement('canvas')
    canvas.width=image.width;canvas.height=image.height
    const ctx=canvas.getContext('2d')
    ctx.drawImage(image,0,0)
    return Array.from(ctx.getImageData(0,0,image.width,image.height).data.filter((_,i)=>i%4===0))
  },pinned('src/renderer/atlas.png').toString('base64'))
  const coverage=[...atlas.rampCoverage,...atlas.edgeCoverage,...atlas.literalCoverage]
  const {cellW,cellH,gutter,cols,width}=atlas
  const w=cellW-2*gutter,h=cellH-2*gutter
  const table=coverage.map((mean,id)=>{
    const start=(Math.floor(id/cols)*cellH+gutter)*width+id%cols*cellW+gutter
    const shape=six(w,h,Array.from({length:w*h},(_,i)=>ink[start+Math.floor(i/w)*width+i%w]/255))
    assert.ok(Math.abs(shape.reduce((a,b)=>a+b)/6-mean)<0.000051,'atlas coverage '+id)
    return shape
  })
  assert.equal(table.length,110)
  const edges=[11,12,13,14]
  for(const id of edges)assert.equal(matchShape(table[id],table,edges,0),id)
  console.log('PASS 110 City shapes | measured ink matches pinned coverage | four edge directions')
  const results=await page.evaluate(async()=>{
    const {driver,renderer,grid,layout,gl,box,show,draw}=await window.cardReady
    const {cols,rows,cw,ch}=layout
    const check=(ok,message)=>{if(!ok)throw Error(message)}
    const index=(x,y)=>(rows-1-y)*cols+x
    const glyphs=()=>renderer.readGlyphIds()
    const read=(x,y)=>{
      const value=new Uint8Array(4)
      gl.readPixels(x*cw+1,(rows-1-y)*ch+1,1,1,gl.RGBA,gl.UNSIGNED_BYTE,value)
      return [...value]
    }
    const frame=()=> {
      const data=new Uint8Array(gl.drawingBufferWidth*gl.drawingBufferHeight*4)
      gl.readPixels(0,0,gl.drawingBufferWidth,gl.drawingBufferHeight,gl.RGBA,gl.UNSIGNED_BYTE,data)
      return data
    }
    const checkCard=()=>{
      const ids=glyphs()
      for(let y=box.y;y<box.y+box.h;y++)for(let x=box.x;x<box.x+box.w;x++)
        check(ids[index(x,y)]===grid.cells[y*cols+x].id,'card glyph at '+x+','+y)
      return ids
    }
    const on=checkCard()
    check(on[index(5,4)]===55,'H at top left')
    // Reset City temporal hysteresis before each A/B measurement.
    const reset=()=>renderer.setCapture({width:layout.width,height:layout.height})
    reset()
    show(false)
    const cleared=glyphs()
    reset()
    renderer.setInterface(null)
    draw()
    const bare=glyphs()
    check(bare.every((v,i)=>v===cleared[i]),'clear must restore underlying scene')
    check(on.some((v,i)=>v!==bare[i]),'card missing')
    reset()
    renderer.setInterface(grid)
    show(true)
    const initial=checkCard()
    check(initial.every((v,i)=>v===bare[i]||grid.occupied[(rows-1-Math.floor(i/cols))*cols+i%cols]),'outside card changed')
    const calls=[]
    const sub=gl.texSubImage2D.bind(gl)
    gl.texSubImage2D=(...a)=>{if(a[4]===cols&&a[5]===1)calls.push(a.slice(2,6));return sub(...a)}
    draw()
    check(!calls.length,'clean upload')
    grid.text(5,5,' ~',{fg:8,bg:2})
    renderer.setQuality({bloom:false})
    draw()
    check(glyphs()[index(5,5)]===15&&glyphs()[index(6,5)]===109,'space and tilde endpoints')
    check(JSON.stringify(read(5,5))==='[87,52,119,255]','literal space background '+read(5,5))
    check(calls.length===2&&calls.every(c=>c[1]===5),'missing dirty row '+JSON.stringify(calls))
    const dirtyUploads=calls.slice()
    const dark=frame()
    renderer.setQuality({bloom:true})
    draw()
    const glow=frame()
    check(glow.some((v,i)=>v>dark[i]),'glow lost')
    const before=glyphs()
    draw(1.75)
    const after=checkCard()
    check(after.some((v,i)=>v!==before[i]),'scene did not move')
    const alphabet=Array.from({length:95},(_,i)=>String.fromCharCode(i+32)).join('')
    grid.text(0,rows-2,alphabet)
    draw()
    const ids=glyphs()
    for(let i=0;i<95;i++)check(ids[index(i,rows-2)]===15+i,'literal '+i)
    grid.clear({x:0,y:rows-2,w:95,h:1})
    renderer.setCapture({width:480,height:270})
    draw()
    reset()
    draw()
    checkCard()
    check(gl.getError()===gl.NO_ERROR,'WebGL error')
    return {driver,cols,rows,dirtyUploads,cardCells:box.w*box.h}
  })
  await page.getByRole('button',{name:'Toggle card'}).click()
  assert.match(await page.locator('output').innerText(),/city only/)
  await page.getByRole('button',{name:'Toggle card'}).click()
  assert.match(await page.locator('output').innerText(),/card visible/)
  if(process.argv.includes('--capture')) {
    const png=await page.evaluate(async()=>{
      const {gl,draw}=await window.cardReady
      draw()
      return gl.canvas.toDataURL('image/png').split(',')[1]
    })
    writeFileSync(new URL('./CityGrid.png',import.meta.url),Buffer.from(png,'base64'),{flag:'wx'})
  }
  const toggle=page.locator('#recording'), back=page.locator('#back'), next=page.locator('#next')
  const caption=page.locator('#caption')
  const expected=['Controller refused inference. No job created.','Insufficient memory headroom','Injected disk full','Active HTML rejected','S05 unavailable']
  const checkFrame=async i=>{
    const text=await caption.innerText()
    assert.ok(text.includes(expected[i]),text)
    assert.match(text,/Session 15 .*verified receipts .*redacted .*effects off/)
    assert.doesNotMatch(text,/trial-|wo-|AMBER|ValueError|workflow|[A-Za-z]:\\|@/)
    assert.equal(await back.isDisabled(),i===0)
    assert.equal(await next.isDisabled(),i===4)
    const row=await page.evaluate(async()=>{
      const {renderer,grid}=await window.cardReady
      const ids=renderer.readGlyphIds()
      return Array.from(ids.slice((grid.rows-8)*grid.cols,(grid.rows-7)*grid.cols),id=>String.fromCharCode(id+17)).join('')
    })
    assert.ok(row.includes(expected[i]),row)
  }
  await toggle.click()
  await checkFrame(0)
  if(process.argv.includes('--replay-capture')){
    await page.setViewportSize({width:960,height:840})
    const screenshot=await page.screenshot({fullPage:true})
    writeFileSync(new URL('./Session15.png',import.meta.url),screenshot,{flag:'wx'})
  }
  for(let i=1;i<5;i++){await next.click();await checkFrame(i)}
  await page.locator('#step').click()
  await checkFrame(4)
  for(let i=3;i>=0;i--){await back.click();await checkFrame(i)}
  await toggle.click()
  assert.equal(await caption.innerText(),'')
  assert.match(await page.locator('output').innerText(),/card visible/)
  assert.equal(await page.evaluate(async()=>{
    const {renderer,grid}=await window.cardReady
    const ids=renderer.readGlyphIds()
    return grid.occupied.reduce((sum,x)=>sum+x,0)===259 && ids[(grid.rows-5)*grid.cols+5]===55
  }),true)
  console.log('PASS redacted Session 15 captions + glyph readback | forward, back, scene step, restore')
  const guide=page.locator('#guide'), cancel=page.locator('#cancel'), advance=page.locator('#advance')
  const canvas=page.locator('canvas')
  const originalLabel=await canvas.getAttribute('aria-label')
  assert.equal(originalLabel,'Offline ASCII city with a test card')
  await guide.focus()
  await page.keyboard.press('Enter')
  await page.keyboard.press('Tab')
  await page.keyboard.press('Space')
  assert.match(await caption.innerText(),/Review result/)
  assert.match(await caption.innerText(),/Current step: Review result\nProgress 33%/)
  assert.doesNotMatch(await caption.innerText(),/[#>]/)
  await page.keyboard.press('Tab')
  await page.keyboard.press('Enter')
  assert.match(await caption.innerText(),/Cancelled/)
  assert.equal(await cancel.isDisabled(),true)
  assert.equal(await advance.isDisabled(),true)
  assert.equal(await guide.evaluate(el=>el===document.activeElement),true)
  await guide.click()
  assert.equal(await caption.innerText(),'')
  assert.equal(await canvas.getAttribute('aria-label'),originalLabel)
  await page.keyboard.press('Enter')
  await page.keyboard.press('Tab')
  for(let i=0;i<3;i++) await page.keyboard.press('Space')
  assert.match(await caption.innerText(),/Complete\nNo active marker\nProgress 100%/)
  assert.equal(await guide.evaluate(el=>el===document.activeElement),true)
  await page.keyboard.press('Escape')
  assert.match(await caption.innerText(),/Complete/)
  await page.keyboard.press('Enter')
  await page.keyboard.press('Enter')
  await page.keyboard.press('Tab')
  await page.keyboard.press('Escape')
  assert.match(await caption.innerText(),/\nCancelled\n/)
  assert.equal(await guide.evaluate(el=>el===document.activeElement),true)
  await page.keyboard.press('Enter')
  assert.equal(await canvas.getAttribute('aria-label'),originalLabel)
  await toggle.click()
  await page.keyboard.press('Escape')
  await checkFrame(0)
  assert.equal(await guide.isDisabled(),true)
  await toggle.click()
  console.log('PASS Guide keyboard, caption, cancellation and restore')
  assert.deepEqual(errors,[])
  console.log('PASS WO-05a software WebGL2',JSON.stringify(results))
  if(process.argv.includes('--demo')) await page.waitForEvent('close',{timeout:0})
} finally {await browser.close()}
