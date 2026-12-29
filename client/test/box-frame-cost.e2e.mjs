// Optional target-machine measurement. Times include CPU submission and GPU
// completion, excluding shader warm-up. The GPU memory counter is device-wide.
import {protectRoom} from './protect-room.mjs'
import assert from 'node:assert/strict'
import {mkdir,writeFile} from 'node:fs/promises'
import {join,resolve} from 'node:path'
import {execFileSync} from 'node:child_process'
import {pathToFileURL} from 'node:url'
import {cityRequire,pinned} from '../../scaffold/interface/grid05a/build.mjs'
pinned('package-lock.json')
const {chromium}=cityRequire('playwright')
const url=new URL(process.env.WORLD_URL || pathToFileURL(resolve(import.meta.dirname,'../WorldTree.local.html')))
url.searchParams.set('sandbox',1)
url.hash='dev'
const out=resolve(process.env.SUITE_PROOF || 'artifacts/visual-suite/timing')
await mkdir(out,{recursive:true})
function usedMiB(){
  try {return Number.parseFloat(execFileSync('nvidia-smi',['--query-gpu=memory.used','--format=csv,noheader,nounits'],{windowsHide:true,encoding:'utf8'}))}
  catch {return null}
}
const baseline=usedMiB()
const browser=await chromium.launch({channel:'chrome',args:['--disable-background-networking','--disable-extensions',
  '--use-angle=d3d11','--enable-gpu','--ignore-gpu-blocklist']})
const result={baselineMiB:baseline,width:1280,height:720,frames:{},errors:[]}
try {
  const page=await browser.newPage({viewport:{width:result.width,height:result.height},offline:url.protocol==='file:'})
  await protectRoom(page,url)
  page.on('pageerror',e=>result.errors.push(e.message))
  await page.goto(url.href,{waitUntil:'domcontentloaded',timeout:180000})
  await page.waitForFunction(()=>window.dev?.level==='base' && window.ready && dev.stage.post.look.uWarp.value<.001,null,{timeout:150000})
  result.device=await page.evaluate(()=>{
    const g=dev.stage.renderer.getContext(),e=g.getExtension('WEBGL_debug_renderer_info')
    return g.getParameter(e?e.UNMASKED_RENDERER_WEBGL:g.RENDERER)
  })
  for(const mode of ['standard','ascii','paper','pixel','hybrid','gore']){
    const measure=await page.evaluate(async mode=>{
      const {stage,suiteControls,gore}=dev
      const r=stage.renderer,g=r.getContext()
      suiteControls.configure({mode:mode==='gore'?'standard':mode})
      if(mode==='gore'){
        await gore.action('spawn')
        gore.action('gib')
      }
      const raf=()=>new Promise(done=>requestAnimationFrame(done))
      stage.resume()
      // Keep streaming / shader warmup separate from steady interactivity.
      const first=[]
      for(let i=0;i<(mode==='standard'?120:24);i++)first.push(await raf())
      const times=[]
      for(let i=0;i<=90;i++)times.push(await raf())
      stage.pause()
      const draw=()=>{
        if(mode==='gore')gore.update(1/60)
        stage.draw()
      }
      const tail=times.slice(1).map((t,i)=>t-times[i]).sort((a,b)=>a-b)
      draw()
      g.finish()
      const samples=[]
      for(let i=0;i<40;i++){
        const start=performance.now()
        draw()
        g.finish()
        samples.push(performance.now()-start)
      }
      samples.sort((a,b)=>a-b)
      const scene=stage.post.structureTarget
      return {warmupFrames:first.length-1,warmupMs:first.at(-1)-first[0],
        rafFPS:Math.round(1000*tail.length/(times.at(-1)-times[0])),rafMedian:tail[45],rafP95:tail[85],
        missedVsync:tail.filter(dt=>dt>22).length,
        frameMedian:samples[20],frameP95:samples[37],resolution:[scene.width,scene.height],
        draws:scene.worldDraws,geometry:r.info.memory.geometries,textures:r.info.memory.textures,
        shaders:r.info.programs.length,glError:g.getError(),gore:mode==='gore'?gore.status:null}
    },mode)
    measure.gpuMiB=usedMiB()
    result.frames[mode]=measure
    console.log(mode,JSON.stringify(measure))
    assert.equal(measure.glError,0)
  }
  await page.evaluate(()=>{dev.gore.stop();dev.suiteControls.configure({mode:'standard'})})
  result.deviceWideMaxMiB=Math.max(...Object.values(result.frames).map(m=>m.gpuMiB||0)) || null
  if(result.baselineMiB && result.deviceWideMaxMiB) {
    result.growthMiB=result.deviceWideMaxMiB-result.baselineMiB
    assert.ok(result.growthMiB<3072,'Device-wide memory growth exceeds the UI budget')
  }
  assert.deepEqual(result.errors,[])
} finally {
  await browser.close()
  await writeFile(join(out,'timing.json'),JSON.stringify(result,null,2)+'\n')
}
