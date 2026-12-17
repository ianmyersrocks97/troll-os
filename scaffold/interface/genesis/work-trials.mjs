// Only the two redacted summaries emitted by ops/g1_trial_evidence.py enter the desk.
import {el,p} from './controls.mjs'

export function checkedTrial(history,id){
  const sequences={harbor:'primary',orchard:'failover'},sequence=Object.hasOwn(sequences,id)?sequences[id]:null
  const found=Array.isArray(history)&&history.filter(row=>row?.fixture===id)
  if(!sequence||!found||found.length!==1)throw Error('Missing trial')
  const record=found[0]
  const calls=sequence==='primary'?1:2
  const counts=[record.input_tokens,record.output_tokens]
  if(record.schema!=='g1-trial-view-v1'||record.sequence!==sequence||
    record.status!=='VERIFIED'||record.model_calls!==calls||record.verified_completions!==calls||
    record.refused_controls!==1||record.notes_model_calls!==0||record.paid_usd!==0||
    record.production_admission!=='BLOCKED'||record.activation!==false||record.release_gate!=='NOT_RUN'||
    record.labels_per_completion!==3||record.candidate_count!==27||
    !counts.every((value,i)=>Number.isSafeInteger(value)&&value>0&&value<=calls*(i?128:2048)))
    throw Error('Unverified trial')
  return record
}

export function trialCard(pair){
  const r=checkedTrial(__TRIALS__,pair.id)
  const failover=r.sequence==='failover'
  const step=(label,text)=>el('li',{},el('strong',{},label),p(text))
  return el('details',{id:'workTrial'},el('summary',{},'Past model test · '+pair.title),
    p('This desk runs offline. The report above came from local rules. A separate test asked a model to classify the same changes.'),
    el('ol',{'aria-label':'Verified test sequence'},
      step('01  Refused','The main model was turned off. The request stopped.'),
      ...(failover?[step('02  Backup','The backup model matched all '+r.labels_per_completion+' expected labels.')]:[]),
      step((failover?'03':'02')+'  Restored','The main model came back and matched all '+r.labels_per_completion+' labels.'),
      step((failover?'04':'03')+'  Reopened','After restart, the original report was unchanged.')),
    p(r.verified_completions+(failover?' verified answers':' verified answer')+' · '+r.input_tokens+' input tokens · '+r.output_tokens+' output tokens · $'+r.paid_usd+' spent','quiet'),
    p('Each answer had '+r.candidate_count+' possible label combinations. Only successful test runs are counted. No model is connected to your draft.','quiet'))
}
