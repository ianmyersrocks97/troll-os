"""Recompute session evidence, seal immutable records, and verify the digest-linked ledger prefix."""
from pathlib import Path
import sys,datetime,json,os,hashlib,re,collections,base64,subprocess
P=Path(__file__).resolve().parent
sys.path.insert(0,str(P))
from verify_evidence import claims,guard,sha,now,read,git,put,info,rel,R,L,N,T
guard()
c=claims()
assert git('branch','--show-current').strip()==b'hx/next03-20261213'
rev=c['revision']
Q=L/'QUEUE.json'; S=L/'summary.json'; log=L/'RUNLOG.jsonl'
A=T/'MASTER-session14.md'; B=T/'MASTER-session14.json'; C=P/'receipt-chain.json'
def freeze(rows):
    return {x['id']:x['state'] for x in rows}
def chain(rows,root):
    result=[]
    for row in rows:
        p=R/row['path']
        assert {k:row[k] for k in ('path','sha256','bytes')}==info(p),p
        root=sha((root+'\0'+row['path']+'\0'+row['sha256']).encode())
        result.append(dict(**info(p),chain=root))
    return result
def verify():
    product=read(B);record=read(C)
    assert A.is_file() and B.is_file() and record['head']==product['revision']==rev
    assert chain(record['receipts'],record['runlog_prefix_sha256'])==record['receipts']
    assert record['receipts'][-1]['path']==rel(B)
    raw=log.read_bytes()
    pos=record['runlog_prefix_bytes']
    assert sha(raw[:pos])==record['runlog_prefix_sha256']
    lines=raw[pos:].splitlines(keepends=True)
    for i in range(2):
        event=json.loads(lines[i])
        assert sha(raw[:pos])==event['previous_sha256']
        if i==0:
            assert event['receipt']==info(B) and event['chain']==info(C)
        else:assert event['event']=='exit' and event['status']=='BLOCKED'
        pos+=len(lines[i])
    print('Verified',len(record['receipts']),'entries. Chain',record['receipts'][-1]['chain'])
    print('Verified log through',pos,sha(raw[:pos]))
def audit_paths():
    folders=[P,N]+[P/name for name in ('fixtures','images','intake','structure','faults','recovery','quarantine','journey-first','journey-reopen')]
    skip={'host.json','precheck.json','receipt-chain.json','limits.json'}
    ext={'.json','.jsonl','.py','.png','.md','.log','.diff','.txt','.cs'}
    items=[x for d in folders for x in d.iterdir() if x not in (C,) and x.name not in skip and x.is_file() and (x.name=='.gitattributes' or x.suffix in ext)]
    items.extend([Q,S,L/'HANDOFF.md',L/'OWNER_QUEUE.md',L/'blocked-chains.json',T/'release-readiness-session14.json',T/'W25-custodian-s14.zip',A])
    assert len(set(items))==len(items) and all(x.resolve()==x and x.stat().st_nlink==1 and x.is_relative_to(R) for x in items)
    return sorted(items,key=rel)
def write():
    assert not B.exists() and not C.exists() and git('rev-parse','HEAD').decode().strip()==rev
    orig=set(c.pop('original')); state=freeze(read(Q)['tasks'])
    summary=read(S)
    assert summary['mode']=='BLOCKED' and summary['queue_sha256']==sha(Q.read_bytes())
    assert len(state)==137 and summary['done']==113 and summary['ready']==summary['running']==0
    assert {i for i in state if state[i]!='DONE'}=={x['id'] for x in read(P/'unblocks.json')['rows']}
    assert collections.Counter(state[i] for i in orig)==read(P/'queue-in.json')['original']
    assert len(state.keys()-orig)==8 and all(state[x]=='DONE' for x in state.keys()-orig)
    assert len(orig)==129
    before=read(P/'protected-in.json'); after=read(N/'protected.json')
    assert before['matched'] and after['matched'] and after['continuation_head']==rev
    for k in ['coverage','protected_paths','manifest_entries','baseline_sha256','supplement_sha256']:assert before[k]==after[k]
    assert (after['coverage'],after['protected_paths'],after['manifest_entries'])==(160,29,185)
    tier=read(N/'integration.json')
    assert tier['commit']==rev
    for name in ('after','before','legacy'):
        for row in tier[name].values():assert row['exit']==0 and row['sha256']==sha((N/row['log']).read_bytes())
    post=read(P/'post-summary.json')
    assert post['counts']==dict(expected=146,references=159,captured=146,pass_count=146,failed=0,unrun=0,excluded_interpreter_attempts=0)
    rows=[json.loads(line) for line in (P/'post.jsonl').read_bytes().splitlines()]
    assert len(rows)==146 and all(x['revision']==rev and x['exit']==0 and x['sha256']==sha(base64.b64decode(x['log'])) for x in rows)
    assert any(['W07-PREFLIGHT','contract'] in x['refs'] and b'PASS zero-budget permission-denied' in base64.b64decode(x['log']) for x in rows)
    reviewed=(N/'review.md').read_text(encoding='utf8')
    assert reviewed.startswith('ACCEPT\nfamily=claude ') and tier['built_commit'] in reviewed
    assert (P/'review-p0.md').read_text(encoding='utf8').startswith('ACCEPT\n')
    report=A.read_text(encoding='utf8')
    for m in re.findall(r'\]\(([^)]+)\)',report):
        f=(T/m).resolve()
        assert f.is_relative_to(R) and (f==B or f.is_file()),m
    for phrase in ['105/129','113/137','146 distinct','159 references','80 interpreter','five single acceptances','17 windows','1,505 bytes','14 additional denials','24 signed refusals','4/10','10/10','1,256,394,752','285 MiB','281 MiB']:assert phrase in report
    packet=audit_paths()
    prior=log.read_bytes()
    assert prior.endswith(b'\n')
    digest=hashlib.sha256(); position=0; found=None; delta=[]
    for line in prior.splitlines(keepends=True):
        if found is not None:delta.append(dict(previous_sha256=digest.hexdigest(),bytes=len(line),sha256=sha(line)))
        digest.update(line);position+=len(line)
        if digest.hexdigest()==read(P/'start.json')['prior_runlog']:found=position
    assert found and delta and position==len(prior)
    base=read(P/'start.json')
    proof=dict(schema='hexgenie.master.session14.v1',utc=now(),phase='P0 + partial P1, P3 input prep, P6 metadata, P7 probes, P8',status='BLOCKED',provisional=True,worktree=R.as_posix(),branch=base['branch'],base=base['base'],master=base['master_sha256'],release_url=None,production_base=None,previous_receipt=info(T/'W14-session13.json'),integration=info(N/'integration.json'),review=info(N/'review.md'),protection=dict(before=before,after=after),regression=dict(before=read(P/'baseline-complete.json')['counts'],after=post['counts'],commands=info(P/'post.jsonl')),queue=dict(original_before=read(P/'queue-in.json')['original'],original_after=collections.Counter(state[i] for i in orig),additional=sorted(state.keys()-orig),total=summary['total'],states=summary['states'],pending=read(P/'unblocks.json')['rows']),status_by_requirement=info(T/'release-readiness-session14.json'),analysis=info(A),tested=dict(launch=read(P/'start.json')['W14']['command'][:2]+['scaffold/workspace/genie.py','notes','help'],resume=[sys.executable,'-IB','scaffold/workspace/genie.py','notes','restart'],startup='manual only'),usage=dict(input_tokens='unknown',cached_reads='unknown',cached_writes='unknown',output_tokens='unknown',reasoning_tokens='unknown',tool_schema_tokens='unknown',tokens_per_result='unknown',model_calls_in_five_fixture_jobs=0,live_trials=0,paid_api_spend=0,peak_ram='unknown',peak_vram='unknown',dropped_frames='unknown',stop_latency='unknown',savings='unknown',fixture_attempts_per_persisted_job=1,fixture_retries=0,elapsed_s_from_protection=round((datetime.datetime.now(datetime.timezone.utc)-datetime.datetime.fromisoformat(before['utc'])).total_seconds(),2)),gates={k:dict(status=v,evidence=rel(A),reason=r) for k,v,r in [('G1','BLOCKED','Local inference, authorization and full controller faults'),('G2','BLOCKED','Requires G1'),('G3','BLOCKED','Requires G1, a common admitted payload and built candidates'),('G4','BLOCKED','Needs G3 for each installed base'),('G5','BLOCKED','Needs G2 and authorized desktop isolation')]},runlog_initial=base['prior_runlog'],runlog_prefix=sha(prior),**c)
    rows=[info(f) for f in packet]
    for f in packet:
        raw=f.read_bytes()
        if f.suffix not in ('.png','.zip'):
            assert not re.search(rb'-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----|ghp_[a-zA-Z0-9]{36}|sk-[a-zA-Z0-9]{40}',raw),f
    put(B,proof)
    sealed=chain(rows+[info(B)],sha(prior))
    put(C,dict(utc=now(),head=rev,runlog_initial_bytes=found,events=delta,runlog_prefix_bytes=len(prior),runlog_prefix_sha256=sha(prior),receipts=sealed))
    assert log.read_bytes()==prior
    for part in [dict(event='session14',head=rev,receipt=info(B),chain=info(C),model_calls_fixture=0,spent_usd=0),dict(event='exit',status='BLOCKED',done=113,ready=0,waiting=0,blocked=24,resume_after=None)]:
        guard()
        line=dict(utc=now(),previous_sha256=sha(log.read_bytes()),**part)
        with log.open('ab') as f:f.write((json.dumps(line,separators=(',',':'))+'\n').encode())
if sys.argv[1]=='seal':write()
verify()
if sys.argv[1]=='git':
    assert git('rev-parse','HEAD').decode().strip()==rev
    files=[r['path'] for r in read(C)['receipts']]+[rel(C)]
    assert not git('diff','--cached','--name-only')
    guard()
    assert git('rev-parse','--show-toplevel').decode().strip()==R.as_posix()
    subprocess.run(['git','add','-f','--pathspec-from-file=-','--pathspec-file-nul'],input=('\0'.join(files)+'\0').encode(),check=True)
    changed=set(git('diff','--cached','--name-only').decode().splitlines())
    assert changed<=set(files) and len(changed)>80
    idx={r.split('\t',1)[1]:r.split()[1] for r in git('ls-files','-s').decode().splitlines() if '\t' in r}
    for name in files:
        raw=(R/name).read_bytes()
        assert idx[name]==hashlib.sha1(b'blob '+str(len(raw)).encode()+b'\0'+raw).hexdigest(),name
    print('Verified index',len(changed),'new or changed,',len(files),'byte-exact')
