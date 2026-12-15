import sys,os,json,subprocess,hashlib,time
from pathlib import Path
out=Path(__file__).resolve().parent
sys.path.insert(0,str(out.parents[1]/'W14-DUAL/a1'))
from fetch import guard,save,sha
guard()
when=sys.argv[1];assert when in ['before','after']
def git(*args):return subprocess.check_output(['git','--no-optional-locks',*args]).decode().strip()
rev=git('rev-parse','HEAD');branch=git('branch','--show-current')
assert branch==('hive/W14-PROMPT-a1' if when=='before' else 'hx/next03-20261213')
assert git('rev-parse','--show-toplevel')==Path.cwd().as_posix()
assert rev=='5c497f17f0da652d78f8950163286bf3a7772ce4' if when=='before' else git('rev-parse','HEAD^2')=='5c497f17f0da652d78f8950163286bf3a7772ce4'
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
 assert rows['finished']['private_lab_removed'] and rows['source_stage']['payload_sha256']=='cdeb8c4d3680a3a283fec43edb8b269553721b9aa7e9d222f8b0670bc53b6b01'
 assert rows['refusals']['absent_state'] and rows['refusals']['duplicate_worker']
 assert rows['failed_initialization']['restart_required'] and rows['failed_initialization']['state_untouched']
 if kind=='test':
  assert rows['checkpoint_restart']['question']=='Using only these local notes, what changed between the two versions? Cite each change and save an editable summary.'
  t=rows['resume_and_replay']
  assert t['no_duplicate_receipts'] and t['no_duplicate_effects'] and t['fallback']
  assert rows['checkpoint_restart']['before']!=rows['checkpoint_restart']['after']
  assert all(s in rows for s in ['edited_reopen','checklist','corrupt_edit_refused','cancel','tampered_operator_refused'])
 for label in checks:result[label]=dict(revision=rev,branch=branch,command=args,exit=r.returncode,seconds=seconds,log=log,sha256=sha((out/log).read_bytes()))
assert git('rev-parse','HEAD')==rev
save(out/(when+'-checks.json'),json.dumps(result,indent=2).encode())
