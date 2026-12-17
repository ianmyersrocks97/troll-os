import {readFileSync,writeFileSync} from 'node:fs'
import {stripTypeScriptTypes} from 'node:module'
import {session15} from './session15.mts'
import {replay} from './replay.mts'
const read=(name:string)=>readFileSync(new URL(name,import.meta.url),'utf8').replaceAll('\r','')
const gate=replay(new URL('fixture.json',import.meta.url),1797411605000)
const run=[gate,replay(new URL('forge.json',import.meta.url),1797411607000),replay(new URL('tour.json',import.meta.url),1797411607000),session15()]
import {createHash} from 'node:crypto'
const manifest=readFileSync(new URL('../skills/site-preview-transfer/hive.capability.yaml',import.meta.url))
if(createHash('sha256').update(manifest).digest('hex')!=='14a778044473eae3aa5e5627898ae02bfcb2f8e3f93994b9112b6d86fc8cfa7f')
 throw Error('W11 capability does not match site_recipe.py pin')
// Extract only the reviewed scalar fields of this exact pinned manifest.
const yaml=manifest.toString()
const meta={id:yaml.match(/^id: (\S+)/m)![1],version:yaml.match(/^version: "([^"]+)"/m)![1],
 scope:yaml.match(/^scope: (\S+)/m)![1],seconds:Number(yaml.match(/wall_s: (\d+)/)![1]),
 steps:[...yaml.matchAll(/capability: ([\w.]+), action: (\w+)/g)].map(m=>m[1]+' / '+m[2])}
const modules=['poses','guide','graph','recipes','inventory','campaign','stations','regions','wheel','profiles','layout','director','widgets','resources','journeys']
const script=modules.map(name=>stripTypeScriptTypes(read(name+'.mts'))
  .replace(/^import .*$/gm,'').replace(/^export /gm,'').replace(/[ \t]+$/gm,'')).join('\n')
const streets=[0,1,2].map(i=>'data:image/webp;base64,'+readFileSync(new URL('grid05a/street-'+i+'.webp',import.meta.url)).toString('base64'))
const code='const streets='+JSON.stringify(streets)+';const meta='+JSON.stringify(meta)+';const recordings='+JSON.stringify(run).replaceAll('<','\\u003c')+';\n'+script+'\n'+read('desk.js')
new Function(code)
const html=read('desk.template.html').replace('/*INLINE*/',()=>code.replace(/<\/script/gi,'<\\/script'))
if(process.argv.includes('--check')){
  if(read('HexGenie.html')!==html) throw Error('Rebuild HexGenie.html')
}else writeFileSync(new URL('HexGenie.html',import.meta.url),html)
