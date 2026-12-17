import {session15} from '../session15.mts'
import { createHash } from 'node:crypto'
import { createRequire } from 'node:module'
import { readFileSync, writeFileSync } from 'node:fs'
import { join, resolve } from 'node:path'
import { pathToFileURL } from 'node:url'
import hashes from './city-sha256.json' with {type:'json'}

const root = resolve(process.env.CITY_ROOT || 'C:/Repos/hexgenie-city').replaceAll('\\','/')
const here = import.meta.dirname.replaceAll('\\','/')
export const cityRequire = createRequire(join(root,'package.json'))
export function pinned(path) {
  const data = readFileSync(join(root,path))
  if(createHash('sha256').update(data).digest('hex')!==hashes[path]) throw Error('City source mismatch: '+path)
  return data
}
function once(source,anchor,replacement) {
  if(source.split(anchor).length!==2) throw Error('Expected one source anchor: '+anchor)
  return source.replace(anchor,()=>replacement)
}

// Apply the adapter to editable TypeScript in memory, before Vite compiles it.
function extend(path,source) {
  const change = (anchor,replacement) => {source=once(source,anchor,replacement)}
  if(path==='src/renderer/index.ts') {
    source = "import {interfaceLayer} from 'grid-layer'\n"+source
    change('const passB = pass(PASS_B, {','const ui = interfaceLayer();\n  const passB = pass(PASS_B, { tUI: ui.tUI,')
    change('const passC = pass(PASS_C, {','const passC = pass(PASS_C, { tPaper: ui.tPaper,')
    change('export interface AsciiRenderer {','export interface AsciiRenderer {\n  setInterface(grid: import(\'grid-adapter\').Grid | null): void;')
    change('onContextRestored: null,','onContextRestored: null, setInterface: ui.set,')
    change('draw(passB, glyphRT[cur]);','ui.sync(L.cols,L.rows);\n      draw(passB, glyphRT[cur]);')
    change('api.onContextRestored?.();','ui.restore(); api.onContextRestored?.();')
    change('atlasImage?.dispose();','ui.dispose(); atlasImage?.dispose();')
  }
  if(path==='src/renderer/shaders.ts') {
    change('uniform sampler2D tPrev;','uniform sampler2D tUI;\nuniform sampler2D tPrev;')
    change('  int band = uHg > 0.5 ?',[
      '  vec4 ui = texelFetch(tUI, ivec2(C.x, int(uGrid.y)-1-C.y), 0);',
      '  if (ui.a > 0.0) { gl_FragColor = ui; return; }',
      '  int band = uHg > 0.5 ?'
    ].join('\n'))
    change('uniform sampler2D tGlyph;','uniform sampler2D tPaper;\nuniform sampler2D tGlyph;')
    change('  vec3 bg = uBg +',[
      '  vec4 paper = texelFetch(tPaper, ivec2(int(c.x), int(uGrid.y)-1-int(c.y)), 0);',
      '  vec3 bg = paper.a > 0.0 ? paper.rgb + glow : uBg +'
    ].join('\n'))
  }
  return source
}

export async function buildCard() {
  for(const path of Object.keys(hashes)) pinned(path)
  const {build} = await import(pathToFileURL(cityRequire.resolve('vite')))
  // Only reviewed captions cross the build boundary. Omit routes, IDs and raw events.
  const recording=session15()
  const captions=recording.frames.map(frame=>{
    const {task,blocker,artifact,truth}=frame.tasks.at(-1)
    if(truth!=='verified'||frame.tasks[0].state!=='blocked')throw Error('Unverified Session 15 frame')
    return {task,blocker,artifact,stamp:new Date(frame.ts).toISOString()}
  })
  const result = await build({
    define:{__CAPTIONS__:JSON.stringify(captions),__REPLAY_LABEL__:JSON.stringify(recording.caption)},
    configFile:false,envFile:false,root:here,publicDir:false,logLevel:'error',
    resolve:{alias:{city:root+'/src','grid-layer':here+'/layer.js','grid-adapter':here+'/../widgets.mts',three:root+'/node_modules/three/build/three.module.js'}},
    plugins:[{name:'pinned-city-source',enforce:'pre',load(id) {
      if(!id.startsWith(root+'/src/')) return
      const path=id.slice(root.length+1).split('?')[0]
      const bytes=pinned(path)
      if(path.endsWith('.png')) return 'export default "data:image/png;base64,'+bytes.toString('base64')+'"'
      return extend(path,bytes.toString('utf8'))
    }}],
    build:{write:false,minify:false,lib:{entry:here+'/card.js',formats:['iife'],name:'GridCard'}}
  })
  const code=[result].flat()[0].output.find(item=>item.type==='chunk').code
  return readFileSync(join(here,'shell.html'),'utf8').replace('/*ENTRY*/',()=>code.replaceAll('</script','<\\/script'))
}
if(process.argv[1]===import.meta.filename) writeFileSync(resolve(process.argv[2]||'CityGrid.html'),await buildCard(),{flag:'wx'})
