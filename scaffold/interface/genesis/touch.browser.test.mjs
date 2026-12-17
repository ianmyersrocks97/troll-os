// HG_TOUCH_HTML can point to a standalone test build. No listener or persistent profile.
import {test,before,after} from 'node:test'
import assert from 'node:assert/strict'
import {pathToFileURL} from 'node:url'
import {join} from 'node:path'
import {cityRequire} from '../grid05a/build.mjs'

const file=process.env.HG_TOUCH_HTML?pathToFileURL(process.env.HG_TOUCH_HTML):new URL('HexGenieOS.html',import.meta.url)
const captures=process.env.HG_TOUCH_CAPTURES
let browser
before(async()=>{
  browser=await cityRequire('playwright').chromium.launch({channel:'chrome',
    args:['--disable-gpu','--disable-background-networking','--disable-extensions']})
})
after(()=>browser?.close())

async function forge(t,reducedMotion='reduce',touch=false){
  const page=await browser.newPage({viewport:touch?{width:390,height:844}:{width:1320,height:900},
    hasTouch:touch,isMobile:touch,offline:true,serviceWorkers:'block',reducedMotion})
  const errors=[]
  t.after(async()=>{
    assert.equal(page.url(),file.href)
    await page.context().close()
    assert.deepEqual(errors,[])
  })
  page.on('pageerror',err=>errors.push(err.message))
  page.on('console',message=>{if(message.type()==='error')errors.push(message.text().slice(0,140))})
  page.on('websocket',()=>errors.push('Unexpected WebSocket'))
  await page.context().route('**/*',route=>{
    const url=route.request().url()
    if(url===file.href||/^(data|blob):/.test(url))return route.continue()
    errors.push('Unexpected request')
    return route.abort()
  })
  page.setDefaultTimeout(7000)
  await page.goto(file.href)
  await page.waitForSelector('body[data-ready=true]')
  await page.evaluate(()=>document.fonts.ready)
  await page.fill('#command','forge')
  await page.press('#command','Enter')
  await page.getByLabel('Material',{exact:true}).waitFor()
  await settled(page)
  return page
}

const settled=page=>page.evaluate(()=>new Promise(resolve=>
  requestAnimationFrame(()=>requestAnimationFrame(()=>requestAnimationFrame(()=>resolve())))))
const choose=async(page,kind)=>{
  await page.getByLabel('Material',{exact:true}).selectOption(kind)
  await settled(page)
}
async function geometry(page){
  const r=await page.locator('#stage').boundingBox()
  const unit=Math.min(r.width*.385,r.height*.44)
  return {x:r.x+r.width/2,y:r.y+r.height/2,unit}
}

// Compare geometry of the actual glyph ink, independent of glyph hysteresis
// and device pixel ratio. No access to private solver or renderer state.
async function pixels(page,label){
  await settled(page)
  const canvas=page.locator('#stage canvas')
  const result=await canvas.evaluate(el=>{
    const w=el.width,h=el.height
    const data=el.getContext('2d').getImageData(0,0,w,h).data
    const unit=Math.min(w*.385,h*.44)
    const bins=Array(16*16).fill(0)
    let total=0,center=0,above=0,left=0,right=0
    for(let n=0;n<data.length;n+=4){
      if(data[n]+data[n+1]+data[n+2]<300)continue
      const x=(n/4%w-w*.5)/unit,y=(Math.floor(n/4/w)-h*.5)/unit
      const i=Math.floor(8+x*5),j=Math.floor(8+y*5)
      if(i>=0&&i<16&&j>=0&&j<16)bins[i+j*16]++
      total++
      if(Math.abs(x)<.2){
        center++
        if(y<-.3)above++
      }
      if(x<-.4)left++
      if(x>.4)right++
    }
    return {total,center,above,left,right,bins}
  })
  if(label&&captures)await canvas.screenshot({path:join(captures,label+'.png')})
  assert.ok(result.total>80,'Visible glyph ink in '+label)
  return result
}
function difference(a,b){
  return a.bins.reduce((sum,n,i)=>sum+Math.abs(n-b.bins[i]),0)/Math.max(a.total,b.total)
}

test('Forge lets all six materials respond to press, drag and release with reduced motion',async t=>{
  const p=await forge(t)
  const {x,y,unit}=await geometry(p)
  const results=[]
  for(const kind of ['jelly','water','paper','cloth','fire','crystal']){
    await choose(p,kind)
    const idle=await pixels(p,kind+'-idle')
    await p.mouse.move(x,y-.4*unit)
    await p.mouse.down()
    const press=await pixels(p,kind+'-press')
    await p.mouse.move(x+unit*.88,y-.82*unit,{steps:4})
    const drag=await pixels(p,kind+'-drag')
    const still=await pixels(p)
    await p.mouse.up()
    const rest=await pixels(p)
    const change=[difference(idle,press),difference(press,drag),difference(idle,rest)]
    results.push(kind+' '+change.map(n=>n.toFixed(3)).join('/'))
    assert.ok(change[0]>.045,kind+' shows the press')
    assert.ok(change[1]>.09,kind+' follows the drag')
    assert.ok(change[2]<change[0],kind+' returns toward rest')
    assert.deepEqual(still,drag,kind+' holds a static reduced pose')
    if(kind==='jelly')assert.ok(press.above<idle.above*.6)
  }
  t.diagnostic('Ink changes at press/drag/release '+results.join(' · '))
})

test('Shift drag produces two joined lobes and clears cleanly',async t=>{
  const p=await forge(t)
  await choose(p,'jelly')
  const {x,y,unit}=await geometry(p)
  const idle=await pixels(p)
  await p.keyboard.down('Shift')
  await p.mouse.move(x-unit*.49,y)
  await p.mouse.down()
  await p.mouse.move(x+unit*.64,y,{steps:4})
  const split=await pixels(p,'jelly-shift-split')
  await p.mouse.up()
  await p.keyboard.up('Shift')
  const rest=await pixels(p)
  assert.ok(split.left>split.total*.2&&split.right>split.total*.2)
  assert.ok(split.center>0&&split.center<idle.center*.42)
  assert.ok(difference(idle,rest)<.1)
  assert.equal(await p.getAttribute('#heart','aria-expanded'),'false')
})

test('Two real touch contacts split the compact Forge without launching a menu',async t=>{
  const p=await forge(t,'reduce',true)
  await choose(p,'jelly')
  const {x,y,unit}=await geometry(p)
  const initial=await pixels(p)
  const session=await p.context().newCDPSession(p)
  const dispatch=(type,distance)=>session.send('Input.dispatchTouchEvent',{type,touchPoints:
    distance?[-1,1].map((sign,i)=>({x:x+sign*unit*distance,y,id:i+1})):[]})
  await dispatch('touchStart',.11)
  await dispatch('touchMove',.32)
  await dispatch('touchMove',.72)
  const split=await pixels(p,'jelly-touch-split')
  await dispatch('touchEnd',0)
  await session.detach()
  const after=await pixels(p)
  assert.ok(split.center<initial.center*.68)
  assert.ok(split.left>0&&split.right>0)
  assert.ok(difference(initial,after)<.24)
  assert.equal(await p.getAttribute('#heart','aria-expanded'),'false')
})

test('Full-motion release continues and keeps the Forge open',async t=>{
  const p=await forge(t,'no-preference')
  const {x,y,unit}=await geometry(p)
  await choose(p,'water')
  const start=await p.evaluate(()=>genieStats.draws)
  await p.waitForFunction(frame=>genieStats.draws>=frame+14,start)
  await p.mouse.move(x,y-.22*unit)
  await p.mouse.down()
  await p.mouse.move(x+unit*.85,y-.62*unit,{steps:5})
  await p.mouse.up()
  const released=await pixels(p,'water-wake')
  const draws=await p.evaluate(()=>genieStats.draws)
  await p.waitForFunction(frame=>genieStats.draws>=frame+9,draws)
  const later=await pixels(p,'water-settle')
  assert.ok(difference(released,later)>.12)
  assert.equal(await p.getAttribute('#heart','aria-expanded'),'false')
  assert.equal(await p.getByLabel('Material',{exact:true}).inputValue(),'water')
})
test('Phone Forge keeps a usable preview while drawing and editing the shelf',async t=>{
  const p=await forge(t,'reduce',true)
  const heart=p.locator('#heart')
  const open=p.locator('.forge-studio summary').first()
  const check=async()=>{
    const r=await heart.boundingBox()
    assert.ok(r.width>=148&&r.height>=148,'large two-touch surface')
    assert.ok(r.y>=0&&r.y+r.height<=270)
    assert.ok(await heart.evaluate(el=>{
      const box=el.getBoundingClientRect()
      return document.elementFromPoint(box.left+box.width/2,box.top+box.height/2)===el
    }))
  }
  await check()
  await open.click()
  await p.locator('.fs-workshop').evaluate(el=>el.scrollIntoView({block:'start'}))
  await settled(p)
  await check()
  await p.getByRole('button',{name:'Save shape',exact:true}).click()
  await check()
  for(const width of [320,390,600]){
    await p.setViewportSize({width,height:740})
    await settled(p)
    await check()
    assert.ok(await p.evaluate(()=>document.documentElement.scrollWidth<=innerWidth))
  }
})
test('Scroll mode swipes across the phone drawing without marking it, then Draw works again',async t=>{
  const p=await forge(t,'reduce',true)
  await p.locator('.forge-studio summary').tap()
  const grid=p.locator('.fs-grid')
  const count=p.locator('.fs-count')
  const tool=name=>p.locator('.fs-tools').getByRole('button',{name,exact:true})
  await tool('Scroll').tap()
  await grid.evaluate(el=>el.scrollIntoView({block:'center'}))
  await settled(p)
  assert.equal(await grid.getAttribute('aria-readonly'),'true')
  const before=await count.textContent()
  assert.equal(before,'62 cells')
  const r=await grid.boundingBox()
  const cdp=await p.context().newCDPSession(p)
  const x=r.x+r.width*.46,y=r.y+r.height*.77
  const touch=(type,offset=0)=>cdp.send('Input.dispatchTouchEvent',{type,
    touchPoints:type==='touchEnd'?[]:[{x,y:y-offset,radiusX:3,radiusY:3,id:1}]})
  await touch('touchStart')
  for(let i=1;i<=6;i++)await touch('touchMove',i*22)
  await touch('touchEnd')
  await p.waitForFunction(y=>document.querySelector('.fs-grid').getBoundingClientRect().top<y-45,r.y)
  assert.equal(await count.textContent(),before)
  await tool('Draw').tap()
  assert.equal(await grid.getAttribute('aria-readonly'),'false')
  await grid.evaluate(el=>el.scrollIntoView({block:'center'}))
  await settled(p)
  await grid.locator('button').first().tap()
  assert.equal(await count.textContent(),'63 cells')
})
