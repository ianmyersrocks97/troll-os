// Optional, only to regenerate the Haunt sample. No game or user data is exported.
// node client/tools/export-village.mjs path/to/VisualLab/Assets/WindmillHollow.json
import {writeFileSync,readFileSync} from 'node:fs'
import {resolve,dirname} from 'node:path'
import {pathToFileURL} from 'node:url'
import {cityRequire,pinned} from '../../scaffold/interface/grid05a/build.mjs'
import {createVillage} from '../src/world/suite/lab/village.js'
const args=process.argv.slice(2)
if(!args[0]?.endsWith('WindmillHollow.json')) throw Error('Pass the target WindmillHollow.json path')
pinned('package-lock.json')
const T=await import(pathToFileURL(resolve(dirname(cityRequire.resolve('three')),'three.module.js')))
const scene=new T.Scene()
createVillage(T,scene,false)
scene.updateMatrixWorld()
const shapes=[],groups=new Map(),shapeIds=new Map()
const p=new T.Vector3(),s=p.clone(),q=new T.Quaternion(),m=new T.Matrix4(),c=new T.Color()
const four=x=>Math.round(x*10000)/10000
function flipped(array) {
  return Array.from(array,(n,i)=>four(i%3===2?-n:n))
}
function geometry(g) {
  if(!shapeIds.has(g.id)) {
    const v=g.getAttribute('position'),n=g.getAttribute('normal')
    const index=g.index?Array.from(g.index.array):Array.from({length:v.count},(_,i)=>i)
    for(let i=0;i<index.length;i+=3) [index[i+1],index[i+2]]=[index[i+2],index[i+1]]
    shapeIds.set(g.id,shapes.length)
    shapes.push({v:flipped(v.array),n:flipped(n.array),i:index})
  }
  return shapeIds.get(g.id)
}
const roots=['Sails','Waystone'].map(name=>scene.getObjectByName(name))
const pivot=o=>({x:four(o.position.x),y:four(o.position.y),z:four(-o.position.z)})
scene.traverse(o=>{
  if(!o.isMesh || o.userData.skipStructure) return
  const id=o.userData.semanticId
  if(!id) throw Error('No semantics for '+o.name)
  const shape=geometry(o.geometry)
  let root=o
  while(root.parent && root.parent!==scene) root=root.parent
  const pivotId=roots.indexOf(root)+1
  const isGround=!!o.userData.wizardSurface
  const solid=isGround || !!o.userData.solid
  const glow=o.material.emissive.getHex()!==0
  const shades=o.castShadow || id===222
  for(let i=0;i<(o.isInstancedMesh?o.count:1);i++) {
    if(o.isInstancedMesh) {
      o.getMatrixAt(i,m);m.premultiply(o.matrixWorld)
      o.getColorAt(i,c)
    } else { m.copy(o.matrixWorld);c.copy(o.material.color) }
    m.decompose(p,q,s)
    if(pivotId) p.sub(root.position)
    const tint=c.getHexString()
    const key=[shape,id,tint,+solid,+glow,pivotId,+shades].join('-')
    if(!groups.has(key)) groups.set(key,{id,shape,tint,solid,glow,shades,pivot:pivotId,poses:[]})
    // Reflect Z and the winding for the Y-up, positive-forward client.
    groups.get(key).poses.push(...[p.x,p.y,-p.z,-q.x,-q.y,q.z,q.w,s.x,s.y,s.z].map(four))
  }
})
const data='{"sails":'+JSON.stringify(pivot(roots[0]))+',"gem":'+JSON.stringify(pivot(roots[1]))+
  ',"shapes":[\n'+shapes.map(x=>JSON.stringify(x)).join(',\n')+'],\n"batches":[\n'+
  Array.from(groups.values(),x=>JSON.stringify(x)).join(',\n')+']}\n'
if(args.includes('--check')) {
  if(readFileSync(resolve(args[0]),'utf8').replaceAll('\r','')!==data) throw Error('Rebuild WindmillHollow.json')
} else writeFileSync(resolve(args[0]),data)
console.log(shapes.length,'geometries,',groups.size,'batches,',Buffer.byteLength(data),'bytes')