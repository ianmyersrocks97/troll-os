import {DestructibleMesh,FractureOptions,SliceOptions} from '@dgreenheck/three-pinata'
import {Brush,Evaluator,SUBTRACTION} from 'three-bvh-csg'
import {DummyVoronoi,preparedCount,validDemoPose} from './DummyVoronoi.ts'

const MAX_TRIANGLES=24000
const MAX_FRAGMENT_BYTES=64*1024*1024

export function isWatertight(geometry:any,tolerance=1e-5) {
  const position=geometry?.getAttribute?.('position')
  const index=geometry?.getIndex?.()
  const count=index?.count ?? position?.count ?? 0
  if(!position || count<12 || count%3 || count/3>MAX_TRIANGLES) return false
  const vertices=new Map<string,number>(), edges=new Map<string,[number,number]>()
  const welded=new Uint32Array(position.count)
  for(let i=0;i<position.count;i++) {
    const v=[position.getX(i),position.getY(i),position.getZ(i)]
    if(!v.every(Number.isFinite)) return false
    const key=v.map(n=>Math.round(n/tolerance)).join(',')
    if(!vertices.has(key)) vertices.set(key,vertices.size)
    welded[i]=vertices.get(key)!
  }
  const edge=(a:number,b:number)=>{
    const key=(a<b ? [a,b] : [b,a]).join(':')
    const pair=edges.get(key) ?? [0,0]
    pair[0]++
    pair[1]+=a<b ? 1 : -1
    edges.set(key,pair)
  }
  for(let i=0;i<count;i+=3) {
    const a=welded[index ? index.getX(i) : i]
    const b=welded[index ? index.getX(i+1) : i+1]
    const c=welded[index ? index.getX(i+2) : i+2]
    if(a===b || b===c || a===c) return false
    edge(a,b); edge(b,c); edge(c,a)
  }
  return [...edges.values()].every(([count,winding])=>count===2 && winding===0)
}

function bytesFor(geometry:any) {
  const arrays=new Set(Array.from(Object.values(geometry.attributes),(a:any)=>a.array ?? a.data.array))
  if(geometry.index) arrays.add(geometry.index.array)
  return [...arrays].reduce((total,a)=>total+a.byteLength,0)
}

export function makeInternalGore(T:any) {
  const side=32, data=new Uint8Array(side*side*4)
  const pi=Math.PI*2/side
  for(let y=0;y<side;y++) for(let x=0;x<side;x++) {
    const vx=Math.sin(x*pi*3+y*pi*2)*.26+Math.cos(x*pi*5-y*pi*3)*.13
    const vy=Math.cos(y*pi*4+x*pi)*.34
    data.set([Math.round(127.5*(1+vx)),Math.round(127.5*(1+vy)),
      Math.round(127.5*(1+Math.sqrt(1-vx*vx-vy*vy))),255],4*(x+y*side))
  }
  const map=new T.DataTexture(data,side,side)
  map.wrapS=map.wrapT=T.RepeatWrapping
  map.minFilter=T.LinearMipmapLinearFilter
  map.magFilter=T.LinearFilter
  map.generateMipmaps=true
  map.needsUpdate=true
  const material=new T.MeshPhysicalMaterial({color:'#641020',roughness:.235,metalness:0,clearcoat:.55,
    clearcoatRoughness:.3,normalMap:map,normalScale:new T.Vector2(.62,.62)})
  material.name='Internal Gore PBR'
  return {material,dispose(){ material.dispose(); map.dispose() }}
}

type Target = {mesh:any,original:any,outer:any,materials:any,visible:boolean,wound:any,prepared:boolean}
type FragmentStyle = {materials:any[],refs:number,kept:boolean}
type Fragment = {owner:string,mesh:any,body:any,style:FragmentStyle,bytes:number,life:number,ownsGeometry:boolean}

export class DestructionManager {
  T:any
  rapier:any
  world:any
  group:any
  inner:any
  maxPieces:number
  ttl:number
  onFragment:(mesh:any)=>void
  onRecycle:(mesh:any)=>void
  targets=new Map<string,Target>()
  pieces:Fragment[]=[]
  retainedBytes=0
  sequence=0
  prepared:DummyVoronoi|null=null
  preparedStyle:FragmentStyle|null=null
  preparedGibs=0
  liveGibs=0
  manifold=new WeakMap<object,boolean>()
  evaluator=new Evaluator()

  constructor(T:any,rapier:any,world:any,group:any,inner:any,{
    maxPieces=72,ttl=4.5,onFragment=()=>{},onRecycle=()=>{}
  }:{maxPieces?:number,ttl?:number,onFragment?:(mesh:any)=>void,onRecycle?:(mesh:any)=>void}={}) {
    this.T=T; this.rapier=rapier; this.world=world; this.group=group; this.inner=inner
    this.maxPieces=Math.round(Math.max(30,Math.min(120,maxPieces)))
    this.ttl=Math.max(.15,Math.min(24,ttl))
    this.onFragment=onFragment
    this.onRecycle=onRecycle
    this.evaluator.attributes=['position','normal','uv']
  }
  register(id:string,mesh:any,outerMaterial?:any) {
    if(!mesh?.isMesh || mesh.isSkinnedMesh || !mesh.geometry?.isBufferGeometry)
      throw new TypeError('Destruction requires a static watertight mesh')
    if(this.targets.has(id)) throw new Error('A destructible already uses '+id)
    this.targets.set(id,{mesh,original:mesh.geometry,materials:mesh.material,
      outer:outerMaterial ?? (Array.isArray(mesh.material) ? mesh.material[0] : mesh.material),
      visible:mesh.visible,wound:null,prepared:false})
    return this.valid(mesh.geometry)
  }
  valid(geometry:any) {
    if(!this.manifold.has(geometry)) this.manifold.set(geometry,isWatertight(geometry))
    return this.manifold.get(geometry)
  }
  prepareDemo(id:string,renderer:any,worldScene:any,prepareFragments?:(preview:any)=>void) {
    const target=this.targets.get(id)
    if(!target || !validDemoPose(this.T,target.mesh)) return false
    if(!this.prepared) {
      const prepared=new DummyVoronoi(this.T,this.rapier)
      const style=this.createStyle([target.outer,this.inner])
      style.kept=true
      try {
        prepared.warmPhysics(this.world,this.rapier)
        prepared.warm(renderer,worldScene,style.materials,prepareFragments)
      } catch(error) {
        prepared.dispose()
        for(const m of style.materials) m.dispose()
        throw error
      }
      this.prepared=prepared
      this.preparedStyle=style
    }
    target.prepared=true
    return true
  }
  pick(position:any,distance:number) {
    let id:string|undefined
    const box=new this.T.Box3()
    for(const [key,target] of this.targets) {
      if(!target.mesh.visible) continue
      box.setFromObject(target.mesh)
      const range=box.distanceToPoint(position)
      if(range<distance) { id=key; distance=range }
    }
    return id
  }
  cut(id:string,type:'slice'|'gib',point:any,normal:any,force:number,count=12) {
    const t=this.targets.get(id)
    if(!t || !t.mesh.visible) return 0
    // Repeated craters leave T-junctions the solid cutter can't use. Break the
    // original shape instead of refusing a wounded target.
    const solid=this.valid(t.mesh.geometry) ? t.mesh.geometry : t.wound ? t.original : null
    if(!solid || !this.valid(solid)) return 0
    const T=this.T
    if(type==='gib' && this.prepared && t.prepared && !t.wound && t.mesh.geometry===t.original && count===preparedCount) {
      const pose=validDemoPose(T,t.mesh)
      if(pose) {
        const pieces=this.prepared.createPieces(this.preparedGibs,pose.at,pose.rotation,t.outer,this.inner)
        const skin=this.preparedStyle?.materials[0]
        const keepStyle=this.preparedStyle?.refs===0 && t.outer.color?.equals(skin.color) &&
          t.outer.map===skin.map && t.outer.normalMap===skin.normalMap && t.outer.roughness===skin.roughness &&
          t.outer.metalness===skin.metalness && t.outer.customProgramCacheKey()===skin.customProgramCacheKey()
        const style=keepStyle ? this.preparedStyle! : this.createStyle([t.outer,this.inner])
        for(const {mesh,collider} of pieces) {
          const away=new T.Vector3().subVectors(mesh.position,point).normalize().addScaledVector(normal,.42).normalize()
          this.add(id,mesh,away,force,{collider,style})
        }
        t.mesh.visible=false
        this.preparedGibs++
        return pieces.length
      }
    }
    t.mesh.updateWorldMatrix(true,false)
    const geometry=solid.clone().applyMatrix4(t.mesh.matrixWorld)
    if(t.mesh.matrixWorld.determinant()<0) {
      const index=geometry.getIndex()
      const total=index?.count ?? geometry.getAttribute('position').count
      const order=new Uint32Array(total)
      for(let i=0;i<total;i+=3) {
        order[i]=index ? index.getX(i) : i
        order[i+1]=index ? index.getX(i+2) : i+2
        order[i+2]=index ? index.getX(i+1) : i+1
      }
      geometry.setIndex(new T.BufferAttribute(order,1))
    }
    const shape=new DestructibleMesh(geometry,t.outer,this.inner)
    shape.updateMatrixWorld(true)
    let pieces:any[]=[]
    try {
      pieces=type==='slice' ? shape.slice(normal,point,new SliceOptions()) : shape.fracture(new FractureOptions({
        fractureMethod:'voronoi',fragmentCount:Math.round(Math.max(10,Math.min(30,count))),
        seed:++this.sequence,voronoiOptions:{mode:'3D'}
      }))
      const max=type==='slice' ? 2 : 30
      for(const extra of pieces.splice(max)) extra.geometry.dispose()
      const accepted=pieces.filter(piece=>{
        if(piece.geometry.getAttribute('position')?.count>3 && bytesFor(piece.geometry)<=MAX_FRAGMENT_BYTES) return true
        piece.geometry.dispose()
        return false
      })
      const minimum=type==='slice' ? 2 : 10
      if(accepted.length<minimum) {
        for(const piece of accepted) piece.geometry.dispose()
        return 0
      }
      for(const piece of accepted) {
        const away=new T.Vector3().subVectors(piece.position,point).normalize()
          .addScaledVector(normal,.42).normalize()
        this.add(id,piece,away,force)
      }
      if(type==='gib') this.liveGibs++
      t.mesh.visible=false
      return accepted.length
    } finally { geometry.dispose() }
  }
  createStyle(mats:any[]):FragmentStyle {
    const materials=mats.map(m=>{
      const clone=m.clone()
      clone.transparent=true
      return clone
    })
    return {materials,refs:0,kept:false}
  }
  add(owner:string,mesh:any,away:any,force:number,prepared?:{collider:any,style:FragmentStyle}) {
    const {T,world,rapier}=this
    const bytes=prepared ? 0 : bytesFor(mesh.geometry)
    if(bytes>MAX_FRAGMENT_BYTES) throw new RangeError('Fragment exceeds geometry budget')
    while(this.pieces.length>=this.maxPieces || this.retainedBytes+bytes>MAX_FRAGMENT_BYTES)
      this.recycle()
    const style=prepared?.style ?? this.createStyle(Array.isArray(mesh.material) ? mesh.material : [mesh.material])
    style.refs++
    mesh.material=style.materials
    mesh.castShadow=false
    mesh.receiveShadow=true
    mesh.userData.preserveTexture=true
    const body=world.createRigidBody(rapier.RigidBodyDesc.dynamic()
      .setTranslation(mesh.position.x,mesh.position.y,mesh.position.z).setRotation(mesh.quaternion)
      .setLinearDamping(.4).setAngularDamping(.5))
    let collider=prepared?.collider
    if(!collider) {
      const p=mesh.geometry.getAttribute('position'), step=Math.max(1,Math.ceil(p.count/180))
      const hull=new Float32Array(Math.ceil(p.count/step)*3)
      for(let i=0,j=0;i<p.count;i+=step) { hull[j++]=p.getX(i); hull[j++]=p.getY(i); hull[j++]=p.getZ(i) }
      collider=rapier.ColliderDesc.convexHull(hull)
      if(!collider) {
        const size=mesh.geometry.boundingBox.getSize(new T.Vector3())
        collider=rapier.ColliderDesc.cuboid(Math.max(size.x*.44,.02),Math.max(size.y*.44,.02),Math.max(size.z*.44,.02))
      }
      collider.setDensity(.9).setRestitution(.24).setFriction(.63)
    }
    world.createCollider(collider,body)
    body.setLinvel(away.clone().multiplyScalar(Math.min(force,45)*.165),true)
    body.setAngvel({x:away.z*.8,y:away.x*1.1,z:away.y*.95},true)
    this.group.add(mesh)
    this.pieces.push({owner,mesh,body,style,bytes,life:this.ttl,ownsGeometry:!prepared})
    this.retainedBytes+=bytes
    this.onFragment(mesh)
  }
  wound(id:string,point:any,radius:number) {
    const t=this.targets.get(id)
    if(!t || !t.mesh.visible || !Number.isFinite(radius)) return false
    // The first cut starts from a verified solid. Later ones add to that wound.
    if(!this.valid(t.wound ? t.original : t.mesh.geometry) ||
      t.mesh.geometry.getAttribute('position').count>MAX_TRIANGLES) return false
    const T=this.T
    t.mesh.updateWorldMatrix(true,false)
    const source=t.mesh.geometry.clone()
    if(!source.getAttribute('normal')) source.computeVertexNormals()
    if(!source.getAttribute('uv')) source.setAttribute('uv',new T.BufferAttribute(new Float32Array(source.getAttribute('position').count*2),2))
    const cutter=new T.SphereGeometry(Math.max(.025,Math.min(radius,2)),20,14)
    const a=new Brush(source,t.mesh.material), b=new Brush(cutter,this.inner)
    a.matrixAutoUpdate=false
    a.matrix.copy(t.mesh.matrixWorld)
    a.updateMatrixWorld(true)
    b.position.copy(point)
    b.updateMatrixWorld(true)
    let result:any
    try {
      result=this.evaluator.evaluate(a,b,SUBTRACTION)
      if(!result.geometry.getAttribute('position')?.count || !result.geometry.groups.some(g=>result.material[g.materialIndex]===this.inner)) {
        result.geometry.dispose()
        return false
      }
      t.wound?.dispose()
      t.wound=result.geometry
      t.mesh.geometry=result.geometry
      t.mesh.material=result.material
      return true
    } finally {
      a.disposeCacheData()
      b.disposeCacheData()
      source.dispose()
      cutter.dispose()
    }
  }
  update(dt:number) {
    for(let i=this.pieces.length-1;i>=0;i--) {
      const f=this.pieces[i]
      f.life-=dt
      if(f.life<=0) { this.recycle(i); continue }
      f.mesh.position.copy(f.body.translation())
      f.mesh.quaternion.copy(f.body.rotation())
      if(f.life<.66) for(const m of f.style.materials) { m.opacity=f.life/.66; m.depthWrite=false }
    }
  }
  recycle(index=0) {
    const [fragment]=this.pieces.splice(index,1)
    if(!fragment) return
    this.onRecycle(fragment.mesh)
    this.world.removeRigidBody(fragment.body)
    fragment.mesh.removeFromParent()
    if(fragment.ownsGeometry) fragment.mesh.geometry.dispose()
    if(--fragment.style.refs===0) for(const material of fragment.style.materials) {
      if(fragment.style.kept) { material.opacity=1; material.depthWrite=true }
      else material.dispose()
    }
    this.retainedBytes-=fragment.bytes
  }
  recycleOwner(id:string) {
    for(let i=this.pieces.length-1;i>=0;i--) if(this.pieces[i].owner===id) this.recycle(i)
  }
  unregister(id:string) {
    const t=this.targets.get(id)
    if(!t) return
    t.wound?.dispose()
    t.mesh.geometry=t.original
    t.mesh.material=t.materials
    t.mesh.visible=t.visible
    this.targets.delete(id)
  }
  clear() {
    while(this.pieces.length) this.recycle()
    for(const id of this.targets.keys()) this.unregister(id)
    this.prepared?.dispose()
    this.prepared=null
    for(const m of this.preparedStyle?.materials ?? []) m.dispose()
    this.preparedStyle=null
  }
}
