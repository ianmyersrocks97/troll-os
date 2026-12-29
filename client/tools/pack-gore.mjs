// Run after npm run build in hexgenie-sandbox/gore. The release builder then
// works offline with the same pinned inputs, without installing a physics stack.
import {createHash} from 'node:crypto'
import {mkdirSync,readFileSync,writeFileSync} from 'node:fs'
import {gzipSync} from 'node:zlib'
import {join,resolve} from 'node:path'
const dist=resolve(import.meta.dirname,'../../hexgenie-sandbox/gore/dist')
const dest=resolve(import.meta.dirname,'../src/world/suite/optional')
const sha=b=>createHash('sha256').update(b).digest('hex')
const manifest=JSON.parse(readFileSync(join(dist,'troll-gore.integrity.json'),'utf8'))
const code=readFileSync(join(dist,'troll-gore.iife.js'))
if(code.length!==manifest.bytes || sha(code)!==manifest.sha256)throw Error('Rebuild gore before packing')
const notices=readFileSync(join(dist,'THIRD-PARTY-NOTICES.txt'),'utf8').replaceAll('\r','')
const compressed=gzipSync(code,{level:9})
const lock={runtime:sha(compressed),notice:sha(notices),source:manifest.sha256}
mkdirSync(dest,{recursive:true})
for(const [name,contents] of [
  ['gore-runtime.js.gz',compressed],['gore-licenses.txt',notices],
  ['gore-lock.json',JSON.stringify(lock,null,2)+'\n']]) {
  const path=join(dest,name)
  if(process.argv.includes('--check')){
    const file=typeof contents==='string'?readFileSync(path,'utf8').replaceAll('\r',''):readFileSync(path)
    if(typeof file==='string'?file!==contents:!file.equals(contents))throw Error('Repack '+name)
  } else writeFileSync(path,contents)
}
console.log('Embedded optional gore function',compressed.length,lock.runtime)
