// Phase 1 gate in the built page: check 2 (events, dropped-in shapes), check 11
// (every screen), the queue, fray, split, interrupt latency and a cell-buffer
// snapshot. Run after build.mjs: node --test genie-core.browser.test.mjs
// UPDATE_SNAPSHOTS=1 rewrites snapshots/. Software Chrome only; not a device result.
import {after,before,test} from 'node:test'
import assert from 'node:assert/strict'
import {readFileSync,writeFileSync,mkdtempSync,rmSync,existsSync,mkdirSync} from 'node:fs'
import {join} from 'node:path'
import {tmpdir} from 'node:os'
import {cityRequire} from '../grid05a/build.mjs'

const html=new URL('HexGenieOS.html',import.meta.url)
const desktop={width:1180,height:800},phone={width:390,height:844},watch={width:240,height:240}
const twelve=['breathe','perk','shrug','laugh-ripple','node-graph','split-compare','timeline','ring','path','compass','mini-window','mini-playfield']
let browser
before(async()=>{browser=await cityRequire('playwright').chromium.launch({channel:'chrome',
  args:['--disable-gpu','--disable-background-networking','--disable-extensions']})})
after(()=>browser?.close())

async function open(t,{viewport=desktop,motion='no-preference',query='',storage={}}={}){
  const p=await browser.newPage({offline:true,serviceWorkers:'block',viewport,reducedMotion:motion,
    hasTouch:viewport.width<600,isMobile:viewport.width<600})
  const errors=[]
  t.after(async()=>{await p.context().close();assert.deepEqual(errors,[],'No page errors or outbound requests')})
  p.setDefaultTimeout(8000)
  p.on('pageerror',e=>errors.push(e.message))
  p.on('console',m=>{if(m.type()==='error')errors.push(m.text().slice(0,180))})
  p.on('websocket',()=>errors.push('Unexpected WebSocket'))
  await p.context().route('**/*',r=>{
    const url=r.request().url()
    if(url.startsWith(html.href)||/^(blob:|data:)/.test(url))return r.continue()
    errors.push('Unexpected request '+new URL(url).protocol);return r.abort()
  })
  await p.addInitScript(([s])=>{
    if(sessionStorage.getItem('seeded'))return
    sessionStorage.setItem('seeded','1')
    for(const [k,v] of Object.entries(s))localStorage.setItem('hexgenie.v1.'+k,JSON.stringify(v))
  },[storage])
  // Record every shape and meter change with its time, from page start.
  await p.addInitScript(()=>{
    window.shapeLog=[]
    new MutationObserver(()=>{
      const c=document.querySelector('canvas'),m=document.getElementById('meter')
      const last=shapeLog.at(-1),shape=c?.dataset.shape
      if(shape&&shape!==last?.shape)shapeLog.push({shape,t:performance.now(),meter:m?.hidden?null:m?.textContent})
      else if(last&&m&&!m.hidden&&m.textContent!==last.meter)shapeLog.push({shape,t:performance.now(),meter:m.textContent})
    }).observe(document,{subtree:true,attributes:true,childList:true,characterData:true})
  })
  await p.goto(html.href+query)
  await p.waitForSelector('body[data-ready="true"]')
  return p
}
const click=(p,name)=>p.getByRole('button',{name,exact:true}).click()
async function command(p,s){await p.fill('#command',s);await p.press('#command','Enter')}
const settled=p=>p.waitForFunction(()=>genieStats.lastDrawPhase===1&&!genieStats.queued)
async function mock(p,id,timeout=15000){
  await command(p,'?')
  await p.getByLabel('Recording',{exact:true}).selectOption(id)
  await settled(p)
  await click(p,'Play mock events')
  await p.waitForSelector('body[data-mock="done"]',{timeout})
  return p.evaluate(()=>shapeLog.slice())
}
test('check 2: all twelve shapes fire from mock coordinator events, labelled as mock',async t=>{
  const p=await open(t)
  const start=await p.evaluate(()=>shapeLog.length)
  const log=(await mock(p,'twelve-shapes')).slice(start)
  const fired=log.map(e=>e.shape)
  for(const id of twelve)assert.ok(fired.includes(id),'missing '+id+' in '+fired)
  assert.ok(log.some(e=>e.shape==='ring'&&e.meter==='42% · mock'),'Mock progress says mock')
  assert.match(await p.textContent('#notice'),/Mock recording finished · 13 events, 0 refused/)
  assert.match(await p.textContent('#response'),/^Mock coordinator · /)
  assert.equal(await p.evaluate(()=>genieStats.state),'idle')
})

test('check 2: a shape folder loads without a rebuild, persists, and fires from its event',async t=>{
  const dir=mkdtempSync(join(tmpdir(),'hg-folder-'))
  t.after(()=>rmSync(dir,{recursive:true}))
  writeFileSync(join(dir,'confetti.json'),JSON.stringify({id:'confetti',family:'express',source:'frames',ramp:'symbols',
    motion:'glitch',on:'celebrate',fps:2,frames:[['  .:.  ',' .:#:. ','.:#@#:.',' .:#:. ','  .:.  '],['   #   ','  #@#  ',' #@@@# ','  #@#  ','   #   ']]}))
  writeFileSync(join(dir,'eval.json'),JSON.stringify({id:'eval',family:'express',source:'field',field:'eval',ramp:'mixed',motion:'hash'}))
  const p=await open(t,{motion:'reduce'})
  const before=(await mock(p,'pack-shape')).map(e=>e.shape)
  assert.ok(!before.includes('confetti'))
  assert.match(await p.textContent('#notice'),/1 refused \(Unknown event type\.\)/)
  await command(p,'forge')
  const [chooser]=await Promise.all([p.waitForEvent('filechooser'),click(p,'Load shape folder')])
  await chooser.setFiles(dir)
  await p.locator('#notice').filter({hasText:'Shape folder: 1 added, 1 refused.'}).waitFor()
  await click(p,'Confetti')
  await p.waitForFunction(()=>genieStats.shape==='confetti')
  await p.reload();await p.waitForSelector('body[data-ready="true"]')
  const after=(await mock(p,'pack-shape')).map(e=>e.shape)
  assert.ok(after.includes('confetti'),after.join())
  assert.match(await p.textContent('#notice'),/2 events, 0 refused/)
})

test('BLOB-10: a morph takes under 600 ms and at most one shape waits; the newest replaces it',async t=>{
  const p=await open(t)
  await command(p,'?')
  await settled(p)
  const start=await p.evaluate(()=>shapeLog.length)
  await mock(p,'queue-burst')
  await p.waitForFunction(()=>genieStats.shape==='timeline')
  const log=(await p.evaluate(()=>shapeLog)).slice(start)
  assert.deepEqual(log.map(e=>e.shape),['node-graph','timeline'])
  const gap=log[1].t-log[0].t
  assert.ok(gap>=440&&gap<600,'Queued shape starts when the first morph ends: '+gap)
  await settled(p)
  assert.equal(await p.evaluate(()=>genieStats.shape),'timeline')
})

test('BLOB-12: low confidence frays the edges, high confidence does not',async t=>{
  const p=await open(t)
  await command(p,'?')
  await p.getByLabel('Recording',{exact:true}).selectOption('low-confidence')
  await click(p,'Play mock events')
  await p.waitForFunction(()=>genieStats.shape==='ring'&&genieStats.fray>0)
  assert.equal(await p.evaluate(()=>genieStats.state),'unsure')
  assert.equal(await p.textContent('#action'),'Unsure')
  await p.waitForSelector('body[data-mock="done"]')
  const s=await p.evaluate(()=>genieStats)
  assert.equal(s.fray,0);assert.equal(s.state,'acting')
})

test('BLOB-15: Butler never splits; Pantheon splits into one lobe per position and merges back',async t=>{
  const p=await open(t,{motion:'reduce'})
  const butler=(await mock(p,'pantheon-split')).map(e=>e.shape)
  assert.ok(!butler.includes('pantheon-split'))
  assert.match(await p.textContent('#notice'),/One body at this tier/)
  const q=await open(t,{motion:'reduce',storage:{tier:'pantheon'}})
  await command(q,'?')
  await q.getByLabel('Recording',{exact:true}).selectOption('pantheon-split')
  await click(q,'Play mock events')
  await q.waitForFunction(()=>genieStats.shape==='pantheon-split'&&genieStats.lobes===5)
  await q.waitForSelector('body[data-mock="done"]')
  assert.equal(await q.evaluate(()=>genieStats.shape),'breathe')
})

test('BLOB-13: a tap during a flight draws the listening shape within 150 ms',async t=>{
  const p=await open(t)
  await command(p,'interrupt this flight')
  await p.waitForFunction(()=>genieStats.shape==='star-whorl')
  await p.evaluate(()=>{
    window.tapAt=null;window.listenAt=null
    document.getElementById('heart').addEventListener('pointerup',()=>{tapAt=performance.now()},{capture:true})
    const watch=()=>{if(tapAt&&genieStats.lastDrawShape==='perk'&&genieStats.lastDrawPhase===1){listenAt=performance.now();return}requestAnimationFrame(watch)}
    requestAnimationFrame(watch)
  })
  await p.click('#heart')
  await p.waitForFunction(()=>window.listenAt)
  const ms=await p.evaluate(()=>listenAt-tapAt)
  console.log('tap to settled listening frame (software Chrome)',ms.toFixed(1),'ms')
  assert.ok(ms<=150,'Interrupt took '+ms+' ms')
})

test('REN-14: the cell buffer is seedable and matches its snapshot',async t=>{
  const snap=async clock=>{
    const p=await open(t,{viewport:watch,query:'?clock='+clock})
    await p.waitForFunction(()=>genieStats.glyphPage!=='measuring',null,{timeout:23000})
    await settled(p)
    await p.evaluate(()=>new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r))))
    assert.equal(await p.evaluate(()=>genieStats.clock),clock)
    // Submit without an input event: typing would wake the listening shape first.
    await p.evaluate(()=>{document.getElementById('command').value='text';document.getElementById('prompt').requestSubmit()})
    // SF-5: the extended ramp is ordered by the pinned font's outline areas at
    // build time, so the whole buffer, every extended glyph included, is compared.
    return p.textContent('#plainArt')
  }
  const a=await snap(1234),b=await snap(1234),c=await snap(4321)
  assert.equal(a,b,'Same clock, same buffer')
  assert.notEqual(a,c,'Idle is never static: another time gives another buffer')
  const file=new URL('snapshots/watch-breathe-1234.txt',import.meta.url)
  if(process.env.UPDATE_SNAPSHOTS||!existsSync(file)){mkdirSync(new URL('snapshots/',import.meta.url),{recursive:true});writeFileSync(file,a)}
  assert.equal(a,readFileSync(file,'utf8'))
})

// Every place in places.mjs, plus home and the open menu.
const pages=['settings','tiers','hold','forge','map','packs','work','setup','messages','phone','clock','sleep','inbox','text','help']
const ratio=`(()=>{
  // Let the browser resolve any colour syntax (color-mix gives color(srgb ...)).
  const ctx=document.createElement('canvas').getContext('2d',{willReadFrequently:true})
  const rgba=c=>{ctx.clearRect(0,0,1,1);ctx.fillStyle='#000';ctx.fillStyle=c;ctx.fillRect(0,0,1,1);return ctx.getImageData(0,0,1,1).data}
  const lum=c=>{const [r,g,b]=[...rgba(c)].slice(0,3).map(v=>{v/=255;return v<=.03928?v/12.92:((v+.055)/1.055)**2.4});return .2126*r+.7152*g+.0722*b}
  const alpha=c=>rgba(c)[3]/255
  const bad=[]
  for(const node of document.querySelectorAll('#surface *, header *, footer *, #response, #state *')){
    const s=getComputedStyle(node),r=node.getBoundingClientRect()
    if(!r.width||!r.height||s.visibility==='hidden'||node.closest('[hidden],[aria-hidden=true]'))continue
    if(![...node.childNodes].some(n=>n.nodeType===3&&n.textContent.trim()))continue
    let bg=null
    for(let e=node;e;e=e.parentElement){const b=getComputedStyle(e).backgroundColor;if(alpha(b)>.5){bg=b;break}}
    bg??=getComputedStyle(document.body).backgroundColor
    if(alpha(bg)<=.5)bg='rgb(0,0,0)'
    const [a,b]=[lum(s.color),lum(bg)].sort((x,y)=>y-x)
    const k=(a+.05)/(b+.05)
    if(k<7)bad.push((node.id||node.className||node.tagName)+' '+k.toFixed(2)+' '+node.textContent.trim().slice(0,30))
  }
  return bad
})()`
for(const viewport of [desktop,phone]){
  test('check 11: motion=reduce and contrast=high on every screen at '+viewport.width+' px',async t=>{
    const p=await open(t,{viewport,storage:{access:{motion:'reduce',contrast:true,size:1}}})
    // The measured glyph page arrives once and repaints once; wait for it.
    await p.waitForFunction(()=>genieStats.glyphPage!=='measuring',null,{timeout:23000})
    const problems=[]
    const inspect=async name=>{
      assert.equal(await p.getAttribute('html','data-hg-motion'),'reduce',name)
      assert.equal(await p.getAttribute('html','data-hg-contrast'),'high',name)
      // Reduced: nothing keeps animating once the screen is drawn.
      await p.waitForTimeout(120)
      const moving=await p.evaluate(()=>new Promise(done=>{
        const draws=genieStats.draws
        const running=document.getAnimations().filter(a=>a.playState==='running').map(a=>a.animationName||a.constructor.name)
        let frames=0
        const raf=window.requestAnimationFrame
        window.requestAnimationFrame=fn=>{frames++;return raf(fn)}
        setTimeout(()=>{window.requestAnimationFrame=raf;done({running,frames,draws:genieStats.draws-draws})},400)
      }))
      if(moving.running.length)problems.push(name+': running animations '+moving.running)
      if(moving.draws)problems.push(name+': canvas redrew '+moving.draws+' times')
      if(moving.frames)problems.push(name+': '+moving.frames+' animation frames requested')
      for(const b of await p.evaluate(ratio))problems.push(name+': contrast '+b)
    }
    await inspect('home')
    await p.keyboard.press('F2')
    await inspect('menu')
    await p.keyboard.press('Escape')
    for(const key of pages){
      await command(p,key)
      assert.equal(await p.isVisible('#surface'),true,key)
      await inspect(key)
    }
    assert.deepEqual(problems,[])
  })
}

const submit=(p,s)=>p.evaluate(s=>{document.getElementById('command').value=s;document.getElementById('prompt').requestSubmit()},s)
test('MENU-04: the open menu spells its four labels in the blob\'s own cells',async t=>{
  for(const viewport of [desktop,phone,watch]){
    const p=await open(t,{viewport,motion:'reduce'})
    await p.keyboard.press('F2')
    await p.waitForFunction(()=>genieStats.shape==='constellation'&&genieStats.lastDrawPhase===1)
    await p.evaluate(()=>new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r))))
    await submit(p,'text')
    const art=await p.textContent('#plainArt')
    for(const label of ['SETTINGS','MESSAGES','PHONE','CLOCK'])assert.ok(art.includes(label),label+' at '+viewport.width)
    // The DOM button keeps the accessible name and draws no second label.
    await p.keyboard.press('F2')
    assert.equal(await p.locator('#buds button').first().evaluate(b=>getComputedStyle(b).color),'rgba(0, 0, 0, 0)')
    assert.equal(await p.getByRole('button',{name:'SETTINGS',exact:true}).count(),1)
  }
})

test('BLOB-05: one personality: the same events read the same on every device class and after reload',async t=>{
  const seen=[]
  for(const viewport of [desktop,phone,watch]){
    const p=await open(t,{viewport,motion:'reduce',storage:{name:'Orrin'}})
    await command(p,'?')
    await p.getByLabel('Recording',{exact:true}).selectOption('twelve-shapes')
    const lines=await p.evaluate(()=>new Promise(done=>{
      const out=[]
      const rec=()=>out.push([document.getElementById('face').textContent,document.getElementById('action').textContent,
        document.getElementById('response').textContent,document.querySelector('canvas').dataset.shape].join('|'))
      new MutationObserver(rec).observe(document.getElementById('response'),{childList:true,characterData:true,subtree:true})
      new MutationObserver(()=>{if(document.body.dataset.mock==='done')done([...new Set(out)])}).observe(document.body,{attributes:true})
      document.querySelector('#content').querySelectorAll('button').forEach(b=>{if(b.textContent==='Play mock events')b.click()})
    }))
    seen.push(lines)
    await p.reload();await p.waitForSelector('body[data-ready="true"]')
    assert.equal(await p.textContent('#face'),'Orrin','Name persists across sessions')
  }
  assert.ok(seen[0].length>=13)
  assert.ok(seen[0].every(l=>l.startsWith('Orrin|')))
  assert.deepEqual(seen[1],seen[0]);assert.deepEqual(seen[2],seen[0])
})

// ---- Gate 2 fixes (review phase1-gate1-antigravity.md). Each fails on the old code.
const menuSizes=[{width:1180,height:820},phone]
const looks={normal:{motion:'auto',contrast:false,size:1},reduce:{motion:'reduce',contrast:false,size:1},contrast:{motion:'auto',contrast:true,size:1}}
for(const viewport of menuSizes)for(const [name,access] of Object.entries(looks)){
  test('B-1: menu labels sit in a cleared band, in their own colour, with glyph focus ('+viewport.width+' px, '+name+')',async t=>{
    const p=await open(t,{viewport,motion:access.motion==='reduce'?'reduce':'no-preference',storage:{access}})
    await p.waitForFunction(()=>genieStats.glyphPage!=='measuring',null,{timeout:23000})
    await p.keyboard.press('F2')
    await p.waitForFunction(()=>genieStats.shape==='constellation'&&genieStats.lastDrawPhase===1&&genieStats.labels?.length===4)
    await p.evaluate(()=>new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r))))
    const s=await p.evaluate(()=>genieStats)
    // Focus is drawn as glyph brackets by the blob; the DOM button draws no box.
    assert.deepEqual(s.labels.filter(l=>l.focus).map(l=>l.key),['settings'])
    const box=await p.locator('#buds button:focus').evaluate(b=>{const c=getComputedStyle(b);return [c.outlineStyle,c.backgroundColor,c.color]})
    assert.deepEqual(box,['none','rgba(0, 0, 0, 0)','rgba(0, 0, 0, 0)'])
    if(access.contrast)assert.equal(s.labelColour,'#ffff00')
    const px=await p.evaluate(({labels,cw,ch,labelColour})=>{
      const c=document.querySelector('canvas'),d=c.getContext('2d').getImageData(0,0,c.width,c.height).data
      const at=(x,y)=>{const i=4*(y*c.width+x);return [d[i],d[i+1],d[i+2]]}
      const want=[1,3,5].map(i=>parseInt(labelColour.slice(i,i+2),16))
      const lum=v=>{const [r,g,b]=v.map(x=>{x/=255;return x<=.03928?x/12.92:((x+.055)/1.055)**2.4});return .2126*r+.7152*g+.0722*b}
      return labels.map(L=>{
        const x0=(L.col-1)*cw,x1=(L.col+L.width+1)*cw,y0=(L.row-1)*ch,y1=(L.row+L.scale+1)*ch
        let ring=0,ringMax=0,bgLum=0,n=0,ink=0
        for(let y=y0;y<y1;y++)for(let x=x0;x<x1;x++){
          const inner=x>=L.col*cw&&x<(L.col+L.width)*cw&&y>=L.row*ch&&y<(L.row+L.scale)*ch
          const v=at(x,y)
          if(inner){if(v.every((u,i)=>Math.abs(u-want[i])<48))ink++;continue}
          ring++;ringMax=Math.max(ringMax,v[0]+v[1]+v[2]);bgLum+=lum(v);n++
        }
        const k=(lum(want)+.05)/(bgLum/n+.05)
        return {key:L.key,ring,ringMax,ink,contrast:k}
      })
    },s)
    for(const r of px){
      assert.ok(r.ringMax<=130,r.key+': glyph ink in the cleared band ('+r.ringMax+')')
      assert.ok(r.ink>20,r.key+': label drawn in its colour ('+r.ink+' px)')
      assert.ok(r.contrast>=7,r.key+': label to band contrast '+r.contrast.toFixed(2))
    }
    // The cell buffer: every cell beside a label, and the rows above and below, is empty.
    await submit(p,'text')
    const lines=(await p.textContent('#plainArt')).split('\n')
    const blank=(r,c)=>(lines[r]?.[c]??' ')===' '
    for(const L of s.labels){
      const word=L.key.toUpperCase()
      assert.equal(lines[L.row].slice(L.col,L.col+word.length),word,word+' in the buffer')
      assert.ok(blank(L.row,L.col-1)&&blank(L.row,L.col+word.length),word+': empty cell left and right')
      for(let c=L.col-1;c<=L.col+L.width;c++)assert.ok(blank(L.row-1,c)&&blank(L.row+L.scale,c),word+': clear rows above and below')
    }
  })
}

test('PA-SF1: at 390 px only the focused label clears room for brackets; the others keep the lobe edge',async t=>{
  const p=await open(t,{viewport:phone})
  await p.waitForFunction(()=>genieStats.glyphPage!=='measuring',null,{timeout:23000})
  await p.keyboard.press('F2')
  await p.waitForFunction(()=>genieStats.shape==='constellation'&&genieStats.lastDrawPhase===1&&genieStats.labels?.length===4)
  const s=await p.evaluate(()=>genieStats)
  for(const L of s.labels){
    const want=L.focus?L.width+2*(L.gap+L.scale+1):L.width+2
    assert.equal(L.band[1]-L.band[0]+1,Math.min(want,s.cols),L.key+' band')
  }
  assert.ok(s.labels.some(L=>!L.focus&&L.key==='messages'))
})

test('SF-2: typing "constructor" reaches the word engine',async t=>{
  const p=await open(t,{motion:'reduce'})
  await submit(p,'constructor')
  // Reduced motion lands the flight at once; the word engine then hands back the text.
  assert.equal(await p.textContent('#response'),'constructor')
})

test('SF-3: a queued event changes the captions only when its shape starts; a replaced one never shows',async t=>{
  const p=await open(t)
  await command(p,'?')
  await settled(p)
  await p.evaluate(()=>{
    window.captionLog=[]
    new MutationObserver(()=>captionLog.push([document.getElementById('response').textContent,document.querySelector('canvas').dataset.shape]))
      .observe(document.getElementById('response'),{childList:true,characterData:true,subtree:true})
  })
  await p.getByLabel('Recording',{exact:true}).selectOption('queue-burst')
  await click(p,'Play mock events')
  await p.waitForFunction(()=>genieStats.shape==='timeline'&&captionLog.length>=2)
  const log=await p.evaluate(()=>captionLog)
  assert.ok(!log.some(([r])=>/Replaced in the queue/.test(r)),'replaced text never shown: '+JSON.stringify(log))
  for(const [r,shape] of log)if(/Queued/.test(r))assert.equal(shape,'timeline','queued caption arrives with its shape')
})

test('SF-4: stopping a recording while asleep does not wedge typed commands',async t=>{
  const p=await open(t,{motion:'reduce'})
  await command(p,'?')
  await p.getByLabel('Recording',{exact:true}).selectOption('sleep-rules')
  await click(p,'Play mock events')
  await p.waitForFunction(()=>genieStats.state==='sleeping')
  await click(p,'Stop mock events')
  await submit(p,'explain')
  await p.waitForFunction(()=>genieStats.shape==='node-graph')
  assert.notEqual(await p.evaluate(()=>genieStats.state),'sleeping')
})

test('SF-6 (BLOB-12): low confidence visibly removes edge cells at a fixed clock',async t=>{
  const p=await open(t,{motion:'reduce',query:'?clock=1234'})
  await p.waitForFunction(()=>genieStats.glyphPage!=='measuring',null,{timeout:23000})
  await command(p,'?')
  await p.getByLabel('Recording',{exact:true}).selectOption('low-confidence')
  await click(p,'Play mock events')
  const art=async()=>{await submit(p,'text');return p.textContent('#plainArt')}
  await p.waitForFunction(()=>genieStats.shape==='ring'&&genieStats.fray>0&&genieStats.lastDrawPhase===1)
  await p.evaluate(()=>new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r))))
  const low=await art()
  await p.waitForFunction(()=>genieStats.shape==='ring'&&genieStats.fray===0&&genieStats.lastDrawPhase===1)
  await p.evaluate(()=>new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r))))
  const high=await art()
  const ink=s=>s.replace(/\s/gu,'').length
  assert.ok(ink(low)<ink(high)*.97,'fray removes cells: '+ink(low)+' vs '+ink(high))
})

test('B1: the 2D Genie draws finite ASCII emoticon glyphs and visible bright pixels inside its visor',async t=>{
  const p=await open(t,{query:'?clock=1234'})
  await p.waitForFunction(()=>genieStats.glyphPage!=='measuring',null,{timeout:23000})
  await settled(p)
  const probe=await p.evaluate(async()=>{
    const calls=[]
    const orig=CanvasRenderingContext2D.prototype.fillText
    CanvasRenderingContext2D.prototype.fillText=function(text,x,y,...rest){
      calls.push({text:String(text),x,y,finite:Number.isFinite(x)&&Number.isFinite(y)})
      return orig.call(this,text,x,y,...rest)
    }
    // Wake one frame so the hooked fillText records the live face draw.
    document.getElementById('heart').dispatchEvent(new PointerEvent('pointerdown',{bubbles:true,clientX:10,clientY:10}))
    document.getElementById('heart').dispatchEvent(new PointerEvent('pointerup',{bubbles:true,clientX:10,clientY:10}))
    await new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)))
    CanvasRenderingContext2D.prototype.fillText=orig
    const c=document.querySelector('#stage canvas')
    const ctx=c.getContext('2d')
    // Sample a box around the drawn face coordinates to verify bright pixels actually hit the canvas.
    const faceCalls=calls.filter(k=>k.finite&&/^[:;B^)(pDoO_\-\/\\|]+$/.test(k.text))
    let maxLuma=0
    for(const fc of faceCalls){
      const sx=Math.max(0,Math.floor(fc.x-12)),sy=Math.max(0,Math.floor(fc.y-12))
      const data=ctx.getImageData(sx,sy,24,24).data
      for(let i=0;i<data.length;i+=4){
        const l=data[i]*.3+data[i+1]*.6+data[i+2]*.1
        if(l>maxLuma)maxLuma=l
      }
    }
    return {face:genieStats.face,total:calls.length,bad:calls.filter(k=>!k.finite).length,drawn:faceCalls.map(k=>k.text).join(''),maxLuma}
  })
  assert.equal(probe.bad,0,'no NaN fillText coordinates')
  assert.ok(probe.drawn.includes(':')&&probe.drawn.includes(')'),'expected :) face drawn, got: '+JSON.stringify(probe))
  assert.ok(probe.maxLuma>180,'expected bright rendered visor pixels (>180), got '+probe.maxLuma)
})

test('a shape somebody asks for outlives the idle act that was showing the same one',{timeout:90000},async t=>{
  const p=await open(t),shape=()=>p.evaluate(()=>genieStats.shape)
  await p.waitForFunction(()=>genieStats.shape==='genie-yawn',null,{timeout:60000})      // the first idle act, after 45 s alone
  await command(p,'yawn')
  await p.waitForTimeout(8500)                                                     // the act itself would have ended by now
  assert.equal(await shape(),'genie-yawn')
})
