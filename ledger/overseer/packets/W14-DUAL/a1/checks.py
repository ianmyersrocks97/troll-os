import sys,os,json,subprocess,hashlib,time
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from fetch import guard,save,out,sha
guard()
when=sys.argv[1];assert when in ['before','after']
def git(*args):return subprocess.check_output(['git','--no-optional-locks',*args]).decode().strip()
rev=git('rev-parse','HEAD');branch=git('branch','--show-current')
assert branch==('hive/W14-DUAL-a1' if when=='before' else 'hx/next03-20261213')
assert git('rev-parse','--show-toplevel')==Path.cwd().as_posix()
assert rev=='250d1c3f3adfa9367856ccfffdbd33e9b9faa0a1' if when=='before' else git('rev-parse','HEAD^2')=='250d1c3f3adfa9367856ccfffdbd33e9b9faa0a1'
cmd=['wsl.exe','-d','hexgenie','-u','hexgenie','--exec','/usr/bin/python3','-IB','scaffold/workspace/test_linux_genie.py']
result={}
for kind,checks in [('security',['security']),('test',['test','contract','no_duplicate_effects','no_duplicate_receipts','fallback'])]:
 guard()
 args=cmd+(['--security'] if kind=='security' else [])
 start=time.monotonic()
 r=subprocess.run(args,capture_output=True,timeout=240)
 seconds=round(time.monotonic()-start,3)
 log=when+'-'+kind+'.log'
 save(out/log,r.stdout+r.stderr)
 print(log,r.returncode,seconds,r.stderr[-200:],flush=True)
 assert r.returncode==0
 rows={v['test']:v for v in map(json.loads,r.stdout.splitlines())}
 assert rows['finished']['private_lab_removed'] and rows['source_stage']['payload_sha256']=='634e7fe9fc8a547b5259068103698a9a54dfff018c8d6a0fdf98d442b33c09e3'
 assert rows['refusals']['absent_state'] and rows['refusals']['duplicate_worker']
 if kind=='test':
  t=rows['resume_and_replay']
  assert t['no_duplicate_receipts'] and t['no_duplicate_effects'] and t['fallback']
  assert rows['checkpoint_restart']['before']!=rows['checkpoint_restart']['after']
  assert all(s in rows for s in ['edited_reopen','checklist','corrupt_edit_refused','cancel','tampered_operator_refused'])
 for label in checks:result[label]=dict(revision=rev,branch=branch,command=args,exit=r.returncode,seconds=seconds,log=log,sha256=sha((out/log).read_bytes()))
assert git('rev-parse','HEAD')==rev
save(out/(when+'-checks.json'),json.dumps(result,indent=2).encode())
