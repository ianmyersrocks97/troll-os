import {el,button,row,p,h,say,fileActionsAllowed,fileButton,download} from './controls.mjs'
import {files,review} from './work-model.mjs'
import {byteLimit,decodeCopy,compareCopies,resolveCopies,reviewedEdit} from './work-compare.mjs'

// A picker grants one read. Nothing holds a path, handle or permission.
export function copyPicker(label,accept,read,onError=say){
  const pick=el('input',{type:'file',accept,hidden:true,'aria-label':label})
  let busy=false
  const trigger=fileButton(label,()=>{if(!busy)pick.click()})
  if(!fileActionsAllowed())return {node:trigger,trigger}
  pick.onchange=async()=>{
    const file=pick.files?.[0]
    if(!file||busy||trigger.disabled||!fileActionsAllowed())return
    busy=true
    try{
      const finish=read()
      if(file.size>byteLimit)throw Error('File is too large. Choose up to 32,000 characters.')
      const decoded=decodeCopy(new Uint8Array(await file.arrayBuffer()))
      if(pick.isConnected)finish(decoded)
    }catch(error){
      if(pick.isConnected)onError(error instanceof TypeError||error instanceof DOMException?
        'Could not read that file.':error.message)
    }finally{pick.value='';busy=false}
  }
  return {node:row(trigger,pick),trigger}
}

function version(label,value){
  const visible=value&&!value.trim()?JSON.stringify(value):value
  return el('div',{className:'workVersion'},el('strong',{},label),
    value?el('pre',{tabIndex:0,dir:'auto'},visible):p('Empty','quiet'))
}

const descriptions={mine:'Your edit',file:'File change',same:'Same edit',conflict:'Conflict'}

export function editorHandoff({mode,doc,accept,run,remember}){
  const file=files[mode]
  const shell=el('details',{id:'workHandoff'},el('summary',{},'Compare with T3 Code or another editor'))
  const status=el('p',{className:'quiet',role:'status'})
  const output=el('div',{id:'workComparison'})
  const note=text=>{status.textContent=text;say(text)}
  if(!fileActionsAllowed()){
    shell.append(p('File transfer is unavailable in this offline Android build. Save on device still works when storage is available.','quiet'),
      row(fileButton('Download editor copy'),fileButton('Choose original'),fileButton('Compare edited file')))
    return {shell,refresh(){}}
  }

  // Copies are memory-only. Save on device persists just the selected draft.
  const session=doc.exchange??={base:null,comparison:null,choices:[]}
  let serial=0,refresh=()=>{}
  const baseline=el('details',{},el('summary',{},'Read the original copy'))
  const editorCopy=fileButton('Download editor copy',()=>{
    ++serial
    download(file.name,doc.text,file.mime)
    setOriginal(doc.text)
    note('Requested '+file.name+'. Keep the original and save your edits in a separate file.')
    remember('Requested editor copy of '+file.name)
  })
  function reader(fn,replacingOriginal=false){
    return ()=>{
      const id=++serial
      // A malformed or late second selection must never leave the previous
      // file's apply button active under a newly reported error.
      setOriginal(replacingOriginal?null:session.base)
      status.textContent='Reading the selected file…'
      return text=>{if(id===serial)fn(text)}
    }
  }
  const original=copyPicker('Choose original',accept,reader(text=>{
    setOriginal(text)
    remember('Chose an original for comparison')
    note('Original ready. Choose the edited version next. Your draft has not changed.')
  },true),note)
  const compare=copyPicker('Compare edited file',accept,reader(text=>compareWith(text)),note)
  const reset=button('Clear comparison',()=>{
    ++serial
    setOriginal(null)
    note('Comparison cleared. Your draft and files are unchanged.')
  })
  const actions=row(editorCopy,original.node,compare.node,reset)
  function setOriginal(text){
    session.base=text
    session.comparison=null
    session.choices=[]
    show()
  }
  function compareWith(text){
    session.comparison=compareCopies(session.base,doc.text,text)
    session.choices=[]
    remember('Compared an edited copy with this draft')
    show()
    note('Review the differences below. Nothing has been applied.')
  }
  shell.append(
    p('Use an editor beside this desk. T3 Code runs separately. No app opens and no text is sent.'),
    el('ol',{},
      el('li',{},'Download '+file.name+' into a folder you choose.'),
      el('li',{},'Open the folder yourself in T3 Code or another editor. Save the edited file under a second name.'),
      el('li',{},'Compare the edited file here. Choose original first if you reopened this desk.')),
    p('Only the draft you save survives a reload. Keep both UTF-8 files to compare again.','quiet'),
    actions,status,baseline,output)
  function show(){
    const {comparison:plan,choices,base}=session
    const ready=base!==null
    compare.trigger.disabled=!ready
    reset.hidden=!ready
    baseline.hidden=!ready
    baseline.querySelector('pre')?.remove()
    if(ready)baseline.append(el('pre',{tabIndex:0,dir:'auto'},base||'(empty)'))
    status.textContent=ready?'Original ready for comparison.':'Start with a download or choose an original file.'
    refresh=()=>{}
    output.replaceChildren()
    if(!plan)return
    shell.open=true
    const conflicts=plan.groups.filter(g=>g.kind==='conflict').length
    const multiple=conflicts>1
    const summary=el('p',{role:'status',id:'workDecision'})
    const result=el('pre',{id:'workProposed',tabIndex:0,dir:'auto','aria-label':'Proposed text'})
    const apply=button('Apply reviewed changes',()=>{
      if(session.comparison!==plan||plan.mine!==doc.text)return refresh()
      const ok=run('Apply reviewed changes',current=>reviewedEdit(plan,choices,current),'compare')
      if(ok){
        ++serial
        session.comparison=null
        session.choices=[]
        show()
        note('Changes applied to the draft. Undo restores your previous copy. Save on device to keep it.')
      }
    },'primary')
    const recheck=button('Compare again',()=>compareWith(plan.file))
    const dismiss=button('Close review',()=>{
      ++serial
      session.comparison=null
      session.choices=[]
      show()
      note('Review closed. No changes were made.')
    })
    const decisions=[]
    const keepAll=button('Keep mine for all conflicts',()=>{
      for(const {i} of decisions)choices[i]='mine'
      paint()
    })
    const changed=el('details',{},el('summary',{},'Read independent changes'))
    const overlaps=el('div',{className:'workConflicts'})
    let count=0
    for(const [i,g] of plan.groups.entries()){
      const label=descriptions[g.kind]+' · line '+g.line+' · column '+g.column
      const group=el('section',{className:'workChange','aria-label':label},
        el('strong',{},label),el('div',{className:'workVersions'},
          version('Original',g.original),version('My draft',g.mine),version('Edited file',g.file)))
      if(g.kind!=='conflict'){changed.append(group);count++;continue}
      const decision=row()
      for(const [value,label] of [['mine','Keep mine'],['file','Use file']]){
        const b=button(label,()=>{choices[i]=value;paint()})
        decisions.push({i,b,value})
        decision.append(b)
      }
      group.append(decision)
      overlaps.append(group)
    }
    function paint(){
      const {next,ranges,pending}=resolveCopies(plan,choices)
      for(const {i,b,value} of decisions)b.setAttribute('aria-pressed',String(choices[i]===value))
      let pos=0
      const content=document.createDocumentFragment()
      for(const [start,end] of ranges){
        content.append(next.slice(pos,start),el('mark',{},next.slice(start,end)))
        pos=end
      }
      content.append(next.slice(pos))
      result.replaceChildren(content)
      let problem=''
      try{review(mode,next)}catch(error){problem=error.message}
      const unchanged=next===plan.mine
      const message=pending?pending+' unresolved. Pick a version for every conflict.':
        problem?'Cannot apply. '+problem:unchanged?'No changes to your draft.':
        !next?'Applying this file will empty the draft. Undo restores it.':'Ready to apply. Only this draft will change.'
      refresh=()=>{
        const stale=plan.mine!==doc.text
        recheck.hidden=!stale
        apply.disabled=stale||!!problem||!!pending||unchanged
        summary.textContent=stale?'Your draft changed. Compare again to review the latest edits.':message
        summary.classList.toggle('workWarning',stale||!!problem||!!pending||!next)
        keepAll.disabled=stale
        for(const {b} of decisions)b.disabled=stale
      }
      refresh()
    }
    output.append(h('File review'),
      p(plan.groups.length+' change group'+(plan.groups.length===1?'':'s')+' · '+
        conflicts+' conflict'+(conflicts===1?'':'s')+'. Locations refer to the original.','quiet'))
    if(plan.whole)output.append(p('Many edits. Review the whole document as one change.','workWarning'))
    if(count){
      changed.firstChild.textContent='Read independent changes ('+count+')'
      changed.open=!conflicts&&count<=4
      output.append(changed)
    }
    if(conflicts){
      output.append(p('Overlapping changes keep your text in the preview until you choose.'),overlaps)
      if(multiple)output.append(keepAll)
    }
    output.append(h('Proposed text'),result,summary,row(recheck,apply,dismiss))
    paint()
  }
  show()
  return {shell,refresh:()=>refresh()}
}
