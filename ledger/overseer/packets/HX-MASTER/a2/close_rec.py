"""Require exact review, merge ancestry, duplicate controls and prior deliverable invariants."""
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent))
from checkpoint import *
from dispatch import queue,BR
guard()
name='W28-REC'
w=L/'packets'/name/'a1'
head=git('rev-parse','HEAD')
base,built=git('show','-s','--format=%P',head).split()
assert git('branch','--show-current')==BR and base=='ab1b6fc9fbcb362229cb83757deb971fbe075994' and built=='85a47e8c09aeca6e230de4884bff5dacd8877660'
assert not git('diff','--name-only',built,head,'--','scaffold','os-image')
def state():return next(r['state'] for r in read(L/'QUEUE.json')['tasks'] if r['id']==name)
before=read(w/'before-b.json')
after=read(w/'after-b.json')
assert len(before)==len(after)==6
for phase,rows,rev in [('before',before,built),('after',after,head)]:
    for k,r in rows.items():
        assert before[k]['command']==r['command'] and r['revision']==rev and r['exit']==0 and sha(w/r['log'])==r['sha256']
    for k in ['saved','linux']:
        r=read(w/(phase+'-c-'+k+'.json'))
        assert r['revision']==rev and not r['exit'] and sha(w/r['log'])==r['sha256']
    saved=read(P/('delivery-'+phase+'-c.json'))
    assert saved['head']==rev and len(saved['calls'])==7 and not any(x['exit'] for x in saved['calls'])
    raw=list(map(json.loads,(w/(phase+'-c-linux.log')).read_text().splitlines()))
    assert raw[-1]['private_lab_removed'] and raw[0]['files']==89
    if phase=='before':stage=raw[0]
    else:assert raw[0]==stage
recovered=read(P/'cross-recover-b.json')
verified=read(P/'cross-verify-b.json')
assert recovered['passed'] and verified['passed'] and recovered['snapshot']==verified['snapshot']
assert recovered['revision']==built and verified['revision']==head
assert (w/'review.md').read_text().startswith('ACCEPT\nfamily=claude') and built in (w/'review.md').read_text()
if state()=='REVIEWED':
    proof=json.loads(queue('protect'))
    assert proof['matched'] and proof['continuation_head']==head
    if not (w/'protected.json').exists():publish(w/'protected.json',proof)
    keys=read(w/'criteria.json')['criteria']
    logs=['cross-build.log','after-b-security.log','after-c-linux.log']
    if not (w/logs[0]).exists():
        raw=b'\n'.join((P/k).read_bytes() for k in ['cross-stage-a.json','cross-refuse-a.json','cross-recover-a.json','cross-recover-b.json','cross-verify-b.json'])
        with (w/logs[0]).open('xb') as dest:dest.write(raw)
    record=dict(id=name,utc=datetime.datetime.now(datetime.timezone.utc).isoformat(),commit=head,built_commit=built,
        before=before,after=after,evidence=dict(zip(keys,logs,strict=True)),hashes={k:sha(w/f) for k,f in zip(keys,logs,strict=True)},
        extra={f.name:sha(f) for f in w.glob('*-c-*.log')},
        application=recovered['snapshot']['wf'][2],workflow=recovered['job'],stage=stage,
        scope='Synthetic Windows interruption with prelaunch rejection and later recovery. Three controller attempts, two DBOS attempts, one acceptance. WSL source staging only. No inference, installed OS, sleep, GPU concurrency or physical device conclusion.')
    if not (w/'integration.json').exists():publish(w/'integration.json',record)
    queue('set',name,'INTEGRATED','--evidence',(w/'integration.json').relative_to(R).as_posix())
assert state() in ('INTEGRATED','DONE')
print(queue('gatecheck',name))
if state()=='INTEGRATED':queue('set',name,'DONE')
print(queue('unblock'))
advance(name,'DONE','Independent review and pre/post tests passed. Same DB, same outputs, unchanged prior deliveries and Linux staging. No release. ',read(w/'criteria.json')['criteria'],[w/n for n in ['integration.json','cross-build.log','after-c-linux.log','after-c-saved.log','protected.json','review.md']], 'python -IB ledger/overseer/packets/HX-MASTER/a2/checkpoint.py','Verify chain and outstanding G1 controls.',workflow=recovered['job'],deps=['W23','G1'])
