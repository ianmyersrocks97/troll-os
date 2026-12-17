import {el,button,row,h,p,choice,say} from './controls.mjs'

// S8 processes only the two synthetic reports already pinned by the desk build.
// These digests cover JSON.stringify(pair), including the checklist, comparison,
// source lines and byte references. They are not the original file digests.
const pins={
  harbor:'c3ef65b00534a2565e12cc5d654d03bd9aa2394e3beab0f54f299cf199980eed',
  orchard:'1fbe78adcb63647330022403831618b8b303cb7bd9697253c6fce72dc39edf62'
}
const labels={harbor:'Harbor workshop',orchard:'Orchard field day'}
const order=['C1','C3','C2'].flatMap(change=>Object.keys(pins).map(id=>id+'.'+change))
const choices=['pending','later','kept','rejected']
const trusted=new WeakSet()
const key='hexgenie.v1.rest'
const fail=()=>{throw Error('The sample did not pass verification.')}
const requireMatch=ok=>{if(!ok)fail()}

export function reviewList(scope,cap){
  if(typeof scope!=='string'||scope!=='both'&&!Object.hasOwn(pins,scope))fail()
  const ids=order.filter(id=>scope==='both'||id.startsWith(scope+'.'))
  if(!Number.isInteger(cap)||cap<1||cap>ids.length)fail()
  return ids.slice(0,cap)
}

export async function verifyChange(source,id){
  requireMatch(order.includes(id)&&source?.schema==='g1-notes-view-v1'&&
    source.truth==='verified-fixture'&&source.model_calls===0&&source.source==='receipts/g1-notes-proof.json'&&
    Array.isArray(source.pairs)&&source.pairs.length===2)
  const [name,number]=id.split('.')
  const raw=JSON.stringify(source.pairs.find(pair=>pair.id===name))
  requireMatch(raw&&raw.length<=4096)
  if(!globalThis.crypto?.subtle)throw Error('This browser cannot verify the samples.')
  const hash=await globalThis.crypto.subtle.digest('SHA-256',new TextEncoder().encode(raw))
  const digest=Array.from(new Uint8Array(hash),x=>x.toString(16).padStart(2,'0')).join('')
  requireMatch(digest===pins[name])
  // Parse the exact bytes checked above, even if an object was changed mid-read.
  const {title,compare,checklist}=JSON.parse(raw)
  const change=compare.changes.find(c=>c.id===number)
  const active=!!change.after,reference=change.after||change.before
  const label=number+' '+change.kind
  requireMatch(title===labels[name]&&compare.markdown.includes('## '+label+'\n')&&
    checklist.selected.includes(number)===active&&
    checklist.markdown.includes('- [ ] '+label+'\n')===active)
  const refs=[]
  for(const [side,item] of [['Before',change.before],['After',change.after]]){
    if(!item)continue
    const cite=item.file+' L'+item.line
    const line='    '+side+'  '+item.text+'\n\n    '+cite+' / byte '+item.offset+' + '+item.length+'\n    SHA-256 '+item.sha256+'\n'
    requireMatch(new TextEncoder().encode(item.text).length===item.length&&
      compare.markdown.includes(line)&&checklist.markdown.includes(line)===active)
    refs.push(side+' · '+cite+' · '+item.text)
  }
  const text=(active?'- [ ] ':'Retired · ')+title+' · '+reference.text+
    '  ['+number+' · '+reference.file+' L'+reference.line+']'
  requireMatch(text.length<=200&&!/[\p{C}\p{Zl}\p{Zp}]/u.test(text))
  const result=Object.freeze({id,title,active,refs:Object.freeze(refs),digest,text,
    action:({C1:'Use the revised date',C3:'Add the new task',C2:'Keep this out of the to-do list'})[number]})
  trusted.add(result)
  return result
}

// Only objects issued by verifyChange in this page can cross into Work. Stored
// JSON, pasted strings, cloned rows and unbounded lists have no such authority.
export function restMarkdown(rows){
  if(!Array.isArray(rows)||!rows.length||rows.length>order.length||
     Array.from(rows).some(row=>!trusted.has(row))||new Set(rows.map(r=>r.id)).size!==rows.length)fail()
  const result='## Local review · synthetic samples\n\n'+rows.map(r=>r.text).join('\n')
  if(result.length>1400)fail()
  return result
}

// Saved selections are hints. They cannot start work or produce an import.
// On return the user must choose to recheck each completed source locally.
export function readRest(raw){
  if(typeof raw!=='string'||raw.length>1024)fail()
  const data=JSON.parse(raw)
  const {format,scope,cap,phase,votes}=data
  if(format!=='rest-1'||!['paused','cancelled','complete'].includes(phase)||
     !Array.isArray(votes)||votes.length>reviewList(scope,cap).length||
     votes.some(value=>!choices.includes(value))||(phase==='complete')!==(votes.length===cap))fail()
  const canonical={format,scope,cap,phase,votes}
  if(JSON.stringify(canonical)!==raw)fail()
  return canonical
}

// One bounded verification per idle turn. A short yield between checks gives
// input, rendering and the pause control priority even on a fast machine.
function idle(run){
  let handle
  const delay=setTimeout(()=>{
    if(typeof requestIdleCallback==='function')handle=requestIdleCallback(run)
    else run()
  },240)
  return ()=>{
    clearTimeout(delay)
    if(handle!==undefined&&typeof cancelIdleCallback==='function')cancelIdleCallback(handle)
  }
}

export function reviewSession(source,notify,schedule=idle,visible=()=>true){
  let phase='ready',ids=[],rows=[],votes=[],history=[],serial=0,cancelTick,restoring=null
  let scope='both',cap=6,remember=false
  function stop(){
    serial++
    cancelTick?.()
    cancelTick=null
  }
  function next(){
    const request=++serial
    cancelTick=schedule(async()=>{
      if(request!==serial||phase!=='running')return
      const active=++serial
      cancelTick=null
      if(!visible()){pause();return}
      try{
        const row=await verifyChange(source,ids[rows.length])
        if(active!==serial||phase!=='running')return
        if(!visible()){pause();return}
        votes.push(restoring?.votes[rows.length]||'pending')
        rows.push(row)
        if(restoring&&rows.length===restoring.votes.length){
          phase=restoring.phase
          restoring=null
        }else if(rows.length===ids.length)phase='complete'
        if(phase==='running')next()
      }catch{
        if(active!==serial)return
        phase='blocked'
      }
      notify()
    })
  }
  function resume(){
    if(phase!=='paused'||!visible())return
    phase='running'
    next()
    notify()
  }
  function pause(){
    if(phase!=='running')return
    stop();phase='paused';notify()
  }
  function reset(){
    stop()
    phase='ready';ids=[];rows=[];votes=[];history=[];restoring=null
    scope='both';cap=6;remember=false
  }
  function restore(raw){
    if(phase!=='ready')return
    const saved=readRest(raw)
    ;({scope,cap}=saved)
    ids=reviewList(scope,cap)
    remember=true
    if(saved.votes.length){restoring=saved;phase='saved'}
    else phase=saved.phase
  }
  function record(){
    if(!remember||phase==='ready'||phase==='saved'||phase==='blocked'||restoring)return null
    return {format:'rest-1',scope,cap,phase:phase==='running'?'paused':phase,votes:[...votes]}
  }
  function decide(indices,value){
    if(!['complete','cancelled','paused'].includes(phase)||restoring||
       !choices.includes(value)||!Array.isArray(indices)||!indices.length||indices.length>rows.length||
       indices.some(i=>!Number.isInteger(i)||i<0||i>=rows.length))return
    history.push(votes.slice())
    if(history.length>30)history.shift()
    for(const i of indices)votes[i]=value
    notify()
  }
  return {
    get view(){return {phase,scope,cap,remember,rows:[...rows],votes:[...votes],
      undo:!!history.length,rechecking:!!restoring,target:restoring?.votes.length??cap}},
    start(selected,count,persist){
      if(phase!=='ready'||typeof persist!=='boolean')return
      ids=reviewList(selected,count)
      scope=selected;cap=count;remember=persist;phase='paused'
      resume()
    },
    restore,record,reset,resume,pause,decide,
    recheck(){
      if(phase!=='saved')return
      phase='paused'
      resume()
    },
    cancel(){
      if(phase!=='running'&&phase!=='paused')return
      stop()
      if(restoring){rows=[];votes=[];phase='saved'}
      else phase='cancelled'
      notify()
    },
    undo(){
      if(history.length&&phase!=='running'){
        const previous=history.pop()
        votes.splice(0,previous.length,...previous)
        notify()
      }
    }
  }
}

const count=(n,noun)=>n+' '+noun+(n===1?'':'s')
const phases={ready:'Ready',running:'Checking',paused:'Paused',complete:'Finished',
  cancelled:'Cancelled',saved:'Saved review',blocked:'Verification stopped'}
const decisionNames={kept:'Kept',later:'Later',pending:'Waiting',rejected:'Rejected'}

export function createRest({navigate,appendToWork}){
  let session,current,warning='',confirmClear=false
  let scope='both',cap=6,remember=false
  function changed(){
    const data=session.record()
    if(data){
      try{localStorage.setItem(key,JSON.stringify(data));warning=''}
      catch{warning='Could not update local storage. Results here may be newer than the saved review.'}
    }
    if(current?.isConnected)paint()
  }
  function ensure(){
    if(session)return
    session=reviewSession(__NOTES__,changed,idle,()=>!document.hidden)
    let raw=null
    try{raw=localStorage.getItem(key)}catch{warning='Local storage unavailable. This review stays in this page.'}
    if(raw!==null){
      try{session.restore(raw)}catch{warning='Ignored an invalid saved review. Clear it to remove the entry.'}
    }
    document.addEventListener('visibilitychange',()=>{if(document.hidden)session.pause()})
    window.addEventListener('pagehide',()=>session.pause())
  }
  function press(label,id,action,cls=''){
    const node=button(label,action,cls)
    node.id='rest-'+id
    return node
  }
  function clearActions(){
    if(!confirmClear)return press('Clear review','clear',()=>{
      confirmClear=true
      session.pause()
      paint()
      document.getElementById('rest-confirm')?.focus({preventScroll:true})
    })
    return el('div',{className:'restNotice'},p('Stop checking and clear all local review progress and choices? Notes you already appended will stay in Work.'),
      row(press('Yes, clear review','confirm',()=>{
        session.reset()
        confirmClear=false;warning='';scope='both';cap=6;remember=false
        try{localStorage.removeItem(key)}catch{warning='Cleared this page only. Saved data could not be removed.'}
        paint()
        say(warning||'Review cleared.')
      }),press('Keep review','back',()=>{confirmClear=false;paint()})))
  }
  function configure(){
    const max=scope==='both'?6:3
    const chooseScope=choice('Sample reports',scope,[['both','Both samples'],...Object.entries(labels)],value=>{
      scope=value;cap=Math.min(cap,scope==='both'?6:3);paint()
    })
    const budget=choice('Check at most',String(cap),Array.from({length:max},(_,i)=>[String(i+1),count(i+1,'change')]),v=>{cap=Number(v)})
    chooseScope.querySelector('select').id='rest-scope'
    const save=el('input',{type:'checkbox',checked:remember,onchange:e=>{remember=e.target.checked}})
    return el('div',{className:'restPlan'},h('Optional sample review'),
      p('I can check the dates, additions and removals in two bundled examples. I read no drafts, messages or files.'),
      chooseScope,budget,el('label',{className:'line'},'Remember progress and decisions on this device',save),
      p('One check at a time while this page is visible. Leave it open to finish. Hiding it pauses the review. Reopening never restarts it.','quiet'),
      p('Only the sample selection, progress and choices can be saved. Clear them here or in Settings.','quiet'),
      press('Start local review','start',()=>{
        if(!document.hidden)session.start(scope,cap,remember)
      },'primary'))
  }
  function progress(s){
    const root=el('div',{className:'restProgress'})
    if(s.phase==='ready')return root
    if(s.phase==='saved'){
      root.append(p('A saved review has '+count(s.target,'result')+'. Verify the sample sources again to see your decisions. Nothing has resumed.'),
        press('Verify saved results','verify',()=>{if(!document.hidden)session.recheck()},'primary'))
      return root
    }
    const done=s.rows.length
    root.append(el('p',{role:'status'},(s.rechecking?'Verifying saved results · ':'')+phases[s.phase]+' · '+done+' of '+s.target+' checked.'),
      el('pre',{'aria-hidden':'true'},'['+'#'.repeat(done)+'.'.repeat(s.target-done)+']'),
      p((labels[s.scope]||'Both samples')+' · '+(s.remember?'Remember on this device':'This page only'),'quiet'))
    if(s.phase==='running'||s.phase==='paused'){
      root.append(row(s.phase==='running'?press('Pause review','pause',session.pause):
        press('Resume review','resume',()=>{if(!document.hidden)session.resume()},'primary'),
        press('Cancel review','cancel',session.cancel)))
    }else if(s.phase==='blocked'){
      root.append(p('The browser could not verify a sample. No import is available. Clear the review to start again.','restAlert'))
    }else if(s.phase==='cancelled')root.append(p('Only completed checks are available.'))
    return root
  }
  function inbox(s){
    const done=s.rows.length,verified=s.rows.filter(r=>r.active).length
    const queued=s.rows.map((_,i)=>i).sort((a,b)=>choices.indexOf(s.votes[a])-choices.indexOf(s.votes[b]))
    const pending=queued.filter(i=>['pending','later'].includes(s.votes[i]))
    const kept=s.rows.filter((_,i)=>s.votes[i]==='kept')
    const refs=s.rows.reduce((n,r)=>n+r.refs.length,0)
    const available=!s.rechecking&&['complete','paused','cancelled'].includes(s.phase)
    const card=(title,text)=>el('section',{},h(title),p(text))
    const report=el('div',{className:'restReport'},
      card('Learned',done?count(done,'sample change')+' checked against '+count(refs,'cited line')+'. No model was trained.':
        'No verified overnight results.'),
      card('Improved',done?'Prepared '+count(verified,'to-do')+' and '+count(done-verified,'retirement note')+'. Nothing is applied automatically.':
        'No changes have been applied.'),
      card('Needs you',s.phase==='blocked'?'Clear this review to start again.':
        s.rechecking?'Verify your saved choices to reopen them.':
        !done?'No decisions are waiting.':!available?'Finish or pause the review before deciding.':
        count(pending.length,'decision')+' waiting · '+kept.length+' kept · '+s.votes.filter(x=>x==='rejected').length+' rejected.'))
    const body=el('div',{id:'restReport'},report)
    if(!done||!available)return body
    const tools=row()
    if(pending.length>1)tools.append(press('Keep remaining','keep-all',()=>session.decide(pending,'kept')),
      press('Reject remaining','reject-all',()=>session.decide(pending,'rejected')))
    if(s.undo)tools.append(press('Undo decision','undo',session.undo))
    body.append(h('Review decisions'),p('Dates first, then new tasks and retired items. Later moves a card behind undecided ones.','quiet'),tools)
    const stack=el('div',{className:'restStack'})
    for(const i of queued){
      const proposal=s.rows[i],vote=s.votes[i]
      const actions=row()
      for(const [value,label] of [['kept','Keep'],['later','Later'],['rejected','Reject']]){
        const b=press(label,value+'-'+i,()=>session.decide([i],value))
        b.setAttribute('aria-pressed',String(vote===value))
        actions.append(b)
      }
      if(vote!=='pending')actions.append(press('Reopen','reopen-'+i,()=>session.decide([i],'pending')))
      const title=proposal.title+' · '+proposal.action
      const article=el('article',{className:'restItem','aria-label':title},
        el('strong',{},title),p(decisionNames[vote],'restDecision'),
        el('pre',{},proposal.text),
        el('details',{},el('summary',{},'Check the source'),...proposal.refs.map(line=>p(line)),
          p('Bundled report pair · SHA-256 '+proposal.digest,'quiet')),actions)
      article.dataset.vote=vote
      stack.append(article)
    }
    body.append(stack)
    if(kept.length){
      const preview=restMarkdown(kept)
      const append=press('Append kept to Notes','append',()=>{
        if(!append.isConnected)return
        try{
          appendToWork(kept)
          navigate('work')
          say('Added a local review to Notes. Undo removes it. Nothing was saved.')
        }catch{say('Could not append. Check the space in Notes. Your draft is unchanged.')}
      },'primary')
      append.disabled=typeof appendToWork!=='function'
      body.append(h('Kept for this draft'),el('pre',{id:'restKept'},preview),
        p('Each press adds one copy to the end of Notes. Undo in Work removes it. Save on device only when ready.','quiet'),append)
    }
    return body
  }
  function paint(){
    const s=session.view,key=current.dataset.screen
    const before=current.contains(document.activeElement)?document.activeElement.id:''
    const items=[]
    if(key==='settings'){
      items.push(p('Rest checks only built-in reports. It never reads your documents.','quiet'),
        row(press('Review controls','controls',()=>navigate('sleep'))))
    }else if(key==='sleep'){
      items.push(p(s.phase==='ready'?'Resting. No files are being read and no background job is scheduled.':
        'Only sample reports are checked. No work runs while the page is closed.'))
      if(s.phase==='ready')items.push(configure())
    }else items.push(h('Morning report'),inbox(s))
    if(s.phase!=='ready')items.push(progress(s))
    if(warning)items.push(p(warning,'restAlert'))
    if(s.phase!=='ready'||warning)items.push(clearActions())
    if(key==='sleep')items.push(row(press('Wake','wake',()=>navigate('inbox'),'primary')))
    if(key==='inbox')items.push(row(press('Rest','rest',()=>navigate('sleep')),press('Work','work',()=>navigate('work')),
      press('Packs','packs',()=>navigate('packs'))))
    if(key!=='settings')items.push(p('Local formatting only. No model learning, HIVE submissions or pack changes.','quiet'))
    current.replaceChildren(...items)
    if(before){
      const swap={start:'pause',pause:'resume',resume:'pause',verify:'pause'}
      const id=before.slice(5)
      const focus=document.getElementById(before)||document.getElementById('rest-'+swap[id])||
        document.getElementById('rest-wake')||document.getElementById('rest-undo')
      focus?.focus({preventScroll:true})
    }
  }
  function panel(screen){
    ensure()
    confirmClear=false
    current=el('section',{className:'restPanel',id:'restPanel'})
    current.dataset.screen=screen
    paint()
    return current
  }
  return {
    show(key){if(!['sleep','inbox'].includes(key))fail();return [panel(key)]},
    settings(){return panel('settings')}
  }
}
