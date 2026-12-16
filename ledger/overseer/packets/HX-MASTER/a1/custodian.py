"""W31 private score protocol. Rehearsal uses only W25's already public development examples.
Production scoring belongs in the custodian's detached, offline copy. No case export.
"""
from pathlib import Path
import hashlib,json,sys,os,types,stat,hmac,re
P=Path(__file__).resolve().parent
R=P.parents[4]
RULE='correction'
IMPL='2c4fc9ddf5aa52eee8ea50c48259aba7866ddeac123b7740223a804d9305d94f'
POLICY='c105c7f47a8ffc8002e009be3ac72753290008eadcfee1b68b86eb99ef87ce6a'
def sha(b):return hashlib.sha256(b).hexdigest()
def require(v):
    if not v:raise ValueError('invalid')
def unique(pairs):
    obj=dict(pairs)
    require(len(obj)==len(pairs))
    return obj
def check():
    require(Path.cwd()==R and sys.flags.isolated and sys.dont_write_bytecode and not sys.flags.optimize)
    require(not any(os.path.lexists(d/'STOP') for d in (P,R,P.parents[2])))
def main():
    check()
    rehearsal=sys.argv[1:]==['--rehearse']
    if not rehearsal:
        require(len(sys.argv)==3 and sys.argv[1]=='--sealed' and re.fullmatch('[a-f0-9]{64}',sys.argv[2]))
        # Refuse builder paths and streamed data on the local build host before reading a byte.
        require(not Path('/mnt/d/hive-work').exists() and not R.as_posix().startswith('/mnt/'))
        require(R.as_posix().startswith('/srv/hive-verify/'))
        desc=os.fstat(0)
        require(stat.S_ISFIFO(desc.st_mode))
    check()
    impl=R/'scaffold/durable/extraction_shadow.py'
    source=impl.read_bytes()
    require(sha(source)==IMPL and sha((P.parents[1]/'W28/a1/evaluation-freeze.json').read_bytes())==POLICY)
    shadow=types.ModuleType('shadow')
    shadow.__file__=str(impl)
    exec(compile(source,str(impl),'exec'),vars(shadow))
    key=os.urandom(32)
    stop=shadow._Stop(None)
    shadow._preflight(key,stop)
    public=shadow._batch(False)
    open_pairs=shadow._batch(True,public)
    if rehearsal:
        batch=open_pairs
        frozen=sha(shadow._encode(batch))
    else:
        raw=sys.stdin.buffer.read((8<<20)+1)
        frozen=sha(raw)
        require(len(raw)<=8<<20 and hmac.compare_digest(sys.argv[2],frozen))
        records=json.loads(raw.decode('utf8'),object_pairs_hook=unique)
        require(type(records) is list and 20<=len(records)<=1000)
        ids={j['work_id'] for j,t in public+open_pairs}
        docs={j['document'] for j,t in public+open_pairs}
        norm,_=shadow._verifier._load()
        batch=[]
        for r in records:
            check()
            require(type(r) is dict and set(r)=={'id','document','sha256','target'})
            i,d=r['id'],r['document']
            shadow._verifier._text(i,128)
            shadow._verifier._text(d,2048)
            require(i not in ids and d not in docs and sha(d.encode())==r['sha256'])
            shadow._verifier._validate_target(d,r['target'],norm)
            batch.append((dict(work_id=i,route='HIVE-429',version='1',document=d),r['target']))
            ids.add(i);docs.add(d)
    stop.check()
    rows=[]
    for ident,job,target,doc in shadow._schedule(batch,RULE):
        check()
        row=shadow._observe(ident,job,target,doc,key,stop)
        rows.append(row)
    require(len(rows)==2*len(batch))
    summary=shadow._summary(rows,RULE,True)
    metrics={arm:{k:counts[k] for k in ('calls','exact','wrong','unavailable')} for arm,counts in summary['costs'].items()}
    for k in ('wins','regressions','tied','unknown'):metrics[k]=len(summary[k])
    metrics['exact_delta']=metrics['wins']-metrics['regressions']
    require(sum(metrics[k] for k in ('wins','regressions','tied','unknown'))==len(batch))
    for arm in ('baseline','selected'):
        require(metrics[arm]['calls']==sum(metrics[arm][k] for k in ('exact','wrong','unavailable'))==len(batch))
    if rehearsal:require(len(batch)==10 and metrics['selected']['exact']==10)
    obj=dict(schema='hexgenie.w25.private-score.v1',rehearsal=rehearsal,admission=False,case_count=len(batch),metrics=metrics,hashes=dict(corpus=frozen,policy=POLICY,implementation=IMPL,runner=sha(Path(__file__).read_bytes()),rule=sha(RULE.encode())))
    obj['result_sha256']=sha(shadow._encode(obj))
    check()
    print(shadow._encode(obj).decode())
if __name__=='__main__':
    try:main()
    except Exception:
        print('{"status":"BLOCKED","admission":false}',file=sys.stderr)
        raise SystemExit(2)
