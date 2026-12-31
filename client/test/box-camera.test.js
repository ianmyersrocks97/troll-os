// Fake the camera and clocks, never ask a device for access.
import test from 'node:test'
import assert from 'node:assert/strict'
import {createCombatCamera} from '../src/input/combatTracker.js'

const flush = async () => { for (let i=0;i<6;i++) await Promise.resolve() }

async function fixture(options, exercise) {
  let serial=0, grant, releaseBitmap, worker, script
  const timers=new Map(), raf=new Map(), frames=new Map(), urls=new Set(), ended=new Set()
  const installed=[], pictures=[], bodies=[], hands=[], ends=[], times=[], workers=[], boots=[]
  const install=(obj,key,value)=>{
    const old=Object.getOwnPropertyDescriptor(obj,key)
    Object.defineProperty(obj,key,{value,configurable:true})
    installed.push(()=>old ? Object.defineProperty(obj,key,old) : delete obj[key])
  }
  const register=(map,callback)=>{map.set(++serial,callback);return serial}
  const track={stops:0,stop(){this.stops++},
    addEventListener(_,fn){ended.add(fn)},removeEventListener(_,fn){ended.delete(fn)}}
  const media={getTracks:()=>[track],getVideoTracks:()=>[track]}
  const video={videoWidth:640,videoHeight:480,currentTime:0,readyState:3,
    play:async()=>{if(options.playStall) await new Promise(()=>{})}}
  if(!options.fallback){
    video.requestVideoFrameCallback=fn=>register(frames,fn)
    video.cancelVideoFrameCallback=id=>frames.delete(id)
  }
  install(globalThis,'navigator',{mediaDevices:{async getUserMedia({audio}){
    assert.equal(audio,false)
    if(options.denied) throw new DOMException('Denied','NotAllowedError')
    if(options.permission) return new Promise(resolve=>{grant=()=>resolve(media)})
    return media
  }}})
  install(globalThis,'document',{createElement:()=>video})
  install(globalThis,'setTimeout',(fn,ms)=>register(timers,{fn,ms}))
  install(globalThis,'clearTimeout',key=>timers.delete(key))
  install(globalThis,'requestAnimationFrame',fn=>register(raf,fn))
  install(globalThis,'cancelAnimationFrame',key=>raf.delete(key))
  install(URL,'createObjectURL',blob=>{script=blob;const url='blob:'+ ++serial;urls.add(url);return url})
  install(URL,'revokeObjectURL',url=>assert(urls.delete(url)))
  install(globalThis,'createImageBitmap',()=>{
    if(options.throwBitmap) throw Error('camera lost')
    if(options.rejectBitmap) return Promise.reject(Error('failed'))
    const picture={source:video.currentTime,closed:0,close(){this.closed++}}
    pictures.push(picture)
    if(options.waitBitmap) return new Promise(resolve=>{releaseBitmap=()=>resolve(picture)})
    return Promise.resolve(picture)
  })
  const pose=options.pose!==false
  install(globalThis,'Worker',class {
    constructor(){worker=this;workers.push(this);this.stops=0;this.turn=0}
    postMessage(d,transfers){
      if(d.files){
        boots.push(d)
        if(!options.bootStall) this.onmessage({data:{ready:pose?['face','pose','hand']:['hand']}})
        return
      }
      if(options.throwTransfer) throw Error('transfer')
      assert.equal(transfers[0],d.picture)
      times.push(d.now)
      this.reply=()=>{
        d.picture.close()
        this.onmessage?.({data:{now:d.now,aspect:d.aspect,fresh:pose && !(this.turn++%2),seen:{hand:{}}}})
      }
      if(!options.silent) this.reply()
    }
    terminate(){this.stops++}
  })
  const cam=createCombatCamera({offlineFiles:{available:true,read:()=>({module:new Uint8Array([1,2])})},
    onBody:(_,t,fresh)=>bodies.push([t,fresh]),onHand:(_,ms)=>{hands.push(ms);if(options.stopOnHand)cam.stop()},onEnd:e=>ends.push(e.message)})
  let previous=-1
  async function tick(i,hz=30){
    const frame=Math.floor(i*hz/60), now=i*1000/60
    video.currentTime=frame/Math.max(hz,1)
    if(frame!==previous){
      previous=frame
      for(const [id,fn] of [...frames]){
        frames.delete(id)
        fn(now,{presentedFrames:frame+1,mediaTime:video.currentTime})
      }
    }
    for(const [id,fn] of [...raf]){raf.delete(id);fn(now)}
    await flush()
  }
  function timeout(ms){
    assert.equal(timers.size,1)
    const [[id,timer]]=timers
    assert.equal(timer.ms,ms)
    timers.delete(id)
    timer.fn()
  }
  try{
    await exercise({cam,tick,timeout,timers,frames,raf,pictures,bodies,hands,ends,times,urls,track,ended,boots,
      worker:()=>worker,script:()=>script,grant:()=>grant(),releaseBitmap:()=>releaseBitmap()})
  }finally{
    cam.stop()
    for(const restore of installed.reverse())restore()
  }
  assert.equal(timers.size+frames.size+raf.size+urls.size+ended.size,0)
  assert.equal(cam.pending||cam.on||cam.head,false)
  assert(workers.every(w=>w.stops===1))
}

test('60 Hz sampling preserves the full 30 Hz camera cadence with no repeats or queue', async()=>{
  for(const fallback of [false,true])for(const [hz,pose,count] of [[30,true,200],[10,true,101],[15,false,151],[0,true,1]]){
    await fixture({fallback,pose},async({cam,tick,pictures,times,bodies,hands})=>{
      assert(await cam.start())
      for(let i=1;i<=600;i++) await tick(i,hz)
      const seen=new Set(pictures.map(p=>p.source))
      assert.equal(pictures.length,seen.size)
      assert(Math.abs(pictures.length-count)<=1,`${hz} Hz: ${pictures.length}`)
      assert(pictures.every(p=>p.closed===1))
      assert.equal(times.length,bodies.length)
      assert(times.every((t,i)=>!i || t-times[i-1]>=(pose?50:32)))
      assert(bodies.every(([t,fresh],i)=>t===times[i]/1000 && fresh===(pose&&!(i%2))))
      assert.equal(hands.length,pose?Math.floor(times.length/2):times.length)
      console.log({fallback,hz,pose,captures:pictures.length,distinct:seen.size})
    })
  }
})

test('only one outstanding picture, latest frame wins after slow inference and no stale reply survives restart',async()=>{
  await fixture({silent:true},async({cam,tick,worker,bodies,pictures,ends,timers,frames,raf})=>{
    await cam.start()
    for(let i=1;i<=60;i++)await tick(i)
    assert.equal(pictures.length,1)
    const old=worker().onmessage, late=worker().onmessageerror, timer=[...timers.values()][0]
    const frame=[...frames.values()][0], animation=[...raf.values()][0]
    worker().reply()
    await tick(61)
    assert.equal(pictures.length,2)
    assert.equal(pictures[1].source,1)
    assert.equal(bodies.length,1)
    cam.stop()
    await cam.start()
    frame(0,{presentedFrames:900})
    animation(1)
    timer.fn()
    late()
    old({data:{error:'late'}})
    old({data:{now:50,fresh:false,seen:{hand:{}}}})
    assert.equal(bodies.length,1)
    assert.equal(ends.length,0)
    assert.equal(frames.size,1)
    assert.equal(raf.size,1)
    await tick(4)
    assert.equal(pictures.length,3)
    assert.equal(cam.on,true)
  })
})

test('a camera stopped by the hand callback sends no body for that picture',async()=>{
  await fixture({stopOnHand:true},async({cam,tick,bodies,hands,ends})=>{
    await cam.start()
    for(let i=1;i<=20;i++)await tick(i)
    assert.equal(hands.length,1)
    assert(bodies.every(([t])=>t<hands[0]/1000))
    assert.equal(ends.length,0)
  })
})

test('permission is unbounded, a late grant is released, denial is returned once',async()=>{
  await fixture({permission:true},async({cam,grant,timers,track,ends})=>{
    const start=cam.start()
    assert.equal(cam.pending,true)
    assert.equal(timers.size,0)
    cam.stop()
    grant()
    assert.equal(await start,false)
    assert.equal(track.stops,1)
    assert.deepEqual(ends,[])
  })
  await fixture({denied:true},async({cam,ends})=>{
    await assert.rejects(cam.start(),{name:'NotAllowedError'})
    assert.equal(cam.pending,false)
    assert.deepEqual(ends,[])
  })
})

test('startup, playback and processing stalls end once and free every listener, camera and worker',async()=>{
  for(const option of ['bootStall','playStall','silent','waitBitmap','source','unplug','messageError','throwTransfer','throwBitmap','rejectBitmap']){
    await fixture({[option]:true}, async({cam,tick,timeout,worker,ended,track,pictures,ends,urls,releaseBitmap})=>{
      const start=cam.start()
      await flush()
      const unplug=[...ended][0], error=worker().onmessageerror
      if(option==='bootStall'||option==='playStall'){
        timeout(30000)
        assert.equal(await start,false)
      }else{
        assert(await start)
        await tick(3)
        if(option==='unplug') unplug()
        else if(option==='messageError') error()
        else if(['silent','waitBitmap','source'].includes(option))timeout(6000)
        if(option==='waitBitmap'){
          releaseBitmap()
          await flush()
        }
      }
      unplug()
      error()
      assert.equal(ends.length,1,option)
      assert.equal(track.stops,1)
      assert.equal(ended.size+urls.size,0)
      assert.equal(cam.on,false)
      if(['throwTransfer','waitBitmap','source'].includes(option))assert.equal(pictures[0].closed,1)
    })
  }
})

test('a stopped boot or bitmap never dispatches to its replacement',async()=>{
  for(const option of ['bootStall','playStall','waitBitmap']){
    const config={[option]:true}
    await fixture(config,async({cam,tick,releaseBitmap,pictures,bodies,ends,urls,track})=>{
      const start=cam.start()
      await flush()
      if(option==='waitBitmap'){
        assert(await start)
        await tick(3)
      }
      cam.stop()
      if(option!=='waitBitmap')assert.equal(await start,false)
      config[option]=false
      assert(await cam.start())
      if(option==='waitBitmap'){
        releaseBitmap()
        await flush()
        assert.equal(pictures[0].closed,1)
      }
      assert.equal(track.stops,1)
      assert.equal(ends.length+bodies.length+urls.size,0)
      await tick(6)
      assert.equal(bodies.length,1)
    })
  }
})

test('worker code always closes transferred bitmaps, including a throwing detector',async()=>{
  await fixture({},async({cam,script,boots})=>{
    await cam.start()
    const source=await script().text()
    const responses=[]
    // Run the actual bundled worker with a local in-memory detector substitute.
    const message=Function('postMessage','let onmessage;\n'+source+'\nreturn onmessage')(data=>responses.push(data))
    const module='data:text/javascript,'+encodeURIComponent(
      'export const HandLandmarker={createFromOptions:async()=>({detectForVideo(picture){if(picture.fail) throw Error("detector failed");return {landmarks:[]}}})}')
    await message({data:{make:boots[0].make,files:{module,loader:'local',wasm:'local',hand:'local'}}})
    assert.deepEqual(responses[0],{ready:['hand']})
    for(const fail of [false,true]){
      const picture={fail,closed:0,close(){this.closed++}}
      await message({data:{picture,now:50,aspect:4/3}})
      assert.equal(picture.closed,1)
      assert.equal(responses.at(-1).error,fail?'detector failed':undefined)
    }
  })
})
