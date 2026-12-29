// Capture only the struck character. Never hand a live skeleton, shared mesh,
// worker picker, or instanced renderer to the destructive physics routines.
export function actorParts(T,actor,root,box,type,at,lean) {
  const center=box.getCenter(new T.Vector3()), size=box.getSize(new T.Vector3())
  const color=new T.Color(), pos=new T.Vector3(), instance=new T.Matrix4()
  const batches=[], bounds=new T.Box3()
  let triangles=0
  root?.updateWorldMatrix(true,true)
  root?.traverseVisible(mesh=>{
    if(!mesh.isMesh || mesh===actor.alarm || mesh===actor.hit || mesh.material.visible===false)return
    const g=mesh.geometry, material=Array.isArray(mesh.material)?mesh.material[0]:mesh.material
    if(!g?.attributes.position || !material || material.opacity<.12)return
    if(mesh.isSkinnedMesh)mesh.updateMatrixWorld(true)
    const count=mesh.isInstancedMesh ? mesh.count : 1
    triangles+=count*(g.index ?? g.attributes.position).count/3
    if(triangles>(lean?32000:90000))return
    for(let i=0;i<count;i++) {
      const matrix=mesh.matrixWorld.clone()
      if(mesh.isInstancedMesh) {mesh.getMatrixAt(i,instance);matrix.multiply(instance)}
      const base=material.color?.clone() ?? new T.Color(actor.arch?.color ?? '#993446')
      if(mesh.instanceColor) {mesh.getColorAt(i,color);base.multiply(color)}
      const vertices=[], {position,uv}=g.attributes, paint=material.vertexColors && g.attributes.color
      for(let j=0;j<position.count;j++) {
        mesh.getVertexPosition(j,pos).applyMatrix4(matrix)
        bounds.expandByPoint(pos)
        color.copy(base)
        if(paint)color.fromBufferAttribute(paint,j).multiply(base)
        vertices.push([pos.x,pos.y,pos.z,color.r,color.g,color.b,uv?.getX(j)??0,uv?.getY(j)??0])
      }
      batches.push({vertices,index:g.index})
    }
  })
  // A loading actor or a very dense imported rig still gets a bounded
  // physical body fitted to its dimensions rather than stalling combat.
  if(!batches.length || triangles>(lean?32000:90000) || !Number.isFinite(bounds.max.y)) {
    batches.length=0
    const proxy=new T.IcosahedronGeometry(1,2), vertices=[]
    color.set(actor.arch?.color ?? actor.species?.tint ?? '#a64344')
    for(let i=0;i<proxy.attributes.position.count;i++) {
      pos.fromBufferAttribute(proxy.attributes.position,i).multiply(size).multiplyScalar(.5).add(center)
      vertices.push([pos.x,pos.y,pos.z,color.r,color.g,color.b,0,0])
    }
    batches.push({vertices})
    proxy.dispose()
  } else {
    bounds.getCenter(center)
    bounds.getSize(size)
  }
  const bins=new Map(), wide=size.x>=size.z?0:2, other=2-wide
  const extent=[size.x,size.y,size.z].map(v=>Math.max(.04,v))
  const mid=center.toArray()
  const cut=type==='carve', tear=type==='tear' || type==='grab'
  // A ray enters a character's bounding box before it reaches the skin.
  // Find the closest surface sample for a wound on a narrow or curved rig.
  const contact=at.clone(), sample=new T.Vector3()
  if(cut) {
    let best=Infinity
    for(const {vertices,index} of batches) {
      const get=i=>vertices[index?index.getX(i):i]
      const tri=new T.Triangle()
      for(let i=0;i<(index?.count ?? vertices.length);i+=3) {
        tri.a.fromArray(get(i));tri.b.fromArray(get(i+1));tri.c.fromArray(get(i+2))
        tri.closestPointToPoint(at,sample)
        const d=sample.distanceToSquared(at)
        if(d<best){best=d;contact.copy(sample)}
      }
    }
  }
  const radius=Math.max(.055,Math.min(1.6,extent[1]*.17))
  const bin=(x,y,z)=>{
    const u=((wide===0?x:z)-mid[wide])/extent[wide], v=(y-center.y)/extent[1]
    const w=((other===0?x:z)-mid[other])/extent[other]
    if(cut)return (x-contact.x)**2+(y-contact.y)**2+(z-contact.z)**2<radius*radius?1:0
    if(tear)return v>.29?1:v<-.16?(u<0?2:3):Math.abs(u)>.20?(u<0?4:5):0
    return (u>0?1:0)+(v<-.17?0:v<.17?2:4)+(w>0?6:0)
  }
  const midpoint=(a,b)=>a.map((n,i)=>(n+b[i])*.5)
  function split(a,b,c,depth) {
    // Split coarse voxel faces and sprite quads before partitioning. Fine
    // triangles remain intact so the original painted surface is retained.
    if(depth>0) {
      const ab=midpoint(a,b),bc=midpoint(b,c),ca=midpoint(c,a)
      split(a,ab,ca,depth-1);split(ab,b,bc,depth-1);split(ca,bc,c,depth-1);split(ab,bc,ca,depth-1)
      return
    }
    emit(bin((a[0]+b[0]+c[0])/3,(a[1]+b[1]+c[1])/3,(a[2]+b[2]+c[2])/3),a,b,c)
  }
  function emit(key,a,b,c) {
    if(!bins.has(key))bins.set(key,{p:[],rgb:[],uv:[]})
    const out=bins.get(key)
    for(const v of [a,b,c]) {
      out.p.push(v[0],v[1],v[2]);out.rgb.push(v[3],v[4],v[5]);out.uv.push(v[6],v[7])
    }
  }
  // Clip a slanted plane exactly, interpolating UVs and vertex paint.
  // Close the cut on each separate mesh so arms don't bridge to the torso.
  const distance=p=>(p[1]-center.y)/extent[1]+.18*(p[wide]-mid[wide])/extent[wide]
  function slice(a,b,c,seams) {
    const da=distance(a),db=distance(b),dc=distance(c)
    if(Math.min(da,db,dc)>=0)return emit(1,a,b,c)
    if(Math.max(da,db,dc)<=0)return emit(0,a,b,c)
    const sides=[[],[]]
    let p=c,d=dc
    for(const q of [a,b,c]) {
      const e=distance(q)
      if((d<0)!==(e<0)) {
        const t=d/(d-e), cut=p.map((n,i)=>n+t*(q[i]-n))
        sides[0].push(cut);sides[1].push(cut)
        seams.push([cut[0],cut[1],cut[2],.34,.004,.008,0,0])
      }
      sides[e<0?0:1].push(q)
      p=q;d=e
    }
    sides.forEach((poly,k)=>{for(let i=2;i<poly.length;i++)emit(k,poly[0],poly[i-1],poly[i])})
  }
  for(const {vertices,index} of batches) {
    const get=i=>vertices[index?index.getX(i):i]
    const depth=actor.species?4:triangles<500?2:triangles<2000?1:0
    const seams=[]
    for(let i=0;i<(index?.count ?? vertices.length);i+=3) {
      if(type==='slice')slice(get(i),get(i+1),get(i+2),seams)
      else split(get(i),get(i+1),get(i+2),depth)
    }
    if(seams.length && !actor.species) {
      const hub=[0,0,0,.12,.002,.004,0,0]
      for(const p of seams)for(let k=0;k<3;k++)hub[k]+=p[k]/seams.length
      for(let i=0;i<seams.length;i+=2) {
        emit(0,hub,seams[i],seams[i+1])
        emit(1,hub,seams[i+1],seams[i])
      }
    }
  }
  const mat=new T.MeshStandardMaterial({vertexColors:true,roughness:.76,side:T.DoubleSide,
    map:actor.species?root.material.map:null,alphaTest:actor.species ? .42:0})
  const parts=[]
  for(const [key,b] of bins) {
    const g=new T.BufferGeometry()
    g.setAttribute('position',new T.Float32BufferAttribute(b.p,3))
    g.setAttribute('color',new T.Float32BufferAttribute(b.rgb,3))
    g.setAttribute('uv',new T.Float32BufferAttribute(b.uv,2))
    // The destruction pool assigns an array of fading materials. Three
    // only submits grouped faces for a mesh with a material array.
    g.addGroup(0,b.p.length/3,0)
    g.computeVertexNormals()
    g.computeBoundingBox()
    const m=new T.Mesh(g,mat)
    g.boundingBox.getCenter(m.position)
    g.translate(-m.position.x,-m.position.y,-m.position.z)
    m.name='Actor fragment '+key
    m.userData.preserveTexture=true
    if(key===0)parts.unshift(m)
    else parts.push(m)
  }
  return {parts,mat,center}
}
