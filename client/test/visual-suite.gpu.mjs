import assert from 'node:assert/strict'
import {mkdir,writeFile} from 'node:fs/promises'
import {join,resolve} from 'node:path'
import {pathToFileURL} from 'node:url'
import {cityRequire,pinned} from '../../scaffold/interface/grid05a/build.mjs'
import {bundle} from '../../scaffold/interface/genesis/arena/build-arena.mjs'

pinned('package-lock.json')
const vite = await import(pathToFileURL(cityRequire.resolve('vite')))
const code = await bundle(vite,resolve(import.meta.dirname,'visual-fixture.js'),true)
const {chromium} = cityRequire('playwright')
const out = resolve(process.env.SUITE_PROOF || 'artifacts/visual-suite')
await mkdir(out,{recursive:true})
const browser = await chromium.launch({channel:'chrome',args:['--disable-background-networking','--disable-extensions',
  ...(process.env.CPU_GL ? ['--use-angle=swiftshader','--enable-unsafe-swiftshader'] : ['--use-angle=d3d11','--enable-gpu','--ignore-gpu-blocklist'])]})
try {
  const page = await browser.newPage({viewport:{width:864,height:540},offline:true})
  const errors = []
  const record = {}
  page.on('console',m=>{if(['warning','error'].includes(m.type())) console.log(m.text().slice(0,2400)); if(m.type()==='error') errors.push(m.text())})
  page.on('pageerror',e=>{console.log(e.stack);errors.push(e.message)})
  await page.setContent('<body></body>')
  if(process.env.LEAN) await page.evaluate(()=>location.hash='lean')
  await page.addScriptTag({content:code})
  const model=await page.evaluate(()=>check.model)
  console.log(model)
  async function snap(name,settings={},dt=.016) {
    const r = await page.evaluate(([settings,dt])=>check.capture(settings,dt),[settings,dt])
    console.log(name,JSON.stringify(r))
    record[name]=r
    await page.screenshot({path:join(out,name+'.png')})
    assert.equal(r.glError,0)
    assert.ok(r.restored)
    assert.ok(r.colors>1)
    assert.deepEqual(errors,[])
    return r
  }
  await snap('base')
  await snap('clouds',{clouds:true})
  await snap('mask',{debug:6})
  await snap('shafts',{debug:7})
  await snap('paper',{paper:true,clouds:false,debug:0})
  await snap('eclipse',{palette:'eclipse'})
  await snap('ascii',{paper:false,ascii:true})
  await snap('layered',{clouds:true,paper:true})
  await page.evaluate(()=>{check.suite.configure({clouds:false,paper:false,ascii:false,impact:true,frames:3});check.suite.impact()})
  for(let i=1;i<=4;i++) await snap('hit'+i)
  await snap('wizard',{impact:false,build:true,spells:true})
  await page.evaluate(()=>{const s=check.suite;s.wizard.summon();s.wizard.charge();for(let i=0;i<58;i++)s.update(1/60)})
  await snap('spell')
  await page.evaluate(()=>check.suite.disable())
  await snap('restored')
  assert.equal(record.restored.hash,record.base.hash)
  for(const [k,r] of Object.entries(record)) if(!['base','hit4','restored'].includes(k)) assert.notEqual(r.hash,record.base.hash,k)
  assert.deepEqual(record.ascii.ids.map(v=>v.slice(0,2)),[[5,1],[99,2],[0,3],[5,2],[61,1],[5,1],[48,1]])
  assert.deepEqual([1,2,3,4].map(i=>record['hit'+i].frame),[1,2,3,0])
  assert.equal(record.hit4.hash,record.base.hash)
  assert.notEqual(record.paper.hash,record.eclipse.hash)
  assert.notEqual(record.hit1.hash,record.hit2.hash)
  const catalog=await page.evaluate(()=>check.catalogProbe())
  console.log('catalog',JSON.stringify(catalog))
  assert.deepEqual(catalog.failures,[])
  assert.deepEqual(catalog.wrongUV,[])
  assert.deepEqual(catalog.blank,[])
  assert.equal(catalog.wrongStrokes,0)
  assert.equal(catalog.shiftedWorld,0)
  assert.ok(catalog.shiftedUV>1000)
  assert.ok(catalog.recolored>10000)
  assert.equal(catalog.splitCells,0,'each cell must use a whole character from one technique')
  assert.ok(catalog.nativeCells>2000 && catalog.patternCells>2000)
  assert.equal(catalog.familyChanges[0],0)
  assert.ok(catalog.familyChanges.slice(1).every(n=>n>0),'non-stone families need their own alphabet at zero mix')
  assert.equal(catalog.glError,0)
  await page.evaluate(()=>{check.suite.dispose();check.renderer.dispose()})
  assert.deepEqual(errors,[])
  await writeFile(join(out,'graphics.json'), JSON.stringify({model,record,catalog},null,2))
} finally { await browser.close() }
