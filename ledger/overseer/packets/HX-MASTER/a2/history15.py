"""Verify the Session 14 receipt chain, including all rolling ledger values at its commit."""
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent))
from checkpoint import *
def digest(raw):return hashlib.sha256(raw).hexdigest()
def info(p):
    assert p.resolve()==p and p.is_file() and p.is_relative_to(R)
    return dict(path=p.relative_to(R).as_posix(),bytes=p.stat().st_size,sha256=sha(p))
def history():
    guard()
    f=P.parent/'a1/receipt-chain.json'
    data=read(f)
    log=(L/'RUNLOG.jsonl').read_bytes()
    end=data['runlog_prefix_bytes']
    root=digest(log[:end])
    assert root==data['runlog_prefix_sha256']
    rolling={p.relative_to(R).as_posix() for p in (L/x for x in ['OWNER_QUEUE.md','QUEUE.json','summary.json','HANDOFF.md','blocked-chains.json'])}
    assert len(data['receipts'])==313
    for e in data['receipts']:
        path=e['path']
        assert (R/path).resolve()==R/path and (R/path).is_relative_to(R) and '..' not in Path(path).parts
        if path in rolling:
            b=subprocess.check_output(['git','--no-optional-locks','show',BASE+':'+path])
            assert digest(b)==e['sha256'] and len(b)==e['bytes']
        else:
            assert info(R/path)=={k:e[k] for k in ('path','bytes','sha256')}
        root=digest((root+'\0'+path+'\0'+e['sha256']).encode())
        assert root==e['chain']
    for line,kind in zip(log[end:].splitlines(keepends=True)[:2],('session14','exit'),strict=True):
        event=json.loads(line)
        assert event['event']==kind and event['previous_sha256']==digest(log[:end])
        if kind=='session14':assert event['chain']==info(f) and event['receipt']==info(R/'receipts/MASTER-session14.json')
        else:assert event['status']=='BLOCKED'
        end+=len(line)
    return dict(snapshot=BASE,entries=len(data['receipts']),terminal=root,record=info(f),
                runlog_end=end,runlog_sha256=digest(log[:end]),rolling_paths_at_snapshot=sorted(rolling))
if __name__=='__main__':
    print(history())
