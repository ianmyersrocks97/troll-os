import {createHash} from 'node:crypto'
import {readFileSync} from 'node:fs'
import {Projection,type Snapshot} from './replay.mts'

// Session 15 evidence only. No free-form log text, arguments, paths or workflow IDs cross this boundary.
export const receipts = {
  'step-003.json':'c03188081d0c42339d30db85200b7c8b915688a9ab9483c10992515d18f6d437',
  'controller-c.json':'c5ab000112c5ae34f4add20d32105daea5a79e7ac02287158a25d0f12e902de6',
  'faults-after.jsonl':'6eace2fd074a6d0c2c912545c6683306a9675e388e018e63c0cac2ba030a5077'
} as const
Object.freeze(receipts)
export function session15(load:(file:keyof typeof receipts)=>Buffer =
  file=>readFileSync(new URL('../../ledger/overseer/packets/HX-MASTER/a2/'+file,import.meta.url))){
  function pinned(file:keyof typeof receipts){
    const bytes=load(file)
    if(createHash('sha256').update(bytes).digest('hex')!==receipts[file])throw Error('Session 15 evidence changed')
    return bytes.toString('utf8')
  }
  const step=JSON.parse(pinned('step-003.json'))
  const control=JSON.parse(pinned('controller-c.json'))
  const [call]=control.calls
  if(step.HEAD!==control.head||control.calls.length!==1||call.args[2]!=='infer'||call.exit!==1||
    call.jobs!==0||call.stores!==0)throw Error('Unrecognized G1 refusal')
  const run='Session 15',source='HX-MASTER/a2'
  // Local display order only. The controller receipt has no call timestamp or job attempt.
  const start=Date.parse(step.utc)
  const initial:Snapshot={seq:0,ts:start,level:{shown:'butler',active:[],expandedCrew:false},
    tasks:[{source,run,task:'G1',eventId:'controller-c',attempt:0,seq:0,ts:start,
      truth:'verified',role:'plan',kind:'encounter',state:'blocked',
      blocker:'Controller refused inference. No job created.',artifact:'Controller receipt / checkpoint time'}]}
  const projection=new Projection(initial,()=>{throw Error('Session 15 replay gap')})
  const frames=[projection.read(start)]
  const faults=pinned('faults-after.jsonl').trim().split('\n').map(line=>JSON.parse(line))
  const controls=[
    ['pressure','Headroom','Insufficient memory headroom'],
    ['disk','Disk','Injected disk full'],
    ['invalid','Output','Active HTML rejected'],
    ['verifier','Verifier','S05 unavailable']
  ] as const
  for(const [i,[mode,task,reason]] of controls.entries()){
    const row=faults[i]
    if(row.mode!==mode||row.pass_check!==true||row.fault.exit!==1||row.observed.attempt!==1||
       row.observed.state!=='CLAIMED')throw Error('Unexpected fault observation')
    const ts=Date.parse(row.utc)
    // Failed attempts are observations, never claims about the final job outcome.
    projection.apply({source,run,task,eventId:mode,attempt:1,seq:i+1,ts,truth:'verified',
      role:'plan',kind:'encounter',state:'failed',blocker:'Fault test / '+reason,
      artifact:mode==='pressure'?'Control passed. Retry accepted.':'Control passed. Failure expected.'})
    frames.push(projection.read(ts))
  }
  return {frames,final:frames[frames.length-1],requests:[],
    caption:'REPLAY | Session 15 | verified receipts | redacted | effects off'}
}
