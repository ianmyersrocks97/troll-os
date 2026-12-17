import {el,choice,store,restored,say,button,p,row} from './controls.mjs'
import {materials} from './world.mjs'

const meanings={idle:'Ready',busy:'Working',saved:'Saved',private:'Resting',stream:'Speaking',document:'Documents'}
const defaults={idle:'jelly',busy:'fire',saved:'crystal',private:'cloth',stream:'water',document:'paper'}
export const patterns={jelly:[18],water:[8,25,12],crystal:[10,35,10],cloth:[14,14,14],fire:[13,14,13,14,13],paper:[6,8,6]}
export function readMeaning(s){
  const v=JSON.parse(s)
  if(typeof v?.active!=='boolean'||typeof v?.haptic!=='boolean'||!v.links||
    Object.keys(v.links).length!==6||!Object.keys(defaults).every(k=>materials.includes(v.links[k])))
    throw Error('Invalid material settings')
  return {active:v.active,haptic:v.haptic,links:{...v.links}}
}
export const savedMeaning=()=>restored('feel',readMeaning,{active:false,haptic:false,links:{...defaults}})
export function vibrate(state){
  if(state.meaning.haptic&&!state.reduced&&typeof navigator.vibrate==='function'){
    try{return navigator.vibrate(patterns[state.look.material])}catch{return false}
  }
  return false
}
export function materialPanel({state,refresh,engine,signal}){
  const m=state.meaning
  function save(){
    if(!store('feel',m))say('Material preferences apply to this session only.')
    refresh()
  }
  function toggle(label,key){
    const c=el('input',{type:'checkbox',checked:m[key]})
    c.onchange=()=>{m[key]=c.checked;save();if(key==='haptic'&&m.haptic&&!vibrate(state))say('No vibration available in this view.')}
    return el('label',{className:'line'},label,c)
  }
  const choices=Object.keys(defaults).map(k=>choice(meanings[k],m.links[k],materials,v=>{m.links[k]=v;save()}))
  const tags=el('details',{},el('summary',{},'Give materials a meaning'),
    p('Switch materials when the Genie changes tasks. Forge always previews the material you choose.','quiet'),
    toggle('Match material to task','active'),...choices,
    navigator.vibrate?toggle('Vibrate on touch with full motion','haptic'):p('Touch vibration is unavailable on this device.','quiet'))
  const actions=['think','acting','speak','unknown','explain']
  const labels=['Thinking','Working','Speaking','Unsure','Explaining']
  const demo=el('details',{},el('summary',{},'Preview expressions'),
    row(...actions.map((s,i)=>button(labels[i],()=>signal(s,labels[i]+' · Expression preview.',{rate:16})))))
  if(engine.portraits>0){
    let index=0
    const display=()=>signal('show','Silhouette '+(index+1)+' of '+engine.portraits+' · Local preview.',{index})
    const advance=delta=>{index=(index+delta+engine.portraits)%engine.portraits;display()}
    demo.append(p('Private silhouette study. Keep these local.','quiet'),
      row(button('Previous face',()=>advance(-1)),button('Show face',display),button('Next face',()=>advance(1))))
  }
  return [tags,demo]
}
