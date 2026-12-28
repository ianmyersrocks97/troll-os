// Charter: 4B, M3, D-PANTHEON-ROSTER (HANDSFREE_LEVEL = H0).
// S6. Selectable Butler / Genie / Pantheon presenter (no affinity-gating, never alters membrane permissions).
import {profiles} from '../profiles.mts'
import {el,button,row,p,h,choice,restored,store} from './controls.mjs'
import {loadShape} from './words.mjs'

const freeze=Object.freeze
const editions=freeze({
  butler:freeze({level:'simple',count:1,places:7,caption:'One guide',detail:'One operator takes your request.'}),
  genie:freeze({level:'guided',count:12,places:10,caption:'Guided tools',detail:'See who checks a result and looks after resources.'}),
  pantheon:freeze({level:'advanced',count:21,places:14,caption:'Named roles',detail:'Explore the specialist roles behind routing, repair and trials.'})
})
const ids=Object.keys(editions)
// In slot:position order. These are role descriptions, never observed jobs.
const roles=[
  ['Operator','Takes a request and decides who can handle it.'],
  ['Overseer','Keeps work on track across restarts.'],
  ['Courier','Carries work, answers and notices between roles.'],
  ['Memory keeper','Keeps records and supplies relevant context.'],
  ['Checker','Compares a result with the request and flags defects.'],
  ['Cleanup','Clears temporary files and handles recently removed items.'],
  ['Resources','Checks memory and protects apps you want to keep running.'],
  ['Gatekeeper','Blocks actions outside granted permissions.'],
  ['Monitor','Tracks time, cost and active work.'],
  ['Builder','Builds tools and skills and changes their appearance.'],
  ['Background learner','Indexes material and studies checked results.'],
  ['Reporter','Summarizes changes and asks for decisions.'],
  ['Router','Chooses how to handle each job.'],
  ['Rule keeper','Keeps standing instructions for every role.'],
  ['Trainer','Runs trials and trains specialists.'],
  ['Repairer','Runs checks and repairs failed work.'],
  ['Architect','Proposes changes to HIVE.'],
  ['Updater','Retrieves new models and updates.'],
  ['Job lifecycle','Starts, measures and ends each job.'],
  ['Mover','Transfers unfinished work.'],
  ['Challenger','Compares alternative approaches.']
].map(([name,job],index)=>freeze({id:'S'+String(index+1).padStart(2,'0'),name,job}))

export function tierPreview(id){
  if(typeof id!=='string'||!Object.hasOwn(editions,id))throw Error('Unknown tier')
  const tier=editions[id]
  return freeze({...tier,id,name:profiles[id].name,positions:freeze(roles.slice(0,tier.count))})
}

const readTier=raw=>tierPreview(JSON.parse(raw)).id
let selected=restored('tier',readTier,'butler')
export const selectedTier=()=>profiles[selected].name
export const selectedTierId=()=>selected

// G1 tests strict available RAM > (reserve + process budget). HIVE's resident
// GPU check uses >= for both dimensions. Neither check grants a resource lease.
export function memoryPreview({ram=null,vram=null,handheld=false}={}){
  const valid=v=>v===null||Number.isFinite(v)&&v>=0
  if(!valid(ram)||!valid(vram)||typeof handheld!=='boolean')throw Error('Enter available memory as a non-negative number.')
  const cpu=budget=>handheld?'controller':ram===null?'unknown':ram>8+budget?'fit':'short'
  const short=(ram!==null&&ram<2)||(vram!==null&&vram<2.5)
  const resident=handheld?'controller':short?'short':ram===null||vram===null?'unknown':'fit'
  return freeze({nanbeige:cpu(5),gptoss:cpu(15),resident})
}

function hardware(){
  const device=choice('Device example','desktop',[['desktop','Desktop host'],['handheld','Phone or watch']],update)
  const memory=(label)=>{
    const box=el('input',{type:'number',inputMode:'decimal',min:'0',step:'any',placeholder:'Unknown',
      autocomplete:'off','aria-label':label,oninput:update})
    return [el('label',{className:'line'},label,box),box]
  }
  const [ramRow,ram]=memory('Available RAM (GiB)')
  const [vramRow,vram]=memory('Free VRAM (GiB)')
  const result=el('div',{className:'tierFit',role:'status','aria-atomic':'true'})
  const select=device.querySelector('select')
  const requirements=[
    ['nanbeige','Nanbeige on CPU','More than 13 GiB available RAM.'],
    ['gptoss','GPT-OSS on CPU','More than 23 GiB available RAM.'],
    ['resident','Already loaded GPU model','At least 2 GiB available RAM and 2.5 GiB free VRAM.']
  ]
  const labels={fit:'Memory fits',short:'Short on memory',unknown:'Unknown'}
  function update(){
    const handheld=select.value==='handheld'
    ram.disabled=vram.disabled=handheld
    if(handheld){
      result.replaceChildren(p('A phone or watch needs a paired host for this work. This desk has no host connection.'))
      return
    }
    for(const input of [ram,vram]){
      input.setAttribute('aria-invalid',String(!input.validity.valid))
    }
    if(!ram.validity.valid||!vram.validity.valid){
      result.replaceChildren(p('Use zero or a positive number. Leave unknown amounts blank.'))
      return
    }
    const read=box=>box.value===''?null:box.valueAsNumber
    const fit=memoryPreview({ram:read(ram),vram:read(vram)})
    result.replaceChildren(...requirements.map(([key,name,need])=>
      el('div',{className:'tierNeed tier-'+fit[key]},el('strong',{},name+' · '+labels[fit[key]]),p(need,'quiet'))))
  }
  const clear=button('Clear example',()=>{
    ram.value=vram.value=''
    select.value='desktop'
    update()
    ram.focus()
  })
  update()
  return el('details',{className:'tierHardware'},el('summary',{},'Try a hardware example'),
    p('Try the memory left after opening other apps. RAM is system memory. VRAM is graphics memory.'),
    p('This page never scans your device or saves these numbers.','quiet'),
    device,ramRow,vramRow,result,
    p('The CPU examples keep 8 GiB free and run one at a time. GPU memory is separate. The GPU check assumes the model is already loaded.','quiet'),
    p('A host still has to check the processor, disk, model and permissions. No job starts here.','quiet'),clear)
}

// Board 06 illustrates five lobes joined at the center. This diagram is a
// cosmetic shape preview, independent of the count of visible HIVE positions.
function emblem(){
  const points=[[0,0]]
  for(let i=0;i<5;i++){
    const a=2*Math.PI*i/5-Math.PI/2,x=Math.cos(a),y=Math.sin(a)
    for(let j=1;j<9;j++)points.push([x*j*.075,y*j*.075])
    for(let j=0;j<28;j++){
      const b=2*Math.PI*j/28
      points.push([x*.68+.19*Math.cos(b),y*.68+.19*Math.sin(b)])
    }
  }
  return loadShape({id:'pantheon-preview',points})
}

export function tierPanel({navigate,signal,coordinator=null}){
  const live=!!coordinator?.isLive?.()
  const panel=el('section',{className:'tierPanel','aria-label':'Tier preview'})
  const radio={}
  const ladder=el('fieldset',{className:'tierLadder'},el('legend',{},'Choose a view'))
  const glyphs=['(o)','((o))','*+*+*']
  for(const [index,id] of ids.entries()){
    const tier=tierPreview(id)
    radio[id]=el('input',{type:'radio',name:'tierView',value:id,checked:selected===id,
      'aria-label':tier.name,onchange:()=>choose(id)})
    ladder.append(el('label',{},radio[id],el('span',{'aria-hidden':'true'},glyphs[index]),
      el('strong',{},tier.name),el('small',{},tier.caption)))
  }
  // Share one grid cell. Its height follows the largest of the three views,
  // so the next control stays put at any text scale.
  const panels=ids.map(id=>{
    const tier=tierPreview(id)
    return el('div',{},el('strong',{},tier.name+' · '+tier.level),p(tier.detail),
      p(tier.count+(tier.count===1?' position':' positions')+' · '+tier.places+' direct places in HIVE','quiet'))
  })
  const summary=el('div',{className:'tierSummary',role:'status','aria-atomic':'true'},...panels)
  const role=el('select',{'aria-label':'Position preview'})
  const job=el('p',{className:'quiet tierJob','aria-live':'polite'})
  role.onchange=()=>{job.textContent=roles[role.selectedIndex]?.job||''}
  const saved=el('div',{className:'tierSaved',role:'status'})
  const skip=button('Skip',finish)
  const burst=el('div',{className:'tierBurst',hidden:true},
    el('span',{'aria-hidden':'true'},'· : * : ·'),el('strong',{},'Level up · preview'),skip)
  let timer
  function finish(){
    clearTimeout(timer)
    if(document.activeElement===skip)radio[selected].focus({preventScroll:true})
    burst.hidden=true
  }
  function draw(){
    const tier=tierPreview(selected)
    const prior=role.value
    radio[selected].checked=true
    panels.forEach((node,index)=>node.setAttribute('aria-hidden',String(ids[index]!==selected)))
    role.replaceChildren(...tier.positions.map(item=>el('option',{value:item.id},item.name)))
    if(tier.positions.some(item=>item.id===prior))role.value=prior
    role.onchange()
  }
  function choose(id){
    finish()
    const up=ids.indexOf(id)>ids.indexOf(selected)
    selected=id
    draw()
    document.dispatchEvent(new CustomEvent('hexgenie-tier-change',{detail:{tier:selectedTier()}}))
    if(live)coordinator.setPresenter(id).catch(()=>{})
    const text='Tier preview. Your permissions stay the same.'
    if(id==='pantheon')signal('custom',text,{shape:emblem()})
    else if(id==='genie')signal('speak',text,{rate:14})
    else signal('rest',text)
    const motion=document.documentElement.dataset.hgMotion
    if(up&&motion!=='reduce'&&(motion==='full'||!matchMedia('(prefers-reduced-motion: reduce)').matches)){
      burst.hidden=false
      timer=setTimeout(finish,1450)
    }
  }
  const remember=button('Remember',()=>{
    const previous=restored('tier',readTier,null)
    if(previous&&previous!==selected&&!confirm('Replace the saved '+profiles[previous].name+' view with '+selectedTier()+'?'))return
    saved.textContent=store('tier',selected)?'Saved the '+selectedTier()+' view in this browser.':'Storage unavailable. This view lasts until you reload.'
  })
  const reset=button('Reset view',()=>{
    if(!confirm('Return to Butler and forget the saved tier in this browser? Other settings and drafts stay as they are.'))return
    try{localStorage.removeItem('hexgenie.v1.tier')}
    catch{saved.textContent='Storage unavailable. The saved view could not be removed.';return}
    choose('butler')
    saved.textContent='Back to Butler. No tier is saved.'
  })
  draw()
  const prior=restored('tier',readTier,null)
  saved.textContent=prior?'Remembered view · '+profiles[prior].name:'Only Remember saves a view in this browser.'
  panel.append(
    p(live?'HIVE Coordinator connected (loopback). Select Butler, Trollie, or Pantheon presenter directly; permissions stay unchanged.':'This desk runs offline. You can edit notes and try looks. No model or HIVE worker is connected.'),
    ladder,el('div',{className:'tierStage'},summary,burst),
    el('label',{className:'line'},'Position preview',role),job,
    p('These are role descriptions. Switching views changes detail only.','quiet'),
    row(remember,reset),saved,
    hardware(),
    h('Available here'),row(...[['Work','work'],['Forge','forge'],['World map','map']].map(([label,key])=>button(label,()=>navigate(key)))),
    ...(live?[]:[
      h('Closed here'),
      p('Local AI needs a verified model and an approved host connection.','quiet'),
      p('Live handoffs need an authorized HIVE job. A tier selection never starts one.','quiet'),
    ])
  )
  return [panel]
}
