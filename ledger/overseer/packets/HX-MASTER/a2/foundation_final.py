"""Verify Session 15 evidence without launching any recorded command or changing the queue."""
from pathlib import Path
import sys,collections,base64,io,csv
sys.path.insert(0,str(Path(__file__).resolve().parent))
from checkpoint import *
from history15 import history,info,digest
from dispatch import BR,PY
REV=read(P/'dependencies-final.json')['head']
assert git('rev-parse',REV)==REV and git('merge-base','124d0b63021f3f47a6b2070051f5b70d837609bf',REV)=='124d0b63021f3f47a6b2070051f5b70d837609bf'
T=R/'receipts'
def safe():
    guard()
    assert git('branch','--show-current')==BR and git('merge-base',REV,'HEAD')==REV
    assert not git('diff','--name-only',REV,'HEAD','--','scaffold','tools','os-image','pins.yaml','requirements.lock')
    assert not git('status','--porcelain','--','scaffold','tools','os-image','pins.yaml','requirements.lock')
    assert sha(PY)==read(P.parent/'a1/integrity.json')['interpreter']
def foundation():
    safe()
    previous=history()
    deps=read(P/'dependencies-final.json')
    assert deps['head']==REV and len(deps['first_causes'])==24 and len(deps['added'])==7
    q=read(L/'QUEUE.json')
    s=read(L/'summary.json')
    assert s['queue_sha256']==sha(L/'QUEUE.json')
    assert collections.Counter(r['state'] for r in q['tasks'])==deps['current']['states']==s['states']
    assert (s['total'],s['done'],s['blocked'],s['running'],s['ready'])==(144,120,24,0,0)
    assert {t['id'] for t in q['tasks'] if t['state']!='DONE'}=={r['id'] for r in deps['first_causes']}
    counts={}
    for task in deps['added']:
        f=R/task['evidence']
        item=read(f)
        assert task['sha256']==sha(f) and item['built_commit']==task['reviewed'] and item['commit']==task['integration']
        w=f.parent
        assert not os.path.lexists(w/'STOP')
        assert git('merge-base',item['commit'],REV)==item['commit']
        assert git('rev-parse',item['commit']+'^2')==item['built_commit']
        review=(w/'review.md').read_text(encoding='utf8')
        assert review.startswith('ACCEPT\n') and 'claude' in review and item['built_commit'] in review
        assert read(w/'protected.json')['matched']
        seen=set()
        for phase,ref in [('before','built_commit'),('after','commit')]:
            for row in item[phase].values():
                assert row['revision']==item[ref] and row['exit']==0
                assert (w/row['log']).resolve().parent==w and row['sha256']==sha(w/row['log'])
                seen.add(row['log'])
        counts[item['id']]=len(seen)
    assert sum(counts.values())==44
    for name in ('harbor','orchard','atlas'):
        fixture=P.parent/'a1/fixtures'
        for src in read(fixture/'manifest.json')['pairs'][name]:
            f=fixture/src['path']
            assert f.resolve().parent==fixture and sha(f)==src['sha256'] and f.stat().st_size==src['bytes']
    chain=[read(P/('cross-'+key+'.json')) for key in ('stage-a','refuse-a','recover-b','verify-b')]
    assert len({x['job'] for x in chain})==1 and all(x['passed'] for x in chain)
    assert chain[0]['crash']['exit']==83 and chain[0]['snapshot']['wf'][3]=='PENDING'
    last=chain[-1]['snapshot']
    assert last['wf'][3:]==['SUCCESS',2] and last['state']=='ACCEPTED' and last['committed']
    assert last['events']['genie.accepted']==last['events']['pantheon.result_recorded']==1
    assert last['saved']['receipt.json'][0]==last['proposal']['digest']
    assert last['operations']==[[i,'execute.<locals>.'+k] for i,k in enumerate(['rank','rank','seal','deliver'],1)]
    sup=read(P/'supervisor-a.json')
    assert sup['pass_check'] and sup['both_locks_released'] and sup['delivery_after']['events']['genie.accepted']==1
    assert sup['after_restart']['workflows'][0][0]==sup['workflow_id'] and sup['resumed']['attempts']==2
    for tag in ('before','after'):
        faults=list(map(json.loads,(P/('faults-'+tag+'.jsonl')).read_bytes().splitlines()))
        assert {r['mode'] for r in faults}=={'pressure','disk','invalid','verifier','locked'}
        assert len(faults)==5 and all(r['pass_check'] and not r['observed']['saved'] and not r['observed']['committed'] for r in faults)
    for case in ('empty-b','missing-b','collision-c'):
        extra=read(P/('extra-'+case+'.json'))
        assert extra['pass_check'] and extra['cleaned'] and extra['refused']['accepted']==0
        assert extra['refused']['preexisting_pantheon_records']==1
        if case=='collision-c':assert extra['after']['state']=='WITHDRAWN' and not extra['after']['accepted']
        else:assert extra['after']['accepted']==1 and extra['after']['receipt']==extra['seal']
    cpu=read(P/'admission-a.json')
    assert len(cpu['models'])==2 and not cpu['attempts'] and cpu['decision']=='BLOCKED' and not cpu['active']
    assert all(x['template_equal'] and all(x['tokens_match'].values()) and x['base_template_diff'].startswith('BLOCKED') for x in cpu['models'].values())
    assert read(P/'controller-c.json')['calls'][0]['jobs']==0
    assert read(P/'route-counts.json')['counts']==dict(found=56,size_matches=56,earlier_available=27,earlier_match=27,last_session_match=56)
    assert read(P/'run-01.json')['trial']['checks']['measured']==dict(attempts=2,copied=0,distinct_input_bytes=128,distinct_inputs=1,input_bytes=256,retries=1)
    assert read(P/'run-01.json')['historical_recovery_copy_bytes']==dict(before=None,after=None)
    imp=read(L/'packets/W33-IMPORT/a1/after-a-W26-QUARANTINE-security.log')
    assert imp['details']['signed_negatives']==24 and len(imp['details']['import_denials'])==14 and not imp['imports']
    deb=read(P/'bootstrap-security.json')
    assert [len(deb[k]) for k in ('changes','packages','sources','extra','checks')]==[11,144,95,31,10]
    assert not read(P/'notices/scope.json')['plans']['standard']['missing']
    grype=read(P/'scan-a.json')['summary']['plans']
    assert grype['standard']['matches']==266 and grype['standard']['severities']['High']==70
    assert grype['minimal']['matches']==169 and not any(v['fixable'] for v in grype.values())
    assert len(read(P/'scan-compare.json')['standard']['removed'])==117
    fed=read(P/'fedora.json')
    assert fed['prestage_excess']==1256394752 and fed['cap_deficit_with_staging']==5349114944
    assert not fed['diagnostic_only']['authorized']
    subjects=read(P/'subjects-b.json')
    assert sum(v['relation'].startswith('MATCH') for v in subjects['subjects'].values())==2
    assert sum(v['changed'] for v in subjects['default_windows_archive'].values())==111
    for name,meta in subjects['inputs'].items():
        f=R/name
        assert f.stat().st_size==meta['size'] and sha(f)==meta['sha256']
    scope=read(P/'scope-v3.json')
    table=list(csv.DictReader(io.StringIO((P/'software-v2.csv').read_text(encoding='utf8'))))
    assert sha(P/'software-v2.csv')==scope['software']['sha256']
    assert len(table)==len({(r['canonical'],r['platform']) for r in table})==255
    assert len(scope['appendixA_components']['by_line'])==20
    release=read(T/'release-readiness-session15.json')
    assert release['prior']==sha(T/'release-readiness-session14.json')
    assert collections.Counter(x['release']['status'] for x in release['gates'])=={'BLOCKED':10,'UNRUN':10}
    cells=[c for row in release['appendix_C'] for c in row['candidates'].values()]
    assert len(cells)==51 and collections.Counter(c['status'] for c in cells if c.get('applicable',True))=={'BLOCKED':12,'UNRUN':32}
    return dict(history=previous,checks=counts,recovered=chain[-1]['job'],interrupted=sup['workflow_id'],release=release['counts'],cells=release['applicable_counts'])
