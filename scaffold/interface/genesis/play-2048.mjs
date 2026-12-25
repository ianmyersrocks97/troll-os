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
  const board=el('div',{id:'board2048',tabIndex:0,role:'img'})
  const aim=p(''),status=el('p',{role:'status',className:'quiet',id:'said2048'}),pick=el('div')
  const again=button('Save again',()=>save())
  const fresh=button('New game',()=>{begin();board.focus({preventScroll:true})})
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
  }
  // The next game follows the highest open level, unless the person chose a lower one.
  function opened(now){
    if(now===open)return
    if(wanted===open||wanted>now)wanted=now
    open=now
    levels()
  }
  async function save(){
    const turn=asked,got=await keeper.finish(attempt,{game:'2048',level,...result(game.board,level)})
    if(got&&turn===asked)opened(got.level)
  }
  function go(direction){
    if(done)return
    const next=move(game,direction)
    if(!next.changed)return
    attempt??=keeper.start()
    game=next.game
    const reached=best(game.board)>=goal(level)
    done=reached||game.over
    if(done){
      note=reached?'You reached '+VALUE[goal(level)]+'.':'The board is full. Your best tile was '+VALUE[best(game.board)]+'.'
      signal('game',note)
      save()
    }
    paint()
  }
  async function look(){
    const mine=++asked
    let now=1
    try{
      if(keeps(coordinator)&&await person(coordinator))
        now=(await coordinator.playProgress()).games.find(g=>g.id==='2048')?.level??1
    }catch(error){
      if(mine===asked&&!attempt){note='Your level could not be read. '+plainly(error);paint()}
      return
    }
    if(mine!==asked)return
    opened(now)
    if(!attempt)begin()
  }
  board.onkeydown=e=>{
    const key=Object.hasOwn(keysFor,e.key)?keysFor[e.key]:null
    if(!key||e.metaKey||e.ctrlKey||e.altKey)return
    e.preventDefault();e.stopPropagation();go(key)
  }
  let from=null
  board.onpointerdown=e=>{from=[e.clientX,e.clientY];board.setPointerCapture?.(e.pointerId)}
  board.onpointercancel=()=>{from=null}
  board.onpointerup=e=>{
    if(!from)return
    const dx=e.clientX-from[0],dy=e.clientY-from[1]
    from=null
    if(Math.max(Math.abs(dx),Math.abs(dy))<24)return
    go(Math.abs(dx)>Math.abs(dy)?dx<0?'left':'right':dy<0?'up':'down')
  }
  // Somebody else sits down: their own game and their own levels.
  coordinator?.onProfileChange?.(()=>{open=wanted=1;levels();begin();look()})
  levels();paint()
  return {panel(){
    look()
    return [el('section',{id:'play2048','aria-label':'2048'},aim,board,status,row(...moves),row(again,fresh),pick,
      h('How it works'),p('Slide the tiles with the arrow keys, the buttons or a swipe. Two equal tiles become one of double the value. '
        +'Five games that reach the goal open the next level. A game that does not still counts, and nothing is lost.','quiet'))]
  }}
}
