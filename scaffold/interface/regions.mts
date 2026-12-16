import type {Snapshot} from './replay.mts'
export type Region={id:string;slot:number;needs:string[]}
export const regions:Region[]=[
 {id:'G1',slot:0,needs:[]},{id:'Forge',slot:1,needs:['G1']},
 {id:'Still',slot:2,needs:['Forge']},{id:'Alpha',slot:3,needs:['Forge']}]
for(const region of regions){Object.freeze(region.needs);Object.freeze(region)}
Object.freeze(regions)
export function projectMap(graph:Region[],snap:Snapshot){
 const ids=new Set(graph.map(r=>r.id))
 if(ids.size!==graph.length||new Set(graph.map(r=>r.slot)).size!==graph.length||
 graph.some(r=>!Number.isSafeInteger(r.slot)||r.slot<0||r.needs.some(dep=>!ids.has(dep))))throw Error('Invalid tile')
 if(new Set(snap.tasks.map(t=>JSON.stringify([t.source,t.run]))).size>1)throw Error('Mixed streams')
 const done=new Set<string>(),stack=new Set<string>()
 function visit(id:string){
   if(stack.has(id))throw Error('Dependency cycle')
   if(done.has(id))return
   const deps=graph.find(r=>r.id===id)!.needs
   if(new Set(deps).size!==deps.length)throw Error('Duplicate dependency')
   stack.add(id)
   deps.forEach(visit)
   stack.delete(id);done.add(id)
 }
 ids.forEach(visit)
 return [...graph].sort((a,b)=>a.slot-b.slot).map(r=>{
   const attempts=snap.tasks.filter(t=>t.task===r.id).sort((a,b)=>a.attempt-b.attempt)
   return {id:r.id,slot:r.slot,needs:[...r.needs],attempts:attempts.map(t=>({
     attempt:t.attempt,state:t.state,checks:t.checks,reason:t.blocker||t.checks?.failed}))}
 })
}
export function routes(snap:Snapshot){
 if(snap.tasks[0]?.truth==='verified')return ['SESSION 15 / observed attempts',
   ...snap.tasks.map(t=>t.task+' / '+t.state+' / '+t.blocker),
   'Fault controls show expected failures. No live jobs.'].join('\n')
 return ['REGIONS / simulated dependencies',...projectMap(regions,snap).map(r=>{
  const path=(r.needs.join(' + ')||'Start')+' -> '+r.id
  return '['+r.slot+'] '+path+'  '+(r.attempts.map(a=>
    '#'+a.attempt+' '+a.state+(a.checks?' '+a.checks.passed+'/'+a.checks.total:'')+
    (a.reason?' / '+a.reason:'')).join(' | ')||'planned')
 })].join('\n')
}
