// The real page against a real coordinator: pictures are sorted by tap and by key, taken home as folders, and counted once.
import {test} from 'node:test'
import assert from 'node:assert/strict'
import {readFileSync,mkdtempSync,rmSync} from 'node:fs'
import {execFileSync} from 'node:child_process'
import {tmpdir} from 'node:os'
import {join} from 'node:path'
import {liveGenesis} from './live-genesis-helper.mjs'

const photos=join(import.meta.dirname,'fixtures/photos'),at=n=>join(photos,n)
const python='D:/Plans/hexGenieOS/runtime/python/Scripts/python.exe'
test('pictures are sorted into piles, downloaded unchanged, counted once, and hidden from the next person',async t=>{
  const {page:p,navigate,faults,requests}=await liveGenesis(t,{width:420,height:900})
  const posts=[]
  p.on('request',r=>{if(r.method()==='POST'&&r.url().endsWith('/api/play/run'))posts.push(r.postDataJSON())})
  const place=p.locator('#playsort'),said=text=>p.locator('#saidsort').filter({hasText:text}).waitFor()
  const press=name=>place.getByRole('button',{name,exact:true}).click()
  const pile=n=>p.locator('#sortPiles button').nth(n)
  await navigate('sort')
  await place.getByText('Choose the pictures, name your piles').waitFor()
  await p.getByLabel('Choose pictures').setInputFiles([at('photo-1200x900.jpg'),at('plain-300x200.png'),at('orient6.jpg'),at('plain-320x240.webp'),at('make-fixtures.py')])
  await said('4 pictures added. 1 file is not a JPEG, PNG or WebP picture and stayed out: make-fixtures.py.')
  for(const n of ['Family','Work']){await place.getByLabel('Name of a new pile').fill(n);await p.keyboard.press('Enter')}
  const image=n=>p.locator('#sortPicture img[alt^="Picture '+n+':"]')
  await image(1).waitFor()
  await p.waitForFunction(()=>document.querySelector('#sortPicture img')?.naturalWidth===1200)
  if(process.env.HG_SHOT)await p.screenshot({path:process.env.HG_SHOT})
  await p.locator('#sortPicture img').click()     // leaves the text box, so the focus is on nothing
  await p.keyboard.press('1')
  await image(2).waitFor()
  assert.equal(await p.locator('#command').inputValue(),'')
  await p.keyboard.press('2')
  await image(3).waitFor()
  await p.keyboard.press('1')
  await image(4).waitFor()
  await p.keyboard.press('Backspace')
  await image(3).waitFor()
  await p.keyboard.press('2')
  // The sorting waits while other places are open.
  await navigate('profiles');await navigate('sort')
  await image(4).waitFor()
  assert.equal(await pile(1).textContent(),'2 Work (2)')
  await p.keyboard.press('Backspace')     // straight after walking in
  await image(3).waitFor()
  await pile(1).click()
  await image(4).waitFor()
  await press('Put the rest in Not sure')
  await place.getByText('All 4 are sorted.').waitFor()
  await p.keyboard.press('Backspace')
  await image(4).waitFor()
  await p.keyboard.press('0')
  await place.getByText('All 4 are sorted.').waitFor()
  const wait=p.waitForEvent('download')
  await press('Download the piles')
  const file=await wait,dir=mkdtempSync(join(tmpdir(),'hg-sort-'))
  t.after(()=>rmSync(dir,{recursive:true,force:true}))
  await file.saveAs(join(dir,'s.zip'))
  execFileSync(python,['-c','import sys,zipfile;z=zipfile.ZipFile(sys.argv[1]);assert z.testzip() is None;z.extractall(sys.argv[2])',join(dir,'s.zip'),dir])
  for(const [a,b] of [['Family/photo-1200x900.jpg','photo-1200x900.jpg'],['Work/plain-300x200.png','plain-300x200.png'],['Work/orient6.jpg','orient6.jpg'],['Not sure/plain-320x240.webp','plain-320x240.webp']])
    assert.deepEqual(readFileSync(join(dir,a)),readFileSync(at(b)),a)
  await said('Saved to your progress: 3 XP.')
  const again=p.waitForEvent('download')
  await press('Download the piles');await again
  await said('Your download has 4 pictures')
  assert.equal(posts.length,1,'the same job counts once')
  assert.deepEqual([posts[0].game,posts[0].level,posts[0].tried,posts[0].correct],['picture-sort',1,3,3])
  assert.ok(!JSON.stringify(posts).includes('photo'),'no file name leaves the page')
  // More pictures after that are a run of their own; the first ones are not counted twice.
  await p.getByLabel('Choose pictures').setInputFiles([at('orient3.jpg'),at('orient8.jpg')])
  await image(5).waitFor()
  await p.keyboard.press('1');await image(6).waitFor();await p.keyboard.press('1')
  const more=p.waitForEvent('download')
  await press('Download the piles');await more
  await said('Saved to your progress: 2 XP.')
  assert.deepEqual(posts.map(r=>r.tried),[3,2])
  await place.getByLabel('Name of a new pile').fill('Medical bills')
  // Somebody else signs in from another tab.
  const other=(path,body)=>p.evaluate(async([path,body])=>{
    const {token}=JSON.parse(document.querySelector('meta[name="hg-coordinator"]').content)
    const r=await fetch(path,{method:'POST',headers:{'X-HG-Token':token,'Content-Type':'application/json'},body:JSON.stringify(body)})
    if(!r.ok)throw Error(path+' '+r.status)
    return r.json()
  },[path,body])
  const made=await other('/api/profiles',{name:'Second'})
  // While the pictures are being packed: nothing comes out, and everything is gone.
  let downloads=0
  p.on('download',()=>downloads++)
  await p.evaluate(()=>{
    const read=File.prototype.arrayBuffer
    window.go=()=>{}
    File.prototype.arrayBuffer=async function(){await new Promise(r=>{window.go=r});File.prototype.arrayBuffer=read;return read.call(this)}
  })
  await press('Download the piles')
  await said('Packing.')
  assert.equal(await place.getByRole('button',{name:'Choose pictures',exact:true}).isDisabled(),true)
  await other('/api/profiles/switch',{profile_id:(made.profile??made).id})
  await p.evaluate(()=>window.go())
  await place.getByText('Choose the pictures, name your piles').waitFor()
  assert.equal(await place.getByLabel('Name of a new pile').inputValue(),'','not even a half typed name is left')
  assert.equal(downloads,0)
  assert.equal(posts.length,2)
  await navigate('profiles');await navigate('sort')
  await place.getByText('Choose the pictures, name your piles').waitFor()
  assert.equal(await p.locator('#sortPicture img').count(),0)
  assert.equal(await pile(1).count(),0)
  // Without an answer about who is here, nothing is shown.
  await p.getByLabel('Choose pictures').setInputFiles(at('orient1.jpg'))
  await image(1).waitFor()
  await p.route('**/api/profiles',r=>r.request().method()==='GET'?r.abort():r.fallback())
  await navigate('profiles');await navigate('sort')
  await place.getByText('Your pictures are waiting. HIVE did not answer.').waitFor()
  assert.equal(await p.locator('#sortPicture').isVisible(),false)
  await p.unroute('**/api/profiles')
  await press('Try again')
  await image(1).waitFor()
  assert.deepEqual(faults,[])
})

test('a save that fails, is slow or belongs to somebody else never costs or moves a point',async t=>{
  const {page:p,navigate,faults}=await liveGenesis(t,{width:420,height:900})
  const place=p.locator('#playsort'),said=text=>p.locator('#saidsort').filter({hasText:text}).waitFor()
  const press=name=>place.getByRole('button',{name,exact:true}).click()
  const at1=n=>place.getByText('Picture '+n+' of').waitFor()
  const load=async(...names)=>p.getByLabel('Choose pictures').setInputFiles(names.map(at))
  const take=async()=>{const d=p.waitForEvent('download');await press('Download the piles');await d}
  const key=k=>p.keyboard.press(k)
  const posts=[]
  let hold=null,fail=false
  await p.route('**/api/play/run',async r=>{
    posts.push(r.request().postDataJSON())
    if(hold)await hold
    return fail?r.abort():r.fallback()
  })
  const gate=()=>{let go;hold=new Promise(r=>{go=r});return ()=>{hold=null;go()}}
  await navigate('sort')
  await place.getByText('Choose the pictures, name your piles').waitFor()
  await load('orient1.jpg','orient6.jpg','orient3.jpg')
  await said('3 pictures added.')
  await place.getByLabel('Name of a new pile').fill('Family');await key('Enter')
  await p.locator('#sortPicture img').click()
  // The ring lies over this place: the keys belong to the ring then.
  await key('F2')
  await p.locator('#genie-ring').waitFor()
  await key('1')
  assert.equal(await p.locator('#sortPiles button').first().textContent(),'1 Family (0)')
  await navigate('profiles');await navigate('sort')
  await at1(1)
  await key('1');await key('1');await key('1')
  // The save is slow, another picture is sorted meanwhile, and then the save fails.
  fail=true
  let go=gate()
  await take()
  await said('Saving.')
  await load('orient8.jpg');await at1(4)
  await key('1')
  go()
  await said('Not saved.')
  fail=false
  await press('Save again')
  await said('Saved to your progress: 3 XP.')
  assert.equal(posts[0].run_id,posts[1].run_id,'a resend is the same run')
  await take()
  await said('Saved to your progress: 1 XP.')
  assert.equal('seconds' in posts[2],false,'no made up time')
  // Fewer than were counted, then more again.
  await load('plain-300x200.png');await at1(5)
  await key('1');await key('Backspace');await key('Backspace');await key('0');await key('0')
  await take()
  await said('Your download has 5 pictures')
  await key('Backspace');await key('Backspace');await key('1');await key('1')
  await take()
  await said('Saved to your progress: 1 XP.')
  assert.deepEqual(posts.map(r=>r.tried),[3,3,1,1])
  // Start over while packing: the new start is left alone.
  await p.evaluate(()=>{
    const read=File.prototype.arrayBuffer
    File.prototype.arrayBuffer=async function(){await new Promise(r=>{window.go=r});File.prototype.arrayBuffer=read;return read.call(this)}
  })
  await press('Download the piles')
  await said('Packing.')
  await press('Start over')
  const name=place.getByLabel('Name of a new pile')
  await name.fill('Trips')
  let asked=0
  p.on('request',r=>{if(r.url().endsWith('/api/profiles'))asked++})
  await p.evaluate(()=>window.go())
  await p.waitForTimeout(200)
  assert.equal(asked,0)
  assert.equal(await name.inputValue(),'Trips')
  assert.equal(await name.evaluate(n=>n===document.activeElement),true)
  // The answer about the level is somebody else's: level 1. If they are here by then, nothing is sent.
  await key('Enter')
  let progress={profile:'somebody',games:[{id:'picture-sort',level:3}]},wait=null
  await p.route('**/api/play',async r=>{if(wait)await wait;return r.fulfill({json:progress})})
  await load('orient1.jpg');await at1(1);await p.locator('#sortPicture img').click();await key('1')
  await take()
  await said('Saved to your progress: 1 XP.')
  assert.equal(posts.at(-1).level,1)
  await load('orient6.jpg');await at1(2);await key('1')
  const slow=p.waitForRequest('**/api/play')
  let answer;wait=new Promise(r=>{answer=r})
  await take();await slow
  const second=await p.evaluate(async()=>{
    const {token}=JSON.parse(document.querySelector('meta[name="hg-coordinator"]').content)
    const post=async(path,body)=>(await fetch(path,{method:'POST',headers:{'X-HG-Token':token,'Content-Type':'application/json'},body:JSON.stringify(body)})).json()
    const made=await post('/api/profiles',{name:'Second'}),id=(made.profile??made).id
    await post('/api/profiles/switch',{profile_id:id})
    return id
  })
  await navigate('profiles');await navigate('sort')
  await place.getByText('Choose the pictures, name your piles').waitFor()
  progress={profile:second,games:[{id:'picture-sort',level:3}]}
  const before=posts.length
  answer()
  await p.waitForTimeout(200)
  assert.equal(posts.length,before)
  assert.deepEqual(faults.filter(f=>!/play\/run|ERR_FAILED/.test(String(f?.text??f))),[])
})
