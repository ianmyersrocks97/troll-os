import {el,button,row,p,h,say,choice,fileButton,fileActionsAllowed,download,store,restored} from './controls.mjs'
import {files,limit,review,difference,editRule,toggleTask,readDrafts} from './work-model.mjs'
import {copyPicker,editorHandoff} from './work-handoff.mjs'
import {paper,fly} from './work-ink.mjs'
import {previewInto} from './work-preview.mjs'
import {trialCard} from './work-trials.mjs'
import {liveNotes} from './notes-live.mjs'
import {restMarkdown} from './rest.mjs'

const source=__NOTES__
if(source.schema!=='g1-notes-view-v1'||source.truth!=='verified-fixture'||source.model_calls!==0)throw Error('Unsupported Notes evidence')

const stages=[['Read','head','<##>'],['Edit','craft','{==}'],['Check','overseer','##+##'],['Report','messenger','-**-']]
const help={
  notes:'Try “append Pack a bag”, “title Friday”, “checklist” or “brief”. Brief replaces this draft with cited tasks from the selected sample.',
  card:'Try “replace Night ferry -> Dawn ferry” or “restore example”. Edit the JSON directly to change the form.',
  game:'Try “replace * -> .” or “restore example”. Edit the map directly to move the lanterns.',
}

function push(list,entry){
  list.push(entry)
  if(list.length>40)list.shift()
}

function createFile(text){
  return {text,undo:[],redo:[],log:[],talk:[],route:[],lastEdit:-Infinity}
}

export function editor(coordinator){
  let index=0,view='compare',selected='notes'
  const docs=Object.fromEntries(Object.entries(files).map(([key,file])=>[key,createFile(file.start)]))
  const saved=restored('draft',readDrafts,{})
  for(const [key,value] of Object.entries(saved))docs[key].text=value
  function render({state,signal,navigate}){
    const mode=selected,doc=docs[mode],file=files[mode],notes=mode==='notes'
    const pair=source.pairs[index],report=pair[view]
    doc.lastEdit=-Infinity

    const area=el('textarea',{id:'draft',value:doc.text,maxLength:limit,'aria-label':'Working copy',
      placeholder:'Write here or load a sample.',spellcheck:false,autocapitalize:'off',autocomplete:'off'})
    const ink=paper(area,mode==='card')
    const cursor=el('output',{id:'workCursor','aria-label':'Cursor position'})
    const preview=el('div',{id:'preview',tabIndex:0,'aria-label':'Preview'})
    const history=el('div',{id:'activity'})
    const talk=el('div',{id:'workTranscript',role:'log',tabIndex:0,'aria-label':'Local conversation','aria-live':'polite'})
    const ask=el('input',{id:'workAsk','aria-label':'Ask for a local edit',maxLength:480,
      autocomplete:'off',autocapitalize:'off',spellcheck:false,placeholder:notes?'append Call Alex':'replace old -> new'})
    const route=el('ol',{id:'workRoute','aria-label':'Local work steps'})
    const routeLabel=el('span',{id:'routeLabel'})
    const undoBtn=button('Undo',()=>travel(doc.undo,doc.redo,'Undo'))
    const redoBtn=button('Redo',()=>travel(doc.redo,doc.undo,'Redo'))
    const save=button('Save on device',()=>{
      const latest=restored('draft',readDrafts,{})
      if(store('draft',{format:'work-drafts-v1',...latest,[mode]:doc.text})){
        doc.lastEdit=-Infinity
        remember('Saved locally')
        signal('progress','Saved on this device.',{value:1})
        say('Saved. Reopen '+file.label+' in Work to read this draft.')
      }else say(fileActionsAllowed()?'Storage unavailable. Export a copy to keep your work.':
        'Storage unavailable. Your draft is only in memory. File transfer is disabled.')
    },'primary')
    const exportFile=fileButton('Export .'+file.name.split('.').pop(),()=>{
      download(file.name,doc.text,file.mime)
      remember('Requested export of '+file.name)
    })

    function remember(action){
      if(action)push(doc.log,action)
      history.replaceChildren(...doc.log.slice().reverse().map(s=>p('> '+s,'quiet')))
      if(!doc.log.length)history.append(p('No edits yet.','quiet'))
    }
    function updateCursor(){
      const lines=area.value.slice(0,area.selectionStart).split('\n')
      cursor.textContent='Ln '+lines.length+' · Col '+(Array.from(lines.at(-1)).length+1)
    }
    function refresh(){
      if(area.value!==doc.text)area.value=doc.text
      ink.tint()
      undoBtn.disabled=!doc.undo.length
      redoBtn.disabled=!doc.redo.length
      handoff.refresh()
      updateCursor()
      previewInto(preview,mode,doc.text,signal,line=>{
        const scroll=preview.scrollTop
        run('Toggle task on line '+(line+1),value=>toggleTask(value,line))
        preview.scrollTop=scroll
        preview.querySelector('#task-'+line)?.focus({preventScroll:true})
      },coordinator)
    }
    function describe(){
      const done=doc.route.filter(s=>!s.error).length
      routeLabel.textContent=doc.route.length?'Last request · '+done+'/4':'Local rules · no model'
      route.replaceChildren(...stages.map(([step,role,icon],i)=>{
        const result=doc.route[i]
        return el('li',{className:result?.error?'failed':result?'done':'waiting'},
          el('strong',{},el('span',{'aria-hidden':'true'},icon+' '),step),
          el('small',{},state.look.names[role]),
          p(result?.detail||(doc.route.some(s=>s.error)?'Skipped':'Waiting'),'stepNote'))
      }))
    }
    function logLine(text,user){
      const entry=p('','workLine '+(user?'workUser':'workReply'))
      entry.append(el('span',{'aria-hidden':'true'},user?'>> ':'> '),text)
      talk.append(entry)
      while(talk.childElementCount>40)talk.firstChild.remove()
      talk.scrollTop=talk.scrollHeight
      return entry
    }
    function converse(text,user=false){
      push(doc.talk,{text,user})
      const entry=logLine(text,user)
      if(user)fly(text,entry,true)
      else if(!state.reduced)setTimeout(()=>fly(text,entry,false),400)
    }
    function replace(next,action,manual=false){
      if(next===doc.text)return false
      if(next.length>limit)throw Error('This draft can hold 32,000 characters.')
      const now=performance.now()
      if(!manual||now-doc.lastEdit>600){
        push(doc.undo,doc.text)
        remember(action)
      }
      doc.lastEdit=manual?now:-Infinity
      doc.redo.length=0
      doc.text=next
      return true
    }
    function travel(from,to,label){
      if(!from.length)return
      ink.clear()
      doc.lastEdit=-Infinity
      push(to,doc.text)
      doc.text=from.pop()
      remember(label);refresh()
      converse(label+' complete. The preview now follows the restored copy.')
      signal('history',label+' complete.')
      say(label+' complete.')
    }

    // Read, propose, check, then commit as one undoable change. Only completed
    // work advances the signal. The route keeps the outcome of the last request.
    function run(request,propose,type=notes?'explain':mode==='card'?'code':'game',sampleRead=false){
      if(!area.isConnected)return
      ink.clear()
      doc.lastEdit=-Infinity
      doc.route=[]
      converse(request,true)
      const step=detail=>{
        doc.route.push({detail})
        signal('steps',detail,{value:doc.route.length/4})
      }
      try{
        const before=doc.text
        const fromSource=notes&&(sampleRead||request.toLowerCase()==='brief')
        step(fromSource?pair.title+' · HIVE fixture':file.name+' · '+Array.from(before).length+' characters')
        const result=propose?propose(before):editRule(mode,before,request,pair)
        const changed=result.next!==before
        step(changed?result.action:'No edits needed')
        const summary=review(mode,result.next)
        step(summary)
        if(changed){
          replace(result.next,result.action)
          refresh()
          ink.highlight(result.ranges||difference(before,result.next))
        }else remember(result.action+' · unchanged')
        const status=changed?'Updated '+file.name:'Checked without editing'
        step(status)
        converse((changed?result.action+'. ':'')+summary)
        say(changed?'You can undo this edit.':summary)
        signal(type,status)
      }catch(error){
        doc.route.push({detail:error.message,error:true})
        remember('Stopped at '+stages[doc.route.length-1][0]+' · '+error.message)
        converse(error.message)
        signal('failure','Draft unchanged.')
        say(error.message)
      }
      describe()
      return doc.route.length===4&&!doc.route.some(step=>step.error)
    }
    area.oninput=event=>{
      ink.clear()
      const manual=['insertText','deleteContentBackward','deleteContentForward','insertCompositionText'].includes(event.inputType)
      replace(area.value,'Hand edit',manual)
      refresh()
      signal('listen','Editing a local copy.')
      say('')
    }
    area.onselect=area.onkeyup=area.onclick=updateCursor
    area.onkeydown=e=>{
      ink.clear()
      if(!(e.ctrlKey||e.metaKey))return
      const key=e.key.toLowerCase()
      if(key==='z'||key==='y'){
        e.preventDefault()
        ;(e.shiftKey||key==='y'?redoBtn:undoBtn).click()
      }
      if(key==='s'){e.preventDefault();(notes||!fileActionsAllowed()?save:exportFile).click()}
    }

    const modes=row(...Object.entries(files).map(([key,item])=>{
      const tab=button(item.label,()=>{
        if(selected===key)return
        selected=key
        navigate('work')
        if(key==='game')signal('game','Collect the lanterns. Edit the map to change the route.')
      })
      tab.setAttribute('aria-pressed',String(key===mode))
      return tab
    }))
    modes.classList.add('workModes')
    const sample=el('div',{className:'workSources'},
      choice('Sample',pair.id,source.pairs.map(x=>[x.id,x.title]),v=>{index=source.pairs.findIndex(x=>x.id===v);navigate('work')}),
      choice('Result',view,[['compare','Comparison'],['checklist','Checklist']],v=>{view=v;navigate('work')}),
      button('Load sample',()=>run('Load '+pair.title+' '+view,
        ()=>({next:report.markdown,action:'Loaded '+pair.title+' '+view}),view==='compare'?'compare':'explain',true)),
      button('Build brief',()=>run('brief')))
    const reference=el('details',{},el('summary',{},'Read verified source and citations'),
      p('Saved HIVE fixture · Deterministic comparison · No model calls','quiet'),
      el('pre',{},report.markdown),p('Archive SHA-256 '+report.artifact,'quiet'))
    const provenance=el('details',{},el('summary',{},'How this sample was made'),
      p('Read two files → local retrieval'),p('Compare changes → deterministic rules'),
      p('Check citations → independent byte checks'),p('Save and reopen → HIVE'),
      p('The original receipt stays unchanged. Build brief uses all changes in the selected pair.','quiet'))
    const accept=notes?'.md,.txt,.json,.js,.css,.html':mode==='card'?'.json':'.txt'
    const open=copyPicker('Open text file',accept,()=>{
      const atRead=doc.text
      return text=>{
        if(atRead!==doc.text)return say('Your draft changed while opening the file. Choose it again to continue.')
        run('Open text file',()=>({next:text,action:'Opened a text file'}),'code')
      }
    }).node
    const handoff=editorHandoff({mode,doc,accept,run,remember})
    const prompt=el('form',{id:'workPrompt',autocomplete:'off'},ask,el('button',{type:'submit'},'Run'))
    prompt.onsubmit=e=>{
      e.preventDefault()
      const request=ask.value.trim()
      if(!request)return ask.focus()
      ask.value=''
      if(request.toLowerCase()==='undo'||request.toLowerCase()==='redo'){
        converse(request,true)
        const target=request.toLowerCase()==='undo'?undoBtn:redoBtn
        if(target.disabled)converse('Nothing to '+request.toLowerCase()+'.')
        else target.click()
      }else run(request)
    }
    const commands=el('details',{},el('summary',{},'Commands'),
      p(help[mode]),p('Use “replace old -> new” for the first exact match. “check”, “undo” and “redo” work here too.'),
      p('Only these rules run. This conversation stays in memory until reload.','quiet'))
    const talkPanel=el('section',{className:'workTalk'},h('Conversation'),talk,prompt,
      row(button('Check draft',()=>run('check')),notes?button('Make checklist',()=>run('checklist')):button('Restore example',()=>run('restore example'))),
      commands)
    const editPanel=el('section',{className:'workBody'},
      el('div',{className:'workHead'},h(file.name),cursor),ink.frame,
      row(undoBtn,redoBtn,save,exportFile,open),
      ...(!fileActionsAllowed()?[p('File transfer is unavailable in this offline Android build.','quiet')]:[]))
    const viewPanel=el('section',{className:'workView'},h('Live preview'),preview)
    const routeHead=el('div',{className:'workHead'},h('Task routing'),routeLabel)
    const jump=el('nav',{className:'workJump','aria-label':'Workspace shortcuts'},
      ...[['Ask',ask],['Edit',area],['Preview',preview]].map(([label,node])=>button(label,()=>{
        node.scrollIntoView({block:'center'})
        node.focus({preventScroll:true})
      })))
    const desk=el('div',{id:'workDesk'},modes,jump,...(notes?[sample]:[
      p(mode==='game'?'Map key   @ runner   # ledge   * lantern   ^ spikes   > exit   . air':'Edit the ticket below. Save on device to reopen your version.','quiet')
    ]),el('div',{id:'editGrid'},talkPanel,editPanel,viewPanel),
      handoff.shell,
      routeHead,route,el('details',{},el('summary',{},'Edit history'),history),
      ...(notes?[reference,provenance,trialCard(pair)]:[]),
      p('Local rules only. Imported text never runs as code. T3 Code runs separately.','quiet'))

    if(__NOTES_DESKTOP__&&notes&&typeof window.hexGenieSample==='function'){
      const insert=text=>area.isConnected&&run('Add checked sample to draft',before=>({
        next:before+(before?'\n\n':'')+text,
        action:'Added an editable copy of the checked sample'
      }),'explain')
      const local=liveNotes({send:window.hexGenieSample,insert,signal})
      desk.querySelector('#editGrid').after(local)
      jump.append(button('Run samples',()=>{
        local.scrollIntoView({block:'start'})
        local.querySelector('button')?.focus({preventScroll:true})
      }))
    }
    desk.dataset.file=mode
    if(!doc.talk.length)push(doc.talk,{text:notes?'Tell me a line to add with “append”, or load a sample and build a brief.':help[mode],user:false})
    for(const entry of doc.talk)logLine(entry.text,entry.user)
    requestAnimationFrame(()=>{talk.scrollTop=doc.talk.length===1?0:talk.scrollHeight})
    describe();refresh();remember()
    if(doc.reviewRange){
      ink.highlight([doc.reviewRange])
      doc.reviewRange=null
      area.setSelectionRange(doc.text.length,doc.text.length)
      area.scrollTop=area.scrollHeight
    }
    return [desk]
  }
  // Rest supplies only rechecked synthetic proposals. It never receives the
  // draft, current cursor, edit history or saved contents from this editor.
  render.appendRest=rows=>{
    const text=restMarkdown(rows),doc=docs.notes
    const at=doc.text.length+(doc.text.length?2:0)
    if(at+text.length>limit)throw Error('Not enough room in Notes.')
    push(doc.undo,doc.text)
    doc.text+=(doc.text.length?'\n\n':'')+text
    doc.reviewRange=[at,doc.text.length]
    doc.redo.length=0
    doc.lastEdit=-Infinity
    doc.route=[]
    push(doc.log,'Appended '+rows.length+' reviewed sample items')
    push(doc.talk,{text:'Appended the kept sample items. Undo removes this addition.',user:false})
    selected='notes'
  }
  return render
}
