"""Extra W28-REC controller controls. Only touch our newly-created synthetic trial homes."""
import contextlib, ctypes, shutil, sqlite3, sys, time, traceback
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from checkpoint import *
from dispatch import PY,BR
guard()
sys.path.insert(0,str(R/'scaffold/workspace'))
import test_genie as t
import test_genie_notes as n
import test_genie_recovery as x
assert PY==t.PYTHON==Path(sys.executable) and sha(PY)==read(P.parent/'a1/integrity.json')['interpreter']
head=git('rev-parse','HEAD')
def check(home):
    guard()
    assert git('branch','--show-current')==BR and git('rev-parse','HEAD')==head
    assert not git('status','--porcelain','--','scaffold') and home.parent==t.BASE and home.name.startswith('trial-')
    assert home.resolve()==home and not any(os.path.lexists(d/'STOP') for d in (home,home/'state',L/'packets/W28-REC/a1'))
    mem=(ctypes.c_uint64*8)()
    mem[0]=64
    assert ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(mem)) and mem[2]>=8*1024**3
    assert shutil.disk_usage(R).free>64464000000 and shutil.disk_usage('C:/').free>50000000000
    return mem[2]
def clean(home,jid):
    rec,events=x.status(home,jid)
    assert not rec['committed'] and not rec['lease'] and not (home/jid/'saved').exists()
    assert not events.get('genie.accepted') and events.get('pantheon.result_recorded')==1
    return dict(state=rec['state'],generation=rec['generation'],committed=False,held=False,accepted=0,preexisting_pantheon_records=1)
def attr(f):
    assert f.resolve()==f and f.is_file() and f.stat().st_nlink==1
    return [f.stat().st_ino,f.stat().st_size,sha(f)]
def run(case,d):
    with t.profile() as home:
        d['ram']=check(home)
        assert not any(home.iterdir())
        d['profile']=home.name
        jid=d['job']=n.ask(home,'harbor')
        crash,=t.invoke(home,'fault','stale' if case=='collision' else 'before')
        assert crash['exit']==(1 if case=='collision' else 83)
        d['crash']=crash
        seal,=home.glob('files-*/source/receipt.json')
        d['seal']=attr(seal)
        rec,counts=x.status(home,jid)
        assert rec['proposal']['digest']==d['seal'][2] and not counts.get('genie.accepted')
        assert counts['pantheon.result_recorded']==1
        d['before']=dict(staged_pantheon_records=counts['pantheon.result_recorded'],accepted=counts.get('genie.accepted',0))
        check(home)
        if case=='collision':
            conflict=seal.with_name('unpublished-'+d['seal'][2]+'.json')
            with conflict.open('xb') as stream:stream.write(b'private disposable collision sentinel')
            d['sentinel']=attr(conflict)
            t.invoke(home,'cancel',jid,denied='FileExistsError')
            d['refused']=clean(home,jid)
            assert d['refused']['state']=='CANCELLED' and x.status(home,jid)[0]['tombstone']
            assert attr(conflict)==d['sentinel'] and attr(seal)==d['seal']
            check(home)
            # Relocate only the sentinel that this trial just introduced, never a receipt.
            sentinel=home/'hx15-sentinel'
            conflict.rename(sentinel)
            assert t.invoke(home,'withdraw',jid)['state']=='WITHDRAWN'
            assert attr(conflict)==d['seal'] and attr(sentinel)==d['sentinel'] and not seal.exists()
            final,=t.invoke(home,'restart')
            assert final['state']=='WITHDRAWN' and not list(home.rglob('receipt.json'))
            d['after']=clean(home,jid)
        else:
            db=home/jid/'dbos.sqlite'
            assert db.resolve()==db and db.is_relative_to(home) and attr(db)[1]>0
            with contextlib.closing(sqlite3.connect(db)) as c:
                assert c.execute('pragma wal_checkpoint(TRUNCATE)').fetchone()[0]==0
                assert c.execute('select workflow_uuid,status from workflow_status').fetchall()==[(jid,'PENDING')]
            assert not any(db.parent.glob('dbos.sqlite-*'))
            old=d['dbos']=attr(db)
            data=db.read_bytes()
            assert hashlib.sha256(data).hexdigest()==old[2] and old[1]<16*1024**2
            check(home)
            if case=='empty':
                with db.open('r+b') as f:
                    assert f.truncate(0)==0
                reason='missing DBOS recovery state'
            else:
                with contextlib.closing(sqlite3.connect(db)) as c:
                    c.execute('alter table workflow_status rename to hx15_prior')
                    c.execute('create table workflow_status as select * from hx15_prior where 0')
                    c.commit()
                reason='missing DBOS recovery workflow'
            changed=d['injected']=attr(db)
            assert changed[0]==old[0] and changed[2]!=old[2]
            bad,=t.invoke(home,'restart')
            d['restart']=bad
            assert reason in bad['problem'] and bad['exit']!=0 and attr(seal)==d['seal'] and attr(db)==changed
            d['refused']=clean(home,jid)
            check(home)
            assert not any(db.parent.glob('dbos.sqlite-*'))
            with db.open('r+b') as f:
                f.write(data)
                f.truncate()
                f.flush()
                os.fsync(f.fileno())
            assert attr(db)==old
            n.complete(home,jid,action='restart')
            x.proof(home,jid)
            n.evidence(home,jid,'harbor')
            after,=home.rglob('receipt.json')
            assert attr(after)==d['seal'] and after.parent==home/jid/'saved'
            d['after']=dict(state='ACCEPTED',accepted=1,results=1,receipt=attr(after),dbos='SUCCESS',steps=4)
        check(home)
    assert not home.exists()
    d['cleaned']=True
tag,*modes=sys.argv[1:]
assert tag.isalpha() and modes and set(modes)<={'collision','empty','missing'} and len(set(modes))==len(modes)
failed=[]
for case in modes:
    path=P/('extra-'+case+'-'+tag+'.json')
    assert not path.exists()
    start=time.monotonic()
    d=dict(case=case,head=head,utc=datetime.datetime.now(datetime.timezone.utc).isoformat(),pass_check=False)
    try:
        run(case,d)
        d['pass_check']=True
    except Exception as e:
        traceback.print_exc()
        d['error']=str(e)[-280:]
        failed.append(case)
    finally:
        d['seconds']=round(time.monotonic()-start,3)
        publish(path,d)
        print(case,d['pass_check'],flush=True)
print('failed',failed,flush=True)
sys.exit(bool(failed))
