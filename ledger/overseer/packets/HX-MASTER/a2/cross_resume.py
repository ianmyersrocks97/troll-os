"""Stop a synthetic job before publication, then reconcile across reviewed source revisions."""
from pathlib import Path
import os,sqlite3,re,tempfile,sys,hashlib,contextlib
sys.path.insert(0,str(Path(__file__).resolve().parent))
from checkpoint import *
guard()
sys.path.insert(0,str(R/'scaffold/workspace'))
import test_genie as t
import test_genie_notes as tn
assert Path(sys.executable)==t.PYTHON and sha(t.PYTHON)==read(P.parent/'a1/integrity.json')['interpreter']
base=t.BASE
assert base.resolve()==base and base.is_dir() and not git('status','--porcelain','--','scaffold','os-image')
target='b262ce80e879b3d187d669695bd8ebee7dd323b0fc70558deab04470294c1c17'
mode,label=sys.argv[1:]
assert mode in ('recover','verify') and re.fullmatch('[a-z]',label)
output=P/('cross-'+mode+'-'+label+'.json')
assert not output.exists() and not (L/'packets/W28-REC/a1/STOP').exists()
def check():
    guard()
    assert home.resolve()==home and home.parent==base and re.fullmatch(r'trial-[a-z0-9_]{8}',home.name)
    assert not any(os.path.lexists(p/'STOP') for p in [home,home/'state'])
def run(*args):
    check()
    return t.invoke(home,*args)
def snapshot():
    check()
    with contextlib.closing(sqlite3.connect((home/'state/hive.sqlite3').as_uri()+'?mode=ro',uri=True)) as c:
        assert c.execute('pragma integrity_check').fetchall()==[('ok',)]
        doc=json.loads(c.execute('select value from kv where key=?',('genie/'+job,)).fetchone()[0])
        events=dict(c.execute('select state,count(*) from events where job_id in (?,?) group by state',(job,'delivery/'+job)))
    database=home/job/'dbos.sqlite'
    with contextlib.closing(sqlite3.connect(database.as_uri()+'?mode=ro',uri=True)) as c:
        assert c.execute('pragma integrity_check').fetchall()==[('ok',)]
        wf,=c.execute('select workflow_uuid,name,application_version,status,recovery_attempts from workflow_status').fetchall()
        operations=c.execute('select function_id,function_name from operation_outputs order by function_id').fetchall()
    assert wf[0]==job and wf[2]==doc['spec']['application']==target
    assert not doc.get('lease')
    saved=home/job/'saved'
    return dict(wf=list(wf),db=sha(database),operations=[list(x) for x in operations],events=events,
                attempt=doc['attempt'],state=doc['state'],proposal=doc['proposal'],generation=doc['generation'],
                committed=doc['committed'],saved={f.name:[sha(f),f.stat().st_ino,f.stat().st_mtime_ns] for f in saved.iterdir()} if saved.is_dir() else {})
revision=git('rev-parse','HEAD')
source=R/'scaffold/durable/genie_workflow.py'
obs=dict(revision=revision,workflow_source=sha(source),mode=mode)
try:
    if mode=='stage':
        home=Path(tempfile.mkdtemp(dir=base,prefix='trial-'))
        check()
        obs['trial']=home.name
        job=obs['job']=tn.ask(home,'harbor')
        assert run('ask','harbor',tn.QUESTION)==dict(job=job,duplicate=True)
        row,=run('fault','before')
        obs['crash']=row
        assert row['exit']==83 and row['state']=='STAGED' and row['job']==job
        snap=obs['snapshot']=snapshot()
        assert not snap['saved'] and not snap['committed'] and snap['wf'][3]=='PENDING'
        assert not snap['events'].get('genie.accepted') and len(snap['operations'])==3
    else:
        start=read(P/'cross-stage-a.json')
        assert start['passed'] and start['workflow_source']!=sha(source)
        home=base/start['trial'];job=start['job']
        obs.update(trial=home.name,job=job)
        snap=obs['before']=snapshot()
        prior=start if mode!='verify' else read(P/'cross-recover-b.json')
        if mode=='recover':
            assert read(P/'cross-recover-a.json')['result']['problem']=='ValueError invalid snapshot'
            wanted=dict(prior['snapshot'],attempt=2,generation=2,state='CLAIMED')
            wanted['events']=dict(wanted['events'])
            wanted['events']['genie.claimed']+=2
            assert snap==wanted and snap['wf'][4]==1 and not snap['committed']
        else:
            assert snap==prior['snapshot']
        row,=run('restart')
        obs['result']=row
        if mode=='refuse':
            assert row==dict(job=job,state='unavailable',problem='workflow or capability version changed')
            assert snapshot()==snap
        else:
            assert row['state']=='ACCEPTED' and row['attempts']==3
            done=obs['snapshot']=snapshot()
            assert done['wf'][3]=='SUCCESS' and len(done['operations'])==4
            assert done['proposal']==start['snapshot']['proposal'] and done['generation']==3 and done['wf'][4]==2
            assert done['events']['genie.accepted']==done['events']['pantheon.result_recorded']==1
            assert done['committed'] and len(done['saved'])==5 and done['saved']['receipt.json'][0]==done['proposal']['digest']
            assert run('ask','harbor',tn.QUESTION)==dict(job=job,duplicate=True)
            tn.evidence(home,job,'harbor')
            assert snapshot()==done and (mode!='verify' or done==snap)
            assert len(list(home.rglob('receipt.json')))==1
    obs['passed']=True
    print(mode,job,revision,'PASS')
finally:
    publish(output,obs)
