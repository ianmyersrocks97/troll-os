// node render.mjs speed   |   still <seconds> <out.png> [plain]   |   node render.mjs clip <out.mp4>
import {readFileSync,writeFileSync,mkdirSync} from 'node:fs'
import {spawn} from 'node:child_process'
import {once} from 'node:events'
import {pathToFileURL} from 'node:url'
import {createHash} from 'node:crypto'
import {resolve} from 'node:path'
const top=resolve(import.meta.dirname,'../../..').replaceAll('\\','/'),hive=top+'/scaffold/interface/genesis'
const city=resolve(process.env.CITY_ROOT||'C:/Repos/hexgenie-city').replaceAll('\\','/')
const use=p=>import(pathToFileURL(p))
const {cityRequire}=await use(hive+'/../grid05a/build.mjs')
const {threePlugin}=await use(hive+'/spatial/build-art.mjs')
const {stageFont,expand}=await use(hive+'/glyphs.mjs')
const {inkAreas}=await use(hive+'/font-ink.mjs')
const font=readFileSync('C:/lbf-work/lb016/tools/materials/fonts/JetBrainsMono-Bold.ttf')
if(createHash('sha256').update(font).digest('hex')!=='5590990c82e097397517f275f430af4546e1c45cff408bde4255dad142479dcb')throw Error('Font changed')
const glyphs=await stageFont(font);glyphs.a=inkAreas(font,expand(glyphs).cps)
const vite=await use(cityRequire.resolve('vite'))
const built=await vite.build({configFile:false,envFile:false,root:hive,publicDir:false,logLevel:'error',define:{__GLYPHS__:JSON.stringify(glyphs)},
  resolve:{alias:{hive,city:city+'/src'}},plugins:[threePlugin(city,hive+'/vendor/coach-portal/three-headless.mjs')],
  build:{write:false,minify:false,lib:{entry:import.meta.dirname.replaceAll('\\','/')+'/page.mjs',formats:['iife'],name:'Clip'}}})
const code=[built].flat()[0].output.find(o=>o.type==='chunk').code
const html='<!doctype html><style>@font-face{font-family:JetBrains;src:url(/font.ttf);font-weight:700}body{margin:0;background:#06050d}</style><body><script src="/page.js"></script>'
const {chromium}=cityRequire('playwright')
const browser=await chromium.launch({channel:'chrome',args:['--use-angle=d3d11','--enable-gpu','--ignore-gpu-blocklist']})
try{
  const page=await browser.newPage()
  page.on('console',m=>{if(m.type()==='error')console.error(m.text())})
  await page.route('**/*',r=>{                      // everything comes from disk: no server, no network
    const path=new URL(r.request().url()).pathname,glb=/^\/glb\/([a-z_]+\.glb)$/.exec(path)
    if(path==='/')return r.fulfill({contentType:'text/html',body:html})
    if(path==='/page.js')return r.fulfill({contentType:'text/javascript',body:code})
    if(path==='/font.ttf')return r.fulfill({contentType:'font/ttf',body:font})
    if(glb)return r.fulfill({contentType:'model/gltf-binary',body:readFileSync(top+'/output/pantheon_glb/'+glb[1])})
    return r.abort()
  })
  await page.goto('http://clip.local/')
  await page.waitForFunction(()=>window.ready||window.failed,null,{timeout:180000})
  const failed=await page.evaluate(()=>window.failed);if(failed)throw Error(failed)
  const shot=(t,plain)=>page.evaluate(([t,plain])=>window.frame(t,plain),[t,plain])
  const [mode,...rest]=process.argv.slice(2)
  if(mode==='still'){
    const {info,url}=await shot(Number(rest[0]),rest[2]==='plain');writeFileSync(rest[1],Buffer.from(url,'base64'));console.log(info)
  }else if(mode==='speed'){
    console.log(await page.evaluate(()=>{const ms=[];for(let i=0;i<60;i++){const a=performance.now();window.frame(i/30,false,false);ms.push(performance.now()-a)}ms.sort((a,b)=>a-b);return {median:ms[30],p95:ms[57]}}))
  }else{
    const FPS=30,ff=spawn('ffmpeg',['-y','-v','error','-f','image2pipe','-framerate',FPS,'-i','-','-vf','crop=trunc(iw/2)*2:trunc(ih/2)*2','-c:v','libx264','-crf','24','-preset','slow',
      '-pix_fmt','yuv420p','-movflags','+faststart',rest[0]],{stdio:['pipe','inherit','inherit']})
    const start=Date.now()
    for(let i=0;i<FPS*3;i++){const {url}=await shot(i/FPS);if(!ff.stdin.write(Buffer.from(url,'base64')))await once(ff.stdin,'drain')}
    ff.stdin.end();const [exit]=await once(ff,'close');if(exit)throw Error('ffmpeg '+exit)
    console.log('90 frames in',(Date.now()-start)/1000,'s')
  }
}finally{await browser.close()}
