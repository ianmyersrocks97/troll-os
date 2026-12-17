// node --test pack-track.test.mjs. Pure checks first, then an offline Chromium harness that bundles
// only pack-track.mjs (plus world.mjs) in memory and mounts it in shell.html. No server, no writes.
import {test,before,after} from 'node:test'
import assert from 'node:assert/strict'
import {readFileSync,mkdirSync} from 'node:fs'
import {pathToFileURL} from 'node:url'
import {cityRequire,pinned} from '../grid05a/build.mjs'
import {kinds,crateArt,itemName,sizeFacts,diskText,gpuText,readLog,readShelf,restProgress,trackModel,SAMPLE_ID} from './pack-track.mjs'
import {createPack,openPack,keepItems} from './world.mjs'

const spec={id:'pack.local.2026-12-16-a',items:['shape.explain.orbit','theme.egyptian.glyphs','shape.progress.ring'],needs:{vram_gb:8,disk_mb:300}}
const community={id:'pack.community.river-songs',kind:'community',items:['theme.greek.glyphs','shape.explain.orbit'],needs:{vram_gb:0,disk_mb:1536}}
const restRecord='{"format":"rest-1","scope":"both","cap":3,"phase":"paused","votes":["kept","pending"]}'

test('four crates have distinct silhouettes, open frames and fit 240 px',()=>{
  const names=Object.keys(kinds)
  assert.deepEqual(names,['skill','local','community','cosmetic'])
  const art=new Set()
  for(const k of names){
    for(const open of [false,true]){
      const a=crateArt(k,open)
      assert.ok(!art.has(a),k+' art is unique');art.add(a)
      const rows=a.split('\n')
      assert.ok(rows.length>=5&&rows.length<=7)
      assert.ok(Math.max(...rows.map(r=>r.length))<=11,k+' width')
      assert.match(a,/^[\x20-\x7e\n]+$/,'plain ASCII glyphs only')
    }
    assert.ok(kinds[k].note.length>20)
  }
})

test('item names are plain words',()=>{
  assert.equal(itemName('mood.space'),'Space colors')
  assert.equal(itemName('theme.egyptian.glyphs'),'Egyptian glyphs · Theme')
  assert.equal(itemName('shape.explain.orbit'),'Explain orbit · Shape')
})

test('size is exact bytes of the stored record and honest about whole-pack totals',()=>{
  const sealed=createPack(spec)
  const a=sizeFacts(sealed,[spec.items[0]])
  assert.equal(a.now,Buffer.byteLength(JSON.stringify(sealed)))
  const kept1=keepItems(openPack(sealed),[spec.items[0]])
  assert.equal(a.after,Buffer.byteLength(JSON.stringify(kept1)))
  assert.equal(a.keeping,1);assert.equal(a.of,3)
  assert.ok(sizeFacts(sealed,spec.items.slice(0,2)).after>a.after,'two kept items cost more bytes than one')
  assert.equal(sizeFacts(sealed,[]).after,null,'nothing chosen, nothing to size')
  assert.equal(sizeFacts(sealed,[]).disk_mb,300)
  const all=sizeFacts(createPack(community),[])
  assert.equal(all.keeping,2,'non-local packs keep everything')
  assert.equal(diskText(0),'0 MB');assert.equal(diskText(300),'300 MB');assert.equal(diskText(1536),'1.5 GB')
  assert.equal(gpuText(0),'No graphics memory needed');assert.equal(gpuText(8),'8 GB graphics memory')
})

test('stored track and shelf readers are strict and canonical',()=>{
  const events=[[SAMPLE_ID,'opened',3,0],[SAMPLE_ID,'kept',2,1]]
  const raw=JSON.stringify({format:'pack-track-v1',events})
  assert.deepEqual(readLog(raw),events)
  for(const bad of [
    JSON.stringify({format:'pack-track-v1',events,extra:1}),JSON.stringify({format:'x',events}),
    JSON.stringify({format:'pack-track-v1',events:[[SAMPLE_ID,'bought',1,0]]}),
    JSON.stringify({format:'pack-track-v1',events:[['pack.nope.x','opened',1,0]]}),
    JSON.stringify({format:'pack-track-v1',events:[[SAMPLE_ID,'opened',1.5,0]]}),
    JSON.stringify({format:'pack-track-v1',events:[[SAMPLE_ID,'opened',1]]}),
    JSON.stringify({format:'pack-track-v1',events:Array(61).fill(events[0])}),
    ' '+raw,'null','{"format":"pack-track-v1","events":"x"}'])assert.throws(()=>readLog(bad))
  const good=createPack(community)
  const shelf=JSON.stringify({format:'pack-shelf-v1',packs:[good]})
  assert.deepEqual(readShelf(shelf),[good])
  const sample=createPack({id:SAMPLE_ID,items:['mood.space'],needs:{}})
  const removed={...good,state:'removed'}
  for(const bad of [
    JSON.stringify({format:'pack-shelf-v1',packs:[sample]}),JSON.stringify({format:'pack-shelf-v1',packs:[removed]}),
    JSON.stringify({format:'pack-shelf-v1',packs:[good,good]}),JSON.stringify({format:'pack-shelf-v1',packs:[{...good,kind:'skill'}]}),
    JSON.stringify({format:'pack-shelf-v1',packs:Array(9).fill(good)}),JSON.stringify({format:'pack-shelf-v1',packs:[good],x:1}),
    JSON.stringify({format:'pack-shelf-v2',packs:[good]})])assert.throws(()=>readShelf(bad))
})

test('Rest progress is read only through Rest’s own validator and only as a saved hint',()=>{
  assert.deepEqual(restProgress(restRecord),{decided:1,total:3,phase:'paused'})
  assert.equal(restProgress('{"format":"rest-1","scope":"both","cap":3,"phase":"paused","votes":["bought"]}'),null)
  assert.equal(restProgress('{"format":"rest-1"}'),null)
  assert.equal(restProgress(null),null)
  assert.equal(restProgress(restRecord+' '),null)
})

test('track nodes come from real choices and mark what cannot be measured',()=>{
  const fresh=createPack({id:SAMPLE_ID,items:['mood.space','material.crystal','ramp.letters'],needs:{}})
  let m=trackModel({packs:[fresh],log:[],rest:null})
  assert.deepEqual(m.nodes.map(n=>[n.id,n.state]),[['open','next'],['keep','todo'],['rest','todo'],['import','todo'],['remove','todo'],['work','off'],['learning','off']])
  assert.equal(m.done,0);assert.equal(m.total,5)
  assert.match(m.nodes[5].detail,/private/);assert.match(m.nodes[6].detail,/no learning is claimed/)
  const opened=openPack(fresh)
  m=trackModel({packs:[opened],log:[[SAMPLE_ID,'opened',3,0]],rest:null})
  assert.deepEqual(m.nodes.slice(0,3).map(n=>n.state),['done','next','todo'])
  assert.match(m.nodes[0].detail,/Opened 1 time\./)
  const kept=keepItems(opened,['mood.space'])
  m=trackModel({packs:[kept],log:[[SAMPLE_ID,'opened',3,0],[SAMPLE_ID,'kept',1,2]],rest:{decided:2,total:3,phase:'paused'}})
  assert.deepEqual(m.nodes.slice(0,3).map(n=>n.state),['done','done','done'])
  assert.match(m.nodes[1].detail,/Kept 1 item, left 2 items behind/)
  assert.match(m.nodes[2].detail,/2 of 3 sample changes decided/);assert.match(m.nodes[2].source,/Not rechecked/)
  assert.equal(m.done,3)
  assert.ok(m.nodes.filter(n=>n.optional).every(n=>n.state!=='next'),'optional steps never pressure')
  m=trackModel({packs:[kept],log:[],rest:{decided:0,total:3,phase:'paused'}})
  assert.equal(m.nodes[2].state,'next');assert.match(m.nodes[2].detail,/no decisions yet/)
  m=trackModel({packs:[{...fresh,state:'removed'}],log:[],rest:null})
  assert.equal(m.nodes.find(n=>n.id==='remove').done,true)
  assert.equal(m.nodes.find(n=>n.id==='open').done,false,'a removed pack is not proof it was opened')
})

const shell=new URL('shell.html',import.meta.url).href
const read=file=>readFileSync(new URL(file,import.meta.url),'utf8')
const styles=read('surface.css').replace(/@font-face\{[^}]*\}/,'')+'\n'+read('pack-track.css')
const shots=process.env.HG_PACK_SHOTS
let browser,script
before(async()=>{
  pinned('package-lock.json')
  const vite=await import(pathToFileURL(cityRequire.resolve('vite')))
  const bundle=async(file,name)=>{
    const out=await vite.build({root:import.meta.dirname,configFile:false,envFile:false,publicDir:false,logLevel:'error',
      build:{write:false,minify:false,lib:{entry:import.meta.dirname+'/'+file,name,formats:['iife']}}})
    return [out].flat()[0].output.find(item=>item.type==='chunk').code
  }
  script=await bundle('pack-track.mjs','PackTrack')+'\n'+await bundle('world.mjs','World')
  browser=await cityRequire('playwright').chromium.launch({channel:'chrome',
    args:['--disable-gpu','--disable-background-networking','--disable-extensions']})
  if(shots)mkdirSync(shots,{recursive:true})
})
after(async()=>{await browser?.close()})

// Mounts like the desk: createPacks(api,{change,re}); re() repaints the panel, as navigate() does.
async function mount(p,{rest,motion}={}){
  await p.goto(shell)
  await p.addStyleTag({content:styles})
  await p.addScriptTag({content:script})
  await p.evaluate(({rest,motion})=>{
    if(rest)localStorage.setItem('hexgenie.v1.rest',rest)
    document.body.classList.add('open')
    document.querySelector('#surface').hidden=false
    document.documentElement.dataset.hgMotion=motion
    window.api={state:{look:World.makeLook(),page:'packs',reduced:motion==='reduce'},refresh(){},navigate(){},
      signal:(...a)=>signals.push(a.slice(0,2))}
    window.signals=[]
    window.packs=PackTrack.createPacks(api,{change:look=>{api.state.look=World.readLook(JSON.stringify(look))},
      re:()=>document.querySelector('#content').replaceChildren(...packs.show())})
    document.querySelector('#content').replaceChildren(...packs.show())
  },{rest,motion})
}
async function open(t,{width=1180,full=false,rest,keep=false}={}){
  const errors=[]
  const p=await browser.newPage({offline:true,serviceWorkers:'block',reducedMotion:full?'no-preference':'reduce',
    viewport:{width,height:width<300?240:800},hasTouch:width<600,isMobile:width<600})
  t.after(async()=>{await p.context().close();assert.deepEqual(errors,[])})
  p.setDefaultTimeout(4500)
  p.on('pageerror',e=>errors.push(e.message))
  p.on('console',m=>{if(m.type()==='error')errors.push(m.text().slice(0,160))})
  p.on('request',r=>{if(r.url()!==shell)errors.push('request '+r.url().slice(0,40))})
  await mount(p,{rest,motion:full?'full':'reduce'})
  return p
}
const btn=(p,name)=>p.getByRole('button',{name,exact:true})
const click=(p,name)=>btn(p,name).click()
const notice=p=>p.textContent('#notice')
const store=(p,key)=>p.evaluate(k=>localStorage.getItem('hexgenie.v1.'+k),key)
const look=p=>p.evaluate(()=>[api.state.look.material,api.state.look.mood,api.state.look.ramp])
const overflow=p=>p.evaluate(()=>document.documentElement.scrollWidth-document.documentElement.clientWidth)
const upload=(p,obj,name='pack.json')=>p.locator('input[type=file]').setInputFiles({name,mimeType:'application/json',
  buffer:Buffer.from(typeof obj==='string'?obj:JSON.stringify(obj))})
const shot=async(p,name)=>{if(shots)await p.screenshot({path:shots+'/'+name+'.png',fullPage:true})}

test('fresh desk: one included sample, four crates, nothing tracked and nothing written',async t=>{
  const p=await open(t)
  const text=await p.textContent('#content')
  assert.match(text,/Local · First light/);assert.match(text,/SAMPLE · included with this desk/)
  assert.match(text,/not made from your activity/)
  assert.ok(await btn(p,'Open local pack').isVisible())
  assert.equal(await p.locator('.ptKind').count(),4)
  assert.deepEqual(await p.locator('.ptKind').evaluateAll(n=>n.map(x=>x.dataset.kind)),['skill','local','community','cosmetic'])
  assert.deepEqual(await p.locator('.ptKind pre').evaluateAll(n=>new Set(n.map(x=>x.textContent)).size),4)
  assert.match(text,/0 of 5 steps done/);assert.match(text,/No timer, nothing expires/)
  assert.match(text,/Not tracked\. Work drafts are private/);assert.match(text,/no learning is claimed/)
  assert.match(text,/Size on disk[\s\S]*0 MB for the whole pack/);assert.match(text,/Owner[\s\S]*You\. Private to this browser/)
  assert.match(text,/None here\. This desk cannot get, buy or turn on skills/)
  assert.equal(await p.locator('.ptNode[aria-current=step]').count(),1)
  assert.deepEqual(await p.evaluate(()=>Object.keys(localStorage)),[])
  await shot(p,'fresh-1180')
})

test('open, choose, keep and remove keep the existing sample rules and restore the look',async t=>{
  const p=await open(t)
  await click(p,'Open local pack')
  assert.match(await p.textContent('#content'),/Revealed 3 items from the crate/)
  assert.equal(await p.locator('.ptFlight').count(),0,'reduced motion has no flight')
  assert.equal(await p.locator('.ptCrate').textContent(),(await p.evaluate(()=>PackTrack.crateArt('local',true))))
  assert.match(await p.textContent('.ptSize'),/Choose one or two items/)
  await click(p,'Keep selected')
  assert.match(await notice(p),/Choose one or two items/)
  for(const n of ['Space colors','Crystal touch','Letters only'])await p.getByLabel(n,{exact:true}).check()
  assert.match(await p.textContent('.ptSize'),/Keeping 3 of 3/)
  await click(p,'Keep selected')
  assert.match(await notice(p),/Choose one or two items/)
  assert.equal(await p.locator('#content input:checked').count(),3)
  await p.getByLabel('Letters only',{exact:true}).uncheck()
  assert.match(await p.textContent('.ptSize'),/Keeping 2 of 3 · record \d+ bytes in this browser, \d+ bytes now/)
  await click(p,'Keep selected')
  assert.deepEqual(await look(p),['crystal','space','mixed'])
  assert.equal(await btn(p,'Remove').count(),2)
  assert.match(await p.textContent('#content'),/Left behind: Letters only/)
  const log=JSON.parse(await store(p,'packtrack')).events
  assert.deepEqual(log,[[SAMPLE_ID,'opened',3,0],[SAMPLE_ID,'kept',2,1]])
  assert.match(await p.textContent('.ptPath'),/Opened 1 time\./);assert.match(await p.textContent('.ptPath'),/Kept 2 items, left 1 item behind/)
  assert.match(await p.textContent('.ptCount'),/2 of 5 steps done/)
  assert.deepEqual(await p.evaluate(()=>signals.map(s=>s[0])),['speak','progress'])
  await mount(p)
  assert.equal(await btn(p,'Remove').count(),2,'kept pack survives a reload')
  await btn(p,'Remove').first().click()
  await click(p,'Remove')
  assert.match(await p.textContent('#content'),/Shelf empty/)
  assert.deepEqual(await look(p),['jelly','violet','mixed'])
  assert.match(await p.textContent('.ptPath'),/Removed 2 times/)
  await click(p,'Create local pack')
  assert.ok(await btn(p,'Open local pack').isVisible())
})

test('motion: glyphs fly from the crate into the real item names, Skip ends it, text stays real',async t=>{
  const p=await open(t,{full:true})
  await click(p,'Open local pack')
  await p.waitForSelector('.ptFlight')
  const total=await p.evaluate(()=>[...document.querySelectorAll('.ptName')].map(n=>n.textContent.replace(/\s/g,'')).join('').length)
  assert.equal(await p.locator('.ptFlight span').count(),total)
  assert.ok(await p.locator('.ptFlight[aria-hidden=true]').count())
  assert.equal(await p.locator('.ptName.ptWait').count(),3)
  assert.equal(await p.getByLabel('Space colors',{exact:true}).count(),1,'names stay readable to assistive tech while they fly')
  await click(p,'Skip animation')
  assert.equal(await p.locator('.ptFlight').count(),0)
  assert.equal(await p.locator('.ptWait').count(),0)
  assert.match(await p.textContent('.ptReveal'),/Revealed 3 items/)
  await p.getByLabel('Space colors',{exact:true}).check()
  await click(p,'Keep selected')
  assert.equal(await btn(p,'Remove').count(),1)
  // second pack: let it finish by itself
  await click(p,'Remove')
  await click(p,'Create local pack');await click(p,'Open local pack')
  await p.waitForSelector('.ptFlight')
  await p.locator('.ptFlight').waitFor({state:'detached'})
  assert.match(await p.textContent('.ptReveal'),/Revealed 3 items/)
  assert.equal(await p.locator('.ptWait').count(),0)
})

test('keyboard: focus lands on the first item, space toggles, enter keeps',async t=>{
  const p=await open(t)
  await btn(p,'Open local pack').focus()
  await p.keyboard.press('Enter')
  await p.waitForFunction(()=>document.activeElement?.type==='checkbox')
  assert.equal(await p.evaluate(()=>document.activeElement.closest('label').textContent),'Space colors')
  await p.keyboard.press('Space')
  await p.keyboard.press('Tab');await p.keyboard.press('Tab');await p.keyboard.press('Tab')
  assert.equal(await p.evaluate(()=>document.activeElement.textContent),'Keep selected')
  await p.keyboard.press('Enter')
  assert.equal(await btn(p,'Remove').count(),1)
  await btn(p,'Remove whole pack').focus()
  await p.keyboard.press('Enter')
  await p.waitForFunction(()=>document.activeElement?.id==='pt-yes')
  await p.keyboard.press('Tab')
  assert.equal(await p.evaluate(()=>document.activeElement.textContent),'Keep pack')
  await p.keyboard.press('Enter')
  assert.equal(await btn(p,'Remove').count(),1,'declining leaves the pack')
  await btn(p,'Remove whole pack').click();await click(p,'Yes, remove pack')
  assert.match(await p.textContent('#content'),/Shelf empty/)
  assert.deepEqual(await look(p),['jelly','violet','mixed'])
})

test('imported packs are real, distinct from the sample, inert and removable',async t=>{
  const p=await open(t)
  const file={id:'pack.community.river-songs',kind:'community',items:['theme.greek.glyphs','shape.explain.orbit'],
    needs:{vram_gb:0,disk_mb:1536},state:'sealed',kept:[]}
  await upload(p,file)
  await p.waitForSelector('.ptPack[data-origin=imported]')
  assert.match(await notice(p),/Pack added to your shelf\. It is sealed/)
  const card=p.locator('.ptPack[data-origin=imported]')
  const text=await card.textContent()
  assert.match(text,/IMPORTED FILE · Shared/);assert.match(text,/Community · river-songs/)
  assert.match(text,/This desk cannot tell who made it/);assert.match(text,/1\.5 GB for the whole pack/);assert.match(text,/installs or turns on nothing/)
  assert.equal(await card.getAttribute('data-kind'),'community')
  assert.deepEqual(await look(p),['jelly','violet','mixed'])
  assert.equal(await p.locator('.ptPack[data-origin=sample]').count(),1)
  assert.match(await p.textContent('.ptPath'),/Imported 1 file/)
  assert.match(await p.textContent('.ptKind[data-kind=community] figcaption'),/1 on your shelf/)
  await card.getByRole('button',{name:'Open pack',exact:true}).click()
  assert.match(await card.textContent(),/Revealed 2 items/)
  assert.equal(await card.locator('input[type=checkbox]').count(),0,'community packs keep everything')
  await card.getByRole('button',{name:'Keep all items',exact:true}).click()
  assert.equal(await card.locator('.line').count(),2)
  assert.match(await card.textContent(),/Kept on this device/)
  assert.deepEqual(await look(p),['jelly','violet','mixed'],'importing and keeping never touch the look')
  assert.deepEqual(JSON.parse(await store(p,'packshelf')).packs.map(x=>[x.id,x.state,x.kept.length]),[['pack.community.river-songs','kept',2]])
  assert.equal(await store(p,'pack'),null,'the sample record is untouched')
  await mount(p)
  assert.equal(await p.locator('.ptPack[data-origin=imported][data-state=kept]').count(),1)
  await card.getByRole('button',{name:'Remove',exact:true}).first().click()
  assert.equal(await p.locator('.ptPack[data-origin=imported]').locator('.line').count(),1)
  await p.locator('.ptPack[data-origin=imported]').getByRole('button',{name:'Remove whole pack',exact:true}).click()
  assert.match(await p.textContent('.ptConfirm'),/Nothing else is touched/)
  await click(p,'Yes, remove pack')
  assert.equal(await p.locator('.ptPack[data-origin=imported]').count(),0)
  assert.deepEqual(JSON.parse(await store(p,'packshelf')).packs,[])
  assert.match(await p.textContent('.ptPath'),/Removed 2 times/)
})

test('bad pack files are refused with plain words and nothing is stored',async t=>{
  const p=await open(t)
  const ok={id:'pack.skill.draw-tools',kind:'skill',items:['skill.draw.pencil'],needs:{vram_gb:8,disk_mb:300},state:'sealed',kept:[]}
  const cases=[[{...ok,state:'kept',kept:['skill.draw.pencil']},/sealed pack/],
    [{...ok,id:SAMPLE_ID,kind:'local',keep_limit:2},/already on your shelf/],
    [{...ok,run:'rm -rf'},/wrong fields/],[{...ok,items:['https://example.com/x']},/Bad items/],
    ['{not json',/./]]
  for(const [file,message] of cases){
    await upload(p,file)
    await p.waitForFunction(m=>new RegExp(m).test(document.querySelector('#notice').textContent),message.source)
    assert.equal(await p.locator('.ptPack[data-origin=imported]').count(),0)
    assert.equal(await store(p,'packshelf'),null)
    await p.evaluate(()=>{document.querySelector('#notice').textContent=''})
  }
  await upload(p,ok)
  await p.waitForSelector('.ptPack[data-origin=imported]')
  assert.match(await p.textContent('.ptKind[data-kind=skill] figcaption'),/1 on your shelf/)
  assert.match(await p.textContent('.ptPack[data-origin=imported]'),/8 GB graphics memory\. This desk does not test your hardware/)
  await upload(p,ok)
  await p.waitForFunction(()=>/already on your shelf/.test(document.querySelector('#notice').textContent))
  assert.equal(await p.locator('.ptPack[data-origin=imported]').count(),1)
})

test('Rest milestones use only saved, validated Rest choices and say they are not rechecked',async t=>{
  let p=await open(t,{rest:restRecord})
  let text=await p.textContent('.ptPath')
  assert.match(text,/1 of 3 sample changes decided/);assert.match(text,/Saved Rest choices on this device\. Not rechecked here/)
  assert.equal(await p.locator('.ptNode').nth(2).getAttribute('data-state'),'done')
  p=await open(t,{rest:'{"format":"rest-1","scope":"both","cap":99,"phase":"paused","votes":[]}'})
  text=await p.textContent('.ptPath')
  assert.match(text,/No saved review/)
  assert.deepEqual(await p.evaluate(()=>Object.keys(localStorage).sort()),['hexgenie.v1.rest'],'Rest’s record is read, never written')
})

test('track history clears on request and leaves packs alone',async t=>{
  const p=await open(t)
  await click(p,'Open local pack')
  assert.ok(await store(p,'packtrack'))
  await p.locator('.ptOwner summary').click()
  assert.match(await p.textContent('.ptOwner'),/There is no account, sync, purchase, donation or upload/)
  await click(p,'Clear track history')
  assert.deepEqual(JSON.parse(await store(p,'packtrack')).events,[])
  assert.match(await notice(p),/packs are unchanged/)
  assert.ok(await p.getByLabel('Space colors',{exact:true}).isVisible())
  assert.match(await p.textContent('.ptPath'),/A pack on your shelf is open/)
})

test('storage failure is reported, not hidden',async t=>{
  const p=await open(t)
  await p.evaluate(()=>{Storage.prototype.setItem=()=>{throw new Error('full')}})
  await click(p,'Open local pack')
  assert.match(await notice(p),/Pack opened/)
  await p.locator('.ptOwner summary').click()
  assert.match(await p.textContent('.ptOwner'),/Storage failed, so this session only is kept/)
})

for(const [width,height] of [[240,240],[320,640],[390,844],[1180,800],[1800,900]]){
  test('layout '+width+'×'+height+': no sideways scroll, 44 px targets, contrast and text size',async t=>{
    const p=await open(t,{width})
    await p.setViewportSize({width,height})
    await p.evaluate(()=>{document.documentElement.dataset.hgContrast='high';document.documentElement.style.setProperty('--size','1.3')})
    const run=async label=>{
      assert.ok(await overflow(p)<=0,label+' overflows by '+await overflow(p))
      const small=await p.locator('.packTrack button:visible').evaluateAll(b=>b.filter(x=>x.getBoundingClientRect().height<43).map(x=>x.textContent))
      assert.deepEqual(small,[],label+' small targets')
      const clipped=await p.locator('.packTrack pre').evaluateAll(n=>n.filter(x=>x.scrollWidth>x.clientWidth+1).length)
      assert.equal(clipped,0,label+' crate art clipped')
    }
    await run('sealed')
    await shot(p,'sealed-'+width)
    await click(p,'Open local pack');await run('open')
    for(const n of ['Space colors','Crystal touch'])await p.getByLabel(n,{exact:true}).check()
    await shot(p,'open-'+width)
    await click(p,'Keep selected');await run('kept')
    await shot(p,'kept-'+width)
    await upload(p,{id:'pack.cosmetic.paper-skin',kind:'cosmetic',items:['theme.egyptian.glyphs'],needs:{vram_gb:0,disk_mb:2},state:'sealed',kept:[]})
    await p.waitForSelector('.ptPack[data-origin=imported]');await run('imported')
  })
}
