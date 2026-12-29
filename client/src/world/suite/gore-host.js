import {gripOf} from '../../input/handGrip.js'
import {practiceRelay} from './haunt-practice.js'
import {actorGore} from './actor-gore.js'

// No script execution, WASM instantiation, network subscription or offscreen
// buffers until the player explicitly enables physics in Box World.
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

export function createGoreFunction({THREE:T,renderer,scene,camera,ground,transport,prepareScene,base,foes,lean=false,
  changed=()=>{},factory=loadFactory,onStop=()=>{}}) {
  const point=new T.Vector3(), forward=point.clone(), anchor=point.clone(), torso=point.clone(), next=point.clone()
  const ray=new T.Raycaster(), ndc=new T.Vector2(), plane=new T.Plane(), grips={}
  const bounds=new T.Box3(), hit=new T.Vector3()
  let current=null, dummy=null, operation=0, busy=false, handsAt=0, received=0, emitted=0
  let feedback='Off', actors=null
  const held={}, centre=new T.Vector2()
  // The practice extras: a solid block for craters, the dummy's own meshes for
  // aimed cuts, and one pointer hold for pulling limbs or smearing the floor.
  let block=null, parts=[], cuts=[], tracked=[], pull=null, grabbing=false
  const relay=practiceRelay(transport,()=>changed(feedback))
  const notify=message=>{feedback=message;changed(message)}
  function release() {
    handsAt=0
    grips.right=grips.left='open'
    held.right=held.left=null
    tracked=[]
    feed()
  }
  function feed() {
    current?.setHands(pull?.at?[...tracked,{id:'pointer',pinching:true,position:pull.at}]:tracked)
  }
  function drop() {
    if(!pull)return
    if(pull.marker)current?.untrack(pull.marker)
    pull=null
    feed()
  }
  function clearTargets() {
    for(const handle of cuts)handle.unregister()
    cuts=[];parts=[]
    if(!block)return
    block.handle.unregister()
    block.mesh.removeFromParent()
    block.mesh.geometry.dispose()
    block.mesh.material.dispose()
    block=null
  }
  // Level ground beside the dummy, on either side. A blocked spot gets no block.
  function placeBlock() {
    for(const side of [1,-1]) {
      const x=anchor.x-forward.z*1.35*side, z=anchor.z+forward.x*1.35*side
      if(Math.abs(ground(x,z)-anchor.y)>.1)continue
      const mesh=new T.Mesh(new T.BoxGeometry(.48,.88,.46),new T.MeshStandardMaterial({color:0x755040,roughness:.74}))
      mesh.name='Gore training block'
      mesh.position.set(x,anchor.y+.44,z)
      mesh.rotation.y=Math.atan2(-forward.x,-forward.z)
      mesh.castShadow=mesh.receiveShadow=true
      scene.add(mesh)
      block={mesh,handle:current.register({mesh})}
      return
    }
  }
  const clear=at=>!base?.sightClear || base.sightClear(ray.ray.origin,at)>=.98
  // The exact visible part under the reticle or pointer, not a bounding box.
  function aimed(at=centre,limit=6) {
    camera.updateMatrixWorld()
    ray.setFromCamera(at,camera)
    const found=ray.intersectObjects([...parts,block?.mesh].filter(m=>m?.visible),false)[0]
    if(!found || found.distance>limit || !clear(found.point))return null
    return {mesh:found.object,point:found.point,distance:found.distance,
      normal:found.face.normal.clone().transformDirection(found.object.matrixWorld)}
  }
  function dispose() {
    grabbing=false
    drop()
    release()
    clearTargets()
    actors?.dispose()
    actors=null
    current?.dispose()
    current=dummy=null
  }
  function stop() {
    operation++
    busy=false
    dispose()
    onStop()
    notify('Off')
  }
  async function spawn(world=false) {
    let id=operation
    busy=true
    notify(world?'Loading physics…':'Preparing dummy…')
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
      if(!world && dummy && next.distanceToSquared(anchor)<1e-6) {
        drop()
        release()
        clearTargets()
        dummy=current.spawnDummy({position:anchor.toArray(),replacePieces:true})
        parts=dummy.root?.children.filter(m=>m.isMesh) ?? []
        if(scene)placeBlock()
        notify('Ready')
        return true
      }
      id=++operation
      anchor.copy(next)
      torso.copy(anchor)
      torso.y+=1.16
      dispose()
      // Practice HIVE packets are dummy-relative. Keep sandbox combat local.
      const system=await create({THREE:T,renderer,scene,camera,transport:world?undefined:relay,
        floorY:anchor.y,floorSize:world?32:12,quality:lean?'lean':'balanced',
        maxPieces:lean?24:60,fragmentTTL:lean?3:4.5,
        mapIncoming:msg=>relativeEvent(msg,anchor,true),
        sendEvent(event){if(!world && id===operation) relay.send(relativeEvent(event,anchor))},
        onEvent(event){
          if(id!==operation)return
          if(event.source==='haunt_ar'){received++; notify((relay.paired?'HAUNT':'HIVE')+' · '+event.type)}
          else emitted++
        },
        onError:()=>notify('Could not cut this surface')})
      if(id!==operation) {system.dispose();return false}
      current=system
      if(world) {
        actors=actorGore({T,base,foes,camera,ground,lean,system,notify})
        notify('Monsters & NPCs')
        return true
      }
      let ready
      const prepareFragments=prepareScene ? preview=>{ready=prepareScene(preview,camera)} : undefined
      dummy=current.spawnDummy({position:anchor.toArray(),prepareFragments})
      if(ready)await ready
      if(id!==operation)return false
      parts=dummy.root?.children.filter(m=>m.isMesh) ?? []
      if(scene)placeBlock()
      notify('Ready')
      return true
    } catch(error) {
      if(id===operation) {
        dispose()
        notify('Could not start physics')
        console.warn('Physics setup failed',error.message)
      }
      return false
    } finally {
      if(id===operation){busy=false;changed(feedback)}
    }
  }
  function action(type,selection) {
    if(type==='off')return stop()
    if(busy)return false
    if(type==='spawn')return spawn()
    if(type==='actors')return actors?stop():spawn(true)
    if(type==='grab') {
      if(!current)return false
      grabbing=!grabbing
      if(!grabbing)drop()
      notify(!grabbing?'Grab off':actors?'Hold a limb and drag':'Hold a limb or the floor and drag')
      return true
    }
    if(!current || !['gib','slice','carve','tear','splatter'].includes(type))return false
    if(actors)return actors.action(type,selection)
    if(!dummy)return false
    const precise=aimedAction(type)
    if(precise)return precise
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
  // Fracture stays a whole-dummy effect. Slice and Tear take the limb aimed at.
  function aimedAction(type) {
    const at=aimed(), solid=!!at && at.mesh===block?.mesh
    if(!at || type==='splatter' || (solid?type==='tear':at.mesh===dummy.mesh || !['slice','tear'].includes(type)))return null
    const position=at.point.toArray(), normal=type==='slice'?[.24,1,0]:at.normal.toArray()
    if(type==='carve') {
      const carved=current.carve({target:block.handle.id,position,normal,radius:.17})
      notify(carved?'Crater cut':'Try another spot')
      return carved
    }
    if(type==='tear') {
      const result=current.trigger({type,target:dummy.id,position:at.mesh.getWorldPosition(point).toArray(),normal,force:12})
      if(result.detached)notify('Limb released')
      return result.detached?result:null
    }
    const handle=solid?block.handle:current.register({mesh:at.mesh})
    const result=current.trigger({type,target:handle.id,position,normal,force:12,gibCount:12})
    if(!solid) {
      if(result.pieces) {cuts.push(handle);current.untrack(at.mesh)}
      else handle.unregister()
    }
    notify(result.pieces?result.pieces+' fragments':'Try another angle')
    return result
  }
  /** Take hold at a screen point. False leaves the press to the game. */
  function grab(x=0,y=0) {
    if(!current || !grabbing || busy)return false
    drop()
    const at=new T.Vector2(x,y)
    if(actors) {
      const taken=actors.grab(at)
      if(!taken)return false
      camera.updateMatrixWorld()
      ray.setFromCamera(at,camera)
      const distance=taken.distanceTo(ray.ray.origin)
      pull={ndc:at,distance,offset:taken.clone().sub(ray.ray.at(distance,point))}
    } else {
      const found=aimed(at)
      if(found) {
        // Near the body, take the closest limb like a tracked hand does.
        if(found.mesh===block?.mesh)return false
        pull={ndc:at,distance:found.distance}
      } else {
        plane.set(next.set(0,1,0),-anchor.y)
        if(!ray.ray.intersectPlane(plane,point) || point.distanceTo(ray.ray.origin)>7 ||
          point.distanceTo(anchor)>5.5)return false
        point.y+=.09
        if(!clear(point))return false
        const marker=new T.Object3D()
        marker.position.copy(point)
        if(!current.track(marker,.76))return false
        pull={ndc:at,marker}
      }
    }
    movePull()
    if(pull.marker || current.stats.grabbed)return true
    pull=null
    feed()
    return false
  }
  function movePull() {
    camera.updateMatrixWorld()
    ray.setFromCamera(pull.ndc,camera)
    if(pull.marker) {
      plane.set(next.set(0,1,0),-anchor.y)
      if(ray.ray.intersectPlane(plane,point) && point.distanceTo(anchor)<=5.5)
        pull.marker.position.set(point.x,anchor.y+.09,point.z)
      return
    }
    ray.ray.at(pull.distance,point)
    if(pull.offset)point.add(pull.offset)
    if(!actors)point.y=Math.max(anchor.y+.035,point.y)
    pull.at=point.toArray()
    feed()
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
      const pinching=grip?.state==='pinch' || grip?.state==='grab'
      if(!pinching)held[side]=null
      if(!grip)continue
      // readBody already mirrors X. Y is normalized to the input width.
      ndc.set(lm[4].x+lm[8].x-1,1-(lm[4].y+lm[8].y)*.5/body.middle)
      ray.setFromCamera(ndc,camera)
      if(actors) {
        if(!pinching)continue
        if(!held[side]) {
          const at=actors.grab(ndc)
          if(!at)continue
          const surface=new T.Plane().setFromNormalAndCoplanarPoint(forward,at)
          if(!ray.ray.intersectPlane(surface,point))continue
          held[side]={surface,offset:at.sub(point)}
        }
        const {surface,offset}=held[side]
        if(ray.ray.intersectPlane(surface,point))gestures.push({id:side,pinching,position:point.add(offset).toArray()})
        continue
      }
      if(!ray.ray.intersectPlane(plane,point) || point.distanceToSquared(torso)>36)continue
      point.y=Math.max(anchor.y+.035,point.y)
      gestures.push({id:side,pinching:grip.state==='pinch' || grip.state==='grab',position:point.toArray()})
    }
    tracked=gestures
    feed()
    handsAt=performance.now()
  }
  return {
    action,stop,hands,release,grab,drop,
    drag(x,y){pull?.ndc.set(x,y)},
    get grabbing(){return grabbing},
    pair(code){if(dummy && !busy)relay.pair(code)},
    get active(){return !!current},
    get practicing(){return !!dummy},
    get status(){return {active:!!current,actors:!!actors,grabbing,pulling:!!pull,block:!!block?.mesh.visible,paired:relay.paired,pairLabel:relay.label,busy,feedback,received,emitted,...current?.stats,...actors?.stats}},
    actorTarget(limit=3.5){return actors?.pick(limit)},
    update(dt){
      if(!current)return
      if(handsAt && performance.now()-handsAt>300)release()
      if(pull)movePull()
      actors?.update(dt)
      current.update(dt)
    },
    composite(){return current?.composite() ?? false},
    aim(limit=3.5){
      if(!current || !dummy)return null
      const exact=aimed(centre,limit)
      if(exact)return exact.point
      if(!dummy.mesh.visible)return null
      camera.updateMatrixWorld()
      ray.setFromCamera(ndc.set(0,0),camera)
      if(!ray.ray.intersectBox(bounds.setFromObject(dummy.root),hit) ||
         hit.distanceToSquared(ray.ray.origin)>limit*limit)return null
      return hit.clone()
    },
    strike(at,passiveOnly=false){
      if(actors)return actors.strike(at,passiveOnly)
      if(!current || !dummy?.mesh.visible || !at || torso.distanceToSquared(at)>1.4)return false
      return action('gib')
    }
  }
}
