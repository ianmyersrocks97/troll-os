from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent))
from checkpoint import *
from dispatch import queue
W=L/'packets/W31-BOX/a1'
name='W31-BOX'
head=git('rev-parse','HEAD')
base,built=git('show','-s','--format=%P',head).split()
assert base=='0df1b9e4197d75448793b8d235e92338a5808bc4' and built=='f09552889e02dde12f68255eb1a7f26491010fba'
def state():return next(r['state'] for r in read(L/'QUEUE.json')['tasks'] if r['id']==name)
before=read(W/'before-a.json')
after=read(W/'after-a.json')
assert all(r['revision']==built and r['command']==after[k]['command'] and not r['exit'] and r['sha256']==sha(W/r['log']) for k,r in before.items())
assert all(r['revision']==head and r['sha256']==sha(W/r['log']) and not r['exit'] for r in after.values())
assert (W/'review.md').read_text().startswith('ACCEPT\nfamily=claude') and built in (W/'review.md').read_text()
if state()=='REVIEWED':
    proof=json.loads(queue('protect'))
    assert proof['matched'] and proof['continuation_head']==head
    if not (W/'protected.json').exists():publish(W/'protected.json',proof)
    keys=read(W/'criteria.json')['criteria']
    record=dict(id=name,utc=datetime.datetime.now(datetime.timezone.utc).isoformat(),commit=head,built_commit=built,
        before=before,after=after,evidence={k:'after-a.log' for k in keys},hashes={k:sha(W/'after-a.log') for k in keys},
        diagnosis={n:sha(P/n) for n in ('appcontainer-a.json','appcontainer-b.json','appcontainer-c.json')},
        scope='One test command per revision. Six check labels cover distinct assertions in the same command. No model, egress, host policy, general provider readiness, or HIVE receipt claim. WinError 2 at CreateProcessW with matching executable. Recovered with temporary AppContainer profile and disposable AppData environment.')
    if not (W/'integration.json').exists():publish(W/'integration.json',record)
    queue('set',name,'INTEGRATED','--evidence',(W/'integration.json').relative_to(R).as_posix())
assert state() in ('INTEGRATED','DONE')
print(queue('gatecheck',name))
if state()=='INTEGRATED':print(queue('set',name,'DONE'))
print(queue('unblock'))
advance(name,'DONE','Exact pre/post runs passed. Independent ACCEPT and queue gate verified. HIVE inference remains blocked.',read(W/'criteria.json')['criteria'],[W/'integration.json',W/'after-a.log',W/'protected.json',W/'review.md'], 'python -IB tools/overseer/queue.py summary','114 done. Run milestone regressions, G1 controller faults and offline platform analysis.',deps=['W07','G1'])
