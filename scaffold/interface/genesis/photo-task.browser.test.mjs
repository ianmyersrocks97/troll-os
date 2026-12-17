// Stage 1B gate in the built page, offline, no model anywhere. Run after build.mjs:
//   node --test photo-task.browser.test.mjs
// Software Chrome (GPU off). Not a phone result: no phone is attached.
// Photos are the real fixture bytes in fixtures/photos.
import {after,before,test} from 'node:test'
import assert from 'node:assert/strict'
import {readFileSync} from 'node:fs'
import {createHash} from 'node:crypto'
import {cityRequire} from '../grid05a/build.mjs'
import {inspect} from './photo-ops.mjs'

const html=new URL('HexGenieOS.html',import.meta.url)
const fx=name=>new URL('fixtures/photos/'+name,import.meta.url).pathname.replace(/^\/([A-Za-z]:)/,'$1')
const bytesOf=name=>readFileSync(fx(name))
const sha=b=>createHash('sha256').update(b).digest('hex')
const desktop={width:1180,height:820},phone={width:390,height:844}
let browser
before(async()=>{browser=await cityRequire('playwright').chromium.launch({channel:'chrome',
  args:['--disable-gpu','--disable-background-networking','--disable-extensions']})})
after(()=>browser?.close())

async function context(t,{viewport=desktop,motion='no-preference'}={}){
  const touch=viewport.width<600
  const ctx=await browser.newContext({offline:true,serviceWorkers:'block',viewport,reducedMotion:motion,hasTouch:touch,isMobile:touch,acceptDownloads:true})
  const errors=[]
  t.after(async()=>{await ctx.close();assert.deepEqual(errors,[],'No page errors and no outbound requests')})
  await ctx.route('**/*',r=>{
    const url=r.request().url()
    if(url.startsWith(html.href)||/^(blob:|data:)/.test(url))return r.continue()
    errors.push('Unexpected request '+url.slice(0,60));return r.abort()
  })
  ctx.errors=errors
  // Fault injection: window.__slowDecode (ms) delays every decode, to catch a
  // batch or a preview in the middle; a list delays each decode in turn.
  // window.__quota makes IndexedDB writes to the blobs store fail as a full
  // disk would: 'throw' at the put call, 'abort' when the transaction ends.
  await ctx.addInitScript(()=>{
    const real=window.createImageBitmap
    window.createImageBitmap=async(...a)=>{const d=Array.isArray(window.__slowDecode)?window.__slowDecode.shift():window.__slowDecode;if(d)await new Promise(r=>setTimeout(r,d));return real(...a)}
    const put=IDBObjectStore.prototype.put
    IDBObjectStore.prototype.put=function(v,k){
      if(window.__quota&&this.name==='blobs'){
        if(window.__quota==='throw')throw new DOMException('Quota exceeded','QuotaExceededError')
        const t=this.transaction;setTimeout(()=>{try{t.abort()}catch{}},0)
      }
      return put.call(this,v,k)
    }
  })
  return ctx
}
async function open(ctx,page='photo'){
  const p=await ctx.newPage()
  p.setDefaultTimeout(15000)
  p.on('pageerror',e=>ctx.errors.push(e.message))
  p.on('console',m=>{if(m.type()==='error')ctx.errors.push(m.text().slice(0,180))})
  p.on('websocket',()=>ctx.errors.push('Unexpected WebSocket'))
  await p.goto(html.href)
  await p.waitForSelector('body[data-ready="true"]')
  if(page){await p.fill('#command',page);await p.press('#command','Enter');await p.locator('#title').filter({hasText:page==='photo'?'Photo tool':'Local control'}).waitFor()}
  return p
}
const stats=p=>p.evaluate(()=>geniePhoto)
const frames=(p,n=3)=>p.evaluate(n=>new Promise(r=>{const step=k=>k?requestAnimationFrame(()=>step(k-1)):r();step(n)}),n)
async function choose(p,name){
  await p.locator('input[type=file][aria-label="Choose a photo"]').setInputFiles(fx(name))
  await p.waitForFunction(()=>geniePhoto.working&&geniePhoto.transient.previewTimer===false)
  await frames(p)
}
const setSize=async(p,n)=>{await p.getByLabel('Size',{exact:true}).fill(String(n));await p.getByLabel('Size',{exact:true}).press('Enter');await p.getByLabel('Size',{exact:true}).blur()
  await p.waitForFunction(n=>geniePhoto.working?.width===n||geniePhoto.working?.height===n,n)}
async function exportBytes(p){
  const dl=p.waitForEvent('download')
  await p.getByRole('button',{name:'Export',exact:true}).click()
  const d=await dl
  return {name:d.suggestedFilename(),bytes:readFileSync(await d.path())}
}
// waitForFunction treats a returned promise as true at once: poll async checks here.
async function until(p,fn,arg,ms=15000){
  const end=Date.now()+ms
  while(!(await p.evaluate(fn,arg))){if(Date.now()>end)throw Error('until: timed out');await new Promise(r=>setTimeout(r,50))}
}
const recordsOf=p=>p.evaluate(()=>geniePhotoApi.records())
// Upright pixels: the red quadrant of each fixture, after decoding the export in the page.
const redAt=(p,bytes)=>p.evaluate(async arr=>{
  const bm=await createImageBitmap(new Blob([new Uint8Array(arr)]))
  const c=new OffscreenCanvas(bm.width,bm.height),x=c.getContext('2d');x.drawImage(bm,0,0)
  const q=(fx,fy)=>{const d=x.getImageData(Math.floor(bm.width*fx),Math.floor(bm.height*fy),1,1).data;return d[0]>150&&d[1]<90&&d[2]<90}
  return {w:bm.width,h:bm.height,tl:q(.2,.2),tr:q(.8,.2),bl:q(.2,.8),br:q(.8,.8)}
},[...bytes])
// Bytes of the ICC profile segment in a JPEG (0 if none).
const iccBytes=b=>{const at=b.indexOf(Buffer.from('ICC_PROFILE\0'));return at<0?0:b.readUInt16BE(at-2)}
const canvasHash=p=>p.locator('canvas.photo-view').evaluate(c=>{const d=c.getContext('2d').getImageData(0,0,c.width,c.height).data;let h=0;for(let i=0;i<d.length;i+=16)h=(h*31+d[i]+d[i+1]*7)|0;return h})

test('EXIF orientation on real JPEG bytes: 3, 6 and 8 come out upright; the export carries no EXIF or GPS',async t=>{
  const ctx=await context(t),p=await open(ctx)
  const expect={'orient1.jpg':[64,48,'tl'],'orient3.jpg':[64,48,'br'],'orient6.jpg':[48,64,'tr'],'orient8.jpg':[48,64,'bl']}
  for(const [name,[w,h,corner]] of Object.entries(expect)){
    await choose(p,name)
    const {bytes}=await exportBytes(p)
    const r=await redAt(p,bytes)
    assert.deepEqual([r.w,r.h],[w,h],name+' size')
    assert.equal(r[corner],true,name+': the red quadrant is at '+corner)
    assert.equal(['tl','tr','bl','br'].filter(k=>r[k]).length,1,name+': in one corner only')
    const out=inspect(new Uint8Array(bytes))
    assert.equal(out.orientation,1);assert.equal(out.gps,false)
    // Chrome's JPEG encoder writes its own small sRGB profile; nothing of the original's is carried.
    assert.deepEqual(out.metadata.filter(m=>m!=='ICC'),[],name+': no EXIF, XMP or comment in the export')
    assert.ok(iccBytes(bytes)<1024,'any colour profile is the encoder\'s own small sRGB one')
    assert.equal(bytes.includes(Buffer.from('FixtureMake')),false,'camera make is gone')
  }
  const note=await p.locator('#photoBefore').textContent()
  assert.match(note,/turned a quarter left, shown upright/);assert.match(note,/location \(GPS\)/)
})

test('Resize and export are exact: JPEG, PNG and WebP at the planned size; PNG text is not carried; the original stays byte-identical',async t=>{
  const ctx=await context(t),p=await open(ctx)
  await choose(p,'photo-1200x900.jpg')
  await setSize(p,500)
  let e=await exportBytes(p),i=inspect(new Uint8Array(e.bytes))
  assert.deepEqual([i.type,i.width,i.height,i.gps,i.metadata.filter(m=>m!=='ICC').length],['jpeg',500,375,false,0])
  assert.equal(e.name,'photo-1200x900-500x375.jpg')
  await p.getByLabel('Format').selectOption('png')
  await p.waitForFunction(()=>geniePhoto.working?.type==='image/png')
  e=await exportBytes(p);i=inspect(new Uint8Array(e.bytes))
  assert.deepEqual([i.type,i.width,i.height],['png',500,375])
  await p.getByLabel('Format').selectOption('webp')
  await p.waitForFunction(()=>geniePhoto.working?.type==='image/webp')
  await p.getByLabel('Fit').selectOption('width');await setSize(p,333)
  e=await exportBytes(p);i=inspect(new Uint8Array(e.bytes))
  assert.deepEqual([i.type,i.width,i.height],['webp',333,250])
  // Crop by numbers: a centre half, then 25% of it.
  await p.getByLabel('Fit').selectOption('percent')
  await setSize(p,50).catch(()=>{})
  for(const [k,v] of [['left',25],['top',25],['width',50],['height',50]])await p.getByLabel('Crop '+k+' (%)').fill(String(v))
  await p.getByRole('button',{name:'Apply crop'}).click()
  await p.waitForFunction(()=>geniePhoto.working?.width===300&&geniePhoto.working?.height===225)
  // The PNG fixture carries a text note with a place in it.
  await choose(p,'plain-300x200.png')
  await p.getByLabel('Format').selectOption('png')
  await p.waitForFunction(()=>geniePhoto.working?.type==='image/png')
  e=await exportBytes(p)
  assert.equal(e.bytes.includes(Buffer.from('private note')),false,'the PNG text chunk is not copied')
  assert.equal(inspect(new Uint8Array(e.bytes)).metadata.length,0)
  // The stored originals are the exact chosen bytes.
  const recs=await recordsOf(p)
  for(const r of recs)for(const f of r.inputs.files){
    const stored=await p.evaluate(k=>geniePhotoApi.blob(k).then(b=>b&&[...b]),'orig/'+r.id+'/'+f.id)
    const name=f.name
    assert.equal(sha(Buffer.from(stored)),sha(bytesOf(name)),name+' original untouched')
    assert.equal(f.sha256,sha(bytesOf(name)))
  }
})

test('Untrusted files: SVG named .jpg, HTML, a cut-off JPEG, a size bomb and a 41 MB file are refused with a reason and nothing is stored',async t=>{
  const ctx=await context(t),p=await open(ctx)
  const pick=p.locator('input[type=file][aria-label="Choose a photo"]')
  const png=Buffer.from(bytesOf('plain-300x200.png').subarray(0,33));png.writeUInt32BE(60000,16);png.writeUInt32BE(60000,20)
  const cases=[
    [{name:'cat.jpg',mimeType:'image/jpeg',buffer:Buffer.from('<svg xmlns="http://www.w3.org/2000/svg" onload="window.pwned=1"><script>window.pwned=1</script></svg>')},/SVG and web pages/],
    [{name:'page.png',mimeType:'image/png',buffer:Buffer.from('<!doctype html><script>window.pwned=1</script>')},/SVG and web pages/],
    [{name:'cut.jpg',mimeType:'image/jpeg',buffer:bytesOf('photo-1200x900.jpg').subarray(0,60)},/JPEG/],
    [{name:'bomb.png',mimeType:'image/png',buffer:png},/megapixels/],
    [{name:'huge.jpg',mimeType:'image/jpeg',buffer:Buffer.alloc(41*1024*1024,0xff)},/limit is 40\.0 MB/],
    [{name:'body.jpg',mimeType:'image/jpeg',buffer:Buffer.concat([bytesOf('orient1.jpg').subarray(0,600),Buffer.alloc(200)])},/decoded|JPEG/]
  ]
  for(const [file,why] of cases){
    await p.evaluate(()=>{document.getElementById('notice').textContent=''})
    await pick.setInputFiles(file)
    await p.waitForFunction(()=>document.getElementById('notice').textContent)
    assert.match(await p.locator('#notice').textContent(),why,file.name)
  }
  assert.equal(await p.evaluate(()=>window.pwned),undefined,'no script in a file ever ran')
  assert.equal((await stats(p)).original,null)
  assert.equal((await recordsOf(p)).filter(r=>r.inputs.files.length).length,0,'nothing stored')
})

test('Four modes on one task: switching halfway keeps the photo, the settings and the exports',async t=>{
  const ctx=await context(t),p=await open(ctx)
  await choose(p,'photo-1200x900.jpg')
  await setSize(p,640)
  await p.getByLabel('Format').selectOption('webp')
  await p.waitForFunction(()=>geniePhoto.working?.type==='image/webp')
  const mode=n=>p.locator('[aria-label=Mode] button',{hasText:n}).click()
  await mode('Do it')
  assert.match(await p.locator('#photoMode').textContent(),/long edge 640 px · WEBP 86%/)
  const dl=p.waitForEvent('download');await p.getByRole('button',{name:'Do it',exact:true}).last().click();const d=await dl
  assert.equal(d.suggestedFilename(),'photo-1200x900-640x480.webp')
  await mode('Teach me')
  assert.match(await p.locator('#photoMode').textContent(),/1200 × 900[\s\S]*640 ÷ 1200/)
  await p.getByLabel(/Your prediction/).fill('480');await p.getByRole('button',{name:'Check'}).click()
  assert.match(await p.locator('#teachAnswer').textContent(),/^Yes\. 900 × 0\.5333 = 480\.00, rounded to 480 px\./)
  await p.getByLabel(/Your prediction/).fill('481');await p.getByRole('button',{name:'Check'}).click()
  assert.match(await p.locator('#teachAnswer').textContent(),/^Not quite/)
  await mode('Make this reusable')
  assert.match(await p.locator('#toolPreview').textContent(),/1200 × 900 → 640 × 480/)
  await mode('Show me')
  assert.equal(await p.getByLabel('Size',{exact:true}).inputValue(),'640')
  assert.equal(await p.getByLabel('Format').inputValue(),'webp')
  await p.waitForFunction(()=>geniePhoto.task.mode==='show')
  const s=await stats(p)
  assert.deepEqual([s.task.mode,s.task.files,s.task.outputs,s.working.width],['show',1,1,640])
  const [r]=await recordsOf(p)
  assert.deepEqual(r.events.filter(e=>e.kind==='mode').map(e=>e.data.to),['do','teach','reuse','show'])
  assert.deepEqual(r.events.filter(e=>e.kind==='prediction').map(e=>e.data.right),[true,false])
  // Rapid switching: 40 clicks in a row, one frame apart at most.
  const names=['Do it','Show me','Teach me','Make this reusable']
  for(let i=0;i<40;i++)await mode(names[i%4])
  // The last mode shows at once; the task takes it when its write lands.
  assert.equal(await p.locator('[aria-label=Mode] [aria-pressed=true]').textContent(),'Make this reusable')
  await p.waitForFunction(()=>geniePhoto.task.mode==='reuse');await p.waitForFunction(()=>!geniePhoto.transient.previewTimer);await frames(p)
  const after=await stats(p)
  assert.equal(after.task.mode,'reuse');assert.equal(after.task.params.size,640)
  assert.deepEqual(after.transient,{rubbing:false,revealed:0,original:false,cursor:false,previewTimer:false,frame:false,asking:false,exporting:false})
})

test('Before and after under a rubbing finger: pointer, keys and a switch reveal the untouched original the same way',async t=>{
  const ctx=await context(t),p=await open(ctx)
  await choose(p,'photo-1200x900.jpg')
  await setSize(p,40) // a working copy coarse enough that the original looks different
  await frames(p) // the frame is redrawn to the new, smaller copy before it is measured
  await p.locator('canvas.photo-view').scrollIntoViewIfNeeded()
  const plain=await canvasHash(p)
  const c=await p.locator('canvas.photo-view').boundingBox(),{image}=(await stats(p)).viewer.layout
  const x=c.x+image.x+image.w*.5,y=c.y+image.y+image.h*.5
  await p.mouse.move(x,y);await p.mouse.down();await p.mouse.move(x+image.w*.2,y,{steps:6});await frames(p)
  let s=await stats(p)
  assert.equal(s.transient.rubbing,true);assert.ok(s.viewer.revealed>0,'the finger revealed cells')
  assert.notEqual(await canvasHash(p),plain,'the original shows under the finger')
  await p.mouse.up()
  assert.ok((await stats(p)).viewer.revealed>0,'the reveal stays after lifting')
  await p.getByRole('button',{name:'Clear rub'}).click();await frames(p)
  assert.equal(await canvasHash(p),plain,'clear brings back the working copy exactly')
  // Keys: focus the photo, Space reveals under the brush, arrows move it and rub.
  await p.locator('canvas.photo-view').focus()
  await p.keyboard.press('Space');await frames(p)
  s=await stats(p)
  assert.ok(s.viewer.revealed>0&&s.viewer.cursor,'Space reveals where the brush is');const one=s.viewer.revealed
  for(const k of ['ArrowRight','ArrowRight','ArrowDown'])await p.keyboard.press(k)
  await frames(p)
  s=await stats(p)
  assert.ok(s.viewer.revealed>one&&s.viewer.cursor);assert.notEqual(await canvasHash(p),plain)
  assert.match(await p.locator('#photoRub').textContent(),/Original showing in \d+ of \d+ cells/)
  // Tabbing away hides the brush and keeps the reveal, so the buttons below can be used.
  await p.keyboard.press('Tab');await frames(p)
  s=await stats(p)
  assert.equal(s.viewer.cursor,false)
  assert.ok(s.viewer.revealed>one,'the reveal stays after the photo loses focus')
  // A switch: one button, a stripe per press.
  await p.getByRole('button',{name:'Clear rub'}).click()
  await p.getByRole('button',{name:'Rub a stripe'}).click();await frames(p)
  s=await stats(p);assert.equal(s.viewer.revealed,s.viewer.cells/24)
  assert.notEqual(await canvasHash(p),plain)
  await p.getByRole('button',{name:'Show original'}).click();await frames(p)
  s=await stats(p)
  assert.equal(s.viewer.original,true);assert.equal(await p.getByRole('button',{name:'Show original'}).getAttribute('aria-pressed'),'true')
  // Clear rub is the reset: the pressed state follows it.
  await p.getByRole('button',{name:'Clear rub'}).click();await frames(p)
  assert.equal((await stats(p)).viewer.original,false)
  assert.equal(await p.getByRole('button',{name:'Show original'}).getAttribute('aria-pressed'),'false')
  assert.equal(await canvasHash(p),plain)
})

// The exit matrix: each start, each exit, then a stale input that must do nothing.
const STARTS={
  'pointer rub held':async p=>{await p.locator('canvas.photo-view').scrollIntoViewIfNeeded();const c=await p.locator('canvas.photo-view').boundingBox(),{image}=(await stats(p)).viewer.layout
    await p.mouse.move(c.x+image.x+image.w*.5,c.y+image.y+image.h*.5);await p.mouse.down();await p.mouse.move(c.x+image.x+image.w*.6,c.y+image.y+image.h*.5,{steps:3})},
  'keys rub':async p=>{await p.locator('canvas.photo-view').focus();await p.keyboard.press('ArrowLeft');await p.keyboard.press('ArrowUp')},
  'switch stripe':async p=>{await p.getByRole('button',{name:'Rub a stripe'}).click();await p.locator('canvas.photo-view').evaluate(c=>c.focus())},
  'show original':async p=>{await p.getByRole('button',{name:'Show original'}).click();await p.locator('canvas.photo-view').evaluate(c=>c.focus())},
  'preview pending':async p=>{await p.getByLabel('Size',{exact:true}).fill('77');await p.getByLabel('Size',{exact:true}).dispatchEvent('change')}
}
const EXITS={
  page:async p=>{await p.evaluate(()=>{document.getElementById('command').value='home';document.getElementById('prompt').requestSubmit()})},
  escape:async p=>{await p.evaluate(()=>document.dispatchEvent(new KeyboardEvent('keydown',{key:'Escape',bubbles:true})))},
  motion:async p=>{await p.emulateMedia({reducedMotion:'reduce'})},
  mode:async p=>{await p.evaluate(()=>[...document.querySelectorAll('[aria-label=Mode] button')].find(b=>b.textContent==='Teach me').click())},
  hidden:async p=>{await p.evaluate(()=>{Object.defineProperty(document,'hidden',{value:true,configurable:true});document.dispatchEvent(new Event('visibilitychange'))})},
  blur:async p=>{await p.evaluate(()=>document.getElementById('command').focus())},
  pointercancel:async p=>{await p.locator('canvas.photo-view').evaluate(c=>c.dispatchEvent(new PointerEvent('pointercancel',{pointerId:1,bubbles:true})))},
  resize:async p=>{const v=p.viewportSize();await p.setViewportSize({width:v.width-37,height:v.height})}
}
const REST={rubbing:false,revealed:0,original:false,cursor:false,previewTimer:false,frame:false,asking:false,exporting:false}
for(const [exitName,exit] of Object.entries(EXITS))test('Exit matrix: '+exitName+' brings every rub start to rest, and a stale move after it reveals nothing',async t=>{
  const ctx=await context(t)
  for(const [startName,start] of Object.entries(STARTS)){
    if(exitName==='pointercancel'&&startName!=='pointer rub held')continue
    // Blur is an exit for the rub; a size typed and then left still applies.
    if(exitName==='blur'&&startName==='preview pending')continue
    const p=await open(ctx)
    await choose(p,'photo-1200x900.jpg')
    await start(p);await frames(p,2)
    const before=await stats(p)
    if(startName==='preview pending')assert.equal(before.transient.previewTimer,true)
    else assert.notDeepEqual(before.transient,REST,startName+' started something')
    await exit(p);await frames(p,2)
    // An exit on Photo draws the working copy again from the current state.
    await p.waitForFunction(()=>!geniePhoto.transient.previewTimer&&!geniePhoto.transient.frame);await frames(p,2)
    let s=await stats(p)
    // Blur without a finger down hides the brush and keeps what was revealed (SF-1B-2).
    const want=exitName==='blur'&&startName!=='pointer rub held'?{...REST,revealed:before.transient.revealed,original:before.transient.original}:REST
    assert.deepEqual(s.transient,want,startName+' × '+exitName+': at rest after the exit')
    // The finger is still down: moving it now is input from before the exit.
    if(startName==='pointer rub held'){const c=await p.locator('canvas.photo-view').boundingBox().catch(()=>null);if(c)await p.mouse.move(c.x+c.width*.3,c.y+c.height*.5,{steps:4});await p.mouse.up()}
    await frames(p,3)
    s=await stats(p)
    assert.deepEqual(s.transient,want,startName+' × '+exitName+': still at rest after letting go')
    if(['page','escape'].includes(exitName))assert.equal(await p.locator('canvas.photo-view').count(),0,'no photo canvas on Home')
    if(startName==='preview pending'&&!['page','escape'].includes(exitName)){
      // A hidden tab draws nothing; on return it draws the current state.
      if(exitName==='hidden')await p.evaluate(()=>{Object.defineProperty(document,'hidden',{value:false,configurable:true});document.dispatchEvent(new Event('visibilitychange'))})
      await p.waitForFunction(()=>geniePhoto.working?.width===77)
      assert.equal((await stats(p)).viewer.layout.image.w>0,true)
    }
    await p.close()
  }
})

test('A preview being drawn when the page is left is dropped, never shown later or elsewhere',async t=>{
  const ctx=await context(t),p=await open(ctx)
  await choose(p,'photo-1200x900.jpg')
  await p.evaluate(()=>{window.__slowDecode=400})
  await p.getByLabel('Size',{exact:true}).fill('77');await p.getByLabel('Size',{exact:true}).dispatchEvent('change')
  // The timer is set, then fires: from then the render is in hand (SF-1B-1: waiting only for
  // "no timer" passed before the timer was even set, so the drop was never tested).
  await p.waitForFunction(()=>geniePhoto.transient.previewTimer===true)
  await p.waitForFunction(()=>geniePhoto.transient.previewTimer===false)
  assert.notEqual((await stats(p)).working.width,77,'the new copy is still being drawn')
  await p.evaluate(()=>document.dispatchEvent(new KeyboardEvent('keydown',{key:'Escape',bubbles:true})))
  await p.waitForTimeout(900)
  const s=await stats(p)
  assert.notEqual(s.working?.width,77,'the stale preview did not land');assert.equal(s.task.params.size,77,'the setting itself is kept')
  await p.evaluate(()=>{window.__slowDecode=0})
  await p.fill('#command','photo');await p.press('#command','Enter')
  await p.waitForFunction(()=>geniePhoto.working?.width===77)
})

test('Same frame: pointerdown and an exit before any animation frame leave nothing held',async t=>{
  const ctx=await context(t)
  for(const exit of ['escape','hidden','pointercancel','mode']){
    const q=await open(ctx);await choose(q,'photo-1200x900.jpg')
    await q.evaluate(exit=>{
      const c=document.querySelector('canvas.photo-view'),r=c.getBoundingClientRect()
      c.dispatchEvent(new PointerEvent('pointerdown',{pointerId:7,button:0,clientX:r.left+r.width/2,clientY:r.top+r.height/2,bubbles:true}))
      if(exit==='escape')document.dispatchEvent(new KeyboardEvent('keydown',{key:'Escape',bubbles:true}))
      if(exit==='hidden'){Object.defineProperty(document,'hidden',{value:true,configurable:true});document.dispatchEvent(new Event('visibilitychange'))}
      if(exit==='pointercancel')c.dispatchEvent(new PointerEvent('pointercancel',{pointerId:7,bubbles:true}))
      if(exit==='mode')[...document.querySelectorAll('[aria-label=Mode] button')].find(b=>b.textContent==='Do it').click()
      c.dispatchEvent(new PointerEvent('pointermove',{pointerId:7,clientX:r.left+r.width*.7,clientY:r.top+r.height/2,bubbles:true}))
    },exit)
    await frames(q,2);await q.waitForFunction(()=>!geniePhoto.transient.previewTimer&&!geniePhoto.transient.frame)
    assert.deepEqual((await stats(q)).transient,REST,exit)
    await q.close()
  }
})

test('Gate: a tool made from the task runs on six photos, pauses, survives a restart mid-photo and exports each photo once',async t=>{
  const ctx=await context(t)
  let p=await open(ctx)
  await choose(p,'photo-1200x900.jpg')
  await setSize(p,320)
  await p.locator('[aria-label=Mode] button',{hasText:'Make this reusable'}).click()
  await p.getByLabel('Tool name').fill('Web small '+'x'.repeat(200))
  await p.getByRole('button',{name:'Save tool'}).click()
  await p.locator('.photo-tool b').first().waitFor()
  assert.equal((await p.locator('.photo-tool b').first().textContent()).length,60,'the tool name is capped')
  assert.equal(await p.locator('.photo-tool canvas.photo-cover').count(),1,'the cover is shown, in a glyph frame')
  const six=['photo-1200x900.jpg','orient1.jpg','orient6.jpg','plain-300x200.png','plain-320x240.webp','orient8.jpg']
  await p.locator('.photo-tool input[type=file][multiple]:not([webkitdirectory])').first().setInputFiles(six.map(fx))
  await p.getByRole('heading',{name:'Preview of effects'}).waitFor()
  const lines=await p.locator('.photo-lines').textContent()
  assert.match(lines,/photo-1200x900\.jpg · 1200 × 900 → 320 × 240 · location removed/)
  assert.match(lines,/orient6\.jpg · 48 × 64 → 48 × 64 \(kept: no enlarging\)/)
  // Pause after the first photo: each decode takes 250 ms here, so Pause lands mid-photo.
  await p.evaluate(()=>{window.__slowDecode=250})
  await p.getByRole('button',{name:'Start batch (6)'}).click()
  await p.locator('.photo-batch button',{hasText:'Pause'}).click()
  await p.waitForFunction(()=>geniePhoto.running===null)
  let [run]=(await recordsOf(p)).filter(r=>r.kind==='batch')
  const pausedAt=run.run.items.filter(i=>i.status==='done').length
  assert.ok(pausedAt>=1&&pausedAt<6,'paused part way: '+pausedAt)
  assert.ok(run.events.some(e=>e.kind==='batch-pause'))
  // Resume, then close the page as soon as one more photo lands: a restart mid-batch.
  await p.locator('.photo-batch button',{hasText:'Resume'}).click()
  // Close while a photo is in hand: the next one is mid-decode when the page goes.
  await until(p,n=>geniePhotoApi.records().then(rs=>rs.find(r=>r.kind==='batch').run.items.filter(i=>i.status==='done').length>n),pausedAt)
  await p.close()
  p=await open(ctx,'')
  assert.match(await p.locator('#response').textContent(),/unfinished batch is waiting/)
  await p.fill('#command','photo');await p.press('#command','Enter')
  await p.locator('.photo-batch button',{hasText:'Resume'}).click()
  await until(p,()=>geniePhotoApi.records().then(rs=>rs.find(r=>r.kind==='batch').run.state==='done'))
  ;[run]=(await recordsOf(p)).filter(r=>r.kind==='batch')
  assert.deepEqual(run.run.items.map(i=>i.status),Array(6).fill('done'))
  assert.equal(run.outputs.length,6,'six outputs, none twice')
  const exported=run.events.filter(e=>e.kind==='exported').map(e=>e.data.item)
  assert.equal(new Set(exported).size,6);assert.equal(exported.length,6)
  // One download with every result once.
  const dl=p.waitForEvent('download');await p.locator('.photo-batch button',{hasText:'Download results (6)'}).click();const d=await dl
  const z=readFileSync(await d.path()),names=[]
  for(let i=z.length-22,at=z.readUInt32LE(i+16),n=z.readUInt16LE(i+10);n--;){const l=z.readUInt16LE(at+28);names.push(z.subarray(at+46,at+46+l).toString());at+=46+l}
  assert.equal(names.length,6);assert.equal(new Set(names).size,6)
  assert.ok(names.includes('photo-1200x900-320x240.jpg'),names.join())
  // The batch progress was real numbers on the Genie meter, not mock.
  assert.doesNotMatch(await p.locator('#meter').textContent(),/mock/)
})

test('Local control: device, model, network and sensors are stated; revoke removes stored photos; a version restores; delete removes the task',async t=>{
  const ctx=await context(t),p=await open(ctx)
  await choose(p,'photo-1200x900.jpg')
  await setSize(p,800);await exportBytes(p)
  await setSize(p,300);await exportBytes(p)
  await p.fill('#command','control');await p.press('#command','Enter')
  await p.locator('details.photo-task').first().waitFor()
  const text=await p.locator('#content').textContent()
  for(const s of ['IndexedDB database “hexgenie-tasks”','No language model is loaded or called','allows no connection','no camera, microphone or motion sensor'])assert.ok(text.includes(s),s)
  await p.locator('details.photo-task summary').first().click()
  assert.match(await p.locator('details.photo-task').first().textContent(),/photo-1200x900\.jpg \(1200 × 900, 32 KB, copy kept here\)/)
  // Restore version 1 (800 px): the photo page comes back with it.
  await p.locator('details.photo-versions summary').first().click()
  await p.getByRole('button',{name:/Restore version 1 /}).click()
  await p.waitForFunction(()=>geniePhoto.working?.width===800)
  assert.equal((await stats(p)).task.params.size,800)
  await p.fill('#command','control');await p.press('#command','Enter')
  await p.locator('details.photo-task summary').first().click()
  await p.getByRole('button',{name:'Remove stored photos'}).click()
  await p.locator('.photo-confirm').getByRole('button',{name:'Remove stored photos'}).click()
  await p.waitForFunction(()=>document.getElementById('notice').textContent.startsWith('Removed'))
  let [r]=await recordsOf(p)
  assert.equal(await p.evaluate(k=>geniePhotoApi.blob(k),'orig/'+r.id+'/'+r.inputs.files[0].id),null,'the stored copy is gone')
  assert.ok(r.authorized.filter(a=>a.action==='store-copy').every(a=>a.revoked))
  assert.ok(r.events.some(e=>e.kind==='revoked'))
  await p.fill('#command','photo');await p.press('#command','Enter')
  assert.equal((await stats(p)).original,null,'the photo page no longer has the original')
  await p.fill('#command','control');await p.press('#command','Enter')
  await p.locator('details.photo-task summary').first().click()
  await p.getByRole('button',{name:'Delete task'}).click()
  await p.locator('.photo-confirm').getByRole('button',{name:'Delete task'}).click()
  await until(p,()=>geniePhotoApi.records().then(r=>r.length===0))
  // The tilt switch is a real setting the Hold page reads.
  await p.getByLabel('Allow the tilt sensor on Hold').uncheck()
  assert.equal(await p.evaluate(()=>JSON.parse(localStorage.getItem('hexgenie.v1.hold')).tilt),false)
})

test('Five hundred records: Local control lists the newest 25 at a time and stays quick',async t=>{
  const ctx=await context(t),p=await open(ctx,'')
  await p.evaluate(async()=>{
    const db=await new Promise((res,rej)=>{const r=indexedDB.open('hexgenie-tasks',1);r.onsuccess=()=>res(r.result);r.onerror=()=>rej(r.error)})
    const tx=db.transaction('tasks','readwrite')
    const params={fit:'long',size:1600,format:'jpeg',quality:.86,enlarge:false,crop:null}
    for(let i=0;i<500;i++)tx.objectStore('tasks').put({v:1,id:'t-'+i,kind:'photo',created:i,updated:i,goal:'Task '+i+' '+'long name '.repeat(7).slice(0,60),mode:'show',
      preferences:{reading:'standard',metadata:'strip-all'},inputs:{files:[],params},authorized:[],events:[{seq:1,at:i,kind:'created',data:{}}],trimmed:0,outputs:[],corrections:[],versions:[],recovery:{mode:'show',step:'choose',version:0},run:null},'t-'+i)
    // One damaged record is skipped, not shown and not fatal.
    tx.objectStore('tasks').put({v:1,id:'bad',kind:'photo',goal:{toString:null}},'bad')
    await new Promise(r=>tx.oncomplete=r)
  })
  const t0=Date.now()
  await p.fill('#command','control');await p.press('#command','Enter')
  await p.locator('details.photo-task').first().waitFor()
  const ms=Date.now()-t0
  assert.equal(await p.locator('details.photo-task').count(),25)
  assert.match(await p.locator('#controlTasks').textContent(),/500 tasks, newest first/)
  assert.match(await p.locator('details.photo-task summary').first().textContent(),/^Task 499 /)
  await p.getByRole('button',{name:'Show 25 more'}).click()
  await p.waitForFunction(()=>document.querySelectorAll('details.photo-task').length===50)
  assert.ok(ms<4000,'Local control opened in '+ms+' ms')
})

test('An empty task: every mode says what is missing and nothing breaks; a very long task name fits a phone',async t=>{
  const ctx=await context(t,{viewport:phone}),p=await open(ctx)
  for(const m of ['Do it','Teach me','Make this reusable','Show me']){
    await p.locator('[aria-label=Mode] button',{hasText:m}).click()
    assert.ok((await p.locator('#photoMode').textContent()).length>10,m)
  }
  await p.locator('[aria-label=Mode] button',{hasText:'Teach me'}).click()
  assert.match(await p.locator('#photoMode').textContent(),/Example numbers: no photo chosen/)
  await p.locator('[aria-label=Mode] button',{hasText:'Do it'}).click()
  assert.equal(await p.getByRole('button',{name:'Do it',exact:true}).last().isDisabled(),true,'Do it is off until there is a photo')
  assert.match(await p.locator('#photoMode').textContent(),/Choose a photo first/)
  await p.getByLabel('Task name').fill('A'.repeat(400)+' end')
  await p.getByLabel('Task name').press('Tab')
  await until(p,()=>geniePhotoApi.records().then(r=>r.some(x=>x.goal.length===80)))
  // Every visible element stays inside the panel, and the page never scrolls sideways.
  const over=await p.evaluate(()=>{const s=document.getElementById('surface').getBoundingClientRect(),out=[]
    for(const e of document.querySelectorAll('#surface *')){const r=e.getBoundingClientRect();if(r.width&&(r.right>s.right+.5||r.left<s.left-.5))out.push(e.tagName+'#'+e.id)}
    return {out,doc:document.documentElement.scrollWidth,vw:innerWidth}})
  assert.deepEqual(over.out,[]);assert.ok(over.doc<=over.vw,'no sideways scroll at 390 px')
})

test('Reduced motion and high contrast: the photo page draws once per change, with no loop, and the frame follows the palette',async t=>{
  const ctx=await context(t,{motion:'reduce'}),p=await open(ctx)
  await p.evaluate(()=>localStorage.setItem('hexgenie.v1.access',JSON.stringify({motion:'auto',contrast:true,size:1})))
  await p.reload();await p.waitForSelector('body[data-ready="true"]')
  await p.fill('#command','photo');await p.press('#command','Enter')
  await choose(p,'photo-1200x900.jpg')
  assert.equal(await p.evaluate(()=>document.documentElement.dataset.hgContrast),'high')
  const a=(await stats(p)).viewer.draws
  await frames(p,10)
  assert.equal((await stats(p)).viewer.draws,a,'no redraw without a change')
  assert.equal((await stats(p)).viewer.raf,false)
  // The frame glyphs are drawn in the high-contrast edge colour.
  const edge=await p.locator('canvas.photo-view').evaluate(c=>{const x=c.getContext('2d'),d=x.getImageData(0,0,c.width,Math.ceil(c.height*.04)).data;let lit=0;for(let i=0;i<d.length;i+=4)if(d[i]>200&&d[i+1]>170&&d[i+2]>230)lit++;return lit})
  assert.ok(edge>20,'high-contrast frame glyphs in the top edge: '+edge)
})

test('Double taps: Export twice, Do it twice and Start batch twice make one export and one batch; a second quick photo pick wins',async t=>{
  const ctx=await context(t),p=await open(ctx)
  await choose(p,'photo-1200x900.jpg')
  await p.evaluate(()=>{window.__slowDecode=200})
  const downloads=[];p.on('download',d=>downloads.push(d.suggestedFilename()))
  await p.getByRole('button',{name:'Export',exact:true}).evaluate(b=>{b.click();b.click()})
  await until(p,()=>geniePhotoApi.records().then(r=>r[0].outputs.length>0))
  await p.waitForTimeout(400)
  let [r]=await recordsOf(p)
  assert.equal(r.outputs.length,1,'one export for two taps');assert.equal(r.events.filter(e=>e.kind==='exported').length,1)
  // Two picks in a row, the first slower to decode, so it finishes last (SF-1B-1): the second photo is the task's photo.
  await p.evaluate(()=>{window.__slowDecode=[900,0]})
  const pick=p.locator('input[type=file][aria-label="Choose a photo"]')
  await pick.setInputFiles(fx('orient6.jpg'));await pick.setInputFiles(fx('plain-300x200.png'))
  await p.waitForTimeout(1400);await p.evaluate(()=>{window.__slowDecode=0})
  await p.waitForFunction(()=>geniePhoto.working&&!geniePhoto.transient.previewTimer)
  assert.deepEqual((await stats(p)).original,{width:300,height:200})
  // A tool, then Start batch tapped twice.
  await p.locator('[aria-label=Mode] button',{hasText:'Make this reusable'}).click()
  await p.getByRole('button',{name:'Save tool'}).click();await p.locator('.photo-tool b').first().waitFor()
  await p.locator('.photo-tool input[type=file][multiple]:not([webkitdirectory])').first().setInputFiles([fx('orient1.jpg'),fx('orient3.jpg')])
  await p.getByRole('button',{name:'Start batch (2)'}).evaluate(b=>{b.click();b.click()})
  await until(p,()=>geniePhotoApi.records().then(r=>r.some(x=>x.kind==='batch'&&x.run.state==='done')))
  assert.equal((await recordsOf(p)).filter(x=>x.kind==='batch').length,1,'one batch for two taps')
})

// ---- Gate 2 (stage1b-gate1 review): each test fails on the gate-1 code ----
const go=async(p,page)=>{await p.fill('#command',page);await p.press('#command','Enter');await p.locator('#title').filter({hasText:page==='photo'?'Photo tool':'Local control'}).waitFor()}
const keysOf=(p,pre)=>p.evaluate(k=>geniePhotoApi.keys(k),pre)
const notice=p=>p.locator('#notice').textContent()
const clearNotice=p=>p.evaluate(()=>{document.getElementById('notice').textContent=''})
// Wait for a notice; on a timeout, say what the notice was.
async function noticeIs(p,re,ms=15000){
  const end=Date.now()+ms
  for(;;){const n=await notice(p);if(typeof re==='string'?n===re:re.test(n))return n;if(Date.now()>end)throw Error('notice was: '+JSON.stringify(n)+', wanted '+re);await new Promise(r=>setTimeout(r,40))}
}
const mode=(p,n)=>p.locator('[aria-label=Mode] button',{hasText:n}).click()
async function saveTool(p,name){
  await mode(p,'Make this reusable')
  if(name)await p.getByLabel('Tool name').fill(name)
  const n=await p.locator('.photo-tool').count()
  await p.getByRole('button',{name:'Save tool'}).click()
  await p.waitForFunction(n=>document.querySelectorAll('.photo-tool').length>n,n)
}
async function runBatch(p,files){
  await p.locator('.photo-tool input[type=file][multiple]:not([webkitdirectory])').first().setInputFiles(files.map(fx))
  await p.getByRole('button',{name:'Start batch ('+files.length+')'}).click()
}
const batchDone=p=>until(p,()=>geniePhotoApi.records().then(r=>r.some(x=>x.kind==='batch'&&x.run.state==='done')))

test('B2: Remove stored photos removes every stored byte made from the task: originals, results and the tool cover made from it',async t=>{
  const ctx=await context(t),p=await open(ctx)
  await choose(p,'photo-1200x900.jpg')
  await setSize(p,400);await exportBytes(p)
  await setSize(p,300);await exportBytes(p)
  await saveTool(p,'From this task')
  await runBatch(p,['orient1.jpg','orient3.jpg']);await batchDone(p)
  const all=await recordsOf(p),task=all.find(r=>r.kind==='photo'),batch=all.find(r=>r.kind==='batch')
  assert.deepEqual([(await keysOf(p,'orig/'+task.id+'/')).length,(await keysOf(p,'out/'+task.id+'/')).length,(await keysOf(p,'cover/')).length],[1,2,1])
  await go(p,'control')
  const row=p.locator('details.photo-task[data-task="'+task.id+'"]')
  await row.locator('> summary').click()
  await row.getByRole('button',{name:'Remove stored photos'}).click()
  assert.match(await p.locator('.photo-confirm').textContent(),/Removes 1 stored photo, 2 results, 1 tool cover from this browser/)
  await p.locator('.photo-confirm').getByRole('button',{name:'Remove stored photos'}).click()
  await noticeIs(p,/^Removed/)
  assert.equal(await notice(p),'Removed 1 stored photo, 2 results, 1 tool cover from this device. The record stays (names, sizes, settings and events); Delete task removes it too.')
  // The database itself: nothing of the photo is left.
  assert.deepEqual(await keysOf(p,'orig/'+task.id+'/'),[]);assert.deepEqual(await keysOf(p,'out/'+task.id+'/'),[])
  assert.deepEqual(await keysOf(p,'cover/'),[],'the cover made from this photo is gone')
  const after=(await recordsOf(p)).find(r=>r.id===task.id)
  assert.ok(after.outputs.every(o=>o.removed)&&after.inputs.files.every(f=>!f.stored))
  assert.match(await row.textContent(),/2 exports \(2 removed from this device\)/)
  // The batch: its results go too, and it no longer offers a download.
  const brow=p.locator('details.photo-task[data-task="'+batch.id+'"]')
  await brow.locator('> summary').click()
  await brow.getByRole('button',{name:'Remove stored photos'}).click()
  assert.match(await p.locator('.photo-confirm').textContent(),/Removes 2 stored photos, 2 results from this browser/)
  await p.locator('.photo-confirm').getByRole('button',{name:'Remove stored photos'}).click()
  await noticeIs(p,/^Removed 2/)
  assert.deepEqual(await keysOf(p,'out/'+batch.id+'/'),[]);assert.deepEqual(await keysOf(p,'orig/'+batch.id+'/'),[])
  await go(p,'photo')
  await p.locator('.photo-batch').first().waitFor()
  assert.equal(await p.locator('.photo-batch button',{hasText:'Download results'}).count(),0,'no download of removed results')
  assert.match(await p.locator('.photo-batch').first().textContent(),/2 results removed · done/)
  assert.equal((await stats(p)).original,null)
  assert.equal(await p.getByRole('button',{name:'Run on this photo'}).first().isDisabled(),true)
  await mode(p,'Show me')
  assert.equal(await p.getByRole('button',{name:'Export',exact:true}).isDisabled(),true,'no export without the stored original')
})

test('B3: every delete and revoke asks first, in the page; Keep it is the default; any exit closes the question; keyboard and pointer both answer',async t=>{
  const ctx=await context(t),p=await open(ctx)
  await choose(p,'photo-1200x900.jpg');await exportBytes(p)
  await saveTool(p,'Keep me')
  await runBatch(p,['orient1.jpg']);await batchDone(p)
  const held=()=>p.evaluate(async()=>({tasks:(await geniePhotoApi.records()).length,blobs:(await geniePhotoApi.keys('')).length,tools:geniePhoto.tools}))
  const start=await held()
  const actions=[
    {name:'Remove stored photos',page:'control',at:'details.photo-task:has-text("Resize photo") ',open:true,yes:'Remove stored photos',lose:/Removes 1 stored photo, 1 result/},
    {name:'Delete task',page:'control',at:'details.photo-task:has-text("Resize photo") ',open:true,yes:'Delete task',lose:/Deletes “Resize photo-1200x900\.jpg”: its record/},
    {name:'Delete tool',page:'control',at:'#controlTools ',yes:'Delete tool',lose:/Deletes the tool “Keep me”/},
    {name:'Delete batch',page:'photo',at:'.photo-batch ',yes:'Delete batch',lose:/Download the results first/},
    {name:'Delete all tasks, photos and tools',page:'control',at:'',yes:'Delete everything',lose:/Deletes 2 tasks, every stored photo and result, and 1 tool/}
  ]
  const trigger=a=>p.locator(a.at+'button',{hasText:a.name}).first()
  const show=async a=>{await go(p,a.page);if(a.open)await p.locator(a.at+'summary').first().click()}
  for(const a of actions){
    await show(a)
    // Pointer: the question names what is lost; focus is on Keep it; Enter keeps.
    await trigger(a).click()
    const box=p.locator('.photo-confirm')
    await box.waitFor()
    assert.match(await box.textContent(),a.lose,a.name)
    assert.equal(await p.evaluate(()=>document.activeElement.textContent),'Keep it',a.name+': the safe choice has focus')
    await p.keyboard.press('Enter')
    assert.equal(await box.count(),0);assert.deepEqual(await held(),start,a.name+': Keep it deleted nothing')
    // Exits close the question and delete nothing: the tab hiding, then Escape (home).
    await trigger(a).click();await box.waitFor()
    await p.evaluate(()=>{Object.defineProperty(document,'hidden',{value:true,configurable:true});document.dispatchEvent(new Event('visibilitychange'))})
    assert.equal(await box.count(),0,a.name+': hidden closes it')
    await p.evaluate(()=>{Object.defineProperty(document,'hidden',{value:false,configurable:true});document.dispatchEvent(new Event('visibilitychange'))})
    await trigger(a).click();await box.waitFor()
    await p.evaluate(()=>document.dispatchEvent(new KeyboardEvent('keydown',{key:'Escape',bubbles:true})))
    await p.locator('.photo-confirm').waitFor({state:'detached'})
    assert.equal((await stats(p)).transient.asking,false)
    assert.deepEqual(await held(),start,a.name+': an exit deleted nothing')
  }
  // Keyboard and switch: focus the trigger, Enter opens, Tab to the action, Enter acts.
  const tool=actions[2]
  await show(tool);await trigger(tool).focus();await p.keyboard.press('Enter')
  await p.locator('.photo-confirm').waitFor()
  await p.keyboard.press('Tab');assert.equal(await p.evaluate(()=>document.activeElement.textContent),'Delete tool')
  await p.keyboard.press('Enter')
  await p.waitForFunction(()=>geniePhoto.tools===0)
  assert.equal(await notice(p),'Deleted the tool “Keep me”.')
  assert.equal(await p.evaluate(()=>document.activeElement.id),'notice','after the delete, focus is on what it did, not lost')
  assert.equal(await p.evaluate(()=>typeof window.confirm('x')),'boolean','window.confirm is untouched')
})

test('B4: delete, revoke and delete-all while a batch runs say that nothing was done, and nothing is',async t=>{
  const ctx=await context(t),p=await open(ctx)
  await choose(p,'photo-1200x900.jpg');await saveTool(p,'Slow')
  await p.evaluate(()=>{window.__slowDecode=1200})
  await runBatch(p,['orient1.jpg','orient3.jpg','orient6.jpg','orient8.jpg','orient1.jpg','orient3.jpg','orient6.jpg','orient8.jpg'])
  await p.waitForFunction(()=>geniePhoto.running!==null)
  const id=await p.evaluate(()=>geniePhoto.running)
  await go(p,'control')
  const row=p.locator('details.photo-task[data-task="'+id+'"]')
  await row.locator('> summary').click()
  const before=await keysOf(p,'orig/'+id+'/')
  for(const [name,yes,said] of [['Remove stored photos','Remove stored photos','This batch is running. Pause it first: nothing was removed.'],['Delete task','Delete batch','This batch is running. Pause it first: nothing was deleted.']]){
    await row.getByRole('button',{name}).click()
    await p.locator('.photo-confirm').getByRole('button',{name:yes}).click()
    await noticeIs(p,said)
    await p.waitForTimeout(150)
    assert.equal(await notice(p),said,'the refusal is not overwritten by a success notice')
    if(!await row.evaluate(d=>d.open))await row.locator('> summary').click()
  }
  await p.getByRole('button',{name:'Delete all tasks, photos and tools'}).click()
  await p.locator('.photo-confirm').getByRole('button',{name:'Delete everything'}).click()
  await noticeIs(p,/^A batch is running/)
  assert.equal(await notice(p),'A batch is running. Pause it first: nothing was deleted.')
  assert.deepEqual(await keysOf(p,'orig/'+id+'/'),before,'the stored photos are all still there')
  assert.ok((await recordsOf(p)).some(r=>r.id===id))
  await p.evaluate(()=>{window.__slowDecode=0})
  await batchDone(p)
})

test('B5: Do it presets update the summary; with no photo the compare and export controls are off; Teach me numbers its steps without gaps',async t=>{
  const ctx=await context(t),p=await open(ctx)
  // No photo: nothing to compare, and the controls say so by being off.
  for(const n of ['Show original','Rub a stripe','Clear rub','Export'])assert.equal(await p.getByRole('button',{name:n,exact:true}).isDisabled(),true,n)
  assert.equal(await p.locator('#photoRub').textContent(),'Nothing to compare yet: choose a photo first.')
  await p.getByRole('button',{name:'Show original'}).evaluate(b=>{b.disabled=false;b.click()})
  assert.equal((await stats(p)).viewer.original,false,'even forced, Show original with no photo shows nothing')
  await p.getByRole('button',{name:'Rub a stripe'}).evaluate(b=>{b.disabled=false;b.click()})
  assert.equal((await stats(p)).viewer.revealed,0)
  await choose(p,'photo-1200x900.jpg')
  for(const n of ['Show original','Rub a stripe','Clear rub','Export'])assert.equal(await p.getByRole('button',{name:n,exact:true}).isDisabled(),false,n)
  await mode(p,'Do it')
  for(const n of [1080,2048,1600]){
    await p.getByRole('button',{name:'Long edge '+n}).click()
    await p.waitForFunction(n=>document.getElementById('photoSummary').textContent.includes('long edge '+n+' px'),n)
    assert.equal((await stats(p)).task.params.size,n)
  }
  const steps=async()=>(await p.locator('#photoMode p').allTextContents()).map(s=>/^(\d+) · /.exec(s)?.[1]).filter(Boolean).map(Number)
  await mode(p,'Show me');await setSize(p,640);await mode(p,'Teach me')
  assert.deepEqual(await steps(),[1,2,3],'a downscale: no step 3 gap')
  await mode(p,'Show me');await p.getByLabel('Size',{exact:true}).fill('2048');await p.getByLabel('Size',{exact:true}).dispatchEvent('change')
  await p.waitForFunction(()=>geniePhoto.task.params.size===2048);await mode(p,'Teach me')
  assert.deepEqual(await steps(),[1,2,3,4],'kept at its size: the extra step')
})

test('B6: a full disk during export, photo choice, tool save, batch start and a batch run: plain words, no page error, and memory agrees with storage',async t=>{
  const ctx=await context(t),p=await open(ctx)
  const downloads=[];p.on('download',d=>downloads.push(d.suggestedFilename()))
  await choose(p,'photo-1200x900.jpg')
  const agree=async()=>{const s=await stats(p),[r]=(await recordsOf(p)).filter(x=>x.kind==='photo');return [s.task.outputs,r.outputs.length,(await keysOf(p,'out/'+r.id+'/')).length]}
  for(const how of ['throw','abort']){
    await p.evaluate(h=>{window.__quota=h},how);await clearNotice(p)
    await p.getByRole('button',{name:'Export',exact:true}).click()
    await noticeIs(p,/^Not exported/)
    assert.match(await notice(p),how==='throw'?/no room left/:/could not store it/)
    assert.match(await notice(p),/Free space by deleting tasks or results on Local control, then try again\./)
    assert.deepEqual(await agree(),[0,0,0],how+': memory, record and bytes all say no export')
  }
  assert.deepEqual(downloads,[],'nothing is downloaded that was not stored')
  // Choosing another photo: the old one stays.
  await p.evaluate(()=>{window.__quota='throw'})
  await p.locator('input[type=file][aria-label="Choose a photo"]').setInputFiles(fx('orient1.jpg'))
  await noticeIs(p,/^This photo was not opened/)
  assert.deepEqual((await stats(p)).original,{width:1200,height:900})
  assert.equal((await recordsOf(p)).length,1)
  // A tool with a cover, and a batch's copies.
  await mode(p,'Make this reusable');await p.getByRole('button',{name:'Save tool'}).click()
  await noticeIs(p,/^The tool was not saved/)
  assert.equal((await stats(p)).tools,0)
  await p.evaluate(()=>{window.__quota=0});await p.getByRole('button',{name:'Save tool'}).click();await p.locator('.photo-tool b').first().waitFor()
  const blobs=(await keysOf(p,'')).length
  await p.evaluate(()=>{window.__quota='abort'})
  await p.locator('.photo-tool input[type=file][multiple]:not([webkitdirectory])').first().setInputFiles(['orient1.jpg','orient3.jpg'].map(fx))
  await p.getByRole('button',{name:'Start batch (2)'}).click()
  await noticeIs(p,/^The batch was not started/)
  assert.equal((await keysOf(p,'')).length,blobs,'no copies left behind');assert.equal((await recordsOf(p)).filter(r=>r.kind==='batch').length,0)
  assert.equal(await p.getByRole('button',{name:'Start batch (2)'}).isDisabled(),false,'it can be tried again')
  // The disk fills while a batch runs: it stops, says so, and resumes cleanly once there is room.
  await p.evaluate(()=>{window.__quota=0;window.__slowDecode=300})
  await p.getByRole('button',{name:'Start batch (2)'}).click()
  await p.waitForFunction(()=>geniePhoto.running!==null)
  await p.evaluate(()=>{window.__quota='throw'})
  await p.waitForFunction(()=>geniePhoto.running===null)
  assert.match(await notice(p),/^The batch stopped: /)
  await p.evaluate(()=>{window.__quota=0;window.__slowDecode=0})
  await p.locator('.photo-batch button',{hasText:/Resume|Start/}).click()
  await batchDone(p)
  const [b]=(await recordsOf(p)).filter(r=>r.kind==='batch')
  assert.equal(b.outputs.length,2);assert.equal((await keysOf(p,'out/'+b.id+'/')).length,2)
  // Back to room: the export now lands once.
  await go(p,'photo');await mode(p,'Show me')
  await exportBytes(p)
  assert.deepEqual(await agree(),[1,1,1])
})

test('SF-1B-4: every kept version can be restored, and restoring a task deleted in another tab neither restores nor brings it back',async t=>{
  const ctx=await context(t),p=await open(ctx)
  await choose(p,'photo-1200x900.jpg')
  for(let i=0;i<22;i++){await p.getByRole('button',{name:'Keep this version'}).click();await noticeIs(p,'Version '+(i+1)+' kept.')}
  await go(p,'control')
  await p.locator('details.photo-task > summary').first().click()
  await p.locator('details.photo-versions summary').click()
  assert.equal(await p.locator('details.photo-versions summary').textContent(),'Versions (20)')
  assert.equal(await p.getByRole('button',{name:/^Restore version/}).count(),20,'all 20 kept versions, not 5')
  assert.match(await p.getByRole('button',{name:/^Restore version/}).last().textContent(),/^Restore version 3 /)
  // Another tab deletes the task. This tab has not heard yet (the race the sync cannot close).
  await p.evaluate(()=>{window.__noSync=true})
  const q=await open(ctx,'control')
  await q.locator('details.photo-task > summary').first().click()
  await q.getByRole('button',{name:'Delete task'}).click();await q.locator('.photo-confirm').getByRole('button',{name:'Delete task'}).click()
  await until(q,()=>geniePhotoApi.records().then(r=>r.length===0))
  await p.getByRole('button',{name:/^Restore version 7 /}).click()
  await noticeIs(p,/deleted in another tab|no longer on this device/)
  await p.waitForTimeout(200)
  assert.equal((await recordsOf(p)).length,0,'the deleted task was not written back')
  assert.equal((await stats(p)).task,null)
})

test('SF-1B-5 and SF-1B-6: WebP and JPEG say the browser adds sRGB, PNG does not; Local control lists tools; PNG EXIF turns the batch preview the way the export turns',async t=>{
  const ctx=await context(t),p=await open(ctx)
  await choose(p,'photo-1200x900.jpg')
  for(const [f,says] of [['webp',true],['png',false],['jpeg',true]]){
    await p.getByLabel('Format').selectOption(f);await p.waitForFunction(f=>geniePhoto.working?.type==='image/'+f,f)
    assert.equal((await p.locator('#photoAfter').textContent()).includes('sRGB colour profile to a '+f.toUpperCase()),says,f)
  }
  await setSize(p,320);await saveTool(p,'Small')
  assert.match(await p.locator('.photo-tool-edit summary').first().textContent(),/the saved tool keeps its settings/)
  await p.locator('.photo-tool input[type=file][multiple]:not([webkitdirectory])').first().setInputFiles(['orient6.png','orient6.webp'].map(fx))
  await p.getByRole('heading',{name:'Preview of effects'}).waitFor()
  const lines=await p.locator('.photo-lines').textContent()
  assert.match(lines,/orient6\.png · 60 × 80 → 60 × 80 \(kept: no enlarging\) · location removed/)
  assert.match(lines,/orient6\.webp · 80 × 60 → 80 × 60 \(kept: no enlarging\) · location removed/)
  await p.getByRole('button',{name:'Start batch (2)'}).click();await batchDone(p)
  const [b]=(await recordsOf(p)).filter(r=>r.kind==='batch')
  assert.deepEqual(b.run.items.map(i=>[i.name,i.out.width,i.out.height]),[['orient6.png',60,80],['orient6.webp',80,60]],'the preview said what the export did')
  await go(p,'control')
  assert.match(await p.locator('#controlTools').textContent(),/Small[\s\S]*Resize to long edge 320 px[\s\S]*has a cover picture/)
})

test('SF-1B-2, -7 and -8: covers are not tab stops and are released; a portrait asks for the width; a tiny copy is shown at most 2×; a long name says it was cut; the frame is visible at 390 px',async t=>{
  const ctx=await context(t,{viewport:phone}),p=await open(ctx)
  await choose(p,'orient6.jpg')
  await mode(p,'Teach me')
  assert.equal(await p.getByLabel(/Your prediction/).getAttribute('aria-label'),'Your prediction (width in px)','long edge given on a portrait: ask the width')
  await mode(p,'Show me');await setSize(p,40)
  const z=(await stats(p)).viewer.zoom
  assert.ok(z>0&&z<=2,'a 30 × 40 copy is shown at '+z+'×, not stretched across the frame')
  await saveTool(p,'One');await saveTool(p,'Two')
  assert.equal(await p.locator('canvas.photo-cover').first().evaluate(c=>c.tabIndex),-1)
  await p.waitForFunction(()=>geniePhoto.covers.shown===2)
  for(let i=0;i<6;i++){await mode(p,'Show me');await mode(p,'Make this reusable')}
  await p.waitForFunction(()=>geniePhoto.covers.shown===2)
  const c=(await stats(p)).covers
  assert.equal(c.opened-c.closed,2,'every cover bitmap from an old render was closed: '+JSON.stringify(c))
  await p.getByLabel('Tool name').fill('x'.repeat(90))
  assert.match(await p.locator('.photo-limit').last().textContent(),/At the 60-character limit/)
  await mode(p,'Show me')
  // The frame glyphs, in normal contrast, are drawn in a light ink. The left edge holds only '|' glyphs (no title, no picture).
  const lit=await p.locator('canvas.photo-view').evaluate(c=>{const x=c.getContext('2d'),d=x.getImageData(0,Math.round(c.height*.2),Math.max(2,Math.floor(c.width*.02)),Math.round(c.height*.6)).data;let n=0;for(let i=0;i<d.length;i+=4)if(d[i]+d[i+1]+d[i+2]>420)n++;return n})
  assert.ok(lit>20,'frame glyphs readable at 390 px: '+lit)
  // The task name shows whole at desktop width.
  const d=await open(ctx);await choose(d,'photo-1200x900.jpg')
  await d.setViewportSize(desktop)
  assert.equal(await d.getByLabel('Task name').evaluate(i=>i.scrollWidth<=i.clientWidth),true,'Resize photo-1200x900.jpg is not clipped')
})
