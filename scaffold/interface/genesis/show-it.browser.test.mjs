// The four Stage 4 views in a real Chrome against the real coordinator, with throwaway test data and no network.
// Run: node --test scaffold/interface/genesis/show-it.browser.test.mjs   (HG_SHOTS=folder keeps the pictures)
// The World Tree part needs client/WorldTree.local.html (node client/build.mjs).
import {after,before,test} from 'node:test'
import assert from 'node:assert/strict'
import {spawn,spawnSync} from 'node:child_process'
import {closeSync,existsSync,mkdirSync,mkdtempSync,openSync,readFileSync,rmSync} from 'node:fs'
import {tmpdir} from 'node:os'
import {join,resolve} from 'node:path'
import {cityRequire} from '../grid05a/build.mjs'

const ROOT=resolve(import.meta.dirname,'../../..'),PYTHON='D:/Plans/hexGenieOS/runtime/python/Scripts/python.exe',TOKEN='show-it-test-token'
const shots=process.env.HG_SHOTS||''
let browser,server,work,base,launch,page
const problems=[],outside=[]
const wait=ms=>new Promise(r=>setTimeout(r,ms))
const api=(path,body)=>fetch(base+path,{method:body?'POST':'GET',headers:{'X-HG-Token':TOKEN,'Content-Type':'application/json'},body:body&&JSON.stringify(body)}).then(async r=>{assert.ok(r.ok,path+' '+r.status);return r.json()})
const shot=async name=>{if(shots){mkdirSync(shots,{recursive:true});await page.screenshot({path:join(shots,name+'.png'),fullPage:!name.startsWith('4')})}}
async function open(key){
  await page.fill('#command','home');await page.press('#command','Enter')
  await page.fill('#command',key);await page.press('#command','Enter')
}
before(async()=>{
  work=mkdtempSync(join(tmpdir(),'hg-show-'))
  // HIVE_OFFLINE_SWITCH: even a mistaken Yes could not reach the internet.
  const env={...process.env,PYTHONPATH:[ROOT,process.env.PYTHONPATH].filter(Boolean).join(';'),HIVE_FLIGHT_ROOT:join(work,'flight'),HIVE_OFFLINE_SWITCH:'1'}
  const seeded=spawnSync(PYTHON,['-B',join(import.meta.dirname,'fixtures/show-it-seed.py'),join(work,'state')],{cwd:ROOT,env:{...env,HIVE_OFFLINE_SWITCH:'0'},encoding:'utf8',timeout:600000})
  assert.equal(seeded.status,0,seeded.stderr)
  const log=join(work,'server.log'),ready=join(work,'ready.json'),fd=openSync(log,'a')
  server=spawn(PYTHON,['-B','-m','scaffold.coordinator.server','--state-dir',join(work,'state'),'--host','127.0.0.1','--port','0','--token',TOKEN,'--ready-file',ready,'--no-dbos'],{cwd:ROOT,env,stdio:['ignore',fd,fd]})
  closeSync(fd)
  // Only start-up: loading the code alone was measured at 3 minutes on the slow D: disk while a virtual machine ran.
  for(const end=Date.now()+600000;!base;await wait(200)){
    assert.ok(server.exitCode===null&&Date.now()<end,readFileSync(log,'utf8'))
    try{const info=JSON.parse(readFileSync(ready,'utf8'));if((await fetch(info.baseUrl+'/api/health',{headers:{'X-HG-Token':TOKEN}})).ok)({baseUrl:base,launchUrl:launch}=info)}catch{}
  }
  const made=await api('/api/planning/project',{goal:'Test plan: garden',tasks:['Dig the bed','Plant the seeds','Water them']})
  await api(`/api/planning/project/${made.project_id}/task`,{title:'Buy a fence',depends_on:[]})
  browser=await cityRequire('playwright').chromium.launch({channel:'chrome',args:['--disable-background-networking','--disable-extensions','--use-angle=swiftshader','--enable-unsafe-swiftshader']})
  page=await(await browser.newContext({viewport:{width:1180,height:900},reducedMotion:'reduce'})).newPage()
  page.setDefaultTimeout(60000)
  page.on('pageerror',e=>problems.push(e.message))
  page.on('request',r=>{if(/^(https?|wss?):/.test(r.url())&&!r.url().startsWith('http://127.0.0.1:')&&!r.url().startsWith('ws://127.0.0.1:'))outside.push(r.url())})
  await page.goto(launch);await page.waitForSelector('body[data-ready="true"]')
},{timeout:1500000})
after(async()=>{
  await browser?.close()
  if(server?.exitCode===null){server.kill();await new Promise(r=>server.once('exit',r))}
  // Windows lets go of the stopped server's files a moment later.
  for(let i=0;work;i++)try{rmSync(work,{recursive:true,force:true});break}catch(e){if(i>=60)throw e;await wait(500)}
})

test('Model Scout: No does nothing, a Yes is one keyboard or pointer click, and keeping works',async()=>{
  await open('scout')
  const note=page.locator('#hgScoutNote')
  await page.getByText('Licence: MIT').first().waitFor()
  await page.getByRole('button',{name:'Look for new models'}).click()
  await page.getByRole('group',{name:'Yes or no'}).waitFor()
  assert.match(await note.textContent(),/No model is downloaded/)
  await shot('1-model-scout')
  await page.getByRole('button',{name:'No, do nothing'}).click()
  assert.equal(await note.textContent(),'Nothing was done.')
  assert.equal((await api('/api/snapshot')).tasks.filter(t=>t.kind==='intent').length,0,'asking and No start no job')
  await page.getByRole('button',{name:'Look for new models'}).click()
  await page.getByRole('button',{name:'Yes, do this'}).press('Enter')
  await page.waitForFunction(()=>/offline/.test(document.querySelector('#hgScoutNote').textContent))
  await shot('1-model-scout-refusal')
  await page.getByRole('button',{name:/^Keep test-maker/}).click()
  await page.getByRole('button',{name:'Yes, do this'}).click()
  await page.waitForFunction(()=>/# Kept/.test(document.querySelector('#hgScoutNote').textContent))
  await page.getByRole('button',{name:/^Remove test-maker/}).waitFor()
  await shot('1-model-scout-kept')
})
test('Work map: next, blocked and what one change affects',async()=>{
  await open('workmap')
  await page.getByRole('button',{name:'What would a change to Dig the bed affect?'}).click()
  await page.getByText('If “Dig the bed” changes').waitFor()
  assert.match(await page.locator('#hgWorkMap').textContent(),/Plant the seeds: waits for Dig the bed/)
  await shot('3-work-map')
})
test('World Tree: a branch shows the real stage of what improves itself there',async()=>{
  assert.ok(existsSync(join(ROOT,'client/WorldTree.local.html')),'build client/WorldTree.local.html first')
  const desk=page
  page=await desk.context().newPage()
  page.on('pageerror',e=>problems.push('world: '+e.message))
  for(const end=Date.now()+120000;(await api('/api/show/stages')).stages.length<2;await wait(1000))assert.ok(Date.now()<end,'the tuner did not load')
  await page.goto(base+'/world');await page.waitForFunction(()=>globalThis.ready||globalThis.failed,null,{timeout:240000})
  await page.waitForTimeout(3000)
  await shot('4-world-tree-names')
  await page.keyboard.press('g')
  const branch=page.locator('#side .zones-list button',{hasText:'Kernel'})
  await branch.waitFor()
  assert.match(await branch.textContent(),/Keep: Order of waiting jobs/)
  assert.match(await page.locator('#side .zones-list button',{hasText:'Hive AI'}).first().textContent(),/Keep: Model Scout/)
  assert.doesNotMatch(await page.locator('#side .zones-list button',{hasText:'Sound & Audio'}).textContent(),/Watch|Suggest|Try|Keep/)
  await branch.scrollIntoViewIfNeeded()
  await shot('4-world-tree-list')
  await branch.click()
  await page.getByRole('list',{name:'What improves itself here'}).scrollIntoViewIfNeeded()
  await shot('4-world-tree-branch')
  await page.close();page=desk
},{timeout:480000})
test('Self-Tuning: the kept change is shown with its numbers, and Undo takes back that one',async()=>{
  await open('selftune')
  await page.getByText('Jobs waited less').waitFor()
  await shot('2-self-tuning')
  const sent=page.waitForRequest(r=>r.url().endsWith('/api/self-tune/undo'))
  const shown=(await api('/api/self-tune/status')).undo.entry
  await page.locator('#hgSelfTuneUndo').click()
  assert.deepEqual((await sent).postDataJSON(),{entry:shown})
  await page.getByText('Rolled back. Order of waiting background jobs: first come, first served.').waitFor()
  await page.getByText('There is nothing to undo.').waitFor()
  await shot('2-self-tuning-undone')
})
test('Trollie makes no small talk over an open page, and a real message still shows',async()=>{
  const said=()=>page.evaluate(()=>{const b=document.querySelector('#genie-says');return b.classList.contains('on')?b.textContent:''})
  await page.fill('#command','home');await page.press('#command','Enter')
  await page.waitForFunction(()=>document.querySelector('#genie-says').classList.contains('on'))
  await open('selftune')
  // What he was saying goes with his next frame, a sixth of a second at most when nothing may move.
  await page.waitForFunction(()=>!document.querySelector('#genie-says').classList.contains('on'),null,{timeout:1000})
  // Small talk comes at most about 11 seconds apart, so 15 quiet seconds are no accident.
  for(const end=Date.now()+15000;Date.now()<end;await wait(250))assert.equal(await said(),'')
  await page.locator('#genie').click({delay:900})
  await page.waitForFunction(()=>/^Pick anything/.test(document.querySelector('#genie-says').textContent))
  await page.keyboard.press('Escape')
  assert.match(await said(),/^Pick anything/)
})
test('no page error and nothing left this PC',()=>{assert.deepEqual(problems,[]);assert.deepEqual(outside,[])})
