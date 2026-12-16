import type {Snapshot} from './replay.mts'
export const stations=['survey','assemble','trial','encounter','repair','unlock']
export const latestTask=(s:Snapshot)=>s.tasks.reduce<Snapshot['tasks'][number]|undefined>(
 (a,b)=>!a||b.seq>a.seq||(b.seq===a.seq&&b.ts>a.ts)?b:a,undefined)
export function stationView(s:Snapshot){
 const current=latestTask(s)
 if(!current||!stations.includes(current.kind))return 'No station recorded'
 const index=stations.indexOf(current.kind)
 const stop=current.kind==='encounter'||current.state==='failed'
 const line=stations.map((name,i)=>i===index?'['+name+']':name).join(' > ')
 return [line,stop?'STOP / '+(current.blocker||'Reason unknown'):'Attempt '+current.attempt+' / '+current.state,
 'Parts / '+(current.artifact||'unknown')].join('\n')
}
export function nextStation(frames:Snapshot[],from:number){
 for(let i=from+1;i<frames.length;i++){
   const task=latestTask(frames[i])
   if(task?.kind==='encounter'||task?.state==='failed')return i
 }
 return frames.length-1
}
