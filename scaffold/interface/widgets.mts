import type {Rect} from './layout.mts'
import type {direct} from './director.mts'
type Cell={id:number;fg:number;bg:number;weight:number;flags:number}
export const ascii=(s:string)=>s.replace(/[^ -~]/g,'?')
export class Grid {
  cols:number; rows:number; cells:Cell[]; occupied:Uint8Array; changed=new Set<number>()
  constructor(cols:number,rows:number){
    this.cols=cols; this.rows=rows
    this.occupied=new Uint8Array(cols*rows) // ID 15 is an opaque space when written.
    this.cells=Array.from({length:cols*rows},()=>({id:15,fg:7,bg:0,weight:0,flags:0}))
  }
  put(x:number,y:number,c:Cell){
    if(x<0||x>=this.cols||y<0||y>=this.rows||!Number.isInteger(x)||!Number.isInteger(y))return
    if(![c.id,c.fg,c.bg,c.flags,c.weight].every(Number.isSafeInteger)||c.id<15||c.id>109)throw Error('Invalid cell')
    this.occupied[y*this.cols+x]=1;this.cells[y*this.cols+x]={...c};this.changed.add(y)
  }
  text(x:number,y:number,s:string,style:Partial<Cell>={}){
    const line=ascii(s).slice(0,Math.max(0,this.cols-x))
    for(let i=0;i<line.length;i++)this.put(x+i,y,{fg:7,bg:0,weight:0,flags:0,...style,id:line.charCodeAt(i)-17})
    return line.length
  }
  clear(r:Rect){
    for(let y=Math.max(0,r.y);y<Math.min(this.rows,r.y+r.h);y++){
      for(let x=Math.max(0,r.x);x<Math.min(this.cols,r.x+r.w);x++){
        this.put(x,y,{id:15,fg:7,bg:0,weight:0,flags:0})
        this.occupied[y*this.cols+x]=0
      }
    }
  }
  dirty(){const result=[...this.changed].map(y=>({x:0,y,w:this.cols,h:1}));this.changed.clear();return result}
  lines(){return Array.from({length:this.rows},(_,y)=>this.cells.slice(y*this.cols,(y+1)*this.cols)
    .map(c=>String.fromCharCode(c.id+17)).join('').trimEnd())}
}
export function ring(done?:number,total?:number){
  return Number.isFinite(done)&&Number.isFinite(total)&&total!>0&&done!>=0&&done!<=total!
    ? '('+Math.floor(100*done!/total!)+'%)':'[>   ] unknown'
}
export function bar(a:number,b:number,c:number){
  if(![a,b,c].every(n=>Number.isInteger(n)&&n>=0) || a+b+c>80)throw Error('Bad segments')
  return '['+'#'.repeat(a)+'+'.repeat(b)+'.'.repeat(c)+']'
}
export function widget(scene:ReturnType<typeof direct>,width:number) {
  if(!Number.isInteger(width)||width<8||width>512||!scene.panels.length)throw Error('Invalid panel')
  const lines=[scene.panels[0].label+' / '+scene.truth,'Age '+(scene.ageMs===null||!Number.isFinite(scene.ageMs)||scene.ageMs<0?'unknown':scene.ageMs+' ms')]
  for(const r of scene.rows){
    lines.push('['+r.id+'] '+r.state+' !'+(Number.isFinite(r.urgency)?r.urgency:'?'),r.worker+' / '+r.location+' / '+r.truth)
    if(r.checks && (!Number.isFinite(r.checks.passed)||!Number.isFinite(r.checks.total)))lines.push('Gate unknown')
    else if(r.checks)lines.push('Gate '+r.checks.passed+'/'+r.checks.total+' '+ring(r.checks.passed,r.checks.total))
    if(r.reason)lines.push(r.reason)
    if(r.artifact)lines.push(r.artifact)
  }
  const wrapped=lines.flatMap(s=>ascii(s).match(new RegExp('.{1,'+(width-4)+'}','g'))??[])
  const grid=new Grid(width,wrapped.length+2)
  const edge='+'+'-'.repeat(width-2)+'+'
  grid.text(0,0,edge)
  wrapped.forEach((s,i)=>grid.text(0,i+1,'| '+s.padEnd(width-4)+' |'))
  grid.text(0,wrapped.length+1,edge)
  return grid.lines().join('\n')
}
