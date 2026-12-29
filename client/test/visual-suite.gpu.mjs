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
    assert.equal(r.worldDraws,1,'one and only one world draw of the shared brick in '+name)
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
  await snap('layered',{clouds:true,mode:'hybrid'})
  const isolation=await page.evaluate(()=>{
    const go=(mode,changes={})=>check.capture({mode,clouds:false,...changes},0)
    // Allow D3D11 to finish optimizing each shader before the exact hash
    // comparisons. Even consecutive unmodified Paper frames can differ by 1.
    for(let i=0;i<4;i++) {go('paper');go('pixel');go('ascii')}
    const a=go('paper'), b=go('pixel'), before=go('ascii')
    go('hybrid',{cell:31,structuralMix:0,glyphOverride:{row:5,scale:.16,density:.92}})
    const after=go('ascii'), c=go('pixel',{ascii:true}), d=go('paper',{pixelArt:true,ascii:true})
    const base=go('standard',{ascii:true,paper:true,resetGlyph:'all',cell:8,structuralMix:1})
    return {paper:[a.hash,d.hash],pixel:[b.hash,c.hash],ascii:[before.hash,after.hash],base:base.hash}
  })
  console.log('isolation',JSON.stringify(isolation))
  assert.equal(isolation.base,record.base.hash)
  assert.equal(...isolation.paper)
  assert.equal(...isolation.pixel)
  assert.notEqual(...isolation.ascii)
  await page.evaluate(()=>{check.suite.configure({clouds:false,paper:false,ascii:false,impact:true,frames:3});check.suite.impact()})
  for(let i=1;i<=4;i++) await snap('hit'+i)
  await snap('wizard',{impact:false,build:true,spells:true})
  await page.evaluate(()=>{const s=check.suite;s.wizard.summon();s.wizard.charge();for(let i=0;i<58;i++)s.update(1/60)})
  await snap('spell')
  await snap('spell-ascii',{mode:'ascii'},0)
  await snap('spell-pixel',{mode:'pixel'},0)
  await snap('spell-hybrid',{mode:'hybrid'},0)
  await page.evaluate(()=>check.suite.disable())
  await snap('restored')
  assert.equal(record.restored.hash,record.base.hash)
  for(const [k,r] of Object.entries(record)) if(!['base','hit4','restored'].includes(k)) assert.notEqual(r.hash,record.base.hash,k)
  assert.deepEqual(record.ascii.ids.map(v=>v.slice(0,2)),[[5,0],[299,0],[-2,1],[205,0],[61,0],[5,0],[48,0]])
  assert.deepEqual([1,2,3,4].map(i=>record['hit'+i].frame),[1,2,3,0])
  assert.equal(record.hit4.hash,record.base.hash)
  assert.notEqual(record.paper.hash,record.eclipse.hash)
  assert.notEqual(record.hit1.hash,record.hit2.hash)
  const catalog=await page.evaluate(()=>check.catalogProbe())
  console.log('catalog',JSON.stringify(catalog))
  assert.deepEqual(catalog.failures,[])
  assert.deepEqual(catalog.listeners,[1,0,1,0],'One lifecycle binding per material with immediate proxy cleanup')
  assert.deepEqual(catalog.wrongUV,[])
  assert.deepEqual(catalog.blank,[])
  assert.ok(catalog.projectionStable)
  assert.ok(catalog.weightChanges>5000,'Structural alphabets must respond to lighting through character choice')
  assert.equal(catalog.shiftedWorld,0)
  assert.ok(catalog.shiftedUV>1000)
  assert.ok(catalog.recolored>10000)
  assert.ok(catalog.fromNative>5000 && catalog.fromPattern>5000)
  assert.ok(catalog.familyChanges.every(n=>n>0),'the projected renderer retains per-material scale in all six families')
  assert.equal(catalog.glError,0)
  await page.evaluate(()=>check.suite.dispose())
  assert.deepEqual(errors,[])
  const projection=await page.evaluate(()=>check.projectionProbe())
  const hybrid=await page.evaluate(()=>check.hybridProbe())
  console.log(JSON.stringify({projection,hybrid}))
  assert.ok(projection.tests>350 && projection.uvTests>175)
  assert.ok(projection.maxError<.004,'sampled projection must agree with the actual mesh intersections')
  for(const s of projection.distance) {
    assert.ok(Math.abs(s.lod-s.expected)<.07,'octave choice at '+s.z+' meters')
    assert.ok(s.ink>4000,'distant symbols lost at '+s.z+' meters')
  }
  assert.equal(projection.normal,projection.neighbor)
  assert.notEqual(projection.normal,projection.edited)
  assert.equal(projection.normal,projection.restored)
  assert.ok(Math.abs(projection.solidDensity-.92)<.003)
  assert.equal(projection.leakedInk,0)
  assert.equal(projection.glError,0)
  for(const [i,{histogram,ink,interior,misdirected,compared}] of projection.strokes.entries()){
    const strokes=i===0?[124,45]:[47,92]
    assert.equal(interior,0,'A flat surface has no contours')
    assert.ok(compared>500 && misdirected<.025*compared,'Each individual side needs the correct diagonal sign')
    let wrong=0,total=0
    for(const [code,count] of Object.entries(histogram)){
      total+=count
      if(!strokes.includes(+code))wrong+=count
    }
    for(const code of strokes)assert.ok(ink[code]>20,'Visible edge strokes for '+code)
    assert.ok(total>250 && wrong<.05*total,'Contours must follow the projected tangent '+JSON.stringify(histogram))
  }
  assert.deepEqual(hybrid.layers.auto,hybrid.layers.ascii)
  assert.deepEqual(hybrid.layers.object,hybrid.layers.paper)
  assert.deepEqual(hybrid.layers.skip,hybrid.layers.standard)
  assert.equal(new Set(Object.values(hybrid.layers).map(c=>c.join(','))).size,4)
  assert.deepEqual(hybrid.cleared,[0,0,0,0])
  assert.equal(hybrid.glError,0)
  assert.deepEqual(errors,[])
  await page.evaluate(()=>check.renderer.dispose())
  await writeFile(join(out,'graphics.json'), JSON.stringify({model,record,catalog,projection,hybrid,isolation},null,2))
} finally { await browser.close() }
