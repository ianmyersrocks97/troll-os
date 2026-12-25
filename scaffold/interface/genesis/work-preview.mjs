import {el,p,button,row} from './controls.mjs'
import {parseCard} from './work-model.mjs'
import {keeps,person,plainly} from './play-progress.mjs'
import {course,fell,parseCourse,drawCourse,play,spawn} from './work-game.mjs'

function ticket(value,signal){
  const data=parseCard(value)
  const form=el('form',{className:'ticket '+data.ink,autocomplete:'off'})
  const field=el('input',{id:'ticketName',maxLength:48,required:true,placeholder:'Your name',spellcheck:false})
  const output=el('output',{'aria-live':'polite'})
  form.append(el('div',{className:'workStamp','aria-hidden':'true'},' /\\      *\n/==\\  .   \n\\______/> \n ~~~~~~~~ '),
    el('strong',{},data.title),el('label',{},data.label,field),
    el('button',{type:'submit'},data.button),output)
  form.onsubmit=e=>{
    e.preventDefault()
    const name=field.value.trim()
    output.textContent=name?data.message+', '+name+'!':'Enter a name first.'
    signal('code','Ticket preview only. No data sent.')
  }
  field.oninput=()=>{output.textContent=''}
  return [form,p('Edit the five strings in Ticket.json. Ink can be gold, cyan or violet.','quiet')]
}

let unhear=null
function crossing(value,signal,coordinator){
  const level=parseCourse(value)
  let state=spawn(level)
  const previous=[]
  // One attempt, from the first move to the gate. It travels with the undo list, so undoing a win or a restart
  // comes back to the same attempt: winning again adds nothing, and its falls and time still count.
  let attempt=null
  // Only the course as shipped counts: an edited one can be a single step long.
  const counts=value===course&&keeps(coordinator)
  async function finished(mine){
    if(!counts||mine.sent)return
    mine.sent=true
    mine.retry=false
    mine.said='Saving.'
    keptNow()
    const seconds=(performance.now()-mine.since)/1000
    // Fixed at the first win, so a later resend is the same run.
    mine.run??={run_id:'lanterns:'+crypto.randomUUID(),game:'lanterns',level:1,tried:level.stars+mine.falls,correct:level.stars,
      ...(seconds<86400?{seconds:Math.max(.001,seconds)}:{})}
    try{
      const profile=await (mine.who??ask(mine))
      if(!profile)mine.said='Not kept while a guest is here.'
      else{
        const got=await coordinator.playRun({...mine.run,profile})
        mine.said='Saved to your progress: '+got.xp+' XP.'+(got.opened?' Level '+got.opened+' of '+got.skill+' is open.':'')
      }
    }catch(error){
      mine.said='Not saved. '+plainly(error)
      mine.retry=error?.status!==409&&error?.status!==400
      mine.sent=false
    }
    keptNow()
  }
  // Whose attempt this is, asked once. Only a question that got no answer is asked again: a failed save never is a
  // reason to look again, somebody else may be signed in by then.
  const ask=mine=>mine.who=person(coordinator).catch(error=>{mine.who=null;throw error})
  function start(){
    attempt={falls:0,since:performance.now(),sent:false,retry:false,said:'',run:null,who:null}
    if(!counts)return
    ask(attempt).catch(()=>{})
  }
  function keptNow(){
    const said=state.won&&attempt?.said||''
    if(kept.textContent!==said)kept.textContent=said
    again.hidden=!(state.won&&attempt?.retry)
  }
  const stage=el('pre',{id:'crossing',tabIndex:0,role:'img'})
  stage.style.setProperty('--tiles',level.width)
  const counter=el('output',{'aria-live':'polite'})
  const status=p('','quiet')
  const kept=p('','quiet')
  kept.id='crossingKept'
  kept.setAttribute('aria-live','polite')
  const again=button('Save again',()=>finished(attempt))
  const undo=button('Undo move',()=>{if(previous.length){[state,attempt]=previous.pop();paint()}})
  const save=()=>{previous.push([state,attempt]);if(previous.length>80)previous.shift()}
  const restart=button('Restart',()=>{save();state=spawn(level);attempt=null;paint()})
  const controls=['Left','Jump','Right','Wait'].map(k=>button(k,()=>move(k.toLowerCase())))
  const mountains=['     .--.          .  ','  __/    \\__      /\\  ',' /   /\\     \\____/  \\_']
  const ink={'*':'gold','>':'cyan','@':'runner','^':'spikes','#':'platform'}
  function paint(){
    const map=drawCourse(level,state).split('\n')
    // Decorative ridges are outside the playable rows.
    stage.replaceChildren(el('span',{className:'ridges'},mountains.map(s=>s.slice(0,level.width)).join('\n')+'\n'))
    for(const [i,line] of map.entries()){
      if(i)stage.append('\n')
      for(const run of line.match(/(.)\1*/g))stage.append(run[0]===' '?run:el('span',{className:ink[run[0]]},run))
    }
    stage.setAttribute('aria-label','Lantern Crossing. Runner at column '+(state.x+1)+', row '+(state.y+1)+
      '. Arrow keys to move, up to jump and space to wait.')
    counter.textContent='* '+state.held.length+'/'+level.stars+'  ·  Turn '+state.turn
    status.textContent=state.note||(state.vy<0?'Rising.':state.vy>0?'Falling.':'Collect every * and reach >.')
    undo.disabled=!previous.length
    for(const b of controls)b.disabled=state.won
    keptNow()
  }
  function move(key){
    const next=play(level,state,key)
    if(next===state)return
    if(!attempt)start()
    save();state=next;paint()
    if(next.note===fell)attempt.falls++
    if(next.won)finished(attempt)
    signal('game',state.won?'Lantern Crossing complete.':counter.textContent)
  }
  stage.onkeydown=e=>{
    const keys={ArrowLeft:'left',ArrowRight:'right',ArrowUp:'jump',' ':'wait'},key=Object.hasOwn(keys,e.key)?keys[e.key]:null
    if(!key||e.metaKey||e.ctrlKey||e.altKey)return
    e.preventDefault();e.stopPropagation();move(key)
  }
  paint()
  // Somebody else sits down: their own game from the start, and nothing of the last person on it.
  unhear=coordinator?.onProfileChange?.(()=>{previous.length=0;attempt=null;state=spawn(level);paint()})
  return [el('div',{className:'crossingBox'},el('strong',{},'Lantern Crossing'),stage,counter,status,kept,again,
    row(...controls),row(undo,restart)),p('Each press moves one turn. Jump before ^, then move right while airborne. Editing restarts the level.','quiet')]
}

export function previewInto(preview,mode,value,signal,toggle,coordinator){
  unhear?.()
  unhear=null
  preview.replaceChildren()
  try{
    if(mode==='card')return preview.append(...ticket(value,signal))
    if(mode==='game')return preview.append(...crossing(value,signal,coordinator))
    if(!value)return preview.append(p('Type a note, open a text file or load a sample.','quiet'))
    const lines=value.split('\n')
    for(const [i,s] of lines.slice(0,160).entries()){
      const task=/^\s*[-*] \[([ xX])\]\s*(.*)$/.exec(s)
      if(task){
        const tick=el('input',{type:'checkbox',checked:task[1]!==' ',id:'task-'+i,
          'aria-label':'Task on line '+(i+1),onchange:()=>toggle(i)})
        preview.append(el('label',{className:'workTask'},tick,el('span',{},task[2]||'Line '+(i+1))))
        continue
      }
      const tag=s.startsWith('# ')?'h2':s.startsWith('## ')?'h3':'p'
      preview.append(el(tag,{},s.replace(/^#{1,2} /,'')||' '))
    }
    if(lines.length>160)preview.append(p('Showing the first 160 lines.','quiet'))
  }catch(error){
    preview.replaceChildren(p('Preview paused','workWarning'),p(error.message))
  }
}
