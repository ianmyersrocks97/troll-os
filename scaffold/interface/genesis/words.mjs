// Only the sentence explicitly sent to the word engine enters this buffer.
// Never read page text, selection, transcripts or a file to construct effects.
const segmenter = new Intl.Segmenter('en', {granularity:'grapheme'})
export const cellsWide = s => /[\u1100-\u115F\u2E80-\uA4CF\uAC00-\uD7AF\uF900-\uFAFF\uFF01-\uFF60\u{1F000}-\u{1FAFF}\u{20000}-\u{3FFFF}]/u.test(s) ? 2 : 1
const clamp=x=>Math.min(1,Math.max(0,x))
export function sentence(text,cols,rows){
  if(typeof text!=='string'||text.length>480||!Number.isInteger(cols)||!Number.isInteger(rows)||cols<2||rows<1)throw Error('Sentence or layout too large')
  const marks=[]
  const wrap=Math.min(cols,54)
  let x=0,y=0,word=0
  for(const {segment:g,index} of segmenter.segment(text)){
    const w=cellsWide(g)
    if(x+w>wrap){y++;x=0}
    marks.push({g,index,owner:marks.length,word,x,y,w})
    if(/\s/u.test(g))word++
    if(/[\n\r]/.test(g)){x=0;y++}else x+=w
  }
  const n=marks.length
  const lines=Array(y+1).fill(0)
  for(const m of marks)lines[m.y]=m.x+m.w
  const scale=Math.min(1,rows/(y+1))
  for(const m of marks){
    m.x+=(cols-lines[m.y])/2
    m.y=(rows-(y+1)*scale)/2+m.y*scale
    const angle=m.owner*2.39996323, radius=Math.sqrt((m.owner+.5)/n)
    m.tx=cols/2+Math.cos(angle)*radius*cols*.39
    m.ty=rows/2+Math.sin(angle)*radius*rows*.38
  }
  return Object.freeze(marks.map(Object.freeze))
}
export function flight(marks,phase){
  // Endpoints are exact. Returning or skipping never changes the semantic text.
  const t=clamp(phase)
  return marks.map(m=>{
    const u=clamp((Math.min(t,1-t)*2-.19*m.owner/marks.length)/.81)
    const k=u*u*(3-2*u)
    const a=Math.sin(k*Math.PI)*2.2
    const dx=m.tx-m.x,dy=m.ty-m.y
    return {...m,x:m.x+k*dx-a*dy*.17,y:m.y+k*dy+a*dx*.12,
      vx:dx*6*u*(1-u),vy:dy*6*u*(1-u)}
  })
}
export function loadShape(value){
  if(!value||typeof value!=='object'||!/^[-a-z0-9]{1,32}$/.test(value.id)||typeof value.id!=='string'
    ||!Array.isArray(value.points)||!value.points.length||value.points.length>2048)throw Error('Choose a shape with 1 to 2048 points.')
  const points=value.points.map(p=>{
    if(!Array.isArray(p)||p.length!==2||p.some(x=>!Number.isFinite(x)||Math.abs(x)>1))throw Error('Each point needs two coordinates between -1 and 1.')
    return Object.freeze([...p])
  })
  return Object.freeze({id:value.id,field:'points',on:'custom',motion:'pulse',points:Object.freeze(points)})
}
export function progress(value){
  return typeof value==='number'&&Number.isFinite(value)&&value>=0&&value<=1?Math.round(value*100):null
}
