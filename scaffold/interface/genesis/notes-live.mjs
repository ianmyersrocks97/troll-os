import {el,button,h,p,row} from './controls.mjs'

// The desktop host is the sole transport. No listener, ambient bridge or draft
// contents participate in this protocol.
const schema='typed-bridge-v1'
const pairs=['harbor','orchard'],ids=['C1','C2','C3'],sides=['before','after']
const kinds=['Changed','Removed','Added']
const titles={harbor:'Harbor',orchard:'Orchard'}
const states={
  QUEUED:'Waiting',CLAIMED:'Started',STAGED:'Waiting for a check',HELD:'Paused',
  PARKED:'Needs attention',ACCEPTED:'Ready',CANCELLED:'Cancelled',WITHDRAWN:'Closed'
}
const failures={
  bad_request:'Use a supported sample, job and selection.',
  bad_launcher:'The local Notes runtime could not be verified.',
  busy:'A local Notes operation is already running. Try status shortly.',
  stopped:'Notes processing is paused by a local stop flag.',
  unavailable:'This job or its verified files are unavailable. Check status.',
  missing_side:'There is no cited passage on that side of this change.',
  pending:'The job has no verified result yet. Check status before restarting.',
  timeout:'Notes took too long. Check status before retrying.'
}
const friendly={
  bad_request:'Choose a sample or check its status again.',
  bad_launcher:'Local Notes could not start safely.',
  busy:'Notes is working on another request. Check status shortly.',
  stopped:'Local Notes is paused.',
  unavailable:'That result is unavailable. Check status.',
  missing_side:'That version has no line for this change.',
  pending:'This result is still waiting. Check status before restarting.',
  timeout:'The wait ended. Check status before trying again.'
}

// SHA-256 of each permitted source tuple, independently pinned from the
// verified Notes fixture. Pins carry no fallback passages or simulated jobs.
const sourcePins={
  harbor:[
    ['0fcb24194f786470320bebca4f4bb8fbb8172c559a237a6b48f22488eed561bb',
      'f1fdb95cba67ffe100cb1aa37a37f6d8781af4f862f2e8df8584e0ffd739e264'],
    ['0f49333bf1f552addad7a40bd13e7260786d95125ea17ca8dfe9033aace92699',null],
    [null,'782e03dd47487216432ccc0f1d6a8aeea30bdc49b24ddc7a369819a549cea418']
  ],
  orchard:[
    ['e83e5f49e737230cb7d0f8bd5d29d1b93b159ecfff0cb17e76685acf9b5dce5f',
      '9b9a294bbc60374509f0c6cfbf71594857cd8e2db545995aa6f094cde6dcfb3d'],
    ['9532433197cd37b92cab72b9e057930d9fca293e49a0dc94c99c6c7748932146',null],
    [null,'0298299f4a79daa2d294320dd7f0b134f076e13877d4021136e813d06c4a0363']
  ]
}
const valid=ok=>{if(!ok)throw Error('Unverified Notes reply')}
const job=x=>typeof x==='string'&&x.length===19&&/^wo-[0-9a-f]{16}$/.test(x)
const digest=x=>typeof x==='string'&&x.length===64&&/^[0-9a-f]{64}$/.test(x)
const same=(a,b)=>a.length===b.length&&a.every((v,i)=>v===b[i])
const exact=(x,names)=>{
  const keys=names.split(' ')
  valid(x&&typeof x==='object'&&!Array.isArray(x)&&Object.keys(x).length===keys.length&&keys.every(k=>Object.hasOwn(x,k)))
}
const pickTwo=a=>Array.isArray(a)&&a.length===2&&a.every(x=>ids.includes(x))&&a[0]<a[1]
const title=x=>x[0].toUpperCase()+x.slice(1)
const sha=async text=>Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',new TextEncoder().encode(text))),
  byte=>byte.toString(16).padStart(2,'0')).join('')

// Snapshot bounded plain data before the first asynchronous hash. Reject
// accessors, prototypes, sparse lists, symbols and hidden fields.
function snapshot(raw){
  let nodes=0,chars=0
  function take(x,depth){
    valid(depth<=7&&++nodes<=180)
    if(x===null||typeof x==='boolean'||Number.isSafeInteger(x))return x
    if(typeof x==='string'){
      valid(x.length<=8192&&(chars+=x.length)<=24576&&!/[^\x20-\x7e\n]/.test(x))
      return x
    }
    valid(x&&typeof x==='object')
    const array=Array.isArray(x),proto=Object.getPrototypeOf(x)
    valid(array?proto===Array.prototype&&x.length<=8:proto===Object.prototype||proto===null)
    const keys=Reflect.ownKeys(x)
    valid(array?keys.length===x.length+1:keys.length<=12)
    const copy=array?[]:{}
    for(const key of keys){
      if(array&&key==='length')continue
      valid(typeof key==='string'&&(array?key===String(copy.length):/^[a-z][a-z_0-9]{0,30}$/.test(key)))
      const descriptor=Object.getOwnPropertyDescriptor(x,key)
      valid(descriptor?.enumerable&&Object.hasOwn(descriptor,'value'))
      copy[key]=take(descriptor.value,depth+1)
    }
    return Object.freeze(copy)
  }
  const data=take(raw,0)
  valid(JSON.stringify(data).length+1<=24576)
  return data
}

function identity(r){
  valid(job(r.job)&&pairs.includes(r.pair)&&Array.isArray(r.selected))
  valid(r.recipe==='compare'?r.selected.length===0:r.recipe==='checklist'&&pickTwo(r.selected))
}
function inventory(r){
  exact(r,'jobs')
  valid(Array.isArray(r.jobs))
  const known=new Set(),recipes=new Set()
  for(const card of r.jobs){
    exact(card,'job pair recipe selected state attempts verified')
    identity(card)
    const recipe=[card.pair,...card.selected].join('-')
    valid(!known.has(card.job)&&!recipes.has(recipe))
    known.add(card.job);recipes.add(recipe)
    valid(typeof card.state==='string'&&Object.hasOwn(states,card.state)&&card.verified===(card.state==='ACCEPTED'))
    valid(Number.isInteger(card.attempts)&&card.attempts>=(card.verified?1:0)&&card.attempts<=3)
  }
}
const tuple=s=>JSON.stringify([s.file,s.sha256,s.line,s.offset,s.length,s.text])
async function source(pair,id,side,s){
  const version=sides.indexOf(side)
  const pin=sourcePins[pair][ids.indexOf(id)][version]
  if(pin===null){valid(s===null);return}
  exact(s,'file sha256 line offset length text')
  valid(s.file===pair+'-v'+(version+1)+'.txt'&&digest(s.sha256))
  valid(Number.isInteger(s.line)&&s.line>=1&&s.line<=4096&&Number.isInteger(s.offset)&&s.offset>=0)
  valid(typeof s.text==='string'&&s.length===s.text.length&&s.length>0&&s.length<=512&&s.offset+s.length<=4096)
  valid(!/[\n<>\\]/.test(s.text)&&!s.text.includes('://')&&await sha(tuple(s))===pin)
}
async function report(r){
  exact(r,'job state verified pair recipe selected parent changes markdown markdown_sha256 receipt_sha256')
  identity(r)
  valid(r.verified===true&&r.state==='ACCEPTED'&&digest(r.markdown_sha256)&&digest(r.receipt_sha256))
  valid(r.recipe==='compare'?r.parent===null:job(r.parent)&&r.parent!==r.job)
  const wanted=r.selected.length?r.selected:ids
  valid(Array.isArray(r.changes)&&r.changes.length===wanted.length)
  const lines=['# '+titles[r.pair]+' / '+title(r.recipe),'','Synthetic fixture. Deterministic comparison. No model summary.',r.job]
  for(const [i,change] of r.changes.entries()){
    exact(change,'id kind before after')
    valid(change.id===wanted[i]&&change.kind===kinds[ids.indexOf(change.id)])
    lines.push('',(r.selected.length?'- [ ] ':'## ')+change.id+' '+change.kind)
    for(const side of sides){
      const s=change[side]
      await source(r.pair,change.id,side,s)
      if(s)lines.push('','    '+title(side)+'  '+s.text,'','    '+s.file+' L'+s.line+' / byte '+s.offset+' + '+s.length,
        '    SHA-256 '+s.sha256)
    }
  }
  valid(r.markdown===lines.join('\n')+'\n'&&await sha(r.markdown)===r.markdown_sha256)
}
function parentOf(r,parent){
  valid(parent?.recipe==='compare'&&parent.verified===true&&parent.state==='ACCEPTED'&&
    parent.job===r.parent&&parent.pair===r.pair&&r.recipe==='checklist')
}
function matches(r,card){
  valid(card?.verified===true&&card.state==='ACCEPTED'&&card.job===r.job&&card.pair===r.pair&&
    card.recipe===r.recipe&&same(card.selected,r.selected))
  if(Object.hasOwn(card,'receipt_sha256')){
    valid(r.receipt_sha256===card.receipt_sha256&&r.markdown_sha256===card.markdown_sha256&&r.parent===card.parent)
  }
}

// Context is the last accepted report or history row captured by that control.
// Reopening a checklist also requires the matching verified comparison.
export async function checkNotesReply(request,reply,card,parent){
  const data=snapshot(reply)
  valid(request.schema===schema&&data?.schema===schema&&data.fixture===true&&data.activation===false&&
    data.production_admission==='BLOCKED'&&data.model_calls===0)
  const header='schema fixture activation production_admission model_calls ok '
  if(data.ok===false){
    exact(data,header+'error message')
    valid(typeof data.error==='string'&&Object.hasOwn(failures,data.error)&&data.message===failures[data.error])
    return data
  }
  exact(data,header+'action result')
  valid(data.ok===true&&request.action===data.action)
  const r=data.result
  if(data.action==='status'||data.action==='restart')inventory(r)
  else if(data.action==='cite'){
    exact(r,'job verified change side source')
    valid(card?.verified===true&&r.job===request.job&&r.job===card.job&&r.verified===true&&
      r.change===request.change&&ids.includes(r.change)&&r.side===request.side&&sides.includes(r.side))
    const expected=card.changes.find(c=>c.id===r.change)?.[r.side]
    valid(expected&&r.source)
    await source(card.pair,r.change,r.side,r.source)
    valid(tuple(expected)===tuple(r.source))
  }else{
    await report(r)
    if(data.action==='compare')valid(r.recipe==='compare'&&r.pair===request.pair)
    else if(data.action==='open'){
      valid(r.job===request.job)
      matches(r,card)
      if(r.recipe==='checklist')parentOf(r,parent)
    }else{
      valid(data.action==='checklist'&&r.parent===request.job&&Array.isArray(request.selected)&&request.selected.length===2&&
        request.selected.every(id=>ids.includes(id))&&same(r.selected,request.selected.slice().sort()))
      parentOf(r,card)
    }
  }
  return data
}

const caption=r=>titles[r.pair]+' · '+(r.recipe==='compare'?'Comparison':'Checklist · '+r.selected.join(' + '))
const summary=t=>el('summary',{},t)
const heading=t=>el('h4',{tabIndex:-1},t)
const tag=t=>el('span',{className:'liveTag'},t)

// General-purpose, arbitrary (non-fixture) comparison preview. Preserves each
// side's original quote and its citation (file / line / byte / length) beside
// the change so the source stays visible. Returns a DOM section the host can
// place inside any finite container.
export function buildGeneralComparisonPreview(comparison){
  const changes=Array.isArray(comparison&&comparison.changes)?comparison.changes:[]
  const panels=changes.map(c=>{
    const side=(s,name)=>{
      const parts=[el('strong',{},name[0].toUpperCase()+name.slice(1))]
      if(s&&typeof s.text==='string')parts.push(p(s.text,'liveQuote'))
      else parts.push(p('〈no passage cited on this side〉','quiet'))
      if(s&&typeof s.file==='string')parts.push(p((s.file||'')+(s.line!=null?' · line '+s.line:'')+(s.offset!=null?' · byte '+s.offset:'')+(s.length!=null?' · '+s.length+' chars':''),'quiet'))
      return el('div',{className:'liveCitation'},...parts)
    }
    return el('article',{className:'liveChange'},
      el('strong',{},(c.id||'change')+' · '+(c.kind||'change')),
      side(c.before,'before'),
      side(c.after,'after'))
  })
  return el('section',{className:'generalComparisonPreview'},
    ...(panels.length?panels:[p('No changes to preview.','quiet')]))
}
class NoteFailure extends Error{}

export function liveNotes({send,insert,signal}={}){
  const root=el('section',{id:'workNotesLive','aria-label':'Pantheon Notes'})
  if(typeof send!=='function'||typeof insert!=='function'){root.hidden=true;return root}
  const message=el('p',{className:'liveMessage',role:'status','aria-live':'polite','aria-atomic':'true'})
  const display=el('div',{className:'liveDisplay'})
  const controls=el('fieldset',{'aria-label':'Sample notes'})
  const restart=el('details',{className:'liveRestart'},summary('Restart sample work'),
    p('Try unfinished comparisons and checklists again, and check completed ones for both samples. Your draft stays as it is.'))
  let busy=false
  const announce=(type,text)=>{
    message.textContent=text
    message.className='liveMessage'+(type==='failure'?' liveProblem':'')
    if(typeof signal==='function')signal(type,text)
  }
  function present(...nodes){
    display.replaceChildren(...nodes)
    return nodes[0]
  }
  async function request(action,fields={},card,parent){
    if(!root.isConnected)throw Error('Closed')
    const packet=Object.freeze({schema,action,...fields})
    let timer
    try{
      const reply=await Promise.race([send(packet),new Promise((_,reject)=>{
        timer=setTimeout(()=>reject(new NoteFailure(friendly.timeout)),195000)
      })])
      const checked=await checkNotesReply(packet,reply,card,parent)
      if(!root.isConnected)throw Error('Closed')
      if(!checked.ok)throw new NoteFailure(friendly[checked.error])
      return checked.result
    }finally{clearTimeout(timer)}
  }
  // Only one operation may own this view. Discard a late response after
  // navigation, including between a checklist and its comparison check.
  function action(label,waiting,run,cls=''){
    const control=button(label,async()=>{
      if(busy||control.disabled||!control.isConnected||!root.isConnected)return
      busy=true
      controls.disabled=true
      controls.setAttribute('aria-busy','true')
      restart.open=false
      let focus
      try{
        announce('think',waiting)
        focus=await run()
      }catch(error){
        if(root.isConnected){
          display.replaceChildren()
          announce('failure',error instanceof NoteFailure?error.message:'Notes could not check this result. Try Check status.')
          focus=status
        }
      }finally{
        busy=false
        controls.disabled=false
        controls.setAttribute('aria-busy','false')
        if(root.isConnected&&(document.activeElement===document.body||root.contains(document.activeElement))){
          const target=focus||control
          if(target.isConnected)target.focus()
        }
      }
    },cls)
    return control
  }
  async function reopen(card,parent){
    const result=await request('open',{job:card.job},card,parent)
    if(result.recipe==='compare')return [result,null]
    const original=await request('open',{job:parent.job},parent)
    parentOf(result,original)
    return [result,original]
  }
  function history(result){
    const jobs=result.jobs
    const list=el('ul',{className:'liveJobs'})
    for(const card of jobs){
      const parent=card.recipe==='checklist'?
        jobs.find(r=>r.recipe==='compare'&&r.verified&&r.pair===card.pair):null
      const entry=el('li',{},el('div',{},el('strong',{},caption(card)),p(states[card.state],'quiet')))
      if(card.verified){
        if(card.recipe==='checklist'&&!parent)entry.append(p('Original comparison unavailable.','quiet'))
        else{
          const open=action('Open','Checking saved sample…',async()=>show(...await reopen(card,parent)))
          open.setAttribute('aria-label','Open '+caption(card))
          entry.append(open)
        }
      }
      list.append(entry)
    }
    announce('explain',jobs.length?jobs.length+' saved '+(jobs.length===1?'entry.':'entries.'):'No saved samples yet.')
    return present(heading('Saved samples'),jobs.length?list:p('Choose Harbor or Orchard to start a comparison.'))
  }
  function changePanel(r,c,checks,choose){
    const panel=el('article',{className:'liveChange'})
    const name=c.id+' · '+c.kind
    if(r.recipe==='compare'){
      const input=el('input',{type:'checkbox','aria-label':'Select '+c.id+' '+c.kind})
      input.onchange=()=>choose(input,c.id)
      checks.set(c.id,input)
      panel.append(el('label',{},input,el('strong',{},name)))
    }else panel.append(el('strong',{},name))
    const info=el('div',{className:'liveCitation'})
    const links=row()
    for(const side of sides){
      const src=c[side]
      if(!src)continue
      panel.append(p(title(side),'liveSide'),p(src.text,'liveQuote'))
      const read=action(title(side)+' source','Checking '+c.id+' '+side+'…',async()=>{
        const result=await request('cite',{job:r.job,change:c.id,side},r)
        const s=result.source
        const note=el('p',{className:'liveLine',tabIndex:-1},s.file+' · line '+s.line)
        info.replaceChildren(note,p(s.text,'liveQuote'),p('Byte '+s.offset+' · '+s.length+' characters','quiet'),
          el('details',{},summary('Source fingerprint'),p('SHA-256 '+s.sha256)))
        announce('explain',c.id+' · '+title(side)+' source checked.')
        return note
      })
      read.setAttribute('aria-label',c.id+' '+side+' source')
      links.append(read)
    }
    panel.append(links,info)
    return panel
  }
  function show(r,parent){
    const comparison=r.recipe==='compare'
    const selected=new Set(),checks=new Map()
    const cards=el('div',{className:'liveChanges'})
    const count=el('span',{'aria-live':'polite'},'0 of 2 selected')
    const make=action('Create checklist','Checking the two selected changes…',async()=>{
      const choices=Object.freeze(ids.filter(id=>selected.has(id)))
      valid(comparison&&pickTwo(choices))
      const next=await request('checklist',{job:r.job,selected:choices},r)
      return show(next,r)
    },'primary')
    make.disabled=true
    function choose(input,id){
      if(busy||!input.isConnected)return
      if(input.checked&&selected.size<2)selected.add(id)
      else if(!input.checked)selected.delete(id)
      for(const [key,box] of checks){
        box.checked=selected.has(key)
        box.disabled=!box.checked&&selected.size===2
      }
      count.textContent=selected.size+' of 2 selected'
      make.disabled=selected.size!==2
    }
    for(const c of r.changes)cards.append(changePanel(r,c,checks,choose))
    const add=action('Add to draft','Checking the saved copy…',async()=>{
      const [current]=await reopen(r,parent)
      if(!root.isConnected)return
      let accepted=false
      try{accepted=(await insert(current.markdown))!==false}catch{}
      if(root.isConnected)announce(accepted?'explain':'failure',accepted?
        'Added an editable copy. Undo removes this addition.':'Work could not add this copy. Check the draft length.')
    })
    const options=comparison?row(count,make):
      row(action('Open original comparison','Checking the original comparison…',async()=>show(...await reopen(parent))))
    const original=el('details',{},summary('Original report and fingerprints'),
      el('pre',{tabIndex:0,'aria-label':'Saved report'},r.markdown),
      p('Report SHA-256 '+r.markdown_sha256),p('Receipt SHA-256 '+r.receipt_sha256))
    const instructions=comparison?'Choose two changes for a checklist. Select a source to check its line.':
      'These two changes match the original comparison.'
    announce(comparison?'compare':'explain',caption(r)+' checked.')
    return present(heading(caption(r)),p(instructions,'quiet'),cards,options,original,
      row(add,p('Checks the original again. Edits stay in your draft.','quiet')))
  }

  const compare=pair=>action('Compare '+titles[pair],'Comparing '+titles[pair]+' samples…',
    async()=>show(await request('compare',{pair})),'primary')
  const status=action('Check status','Checking saved samples…',async()=>history(await request('status')))
  restart.append(action('Restart samples','Checking both samples and retrying unfinished work…',
    async()=>history(await request('restart'))))
  controls.append(row(...pairs.map(compare),status),restart,display)
  root.append(row(h('Pantheon Notes'),tag('Local samples')),
    p('Compare two versions of a sample. Only Harbor and Orchard are available.','quiet'),message,controls)
  return root
}
