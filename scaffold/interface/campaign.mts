import type {Snapshot} from './replay.mts'
import {routes} from './regions.mts'
export function campaign(s:Snapshot){
 const milestones=s.tasks.filter(t=>t.state==='done'&&t.checks&&t.checks.passed===t.checks.total)
 const failed=s.tasks.filter(t=>t.state==='failed')
 return [routes(s),'',(s.tasks[0]?.truth==='verified'?'Verified milestones / ':'Simulated milestones / ')+(milestones.map(t=>t.task+' #'+t.attempt).join(', ')||'none recorded'),
   'Failed attempts / '+failed.length,'Learning cycles / unknown'].join('\n')
}
export function inspect(t:Snapshot['tasks'][number],illustrated:boolean){
 if(illustrated)return ['ILLUSTRATIVE / template / '+t.truth,t.artifact??'No recorded artifact',t.blocker??t.state,'   +----+','  /    /|',' +----+ |',' |    | +',' +----+/',t.task].join('\n')
 return [t.truth.toUpperCase()+' / object record',t.artifact??'No recorded artifact',
  'Preview unavailable / no object bytes',t.blocker??t.state].join('\n')
}
