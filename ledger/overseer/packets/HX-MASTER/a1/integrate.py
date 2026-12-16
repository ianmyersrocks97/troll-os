"""Invoke the existing queue helper on verified evidence, never alter queue fields directly."""
from pathlib import Path
import json,os,sys,hashlib,subprocess,datetime
P=Path(__file__).resolve().parent; R=P.parents[4]; L=P.parents[2]; N=L/'packets/W28-NOTES/a1'
ID='W28-NOTES'; branch='hx/next03-20261213'; task='hive/W28-NOTES-a1'
base='df7fde70fec0f20d3184ba357fdc079f805b742c'
built='3caa9091ed207cf71159592379d4ba93cc625a4c'
def read(f):return json.loads(f.read_bytes())
def sha(f):return hashlib.sha256(f.read_bytes()).hexdigest()
def rel(f):return f.relative_to(R).as_posix()
def new(f,x):
    guard()
    with f.open('x',encoding='utf8',newline='\n') as out:print(json.dumps(x,indent=2),file=out)
def git(*args):
    assert Path.cwd()==R==Path('D:/hive-work/hx-resume-20261213/integration')
    assert not any(os.path.lexists(d/'STOP') for d in [P,R,L,N])
    return subprocess.check_output(['git','--no-optional-locks',*args])
def guard():
    assert git('rev-parse','--show-toplevel').decode().strip()==R.as_posix()
    assert git('branch','--show-current').decode().strip()==branch
    assert git('rev-parse',task).decode().strip()==built
    assert not git('status','--porcelain','--','scaffold','reports')
    assert sha(Path(sys.executable))==read(P/'integrity.json')['interpreter'] and sys.flags.isolated and sys.dont_write_bytecode and not sys.flags.optimize
def ledger(*args,meta=None):
    guard()
    cmd=[sys.executable,'-IB','tools/overseer/queue.py',*map(str,args)]
    if meta:cmd.extend(['--meta',json.dumps(meta)])
    ret=subprocess.check_output(cmd)
    print(*args,ret.decode().strip()[:175],flush=True)
    return ret
def state():return next(r['state'] for r in read(L/'QUEUE.json')['tasks'] if r['id']==ID)
def checks(name,rev):
    d=read(N/(name+'-checks.json'))
    assert set(d)=={'test','contract','security','fallback','no_duplicate_effects','no_duplicate_receipts'}
    assert all(r['revision']==rev and r['exit']==0 and sha(N/r['log'])==r['sha256'] for r in d.values())
    return d
guard()
head=git('rev-parse','HEAD').decode().strip()
before=checks('before-quiet',built)
assert git('diff','--binary',base,built,'--')==(N/'change.diff').read_bytes()
review=(N/'review.md').read_text(encoding='utf8').splitlines()
assert review[0]=='ACCEPT' and 'family=claude' in review[1] and built in review[1]
assert len(read(N/('mutations-'+built[:8]+'.json'))['refused'])==17
first=read(P/'journey-first/proof.json')
assert first['revision']==built and len(first['results'])==5 and sum(i['accepted'] for i in first['results'])==5
if sys.argv[1]=='accept':
    assert head==base
    assert json.loads(ledger('protect'))['matched']
    if state()=='DISPATCHED':ledger('set',ID,'BUILT','--evidence',rel(N/'change.diff'),meta=dict(built_commit=built))
    if state()=='BUILT':ledger('set',ID,'VERIFIED','--evidence',rel(N/'before-quiet-checks.json'),'--evidence',rel(P/'journey-first/proof.json'))
    if state()=='VERIFIED':ledger('set',ID,'REVIEWED','--evidence',rel(N/'review.md'),meta=dict(reviewer_family='claude'))
    assert state()=='REVIEWED'
    guard()
    subprocess.run(['git','-c','user.name=Hive AI Overseer','-c','user.email=overseer@hive-ai.local','merge','--no-ff',task,'-m','Integrate reviewed Windows fixture comparisons and derived checklists'],check=True)
    assert git('show','-s','--format=%P','HEAD').decode().split()==[base,built]
    print(git('rev-parse','HEAD').decode())
elif sys.argv[1]=='close':
    assert git('show','-s','--format=%P',head).decode().split()==[base,built]
    after=checks(sys.argv[2],head)
    legacy=checks(sys.argv[3],head)
    assert all(before[key]['command']==after[key]['command'] for key in before)
    repeat=read(P/'journey-reopen/proof.json')
    assert repeat['revision']==head
    for k,v in zip(first['results'],repeat['results'],strict=True):
        assert {a:b for a,b in k.items() if a!='render'}=={a:b for a,b in v.items() if a!='render'}
        assert k['render']['sha256']==v['render']['sha256']
    counts=read(P/sys.argv[4])['counts']
    assert counts['expected']==counts['pass_count']==146 and counts['references']==159
    if state()=='REVIEWED':
        prot=json.loads(ledger('protect'))
        assert prot['matched'] and prot['continuation_head']==head
        if not (N/'protected.json').exists():new(N/'protected.json',prot)
        criteria=read(N/'criteria.json')['criteria']
        logs={k:after[g]['log'] for k,g in zip(criteria,['security','test','contract'],strict=True)}
        data=dict(utc=datetime.datetime.now(datetime.timezone.utc).isoformat(),id=ID,commit=head,built_commit=built,before=before,after=after,legacy=legacy,evidence=logs,hashes={k:sha(N/f) for k,f in logs.items()},scope='Three distinct invocations per phase, with fallback and duplicate controls asserted by test and contract. Legacy runs separate. Persistent synthetic jobs reopened after merge. No inference or G1 claim.',regression=rel(P/sys.argv[4]),reopen=rel(P/'journey-reopen/proof.json'))
        if not (N/'integration.json').exists():new(N/'integration.json',data)
        ledger('set',ID,'INTEGRATED','--evidence',rel(N/'integration.json'))
    assert state() in ('INTEGRATED','DONE')
    ledger('gatecheck',ID)
    if state()=='INTEGRATED':ledger('set',ID,'DONE')
    ledger('unblock')
    ledger('mode','BLOCKED','--blocker','Original dependencies remain. Windows fixtures verified. G1 still needs authorized local inference, isolation and remaining faults.')
    ledger('summary')
else:raise ValueError()
