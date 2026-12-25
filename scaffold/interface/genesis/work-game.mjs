// Lantern Crossing. Every move is a deterministic step, no timers or scripts.
// The editor describes tiles only. Flight advances by one velocity update per turn.
export const course=[
  '........................',
  '........................',
  '....................*...',
  '.............*....####..',
  '....*.......###.........',
  '.@.....................>',
  '#######^^###############',
].join('\n')

const solid=(level,x,y)=>x<0||x>=level.width||y<0||level.tiles[y]?.[x]==='#'
export function parseCourse(raw){
  const tiles=raw.replace(/\n$/,'').split('\n')
  const width=tiles[0].length
  if(tiles.length<5||tiles.length>14||width<12||width>32||tiles.some(r=>r.length!==width))
    throw Error('Use 5–14 rows, all the same width (12–32 cells).')
  if(/[^.@*#^>\n]/.test(raw))throw Error('Use only . @ * # ^ and > in the level.')
  const find=c=>tiles.flatMap((r,y)=>[...r].flatMap((v,x)=>v===c?[{x,y}]:[]))
  const start=find('@'),gate=find('>'),stars=find('*')
  if(start.length!==1||gate.length!==1||!stars.length)throw Error('Add one @, one > and at least one *.')
  const level={width,tiles:tiles.map(s=>s.replace('@','.')),start:start[0],stars:stars.length}
  if(!solid(level,level.start.x,level.start.y+1))throw Error('Place the runner @ directly above a # tile.')
  return level
}

export const fell='Back at the start. Jump before the gap.'
export function spawn(level){
  return {...level.start,vy:0,held:[],turn:0,won:false,note:'Collect every * and reach >.'}
}

// Return a fresh state so Undo can restore both movement and collection.
export function play(level,before,key){
  if(before.won||!['left','right','jump','wait'].includes(key))return before
  const next={...before,turn:before.turn+1,note:''}
  const visit=()=>{
    const tile=level.tiles[next.y]?.[next.x]
    const id=next.y*level.width+next.x
    if(tile==='^'||tile===undefined){
      Object.assign(next,spawn(level),{turn:next.turn,note:fell})
      return false
    }
    if(tile==='*'&&!next.held.includes(id)){
      next.held=[...next.held,id]
      next.note='Lantern lit.'
    }
    if(tile==='>'){
      next.won=next.held.length===level.stars
      next.note=next.won?'Crossing complete!':'Find the remaining lanterns.'
      if(next.won)return false
    }
    return true
  }
  const dx=key==='left'?-1:key==='right'?1:0
  if(dx&&!solid(level,next.x+dx,next.y)){
    next.x+=dx
    if(!visit())return next
  }
  if(key==='jump'&&before.vy===0&&solid(level,before.x,before.y+1))next.vy=-2
  else next.vy=Math.min(2,before.vy+1)
  const dy=Math.sign(next.vy)
  for(let i=0;i<Math.abs(next.vy);i++){
    if(solid(level,next.x,next.y+dy)){next.vy=0;break}
    next.y+=dy
    if(!visit())break
  }
  return next
}

export function drawCourse(level,state){
  return level.tiles.map((r,y)=>[...r].map((tile,x)=>{
    if(y===state.y&&x===state.x)return '@'
    if(tile==='*'&&state.held.includes(y*level.width+x))return ' '
    return tile==='.'?' ':tile
  }).join('')).join('\n')
}
