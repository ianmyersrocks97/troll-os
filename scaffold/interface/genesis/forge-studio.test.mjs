import test from 'node:test'
import assert from 'node:assert/strict'
import {side,stamps,ShapeDraft,readDrawing,shapeFile,toShape,readShelf,saveDrawing} from './forge-studio.mjs'
import {loadShape,sentence,formation} from './words.mjs'

const area=side*side,center=(area-1)/2
const points=sheet=>toShape(sheet).points.length
const blank=()=>{
  const d=new ShapeDraft()
  d.blank()
  return d
}

test('twelve distinct stamps share the custom-shape reader and preserve every occupied cell',()=>{
  assert.equal(stamps.length,12)
  assert.equal(new Set(stamps.map(s=>s.id)).size,12)
  assert.equal(new Set(stamps.map(s=>s.mask)).size,12)
  for(const sheet of stamps){
    assert.ok(Object.isFrozen(sheet))
    assert.equal(sheet.mask.length,169)
    assert.ok(points(sheet)>20)
    const text=shapeFile(sheet)
    const raw=JSON.parse(text)
    assert.deepEqual(Object.keys(raw),['id','points'])
    assert.ok(text.length<65536)
    assert.deepEqual(loadShape(raw),toShape(sheet))
    assert.deepEqual(readDrawing(text),sheet)
    assert.equal(shapeFile(readDrawing(text)),text)
  }
})

test('fast diagonal, mirrored and erased strokes each use one history entry',()=>{
  const d=blank(),before=d.sheet
  d.start(0,false,true)
  d.extend(area-1)
  d.finish()
  const both=d.sheet
  assert.equal(points(both),side*2-1)
  d.undo();assert.deepEqual(d.sheet,before)
  d.redo();assert.deepEqual(d.sheet,both)
  d.start(area-1,true);d.extend(0);d.finish()
  assert.equal(points(d.sheet),side-1)
  d.undo();assert.deepEqual(d.sheet,both)
  d.start(0,true,true);d.extend(area-1);d.finish()
  assert.equal(d.sheet.mask,'.'.repeat(area))
  assert.throws(()=>shapeFile(d.sheet),/Draw at least/)
})

test('cancel rolls back an entire gesture and leaves redo usable',()=>{
  const d=blank()
  d.start(center);d.finish()
  d.undo()
  const old=d.sheet
  d.start(0);d.extend(15);d.extend(150);d.finish(true)
  assert.equal(d.sheet,old)
  assert.ok(d.canRedo)
  d.redo()
  assert.deepEqual(toShape(d.sheet).points,[[0,0]])
  d.undo();d.start(2);d.finish()
  assert.equal(d.canRedo,false)
  for(const i of [-1,area,NaN,1.5,Infinity,'1'])assert.throws(()=>d.start(i),/outside/)
})

test('turn, flip, reset, rename and opening another drawing stay reversible',()=>{
  const d=new ShapeDraft(stamps.find(s=>s.id==='moon')),source=d.sheet
  d.turn()
  assert.notEqual(d.sheet.mask,source.mask)
  for(let i=0;i<3;i++)d.turn()
  assert.deepEqual(d.sheet,source)
  d.turn(true);d.turn(true);assert.deepEqual(d.sheet,source)
  d.rename('moon-2');d.turn(true)
  const edited=d.sheet
  d.open(stamps[3]);d.undo();assert.deepEqual(d.sheet,edited)
  d.reset();assert.deepEqual(d.sheet,source)
  d.undo();assert.deepEqual(d.sheet,edited)
  assert.throws(()=>d.rename('Not a name'))
  assert.deepEqual(d.sheet,edited)
})

test('history is bounded and painting already filled cells leaves it unchanged',()=>{
  const d=new ShapeDraft()
  for(let i=0;i<65;i++)d.rename('s-'+i)
  const filled=d.sheet.mask.indexOf('#')
  d.start(filled);d.finish()
  let total=0
  while(d.canUndo){d.undo();total++}
  assert.equal(total,40)
  assert.equal(d.sheet.id,'s-24')
})

test('the editor snaps a copy of arbitrary approved points, compressing duplicates',()=>{
  const text='{"id":"sample","points":[[-1,-1],[0,0],[0.001,0.002],[1,1]]}'
  const sheet=readDrawing(text)
  assert.deepEqual(toShape(sheet).points,[[-1,-1],[0,0],[1,1]])
  assert.equal(JSON.parse(text).points.length,4)
  const mask='#'.repeat(area)
  const all=readDrawing(shapeFile({id:'full',mask}))
  assert.equal(all.mask,mask)
  assert.equal(points(all),169)
})

test('untrusted IDs, extra keys, invalid pairs and oversized input fail before editing',()=>{
  const d=new ShapeDraft(),before=d.sheet
  for(const id of ['','a'.repeat(33),'a/b','../name','<script>','UPPER','has space','a\n','%2e',false])
    assert.throws(()=>readDrawing(JSON.stringify({id,points:[[0,0]]})))
  for(const points of [[],[[0,2]],[[0,null]],[[0]],['bad'],Array(2049).fill([0,0])])
    assert.throws(()=>readDrawing(JSON.stringify({id:'a',points})))
  for(const text of ['x'.repeat(65537),'bad JSON','{"id":"x","points":[[1e999,0]]}',
    '{"id":"x","points":[[0,0]],"__proto__":{}}','{"id":"x","points":[[0,0]],"onclick":"attack"}']){
    assert.throws(()=>d.open(readDrawing(text)))
    assert.equal(d.sheet,before)
  }
})

test('the shelf rejects damaged data, bounds capacity and updates one exact ID in place',()=>{
  let shelf=[]
  for(const sheet of stamps)shelf=saveDrawing(shelf,sheet)
  const records=JSON.stringify({version:1,items:shelf})
  assert.deepEqual(readShelf(records),shelf)
  assert.ok(Object.isFrozen(shelf)&&shelf.every(Object.isFrozen))
  const other={id:'new-one',mask:stamps[6].mask}
  assert.throws(()=>saveDrawing(shelf,other),/full/)
  const changed=saveDrawing(shelf,{...other,id:shelf[3].id})
  assert.deepEqual(changed[3].mask,other.mask)
  assert.deepEqual(shelf[3],stamps[3])
  assert.equal(changed.length,12)
  for(const value of [{version:2,items:[]},{version:1,items:[],extra:true},
    {version:1,items:[...stamps,other]},{version:1,items:[other,other]},
    {version:1,items:[{...other,mask:'.'.repeat(area)}]},
    {version:1,items:[{...other,mask:'<'.repeat(area)}]},
    {version:1,items:[{...other,field:'points'}]}])
    assert.throws(()=>readShelf(JSON.stringify(value)))
  assert.throws(()=>readShelf(records+' '.repeat(9000)))
})

test('hand-drawn shape feeds the real word planner without losing an owner',()=>{
  const d=blank()
  d.start(0);d.extend(area-1);d.finish()
  const text='Forge 東京 🛠️ + e\u0301'
  const plan=sentence(text,80,43,{shape:toShape(d.sheet)})
  assert.equal(plan.map(m=>m.g).join(''),text)
  assert.ok(formation(plan).length>0)
})

// Optional local fixture. Keep pure tests usable without a browser or generated HTML.
if(process.env.HG_FORGE_HTML)test('offline Forge editing, reload, file handoff, touch and storage failure',async t=>{
  const {cityRequire}=await import('../grid05a/build.mjs')
  const {pathToFileURL}=await import('node:url')
  const {readFile}=await import('node:fs/promises')
  const target=pathToFileURL(process.env.HG_FORGE_HTML).href
  const browser=await cityRequire('playwright').chromium.launch({channel:'chrome',args:[
    '--disable-gpu','--disable-background-networking','--disable-extensions']})
  t.after(()=>browser.close())
  const errors=[]
  const page=await browser.newPage({offline:true,serviceWorkers:'block',hasTouch:true,
    reducedMotion:'reduce',viewport:{width:390,height:844}})
  page.setDefaultTimeout(7000)
  page.on('pageerror',e=>errors.push(e.message))
  page.on('websocket',()=>errors.push('Unexpected WebSocket'))
  page.on('popup',()=>errors.push('Unexpected popup'))
  await page.route('**/*',route=>{
    const url=route.request().url()
    if(url===target||/^(blob|data):/.test(url))return route.continue()
    errors.push('Unexpected request')
    return route.abort()
  })
  const studio=page.locator('.forge-studio'),grid=studio.locator('.fs-grid')
  const click=name=>studio.getByRole('button',{name,exact:true}).click()
  const tile=(r,c)=>grid.getByRole('button',{name:'Row '+r+', column '+c,exact:true})
  const ink=()=>grid.locator('button[aria-pressed=true]').count()
  const activate=async()=>{
    await page.waitForSelector('body[data-ready=true]')
    await page.fill('#command','forge');await page.press('#command','Enter')
    await studio.locator(':scope > summary').click()
    await grid.waitFor()
  }
  const center=async el=>{
    const box=await el.boundingBox()
    return [box.x+box.width/2,box.y+box.height/2]
  }
  await page.goto(target);await activate()
  assert.equal(await studio.locator('.fs-rack button').count(),12)
  await click('New blank')
  await grid.evaluate(el=>el.scrollIntoView({block:'center'}))
  const start=await center(tile(1,1)),end=await center(tile(13,13))
  const rect=await grid.boundingBox()
  const cellBox=await tile(1,1).boundingBox()
  assert.ok(Math.abs(rect.height/13-cellBox.height)<1,'cell stays inside its row')
  assert.ok(Math.abs(rect.width/13-cellBox.width)<1,'cell stays inside its column')
  await page.mouse.move(...start);await page.mouse.down()
  assert.deepEqual(await grid.boundingBox(),rect,'count must not move the grid on press')
  await page.mouse.move(...end)
  assert.deepEqual(await grid.boundingBox(),rect,'count must not move the grid before release')
  await page.mouse.up()
  assert.equal(await ink(),13)
  await click('Undo');assert.equal(await ink(),0)
  await click('Redo');assert.equal(await ink(),13)
  await tile(7,7).focus();await page.keyboard.press('ArrowLeft');await page.keyboard.press('Space')
  assert.equal(await ink(),14)
  await studio.getByLabel('Drawing area').selectOption('nw')
  await tile(1,7).tap()
  assert.equal(await ink(),15)
  await studio.getByLabel('Shape ID').fill('test-mark')
  await click('Save shape')
  const [file]=await Promise.all([page.waitForEvent('download'),click('Export shape')])
  const bytes=await readFile(await file.path())
  assert.equal(points(readDrawing(bytes.toString())),15)
  await click('Start with heart')
  await page.waitForFunction(()=>genieStats.shape==='heart')
  await page.locator('input[type=file][aria-label="Load shape"]').setInputFiles(
    {name:'test.json',mimeType:'application/json',buffer:bytes})
  await page.waitForFunction(()=>genieStats.shape==='test-mark')
  await page.reload();await activate();await click('Edit saved test-mark')
  assert.equal(await ink(),15)
  await page.locator('input[type=file][aria-label="Edit shape file"]').setInputFiles(
    {name:'bad.json',mimeType:'application/json',buffer:Buffer.from('{"id":"x","points":[[0,9]]}')})
  await studio.getByText(/Could not edit/).waitFor()
  assert.equal(await ink(),15)
  await click('Use for words')
  assert.equal(await page.locator('#command').evaluate(el=>document.activeElement===el),true)
  // Only the disposable test page owns this storage.
  await page.evaluate(()=>localStorage.setItem('hexgenie.v1.forgeShapes','damaged'))
  await page.reload();await activate();await click('Save shape')
  await studio.getByText(/saved for this session/).waitFor()
  assert.equal(await page.evaluate(()=>localStorage.getItem('hexgenie.v1.forgeShapes')),'damaged')
  await page.setViewportSize({width:280,height:720})
  assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1),true)
  assert.equal(page.url(),target)
  assert.deepEqual(errors,[])
})
