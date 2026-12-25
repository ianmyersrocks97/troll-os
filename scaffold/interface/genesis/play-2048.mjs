// 2048, with a further tile to reach at each level: 128, 256, 512, 1024 and 2048. No clock on screen, and no hurry.
// The game waits in memory while other places are open. ponytail: a reload starts a new board; keep it on the device if that hurts.
import {el,p,h,button,row,choice} from './controls.mjs'
import {keeps,runKeeper,plainly,person} from './play-progress.mjs'
import {VALUE,newGame,move} from './board-2048.mjs'

export const goal=level=>7+level              // tier: 8 is the tile 128, 12 is 2048
export const best=board=>Math.max(...board.flat())
// The pieces are the doublings up to the goal. Reaching it is a good run; anything less counts for XP and never as a good run.
export function result(board,level){
  const tried=goal(level)-1,made=best(board)-1
  return {tried,correct:made>=tried?tried:Math.min(made,Math.ceil(tried*.8)-1)}
}
const words=board=>board.map(r=>r.map(t=>t?VALUE[t]:'empty').join(', ')).join('. ')
const keysFor={ArrowLeft:'left',ArrowRight:'right',ArrowUp:'up',ArrowDown:'down'}

export function create2048({coordinator,signal=()=>{}}={}){
  const keeper=runKeeper(coordinator,()=>paint())
  let open=1,level=1,wanted=1,game=newGame(),attempt=null,done=false,note='',asked=0
  let owner,sure=false,turn=0   // whose board this is (null: a guest), whether that was just checked, and how often it changed
  const waiting=el('p',{role:'status',className:'quiet'}),retry=button('Try again',()=>ready())
  const wait=el('div',{},waiting,retry),table=el('div')
  const board=el('div',{id:'board2048',tabIndex:0,role:'img'})
  const aim=p(''),status=el('p',{role:'status',className:'quiet',id:'said2048'}),pick=el('div')
  const again=button('Save again',()=>save())
  const fresh=button('New game',()=>{begin();ready()})
  const moves=['Left','Up','Down','Right'].map(k=>button(k,()=>go(k.toLowerCase())))

  function begin(){
    level=Math.min(wanted,open)
    game=newGame();attempt=null;done=false;note=''
    paint()
  }
  function levels(){
    pick.replaceChildren(open>1?choice('Level for the next new game',String(wanted),
      Array.from({length:open},(_,i)=>[String(i+1),'Level '+(i+1)+': reach '+VALUE[goal(i+1)]]),v=>{
        wanted=Number(v)
        if(!attempt)begin()   // nothing played yet, so nothing is lost
      }):'')
  }
  function paint(){
    board.replaceChildren(...game.board.flat().map(t=>{
      const cell=el('span',{},t?String(VALUE[t]):'')
      cell.dataset.tier=t
      return cell
    }))
    board.setAttribute('aria-label','2048 board. Use the arrow keys. Rows from the top: '+words(game.board)+'.')
    aim.textContent='Level '+level+'. Reach the tile '+VALUE[goal(level)]+'.'
    const text=[note,attempt?.said].filter(Boolean).join(' ')
    if(status.textContent!==text)status.textContent=text
    for(const b of moves)b.disabled=done
    again.hidden=!attempt?.retry
    table.hidden=!sure
    wait.hidden=sure
  }
  // The next game follows the highest open level, unless the person chose a lower one.
  // Levels never drop, so a lower answer is only an older one.
  function opened(now){
    if(now<=open)return
    if(wanted===open)wanted=now
    open=now
    levels()
    if(!attempt)begin()
  }
  async function save(){
    const mine=turn,got=await keeper.finish(attempt,{game:'2048',level,...result(game.board,level)})
    if(got&&mine===turn)opened(got.level)
  }
  function go(direction){
    if(done||!sure)return
    const next=move(game,direction)
    if(!next.changed)return
    attempt??=keeper.start(owner)
    game=next.game
    const reached=best(game.board)>=goal(level)
    done=reached||game.over
    note='Move '+game.moves+': '+direction+'.'+(next.merged.length?' Made '+next.merged.map(([r,c])=>VALUE[game.board[r][c]]).join(' and ')+'.':'')
    if(done){
      note=reached?'You reached '+VALUE[goal(level)]+'.':'The board is full. Your best tile was '+VALUE[best(game.board)]+'.'
      signal('game',note)
      save()
    }
    paint()
  }
  // Every visit and every new game asks who is here, a switch in another tab is not announced to this page. Until the answer the board is
  // out of sight and cannot be played, so a board always has an owner and is only ever shown to that person.
  async function look(){
    const mine=++asked
    sure=!keeps(coordinator)
    waiting.textContent='Looking up your level.'
    retry.hidden=true
    paint()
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
    const here=got?.profile??null
    if(owner!==here){
      turn++
      owner=here
      open=wanted=1
      levels();begin()
    }
    sure=true
    opened(got?.games.find(g=>g.id==='2048')?.level??1)
    paint()
  }
  async function ready(){
    const mine=asked+1
    await look()
    if(sure&&mine===asked)board.focus({preventScroll:true})
  }
  board.onkeydown=e=>{
    const key=Object.hasOwn(keysFor,e.key)?keysFor[e.key]:null
    if(!key||e.metaKey||e.ctrlKey||e.altKey)return
    e.preventDefault();e.stopPropagation();go(key)
  }
  let from=null
  board.onpointerdown=e=>{
    if(from||e.button!==0)return
    from={id:e.pointerId,x:e.clientX,y:e.clientY}
    try{board.setPointerCapture(e.pointerId)}catch{}
  }
  board.onpointercancel=board.onlostpointercapture=e=>{if(from?.id===e.pointerId)from=null}
  board.onpointerup=e=>{
    if(from?.id!==e.pointerId)return
    const dx=e.clientX-from.x,dy=e.clientY-from.y
    from=null
    if(Math.max(Math.abs(dx),Math.abs(dy))<24)return
    go(Math.abs(dx)>Math.abs(dy)?dx<0?'left':'right':dy<0?'up':'down')
  }
  coordinator?.onProfileChange?.(look)
  table.append(aim,board,status,row(...moves),row(again,fresh),pick)
  levels();paint()
  return {seen(id){if(owner!==undefined&&id!==owner)look()},panel(){
    look()
    return [el('section',{id:'play2048','aria-label':'2048'},wait,table,
      h('How it works'),p('Slide the tiles with the arrow keys, the buttons or a swipe. Two equal tiles become one of double the value. '
        +'Five games that reach the goal open the next level. A game that does not still counts, and nothing is lost.','quiet'))]
  }}
}
