import {course,parseCourse} from './work-game.mjs'

export const limit=32000
export const demo=JSON.stringify({
  title:'Night ferry',label:'Passenger name',button:'Make a ticket',message:'Welcome aboard',ink:'gold'
},null,2)
export const files={
  notes:{name:'Genie-notes.md',label:'Notes',mime:'text/markdown',start:''},
  card:{name:'Ticket.json',label:'App code',mime:'application/json',start:demo},
  game:{name:'Lanterns.txt',label:'Game level',mime:'text/plain',start:course},
}

// Keep existing Notes saves readable. The same storage key lets Settings'
// Forget saved drafts clear all three tabs without reviving an older copy.
export function readDrafts(raw){
  const saved=JSON.parse(raw)
  if(typeof saved==='string'&&saved.length<=limit)return {notes:saved}
  if(!saved||saved.format!=='work-drafts-v1')throw Error('Bad draft')
  const copies={}
  for(const key of Object.keys(files)){
    if(!Object.hasOwn(saved,key))continue
    const value=saved[key]
    if(typeof value!=='string'||value.length>limit)throw Error('Bad draft')
    copies[key]=value
  }
  return copies
}

// One declarative ticket form. Strings only become text nodes or labels.
// No markup, event expressions, imports, styles, routes or executable code.
export function parseCard(value){
  let spec
  try{spec=JSON.parse(value)}catch{throw Error('Complete the JSON object to see the ticket.')}
  const fields=['title','label','button','message','ink']
  if(!spec||typeof spec!=='object'||Array.isArray(spec)||Object.keys(spec).length!==fields.length||
     !fields.every(k=>Object.hasOwn(spec,k)&&typeof spec[k]==='string'&&spec[k].trim()&&
      spec[k].length<=64&&!/[\p{Cc}\p{Cf}]/u.test(spec[k])))
    throw Error('Use five short strings for title, label, button, message and ink.')
  if(!['gold','cyan','violet'].includes(spec.ink))throw Error('Choose gold, cyan or violet for ink.')
  return spec
}

export function review(mode,value){
  if(value.length>limit)throw Error('This draft can hold 32,000 characters.')
  if(mode==='card'){
    parseCard(value)
    return 'All five ticket fields are valid.'
  }
  if(mode==='game'){
    const level=parseCourse(value)
    return level.width+' × '+level.tiles.length+' tiles · '+level.stars+' lanterns. Layout only.'
  }
  if(mode!=='notes')throw Error('Unknown work surface.')
  const lines=value.split('\n')
  const tasks=lines.filter(s=>/^\s*[-*] \[[ xX]\]/.test(s))
  const complete=tasks.filter(s=>/^\s*[-*] \[[xX]\]/.test(s)).length
  const count=lines.filter(s=>s.trim()).length
  return count+' line'+(count===1?'':'s')+' with text · '+complete+'/'+tasks.length+' tasks checked.'
}

// The middle of one contiguous edit, expressed as UTF-16 selection offsets.
// Preserve pairs for non-BMP letters when a shared surrogate would split them.
export function difference(before,after){
  if(before===after)return []
  let start=0,end=after.length,tail=before.length
  while(start<Math.min(tail,end)&&before[start]===after[start])start++
  if(start&&/[\uD800-\uDBFF]/.test(after[start-1]))start--
  while(tail>start&&end>start&&before[tail-1]===after[end-1]){tail--;end--}
  if(/[\uDC00-\uDFFF]/.test(after[end]))end++
  return start===end?[]:[[start,end]]
}

export function checklist(value){
  if(!value.trim())throw Error('Write one task per line first.')
  let at=0
  const ranges=[]
  const next=value.split('\n').map(s=>{
    if(s.trim()&&!/^\s*(#|[-*] \[)/.test(s)){
      ranges.push([at,at+6])
      s='- [ ] '+s
    }
    at+=s.length+1
    return s
  }).join('\n')
  if(next===value)throw Error('These lines already have checkboxes.')
  if(next.length>limit)throw Error('This draft is too long for checkboxes.')
  return {next,ranges,action:'Added '+ranges.length+' checkbox'+(ranges.length===1?'':'es')}
}

export function brief(pair){
  const changes=pair.compare.changes
  const lines=['# '+pair.title+' / Brief','']
  const cite=(c,s)=>'  ['+c.id+'] '+s.file+' L'+s.line
  for(const c of changes.filter(c=>c.after)){
    lines.push('- [ ] '+c.after.text,cite(c,c.after))
  }
  const retired=changes.filter(c=>!c.after&&c.before)
  if(retired.length)lines.push('','## Removed from the plan')
  for(const c of retired)lines.push(c.before.text,cite(c,c.before))
  return lines.join('\n')
}

export function toggleTask(value,line){
  const lines=value.split('\n')
  const match=/^(\s*[-*] \[)([ xX])\]/.exec(lines[line]||'')
  if(!match)throw Error('This line is no longer a task.')
  const index=lines.slice(0,line).reduce((n,s)=>n+s.length+1,match[1].length)
  const done=match[2]===' '
  const next=value.slice(0,index)+(done?'x':' ')+value.slice(index+1)
  return {next,ranges:[[index,index+1]],action:done?'Checked one task':'Reopened one task'}
}

export function editRule(mode,value,raw,pair){
  const phrase=raw.trim(),command=phrase.toLowerCase()
  if(command==='check')return {action:'Checked the draft',next:value,ranges:[]}
  if(command==='checklist'&&mode==='notes')return checklist(value)
  let next,action,ranges
  const substitution=/^replace (.+?) -> (.+)$/i.exec(phrase)
  if(substitution){
    const [,old,part]=substitution,at=value.indexOf(old)
    if(at<0)throw Error('That text is missing. Check spelling and case.')
    next=value.slice(0,at)+part+value.slice(at+old.length)
    ranges=difference(old,part).map(([a,b])=>[at+a,at+b])
    action='Replaced the first match'
  }else if(command.startsWith('append ')&&mode==='notes'){
    next=value+(value&&!value.endsWith('\n')?'\n':'')+phrase.slice(7)
    action='Appended one line'
  }else if(command.startsWith('title ')&&mode==='notes'){
    const title='# '+phrase.slice(6)
    next=value.startsWith('# ')?value.replace(/^# [^\n]*/,()=>title):title+(value?'\n'+value:'')
    action='Set the title'
  }else if(command==='brief'&&mode==='notes'){
    next=brief(pair)
    action='Assembled the '+pair.title+' brief'
  }else if(command==='restore example'&&mode!=='notes'){
    next=files[mode].start
    action='Restored the example'
  }else{
    throw Error('Try check or replace old -> new. Open Commands for more local rules.')
  }
  if(next===value)throw Error('That would leave the draft unchanged.')
  if(next.length>limit)throw Error('This draft can hold 32,000 characters.')
  return {next,action,ranges:ranges??difference(value,next)}
}
