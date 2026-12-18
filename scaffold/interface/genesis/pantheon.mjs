// Charter: 4B, M3, D-PANTHEON-ROSTER (HANDSFREE_LEVEL = H0).
// S7 Pantheon Map + declarative Forge RoleRoster. Places.mjs map(): `const map=createMap(api,change,re)`, then call
// `map()` for an array of DOM nodes. Nothing here grants membrane privilege or alters egress.
import {fileButton,el,p,h,row,choice,input,button,upload,download,say} from './controls.mjs'
import {themes,roles,characteristics,placeRole,makeLook,readLook,placeSubareas,mappingChoices} from './world.mjs'

const r=String.raw
const COLS=30   // scenery width; tiles are 9 columns by 3 rows. ASCII only so any monospace font aligns.
const rep=(s,n=COLS)=>s.repeat(Math.ceil(n/s.length)).slice(0,n)
const PLACES=Object.keys(characteristics.places)
const ROLES=Object.keys(roles)
const keyOf=s=>s[0].toUpperCase()+s.slice(1)
const ENTER={settings:'Settings',messages:'Messages',phone:'Phone',clock:'Clock',forge:'Forge'}
const SHORTCUT={settings:[['tiers','Tiers']],messages:[['work','Work']],phone:[],clock:[],forge:[['packs','Packs']]}
const SUBAREA={research:'Read and look things up.',practice:'Rehearse with sample material.',experimentation:'Try changes you can roll back.'}
const TRAIL=20

// One data object per theme: swapping a theme is data only (PAN-12). Tile order follows PLACES.
export const glyphMaps={
  greek:{title:'Olympian ridge',aura:['+ . + . +','. + . + .'],
    layout:[['settings'],['clock','messages'],['phone','forge']],
    top:[r`.   /\      .      /\    .`,r` /\/  \/\_  o   o  /\/\ `],
    bands:[rep(r`_.-'`),rep('~-'),rep(r`o , . `)],
    tiles:{settings:[r`  _/^\_`,' /_|_|_\\',r` |_|_|_|`],messages:[r`~~\|/~~`,r`   |`,r` __|__`],
      phone:[r` \|/ \|/`,r` -*- -*-`,r`~~~~~~~~`],clock:[r` .===.`,r`  \:/`,'  /_\\'],forge:[r`  ^ ^`,r` |###|=>`,' /___\\']}},
  roman:{title:'Seven hills',aura:['* + * + *','+ * + * +'],
    layout:[['settings'],['messages','clock'],['forge','phone']],
    top:[r`  ___   ___   ___   ___  `,r` |   | |   | |   | |   | |`],
    bands:[rep('=#'),rep('[]'),rep('_/\\')],
    tiles:{settings:[r` _.-^-._`,r` |^|^|^|`,r` |_|_|_|`],messages:[r`=======>`,r`|o|  |o|`,r`===||===`],
      phone:[r` .----.`,r` | () |`,r` |____|`],clock:['  /--\\',' /____\\',r` ||||||`],forge:[r`   ~ ~`,r` [####]`,r` |_##_|`]}},
  egyptian:{title:'River and sand',aura:['. o . o .','o . o . o'],
    layout:[['settings'],['messages','clock'],['phone','forge']],
    top:[r`   /\          /\      .`,r`  /  \   .    /  \  /\ `],
    bands:[rep('~'),rep(r`|/ ~`),rep(r`. :`)],
    tiles:{settings:[r`   (O)`,r` \_____/`,r` ~~~~~~~`],messages:[r` |-|-|-|`,r` | @ @ |`,r` |_____|`],
      phone:[' /|   |\\',r` ||   ||`,r` ||___||`],clock:[r`  __|__`,r` \_/ \_/`,r`   _|_`],forge:['  /|\\',r`  |#|`,r` _|#|_`]}},
  chinese:{title:'Mist and peaks',aura:['~ * ~ * ~','* ~ * ~ *'],
    layout:[['settings'],['clock','messages'],['forge','phone']],
    top:[r` ~    /\  ~   /\/\   ~  `,r`  ~ /\/  \/ ~ /  \   ~`],
    bands:[rep(r`~ @ `),rep(r`.~'`),rep(r`^ ^ v`)],
    tiles:{settings:[r` _/\_`,'/____\\',r` |[]|`],messages:[r`  _.-._`,' /     \\',r`~~~~~~~~~`],
      phone:[r`_/\_/\_`,r`|__||__|`,r`|_|__|_|`],clock:[r`  _/\_`,' / () \\',r` |_()_|`],forge:[r` _/\_ ~`,r` |####|`,r` |____|`]}},
  hindu:{title:'Lotus and steps',aura:['* . * . *','. * . * .'],
    layout:[['settings'],['messages','clock'],['phone','forge']],
    top:[r`  _/\_   _/\_   _/\_  `,r`  |==|   |==|   |==|  `],
    bands:[rep(r`(@)~`),rep('=-'),rep(r`_.-`)],
    tiles:{settings:[r`  _/\_`,r`  |==|`,r` _|==|_`],messages:[r`  ,---.`,r` O--/-O`,r`  '---'`],
      phone:['   /\\','  /::\\',' /::::\\'],clock:[r`  \|/`,r` -(O)-`,'  /|\\'],forge:[r` _[^]_`,r` |####|`,r` |____|`]}}
}
const block=(rows,w)=>{const pad=' '.repeat(Math.floor((w-Math.max(...rows.map(s=>s.length)))/2));return rows.map(s=>(pad+s).padEnd(w)).join('\n')}
const centre=s=>' '.repeat(Math.floor((COLS-s.length)/2))+s
export const tileText=(theme,place)=>block(glyphMaps[theme].tiles[place],9)
export const sceneryText=(theme,band)=>{const m=glyphMaps[theme];return (band==='top'?m.top:[m.bands[band]]).map(centre).join('\n')}

// Pure helpers (unit tested).
export function readNames(json,look){
  if(typeof json!=='string'||json.length>4096)throw Error('Names file is missing or too large')
  let o;try{o=JSON.parse(json)}catch{throw Error('Names file is not valid JSON')}
  if(o===null||typeof o!=='object'||Array.isArray(o)||Object.keys(o).sort().join()!=='names,places')throw Error('Names file has the wrong fields')
  const {names,places}=readLook(JSON.stringify({...look,names:o.names,places:o.places}))  // exact keys, 1-32 plain characters
  return {names,places}
}
export function candidates(look,kind,key,story=[]){
  if(!['names','places'].includes(kind)||!Object.hasOwn(look[kind],key))throw Error('Unknown slot')
  return [...new Set([look[kind][key],...story,...Object.values(themes).map(t=>t[kind][key])])]
}
export const clashes=draft=>['names','places'].flatMap(k=>{
  const seen=new Set();return Object.values(draft[k]).filter(v=>seen.has(v)||!seen.add(v))
})
export const changes=(look,draft)=>['names','places'].flatMap(k=>Object.keys(draft[k]).filter(s=>draft[k][s]!==look[k][s])
  .map(s=>({kind:k,slot:s,label:k==='names'?keyOf(s):ENTER[s]+' place',from:look[k][s],to:draft[k][s]})))

// `re` is accepted for the caller's signature; this view redraws itself, so a full page rebuild is never needed.
export function createMap(api,change,re){
  const {state,navigate}=api
  let root,picked='settings',roleKey=placeRole[picked],sub=null,draft=null,story='',storyOpen=false,note=''
  const trail=[]
  const snap=l=>({theme:l.theme,names:{...l.names},places:{...l.places}})
  const same=(a,b)=>JSON.stringify(snap(a))===JSON.stringify(snap(b))
  function commit(next,message){
    const before=state.look
    change(next)                       // throws, leaving state untouched, if anything is invalid
    if(!same(before,state.look)){trail.push(snap(before));if(trail.length>TRAIL)trail.shift()}
    if(message)say(message)
  }
  const key=(node,k)=>(node.dataset.k=k,node)
  function pick(id){picked=id;roleKey=placeRole[id];sub=null;draw()}
  function rename(group,k,v,field){
    try{commit({...state.look,[group]:{...state.look[group],[k]:v}});draw()}
    catch(e){field.value=state.look[group][k];say(e.message)}
  }

  function site(look,id){
    const m=glyphMaps[look.theme],on=id===picked
    const b=el('button',{type:'button',className:'panSite',onclick:()=>pick(id)},
      el('span',{className:'panAura','aria-hidden':'true'},el('span',{className:'a'},m.aura[0]),el('span',{className:'b'},m.aura[1])),
      el('span',{className:'panTile','aria-hidden':'true'},tileText(look.theme,id)),
      el('span',{className:'panName'},look.places[id]))
    b.dataset.place=id;b.dataset.k='site-'+id
    if(on)b.setAttribute('aria-current','true')
    return b
  }
  function scene(look){
    const m=glyphMaps[look.theme]
    const art=(band)=>el('pre',{className:'panArt','aria-hidden':'true'},sceneryText(look.theme,band))
    const sites=m.layout.map(ids=>el('div',{className:'panRow'},...ids.map(id=>site(look,id))))
    m.layout.forEach((ids,i)=>sites[i].dataset.n=ids.length)
    const map=el('div',{className:'panMap','aria-label':keyOf(look.theme)+' world map: '+m.title},
      el('div',{className:'panScene'},art('top'),sites[0],art(0),sites[1],art(1),sites[2],art(2)))
    map.setAttribute('role','group')
    return map
  }
  function card(look){
    const traitList=list=>el('ul',{className:'panTraits'},...list.map(t=>el('li',{},t)))
    const subs=placeSubareas(look)[picked]
    const subRow=row(...subs.map(s=>{
      const b=button(s.name,()=>{sub=sub===s.id?null:s.id;draw()});b.dataset.k='sub-'+s.id
      b.setAttribute('aria-pressed',String(sub===s.id));return b
    }))
    const enter=button('Enter '+ENTER[picked],()=>navigate(picked),'primary');enter.dataset.k='enter'
    return [
      h(look.places[picked]),
      el('p',{className:'quiet'},'Place traits · '+characteristics.places[picked].join(' · ')),
      subRow,
      p(sub?keyOf(sub)+': '+SUBAREA[sub]+' A label for now; nothing is attached to it yet.':'Choose a sub-area to see what it is for.','quiet'),
      row(enter,...SHORTCUT[picked].map(([k,label])=>button(label,()=>navigate(k)))),
      key(input('Place name',look.places[picked],(v,f)=>rename('places',picked,v,f)),'place-name'),
      h('Position'),
      key(choice('Position',roleKey,ROLES.map(k=>[k,look.names[k]]),k=>{roleKey=k;draw()}),'position'),
      el('p',{},el('strong',{},look.names[roleKey]),' · '+roles[roleKey]),
      traitList(characteristics.roles[roleKey]),
      p('Role preview · No model assigned or active.','quiet'),
      p('Doing now · Unknown. No model or worker is connected to this view.','quiet'),
      key(input('Display name',look.names[roleKey],(v,f)=>rename('names',roleKey,v,f)),'display-name')
    ]
  }
  function mapper(look){
    const area=el('textarea',{maxLength:1000,value:story,'aria-label':'World description',placeholder:'Paste a short description with character names.'})
    area.oninput=()=>{story=area.value}
    const open=el('details',{open:storyOpen||!!draft},el('summary',{},'Map a new story'))
    open.ontoggle=()=>{storyOpen=open.open}
    const slots=[]
    if(draft){
      const found=mappingChoices(story)
      const slot=(kind,k,label)=>key(choice(label,draft[kind][k],[...new Set([draft[kind][k],...candidates(look,kind,k,found)])],v=>{draft[kind][k]=v;draw()}),'slot-'+kind+'-'+k)
      slots.push(...ROLES.map(k=>slot('names',k,keyOf(k))),...PLACES.map(k=>slot('places',k,ENTER[k]+' place')))
    }
    const list=draft?changes(look,draft):[]
    const dup=draft?clashes(draft):[]
    const apply=button('Apply names',()=>{
      const bad=clashes(draft)
      if(bad.length)return say('Each position and each place needs its own name. Repeated: '+[...new Set(bad)].join(', '))
      try{commit({...state.look,names:{...draft.names},places:{...draft.places}},'Names applied. Roll back below or undo from Forge.');draft=null;draw()}
      catch(e){say(e.message)}
    },'primary');apply.disabled=!list.length||!!dup.length;apply.dataset.k='apply'
    const discard=button('Discard',()=>{draft=null;draw()});discard.dataset.k='discard'
    const suggest=button('Suggest names',()=>{
      const found=mappingChoices(area.value);story=area.value
      draft={names:{...look.names},places:{...look.places}}
      note=found.length?found.length+' names found in your text. Pick one for each slot, then check the preview.':'No names found in your text. Showing names from the five worlds.'
      draw()
    });suggest.dataset.k='suggest'
    open.append(area,row(suggest,upload('Import names','.json',4096,s=>{
      draft=readNames(s,state.look);storyOpen=true;note='Imported names. Check the preview, then apply.';draw()})),
      ...(draft?[p(note,'quiet'),...slots,
        h('Preview before applying'),
        list.length?el('ul',{className:'panPreview','aria-live':'polite'},...list.map(c=>el('li',{},c.label+': '+c.from+' → '+c.to))):p('No changes picked yet.','quiet'),
        ...(dup.length?[p('Repeated names: '+[...new Set(dup)].join(', ')+'. Give each slot its own name.','panWarn')]:[]),
        row(apply,discard)]:[]))
    return open
  }
  function draw(){
    const look=state.look
    const at=document.activeElement?.closest?.('[data-k]')?.dataset.k
    const undo=button('Roll back last change'+(trail.length?' ('+trail.length+')':''),()=>{
      const prev=trail.pop()
      try{change({...state.look,...prev});say('Rolled back to the earlier names.')}catch(e){trail.push(prev);say(e.message)}
      draft=null;draw()
    });undo.disabled=!trail.length;undo.dataset.k='undo'
    root.dataset.theme=look.theme
    root.replaceChildren(
      key(choice('World',look.theme,Object.keys(themes),v=>{
        const skin=makeLook(v);commit({...state.look,theme:v,names:skin.names,places:skin.places});draft=null;draw()
      }),'world'),
      scene(look),...card(look),mapper(look),
      row(undo,fileButton('Export names',()=>download('HexGenie-names.json',JSON.stringify({names:look.names,places:look.places},null,2),'application/json'))),
      row(button('Open Forge',()=>navigate('forge')))
    )
    if(at){const n=root.querySelector('[data-k="'+at+'"]');(n?.matches('button')?n:n?.querySelector('input,select,textarea,button'))?.focus({preventScroll:true})}
  }
  return ()=>{
    root=el('div',{className:'pan'})
    draw()
    return [root]
  }
}

export function forgeRolesSection(api){
  const reg=api.roleRegistry
  if(!reg)return []
  const coord=api.coordinator
  const box=el('section',{className:'forgeRoster',id:'forgeRoster','aria-label':'Forge Role Roster'})
  const drawRoster=()=>{
    const list=reg.list()
    const cards=list.map(r=>{
      const card=el('div',{className:'hold-frame'},
        el('strong',{},r.display_name+' ('+r.id+') · '+r.title),
        p('Skill tree: '+r.skill_tree_id+' · Skin: '+r.theme_skin+' · Scopes: '+(r.allowed_scopes.join(', ')||'none'),'quiet'))
      card.dataset.role=r.id
      return card
    })
    const idBox=el('input',{placeholder:'role-id (e.g. audio-lab)',maxLength:32,'aria-label':'New role id'})
    const nameBox=el('input',{placeholder:'Display name (e.g. Orpheus)',maxLength:40,'aria-label':'New role display name'})
    const titleBox=el('input',{placeholder:'Title (e.g. Stem Mastering)',maxLength:60,'aria-label':'New role title'})
    const scopesBox=el('input',{value:'audio.master',maxLength:80,'aria-label':'Allowed scopes (comma separated)'})
    const addBtn=button('Add Forge role',async()=>{
      const scopes=scopesBox.value.split(',').map(s=>s.trim()).filter(Boolean)
      const def={
        id:idBox.value.trim(),
        display_name:nameBox.value.trim(),
        title:titleBox.value.trim()||nameBox.value.trim(),
        skill_tree_id:'tree.'+idBox.value.trim().replaceAll('-','_'),
        theme_skin:'pond',
        default_pose:'resting',
        allowed_scopes:scopes.length?scopes:['task.custom'],
      }
      try{
        if(coord?.isLive?.()){
          const res=await coord.registerRole(def)
          if(res?.roles)reg.sync(res.roles)
          else reg.register(res?.role||def)
        }else{
          reg.register(def)
        }
        drawRoster()
        say('Registered Forge role '+def.display_name+' ('+def.id+').')
      }catch(e){
        say(e.message)
      }
    },'primary')
    const form=el('fieldset',{className:'hold-frame',id:'addForgeRole'},el('legend',{},'Register extensible Forge role (M3 checked)'),
      el('label',{className:'line'},'Role id',idBox),
      el('label',{className:'line'},'Display name',nameBox),
      el('label',{className:'line'},'Title',titleBox),
      el('label',{className:'line'},'Scopes',scopesBox),
      row(addBtn))
    box.replaceChildren(
      h('Forge roles ('+list.length+')'),
      p('Declarative Pantheon roster shared with HIVE Store. Roles cannot grant membrane or egress privilege.','quiet'),
      ...cards,
      form,
    )
  }
  drawRoster()
  if(coord?.isLive?.()){
    coord.listRoles().then(res=>{if(res?.roles){reg.sync(res.roles);if(box.isConnected)drawRoster()}}).catch(()=>{})
  }
  return [box]
}
