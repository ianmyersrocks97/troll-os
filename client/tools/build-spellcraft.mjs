// Use the same offline Three, MediaPipe and license pins as WorldTree.
import {createHash} from 'node:crypto'
import {readFileSync,writeFileSync} from 'node:fs'
import {join,resolve} from 'node:path'
import {pathToFileURL} from 'node:url'
import {cityRequire,pinned} from '../../scaffold/interface/grid05a/build.mjs'
import {bundle,handTracking,licences,root} from '../../scaffold/interface/genesis/arena/build-arena.mjs'
pinned('package-lock.json')
const vite=await import(pathToFileURL(cityRequire.resolve('vite')))
const here=resolve(import.meta.dirname,'../src/world/suite/lab')
const output=resolve(import.meta.dirname,'../Spellcraft.local.html')
const code=await bundle(vite,join(here,'main.js'))
const tracking=handTracking({pose:false})
if(!tracking) console.warn('Hand model missing. Keyboard and touch controls remain available.')
const html=readFileSync(join(here,'shell.html'),'utf8').replaceAll('\r','')
  .replace('<!--DATA-->',()=>[...licences().slice(0,2),tracking].join('\n'))
  .replace('/*APP*/',()=>code.replace(/<\/script/gi,'<\\/script').replace(/<!--/g,'<\\!--'))
if(html.includes(root)) throw Error('Local path leaked into the bundle')
if(process.argv.includes('--check')) {
  if(readFileSync(output,'utf8')!==html) throw Error('Rebuild Spellcraft.local.html')
} else writeFileSync(output,html)
console.log(output,Buffer.byteLength(html),'bytes',createHash('sha256').update(html).digest('hex'))