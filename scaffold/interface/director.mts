import type {Snapshot} from './replay.mts'
import {layout} from './layout.mts'
export type Cursor = {source:string;run:string;task:string;attempt:number}
export function direct(snapshot:Snapshot & {ageMs:number|null},cursor:Cursor,depth:0|3,
  device:{cols:number;rows:number;plain:boolean;kind:string;showsPrivate:boolean;visualMode?:'full'|'compact'|'poses'|'still'}) {
  const recorded=snapshot.tasks.every(t=>t.source==='HX-MASTER/a2'&&t.run==='Session 15'&&t.truth==='verified')
  if(!recorded&&snapshot.tasks.some(t=>t.truth!=='simulated'))throw Error('Unsupported replay provenance')
  const task=snapshot.tasks.find(t=>t.source===cursor.source && t.run===cursor.run &&
    t.task===cursor.task && t.attempt===cursor.attempt)
  if(!task) throw Error('Unknown cursor')
  const grid=layout(device.cols,device.rows,device.plain,device.kind)
  const {truth}=task
  const poseForm=device.visualMode==='poses'
    ? (task.state==='blocked'||task.state==='failed'?'blocked':task.state==='done'?'done':task.state==='running'?'work':'idle')
    : 'idle'
  const rows=(depth===0?snapshot.tasks:[task]).map(t=>({
    cursor:cursorOf(t),selected:t===task,id:t.task,worker:t.role,location:t.kind,state:t.state,urgency:t.urgency??0,truth:t.truth,
    checks:t.checks && {passed:t.checks.passed,total:t.checks.total},
    reason:device.showsPrivate ? t.blocker || t.checks?.failed :
      t.blocker || t.checks?.failed ? 'Restricted detail' : undefined,
    artifact:depth===3 && device.showsPrivate ? t.artifact:undefined
  }))
  const base={depth,cursor:{...cursor},truth,ageMs:snapshot.ageMs,level:snapshot.level.shown,
    bodies:[{id:'self',form:poseForm,anchor:grid.body,truth,params:{}}],
    panels:[{id:'detail',widget:depth===0?'minimap':'thread',label:depth===0?'Map':'Work orders',
      rect:grid.body,truth,focusable:true,data:rows},
      ...grid.panels.map(p=>({...p,truth,widget:'command',data:p.label}))],rows}
  return device.visualMode==='poses' ? {...base,motion:'poses' as const} : base
}

export function cursorOf({source,run,task,attempt}:Cursor){return {source,run,task,attempt}}
export function stepCursor(snapshot:Snapshot,current:Cursor,step:number){
  const index=snapshot.tasks.findIndex(t=>JSON.stringify(cursorOf(t))===JSON.stringify(cursorOf(current)))
  if(index<0 || ![1,-1].includes(step))throw Error('Invalid cursor step')
  return cursorOf(snapshot.tasks[(index+step+snapshot.tasks.length)%snapshot.tasks.length])
}
