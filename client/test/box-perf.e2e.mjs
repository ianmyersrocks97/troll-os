// Profile the real one-file client. Test hooks stay out of the application.
// Usage: SUITE_PROOF=<fresh directory> [BOX_LEAN=1] node client/test/box-perf.e2e.mjs
import assert from 'node:assert/strict'
import {mkdir,readFile,writeFile} from 'node:fs/promises'
import {createHash} from 'node:crypto'
import {resolve,join} from 'node:path'
import {pathToFileURL} from 'node:url'
import {cityRequire,pinned} from '../../scaffold/interface/grid05a/build.mjs'

pinned('package-lock.json')
const pagePath=resolve(import.meta.dirname,'../WorldTree.local.html')
const url=pathToFileURL(pagePath)
url.searchParams.set('sandbox','1')
url.hash='dev'
const out=resolve(process.env.SUITE_PROOF||'artifacts/visual-suite/box-perf')
await mkdir(out,{recursive:true})
const lean=process.env.BOX_LEAN==='1'
const viewport=lean?{width:960,height:540}:{width:1280,height:720}
const report={html:createHash('sha256').update(await readFile(pagePath)).digest('hex'),viewport,errors:[],pictures:[],sampleCount:3}
const browser=await cityRequire('playwright').chromium.launch({channel:'chrome',
  args:['--use-angle=d3d11','--enable-gpu','--ignore-gpu-blocklist','--disable-background-networking','--disable-extensions']})
try {
  const page=await browser.newPage({viewport,hasTouch:lean,offline:true,deviceScaleFactor:1})
  page.on('pageerror',e=>report.errors.push(e.name))
  let phase='startup'
  page.on('console',e=>{
    if(/GL_INVALID|WebGL: INVALID|Failed to compile|WebGLProgram: Shader Error/.test(e.text()))
      report.errors.push({phase,message:e.text().slice(0,240)})
  })
  await page.addInitScript(()=>{
    if(navigator.mediaDevices)Object.defineProperty(navigator.mediaDevices,'getUserMedia',{value:async()=>{throw new Error('No camera in render tests')}})
    const stats=window.renderProbe={draws:0,links:0,compiles:0,upload:0,allocated:0,live:{},longTasks:[]}
    for(const name of ['Buffer','Texture','Framebuffer','Renderbuffer','Program','VertexArray'])stats.live[name]=0
    if(globalThis.PerformanceObserver?.supportedEntryTypes.includes('longtask'))
      new PerformanceObserver(list=>stats.longTasks.push(...list.getEntries().map(e=>Math.round(e.duration)))).observe({type:'longtask'})
    const proto=WebGL2RenderingContext.prototype
    const wrap=(key,track)=>{
      const real=proto[key]
      proto[key]=function(...args){
        const value=real.apply(this,args)
        track(args,value)
        return value
      }
    }
    for(const key of ['drawArrays','drawElements','drawArraysInstanced','drawElementsInstanced'])wrap(key,()=>stats.draws++)
    wrap('linkProgram',()=>stats.links++)
    wrap('compileShader',()=>stats.compiles++)
    for(const name of Object.keys(stats.live)){
      const owned=new WeakSet()
      wrap('create'+name,(_,obj)=>{if(obj){owned.add(obj);stats.live[name]++}})
      wrap('delete'+name,([obj])=>{if(owned.delete(obj))stats.live[name]--})
    }
    wrap('bufferData',([,array])=>{stats.allocated+=typeof array==='number'?array:array?.byteLength||0})
    wrap('bufferSubData',([,,array,start=0,count])=>{
      stats.upload+=count?count*array.BYTES_PER_ELEMENT:array.byteLength-start*(array.BYTES_PER_ELEMENT||1)
    })
  })
  await page.goto(url.href,{waitUntil:'domcontentloaded',timeout:180000})
  await page.waitForFunction(()=>window.ready && dev.level==='base' && dev.stage.post.look.uWarp.value<.001,null,{timeout:180000})
  report.bootstrap=await page.evaluate(()=>{
    const {stage}=dev,r=stage.renderer,gl=r.getContext(),ext=gl.getExtension('WEBGL_debug_renderer_info')
    const device=gl.getParameter(ext?ext.UNMASKED_RENDERER_WEBGL:gl.RENDERER)
    const frame=()=>new Promise(done=>requestAnimationFrame(done))
    const frames=async n=>{while(n-->0)await frame()}
    const snapshot=()=>({geometry:r.info.memory.geometries,textures:r.info.memory.textures,programs:r.info.programs.length,
      live:{...renderProbe.live},ratio:stage.ratio,buffer:[gl.drawingBufferWidth,gl.drawingBufferHeight]})
    const draw=()=>{
      const p=renderProbe
      const {draws,links,compiles,upload}=p
      const start=performance.now()
      stage.draw()
      gl.finish()
      return {draws:p.draws-draws,links:p.links-links,compiles:p.compiles-compiles,upload:p.upload-upload,
        ms:performance.now()-start,worldDraws:stage.post.structureTarget?.worldDraws,triangles:r.info.render.triangles}
    }
    window.perfTest={frame,frames,snapshot,draw}
    return {ms:performance.now(),device,lean:stage.lean,software:/swiftshader|llvmpipe|basic render/i.test(device),
      links:renderProbe.links,compiles:renderProbe.compiles,...snapshot()}
  })
  assert.equal(report.bootstrap.lean,lean,'A software renderer cannot stand in for full quality')
  phase='relight'
  report.relights=await page.evaluate(async()=>{
    const {stage,tree,realm,base}=dev
    const gl=stage.renderer.getContext()
    const places=[tree.place,realm.place,base.place]
    await perfTest.frames(30)
    stage.pause()
    const results=[]
    for(let i=0;i<7;i++){
      const before=renderProbe.links
      const old=places.map(p=>p.envTarget)
      gl.finish()
      const start=performance.now()
      for(const place of places)stage.light(place)
      await Promise.resolve()
      gl.finish()
      const fresh=places.map(p=>p.envTarget)
      results.push({ms:performance.now()-start,links:renderProbe.links-before,
        independent:new Set(fresh).size===3 && places.every((p,j)=>p.scene.environment===fresh[j].texture && old[j]!==fresh[j])})
    }
    return results
  })
  assert(report.relights.every(r=>r.independent))
  for(const spot of ['homestead','city','meadow']){
    phase=spot
    const record=await page.evaluate(async spot=>{
      const {stage,suiteControls}=dev
      const {frames,frame,snapshot,draw}=perfTest
      dev.teleport(spot)
      suiteControls.configure({mode:'standard',clouds:false,impact:false})
      stage.start()
      await frames(26)
      const times=[]
      let prior=await frame()
      for(let i=0;i<90;i++){
        const now=await frame()
        times.push(now-prior)
        prior=now
      }
      stage.pause()
      const draws=[]
      const r=stage.renderer
      const reset=r.info.autoReset
      r.info.autoReset=false
      try{
        draw()
        for(let i=0;i<3;i++){
          r.info.reset()
          draws.push(draw())
        }
      }finally{r.info.autoReset=reset}
      times.sort((a,b)=>a-b)
      return {spot,...snapshot(),draws,p50:times[45],p95:times[85],missed:times.filter(dt=>dt>22).length}
    },spot)
    report.pictures.push(record)
    await page.screenshot({path:join(out,spot+'.png')})
  }
  phase='effects'
  report.effects=await page.evaluate(async()=>{
    const {suiteControls,stage,base}=dev
    const {snapshot,draw,frame}=perfTest
    const gl=stage.renderer.getContext()
    const clouds=[],cycles=[]
    for(let i=0;i<=20;i++){
      suiteControls.configure({mode:'paper',clouds:true,impact:false})
      const start=performance.now()
      const result=draw()
      clouds.push({...result,total:performance.now()-start})
      suiteControls.configure({clouds:false})
      draw()
      if(i%5===0)cycles.push({phase:'paper',index:i,...snapshot()})
    }
    for(let i=0;i<20;i++){
      dev.setBiome('xenon_crystal')
      dev.setTimeOfDay('night')
      suiteControls.configure({mode:i%2?'pixel':'hybrid'})
      draw()
      dev.setBiome('classic')
      dev.setTimeOfDay('day')
      suiteControls.configure({mode:'standard'})
      await frame()
      draw()
      cycles.push({phase:'standard',index:i,...snapshot()})
    }
    await new Promise(done=>setTimeout(done,300))
    draw()
    const status=gl.getError()
    return {first:clouds.shift(),repeats:clouds,cycles,settled:snapshot(),status}
  })
  assert.equal(report.effects.status,0)
  phase='resize'
  report.resizes=[]
  for(const size of [{width:390,height:844},{width:844,height:390},viewport]){
    await page.setViewportSize(size)
    const record=await page.evaluate(()=>{
      const {stage}=dev
      stage.resize()
      perfTest.draw()
      const vm=stage.viewmodel
      return {aspect:stage.camera.aspect,hands:vm.camera.aspect,fov:vm.camera.fov,
        projection:vm.camera.projectionMatrix.toArray(),...perfTest.snapshot()}
    })
    report.resizes.push(record)
    await page.screenshot({path:join(out,'size-'+size.width+'.png')})
  }
  phase='restore'
  report.restore=await page.evaluate(async()=>{
    const {stage,suiteControls}=dev
    const cases=[]
    for(const enabled of [false,true]){
      suiteControls.configure({clouds:enabled,mode:'standard'})
      perfTest.draw()
      const released=stage.yield()
      const restored=await stage.resume()
      stage.pause()
      perfTest.draw()
      const gl=stage.renderer.getContext()
      const clouds=dev.suite.effects.status.clouds
      suiteControls.configure({clouds:true})
      perfTest.draw()
      const active=dev.suite.effects.status.clouds
      suiteControls.configure({clouds:false})
      perfTest.draw()
      cases.push({enabled,released,restored,clouds,active,aspect:stage.camera.aspect,hands:stage.viewmodel.camera.aspect,
        status:gl.getError(),lost:gl.isContextLost()})
    }
    return cases
  })
  report.longTasks=await page.evaluate(()=>renderProbe.longTasks)
  assert.deepEqual(report.errors,[])
  for(const test of report.restore){
    assert(test.released && test.restored && !test.lost && test.active)
    assert.equal(test.enabled,test.clouds)
    assert.equal(test.status,0)
  }
  // The baseline intentionally records the old aspect discrepancy for comparison.
  if(process.env.BOX_PRISTINE!=='1'){
    for(const r of [...report.resizes,...report.restore])assert.equal(r.aspect,r.hands,'Hand camera projection is stale')
  }
  report.pass=true
}finally{
  await writeFile(join(out,'box-perf.json'),JSON.stringify(report,null,2)+'\n')
  await browser.close()
}
console.log(JSON.stringify({device:report.bootstrap.device,lean,links:report.relights.map(r=>r.links),
  draws:report.pictures.map(x=>[x.spot,x.draws[0].draws]),pass:report.pass}))
