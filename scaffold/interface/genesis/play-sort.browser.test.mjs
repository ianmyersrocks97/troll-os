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
