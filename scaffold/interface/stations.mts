import type {Snapshot} from './replay.mts'
export const stations=['survey','assemble','trial','encounter','repair','unlock']
export function stationView(s:Snapshot){
 const current=s.tasks.at(-1)
 if(!current||!stations.includes(current.kind))return 'No station recorded'
 const index=stations.indexOf(current.kind)
 const stop=current.kind==='encounter'||current.state==='failed'
 const line=stations.map((name,i)=>i===index?'['+name+']':name).join(' > ')
 return [line,stop?'STOP / '+(current.blocker||'Reason unknown'):'Attempt '+current.attempt+' / '+current.state,
 'Parts / '+(current.artifact||'unknown')].join('\n')
}
export function nextStation(frames:Snapshot[],from:number){
 for(let i=from+1;i<frames.length;i++){
   const task=frames[i].tasks.at(-1)
   if(task?.kind==='encounter'||task?.state==='failed')return i
 }
 return frames.length-1
}
