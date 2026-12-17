import {cityRequire} from './build.mjs'
import {connect} from './forge.mjs'
import {textView} from './text-view.mjs'
import {copyFileSync, mkdtempSync, cpSync, rmSync, unlinkSync} from 'node:fs'
import {join,resolve} from 'node:path'
import assert from 'node:assert/strict'

const root=mkdtempSync(resolve('artifacts/city-reconnect-'))
const browser=await cityRequire('playwright').chromium.launch({args:['--disable-webgl','--disable-background-networking']})
try{
  const page=await browser.newPage({offline:true,forcedColors:'active',viewport:{width:320,height:620}})
  const requests=[]
  await page.route('**/*',r=>{requests.push(r.request().url());return r.abort()})
  await page.setContent(textView())
  const poll=await connect(page,root)
  const caption=page.locator('#caption')
  await assert.rejects(poll())
  assert.match(await caption.innerText(),/Disconnected/)
  cpSync(process.argv[2],root,{recursive:true})
  assert.equal(await poll(),true)
  assert.equal(await poll(),false)
  const saved=await caption.innerText()
  assert.match(saved,/Failed.*1 of 1/s)
  assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth<=320),true)
  unlinkSync(join(root,'hive.sqlite3'))
  await assert.rejects(poll())
  assert.doesNotMatch(await caption.innerText(),/LIVE|Failed/)
  copyFileSync(join(process.argv[2],'hive.sqlite3'),join(root,'hive.sqlite3'))
  assert.equal(await poll(),true)
  assert.equal(await caption.innerText(),saved)
  assert.equal(await poll(),false)
  assert.deepEqual(requests,[])
  console.log('PASS offline text, narrow forced colors, unavailable store, same-checkpoint reconnect, duplicate suppression')
}finally{
  await browser.close()
  rmSync(root,{recursive:true})
}
