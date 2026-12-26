import {cityRequire} from '../grid05a/build.mjs'
import {mkdirSync} from 'node:fs'
import {resolve} from 'node:path'
import {pathToFileURL} from 'node:url'
const dest=resolve(process.argv[2]||'captures')
mkdirSync(dest,{recursive:true})
const browser=await cityRequire('playwright').chromium.launch({channel:'chrome',args:['--disable-gpu','--disable-background-networking','--disable-extensions']})
try{
  const p=await browser.newPage({offline:true,serviceWorkers:'block',reducedMotion:'reduce',viewport:{width:1180,height:800}})
  p.on('pageerror',e=>console.error(e.message))
  p.on('console',m=>{if(m.type()==='error')console.error(m.text().slice(0,220))})
  p.setDefaultTimeout(3500)
  const snap=async name=>{
    await p.evaluate(()=>new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(()=>r(true)))))
    await p.screenshot({path:resolve(dest,name+'.png'),fullPage:true})
  }
  await p.goto(pathToFileURL(resolve(import.meta.dirname,'HexGenieOS.html')).href)
  await p.waitForSelector('body[data-ready]')
  await p.evaluate(()=>document.fonts.ready)
  console.log(await p.evaluate(()=>window.genieStats))
  await snap('home')
  await p.keyboard.press('F2')
  await snap('menu')
  await p.click('#do-tune')
  await p.click('#do-page-settings')
  await snap('settings')
  await p.getByRole('button',{name:'Forge',exact:true}).click()
  await snap('forge')
  await p.keyboard.press('Escape')
  await p.setViewportSize({width:390,height:844})
  await snap('phone')
  await p.keyboard.press('F2')
  await snap('phone-menu')
  await p.click('#do-daily')
  await p.click('#do-page-messages')
  await p.getByRole('button',{name:'Work',exact:true}).click()
  await p.getByRole('button',{name:'Load sample'}).click()
  await p.setViewportSize({width:1320,height:900})
  await snap('work')
}finally{await browser.close()}
