import {$,el} from './controls.mjs'

// Keep native selection, undo shortcuts and input methods in a real textarea.
// An aria-hidden mirror paints only inserted characters over their exact cells.
export function paper(area,code){
  const layer=el('pre',{id:'workFlare','aria-hidden':'true',hidden:true})
  const frame=el('div',{className:'workPaper'},area,layer)
  const syntax=el('pre',{id:'workSyntax','aria-hidden':'true',hidden:true})
  if(code)frame.insertBefore(syntax,layer)
  let timer
  function clear(){
    clearTimeout(timer)
    layer.hidden=true
    layer.replaceChildren()
  }
  function sync(){
    for(const mirror of [layer,syntax])if(!mirror.hidden){
      mirror.scrollTop=area.scrollTop
      mirror.scrollLeft=area.scrollLeft
    }
  }
  // Highlight only literal strings, including partially edited JSON. Larger
  // imports still get a native editor without allocating thousands of spans.
  function tint(){
    if(!code)return
    syntax.replaceChildren()
    const lines=area.value.split('\n')
    syntax.hidden=area.value.length>4096||lines.length>64
    if(syntax.hidden)return
    const fragment=document.createDocumentFragment()
    for(const [i,text] of lines.entries()){
      if(i)fragment.append('\n')
      fragment.append(el('span',{className:'workLn'},String(i+1)))
      let at=0
      for(const m of text.matchAll(/"(?:[^"\\]|\\.)*"/g)){
        const end=m.index+m[0].length
        const key=/^\s*:/.test(text.slice(end))
        fragment.append(text.slice(at,m.index),el('span',{className:key?'workKey':'workValue'},m[0]))
        at=end
      }
      fragment.append(text.slice(at))
    }
    syntax.append(fragment)
    sync()
  }
  function highlight(ranges){
    clear()
    if(!ranges.length)return
    const text=area.value
    const fragment=document.createDocumentFragment()
    let start=0
    for(const [lo,hi] of ranges){
      fragment.append(text.slice(start,lo),el('mark',{},text.slice(lo,hi)))
      start=hi
    }
    fragment.append(text.slice(start),'\n')
    layer.append(fragment)
    layer.hidden=false
    sync()
    timer=setTimeout(clear,2000)
  }
  area.onscroll=sync
  area.onpointerdown=clear
  area.onkeydown=clear
  return {frame,clear,highlight,tint}
}

// One short flight for a command or reply. Preserve a static, selectable log.
export function fly(message,target,inbound){
  const heart=$('heart')
  if(!heart||document.documentElement.dataset.hgMotion!=='full'||!target.isConnected)return
  const a=target.getBoundingClientRect(),b=heart.getBoundingClientRect()
  if([a,b].some(r=>r.top>innerHeight||r.bottom<0))return
  const mote=el('span',{className:'workFlight','aria-hidden':'true'},message.slice(0,26))
  document.body.append(mote)
  const position=r=>'translate('+Math.round(r.x+r.width/2)+'px,'+Math.round(r.y+r.height/2)+'px) translate(-50%,-50%)'
  const path=[{transform:position(a),opacity:.8},{transform:position(b)+' scale(.18)',opacity:0}]
  const animation=mote.animate(inbound?path:path.reverse(),{duration:390,easing:'ease-in-out'})
  animation.onfinish=animation.oncancel=()=>mote.remove()
}
