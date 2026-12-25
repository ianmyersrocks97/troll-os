// "Your progress": what one person did, what that opened, and the kinds of game they left out. Owner ruling 24 Dec 2026:
// personal only, no tokens, no clock running, nothing is ever taken away.
import {el,p,h,button} from './controls.mjs'

const kinds={hand_eye:'Hand-eye coordination',speed:'Speed',reading:'Reading',maths:'Maths',hearing:'Hearing',moving:'Moving about',camera:'A camera'}
const title=s=>s[0].toUpperCase()+s.slice(1).replaceAll('_',' ')
const kiosk=c=>String(c?.baseUrl??'').startsWith('kiosk:')

// The kiosk bridge only reads a fixed list of things, so progress is neither shown nor saved there.
export const keeps=c=>!!c?.isLive?.()&&!kiosk(c)
// Who is signed in, or null for a guest.
export async function person(coordinator){
  const got=await coordinator.profilesList()
  return got.guest_active?null:got.active_profile?.id??got.active_profile??null
}
export function plainly(error){
  if(error?.status===423)return 'HIVE is stopped. Try again when it is running.'
  if(error?.status===403)return 'Progress is hidden while a guest is here.'
  if(error?.status===409)return 'Somebody else is signed in now.'
  return error?.status?'HIVE could not do that ('+error.status+').':'HIVE did not answer.'
}

// One finished game, saved once for the person who played it. `changed` runs whenever an attempt's message changes.
export function runKeeper(coordinator,changed){
  // Whose attempt this is, asked once. Only a question that got no answer is asked again: a failed save never is a
  // reason to look again, somebody else may be signed in by then.
  const ask=mine=>mine.who=person(coordinator).catch(error=>{mine.who=null;throw error})
  return {
    // `who` when the game already knows who is playing (null: a guest). Without it, the question is asked now.
    start(who){
      const mine={since:performance.now(),sent:false,retry:false,said:'',run:null,who:who===undefined?null:Promise.resolve(who)}
      if(who===undefined&&keeps(coordinator))ask(mine).catch(()=>{})
      return mine
    },
    // `what` is {game,level,tried,correct}. It is fixed the first time, so a resend is the same run.
    async finish(mine,what){
      if(!keeps(coordinator)||mine.sent)return null
      mine.sent=true
      mine.retry=false
      mine.said='Saving.'
      changed()
      const seconds=(performance.now()-mine.since)/1000
      mine.run??={run_id:what.game+':'+crypto.randomUUID(),...what,...(seconds<86400?{seconds:Math.max(.001,seconds)}:{})}
      let got=null
      try{
        const profile=await (mine.who??ask(mine))
        if(!profile)mine.said='Not kept while a guest is here.'
        else{
          got=await coordinator.playRun({...mine.run,profile})
          mine.said='Saved to your progress: '+got.xp+' XP.'+(got.opened?' Level '+got.opened+' of '+got.skill+' is open.':'')
        }
      }catch(error){
        mine.said='Not saved. '+plainly(error)
        mine.retry=error?.status!==409&&error?.status!==400
        mine.sent=false
      }
      changed()
      return got
    },
  }
}

export function createProgressPanel({coordinator}={}){
  const box=el('div',{id:'playProgress'})
  const status=el('p',{id:'playSaid',role:'status',className:'quiet'})
  let asked=0,shown
  const tell=(text,...more)=>{shown=undefined;box.replaceChildren(p(text,'quiet'),...more)}
  // A late answer is dropped when a newer request or another person came after it.
  async function load(){
    const mine=++asked
    status.textContent=''
    if(!keeps(coordinator))return tell(kiosk(coordinator)?'Progress is not shown or saved on this screen.':
      'Progress is kept by HIVE on this computer. It is not running, so nothing is saved.')
    tell('Loading.')
    try{
      const got=await person(coordinator)?await coordinator.playProgress():null
      if(mine!==asked)return
      if(got)paint(got)
      else{tell('Hidden while a guest is here.');shown=null}
    }catch(error){
      if(mine===asked)tell(plainly(error),button('Try again',load))
    }
  }
  function paint(got){
    shown=got.profile
    const fits=p('','quiet')
    const listed=games=>{fits.textContent='Games that fit you: '+(games.map(g=>g.name).join(', ')||'none')+'. Work can always be done without a game.'}
    const ticks=got.needs.map(need=>el('input',{type:'checkbox',value:need,checked:got.avoid.includes(need)}))
    const group=el('fieldset',{},el('legend',{},'Leave out games that need'),
      ...ticks.map(t=>el('label',{className:'line'},t,kinds[t.value]??title(t.value))))
    for(const t of ticks)t.parentElement.style.justifyContent='flex-start'
    // The ticks stay as they are whatever happens to the save. They are locked while it runs, the button keeps the focus.
    const save=button('Save my choice',async()=>{
      if(group.disabled)return
      const mine=++asked
      group.disabled=true
      status.textContent='Saving.'
      let saved=false
      try{
        await coordinator.playAvoid({profile:got.profile,avoid:ticks.filter(t=>t.checked).map(t=>t.value)})
        if(mine!==asked)return
        saved=true
        status.textContent='Saved.'
        const now=await coordinator.playProgress()
        if(mine!==asked)return
        if(now.profile===got.profile)listed(now.games)
        else load()
      }catch(error){
        if(mine!==asked)return
        if(error?.status===409||error?.status===403){
          await load()
          if(asked!==mine+1)return
        }
        status.textContent=(saved?'Saved, but the list of games is not up to date. ':'Not saved. ')+plainly(error)
      }finally{group.disabled=false}
    },'primary')
    listed(got.games)
    box.replaceChildren(
      p(got.skills.length?'XP so far: '+got.xp:'Nothing finished yet. There is no hurry.'),
      ...got.skills.map(s=>p(title(s.skill)+': level '+s.level+' · '+s.xp+' XP · '+s.runs+(s.runs===1?' run':' runs'))),
      ...got.best.map(b=>p('Your best at '+b.name+', level '+b.level+': '+b.seconds_per_piece.toFixed(1)+' s each','quiet')),
      group,save,fits)
  }
  coordinator?.onProfileChange?.(()=>{if(box.isConnected)load()})   // opening it reads it anyway
  return {
    // The profile list was read again: who is really here may not be who this shows.
    seen(id){if(box.isConnected&&id!==shown)load()},
    panel(){
      load()
      return [el('section',{'aria-label':'Your progress'},h('Your progress'),p('Only you see this. It moves at your pace.','quiet'),box,status)]
    },
  }
}
