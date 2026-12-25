// Six games Ian already built for the alarm app, unchanged in ./alarm-games (site repo, 27c7284). Their own rules end a game; the level
// here only asks for a better ending, so nothing inside them had to change.
import {el,p,h,button,row} from './controls.mjs'
import {keeps,person,plainly} from './play-progress.mjs'
import {playPlace,score} from './play-place.mjs'
import {createHost} from './alarm-games/host.js'
import blocks from './alarm-games/blocks.js'
import brick from './alarm-games/brick.js'
import match3,{SIZE} from './alarm-games/match3.js'
import memory from './alarm-games/memory.js'
import odd from './alarm-games/odd.js'
import pong from './alarm-games/pong.js'

const at=(list,level)=>list[level-1]
const pick=(map,key)=>Object.hasOwn(map,key)?map[key]:null
const PIECES=[30,26,22,19,16],SWAPS=[20,17,14,12,10],TRIES=[18,16,14,13,12],RIGHT=[8,9,10,11,12]

// The games listen to the pointer, so a key becomes one. A made-up pointer cannot be captured, hence the shadowed method.
function tap(cv,x,y){
  const init={bubbles:true,cancelable:true,clientX:x,clientY:y,pointerId:1,pointerType:'mouse'}
  cv.setPointerCapture=undefined
  try{for(const type of ['pointerdown','pointerup'])cv.dispatchEvent(new PointerEvent(type,init))}
  finally{delete cv.setPointerCapture}
}
function paddle(key,{stage,game}){
  const cv=stage.querySelector('canvas'),r=cv.getBoundingClientRect()
  const by=pick({ArrowLeft:-.07,ArrowRight:.07},key)
  if(by)cv.dispatchEvent(new PointerEvent('pointermove',{pointerType:'mouse',clientX:r.left+(game.state.px+by)*r.width,clientY:r.bottom-2}))
  else if(key===' ')tap(cv,r.left+r.width/2,r.top+2)
  else return false
  return true
}
const SHAPES=['Circle','Diamond','Triangle','Square','Star']
function cursor(key,{stage,game,say,keep}){
  const step=pick({ArrowLeft:[-1,0],ArrowRight:[1,0],ArrowUp:[0,-1],ArrowDown:[0,1]},key),pressed=key===' '||key==='Enter'
  if(!step&&!pressed)return false
  const cv=stage.querySelector('canvas'),W=cv.clientWidth,H=cv.clientHeight
  const size=Math.max(70,Math.min(W-8,H-36)),c=size/SIZE,left=(W-size)/2,top=30+(H-30-size)/2   // the board as match3.js lays it out
  keep.x??=3;keep.y??=3
  if(step){
    keep.x=Math.min(SIZE-1,Math.max(0,keep.x+step[0]))
    keep.y=Math.min(SIZE-1,Math.max(0,keep.y+step[1]))
  }
  let ring=stage.querySelector('.playCursor')
  if(!ring)stage.append(ring=el('span',{className:'playCursor'}))
  Object.assign(ring.style,{left:left+keep.x*c+'px',top:top+keep.y*c+'px',width:c+'px',height:c+'px'})
  const r=cv.getBoundingClientRect()
  if(pressed)tap(cv,r.left+(left+(keep.x+.5)*c)*r.width/W,r.top+(top+(keep.y+.5)*c)*r.height/H)
  const s=game.state
  say((pressed?'Pressed: ':'')+SHAPES[s.grid[keep.y*SIZE+keep.x]]+', row '+(keep.y+1)+', column '+(keep.x+1)
    +'. Collecting '+SHAPES[s.kind].toLowerCase()+' pieces: '+s.progress+' of '+s.target+'.')
  return true
}

// moving: runs by itself, so it waits for Play and can be paused. f is the game's own final state.
export const GAMES={
  match3:{mod:match3,name:'Match 3',keys:cursor,
    goal:l=>'Collect 12 of the shown piece in at most '+at(SWAPS,l)+' swaps.',
    score:(f,l)=>score(f.progress>=f.target&&f.swaps<=at(SWAPS,l),f.progress,f.target),
    tell:f=>'Collected '+Math.min(f.progress,f.target)+' of '+f.target+' in '+f.swaps+' swaps.',
    how:'Press a piece, then its neighbour, to swap them. Three equal pieces in a line clear. With keys: arrows move, Space presses.'},
  memory:{mod:memory,name:'Memory',
    goal:l=>'Find all 6 pairs in at most '+at(TRIES,l)+' tries.',
    score:(f,l)=>score(f.pairs===6&&f.attempts<=at(TRIES,l),f.pairs,6),
    tell:f=>'Found '+f.pairs+' of 6 pairs in '+f.attempts+' tries.',
    how:'Turn over two cards at a time and find the pairs.'},
  odd:{mod:odd,name:'Odd One Out',
    goal:l=>'Find the odd shape on at least '+at(RIGHT,l)+' of 12 boards.',
    score:(f,l)=>score(f.correct>=at(RIGHT,l),f.correct,at(RIGHT,l)),
    tell:f=>'Right on '+f.correct+' of 12 boards.',
    keys(key,{stage}){
      const tile=/^[1-6]$/.test(key)&&stage.querySelectorAll('button')[key-1]
      tile?.click?.()
      return !!tile
    },
    how:'Five shapes are the same and one is not. Press that one, or its number from 1 to 6.'},
  blocks:{mod:blocks,name:'Blocks',moving:true,
    goal:l=>'Clear 3 lines with at most '+at(PIECES,l)+' pieces.',
    score:(f,l)=>score(f.lines>=3&&f.pieces<=at(PIECES,l),Math.min(f.lines,3),3),
    tell:f=>'Cleared '+f.lines+(f.lines===1?' line with ':' lines with ')+f.pieces+' pieces.',
    keys(key,{stage}){
      const name=pick({ArrowLeft:'Move left',ArrowRight:'Move right',ArrowUp:'Rotate',ArrowDown:'Drop'},key)
      if(name)stage.querySelector('[aria-label="'+name+'"]').dispatchEvent(new PointerEvent('pointerdown',{cancelable:true}))
      return !!name
    },
    how:'Fill whole rows with the falling pieces. Arrow keys: left, right, up to turn, down to drop.'},
  brick:{mod:brick,name:'Brick',moving:true,top:4,keys:paddle,
    goal:l=>'Break all 24 bricks'+(l>1?' with at least '+l+' of your 4 balls left.':' with your 4 balls.'),
    score:(f,l)=>score(f.bricksLeft===0&&f.lives>=l,f.bricksTotal-f.bricksLeft,f.bricksTotal),
    tell:f=>'Bricks broken: '+(f.bricksTotal-f.bricksLeft)+' of '+f.bricksTotal+'. Balls left: '+f.lives+'.',
    how:'Move the paddle with the mouse, a finger or the left and right keys. Press or use Space to send the ball.'},
  pong:{mod:pong,name:'Pong',moving:true,keys:paddle,
    goal:l=>l<5?'Win 5 points and let at most '+(5-l)+' in.':'Win 5 points and let none in.',
    score:(f,l)=>score(f.player>=5&&f.cpu<=5-l,f.player,5),
    tell:f=>'You '+f.player+', the other side '+f.cpu+'.',
    how:'Move the lower paddle with the mouse, a finger or the left and right keys. Press or use Space to send the ball.'},
}

function room(id,{coordinator,signal}){
  const g=GAMES[id],stage=el('div',{className:'playStage',tabIndex:0,role:'group','aria-label':g.name+' game'})
  stage.dataset.game=id
  let game=null,over=false,playing=false,keep={}
  const host=createHost({
    onFinish({finalState}){
      over=true;playing=false
      const got=g.score(finalState,place.level)
      place.end(got,(got.correct===got.tried?'Goal reached. ':'Not this time. ')+g.tell(finalState))
    },
    onError(){over=true;playing=false;place.say('This game could not start.')},
  })
  const run=button('Play',()=>play(!playing))
  const place=playPlace({coordinator,signal,id,name:g.name,how:g.how,goal:g.goal,top:g.top,
    begin(){
      over=playing=false;keep={}
      host.mount(stage,{...g.mod,create:()=>game=g.mod.create()},{roundId:crypto.randomUUID()})
      if(!g.moving)host.start()
    },
    paint(){run.disabled=over;run.textContent=playing?'Pause':'Play'},
    focus:()=>stage.focus({preventScroll:true}),
    rest:()=>rest()})
  const rest=()=>{if(g.moving)play(false)}
  function play(on){
    if(over||on===playing||on&&!place.sure)return
    playing=on
    if(on){place.touch();host.start();host.resume();stage.focus({preventScroll:true})}
    else host.pause()
    run.textContent=on?'Pause':'Play'
  }
  if(!g.moving)for(const type of ['pointerdown','click'])stage.addEventListener(type,()=>{if(place.sure&&!over)place.touch()},true)
  stage.addEventListener('pointerdown',e=>{if(e.isTrusted)stage.querySelector('.playCursor')?.remove()})
  stage.addEventListener('click',e=>{
    const b=e.target.closest('button')
    // The buttons of Blocks only hear a pointer: a press by keyboard or screen reader comes as a click without one.
    if(b&&id==='blocks'&&e.detail===0)b.dispatchEvent(new PointerEvent('pointerdown',{cancelable:true}))
    if(id==='odd')stage.focus({preventScroll:true})   // the next board replaces the pressed tile
  })
  stage.onkeydown=e=>{
    if(e.metaKey||e.ctrlKey||e.altKey||over||!place.sure)return
    if(e.target!==stage&&(e.key===' '||e.key==='Enter'))return   // a button inside the game
    let used=false
    if(g.moving&&!playing){if(used=e.key===' ')play(true)}
    else used=!!g.keys?.(e.key,{stage,game,keep,say:place.say})
    if(used){e.preventDefault();e.stopPropagation()}
  }
  return {rest,panel:enter=>place.panel([stage],g.moving?[row(run)]:[],enter)}
}

export function createGames(api){
  const {coordinator,navigate}=api
  const rooms={},list=el('div'),table=el('div')
  let on=null,asked=0
  const rest=()=>rooms[on]?.rest()
  function open(id,enter=false){
    rest()
    on=id
    rooms[id]??=room(id,api)
    table.replaceChildren(...rooms[id].panel(enter))
    for(const b of list.querySelectorAll('button'))b.setAttribute('aria-pressed',String(b.dataset.game===id))
  }
  // Only the games that fit: whatever needs something the person left out is neither offered nor shown, so the open game waits for the answer.
  async function offer(){
    const mine=++asked
    let fits=null
    rest()
    table.replaceChildren()
    list.replaceChildren(p('Looking up your games.','quiet'))
    try{if(keeps(coordinator)&&await person(coordinator))fits=(await coordinator.playProgress()).games.map(g=>g.id)}
    catch(error){
      if(mine!==asked)return
      if(error?.status!==403)return list.replaceChildren(p(plainly(error)),button('Try again',offer))   // 403: a guest came in just now
    }
    if(mine!==asked||keeps(coordinator)&&!list.isConnected)return   // left meanwhile: opening the page asks again
    const ids=Object.keys(GAMES).filter(id=>!fits||fits.includes(id))
    list.replaceChildren(row(...ids.map(id=>{
      const b=button(GAMES[id].name,()=>open(id,true))
      b.dataset.game=id
      b.setAttribute('aria-pressed','false')
      return b
    }),...(!fits||fits.includes('2048')?[button('2048',()=>navigate('2048'))]:[])),
    p(fits?'You choose what to leave out under Profiles & Privacy.':'','quiet'))
    if(ids.includes(on))open(on)
    else on=null
  }
  coordinator?.onProfileChange?.(()=>{if(list.isConnected)offer();else asked++})
  return {
    rest,
    panel(){
      offer()
      return [el('section',{id:'playGames','aria-label':'Games'},h('Pick a game'),list),table]
    },
  }
}
