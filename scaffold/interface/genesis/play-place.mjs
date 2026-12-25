// One place for one game: whose game it is, which level, and keeping it once. The game only draws itself and says how it ended.
// Every visit and every new game asks who is here, a switch in another tab is not announced to this page. Until the answer the game is
// out of sight and cannot be played, so a game always has an owner and is only ever shown to that person.
import {el,p,h,button,row,choice} from './controls.mjs'
import {keeps,runKeeper,plainly,person} from './play-progress.mjs'

// Reaching the goal is a good run. Anything less counts for XP and never as a good run (the server's line is 80 %).
export const score=(reached,made,tried)=>({tried,correct:reached?tried:Math.min(made,Math.ceil(tried*.8)-1)})

// begin(level) sets up a new game, paint() redraws after `sure` changed, focus() brings the person to it, rest() stops anything moving.
export function playPlace({coordinator,signal=()=>{},id,name,how,goal,top=5,begin,paint=()=>{},focus,rest=()=>{}}){
  const keeper=runKeeper(coordinator,()=>show())
  let open=1,level=1,wanted=1,attempt=null,outcome=null,note='',asked=0
  let owner,sure=false,turn=0   // whose game this is (null: a guest), whether that was just checked, and how often it changed
  const waiting=el('p',{role:'status',className:'quiet'}),retry=button('Try again',()=>ready())
  const wait=el('div',{},waiting,retry),table=el('div')
  const aim=p(''),status=el('p',{role:'status',className:'quiet',id:'said'+id}),pick=el('div')
  const again=button('Save again',()=>save())
  const fresh=button('New game',()=>{restart();ready()})

  function restart(){
    level=Math.min(wanted,open)
    attempt=null;outcome=null;note=''
    begin(level)
    show()
  }
  function levels(){
    pick.replaceChildren(open>1?choice('Level for the next new game',String(wanted),
      Array.from({length:open},(_,i)=>[String(i+1),'Level '+(i+1)+': '+goal(i+1)]),v=>{
        wanted=Number(v)
        if(!attempt)restart()   // nothing played yet, so nothing is lost
      }):'')
  }
  function show(){
    aim.textContent='Level '+level+'. '+goal(level)
    const text=[note,attempt?.said].filter(Boolean).join(' ')
    if(status.textContent!==text)status.textContent=text
    again.hidden=!attempt?.retry
    table.hidden=!sure
    wait.hidden=sure
    paint()
  }
  // The next game follows the highest open level, unless the person chose a lower one.
  // Levels never drop, so a lower answer is only an older one.
  function opened(now){
    now=Math.min(now,top)
    if(now<=open)return
    if(wanted===open)wanted=now
    open=now
    levels()
    if(!attempt)restart()
  }
  async function save(){
    const mine=turn,got=await keeper.finish(attempt,{game:id,level,...outcome})
    if(got&&mine===turn)opened(got.level)
  }
  function belongs(here){
    if(owner===here)return
    turn++
    owner=here
    open=wanted=1
    levels();restart()
  }
  async function look(){
    const mine=++asked
    rest()
    sure=!keeps(coordinator)
    waiting.textContent='Looking up your level.'
    retry.hidden=true
    if(sure&&owner===undefined)belongs(null)
    show()
    if(sure)return
    let got=null
    try{
      if(await person(coordinator))got=await coordinator.playProgress()
    }catch(error){
      if(mine!==asked)return
      if(error?.status!==403){   // 403: a guest came in between the two questions
        waiting.textContent='Your game is waiting. '+plainly(error)
        retry.hidden=false
        return
      }
    }
    if(mine!==asked)return
    belongs(got?.profile??null)
    sure=true
    opened(got?.games.find(g=>g.id===id)?.level??1)
    show()
  }
  async function ready(){
    const mine=asked+1
    await look()
    if(sure&&mine===asked)focus()
  }
  // Off screen there is nothing to hide, and opening the place asks again: only an answer still on its way is dropped.
  coordinator?.onProfileChange?.(()=>{if(table.isConnected)look();else asked++})
  return {
    get sure(){return sure},
    get level(){return level},
    touch(){attempt??=keeper.start(owner)},
    say(text){note=text;show()},
    end(result,text){
      this.touch()
      outcome=result
      note=text
      if(table.isConnected)signal('game',text)   // a last animation can end after the person walked off
      save()
      show()
    },
    // `...parts` is the game itself, `extra` its own buttons, `enter` when the person just picked it.
    panel(parts,extra=[],enter=false){
      table.replaceChildren(aim,...parts,status,...extra,row(again,fresh),pick)
      enter?ready():look()
      return [el('section',{id:'play'+id,'aria-label':name},wait,table,h('How it works'),
        p(how+' Five games that reach the goal open the next level. A game that does not still counts, and nothing is lost.','quiet'))]
    },
  }
}
