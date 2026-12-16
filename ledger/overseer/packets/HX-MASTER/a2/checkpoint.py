"""Session 15 rolling foreground checkpoint. Never dispatch from stored text."""
from pathlib import Path
import datetime, json, os, sys, subprocess, hashlib
P = Path(__file__).resolve().parent
R = P.parents[4]
L = R/'ledger/overseer'
BASE = '843be9c186acb09d43c0beb5d378432f68ecde80'
def git(*args):
    return subprocess.check_output(['git','--no-optional-locks',*args],text=True).strip()
def guard():
    assert sys.flags.isolated and not sys.flags.optimize and sys.dont_write_bytecode
    assert R == Path.cwd() == Path('D:/hive-work/hx-resume-20261213/integration') == Path(git('rev-parse','--show-toplevel'))
    assert git('merge-base',BASE,'HEAD') == BASE and L.resolve()==L
    assert not any(os.path.lexists(d/'STOP') for d in [R,L,P,P.parent/'a1',R/'profile',R/'profile/state'])
def sha(path):
    with path.open('rb') as f: return hashlib.file_digest(f,'sha256').hexdigest()
def read(path): return json.loads(path.read_bytes())
def publish(dest, obj, *, replace=False):
    guard()
    assert dest.resolve()==dest and dest.is_relative_to(R)
    tmp=dest.with_name(dest.name+'.'+os.urandom(6).hex()+'.tmp')
    with tmp.open('x',encoding='utf-8',newline='\n') as f:
        json.dump(obj,f,ensure_ascii=True,indent=2)
        f.write('\n')
        f.flush()
        os.fsync(f.fileno())
    guard()
    (os.replace if replace else os.rename)(tmp,dest)
def advance(task, status, effect, check, evidence, next_cmd, expected, failure=None, retry=None, workflow=None, allowed=None, deps=None, usage=None):
    guard()
    cp=P/'checkpoint.json'
    last=read(cp) if cp.exists() else {}
    seq=last.get('sequence',0)+1
    files=[Path(x) for x in evidence]
    doc=dict(campaign='HX-MASTER',sequence=seq,utc=datetime.datetime.now(datetime.timezone.utc).isoformat(),
        HEAD=git('rev-parse','HEAD'),branch=git('branch','--show-current'),worktree=str(R),task=task,
        dependencies=deps or ['W28-NOTES','W07','W31','G1'],status=status,workflow_id=workflow,
        last_confirmed_effect=effect,acceptance_check=check,tests_and_evidence={str(f.relative_to(R) if f.is_absolute() else f):sha(f) for f in files},
        failure_fingerprint=failure,retry_condition=retry,allowed_paths=allowed or [P.relative_to(R).as_posix(),'runtime/hx15-*'],
        next_command=next_cmd,expected=expected,queue_sha256=sha(L/'QUEUE.json'),usage=usage,
        previous_sha256=sha(cp) if last else None)
    publish(P/('step-%03d.json'%seq),doc)
    publish(cp,doc,replace=True)
    print(seq,task,status)
if __name__=='__main__':
    guard()
    cp=read(P/'checkpoint.json')
    print('head-current',cp['HEAD']==git('rev-parse','HEAD'),'queue-current',cp['queue_sha256']==sha(L/'QUEUE.json'))
    for i in range(cp['sequence'],0,-1):
        f=P/('step-%03d.json'%i)
        assert read(f)==cp
        if i>1:
            prev=P/('step-%03d.json'%(i-1))
            assert cp['previous_sha256']==sha(prev)
            cp=read(prev)
    print('checkpoint chain verified')
