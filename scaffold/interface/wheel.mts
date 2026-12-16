export function sector(x:number,y:number,n=6){
 if(Math.hypot(x,y)<24)return -1
 return (Math.round(Math.atan2(x,-y)*n/(2*Math.PI))+n)%n
}
export function wheel(menu:HTMLDialogElement,orb:HTMLButtonElement,trigger:HTMLButtonElement,
 labels:readonly string[],pick:(name:string)=>void){
 let previous=trigger,held=false,timer=0,x=0,y=0,point=-1
 const choices=labels.map((name,i)=>{
   const b=menu.ownerDocument.createElement('button')
   const a=i*Math.PI*2/labels.length
   b.textContent=name
   b.style.left=50+33*Math.sin(a)+'%';b.style.top=50-35*Math.cos(a)+'%'
   b.onclick=()=>close(i)
   menu.append(b)
   return b
 })
 function show(origin:HTMLButtonElement,index=0){
   if(menu.open)return
   previous=origin
   menu.showModal()
   focusItem(index)
 }
 function focusItem(i:number){
   point=i
   const target=i<0?menu.querySelector('button')!:choices[i]
   target.focus()
 }
 function cancelHold(){
   clearTimeout(timer);timer=0
   orb.classList.remove('press')
 }
 function close(i=-1){
   cancelHold();held=false;point=-1
   menu.close()
   if(i>=0)pick(labels[i])
   previous.focus()
 }
 trigger.onclick=()=>show(trigger)
 menu.querySelector('button')!.onclick=()=>close()
 menu.oncancel=e=>{e.preventDefault();close()}
 document.addEventListener('keydown',e=>{
   if(!menu.open && e.key==='F2'){e.preventDefault();show(trigger)}
   else if(menu.open && e.key.startsWith('Arrow')){
     e.preventDefault()
     const d=['ArrowRight','ArrowDown'].includes(e.key)?1:-1
     focusItem(point<0?0:(point+d+labels.length)%labels.length)
   }
 })
 orb.onkeydown=e=>{if(e.key==='Enter'||e.key===' '){e.preventDefault();show(orb)}}
 orb.onpointerdown=e=>{
   if(e.button!==0||!e.isPrimary||menu.open)return
   cancelHold()
   orb.setPointerCapture(e.pointerId)
   x=e.clientX;y=e.clientY
   orb.classList.add('press')
   timer=window.setTimeout(()=>{held=true;cancelHold();show(orb,-1)},1000)
 }
 document.addEventListener('pointermove',e=>{
   if(!e.isPrimary)return
   const dx=e.clientX-x,dy=e.clientY-y
   if(held)focusItem(sector(dx,dy,labels.length))
   else if(timer&&Math.hypot(dx,dy)>8)cancelHold()
 })
 document.addEventListener('pointerup',e=>{
   if(!e.isPrimary)return
   cancelHold()
   if(held)close(sector(e.clientX-x,e.clientY-y,labels.length))
 })
 function abort(){cancelHold();if(held)close()}
 window.addEventListener('blur',abort)
 document.addEventListener('pointercancel',abort)
}
