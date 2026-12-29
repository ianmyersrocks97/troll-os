import asset from '../fixtures/dummy-voronoi.generated.json' with {type:'json'}

type Part={geometry:any,collider:any,center:any}
const near=(a:number,b:number)=>Number.isFinite(a) && Math.abs(a-b)<1e-6
const same=(a:ArrayLike<number>,b:ArrayLike<number>)=>a.length===b.length &&
  Array.prototype.every.call(a,(value,index)=>value===b[index])
const bytes=(value:string)=>Uint8Array.from(atob(value),c=>c.charCodeAt(0)).buffer

export function validDemoPose(T:any,mesh:any) {
  const geometry=mesh.geometry
  if(Object.keys(geometry.attributes).length!==3 || !geometry.index ||
    !same(geometry.index.array,asset.topology.index) || geometry.groups.length!==asset.topology.groups.length ||
    geometry.groups.some((g:any,i:number)=>!same([g.start,g.count,g.materialIndex],asset.topology.groups[i]))) return null
  for(const [name,values] of Object.entries(asset.topology.attributes)) {
    const a=geometry.getAttribute(name)
    if(!a || a.isInterleavedBufferAttribute || a.normalized || a.itemSize!==values[0] ||
      !same(a.array,values.slice(1))) return null
  }
  mesh.updateWorldMatrix(true,false)
  const at=new T.Vector3(), rotation=new T.Quaternion(), scale=new T.Vector3()
  mesh.matrixWorld.decompose(at,rotation,scale)
  if(!sameScale(scale)) return null
  const expected=new T.Matrix4().compose(at,rotation,scale)
  const elements=mesh.matrixWorld.elements
  // Check the transform is rigid apart from the one baked nonuniform scale.
  // Recomposition rejects mirrored and sheared ancestry as well as invalid positions.
  if(!expected.elements.every((x:number,i:number)=>near(x,elements[i]))) return null
  return {at,rotation}
}

function sameScale(s:any) {
  return near(s.x,asset.scale[0]) && near(s.y,asset.scale[1]) && near(s.z,asset.scale[2])
}

export const preparedCount=asset.count

export class DummyVoronoi {
  T:any
  variants:Part[][]=[]
  geometryBytes=0
  hullBytes=0

  constructor(T:any, rapier:any) {
    this.T=T
    try {
      for(const variant of asset.variants) {
        const ready:Part[]=[]
        this.variants.push(ready)
        for(const part of variant.parts) {
          const positions=new Float32Array(bytes(part.positions))
          const normals=new Float32Array(bytes(part.normals))
          const uv=new Float32Array(bytes(part.uv))
          const index=new Uint16Array(bytes(part.index))
          const hullPoints=new Float32Array(bytes(part.hull[0]))
          const hullIndex=Uint32Array.from(new Uint16Array(bytes(part.hull[1])))
          const collider=rapier.ColliderDesc.convexMesh(hullPoints,hullIndex)
          if(!collider) throw new Error('Invalid baked Rapier hull')
          collider.setDensity(.9).setRestitution(.24).setFriction(.63)
          const g=new T.BufferGeometry()
          g.setAttribute('position',new T.BufferAttribute(positions,3))
          g.setAttribute('normal',new T.BufferAttribute(normals,3))
          g.setAttribute('uv',new T.BufferAttribute(uv,2))
          g.setIndex(new T.BufferAttribute(index,1))
          for(const [start,count,material] of part.groups) g.addGroup(start,count,material)
          g.computeBoundingBox()
          g.computeBoundingSphere()
          ready.push({geometry:g,collider,center:new T.Vector3(...part.center)})
          this.geometryBytes+=positions.byteLength+normals.byteLength+uv.byteLength+index.byteLength
          this.hullBytes+=hullPoints.byteLength+hullIndex.byteLength
        }
      }
    } catch(error) {
      this.dispose()
      throw error
    }
  }
  warmPhysics(world:any,rapier:any) {
    const bodies=[]
    try {
      for(const part of this.variants[0]) {
        const body=world.createRigidBody(rapier.RigidBodyDesc.dynamic().setEnabled(false))
        bodies.push(body)
        world.createCollider(part.collider,body)
      }
    } finally { for(const body of bodies) world.removeRigidBody(body) }
  }
  warm(renderer:any,world:any,material:any[],prepareFragments?:(preview:any)=>void) {
    if(!renderer) return
    const T=this.T, scene=new T.Scene(), camera=new T.OrthographicCamera(-2,2,2,-2,.01,10)
    camera.position.z=3
    scene.environment=world.environment
    scene.environmentIntensity=world.environmentIntensity
    scene.fog=world.fog
    world.traverseVisible(o=>{
      if(o.isLight) {
        const light=o.clone(false)
        o.getWorldPosition(light.position)
        o.getWorldQuaternion(light.quaternion)
        if(prepareFragments && light.castShadow && light.shadow) {
          // Borrow the existing texture without rendering or owning a second
          // shadow map. The light count and sampler type affect the program.
          light.shadow.map=o.shadow.map
          light.shadow.autoUpdate=light.shadow.needsUpdate=false
        } else light.castShadow=false
        scene.add(light)
      }
    })
    for(const variant of this.variants) for(const p of variant) {
      const mesh=new T.Mesh(p.geometry,material)
      mesh.position.copy(p.center)
      mesh.frustumCulled=false
      mesh.receiveShadow=true
      mesh.userData.preserveTexture=true
      scene.add(mesh)
    }
    if(prepareFragments) return prepareFragments(scene)
    const target=new T.WebGLRenderTarget(2,2,{depthBuffer:false})
    const previous=renderer.getRenderTarget(),face=renderer.getActiveCubeFace(),mip=renderer.getActiveMipmapLevel()
    const auto=renderer.autoClear
    try {
      renderer.setRenderTarget(target)
      renderer.autoClear=false
      renderer.render(scene,camera)
    } finally {
      renderer.autoClear=auto
      renderer.setRenderTarget(previous,face,mip)
      target.dispose()
    }
  }
  createPieces(selection:number,at:any,rotation:any,outer:any,inner:any) {
    return this.variants[selection%this.variants.length].map(p=>{
      const mesh=new this.T.Mesh(p.geometry,[outer,inner])
      mesh.position.copy(p.center).applyQuaternion(rotation).add(at)
      mesh.quaternion.copy(rotation)
      return {mesh,collider:p.collider}
    })
  }
  dispose() {
    for(const variant of this.variants) for(const p of variant) p.geometry.dispose()
    this.variants.length=0
    this.geometryBytes=this.hullBytes=0
  }
}
