"""P7 evidence check. No imports from product code and no dispatch of recorded commands."""
import base64, hashlib, json, os, re, subprocess, sys
from pathlib import Path

root = Path('D:/hive-work/hx-resume-20261213/integration')
packets = Path('ledger/overseer/packets')
packet = packets/'HX-MASTER/a1'
here = packet/'structure'
notes = '3caa9091ed207cf71159592379d4ba93cc625a4c'
baseline = '98a2d30a4117025a3a8b143015783bf0203eb6aa'
def guard():
    assert not any(os.path.lexists(d/'STOP') for d in (root,packets.parent,packet,here))
    assert root == Path.cwd() == root.resolve() and (root/here).resolve() == root/here == Path(__file__).parent
    assert sys.flags.isolated and sys.dont_write_bytecode and not sys.flags.optimize
def read(f):
    guard()
    assert f.resolve() == f.absolute() and f.is_file()
    return f.read_bytes()
def git(*args):
    guard()
    return subprocess.check_output(['git',*args],cwd=root)
def digest(x):return hashlib.sha256(x).hexdigest()
def obj(f):return json.loads(read(f))
pins = obj(packets/'W28/a1/wheel.json')[0]
assert Path(sys.executable)==Path(pins['python']) and digest(read(Path(sys.executable)))==pins['sha256']
assert digest(read(Path(pins['base_python'])))==pins['base_sha256']
assert Path(git('rev-parse','--show-toplevel').decode().strip())==root
head=git('rev-parse','HEAD').decode().strip()
branch=git('branch','--show-current').decode().strip()
assert (head==notes and branch=='hive/W28-NOTES-a1') or branch=='hx/next03-20261213'
groups=('test','contract','security')
ids=('W03-COMPOSITE','W18-LOCAL','W19-PAIR','W26-QUARANTINE','W27-SIM')
files=['scaffold/durable/composite_verification','scaffold/workspace/provider_settings',
       'scaffold/runner/paired_trial','scaffold/runner/skill_quarantine','tools/check_contribution_scenarios']
sources={}
for stem in files:
    d,n=stem.rsplit('/',1)
    for name in (n,'test_'+n.removeprefix('check_')):
        path=f'{d}/{name}.py'
        blob=git('show',f'{head}:{path}')
        assert read(Path(path)).replace(b'\r\n',b'\n')==blob
        sources[path]=digest(blob)
assert not git('diff','--name-only',notes,head,'--',*sources)
b=packet/'baseline-complete.json'
report=dict(scope='Fixture evidence recheck only. No live task, activation, participant, billing or credit.',branch=branch,head=head,
            sources_git_sha256=sources,baseline_sha256=digest(read(b)),script_sha256=digest(read(Path(__file__))))
index=obj(b)
raw={}
history=report['baseline_attempts']={}
for attempts in index['runs']:
    task,group=attempts[-1]['refs'][0]
    if task not in ids or group not in groups:continue
    key=task+'/'+group
    assert key not in history
    history[key]=[]
    for record in attempts:
        fn,i=record['pointer'].split('#L')
        assert fn in ('baseline.jsonl','baseline-tail.jsonl','baseline-pinned.jsonl','reduced.jsonl')
        item=json.loads(read(packet/fn).splitlines()[int(i)-1])
        assert all(item[k]==record[k] for k in ('refs','revision','command','sha256','exit'))
        log=base64.b64decode(item['log'],validate=True)
        assert digest(log)==record['sha256'] and item['command'][-2] in sources
        history[key].append({k:record[k] for k in ('pointer','revision','sha256','exit')})
    assert record['exit']==0
    raw[task,group]=log.decode().replace('\r','')
assert len(history)==15
for rev in {a['revision'] for rows in history.values() for a in rows}:
    assert not git('diff','--name-only',rev,head,'--',*sources)

# Failure and diagnostic history stay independent of the controlled timeout and baseline.
w03,w18,w19,w26,w27=ids
d=packets/w03/'a1'
failure=obj(d/'failure.json')
diag=obj(d/'post-diagnosis.json')
original=read(d/'after-test.log')
assert digest(original)==failure['checks']['test']['sha256']==diag['failed_sha256']
assert original==read(d/'initial-after-test.log') and b"AttributeError: 'NoneType' object has no attribute 'passed'" in original
assert failure['checks']['test']['exit']==1 and len(diag['results'])==6
for i,row in enumerate(diag['results']):
    assert row['exit']==0 and digest(read(d/f'diagnose-{i}.log'))==row['sha256']
assert 'test_two_real_batches_and_effect_free_replay' in raw[w03,'test']
assert 'test_second_producer_timeout_and_independent_work' in raw[w03,'security']
assert all(raw[w03,g].strip().endswith('OK') for g in groups)
report['W03']=dict(original=str(d/'after-test.log'),failure_sha256=digest(original),original_exit=1,
    symptom='No decision when test read result.passed',cause=None,diagnostics_passed=6,
    traced=sum(x['diagnostic'] for x in diag['results']),reproduced_in_selected_baseline=False,
    gap='No historical source index or stage. Controlled timeout with four-second deadline and cleanup is separate.')

phases={}
for group in groups:
    lines=raw[w18,group].splitlines()
    flags=json.loads(lines[-1])
    assert flags['cleanup'] and flags['fixture'] and all(flags[k]=='NOT_RUN' for k in ('activation','registration','live_billing','cloud_transport'))
    for line in lines[:-1]:
        if not line:continue
        status,phase,data=line.split(' ',2)
        rec=json.loads(data)
        assert status=='PASS' and phase==rec['phase'] and rec['socket_events']==0
        phases[phase]=rec['facts']
assert phases['hold']['desired']=='PAUSED' and phases['restart']['desired']=='RUNNING'
assert phases['hold']['job']==phases['restart']['job'] and phases['contract']['withdrawn']=='refused'
assert all(phases[g]['usage']['model_calls']==0 for g in ('hold','restart','glass'))
sec=phases['security']
assert sec['model_route']=='BLOCKED' and sec['invalid_reviews']==12 and sec['invalid_decisions']==9
report['W18']=dict(model_route=sec['model_route'],decision_sha256=sec['decision_sha'],invalid_reviews=12,invalid_decisions=9,
    same_held_local_job_resumed=True,fixture_model_calls=0,observed_socket_events=0,billed_calls=None,
    gap='Unregistered sample requested zero tokens. Separate over-limit refusal and independent billing observation absent. Keep D16 active.')

capsule=packets/'W27/a1/s9-inputs.json'
assert digest(read(capsule))=='90b702614b588d1c58401a06a081830839aa3479cd49c11ab04f5f4d06d9f7bf'
historical={}
for name in (w19,w26):
    d=packets/name/'a1'
    integration=d/'integration.json'
    assert digest(read(integration))==obj(capsule)['integrations'][name]['hashes']['integration.json']
    for phase in ('before','after'):
        for mode in groups:
            meta=obj(integration)[phase][mode]
            data=read(d/f'{phase}-{mode}.log')
            assert digest(data)==meta['sha256'] and meta['exit']==0
            historical[name,phase,mode]=data.decode().replace('\r','')
for g in groups:assert 'credit 0 | attribution 0 | activation NOT_RUN' in raw[w27,g]
inputs={'A':bytes(range(128)),'B':bytes(range(256))*12}
report['content_sha256']={k:digest(v) for k,v in inputs.items()}
def ticks(ops,inp,local):
    return ops+(inp+127)//128+(0 if local is None else (local+127)//128)
def measure(phase):
    def log(t,g):return raw[t,g] if phase=='rerun' else historical[t,phase,g]
    arm={}
    lines=[x for x in log(w19,'test').splitlines() if x.startswith('PAIR ')]
    assert len(lines)==4
    for i,(line,order) in enumerate(zip(lines,['ab','ab','ba','ba'])):
        fields=line.split()
        via='direct' if i in (0,3) else 'copy'
        assert fields[:5]==['PAIR',via,'order',str(i+1),order]
        row=dict(zip(fields[5::2],fields[6::2],strict=True))
        assert int(row['input'])==sum(map(len,inputs.values()))+len(inputs[order[0].upper()])
        assert (int(row['copied'])>0)==(via=='copy')
        target=arm.setdefault(via,{})
        for key in ('tx','rx','input','work_bytes','copied','attempts','accepted','receipts','cancelled','errors'):
            target[key]=target.get(key,0)+int(row[key])
    for row in arm.values():
        assert [row[k] for k in ('attempts','accepted','receipts','cancelled','errors','input')]==[6,4,4,2,0,9600]
        row['ticks']=ticks(row['attempts'],row['input'],row['copied'])
    line,=[x for x in log(w19,'contract').splitlines() if x.startswith('COUNT disconnect')]
    assert line=='COUNT disconnect 1 attempts 2 accepted 1 receipts 1 bytes 256 retry 1 stale_rejected 1'
    arm['recovery']=dict(raw=line,content='A',copied=None,ticks_lower_bound=ticks(2,256,None),total=None)
    for group in groups:
        pack=json.loads(log(w26,group))
        assert pack['group']==group and not pack['violations'] and pack['cleaned'] and pack['activation']=='NOT_RUN'
        row=arm['quarantine_'+group]={k:pack[k] for k in ('operations','input_bytes','staged_bytes','imports')}
        row['ticks']=ticks(row['operations'],row['input_bytes'],row['staged_bytes'])
        detail=pack['details']
        if group=='test':assert pack['imports']==1 and detail['withdrawn'] and detail['replay']=='unchanged'
        else:assert pack['imports']==0
        if group=='security':
            assert detail['signed_negatives']==pack['valid_test_signatures']==24 and detail['bad_signatures']==3
            row.update(signed_rejections=24,bad_signatures=3)
    floor=sum(x['ticks'] for k,x in arm.items() if k!='recovery')+arm['recovery']['ticks_lower_bound']
    assert floor==634
    return dict(samples=arm,observations=arm['direct']['accepted']+arm['copy']['accepted']+1,distinct_inputs=len(set(report['content_sha256'].values())),ticks_lower_bound=floor,ticks_total=None)
report['W19_W26_W27']={name:measure(name) for name in ('before','after','rerun')}
before,after,rerun=report['W19_W26_W27'].values()
report['historical_only']=dict(ticks_lower_bound=before['ticks_lower_bound']+after['ticks_lower_bound'],ticks_total=None,
    observations=before['observations']+after['observations'],distinct_inputs=2,credit=0,
    gap='Missing copy observation on both recovery connections. The separate baseline rerun is excluded.')
assert report['historical_only']['ticks_lower_bound']==1268
guard()
encoded=(json.dumps(report,indent=2,sort_keys=True)+'\n').encode()
target=here/'evidence.json'
if target.exists():assert read(target)==encoded
else:
    with target.open('xb') as output:output.write(encoded)
print('Checked',len(history),'groups and',sum(map(len,history.values())),'attempts. Evidence SHA-256',digest(encoded))

