import {$,button,download,el,fileButton,p,row,store,upload} from './controls.mjs'
import {loadShape} from './words.mjs'

export const side=13
const half=(side-1)/2,area=side*side
const capacity=12,historyLimit=40,key='forgeShapes'
const empty='.'.repeat(area)
const valid=id=>typeof id==='string'&&/^[-a-z0-9]{1,32}$/.test(id)
const hasInk=mask=>mask.includes('#')
const count=mask=>area-mask.replaceAll('#','').length
const cell=(x,y)=>y*side+x
const col=i=>i%side
const rowOf=i=>Math.floor(i/side)
const own=(o,k)=>Object.prototype.hasOwnProperty.call(o,k)
const exact=(o,keys)=>o!==null&&typeof o==='object'&&!Array.isArray(o)&&
  Object.keys(o).length===keys.length&&keys.every(k=>own(o,k))
const need=(ok,message)=>{if(!ok)throw Error(message)}

function drawing(id,mask){
  need(valid(id),'Use 1–32 lowercase letters, digits or hyphens for the shape ID.')
  need(typeof mask==='string'&&mask.length===area&&!/[^.#]/.test(mask),'Invalid drawing grid.')
  return Object.freeze({id,mask})
}

// Compact original silhouettes. Each row is centered on the same 13-cell grid
// used for editing. Thumbnails and point files come from the identical mask.
function stamp(id,...lines){
  const center=(line,n)=>'.'.repeat((n-line.length)>>1)+line+'.'.repeat((n-line.length+1)>>1)
  const top=(side-lines.length)>>1
  const mask=Array.from({length:side},(_,r)=>center(lines[r-top]||'',side)).join('')
  return drawing(id,mask)
}
export const stamps=Object.freeze([
  stamp('star','#','#','###','###','#############','.###########.','..#########..','#######',
    '###.###','##...##','#.....#','#.......#'),
  stamp('heart','###...###','#####.#####','#############','#############','#############',
    '###########','#########','#######','#####','###','#'),
  stamp('crown','#.....#.....#','##...###...##','.##.#####.##.','###########','###########',
    '##.##.##.##','###########','#########'),
  stamp('moth','#...#','.#..#.#..#.','##..###..##','###..#..###','#############',
    '#####.#####','###.#.###','#########','##..#..##','#...#...#'),
  stamp('lotus','#','#..###..#','##.###.##','#########','#.#######.#','###.#####.###',
    '#####.#.#####','###########','#######','###','#'),
  stamp('kite','#','###','##.##','###.###','#########','###.###','##.##','###','#',
    '...#.','##..#..','..#..','....###'),
  stamp('eye','#####','###...###','##..###..##','##..#####..##','#...##.##...#',
    '##..#####..##','##..###..##','###...###','#####'),
  stamp('orbit','.......###','.....##..#..','..###...#..','..#####.#..','#######..##',
    '###########','##..#######','..#.#####..','..#...###..','..#..##.....','###.......'),
  stamp('wave','..#####....','..########...','.###....##...','.##......#...','.###.........',
    '..#####......','#...######..#','###..########','#############','##..######..#'),
  stamp('moon','....#####....','...####......','..###........','.###.........','.###.........',
    '.####........','..####.....##','...#########.','....#######..','......###....'),
  stamp('owl','#.......#','##.....##','#########','##...#...##','#.#.#.#.#.#','##...#...##',
    '#########','###.#.###','#######','#####','#...#'),
  stamp('gem','#######','##..#..##','##..###..##','#############','.##.###.##.',
    '##.###.##','##.#.##','#####','###','#')
])

// The shape reader remains the sole authority for point format and range.
// No imported field is bound to an event, class, URL, filename or DOM markup.
export function toShape(sheet){
  const {id,mask}=drawing(sheet.id,sheet.mask)
  need(hasInk(mask),'Draw at least one cell first.')
  const points=[]
  const axis=i=>Number(((i-half)/half).toFixed(6))
  for(let i=0;i<area;i++)if(mask[i]==='#')points.push([axis(col(i)),axis(rowOf(i))])
  return loadShape({id,points})
}
export function shapeFile(sheet){
  const {id,points}=toShape(sheet)
  return JSON.stringify({id,points})+'\n'
}
export function readDrawing(text){
  need(typeof text==='string'&&text.length<=65536,'Choose a shape under 64 KiB.')
  let data
  try{data=JSON.parse(text)}catch{throw Error('Choose a JSON shape file.')}
  need(exact(data,['id','points']),'A shape file contains only an ID and points.')
  const {id,points}=loadShape(data)
  const mask=empty.split('')
  for(const [x,y] of points)mask[cell(Math.round((x+1)*half),Math.round((y+1)*half))]='#'
  return drawing(id,mask.join(''))
}

export function readShelf(text){
  need(typeof text==='string'&&text.length<8192,'Invalid saved shape rack.')
  const data=JSON.parse(text)
  need(exact(data,['version','items'])&&data.version===1&&Array.isArray(data.items)&&
    data.items.length<=capacity,'Invalid saved shape rack.')
  const ids=new Set()
  const items=data.items.map(item=>{
    need(exact(item,['id','mask']),'Invalid saved drawing.')
    const shape=drawing(item.id,item.mask)
    need(!ids.has(shape.id)&&hasInk(shape.mask),'Empty or duplicate saved drawing.')
    ids.add(shape.id)
    return shape
  })
  return Object.freeze(items)
}

export function saveDrawing(shelf,sheet){
  const fresh=drawing(sheet.id,sheet.mask)
  need(hasInk(fresh.mask),'Draw at least one cell first.')
  const at=shelf.findIndex(x=>x.id===fresh.id)
  need(at>=0||shelf.length<capacity,'Rack full. Export your shape or remove an older one.')
  const next=shelf.slice()
  if(at<0)next.push(fresh)
  else next[at]=fresh
  return readShelf(JSON.stringify({version:1,items:next}))
}

function address(i){
  need(Number.isInteger(i)&&i>=0&&i<area,'Cell outside the drawing.')
  return i
}

export class ShapeDraft {
  past=[]
  future=[]
  stroke=null
  constructor(source=stamps[0]){
    const sheet=drawing(source.id,source.mask)
    this.view={sheet,source:sheet}
  }
  get sheet(){return this.view.sheet}
  get source(){return this.view.source}
  get canUndo(){return this.past.length>0}
  get canRedo(){return this.future.length>0}
  record(view){
    if(this.view.sheet.id===view.sheet.id&&this.view.sheet.mask===view.sheet.mask&&
       this.view.source.id===view.source.id&&this.view.source.mask===view.source.mask)return
    this.past.push(view)
    if(this.past.length>historyLimit)this.past.shift()
    this.future.length=0
  }
  apply(sheet,resetSource=false){
    const next=drawing(sheet.id,sheet.mask)
    this.finish()
    const prev=this.view
    this.view={sheet:next,source:resetSource?next:prev.source}
    this.record(prev)
  }
  open(sheet){this.apply(sheet,true)}
  blank(id='my-shape'){this.open(drawing(id,empty))}
  reset(){this.apply(this.source)}
  rename(id){this.apply(drawing(id,this.sheet.mask))}
  turn(flip=false){
    const mask=empty.split('')
    for(let i=0;i<area;i++){
      const x=col(i),y=rowOf(i)
      mask[flip?cell(side-1-x,y):cell(side-1-y,x)]=this.sheet.mask[i]
    }
    this.apply(drawing(this.sheet.id,mask.join('')))
  }
  undo(){this.finish();if(this.canUndo){this.future.push(this.view);this.view=this.past.pop()}}
  redo(){this.finish();if(this.canRedo){this.past.push(this.view);this.view=this.future.pop()}}
  start(i,erase=false,mirror=false){
    address(i)
    this.finish()
    this.stroke={view:this.view,last:i,ink:erase?'.':'#',mirror}
    this.extend(i)
  }
  extend(i){
    address(i)
    if(!this.stroke)return
    const pen=this.stroke
    const ox=col(pen.last),oy=rowOf(pen.last),dx=col(i)-ox,dy=rowOf(i)-oy
    const n=Math.max(1,Math.abs(dx),Math.abs(dy))
    const mask=this.sheet.mask.split('')
    for(let j=0;j<=n;j++){
      const x=ox+Math.round(j*dx/n),y=oy+Math.round(j*dy/n)
      mask[cell(x,y)]=pen.ink
      if(pen.mirror)mask[cell(side-1-x,y)]=pen.ink
    }
    pen.last=i
    this.view={sheet:drawing(this.sheet.id,mask.join('')),source:this.source}
  }
  finish(cancel=false){
    if(!this.stroke)return
    if(cancel)this.view=this.stroke.view
    else this.record(this.stroke.view)
    this.stroke=null
  }
}

const title=id=>id[0].toUpperCase()+id.slice(1)
function miniature(sheet){
  const lines=[]
  for(let y=0;y<side;y++){
    lines.push(sheet.mask.slice(y*side,(y+1)*side).replaceAll('.',' ').replaceAll('#',y%3?'#':'@'))
  }
  if(!hasInk(sheet.mask))lines[half]='    blank    '
  return el('pre',{className:'fs-mini','aria-hidden':'true'},lines.join('\n'))
}

function builtTile(sheet,fn,verb){
  const b=button(miniature(sheet),fn,'fs-tile')
  b.append(el('span',{},title(sheet.id)))
  b.setAttribute('aria-label',verb+' '+sheet.id)
  return b
}

function gridControl(draft,onEdit){
  const grid=el('div',{className:'fs-grid',role:'grid','aria-label':'Shape drawing',
    'aria-rowcount':side,'aria-colcount':side,'aria-describedby':'fs-hint'})
  const cells=[]
  let erase=false,selected=cell(half,half),pointer=null,originX=0,originY=0,visible=side
  const mirror=el('input',{type:'checkbox'})
  const inkBtn=button('Draw',()=>tool(false)),rubber=button('Erase',()=>tool(true))
  const scroll=button('Scroll',()=>tool(null))
  scroll.title='Swipe across the drawing to move the page'
  const tools=el('div',{className:'fs-tools'},inkBtn,rubber,scroll,el('label',{},mirror,' Mirror'))
  const areaSelect=el('select',{'aria-label':'Drawing area'})
  for(const [id,text] of [['all','Full grid'],['nw','Top left'],['ne','Top right'],['mid','Center'],
    ['sw','Bottom left'],['se','Bottom right']])areaSelect.add(new Option(text,id))
  const zoom=el('label',{className:'fs-zoom'},'Zoom',areaSelect)
  areaSelect.onchange=()=>viewport(areaSelect.value)
  function viewport(value){
    stop(true)
    visible=value==='all'?side:half+1
    originX=value==='mid'?3:value.endsWith('e')?half:0
    originY=value==='mid'?3:value.startsWith('s')?half:0
    areaSelect.value=value
    grid.style.setProperty('--fs-size',visible)
    for(let y=0;y<side;y++){
      grid.children[y].hidden=y<originY||y>=originY+visible
      for(let x=0;x<side;x++)cells[cell(x,y)].parentElement.hidden=x<originX||x>=originX+visible
    }
    const inside=(v,o)=>Math.min(o+visible-1,Math.max(o,v))
    choose(cell(inside(col(selected),originX),inside(rowOf(selected),originY)),false)
  }
  function tool(value){
    stop(true)
    erase=value
    inkBtn.setAttribute('aria-pressed',erase===false)
    rubber.setAttribute('aria-pressed',erase===true)
    scroll.setAttribute('aria-pressed',erase===null)
    grid.setAttribute('aria-readonly',erase===null)
  }
  tool(false)
  function choose(i,focus=true){
    cells[selected].tabIndex=-1;selected=i
    cells[selected].tabIndex=0
    if(focus)cells[selected].focus({preventScroll:true})
  }
  function single(i,clear=erase){
    if(pointer!==null||erase===null)return
    choose(i)
    draft.start(i,clear,mirror.checked);draft.finish();onEdit()
  }
  for(let y=0;y<side;y++){
    const strip=el('div',{role:'row','aria-rowindex':y+1})
    for(let x=0;x<side;x++){
      const i=cell(x,y)
      const b=el('button',{type:'button',tabIndex:i===selected?0:-1,
        'aria-label':'Row '+(y+1)+', column '+(x+1)})
      b.onfocus=()=>choose(i,false)
      // Physical pointer events are handled on the whole pad, so one drag
      // creates one undo step. Standalone accessibility clicks still work.
      b.onclick=e=>{if(e.detail===0)single(i)}
      cells.push(b)
      strip.append(el('div',{role:'gridcell','aria-colindex':x+1},b))
    }
    grid.append(strip)
  }
  function render(){
    const mask=draft.sheet.mask
    for(let i=0;i<area;i++){
      const on=mask[i]==='#'
      const mark=on?(rowOf(i)%3?'#':'@'):col(i)===half||rowOf(i)===half?'+':'·'
      if(cells[i].textContent===mark)continue
      cells[i].textContent=mark
      cells[i].setAttribute('aria-pressed',on)
    }
  }
  function at(e){
    const r=grid.getBoundingClientRect()
    const pos=v=>Math.min(visible-1,Math.max(0,Math.floor(v*visible)))
    return cell(originX+pos((e.clientX-r.left)/r.width),originY+pos((e.clientY-r.top)/r.height))
  }
  grid.onpointerdown=e=>{
    if(erase===null||e.button!==0||pointer!==null||!e.isPrimary)return
    try{grid.setPointerCapture(e.pointerId)}catch{return}
    e.preventDefault()
    pointer=e.pointerId
    const i=at(e)
    choose(i);draft.start(i,erase,mirror.checked);onEdit()
  }
  grid.onpointermove=e=>{
    if(e.pointerId!==pointer||!draft.stroke)return
    const i=at(e)
    if(draft.stroke.last!==i){choose(i,false);draft.extend(i);onEdit()}
  }
  function stop(cancel=false){
    if(pointer===null)return
    const id=pointer
    pointer=null
    if(grid.hasPointerCapture(id))grid.releasePointerCapture(id)
    draft.finish(cancel);onEdit()
  }
  grid.onpointerup=e=>{
    if(e.pointerId===pointer){grid.onpointermove(e);stop()}
  }
  grid.onlostpointercapture=grid.onpointercancel=e=>{if(e.pointerId===pointer)stop(true)}
  grid.oncontextmenu=e=>e.preventDefault()
  grid.onkeydown=e=>{
    if(e.isComposing||e.altKey)return
    const x=col(selected),y=rowOf(selected),mod=e.ctrlKey||e.metaKey
    let i=selected
    if(pointer!==null){if(e.key==='Escape'){stop(true);e.preventDefault();e.stopPropagation()}return}
    if(mod&&['z','y'].includes(e.key.toLowerCase())){
      if(e.shiftKey||e.key.toLowerCase()==='y')draft.redo()
      else draft.undo()
      onEdit()
    }else if(e.key==='Home')i=mod?0:cell(0,y)
    else if(e.key==='End')i=mod?area-1:cell(side-1,y)
    else if(e.key==='ArrowLeft')i=cell(Math.max(0,x-1),y)
    else if(e.key==='ArrowRight')i=cell(Math.min(side-1,x+1),y)
    else if(e.key==='ArrowUp')i=cell(x,Math.max(0,y-1))
    else if(e.key==='ArrowDown')i=cell(x,Math.min(side-1,y+1))
    else if(e.key==='Backspace'||e.key==='Delete')single(i,true)
    else if(e.key===' '||e.key==='Enter')single(i)
    else return
    e.preventDefault();e.stopPropagation()
    if(i!==selected){
      if(col(i)<originX||rowOf(i)<originY||col(i)>=originX+visible||rowOf(i)>=originY+visible)viewport('all')
      choose(i)
    }
  }
  return {grid,tools,zoom,render,full:()=>viewport('all'),cancel:()=>stop(true)}
}

export function createForgeStudio({state,signal,engine}){
  const draft=new ShapeDraft()
  let shelf=[],volatile=false,warning=''
  try{
    const saved=localStorage.getItem('hexgenie.v1.'+key)
    if(saved!==null)shelf=readShelf(saved)
  }catch{
    volatile=true
    warning='Saved shapes are unavailable. New saves last only for this session.'
  }
  // Keep the drawing in this session on navigation. Only an explicit Save
  // writes a shape, and a damaged shelf is never silently replaced.
  return function studio(){
    const summary=el('summary',{},el('span',{},'Shape studio'),el('small',{'aria-hidden':'true'},'13 × 13'))
    const section=el('details',{className:'forge-studio'},summary)
    let editor=null
    section.ontoggle=()=>{
      if(!section.open){editor?.close();return}
      if(!editor)editor=mount(section)
      editor.show()
    }
    return section
  }

  function mount(section){
    draft.finish(true)
    let frame=0,lastShown=''
    const available=()=>section.isConnected&&section.open&&state.page==='forge'
    const countLabel=el('span',{className:'fs-count'})
    const message=el('p',{role:'status',className:'fs-status'})
    const name=el('input',{value:draft.sheet.id,maxLength:32,spellcheck:false,autocapitalize:'off',
      autocomplete:'off','aria-label':'Shape ID','aria-describedby':'fs-format'})
    const format=el('small',{id:'fs-format'},'1–32 lowercase letters, digits or hyphens')
    const edit=gridControl(draft,refresh)
    const apply=fn=>()=>{edit.cancel();fn();name.value=draft.sheet.id;refresh()}
    const undo=button('Undo',apply(()=>draft.undo()))
    const redo=button('Redo',apply(()=>draft.redo()))
    const reset=button('Reset drawing',apply(()=>draft.reset()))
    const fresh=button('New blank',apply(()=>{
      let id='my-shape',n=2
      while(shelf.some(item=>item.id===id))id='my-shape-'+n++
      edit.full();draft.blank(id)
    }))
    function select(sheet){
      edit.full()
      apply(()=>draft.open(sheet))()
      if(edit.grid.getBoundingClientRect().top<0)edit.tools.scrollIntoView({block:'start'})
    }
    const rack=el('div',{className:'fs-rack'})
    const tiles=stamps.map(sheet=>builtTile(sheet,()=>select(sheet),'Start with'))
    rack.append(...tiles)
    const before=el('div',{}),after=el('div',{})
    const compare=el('details',{className:'fs-compare'},
      el('summary',{},'Before / after'),el('div',{},before,el('span',{'aria-hidden':'true'},'──>'),after))
    compare.ontoggle=()=>{if(compare.open)comparison()}
    function comparison(){
      before.replaceChildren(miniature(draft.source),el('small',{},'Original · '+count(draft.source.mask)))
      after.replaceChildren(miniature(draft.sheet),el('small',{},'Current · '+count(draft.sheet.mask)))
    }
    const save=button('Save shape',saveCurrent,'primary')
    const downloadBtn=fileButton('Export shape',()=>{
      if(!canUse())return
      download('HexGenie-'+name.value+'.json',shapeFile({id:name.value,mask:draft.sheet.mask}),'application/json')
    })
    const disabledByHost=downloadBtn.disabled
    const importBtn=upload('Edit shape file','.json',65536,text=>{
      if(!available())return
      try{
        const sheet=readDrawing(text)
        edit.full();apply(()=>draft.open(sheet))()
        message.textContent='Snapped a copy to '+count(sheet.mask)+' cells. The source file is unchanged.'
      }catch{
        message.textContent='Could not edit that shape. Choose a JSON file with a valid ID and 1–2048 points.'
      }
    })
    const use=button('Use for words',()=>{
      if(!canUse())return
      show()
      message.textContent=state.reduced?'Shape selected. Full motion shows the word flight.':'Type a sentence below to form this shape.'
      $('command')?.focus()
    })
    const saved=el('div',{className:'fs-saved'})
    const storage=el('p',{className:'quiet'},warning)
    const rackTitle=el('h3')
    function canUse(){return valid(name.value)&&hasInk(draft.sheet.mask)}
    function persist(next){
      shelf=next
      if(!volatile&&!store(key,{version:1,items:shelf}))volatile=true
      if(volatile&&!warning)warning='Device storage is unavailable. Shapes last only for this session.'
      storage.textContent=warning
      shelfView()
      controls()
    }
    function saveCurrent(){
      if(!canUse())return
      try{
        const sheet=drawing(name.value,draft.sheet.mask)
        persist(saveDrawing(shelf,sheet))
        message.textContent=title(sheet.id)+(volatile?' saved for this session.':' saved on this device.')
      }catch(error){message.textContent=error.message}
    }
    function shelfView(){
      rackTitle.textContent='My shapes · '+shelf.length+' / '+capacity
      saved.replaceChildren()
      if(!shelf.length){
        saved.append(p('Save a shape to keep it here.','quiet'))
        return
      }
      for(const sheet of shelf){
        const remove=button('Remove',()=>{
          // Preserve the removed drawing as the working copy. Undo returns
          // to the previous drawing. Re-saving restores the removed shape.
          apply(()=>draft.open(sheet))()
          persist(shelf.filter(x=>x.id!==sheet.id))
          message.textContent=title(sheet.id)+' removed. Save the open copy to restore it.'
          save.focus()
        })
        remove.setAttribute('aria-label','Remove '+sheet.id)
        saved.append(el('div',{},builtTile(sheet,()=>select(sheet),'Edit saved'),remove))
      }
    }
    let lastId=draft.sheet.id
    function controls(){
      const ready=canUse()&&!draft.stroke
      const id=name.value,known=shelf.some(item=>item.id===id)
      name.setAttribute('aria-invalid',!valid(id))
      save.textContent=known?'Update saved shape':'Save shape'
      save.disabled=use.disabled=!ready
      downloadBtn.disabled=disabledByHost||!ready
      undo.disabled=!!draft.stroke||!draft.canUndo
      redo.disabled=!!draft.stroke||!draft.canRedo
      reset.disabled=!!draft.stroke||(draft.sheet.id===draft.source.id&&draft.sheet.mask===draft.source.mask)
      const n=count(draft.sheet.mask)
      countLabel.textContent=n+(n===1?' cell':' cells')
      for(let i=0;i<tiles.length;i++)tiles[i].setAttribute('aria-pressed',draft.source.mask===stamps[i].mask)
    }
    function show(){
      cancelAnimationFrame(frame);frame=0
      if(!available())return
      const {id,mask}=draft.sheet
      if(!hasInk(mask))return signal('rest','Draw a shape in the Forge.')
      const shape=toShape({id:valid(name.value)?name.value:id,mask})
      lastShown=shape.id
      signal('custom','Drawing '+shape.id+'.',{shape})
    }
    function refresh(){
      if(draft.sheet.id!==lastId)name.value=draft.sheet.id
      lastId=draft.sheet.id
      edit.render()
      controls()
      if(compare.open)comparison()
      if(!draft.stroke)message.textContent=!valid(name.value)?'Check the shape ID.':
        !hasInk(draft.sheet.mask)?'Draw at least one cell to save or export.':''
      if(!frame&&available())frame=requestAnimationFrame(show)
    }
    name.oninput=()=>{
      controls()
      message.textContent=valid(name.value)?'':'Check the shape ID.'
    }
    name.onchange=()=>{
      if(valid(name.value)){draft.rename(name.value);refresh()}
    }
    name.onkeydown=e=>{if(e.key==='Enter'){e.preventDefault();name.blur()}}
    const pad=el('div',{className:'fs-pad'},
      el('div',{className:'fs-line'},edit.tools,countLabel),edit.grid,
      el('div',{className:'fs-line'},edit.zoom,compare),
      el('div',{className:'fs-actions'},undo,redo,button('Rotate',apply(()=>draft.turn())),
        button('Flip',apply(()=>draft.turn(true))),fresh,reset),
      el('small',{id:'fs-hint'},'Drag to draw. Choose Scroll to swipe across the grid without editing. Move with arrows, press Space to mark or Delete to erase.'))
    const bench=el('div',{className:'fs-bench'},
      el('label',{className:'fs-name'},'Shape ID',name),format,
      row(save,downloadBtn,use),
      el('div',{className:'fs-import'},importBtn,el('small',{},'Edit a copy on the 13 × 13 grid. Fine details may merge.')),
      message)
    const patterns=el('div',{className:'fs-patterns'},
      el('h3',{},'Starter rack'),rack)
    section.append(el('div',{className:'fs-workshop'},pad,bench,patterns),rackTitle,saved,storage)
    shelfView();refresh()
    return {show,close(){
      edit.cancel();cancelAnimationFrame(frame);frame=0
      if(section.isConnected&&state.page==='forge'&&lastShown&&engine?.shape===lastShown)
        signal('rest','Try a material and pull the letters.')
    }}
  }
}
