import {createHash} from 'node:crypto'
import {readFileSync, writeFileSync, readdirSync} from 'node:fs'
import {resolve,join,relative} from 'node:path'
import {pathToFileURL} from 'node:url'
import {cityRequire,pinned} from '../grid05a/build.mjs'
import {loadShape} from './words.mjs'
import {readShapeFile,readScript} from './genie-core.mjs'
import {buildHeads} from './heads.mjs'
import {stageFont,expand} from './glyphs.mjs'
import {inkAreas} from './font-ink.mjs'

const here=import.meta.dirname.replaceAll('\\','/')
const root=resolve(process.env.CITY_ROOT||'C:/Repos/hexgenie-city').replaceAll('\\','/')
const read=name=>readFileSync(join(here,name),'utf8').replaceAll('\r','')
const sha=data=>createHash('sha256').update(data).digest('hex')
function verified(path,hash){
  const bytes=readFileSync(path)
  if(sha(bytes)!==hash)throw Error('Input changed: '+path)
  return bytes
}

// SF-5: the extended ramp order comes from the pinned font's outlines, so
// every load orders the same glyphs the same way.
async function staged(font){
  const out=await stageFont(font)
  out.a=inkAreas(font,expand(out).cps)
  return out
}
const text=name=>sha(Buffer.from(readFileSync(join(here,name),'utf8').replaceAll('\r\n','\n')))
// What the image packager (no Node in WSL) re-hashes to refuse a Home Room built from older sources: every local
// module in the bundle, plus the files the build reads without importing them into it.
function sourceDigests(moduleIds){
  const local=moduleIds.map(id=>relative(here,id.split('?')[0]).replaceAll('\\','/'))
    .filter((name,i)=>!moduleIds[i].startsWith('\0')&&!name.startsWith('..')&&!name.includes('node_modules')&&!name.includes(':'))
  const listed=['build.mjs','shell.html','spatial/room.css','spatial/build-art.mjs','spatial/boards.mjs','spatial/relief-pack.mjs',
    'spatial/guide.mjs','spatial/pack-lock.json','spatial/boards/inventory.json','spatial/relief-sprites/inventory.json',
    'words.mjs','genie-core.mjs','heads.mjs','glyphs.mjs','font-ink.mjs',
    ...readdirSync(here).filter(n=>n.endsWith('.css')),
    ...['shapes','recordings'].flatMap(d=>readdirSync(here+'/'+d).filter(n=>n.endsWith('.json')).map(n=>d+'/'+n))]
  return Object.fromEntries([...new Set([...local,...listed])].sort().map(name=>[name,text(name)]))
}
export async function build({desktop=false,spatial=false,inputs=null}={}){
  if(spatial&&desktop)throw Error('Choose one build variant')
  const art=spatial?await import('./spatial/build-art.mjs'):null
  const portal=here+'/vendor/coach-portal/three-headless.mjs'
  pinned('package-lock.json')
  const vite=await import(pathToFileURL(cityRequire.resolve('vite')))
  const atlas=pinned('src/renderer/atlas.png')
  const font=verified(process.env.HG_FONT||'C:/lbf-work/lb016/tools/materials/fonts/JetBrainsMono-Bold.ttf',
    '5590990c82e097397517f275f430af4546e1c45cff408bde4255dad142479dcb')
  const notice=verified(join(root,'src/renderer/atlas-OFL.txt'),'3d5fbb2d0e83919c8d9c6aa7a30e9554ef3448b0270f52a7520d49cc9ffa588f').toString().replaceAll('\r','')
  const heads=JSON.parse(verified(join(root,'src/scenes/characters/heads.json'),
    '4f14003b7de9829b3b4ecc7914968195e86ac84ba707a7eb32379eb85e602cac')).heads
  if(heads.length!==48)throw Error('Character catalog mismatch')
  const seeds=Object.fromEntries(heads.map(({file,size})=>[file.split('/').pop().split('.')[0],size]))
  // Raw GLBs and projected silhouettes remain out of the transferable build.
  const portraits=process.argv.includes('--private-heads')?buildHeads(root):[]
  const notes=read('../../../receipts/g1-notes-view.json')
  if(sha(notes)!=='a740eae5a24bba9428e26755d5b9aab37fa72a9a4d2409af7020eac45e5b8abb')throw Error('Unverified Notes view')
  const trials=read('../../../receipts/g1_model_views.json')
  if(sha(trials)!=='8f2d3234aefa47fdc3bf54b64504de490199b9da4ddcf2bc2178573f5971ec4f')throw Error('Unverified model history')
  const result=await vite.build({
    configFile:false,envFile:false,root:here,publicDir:false,logLevel:'error',
    define:{__NOTES_DESKTOP__:JSON.stringify(desktop),__GLYPHS__:JSON.stringify(await staged(font)),__NOTES__:notes,__TRIALS__:trials,__ATLAS__:JSON.stringify('data:image/png;base64,'+atlas.toString('base64')),__HEADS__:JSON.stringify(seeds),__PORTRAITS__:JSON.stringify(portraits)},
    resolve:{alias:{city:root+'/src',...(!spatial?{three:portal}:{})}},
    plugins:[art?.threePlugin(root,portal),{name:'city-inputs',enforce:'pre',load(id){
      if(id.startsWith(root+'/src/'))return pinned(id.slice(root.length+1).split('?')[0]).toString('utf8')
    }}],
    build:{write:false,minify:false,lib:{entry:here+(spatial?'/spatial/entry.mjs':'/entry.mjs'),formats:['iife'],name:'HexGenesis'}}
  })
  // Rollup labels each module with its path relative to process.cwd(). Normalize both
  // the City checkout and the local interface dir so `--check` works from any cwd.
  const cwd=process.cwd()
  const iface=resolve(here,'..').replaceAll('\\','/')
  const chunk=[result].flat()[0].output.find(item=>item.type==='chunk')
  if(inputs)Object.assign(inputs,sourceDigests(chunk.moduleIds))
  const code=chunk.code.replace(/^\t\/\/ ([^\r\n]+)$/gm,(full,p)=>{
    if(p.startsWith('\0')||p.startsWith('city/'))return full
    const abs=resolve(cwd,p).replaceAll('\\','/')
    if(abs.startsWith(root+'/'))return '\t// city/'+abs.slice(root.length+1)
    if(abs.startsWith(iface+'/'))return '\t// interface/'+abs.slice(iface.length+1)
    return full
  })
  if(code.includes(root))throw Error('Build output names the City checkout path')
  // H1b: the Home Room bundle carries the admission/loader modules. The plain
  // desk build and portal boards keep the existing three stub and omit them.
  if(spatial){
    for(const token of ['createGodMount','admitPack','reassembleChunks','createGodSlice','probeWebGPU']){
      if(!code.includes(token))throw Error('Spatial build missing H1b '+token)
    }
  }else if(code.includes('createGodMount')||code.includes('admitPack')||code.includes('reassembleChunks')){
    throw Error('Plain build must omit H1b modules')
  }
  const files=dir=>readdirSync(here+'/'+dir).filter(name=>name.endsWith('.json')).sort().map(name=>JSON.parse(read(dir+'/'+name)))
  const shapes=files('shapes').map(raw=>{readShapeFile(raw);return loadShape(raw)})
  const recordings=files('recordings').map(raw=>{readScript(raw);return raw})
  const styles=['surface.css','instruments.css','work.css',...(desktop?['notes-live.css']:[]),'tiers.css','pantheon.css','rest.css','pack-track.css','forge-studio.css','orb-hold.css','photo-task.css','professions.css'].map(read).join('\n')
  const shell=spatial?read('shell.html').replace('<noscript>',()=>art.localArt(root)+'\n<noscript>')
    .replace('HexGenieOS · Local desk','HexGenieOS · Home Room'):read('shell.html')
  return shell.replace('/*STYLE*/',()=>styles.replace('FONT_DATA',()=>font.toString('base64'))+(spatial?'\n'+read('spatial/room.css'):''))
    .replace('/*APP*/',()=>('const builtinPoints='+JSON.stringify(shapes)+';\nconst builtinRecordings='+JSON.stringify(recordings)+';\n'+code).replace(/<\/script/gi,'<\\/script'))
    .replace('FONT_LICENSE',()=>notice.replaceAll('&','&amp;').replaceAll('<','&lt;'))
}
if(process.argv[1]===import.meta.filename){
  const desktop=process.argv.includes('--desktop')
  if(desktop&&process.argv.includes('--private-heads'))throw Error('Choose one build variant')
  const spatial=process.argv.includes('--spatial')
  if(spatial&&process.argv.includes('--private-heads'))throw Error('Choose one build variant')
  const inputs={}
  const html=await build({desktop,spatial,inputs:spatial?inputs:null})
  if(spatial){
    const target=join(here,'Pantheon.local.html')
    // The OS image ships this exact build as its kiosk page. The pin is the only tracked trace of it:
    // the image packager refuses a Pantheon.local.html whose bytes differ from the pin (never a stale local file).
    const pinPath=join(here,'spatial/kiosk-room.pin.json')
    const pin=JSON.stringify({file:'Pantheon.local.html',bytes:Buffer.byteLength(html),sha256:sha(html),inputs},null,1)+'\n'
    if(process.argv.includes('--check')){
      if(readFileSync(target,'utf8').replaceAll('\r','')!==html.replaceAll('\r',''))throw Error('Rebuild with --spatial')
      if(readFileSync(pinPath,'utf8').replaceAll('\r','')!==pin)throw Error('Kiosk room pin differs: rebuild with --spatial')
    }else{writeFileSync(target,html);writeFileSync(pinPath,pin)}
    console.log('Local Home Room',target,Buffer.byteLength(html),'bytes',sha(html))
    process.exit(0)
  }
  if(desktop){
    const target=resolve('D:/hive-work/genesis-checks-1217/HexGenieOS-desktop.html')
    if(!html.includes('window.hexGenieSample')||!html.includes('workNotesLive'))throw Error('Desktop integration missing')
    if(process.argv.includes('--check')){
      if(readFileSync(target,'utf8')!==html)throw Error('Rebuild with --desktop')
    }else writeFileSync(target,html)
    console.log('Local sample desktop',target,sha(html))
    process.exit(0)
  }
  if(html.includes('hexGenieSample')||html.includes('typed-bridge-v1'))throw Error('Unexpected desktop capability')
  if(process.argv.includes('--private-heads')){
    const target=resolve('D:/hive-work/genesis-checks-1217/HexGenieOS-private-heads.html')
    writeFileSync(target,html)
    console.log('Local-only silhouette build',target,sha(html))
    process.exit(0)
  }
  if(process.argv.includes('--check')){
    if(read('HexGenieOS.html')!==html)throw Error('Rebuild HexGenieOS.html')
  }else writeFileSync(join(here,'HexGenieOS.html'),html)
  console.log('HexGenieOS.html',Buffer.byteLength(html),'bytes',sha(html))
}
