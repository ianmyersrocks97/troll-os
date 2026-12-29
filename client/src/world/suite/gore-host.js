import {gripOf} from '../../input/handGrip.js'

// No script execution, WASM instantiation, network subscription or offscreen
// buffers until the player explicitly spawns a dummy in Box World.
let loading
async function loadFactory() {
  if(loading)return loading
  loading=(async()=>{
    const payload=document.getElementById('optional-gore')?.content.textContent.trim()
    if(!payload)throw Error('Gore package missing from this build')
    const bytes=Uint8Array.fromBase64?.(payload) ?? Uint8Array.from(atob(payload),v=>v.charCodeAt(0))
    const code=await new Response(new Blob([bytes]).stream().pipeThrough(new DecompressionStream('gzip'))).arrayBuffer()
    const url=URL.createObjectURL(new Blob([code],{type:'text/javascript'}))
    try {
      await import(/* @vite-ignore */ url)
      if(!globalThis.TrollOSGore?.createGoreSystem)throw Error('Gore package could not start')
      return globalThis.TrollOSGore.createGoreSystem
    } finally { URL.revokeObjectURL(url) }
  })().catch(e=>{loading=null;throw e})
  return loading
}

// The demo exchanges anchor-local meters. The dummy's feet are the origin.
// Three and Unity both use +Y up. Reflect Z at this boundary in both directions.
export function relativeEvent(event,anchor,incoming=false) {
  const [x,y,z]=event.position, [nx,ny,nz]=event.normal
  const position=incoming?[anchor.x+x,anchor.y+y,anchor.z-z]:[x-anchor.x,y-anchor.y,anchor.z-z]
  return {...event,position,normal:[nx,ny,-nz]}
}

export function createGoreFunction({THREE:T,renderer,scene,camera,ground,transport,prepareScene,lean=false,
  changed=()=>{},factory=loadFactory,onStop=()=>{}}) {
  const point=new T.Vector3(), forward=point.clone(), anchor=point.clone(), torso=point.clone(), next=point.clone()
  const ray=new T.Raycaster(), ndc=new T.Vector2(), plane=new T.Plane(), grips={}
  const bounds=new T.Box3(), hit=new T.Vector3()
  let current=null, dummy=null, operation=0, busy=false, handsAt=0, received=0, emitted=0
  let feedback='Off'
  const notify=message=>{feedback=message;changed(message)}
  function release() {
    handsAt=0
    grips.right=grips.left='open'
    current?.setHands([])
  }
  function stop() {
    operation++
    busy=false
    release()
    current?.dispose()
    current=dummy=null
    onStop()
    notify('Off')
  }
  async function spawn() {
    let id=operation
    busy=true
    notify('Preparing dummy…')
    try {
      const create=await factory()
      if(operation!==id)return false
      camera.getWorldDirection(forward)
      forward.y=0
      if(forward.lengthSq()<.00001)forward.set(0,0,-1)
      next.copy(camera.position).addScaledVector(forward.normalize(),2.45)
      next.y=ground(next.x,next.z)
      // A new target at the same practice spot can keep its prepared hulls,
      // Rapier world, floor stains and one subscription. Moving the anchor
      // requires a new floor and a new coordinate frame for HIVE.
      if(current && next.distanceToSquared(anchor)<1e-6) {
        release()
        dummy=current.spawnDummy({position:anchor.toArray(),replacePieces:true})
        notify('Ready')
        return true
      }
      id=++operation
      anchor.copy(next)
      torso.copy(anchor)
      torso.y+=1.16
      current?.dispose()
      current=dummy=null
      const system=await create({THREE:T,renderer,scene,camera,transport,
        floorY:anchor.y,floorSize:12,quality:lean?'lean':'balanced',
        maxPieces:lean?24:60,fragmentTTL:lean?3:4.5,
        mapIncoming:msg=>relativeEvent(msg,anchor,true),
        sendEvent(event){if(id===operation) transport?.send(JSON.stringify(relativeEvent(event,anchor)))},
        onEvent(event){
          if(id!==operation)return
          if(event.source==='haunt_ar'){received++; notify('HIVE · '+event.type)}
          else emitted++
        },
        onError:()=>notify('Could not cut this surface')})
      if(id!==operation) {system.dispose();return false}
      current=system
      let ready
      const prepareFragments=prepareScene ? preview=>{ready=prepareScene(preview,camera)} : undefined
      dummy=current.spawnDummy({position:anchor.toArray(),prepareFragments})
      if(ready)await ready
      if(id!==operation)return false
      notify('Ready')
      return true
    } catch(error) {
      if(id===operation) {
        current?.dispose()
        current=dummy=null
        notify('Could not start physics')
        console.warn('Dummy setup failed',error.message)
      }
      return false
    } finally {
      if(id===operation){busy=false;changed(feedback)}
    }
  }
  function action(type) {
    if(type==='off')return stop()
    if(busy)return false
    if(type==='spawn')return spawn()
    if(!current || !dummy || !['gib','slice','carve','tear','splatter'].includes(type))return false
    point.copy(torso)
    if(type==='tear')point.x+=.58
    if(type==='carve')point.z+=.22
    const normal=type==='slice'?[.24,1,0]:type==='tear'?[1,.25,0]:[0,.6,1]
    const hit={type,target:dummy.id,position:point.toArray(),normal,force:12,gibCount:12}
    if(type==='carve') {
      const carved=current.carve({...hit,radius:.24})
      notify(carved?'Wound cut':'Spawn a fresh dummy')
      return carved
    }
    const result=current.trigger(hit)
    notify(type==='splatter'?'Splatter':result.detached?'Limb released':result.pieces ?
      result.pieces+' fragments':'Spawn a fresh dummy')
    return result
  }
  function hands(body) {
    if(!current || !body?.handLandmarks || !body.middle)return release()
    const gestures=[]
    camera.updateMatrixWorld()
    plane.setFromNormalAndCoplanarPoint(camera.getWorldDirection(forward),torso)
    for(const side of ['left','right']) {
      const lm=body.handLandmarks[side]
      const grip=gripOf(lm,grips[side])
      grips[side]=grip?.state ?? 'open'
      if(!grip)continue
      // readBody already mirrors X. Y is normalized to the input width.
      ndc.set(lm[4].x+lm[8].x-1,1-(lm[4].y+lm[8].y)*.5/body.middle)
      ray.setFromCamera(ndc,camera)
      if(!ray.ray.intersectPlane(plane,point) || point.distanceToSquared(torso)>36)continue
      point.y=Math.max(anchor.y+.035,point.y)
      gestures.push({id:side,pinching:grip.state==='pinch' || grip.state==='grab',position:point.toArray()})
    }
    current.setHands(gestures)
    handsAt=performance.now()
  }
  return {
    action,stop,hands,release,
    get active(){return !!current},
    get status(){return {active:!!current,busy,feedback,received,emitted,...current?.stats}},
    update(dt){
      if(!current)return
      if(handsAt && performance.now()-handsAt>300)release()
      current.update(dt)
    },
    composite(){return current?.composite() ?? false},
    aim(limit=3.5){
      if(!current || !dummy?.mesh.visible)return null
      camera.updateMatrixWorld()
      ray.setFromCamera(ndc.set(0,0),camera)
      if(!ray.ray.intersectBox(bounds.setFromObject(dummy.root),hit) ||
         hit.distanceToSquared(ray.ray.origin)>limit*limit)return null
      return hit.clone()
    },
    strike(at){
      if(!current || !dummy?.mesh.visible || !at || torso.distanceToSquared(at)>1.4)return false
      return action('gib')
    }
  }
}
