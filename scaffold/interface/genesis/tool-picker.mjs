// Search is local. No prompt, filename or search string is sent to the catalog.
import {$,button,el,p,row} from './controls.mjs'

export function toolPicker(coordinator,choose){
  const filter=el('input',{type:'search',placeholder:'Search by name, task or tool number',maxLength:96,'aria-label':'Search HIVE tools'})
  const message=p('Search the local catalog. Requests are editable before review.','quiet')
  const results=el('div',{className:'toolMatches'})
  const engines=button('Creator engines',()=>{
    filter.value='creator engines'
    limit=12
    list()
    filter.focus()
  })
  const all=button('All tools',()=>{filter.value='';limit=6;list();filter.focus()})
  const wrap=el('details',{className:'toolPicker'},el('summary',{},'Browse local tools'),filter,row(all,engines),message,results)
  let tools=null,busy=false,limit=6
  function list(){
    results.replaceChildren()
    if(!tools)return
    const query=filter.value.toLowerCase().trim()
    const key=/^(?:hive[- ]?)?([0-9]{1,3})$/.exec(query)
    const id=key?'hive-'+key[1].padStart(3,'0'):null
    const terms=query.split(/\s+/)
    const matches=tools.filter(item=>{
      if(id)return item.id.toLowerCase()===id
      const content=[item.id,item.capability,item.family,item.input,item.output,...item.aliases].join(' ').toLowerCase()
      return terms.every(t=>content.includes(t))
    })
    const count=tools.filter(t=>t.engine).length
    message.textContent=query ? matches.length+' matching '+(matches.length===1?'entry.':'entries.') :
      (tools.length-count)+' tools · '+count+' creator engines. Examples use separate sample files.'
    for(const item of matches.slice(0,limit)){
      const blocked=item.availability==='blocked'
      const scope=blocked?'Unavailable here':item.scope==='bounded'?'Limited scope':'Check on use'
      const label=item.engine?item.capability+' · Creator engine':item.capability+' · '+item.id
      const details=el('details',{className:'toolHit'},
        el('summary',{},label+' · '+scope),
        p('Needs '+item.input+' · '+(item.engine?'':'Returns ')+item.output),
        p(item.blocked_reason||item.limits||'This adapter checks the result locally.','quiet'))
      if(!blocked){
        const actions=row()
        details.insertBefore(actions,details.children[1])
        if(item.prompt){
          details.append(p(item.prompt,'toolPhrase'))
          if(item.attachments?.length){
            details.append(p('Choose your own files in this order · '+item.attachments.join(' → '),'quiet'))
          }
          actions.append(button('Edit request',()=>choose(item.engine?item.prompt:item.id+': '+item.prompt,false),'primary'))
        }
        if(!item.engine){
          actions.append(button('Use in prompt',()=>choose(item.id+':',false)))
          if(item.example_requirement)details.append(p(item.example_requirement,'quiet'))
          else actions.append(button('Try example',()=>choose('Run an example of '+item.id,true)))
        }
      }
      if(query&&matches.length===1)details.open=true
      results.append(details)
    }
    if(matches.length>limit)results.append(button('Show more',()=>{limit+=12;list()}))
    if(!matches.length)results.append(p('Try a short phrase such as “image”, “timer” or “game”.'))
  }
  filter.oninput=()=>{limit=6;list()}
  wrap.ontoggle=async()=>{
    if(!wrap.open||busy||tools)return
    busy=true
    message.textContent='Reading the local catalog…'
    try{
      tools=await coordinator.listLocalTools({withEngines:true})
      if(wrap.isConnected)list()
    }catch(e){
      if(wrap.isConnected)message.textContent=e.message
    }finally{busy=false}
  }
  return wrap
}

export function attachmentTray(coordinator,onChange){
  let files=[]
  const tray=el('div',{id:'genieFiles',hidden:true,'aria-live':'polite'})
  const picker=el('input',{type:'file',multiple:true,hidden:true,'aria-label':'Choose local input files'})
  const choose=event=>{if(event.isTrusted)picker.click()}
  const add=button('+',choose)
  add.id='genieAttach'
  add.title='Attach a file to the next request'
  add.setAttribute('aria-label',add.title)
  const command=$('command')
  function paint(){
    tray.replaceChildren()
    tray.hidden=!files.length
    if(!files.length)return
    tray.append(p('Only these copies will be used. Up to 8 MiB total.','quiet'),
      ...files.map((f,i)=>button(f.name+' ×',()=>{
        files.splice(i,1);paint();onChange()
      })))
  }
  function set(chosen){
    if(!chosen.length||chosen.length>16||chosen.some(f=>!f.size)||chosen.reduce((n,f)=>n+f.size,0)>8*1024*1024){
      tray.hidden=false
      tray.replaceChildren(p('Select 1 to 16 non-empty files totaling 8 MiB or less.'))
      files=[]
      onChange()
      return
    }
    files=chosen.slice()
    paint()
    onChange()
    command.focus()
  }
  if(coordinator.isLive()&&coordinator.baseUrl!=='kiosk://native'){
    command.after(add)
    $('prompt').before(tray,picker)
    picker.onchange=()=>{const chosen=Array.from(picker.files);picker.value='';if(chosen.length)set(chosen)}
    command.placeholder='Ask Trollie'
  }
  function clear(){files=[];picker.value='';paint()}
  function enableDrop(start){
    // Only explicit local file drops are accepted. Never read URL or text payloads.
    for(const zone of [start,$('prompt')]){
      zone.addEventListener('dragover',event=>{
        if(!event.isTrusted||!event.dataTransfer?.types.includes('Files'))return
        event.preventDefault()
        event.dataTransfer.dropEffect='copy'
        zone.classList.add('fileTarget')
      })
      zone.addEventListener('dragleave',()=>zone.classList.remove('fileTarget'))
      zone.addEventListener('drop',event=>{
        zone.classList.remove('fileTarget')
        if(!event.isTrusted||!event.dataTransfer?.types.includes('Files'))return
        event.preventDefault()
        set(Array.from(event.dataTransfer.files))
      })
    }
  }
  return {choose,enableDrop,clear,set,take(){const result=files;clear();return result}}
}
