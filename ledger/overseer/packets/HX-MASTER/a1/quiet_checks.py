"""Rerun task checks from the exact revision. Aliases share a single log, never counted as additional runs."""
import subprocess as sp,os,concurrent.futures as cf,hashlib,json,sys,time,datetime
from pathlib import Path
A=Path(__file__).resolve().parent
R=A.parents[4]; L=A.parents[2]
N=L/'packets/W28-NOTES/a1'
tag,rev,nonce,previous,*groups=sys.argv[1:]
assert tag in ('before','after','legacy')
def guard():
    assert Path.cwd()==R==Path('D:/hive-work/hx-resume-20261213/integration')
    assert not any(os.path.lexists(d/'STOP') for d in (A,N,L,R))
def git(*args):
    guard()
    return sp.check_output(['git','--no-optional-locks',*args],text=True).strip()
def digest(b):return hashlib.sha256(b).hexdigest()
def verify():
    assert git('branch','--show-current')==branch and git('rev-parse','HEAD')==rev and not git('status','--porcelain','--','scaffold')
    assert sys.flags.isolated and not sys.flags.optimize and sys.dont_write_bytecode
    assert digest(Path(sys.executable).read_bytes())==json.loads((A/'integrity.json').read_bytes())['interpreter']
branch='hive/W28-NOTES-a1' if tag=='before' else 'hx/next03-20261213'
def run(group):
    verify()
    path=N/(tag+'-'+nonce+'-'+group+'.log')
    assert not path.exists()
    cmd=[sys.executable,'-IB','scaffold/workspace/'+('test_genie.py' if tag=='legacy' else 'test_genie_notes.py'),group]
    utc=datetime.datetime.now(datetime.timezone.utc).isoformat()
    start=time.monotonic()
    guard()
    try:
        p=sp.run(cmd,cwd=R,stdout=sp.PIPE,stderr=sp.STDOUT,stdin=sp.DEVNULL,timeout=450)
        raw=p.stdout;code=p.returncode
    except sp.TimeoutExpired as e:raw=e.stdout or b'';code=124
    secs=round(time.monotonic()-start,3)
    guard()
    with path.open('xb') as f:f.write(raw)
    print(group,code,secs,flush=True)
    return dict(command=cmd,revision=rev,branch=branch,utc=utc,log=path.name,exit=code,seconds=secs,sha256=digest(raw))
assert set(groups) <= {'test','contract','security'} and nonce.isalnum()
rows={} if previous=='-' else json.loads((N/(previous+'-checks.json')).read_bytes())
for group in groups:
    rows[group]=run(group)
if 'test' in rows:rows.update(fallback=rows['test'])
if 'contract' in rows:rows.update(no_duplicate_effects=rows['contract'],no_duplicate_receipts=rows['contract'])
verify()
for row in rows.values():
    assert row['revision']==rev and row['branch']==branch and digest((N/row['log']).read_bytes())==row['sha256']
with (N/(tag+'-'+nonce+'-checks.json')).open('x',encoding='utf8',newline='\n') as f:print(json.dumps(rows,indent=2),file=f)
sys.exit(any(row['exit'] for row in rows.values()))
