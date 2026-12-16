"""Capture exact production entry point tests in a private environment."""
from pathlib import Path
import sys, tempfile, time, shutil, ctypes
sys.path.insert(0,str(Path(__file__).resolve().parent))
from checkpoint import *
from dispatch import PY,BR
phase,tag,rev=sys.argv[1:4]
W=L/'packets/W28-REC/a1'
branch={'before':'hive/W28-REC-a1','after':BR}[phase]
assert tag.isalpha() and len(rev)==40 and sha(PY)==read(P.parent/'a1/integrity.json')['interpreter']
def check():
    guard()
    assert not os.path.lexists(W/'STOP') and git('branch','--show-current')==branch
    assert git('rev-parse','HEAD')==rev and not git('status','--porcelain','--','scaffold','os-image')
    stats=(ctypes.c_uint64*8)()
    stats[0]=64
    assert ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(stats)) and stats[2]>=8*1024**3
    assert shutil.disk_usage(R).free>64464000000 and shutil.disk_usage('C:/').free>50000000000
    for path,h in read(R/'os-image/hive/payload.json')['project'].items():
        f=R/path
        assert f.resolve()==f and f.is_relative_to(R) and hashlib.sha256(f.read_bytes().replace(b'\r\n',b'\n')).hexdigest()==h,path
def run(group):
    check()
    cmd=[str(PY),'-IB','scaffold/workspace/test_genie_recovery.py',group]
    dest=W/(phase+'-'+tag+'-'+group+'.log')
    assert not dest.exists()
    with tempfile.TemporaryDirectory(dir=R/'runtime',prefix='hx15-recovery-') as home:
        env=dict(SYSTEMROOT=r'C:\Windows',SYSTEMDRIVE='C:',WINDIR=r'C:\Windows',PATH=r'C:\Windows\System32',
                 DBOS_DISABLE_TELEMETRY='true',OTEL_SDK_DISABLED='true',DO_NOT_TRACK='1')
        env.update(dict.fromkeys(['TEMP','TMP','APPDATA','LOCALAPPDATA','USERPROFILE','HOME'],home))
        start=time.perf_counter()
        with dest.open('xb') as f:
            x=subprocess.run(cmd,cwd=R,env=env,stdin=subprocess.DEVNULL,stdout=f,stderr=subprocess.STDOUT,timeout=420)
        secs=time.perf_counter()-start
    check()
    print(group,x.returncode,round(secs,2),dest.read_text(errors='replace')[-320:],flush=True)
    row=dict(command=cmd,revision=rev,branch=branch,log=dest.name,exit=x.returncode,seconds=secs,sha256=sha(dest))
    publish(dest.with_suffix('.json'),row)
    assert x.returncode==0 and dest.read_text().strip().endswith('PASS '+group)
    return row
groups=('test','contract','security')
requested=sys.argv[4:] or groups
assert all(g in groups for g in requested)
rows={g:run(g) for g in requested}
if len(rows)==3:
    rows.update(fallback=rows['contract'],no_duplicate_receipts=rows['test'],no_duplicate_effects=rows['test'])
    publish(W/(phase+'-'+tag+'.json'),rows)
