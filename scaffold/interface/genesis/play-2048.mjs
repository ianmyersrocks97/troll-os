// 2048, with a further tile to reach at each level: 128, 256, 512, 1024 and 2048. No clock on screen, and no hurry.
// The game waits in memory while other places are open. ponytail: a reload starts a new board; keep it on the device if that hurts.
import {el,button,row} from './controls.mjs'
import {playPlace,score} from './play-place.mjs'
import {VALUE,newGame,move} from './board-2048.mjs'

export const goal=level=>7+level              // tier: 8 is the tile 128, 12 is 2048
export const best=board=>Math.max(...board.flat())
// The pieces are the doublings up to the goal.
export const result=(board,level)=>score(best(board)>=goal(level),best(board)-1,goal(level)-1)
const words=board=>board.map(r=>r.map(t=>t?VALUE[t]:'empty').join(', ')).join('. ')
const keysFor={ArrowLeft:'left',ArrowRight:'right',ArrowUp:'up',ArrowDown:'down'}

export function create2048({coordinator,signal}={}){
  let game=newGame(),done=false
  const board=el('div',{id:'board2048',tabIndex:0,role:'img'})
  const moves=['Left','Up','Down','Right'].map(k=>button(k,()=>go(k.toLowerCase())))
  const place=playPlace({coordinator,signal,id:'2048',name:'2048',goal:level=>'Reach the tile '+VALUE[goal(level)]+'.',
    how:'Slide the tiles with the arrow keys, the buttons or a swipe. Two equal tiles become one of double the value.',
    begin(){game=newGame();done=false},paint,focus:()=>board.focus({preventScroll:true})})

  function paint(){
    board.replaceChildren(...game.board.flat().map(t=>{
      const cell=el('span',{},t?String(VALUE[t]):'')
      cell.dataset.tier=t
      return cell
    }))
    board.setAttribute('aria-label','2048 board. Use the arrow keys. Rows from the top: '+words(game.board)+'.')
    for(const b of moves)b.disabled=done
  }
  function go(direction){
    if(done||!place.sure)return
    const next=move(game,direction)
    if(!next.changed)return
    place.touch()
    game=next.game
    const reached=best(game.board)>=goal(place.level)
    done=reached||game.over
    if(done)place.end(result(game.board,place.level),reached?'You reached '+VALUE[goal(place.level)]+'.':
      'The board is full. Your best tile was '+VALUE[best(game.board)]+'.')
    else place.say('Move '+game.moves+': '+direction+'.'+(next.merged.length?' Made '+next.merged.map(([r,c])=>VALUE[game.board[r][c]]).join(' and ')+'.':''))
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
  return {seen:place.seen,panel:()=>place.panel([board],[row(...moves)])}
}
