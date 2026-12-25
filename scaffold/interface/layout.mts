export const commands = ['Map','Forge','Skills','Resources','Work orders','Controls'] as const
export type Command = typeof commands[number]
export type Rect = {x:number;y:number;w:number;h:number}
export function layout(cols:number,rows:number,plain=false,kind='desktop') {
  if (kind==='watch') {
    if (![cols,rows].every(Number.isSafeInteger) || cols<16 || rows<10) throw Error('Minimum watch grid 16 x 10')
    return {
      panels:[{label:'Open on PC',id:'open-on-pc',focusable:true,rect:{x:0,y:rows-1,w:cols,h:1}}],
      body:{x:0,y:0,w:cols,h:rows-1}
    }
  }
  if (![cols,rows].every(Number.isSafeInteger) || cols<24 || rows<14) throw Error('Minimum grid 24 x 14')
  const across = plain || kind==='phone' || cols<40 ? 1 : cols<84 ? 3 : 6
  const height = 6/across
  const panels = commands.map((label,i)=>{
    const x = Math.floor(i%across*cols/across)
    return {label,id:label.toLowerCase().replace(' ','-'),focusable:true,
      rect:{x,y:rows-height+Math.floor(i/across),w:Math.floor((i%across+1)*cols/across)-x,h:1}}
  })
  return {panels,body:{x:0,y:0,w:cols,h:rows-height}}
}
export function move(index:number,key:string,count=commands.length as number) {
  if (key==='Home') return 0
  if (key==='End') return count-1
  const step = ['ArrowUp','ArrowLeft'].includes(key)?-1:['ArrowDown','ArrowRight'].includes(key)?1:0
  return (index+step+count)%count
}
export function mirror(nav:HTMLElement,select:(cmd:Command)=>void) {
  const controls = commands.map((cmd,i)=>{
    const button = nav.ownerDocument.createElement('button')
    button.type='button'
    button.textContent=cmd
    button.value=cmd
    button.setAttribute('aria-pressed','false')
    button.onclick=()=>select(cmd)
    button.onkeydown=e=>{
      const next=move(i,e.key)
      if (next!==i) {e.preventDefault();controls[next].focus()}
    }
    return button
  })
  nav.replaceChildren(...controls)
  return (active:Command,plain:boolean)=>{
    nav.classList.toggle('plain',plain)
    controls.forEach(b=>b.setAttribute('aria-pressed',String(b.value===active)))
  }
}
