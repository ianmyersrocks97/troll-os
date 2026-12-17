// S10 · Pack track. Offline only: it reads and writes this browser's storage and nothing else.
// A copy of places.mjs packs() grown into a shelf, a track and four crates. See pack-track.md.
// It never buys, downloads, installs or enables anything, and it never reads Work drafts.
import {el,button,row,line,h,p,say,store,restored,upload} from './controls.mjs'
import {makeLook,readLook,createPack,readPack,openPack,keepItems,removeItem,removePack,packFacts} from './world.mjs'
import {readRest} from './rest.mjs'

export const SAMPLE_ID='pack.local.genesis'
export const SAMPLE_ITEMS=Object.freeze(['mood.space','material.crystal','ramp.letters'])
const SAMPLE_NAMES={'mood.space':'Space colors','material.crystal':'Crystal touch','ramp.letters':'Letters only'}
const SHELF_MAX=8,LOG_MAX=60
const PACK_ID=/^pack\.(skill|community|cosmetic|local)\.[a-z0-9][a-z0-9-]{0,47}$/
const STEPS=['opened','kept','removed','imported']
const HEADS={__proto__:null,mood:'Mood',material:'Material',ramp:'Glyphs',shape:'Shape',theme:'Theme',skill:'Skill',sound:'Sound'}
const cap=s=>s?s[0].toUpperCase()+s.slice(1):s
const count=(n,noun)=>n+' '+noun+(n===1?'':'s')

// ---- Crates. Four silhouettes, plain text only. Index 0 closed, 1 open. ----
export const kinds=Object.freeze({
  skill:{name:'Skill',tag:'Abilities',
    note:'None here. This desk cannot get, buy or turn on skills. A file you import only lists names.',
    art:['   /\\\n  /**\\\n /_/\\_\\\n \\ \\/ /\n  \\**/\n   \\/',
         '  . | .\n \' \\|/ \'\n  /**\\\n /_/\\_\\\n \\ \\/ /\n  \\**/\n   \\/']},
  local:{name:'Local',tag:'Made here',
    note:'Kept on this device. Keep one or two. The sample is fixed. This desk does not make packs from your activity.',
    art:[' .-------.\n |  .-.  |\n +--|#|--+\n |  \'-\'  |\n \'-------\'',
         '  .  *  .\n /=======\\\n .-------.\n |  . .  |\n |       |\n \'-------\'']},
  community:{name:'Community',tag:'Shared',
    note:'Nothing is downloaded here. A file you import keeps everything it lists.',
    art:['  (o) (o)\n .-\'---\'-.\n/  o   o  \\\n|  \\___/  |\n \\_______/',
         '  \\o/ \\o/\n .-\'---\'-.\n/         \\\n|  \\___/  |\n \\_______/']},
  cosmetic:{name:'Cosmetic',tag:'Looks only',
    note:'Looks wait on the shelf. Nothing expires or piles up while you are away.',
    art:['   _/\\_\n  (_\\/_)\n .--||--.\n |  ||  |\n \'--||--\'',
         ' ~  \\/  ~\n  ~(  )~\n .--||--.\n |  ||  |\n \'--||--\'']}
})
export const crateArt=(kind,open=false)=>kinds[kind].art[open?1:0]

export function itemName(id){
  if(Object.hasOwn(SAMPLE_NAMES,id))return SAMPLE_NAMES[id]
  const [head,...rest]=String(id).split('.')
  return cap(rest.join(' ').replaceAll('-',' '))+' · '+(HEADS[head]??cap(head))
}
const packTitle=x=>x.id===SAMPLE_ID?'Local · First light':kinds[x.kind].name+' · '+x.id.split('.').slice(2).join(' ')

// ---- Honest sizes. The file declares disk and graphics memory for the whole pack. ----
const bytes=s=>new TextEncoder().encode(s).length
export const diskText=mb=>mb===0?'0 MB':mb<1024?mb+' MB':(mb/1024).toFixed(1)+' GB'
export const gpuText=gb=>gb===0?'No graphics memory needed':gb+' GB graphics memory'
// picks: items you are about to keep (local packs). Returns exact byte counts of this browser's record.
export function sizeFacts(pack,picks){
  const kept=pack.kind==='local'?pack.items.filter(i=>picks?.includes?.(i)):pack.items
  const after=kept.length?{...pack,state:'kept',kept}:null
  return {disk_mb:pack.needs.disk_mb,vram_gb:pack.needs.vram_gb,now:bytes(JSON.stringify(pack)),
    after:after?bytes(JSON.stringify(after)):null,keeping:kept.length,of:pack.items.length}
}
function sizeLines(pack,picks){
  const s=sizeFacts(pack,picks)
  const out=['Size on disk · '+diskText(s.disk_mb)+' for the whole pack, as the file states'+(s.disk_mb===0?' (names only, nothing to download)':'')+'. It gives one total, not one per item.',
    'Hardware · '+gpuText(s.vram_gb)+'. This desk does not test your hardware.']
  if(pack.state!=='kept'&&pack.state!=='removed'){
    out.push('Stored in this browser · '+count(s.now,'byte')+' now'+(s.after&&pack.state==='open'?
      ', '+count(s.after,'byte')+' if you keep '+s.keeping+' of '+s.of+'.':'.'))
  }
  return out
}

// ---- Strict readers for what this module stores. ----
const isInt=n=>Number.isInteger(n)&&n>=0&&n<=99
export function readLog(raw){
  if(typeof raw!=='string'||raw.length>8192)throw Error('Bad track')
  const d=JSON.parse(raw)
  if(!d||d.format!=='pack-track-v1'||!Array.isArray(d.events)||d.events.length>LOG_MAX||
    !d.events.every(e=>Array.isArray(e)&&e.length===4&&typeof e[0]==='string'&&PACK_ID.test(e[0])&&STEPS.includes(e[1])&&isInt(e[2])&&isInt(e[3])))throw Error('Bad track')
  if(JSON.stringify({format:d.format,events:d.events})!==raw)throw Error('Bad track')
  return d.events
}
export function readShelf(raw){
  if(typeof raw!=='string'||raw.length>80000)throw Error('Bad shelf')
  const d=JSON.parse(raw)
  if(!d||d.format!=='pack-shelf-v1'||!Array.isArray(d.packs)||d.packs.length>SHELF_MAX)throw Error('Bad shelf')
  const packs=d.packs.map(x=>readPack(JSON.stringify(x)))
  if(packs.some(x=>x.id===SAMPLE_ID||x.state==='removed')||new Set(packs.map(x=>x.id)).size!==packs.length)throw Error('Bad shelf')
  if(JSON.stringify({format:d.format,packs})!==raw)throw Error('Bad shelf')
  return packs
}
const initial=()=>createPack({id:SAMPLE_ID,items:[...SAMPLE_ITEMS],needs:{vram_gb:0,disk_mb:0}})
const readStock=s=>{
  const a=readPack(s)
  if(a.id!==SAMPLE_ID||JSON.stringify(a.items)!==JSON.stringify(SAMPLE_ITEMS))throw Error('Unexpected pack')
  return a
}
// Saved Rest hint, validated by Rest's own reader. It is not rechecked here.
export function restProgress(raw){
  try{
    if(typeof raw!=='string')return null
    const r=readRest(raw)
    return {decided:r.votes.filter(v=>v!=='pending').length,total:r.cap,phase:r.phase}
  }catch{return null}
}

// ---- What removing a sample item does to your look. Pure. Only the included sample ever changes the look. ----
// items: item ids about to go. look: current look. before: look saved when the sample was kept (or null).
// restore: you still have the kept value, so it goes back. same: it already matches the earlier value.
// kept: you changed it since keeping, so your own choice stays.
export function restorePlan(items,look,before){
  const base=before||makeLook()
  return items.map(item=>{
    const [key,value]=item.split('.')
    const now=look[key],to=base[key]
    return {item,key,value,now,to,label:HEADS[key]??cap(key),saved:!!before,
      action:now!==value?'kept':to===value?'same':'restore'}
  })
}
export function planText(plan){
  return plan.map(s=>s.action==='restore'?s.label+': goes back from '+s.now+' to '+s.to+(s.saved?'.':' (the desk default, because your earlier look was not saved).'):
    s.action==='same'?s.label+': already '+s.now+', so it does not change.':
    s.label+': you changed it to '+s.now+' after keeping, so it stays.')
}
// What clearing the log forgets, and which steps stop showing as done. Pure.
export function historyLoss({packs,log,rest}){
  const by=step=>log.filter(e=>e[1]===step).length
  const a=trackModel({packs,log,rest}).nodes,b=trackModel({packs,log:[],rest}).nodes
  return {events:log.length,opened:by('opened'),kept:by('kept'),removed:by('removed'),imported:by('imported'),
    lost:a.filter((n,i)=>n.done&&!b[i].done).map(n=>n.title),
    detail:a.filter((n,i)=>n.done&&b[i].done&&n.detail!==b[i].detail).map(n=>n.title)}
}

// ---- The track. Every state comes from your packs, your logged choices or your saved Rest choices. ----
export function trackModel({packs,log,rest}){
  const sum=(step,i)=>log.filter(e=>e[1]===step).reduce((n,e)=>n+e[i],0)
  const seen=step=>log.filter(e=>e[1]===step).length
  const live=packs.filter(x=>x.state!=='removed')
  const opened=seen('opened')||live.some(x=>x.state==='open'||x.state==='kept')
  const keptN=sum('kept',2),leftN=sum('kept',3)
  const kept=seen('kept')||live.some(x=>x.state==='kept')
  const restDone=!!rest&&rest.decided>0
  const imported=seen('imported'),removed=seen('removed')||packs.some(x=>x.state==='removed')
  const nodes=[
    {id:'open',title:'Open a pack',done:opened,detail:opened?(seen('opened')?'Opened '+count(seen('opened'),'time')+'.':'A pack on your shelf is open.'):'Open the sample to see what is inside.'},
    {id:'keep',title:'Keep your choice',done:kept,detail:kept?(seen('kept')?'Kept '+count(keptN,'item')+', left '+count(leftN,'item')+' behind.':'You have kept items.'):'Choose what stays. Nothing else is stored.'},
    {id:'rest',title:'Review in Rest',done:restDone,source:'Saved Rest choices on this device. Not rechecked here.',
      detail:restDone?rest.decided+' of '+rest.total+' sample changes decided'+(rest.phase==='complete'?' (review finished)':'')+'.':
        rest?'A saved review has no decisions yet.':'No saved review. Rest remembers progress only if you ask it to.'},
    {id:'import',title:'Import a pack file',optional:true,done:imported>0,detail:imported?'Imported '+count(imported,'file')+'.':'Optional. Add a sealed pack file you chose.'},
    {id:'remove',title:'Remove something later',optional:true,done:removed>0,detail:removed?'Removed '+count(seen('removed')||1,'time')+'. Removing is always allowed.':'Optional. Every pack can be removed.'},
    {id:'work',title:'Work notes',off:true,detail:'Not tracked. Work drafts are private and are never opened here.'},
    {id:'learning',title:'Model learning',off:true,detail:'Not measured. No model is connected, so no learning is claimed.'}
  ]
  let next=false
  for(const n of nodes){
    n.state=n.off?'off':n.done?'done':!n.optional&&!next?(next=true,'next'):'todo'
  }
  const counted=nodes.filter(n=>!n.off)
  return {nodes,done:counted.filter(n=>n.done).length,total:counted.length}
}

const marks={done:'[#]',next:'[>]',todo:'[ ]',off:'[-]'}
const words={done:'Done',next:'Next',todo:'Later',off:'Not tracked'}

export function createPacks(api,hooks={}){
  const {state,signal}=api
  const change=hooks.change??(look=>{state.look=readLook(JSON.stringify(look));api.refresh()})
  const re=hooks.re??(()=>api.navigate(state.page,false))
  let sample=restored('pack',readStock,initial())
  let before=restored('beforePack',readLook,null)
  let shelf=restored('packshelf',readShelf,[])
  let log=restored('packtrack',readLog,[])
  let flying='',confirming='',offline=false,undo=null,ownerOpen=false
  const reduced=()=>state.reduced===true||document.documentElement.dataset.hgMotion==='reduce'||!Element.prototype.animate
  const write=(key,value)=>{const ok=store(key,value);if(!ok)offline=true;return ok}
  const note=(step,id,a=0,b=0)=>{
    log=[...log,[id,step,Math.min(a,99),Math.min(b,99)]].slice(-LOG_MAX)
    write('packtrack',{format:'pack-track-v1',events:log})
  }
  function commit(next){
    let ok
    if(next.id===SAMPLE_ID){sample=next;ok=write('pack',sample)}
    else{
      shelf=next.state==='removed'?shelf.filter(x=>x.id!==next.id):shelf.map(x=>x.id===next.id?next:x)
      ok=write('packshelf',{format:'pack-shelf-v1',packs:shelf})
    }
    if(!ok)say('Packs are available in this session only.')
    re()
  }
  const focusLater=sel=>requestAnimationFrame(()=>document.querySelector(sel)?.focus({preventScroll:false}))
  // Focus a control by its stable key (data-pt-focus). Keys are ids and items that already passed strict readers.
  const focusKey=k=>requestAnimationFrame(()=>[...document.querySelectorAll('[data-pt-focus]')].find(n=>n.dataset.ptFocus===k)?.focus({preventScroll:false}))
  const keyed=(node,k)=>{node.dataset.ptFocus=k;return node}
  const isSample=x=>x.id===SAMPLE_ID
  // Apply the restore half of a plan in one look change (one step in Undo look). Returns what really changed.
  const applyPlan=plan=>{
    const done=plan.filter(s=>s.action==='restore')
    if(done.length){const look={...state.look};for(const s of done)look[s.key]=s.to;change(look)}
    return done
  }

  function open(x){
    undo=null;confirming=''
    const next=openPack(x)
    note('opened',x.id,x.items.length)
    flying=x.id
    commit(next)
    signal('speak',isSample(x)?'Choose your looks.':'Choose what to keep.',{rate:12})
    say('Pack opened. '+count(x.items.length,'item')+' revealed.')
    focusLater('.packTrack .ptItem input,.packTrack .ptKeepAll')
  }
  function keep(x,selection){
    if(x.kind==='local'&&(selection.size<1||selection.size>2))return say('Choose one or two items.')
    undo=null;confirming=''
    if(isSample(x)){before=state.look;write('beforePack',before)}
    const next=x.kind==='local'?keepItems(x,[...selection]):keepItems(x)
    note('kept',x.id,next.kept.length,x.items.length-next.kept.length)
    if(isSample(x)){
      const look={...state.look}
      for(const s of next.kept){const [key,v]=s.split('.');look[key]=v}
      change(look)
    }
    commit(next)
    if(isSample(x))signal('progress','Your selection is applied.',{value:1})
    else signal('rest','Choice saved on this device. Nothing was installed.')
  }
  // One removal path for one kept item or the whole pack. It remembers what it changed so Undo can put it back.
  function removal(x,item){
    const whole=item===undefined
    const items=whole?(isSample(x)?x.kept:[]):[item]
    const prev={pack:x,log,index:shelf.findIndex(s=>s.id===x.id)}
    const restored=applyPlan(isSample(x)?restorePlan(items,state.look,before):[])
    const next=whole?removePack(x):removeItem(x,item)
    note('removed',x.id,whole?x.kept.length:1)
    confirming=''
    const what=whole?'Pack removed':itemName(item)+' removed'
    undo={kind:'pack',prev,restored,text:what+' from this device.'+(next.state==='removed'&&!whole?' It was the last kept item, so the pack is gone too.':'')+
      (restored.length?' '+restored.map(s=>s.label+' went back from '+s.now+' to '+s.to+'.').join(' '):'')+' Undo puts it back'+(restored.length?', including your look':'')+'.'}
    commit(next)
    say(what+'. Undo is available at the top of this panel.')
    focusKey('undo')
  }
  function undoNow(){
    const u=undo;undo=null
    if(!u)return
    confirming=''
    log=u.prev?u.prev.log:u.log
    write('packtrack',{format:'pack-track-v1',events:log})
    if(u.kind==='history'){ownerOpen=true;say('Track history restored.');re();focusKey('history');return}
    const x=u.prev.pack
    if(isSample(x)){sample=x;write('pack',sample)}
    else{
      shelf=shelf.some(s=>s.id===x.id)?shelf.map(s=>s.id===x.id?x:s):[...shelf.slice(0,u.prev.index),x,...shelf.slice(u.prev.index)]
      write('packshelf',{format:'pack-shelf-v1',packs:shelf})
    }
    // Put the look back only where it still holds the value removal set. A later edit of yours is left alone.
    const look={...state.look},kept=[],skipped=[]
    for(const s of u.restored)(state.look[s.key]===s.to?kept:skipped).push(s)
    for(const s of kept)look[s.key]=s.value
    if(kept.length)change(look)
    say('Restored '+(isSample(x)?'Local · First light':packTitle(x))+'.'+(skipped.length?' '+skipped.map(s=>s.label).join(' and ')+' was changed since, so it was left as you set it.':''))
    re()
    focusKey('rmpack:'+x.id)
  }
  function importPack(text){
    let x
    try{x=readPack(text)}catch(e){signal('failure','Pack rejected. Choose a valid pack file.');throw e}
    if(x.state!=='sealed')throw Error('Import a sealed pack. Opening and keeping stay your choice.')
    if(x.id===SAMPLE_ID||shelf.some(s=>s.id===x.id))throw Error('That pack is already on your shelf.')
    if(shelf.length>=SHELF_MAX)throw Error('The shelf is full. Remove a pack first.')
    undo=null;confirming=''
    shelf=[...shelf,x]
    note('imported',x.id,x.items.length)
    if(!write('packshelf',{format:'pack-shelf-v1',packs:shelf}))say('Packs are available in this session only.')
    else say('Pack added to your shelf. It is sealed.')
    re()
  }

  // ---- Reveal: the crate bursts into glyphs that settle as the item names. ----
  function play(card){
    if(!card.isConnected)return
    const crate=card.querySelector('.ptCrate'),names=[...card.querySelectorAll('.ptName')]
    const status=card.querySelector('.ptReveal')
    const layer=el('div',{className:'ptFlight','aria-hidden':'true'})
    const anims=[]
    const finish=()=>{
      for(const a of anims)a.cancel()
      layer.remove()
      for(const n of names)n.classList.remove('ptWait')
      status.replaceChildren(el('span',{},'Revealed '+count(names.length,'item')+' from the crate.'))
    }
    card.append(layer)
    const base=card.getBoundingClientRect(),from=crate.getBoundingClientRect()
    const ox=from.left+from.width/2-base.left-card.clientLeft,oy=from.top+from.height/2-base.top-card.clientTop
    const range=document.createRange()
    let n=0
    for(const name of names){
      const text=name.firstChild
      if(!text)continue
      for(let i=0;i<text.length&&n<96;i++){
        if(!text.data[i].trim())continue
        range.setStart(text,i);range.setEnd(text,i+1)
        const r=range.getBoundingClientRect()
        const x=r.left-base.left-card.clientLeft,y=r.top-base.top-card.clientTop
        const g=el('span',{},text.data[i])
        g.style.left=x+'px';g.style.top=y+'px'
        layer.append(g)
        const spin=((n*37)%90)-45
        anims.push(g.animate([{transform:'translate('+(ox-x)+'px,'+(oy-y)+'px) rotate('+spin+'deg) scale(.4)',opacity:0},
          {opacity:1,offset:.3},{transform:'none',opacity:1}],{duration:520,delay:n*12,easing:'cubic-bezier(.2,.8,.2,1)',fill:'backwards'}))
        n++
      }
    }
    status.replaceChildren(button('Skip animation',finish))
    Promise.allSettled(anims.map(a=>a.finished)).then(()=>{if(layer.isConnected)finish()})
    setTimeout(()=>{if(layer.isConnected)finish()},2600)
  }

  function facts(x){
    const changes=isSample(x)?'Your look: colors, touch and letters. Applied only when you keep. Remove puts back your earlier look if you have not changed it since.':
      'Nothing. This file lists names only. Keeping records your choice here and installs or turns on nothing.'
    const box=el('dl',{className:'ptFacts'})
    const add=(k,v)=>box.append(el('dt',{},k),el('dd',{},v))
    add('What it changes',changes)
    sizeLines(x,x.kept).forEach(s=>{const [k,...v]=s.split(' · ');add(k,v.join(' · '))})
    add('Owner','You. Private to this browser on this device. No account, no sync, nothing sent.')
    add('Source',isSample(x)?'Included sample. Written into this desk, not made from your activity.':
      'A file you chose. This desk cannot tell who made it.')
    return box
  }

  function itemsView(x){
    const selection=new Set()
    const sizeNote=el('p',{className:'quiet ptSize',role:'status'})
    const refresh=()=>{
      const s=sizeFacts(x,[...selection])
      sizeNote.textContent=x.kind==='local'?(s.after?'Keeping '+s.keeping+' of '+s.of+' · record '+count(s.after,'byte')+' in this browser, '+count(s.now,'byte')+' now.':
        'Choose one or two items. The record is '+count(s.now,'byte')+' now.'):
        'Keeping all '+s.of+' · record '+count(s.after,'byte')+' in this browser.'
    }
    refresh()
    if(x.kind!=='local'){
      const list=el('ul',{className:'ptList'},...x.items.map(i=>el('li',{},el('span',{className:'ptName'},itemName(i)))))
      return [list,sizeNote,button('Keep all items',()=>keep(x,selection),'primary ptKeepAll')]
    }
    const boxes=x.items.map(i=>{
      const c=el('input',{type:'checkbox',checked:false})
      c.onchange=()=>{c.checked?selection.add(i):selection.delete(i);refresh()}
      return el('label',{className:'line ptItem'},el('span',{className:'ptName'},itemName(i)),c)
    })
    return [...boxes,sizeNote,button('Keep selected',()=>keep(x,selection),'primary')]
  }

  function card(x){
    const sealed=x.state==='sealed',openState=x.state==='open'
    const animate=openState&&flying===x.id&&!reduced()
    const reveal=openState&&flying===x.id
    if(reveal)flying=''
    const f=packFacts(x)
    const root=el('article',{className:'ptPack'})
    root.dataset.kind=x.kind;root.dataset.state=x.state;root.dataset.origin=isSample(x)?'sample':'imported'
    root.append(el('p',{className:'ptBadge'},isSample(x)?'[ SAMPLE · included with this desk ]':'[ IMPORTED FILE · '+kinds[x.kind].tag+' ]'),
      h(packTitle(x)),
      el('pre',{className:'ptCrate','aria-hidden':'true'},crateArt(x.kind,!sealed)),
      p(isSample(x)?'Three included looks. Keep one or two. No download or dedicated GPU needed.':
        kinds[x.kind].note),
      p(f.changes.map(itemName).join(' · '),'quiet'))
    if(sealed){
      root.append(facts(x),row(button(isSample(x)?'Open local pack':'Open pack',()=>open(x),'primary'),removeWhole(x)))
    }else if(openState){
      root.append(el('div',{className:'ptReveal',role:'status'}),
        facts(x),...itemsView(x),row(removeWhole(x)))
      if(animate){
        for(const n of root.querySelectorAll('.ptName'))n.classList.add('ptWait')
        root.dataset.flight='yes'
        requestAnimationFrame(()=>requestAnimationFrame(()=>play(root)))
      }else if(reveal){
        root.querySelector('.ptReveal').textContent='Revealed '+count(x.items.length,'item')+' from the crate.'
      }
    }else if(x.state==='kept'){
      root.append(h('Kept on this device'),...x.kept.flatMap((item,i)=>keptRow(x,item,i)))
      if(f.discarded.length)root.append(p('Left behind: '+f.discarded.map(itemName).join(' · ')+'. They are not stored.','quiet'))
      root.append(facts(x),row(removeWhole(x)))
    }
    return root
  }
  // ---- Confirmations. One at a time. Each says what is lost, Escape or the Keep button cancels, focus comes back. ----
  const trackNote='The track notes one removal. Undo takes that note back too.'
  const undoNote='Undo is offered right after, until you change another pack, clear history or reload.'
  function confirmBox({label,title,lines,yes,no,go,back,key}){
    const cancel=()=>{confirming='';re();focusKey(back)}
    const box=el('div',{className:'ptConfirm',role:'group','aria-label':label,
      onkeydown:e=>{if(e.key==='Escape'){e.preventDefault();e.stopPropagation();cancel()}}},
      p(title),el('ul',{className:'ptLoss'},...lines.map(t=>el('li',{},t))),
      p('Nothing changes until you choose "'+yes+'". Escape also cancels.','quiet'),
      row(Object.assign(button(yes,go,'primary'),{id:'pt-yes'}),button(no,cancel)))
    box.dataset.key=key
    return box
  }
  function askRemove(key){confirming=key;re();focusLater('#pt-yes')}
  function keptRow(x,item,i){
    const key='item:'+x.id+':'+item,nameId='pt-n-'+x.id.replaceAll('.','-')+'-'+i
    const name=el('span',{id:nameId},itemName(item))
    if(confirming!==key){
      const b=keyed(button('Remove',()=>askRemove(key)),'rm:'+x.id+':'+item)
      b.setAttribute('aria-describedby',nameId)
      return [line(name,b)]
    }
    const last=x.kept.length===1
    const lines=[]
    if(isSample(x))lines.push(...planText(restorePlan([item],state.look,before)))
    else lines.push('Nothing on your desk changes. This file lists names only.')
    lines.push(last?'It is the last kept item, so the whole pack is removed with it. '+(isSample(x)?'You can create the local pack again.':'You can add the file again from your own copy.'):
      'Still kept: '+x.kept.filter(k=>k!==item).map(itemName).join(' · ')+'.',trackNote,undoNote)
    return [line(name),confirmBox({label:'Confirm removing '+itemName(item),title:'Remove '+itemName(item)+' from this pack?',lines,
      yes:'Yes, remove item',no:'Keep item',go:()=>removal(x,item),back:'rm:'+x.id+':'+item,key})]
  }
  function removeWhole(x){
    const key='pack:'+x.id,back='rmpack:'+x.id
    if(confirming!==key)return keyed(button('Remove whole pack',()=>askRemove(key)),back)
    const kept=x.state==='kept'
    const lines=[kept?'Kept items that go: '+x.kept.map(itemName).join(' · ')+'.':
      x.state==='open'?'The pack is open and nothing is kept yet.':'The pack is sealed and nothing is kept.']
    if(isSample(x)&&kept)lines.push(...planText(restorePlan(x.kept,state.look,before)))
    else if(!isSample(x))lines.push('Nothing on your desk changes. This file lists names only.')
    lines.push(isSample(x)?'You can create the local pack again.':'You can add the file again from your own copy.',trackNote,undoNote)
    return confirmBox({label:'Confirm removal',title:'Remove this whole pack from this device? '+(isSample(x)&&kept?'Your earlier look comes back if you have not changed it.':'Nothing else is touched.'),
      lines,yes:'Yes, remove pack',no:'Keep pack',go:()=>removal(x),back,key})
  }
  function undoView(...kinds){
    if(!undo||!kinds.includes(undo.kind))return []
    const box=el('div',{className:'ptUndo',role:'status',tabIndex:-1},p(undo.text),row(keyed(button(undo.kind==='history'?'Undo clear':'Undo removal',undoNow,'primary'),'undo-button')))
    return [keyed(box,'undo')]
  }
  function sampleView(){
    if(sample.state!=='removed')return [card(sample)]
    return [el('article',{className:'ptPack','data-origin':'sample','data-state':'removed'},
      h(shelf.length?'Sample removed':'Shelf empty'),p('Your local pack was removed.'),
      button('Create local pack',()=>{sample=initial();confirming='';undo=null;commit(sample)}))]
  }

  function track(){
    const packs=[sample,...shelf]
    const m=trackModel({packs,log,rest:restProgress((()=>{try{return localStorage.getItem('hexgenie.v1.rest')}catch{return null}})())})
    const list=el('ol',{className:'ptPath'})
    for(const n of m.nodes){
      const li=el('li',{className:'ptNode'},
        el('span',{className:'ptMark','aria-hidden':'true'},marks[n.state]),
        el('div',{},el('strong',{},n.title+(n.optional?' (optional)':'')),
          el('span',{className:'ptWord'},' · '+words[n.state]),
          p(n.detail,'quiet'),...(n.source&&n.state!=='off'?[p(n.source,'quiet ptSource')]:[])))
      li.dataset.state=n.state
      if(n.state==='next')li.setAttribute('aria-current','step')
      list.append(li)
    }
    return [h('Pack track'),
      el('p',{className:'ptCount',role:'status'},m.done+' of '+m.total+' steps done. Each one is read from what you actually did on this device. No timer, nothing expires.'),
      list]
  }
  function crates(){
    const live=[sample,...shelf].filter(x=>x.state!=='removed')
    const grid=el('div',{className:'ptCrates'})
    for(const [kind,k] of Object.entries(kinds)){
      const n=live.filter(x=>x.kind===kind).length
      const fig=el('figure',{className:'ptKind'},el('pre',{'aria-hidden':'true'},crateArt(kind)),
        el('figcaption',{},el('strong',{},k.name),' · '+k.tag+' · '+n+' on your shelf',p(k.note,'quiet')))
      fig.dataset.kind=kind
      grid.append(fig)
    }
    return [h('Four crates'),grid]
  }
  function clearHistory(){
    const key='history'
    const row0=keyed(button('Clear track history',()=>{
      if(!log.length)return say('Track history is already empty.')
      askRemove(key)
    }),'history')
    if(confirming!==key)return row0
    const m=historyLoss({packs:[sample,...shelf],log,rest:restProgress((()=>{try{return localStorage.getItem('hexgenie.v1.rest')}catch{return null}})())})
    const lines=['This forgets '+count(m.events,'logged event')+': opened '+m.opened+', kept '+m.kept+', removed '+m.removed+', imported '+m.imported+'.',
      m.lost.length?'These steps would show as not done: '+m.lost.join(' · ')+'.':'No step goes back to not done, because your packs still show them.']
    if(m.detail.length)lines.push('Counts would no longer show (times opened, items kept and left behind) for: '+m.detail.join(' · ')+'.')
    lines.push('Your packs, kept items and look are not changed.','Undo is offered right after, until you change a pack or reload.')
    return confirmBox({label:'Confirm clearing track history',title:'Clear the whole track history?',lines,yes:'Yes, clear history',no:'Keep history',back:'history',key,
      go:()=>{
        undo={kind:'history',log,text:'Track history cleared: '+count(m.events,'event')+' forgotten. Your packs are unchanged. Undo puts them back.'}
        log=[];confirming=''
        write('packtrack',{format:'pack-track-v1',events:log})
        say('Track history cleared. Your packs are unchanged.')
        re();focusKey('undo')
      }})
  }
  function owner(){
    const box=el('details',{className:'ptOwner'},el('summary',{},'Who owns these'),
      p('You do. Packs, your choices and this track live only in this browser on this device. There is no account, sync, purchase, donation or upload.'),
      p('Keys: hexgenie.v1.pack · hexgenie.v1.packshelf · hexgenie.v1.packtrack · hexgenie.v1.beforePack. '+(offline?'Storage failed, so this session only is kept.':''),'quiet'),
      ...undoView('history'),clearHistory())
    box.open=ownerOpen||confirming==='history'||undo?.kind==='history'
    box.addEventListener('toggle',()=>{ownerOpen=box.open})
    return box
  }

  function show(){
    const root=el('div',{className:'packTrack'},
      ...undoView('pack'),...sampleView(),...shelf.map(card),
      h('Add a pack'),
      p('A pack file is a small list of names. It carries no code, links or permissions. Nothing here buys, downloads or turns on anything.','quiet'),
      upload('Import pack file','.json',8192,importPack),
      ...track(),...crates(),owner())
    return [root]
  }
  return {show,get sample(){return sample},get shelf(){return [...shelf]},get log(){return log.map(e=>[...e])}}
}
