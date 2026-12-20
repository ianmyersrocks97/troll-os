// Magnify the actual glyph lattice. Arrow-key steps are cell-exact even
// when CSS scales the canvas to a fractional width.
const clamp=n=>Math.min(1,Math.max(0,n))
const arrows={ArrowLeft:[-1,0],ArrowUp:[0,-1],ArrowRight:[1,0],ArrowDown:[0,1]}
const dots=[1,8,2,16,4,32,64,128]
export function makeLens(canvas,holder,read,setCaption){
  const lens=document.createElement('canvas')
  lens.className='roomLens'
  lens.setAttribute('aria-hidden','true')
  lens.width=lens.height=406
  holder.append(lens)
  const c=lens.getContext('2d')
  let pos=null,enabled=false
  function close(){
    lens.hidden=true;pos=null;setCaption('')
  }
  function paint(){
    if(!pos||!enabled)return
    const frame=read(...pos,6)
    if(!frame)return close()
    const {col,row,cols,rows,glyph,cells}=frame
    pos=[(col+.5)/cols,(row+.5)/rows]
    lens.hidden=false
    const {width:w,height:h}=holder.getBoundingClientRect()
    const radius=lens.offsetWidth*.5
    lens.style.left=Math.max(radius+4,Math.min(w-radius-4,pos[0]*w))+'px'
    lens.style.top=Math.max(radius+4,Math.min(h-radius-4,pos[1]*h))+'px'
    c.fillStyle='#06040e';c.fillRect(0,0,406,406)
    c.font='700 40px JetBrains,monospace';c.textAlign='center'
    c.fillStyle='#513441';c.fillRect(186,181,34,44)
    for(const {dx,dy,glyph:g,r,g:green,b} of cells){
      const x=203+dx*31,y=203+dy*44,cp=g.charCodeAt(0)
      c.fillStyle=dx===0&&dy===0?'#ffdc99':'rgb('+r+','+green+','+b+')'
      if(cp>=0x2800&&cp<=0x28ff){
        for(let j=0;j<8;j++)if(cp&dots[j]){
          c.beginPath();c.arc(x-6+(j%2)*12,y-15+(j>>1)*10,3.8,0,Math.PI*2);c.fill()
        }
      }else c.fillText(g,x,y+14,31)
    }
    c.strokeStyle='#ffcb75';c.lineWidth=2;c.strokeRect(186,181,34,44)
    setCaption('U+'+glyph.charCodeAt(0).toString(16).toUpperCase().padStart(4,'0')+' · '+(col+1)+', '+(row+1))
  }
  function point(event){
    if(!enabled)return false
    const b=canvas.getBoundingClientRect()
    pos=[clamp((event.clientX-b.x)/b.width),clamp((event.clientY-b.y)/b.height)]
    paint()
    return true
  }
  function key(e){
    if(!enabled)return
    if(e.key==='Escape'&&pos){close();e.preventDefault();e.stopPropagation();return}
    const delta=arrows[e.key]
    if(!delta&&!['Home',' ','Enter'].includes(e.key))return
    if(delta){
      const s=read(...(pos||[.5,.5]),0)
      if(!s)return
      pos=[clamp((s.col+.5+delta[0])/s.cols),clamp((s.row+.5+delta[1])/s.rows)]
    }else if(pos&&e.key!=='Home'){close();e.preventDefault();e.stopPropagation();return}
    else pos=[.5,.5]
    paint();e.preventDefault();e.stopPropagation()
  }
  canvas.addEventListener('keydown',key)
  canvas.addEventListener('pointermove',e=>{if(pos&&e.buttons===1)point(e)})
  close()
  return {paint,point,close,
    toggle(){if(pos)close();else{pos=[.5,.5];paint();canvas.focus({preventScroll:true})}},
    enable(yes){enabled=yes;if(!yes)close()}
  }
}
