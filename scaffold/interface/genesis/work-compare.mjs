// S4. Compare only the three explicit strings. UTF-16 offsets match the native
// textarea. Segment whole words so two edits to one price never splice digits.
import {limit} from './work-model.mjs'

const words=new Intl.Segmenter('en',{granularity:'word'})
const maxSteps=256,maxGroups=64
const tooLarge='File is too large. Choose up to 32,000 characters.'
export const byteLimit=limit*4+3

function checkText(text){
  if(typeof text!=='string'||text.length>limit)throw Error(tooLarge)
  if(text.includes('\0')||!text.isWellFormed())throw Error('Choose a UTF-8 text file without null characters.')
  return text
}

export function decodeCopy(bytes){
  if(!(bytes instanceof Uint8Array)||bytes.length>byteLimit)throw Error(tooLarge)
  let text
  try{text=new TextDecoder('utf-8',{fatal:true}).decode(bytes)}
  catch{throw Error('Choose a UTF-8 text file.')}
  return checkText(text.replace(/\r\n?/g,'\n'))
}

// Count a common prefix and suffix before running bounded Myers diff. Expensive
// rewrites fall back to one review of the full copy. Never guess a partial match.
function edits(a,b,original,changed){
  if(original===changed)return []
  let start=0,n=a.length,m=b.length
  while(start<n&&start<m&&a[start].segment===b[start].segment)start++
  while(n>start&&m>start&&a[n-1].segment===b[m-1].segment){n--;m--}
  n-=start;m-=start
  const at=i=>a[start+i]?.index??original.length
  const bt=i=>b[start+i]?.index??changed.length
  const edit=(x,y,X,Y)=>({start:at(x),end:at(X),text:changed.slice(bt(y),bt(Y))})
  if(!n||!m)return [edit(0,0,n,m)]
  if(Math.abs(n-m)>maxSteps)return null
  const trace=[],offset=maxSteps+1
  const v=new Int32Array(2*offset+1).fill(-1)
  v[offset+1]=0
  const down=(s,k,d)=>k===-d||(k!==d&&s[offset+k-1]<s[offset+k+1])
  let remaining=400000
  for(let d=0;d<=maxSteps;d++){
    trace.push(v.slice())
    for(let k=-d;k<=d;k+=2){
      let x=down(v,k,d)?v[offset+k+1]:v[offset+k-1]+1
      let y=x-k
      while(x<n&&y<m&&a[start+x].segment===b[start+y].segment){
        if(--remaining<0)return null
        x++;y++
      }
      v[offset+k]=x
      if(x!==n||y!==m)continue
      const changes=[]
      for(let depth=d;depth>0;depth--){
        const s=trace[depth],diagonal=x-y
        const previous=diagonal+(down(s,diagonal,depth)?1:-1)
        const X=s[offset+previous],Y=X-previous
        while(x>X&&y>Y){x--;y--}
        const item=edit(X,Y,x,y),last=changes.at(-1)
        if(last&&last.start===item.end){
          last.start=item.start
          last.text=item.text+last.text
        }else changes.push(item)
        x=X;y=Y
      }
      return changes.reverse()
    }
  }
  return null
}

function pieces(base,start,end,list,side){
  let s='',pos=start
  for(const change of list){
    if(change.side!==side)continue
    s+=base.slice(pos,change.start)+change.text
    pos=change.end
  }
  return s+base.slice(pos,end)
}

function group(base,start,end,mine,file){
  const original=base.slice(start,end)
  const kind=mine===file?'same':mine===original?'file':file===original?'mine':'conflict'
  const lines=base.slice(0,start).split('\n')
  return {start,end,original,mine,file,kind,line:lines.length,column:Array.from(lines.at(-1)).length+1}
}

export function compareCopies(base,mine,file){
  for(const text of [base,mine,file])checkText(text)
  const all=()=>({base,mine,file,whole:true,groups:[group(base,0,base.length,mine,file)]})
  const a=Array.from(words.segment(base))
  const left=edits(a,Array.from(words.segment(mine)),base,mine)
  if(!left)return all()
  const right=edits(a,Array.from(words.segment(file)),base,file)
  if(!right)return all()
  const editsByPosition=[...left.map(e=>({...e,side:'mine'})),...right.map(e=>({...e,side:'file'}))]
    .sort((a,b)=>a.start-b.start||a.end-b.end)
  const groups=[]
  for(let i=0;i<editsByPosition.length;){
    if(groups.length>=maxGroups)return all()
    const first=editsByPosition[i++],list=[first],start=first.start
    let end=first.end
    while(i<editsByPosition.length){
      const next=editsByPosition[i]
      // An insertion touching a deletion needs review too. For example,
      // appending "!" to a removed sentence must never leave an orphan "!".
      const touching=next.start===end&&list.some(e=>e.side!==next.side&&e.end===end&&(
        e.start===end&&(next.end===end||!next.text)||next.end===end&&!e.text))
      if(next.start>=end&&!touching)break
      list.push(next)
      end=Math.max(end,next.end)
      i++
    }
    groups.push(group(base,start,end,pieces(base,start,end,list,'mine'),pieces(base,start,end,list,'file')))
  }
  return {base,mine,file,whole:false,groups}
}

// Unresolved overlaps preview the user's text. The apply path rechecks both
// the original working copy and every choice. Only imported spans are marked.
export function resolveCopies(plan,choices=[]){
  const {base,groups}=plan
  let next='',at=0,pending=0
  const ranges=[]
  for(const [i,g] of groups.entries()){
    next+=base.slice(at,g.start)
    const choice=g.kind==='conflict'?choices[i]:g.kind
    if(g.kind==='conflict'&&choice!=='mine'&&choice!=='file')pending++
    if(choice==='file'){
      if(g.file)ranges.push([next.length,next.length+g.file.length])
      next+=g.file
    }else next+=g.mine
    at=g.end
  }
  return {next:next+base.slice(at),ranges,pending}
}

export function reviewedEdit(plan,choices,current){
  if(current!==plan.mine)throw Error('Your draft changed. Compare again before applying.')
  const {next,ranges,pending}=resolveCopies(plan,choices)
  if(pending)throw Error('Choose which version to keep for every conflict.')
  checkText(next)
  return {next,ranges,action:'Applied reviewed file changes'}
}
