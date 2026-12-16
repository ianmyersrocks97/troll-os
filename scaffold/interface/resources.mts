import {ascii} from './widgets.mts'
type Sample={name:string;total:number|null;used:number|null;free:number|null;unit:string
  owner?:string;cost?:number;options?:string[];history:(number|null)[]}
export const resources:Sample[]=[
 {name:'VRAM',total:16303,used:null,free:211,unit:'MiB',history:[null,211]},
 ...['RAM','CPU','Storage'].map(name=>({name,total:null,used:null,free:null,unit:name==='CPU'?'%':'MiB',history:[null]}))
]
export function resource(s:Sample) {
  const {total,used,free}=s
  if([used,free,total,...s.history].some(v=>v!==null&&(!Number.isFinite(v)||v<0)) ||
    (total!==null&&((used??0)+(free??0)>total||total===0))) throw Error('Invalid resource reading')
  const width=24
  const a=total?Math.floor(width*(used??0)/total):0
  const b=total?Math.floor(width*(free??0)/total):0
  const remainder=total!==null&&used!==null&&free!==null&&used+free===total?'#':'?'
  const timeline=s.history.map(n=>n===null||!total?'?':'._-+=#'[Math.min(5,Math.floor(n*6/total))]).join('')
  return [s.name+' ['+'#'.repeat(a)+remainder.repeat(width-a-b)+'.'.repeat(b)+'] Free history '+timeline,
    'Used '+(used??'unknown')+' / Free '+(free??'unknown')+' / Total '+(total??'unknown')+' '+s.unit,
    'Owner '+(s.owner??'unknown')+' / Cost '+(Number.isFinite(s.cost)?s.cost:'unknown')+' / Options '+(s.options?.join(', ')||'none recorded')].map(ascii).join('\n')
}
export const resourceCaption='REPLAY / 2026-12-16 02:20:41 local / historical sample / age unknown'
