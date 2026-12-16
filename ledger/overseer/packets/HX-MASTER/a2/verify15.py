"""Read-only recovery check. Reconcile file identities and history before any dispatch."""
from pathlib import Path
import sys,re
sys.path.insert(0,str(Path(__file__).resolve().parent))
from foundation_final import *
from additional15 import closures,output_check
from audit_final15 import audit
C=P/'receipt-chain.json'
B=T/'MASTER-session15.json'
A=T/'MASTER-session15.md'
LOG=L/'RUNLOG.jsonl'
CPU=P/'admission-a.json'
CP=P/'checkpoint.json'
START='a0bb06177bf69a29cb679113a8893e3d94af04f0'
def resume_command():
    return "& 'D:/Plans/hexGenieOS/runtime/python-no-build-s0-02-fix/Scripts/python.exe' -IB ledger/overseer/packets/HX-MASTER/a2/verify15.py"
def check_path(p):
    assert p.is_relative_to(R) and p.resolve()==p and p.is_file() and p.stat().st_nlink==1 and '..' not in p.parts
    return p
def rel(p):return p.relative_to(R).as_posix()
def linkcheck(p,exceptions=()):
    for dest in re.findall(r'\]\(([^)]+)\)',p.read_text(encoding='utf8')):
        f=(p.parent/dest).resolve()
        assert f.is_relative_to(R) and (f in exceptions or f.is_file()),dest
def steps():
    cp=read(CP)
    assert cp['HEAD']==REV==START and cp['branch']==BR and Path(cp['worktree'])==R
    assert cp['queue_sha256']==sha(L/'QUEUE.json') and cp['campaign']=='HX-MASTER'
    last=None
    for i in range(1,cp['sequence']+1):
        f=check_path(P/('step-%03d.json'%i))
        r=read(f)
        assert r['sequence']==i and r['previous_sha256']==last
        last=sha(f)
    assert last==sha(CP)
    for name,wanted in cp['tests_and_evidence'].items():
        assert sha(check_path(R/name))==wanted
    return cp
def verify():
    safe()
    assert REV==START and Path(sys.executable)==PY
    cp=steps()
    assert cp['status']=='BLOCKED' and cp['next_command']==resume_command()
    chain=read(C)
    status=read(B)
    assert status['status']==status['release']['status']=='BLOCKED' and status['tested_head']==chain['head']==REV
    assert status['production_base'] is None and status['release_url'] is None
    assert status['prior']==info(T/'MASTER-session14.json')
    assert status['chain14']==history()
    assert read(L/'summary.json')==status['queue']['after']
    assert status['queue']['after']['mode']=='BLOCKED'
    assert (L/'HANDOFF.md.session14').read_bytes()==subprocess.check_output(['git','--no-optional-locks','show',BASE+':ledger/overseer/HANDOFF.md'])
    linkcheck(A)
    linkcheck(L/'HANDOFF.md')
    linkcheck(P/'owner-inputs.md')
    raw=LOG.read_bytes()
    pos=chain['runlog_prefix_bytes']
    assert chain['runlog_prefix_sha256']==digest(raw[:pos])==status['runlog_prefix_sha256']
    root=digest(raw[:pos])
    seen=set()
    for e in chain['receipts']:
        path=e['path']
        assert path not in seen
        f=check_path(R/path)
        assert info(f)=={k:e[k] for k in ('path','bytes','sha256')}
        root=digest((root+'\0'+path+'\0'+e['sha256']).encode())
        assert e['chain']==root
        seen.add(path)
    assert root==chain['terminal'] and rel(B) in seen and rel(A) in seen and rel(P/'verify15.py') in seen
    assert rel(C) not in seen and rel(CP) not in seen
    for line,kind in zip(raw[pos:].splitlines(keepends=True)[:2],('session15','exit'),strict=True):
        event=json.loads(line)
        assert event['event']==kind and event['previous_sha256']==digest(raw[:pos])
        if kind=='session15':
            assert event['receipt']==info(B) and event['chain']==info(C)
        else:assert event['status']=='BLOCKED' and event['done']==120 and event['blocked']==24
        pos+=len(line)
    assert pos==len(raw),'Further events require reconciliation'
    seen.update([rel(C),rel(CP),rel(P/('step-%03d.json'%cp['sequence']))])
    pending=git('diff','--name-only',REV,'HEAD').splitlines()
    assert set(pending)<=seen
    assert all(x.startswith(('ledger/overseer/','receipts/')) for x in pending)
    if git('rev-parse','HEAD')!=REV:
        assert not git('status','--porcelain'),'Review pending checkout edits before resuming'
        assert git('rev-parse','HEAD^1')==REV and rel(C) in pending
        index={line.split('\t',1)[1]:line.split()[1] for line in git('ls-files','-s').splitlines() if '\t' in line}
        for path in seen:
            b=(R/path).read_bytes()
            assert index[path]==hashlib.sha1(b'blob '+str(len(b)).encode()+b'\0'+b).hexdigest(),path
    final=read(P/'final-checks.json')
    assert json.loads(json.dumps(audit()))==final
    assert closures()==read(P/'closure-checks.json')
    assert output_check()==read(P/'exposure-check.json')
    assert status['integrations']==read(P/'dependencies-final.json')['added']
    assert status['review']==info(P/'final-review.md') and status['protection']==info(P/'protection-final.json')
    print('Verified Session 14 and 15',len(seen),'files including checkpoint. Tested',REV,'current',git('rev-parse','HEAD'))
    print('BLOCKED | 120/144 development | 24 held | 146 baseline and 18 supplemental runs passed | G1 blocked | release withheld')
    print('Check STOP, processes, active leases and newly approved local CPU assets before dispatch. No task launched.')
    return seen
if __name__=='__main__':verify()
