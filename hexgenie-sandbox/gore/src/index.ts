import {createHiveGoreBridge,parseGoreEvent} from './network/HiveGoreReceiver.ts'
import type {GoreEvent,Transport,Trigger,Vec3} from './network/HiveGoreReceiver.ts'
import {DestructionManager,makeInternalGore} from './physics/DestructionManager.ts'
import {RagdollGoreSystem} from './physics/RagdollGoreSystem.ts'
import {BloodFluidManager} from './vfx/BloodFluidManager.ts'
import {makeDummy} from './fixtures/Dummy.ts'

export {isWatertight} from './physics/DestructionManager.ts'
export {parseGoreEvent} from './network/HiveGoreReceiver.ts'
export type {GoreEvent,Trigger,Vec3}

type Registration={
  id?:string
  mesh?:any
  outerMaterial?:any
  limbs?:Parameters<RagdollGoreSystem['register']>[1]
}
type Hand=Parameters<RagdollGoreSystem['setHands']>[0][number]
type Options={
  THREE:any
  renderer?:any
  scene:any
  camera?:any
  composer?:any
  transport?:Transport
  sendEvent?:(event:GoreEvent)=>void
  onEvent?:(event:GoreEvent)=>void
  mapIncoming?:(event:GoreEvent)=>Pick<GoreEvent,'position'|'normal'>
  floorY?:number
  floorSize?:number
  maxPieces?:number
  fragmentTTL?:number
  quality?:'balanced'|'lean'
  onError?:(problem:unknown)=>void
}

let rapierInit:Promise<any>|undefined
function loadPhysics() {
  return rapierInit ??= import('@dimforge/rapier3d-compat').then(async module=>{
    const lib=module.default ?? module
    await lib.init()
    return lib
  }).catch(error=>{ rapierInit=undefined; throw error })
}

export async function createGoreSystem({
  THREE:T,renderer,scene,camera,composer,transport,sendEvent,onEvent,mapIncoming,
  floorY=0,floorSize=20,maxPieces=72,fragmentTTL=4.5,quality='balanced',onError
}:Options) {
  if(!T || Number(T.REVISION)!==187 || !scene?.isScene) throw new TypeError('Gore requires the host Three.js r187 scene')
  if(renderer && (!renderer.isWebGLRenderer || !camera?.isCamera))
    throw new TypeError('Gore VFX requires the host WebGL renderer and camera')
  if(![floorY,floorSize,fragmentTTL,maxPieces].every(Number.isFinite)) throw new TypeError('Gore limits must be finite')
  const rapier=await loadPhysics()
  const world=new rapier.World({x:0,y:-9.81,z:0})
  const group=new T.Group()
  group.name='Gore effects'
  scene.add(group)
  const ground=world.createRigidBody(rapier.RigidBodyDesc.fixed().setTranslation(0,floorY-.16,0))
  world.createCollider(rapier.ColliderDesc.cuboid(120,.16,120).setFriction(.78),ground)
  const inner=makeInternalGore(T)
  const fluids=renderer ? new BloodFluidManager(T,renderer,group,camera,{floorY,floorSize,quality}) : null
  const registered=new Map<string,Registration>()
  const hiddenByGib=new Map<string,{object:any,visible:boolean}[]>()
  let handles=0,accumulator=0,disposed=false,remoteDepth=0
  let dummy:{id:string;dispose:()=>void}|null=null
  const destruction=new DestructionManager(T,rapier,world,group,inner.material,{
    maxPieces,ttl:fragmentTTL,onFragment:object=>fluids?.track(object,1,0x8a0303),onRecycle:object=>fluids?.untrack(object)
  })
  const ragdoll=new RagdollGoreSystem(T,rapier,world,group,({position,normal,force,object})=>{
    fluids?.track(object,1,0x8a0303)
    fluids?.splatter(new T.Vector3(...position),new T.Vector3(...normal),force)
    if(!remoteDepth) bridge.emit({type:'tear',position,normal,force})
  })
  const bridge=createHiveGoreBridge({
    transport,sendEvent,onEvent,onRemote(event){
      remoteDepth++
      try { perform({...event,...mapIncoming?.(event)},false) }
      finally { remoteDepth-- }
    }
  })
  const composerPass=fluids ? {
    enabled:true, needsSwap:true, clear:false, renderToScreen:false,
    setSize(){},
    render(r:any,write:any,read:any) {
      if(!fluids.screen) {
        // A disabled pass will be skipped by EffectComposer next frame.
        this.enabled=false
        return
      }
      fluids.composite({source:read.texture,target:this.renderToScreen?null:write})
    }
  } : null
  if(composer && composerPass) {
    composerPass.enabled=false
    composer.addPass(composerPass)
  }
  function requireActive() {
    if(disposed) throw new Error('Gore system is disposed')
  }
  function register(input:Registration) {
    requireActive()
    const id=input.id ?? 'gore-'+(++handles)
    if(!id || registered.has(id) || (!input.mesh && !input.limbs?.length)) throw new TypeError('Gore registration requires a unique ID and a mesh or limbs')
    try {
      const watertight=input.mesh ? destruction.register(id,input.mesh,input.outerMaterial) : null
      if(input.limbs?.length) ragdoll.register(id,input.limbs)
      registered.set(id,input)
      return {id,watertight,unregister:()=>unregister(id)}
    } catch(error) {
      ragdoll.unregister(id)
      destruction.unregister(id)
      throw error
    }
  }
  function unregister(id:string) {
    if(!registered.delete(id)) return false
    for(const part of ragdoll.limbs.values()) if(part.owner===id)
      fluids?.untrack(part.config.detachedVisual ?? part.config.object)
    ragdoll.unregister(id)
    for(const p of hiddenByGib.get(id) ?? []) p.object.visible=p.visible
    hiddenByGib.delete(id)
    destruction.unregister(id)
    return true
  }
  function spawnDummy({position=[0,floorY,0],replacePieces=false,prepareFragments}:{
    position?:Vec3,replacePieces?:boolean,prepareFragments?:(preview:any)=>void
  }={}) {
    requireActive()
    if(!Array.isArray(position) || position.length!==3 || !position.every(Number.isFinite))
      throw new TypeError('Dummy position must be a finite vector')
    if(dummy) {
      if(replacePieces) destruction.recycleOwner(dummy.id)
      unregister(dummy.id)
      dummy.dispose()
      dummy=null
    }
    const model=makeDummy(T,scene,position)
    try {
      const handle=register({mesh:model.mesh,limbs:model.limbs})
      dummy={id:handle.id,dispose:model.dispose}
      fluids?.setFloorCenter(position[0],position[2])
      try {
        if(destruction.prepareDemo(handle.id,renderer,scene,prepareFragments)) fluids?.prepareDemo()
      } catch(error) { onError?.(error) }
      if(composerPass && fluids?.warmScreenPresent) composerPass.enabled=true
      return {...handle,root:model.root,mesh:model.mesh}
    } catch(error) {
      model.dispose()
      throw error
    }
  }
  function perform(value:Trigger,local:boolean,gibCount=12) {
    const valid=parseGoreEvent({event:'gore_trigger',type:value.type,position:value.position,
      normal:value.normal,force:value.force,source:local?'troll_os':'haunt_ar'})
    if(!valid) return {ok:false,pieces:0,detached:false}
    const {type,position,normal,force}=valid
    const p=new T.Vector3(...position), n=new T.Vector3(...normal).normalize()
    const id=value.target ?? destruction.pick(p,.95)
    let pieces=0,detached=false
    try {
      if(id && (type==='slice' || type==='gib')) {
        pieces=destruction.cut(id,type,p,n,force,gibCount)
        if(pieces && type==='gib') {
          const registration=registered.get(id)
          if(registration?.limbs) {
            for(const info of registration.limbs) fluids?.untrack(info.detachedVisual ?? info.object)
            ragdoll.unregister(id)
            const hidden=registration.limbs.map(({object})=>({object,visible:object.visible}))
            hiddenByGib.set(id,hidden)
            for(const info of hidden) info.object.visible=false
            if(registration.mesh) registration.mesh.visible=false
          }
        }
      }
      if(id && type==='tear') detached=ragdoll.requestTear(id,p,n,force)
    } catch(error) { onError?.(error) }
    if(!detached) {
      fluids?.splatter(p,n,force)
      if(local) bridge.emit({type,position,normal,force})
    }
    if(composerPass && fluids?.screen) composerPass.enabled=true
    return {ok:true,pieces,detached}
  }
  function clear() {
    for(const id of registered.keys()) unregister(id)
    destruction.clear()
    ragdoll.clear()
    dummy?.dispose()
    dummy=null
    fluids?.clear()
    if(composerPass) composerPass.enabled=false
    accumulator=0
  }
  return {
    register,unregister,spawnDummy,
    // A travelling sandbox session owns one local physics patch. Retire
    // its old bodies and splats before changing elevation or moving towns.
    resetFloor(x:number,y:number,z:number) {
      requireActive()
      if(![x,y,z].every(Number.isFinite)) throw new TypeError('Invalid floor center')
      clear()
      floorY=y
      ground.setTranslation({x,y:y-.16,z},true)
      if(fluids) { fluids.floorY=y; fluids.setFloorCenter(x,z) }
    },
    // Animated and instanced actors may have open surfaces. Accept already
    // separated, centered world-pose fragments instead of running solid CSG
    // on the source rig. Ownership of their geometry transfers on success.
    scatter(parts:any[],origin:any,normal:any,force=12) {
      requireActive()
      if(!parts.length || parts.length>16 || !Number.isFinite(force) ||
        parts.some(m=>!m.isMesh || m.parent || !m.geometry.boundingBox ||
          !m.geometry.attributes.position?.count || m.geometry.attributes.position.count>600000))
        throw new TypeError('Expected centered actor fragments')
      const owner='actor-'+(++handles)
      for(const part of parts) {
        const away=part.position.clone().sub(origin).normalize().addScaledVector(normal,.55)
        away.y+=.55
        destruction.add(owner,part,away.normalize(),force)
      }
      return parts.length
    },
    trigger(value:Trigger & {gibCount?:number}) { requireActive(); return perform(value,true,value.gibCount) },
    carve({target,position,normal,radius=.31,force=10}:Omit<Trigger,'type'> & {radius?:number}) {
      requireActive()
      const p=new T.Vector3(...position), n=new T.Vector3(...normal).normalize()
      const id=target ?? destruction.pick(p,.5)
      let carved=false
      try { carved=id ? destruction.wound(id,p,radius) : false } catch(error) { onError?.(error) }
      perform({type:'splatter',position,normal,force},true)
      return carved
    },
    setHands(hands:Hand[]) { requireActive(); ragdoll.setHands(hands); fluids?.setHands(hands) },
    track(object:any,ratio=1) { requireActive(); return fluids?.track(object,ratio,0x8a0303) ?? false },
    untrack(object:any) { return fluids?.untrack(object) },
    receive(message:unknown) { return bridge.receive(message) },
    update(dt:number) {
      if(disposed || !Number.isFinite(dt) || dt<=0) return
      const frame=Math.min(.1,dt), step=1/60
      accumulator=Math.min(step*4,accumulator+frame)
      while(accumulator+1e-7>=step) {
        ragdoll.beforeStep()
        world.timestep=step
        world.step()
        accumulator-=step
      }
      ragdoll.sync()
      destruction.update(frame)
      fluids?.update(frame)
      if(composerPass) composerPass.enabled=Boolean(fluids?.veil || fluids?.warmScreenPresent)
    },
    composite(args:{source?:any,target?:any,encoded?:boolean}={}) { return !disposed && (fluids?.composite(args) ?? false) },
    get floorTexture() { return fluids?.floor?.colorTexture ?? null },
    get stats() {
      return {fragments:destruction.pieces.length,limbs:ragdoll.limbs.size,grabbed:ragdoll.held.size,
        fragmentBytes:destruction.retainedBytes,preparedBytes:(destruction.prepared?.geometryBytes ?? 0)+(destruction.prepared?.hullBytes ?? 0),
        preparedGibs:destruction.preparedGibs,liveGibs:destruction.liveGibs,
        fluidTargets:Number(Boolean(fluids?.floor))+Number(Boolean(fluids?.screen)),
        maximumOwnedGpuBytes:128*1024*1024,registered:registered.size}
    },
    clear() { if(!disposed) clear() },
    dispose() {
      if(disposed) return
      clear()
      disposed=true
      bridge.dispose()
      if(composer && composerPass) composer.removePass(composerPass)
      inner.dispose()
      group.removeFromParent()
      world.free()
    }
  }
}
