// Run on the built standalone file. Set HG_WORK_HTML to test a separate local build.
import {after,before,test} from 'node:test'
import assert from 'node:assert/strict'
import {pathToFileURL,fileURLToPath} from 'node:url'
import {cityRequire} from '../grid05a/build.mjs'
import {demo} from './work-model.mjs'
import {course} from './work-game.mjs'

const html=process.env.HG_WORK_HTML?pathToFileURL(process.env.HG_WORK_HTML):new URL('HexGenieOS.html',import.meta.url)
let browser
before(async()=>{
  browser=await cityRequire('playwright').chromium.launch({channel:'chrome',
    args:['--disable-gpu','--disable-background-networking','--disable-extensions']})
})
after(()=>browser?.close())

const action=(p,name)=>p.getByRole('button',{name,exact:true}).click()
const type=async(p,selector,text)=>{await p.fill(selector,text);await p.press(selector,'Enter')}
const ask=(p,text)=>type(p,'#workAsk',text)
const draft=p=>p.inputValue('#draft')
const marks=p=>p.locator('#workFlare mark').allTextContents()

function offline(name,run,width=1180,motion='reduce',android=false){
  test(name,async t=>{
    const target=android?new URL('https://hexgenie.invalid/'):html
    const p=await browser.newPage({offline:true,serviceWorkers:'block',reducedMotion:motion,
      viewport:{width,height:840},isMobile:width<600,hasTouch:width<600})
    const incidents=[]
    t.after(async()=>{
      assert.equal(p.url(),target.href)
      await p.context().close()
      assert.deepEqual(incidents,[])
    })
    p.setDefaultTimeout(5000)
    for(const event of ['dialog','pageerror','popup','websocket'])p.on(event,e=>{
      incidents.push(event+' '+(e.message||''))
      if(event==='dialog')e.dismiss()
    })
    p.on('console',m=>{if(m.type()==='error')incidents.push(m.text().slice(0,150))})
    await p.context().route('**/*',r=>{
      const url=r.request().url()
      // Emulate DeskActivity's reserved base URL by fulfilling the HTML from
      // the same local file in an offline context. No Android device or server.
      if(url===target.href)return android?r.fulfill({path:fileURLToPath(html),contentType:'text/html'}):r.continue()
      if(/^(data|blob):/.test(url))return r.continue()
      incidents.push('Unexpected network request')
      return r.abort()
    })
    await p.goto(target.href)
    await p.waitForSelector('body[data-ready="true"]')
    await p.evaluate(()=>document.fonts.ready)
    assert.equal(await p.evaluate(()=>navigator.onLine),false)
    await type(p,'#command','work')
    await run(p)
  })
}

offline('A typed instruction edits the hand-written copy, marks the exact characters and reports each step',async p=>{
  const initial='# Today\nWrite a draft\nSend it\n- [x] Check dates'
  await p.fill('#draft',initial)
  await ask(p,'checklist')
  assert.deepEqual(await marks(p),['- [ ] ','- [ ] '])
  assert.equal(await p.locator('#workRoute .done').count(),4)
  assert.match(await p.textContent('#workRoute'),/1\/3 tasks checked/)
  assert.match(await p.textContent('#workTranscript'),/Added 2 checkboxes/)
  const list=await draft(p)
  await ask(p,'replace draft -> drain')
  assert.deepEqual(await marks(p),['in'])
  assert.equal(await draft(p),list.replace('draft','drain'))
  assert.equal(await p.locator('.workFlight').count(),0)
  assert.equal(await p.locator('#workFlare').getAttribute('aria-hidden'),'true')
  await p.locator('#workFlare mark').waitFor({state:'detached'})
  await ask(p,'undo')
  assert.equal(await draft(p),list)
  await action(p,'Undo')
  assert.equal(await draft(p),initial)
  await ask(p,'redo')
  assert.equal(await draft(p),list)
  await action(p,'Check draft')
  assert.equal(await draft(p),list)
  await action(p,'Redo')
  assert.equal(await draft(p),list.replace('draft','drain'))
  await ask(p,'replace nowhere -> something')
  assert.equal(await p.textContent('#routeLabel'),'Last request · 1/4')
  assert.equal(await p.locator('#workRoute .failed').count(),1)
  assert.match(await p.textContent('#workRoute'),/Skipped/)
  assert.equal(await draft(p),list.replace('draft','drain'))
})

offline('Cited tasks assembled from both fixtures can be checked, reopened and undone',async p=>{
  for(const sample of ['harbor','orchard']){
    await p.getByLabel('Sample',{exact:true}).selectOption(sample)
    await action(p,'Build brief')
    const original=await draft(p)
    assert.ok(original.includes(sample+'-v2.txt L2')&&original.includes(sample+'-v1.txt L7'))
    assert.equal(await p.locator('#preview input[type=checkbox]').count(),2)
    await p.locator('#preview input[type=checkbox]').first().check()
    assert.equal(await draft(p),original.replace('[ ]','[x]'))
    assert.deepEqual(await marks(p),['x'])
    await action(p,'Undo')
    assert.equal(await draft(p),original)
    await action(p,'Redo')
    await p.locator('#preview input[type=checkbox]').first().uncheck()
    assert.equal(await draft(p),original)
    await action(p,'Load sample')
    assert.match(await draft(p),/Synthetic fixture/)
  }
},390)

offline('An editable ticket accepts literal labels, rejects invalid fields and keeps Notes separate',async p=>{
  await p.fill('#draft','My notes')
  await action(p,'App code')
  assert.equal(await draft(p),demo)
  assert.equal(await p.locator('#workSyntax .workKey').count(),5)
  assert.equal(await p.locator('#workSyntax .workLn').count(),7)
  const hostile='<img src=x onerror=alert(1)>'
  await ask(p,'replace Night ferry -> '+hostile)
  assert.equal(await p.textContent('#preview strong'),hostile)
  await p.fill('#ticketName','<script>alert(1)</script>')
  await action(p,'Make a ticket')
  assert.match(await p.textContent('#preview output'),/<script>alert\(1\)<\/script>/)
  assert.equal(await p.locator('#workDesk :is(img,script,iframe,video,a,svg,style)').count(),0)
  const clean=await draft(p)
  await ask(p,'replace gold -> lime')
  assert.equal(await draft(p),clean)
  assert.equal(await p.textContent('#routeLabel'),'Last request · 2/4')
  assert.match(await p.textContent('#notice'),/gold, cyan or violet/)
  await p.fill('#draft',clean.slice(0,-1))
  assert.equal(await p.locator('#preview form').count(),0)
  assert.match(await p.textContent('#preview'),/Preview paused/)
  await action(p,'Undo')
  assert.equal(await draft(p),clean)
  await action(p,'Notes')
  assert.equal(await draft(p),'My notes')
  await action(p,'App code')
  assert.equal(await draft(p),clean)
  await action(p,'Restore example')
  assert.equal(await draft(p),demo)
  await action(p,'Undo')
  assert.equal(await draft(p),clean)
})

offline('Keyboard gameplay, undo, restart and editing a validated map all use the same preview',async p=>{
  await action(p,'Game level')
  assert.equal(await draft(p),course)
  const field=p.locator('#crossing')
  await field.focus()
  for(const c of 'rrrjrrrrrjrrrrrjrrrrrrrrr')await p.keyboard.press(c==='r'?'ArrowRight':'ArrowUp')
  assert.match(await p.textContent('#preview'),/Crossing complete!/)
  assert.equal(await p.inputValue('#command'),'')
  await action(p,'Undo move')
  assert.doesNotMatch(await p.textContent('#preview'),/Crossing complete!/)
  await action(p,'Right')
  assert.match(await p.textContent('#preview'),/Crossing complete!/)
  await action(p,'Restart')
  assert.match(await p.textContent('#preview output'),/0\/3.*Turn 0/)
  await ask(p,'replace * -> .')
  assert.match(await p.textContent('#preview output'),/0\/2.*Turn 0/)
  await ask(p,'replace @ -> .')
  assert.match(await p.textContent('#notice'),/one @/)
  assert.equal(await draft(p),course.replace('*','.'))
  await action(p,'Undo')
  assert.equal(await draft(p),course)
  await p.fill('#draft','<script>alert(1)</script>')
  assert.equal(await field.count(),0)
  assert.match(await p.textContent('#preview'),/Preview paused/)
  await action(p,'Restore example')
  assert.equal(await draft(p),course)
})

offline('Compact and enlarged type layouts keep controls onscreen, including the map and preview jumps',async p=>{
  await type(p,'#command','settings')
  await p.getByLabel('Text size',{exact:true}).selectOption('1.3')
  await p.getByLabel('High contrast',{exact:true}).check()
  await type(p,'#command','work')
  for(const width of [240,280,320,390,640,950,1180,1440]){
    await p.setViewportSize({width,height:812})
    for(const mode of ['Notes','App code','Game level']){
      await action(p,mode)
      if(mode==='Notes')await p.fill('#draft','A'.repeat(32000))
      if(width<=390){
        for(const [actionName,id] of [['Preview','preview'],['Edit','draft'],['Ask','workAsk']]){
          await action(p,actionName)
          assert.equal(await p.evaluate(()=>document.activeElement.id),id)
        }
      }
      const {scroll,overflow}=await p.evaluate(()=>({
        scroll:document.documentElement.scrollWidth,
        overflow:[...document.querySelectorAll('#workDesk :is(input,button,select,pre,textarea)')].filter(el=>{
          const rect=el.getBoundingClientRect()
          return rect.width&&(rect.left< -1||rect.right>innerWidth+1)
        }).map(el=>el.id||el.textContent.slice(0,12))
      }))
      assert.ok(scroll<=width,mode+' at '+width+'px rendered '+scroll+'px')
      assert.deepEqual(overflow,[],mode+' at '+width+'px')
    }
  }
},320)

offline('Full motion sends a short glyph trail and leaves no orphan on navigation',async p=>{
  await ask(p,'append Walk home')
  await p.locator('.workFlight').first().waitFor({state:'attached'})
  assert.equal(await draft(p),'Walk home')
  await type(p,'#command','home')
  await p.locator('.workFlight').waitFor({state:'detached'})
  assert.equal(await p.locator('#workDesk').count(),0)
  await type(p,'#command','work')
  assert.equal(await draft(p),'Walk home')
},1440,'no-preference')

offline('Ticket editor aligns line colors after scrolling and bounds decoration of large pastes',async p=>{
  await action(p,'App code')
  await p.fill('#draft','\n'.repeat(40)+demo)
  await p.locator('#draft').evaluate(el=>{el.scrollTop=200})
  await p.waitForFunction(()=>{
    const draft=document.getElementById('draft'),view=document.getElementById('workSyntax')
    return draft.scrollTop>0&&view.scrollTop===draft.scrollTop&&view.clientWidth===draft.clientWidth
  })
  await p.fill('#draft','"x"'.repeat(9000))
  assert.equal(await p.locator('#workSyntax span').count(),0)
  assert.match(await p.textContent('#preview'),/Preview paused/)
  await action(p,'Restore example')
  assert.equal(await p.locator('#workSyntax .workKey').count(),5)
},390)

const handoff=p=>p.locator('#workHandoff>summary').click()
async function openCopy(p,label,value,name='editor.md'){
  const [chooser]=await Promise.all([p.waitForEvent('filechooser'),action(p,label)])
  await chooser.setFiles({name,mimeType:'text/plain',buffer:Buffer.from(value)})
}
async function editorDownload(p,name){
  const [download]=await Promise.all([p.waitForEvent('download'),action(p,'Download editor copy')])
  assert.equal(download.suggestedFilename(),name)
  const chunks=[]
  for await(const chunk of await download.createReadStream())chunks.push(chunk)
  await download.delete()
  return Buffer.concat(chunks).toString('utf8')
}
async function reopen(p){
  await p.reload()
  await p.waitForSelector('body[data-ready="true"]')
  await type(p,'#command','work')
}

offline('An actual plain download, local edits, review, undo, save and a reloaded comparison preserve distinct text',async p=>{
  const original='Meet Ana at 7\nBring a map 🌐'
  const mine=original.replace('Ana','Jo')
  const file=original.replace('7','8').replace('\n','\r\n')
  const next=mine.replace('7','8')
  await p.fill('#draft',original)
  await handoff(p)
  const downloaded=await editorDownload(p,'Genie-notes.md')
  assert.equal(downloaded,original)
  await p.fill('#draft',mine)
  await openCopy(p,'Compare edited file',file)
  await p.waitForSelector('#workProposed')
  assert.equal(await draft(p),mine)
  assert.equal(await p.textContent('#workProposed'),next)
  assert.equal(await p.textContent('#workProposed mark'),'8')
  await action(p,'Apply reviewed changes')
  assert.equal(await draft(p),next)
  assert.deepEqual(await marks(p),['8'])
  assert.equal(await p.locator('#workRoute .done').count(),4)
  await action(p,'Undo')
  assert.equal(await draft(p),mine)
  await action(p,'Redo')
  assert.equal(await draft(p),next)
  await action(p,'Save on device')
  const stored=await p.evaluate(()=>localStorage.getItem('hexgenie.v1.draft'))
  assert.deepEqual(JSON.parse(stored),{format:'work-drafts-v1',notes:next})
  await reopen(p)
  assert.equal(await draft(p),next)
  await handoff(p)
  assert.ok(await p.getByRole('button',{name:'Compare edited file'}).isDisabled())
  await openCopy(p,'Choose original',downloaded)
  await openCopy(p,'Compare edited file',original.replace('map','compass'))
  await p.waitForSelector('#workProposed')
  assert.equal(await p.textContent('#workProposed'),next.replace('map','compass'))
  await action(p,'Close review')
  assert.equal(await draft(p),next)
  await action(p,'Clear comparison')
  assert.equal(await p.locator('#workComparison pre').count(),0)
  assert.match(await p.textContent('#notice'),/files are unchanged/)
})

offline('Conflicts default to my copy, a fresh hand edit blocks stale apply, and each choice is reversible',async p=>{
  const original='Cost 100 on Friday by pier A'
  const mine='Cost 150 on Friday by pier A'
  const file='Cost 200 on Friday by pier B'
  await p.fill('#draft',mine)
  await handoff(p)
  await openCopy(p,'Choose original',original)
  await openCopy(p,'Compare edited file',file)
  const apply=p.getByRole('button',{name:'Apply reviewed changes'})
  await apply.waitFor()
  assert.ok(await apply.isDisabled())
  assert.equal(await p.textContent('#workProposed'),mine.replace('A','B'))
  assert.equal(await draft(p),mine)
  await action(p,'Use file')
  assert.equal(await p.textContent('#workProposed'),file)
  assert.ok(await apply.isEnabled())
  const later=mine.replace('Friday','Monday')
  await p.fill('#draft',later)
  assert.ok(await apply.isDisabled())
  assert.match(await p.textContent('#workDecision'),/Compare again/)
  await action(p,'Compare again')
  assert.ok(await apply.isDisabled())
  await action(p,'Keep mine')
  assert.equal(await p.textContent('#workProposed'),later.replace('A','B'))
  await apply.click()
  assert.equal(await draft(p),later.replace('A','B'))
  await action(p,'Undo')
  assert.equal(await draft(p),later)
  await openCopy(p,'Compare edited file',file)
  await action(p,'Use file')
  await apply.click()
  assert.equal(await draft(p),file.replace('Friday','Monday'))
  await action(p,'Undo')
  assert.equal(await draft(p),later)
},320)

offline('An untrusted return is inert, invalid files stay out and long Unicode can round-trip',async p=>{
  const original='Start here'
  const hostile='</pre><script>window.attacked=1</script><img src=x onerror=alert(1)>'+('字'.repeat(12000))
  await p.fill('#draft',original)
  await handoff(p)
  await openCopy(p,'Choose original',original)
  await openCopy(p,'Compare edited file','old review')
  await p.waitForSelector('#workProposed')
  assert.ok(await p.getByRole('button',{name:'Apply reviewed changes'}).isEnabled())
  for(const [bad,message] of [[Buffer.from([0xc0,0x80]),'UTF-8'],['x'.repeat(32001),'too large'],['A\0B','null characters']]){
    await openCopy(p,'Compare edited file',bad)
    await p.locator('#notice').filter({hasText:message}).waitFor()
    assert.equal(await draft(p),original)
    assert.equal(await p.locator('#workProposed').count(),0)
    assert.equal(await p.locator('#workComparison button').count(),0)
  }
  await openCopy(p,'Compare edited file',hostile)
  await p.waitForSelector('#workProposed')
  assert.equal(await p.textContent('#workProposed'),hostile)
  assert.equal(await p.locator('#workHandoff :is(script,img,iframe,a,style,form,object,svg)').count(),0)
  assert.equal(await p.evaluate(()=>window.attacked),undefined)
  for(const width of [240,320,390,880]){
    await p.setViewportSize({width,height:812})
    assert.ok(await p.evaluate(()=>document.documentElement.scrollWidth<=innerWidth))
  }
  await action(p,'Apply reviewed changes')
  assert.equal(await draft(p),hostile)
  assert.equal(await editorDownload(p,'Genie-notes.md'),hostile)
  await action(p,'Undo')
  assert.equal(await draft(p),original)
},390)

offline('Invalid app or game data never applies and each tab saves independently of the others',async p=>{
  await p.fill('#draft','Notes stay here')
  await action(p,'Save on device')
  const changes=[]
  for(const [label,filename,start,from,to] of [
    ['App code','Ticket.json',demo,'Night ferry','Day ferry'],
    ['Game level','Lanterns.txt',course,'*','.']
  ]){
    await action(p,label)
    await handoff(p)
    assert.equal(await editorDownload(p,filename),start)
    await openCopy(p,'Compare edited file','ordinary text',filename)
    await p.waitForSelector('#workDecision')
    assert.match(await p.textContent('#workDecision'),/Cannot apply/)
    assert.ok(await p.getByRole('button',{name:'Apply reviewed changes'}).isDisabled())
    assert.equal(await draft(p),start)
    const edited=start.replace(from,to)
    await openCopy(p,'Compare edited file',edited,filename)
    await action(p,'Apply reviewed changes')
    assert.equal(await draft(p),edited)
    await action(p,'Save on device')
    changes.push([label,edited])
  }
  await reopen(p)
  assert.equal(await draft(p),'Notes stay here')
  for(const [label,edited] of changes){
    await action(p,label)
    assert.equal(await draft(p),edited)
    assert.equal(await p.locator('#workProposed').count(),0)
  }
})

offline('Choosing the wrong original or a changed file can be reversed without losing a working copy',async p=>{
  const mine='Meet Jo at 8 in Rome'
  await p.fill('#draft',mine)
  await handoff(p)
  await openCopy(p,'Choose original','Meet Ana at 7 in Rome')
  await openCopy(p,'Compare edited file','Meet Kai at 9 in Paris')
  await action(p,'Keep mine for all conflicts')
  assert.equal(await p.textContent('#workProposed'),'Meet Jo at 8 in Paris')
  await p.fill('#draft',mine+' now')
  assert.ok(await p.getByRole('button',{name:'Keep mine for all conflicts'}).isDisabled())
  await action(p,'Clear comparison')
  assert.equal(await draft(p),mine+' now')
  assert.ok(await p.getByRole('button',{name:'Compare edited file'}).isDisabled())
  await openCopy(p,'Choose original',mine+' now')
  await openCopy(p,'Compare edited file','')
  await p.waitForSelector('#workDecision')
  assert.match(await p.textContent('#workDecision'),/empty the draft/)
  await action(p,'Apply reviewed changes')
  assert.equal(await draft(p),'')
  await action(p,'Undo')
  assert.equal(await draft(p),mine+' now')
},390)

offline('The offline Android origin disables every Work picker and download while keeping local save available',async p=>{
  let requests=0
  p.on('download',()=>requests++)
  p.on('filechooser',()=>requests++)
  for(const label of ['Notes','App code','Game level']){
    await action(p,label)
    await handoff(p)
    const disabled=p.locator('#workDesk button:disabled').filter({hasText:'unavailable'})
    assert.equal(await disabled.count(),5)
    assert.equal(await p.locator('#workDesk input[type=file]').count(),0)
    assert.match(await p.textContent('.workBody'),/File transfer is unavailable/)
    assert.match(await p.textContent('#workHandoff'),/offline Android build/)
    assert.ok(await p.getByRole('button',{name:'Save on device'}).isEnabled())
    await p.press('#draft','Control+s')
    assert.match(await p.textContent('#notice'),/Saved/)
  }
  assert.equal(requests,0)
},390,'reduce',true)
offline('Model history follows the selected sample without editing or contacting a model',async p=>{
  const before=await draft(p)
  for(const id of ['harbor','orchard']){
    await p.getByLabel('Sample',{exact:true}).selectOption(id)
    const card=p.locator('#workTrial')
    if(!await card.evaluate(node=>node.open))await card.locator('summary').click()
    const text=await card.textContent()
    assert.match(text,id==='harbor'?/1 verified answer · 152 input tokens · 21 output tokens/:/2 verified answers · 320 input tokens · 41 output tokens/)
    assert.equal(await card.locator('li').count(),id==='harbor'?3:4)
    assert.equal(text.includes('Backup'),id==='orchard')
    assert.match(text,/No model is connected to your draft/)
    assert.doesNotMatch(text,/request_id|[a-f0-9]{64}|https?:|job_id|tokenizer/i)
    assert.equal(before,await draft(p))
    assert.ok(await card.evaluate(node=>node.scrollWidth<=node.clientWidth+1))
  }
},320)
