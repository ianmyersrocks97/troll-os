// Stage 1A gate in the built page, offline, no model anywhere. Run after build.mjs:
//   node --test orb-hold.browser.test.mjs
// Software Chrome (GPU off). Not a phone result: no phone is attached.
import {after,before,test} from 'node:test'
import assert from 'node:assert/strict'
import {cityRequire} from '../grid05a/build.mjs'

const html=new URL('HexGenieOS.html',import.meta.url)
const desktop={width:1180,height:900},phone={width:390,height:844}
let browser
before(async()=>{browser=await cityRequire('playwright').chromium.launch({channel:'chrome',
  args:['--disable-gpu','--disable-background-networking','--disable-extensions']})})
after(()=>browser?.close())

async function hold(t,{viewport=desktop,motion='no-preference',prefs=null,access=null,query='',page='hold'}={}){
  const touch=viewport.width<600
  const p=await browser.newPage({offline:true,serviceWorkers:'block',viewport,reducedMotion:motion,hasTouch:touch,isMobile:touch})
  const errors=[]
  t.after(async()=>{await p.context().close();assert.deepEqual(errors,[],'No page errors and no outbound requests')})
  p.setDefaultTimeout(9000)
  p.on('pageerror',e=>errors.push(e.message))
  p.on('console',m=>{if(m.type()==='error')errors.push(m.text().slice(0,180))})
  p.on('websocket',()=>errors.push('Unexpected WebSocket'))
  // Every request but the page itself is refused: no model server, no CDN.
  await p.context().route('**/*',r=>{
    const url=r.request().url()
    if(url.startsWith(html.href)||/^(blob:|data:)/.test(url))return r.continue()
    errors.push('Unexpected request '+url.slice(0,60));return r.abort()
  })
  await p.addInitScript(({prefs,access})=>{
    window.vibrations=[]
    navigator.vibrate=ms=>{vibrations.push(ms);return true}
    if((prefs||access)&&!sessionStorage.getItem('seeded')){sessionStorage.setItem('seeded','1')
      if(prefs)localStorage.setItem('hexgenie.v1.hold',JSON.stringify(prefs))
      if(access)localStorage.setItem('hexgenie.v1.access',JSON.stringify(access))}
  },{prefs,access})
  await p.goto(html.href+query)
  await p.waitForSelector('body[data-ready="true"]')
  if(page!=='hold')return p
  await p.fill('#command','hold');await p.press('#command','Enter')
  await p.getByRole('heading',{name:'A living window'}).waitFor()
  await frames(p)
  return p
}
const frames=(p,n=3)=>p.evaluate(n=>new Promise(r=>{const step=k=>k?requestAnimationFrame(()=>step(k-1)):r();step(n)}),n)
const stats=p=>p.evaluate(()=>genieHold)
const beat=(p,name)=>p.getByRole('button',{name,exact:true}).click()
const ink=p=>p.locator('#stage canvas').evaluate(c=>{
  const d=c.getContext('2d').getImageData(0,0,c.width,c.height).data
  let lit=0,hash=0
  for(let i=0;i<d.length;i+=4){const v=d[i]+d[i+1]+d[i+2];if(v>300){lit++;hash=(hash*31+i)|0}}
  return {lit,hash}
})
async function centre(p){const r=await p.locator('#heart').boundingBox();return [r.x+r.width/2,r.y+r.height/2,r]}
const mode=async(p,m)=>{await p.getByLabel('Motion mode').first().selectOption(m);await frames(p)}

test('Gate: touch works with every model unloaded: press, pull, release, one tick at snap-back',async t=>{
  const p=await hold(t)
  const [x,y]=await centre(p)
  const before=await ink(p)
  await p.mouse.move(x,y);await p.mouse.down()
  await frames(p,2)
  const pressed=await stats(p)
  assert.equal(pressed.skin.down,true,'the jelly took the press')
  await p.mouse.move(x+120,y,{steps:8});await frames(p,2)
  const pulled=await ink(p)
  assert.notEqual(pulled.hash,before.hash,'the orb visibly changed under the finger')
  assert.deepEqual(await p.evaluate(()=>vibrations),[],'no tick before release')
  await p.mouse.up();await frames(p,2)
  const s=await stats(p)
  assert.equal(s.skin.provider,'jelly')
  assert.equal(s.skin.snaps,1)
  assert.deepEqual(await p.evaluate(()=>vibrations),[10],'one haptic tick when the skin snaps back')
  assert.ok(s.skin.ripples>=1,'the owner board is still rippling after release')
})

test('Gate: touch on a phone-sized touch screen',async t=>{
  const p=await hold(t,{viewport:phone})
  const [x,y]=await centre(p)
  await p.touchscreen.tap(x,y)
  await frames(p,3)
  const s=await stats(p)
  assert.equal(s.skin.presses,1);assert.equal(s.skin.snaps,1)
  assert.deepEqual(await p.evaluate(()=>vibrations),[10])
})

const controls=p=>p.evaluate(()=>[...document.querySelectorAll('button,select,input,[role=button]')]
  .filter(e=>e.getClientRects().length&&!e.closest('[hidden]'))
  .map(e=>[e.tagName,e.getAttribute('aria-label')||e.textContent.trim().slice(0,40)].join(':')))
test('Gate: every motion mode, 3D and 2.5D included, keeps the same controls',async t=>{
  const p=await hold(t)
  const seen={}
  for(const m of ['full3d','lean3d','authored25d','still']){
    await mode(p,m)
    assert.equal((await stats(p)).mode,m)
    seen[m]=await controls(p)
  }
  assert.ok(seen.full3d.length>30,'the page has its controls: '+seen.full3d.length)
  assert.deepEqual(seen.authored25d,seen.full3d)
  assert.deepEqual(seen.lean3d,seen.full3d)
  assert.deepEqual(seen.still,seen.full3d)
})

test('Living window: the view leans, controls and captions stay still, recentre returns',async t=>{
  const p=await hold(t)
  const boxes=()=>p.evaluate(()=>[...document.querySelectorAll('#surface button,#response,#state,#command')].slice(0,40).map(e=>{const r=e.getBoundingClientRect();return [r.x,r.y].map(Math.round).join(',')}))
  const still=await boxes(),a=await ink(p)
  await beat(p,'Lean right')
  await p.waitForFunction(()=>genieHold.view.x>.9)
  await frames(p,3)
  assert.equal((await stats(p)).view.source,'keys')
  assert.notEqual((await ink(p)).hash,a.hash,'the orb is drawn from another viewpoint')
  assert.deepEqual(await boxes(),still,'no control or caption moved')
  await beat(p,'Recentre')
  await p.waitForFunction(()=>Math.abs(genieHold.view.x)<.01)
  // Desktop pointer fallback.
  await p.mouse.move(5,5,{steps:3})
  await p.waitForFunction(()=>genieHold.view.source==='pointer'&&genieHold.view.x<-.5)
})

async function artSequence(p,m){
  await mode(p,m)
  const out=[]
  const look=async name=>{
    await beat(p,name);await frames(p,4)
    await p.waitForFunction(()=>genieStats.lastDrawPhase===1,null,{timeout:3000}).catch(()=>{})
    const s=await p.evaluate(()=>({shape:genieStats.shape,action:document.getElementById('action').textContent,skin:genieHold.skin}))
    out.push({name,...s,ink:(await ink(p)).lit})
  }
  for(const name of ['Press','Drag','Fling','Speaking','Listening','Correction','Return to orb'])await look(name)
  return out
}
for(const m of ['full3d','authored25d']){
  test('Gate: the art test sequence runs in '+m+' (press, drag, fling, speaking, listening, correction, return to orb)',async t=>{
    const p=await hold(t)
    const rest=await p.evaluate(()=>genieStats.shape)
    const seq=await artSequence(p,m)
    const by=Object.fromEntries(seq.map(s=>[s.name,s]))
    assert.equal(by.Press.skin.down,true)
    assert.equal(by.Drag.skin.down,true)
    assert.equal(by.Fling.skin.down,false);assert.equal(by.Fling.skin.snaps,1)
    assert.deepEqual([by.Speaking.action,by.Listening.action,by.Correction.action],['Speaking','Listening','Check input'])
    assert.equal(new Set([by.Speaking.shape,by.Listening.shape,by.Correction.shape]).size,3,'three distinct shapes')
    assert.equal(by['Return to orb'].shape,rest,'back to the resting orb')
    for(const s of seq)assert.ok(s.ink>200,s.name+' draws ink ('+s.ink+')')
    if(m==='authored25d'){
      await p.waitForFunction(()=>genieHold.bakes>0,null,{timeout:6000})
      const h=await stats(p)
      assert.ok(h.poses>0&&h.poses<=96,'poses baked from the glyph render and cached: '+h.poses)
    }
  })
}

test('Accessible parity: keyboard press, pull, release and fling on the Genie',async t=>{
  const p=await hold(t)
  await p.focus('#heart')
  await p.keyboard.press('ArrowRight');await p.keyboard.press('ArrowRight');await frames(p)
  assert.equal((await stats(p)).skin.down,true)
  await p.keyboard.press('Enter');await frames(p)
  let s=await stats(p)
  assert.equal(s.skin.down,false);assert.equal(s.skin.snaps,1)
  assert.equal(await p.evaluate(()=>document.body.dataset.page),'hold','Enter released, did not leave the page')
  await p.keyboard.press('Shift+ArrowLeft');await frames(p)
  s=await stats(p)
  assert.equal(s.skin.snaps,2);assert.equal(s.skin.down,false)
})

test('Trail tool: a traced arc becomes a crop frame from the orb\'s letters; numbers do the same by keyboard',async t=>{
  const p=await hold(t)
  const [,,r]=await centre(p)
  await beat(p,'Trace a crop frame')
  assert.equal(await p.getByRole('button',{name:/Tracing/}).getAttribute('aria-pressed'),'true')
  await p.mouse.move(r.x+r.width*.32,r.y+r.height*.36);await p.mouse.down()
  await p.mouse.move(r.x+r.width*.68,r.y+r.height*.62,{steps:14});await p.mouse.up()
  await p.waitForFunction(()=>genieHold.tool?.letters>0)
  const tool=(await stats(p)).tool
  assert.ok(tool.width>.15&&tool.height>.1)
  assert.match(await p.textContent('#holdTool'),/^Crop frame · left \d+%, top \d+%, \d+% × \d+% of the stage · \d+ letters from the orb\.$/)
  await p.getByLabel('Crop left (% of stage)').fill('10')
  await p.getByLabel('Crop top (% of stage)').fill('20')
  await p.getByLabel('Crop width (% of stage)').fill('50')
  await p.getByLabel('Crop height (% of stage)').fill('30')
  await beat(p,'Make crop frame')
  await p.waitForFunction(()=>Math.abs(genieHold.tool?.left-.1)<.01)
  assert.match(await p.textContent('#holdTool'),/left 10%, top 20%, 50% × 30%/)
})

test('Connected surface: neighbours yield and spring home, by pointer and by keys',async t=>{
  const p=await hold(t)
  const cards=p.locator('.hold-card')
  const shift=i=>cards.nth(i).evaluate(e=>e.style.transform)
  await cards.nth(2).scrollIntoViewIfNeeded()
  const b=await cards.nth(2).boundingBox()
  await p.mouse.move(b.x+b.width/2,b.y+b.height/2);await p.mouse.down()
  await p.mouse.move(b.x+b.width/2+80,b.y+b.height/2,{steps:6});await frames(p,10)
  assert.match(await shift(2),/translate\(80/)
  assert.match(await shift(1),/translate\(\d/,'a neighbour yields')
  await p.mouse.up()
  await p.waitForFunction(()=>[...document.querySelectorAll('.hold-card')].every(e=>!e.style.transform),null,{timeout:5000})
  await cards.nth(0).focus()
  await p.keyboard.down('ArrowRight');await frames(p,6)
  assert.notEqual(await shift(1),'','arrow key pulls a focused card and its neighbour yields')
  await p.keyboard.up('ArrowRight')
  await p.waitForFunction(()=>[...document.querySelectorAll('.hold-card')].every(e=>!e.style.transform),null,{timeout:5000})
})

test('Access settings are independent: motion, reading level, target size, contrast',async t=>{
  const p=await hold(t)
  await p.getByLabel('Reading level').first().selectOption('plain')
  await p.getByRole('heading',{name:'A living window'}).waitFor()
  assert.equal(await p.getAttribute('html','data-hg-reading'),'plain')
  assert.match(await p.textContent('#content'),/Tip the phone or move the mouse/)
  await p.getByLabel('Target size').first().selectOption('largest')
  assert.equal(await p.getAttribute('html','data-hg-target'),'largest')
  const h=await p.getByRole('button',{name:'Recentre'}).evaluate(b=>b.getBoundingClientRect().height)
  assert.ok(h>=60,'larger targets: '+h)
  await mode(p,'authored25d')
  assert.equal(await p.getAttribute('html','data-hg-reading'),'plain','reading level kept')
  assert.equal(await p.getAttribute('html','data-hg-target'),'largest','target size kept')
  assert.equal(await p.getAttribute('html','data-hg-contrast'),'normal','contrast untouched')
  await mode(p,'still')
  assert.equal(await p.getAttribute('html','data-hg-motion'),'reduce','still mode is the engine\'s reduced path')
})

// ---- Gate 3 fixes (stage1a-gate2 review). Each fails on the gate-2 code. ----
const settle=(p,ms=700)=>p.waitForTimeout(ms)
const cellText=p=>p.evaluate(()=>genieHoldText)
const draws=p=>p.evaluate(()=>genieStats.draws)
const shifts=p=>p.evaluate(()=>[...document.querySelectorAll('.hold-card')].map(e=>e.style.transform||''))
const allHome=p=>p.waitForFunction(()=>[...document.querySelectorAll('.hold-card')].every(e=>!e.style.transform)&&!genieHold.cardLoop,null,{timeout:5000})
async function numbersFrame(p,[l,tp,w,h]=[25,25,45,40]){
  await p.getByLabel('Crop left (% of stage)').fill(String(l))
  await p.getByLabel('Crop top (% of stage)').fill(String(tp))
  await p.getByLabel('Crop width (% of stage)').fill(String(w))
  await p.getByLabel('Crop height (% of stage)').fill(String(h))
  await beat(p,'Make crop frame')
  await p.waitForFunction(()=>genieHold.tool?.letters>0)
}

test('PB-B1: a crop frame never paints outside the hold page, and a resize re-plans it on the new grid',async t=>{
  // Home at a fixed clock, never having made a tool: the reference buffer.
  const ref=await hold(t,{query:'?clock=1234'})
  const ready=q=>q.waitForFunction(()=>genieStats.glyphPage!=='measuring',null,{timeout:23000})
  await ready(ref);await ref.keyboard.press('Escape');await settle(ref,1200)
  const clean=await cellText(ref)
  const p=await hold(t,{query:'?clock=1234'})
  await ready(p);await numbersFrame(p);await settle(p)
  const onHold=await cellText(p)
  assert.match(onHold,/\+[-A-Za-z0-9#%@*=:.]{3,}/,'the frame is drawn on the hold page')
  await p.keyboard.press('Escape');await settle(p,1200)
  assert.equal(await p.evaluate(()=>document.body.dataset.page),'')
  assert.equal(await cellText(p),clean,'Home after a crop frame is exactly Home without one')
  // Back on hold, then resize: the tool follows the live grid, and every
  // cell it changes lies inside its frame (plus the one-cell band).
  await p.fill('#command','hold');await p.press('#command','Enter')
  await p.getByRole('heading',{name:'A living window'}).waitFor()
  await p.setViewportSize({width:900,height:700});await settle(p)
  const s=await stats(p),g=await p.evaluate(()=>genieStats)
  assert.equal(s.tool.grid,g.cols+'x'+g.rows,'re-planned on the resized grid')
  const withTool=(await cellText(p)).split('\n')
  await beat(p,'Clear tool');await settle(p)
  const without=(await cellText(p)).split('\n')
  const {c0,c1,r0,r1}=s.tool.cells
  let changed=0
  for(let r=0;r<g.rows;r++){
    const a=Array.from((withTool[r]??'').padEnd(g.cols)),b=Array.from((without[r]??'').padEnd(g.cols))
    for(let c=0;c<g.cols;c++)if(a[c]!==b[c]){
      changed++
      assert.ok(c>=c0-1&&c<=c1+1&&r>=r0-1&&r<=r1+1,'tool cell at '+c+','+r+' is outside its frame '+[c0,c1,r0,r1])
    }
  }
  assert.ok(changed>10,'the tool is visible after the resize ('+changed+' cells)')
})

for(const [name,setup] of [['Home, motion=reduce',{motion:'reduce',page:''}],['Hold, motion=reduce',{motion:'reduce'}],['Hold, still mode',{prefs:{mode:'still',reading:'standard',target:'standard',haptic:true,shift:.006}}]]){
  test('PB-B2: no redraws from pointer moves ('+name+')',async t=>{
    const p=await hold(t,setup)
    if(setup.page==='')await p.waitForFunction(()=>genieStats.glyphPage!=='measuring',null,{timeout:23000})
    assert.equal(await p.getAttribute('html','data-hg-motion'),'reduce')
    await settle(p,800)
    const before=await draws(p)
    for(let i=0;i<24;i++){await p.mouse.move(40+i*40,60+(i%5)*120);await p.waitForTimeout(80)}
    await settle(p,400)
    const extra=(await draws(p))-before
    assert.ok(extra<=1,'pointer moves caused '+extra+' draws')
    const v=(await stats(p)).view
    assert.equal(v.attached,false);assert.equal(v.running,false);assert.equal(v.x,0)
  })
}

test('PB-B2: under Settings → Motion: Reduced, cards snap with no spring loop, and no jelly ripples are spawned',async t=>{
  const p=await hold(t,{motion:'reduce'})
  const cards=p.locator('.hold-card')
  await cards.nth(2).scrollIntoViewIfNeeded()
  const b=await cards.nth(2).boundingBox()
  await p.mouse.move(b.x+b.width/2,b.y+b.height/2);await p.mouse.down()
  await p.mouse.move(b.x+b.width/2+60,b.y+b.height/2,{steps:4});await frames(p,3)
  assert.match((await shifts(p))[1],/translate\(\d/,'the pulled pose shows at once')
  assert.equal((await stats(p)).cardLoop,false,'no loop while held under reduced motion')
  await p.mouse.up();await frames(p,2)
  assert.deepEqual((await shifts(p)),['','','','',''],'home on the next frame, no spring')
  assert.equal((await stats(p)).cardLoop,false)
  const [x,y]=await centre(p)
  await p.mouse.move(x,y);await p.mouse.down();await p.mouse.move(x+40,y,{steps:5});await p.mouse.up();await frames(p,3)
  const s=(await stats(p)).skin
  assert.equal(s.ripples,0);assert.equal(s.presses,0,'the jelly skin is not fed under reduced motion')
  assert.match(await p.textContent('#holdLive'),/Reduced, set by Settings/,'PB-SF4: the status says which control set the motion')
})

test('PB-B3: Enter and a switch tug make neighbours yield, then everything settles and the loop stops',async t=>{
  const p=await hold(t)
  const cards=p.locator('.hold-card')
  await cards.nth(2).scrollIntoViewIfNeeded()
  await cards.nth(2).focus();await p.keyboard.press('Enter');await frames(p,2)
  let c=(await shifts(p))
  assert.ok(c[1]&&c[3]&&c[0]&&c[4],'every neighbour yields: '+c.join(' / '))
  await allHome(p)
  await cards.nth(1).evaluate(n=>n.click())         // a switch: click with no pointer, detail 0
  await frames(p,2)
  c=(await shifts(p))
  assert.ok(c[0]&&c[2],'switch: neighbours yield: '+c.join(' / '))
  await allHome(p)
  await cards.nth(3).focus();await p.keyboard.press(' ');await frames(p,2)
  assert.ok((await shifts(p))[2],'Space tugs as well')
  await allHome(p)
})

test('PB-B3: blur mid-pull releases the cards and the Genie; page change and hiding let everything go',async t=>{
  const p=await hold(t)
  const cards=p.locator('.hold-card')
  await cards.nth(0).scrollIntoViewIfNeeded()
  await cards.nth(0).focus();await p.keyboard.down('ArrowRight');await frames(p,4)
  assert.ok((await shifts(p))[1],'pulling')
  await p.keyboard.press('Tab');await p.keyboard.up('ArrowRight')
  await allHome(p)
  // The Genie: arrow, then Tab away.
  await p.focus('#heart');await p.keyboard.press('ArrowRight');await frames(p)
  assert.equal((await stats(p)).skin.down,true)
  await p.keyboard.press('Tab');await frames(p)
  let s=await stats(p)
  assert.equal(s.skin.down,false);assert.equal(s.pulling,false)
  // Arrow, then Space: released, not a second synthetic press.
  await p.focus('#heart');await p.keyboard.press('ArrowRight');await p.keyboard.press(' ');await p.waitForTimeout(350)
  s=await stats(p)
  assert.equal(s.skin.down,false);assert.equal(s.pulling,false)
  // Arrow, then leave the page with Escape (focus stays on the Genie).
  await p.focus('#heart');await p.keyboard.press('ArrowRight');await frames(p)
  await p.keyboard.press('Escape');await frames(p,3)
  s=await stats(p)
  assert.equal(s.skin.down,false,'leaving the page lets the jelly go');assert.equal(s.pulling,false)
  // A card mid-pull when the tab hides.
  await p.fill('#command','hold');await p.press('#command','Enter')
  await p.getByRole('heading',{name:'A living window'}).waitFor()
  await p.locator('.hold-card').nth(2).scrollIntoViewIfNeeded()
  await p.locator('.hold-card').nth(2).focus();await p.keyboard.down('ArrowLeft');await frames(p,3)
  await p.evaluate(()=>{Object.defineProperty(document,'hidden',{value:true,configurable:true});document.dispatchEvent(new Event('visibilitychange'))})
  await frames(p,2)
  assert.deepEqual(await shifts(p),['','','','',''],'hidden: cards home');assert.equal((await stats(p)).cardLoop,false,'hidden: no loop')
  await p.keyboard.up('ArrowLeft')
})

test('PB-SF3: a tap on Home never ticks the jelly; on hold, one tick at snap-back only',async t=>{
  const home=await hold(t,{page:''})
  await home.waitForFunction(()=>genieStats.glyphPage!=='measuring',null,{timeout:23000})
  const [x,y]=await centre(home)
  await home.mouse.click(x,y);await frames(home,3)
  assert.deepEqual(await home.evaluate(()=>vibrations),[],'no vibration from a Home tap')
  const p=await hold(t)
  await p.evaluate(()=>{const m={active:false,haptic:true,links:{idle:'jelly',busy:'fire',saved:'crystal',private:'cloth',stream:'water',document:'paper'}};localStorage.setItem('hexgenie.v1.feel',JSON.stringify(m))})
  const [hx,hy]=await centre(p)
  await p.mouse.move(hx,hy);await p.mouse.down();await frames(p,2)
  assert.deepEqual(await p.evaluate(()=>vibrations),[],'no tick on press')
  await p.mouse.up();await frames(p,2)
  assert.deepEqual(await p.evaluate(()=>vibrations),[10],'one tick at snap-back')
})

test('PB-SF8: the crop readout does not overwrite the motion line',async t=>{
  const p=await hold(t)
  const line=await p.textContent('#holdLive')
  await numbersFrame(p)
  assert.equal(await p.textContent('#holdLive'),line,'motion line kept')
  assert.match(await p.textContent('#holdTool'),/^Crop frame · /)
})

test('PB-SF10: a native picker that swallows pointerup never freezes the lean keys',async t=>{
  const p=await hold(t)
  // A <select> popup can swallow pointerup. The keyboard lean must still work.
  await p.getByLabel('Motion mode').first().dispatchEvent('pointerdown',{bubbles:true})
  await p.getByRole('button',{name:'Lean right'}).focus();await p.keyboard.press('Enter')
  await p.waitForFunction(()=>genieHold.view.x>.5,null,{timeout:3000})
})

test('PB-SF7: lean 3D freezes the moving city backdrop; full 3D keeps it moving',async t=>{
  const p=await hold(t)
  await p.fill('#command','forge');await p.press('#command','Enter')
  await p.getByLabel('Mood').selectOption('city')
  await p.fill('#command','hold');await p.press('#command','Enter')
  await p.getByRole('heading',{name:'A living window'}).waitFor()
  const scenes=async()=>{const seen=new Set();for(let i=0;i<8;i++){seen.add(await p.evaluate(()=>genieStats.scene));await p.waitForTimeout(160)}return seen}
  assert.ok((await scenes()).size>1,'full 3D: the city backdrop moves')
  await mode(p,'lean3d')
  assert.equal((await scenes()).size,1,'lean 3D: the backdrop is frozen')
})

// ---- Gate 4: state leaks found by mixing inputs (stage1a-gate3 review). ----
// These three use only behaviour the gate 3 page already exposed: the cell
// buffer, the view position and the snap count.
const ready=q=>q.waitForFunction(()=>genieStats.glyphPage!=='measuring',null,{timeout:23000})
async function heartDrag(p,{up=false}={}){
  const [x,y]=await centre(p)
  await p.mouse.move(x,y);await p.mouse.down();await p.mouse.move(x+30,y+10,{steps:5});await p.waitForTimeout(40)
  if(up)await p.mouse.up()
}
for(const viewport of [desktop,phone])test('G3-B1: reduced motion switched on mid-touch leaves no frozen jelly on Hold or on Home ('+viewport.width+' px)',async t=>{
  const ref=await hold(t,{viewport,query:'?clock=1234',motion:'reduce'})
  await ready(ref);await settle(ref)
  const cleanHold=await cellText(ref)
  await ref.keyboard.press('Escape');await settle(ref,900)
  const cleanHome=await cellText(ref)
  const p=await hold(t,{viewport,query:'?clock=1234'})
  await ready(p);await heartDrag(p)
  assert.ok((await stats(p)).skin.ripples>0,'jelly is live mid-touch')
  await p.emulateMedia({reducedMotion:'reduce'});await frames(p,2)
  await p.mouse.up();await settle(p,900)
  assert.equal(await cellText(p),cleanHold,'Hold under reduced motion shows no frozen ripples')
  await p.keyboard.press('Escape');await settle(p,900)
  assert.equal(await cellText(p),cleanHome,'Home under reduced motion shows no leaked ripples')
})

test('G3-B2: hiding the tab mid card drag leaves the look-around working on return',async t=>{
  const p=await hold(t)
  const card=p.locator('.hold-card').nth(2)
  await card.scrollIntoViewIfNeeded()
  const b=await card.boundingBox()
  await p.mouse.move(b.x+b.width/2,b.y+b.height/2);await p.mouse.down();await p.mouse.move(b.x+b.width/2+40,b.y+b.height/2,{steps:4})
  const flip=hidden=>p.evaluate(h=>{Object.defineProperty(document,'hidden',{value:h,configurable:true});document.dispatchEvent(new Event('visibilitychange'))},hidden)
  await flip(true);await frames(p,2);await flip(false);await frames(p,2)
  await p.mouse.move(1150,60,{steps:4})
  await p.waitForFunction(()=>genieHold.view.x>.5,null,{timeout:3000})
  await p.mouse.up()
})

test('G3-B3: a pointer drag after a keyboard pull hands the Genie to the pointer; the next Enter still works',async t=>{
  const p=await hold(t)
  await p.focus('#heart');await p.keyboard.press('ArrowRight');await frames(p)
  await heartDrag(p,{up:true});await frames(p,3)
  const before=(await stats(p)).skin.snaps
  await p.keyboard.press('Enter');await p.waitForTimeout(450)
  const s=await stats(p)
  assert.equal(s.skin.snaps,before+1,'Enter pressed and released the Genie once')
  assert.equal(s.skin.down,false);assert.equal(s.pulling,false)
})

// The exit matrix: every start condition × every exit that applies to it.
// After each exit every piece of transient hold state is at rest, no loop or
// timer is pending (also after the pointer is let go), and Home is exactly a
// fresh Home.
const STARTS={
  'heart pointer':async p=>{await heartDrag(p)},
  'heart keys':async p=>{await p.focus('#heart');await p.keyboard.press('ArrowRight')},
  // A switch user scans to the control (focus), then activates it (click, detail 0).
  'heart switch':async p=>{await p.waitForTimeout(700);await p.locator('#heart').evaluate(n=>{n.focus();n.click()})},
  'heart keys+pointer':async p=>{await p.focus('#heart');await p.keyboard.press('ArrowRight');await heartDrag(p)},
  'card pointer':async p=>{const c=p.locator('.hold-card').nth(2);await c.scrollIntoViewIfNeeded();const b=await c.boundingBox()
    await p.mouse.move(b.x+b.width/2,b.y+b.height/2);await p.mouse.down();await p.mouse.move(b.x+b.width/2+50,b.y+b.height/2,{steps:4})},
  'card keys':async p=>{const c=p.locator('.hold-card').nth(0);await c.scrollIntoViewIfNeeded();await c.focus();await p.keyboard.down('ArrowRight')},
  'card switch':async p=>{const c=p.locator('.hold-card').nth(1);await c.scrollIntoViewIfNeeded();await c.evaluate(n=>{n.focus();n.click()})},
  'card keys+pointer':async p=>{const c=p.locator('.hold-card');await c.nth(3).scrollIntoViewIfNeeded();await c.nth(1).focus();await p.keyboard.down('ArrowLeft')
    const b=await c.nth(3).boundingBox();await p.mouse.move(b.x+b.width/2,b.y+b.height/2);await p.mouse.down();await p.mouse.move(b.x+b.width/2-40,b.y+b.height/2,{steps:4})},
  'trace pointer':async p=>{await beat(p,'Trace a crop frame');await heartDrag(p)},
  // Gate 5: the tap (Enter or a switch, with its 230 ms timer) mixed with the other owners.
  'tap pending':async p=>{await p.focus('#heart');await p.keyboard.press('Enter')},
  'tap then pull':async p=>{await p.focus('#heart');await p.keyboard.press('Enter');await p.waitForTimeout(40);await p.keyboard.press('ArrowRight')},
  'pull then switch click':async p=>{await p.focus('#heart');await p.keyboard.press('ArrowRight');await p.waitForTimeout(40);await p.locator('#heart').evaluate(n=>n.click())},
  'tap then pointer':async p=>{await p.focus('#heart');await p.keyboard.press('Enter');await p.waitForTimeout(40);await heartDrag(p)}
}
const pointerStarts=['heart pointer','heart keys+pointer','card pointer','card keys+pointer','trace pointer','tap then pointer']
const focusStarts=['heart keys','heart switch','heart keys+pointer','card keys','card switch','card keys+pointer','tap pending','tap then pull','pull then switch click','tap then pointer']
const EXITS={
  page:{run:p=>p.keyboard.press('Escape'),home:true},
  'reduced motion':{run:p=>p.emulateMedia({reducedMotion:'reduce'}),undo:p=>p.emulateMedia({reducedMotion:'no-preference'}),reduced:true},
  'mode change':{run:p=>p.evaluate(()=>{const s=document.querySelector('select[aria-label="Motion mode"]');s.value='lean3d';s.dispatchEvent(new Event('change'))}),
    undo:async p=>{await p.fill('#command','hold');await p.press('#command','Enter');await p.getByRole('heading',{name:'A living window'}).waitFor()
      await p.evaluate(()=>{const s=document.querySelector('select[aria-label="Motion mode"]');s.value='full3d';s.dispatchEvent(new Event('change'))});await p.keyboard.press('Escape')}},
  hidden:{run:async p=>{for(const h of [true,false]){await p.evaluate(h=>{Object.defineProperty(document,'hidden',{value:h,configurable:true});document.dispatchEvent(new Event('visibilitychange'))},h);await p.waitForTimeout(30)}}},
  blur:{run:p=>p.evaluate(()=>document.getElementById('command').focus()),only:focusStarts},
  pointercancel:{run:p=>p.evaluate(()=>{for(const n of [document.getElementById('heart'),...document.querySelectorAll('.hold-card')])n.dispatchEvent(new PointerEvent('pointercancel',{pointerId:1,bubbles:true}))}),only:pointerStarts},
  resize:{run:async(p,v)=>{await p.setViewportSize({width:v.width-60,height:v.height});await p.waitForFunction(w=>innerWidth===w,v.width-60,{polling:20});await p.waitForTimeout(60)},undo:(p,v)=>p.setViewportSize(v)}
}
// Every piece of transient hold state, wherever it lives (genieHold.transient
// reads the engine's contact and queue and the skin's pending input too).
const AT_REST={owner:'idle',tapTimer:false,keysPull:false,contactDown:false,queued:0,down:false,pending:0,ripples:0,trail:0,jellyLive:false,
  frozen:false,cardHeld:false,cardGrip:false,cardLoop:false,cardsMoved:false,tracing:false,planPending:false}
// Same frame: animation frames are held from just before the start until just
// after the exit, so the engine's queue never drains in between (ATK-1). The
// exits wait on timers, never on frames.
const freeze=async p=>{await p.evaluate(()=>{const raf=requestAnimationFrame.bind(window),caf=cancelAnimationFrame.bind(window),held=[]
  window.thawFrames=()=>{window.requestAnimationFrame=raf;window.cancelAnimationFrame=caf;for(const cb of held)if(cb)raf(cb)}
  window.requestAnimationFrame=cb=>-held.push(cb)
  window.cancelAnimationFrame=id=>{if(id<0)held[-id-1]=null;else caf(id)}});await p.waitForTimeout(60)}
const TIMINGS={held:false,'same frame':true}
for(const [timing,sameFrame] of Object.entries(TIMINGS))for(const [exitName,exit] of Object.entries(EXITS))test('Exit matrix ('+timing+'): '+exitName+' brings every start to rest and Home to a fresh Home, before and after letting go',async t=>{
  const v=desktop
  // A real clock, so an interrupted gesture's residue would really persist.
  // Home is compared under reduced motion (t = 0, deterministic), where a
  // contact still held down would still bend the orb.
  const ref=await hold(t,{viewport:v,motion:'reduce',page:''})
  await ready(ref);await settle(ref,900)
  const freshHome=await cellText(ref)
  const p=await hold(t,{viewport:v})
  await ready(p)
  const starts=Object.keys(STARTS).filter(s=>!exit.only||exit.only.includes(s))
  const failures=[],off=(when,s)=>{for(const [k,want] of Object.entries(AT_REST))if(s[k]!==want)failures.push(when+': '+k+'='+s[k])}
  const sameHome=async when=>{
    const w0=(await stats(p)).writes;await frames(p,8)
    const w1=(await stats(p)).writes
    if(w1!==w0)failures.push(when+': hold drew on Home ('+(w1-w0)+' writes)')
    await p.emulateMedia({reducedMotion:'reduce'});await settle(p,600)
    if(await cellText(p)!==freshHome)failures.push(when+': Home differs from a fresh Home')
    await p.emulateMedia({reducedMotion:'no-preference'});await frames(p,2)
  }
  for(const start of starts){
    const name=start+' → '+exitName
    if(await p.evaluate(()=>document.body.dataset.page)!=='hold'){await p.fill('#command','hold');await p.press('#command','Enter');await p.getByRole('heading',{name:'A living window'}).waitFor()}
    await p.evaluate(()=>window.scrollTo(0,0));await settle(p,300)
    if(sameFrame)await freeze(p)
    await STARTS[start](p)
    if(!sameFrame)await frames(p,2)
    const busy=(await stats(p)).transient
    if(Object.entries(AT_REST).every(([k,want])=>busy[k]===want))failures.push(start+': the start set no transient state')
    await exit.run(p,v)
    if(sameFrame)await p.evaluate(()=>thawFrames())
    await frames(p,3)
    off(name,(await stats(p)).transient)
    // Still holding the pointer and keys: Home must already be a fresh Home.
    if(!exit.home)await p.keyboard.press('Escape')
    await exit.undo?.(p,v);await settle(p,500)
    await sameHome(name+' (still held)')
    // Let go of whatever is physically held; still at rest, Home unchanged.
    await p.keyboard.up('ArrowRight');await p.keyboard.up('ArrowLeft');await p.mouse.up();await p.waitForTimeout(320)
    off(name+' → let go',(await stats(p)).transient)
    await sameHome(name+' → let go')
  }
  t.diagnostic(timing+' / '+exitName+': '+starts.length+' starts × '+Object.keys(AT_REST).length+' fields')
  assert.deepEqual(failures,[])
})

// ---- Gate 5: state that lived outside orb-hold (stage1a-gate4 review). ----
// These read only what the gate 4 page already exposed: the cell buffer, the
// pose cache counts, the skin's down and ripples, and the snap count.
const flip=(p,hidden)=>p.evaluate(h=>{Object.defineProperty(document,'hidden',{value:h,configurable:true});document.dispatchEvent(new Event('visibilitychange'))},hidden)
async function bigDrag(p){const [x,y]=await centre(p);await p.mouse.move(x,y);await p.mouse.down();await p.mouse.move(x+120,y+50,{steps:8});await p.waitForTimeout(120)}
for(const viewport of [desktop,phone])test('ADMITTED-A2: on a real clock, hiding the tab or Escape mid-drag with no pointerup leaves Hold and Home at rest ('+viewport.width+' px)',async t=>{
  // Reduced motion: t = 0, so buffers compare exactly, and a contact still
  // held down by an interrupted gesture would still bend the orb.
  const ref=await hold(t,{viewport,motion:'reduce'})
  await ready(ref);await settle(ref,900)
  const cleanHold=await cellText(ref)
  await ref.keyboard.press('Escape');await settle(ref,900)
  const cleanHome=await cellText(ref)
  const p=await hold(t,{viewport,motion:'reduce'})
  await ready(p);await settle(p,600)
  await bigDrag(p)
  assert.notEqual(await cellText(p),cleanHold,'the drag bends the orb (the test can see a held contact)')
  await flip(p,true);await p.waitForTimeout(60);await flip(p,false);await settle(p,900)
  assert.equal(await cellText(p),cleanHold,'Hold after hiding mid-drag is the resting orb')
  await bigDrag(p)
  await p.keyboard.press('Escape');await settle(p,900)
  assert.equal(await cellText(p),cleanHome,'Home after Escape mid-drag is the resting orb')
  await p.mouse.up();await settle(p,400)
  assert.equal(await cellText(p),cleanHome,'the late pointerup changes nothing')
})

test('ADMITTED-A2: on a real clock, authored 2.5D poses are used again after hiding the tab mid-drag',async t=>{
  const p=await hold(t,{prefs:{mode:'authored25d',reading:'standard',target:'standard',haptic:true,shift:.006}})
  await ready(p);await settle(p,900)
  const used=async()=>{const s=await stats(p);return s.hits+s.bakes}
  await bigDrag(p)
  await flip(p,true);await p.waitForTimeout(60);await flip(p,false);await settle(p,1200)
  const u0=await used();await settle(p,1200)
  assert.ok(await used()>u0,'the pose cache is used again while the pointer is still physically down')
  await p.mouse.up()
})

// ATK-1: the exit lands in the same frame as the input, before the engine's
// queue drains. Frames are held from just before the input until after the exit.
const ATK1_INPUTS={
  pointerdown:async p=>{const [x,y]=await centre(p);await p.mouse.move(x,y);await p.mouse.down()},
  ArrowRight:p=>p.keyboard.press('ArrowRight'),
  Enter:p=>p.keyboard.press('Enter')}
const ATK1_EXITS={
  blur:p=>p.evaluate(()=>document.getElementById('command').focus()),
  hidden:async p=>{await flip(p,true);await p.waitForTimeout(30);await flip(p,false)},
  resize:async p=>{await p.setViewportSize({width:desktop.width-60,height:desktop.height});await p.waitForFunction(w=>innerWidth===w,desktop.width-60,{polling:20});await p.waitForTimeout(60)}}
test('ATK-1: an exit in the same frame as pointerdown, ArrowRight or Enter leaves the skin at rest (9 orders)',async t=>{
  const p=await hold(t)
  await ready(p)
  const failures=[]
  for(const [input,run] of Object.entries(ATK1_INPUTS))for(const [exit,leave] of Object.entries(ATK1_EXITS)){
    if(await p.evaluate(()=>document.body.dataset.page)!=='hold'){await p.fill('#command','hold');await p.press('#command','Enter');await p.getByRole('heading',{name:'A living window'}).waitFor()}
    await p.setViewportSize(desktop);await p.evaluate(()=>window.scrollTo(0,0));await p.focus('#heart');await settle(p,900)
    await freeze(p)
    await run(p);await leave(p)
    await p.evaluate(()=>thawFrames());await frames(p,3);await p.waitForTimeout(300)
    const s=(await stats(p)).skin
    if(s.down||s.ripples)failures.push(input+' + '+exit+': skin down='+s.down+', ripples='+s.ripples)
    await p.mouse.up();await settle(p,300)
  }
  assert.deepEqual(failures,[])
})

// ATK-9: the tap, the keyboard pull and the pointer share one owner.
test('ATK-9: Enter then ArrowRight within 230 ms leaves the keyboard holding the Genie, and the next Enter lets go once',async t=>{
  const p=await hold(t)
  await p.focus('#heart');await p.keyboard.press('Enter');await p.waitForTimeout(40);await p.keyboard.press('ArrowRight');await p.waitForTimeout(350)
  const s=await stats(p)
  assert.equal(s.pulling,s.skin.down,'the keyboard pull and the skin agree (pulling '+s.pulling+', down '+s.skin.down+')')
  await p.keyboard.press('Enter');await p.waitForTimeout(450)
  const e=await stats(p)
  assert.equal(e.skin.snaps,s.skin.snaps+1,'Enter released the Genie once')
  assert.equal(e.pulling,false);assert.equal(e.skin.down,false)
})
test('ATK-9: ArrowRight then a switch click hands the Genie to the tap; the next Enter still works',async t=>{
  const p=await hold(t)
  await p.focus('#heart');await p.keyboard.press('ArrowRight');await p.waitForTimeout(40)
  await p.locator('#heart').evaluate(n=>n.click());await p.waitForTimeout(350)
  const s=await stats(p)
  assert.equal(s.pulling,false,'the tap ended the keyboard pull');assert.equal(s.skin.down,false)
  await p.keyboard.press('Enter');await p.waitForTimeout(450)
  assert.equal((await stats(p)).skin.snaps,s.skin.snaps+1,'Enter pressed and released the Genie once')
})
test('ATK-9: Enter then a pointer drag within 230 ms: the tap timer never cuts the drag',async t=>{
  const p=await hold(t)
  await p.focus('#heart');await p.keyboard.press('Enter');await p.waitForTimeout(40)
  await bigDrag(p);await p.waitForTimeout(300)
  const s=await stats(p)
  assert.equal(s.skin.down,true,'the pointer still holds the Genie after 230 ms')
  await p.mouse.up();await p.waitForTimeout(200)
  const e=await stats(p)
  assert.equal(e.skin.down,false);assert.equal(e.skin.snaps,s.skin.snaps+1,'the pointer released it once')
})

test('SF-G4-3: changing Reading level mid card drag rebuilds the cards with nothing left held or springing',async t=>{
  const p=await hold(t)
  const c=p.locator('.hold-card').nth(2);await c.scrollIntoViewIfNeeded();const b=await c.boundingBox()
  await p.mouse.move(b.x+b.width/2,b.y+b.height/2);await p.mouse.down();await p.mouse.move(b.x+b.width/2+50,b.y+b.height/2,{steps:4})
  assert.equal((await stats(p)).cardLoop,true,'the card spring is running')
  await p.getByLabel('Reading level').first().selectOption('plain');await frames(p,3)
  const s=await stats(p)
  assert.equal(s.cardLoop,false,'no spring loop left running on the old cards')
  assert.equal(s.transient.cardHeld,false);assert.equal(s.transient.cardGrip,false)
  assert.equal(s.resets.settings,1)
  await p.mouse.up()
})

test('SF-G4-4: system reduced motion with Settings → Motion: Full still gives the jelly its ripples',async t=>{
  const p=await hold(t,{motion:'reduce',access:{motion:'full',contrast:false,size:1}})
  assert.equal(await p.getAttribute('html','data-hg-motion'),'full','Settings overrides the system')
  await ready(p)
  await heartDrag(p,{up:true});await frames(p,2)
  assert.ok((await stats(p)).skin.ripples>0,'the board spawned ripples')
})

test('SF-G3-1: after a resize the crop readout counts the letters of the re-planned frame',async t=>{
  const p=await hold(t)
  await numbersFrame(p)
  const before=(await stats(p)).tool.letters
  await p.setViewportSize({width:760,height:700});await settle(p)
  const s=await stats(p)
  assert.notEqual(s.tool.letters,before,'the resize changed the letter count')
  assert.match(await p.textContent('#holdTool'),new RegExp(' · '+s.tool.letters+' letters from the orb\\.$'))
})

// Stage 1B: the three should-fixes left by the Stage 1A gate 5 review.
const REST_T={owner:'idle',contactDown:false,down:false}
const genieRest=s=>({owner:s.transient.owner,contactDown:s.transient.contactDown,down:s.transient.down})
test('SF-G5-1: losing pointer capture on the Genie with no pointerup ends the gesture (mouse, real release of capture)',async t=>{
  const p=await hold(t)
  await ready(p)
  const [x,y]=await centre(p)
  await p.mouse.move(x,y);await p.mouse.down();await p.mouse.move(x+90,y,{steps:4});await frames(p,2)
  assert.equal((await stats(p)).transient.owner,'pointer')
  // The browser takes the capture away; no pointerup or pointercancel follows.
  await p.evaluate(()=>document.getElementById('heart').releasePointerCapture(1))
  // lostpointercapture is delivered with the next pointer event.
  await p.mouse.move(x+92,y);await frames(p,2)
  assert.deepEqual(genieRest(await stats(p)),REST_T,'the Genie is let go at once')
  await p.mouse.up();await frames(p,2)
  assert.deepEqual(genieRest(await stats(p)),REST_T)
})
test('SF-G5-1: on a touch screen a lost capture leaves no stale finger, so the next finger is not a pinch',async t=>{
  const p=await hold(t,{viewport:phone})
  await ready(p)
  const [x,y]=await centre(p)
  const cdp=await p.context().newCDPSession(p)
  const touch=(type,pts)=>cdp.send('Input.dispatchTouchEvent',{type,touchPoints:pts})
  await p.evaluate(()=>document.getElementById('heart').addEventListener('pointerdown',e=>{window.touchId=e.pointerId},{once:true}))
  await touch('touchStart',[{x,y,id:1}]);await touch('touchMove',[{x:x+40,y,id:1}]);await frames(p,2)
  assert.equal((await stats(p)).transient.owner,'pointer')
  // Capture lost with no pointerup or pointercancel, for the finger that is down.
  await p.evaluate(()=>document.getElementById('heart').dispatchEvent(new PointerEvent('lostpointercapture',{pointerId:window.touchId,pointerType:'touch',bubbles:true})))
  await frames(p,2)
  assert.deepEqual(genieRest(await stats(p)),REST_T,'the lost finger let go')
  await touch('touchEnd',[]);await frames(p,2)
  // A new finger presses and lifts: one press, one snap, nothing left held.
  const snaps=(await stats(p)).skin.snaps
  await touch('touchStart',[{x,y,id:2}]);await frames(p,2)
  assert.equal((await stats(p)).transient.owner,'pointer','the new finger owns the Genie (not a second finger of a pinch)')
  await touch('touchEnd',[]);await frames(p,3)
  const s=await stats(p)
  assert.deepEqual(genieRest(s),REST_T);assert.equal(s.skin.snaps,snaps+1,'the new finger released and the skin snapped back')
})
const menuClosed=p=>p.evaluate(()=>document.getElementById('genie-ring').hidden)
test('SF-G5-2: Home\'s long press does not open the menu after a page change or while the tab is hidden',async t=>{
  const p=await hold(t,{page:'home'})
  const [x,y]=await centre(p)
  // The long press still works when nothing interrupts it.
  await p.mouse.move(x,y);await p.mouse.down();await p.waitForTimeout(700)
  assert.equal(await menuClosed(p),false,'an uninterrupted long press opens the menu')
  await p.mouse.up();await p.keyboard.press('Escape');await frames(p,3)
  await p.mouse.move(x,y);await p.mouse.down();await p.waitForTimeout(100)
  await p.evaluate(()=>{document.getElementById('command').value='settings';document.getElementById('prompt').requestSubmit()})
  await p.waitForTimeout(650)
  assert.equal(await p.evaluate(()=>document.body.dataset.page),'settings','still on Settings')
  assert.equal(await menuClosed(p),true,'the menu did not open')
  await p.mouse.up()
  await p.keyboard.press('Escape');await frames(p,3)
  await p.mouse.move(x,y);await p.mouse.down();await p.waitForTimeout(100)
  await flip(p,true);await p.waitForTimeout(650)
  assert.equal(await menuClosed(p),true,'no menu opened while hidden')
  await flip(p,false);await p.waitForTimeout(100)
  assert.equal(await menuClosed(p),true,'and none on return')
  await p.mouse.up()
})
test('SF-G5-3: a stale held pointer moving on Home after Escape from Hold causes no redraws under reduced motion',async t=>{
  const p=await hold(t,{motion:'reduce'})
  await ready(p);await settle(p,600)
  const [x,y]=await centre(p)
  await p.mouse.move(x,y);await p.mouse.down();await p.mouse.move(x+80,y,{steps:4})
  await p.keyboard.press('Escape');await settle(p,600)
  const before=await p.evaluate(()=>genieStats.draws)
  for(let i=0;i<6;i++){await p.mouse.move(x+80-i*20,y+i*5);await frames(p,1)}
  await frames(p,3)
  assert.equal(await p.evaluate(()=>genieStats.draws),before,'no redraw from the stale pointer')
  await p.mouse.up()
})
