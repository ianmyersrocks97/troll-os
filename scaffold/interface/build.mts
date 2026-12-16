import {readFileSync,writeFileSync} from 'node:fs'
import {stripTypeScriptTypes} from 'node:module'
import {replay} from './replay.mts'
const read=(name:string)=>readFileSync(new URL(name,import.meta.url),'utf8').replaceAll('\r','')
const gate=replay(new URL('fixture.json',import.meta.url),1797411605000)
const run=[gate,replay(new URL('forge.json',import.meta.url),1797411607000)]
const modules=['inventory','campaign','stations','regions','wheel','profiles','layout','director','widgets','resources','journeys']
const script=modules.map(name=>stripTypeScriptTypes(read(name+'.mts'))
  .replace(/^import .*$/gm,'').replace(/^export /gm,'').replace(/[ \t]+$/gm,'')).join('\n')
const code='const recordings='+JSON.stringify(run).replaceAll('<','\\u003c')+';\n'+script+'\n'+read('desk.js')
new Function(code)
const html=read('desk.template.html').replace('/*INLINE*/',()=>code.replace(/<\/script/gi,'<\\/script'))
if(process.argv.includes('--check')){
  if(read('HexGenie.html')!==html) throw Error('Rebuild HexGenie.html')
}else writeFileSync(new URL('HexGenie.html',import.meta.url),html)
