"""Observe the real entry point. Query receipts by identity, never drain unresolved work."""
import os,sys,json,pathlib,subprocess,sqlite3,hashlib,tempfile,time
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from checkpoint import *
guard()
assert sha(Path(sys.executable))==read(P.parent/'a1/integrity.json')['interpreter']
sys.path.insert(0,str(R/'scaffold/workspace'))
import test_genie as t
app=R/'scaffold/workspace/genie.py'
base=R/'runtime/w28-genie'
assert Path(sys.executable)==t.PYTHON and base.resolve()==base
before=read(P/'resume.json')['previous']
notes=base/'notes'
def verify():
    for job in before:
        path=notes/job['workflow'][0]
        assert sorted(job['saved'])==sorted([[p.name,sha(p)] for p in (path/'saved').iterdir()])
        db=path/'dbos.sqlite'
        assert sha(db)==job['db']
        with sqlite3.connect(db.as_uri()+'?immutable=1&mode=ro',uri=True) as c:
            assert c.execute('select status from workflow_status').fetchall()==[('SUCCESS',)]
verify()
with t.profile() as home:
    assert home.resolve()==home and home.parent==base
    env={k:str(home) for k in ['USERPROFILE','HOME','TEMP','TMP','APPDATA','LOCALAPPDATA']}
    env.update(SYSTEMROOT='C:\\Windows',WINDIR='C:\\Windows',SYSTEMDRIVE='C:',PATH=str(t.PYTHON.parent)+r';C:\Windows\System32',DO_NOT_TRACK='1',OTEL_SDK_DISABLED='true',DBOS_DISABLE_TELEMETRY='true')
    result=[]
    def run(*args):
        guard()
        assert not any(os.path.lexists(p/'STOP') for p in (notes,notes/'state',home,home/'state'))
        start=time.monotonic()
        cmd=[str(t.PYTHON),'-IB',str(app),*args]
        r=subprocess.run(cmd,cwd=R,env=env,capture_output=True,timeout=100)
        row=dict(args=args,exit=r.returncode,elapsed=time.monotonic()-start,stdout_sha256=hashlib.sha256(r.stdout).hexdigest(),stderr_sha256=hashlib.sha256(r.stderr).hexdigest())
        result.append(row)
        if r.returncode:
            row['failure']=r.stderr.decode('utf8','replace')[-220:]
            return None
        return json.loads(r.stdout)
    try:
        st=run('notes','status')
        assert st and {x['job'] for x in st if x['state']=='ACCEPTED'}=={x['workflow'][0] for x in before} and len(st)==5, 'unreconciled'
        rec=run('notes','restart')
        assert len(rec)==5 and all(x['state']=='ACCEPTED' for x in rec)
        for job in before:
            jid=job['workflow'][0]
            assert run('notes','open',jid)['job']==jid
        verify()
        q='Return only the verification word AMBER followed by the number 56.'
        answer=run('_trial',home.name,'infer',q)
        assert answer is None and result[-1]['exit']==1 and 'ValueError: use desk, submit' in result[-1]['failure']
        with sqlite3.connect((home/'state/hive.sqlite3').as_uri()+'?mode=ro',uri=True) as c:
            assert c.execute('select count(*) from jobs').fetchone()[0]==0
        print('Five independent reopens, all hashes equal. CPU request refused:',result[-1]['failure'])
    finally:
        publish(P/('controller-'+sys.argv[1]+'.json'),dict(head=git('rev-parse','HEAD'),source=sha(app),calls=result))
