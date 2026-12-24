// Only the private Home Room variant carries the local board pairs, the 3D packs and Three.js.
// Keep the kiosk and the small transferable page free of raw art.
import {readFileSync} from 'node:fs'
import {createHash} from 'node:crypto'
import {join} from 'node:path'
import {GUIDES} from './boards.mjs'
import inventory from './boards/inventory.json' with {type:'json'}
import relief from './relief-sprites/inventory.json' with {type:'json'}
import {RELIEF_LAYOUT,RELIEF_LIMIT,reliefTemplate} from './relief-pack.mjs'

import lock from './pack-lock.json' with {type:'json'}
const digests=lock.three.files
function check(file,hash){
  const bytes=readFileSync(file)
  if(createHash('sha256').update(bytes).digest('hex')!==hash)throw Error('Home Room asset mismatch: '+file)
  return bytes
}
export function threePlugin(root,stub){
  const base=root+'/node_modules/three/'
  const main=base+'build/three.module.js'
  const loader=base+'examples/jsm/loaders/GLTFLoader.js'
  const exporter=base+'examples/jsm/exporters/GLTFExporter.js'   // H1b: tests only; unused by the room bundle
  return {
    name:'spatial-three-r187', enforce:'pre',
    resolveId(name,importer){
      if(name==='spatial-three')return main
      if(name==='spatial-loader')return loader
      if(name==='spatial-exporter')return exporter
      if(name==='three')return importer?.replaceAll('\\','/').startsWith(base)?main:stub
    },
    load(id){
      const path=id.replaceAll('\\','/').split('?')[0]
      if(path.startsWith(base))return check(path,digests[path.slice(base.length)]).toString('utf8')
    }
  }
}

export function localArt(root){
  const license=check(join(root,'node_modules/three/LICENSE'),digests.LICENSE).toString('utf8')
  const templates=['<template id="three-license">'+license+'</template>']
  for(const [file,record] of Object.entries(lock.packs)){
    const data=check(join(import.meta.dirname,file),record.sha256)
    if(data.length>4194304||data.length!==record.bytes)throw Error('Invalid launch pack size')
    templates.push('<template id="'+record.god+'-'+record.quality+'">'+data.toString('base64')+'</template>')
  }
  const scan=check(join(import.meta.dirname,'orchard-scan.jpg'),'ad2ca9320ed7d122edd7052337d3fc067184bf6dbdf56efb203623b9d2725fd5')
  templates.push('<template id="room-source">'+scan.toString('base64')+'</template>')
  if(Object.keys(RELIEF_LAYOUT).some(k=>relief[k]!==RELIEF_LAYOUT[k]))throw Error('Invalid pose geometry')
  const rig=readFileSync(join(import.meta.dirname,'guide.mjs'),'utf8').replaceAll('\r\n','\n')
  if(createHash('sha256').update(rig).digest('hex')!==relief.sourceSha256)
    throw Error('Rebake the 2.5D poses from the current guide')
  let atlasBytes=0
  for(const g of GUIDES){
    const meta=relief.files[g.id]
    if(meta.pack&&meta.pack!==lock.packs[g.id+'.glb'].sha256)throw Error('Run bake-pack-art.mjs: '+g.id+' changed')
    const data=check(join(import.meta.dirname,'relief-sprites',g.id+'.webp'),meta.sha256)
    atlasBytes+=data.length
    if(data.length!==meta.bytes||atlasBytes>RELIEF_LIMIT||data.toString('ascii',8,12)!=='WEBP')
      throw Error('Invalid pose layer')
    templates.push('<template id="'+reliefTemplate(g)+'">'+data.toString('base64')+'</template>')
  }
  for(const g of GUIDES)for(const kind of ['emotions','scenes']){
    const records=inventory.filter(row=>row.god===g.id&&row.group===kind&&row.usage==='local launch')
    if(records.length!==1)throw Error('Missing or duplicate launch sheet')
    const data=check(join(import.meta.dirname,'boards',g.id+'_'+kind+'.jpg'),records[0].sha256)
    if(data.length>750000||data.length!==records[0].bytes||data.readUInt16BE()!==0xffd8)
      throw Error('Malformed contact sheet')
    templates.push('<template id="relief-'+g.id+'-'+kind+'">'+data.toString('base64')+'</template>')
  }
  return templates.join('\n')
}
