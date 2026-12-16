"""Capture one real test run. Six queue checks refer to its separate assertions."""
from pathlib import Path
import sys, time
sys.path.insert(0,str(Path(__file__).resolve().parent))
from checkpoint import *
from dispatch import BR, PY
guard()
phase,rev,tag=sys.argv[1:]
W=L/'packets/W31-BOX/a1'
branch={'before':'hive/W31-BOX-a1','after':BR}[phase]
assert tag.isalnum() and len(rev)==40 and sha(PY)==read(P.parent/'a1/integrity.json')['interpreter']
def pre():
    guard()
    assert not os.path.lexists(W/'STOP')
    assert git('branch','--show-current')==branch and git('rev-parse','HEAD')==rev
    assert not git('status','--porcelain','--','tools')
    for name in ('windows_isolation.py','test_windows_isolation.py','WindowsIsolationProbe.cs'):
        f=R/'tools'/name
        assert subprocess.check_output(['git','show',rev+':tools/'+name])==f.read_bytes().replace(b'\r\n',b'\n')
pre()
name="box-"+phase+'-'+tag
log=P/(name+'.log')
assert not log.exists()
cmd=[str(PY),'-IB','tools/test_windows_isolation.py']
env=dict(SystemRoot=r'C:\Windows',SystemDrive='C:',WINDIR=r'C:\Windows',PATH=r'C:\Windows\System32',DO_NOT_TRACK='1',DBOS_DISABLE_TELEMETRY='true',OTEL_SDK_DISABLED='true')
import tempfile
with tempfile.TemporaryDirectory(dir=R/'runtime',prefix='hx15-verifier-') as home:
    env.update(dict.fromkeys(['TEMP','TMP','APPDATA','LOCALAPPDATA','USERPROFILE','HOME'],home))
    start=time.perf_counter()
    run=subprocess.run(cmd,cwd=R,env=env,stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,timeout=175)
    elapsed=time.perf_counter()-start
with log.open('xb') as f:f.write(run.stdout)
pre()
print(run.stdout.decode(errors='replace')[-650:])
assert run.returncode==0 and run.stdout.strip().endswith(b'OK')
reports=[json.loads(line[line.index(b'{"attempt":'):]) for line in run.stdout.splitlines() if b'{"attempt":' in line]
assert [r['attempt'] for r in reports]==[1,2]
for r in reports:
    data=r['result']
    assert data['profile_delete_hresult']==0 and data['disposable_removed']
    assert data['probe']['exit'] in [15,23,39] and data['received_probe_connections']==0 and data['parent_connections']==2
    assert data['cancel']['observed_reads']>=10000 and data['cancel']['cancel_ms']<2500
row=dict(command=cmd,revision=rev,branch=branch,log=log.name,exit=run.returncode,seconds=elapsed,sha256=sha(log))
publish(P/(name+'.json'),{k:row for k in ['test','contract','security','fallback','no_duplicate_effects','no_duplicate_receipts']})
