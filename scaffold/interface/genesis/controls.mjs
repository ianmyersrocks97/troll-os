export const $=id=>document.getElementById(id)
export function el(tag,attr={},...kids){
  const node=document.createElement(tag)
  for(const [name,value] of Object.entries(attr)){
    // aria-* and data-* are attributes; a property of that name would do nothing.
    if(name.startsWith('aria-')||name.startsWith('data-'))node.setAttribute(name,value)
    else node[name]=value
  }
  node.append(...kids)
  return node
}
export const p=(s,cls='')=>el('p',{className:cls},s)
export const row=(...kids)=>el('div',{className:'row'},...kids)
export const line=(...kids)=>el('div',{className:'line'},...kids)
export const h=s=>el('h3',{},s)
export const say=text=>{$('notice').textContent=text}
export const button=(label,fn,cls='')=>el('button',{type:'button',className:cls,onclick:fn},label)
export function choice(label,value,items,fn){
  const select=el('select',{'aria-label':label})
  for(const item of items){
    const [key,name]=Array.isArray(item)?item:[item,item[0].toUpperCase()+item.slice(1)]
    select.add(new Option(name,key))
  }
  select.value=value
  select.onchange=()=>fn(select.value)
  return el('label',{className:'line'},label,select)
}
export function input(label,value,fn,limit=32){
  const field=el('input',{value,maxLength:limit,'aria-label':label})
  field.onchange=()=>fn(field.value,field)
  return el('label',{className:'line'},label,field)
}
const fileNote='File transfer is unavailable in this offline Android build.'
export function fileActionsAllowed(){
  return globalThis.location?.hostname!=='hexgenie.invalid'
}
export function fileButton(label,fn,cls=''){
  if(fileActionsAllowed())return button(label,fn,cls)
  return el('button',{type:'button',disabled:true,title:fileNote},label+' · unavailable')
}
export function download(name,content,mime='text/plain'){
  if(!fileActionsAllowed()){say(fileNote);return}
  const href=URL.createObjectURL(new Blob([content],{type:mime}))
  const link=el('a',{href,download:name})
  link.click()
  setTimeout(()=>URL.revokeObjectURL(href),2000)
}
export function upload(label,accept,limit,fn,activate){
  if(!fileActionsAllowed())return row(fileButton(label),p(fileNote,'quiet'))
  const pick=el('input',{type:'file',accept,'aria-label':label,hidden:true})
  let selected=null
  pick.onclick=()=>{selected=activate?.()}
  pick.oncancel=()=>{selected=null}
  pick.onchange=async()=>{
    const file=pick.files?.[0],current=selected
    selected=null
    pick.value=''
    if(!file||(activate&&!current?.()))return
    try{
      if(file.size>limit)throw Error('File is too large.')
      const text=await file.text()
      if(!activate||current())await fn(text)
    }catch(e){if(!activate||current())say(e.message)}
  }
  return row(button(label,()=>pick.click()),pick)
}
// A folder of small text files, read once on the person's choice.
export function uploadFolder(label,limit,fn){
  if(!fileActionsAllowed())return row(fileButton(label),p(fileNote,'quiet'))
  const pick=el('input',{type:'file',multiple:true,webkitdirectory:true,'aria-label':label,hidden:true})
  pick.onchange=async()=>{
    const files=[...pick.files||[]].filter(f=>f.name.endsWith('.json')).slice(0,64)
    try{await fn(await Promise.all(files.map(async f=>({name:f.name,text:f.size>limit?null:await f.text()}))))}
    catch(e){say(e.message)}
    finally{pick.value=''}
  }
  return row(button(label,()=>pick.click()),pick)
}
export function store(key,value){
  try{localStorage.setItem('hexgenie.v1.'+key,JSON.stringify(value));return true}
  catch{return false}
}
export function restored(key,read,fallback){
  try{
    const raw=localStorage.getItem('hexgenie.v1.'+key)
    return raw===null?fallback:read(raw)
  }catch{return fallback}
}
export function simpleClock(date){
  const digits=['75557','26227','71747','71717','55711','74717','74757','71111','75757','75717']
  const stamp=date.toTimeString().slice(0,5)
  return Array.from({length:5},(_,y)=>[...stamp].map(d=>{
    if(d===':')return y%2?' # ':'   '
    return [...Number(digits[+d][y]).toString(2).padStart(3,'0')].map(b=>b==='1'?'##':'  ').join('')
  }).join('  ')).join('\n')
}
