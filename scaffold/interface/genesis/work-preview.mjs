import {el,p,button,row} from './controls.mjs'
import {parseCard} from './work-model.mjs'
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

function crossing(value,signal,coordinator){
  const level=parseCourse(value)
  let state=spawn(level)
  const previous=[]
  // One attempt, from the first move to the gate. Undo stays in the same attempt, so winning again after it adds nothing.
  let attempt=null
  async function finished(){
    // Only the course as shipped counts: an edited one can be a single step long.
    if(value!==course||!coordinator?.isLive?.()||attempt.sent)return
    const mine=attempt
    mine.sent=true
    try{
      const got=await coordinator.playRun({run_id:mine.id,game:'lanterns',level:1,tried:level.stars+mine.falls,
        correct:level.stars,seconds:Math.max(.001,(performance.now()-mine.since)/1000)})
      kept.textContent='Saved to your progress: '+got.xp+' XP.'+(got.opened?' Level '+got.opened+' of '+got.skill+' is open.':'')
    }catch(error){
      mine.sent=false
      kept.textContent='Not saved: '+(error?.message??error)
    }
  }
  const stage=el('pre',{id:'crossing',tabIndex:0,role:'img'})
  stage.style.setProperty('--tiles',level.width)
  const counter=el('output',{'aria-live':'polite'})
  const status=p('','quiet')
  const kept=p('','quiet')
  kept.id='crossingKept'
  kept.setAttribute('aria-live','polite')
  const undo=button('Undo move',()=>{if(previous.length){state=previous.pop();paint()}})
  const save=()=>{previous.push(state);if(previous.length>80)previous.shift()}
  const restart=button('Restart',()=>{save();state=spawn(level);attempt=null;kept.textContent='';paint()})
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
  }
  function move(key){
    const next=play(level,state,key)
    if(next===state)return
    save();state=next;paint()
    attempt??={id:'lanterns:'+crypto.randomUUID(),falls:0,since:performance.now(),sent:false}
    if(next.note===fell)attempt.falls++
    if(next.won)finished()
    signal('game',state.won?'Lantern Crossing complete.':counter.textContent)
  }
  stage.onkeydown=e=>{
    const keys={ArrowLeft:'left',ArrowRight:'right',ArrowUp:'jump',' ':'wait'},key=Object.hasOwn(keys,e.key)?keys[e.key]:null
    if(!key||e.metaKey||e.ctrlKey||e.altKey)return
    e.preventDefault();e.stopPropagation();move(key)
  }
  paint()
  return [el('div',{className:'crossingBox'},el('strong',{},'Lantern Crossing'),stage,counter,status,kept,
    row(...controls),row(undo,restart)),p('Each press moves one turn. Jump before ^, then move right while airborne. Editing restarts the level.','quiet')]
}

export function previewInto(preview,mode,value,signal,toggle,coordinator){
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
