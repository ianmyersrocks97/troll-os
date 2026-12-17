import {fileButton,$,el,p,h,row,line,choice,button,input,say,store,restored,upload,download,simpleClock} from './controls.mjs'
import {themes,makeLook,readLook,moods,materials,ramps,createPack,readPack,openPack,keepItems,removeItem,packFacts} from './world.mjs'
import {createMap} from './pantheon.mjs'
import {loadShape} from './words.mjs'
import {editor} from './work.mjs'
import {phoneKeys,clockFace} from './instruments.mjs'
import {materialPanel} from './material-controls.mjs'
import {tierPanel} from './tiers.mjs'
import {createRest} from './rest.mjs'

const keyOf=s=>s[0].toUpperCase()+s.slice(1)
const names={settings:'Settings',messages:'Messages',clock:'Clock',phone:'Phone',work:'Work',map:'World map',forge:'Forge',packs:'Packs',help:'Guide',setup:'First steps',sleep:'Rest',inbox:'On return',text:'Text view',tiers:'Tiers'}
const describe=id=>({'mood.space':'Space colors','material.crystal':'Crystal touch','ramp.letters':'Letters only'})[id]
export const pageTitle=k=>names[k]
const check=(label,checked,fn)=>{
  const c=el('input',{type:'checkbox',checked})
  c.onchange=()=>fn(c.checked)
  return el('label',{className:'line'},label,c)
}
const items=['mood.space','material.crystal','ramp.letters']
const initial=()=>createPack({id:'pack.local.genesis',items,needs:{vram_gb:0,disk_mb:0}})
const readStock=s=>{
  const a=readPack(s)
  if(a.id!=='pack.local.genesis'||JSON.stringify(a.items)!==JSON.stringify(items))throw Error('Unexpected pack')
  return a
}
const readText=s=>{
  const x=JSON.parse(s)
  if(typeof x!=='string'||x.length>2000)throw Error('Invalid text')
  return x
}

export function places(api){
  const {state,refresh,navigate,signal,home,engine}=api
  const work=editor()
  const rest=createRest({navigate,appendToWork:work.appendRest})
  const back=[]
  let number='',message=restored('message',readText,'')
  let pack=restored('pack',readStock,initial())
  let lookBeforePack=restored('beforePack',readLook,null)
  let step=restored('step',s=>{const n=JSON.parse(s);return Number.isInteger(n)&&n>=0&&n<=4?n:0},0)
  let avatar=restored('name',readText,'Butler')
  const link=(key,label=names[key])=>button(label,()=>navigate(key))
  const re=()=>navigate(state.page,false)
  function change(next,record=true){
    const look=readLook(JSON.stringify(next))
    if(record){back.push(state.look);if(back.length>40)back.shift()}
    state.look=look;refresh()
    if(!store('look',look))say('Appearance changed for this session only.')
  }
  function settings(){
    const pref=(k,v)=>{state[k]=v;refresh();store('access',{motion:state.motion,contrast:state.contrast,size:state.size})}
    return [
      h('Reading'),
      choice('Motion',state.motion,[['auto','Use system'],['full','Full'],['reduce','Reduced']],v=>pref('motion',v)),
      check('High contrast',state.contrast,v=>pref('contrast',v)),
      choice('Text size',String(state.size),[['1','Standard'],['1.15','Large'],['1.3','Largest']],v=>pref('size',+v)),
      h('Appearance'),row(link('forge'),link('map'),link('packs'),link('text')),
      h('On this device'),row(link('work'),link('tiers'),link('setup'),link('inbox'),link('sleep'),link('help')),
      p('No external accounts, microphone or background scans. Only files you open are read.','quiet'),
      el('details',{},el('summary',{},'Local storage and permissions'),
        rest.settings(),
        p('Preferences, a saved draft and local packs stay in this browser. File selection grants a single read. The Genie cannot reopen a source file by itself.'),
        button('Forget saved drafts',()=>{
          if(!confirm('Remove both saved message and work drafts from this browser? Open working copies will remain.'))return
          try{localStorage.removeItem('hexgenie.v1.draft');localStorage.removeItem('hexgenie.v1.message');say('Saved drafts removed.')}catch{say('Could not clear local storage.')}
        })),
      el('details',{},el('summary',{},'Font license'),el('pre',{id:'fontInfo'},$('license').content.textContent))
    ]
  }
  function forge(){
    const l=state.look
    const update=k=>v=>{change({...state.look,[k]:v});signal('rest',keyOf(v)+' applied.')}
    return [
      h('Anvil / live appearance'),
      choice('Material',l.material,materials,update('material')),
      choice('Mood',l.mood,moods,update('mood')),
      choice('Glyphs',l.ramp,ramps,update('ramp')),
      p('Press the Genie, drag and release. Stretch with two fingers or hold Shift while dragging.','quiet'),
      ...materialPanel(api),
      h('Shape rack'),
      row(...builtinPoints.map(s=>button(keyOf(s.id),()=>signal('custom','Showing '+s.id+'.',{shape:s}))),
        upload('Load shape','.json',65536,s=>{
          try{const shape=loadShape(JSON.parse(s));signal('custom','Showing '+shape.id+'.',{shape})}
          catch(e){signal('failure','Shape rejected. Choose a valid point file.');throw e}
        })),
      h('Save a look'),
      row(button('Undo look',()=>{if(back.length){change(back.pop(),false);re()}else say('No earlier look in this session.')}),
        button('Reset to stock',()=>{change(makeLook());re()}),
        fileButton('Export look',()=>download('HexGenie-look.json',JSON.stringify(state.look,null,2),'application/json'),'primary'),
        upload('Import look','.json',16384,s=>{change(readLook(s));re();say('Look restored.')})),
      row(link('map','Edit places and names'),link('packs'))
    ]
  }
  const map=createMap(api,change,re)
  function packs(){
    const facts=packFacts(pack)
    const keep=()=>{
      if(!store('pack',pack))say('Packs are available in this session only.')
      re()
    }
    const header=[h('Local · First light'),el('pre',{'aria-hidden':'true'},'    +---+---+\n   /___/___/|\n   |   #   ||\n   |___#___|/'),
      p('Three included looks. Keep one or two. No download or dedicated GPU needed.'),
      p(facts.changes.map(describe).join(' · '),'quiet')]
    if(pack.state==='sealed')return [...header,button('Open local pack',()=>{pack=openPack(pack);keep();signal('speak','Choose your looks.',{rate:12})},'primary')]
    if(pack.state==='open'){
      const selection=new Set()
      const keepBtn=button('Keep selected',()=>{
        if(selection.size<1||selection.size>2)return say('Choose one or two items.')
        lookBeforePack=state.look;store('beforePack',lookBeforePack)
        pack=keepItems(pack,[...selection])
        const look={...state.look}
        for(const s of selection){const [key,v]=s.split('.');look[key]=v}
        change(look);keep();signal('progress','Your selection is applied.',{value:1})
      },'primary')
      return [...header,...items.map(item=>check(describe(item),false,v=>v?selection.add(item):selection.delete(item))),keepBtn]
    }
    if(pack.state==='kept')return [...header,h('Kept on this device'),...pack.kept.map(item=>line(describe(item),button('Remove',()=>{
      const [key,v]=item.split('.')
      if(state.look[key]===v)change({...state.look,[key]:(lookBeforePack||makeLook())[key]})
      pack=removeItem(pack,item);keep()
    })))]
    return [h('Shelf empty'),p('Your local pack was removed.'),button('Create local pack',()=>{pack=initial();keep()})]
  }
  function setup(){
    const titles=['Welcome','Your guide','Your files','Your world','First task']
    const scenes=[
      ()=>p('I’m your local guide. Hold me to find the four starting places. Tap me to come home.'),
      ()=>input('Call me',avatar,(v,f)=>{avatar=v.trim().slice(0,24)||'Butler';f.value=avatar;store('name',avatar);refresh()}),
      ()=>p('I can read the sample reports here. To use your own text, choose one file in Work. I do not scan your folders.'),
      ()=>choice('Choose a world',state.look.theme,Object.keys(themes),v=>change({...makeLook(v),mood:state.look.mood,material:state.look.material,ramp:state.look.ramp})),
      ()=>p('Open Work, type your tasks on separate lines and choose Make checklist. Save on device when ready.')
    ]
    const go=i=>{step=i;store('step',i);re()}
    return [h((step+1)+' / 5 · '+titles[step]),scenes[step](),row(...(step?[button('Previous',()=>go(step-1))]:[]),step===4?link('work','Open Work'):button('Next',()=>go(step+1),'primary'),button('Resume later',home))]
  }
  function show(key){
    if(key==='settings')return settings()
    if(key==='tiers')return tierPanel(api)
    if(key==='forge')return forge()
    if(key==='map')return map()
    if(key==='packs')return packs()
    if(key==='work')return work(api)
    if(key==='setup')return setup()
    if(key==='messages'){
      const box=el('textarea',{value:message,maxLength:2000,'aria-label':'Local message',placeholder:'Write a message to yourself.'})
      box.oninput=()=>{message=box.value}
      return [p('Local drafts only. Nothing is sent.'),box,row(button('Save draft',()=>say(store('message',message)?'Draft saved on this device.':'Storage unavailable.'),'primary'),link('work'),link('map'),link('packs'))]
    }
    if(key==='phone'){
      const out=el('div',{id:'digits',className:'center','aria-live':'polite'},number)
      const press=k=>{number=(number+k).slice(0,24);out.textContent=number;signal('dial','Dial pad · On this device.',{key:k})}
      return [p('Offline dial pad. Calls are unavailable.'),out,
        phoneKeys(press),row(button('Backspace',()=>{number=number.slice(0,-1);press('')}),button('Clear',()=>{number='';press('')}))]
    }
    if(key==='clock')return [clockFace(new Date()),p(new Date().toLocaleDateString(undefined,{weekday:'long',year:'numeric',month:'long',day:'numeric'}),'center'),p('Device time','quiet center')]
    if(key==='sleep'||key==='inbox')return rest.show(key)
    if(key==='text'){
      const snapshot=engine.text()
      return [p('Current glyph buffer · selectable text'),el('pre',{id:'plainArt'},snapshot),fileButton('Export text',()=>download('genie.txt',snapshot))]
    }
    return [
      h('Try a sentence'),p('Type a phrase below. Watch the letters gather and return. Tap the Genie to interrupt.'),
      h('Local commands'),p('Hold or press F2 for the menu. Type the name of a place or select one here. Escape returns home.'),
      row(...Object.keys(names).filter(k=>!['help','sleep','inbox','text'].includes(k)).map(k=>link(k))),
      h('What is connected'),p('The editor, appearance tools and local packs work here. HIVE generated the sample reports from fixed test files without a model. Live AI, calls and message delivery are off.'),
      p('Type “compare”, “history”, “code” or “game” for a glyph illustration. No program will be executed.','quiet')]
  }
  return {show,get name(){return avatar},get step(){return step}}
}
