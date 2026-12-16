"""One local Session 15 closure. Never dispatch or select a release target from this receipt."""
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent))
from verify15 import *
H=L/'HANDOFF.md'
O=L/'OWNER_QUEUE.md'
OLDH='b0cbef102e818e0becc4455328fc2bf6e6a6b19f13f6add3fa5e05d9793f444e'
OLDO='50f634825183698919c93b326624edcb7c8924a3a62a022be54c493e91beb652'
def now():return datetime.datetime.now(datetime.timezone.utc).isoformat()
def store_file(dest,raw,previous=None):
    safe()
    assert dest.resolve()==dest and dest.is_relative_to(R)
    if dest.exists() and dest.read_bytes()==raw:return
    assert (not dest.exists()) if previous is None else (sha(check_path(dest))==previous)
    tmp=dest.with_name(dest.name+'.'+os.urandom(5).hex()+'.tmp')
    with tmp.open('xb') as f:
        f.write(raw)
        f.flush()
        os.fsync(f.fileno())
    safe()
    if previous is not None:
        assert sha(dest)==previous
        os.replace(tmp,dest)
    else:os.rename(tmp,dest)
def mark_owners():
    original=subprocess.check_output(['git','--no-optional-locks','show',START+':'+rel(O)])
    assert digest(original)==OLDO
    body=(P/'owner-inputs.md').read_text(encoding='utf8')
    body=body.replace('](../../../../../receipts/','](../../receipts/')
    body=re.sub(r'\]\(([^/()]+?\.(?:json|csv))\)',r'](packets/HX-MASTER/a2/\1)',body)
    assert all((L/k).resolve().is_file() for k in re.findall(r'\]\(([^)]+)\)',body))
    assert all(t['id'] in body for t in read(P/'dependencies-final.json')['first_causes'])
    store_file(O,original.rstrip()+b'\n\n'+body.encode('utf8'),OLDO)
def paths():
    folders=[P,P/'notices']+[L/'packets'/r['id']/'a1' for r in read(P/'dependencies-final.json')['added']]
    files=[f for d in folders for f in d.iterdir() if f.is_file() and f not in (C,CP)]
    files+=[L/n for n in ['QUEUE.json','summary.json','blocked-chains.json','HANDOFF.md','HANDOFF.md.session14','OWNER_QUEUE.md']]
    files+=[T/'release-readiness-session15.json',A]
    assert len(files)==len(set(files))
    for f in files:
        check_path(f)
        if f==L/'HANDOFF.md.session14':
            assert sha(f)==OLDH
        else:
            assert f.name=='.gitattributes' or f.suffix in ('.py','.md','.cs','.json','.jsonl','.csv','.log','.diff','.txt','.out','.err')
        assert not re.search(rb'-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----|ghp_[a-zA-Z0-9]{36}|sk-[a-zA-Z0-9]{40}',f.read_bytes())
    return sorted(files,key=rel)
def gates():
    work=rel(P)+'/'
    return {
        'G1':dict(status='BLOCKED',reason='Missing independently pinned base metadata, isolated model route, real completion and disabled control, concurrency and sleep.',evidence=work+'admission-a.json'),
        'G2':dict(status='BLOCKED',reason='G1 and OD1. Composition, durable correction, deck, saved app and application rollback unverified.',evidence=work+'scope-v3.json'),
        'G3':dict(status='BLOCKED',reason='G1 and compatible offline images with installed payload, first boot, persistence, restart and recovery.',evidence=work+'owner-inputs.md'),
        'G4':dict(status='BLOCKED',reason='G3 then installed recovery and rollback on both candidates.',evidence='receipts/release-readiness-session15.json'),
        'G5':dict(status='BLOCKED',reason='G2, isolation and OD2, OD18. No live authorized interaction.',evidence=work+'owner-inputs.md'),
        'P6 trials':dict(status='BLOCKED',reason='G1 and per-component admission and platform review.',evidence=work+'software-v2.csv'),
        'independent evaluation':dict(status='BLOCKED',reason='OD13 independent custodian and at least 20 private cases.',evidence=rel(P.parent/'a1/custodian.md'))}
def precondition():
    safe()
    assert git('rev-parse','HEAD')==REV==START and not git('diff','--cached','--name-only')
    s=read(L/'summary.json')
    assert s['mode']=='BLOCKED' and s['queue_sha256']==sha(L/'QUEUE.json')
    assert not any(s[k] for k in ('ready','running','parked','waiting'))
    assert read(P/'host-exit.json')['controller_or_test_processes']==0
    assert read(P/'protection-final.json')['matched'] and len(read(P/'gatechecks-final.json'))==8
    assert not (P/'receipt-chain.json').exists() and not B.exists()
    assert read(P/'final-checks.json')==json.loads(json.dumps(audit()))
    assert closures()==read(P/'closure-checks.json') and output_check()==read(P/'exposure-check.json')
    assert (P/'final-review.md').read_text(encoding='utf8').startswith('ACCEPT\nfamily=claude')
    assert REV in (P/'final-review.md').read_text(encoding='utf8')
def write():
    precondition()
    before=history()
    log=LOG.read_bytes()
    assert log.endswith(b'\n') and json.loads(log.splitlines()[-1])['mode']=='BLOCKED'
    pos=before['runlog_end']
    entries=[]
    for line in log[pos:].splitlines(keepends=True):
        entries.append(dict(utc=json.loads(line)['utc'],previous_sha256=digest(log[:pos]),bytes=len(line),sha256=digest(line)))
        pos+=len(line)
    assert entries and pos==len(log)
    prior=subprocess.check_output(['git','--no-optional-locks','show',BASE+':'+rel(H)])
    assert digest(prior)==OLDH
    store_file(L/'HANDOFF.md.session14',prior)
    mark_owners()
    for dest,template,pin in [(H,'handoff15.txt',OLDH),(A,'master15.txt',None)]:
        text=(P/template).read_text(encoding='utf8').replace('{RESUME}',resume_command()).replace('{REV}',REV)
        store_file(dest,text.encode('utf8'),pin)
    for doc in (H,A,P/'owner-inputs.md'):linkcheck(doc,(B,C))
    allfiles=paths()
    checks=read(P/'final-checks.json')
    deps=read(P/'dependencies-final.json')
    report=dict(schema='hexgenie.master.session15.v1',utc=now(),campaign='HX-MASTER',status='BLOCKED',
        tested_head=REV,base=BASE,worktree=R.as_posix(),branch=BR,production_base=None,release_url=None,
        prior=info(T/'MASTER-session14.json'),chain14=before,runlog_prefix_sha256=digest(log),
        handoff=info(H),next_command=resume_command(),summary=info(A),scope=info(P/'scope-v3.json'),
        approved=info(P.parent/'a1/scope.md'),thresholds=info(P.parent/'a1/thresholds.json'),
        request_digests={k:read(P/'resume.json')[k] for k in ('master','v2')},
        gates=gates(),integrations=deps['added'],queue=dict(original=deps['original'],session14=deps['session14'],
            after=read(L/'summary.json'),dependencies=info(P/'dependencies-final.json'),inputs=info(P/'owner-inputs.md')),
        regression=dict(first=read(P/'final-milestone.json')['counts'],prior_failure=read(P/'final-audit.json')['counts'],
            successor_failure=read(P/'combined-audit.json')['counts'],final=checks['baseline'],extra=checks['supplemental'],
            proof=info(P/'final-checks.json'),crosswalk=info(P/'verified-audit-interpreters.json')),
        controls=info(P/'exposure-check.json'),owner=info(O),review=info(P/'final-review.md'),
        before_protection=info(P/'protection-in.json'),protection=info(P/'protection-final.json'),
        reinstatement='Keep previous reviewed artifacts and deliveries immutable. Reconcile in a separate disposable copy for rollback, never reset the integration branch.',
        release=dict(status='BLOCKED',matrix=info(T/'release-readiness-session15.json'),counts=checks['base']['release'],
            applicable=checks['base']['cells'],candidate=None,publication='WITHHELD',historical_attempt=info(T/'W34-session11.md')),
        resources=read(P/'usage-final.json'),manual_start_only=True,software=info(P/'software-v2.csv'),
        cpu=dict(status='BLOCKED',inventory=info(CPU),failover='NO_ALTERNATIVE',hardware=info(P/'host-exit.json'),model_calls=0),
        independent_evaluation='BLOCKED OD13',exceptions=['One early reviewer reported a dep.py in its separate session scratchpad. Head did not read or modify that scratch location.','VANTA historical location unresolved.'])
    for g in report['gates'].values():check_path(R/g['evidence'])
    publish(B,report)
    root=digest(log)
    rows=[]
    for f in allfiles+[B]:
        i=info(f)
        root=digest((root+'\0'+i['path']+'\0'+i['sha256']).encode())
        rows.append(dict(**i,chain=root))
    publish(C,dict(utc=now(),head=REV,runlog_initial_bytes=before['runlog_end'],events=entries,
        runlog_prefix_bytes=len(log),runlog_prefix_sha256=digest(log),receipts=rows,terminal=root))
    for event in [dict(event='session15',head=REV,receipt=info(B),chain=info(C),model_calls_fixture=0),
                  dict(event='exit',status='BLOCKED',done=120,ready=0,waiting=0,blocked=24,resume_after=None)]:
        safe()
        assert LOG.read_bytes()==log
        line=(json.dumps(dict(utc=now(),previous_sha256=digest(log),**event),separators=(',',':'))+'\n').encode()
        with LOG.open('ab') as f:
            f.write(line)
            f.flush()
            os.fsync(f.fileno())
        log+=line
    advance('HX-MASTER','BLOCKED','Seven reviewed child orders integrated. 120/144 development, no active orders. 146 distinct and 18 supplemental passed on '+REV+'. G1 and release blocked.',
        'No mandatory hold or unrun gate may count toward INTEGRATED. Verify prior and current chains, clean branch, controller processes and scope before any new effect.',
        [A,B,C,H,O,L/'summary.json',L/'blocked-chains.json',P/'protection-final.json',P/'final-review.md',P/'final-checks.json',P/'owner-inputs.md',P/'verify15.py'],
        resume_command(),'Verify 313 previous entries and the Session 15 chain, 120/144, 24 held, zero launches. Check STOP, active jobs and newly approved local metadata before W07/W28.',
        failure='Windows on '+REV+' | infer unsupported before job | independently pinned base templates and tokenizer metadata missing | NO_ALTERNATIVE | see 24 first causes.',
        retry='New local approved asset, authorization or host change for a listed prerequisite. No repeated deterministic failures. Do not duplicate completed workflow IDs.',
        allowed=[rel(P),'runtime/hx15-*','read-only prior receipts and synthetic jobs','existing serial queue and approved work order paths only'],
        deps=[item['id'] for item in deps['first_causes']]+['G1','G2','G3','G4','G5','OD1','OD2','OD13'],
        usage=read(P/'usage-final.json'))
    print('Written',len(rows),'chained files',root)
if __name__=='__main__':
    assert Path(sys.executable)==PY and sys.argv[1:]==['close']
    write()
    verify()
