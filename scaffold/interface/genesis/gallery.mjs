// Private, local verification of the exact built file. Never use a real user profile.
import {cityRequire} from '../grid05a/build.mjs'
import assert from 'node:assert/strict'
import {mkdirSync,readFileSync,writeFileSync} from 'node:fs'
import {resolve} from 'node:path'
import {pathToFileURL} from 'node:url'
import {createHash} from 'node:crypto'
const sha=d=>createHash('sha256').update(d).digest('hex')
const path=resolve(process.argv[3]||resolve(import.meta.dirname,'HexGenieOS.html'))
const target=pathToFileURL(path).href
const build=sha(readFileSync(path))
const dir=resolve(process.argv[2]||'captures',build.slice(0,12))
mkdirSync(dir,{recursive:true})
const evidence={build,shots:[],remote:0,errors:[]}
const browser=await cityRequire('playwright').chromium.launch({channel:'chrome',
  args:['--disable-background-networking','--disable-extensions','--disable-gpu']})
try{
  const p=await browser.newPage({offline:true,serviceWorkers:'block',reducedMotion:'reduce',viewport:{width:1280,height:820}})
  p.on('pageerror',err=>evidence.errors.push(err.message))
  await p.route('**/*',route=>{
    if(route.request().url()===target)return route.continue()
    evidence.remote++;return route.abort()
  })
  p.setDefaultTimeout(5500)
  const settle=()=>p.evaluate(()=>new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(()=>requestAnimationFrame(()=>r(true))))))
  const cmd=async text=>{await p.fill('#command',text);await p.press('#command','Enter');await settle()}
  const click=label=>p.getByRole('button',{name:label,exact:true}).click()
  const choose=(label,key)=>p.getByLabel(label,{exact:true}).selectOption(key)
  const resize=(w,h)=>p.setViewportSize({width:w,height:h})
  const shot=async name=>{
    await settle()
    const info=await p.evaluate(()=>({cols:genieStats.cols,rows:genieStats.rows,shape:genieStats.shape,
      width:innerWidth,height:innerHeight,x:document.documentElement.scrollWidth}))
    assert.ok(info.rows*info.cols<=36000&&info.cols<=360)
    assert.ok(info.x<=info.width+1,name+' overflow '+info.x+'/'+info.width)
    const bytes=await p.screenshot({path:resolve(dir,name+'.png'),fullPage:true,animations:'disabled'})
    evidence.shots.push({name,...info,sha256:sha(bytes)})
  }
  await p.goto(target)
  await p.waitForSelector('body[data-ready]')
  await p.evaluate(()=>document.fonts.ready)
  await shot('home')
  for(const place of ['menu','settings','phone','clock','map','tiers','forge','packs','setup','sleep','inbox']){
    await cmd(place);await shot(place)
  }
  await cmd('packs');await click('Open local pack');await shot('pack-open')
  await cmd('forge');await p.locator('.forge-studio summary').first().click()
  await p.locator('.fs-workshop').evaluate(el=>el.scrollIntoView({block:'center'}))
  await shot('shape-studio')
  for(const mode of ['think','acting','explain','compare','unknown']){
    await cmd('home');await cmd(mode);await shot(mode)
  }
  await cmd('work');await click('Load sample');await shot('work')
  await p.locator('#workTrial summary').click()
  await p.locator('#workTrial').evaluate(el=>el.scrollIntoView({block:'center'}))
  await shot('work-model-history')
  await click('App code');await shot('app')
  await click('Game level');await shot('game')
  for(const mood of ['city','neighborhood','space','greek','violet']){
    await cmd('forge');await choose('Mood',mood);await cmd('home')
    await shot('home-'+mood);await cmd('menu');await shot('menu-'+mood)
  }
  for(const mat of ['jelly','paper','water','cloth','crystal','fire']){
    await cmd('forge');await choose('Material',mat);await cmd('home');await shot('touch-'+mat)
  }
  await cmd('forge');await choose('Material','jelly')
  if(process.argv[3]){
    await p.getByText('Preview expressions',{exact:true}).click()
    await click('Show face')
    await shot('head-01')
    for(let n=1;n<48;n++){
      await click('Next face')
      if([8,13,33,47].includes(n))await shot('head-'+(n+1))
    }
    await click('Next face')
    assert.match(await p.textContent('#response'),/Silhouette 1 of 48/)
  }
  await cmd('home')
  for(const [w,h] of [[390,844],[320,568],[240,240]]){
    await resize(w,h)
    for(const place of ['home','menu','clock','phone','forge','tiers']){
      await cmd(place);await shot(place+'-'+w)
    }
  }
  assert.deepEqual(evidence.errors,[])
  assert.equal(evidence.remote,0)
  assert.equal(sha(readFileSync(path)),build,'html changed')
  writeFileSync(resolve(dir,'manifest.json'),JSON.stringify(evidence,null,2)+'\n')
  console.log(dir,evidence.shots.length,'screens, no requests outside the file')
}finally{await browser.close()}
