import type {Vec3} from '../network/HiveGoreReceiver.ts'

type LimbConfig = {
  id:string
  object:any
  bone?:any
  detachedVisual?:any
  parent?:string
  anchor?:Vec3
  size?:Vec3
  tearThreshold?:number
  fixed?:boolean
}
type Hand = {id:string;pinching:boolean;position:Vec3}
type Limb = {
  owner:string, config:LimbConfig, body:any, joint:any, parent:Limb|null,
  parentAnchor:any, limbAnchor:any, detached:boolean, sourceParent:any, pose:any
}
export const TEAR_THRESHOLD=22

export class RagdollGoreSystem {
  T:any
  rapier:any
  world:any
  debris:any
  onTear:(event:{position:Vec3,normal:Vec3,force:number,target:string,limb:string,object:any})=>void
  limbs=new Map<string,Limb>()
  held=new Map<string,{anchor:any,joint:any,limb:Limb,target:any,grip:any}>()
  v:any
  q:any
  q2:any
  a:any
  b:any
  p:any

  constructor(T:any,rapier:any,world:any,debris:any,onTear:RagdollGoreSystem['onTear']) {
    this.T=T
    this.rapier=rapier
    this.world=world
    this.debris=debris
    this.onTear=onTear
    this.v=new T.Vector3()
    this.q=new T.Quaternion()
    this.q2=new T.Quaternion()
    this.a=new T.Vector3()
    this.b=new T.Vector3()
    this.p=new T.Vector3()
  }
  limbKey(owner:string,id:string) { return owner+'\u0000'+id }
  register(owner:string, configs:LimbConfig[]) {
    if (!configs.length || configs.length>64) throw new RangeError('A ragdoll requires 1 to 64 limbs')
    const ids=new Set(configs.map(c=>c.id))
    if(ids.size!==configs.length || configs.some(c=>typeof c.id!=='string' || !c.id || !c.object?.isObject3D ||
      c.parent===c.id || c.parent && !ids.has(c.parent))) throw new TypeError('Ragdoll limb references are invalid')
    const {T,world,rapier}=this
    const created:Limb[]=[]
    try {
      for(const c of configs) {
        const object=c.bone ?? c.object
        const replacement=c.detachedVisual
        const pos=object.getWorldPosition(this.v)
        const rotation=object.getWorldQuaternion(this.q)
        const desc=(c.fixed ? rapier.RigidBodyDesc.fixed() : rapier.RigidBodyDesc.dynamic())
          .setTranslation(pos.x,pos.y,pos.z).setRotation(rotation).setLinearDamping(.55).setAngularDamping(.77)
        const body=world.createRigidBody(desc)
        const limb:Limb={owner,config:c,body,joint:null,parent:null,parentAnchor:null,
          limbAnchor:null,detached:false,sourceParent:c.object.parent,
          pose:{position:object.position.clone(),quaternion:object.quaternion.clone(),visible:c.object.visible,
            replacement:replacement ? {parent:replacement.parent,position:replacement.position.clone(),
              quaternion:replacement.quaternion.clone(),visible:replacement.visible} : null}}
        this.limbs.set(this.limbKey(owner,c.id),limb)
        created.push(limb)
        const bounds=c.size ? this.a.set(...c.size) : new T.Box3().setFromObject(c.object).getSize(this.a)
        if(![bounds.x,bounds.y,bounds.z].every(Number.isFinite)) throw new TypeError('Limb collider is unbounded')
        const collider=rapier.ColliderDesc.cuboid(...[bounds.x,bounds.y,bounds.z].map(v=>Math.max(.035,v*.43)))
          .setDensity(.95).setFriction(.65).setRestitution(.13)
        world.createCollider(collider,body)
      }
      for(const limb of created) {
        const c=limb.config
        if(!c.parent) continue
        const parent=this.limbs.get(this.limbKey(owner,c.parent))!
        const at=c.anchor ? this.p.set(...c.anchor) : this.p.copy(limb.body.translation())
        limb.parentAnchor=this.toLocal(parent.body,at,this.a).clone()
        limb.limbAnchor=this.toLocal(limb.body,at,this.b).clone()
        const joint=world.createImpulseJoint(rapier.JointData.spherical(limb.parentAnchor,limb.limbAnchor),parent.body,limb.body,true)
        joint.setContactsEnabled(false)
        limb.joint=joint
        limb.parent=parent
      }
    } catch(error) {
      this.unregister(owner)
      throw error
    }
  }
  toLocal(body:any,at:any,out:any) {
    return out.copy(at).sub(body.translation()).applyQuaternion(this.q2.copy(body.rotation()).invert())
  }
  toWorld(body:any,at:any,out:any) {
    return out.copy(at).applyQuaternion(body.rotation()).add(body.translation())
  }
  setHands(hands:Hand[]) {
    if(!Array.isArray(hands)) throw new TypeError('Expected a hand array')
    const next=new Set<string>()
    for(const hand of hands.slice(0,4)) {
      if(!hand?.pinching || typeof hand.id!=='string' || !Array.isArray(hand.position) ||
        hand.position.length!==3 || !hand.position.every(Number.isFinite)) continue
      next.add(hand.id)
      const at=this.p.set(...hand.position)
      let grab=this.held.get(hand.id)
      if(!grab) {
        let candidate:Limb|null=null
        let best=.75*.75
        for(const limb of this.limbs.values()) {
          // A limb already cut to pieces keeps its body but can't be held.
          if(limb.config.fixed || !(limb.detached && limb.config.detachedVisual || limb.config.object).visible) continue
          const d=this.v.copy(limb.body.translation()).distanceToSquared(at)
          if(d<best) { candidate=limb; best=d }
        }
        if(!candidate) continue
        const anchor=this.world.createRigidBody(this.rapier.RigidBodyDesc.kinematicPositionBased()
          .setTranslation(at.x,at.y,at.z))
        const grip=this.toLocal(candidate.body,at,this.a).clone()
        const joint=this.world.createImpulseJoint(this.rapier.JointData.spherical({x:0,y:0,z:0},grip),anchor,candidate.body,true)
        grab={anchor,joint,limb:candidate,target:at.clone(),grip}
        this.held.set(hand.id,grab)
      }
      grab.target.copy(at)
      grab.anchor.setNextKinematicTranslation(at)
    }
    for(const id of this.held.keys()) if(!next.has(id)) this.release(id)
  }
  release(id:string) {
    const grab=this.held.get(id)
    if(!grab) return
    this.world.removeImpulseJoint(grab.joint,true)
    this.world.removeRigidBody(grab.anchor)
    this.held.delete(id)
  }
  tear(limb:Limb,direction:any,force:number) {
    if(!limb.joint || !limb.parent || limb.detached) return false
    const at=this.toWorld(limb.parent.body,limb.parentAnchor,this.a).clone()
    this.world.removeImpulseJoint(limb.joint,true)
    limb.joint=null
    limb.detached=true
    const object=limb.config.detachedVisual ?? limb.config.object
    if(limb.config.detachedVisual) {
      const original=limb.config.object
      original.getWorldPosition(this.b)
      original.getWorldQuaternion(this.q)
      this.debris.add(object)
      object.position.copy(this.debris.worldToLocal(this.b))
      object.quaternion.copy(this.debris.getWorldQuaternion(this.q2).invert().multiply(this.q))
      object.visible=true
      original.visible=false
    } else this.debris.attach(object)
    const normal=direction.lengthSq()>.0001 ? direction.clone().normalize() : new this.T.Vector3(0,1,0)
    limb.body.applyImpulse(normal.clone().multiplyScalar(Math.min(24,force)*.045),true)
    this.onTear({position:at.toArray(),normal:normal.toArray(),force,target:limb.owner,limb:limb.config.id,object})
    return true
  }
  requestTear(owner:string,point:any,normal:any,force:number) {
    let best=Infinity, limb:Limb|null=null
    for(const candidate of this.limbs.values()) {
      if(candidate.owner!==owner || !candidate.joint || candidate.detached) continue
      const dist=this.v.copy(candidate.body.translation()).distanceToSquared(point)
      if(dist<best) { best=dist; limb=candidate }
    }
    return limb ? this.tear(limb,normal,force) : false
  }
  beforeStep() {
    for(const grab of this.held.values()) {
      const {limb,target,grip}=grab
      if(!limb.joint || !limb.parent) continue
      const stretch=this.toWorld(limb.body,grip,this.v).distanceTo(target)
      const jointStretch=this.toWorld(limb.body,limb.limbAnchor,this.a)
        .distanceTo(this.toWorld(limb.parent.body,limb.parentAnchor,this.b))
      const pull=Math.min(1024,stretch*70+jointStretch*125)
      if(pull>(limb.config.tearThreshold ?? TEAR_THRESHOLD))
        this.tear(limb,this.p.copy(target).sub(limb.body.translation()),pull)
    }
  }
  sync() {
    for(const limb of this.limbs.values()) {
      const cfg=limb.config
      const object=limb.detached ? (cfg.detachedVisual ?? cfg.object) : cfg.bone ?? cfg.object
      const parent=object.parent
      this.v.copy(limb.body.translation())
      this.q.copy(limb.body.rotation())
      if(parent) {
        parent.worldToLocal(this.v)
        this.q.premultiply(parent.getWorldQuaternion(this.q2).invert())
      }
      object.position.copy(this.v)
      object.quaternion.copy(this.q)
      object.updateMatrixWorld(true)
    }
  }
  unregister(owner:string) {
    for(const [id,grab] of this.held) if(grab.limb.owner===owner) this.release(id)
    for(const [key,limb] of this.limbs) {
      if(limb.owner!==owner) continue
      const c=limb.config
      if(limb.detached) {
        if(c.detachedVisual) {
          const template=limb.pose.replacement
          if(template.parent) template.parent.add(c.detachedVisual)
          else c.detachedVisual.removeFromParent()
          c.detachedVisual.position.copy(template.position)
          c.detachedVisual.quaternion.copy(template.quaternion)
          c.detachedVisual.visible=template.visible
        }
        else if(limb.sourceParent) limb.sourceParent.add(c.object)
        else c.object.removeFromParent()
      }
      const object=c.bone ?? c.object
      object.position.copy(limb.pose.position)
      object.quaternion.copy(limb.pose.quaternion)
      c.object.visible=limb.pose.visible
      this.world.removeRigidBody(limb.body)
      this.limbs.delete(key)
    }
  }
  clear() {
    for(const owner of new Set([...this.limbs.values()].map(l=>l.owner))) this.unregister(owner)
  }
}
