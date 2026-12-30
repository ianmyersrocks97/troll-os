// Exercise the shipped CPU landmark worker on a generated canvas only.
import assert from 'node:assert/strict'
import {mkdir,writeFile} from 'node:fs/promises'
import {join,resolve} from 'node:path'
import {pathToFileURL} from 'node:url'
import {cityRequire,pinned} from '../../scaffold/interface/grid05a/build.mjs'
pinned('package-lock.json')
const out=resolve(process.env.SUITE_PROOF||'artifacts/visual-suite/box-camera')
await mkdir(out,{recursive:true})
const url=pathToFileURL(resolve(import.meta.dirname,'../WorldTree.local.html'))
url.searchParams.set('sandbox','1')
url.hash='dev'
const browser=await cityRequire('playwright').chromium.launch({channel:'chrome',
  args:['--disable-background-networking','--disable-extensions','--use-angle=d3d11','--enable-gpu','--ignore-gpu-blocklist']})
const report={runs:[],errors:[]}
try{
  const page=await browser.newPage({offline:true,viewport:{width:960,height:540},permissions:[]})
  page.on('pageerror',err=>report.errors.push(err.name))
  await page.addInitScript(()=>{
    const canvas=document.createElement('canvas')
    canvas.width=640
    canvas.height=480
    const ctx=canvas.getContext('2d')
    const media=navigator.mediaDevices??{}
    if(!navigator.mediaDevices)Object.defineProperty(navigator,'mediaDevices',{value:media})
    const tracks=[],workers=new Set()
    let timer,turn=0
    const metrics=window.probe={runs:[],clear:()=>clearInterval(timer),
      count:()=>({workers:workers.size,tracks:tracks.filter(t=>t.readyState==='live').length})}
    Object.defineProperty(media,'getUserMedia',{value:async options=>{
      if(options.audio!==false)throw Error('Audio forbidden')
      const run={start:performance.now(),poses:[],hand:0,latency:[],pending:0,maxPending:0,times:[]}
      metrics.runs.push(run)
      clearInterval(timer)
      timer=setInterval(()=>{
        ctx.fillStyle='#36445c'
        ctx.fillRect(0,0,640,480)
        ctx.fillStyle='#78ccf0'
        ctx.fillRect(++turn%500,40,35,28)
      },33)
      const stream=canvas.captureStream(30)
      tracks.push(...stream.getTracks())
      return stream
    }})
    window.Worker=class extends Worker{
      postMessage(data,...rest){
        if(data?.files && data.make){
          this.run=metrics.runs.at(-1)
          const run=this.run
          workers.add(this)
          this.addEventListener('message',({data:d})=>{
            if(d?.ready){
              run.models=d.ready
              run.readyMs=performance.now()-run.start
            }else if(d?.seen){
              run.latency.push(performance.now()-run.requestedAt)
              run.pending--
              run.poses.push(d.fresh)
              if(!d.fresh)run.hand++
            }
          })
        }else if(data?.picture && this.run){
          const run=this.run
          run.requestedAt=performance.now()
          run.maxPending=Math.max(run.maxPending,++run.pending)
          run.times.push(data.now)
        }
        return super.postMessage(data,...rest)
      }
      terminate(){workers.delete(this);return super.terminate()}
    }
  })
  await page.goto(url.href,{waitUntil:'domcontentloaded',timeout:180000})
  await page.waitForFunction(()=>window.ready && dev.level==='base',null,{timeout:180000})
  assert.equal(await page.evaluate(()=>probe.runs.length),0)
  for(let i=0;i<3;i++){
    if(i===2)await page.evaluate(()=>Object.defineProperty(HTMLVideoElement.prototype,'requestVideoFrameCallback',{value:undefined}))
    await page.evaluate(()=>dev.act.camera(true))
    await page.waitForFunction(()=>probe.runs.at(-1)?.latency.length>=12,null,{timeout:45000})
    const result=await page.evaluate(async useHide=>{
      if(useHide){
        Object.defineProperty(document,'hidden',{value:true,configurable:true})
        document.dispatchEvent(new Event('visibilitychange'))
        delete document.hidden
        document.dispatchEvent(new Event('visibilitychange'))
      }else await dev.act.camera(false)
      probe.clear()
      await new Promise(done=>setTimeout(done,200))
      return {...probe.runs.at(-1),...probe.count(),requests:probe.runs.length}
    },i===1 && process.env.BOX_PRISTINE!=='1')
    report.runs.push(result)
    assert.deepEqual(result.models,['face','pose','hand'])
    assert.equal(result.requests,i+1)
    assert.equal(result.tracks+result.workers,0)
    assert.equal(result.maxPending,1)
    assert(result.times.every((t,index)=>!index || t>result.times[index-1]))
    assert(result.poses.every((pose,index)=>pose===(index%2===0)))
  }
  assert.deepEqual(report.errors,[])
  report.pass=true
}finally{
  await writeFile(join(out,'box-camera.json'),JSON.stringify(report,null,2)+'\n')
  await browser.close()
}
console.log(JSON.stringify(report.runs.map(r=>({readyMs:r.readyMs,slowestMs:Math.max(...r.latency),hand:r.hand,frames:r.times.length}))))
