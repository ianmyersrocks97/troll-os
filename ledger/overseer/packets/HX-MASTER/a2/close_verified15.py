"""Reconcile only after final tests. The queue remains the sole dispatch writer."""
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent))
from foundation_final import *
from dispatch import queue
safe()
assert git('rev-parse','HEAD')==REV
summary=read(L/'summary.json')
assert summary['mode'] in ('ACTIVE','BLOCKED') and summary['ready']==summary['waiting']==summary['running']==summary['parked']==0
assert summary['states']==dict(DONE=120,BLOCKED_HARD=12,BLOCKED_OWNER=12)
assert read(P/'final-checks.json')['tested']==REV and read(P/'host-exit.json')['controller_or_test_processes']==0
assert (P/'final-review.md').read_text(encoding='utf-8').startswith('ACCEPT\nfamily=claude')
assert REV in (P/'final-review.md').read_text(encoding='utf-8')
dep=read(P/'dependencies-final.json')
assert len(dep['first_causes'])==24
# All eight read-only queue.gatechecks ran on the fixed review revision before closure.
from metrics15 import figures
assert figures()==read(P/'metrics15.json')
assert sha(P/'gatechecks-final.json')=='55a376bca5a7a1c8ccb7214ca2e0f8bb24159c1c5d80f69eb91fcf9be28e3640'
gate=read(P/'gatechecks-final.json')
assert gate=={name:name+' gatecheck satisfied' for name in ['W28-NOTES']+[r['id'] for r in dep['added']]}
if summary['mode']=='ACTIVE':
    assert sha(L/'QUEUE.json')==read(P/'step-063.json')['queue_sha256']
    assert read(P/'step-063.json')['HEAD']==REV
    assert all(sha(R/p)==h for p,h in read(P/'step-063.json')['tests_and_evidence'].items())
initial=read(P/'protection-in.json')
def unchanged(data):
    assert data['matched'] and data['continuation_head']==REV and data['validator_exit']==0
    assert not any(data[k] for k in ('repository_or_fixture_changes','manifest_drift','paths_changed'))
    for k in ['coverage','protected_paths','manifest_entries','baseline_sha256','supplement_sha256','unresolved']:
        assert data[k]==initial[k]
unchanged(json.loads(queue('protect')))
assert sha(L/'summary.json') and read(L/'summary.json')['queue_sha256']==sha(L/'QUEUE.json')
if summary['mode']=='ACTIVE':
    print(queue('mode','BLOCKED','--blocker','G1 awaits approved local base tokenizer and template evidence, isolation and a second eligible route. See HX-MASTER/a2/owner-inputs.md for all 24 first causes. No live work, no release.'))
assert read(L/'summary.json')['mode']=='BLOCKED'
assert set(read(L/'blocked-chains.json'))=={r['id'] for r in dep['first_causes']}
out=json.loads(queue('protect'))
unchanged(out)
if not (P/'protection-final.json').exists():publish(P/'protection-final.json',out)
unchanged(read(P/'protection-final.json'))
print('gatechecks',len(gate),'protected',out['coverage'],out['protected_paths'],out['manifest_entries'])
