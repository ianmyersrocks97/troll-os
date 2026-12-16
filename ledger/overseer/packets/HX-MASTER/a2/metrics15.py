"""Bind the numerical findings to machine receipts rather than prose."""
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent))
from verify15 import *
def figures():
    safe()
    controls=read(P/'final-checks.json')
    frozen=read(P/'ledger-verified.json')
    chain=read(P/'dependencies-final.json')
    assert frozen['revision']==controls['tested']==REV==chain['head']
    q=read(L/'QUEUE.json')
    assert set(frozen['entries'])=={r['id'] for r in q['tasks'] if r['state']=='DONE'}
    rows=frozen['entries'].values()
    attempts=sum(r['checks_each_side']*2 for r in rows)
    logs=sum(r['distinct_logs'] for r in rows)
    assert attempts==frozen['historical_check_references']==1074
    assert logs==frozen['unique_log_paths']==1012
    for row in rows:
        info_=row['receipt']
        assert info(check_path(R/info_['path']))==info_
    assert len(frozen['entries'])==120 and len(chain['first_causes'])==24
    assert frozen['intake']==dict(ARCHIVE=1,DEFERRED=14,BLOCKED=9)
    assert len(controls['base']['checks'])==7 and sum(controls['base']['checks'].values())==44
    assert controls['base']['history']['entries']==313
    b=controls['baseline']
    assert b['counts']['pass_count']==146 and b['counts']['references']==165
    assert b['original_references']==159 and b['corrected_interpreters']==80
    assert len(b['additional_references'])==6
    s=controls['supplemental']
    assert len(s['evidence'])==18 and s['calls']==7 and s['unchanged_saved_jobs']==5 and s['unchanged_saved_files']==25 and s['citations']==18
    assert read(P/'closure-checks.json')==closures()
    assert read(P/'exposure-check.json')==output_check()
    assert read(P/'exposure-check.json')['canary_matches']==0
    assert b['stage']['files']==89
    sample=read(P/'host-exit.json')
    assert sample['controller_or_test_processes']==0 and all(p['loopback'] for p in sample['matching_listener_samples'])
    assert read(P/'final-checks.json')['base']['cells']=={'BLOCKED':12,'UNRUN':32}
    assert read(P/'final-checks.json')['base']['release']=={'BLOCKED':10,'UNRUN':10}
    return dict(verified_head=REV,development_done=len(rows),blocked=24,original_done=105,reviewed_additions=7,focused_logs=44,
        historical_log_paths=logs,historical_check_references=attempts,intake=frozen['intake'],
        baseline=b['counts'],interpreter_reconciliations=80,extra_runs=len(s['evidence']),reopened=s['unchanged_saved_jobs'],
        citations=s['citations'],cpu_status='BLOCKED',release='WITHHELD',active_jobs=sample['controller_or_test_processes'])
if __name__=='__main__':print(figures())
