// The real page against a real coordinator: 2048 is played to its goal, kept once, and five good games open a further tile.
import {test} from 'node:test'
import assert from 'node:assert/strict'
import {liveGenesis} from './live-genesis-helper.mjs'
import {VALUE,slide} from './board-2048.mjs'

const tierOf=Object.fromEntries(Object.entries(VALUE).map(([t,v])=>[v,Number(t)]))
const order=[[15,14,13,12],[8,9,10,11],[7,6,5,4],[0,1,2,3]]
const worth=b=>b.flat().filter(t=>!t).length*40+b.flatMap((r,y)=>r.map((t,x)=>t?2**t*order[y][x]:0)).reduce((a,c)=>a+c,0)/8
const look=(b,depth)=>Math.max(-1e9,...['left','up','right','down'].map(d=>slide(b,d)).filter(s=>s.changed)
  .map(s=>worth(s.board)+(depth?look(s.board,depth-1):0)))

test('2048 is kept once per game, five good games open the next tile, and a waiting game survives a walk around',async t=>{
  const {page:p,navigate,faults}=await liveGenesis(t,{width:420,height:900})
  const posts=[]
  p.on('request',r=>{if(r.method()==='POST'&&r.url().endsWith('/api/play/run'))posts.push(r.postDataJSON())})
  await p.evaluate(()=>{let s=7;Math.random=()=>{s=(s+0x6D2B79F5)|0;let x=Math.imul(s^(s>>>15),s|1);x^=x+Math.imul(x^(x>>>7),x|61);return((x^(x>>>14))>>>0)/4294967296}})
  const said=text=>p.locator('#said2048').filter({hasText:text}).waitFor()
  const cells=()=>p.locator('#board2048 span').allTextContents()
  const action=name=>p.getByRole('button',{name,exact:true}).click()
  async function play(){
    await p.locator('#board2048').waitFor()
    await p.locator('#board2048').focus()
    for(let n=0;n<600;n++){
      if(await p.getByRole('button',{name:'Left',exact:true}).isDisabled())break
      const c=(await cells()).map(s=>s?tierOf[s]:0),b=[0,4,8,12].map(i=>c.slice(i,i+4))
      const [d]=['left','up','right','down'].map(d=>[d,slide(b,d)]).filter(([,s])=>s.changed)
        .map(([d,s])=>[d,worth(s.board)+look(s.board,1)]).sort((a,z)=>z[1]-a[1])[0]
      await p.keyboard.press('Arrow'+d[0].toUpperCase()+d.slice(1))
    }
    return (await p.textContent('#said2048')).startsWith('You reached')
  }
  const visit=async()=>{await navigate('profiles');await navigate('2048');await p.locator('#board2048').waitFor()}
  await visit()
  assert.match(await p.textContent('#play2048'),/Level 1\. Reach the tile 128\./)
  // A swipe is a move; a tap is not.
  const at=await p.locator('#board2048').boundingBox(),x=at.x+at.width/2,y=at.y+at.height/2
  const before=await cells()
  await p.mouse.click(x,y)
  assert.deepEqual(await cells(),before)
  for(const [dx,dy] of [[0,60],[60,0]]){await p.mouse.move(x,y);await p.mouse.down();await p.mouse.move(x+dx,y+dy);await p.mouse.up()}
  const moved=await cells()
  assert.notDeepEqual(moved,before)
  await visit()
  assert.deepEqual(await cells(),moved,'the game waited')
  let good=0
  for(let g=0;good<5&&g<12;g++){
    if(g)await action('New game')
    if(await play())good++
    await said(good===5?'Level 2 of planning is open.':'Saved to your progress:')
    assert.equal(posts.length,g+1)
  }
  assert.equal(good,5)
  if(process.env.HG_SHOT)await p.locator('#play2048').screenshot({path:process.env.HG_SHOT})
  await action('New game')
  assert.match(await p.textContent('#play2048'),/Level 2\. Reach the tile 256\./)
  await p.getByLabel('Level for the next new game').selectOption('1')
  assert.match(await p.textContent('#play2048'),/Level 1\. Reach the tile 128\./)
  const at15=posts.filter(r=>r.correct===r.tried)
  assert.ok(at15.length===5&&posts.every(r=>r.game==='2048'&&r.level===1&&r.tried===7))

  // Another tab signs somebody else in, then lets a guest in. This page is told nothing.
  const other=(path,body)=>p.evaluate(async([path,body])=>{
    const {token}=JSON.parse(document.querySelector('meta[name="hg-coordinator"]').content)
    const r=await fetch(path,{method:'POST',headers:{'X-HG-Token':token,'Content-Type':'application/json'},body:JSON.stringify(body)})
    if(!r.ok)throw Error(path+' '+r.status)
    return r.json()
  },[path,body])
  const pick=p.getByLabel('Level for the next new game'),place=p.locator('#play2048')
  await pick.selectOption('2')
  await place.getByText('Level 2. Reach the tile 256.').waitFor()
  assert.equal(await play(),true)
  await said('Saved to your progress: 16 XP.')
  const first=(await p.evaluate(async()=>{
    const {token}=JSON.parse(document.querySelector('meta[name="hg-coordinator"]').content)
    return (await fetch('/api/play',{headers:{'X-HG-Token':token}})).json()
  })).profile
  const made=await other('/api/profiles',{name:'Second'})
  await other('/api/profiles/switch',{profile_id:(made.profile??made).id})
  await navigate('profiles')
  await navigate('2048')
  await place.getByText('Level 1. Reach the tile 128.').waitFor()
  assert.equal(await p.textContent('#said2048'),'')
  assert.equal((await cells()).filter(Boolean).length,2,'a new board')
  assert.equal(await pick.count(),0)
  await other('/api/profiles/switch',{profile_id:first})
  await navigate('profiles')
  await navigate('2048')
  await place.getByText('Level 2. Reach the tile 256.').waitFor()
  await p.route('**/api/profiles',r=>r.request().method()==='GET'?r.abort():r.fallback())
  await navigate('profiles')
  await navigate('2048')
  await place.getByText('Your game is waiting. HIVE did not answer.').waitFor()
  assert.equal(await p.locator('#board2048').isVisible(),false,'nobody plays a board without a name on it')
  await p.unroute('**/api/profiles')
  await action('Try again')
  await place.getByText('Level 2. Reach the tile 256.').waitFor()
  await pick.selectOption('1')
  assert.equal(await play(),true)
  await said('Saved to your progress: 7 XP.')
  await visit()
  await said('Saved to your progress: 7 XP.')   // still the same person

  // The switch happens while the first person's game is under way: it is neither continued nor credited.
  await action('New game')
  await p.locator('#board2048:focus').waitFor()   // New game brings the person straight to the board
  for(const k of ['ArrowDown','ArrowLeft','ArrowDown'])await p.keyboard.press(k)
  assert.match(await p.textContent('#said2048'),/^Move /)
  await other('/api/profiles/switch',{profile_id:(made.profile??made).id})
  await visit()
  assert.equal(await p.textContent('#said2048'),'')
  assert.equal((await cells()).filter(Boolean).length,2)
  assert.equal(await pick.count(),0)
  assert.equal(await play(),true)
  await said('Saved to your progress: 7 XP.')
  assert.equal(posts.at(-1).profile,(made.profile??made).id)

  // Now without leaving the place: the page hears about the switch, drops the running game and shows the new person their own.
  await action('New game')
  await p.locator('#board2048').waitFor()
  const sent=posts.length
  await other('/api/profiles/switch',{profile_id:first})
  await place.getByText('Level 2. Reach the tile 256.').waitFor()
  assert.equal(await p.textContent('#said2048'),'')
  assert.equal(posts.length,sent,'the dropped game is saved to nobody')
  await pick.selectOption('1')
  await play()
  await said('Saved to your progress:')
  assert.equal(posts.at(-1).profile,first)
  await other('/api/profiles/guest/enter',{})
  await navigate('profiles')
  await action('Refresh profiles')
  await p.locator('#playProgress').getByText('Hidden while a guest is here.').waitFor()
  await visit()
  await place.getByText('Level 1. Reach the tile 128.').waitFor()
  assert.equal(await p.textContent('#said2048'),'')
  assert.equal(await pick.count(),0,'a guest sees nothing of the last person')
  assert.deepEqual(faults,[])
})
