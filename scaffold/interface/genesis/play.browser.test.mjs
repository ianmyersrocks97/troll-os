// The real page against a real coordinator: a finished Lantern Crossing is kept, and a ruled-out kind of game leaves the list.
import {test} from 'node:test'
import assert from 'node:assert/strict'
import {liveGenesis} from './live-genesis-helper.mjs'

const wins='rrrjrrrrrjrrrrrjrrrrrrrrr',falls='rrrrrr'
test('Lantern Crossing feeds the person\'s own progress, and they choose what to leave out',async t=>{
  const {page:p,navigate,faults,requests}=await liveGenesis(t)
  const runs=()=>requests.filter(([m,path])=>m==='POST'&&path==='/api/play/run').length
  const action=name=>p.getByRole('button',{name,exact:true}).click()
  const go=async moves=>{
    await p.locator('#crossing').focus()
    for(const c of moves)await p.keyboard.press(c==='r'?'ArrowRight':'ArrowUp')
  }
  const kept=text=>p.locator('#crossingKept').filter({hasText:text}).waitFor()
  await navigate('work')
  await action('Game level')
  await go(wins)
  await kept('Saved to your progress: 3 XP.')
  await action('Undo move')
  await action('Right')
  assert.match(await p.textContent('#preview'),/Crossing complete!/)
  await p.waitForTimeout(300)
  assert.equal(runs(),1,'winning again after undo is the same attempt')
  for(let i=0;i<4;i++){
    await action('Restart')
    await go(wins)
    await kept(i<3?'3 XP.':'Level 2 of planning is open.')
  }
  await action('Restart')
  await go(falls)
  assert.match(await p.textContent('#preview'),/Back at the start/)
  assert.equal(runs(),5)
  await go(wins)  // one fall makes it a weak run: the XP counts, nothing is lost
  await kept('3 XP.')

  await navigate('profiles')
  const box=p.locator('#playProgress')
  await box.getByText('XP so far: 18').waitFor()
  assert.match(await box.textContent(),/Planning: level 2 · 18 XP · 6 runs/)
  assert.match(await box.textContent(),/Your best at Lantern Crossing, level 1/)
  assert.match(await box.textContent(),/fit you: .*Hero City/)
  await box.getByLabel('Hand-eye coordination').check()
  await action('Save my choice')
  await p.waitForFunction(()=>!/fit you: .*Hero City/.test(document.querySelector('#playProgress').textContent))
  assert.match(await box.textContent(),/fit you: .*Lantern Crossing/)
  assert.equal(await box.getByLabel('Hand-eye coordination').isChecked(),true)
  await action('Enter guest sandbox')
  await box.getByText('Hidden while a guest is here.').waitFor()
  assert.doesNotMatch(await box.textContent(),/XP/)
  await action('Exit guest sandbox')
  await box.getByText('XP so far: 18').waitFor()
  assert.deepEqual(faults,[])
})

test('A crossing counts once whatever is undone, a refused save can be sent again, and an old page writes to nobody else',async t=>{
  const {page:p,navigate,faults,origin}=await liveGenesis(t)
  const action=name=>p.getByRole('button',{name,exact:true}).click()
  const go=async moves=>{
    await p.locator('#crossing').focus()
    for(const c of moves)await p.keyboard.press(c==='r'?'ArrowRight':'ArrowUp')
  }
  const kept=text=>p.locator('#crossingKept').filter({hasText:text}).waitFor()
  const posts=[]
  p.on('request',r=>{if(r.method()==='POST'&&r.url().endsWith('/api/play/run'))posts.push(r.postDataJSON())})
  const refuseOnce=(path,method)=>p.route('**'+path,r=>r.request().method()===method?
    r.fulfill({status:423,json:{detail:'STOP is latched'}}):r.fallback())
  // What another tab or program would do.
  const other=(path,body)=>p.evaluate(async([path,body])=>{
    const {token}=JSON.parse(document.querySelector('meta[name="hg-coordinator"]').content)
    const r=await fetch(path,{method:'POST',headers:{'X-HG-Token':token,'Content-Type':'application/json'},body:JSON.stringify(body)})
    if(!r.ok)throw Error(path+' '+r.status)
    return r.json()
  },[path,body])

  await navigate('work')
  await action('Game level')
  await go(falls)  // the fall must survive restart and undo
  await action('Restart')
  await action('Undo move')
  await refuseOnce('/api/play/run','POST')
  await go(wins)
  await kept('Not saved. HIVE is stopped.')
  await p.unroute('**/api/play/run')
  await action('Save again')
  await kept('Saved to your progress: 3 XP.')
  assert.equal(await p.getByRole('button',{name:'Save again'}).count(),0)
  assert.equal(posts.length,2)
  assert.deepEqual(posts[0],posts[1],'the same run is sent again, time included')
  assert.equal(posts[0].tried,4)
  await action('Restart')
  assert.equal(await p.textContent('#crossingKept'),'')
  await action('Undo move')
  await action('Undo move')
  await action('Right')
  await kept('Saved to your progress: 3 XP.')
  assert.equal(posts.length,2,'undoing a restart comes back to the finished attempt')

  await navigate('profiles')
  const box=p.locator('#playProgress'),said=p.locator('#playSaid'),speed=box.getByRole('checkbox',{name:'Speed'})
  await box.getByText('XP so far: 3').waitFor()
  assert.equal(await box.getByRole('group',{name:'Leave out games that need'}).count(),1)
  await refuseOnce('/api/play/avoid','PUT')
  await speed.check()
  await action('Save my choice')
  await said.filter({hasText:'Not saved. HIVE is stopped.'}).waitFor()
  assert.equal(await speed.isChecked(),true)
  assert.match(await box.textContent(),/XP so far: 3/)
  await p.unroute('**/api/play/avoid')
  await action('Save my choice')
  await said.filter({hasText:'Saved.'}).waitFor()
  assert.equal(await p.evaluate(()=>document.activeElement.textContent),'Save my choice')

  // Somebody else signs in from elsewhere. This page still shows the first person.
  const made=await other('/api/profiles',{name:'Second'})
  await other('/api/profiles/switch',{profile_id:(made.profile??made).id})
  await action('Save my choice')
  await said.filter({hasText:'Somebody else is signed in now.'}).waitFor()
  await box.getByText('Nothing finished yet').waitFor()
  assert.equal(await speed.isChecked(),false)
  await other('/api/profiles/guest/enter',{})
  await action('Refresh profiles')
  await box.getByText('Hidden while a guest is here.').waitFor()
  assert.deepEqual(faults,[])
})

test('A run whose save was cut off is never given to the next person',async t=>{
  const {page:p,navigate,faults}=await liveGenesis(t)
  const action=name=>p.getByRole('button',{name,exact:true}).click()
  const kept=text=>p.locator('#crossingKept').filter({hasText:text}).waitFor()
  const other=(method,path,body)=>p.evaluate(async([method,path,body])=>{
    const {token}=JSON.parse(document.querySelector('meta[name="hg-coordinator"]').content)
    const r=await fetch(path,{method,headers:{'X-HG-Token':token,'Content-Type':'application/json'},body:body&&JSON.stringify(body)})
    if(!r.ok)throw Error(path+' '+r.status)
    return r.json()
  },[method,path,body])
  const first=(await other('GET','/api/play')).profile
  await navigate('work')
  await action('Game level')
  await p.route('**/api/play/run',r=>r.abort())
  await p.locator('#crossing').focus()
  for(const c of wins)await p.keyboard.press(c==='r'?'ArrowRight':'ArrowUp')
  await kept('Not saved. HIVE did not answer.')
  await p.unroute('**/api/play/run')
  const made=await other('POST','/api/profiles',{name:'Second'})
  await other('POST','/api/profiles/switch',{profile_id:(made.profile??made).id})
  await action('Save again')
  await kept('Not saved. Somebody else is signed in now.')
  assert.equal((await other('GET','/api/play')).xp,0)
  await other('POST','/api/profiles/switch',{profile_id:first})
  assert.equal((await other('GET','/api/play')).xp,0)
  assert.deepEqual(faults,[])
})
