// On the OS kiosk (the adapter marks the document with data-hg-kiosk) Home is the Home Room:
// Escape, F2, the Home key, the typed command and the close button never leave the bare desk up.
// Without the mark (a desktop browser) Home stays the desk, as before.
import assert from 'node:assert/strict'
import {after,before,test} from 'node:test'
import {cityRequire} from '../../grid05a/build.mjs'

const html=new URL('../Pantheon.local.html',import.meta.url)
const {chromium}=cityRequire('playwright')
let browser
before(async()=>{
  browser=await chromium.launch({channel:'chrome',args:['--disable-background-networking','--disable-extensions',
    '--use-angle=swiftshader','--enable-unsafe-swiftshader']})
})
after(()=>browser?.close())

async function open(t,kiosk){
  const ctx=await browser.newContext({offline:true,serviceWorkers:'block',reducedMotion:'reduce',viewport:{width:1132,height:780}})
  const p=await ctx.newPage()
  const problems=[]
  // Not this change: the words engine throws this for a phrase typed from the room page, with or without the mark.
  const note=text=>{if(!text.includes('Sentence or layout too large'))problems.push(text.slice(0,156))}
  p.on('pageerror',e=>note(e.message))
  p.on('console',m=>{if(m.type()==='error')note(m.text())})
  t.after(async()=>{await ctx.close();assert.deepEqual(problems,[])})
  await p.goto(html.href)
  await p.waitForSelector('body[data-ready="true"]')
  // kiosk_inject.js sets this attribute from the isolated world before any key can reach the page
  if(kiosk)await p.evaluate(()=>document.documentElement.setAttribute('data-hg-kiosk','1'))
  return p
}
const at=p=>p.evaluate(()=>({place:document.getElementById('place').textContent,page:document.body.dataset.page,
  open:document.getElementById('heart').getAttribute('aria-expanded'),buds:document.getElementById('genie-ring').hidden,
  rooms:document.querySelectorAll('#homeRoom').length}))
const ROOM={place:'HOME ROOM',page:'room',open:'false',buds:true,rooms:1}
const typed=async(p,text)=>{await p.locator('#command').fill(text);await p.locator('#go').click()}
async function inPage(p){
  await p.keyboard.press('F2')
  assert.equal((await at(p)).open,'true','F2 opens the menu')
  await p.locator('#do-tune').click()
  await p.locator('#do-page-settings').click()
  const here=await at(p)
  assert.notEqual(here.page,'room');assert.notEqual(here.place,'HOME')
}

test('kiosk: every way home lands in the Home Room', {timeout:120_000},async t=>{
  const p=await open(t,true)
  assert.deepEqual(await at(p),ROOM)
  for(const key of ['Escape','F2']){ // from the open menu
    await p.keyboard.press('F2')
    assert.equal((await at(p)).open,'true')
    await p.keyboard.press(key)
    assert.deepEqual(await at(p),ROOM,key+' from the menu')
  }
  for(const key of ['Escape','Home']){ // from a desk page
    await inPage(p)
    await p.locator('#title').focus()
    await p.keyboard.press(key)
    assert.deepEqual(await at(p),ROOM,key+' from a page')
  }
  await inPage(p)
  await p.locator('#close').click()
  assert.deepEqual(await at(p),ROOM,'close button')
  await inPage(p)
  await typed(p,'home')
  assert.deepEqual(await at(p),ROOM,'typed home')
  // already home: the room is kept, not rebuilt
  await p.evaluate(()=>{window.keptRoom=document.getElementById('homeRoom')})
  await p.locator('#title').focus()
  await p.keyboard.press('Escape')
  await typed(p,'home')
  assert.deepEqual(await at(p),ROOM)
  assert.equal(await p.evaluate(()=>window.keptRoom===document.getElementById('homeRoom')),true)
  // words shaped on the desk are not the desk rest state: Escape still goes home
  await p.keyboard.press('F2');await p.keyboard.press('F2')
  await typed(p,'hello')
  await p.locator('body').press('Escape')
  assert.deepEqual(await at(p),ROOM)
})

test('desktop: Escape still returns to the desk', {timeout:60_000},async t=>{
  const p=await open(t,false)
  assert.equal((await at(p)).page,'room')
  await p.locator('#title').focus()
  await p.keyboard.press('Escape')
  assert.deepEqual(await at(p),{place:'HOME',page:'',open:'false',buds:true,rooms:0})
})
