import assert from 'node:assert/strict'
import {mkdir, writeFile} from 'node:fs/promises'
import {join, resolve} from 'node:path'
import {pathToFileURL} from 'node:url'

process.env.CITY_ROOT ||= 'D:/hive-work/city-pin-b42edd3'
const {cityRequire,pinned} = await import('../../scaffold/interface/grid05a/build.mjs')
const {bundle} = await import('../../scaffold/interface/genesis/arena/build-arena.mjs')
const {chromium} = cityRequire('playwright')
pinned('package-lock.json')
const vite = await import(pathToFileURL(cityRequire.resolve('vite')))
const code = await bundle(vite,resolve(import.meta.dirname,'fixtures/cloud-benchmark-fixture.js'))
const proof = process.env.CLOUD_PROOF
if (proof) await mkdir(proof,{recursive:true})
const browser = await chromium.launch({channel:'chrome',args:['--disable-background-networking','--disable-extensions',
  ...(process.env.CPU_GL ? ['--use-angle=swiftshader','--enable-unsafe-swiftshader'] : ['--use-angle=d3d11','--enable-gpu','--ignore-gpu-blocklist'])
]})
try {
  const page = await browser.newPage({offline:true,viewport:{width:1080,height:720}})
  const errors = []
  page.on('pageerror',error => errors.push(error.message))
  page.on('console',message => { if(message.type()==='error') errors.push(message.text()) })
  await page.setContent('<body style="margin:0"></body>')
  await page.addScriptTag({content:code})
  const views = [
    {name:'desktop-forward',width:1280,height:800,lean:false,yaw:0},
    {name:'desktop-turn',width:1280,height:800,lean:false,yaw:.29},
    {name:'desktop-1080p',width:1920,height:1080,lean:false,yaw:0},
    {name:'lean-forward',width:1280,height:800,lean:true,yaw:0},
  ]
  const results = []
  for (const spec of views) {
    const result = await page.evaluate(async input => {
      const test = globalThis.cloudBenchmark(input)
      const {gl,render,view} = test
      const pix = gl.getExtension('WEBGL_debug_renderer_info')
      const device = gl.getParameter(pix ? pix.UNMASKED_RENDERER_WEBGL : gl.RENDERER)
      const timer = gl.getExtension('EXT_disjoint_timer_query_webgl2')
      const sleep = ms => new Promise(done => setTimeout(done,ms))
      const perBatch = 24, repeats = 9
      view(input.yaw)
      for(let i=0;i<14;i++) for (const variant of ['mesh','volume']) render(variant)
      gl.finish()
      async function fenceBatch(kind) {
        const start = performance.now()
        for(let i=0;i<perBatch;i++) render(kind)
        const fence = gl.fenceSync(gl.SYNC_GPU_COMMANDS_COMPLETE,0)
        gl.flush()
        const limit = start+4000
        try {
          while(performance.now()<limit) {
            const status=gl.clientWaitSync(fence,0,0)
            if(status===gl.ALREADY_SIGNALED || status===gl.CONDITION_SATISFIED) return (performance.now()-start)/perBatch
            if(status===gl.WAIT_FAILED) throw new Error('GPU fence failed')
            await sleep(1)
          }
          throw new Error('GPU fence timed out')
        } finally {
          gl.deleteSync(fence)
        }
      }
      async function queryBatch(kind) {
        const query=gl.createQuery()
        try {
          gl.beginQuery(timer.TIME_ELAPSED_EXT,query)
          for(let i=0;i<perBatch;i++) render(kind)
          gl.endQuery(timer.TIME_ELAPSED_EXT)
          gl.flush()
          const start=performance.now()
          while(performance.now()-start<4000) {
            if(gl.getParameter(timer.GPU_DISJOINT_EXT)) return null
            if(gl.getQueryParameter(query,gl.QUERY_RESULT_AVAILABLE)) return gl.getQueryParameter(query,gl.QUERY_RESULT)/1e6/perBatch
            await sleep(3)
          }
          return null
        } finally {
          gl.deleteQuery(query)
        }
      }
      async function measure(method) {
        const times={mesh:[],volume:[]}
        for(let i=0;i<repeats;i++) for (const kind of i%2 ? ['volume','mesh'] : ['mesh','volume']) {
          const ms=await method(kind)
          if(ms===null || !Number.isFinite(ms) || ms<=0) return null
          times[kind].push(ms)
        }
        return times
      }
      const gpu = timer ? await measure(queryBatch) : null
      const times = gpu || await measure(fenceBatch)
      const stats = samples => {
        const rounded = n => Number(n.toFixed(4))
        const sorted = samples.slice().sort((a,b)=>a-b)
        return {min:rounded(sorted[0]),median:rounded(sorted[4]),max:rounded(sorted[8]),batches:samples.map(rounded)}
      }
      const report = {device,mode:gpu?'GPU elapsed timer query':'fenced wall-clock including CPU submission',
        timerExtension:Boolean(timer),perBatch,repeats,cloudPass:test.passSize,shaftPass:test.shaftSize,marchSteps:test.steps,
        coverage:Object.fromEntries(['mesh','volume'].map(variant=>[variant,test.coverage(variant)])),
        ms:{mesh:stats(times.mesh),volume:stats(times.volume)},glError:gl.getError()}
      report.speedup=Number((report.ms.volume.median/report.ms.mesh.median).toFixed(3))
      globalThis.cloudProof = {capture: variation=>test.render(variation,false,null), dispose:test.dispose}
      return report
    },spec)
    assert.deepEqual(errors,[])
    assert.equal(result.glError,0)
    assert.ok(result.coverage.mesh[0]>.05)
    assert.ok(Math.abs(result.coverage.mesh[0]-result.coverage.volume[0])<.15,
      'Mesh and march should shade approximately the same amount of sky')
    assert.ok(Math.abs(result.coverage.mesh[1]-result.coverage.volume[1])<.025,
      'Mesh and march should have similar mean opacity')
    results.push({view:spec,...result})
    if (proof) {
      await page.setViewportSize({width:spec.width,height:spec.height})
      for (const variant of ['mesh','volume']) {
        await page.evaluate(variant=>globalThis.cloudProof.capture(variant),variant)
        await page.screenshot({path:join(proof,spec.name+'-'+variant+'.png')})
      }
    }
    await page.evaluate(()=>globalThis.cloudProof.dispose())
  }
  const report = {
    comparison:'Same static sky, foreground depth, bank placement, density atlas, camera, pass resolutions, shafts and composition. The fullscreen baseline integrates Beer–Lambert extinction with 3D noise in bounded intervals. Timing covers the cloud, shaft and composition passes and excludes world rendering, setup, shader compilation and readback.',
    samples:'Alternating variant order, 14 warm-up frames per variant, nine batches of 24 frames per variant. GPU queries are used when available. Fenced wall-clock timing includes CPU submission.',
    coverageFields:['fraction of output pixels with alpha > 25/255','mean alpha over the whole output'],
    results,
  }
  console.log(JSON.stringify(report,null,2))
  if (proof) await writeFile(join(proof,'cloud-benchmark.json'),JSON.stringify(report,null,2)+'\n')
} finally {
  await browser.close()
}
