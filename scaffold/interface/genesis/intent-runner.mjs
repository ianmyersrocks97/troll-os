// One local proposal and result surface for the plain desk and the spatial room.
// It sits by the prompt. The workspace's #notice is hidden when the desk is home.
import {$,button,download,el,h,p,row} from './controls.mjs'
import {versionsView} from './creation-history.mjs'
import {modelView} from './model-view.mjs'
import {toolPicker,attachmentTray} from './tool-picker.mjs'

const previewable=/^(text\/(plain|csv)|application\/json|image\/(png|webp|gif|jpeg)|audio\/(wav|mpeg)|video\/mp4|model\/gltf-binary)$/

const examples=[
  ['3D model','Make a 3D blue rose with 21 petals'],
  ['Illustration','Draw a 2D coral rose with 18 petals'],
  ['3D part','Make a blue 120 by 80 by 8 mm mounting plate with four 6 mm holes'],
  ['Film','Make a 5 second movie of a gold rose'],
  ['Game','Build a game about a purple rose'],
  ['Music','Create a dreamy instrumental loop at 88 BPM for 12 seconds'],
  ['Document','Make a PDF called Garden notes: Three blue roses bloomed this morning.'],
  ['Summary','Summarize this note: Blue petals stay. Gold petals change.']
]

export function createIntentRunner(coordinator,navigate,state={}){
  const box=el('section',{id:'genieResult',hidden:true,'aria-label':'Trollie request','aria-live':'polite'})
  $('prompt').before(box)
  let epoch=0,timer=null,parent=null,previewURL=null,pendingClarification=null
  const kiosk=()=>coordinator.baseUrl==='kiosk://native'
  const clearPreview=()=>{
    for(const media of box.querySelectorAll('audio,video')){
      media.pause()
      media.removeAttribute('src')
      media.load()
    }
    if(previewURL)URL.revokeObjectURL(previewURL)
    previewURL=null
  }
  function close(){
    epoch++;clearTimeout(timer);clearPreview();pendingClarification=null
    box.replaceChildren();box.hidden=true
  }
  let opening=null
  function openingInput(token){
    opening=token
    $('command').readOnly=token!==null
    $('prompt').setAttribute('aria-busy',String(token!==null))
  }
  const inputs=attachmentTray(coordinator,()=>{parent=null;openingInput(null);close()})
  function reset(){
    close();parent=null;openingInput(null);inputs.clear();delete state.circleDraft
  }
  coordinator.onProfileChange(reset)
  $('command').addEventListener('input',()=>{if(!box.hidden&&!parent&&!pendingClarification)close()})
  window.addEventListener('pagehide',reset)
  function show(...children){
    clearPreview()
    box.hidden=false
    box.replaceChildren(...children)
    box.scrollIntoView({block:'nearest'})
  }
  const dismiss=()=>button('Dismiss',close)
  function fail(e){
    show(p(e?.message||'Could not reach the local coordinator.'),row(dismiss(),button('Work orders',()=>navigate('workorders'))))
  }
  async function output(task,preview=false){
    const token=epoch,item=task.outputs?.[0]
    if(!item)return
    try{
      const {bytes,type}=await coordinator.intentOutput(task.id)
      if(token!==epoch)return
      if(!preview){download(item.name,bytes,type);return}
      const frame=el('div',{className:'geniePreview'})
      if(type.startsWith('text/')||type==='application/json'){
        let text=new TextDecoder().decode(bytes.subarray(0,65536))
        if(bytes.length>65536)text+='\n… Save the file to read the rest.'
        else if(type==='application/json'){
          try{
            const data=JSON.parse(text)
            text=data?.expression&&typeof data.value==='number'?data.expression+' = '+data.value:JSON.stringify(data,null,2)
          }catch{}
        }
        frame.append(el('pre',{},text))
      }
      else if(type==='model/gltf-binary')frame.append(modelView(bytes))
      else if(previewable.test(type)){
        clearPreview()
        previewURL=URL.createObjectURL(new Blob([bytes],{type}))
        const media=el(type.startsWith('image')?'img':type.startsWith('audio')?'audio':'video',
          {controls:true,alt:task.goal,preload:'metadata'})
        media.addEventListener(type.startsWith('image')?'load':'loadedmetadata',()=>{
          if(token===epoch&&media.isConnected)$('prompt').scrollIntoView({block:'nearest'})
        },{once:true})
        media.src=previewURL
        frame.append(media)
      }else return
      box.querySelector('.geniePreview')?.remove()
      box.append(frame)
      box.scrollTop=0
      $('prompt').scrollIntoView({block:'nearest'})
    }catch(e){if(token===epoch)fail(e)}
  }
  function cancelButton(task){
    return button('Cancel job',async e=>{
      const token=epoch
      e.currentTarget.disabled=true
      try{
        const cancelled=await coordinator.cancelIntent(task.id)
        if(token===epoch){close();await watch(cancelled,epoch)}
      }catch(error){if(token===epoch)fail(error)}
    })
  }
  function editCopy(task){
    reset();parent=task.id
    show(p('Editing a copy · '+task.goal),button('New request',reset))
    $('command').value=''
    $('command').focus()
  }
  async function keep(task,event){
    if(!event.isTrusted||event.currentTarget.disabled)return
    const token=epoch,control=event.currentTarget
    control.disabled=true
    try{
      const {profile,profile_generation}=await coordinator.circles()
      if(token!==epoch||!control.isConnected)return
      if(profile!==task.profile_id)throw Error('The active profile changed. Reopen your result.')
      const reply=await coordinator.circleAction({action:'keep',profile,profile_generation,task_id:task.id})
      if(token!==epoch||!control.isConnected)return
      if(!reply.ok||!reply.draft_id||reply.profile!==profile||reply.profile_generation!==profile_generation)
        throw Error('Reopen My tools in your own profile.')
      reset()
      state.circleDraft={profile,profile_generation,draft_id:reply.draft_id}
      navigate('circles')
    }catch(e){if(token===epoch)fail(e)}
    finally{control.disabled=false}
  }
  async function resume(task){
    reset()
    const token=epoch
    show(p('Opening saved work…'),dismiss())
    try{
      if(!task){
        const {tasks}=await coordinator.listTasks()
        if(token!==epoch)return
        task=tasks.find(t=>t.kind==='intent'&&(['running','queued'].includes(t.state)||
          (t.state==='done'&&t.outputs?.length)))
      }
      if(!task){
        show(p('Your first saved creation will appear here.'),
          row(button('Try a rose',tryRose,'primary'),button('Browse tools',()=>{close();navigate('create')}),dismiss()))
        return
      }
      await watch(await coordinator.intentJob(task.id),token)
    }catch(e){if(token===epoch)fail(e)}
  }
  async function versions(task){
    reset()
    const token=epoch
    show(p('Finding related versions…'),dismiss())
    try{
      const {tasks}=await coordinator.listTasks()
      if(token!==epoch)return
      const view=versionsView(task,tasks,{
        open:resume,back:()=>resume(task),change:editCopy,keep,
        remake:(base,recipe)=>runRecipe(recipe,null,{parent_task_id:base.id})
      })
      show(view,dismiss())
      box.scrollTop=0
      view.firstElementChild.focus({preventScroll:true})
    }catch(e){if(token===epoch)fail(e)}
  }
  function tryRose(){
    reset()
    $('command').value=examples[0][1]
    $('command').focus()
  }
  function starters(){
    if(!coordinator.isLive()||kiosk())return
    const start=el('nav',{id:'genieStart','aria-label':'Quick start'},
      button('Continue',()=>resume()),button('Add a file',inputs.choose),button('Try a rose',tryRose))
    $('response').after(start)
    inputs.enableDrop(start)
  }
  function taskActions(task){
    const controls=row()
    if(kiosk())return controls
    if(task.state==='done'&&task.outputs?.length){
      const file=task.outputs[0]
      if(previewable.test(file.type)){
        controls.append(button('Preview',()=>{close();show(p(task.goal),taskActions(task),dismiss());output(task,true)}))
      }
      controls.append(button('Save '+file.name,()=>output(task),'primary'))
      if(file.bytes<=8*1024*1024){
        controls.append(button('Use as input',async event=>{
          if(!event.isTrusted)return
          if(opening!==null)return
          const token=epoch
          openingInput(token)
          const btn=event.currentTarget
          btn.disabled=true
          btn.textContent='Attaching…'
          try{
            const {bytes,type}=await coordinator.intentOutput(task.id)
            if(token!==epoch||opening!==token)return
            inputs.set([new File([bytes],file.name,{type})])
          }catch(e){if(token===epoch)fail(e)}
          finally{
            if(opening===token)openingInput(null)
            btn.disabled=false
            btn.textContent='Use as input'
          }
        }))
      }
      if(task.circle_use_id){
        controls.append(button('Open in Circles',()=>{close();navigate('circles')}))
      }else if(task.recipe){
        controls.append(button('Use again',()=>runRecipe(task.recipe,null,{parent_task_id:task.id})),
          button('Change it',()=>editCopy(task)),button('Versions',()=>versions(task)))
      }else if(task.circle_recipe){
        controls.append(button('Keep as tool',e=>keep(task,e)))
      }
    }else if(['running','queued'].includes(task.state)){
      controls.append(button('Follow job',()=>{close();watch({task},epoch)}),cancelButton(task))
    }
    return controls
  }
  async function watch(reply,token,onDone){
    if(epoch!==token)return
    const task=reply?.task
    if(!task?.id)throw Error('The coordinator did not return a job.')
    const heading=el('strong',{},task.goal)
    if(['running','queued'].includes(task.state)){
      show(heading,p(task.message||'Working locally…'),row(button('Hide progress',close),cancelButton(task),button('Work orders',()=>navigate('workorders'))))
      timer=setTimeout(async()=>{
        try{await watch(await coordinator.intentJob(task.id),token,onDone)}
        catch(e){if(token===epoch)fail(e)}
      },850)
      return
    }
    const complete=task.state==='done'&&task.outputs?.length
    const controls=taskActions(task)
    if(!complete&&task.run?.blocked&&!task.run.recovery_required){
      controls.append(button('Browse local tools',()=>{reset();navigate('create')}))
    }
    controls.append(dismiss())
    show(heading,p(task.message||task.run?.error||task.state,'quiet'),controls)
    if(complete){
      const type=task.outputs[0].type
      if(previewable.test(type)&&!type.startsWith('audio/')&&!type.startsWith('video/'))await output(task,true)
      if(token===epoch)await onDone?.(task)
    }
  }
  async function plan(request,onDone,files=[]){
    close()
    const token=epoch
    show(p('Checking local tools…'),dismiss())
    try{
      const proposal=await request(()=>token===epoch)
      if(token!==epoch)return
      if(proposal?.status!=='planned'||!proposal.t2_proposal?.id){
        const text=proposal?.result?.reply||proposal?.result?.text||proposal?.why_line||'I need more detail to choose a local tool.'
        if(proposal?.status==='needs_input'&&proposal.clarification){
          const clar=proposal.clarification
          const cands=Array.isArray(clar.candidates)?clar.candidates:[]
          pendingClarification={
            draft_id:clar.draft_id,
            round:clar.round,
            candidates:cands.map(c=>({
              index:c.index,id:c.id,label:c.label,category:c.category,
              summary:c.summary,canonical_prompt:c.canonical_prompt,
            })),
          }
          const choices=row(...cands.map(c=>button(`${c.index}. ${c.label}`,e=>{
            if(!e.isTrusted||token!==epoch)return
            $('command').value=String(c.index)
            runIntent(String(c.index))
          })),button('Start over',()=>{reset();$('command').value='';$('command').focus()}))
          show(p(String(text)),choices)
          return
        }
        show(p(String(text)),row(button('See examples',()=>{close();navigate('create')}),dismiss()))
        return
      }
      const confirm=button('Confirm',async e=>{
        if(confirm.disabled||token!==epoch||!e.isTrusted)return
        confirm.disabled=true
        confirm.textContent='Starting…'
        confirm.setAttribute('aria-busy','true')
        try{
          const reply=await coordinator.confirmIntent(proposal.t2_proposal.id,e.detail===0?'keyboard':'pointer',proposal.plan_sha256)
          await watch(reply,token,onDone)
        }catch(error){if(token===epoch)fail(error)}
      },'primary')
      confirm.id='genieConfirm'
      const steps=proposal.steps?.length?proposal.steps:[proposal.why_line||'Review this plan.']
      show(el('strong',{},'Review before running'),...steps.map(s=>p(s)),
        ...files.map(file=>p(file.name+' · '+file.size.toLocaleString()+' bytes','quiet')),row(confirm,dismiss()))
    }catch(error){if(token===epoch)fail(error)}
  }
  function runIntent(text,dataClass='P0'){
    if(opening!==null)return
    if(kiosk()){
      // The renderer can only hand over a draft. Native UI owns both credentials and approval.
      document.dispatchEvent(new CustomEvent('hg-kiosk-intent',{detail:text}))
      return
    }
    if(!coordinator.isLive())return
    const from=parent
    const clar=pendingClarification
    parent=null
    pendingClarification=null
    const files=inputs.take()
    if(files.length)return plan(current=>coordinator.composeIntent(text,files,current,undefined,clar),null,files)
    return plan(()=>coordinator.planIntent(text,dataClass,from,clar))
  }
  function runRecipe(recipe,onDone,options={}){
    if(kiosk()){show(p('Open Trollie with Super + Space to review a local request.'),dismiss());return}
    parent=null;inputs.clear()
    return plan(current=>coordinator.planRecipe(recipe,options,current),onDone,options.input_files||[])
  }
  function panel(){
    const intro=p('Ask Trollie for a file. Review the settings, then confirm with a click or the keyboard.','quiet')
    const examplesRow=row(...examples.map(([name,text])=>button(name,()=>{
      reset();$('command').value=text;$('command').focus()
    })))
    const recent=el('div',{id:'genieRecent'})
    if(coordinator.isLive()&&!kiosk()){
      const token=epoch
      coordinator.snapshot().then(({tasks})=>{
        if(token!==epoch||!recent.isConnected)return
        const jobs=(tasks||[]).filter(t=>t.kind==='intent').slice(0,12)
        for(const t of jobs)recent.append(el('div',{className:'hold-frame'},
          el('strong',{},t.goal),p(t.message||t.state,'quiet'),taskActions(t)))
        if(!jobs.length)recent.append(p('Your first completed file will appear here.','quiet'))
      }).catch(error=>{if(token===epoch&&recent.isConnected)recent.textContent=error.message})
    }else if(kiosk())recent.append(p('Super + Space opens the private Trollie dialog.'))
    else recent.append(p('Start the local coordinator to run these tools.'))
    return [h('Try a request'),intro,examplesRow,row(button('Voice',()=>navigate('voice')),
      button('Circles',()=>navigate('circles')),button('Work orders',()=>navigate('workorders'))),
      ...(coordinator.isLive()?[toolPicker(coordinator,(text,sample)=>{
        if(opening!==null)return
        if(sample||kiosk()){reset();return runIntent(text)}
        // Choosing a draft leaves an explicit file selection intact. It
        // never submits a request or reuses a previous job's settings.
        close();parent=null
        $('command').value=text+' ';$('command').focus()
      })]:[]),
      h('Recent work'),recent]
  }
  return {runIntent,runRecipe,panel,taskActions,reset,close,starters,resume,tryRose}
}
