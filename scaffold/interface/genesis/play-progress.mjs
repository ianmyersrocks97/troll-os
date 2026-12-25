// "Your progress": what one person did, what that opened, and the kinds of game they ruled out. Owner ruling 24 Dec 2026:
// personal only, no tokens, no clock running, nothing is ever taken away.
import {el,p,h,button} from './controls.mjs'

const kinds={hand_eye:'Hand-eye coordination',speed:'Speed',reading:'Reading',maths:'Maths',hearing:'Hearing',moving:'Moving about',camera:'A camera'}
const offline='Progress is kept by HIVE on this computer. It is not running, so nothing is saved.'
const title=s=>s[0].toUpperCase()+s.slice(1).replaceAll('_',' ')

export function createProgressPanel({coordinator}={}){
  const box=el('div',{id:'playProgress','aria-live':'polite'})
  let asked=0
  // A late answer is dropped when a newer request or another person came after it.
  async function show(request){
    const mine=++asked
    try{
      const got=await request()
      if(mine===asked)got?paint(got):box.replaceChildren(p('Hidden while a guest is here.','quiet'))
    }catch(error){
      if(mine===asked)box.replaceChildren(p(String(error?.message??error),'quiet'),button('Try again',load))
    }
  }
  function load(){
    box.replaceChildren(p(coordinator?.isLive?.()?'Loading.':offline,'quiet'))
    if(coordinator?.isLive?.())return show(async()=>(await coordinator.profilesList()).guest_active?null:coordinator.playProgress())
  }
  function paint(got){
    const names=Object.fromEntries(got.games.map(g=>[g.id,g.name]))
    const ticks=got.needs.map(need=>el('label',{className:'workTask'},
      el('input',{type:'checkbox',value:need,checked:got.avoid.includes(need)}),el('span',{},kinds[need]??title(need))))
    const save=button('Save my choice',()=>show(async()=>{
      await coordinator.playAvoid({avoid:ticks.map(t=>t.querySelector('input')).filter(t=>t.checked).map(t=>t.value)})
      return coordinator.playProgress()
    }),'primary')
    box.replaceChildren(
      p(got.skills.length?'XP so far: '+got.xp:'Nothing finished yet. There is no hurry.'),
      ...got.skills.map(s=>p(title(s.skill)+': level '+s.level+' · '+s.xp+' XP · '+s.runs+(s.runs===1?' run':' runs'))),
      ...got.best.map(b=>p('Your best at '+(names[b.game]??title(b.game))+', level '+b.level+': '+b.seconds_per_piece.toFixed(1)+' s each','quiet')),
      h('Leave out games that need'),...ticks,save,
      p('Games that fit you: '+(got.games.map(g=>g.name).join(', ')||'none')+'. Work can always be done without a game.','quiet'))
  }
  coordinator?.onProfileChange?.(load)
  return {panel(){
    load()
    return [el('section',{'aria-label':'Your progress'},h('Your progress'),p('Only you see this. It moves at your pace.','quiet'),box)]
  }}
}
