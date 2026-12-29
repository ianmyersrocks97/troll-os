import * as T from 'three'
import {ConvexGeometry} from 'three/addons/geometries/ConvexGeometry.js'
import {DestructibleMesh,FractureOptions} from '@dgreenheck/three-pinata'
import {writeFile} from 'node:fs/promises'
import {resolve} from 'node:path'
import {torsoScale,demoPieceCount,demoSeeds} from '../src/fixtures/DummyProfile.mjs'

const encode=a=>Buffer.from(a.buffer,a.byteOffset,a.byteLength).toString('base64')

function compact(shape) {
  const p=shape.getAttribute('position'), n=shape.getAttribute('normal'), uv=shape.getAttribute('uv')
  const source=shape.getIndex(), mapped=new Map(), index=[], positions=[], normals=[], texcoords=[]
  for(let j=0;j<(source?.count ?? p.count);j++) {
    const i=source ? source.getX(j) : j
    const v=[p.getX(i),p.getY(i),p.getZ(i),n.getX(i),n.getY(i),n.getZ(i),uv.getX(i),uv.getY(i)]
    const key=v.join(',')
    if(!mapped.has(key)) {
      mapped.set(key,mapped.size)
      positions.push(...v.slice(0,3)); normals.push(...v.slice(3,6)); texcoords.push(...v.slice(6))
    }
    index.push(mapped.get(key))
  }
  if(mapped.size>65535) throw new Error('Unexpected topology size for a demo shard')
  return {positions:encode(Float32Array.from(positions)),normals:encode(Float32Array.from(normals)),
    uv:encode(Float32Array.from(texcoords)),index:encode(Uint16Array.from(index))}
}

function geometryPayload(shape) {
  const position=shape.getAttribute('position')
  const points=[]
  for(let i=0;i<position.count;i++)
    points.push(new T.Vector3(position.getX(i),position.getY(i),position.getZ(i)))
  const hull=new ConvexGeometry(points)
  try {
    const hullPoints=hull.getAttribute('position')
    const lookup=new Map(), verts=[], faces=[]
    for(let i=0;i<hullPoints.count;i++) {
      const at=[hullPoints.getX(i),hullPoints.getY(i),hullPoints.getZ(i)]
      const key=at.join(',')
      if(!lookup.has(key)) {
        lookup.set(key,lookup.size)
        verts.push(...at)
      }
      faces.push(lookup.get(key))
    }
    if(verts.length<12 || faces.length<12 || !shape.groups.some(g=>g.materialIndex===1))
      throw new Error('Baked shard requires a closed convex hull and an interior surface')
    return {
      ...compact(shape),
      groups:shape.groups.map(g=>[g.start,g.count,g.materialIndex]),
      hull:[encode(Float32Array.from(verts)),encode(Uint16Array.from(faces))]
    }
  } finally { hull.dispose() }
}

export async function bakeDummyVoronoi(out=resolve(import.meta.dirname,'../src/fixtures/dummy-voronoi.generated.json')) {
  const source=new T.BoxGeometry()
  const skin=new T.MeshBasicMaterial(), interior=new T.MeshBasicMaterial()
  const shape=new DestructibleMesh(source.clone().scale(...torsoScale),skin,interior)
  shape.updateMatrixWorld(true)
  try {
    const topology={
      attributes:Object.fromEntries(Object.entries(source.attributes).map(([name,a])=>[name,[a.itemSize,...a.array]])),
      index:[...source.getIndex().array],groups:source.groups.map(g=>[g.start,g.count,g.materialIndex])
    }
    const variants=demoSeeds.map(seed=>{
      const pieces=shape.fracture(new FractureOptions({
        fractureMethod:'voronoi',fragmentCount:demoPieceCount,seed,voronoiOptions:{mode:'3D'}
      }))
      try {
        if(pieces.length!==demoPieceCount) throw new Error('Unexpected number of real Three Piñata shards')
        return {seed,parts:pieces.map(p=>({center:p.position.toArray(),...geometryPayload(p.geometry)}))}
      } finally { for(const p of pieces) p.geometry.dispose() }
    })
    const json=JSON.stringify({version:1,scale:torsoScale,count:demoPieceCount,topology,variants})+'\n'
    if(Buffer.byteLength(json)>320*1024) throw new Error('Baked demo payload exceeded 320 KiB: '+Buffer.byteLength(json))
    await writeFile(out,json)
    return Buffer.byteLength(json)
  } finally {
    shape.geometry.dispose(); source.dispose(); skin.dispose(); interior.dispose()
  }
}

if(process.argv[1] && resolve(process.argv[1])===import.meta.filename)
  console.log('Baked dummy Voronoi:',await bakeDummyVoronoi(),'bytes')
