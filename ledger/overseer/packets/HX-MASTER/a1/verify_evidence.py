"""Compute aggregate claims from evidence. Fail closed on omitted, changed or duplicate rows."""
import json,os,subprocess,hashlib,datetime,sys,base64,collections,statistics,re
from pathlib import Path
P=Path(__file__).resolve().parent; R=P.parents[4]; L=P.parents[2]; N=L/'packets/W28-NOTES/a1'; T=R/'receipts'
def sha(raw):return hashlib.sha256(raw).hexdigest()
def read(path):return json.loads(path.read_bytes())
def rel(path):return path.relative_to(R).as_posix()
def now():return datetime.datetime.now(datetime.timezone.utc).isoformat()
def guard():
    assert R==Path.cwd()==Path('D:/hive-work/hx-resume-20261213/integration') and not any(os.path.lexists(x/'STOP') for x in (R,L,P,N))
def git(*a):
    guard()
    return subprocess.check_output(['git','--no-optional-locks',*a])
def info(path):
    assert path.is_file() and path==path.resolve() and path.is_relative_to(R)
    return dict(path=rel(path),bytes=path.stat().st_size,sha256=sha(path.read_bytes()))
def put(path,data):
    guard()
    with path.open('x',encoding='utf8',newline='\n') as f:print(json.dumps(data,indent=2,ensure_ascii=False),file=f)
def claims():
    guard()
    start=read(P/'start.json'); q=read(P/'queue-in.json')
    assert len(start['provisional'])==18 and len(q['targets'])==24
    for target in q['targets'].values():assert info(R/target['receipt'])['sha256']==target['sha256']
    assert q['original']==q['current_original']==dict(DONE=105,BLOCKED_HARD=12,BLOCKED_OWNER=12)
    assert len(q['added'])==7 and q['full']['DONE']==112 and len(q['open'])==24
    hist=json.loads(git('show',q['original_rev']+':ledger/overseer/QUEUE.json'))
    orig_ids={row['id'] for row in hist['tasks']}
    assert len(orig_ids)==129
    c=read(T/'release-readiness-session14.json')
    assert collections.Counter(r['release']['status'] for r in c['gates'])==dict(UNRUN=10,BLOCKED=10)
    assert len(c['appendix_C'])==17
    cells=[cell for row in c['appendix_C'] for cell in row['candidates'].values()]
    assert len(cells)==51 and all((R/cell['evidence']).is_file() for cell in cells)
    valid=collections.Counter(cell['status'] for cell in cells if cell.get('applicable',True))
    assert valid==dict(BLOCKED=12,UNRUN=32)
    rev=read(P/'postflight.json')['head']
    assert git('show','-s','--format=%P',rev).decode().split()==['df7fde70fec0f20d3184ba357fdc079f805b742c','3caa9091ed207cf71159592379d4ba93cc625a4c']
    for row in read(P/'postflight.json')['logs']:assert row['exit']==0
    baseline=read(P/'baseline-complete.json')
    assert baseline['counts']['pass_count']==146 and baseline['counts']['references']==159
    for group in baseline['runs']:
        assert not group[-1]['exit']
        for rec in group:
            path,line=rec['pointer'].split('#L')
            x=json.loads((P/path).read_bytes().splitlines()[int(line)-1])
            assert rec['sha256']==x['sha256']==sha(base64.b64decode(x['log'])) and rec['exit']==x['exit']
    first,reopen=[read(P/('journey-'+n)/'proof.json') for n in ['first','reopen']]
    assert reopen['revision']==rev
    jobs=first['results']; caps=jobs[0]['capabilities']
    assert [x['id'] for x in caps]==['hive:cap:C07','HIVE-049','HIVE-023']
    assert collections.Counter(x['recipe'] for x in jobs)==dict(compare=3,checklist=2)
    traces=[]
    for d in [first,reopen]:
        assert d['commands']==info(R/d['commands']['path'])
        records=[json.loads(line) for line in (R/d['commands']['path']).read_bytes().splitlines()]
        assert len(records)==25
        for r in records:
            assert r['exit']==0 and r['revision']==d['revision']
            for k in ['stdout','stderr']:assert info(R/r[k]['path'])==r[k]
        timings=[r['seconds'] for r in records if r['command'][0]==sys.executable and r['command'][4]!='help']
        assert len(timings)==19
        traces.append(dict(log=d['commands'],count=len(records),cli_seconds=timings,median_seconds=statistics.median(timings),max_seconds=max(timings),scope='Heterogeneous Windows CLI calls excluding help and PDF render. No speed comparison.'))
    for x,y in zip(jobs,reopen['results'],strict=True):
        assert x['capabilities']==caps and x['model_calls']==0 and x['accepted']==1
        assert x['members']==y['members'] and x['job']==y['job'] and x['render']['sha256']==y['render']['sha256']
        for m in x['members'].values():assert info(R/m['path'])==m
    assert len({x['job'] for x in jobs})==len({x['correlation'] for x in jobs})==5
    assert sum(x['citations'] for x in jobs)==18
    atlas=next(j for j in jobs if j['pair']=='atlas')
    assert [s['chunks'] for s in atlas['input_windows']]==[17,17] and max(s['largest_chunk'] for s in atlas['input_windows'])==1505
    assert atlas['input_windows'][0]['bytes']==22437 and 1505<=1536
    for f in [N/'mutations-3caa9091.json',N/'mutations-36eb1d9b.json']:assert len(read(f)['refused'])==17
    assert read(P/'faults/result.json')['developer_checks']==17
    def loadcase(name):return read(P/name)
    qc=loadcase('quarantine/evidence.json')
    assert qc['original_W26']['security']['details']['signed_negatives']==24
    assert sum(r['result']=='denied' and r['staged_import_bytes']==0 for r in qc['controls'].values())==14
    trial=loadcase('recovery/run-01.json')['trial']
    assert trial['checks']['measured']==dict(attempts=2,copied=0,distinct_input_bytes=128,distinct_inputs=1,input_bytes=256,retries=1)
    assert trial['checks']['missing_copy_counter'] is None and trial['positive_copy_control']['copied']==136
    assert [len(k['frames']) for k in trial['connections']]==[12,14]
    kit=loadcase('custodian-package.json')
    assert kit['exit']==0 and sha((T/'W25-custodian-s14.zip').read_bytes())==kit['sha256']
    score=kit['result']['metrics']
    assert kit['result']['rehearsal'] and not kit['result']['admission'] and (kit['result']['case_count'],score['baseline']['exact'],score['selected']['exact'],score['wins'],score['regressions'])==(10,4,10,6,0)
    media=loadcase('w21.json')['result']['targets']
    prior=read(L/'packets/W28/a1/w21-hashes.json')['targets']
    assert len(media)==len(prior)==56 and all(x['found'] and x['size_equal'] for x in media)
    assert {x['path']:x['sha256'] for x in media}=={x['path']:x['sha256'] for x in prior}
    assert collections.Counter(x['hash_equal'] for x in media)=={True:27,None:29}
    intake=loadcase('intake/index.json')
    for name,dig in intake['sha256'].items():assert sha((P/'intake'/name).read_bytes())==dig,name
    A=loadcase('intake/appendix-a.json')['rows']; B=loadcase('intake/appendix-b.json')['rows']
    assert len({x['id'] for x in A})==len(A)==20 and {x['admission'] for x in A}=={'WITHHELD'}
    assert len({(x['id'],x['environment']) for x in B})==len(B)==114 and len({x['id'] for x in B})==38 and {x['status'] for x in B}=={'unknown'}
    assert intake['targets']==18 and intake['prior_rows']==11
    manifest=loadcase('builder-manifest.json')
    for row in manifest['inputs']:assert info(R/row['path'])==row
    for base,row in manifest['bases'].items():
        for ref in row['context']+[row['sbom']]:assert info(R/ref['path'])==ref
        assert len(read(R/row['sbom']['path'])['components'])==row['staged_files']+row['references']
    res=loadcase('images/host-20261216T030206Z.json')['resources']
    assert res['total_before_staging']-res['cap']==res['excess']==1256394752
    assert len(manifest['pool']['bootstrap_outside_pool'])==35
    assert len(loadcase('images/inputs-20261216T025406Z.json')['debian']['conflicting_versions'])==11
    return dict(revision=rev,original=sorted(orig_ids),applicable_image_cells=valid,started=start['utc'],launch=traces,capabilities=caps,jobs=jobs,fixture_score=score,recovery=trial['checks'],intake=dict(previous_targets=24,appendix_A=len(A),appendix_B=len(B),metadata_only=intake['targets'],prior_crosslinks=intake['prior_rows']))
if __name__=='__main__':
    print('Evidence assertions passed at',claims()['revision'])
