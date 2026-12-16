import type {Snapshot} from './replay.mts'
export type Region={id:string;slot:number;needs:string[]}
export const regions:Region[]=[
 {id:'G1',slot:0,needs:[]},{id:'Forge',slot:1,needs:['G1']},
 {id:'Still',slot:2,needs:['Forge']},{id:'Alpha',slot:3,needs:['Forge']}]
export function projectMap(graph:Region[],snap:Snapshot){
 const ids=new Set(graph.map(r=>r.id))
 if(ids.size!==graph.length||new Set(graph.map(r=>r.slot)).size!==graph.length||
 graph.some(r=>!Number.isSafeInteger(r.slot)||r.slot<0||r.needs.some(dep=>!ids.has(dep))))throw Error('Invalid tile')
 return [...graph].sort((a,b)=>a.slot-b.slot).map(r=>{
   const attempts=snap.tasks.filter(t=>t.task===r.id)
   return {id:r.id,slot:r.slot,needs:r.needs,attempts:attempts.map(t=>({
     attempt:t.attempt,state:t.state,checks:t.checks,reason:t.blocker||t.checks?.failed}))}
 })
}
export function routes(snap:Snapshot){
 return ['REGIONS / simulated dependencies',...projectMap(regions,snap).map(r=>{
  const path=(r.needs.join(' + ')||'Start')+' -> '+r.id
  return '['+r.slot+'] '+path+'  '+(r.attempts.map(a=>
    '#'+a.attempt+' '+a.state+(a.checks?' '+a.checks.passed+'/'+a.checks.total:'')+
    (a.reason?' / '+a.reason:'')).join(' | ')||'planned')
 })].join('\n')
}
