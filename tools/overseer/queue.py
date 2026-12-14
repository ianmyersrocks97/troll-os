"""Local overseer ledger. No worker launch, network or scheduling."""
import argparse, collections, concurrent.futures, datetime as dt, hashlib, json, os, re, stat, subprocess, sys
from pathlib import Path
if not sys.flags.isolated and sys.path and Path(sys.path[0]).resolve()==Path(__file__).resolve().parent:
    sys.path.pop(0)  # do not shadow the standard library queue module
ROOT = Path(__file__).resolve().parents[2]
LED = ROOT / 'ledger/overseer'
BRANCH = 'hx/next03-20261213'
TASKS = Path('D:/hive-work/hexgenie-tasks')
OWNER = Path('D:/Plans/hexGenieOS')
QUEUE = LED / 'QUEUE.json'
STATES = 'WAITING READY DISPATCHED BUILT VERIFIED REVIEWED INTEGRATED DONE CHECKPOINTED FAILED PARKED_REVIEW BLOCKED_DEP BLOCKED_OWNER BLOCKED_HARD STALE'.split()
def require(ok, message):
    if not ok:
        raise ValueError(message)
def now():
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec='seconds')
def read(path):
    return json.loads(path.read_bytes())
def sha(path):
    with path.open('rb') as f:
        return hashlib.file_digest(f,'sha256').hexdigest()
def write(path, obj):
    require(path.resolve()==path and path.parent==LED, 'Bad output path')
    tmp = path.with_name(path.name+'.'+os.urandom(8).hex()+'.tmp')
    with tmp.open('x',encoding='utf8',newline='\n') as f:
        json.dump(obj,f,ensure_ascii=True,indent=2)
        f.write('\n')
    os.replace(tmp,path)
def git(repo,*args,quiet=False):
    require(repo.parent!=repo and (repo/'.git').exists() and repo.resolve().parent!=repo.resolve(),'Unsafe git root')
    p = subprocess.run(['git','--no-optional-locks','-C',str(repo),*args],capture_output=True,timeout=30)
    if quiet and p.returncode==1:
        return ''
    require(p.returncode==0,'Git check failed at '+str(repo))
    return p.stdout.decode('utf8','replace').strip()
def drive_refs():
    # Never invoke Git at the drive root.
    meta = Path('D:/.git')
    ptr = (meta/'HEAD').read_text().strip().removeprefix('ref: refs/heads/')
    refs = {}
    if (meta/'packed-refs').is_file():
        for line in (meta/'packed-refs').read_text().splitlines():
            require(' refs/stash' not in line,'Drive stash changed')
            if ' refs/heads/' in line:
                h,ref = line.split(' refs/heads/',1)
                refs[ref] = h
    for f in (meta/'refs/heads').rglob('*'):
        if f.is_file():
            refs[f.relative_to(meta/'refs/heads').as_posix()] = f.read_text().strip()
    log = meta/'logs/refs/stash'
    require(not (meta/'refs/stash').exists() and not (log.exists() and log.stat().st_size),'Drive stash changed')
    return dict(head=refs.get(ptr,'unborn'),branch=ptr,branches=sorted(k+'\t'+v for k,v in refs.items()),stashes=[])
def compare(pair):
    k,v = pair
    p = Path(k)
    try:
        if k=='D:/':
            seen = drive_refs()
        elif 'fixture' in v:
            meta = p/'.git'
            seen = dict(fixture=v['fixture'],mtime_ns=meta.stat().st_mtime_ns,head_file_sha256=sha(meta/'HEAD') if (meta/'HEAD').is_file() else None)
        else:
            require(Path(git(p,'rev-parse','--show-toplevel'))==p,'Wrong repo')
            h = git(p,'rev-parse','--verify','--quiet','HEAD',quiet=True) or 'unborn'
            branch = git(p,'symbolic-ref','--quiet','--short','HEAD',quiet=True) or 'HEAD'
            refs = git(p,'for-each-ref','--format=%(refname:short)%09%(objectname)','refs/heads/').splitlines()
            if any(s.startswith(BRANCH+'\t') for s in v['branches']):
                require(Path(git(p,'rev-parse','--path-format=absolute','--git-common-dir'))==OWNER/'.git','Common directory changed')
                expected = dict(row.split('\t') for row in v['branches'])
                allowed = {j['branch'] for j in items.values() if j.get('branch')==f"hive/{j['id']}-a{j['attempt']}" and j['attempt']>0}
                retired = {f"hive/{j['id']}-a{n}\t{sha1}" for j in items.values() for n,sha1 in j.get('retired_attempts',{}).items() if 0<int(n)<j['attempt']}
                require(retired.issubset(refs),'Retired attempt changed')
                refs = [s for s in refs if s.split('\t')[0] in expected or (s not in retired and s.split('\t')[0] not in allowed)]
                base = expected[BRANCH]
                require(git(ROOT,'merge-base',base,'HEAD')==base,'Continuation history changed')
                refs = [BRANCH+'\t'+base if s==BRANCH+'\t'+HEAD else s for s in refs]
            seen = dict(head=h,branch=branch,branches=refs,stashes=git(p,'stash','list','--format=%H').splitlines())
        if seen!=v:
            return k
    except (OSError,ValueError,subprocess.SubprocessError) as e:
        return k+' '+type(e).__name__
def protect():
    a,b = LED/'baseline.json',LED/'baseline-supplement.json'
    require(sha(a)=='4ac72add371574ed6bae5850193cbdee7f880dbf326fad26bbea33805112daeb' and sha(b)=='a6da40405839d48c7854ab8b37df713c759687e0a30b6b8dd72e9e9979f39fb6','Baseline changed')
    base = read(a)['state']
    # Session 6 resumes at the exact I-03 snapshot. Both historical baselines stay immutable.
    resume = LED/'resume-I-03.json'
    require(sha(resume)=='6b0e24dcae5c37131e173b5b768e066cf103de9309c5319e8a97ccfab58d0132','Resume reference changed')
    snapshot = read(resume)
    require(sha(LED/'incident-I-03.json')==snapshot['incident_sha256'],'Incident changed')
    for item in snapshot['changed']:
        path = item['path']
        require(base['protected_paths'][path]==item['expected_sha256'],'Unexpected prior hash')
        base['protected_paths'][path]=item['observed_sha256']
    repos = {**base['repositories'],**read(b)['state']}
    with concurrent.futures.ThreadPoolExecutor(4) as pool:
        diff = [x for x in pool.map(compare,repos.items()) if x]
    changed = []
    for name,v in base['protected_paths'].items():
        p = Path(name)
        val = sha(p) if p.is_file() else {'mtime_ns':p.stat().st_mtime_ns} if p.exists() else 'absent'
        if val!=v:
            changed.append(name)
    ev = ROOT.parent/'evidence'
    manifest = read(ev/'manifest.json')
    drift = [name for name,h in manifest.items() if not (ROOT.parent/name).is_file() or sha(ROOT.parent/name)!=h]
    proof = read(ev/'preservation-1797195811.json')
    check = Path(proof['validator'])
    rc = None
    if not drift and sha(check)==base['validator_sha256'] and sha(check.parent/'owner.json')==proof['dirty_digest']:
        require(all((check.parents[2]/w/'.git').exists() for w in ('plan','durable','admission','environment')),'Missing validator worktree')
        rc = subprocess.run([sys.executable,'-IB',str(check),'--check'],cwd=ROOT,capture_output=True,timeout=120).returncode
    result = dict(utc=now(),continuation_head=HEAD,resume_sha256=sha(resume),baseline_sha256=sha(a),supplement_sha256=sha(b),matched=not(diff or changed or drift) and rc==0,repository_or_fixture_changes=diff,paths_changed=changed,validator_exit=rc,manifest_drift=drift,manifest_entries=len(manifest),protected_paths=len(base['protected_paths']),coverage=len(repos),unresolved=base['unresolved'])
    write(LED/'protected-exit.json',result)
    return result

def packet(t):
    return LED/'packets'/t['id']/('a'+str(t['attempt']))
def checkfile(d,name):
    f=(d/name).resolve()
    require(d.resolve()==d and f.is_relative_to(d) and f.is_file() and f.stat().st_size>0,'Missing or unsafe evidence '+str(name))
    return f
def receipt(t,name):
    f=checkfile(packet(t),name)
    require(t.get(name+'_sha256')==sha(f),'Missing or altered '+name)
    return f
def target_json(raw):
    def unique(pairs):
        obj=dict(pairs)
        require(len(obj)==len(pairs),'Ambiguous target data')
        return obj
    text=raw.decode('utf-8-sig') if isinstance(raw,bytes) else raw.removeprefix('\ufeff')
    require('\ufffd' not in text,'Invalid target encoding')  # git() replaces decoding errors
    obj=json.loads(text,object_pairs_hook=unique)
    require(type(obj) is dict,'Expected one target record')
    return obj
def target_file(path):
    # Match the offline audit's regular-file constraint, including junctions on Windows.
    require(path.is_relative_to(ROOT) and '..' not in path.parts,'Unsafe target path')
    for part in (*reversed(path.parents),path):
        if not part.is_relative_to(ROOT):
            continue
        info=part.lstat()
        require(not stat.S_ISLNK(info.st_mode) and not getattr(info,'st_file_attributes',0)&stat.FILE_ATTRIBUTE_REPARSE_POINT,'Linked target path')
    require(stat.S_ISREG(info.st_mode) and info.st_nlink==1 and 0<info.st_size<=1_000_000,'Unsafe target file')
    return path
def target_decision(t,data):
    # All paths and arguments come from the task identity, never the candidate payload.
    name='receipts/targets/'+t['id']+'.json'
    key=t['id'][4:]
    def contract(when):
        check=data[when]['contract']
        log=when+'-contract.log'
        require(check['log']==log and check['command']==[
            'python','-IB','tools/audit_challengers.py','contract',key,name],'Wrong target contract')
        raw=target_file(packet(t)/log).read_bytes()
        require(hashlib.sha256(raw).hexdigest()==check['sha256'],'Target contract changed')
        return raw
    row=target_json(contract('after'))
    # Refuse extra approval or invocation claims outside the reviewed audit format.
    allowed=('id name lane upstream ref pin local_source tree_sha256 owner capability source_terms api_terms '
             'terms_status term_files manifests advisory_matches cross_spawn_affected closure admission '
             'runtime eligible disposition incumbent_decision reason baseline gate fallback pilot_gate '
             'tested_fallback evidence')
    require(row.keys()<=set(allowed.split()),'Unsupported target fields')
    require(row['id']==key and row['disposition'] in ('BLOCKED','DEFERRED','KEEP_INCUMBENT','ARCHIVE')
            and row['eligible'] is False and row['runtime']=='NOT_RUN'
            and row['admission']=='No new runtime admission' and row['tested_fallback'] is False
            and row['incumbent_decision']=='KEEP_INCUMBENT' and row['terms_status']=='REVIEW_REQUIRED',
            'Expected a static decision for this target')
    require(type(row['reason']) is str and row['reason'].strip(),'Missing target justification')
    expected=json.dumps(row,sort_keys=True,allow_nan=False)
    def match(raw):
        require(json.dumps(target_json(raw),sort_keys=True,allow_nan=False)==expected,'Target receipt mismatch')
    match(contract('before'))
    match(target_file(ROOT/name).read_bytes())
    for rev in (data['built_commit'],data['commit']):
        require(re.fullmatch('[a-f0-9]{40}',rev),'Invalid target revision')
        entry=git(ROOT,'ls-tree',rev,'--',name)
        require(re.fullmatch(r'100(?:644|755) blob [a-f0-9]{40}\t'+re.escape(name),entry),'Missing regular target blob')
        match(git(ROOT,'cat-file','blob',rev+':'+name))
    evidence=t['evidence'][:]
    if name not in evidence:
        evidence.append(name)
    return dict(disposition=row['disposition'],justification=row['reason'],evidence=evidence)
def gate(t):
    require(t['state'] in ('INTEGRATED','DONE'),'Not integrated')
    offline=t['state']=='INTEGRATED' and t['runtime'] is False and re.fullmatch('TGT-[0-9]{2}',t['id'])
    if offline:
        require(type(t['attempt']) is int and t['attempt']>0,'Invalid target attempt')
    d=packet(t)
    require(d.resolve()==d,'Unsafe packet directory')
    def evidence(name):
        if offline:
            require(re.fullmatch(r'[A-Za-z0-9_-]+(?:\.[A-Za-z0-9_-]+)*',name),'Unsafe target evidence')
            target_file(d/name)
        return checkfile(d,name)
    if offline:
        for name in ('integration.json','review.md','protected.json'):
            target_file(d/name)
    load=(lambda path: target_json(path.read_bytes())) if offline else read
    spec=load(evidence('criteria.json'))
    data=load(receipt(t,'integration.json'))
    require(t['id']==data['id']==spec['id'] and spec['criteria'] and spec['criteria']==t['acceptance'],'Work order criteria mismatch')
    for key in spec['criteria']:
        require(sha(evidence(data['evidence'][key]))==data['hashes'][key],'Criterion evidence changed')
    sha1=data['commit']
    require(bool(re.fullmatch('[a-f0-9]{40}',sha1)) and git(ROOT,'merge-base',HEAD,sha1)==sha1,'Missing integration')
    require(t['state']=='DONE' or sha1==HEAD,'Recheck current integration head')
    parents=git(ROOT,'show','-s','--format=%P',sha1).split()
    require(len(parents)==2 and parents[1]==data['built_commit']==t['built_commit'],'Wrong merge parents')
    review=receipt(t,'review.md').read_text(encoding='utf8')
    bf,rf=t['builder_family'],t['reviewer_family']
    require((bf,rf) in [('codex','claude'),('claude','codex')] or (str(bf).startswith('local:') and rf in ('codex','claude')),'Missing independent family')
    require(review.splitlines()[0].strip()=='ACCEPT' and 'family='+rf in review and parents[1] in review,'Missing signed-off revision')
    checks=['test','contract','security']
    require(type(t['runtime']) is bool,'No runtime decision')
    if t['runtime'] or t.get('disposition') in ('INTEGRATED_DEV','REUSE_VERIFIED'):
        checks+=['fallback','no_duplicate_effects','no_duplicate_receipts']
    for typ in checks:
        for when,rev in [('before',parents[1]),('after',sha1)]:
            c=data[when][typ]
            require(c['revision']==rev and c['command'] and type(c['exit']) is int and c['exit']==0,typ+' check missing or failed')
            require(sha(evidence(c['log']))==c['sha256'],typ+' log changed')
            if when=='after':
                require(c['branch']==BRANCH and c['command']==data['before'][typ]['command'] and c['log']!=data['before'][typ]['log'],'Missing continuation rerun')
    if offline:
        require(spec['runtime'] is False and 'after-contract.log' in [data['evidence'][k] for k in spec['criteria']],
                'Target contract outside approved criteria')
        require(data['before']['contract']['branch']==t['branch']==f"hive/{t['id']}-a{t['attempt']}",
                'Wrong target review branch')
    fields=target_decision(t,data) if offline else {}
    saved=load(receipt(t,'protected.json'))
    require(saved['matched'] and saved['continuation_head']==sha1 and saved['baseline_sha256']==sha(LED/'baseline.json'),'Protection receipt mismatch')
    require(protect()['matched'],'Protected-state drift')
    return fields
def development():
    return q.get('development_release')=='ca15a5a32867f9f7ef016181fc9e9828faad1c9c54e79f5f69dae88200f2a0bc' and sha(LED/'owner-release-20261213.json')==q['development_release']
def rank():
    # Start the dependency-free live inventory and ownership map before downstream build work.
    priority={'W00':0,'W01':1,'W02':2} if development() else {}
    return [t['id'] for t in sorted(items.values(),key=lambda x:(priority.get(x['id'],3),x['rank'])) if t['state']=='READY']
def summary():
    c=collections.Counter(t['state'] for t in items.values())
    running=sum(c[k] for k in ('DISPATCHED','BUILT','VERIFIED','REVIEWED','INTEGRATED'))
    return dict(states=dict(c),total=len(items),ready=c['READY'],done=c['DONE'],waiting=c['WAITING'],running=running,parked=c['PARKED_REVIEW'],blocked=sum(v for k,v in c.items() if k.startswith('BLOCKED')),next_ready=rank()[:10],queue_sha256=sha(QUEUE),mode=q['execution'],reason=q.get('reason'))
def log(**fields):
    f=LED/'RUNLOG.jsonl'
    require(f.resolve()==f,'Unsafe log')
    with f.open('a',encoding='utf8') as out:
        out.write(json.dumps(dict(utc=now(),**fields))+'\n')
def dependencies(t):
    unknown=[d for d in t['deps'] if d not in items and d not in history]
    need=[d for d in t['deps'] if items.get(d,{}).get('state')!='DONE' and history.get(d,{}).get('status') not in ('PASS','DONE')]
    if t['id']=='HI-10' and not any(r['state']=='DONE' and r['id'] in ['HI-%02d'%n for n in range(1,10)] and r.get('pilot_receipt') and (ROOT/r['pilot_receipt']).is_file() for r in items.values()):
        need.append('Completed pilot receipts')
    return unknown,need
def save():
    require(sha(QUEUE)==initial,'Concurrent ledger update')
    q.update(updated=now(),directive_sha256=sha(LED/'OVERSEER.md'))
    write(QUEUE,q)
    write(LED/'summary.json',summary())
def change(t,state,reason=None,**extra):
    prev=t['state']
    if state=='DONE':
        require(prev=='INTEGRATED','Only a verified integration may complete')
        extra.update(gate(t))
    require(prev!='DONE','Preserve completed work')
    if state.startswith(('BLOCKED','PARKED')):
        require(reason,'Missing blocker')
    if state=='BLOCKED_DEP':
        require(t.get('missing_record') or dependencies(t)[0],'Missing record required')
    if state in ('READY','DISPATCHED'):
        require(development() or not dependencies(t)[1],'Dependencies unfinished')
        if state=='READY': t.pop('failure_class',None)
    if state=='WAITING':
        require(dependencies(t)[1] and not dependencies(t)[0],'No unfinished dependency')
    if state=='DISPATCHED':
        require(prev=='READY' and not (LED/'STOP').exists() and q['execution']=='ACTIVE','Dispatch disabled')
        require(extra.get('builder_family') and extra.get('worktree'),'No builder workspace')
        active=[r for r in items.values() if r['state']=='DISPATCHED']
        require(len(active)<2 and not any(set(t['touches']) & set(r['touches']) for r in active),'Builder capacity or overlap')
        require(not (extra['builder_family'].startswith('local:') and any(r['builder_family'].startswith('local:') for r in active)),'GPU busy')
        require(type(extra.get('runtime')) is bool and extra.get('acceptance'),'Missing scope')
        require(all(k not in t or t[k]==extra[k] for k in ('acceptance','runtime')),'Scope changed across attempts')
        if t.get('branch') and t['attempt']!=extra['attempt']:
            require(extra['attempt']==t['attempt']+1 and t['branch']==f"hive/{t['id']}-a{t['attempt']}" and t.get('built_commit')==git(ROOT,'rev-parse','--verify',t['branch']),'Prior attempt changed')
            t.setdefault('retired_attempts',{})[str(t['attempt'])]=t['built_commit']
        name=t['id']+'-a'+str(extra['attempt'])
        wt=Path(extra['worktree'])
        require(extra['branch']=='hive/'+name and wt==wt.resolve() and wt in (ROOT,TASKS/name),'Task isolation')
        if wt==ROOT:
            require(not active and not git(ROOT,'branch','--list',extra['branch']),'Serial slot or branch occupied')
        else:
            require(not any(Path(r['worktree'])==ROOT for r in active) and git(wt,'branch','--show-current')==extra['branch'],'Wrong task branch')
        require(Path(git(wt,'rev-parse','--show-toplevel'))==wt,'Incorrect task root')
        require(git(wt,'rev-parse','HEAD')==HEAD and protect()['matched'],'Base or protection changed')
    if state=='BUILT':
        require(extra.get('built_commit')==git(ROOT,'rev-parse','--verify',t['branch']) and git(ROOT,'merge-base',HEAD,t['branch'])==HEAD and HEAD!=extra['built_commit'],'Uncommitted or stale builder')
    if state in ('BUILT','VERIFIED','REVIEWED','INTEGRATED'):
        require(prev==STATES[STATES.index(state)-1],'Invalid transition')
    if state=='REVIEWED':
        require(extra.get('reviewer_family') in ('codex','claude') and t.get('builder_family')!=extra['reviewer_family'],'Missing independent family')
        f=checkfile(packet(t),'review.md'); require(f.read_text(encoding='utf8').splitlines()[0].strip()=='ACCEPT','Review is not ACCEPT')
        extra['review.md_sha256']=sha(f)
    if state=='INTEGRATED':
        receipt(t,'review.md')
        for name in ('integration.json','protected.json'):
            extra[name+'_sha256']=sha(checkfile(packet(t),name))
    t.update(extra)
    t.update(state=state,updated=now(),blocker=reason)
    log(event='transition',id=t['id'],previous=prev,state=state,blocker=reason,attempt=t['attempt'])
def unblock():
    for t in items.values():
        if t['state'] not in ('READY','WAITING','BLOCKED_DEP'):
            continue
        missing,need=dependencies(t)
        if development():
            if t['state']!='READY':
                change(t,'READY')
            t['waiting_on']=[]
            continue
        if t.get('missing_record'):
            continue
        if missing:
            change(t,'BLOCKED_DEP','record missing '+','.join(missing))
            continue
        target='WAITING' if need else 'READY'
        if target!=t['state']:
            change(t,target)
        t['waiting_on']=need
    save()
def ends(key,stack=()):
    require(key not in stack,'Dependency cycle '+key)
    t=items[key]
    if t['state'].startswith(('BLOCKED','PARKED')):
        require(t['blocker'],'No blocker '+key)
        return {key}
    require(t['state']=='WAITING','Open work '+key)
    missing,deps=dependencies(t)
    if 'Completed pilot receipts' in deps:
        deps=[k for k in items if re.fullmatch('HI-0[1-9]',k) and items[k]['state']!='DONE']
    require(not missing and deps,'No terminal dependency '+key)
    return set().union(*(ends(d,stack+(key,)) for d in deps))
def main():
    p=argparse.ArgumentParser()
    p.add_argument('cmd',choices=['summary','ready','show','set','split','release','unblock','gatecheck','protect','mode'])
    p.add_argument('id',nargs='?')
    p.add_argument('state',nargs='?',choices=STATES)
    p.add_argument('--blocker')
    p.add_argument('--evidence',action='append',default=[])
    p.add_argument('--meta',type=json.loads,default={})
    a=p.parse_args()
    if a.cmd=='protect':
        result=protect()
        print(json.dumps(result))
        require(result['matched'],'Protected-state change')
        return
    if a.cmd=='release':
        decision=LED/'owner-release-20261213.json'
        require(sha(decision)=='ca15a5a32867f9f7ef016181fc9e9828faad1c9c54e79f5f69dae88200f2a0bc' and HEAD==read(decision)['base'] and initial==read(decision)['prior']['queue_sha256'],'Wrong release or snapshot')
        require(not (LED/'STOP').exists() and not summary()['running'] and protect()['matched'],'Check workers, STOP or protection')
        q.update(development_release=sha(decision),execution='ACTIVE',reason='Owner reopened all scheduling holds. READY permits development. Evidence and review remain required.')
        for t in items.values():
            if t['state']=='DONE':
                continue
            require(t['state'].startswith(('BLOCKED_', 'PARKED_')) or t['state']=='WAITING','Unexpected open state')
            t['prior_hold']={k:t.get(k) for k in ('state','blocker','waiting_on','failure_class','gate_note','disposition','updated')}
            if t.get('disposition')=='BLOCKED':
                t['disposition']=None
            t.pop('gate_note',None)
            change(t,'READY')
            t['waiting_on']=[]
        write(LED/'blocked-chains.json',{})
        log(event='release',decision=decision.name,sha256=sha(decision),ready=len(rank()))
        save()
    elif a.cmd=='mode':
        require(a.id in ('ACTIVE','ROTATE','COOLDOWN','STOP','HALT','BLOCKED','COMPLETE'),'Invalid mode')
        if a.id=='ACTIVE':
            require(not (LED/'STOP').exists() and protect()['matched'],'Check STOP or protection')
        if a.id in ('BLOCKED','COMPLETE'):
            require(not rank() and not summary()['running'],'Live work remains')
            if a.id=='BLOCKED':
                proof={k:sorted(ends(k)) for k,t in items.items() if t['state']!='DONE'}
                require(proof,'No blocked work')
                write(LED/'blocked-chains.json',proof)
            else:
                require(all(t['state']=='DONE' or (t['id'].startswith('TGT-') and t.get('disposition') in ('REUSE_VERIFIED','INTEGRATED_DEV','KEEP_INCUMBENT','DEFERRED','ARCHIVE','BLOCKED') and t.get('justification') and t.get('evidence') and all((ROOT/p).is_file() for p in t['evidence'])) for t in items.values()),'Unfinished tasks')
        q.update(execution=a.id,reason=a.blocker)
        log(event='mode',mode=a.id,reason=a.blocker)
        save()
    elif a.cmd=='split':
        parent=items[a.id]
        m=a.meta
        require(q['execution']=='ACTIVE' and (parent['state'].startswith('BLOCKED') or development() and parent['state']=='READY') and not (LED/'STOP').exists(),'Parent not open')
        require(set(m)=={'id','title','touches','criteria'} and all(m.values()) and re.fullmatch('[A-Z0-9-]+',m['id']) and m['id'] not in items,'Invalid repair')
        child=dict(m,source=parent['source'],parent=a.id,state='WAITING',deps=parent['deps'][:],rank=parent['rank'],attempt=0,updated=now(),blocker=None,
                   builder_family=None,reviewer_family=None,branch=None,worktree=None,evidence=parent['evidence'][:])
        q['tasks'].append(child)
        items[child['id']]=child
        log(event='split',id=child['id'],parent=a.id)
        unblock()
    elif a.cmd=='unblock':
        unblock()
    elif a.cmd=='ready':
        print(json.dumps(rank()))
        return
    elif a.cmd in ('set','show','gatecheck'):
        t=items[a.id]
        if a.cmd=='show':
            print(json.dumps(t,ensure_ascii=True,indent=2))
            return
        if a.cmd=='gatecheck':
            gate(t)
            print(t['id'],'gatecheck satisfied')
            return
        require(a.state and set(a.meta)<=set('attempt worktree branch builder_family reviewer_family built_commit acceptance runtime pilot_receipt failure_class touches'.split()),'Invalid metadata')
        if 'touches' in a.meta:
            require(a.state=='DISPATCHED' and a.meta['touches'] and not t.get('branch'),'Invalid initial file scope')
        require(not (set(a.meta)&{'attempt','worktree','branch','builder_family','acceptance','runtime'}) or a.state=='DISPATCHED','Immutable scope')
        require('reviewer_family' not in a.meta or a.state=='REVIEWED','Immutable reviewer')
        require('built_commit' not in a.meta or a.state=='BUILT','Immutable revision')
        change(t,a.state,a.blocker,**a.meta)
        t['evidence']+=a.evidence
        save()
    print(json.dumps(summary()))
require(ROOT==Path('D:/hive-work/hx-resume-20261213/integration') and LED.resolve()==LED and Path(git(ROOT,'rev-parse','--show-toplevel'))==ROOT and git(ROOT,'branch','--show-current')==BRANCH,'Wrong continuation')
HEAD=git(ROOT,'rev-parse','HEAD')
initial=sha(QUEUE)
q=read(QUEUE)
items={r['id']:r for r in q['tasks']}
history=read(LED/'sources.json')['history']
require(len(items)==len(q['tasks']),'Duplicate tasks')
if __name__=='__main__':
    try:
        main()
    except (ValueError,KeyError,OSError,subprocess.SubprocessError,TypeError) as exc:
        sys.exit('PENDING: '+str(exc))
