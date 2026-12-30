import {actorParts} from './actor-parts.js'

const model=a=>a.root ?? a.t?.root ?? a.mesh
const down=a=>a.hp<=0 || a.dying || a.removed
const passive=a=>!!(a.species || a.hit)

// One bounded local simulation for all populations. Enumerate at action
// time so late-loaded citizens and new waves never need a spawn-time patch.
export function actorGore({T,base,foes,camera,ground,lean,system,notify}) {
  const sources=[base.gtaMonsters,base.citizens,base.coaches,foes]
  const active=new Map(), floor=new T.Vector3(), ray=new T.Raycaster()
  const zero=new T.Vector2(), normal=new T.Vector3()
  let centered=false, impacts=0, breaks=0, last='', budget=0
  function* population() {
    yield* base.gtaMonsters.active
    yield* base.citizens.agents
    yield* base.coaches.agents
    yield* base.crew.bots
    yield* base.critters.agents
    yield* foes.mobs.values()
    if(foes.boss)yield foes.boss
  }
  function bounds(a) {
    const root=model(a), box=new T.Box3()
    if(a.cells)return box.setFromCenterAndSize(new T.Vector3(a.x,a.y,a.z),new T.Vector3(1.35,1.4,1.35))
    if(root) {
      root.updateWorldMatrix(true,true)
      root.traverseVisible(m=>{
        if(!m.isMesh || m===a.hit || m===a.alarm || m.material.visible===false || m.material.opacity<.12)return
        const g=m.geometry
        if(!g.boundingBox)g.computeBoundingBox()
        if (m.poseActor) {
          // Only evaluate a nearby candidate, and include the extended hand at impact.
          // updateWorldMatrix doesn't refresh a SkinnedMesh's inverse bind.
          m.updateMatrixWorld(true)
          m.computeBoundingBox()
          box.union(m.boundingBox.clone().applyMatrix4(m.matrixWorld))
        } else box.union(g.boundingBox.clone().applyMatrix4(m.matrixWorld))
      })
    }
    if(box.isEmpty()) {
      const h=a.arch?.height ?? a.height ?? 1.8
      box.setFromCenterAndSize(new T.Vector3(a.x,a.y+h*.5,a.z),new T.Vector3(h*.55,h,h*.55))
    }
    return box.expandByScalar(.035)
  }
  function pick(limit=24,ndc=zero,near=null,onlyPassive=false) {
    camera.updateMatrixWorld()
    ray.setFromCamera(ndc,camera)
    const from=near ?? ray.ray.origin
    let best=null
    for(const a of population()) {
      const root=model(a)
      if(!root?.parent || !root.visible || down(a) || onlyPassive && !passive(a))continue
      const pos=a.cells?a:root.position
      if(Math.hypot(pos.x-from.x,pos.y-from.y,pos.z-from.z)>limit+2*(a.arch?.height ?? a.t?.tall ?? a.height ?? 3))continue
      const box=bounds(a), point=new T.Vector3()
      if(near)box.clampPoint(near,point)
      else if(!ray.ray.intersectBox(box,point))continue
      const d=from.distanceTo(point)
      if(d>limit || best && d>=best.d || base.sightClear(from,point)<.98)continue
      best={a,point,box,d}
    }
    return best
  }
  function retire(a) {
    const entry=active.get(a)
    if(!entry)return
    entry.handle?.unregister()
    for(const p of entry.owned){p.removeFromParent();p.geometry.dispose()}
    entry.mat.dispose()
    if(entry.root)entry.root.visible=entry.visible
    active.delete(a)
  }
  function clear() {for(const a of active.keys())retire(a)}
  function effect(a,type,{box,point,dead=false}={}) {
    retire(a)
    const root=model(a)
    box ??= bounds(a)
    const center=box.getCenter(new T.Vector3())
    if(!Number.isFinite(center.x+center.y+center.z))return false
    const y=ground(center.x,center.z)
    if(!centered || Math.abs(y-floor.y)>.65 || Math.hypot(center.x-floor.x,center.z-floor.z)>12) {
      clear()
      floor.set(center.x,y,center.z)
      system.resetFloor(center.x,y,center.z)
      centered=true
    }
    normal.copy(center).sub(camera.position).normalize()
    point ??= center
    const hit={type,position:point.toArray(),normal:normal.toArray(),force:dead?16:10}
    if(normal.lengthSq()<.01)hit.normal=[0,1,0]
    a.recoil=1
    impacts++
    last=a.kind ?? a.arch?.name ?? a.spec?.id ?? a.species?.id ?? (a.t?.root?'Kraken':a.cells?'Glitch':a.hit?'Crew':'Coach')
    if(type==='splatter')return system.trigger(hit)
    if(active.size>=(lean?4:10))retire(active.keys().next().value)
    const {parts,mat}=actorParts(T,a,root,box,type,point,lean || ++budget>3)
    const entry={root,visible:root?.visible,owned:new Set(parts),mat,dead,life:dead?8:passive(a)?2.2:1.15}
    active.set(a,entry)
    if(parts.length<2) {
      retire(a)
      return system.trigger({...hit,type:'splatter'})
    }
    if(root)root.visible=false
    if(type==='tear' || type==='grab') {
      const limbs=parts.map((p,i)=>{
        base.scene.add(p)
        return {id:String(i),object:p,fixed:!i,parent:i?'0':undefined,
          anchor:p.position.clone().lerp(parts[0].position,.42).toArray()}
      })
      entry.handle=system.register({limbs})
      entry.life=3
      if(type==='grab')return {point:parts.slice(1).reduce((best,p)=>p.position.distanceToSquared(point)<best.distanceToSquared(point)?p.position:best,parts[1].position).clone()}
      return system.trigger({...hit,target:entry.handle.id})
    }
    // Carve separates just the local wound. The rest stays in place.
    if(type==='carve')base.scene.add(parts.shift())
    const pieces=system.scatter(parts,center,normal,hit.force)
    for(const p of parts)entry.owned.delete(p)
    breaks++
    system.trigger({...hit,type:'splatter'})
    return {ok:true,pieces}
  }
  function apply(a,type,opts) {
    try{return effect(a,type,opts)}
    catch(error) {
      retire(a)
      console.warn('Actor effect skipped',error.message)
      return false
    }
  }
  for(const source of sources)source.setGoreHit((a,dead)=>apply(a,dead?'gib':'splatter',{dead}))
  return {
    pick,
    action(type,selection=pick()) {
      if(!selection){notify('Aim at a character');return false}
      const result=apply(selection.a,type,selection)
      notify(!result?'Miss':result.detached?'Limb released':result.pieces===1?'Wound cut':result.pieces?result.pieces+' fragments':'Splatter')
      return result
    },
    grab(ndc) {
      const target=pick(6,ndc)
      return target && apply(target.a,'grab',target)?.point
    },
    strike(at,passiveOnly) {
      const target=at && pick(1.4,zero,at,passiveOnly)
      return target && apply(target.a,'gib',target)
    },
    update(dt) {
      budget=0
      for(const [a,e] of active) {
        e.life-=dt
        if(e.life<=0 || model(a)!==e.root || e.root && !e.root.parent || e.dead && !down(a))retire(a)
      }
    },
    get stats(){return {impacts,breaks,last,affected:active.size}},
    dispose(){for(const source of sources)source.setGoreHit(null);clear()}
  }
}
