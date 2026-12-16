"""Raw observation of disposable Notes journeys. Fail each case independently, never replay on a live home."""
import sqlite3,contextlib,time,sys,ctypes,shutil
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from checkpoint import *
from dispatch import PY
guard()
sys.path.insert(0,str(R/'scaffold/workspace'))
import test_genie as t
import test_genie_notes as n
assert PY==t.PYTHON==Path(sys.executable) and sha(PY)==read(P.parent/'a1/integrity.json')['interpreter']
rev=git('rev-parse','HEAD')
def check():
    guard()
    assert not os.path.lexists(L/'packets/W28-REC/a1/STOP')
    assert git('rev-parse','HEAD')==rev and not git('status','--porcelain','--','scaffold')
    mem=(ctypes.c_uint64*8)();mem[0]=64
    assert ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(mem)) and mem[2]>8*(1024**3)
    assert shutil.disk_usage(R).free>64464000000 and shutil.disk_usage('C:/').free>50000000000
    return mem[2]
def snapshot(home,job):
    def ro(f):return contextlib.closing(sqlite3.connect(f.as_uri()+'?mode=ro',uri=True))
    db=home/job/'dbos.sqlite'
    with ro(home/'state/hive.sqlite3') as con:
        assert con.execute('pragma integrity_check').fetchall()==[('ok',)]
        events=dict(con.execute('select state,count(*) from events where job_id in (?,?) group by state',(job,'delivery/'+job)))
        j=json.loads(con.execute('select value from kv where key=?',('genie/'+job,)).fetchone()[0])
    with ro(db) as con:
        flow=con.execute('select workflow_uuid,status,application_version,recovery_attempts from workflow_status').fetchall() if con.execute("select 1 from sqlite_master where name='workflow_status'").fetchall() else []
    assert len(flow)<=1 and all(row[0]==job and row[2]==j['spec']['application'] for row in flow)
    return dict(dbos=flow,state=j['state'],attempt=j['attempt'],generation=j['generation'],committed=j['committed'],
                leased=bool(j['lease']),events=events,saved=(home/job/'saved').exists(),stage_receipts=len(list(home.glob('files-*/source/receipt.json'))))
cases={'pressure':'insufficient headroom','disk':'injected disk full','invalid':'active HTML','verifier':'S05','locked':'locked'}
def exercise(mode,d):
    with t.profile() as home:
        d['home']=home.name
        job=d['workflow_id']=n.ask(home,'harbor')
        before=d['submitted']=snapshot(home,job)
        assert not before['dbos'] and not before['committed']
        check()
        if mode=='locked':
            with contextlib.closing(sqlite3.connect(home/'state/hive.sqlite3')) as writer:
                writer.execute('begin immediate')
                try:t.invoke(home,'restart',denied='locked')
                finally:writer.rollback()
            assert snapshot(home,job)==before
        else:
            crash,=t.invoke(home,'fault',mode)
            d['fault']=crash
            print(mode,crash,flush=True)
            assert crash['exit']==1 and cases[mode].lower() in str(crash.get('problem')).lower()
        snap=d['observed']=snapshot(home,job)
        assert not snap['committed'] and not snap['saved'] and not snap['events'].get('genie.accepted') and not snap['leased']
        check()
        if mode in ('pressure','locked'):
            n.complete(home,job,action='restart')
            n.evidence(home,job,'harbor')
            final=d['recovered']=snapshot(home,job)
            assert len(final['dbos'])==1 and final['dbos'][0][1]=='SUCCESS' and final['events']['genie.accepted']==1
        else:
            assert t.invoke(home,'cancel',job)['state']=='CANCELLED'
            final,=t.invoke(home,'restart')
            assert final['state']=='CANCELLED'
            end=d['cancelled']=snapshot(home,job)
            assert not end['saved'] and not end['committed'] and not end['leased'] and not end['events'].get('genie.accepted')
    assert not home.exists()
tag,*modes=sys.argv[1:]
assert tag.isalpha() and set(modes)<=cases.keys() and len(set(modes))==len(modes)
out=P/('faults-'+tag+'.jsonl')
failed=[]
with out.open('x',encoding='utf8') as f:
    for mode in modes or cases:
        start=time.monotonic()
        d=dict(revision=rev,utc=datetime.datetime.now(datetime.timezone.utc).isoformat(),mode=mode,ram_before=check(),pass_check=False)
        try:
            exercise(mode,d)
            d['pass_check']=True
        except Exception as e:
            import traceback
            traceback.print_exc()
            d['failure']=type(e).__name__+': '+str(e)[-360:]
            failed.append(mode)
        finally:
            d['seconds']=time.monotonic()-start
            print(json.dumps(d),file=f,flush=True)
            os.fsync(f.fileno())
        check()
print('failed',failed)
sys.exit(bool(failed))
