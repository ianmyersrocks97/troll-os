import {el,button,simpleClock} from './controls.mjs'

// Draw in text cells. A JetBrains glyph is approximately 0.6 em wide.
export function bezel(cols=63,rows=35) {
  const cx=(cols-1)/2,cy=(rows-1)/2
  return Array.from({length:rows},(_,j)=>Array.from({length:cols},(_,i)=>{
    const x=(i-cx)/cx,y=(j-cy)/cy,d=Math.hypot(x,y)
    const theta=Math.atan2(y,x)
    const tick=Math.abs(Math.sin(theta*6))
    if(d>1.02||d<.68)return ' '
    if(d>.95)return '●▪+:.'[(i*7+j*3)%5]
    if(d>.875)return 'MH@0%*+'[(i+2*j)%7]
    if(d<.81&&tick<.14)return i===cx?'|':j===cy?'-':'*'
    if(d>.82)return '·:~+'[(i+j*2)%4]
    return ' '
  }).join('')).join('\n')
}
export function clockFace(d) {
  const frame=el('pre',{className:'rim','aria-hidden':'true'},bezel())
  const time=el('pre',{id:'watch','aria-hidden':'true'},simpleClock(d))
  return el('div',{className:'timepiece'},frame,
    el('time',{id:'localTime'},d.toTimeString().slice(0,5)),time)
}
export function phoneKeys(press){
  return el('div',{id:'dial'},...[...'123456789*0#'].map((k,i)=>{
    const key=button(k,()=>press(k))
    key.setAttribute('aria-label',k)
    key.style.setProperty('--delay',i*15+'ms')
    key.prepend(el('pre',{className:'keyArt','aria-hidden':'true'},bezel(17,9)))
    return key
  }))
}
