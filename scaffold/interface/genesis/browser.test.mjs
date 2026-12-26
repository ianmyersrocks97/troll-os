// Run after build.mjs with node --test browser.test.mjs. No server or persistent profile.
import {after, before, test} from 'node:test'
import assert from 'node:assert/strict'
import {readFileSync} from 'node:fs'
import {createHash} from 'node:crypto'
import {cityRequire} from '../grid05a/build.mjs'

import {SECTIONS} from './genie/pages.mjs'
const html=new URL('HexGenieOS.html',import.meta.url)
const notes=JSON.parse(readFileSync(new URL('../../../receipts/g1-notes-view.json',import.meta.url)))
const sha=()=>createHash('sha256').update(readFileSync(html)).digest('hex')
const built=sha()
const desktop={width:1180,height:800}
const phone={width:390,height:844}
let browser
before(async()=>{
  console.log('Offline HexGenieOS.html sha256',built)
  browser=await cityRequire('playwright').chromium.launch({channel:'chrome',args:[
    '--disable-gpu','--disable-background-networking','--disable-extensions'
  ]})
})
after(async()=>{
  await browser?.close()
  assert.equal(sha(),built,'The HTML changed during the suite. Rerun against one build.')
})

const frames=p=>p.evaluate(()=>new Promise(done=>requestAnimationFrame(()=>requestAnimationFrame(()=>done(true)))))
async function ready(p){
  await p.waitForSelector('body[data-ready="true"]')
  await p.evaluate(()=>document.fonts.ready)
  await frames(p)
  assert.equal(p.url(),html.href)
  assert.equal(await p.evaluate(()=>navigator.onLine),false)
}
async function reload(p){await p.reload();await ready(p)}
function desk(name,run,viewport=desktop,reducedMotion='reduce'){
  test(name,async t=>{
    const p=await browser.newPage({offline:true,serviceWorkers:'block',viewport,reducedMotion,
      hasTouch:viewport.width<600,isMobile:viewport.width<600,acceptDownloads:true})
    const errors=[]
    t.after(async()=>{
      await p.context().close()
      assert.deepEqual(errors,[],'No page errors or outbound requests')
    })
    p.setDefaultTimeout(5500)
    p.on('pageerror',e=>errors.push(e.message))
    p.on('console',m=>{if(m.type()==='error')errors.push(m.text().slice(0,180))})
    p.on('websocket',()=>errors.push('Unexpected WebSocket'))
    p.on('popup',()=>errors.push('Unexpected popup'))
    await p.context().route('**/*',r=>{
      const url=r.request().url()
      if(url===html.href||/^(blob:|data:)/.test(url))return r.continue()
      errors.push('Unexpected request '+new URL(url).protocol)
      return r.abort()
    })
    await p.goto(html.href)
    await ready(p)
    await run(p)
  })
}
const button=(p,name)=>p.getByRole('button',{name,exact:true})
const field=(p,name)=>p.getByLabel(name,{exact:true})
const click=(p,label)=>button(p,label).click()
const select=(p,label,value)=>field(p,label).selectOption(value)
// The Genie's ring: a section, then the page in it.
const bud=(p,key)=>p.locator('#do-'+section[key])
const pick=async(p,key,how='click')=>{await bud(p,key)[how]();await p.locator('#do-page-'+key)[how]()}
const section=Object.fromEntries(SECTIONS.flatMap(s=>Object.keys(s.pages).map(k=>[k,s.id])))
const ringOpen=async(p,on=true)=>assert.equal(await p.locator('#genie-ring').isVisible(),on)
async function command(p,s){
  await p.fill('#command',s)
  await p.press('#command','Enter')
}
async function shape(p,id){
  await frames(p)
  const stats=await p.evaluate(()=>window.genieStats)
  assert.equal(stats.shape,id)
  assert.equal(await p.getAttribute('#stage canvas','data-shape'),id)
  assert.ok(stats.draws>0&&stats.cols>0&&stats.cols<=360&&stats.rows>0&&stats.cols*stats.rows<=36000)
  assert.ok(await p.locator('#stage canvas').evaluate(canvas=>{
    const {width:w,height:h}=canvas
    const pixels=new Uint32Array(canvas.getContext('2d').getImageData(0,0,w,h).data.buffer)
    return pixels.some(v=>v!==pixels[0])
  }),'Canvas must contain visible glyphs for '+id)
}
async function fits(p){
  const {width,scroll,overflow}=await p.evaluate(()=>({
    width:innerWidth,scroll:Math.max(document.body.scrollWidth,document.documentElement.scrollWidth),
    overflow:[...document.querySelectorAll('button,input,select,textarea,pre')].filter(node=>{
      const r=node.getBoundingClientRect()
      return r.width>0&&(r.left<-1||r.right>innerWidth+1)
    }).map(node=>node.id||node.getAttribute('aria-label')||node.textContent.slice(0,40))
  }))
  assert.equal(width,p.viewportSize().width,'Use the actual device-width viewport')
  assert.ok(scroll<=width,'Content '+scroll+' exceeds viewport '+width)
  assert.deepEqual(overflow,[],'Controls fit within the viewport')
}
async function upload(p,label,value,filename='test.json'){
  const [chooser]=await Promise.all([p.waitForEvent('filechooser'),click(p,label)])
  await chooser.setFiles({name:filename,mimeType:filename.endsWith('.json')?'application/json':'text/plain',
    buffer:Buffer.from(typeof value==='string'?value:JSON.stringify(value))})
}
async function download(p,label,filename){
  const [file]=await Promise.all([p.waitForEvent('download'),click(p,label)])
  assert.equal(file.suggestedFilename(),filename)
  const chunks=[]
  for await(const chunk of await file.createReadStream())chunks.push(chunk)
  await file.delete()
  return Buffer.concat(chunks).toString('utf8')
}
const notice=(p,s)=>p.locator('#notice').filter({hasText:s}).waitFor()
const places={settings:'ArrowUp',messages:'ArrowLeft',phone:'ArrowRight',clock:'ArrowDown'}

desk('One WebView tap opens once, standalone clicks and keyboard still toggle',async p=>{
  const heart=p.locator('#heart')
  await heart.evaluate(el=>{
    // Substitute the accessibility click seen on API 35 for the compatibility mouse click.
    el.addEventListener('click',e=>{
      if(!e.isTrusted)return
      e.stopImmediatePropagation()
      el.click()
    },{capture:true,once:true})
  })
  await heart.tap()
  assert.equal(await heart.getAttribute('aria-expanded'),'true')
  assert.equal(await bud(p,'messages').isVisible(),true)
  await p.waitForTimeout(700)
  await heart.evaluate(el=>el.click())
  assert.equal(await heart.getAttribute('aria-expanded'),'false')
  await heart.tap()
  assert.equal(await heart.getAttribute('aria-expanded'),'true')
  await heart.press('Enter')
  assert.equal(await heart.getAttribute('aria-expanded'),'false')
},phone)

desk('The bundled glyph page finishes, with all 928 measured glyphs available',async p=>{
  await p.waitForFunction(()=>window.genieStats.glyphPage!=='measuring',null,{timeout:23000})
  const stats=await p.evaluate(()=>window.genieStats)
  assert.equal(stats.glyphPage,'ready')
  assert.equal(stats.extended,928)
  await command(p,'Αθήνα Буквы Δ字')
  await frames(p)
  assert.equal(await p.evaluate(()=>window.genieStats.extended),928)
})

desk('Keyboard menu, focus, typing on and four places',async p=>{
  await shape(p,'breathe')
  for(const key of Object.keys(places)){
    await p.keyboard.press('F2')
    await ringOpen(p)
    for(const id of ['do-'+section[key],'do-page-'+key]){
      // That the arrows reach every item is tested without a browser: client/test/genie.test.js.
      const was=await p.evaluate(()=>document.activeElement.id)
      await p.keyboard.press('ArrowDown')
      assert.notEqual(await p.evaluate(()=>document.activeElement.id),was)
      await p.focus('#'+id)
      await p.keyboard.press('Enter')
    }
    assert.equal((await p.textContent('#title')).toLowerCase(),key)
    assert.equal(await p.evaluate(()=>document.activeElement.id),'title')
    await p.keyboard.press('Escape')
    assert.equal(await p.evaluate(()=>document.activeElement.id),'heart')
    assert.ok(await p.isHidden('#surface'))
  }
  await p.press('#heart','Enter')
  await ringOpen(p)
  await p.keyboard.type('phone')
  assert.equal(await p.inputValue('#command'),'phone')
  await ringOpen(p,false)
  await p.press('#command','Enter')
  assert.match(await p.textContent('#content'),/Calls are unavailable/)
  for(const key of '12*0#')await click(p,key)
  assert.equal(await p.textContent('#digits'),'12*0#')
  await click(p,'Backspace')
  assert.equal(await p.textContent('#digits'),'12*0')
  await click(p,'Clear')
  assert.equal(await p.textContent('#digits'),'')
  await p.click('#close')
  assert.equal(await p.getAttribute('#heart','aria-expanded'),'false')
  await p.keyboard.press('F2')
  await p.keyboard.press('Escape')
  await ringOpen(p,false)
  assert.equal(await p.evaluate(()=>document.activeElement.id),'genie')
  await p.keyboard.type('clock')
  assert.equal(await p.inputValue('#command'),'clock')
  await p.keyboard.press('Enter')
  assert.equal(await p.textContent('#title'),'Clock')
  await p.keyboard.press('F2')
  await pick(p,'messages')
  assert.equal(await p.inputValue('#command'),'')
})

for(const viewport of [phone,{width:320,height:568},{width:240,height:240}]){
  desk('Touch menu and layout at '+viewport.width+' × '+viewport.height,async p=>{
    await fits(p)
    for(const key of Object.keys(places)){
      await p.tap('#heart')
      assert.equal(await p.getAttribute('#heart','aria-expanded'),'true')
      await fits(p)
      const target=bud(p,key)
      const box=await target.boundingBox()
      assert.ok(box.height>=44&&box.width>=44)
      await target.tap()
      const page=p.locator('#do-page-'+key),size=await page.boundingBox()
      assert.ok(size.height>=44&&size.width>=44)
      await page.tap()
      assert.equal((await p.textContent('#title')).toLowerCase(),key)
      await fits(p)
      if(key==='clock'){
        if(viewport.width===240){
          for(const selector of ['.timepiece','#localTime','#watch','#close']){
            const rect=await p.locator(selector).boundingBox()
            assert.ok(rect.y>=0&&rect.y+rect.height<=viewport.height+.01,'Watch fits '+selector)
          }
        }
        assert.equal((await p.textContent('#watch')).split('\n').length,5)
        assert.match(await p.textContent('#clock'),/^\d\d:\d\d$/)
      }
      await p.tap('#close')
    }
    for(const key of ['work','forge','map','packs']){
      await command(p,key)
      assert.ok(await p.isVisible('#surface'))
      await fits(p)
      if(key==='work'){
        await p.focus('#draft')
        const was=await p.evaluate(()=>window.scrollY)
        await p.keyboard.press('F2')
        const box=await p.locator('#genie-ring button:focus').boundingBox()
        assert.ok(box.y>=0&&box.y+box.height<=viewport.height,'Focused place visible after scrolling Work')
        await p.keyboard.press('Escape')
        assert.equal(await p.evaluate(()=>window.scrollY),was,'the ring comes and goes, the page stays where it was')
      }
    }
  },viewport)
}

desk('Two-finger stretch releases cleanly, without firing a menu tap',async p=>{
  const box=await p.locator('#heart').boundingBox()
  const x=box.x+box.width/2,y=box.y+box.height/2
  // Chromium provides real simultaneous contacts. Playwright's touchscreen.tap is single-point.
  const session=await p.context().newCDPSession(p)
  const touch=(type,gap)=>session.send('Input.dispatchTouchEvent',{
    type,touchPoints:gap?[-1,1].map((sign,i)=>({x:x+sign*gap,y,id:i+1})):[]
  })
  await touch('touchStart',15)
  await touch('touchMove',55)
  await touch('touchMove',78)
  await touch('touchEnd',0)
  await session.detach()
  await shape(p,'breathe')
  assert.ok(await bud(p,'settings').isHidden())
  await p.tap('#heart')
  await ringOpen(p)
},phone,'no-preference')

desk('Pointer drag, hold, interrupt, real-time motion and Unicode reassembly',async p=>{
  const draws=await p.evaluate(()=>genieStats.draws)
  await p.waitForFunction(n=>genieStats.draws>=n+3,draws)
  const box=await p.locator('#heart').boundingBox()
  const x=box.x+box.width/2,y=box.y+box.height/2
  await p.mouse.move(x,y)
  await p.mouse.down()
  await p.mouse.move(x+80,y+20,{steps:6})
  await p.mouse.up()
  assert.ok(await bud(p,'messages').isHidden())
  await p.mouse.move(x,y)
  await p.mouse.down()
  await bud(p,'messages').waitFor()
  await p.mouse.up()
  await pick(p,'messages')
  await shape(p,'laugh-ripple')
  await p.keyboard.press('Escape')
  await command(p,'interrupt this flight')
  await shape(p,'star-whorl')
  await p.click('#heart')
  await shape(p,'perk')
  const text='José e\u0301 👩🏾‍🚀 研究 · 星'
  await command(p,text)
  await shape(p,'star-whorl')
  const cols=await p.evaluate(()=>genieStats.cols)
  await p.setViewportSize(phone)
  await p.waitForFunction(n=>genieStats.cols!==n,cols)
  await fits(p)
  await p.setViewportSize({width:844,height:390})
  await shape(p,'star-whorl')
  await p.waitForFunction(()=>genieStats.shape==='breathe')
  assert.equal(await p.textContent('#response'),text)
},desktop,'no-preference')

desk('Reduced motion stands still, keeps text intact and draws each illustration',async p=>{
  await frames(p)
  const draws=await p.evaluate(()=>genieStats.draws)
  await frames(p)
  assert.equal(await p.evaluate(()=>genieStats.draws),draws)
  await command(p,'')
  await shape(p,'shrug')
  for(const [key,id] of Object.entries({game:'mini-playfield',code:'mini-window',compare:'split-compare',
    history:'timeline',explain:'node-graph',settings:'compass',setup:'path',sleep:'sleep'})){
    await command(p,key)
    await shape(p,id)
  }
  await click(p,'Wake')
  await shape(p,'awake')
  assert.match(await p.textContent('#content'),/No verified overnight results/)
  const s='Firebird ꙮ 🌌 <b>test</b>'
  await command(p,s)
  await shape(p,'breathe')
  assert.equal(await p.textContent('#response'),s)
  assert.equal(await p.locator('#response b').count(),0)
})

desk('Text view exports its exact snapshot, even after the Genie changes shape',async p=>{
  await command(p,'game')
  await shape(p,'mini-playfield')
  await command(p,'text')
  const shown=await p.textContent('#plainArt')
  assert.ok(shown.trim().length>10)
  await frames(p)
  assert.equal(await download(p,'Export text','genie.txt'),shown)
})

desk('Forge built-in and custom shapes, then rejection with the failure shape',async p=>{
  await command(p,'forge')
  await click(p,'Firebird')
  await shape(p,'firebird')
  await upload(p,'Load shape',{id:'test-v',points:[[-.25,-.5],[0,0],[.25,-.5]]})
  await p.waitForFunction(()=>genieStats.shape==='test-v')
  await shape(p,'test-v')
  await upload(p,'Load shape',{id:'bad',points:[[2,0]]})
  await notice(p,'two coordinates between -1 and 1')
  await shape(p,'broken')
})

desk('Reading settings and local message persist through reload',async p=>{
  await command(p,'settings')
  await select(p,'Motion','reduce')
  await field(p,'High contrast').check()
  await select(p,'Text size','1.3')
  await fits(p)
  const memo='A local note · おはよう'
  await command(p,'messages')
  assert.match(await p.textContent('#content'),/Nothing is sent/)
  await field(p,'Local message').fill(memo)
  await click(p,'Save draft')
  await notice(p,'Draft saved on this device')
  await reload(p)
  assert.equal(await p.getAttribute('html','data-hg-motion'),'reduce')
  assert.equal(await p.getAttribute('html','data-hg-contrast'),'high')
  await command(p,'settings')
  assert.equal(await field(p,'Motion').inputValue(),'reduce')
  assert.equal(await field(p,'Text size').inputValue(),'1.3')
  assert.ok(await field(p,'High contrast').isChecked())
  await command(p,'messages')
  assert.equal(await field(p,'Local message').inputValue(),memo)
  await command(p,'work')
  await p.fill('#draft','Separate saved copy')
  await click(p,'Save on device')
  await notice(p,'Saved.')
  await command(p,'settings')
  await p.getByText('Local storage and permissions',{exact:true}).click()
  p.once('dialog',dialog=>dialog.accept())
  await click(p,'Forget saved drafts')
  await notice(p,'Saved drafts removed')
  await reload(p)
  await command(p,'work')
  assert.equal(await p.inputValue('#draft'),'')
  await command(p,'messages')
  assert.equal(await field(p,'Local message').inputValue(),'')
  assert.equal(await p.getAttribute('html','data-hg-contrast'),'high')
},phone,'no-preference')

desk('Work loads both verified samples and preserves the cited source under edits',async p=>{
  assert.deepEqual(notes.pairs.map(x=>x.id),['harbor','orchard'])
  await command(p,'work')
  for(const pair of notes.pairs){
    await select(p,'Sample',pair.id)
    for(const result of ['compare','checklist']){
      await select(p,'Result',result)
      const {markdown,artifact}=pair[result]
      await click(p,'Load sample')
      assert.equal(await p.inputValue('#draft'),markdown)
      const source=p.locator('details').filter({hasText:'Read verified source and citations'})
      await source.locator('summary').click()
      assert.ok((await source.textContent()).includes(artifact))
      assert.match(await source.textContent(),/No model calls/)
      await p.fill('#draft',markdown+'A draft edit')
      assert.equal(await source.locator('pre').textContent(),markdown)
      assert.match(await p.textContent('#preview'),/A draft edit/)
      await click(p,'Undo')
      assert.equal(await p.inputValue('#draft'),markdown)
      await fits(p)
    }
  }
},phone)

desk('Work checklist, undo, redo, save shortcut, reload and Markdown export',async p=>{
  await command(p,'work')
  const raw='# Today\nWrite notes\nCheck if ready 📌\n- [x] Already done'
  const formatted='# Today\n- [ ] Write notes\n- [ ] Check if ready 📌\n- [x] Already done'
  await p.fill('#draft',raw)
  await click(p,'Make checklist')
  assert.equal(await p.inputValue('#draft'),formatted)
  await click(p,'Undo')
  assert.equal(await p.inputValue('#draft'),raw)
  await click(p,'Redo')
  assert.equal(await p.inputValue('#draft'),formatted)
  await p.press('#draft','Control+z')
  assert.equal(await p.inputValue('#draft'),raw)
  await p.press('#draft','Control+y')
  assert.equal(await p.inputValue('#draft'),formatted)
  await p.press('#draft','Control+s')
  await shape(p,'ring')
  assert.equal(await p.textContent('#meter'),'100%')
  await p.fill('#draft','Transient edit')
  await command(p,'home')
  await command(p,'work')
  assert.equal(await p.inputValue('#draft'),'Transient edit')
  await reload(p)
  await command(p,'work')
  assert.equal(await p.inputValue('#draft'),formatted)
  assert.equal(await download(p,'Export .md','Genie-notes.md'),formatted)
})

desk('Untrusted notes remain inert, overlarge imports leave the draft intact',async p=>{
  await command(p,'work')
  const hostile='# <b>Untrusted</b>\n</textarea><script>document.title="changed"</script>\n<img src="data:," onerror="document.title=0">'
  const title=await p.title()
  await upload(p,'Open text file',hostile,'untrusted.html')
  await notice(p,'You can undo this edit')
  assert.equal(await p.inputValue('#draft'),hostile)
  assert.match(await p.textContent('#preview'),/<script>/)
  assert.equal(await p.locator('#preview :is(b,script,img,iframe,textarea)').count(),0)
  assert.equal(await p.title(),title)
  await upload(p,'Open text file','A'.repeat(32001),'large.txt')
  await notice(p,'File is too large')
  assert.equal(await p.inputValue('#draft'),hostile)
  assert.equal(await download(p,'Export .md','Genie-notes.md'),hostile)
  await click(p,'Undo')
  assert.equal(await p.inputValue('#draft'),'')
})

const look=p=>Promise.all(['Material','Mood','Glyphs'].map(name=>field(p,name).inputValue()))
desk('Forge previews, undo, stock, export, restore, validation and reload',async p=>{
  await command(p,'forge')
  const stock=['jelly','violet','mixed']
  assert.deepEqual(await look(p),stock)
  for(const [label,values] of Object.entries({
    Material:['water','paper','cloth','fire','jelly','crystal'],
    Mood:['city','neighborhood','space','violet','greek'],Glyphs:['letters','mixed','symbols']
  })){
    for(const value of values){
      const before=await p.evaluate(()=>genieStats.draws)
      await select(p,label,value)
      assert.equal(await field(p,label).inputValue(),value)
      await p.waitForFunction(n=>genieStats.draws>n,before)
      if(label==='Mood')assert.equal(await p.getAttribute('html','data-mood'),value)
    }
  }
  const saved=['crystal','greek','symbols']
  const exported=await download(p,'Export look','HexGenie-look.json')
  const config=JSON.parse(exported)
  assert.deepEqual([config.material,config.mood,config.ramp],saved)
  await click(p,'Undo look')
  assert.deepEqual(await look(p),['crystal','greek','mixed'])
  await click(p,'Reset to stock')
  assert.deepEqual(await look(p),stock)
  await upload(p,'Import look',exported)
  await notice(p,'Look restored')
  assert.deepEqual(await look(p),saved)
  await upload(p,'Import look',{...config,unexpected:true})
  await notice(p,'Look has the wrong fields')
  await reload(p)
  await command(p,'forge')
  assert.deepEqual(await look(p),saved)
})

desk('Packs honor selection limits and restore only unchanged appearance settings',async p=>{
  await command(p,'forge')
  await select(p,'Mood','city')
  await select(p,'Material','paper')
  await click(p,'Packs')
  await click(p,'Open local pack')
  await click(p,'Keep selected')
  await notice(p,'Choose one or two items')
  for(const item of ['Space colors','Crystal touch','Letters only'])await field(p,item).check()
  await click(p,'Keep selected')
  assert.equal(await p.locator('#content input:checked').count(),3)
  await field(p,'Letters only').uncheck()
  await click(p,'Keep selected')
  assert.equal(await button(p,'Remove').count(),2)
  await reload(p)
  await command(p,'forge')
  assert.deepEqual(await look(p),['crystal','space','mixed'])
  await select(p,'Material','cloth')
  await click(p,'Packs')
  await button(p,'Remove').first().click()
  await click(p,'Yes, remove item')
  await click(p,'Remove')
  await click(p,'Yes, remove item')   // last item: the pack goes too
  assert.match(await p.textContent('#content'),/Shelf empty/)
  await click(p,'Create local pack')
  assert.ok(await button(p,'Open local pack').isVisible())
  await reload(p)
  await command(p,'forge')
  assert.deepEqual(await look(p),['cloth','city','mixed'])
},phone)

desk('First steps resume, world names persist and an untrusted name is rejected',async p=>{
  await command(p,'setup')
  await click(p,'Next')
  await field(p,'Call me').fill('Nova')
  await field(p,'Call me').press('Tab')
  await click(p,'Next')
  await click(p,'Resume later')
  await reload(p)
  assert.equal(await p.textContent('#face'),'Nova')
  await command(p,'setup')
  assert.match(await p.textContent('#content'),/3 \/ 5/)
  await click(p,'Previous')
  assert.equal(await field(p,'Call me').inputValue(),'Nova')
  await click(p,'Next')
  await click(p,'Next')
  await select(p,'Choose a world','roman')
  await click(p,'Next')
  await click(p,'Open Work')
  assert.ok(await p.isVisible('#draft'))
  await command(p,'map')
  assert.equal(await field(p,'World').inputValue(),'roman')
  for(const [name,value] of [['Place name','Sky Tower'],['Display name','Ada']]){
    await field(p,name).fill(value)
    await field(p,name).press('Tab')
  }
  await field(p,'Display name').fill('<b>bad</b>')
  await field(p,'Display name').press('Tab')
  assert.equal(await field(p,'Display name').inputValue(),'Ada')
  await reload(p)
  await command(p,'map')
  assert.equal(await field(p,'Place name').inputValue(),'Sky Tower')
  assert.equal(await field(p,'Display name').inputValue(),'Ada')
})
