// Serial desktop integration. The ordinary run uses only a private in-memory
// transport. A real profile is reachable solely through HG_LIVE_NOTES=1.
import test from 'node:test'
import assert from 'node:assert/strict'
import {createHash} from 'node:crypto'
import {readFileSync} from 'node:fs'
import {start} from './host.mjs'

const origin='https://desk.hexgenie.invalid/'
const desktop={width:1280,height:860},phone={width:390,height:844}
const real=process.env.HG_LIVE_NOTES==='1'
const secondsPerRequest=215
const sha=s=>createHash('sha256').update(s).digest('hex')
const fixture=readFileSync(new URL('../../../receipts/g1-notes-view.json',import.meta.url),'utf8').replaceAll('\r','')
assert.equal(sha(fixture),'a740eae5a24bba9428e26755d5b9aab37fa72a9a4d2409af7020eac45e5b8abb')
const samples=JSON.parse(fixture).pairs
const sample=pair=>samples.find(p=>p.id===pair).compare
const title=pair=>pair[0].toUpperCase()+pair.slice(1)
const plans=[['harbor',['C1','C3']],['orchard',['C1','C2']]]
const recipe=selected=>selected.length?'checklist':'compare'
const caption=(pair,selected)=>title(pair)+' · '+(selected.length?'Checklist · '+selected.join(' + '):'Comparison')
const marker='Draft before a checked copy\nKeep this line · Δ'
const fixed={schema:'typed-bridge-v1',fixture:true,activation:false,production_admission:'BLOCKED',model_calls:0}
const fakeJob=(pair,selected=[])=>'wo-'+sha([pair,...selected].join('-')).slice(0,16)

// The verified archive omits the profile-specific job ID. Restore that line,
// then select exact sections without calling the renderer under test.
function expected(pair,selected,job){
  const [header,...sections]=sample(pair).markdown.trimEnd().split('\n\n## ')
  const parts=selected.length?sections.filter(s=>selected.includes(s.slice(0,2))):sections
  return (selected.length?header.replace(' / Compare',' / Checklist'):header)+'\n'+job+'\n\n'+
    parts.map(s=>(selected.length?'- [ ] ':'## ')+s).join('\n\n')+'\n'
}
function fakeNotes(){
  const jobs=new Map(),sent=[]
  function save(pair,selected=[]){
    assert.ok(plans.some(plan=>plan[0]===pair))
    if(selected.length)assert.deepEqual(selected,plans.find(plan=>plan[0]===pair)[1])
    const job=fakeJob(pair,selected),markdown=expected(pair,selected,job)
    const report={job,state:'ACCEPTED',verified:true,pair,recipe:recipe(selected),selected,
      parent:selected.length?fakeJob(pair):null,
      changes:sample(pair).changes.filter(c=>!selected.length||selected.includes(c.id)),
      markdown,markdown_sha256:sha(markdown),receipt_sha256:sha('in-memory receipt '+job)}
    jobs.set(job,report)
    return report
  }
  async function transport(packet){
    const {action,job}=packet
    sent.push(structuredClone(packet))
    const keys={compare:['pair'],open:['job'],checklist:['job','selected'],status:[],restart:[],cite:['job','change','side']}
    assert.equal(packet.schema,fixed.schema)
    assert.ok(Object.hasOwn(keys,action))
    assert.deepEqual(Object.keys(packet).sort(),['schema','action',...keys[action]].sort())
    assert.ok(!JSON.stringify(packet).includes('Keep this line'))
    let result
    if(action==='compare')result=save(packet.pair)
    else if(action==='status'||action==='restart'){
      result={jobs:[...jobs.values()].map(({job,state,verified,pair,recipe,selected})=>
        ({job,state,verified,pair,recipe,selected,attempts:1}))}
    }else{
      const report=jobs.get(job)
      assert.ok(report)
      if(action==='open')result=report
      else if(action==='checklist'){
        assert.equal(report.recipe,'compare')
        result=save(report.pair,packet.selected)
      }else{
        const {change,side}=packet
        assert.ok(['before','after'].includes(side))
        const source=report.changes.find(c=>c.id===change)?.[side]
        assert.ok(source)
        result={job,verified:true,change,side,source}
      }
    }
    return structuredClone({...fixed,action,ok:true,result})
  }
  return {transport,sent}
}

const button=(p,name)=>p.getByRole('button',{name,exact:true})
const box=(p,id)=>p.getByRole('checkbox',{name:'Select '+id+' '+sample('harbor').changes.find(c=>c.id===id).kind,exact:true})
const notes=p=>p.locator('#workNotesLive')
const draft=p=>p.locator('#draft')
async function command(page,text){
  await page.fill('#command',text)
  await page.press('#command','Enter')
}
const frames=page=>page.evaluate(()=>new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(()=>r(true)))))

async function withWindow({transport,viewport=desktop,live=false},run){
  if(live)assert.ok(real&&transport===undefined,'Real Notes requires explicit opt-in')
  else assert.equal(typeof transport,'function','A fake transport is mandatory by default')
  const session=await start({headless:true,viewport,...(live?{}:{transport})})
  const {page,context,evidence}=session
  const problems=[]
  page.on('pageerror',()=>problems.push('page error'))
  page.on('console',m=>{if(m.type()==='error')problems.push('console error')})
  page.on('websocket',()=>problems.push('socket'))
  page.on('download',()=>problems.push('download'))
  page.on('popup',()=>problems.push('popup'))
  page.on('request',r=>{if(r.url()!==origin&&!/^(data|blob):/.test(r.url()))problems.push('outbound request')})
  page.setDefaultTimeout(12000)
  try{
    await page.waitForSelector('body[data-ready="true"]')
    assert.equal(page.url(),origin)
    assert.equal(await page.evaluate(()=>isSecureContext&&!navigator.onLine&&Boolean(crypto.subtle)),true)
    assert.deepEqual(page.viewportSize(),viewport)
    await page.emulateMedia({reducedMotion:'reduce'})
    await page.waitForSelector('html[data-hg-motion="reduce"]')
    await command(page,'work')
    await notes(page).waitFor()
    assert.equal(await draft(page).inputValue(),'')
    assert.equal(evidence.requests,0,'No work on mount')
    await run({page,evidence,requestMs:live?secondsPerRequest*1000:15000})
    await frames(page)
    assert.equal(page.url(),origin)
    assert.equal(context.pages().length,1)
    assert.equal(await page.evaluate(()=>navigator.onLine),false)
    assert.deepEqual(problems,[])
    assert.equal(evidence.loaded,1)
    assert.equal(evidence.errors,0)
    assert.equal(evidence.blocked,0)
    assert.equal(evidence.refused,0)
  }finally{await session.close()}
}

// A checklist reopen and Add each recheck the original comparison when
// applicable. Account for both serial operations, with 215 s per request.
async function act(session,label,count=1,{key=false,refusal=false}={}){
  const {page,evidence}=session
  const before=evidence.requests
  const control=button(notes(page),label)
  if(key){await control.focus();await page.keyboard.press('Enter')}
  else await control.click()
  await page.waitForFunction(()=>document.querySelector('#workNotesLive fieldset')?.getAttribute('aria-busy')==='false',
    undefined,{timeout:count*session.requestMs})
  assert.equal(evidence.requests-before,count,label+' host operations')
  const message=notes(page).locator('.liveMessage')
  assert.equal(await notes(page).locator('.liveProblem').count(),Number(refusal),label+' · '+await message.textContent())
  assert.ok(await message.textContent())
}

async function fits(page){
  await frames(page)
  const layout=await notes(page).evaluate(section=>{
    const nodes=[...section.querySelectorAll('button,input,label,pre,summary,h4,.liveQuote,.liveLine')]
    const over=nodes.filter(node=>{
      const r=node.getBoundingClientRect()
      return r.width>0&&(r.left< -1||r.right>innerWidth+1)
    })
    const small=nodes.filter(node=>node.matches('label,summary,button')&&node.getBoundingClientRect().width>0&&
      node.getBoundingClientRect().height<43.9)
    return {over:over.map(e=>e.tagName),small:small.map(e=>e.tagName),
      extra:Math.max(document.documentElement.scrollWidth,document.body.scrollWidth)-innerWidth,
      links:section.querySelectorAll('a,iframe,object,embed,script').length}
  })
  assert.deepEqual(layout.over,[],'Notes content stays inside the viewport')
  assert.deepEqual(layout.small,[],'Minimum 44px interactive targets')
  assert.ok(layout.extra<=1,'Work overflow of '+layout.extra+' px')
  assert.equal(layout.links,0)
}

async function inspect(page,pair,selected=[]){
  const view=notes(page)
  assert.equal(await view.locator('.liveDisplay h4').textContent(),caption(pair,selected))
  const saved=view.locator('pre[aria-label="Saved report"]')
  const markdown=await saved.textContent()
  const job=markdown.split('\n')[3]
  assert.match(job,/^wo-[0-9a-f]{16}$/)
  assert.equal(markdown,expected(pair,selected,job))
  const details=view.locator('.liveDisplay>details')
  const report=await details.locator('p').nth(0).textContent()
  const receipt=await details.locator('p').nth(1).textContent()
  assert.equal(report,'Report SHA-256 '+sha(markdown))
  assert.match(receipt,/^Receipt SHA-256 [0-9a-f]{64}$/)
  assert.equal(await view.locator('.liveChange').count(),selected.length||3)
  for(const c of sample(pair).changes)for(const side of ['before','after']){
    const wanted=(!selected.length||selected.includes(c.id))&&!!c[side]
    assert.equal(await button(view,c.id+' '+side+' source').count(),Number(wanted))
  }
  await details.locator('summary').click()
  assert.ok(await saved.isVisible())
  await fits(page)
  await details.locator('summary').click()
  return {job,markdown,report,receipt}
}
async function cite(session,pair,change,side){
  const source=sample(pair).changes.find(c=>c.id===change)[side]
  await act(session,change+' '+side+' source')
  const section=notes(session.page).locator('.liveChange').filter({hasText:change}).locator('.liveCitation')
  assert.equal(await section.locator('.liveLine').textContent(),source.file+' · line '+source.line)
  assert.equal(await section.locator('.liveQuote').textContent(),source.text)
  assert.equal(await section.locator('details p').textContent(),'SHA-256 '+source.sha256)
  assert.equal(await section.locator('.liveLine').evaluate(el=>el===document.activeElement),true)
}
async function choose(page,selected){
  const view=notes(page),make=button(view,'Create checklist')
  assert.ok(await make.isDisabled())
  for(const id of selected.slice().reverse()){
    const checkbox=box(view,id)
    await checkbox.focus()
    await page.keyboard.press('Space')
    assert.ok(await checkbox.isChecked())
  }
  assert.ok(await make.isEnabled())
  const other=['C1','C2','C3'].find(id=>!selected.includes(id))
  assert.ok(await box(view,other).isDisabled())
  await box(view,selected[0]).uncheck()
  assert.ok(await make.isDisabled())
  assert.ok(await box(view,other).isEnabled())
  await box(view,selected[0]).check()
  assert.ok(await make.isEnabled())
}

async function copyAndUndo(session,saved,before,count){
  const {page,evidence}=session
  const area=draft(page),editor=page.locator('#workDesk .workBody')
  assert.equal(await area.inputValue(),before)
  await act(session,'Add to draft',count)
  const value=before+'\n\n'+saved.markdown
  assert.equal(await area.inputValue(),value)
  const calls=evidence.requests
  await button(editor,'Undo').click()
  assert.equal(await area.inputValue(),before)
  await button(editor,'Redo').click()
  assert.equal(await area.inputValue(),value)
  await area.fill(value+'An edit to the draft only.')
  assert.equal(await notes(page).locator('pre[aria-label="Saved report"]').textContent(),saved.markdown)
  await area.press('Control+z')
  assert.equal(await area.inputValue(),value)
  await area.press('Control+z')
  assert.equal(await area.inputValue(),before)
  assert.equal(evidence.requests,calls,'Typing and Undo stay inside Work')
}

async function history(session,restart=false){
  const {page}=session
  if(restart){
    const disclosure=notes(page).locator('.liveRestart')
    await disclosure.locator('summary').click()
    assert.match(await disclosure.locator('p').textContent(),/both samples/)
    await act(session,'Restart samples')
  }else await act(session,'Check status')
  const view=notes(page)
  assert.equal(await view.locator('.liveDisplay h4').textContent(),'Saved samples')
  for(const [pair,selected] of plans)for(const choice of [[],selected]){
    const open=button(view,'Open '+caption(pair,choice))
    assert.ok(await open.isEnabled())
    assert.equal(await open.count(),1)
  }
  assert.equal(await button(view,'Add to draft').count(),0)
  await fits(page)
}

async function experience(options){
  const stored=new Map()
  await withWindow(options,async session=>{
    const {page}=session
    for(const [pair,selected] of plans){
      const before=marker+' / '+pair
      await draft(page).fill(before)
      await act(session,'Compare '+title(pair),1,{key:true})
      const original=await inspect(page,pair)
      await cite(session,pair,'C1','before')
      await cite(session,pair,'C1','after')
      await choose(page,selected)
      await act(session,'Create checklist')
      const checklist=await inspect(page,pair,selected)
      assert.notEqual(original.job,checklist.job)
      await copyAndUndo(session,checklist,before,2)
      stored.set(pair,{original,checklist})
    }
    assert.equal(new Set([...stored.values()].flatMap(v=>[v.original.job,v.checklist.job])).size,4)
    await history(session)
    await history(session,true)
    assert.equal(await draft(page).inputValue(),marker+' / orchard')
  })
  // A clean desktop instance has no prior draft or view. Only the host's
  // saved sample reports should be discoverable on a fresh status request.
  await withWindow(options,async session=>{
    const {page}=session
    for(const [pair,selected] of plans){
      await history(session)
      await act(session,'Open '+caption(pair,selected),2)
      const {original,checklist}=stored.get(pair)
      assert.deepEqual(await inspect(page,pair,selected),checklist)
      await cite(session,pair,selected[1],selected[1]==='C3'?'after':'before')
      await act(session,'Open original comparison')
      assert.deepEqual(await inspect(page,pair),original)
      assert.equal(await draft(page).inputValue(),'')
    }
  })
}

test('offline desktop · both comparisons, citations, saved checklists and editable copies across two windows',
  {concurrency:false,timeout:180000},async()=>{
    const fake=fakeNotes()
    await experience({transport:fake.transport})
    assert.equal(fake.sent.filter(p=>p.action==='restart').length,1)
    assert.equal(fake.sent.filter(p=>p.action==='cite').length,6)
    assert.deepEqual(fake.sent.filter(p=>p.action==='checklist').map(p=>p.selected),plans.map(plan=>plan[1]))
  })

async function keyboardTarget(control){
  assert.ok(await control.evaluate(el=>{
    const r=el.getBoundingClientRect()
    return el===document.activeElement&&el.contains(document.elementFromPoint(r.x+r.width/2,r.y+r.height/2))
  }),'Keyboard focus is visible and clear of sticky controls')
}
async function bounded(promise){
  let timer
  try{
    return await Promise.race([promise,new Promise((_,reject)=>{
      timer=setTimeout(()=>reject(Error('The expected fake transport event did not arrive')),10000)
    })])
  }finally{clearTimeout(timer)}
}

test('narrow Work · keyboard shortcuts, high contrast, reduced motion and comparison copy',
  {concurrency:false,timeout:90000},async()=>{
    const fake=fakeNotes()
    await withWindow({transport:fake.transport,viewport:phone},async session=>{
      const {page}=session,view=notes(page)
      await command(page,'settings')
      await page.getByLabel('High contrast',{exact:true}).check()
      await command(page,'work')
      await page.waitForSelector('html[data-hg-contrast="high"][data-hg-motion="reduce"]')
      const jump=button(page,'Run samples')
      assert.ok(await jump.isVisible())
      for(const size of [{width:240,height:240},phone]){
        await page.setViewportSize(size)
        await jump.focus()
        await page.keyboard.press('Enter')
        await frames(page)
        await keyboardTarget(button(view,'Compare Harbor'))
        await page.keyboard.press('Tab')
        await keyboardTarget(button(view,'Compare Orchard'))
      }
      await act(session,'Compare Orchard',1,{key:true})
      const original=await inspect(page,'orchard')
      await cite(session,'orchard','C1','after')
      await view.locator('.liveCitation details summary').click()
      await fits(page)
      await page.setViewportSize({width:240,height:240})
      await fits(page)
      await page.setViewportSize(phone)
      await draft(page).fill(marker)
      await copyAndUndo(session,original,marker,1)
      await button(page,'App code').click()
      assert.equal(await view.count(),0)
      await button(page,'Game level').click()
      assert.equal(await view.count(),0)
      await button(page,'Notes').click()
      assert.ok(await view.isVisible())
      assert.equal(await draft(page).inputValue(),marker)
      assert.equal(await view.locator('.liveChange').count(),0)
      assert.equal(fake.sent.length,3)
    })
  })

test('a busy refusal leaves the draft intact and clears stale report actions',
  {concurrency:false,timeout:60000},async()=>{
    const fake=fakeNotes()
    const transport=req=>req.action==='open'?
      Promise.resolve({...fixed,ok:false,error:'busy',message:'A local Notes operation is already running. Try status shortly.'}):
      fake.transport(req)
    await withWindow({transport},async session=>{
      const {page}=session
      await draft(page).fill(marker)
      await act(session,'Compare Harbor')
      await act(session,'Add to draft',1,{refusal:true})
      assert.match(await notes(page).locator('.liveMessage').textContent(),/another request/)
      assert.equal(await draft(page).inputValue(),marker)
      assert.equal(await button(notes(page),'Add to draft').count(),0)
      await act(session,'Check status')
      assert.equal(await button(notes(page),'Open Harbor · Comparison').count(),1)
    })
  })

test('in-flight requests disable duplication and cannot write to a later view',
  {concurrency:false,timeout:60000},async()=>{
    const fake=fakeNotes()
    const release=Promise.withResolvers(),received=Promise.withResolvers(),returned=Promise.withResolvers()
    const transport=async req=>{
      const result=await fake.transport(req)
      if(req.action==='open'){
        received.resolve()
        await release.promise
        returned.resolve()
      }
      return result
    }
    await withWindow({transport},async session=>{
      const {page,evidence}=session
      try{
        await draft(page).fill(marker)
        await act(session,'Compare Harbor')
        await button(notes(page),'Add to draft').click()
        await bounded(received.promise)
        assert.ok(await button(notes(page),'Compare Orchard').isDisabled())
        assert.ok(await button(notes(page),'Add to draft').isDisabled())
        await command(page,'home')
        await notes(page).waitFor({state:'detached'})
        await command(page,'work')
        await notes(page).waitFor()
        await draft(page).fill(marker+' in a new view')
        release.resolve()
        await bounded(returned.promise)
        await frames(page)
        await act(session,'Check status')
        assert.equal(await draft(page).inputValue(),marker+' in a new view')
        assert.equal(evidence.requests,3)
        assert.deepEqual(fake.sent.map(p=>p.action),['compare','open','status'])
      }finally{release.resolve()}
    })
  })

test('opt-in local desktop · live Harbor and Orchard with saved results reopened in a fresh window',
  {skip:!real&&'Requires HG_LIVE_NOTES=1',concurrency:false,timeout:30*secondsPerRequest*1000},
  async()=>experience({live:true}))
