// The real page against a real coordinator: all six games are played to an end and kept once, and only the games that fit are offered.
import {test} from 'node:test'
import assert from 'node:assert/strict'
import {liveGenesis} from './live-genesis-helper.mjs'
import {SIZE,adjacent,matchesOf} from './alarm-games/match3.js'

const KINDS=['Circle','Diamond','Triangle','Square','Star']
test('the six games are played, kept once each, wait when left, and follow what the person leaves out',async t=>{
  const {page:p,navigate,faults}=await liveGenesis(t,{width:420,height:900})
  const posts=[]
  p.on('request',r=>{if(r.method()==='POST'&&r.url().endsWith('/api/play/run'))posts.push(r.postDataJSON())})
  const action=name=>p.getByRole('button',{name,exact:true}).click()
  const pick=async(id,name)=>{await p.locator('#playGames').getByRole('button',{name,exact:true}).click();await p.locator('#play'+id+' .playStage:focus').waitFor()}
  const said=(id,text)=>p.locator('#said'+id).filter({hasText:text}).waitFor()
  const shot=async id=>{if(process.env.HG_SHOTS)await p.locator('#play'+id).screenshot({path:process.env.HG_SHOTS+'/'+id+'.png'})}
  await navigate('games')

  // Odd One Out, by number keys: five good games open level 2.
  await pick('odd','Odd One Out')
  for(let g=0;g<5;g++){
    if(g){await action('New game');await p.locator('#playodd .playStage:focus').waitFor()}
    for(let n=0;n<12;n++){
      await p.waitForFunction(()=>{const b=[...document.querySelectorAll('#playodd .playStage button')];return b.length===6&&b.every(x=>!x.disabled)})
      const names=await p.locator('#playodd .playStage button').evaluateAll(b=>b.map(x=>x.getAttribute('aria-label').split(', ')[1]))
      if(!g&&n===3)await shot('odd')
      await p.keyboard.press(String(names.findIndex(s=>names.filter(z=>z===s).length===1)+1))
      await p.waitForFunction(()=>[...document.querySelectorAll('#playodd .playStage button')].some(x=>x.disabled))
    }
    await said('odd',g===4?'Level 2 of spotting is open.':'Goal reached. Right on 12 of 12 boards. Saved to your progress: 8 XP.')
    assert.equal(posts.length,g+1)
  }
  await action('New game')
  await p.locator('#playodd').getByText('Level 2. Find the odd shape on at least 9 of 12 boards.').waitFor()

  // Memory: left half way, it waits, and is then finished in six tries.
  await pick('memory','Memory')
  const cards=p.locator('#playmemory .playStage button')
  await cards.first().waitFor()
  const faces=await cards.evaluateAll(b=>b.map(x=>x.dataset.face))
  const pairs=[...new Set(faces)].map(f=>faces.flatMap((x,i)=>x===f?[i]:[]))
  for(const [a,b] of pairs.slice(0,3)){await cards.nth(a).click();await cards.nth(b).click()}
  await shot('memory')
  await navigate('profiles');await navigate('games')
  await cards.first().waitFor()
  assert.deepEqual(await cards.evaluateAll(b=>b.filter(x=>x.getAttribute('aria-label').endsWith('face down')).length),6)
  for(const [a,b] of pairs.slice(3)){await cards.nth(a).focus();await p.keyboard.press('Enter');await cards.nth(b).focus();await p.keyboard.press('Enter')}
  await said('memory','Goal reached. Found 6 of 6 pairs in 6 tries. Saved to your progress: 6 XP.')

  // Match 3 with keys only: the page says what lies under the cursor, and that is enough to play it.
  await pick('match3','Match 3')
  let x=3,y=3,here=''
  const press=async k=>{await p.keyboard.press(k);here=await p.textContent('#saidmatch3')}
  const go=async(tx,ty)=>{while(x!==tx){await press(tx>x?'ArrowRight':'ArrowLeft');x+=Math.sign(tx-x)}while(y!==ty){await press(ty>y?'ArrowDown':'ArrowUp');y+=Math.sign(ty-y)}}
  for(let turn=0;turn<20;turn++){
    const grid=Array(SIZE*SIZE)
    for(let r=0;r<SIZE;r++)for(let c=0;c<SIZE;c++){
      const cc=r%2?SIZE-1-c:c
      await go(cc,r)
      if(!r&&!c){await press('ArrowLeft')}
      grid[r*SIZE+cc]=KINDS.indexOf(here.match(/^(?:Pressed: )?(\w+), row/)[1])
    }
    const kind=KINDS.findIndex(k=>here.includes('Collecting '+k.toLowerCase()))
    let bestMove=null
    for(let a=0;a<grid.length;a++)for(const b of [a+1,a+SIZE])if(b<grid.length&&adjacent(a,b)){
      const n=grid.slice();[n[a],n[b]]=[n[b],n[a]]
      const m=[...matchesOf(n)]
      if(m.length){const v=m.filter(i=>n[i]===kind).length*10+m.length;if(!bestMove||v>bestMove[0])bestMove=[v,a,b]}
    }
    const [,a,b]=bestMove
    await go(a%SIZE,Math.floor(a/SIZE));await press(' ')
    if(!turn)await shot('match3')
    await go(b%SIZE,Math.floor(b/SIZE));await press(' ')
    await p.waitForTimeout(1500)   // the fall and its cascades
    if(/swaps\./.test(await p.textContent('#saidmatch3')))break
  }
  await said('match3','Saved to your progress:')
  assert.ok(posts.at(-1).game==='match3'&&posts.at(-1).tried===12)

  // Blocks waits for Play, stops when the person walks away, and ends when the pieces reach the top.
  await pick('blocks','Blocks')
  const pixels=()=>p.locator('#playblocks canvas').evaluate(c=>c.toDataURL())
  const first=await pixels()
  await p.waitForTimeout(1200)
  assert.equal(await pixels(),first,'nothing falls before Play')
  await action('Play')
  await p.waitForFunction(was=>document.querySelector('#playblocks canvas').toDataURL()!==was,first)
  await p.keyboard.press('ArrowLeft');await p.keyboard.press('ArrowDown')
  await shot('blocks')
  await navigate('profiles');await navigate('games')
  await p.getByRole('button',{name:'Play',exact:true}).waitFor()
  await p.waitForTimeout(300)
  const left=await pixels()
  await p.waitForTimeout(1200)
  assert.equal(await pixels(),left,'it stayed still until Play')
  await p.locator('#playblocks .playStage').focus()
  await p.keyboard.press(' ')
  await p.getByRole('button',{name:'Pause',exact:true}).waitFor()
  // Nothing moves on behind the ring.
  await p.keyboard.press('F2')
  await p.locator('#genie-ring').waitFor()
  await p.locator('button:text-is("Play")').waitFor()
  await p.keyboard.press('Escape')
  await p.getByRole('button',{name:'Play',exact:true}).click()
  await p.getByRole('button',{name:'Pause',exact:true}).waitFor()
  await p.getByRole('button',{name:'Drop',exact:true}).focus()
  for(let n=0;n<30&&!(await p.textContent('#saidblocks'));n++)await p.keyboard.press('Enter')   // the button itself, by keyboard
  await said('blocks','Not this time. Cleared 0 lines with')
  await said('blocks','Saved to your progress: 0 XP.')

  // Brick and Pong, by keys: Space sends the ball, the paddle hides in a corner until the game is over.
  for(const [id,name,end] of [['brick','Brick','Bricks broken: '],['pong','Pong','You ']]){
    await pick(id,name)
    await action('Play')
    for(let n=0;n<400&&!(await p.textContent('#said'+id));n++){
      await p.keyboard.press(' ')
      await p.keyboard.press(n%60<30?'ArrowLeft':'ArrowRight')
      if(n===12)await shot(id)
      await p.waitForTimeout(150)
    }
    await said(id,end)
    await said(id,'Saved to your progress:')
    assert.equal(posts.at(-1).game,id)
  }
  assert.equal(posts.length,10)
  assert.equal(new Set(posts.map(r=>r.run_id)).size,10)

  // "Don't give me hand-eye games": they are no longer offered, the others are.
  await navigate('profiles')
  await p.locator('#playProgress').getByLabel('Hand-eye coordination').check()
  await action('Save my choice')
  await p.locator('#playSaid').filter({hasText:/^Saved\.$/}).waitFor()
  await navigate('games')
  await p.locator('#playGames').getByText('You choose what to leave out').waitFor()
  assert.deepEqual(await p.locator('#playGames button').allTextContents(),['Match 3','Memory','Odd One Out','2048'])
  assert.equal(await p.locator('#playpong').count(),0)

  // Somebody else signs in in another tab: they get their own board at level 1, not the first person's.
  await pick('odd','Odd One Out')
  await p.locator('#playodd').getByText('Level 2.').first().waitFor()
  await p.evaluate(async()=>{
    const {token}=JSON.parse(document.querySelector('meta[name="hg-coordinator"]').content)
    const post=async(path,body)=>(await fetch(path,{method:'POST',headers:{'X-HG-Token':token,'Content-Type':'application/json'},body:JSON.stringify(body)})).json()
    const made=await post('/api/profiles',{name:'Second'})
    await post('/api/profiles/switch',{profile_id:(made.profile??made).id})
  })
  await navigate('profiles');await navigate('games')
  await p.locator('#playodd').getByText('Level 1. Find the odd shape on at least 8 of 12 boards.').waitFor()
  assert.equal(await p.locator('#playGames button').count(),7,'what the first person left out is theirs')
  assert.deepEqual(faults,[])
})

test('a slow or missing answer never shows a left-out game or the last person, and a moving game stops when told',async t=>{
  const {page:p,navigate}=await liveGenesis(t,{width:420,height:900})
  const button=name=>p.getByRole('button',{name,exact:true}),games=p.locator('#playGames')
  const pixels=()=>p.locator('#playpong canvas').evaluate(c=>c.toDataURL())
  await navigate('games')
  await games.getByRole('button',{name:'Pong',exact:true}).click()
  await button('Play').waitFor()

  // Hand-eye games are left out while Pong is open. It does not come back, not even while the answer is on its way.
  await navigate('profiles')
  await p.locator('#playProgress').getByLabel('Hand-eye coordination').check()
  await button('Save my choice').click()
  await p.locator('#playSaid').filter({hasText:/^Saved\.$/}).waitFor()
  let open,held=new Promise(r=>open=r)
  await p.route('**/api/play',async r=>{await held;await r.fallback()})
  await navigate('games')
  await games.getByText('Looking up your games.').waitFor()
  await p.waitForTimeout(300)
  assert.equal(await p.locator('.playStage').count(),0)
  open()
  await games.getByRole('button',{name:'Memory',exact:true}).waitFor()
  assert.equal(await p.locator('.playStage').count(),0)
  await p.unroute('**/api/play')

  // No answer: nothing is offered that might be left out.
  await p.route('**/api/play',r=>r.fulfill({status:503,body:'{}'}))
  await navigate('profiles')
  const guest=await button('Enter guest sandbox').elementHandle()   // kept, to let a guest in without leaving the game
  await navigate('games')
  await games.getByText('HIVE could not do that (503).').waitFor()
  assert.deepEqual(await games.getByRole('button').allTextContents(),['Try again'])
  await p.unroute('**/api/play')
  await games.getByRole('button',{name:'Try again',exact:true}).click()
  await games.getByRole('button',{name:'Memory',exact:true}).waitFor()
  assert.equal(await games.getByRole('button',{name:'Pong',exact:true}).count(),0)

  // A guest comes in on this page while the first look at a game is still out: the old answer is dropped.
  let first=true,late,go=new Promise(r=>late=r),got,fetched=new Promise(r=>got=r)
  await p.route('**/api/play',async r=>{
    if(!first)return r.fallback()
    first=false
    const old=await r.fetch()   // answered for the first person, delivered late
    const body=await old.json()
    body.games=body.games.map(g=>({...g,level:4}))
    got()
    await go
    await r.fulfill({response:old,json:body})
  })
  await games.getByRole('button',{name:'Memory',exact:true}).click()
  await p.locator('#playmemory').getByText('Looking up your level.').waitFor()
  await fetched
  await guest.evaluate(b=>b.click())
  late()
  await games.getByRole('button',{name:'Pong',exact:true}).waitFor()   // a guest left nothing out
  await p.locator('#playmemory').getByText('Level 1. Find all 6 pairs in at most 18 tries.').waitFor()
  await p.waitForTimeout(300)
  assert.equal(await p.locator('#playmemory').getByLabel('Level for the next new game').count(),0)

  // "stop" stops the ball, and HIVE with it, so this comes last.
  await games.getByRole('button',{name:'Pong',exact:true}).click()
  await button('Play').click()
  await p.keyboard.press(' ')
  const from=await pixels()
  await p.waitForFunction(was=>document.querySelector('#playpong canvas').toDataURL()!==was,from)
  await p.fill('#command','stop');await p.locator('#go').click()
  await button('Play').waitFor()
  const still=await pixels()
  await p.waitForTimeout(500)
  assert.equal(await pixels(),still)
})
