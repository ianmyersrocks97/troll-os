"""Offline fault probes of W28-NOTES functions. No production profile or worker."""
from pathlib import Path
import datetime,os,sys,hashlib,json,time,sqlite3,secrets,contextlib,types
from unittest.mock import patch
root=Path('D:/hive-work/hx-resume-20261213/integration')
py=Path('D:/Plans/hexGenieOS/runtime/python-no-build-s0-02-fix/Scripts/python.exe')
packet=root/'ledger/overseer/packets/HX-MASTER/a1'
out=packet/'faults'
def sha(raw):return hashlib.sha256(raw).hexdigest()
def utc():return datetime.datetime.now(datetime.timezone.utc).isoformat()
def check():
 if any(os.path.lexists(p/'STOP') for p in (root,root/'ledger/overseer',packet,out)):raise SystemExit('STOP')
check()
assert root==Path.cwd()==root.resolve() and out.resolve()==out==Path(__file__).resolve().parent
assert sys.flags.isolated and not sys.flags.optimize and sys.dont_write_bytecode
assert Path(sys.executable)==py
pysha=sha(py.read_bytes())
assert pysha=='21bb438c0d4a6f1f164b9a646f6ee000340185e5871180aec06db8d3f07c0082'
sys.path[:0]=[str(root),str(root/'scaffold/runner')]
from scaffold.workspace import genie
genie.pin(root/'scaffold/runner/test_paired_trial.py','66b0e4405f80d97b705ab780c0082cbf250fdead4d999dae08dbcdf9f9fc70b6')
from scaffold.runner import test_paired_trial as trusted
for n in ['runner/file_primitives.py','runner/stage_receipt.py','durable/executor_bridge.py','durable/executor_dependencies.json','durable/receipt_effect.py']:
 genie.pin(root/'scaffold'/n,trusted.PINS[n])
pins=root/'ledger/overseer/packets/W15/a1/s9-pantheon.json'
genie.pin(pins,'b69231ce7a4957f9825e1a6bcbfcc6b117346c4c02cb92750dc6e641183bed99')
for n,pin in json.loads(pins.read_bytes())['source_pins'].items():genie.pin(genie.OWNER/n,pin)
home=out/('trial-'+secrets.token_hex(4))
check()
trusted.plain(out)
trusted.create_home(home)
trusted.plain(home)
env=trusted.environment(home)
os.environ.clear()
os.environ.update(env)
os.chdir(home)
sys.pycache_prefix=str(home/'pycache')
denied=[];verifier=[False,0]
def audit(event,args):
 if event.startswith(('socket.','subprocess.','os.spawn','os.exec','os.system','os.startfile')):
  denied.append(event);raise PermissionError('network or process denied')
 def confined(path):
  check()
  if isinstance(path,int):return
  path=Path(path).resolve()
  if not path.is_relative_to(home):
   denied.append(event);raise PermissionError('outside synthetic profile')
 if event=='open' and not isinstance(args[0],int):
  if args[2] & (os.O_CREAT|os.O_WRONLY|os.O_RDWR|os.O_APPEND|os.O_TRUNC):confined(args[0])
  name=str(args[0]).lower().replace('\\','/')
  if '/hx-master/a1/fixtures/' in name or '/runtime/w28-genie/' in name or '/holdout' in name or '/.env' in name:
   denied.append('forbidden read');raise PermissionError('forbidden read')
  if verifier[0] and name.endswith('/pantheon-verifiers.yaml'):
   verifier[1]+=1;raise PermissionError('simulated missing registry')
 if event in ('os.remove','os.mkdir','os.rmdir','os.rename','os.link','os.symlink','os.chmod','os.truncate','os.utime'):
  confined(args[0])
  if event in ('os.rename','os.link','os.symlink'):confined(args[1])
 if event=='sqlite3.connect' and args[0]!=':memory:':
  p=str(args[0])
  if p.startswith('file:'):
   assert p.startswith(home.as_uri()+'/hive-readonly-') and p.endswith('?mode=ro')
  else:confined(p)
sys.addaudithook(audit)
with (home/'policy.yaml').open('xb') as f:f.write(b'policy_version: 1\n')
from scaffold.runner.file_primitives import FileHost
host=FileHost(home)
from scaffold.durable import genie_notes as binding,genie_workflow as wf
from scaffold.runner import genie_notes as notes
from hive import pantheon_verification as verification
from hive.storage import Fenced
journey=binding.connect(home,host,True)
assert isinstance(journey,binding.Notes)
def write(name,data):
 check()
 with (home/name).open('x',encoding='utf8') as f:json.dump(data,f,indent=2)
results=[]
def record(name,kind,**facts):
 check()
 results.append(dict(name=name,kind=kind,utc=utc(),**facts))
 with (home/'events.jsonl').open('a',encoding='utf8') as f:f.write(json.dumps(results[-1])+'\n')
 print(name,flush=True)
def reject(fn,exc,msg=''):
 check()
 try:fn()
 except exc as e:
  assert msg in str(e),(msg,type(e).__name__,str(e)[:180])
  return dict(exception=type(e).__name__,reason='stale owner rejected' if isinstance(e,Fenced) else str(e)[:160])
 raise AssertionError('operation unexpectedly succeeded')
# A replacement in-memory source map only. No access to master fixtures or any owner inputs.
raw={'fault-A.txt':b'route red\nshared marker\n','fault-B.txt':b'route blue\nshared marker\n'}
name='harbor-compare'
notes.SOURCES={name:[(k,sha(v)) for k,v in raw.items()]}
def from_memory(p):
 assert p.parent==root and p.name in raw
 return raw[p.name]
notes.read=from_memory
write('sources.json',dict(scope='in-memory synthetic substitution only',inputs=notes.SOURCES[name],modules={str(p.relative_to(root)):sha(p.read_bytes()) for p in (*wf.APP,Path(binding.__file__),Path(notes.__file__),Path(__file__))},python=pysha,head=sys.argv[1],branch=sys.argv[2],started=utc()))
def submit():
 check()
 return genie.command(journey,['ask','harbor',notes.QUESTION])
ack=submit()
jid=ack['job'];key='genie/'+jid;delivery='delivery/'+jid
duplicate=submit()
assert ack==dict(job=jid,duplicate=False) and duplicate==dict(job=jid,duplicate=True) and journey.ids()==[jid]
initial=journey.get(jid)
assert initial['state']=='QUEUED' and not initial['committed']
record('duplicate','real Pantheon submission and SQLite',job=jid,events=initial['event_cursor'],duplicate=duplicate)
with genie.exclusive(home):
 def collide():
  with genie.exclusive(home):raise AssertionError('double controller')
 denial=reject(collide,ValueError,'controller busy')
with genie.exclusive(home):pass
record('owner lock','real same-process Windows byte-range contention and release',**denial)
with journey.store() as s:
 assert s.db.execute('PRAGMA journal_mode').fetchone()[0]=='wal'
 s.db.execute('PRAGMA busy_timeout=60')
 with contextlib.closing(sqlite3.connect(journey.state/'hive.sqlite3',isolation_level=None)) as blocker:
  check();blocker.execute('BEGIN IMMEDIATE')
  try:
   refusal=reject(lambda:journey.update(initial,'CLAIMED','continue DBOS'),sqlite3.OperationalError,'locked')
   assert s.get(key)==initial and s.event_head(delivery)==initial['event_cursor']
  finally:blocker.rollback()
assert journey.get(jid)==initial
first=journey.claim(initial)
assert first['generation']==1
record('locked database','real second SQLite writer, test connection busy_timeout=60 ms, no full controller retry',**refusal,after_release=first['state'],attempt=first['attempt'])
illegal=reject(lambda:journey.update(first,'ACCEPTED','open'),ValueError,'illegal transition')
with journey.store() as s:
 assert list(s.iter_events(delivery))[-1]['event_type']=='genie.refused' and journey.get(jid)==first
record('illegal early acceptance','real Store refusal and evidence event',**illegal)
second=journey.claim(first)
assert second['generation']==2 and second['attempt']==2
saved=home/jid/'saved'
stale=reject(lambda:journey.commit(first,{},None),ValueError,'stale lease')
stale_update=reject(lambda:journey.update(first,'STAGED','publish'),Fenced)
assert journey.fence(second)==second and not saved.exists()
record('superseded lease','real claim, commit entry fence, Store generation write rejection',old=first['generation'],current=second['generation'],publication=stale,update=stale_update)
for clock in ['monotonic','time']:
 proxy=types.SimpleNamespace(monotonic=time.monotonic,time=time.time)
 setattr(proxy,clock,lambda:second['lease']['until' if clock=='monotonic' else 'wall_until']+1)
 with patch.object(wf,'time',proxy):
  failure=reject(lambda:journey.fence(second),ValueError,'stale lease')
 assert journey.fence(second)==second
 record('expired '+clock,'in-process clock injection only, no sleep or clock modification',**failure)
with journey.store() as s:
 check();s.db.execute('BEGIN IMMEDIATE')
 try:
  s.set(key,dict(second,checkpoint='torn'))
  denial=reject(lambda:journey.get(jid),ValueError,'checkpoint missing or torn')
 finally:s.db.rollback()
assert journey.get(jid)==second
record('torn checkpoint','real private SQLite KV/projection mismatch injected in one transaction, rollback and fresh Store read',**denial,restored=True)
assert verification.describe_verifier(notes.CHECK)['status']=='active'
verifier[0]=True
try:denial=reject(lambda:verification.describe_verifier(notes.CHECK),verification.VerificationError,'unreadable')
finally:verifier[0]=False
assert verifier[1]==1 and verification.describe_verifier(notes.CHECK)['status']=='active'
record('missing S05 registry','in-process selective read denial at native registry only',**denial)
missing=reject(lambda:journey.accepted(second),ValueError,'S05 acceptance unavailable')
record('no native verdict','real unranked job rejected by Journey.accepted',**missing)
# Inject no verdicts in an otherwise ready view. No worker, native approval, receipt or publication.
placeholder=dict(bound=True,binding=dict(intent_id=second['spec']['intent']),canonical=dict(state='VERIFIED',cursor=2),stale=False,problems=[],acceptance=dict(met=True,verified=True),result=True,verification=dict(checks=[]))
with patch.object(journey,'view',return_value=placeholder):
 refusal=reject(lambda:journey.accepted(second),ValueError,'S05 verdict unavailable')
record('missing verdicts','unit injection of otherwise ready view with zero checks',**refusal)
# Only enter staging with a synthetic upstream result. Fail before seal, never write a PASS receipt.
rows=notes.evidence(name,jid)['citations']
with patch.object(journey,'accepted',return_value=(rows,{})):
 refusal=reject(lambda:journey.stage(second,'disk'),OSError,'injected disk full')
folder=home/('files-'+jid[3:])/'source'
members=sorted(p.name for p in folder.iterdir())
assert members==['evidence.json','report.md'] and not saved.exists()
rec=journey.get(jid)
assert not rec['committed'] and 'proposal' not in rec and rec['state']=='CLAIMED'
record('disk full during staging','native stage disk branch with injected acceptance input and OSError(28), real scoped writes, no resource exhaustion',**refusal,remaining=members,checkpoint=rec['checkpoint'])
denial=reject(lambda:journey.reopen(jid),ValueError,'output unavailable')
record('partial output hidden','real reopen after partial staging',**denial)
before=journey.get(jid)
with patch.object(wf,'version',return_value='a'*64):
 version_refusal=reject(lambda:journey.claim(before),ValueError,'workflow or capability version changed')
assert journey.get(jid)==before
record('new application identity','injected version digest on active job. No crash or new workflow started',**version_refusal)
assert all(rec['stages'][folder.parent.name][n]==sha((folder/n).read_bytes()) for n in members)
cancel=genie.command(journey,['cancel',jid])
assert cancel['state']=='CANCELLED' and not cancel['preserved']
assert sorted(cancel['removed'])==['evidence.json','report.md','step-1.input.json','step-2.input.json']
assert not list(folder.iterdir()) and not list((home/('inputs-'+name)).iterdir())
reject(lambda:journey.fence(second),ValueError,'stale lease')
denial=reject(submit,ValueError,'cancelled or withdrawn')
assert journey.ids()==[jid] and journey.get(jid)['tombstone']
record('cancel partial stage','real command, Task Control, purge and refusal of duplicate submission',removed=sorted(cancel['removed']),repeat=denial)
withdraw=genie.command(journey,['withdraw',jid])
assert withdraw['state']=='WITHDRAWN' and not withdraw['preserved'] and not withdraw['removed']
assert genie.command(journey,['withdraw',jid])==withdraw
assert not saved.exists() and not journey.get(jid)['committed']
record('withdrawal after cancellation','real tombstone, repeat withdrawal of same synthetic job. No index or memory zero-hit proof.',state=withdraw['state'])
pending=home/('pending-'+sha(b'complete'))
with pending.open('xb') as f:f.write(b'com')
denial=reject(lambda:wf.create(home/'recovery.txt',b'complete',check),ValueError,'torn private write')
assert pending.read_bytes()==b'com' and not (home/'recovery.txt').exists()
record('torn private file','real partial temporary file detected and preserved',**denial)
with journey.store() as s:
 events=[e['event_type'] for e in s.iter_events(delivery)]
 assert 'genie.accepted' not in events and not saved.exists() and not list(home.rglob('receipt.json'))
 assert s.db.execute('PRAGMA quick_check').fetchone()[0]=='ok'
 assert not denied
write('findings.json',dict(utc=utc(),head=sys.argv[1],branch=sys.argv[2],profile=home.name,job=jid,probes=results,store_events=events,published=False,blocked_effects=denied,store_check='ok',scope='Developer probes only. No production controller boot, DBOS execution, ranking, inference, live host sleep, reboot or automatic recovery. No G1 verdict. Synthetic in-memory source map and reader, selective injections identified per probe. Audit hooks are process-level only.',next_action='Independent full controller recovery tests after storage and verifier faults, with actual isolated ranking, workflow and restart.'))
print(home.name,len(results),flush=True)