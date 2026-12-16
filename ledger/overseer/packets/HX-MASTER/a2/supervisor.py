"""Crash only a fresh, explicitly owned controller job tree after a persisted DBOS step."""
from pathlib import Path
import sys,os,sqlite3,contextlib,msvcrt,time,shutil,tempfile,ctypes,re
sys.path.insert(0,str(Path(__file__).resolve().parent))
from checkpoint import *
from dispatch import PY,BR
guard()
assert sys.executable==str(PY) and sha(PY)==read(P.parent/'a1/integrity.json')['interpreter']
assert git('branch','--show-current')==BR and not git('status','--porcelain','--','scaffold')
sys.path[:0]=[str(R/'scaffold/workspace'),str(R/'scaffold/runner'),str(R)]
import test_genie as t
import test_genie_notes as n
import processes
tag,=sys.argv[1:]
assert re.fullmatch('[a-z]',tag)
base=P/('supervisor-'+tag)
report=base.with_suffix('.json')
assert all(not base.with_suffix(ext).exists() for ext in ['.json','.out','.err'])
obs=dict(head=git('rev-parse','HEAD'),controller=sha(t.APP),runner=sha(Path(processes.__file__)),utc=datetime.datetime.now(datetime.timezone.utc).isoformat())
def clear():
    return not any(os.path.lexists(d/'STOP') for d in [R,L,P,home,home/'state',R/'profile',R/'profile/state',L/'packets/W28-REC/a1'])
def measure():
    stats=(ctypes.c_uint64*8)()
    stats[0]=64
    assert ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(stats)) and stats[2]>8*1024**3
    assert shutil.disk_usage(R).free>64464000000 and shutil.disk_usage('C:/').free>50000000000
    return stats[2]
def system():
    with contextlib.closing(sqlite3.connect(db.as_uri()+'?mode=ro',uri=True,timeout=.05)) as c:
        rows=c.execute('SELECT workflow_uuid,status,application_version,recovery_attempts FROM workflow_status').fetchall()
        ops=c.execute('SELECT function_id,function_name FROM operation_outputs ORDER BY function_id').fetchall()
        return dict(workflows=rows,operations=ops)
def delivery():
    with contextlib.closing(sqlite3.connect((home/'state/hive.sqlite3').as_uri()+'?mode=ro',uri=True)) as c:
        row=json.loads(c.execute('SELECT value FROM kv WHERE key=?',('genie/'+jid,)).fetchone()[0])
        counts=dict(c.execute('SELECT state,COUNT(*) FROM events WHERE job_id IN (?,?) GROUP BY state',
                              (jid,'delivery/'+jid)))
    return dict(state=row['state'],generation=row['generation'],lease_present=bool(row['lease']),committed=row['committed'],events=counts)
def barrier():
    if not clear():return 'STOP'
    measure()
    try:s=system()
    except sqlite3.OperationalError:return None
    if not s['workflows']:return None
    row,=s['workflows']
    assert row[0]==jid
    if row[1]=='PENDING' and s['operations']:
        obs['barrier']=s
        return 'POWER_LOSS_SIMULATION'
    return None
def saved():
    return {p.name:(sha(p),p.stat().st_ino,p.stat().st_mtime_ns) for p in (home/jid/'saved').iterdir()}
try:
    obs['available_ram_before']=measure()
    assert t.BASE.resolve()==t.BASE
    home=Path(tempfile.mkdtemp(dir=t.BASE,prefix='trial-'))
    assert clear() and home.resolve()==home and home.parent==t.BASE
    obs['trial']=home.name
    jid=obs['workflow_id']=n.ask(home,'orchard')
    db=home/jid/'dbos.sqlite'
    assert clear() and not db.stat().st_size and not (home/jid/'saved').exists()
    env=dict(SYSTEMROOT=r'C:\Windows',WINDIR=r'C:\Windows',SYSTEMDRIVE='C:',PATH=str(PY.parent)+r';C:\Windows\System32',
             DBOS_DISABLE_TELEMETRY='true',DO_NOT_TRACK='1',OTEL_SDK_DISABLED='true')
    env.update(dict.fromkeys(['TEMP','TMP','APPDATA','LOCALAPPDATA','USERPROFILE','HOME'],str(home)))
    cmd=[str(PY),'-IB',str(t.APP),'_trial',home.name,'drain']
    outcome=obs['run']=processes.owned_run(cmd,R,env,'',base.with_suffix('.out'),base.with_suffix('.err'),120,barrier)
    print('own tree',outcome['stop_reason'],outcome['elapsed_seconds'],flush=True)
    assert outcome['stop_reason']=='POWER_LOSS_SIMULATION' and clear()
    # Windows releases the separate supervisor and worker locks when their handles close.
    with (home/'owner.lock').open('r+b',buffering=0) as lock:
        msvcrt.locking(lock.fileno(),msvcrt.LK_LOCK,2)
        obs['both_locks_released']=True
        msvcrt.locking(lock.fileno(),msvcrt.LK_UNLCK,2)
    prior=obs['after_death']=system()
    rec=obs['delivery_before']=delivery()
    assert prior['workflows']==obs['barrier']['workflows'] and prior['workflows'][0][1]=='PENDING'
    assert not rec['committed'] and rec['lease_present'] and rec['generation']==1 and not rec['events'].get('genie.accepted')
    assert not (home/jid/'saved').exists()
    guard();assert clear()
    r,=t.invoke(home,'restart')
    obs['resumed']=r
    assert r['job']==jid and r['state']=='ACCEPTED' and r['attempts']==2,r
    n.evidence(home,jid,'orchard')
    final=obs['after_restart']=system()
    rec=obs['delivery_after']=delivery()
    assert len(final['workflows'])==1 and final['workflows'][0]==(jid,'SUCCESS',prior['workflows'][0][2],2)
    assert final['operations']==list(enumerate(['execute.<locals>.'+s for s in ('rank','rank','seal','deliver')],1))
    assert rec['committed'] and not rec['lease_present'] and rec['generation']==2
    assert rec['events']['genie.accepted']==rec['events']['pantheon.result_recorded']==1
    seal=obs['saved']=saved()
    assert clear() and t.invoke(home,'ask','orchard',n.QUESTION)==dict(job=jid,duplicate=True)
    n.complete(home,jid,action='restart')
    assert t.invoke(home,'open',jid)['job']==jid and saved()==seal and len(list(home.rglob('receipt.json')))==1
    assert system()==final and delivery()==rec
    obs['pass_check']=True
    print('PASS whole owned process tree only. Not an OS reboot, host sleep or physical power loss.')
finally:
    publish(report,obs)
