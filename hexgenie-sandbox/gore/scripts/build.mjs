import {build} from 'vite'
import {mkdir,readFile,writeFile,copyFile} from 'node:fs/promises'
import {resolve,join} from 'node:path'
import {createHash} from 'node:crypto'
import {bakeDummyVoronoi} from './bake-dummy.mjs'

const root=resolve(import.meta.dirname,'..')
const dist=join(root,'dist')
await bakeDummyVoronoi()
const result=await build({
  configFile:false,envDir:false,root,publicDir:false,logLevel:'warn',
  build:{
    write:false,minify:true,target:'es2022',lib:{entry:join(root,'src/index.ts'),name:'TrollGoreCore',formats:['iife']},
    rolldownOptions:{external:['three'],output:{globals:{three:'THREE'}}}
  }
})
const chunks=[result].flat().flatMap(v=>v.output).filter(v=>v.type==='chunk')
if(chunks.length!==1) throw new Error('Gore IIFE must contain exactly one JavaScript chunk')
const body=chunks[0].code
if(chunks[0].dynamicImports.length || chunks[0].imports.some(i=>i!=='three'))
  throw new Error('Gore IIFE may depend only on the host Three.js object')
const code=`(()=>{'use strict';const copies=new WeakMap();function install(THREE){\n${body}\nreturn TrollGoreCore;}\n`
  +`globalThis.TrollOSGore=Object.freeze({async createGoreSystem(options){const three=options?.THREE;if(!three||typeof three!=='object')throw new TypeError('Pass the host Three.js namespace as THREE');let lib=copies.get(three);if(!lib){lib=install(three);copies.set(three,lib);}return lib.createGoreSystem(options);}});})();\n`
await mkdir(dist,{recursive:true})
await writeFile(join(dist,'troll-gore.iife.js'),code)
const sha=createHash('sha256').update(code).digest('hex')
await writeFile(join(dist,'troll-gore.integrity.json'),JSON.stringify({file:'troll-gore.iife.js',bytes:Buffer.byteLength(code),sha256:sha},null,2)+'\n')
const notices=[]
for(const dependency of ['@dgreenheck/three-pinata','@dimforge/rapier3d-compat','three-bvh-csg','three-mesh-bvh','three-fluid-fx']) {
  const path=join(root,'node_modules',dependency)
  const metadata=JSON.parse(await readFile(join(path,'package.json'),'utf8'))
  for(const name of ['LICENSE','LICENSE.txt','LICENSE.md','LICENSE-APACHE','LICENSE-MIT','THIRD_PARTY_NOTICES.md']) {
    try { notices.push(`\n${dependency}@${metadata.version} · ${name}\n`+await readFile(join(path,name),'utf8')) }
    catch(error) { if(error.code!=='ENOENT') throw error }
  }
}
notices.push('\nBandinopla floor fluid and Pavel Dobryakov WebGL Fluid Simulation\n'+await readFile(join(root,'src/vendor/LICENSE-FluidV3Material.txt'),'utf8'))
await writeFile(join(dist,'THIRD-PARTY-NOTICES.txt'),notices.join('\n'))
await copyFile(join(root,'shared/gore-trigger.schema.json'),join(dist,'gore-trigger.schema.json'))
console.log('Troll OS Gore',Buffer.byteLength(code),'bytes',sha)
