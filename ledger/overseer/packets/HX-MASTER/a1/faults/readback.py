"""Read sealed synthetic evidence in a fresh process, without importing Genie."""
from pathlib import Path
import datetime,sys,hashlib,sqlite3,json,os,contextlib
root=Path('D:/hive-work/hx-resume-20261213/integration')
packet=root/'ledger/overseer/packets/HX-MASTER/a1'
out=packet/'faults'
py=Path('D:/Plans/hexGenieOS/runtime/python-no-build-s0-02-fix/Scripts/python.exe')
def check():
 assert Path.cwd()==root==root.resolve() and out.resolve()==out
 if any(os.path.lexists(p/'STOP') for p in (root,root/'ledger/overseer',packet,out)):raise SystemExit('STOP')
def raw(p):
 check()
 assert p.is_file() and p.resolve()==p
 return p.read_bytes()
def sha(p):return hashlib.sha256(raw(p)).hexdigest()
def j(p):return json.loads(raw(p))
check()
assert sys.flags.isolated and not sys.flags.optimize and sys.dont_write_bytecode
assert Path(sys.executable)==py and sha(py)=='21bb438c0d4a6f1f164b9a646f6ee000340185e5871180aec06db8d3f07c0082'
first=out/'trial-f4ee9ab2'
last=out/'trial-21e3b5b3'
src=j(last/'sources.json')
report=j(last/'findings.json')
assert report['profile']==last.name and src['head']==report['head']=='36eb1d9b34e229736972b3d5a0a1ad9fb33aead4'
for p,h in src['modules'].items():assert sha(root/p)==h
assert len(report['probes'])==17 and report['probes']==[json.loads(l) for l in raw(last/'events.jsonl').splitlines()]
def db_read(home):
 db=home/'state/hive.sqlite3'
 check()
 assert db.resolve()==db and not any(Path(str(db)+ext).exists() for ext in ['-wal','-shm','-journal'])
 with contextlib.closing(sqlite3.connect(db.as_uri()+'?mode=ro&immutable=1',uri=True)) as s:
  assert s.execute('PRAGMA integrity_check').fetchone()[0]=='ok'
  [(key,record)]=s.execute("SELECT key,value FROM kv WHERE key LIKE 'genie/%'").fetchall()
  r=json.loads(record);jid=r['job']
  assert key=='genie/'+jid
  assert not r['committed'] and r['artifact'] is None and 'proposal' not in r
  assert not (home/jid/'saved').exists() and not list(home.rglob('receipt.json'))
  assert (home/jid/'dbos.sqlite').stat().st_size==0
  assert s.execute("SELECT COUNT(*) FROM events WHERE state IN ('genie.accepted','pantheon.result_recorded')").fetchone()[0]==0
  events=s.execute('SELECT seq,state,detail FROM events WHERE job_id=? ORDER BY seq',('delivery/'+jid,)).fetchall()
  prev=None
  for seq,state,details in events:
   e=json.loads(details)
   assert e['event_type']==state
   if e.get('evidence_only'):continue
   assert e['before_ref']==prev
   prev=e['after_ref']
   f=home/'state'/prev
   assert f.resolve().is_relative_to(home/'state/artifacts') and sha(f)==f.stem
   snapshot=j(f);snapshot['event_cursor']=seq
  assert snapshot==r
  files=home/('files-'+jid[3:])/'source'
  left=sorted(f.name for f in files.iterdir())
  assert all(sha(files/n)==r['stages'][files.parent.name][n] for n in left)
  return dict(profile=home.name,job=jid,sqlite_sha256=sha(db),integrity='ok',final_state=r['state'],attempt=r['attempt'],generation=r['generation'],published=False,stored_proposal=False,trace=[x[1] for x in events],remaining_stage_files=left,accepted_event_count=0)
a,b=db_read(first),db_read(last)
assert a['remaining_stage_files']==['evidence.json','report.md'] and a['final_state']=='CLAIMED'
assert not b['remaining_stage_files'] and b['final_state']=='WITHDRAWN' and b['trace']==report['store_events']
assert report['job']==b['job'] and report['published']==False
check()
result=dict(utc=datetime.datetime.now(datetime.timezone.utc).isoformat(),work='W28-NOTES scoped P1 fault probes',implementation='3caa9091ed207cf71159592379d4ba93cc625a4c',tested_head=src['head'],branch=src['branch'],workdir=str(root),disposition='EXTEND isolated developer evidence only',status='NOT_RUN',status_scope='Full controller recovery and G1. No independent acceptance.',developer_checks=17,verified_readback=['Current Genie and probe source SHA-256s match the run.','Two private stores passed SQLite integrity_check in a new process using mode=ro and immutable=1.','Delivery history after_ref digests, before_ref links and reconstructed final states verified directly. Both DBOS placeholders empty. No saved outputs, PASS receipts, native result events or acceptance events.'],previous_attempt=dict(observed=a,failure='probe.py line 172 incorrectly expected only evidence.json during injected ENOSPC. The renderer also staged report.md first. Both files match the saved stage manifest. probe2.py corrected the assertion and tested cancellation in a new profile. No product edits.'),completed_probe=b,details=report,commands=['git rev-parse --show-toplevel','git rev-parse HEAD','git branch --show-current','git merge-base --is-ancestor 3caa9091ed207cf71159592379d4ba93cc625a4c HEAD','git diff --name-only 3caa9091ed207cf71159592379d4ba93cc625a4c HEAD -- scaffold',"$py='"+py.as_posix()+"'","$out='"+out.relative_to(root).as_posix()+"'",'Get-FileHash -LiteralPath $py','& $py -IB "$out/probe.py" (git rev-parse HEAD) (git branch --show-current)','& $py -IB "$out/probe2.py" (git rev-parse HEAD) (git branch --show-current)','& $py -IB "$out/readback.py"'],limits='Pinned interpreter. Runner host and Pantheon source pins checked. Unit scope excludes complete production boot preflight, OS-level network enforcement, actual sleep and controller restart. Python audit hook blocked any network or child process request. No application settings or physical resources altered. No model traffic. No clean shutdown or recovery claim based on synthetic data.',artifacts={p.relative_to(out).as_posix():sha(p) for p in (out/'probe.py',out/'probe2.py',out/'readback.py',first/'events.jsonl',first/'sources.json',last/'sources.json',last/'events.jsonl',last/'findings.json')})
check()
with (out/'result.json').open('x',encoding='utf8') as f:json.dump(result,f,indent=2)
print('readback',len(report['probes']),a['final_state'],b['final_state'],sha(out/'result.json'))