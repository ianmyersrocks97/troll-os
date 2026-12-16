"""Windows deliveries, Notes, desk and Linux staging. Serial disposable regression runner."""
from pathlib import Path
import sys,time,tempfile,shutil,ctypes
sys.path.insert(0,str(Path(__file__).resolve().parent))
from checkpoint import *
from dispatch import PY,BR
guard()
phase,rev,tag,*requested=sys.argv[1:]
w=L/'packets/W28-REC/a1'
branch={'before':'hive/W28-REC-a1','after':BR}[phase]
assert tag.isalpha() and sha(PY)==read(P.parent/'a1/integrity.json')['interpreter']
def check():
    guard()
    assert not os.path.lexists(w/'STOP') and git('branch','--show-current')==branch and git('rev-parse','HEAD')==rev
    assert not git('status','--porcelain','--','scaffold','os-image')
    stats=(ctypes.c_uint64*8)()
    stats[0]=64
    assert ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(stats)) and stats[2]>=8*1024**3
    assert shutil.disk_usage(R).free>64464000000 and shutil.disk_usage('C:/').free>50000000000
    return stats[2]
ui=L/'packets/W32-UI/a1'
assert phase=='after' and not os.path.lexists(ui/'STOP')
prior=read(ui/'integration.json')
groups=('test','contract','security','fallback','no_duplicate_effects','no_duplicate_receipts')
cmds={'dashboard-'+g:[str(PY),'-IB','scaffold/workspace/test_genie_dashboard.py',g] for g in groups}
for g in groups:
    c=prior['after'][g]['command']
    assert Path(c[0])==PY and c[1:]==cmds['dashboard-'+g][1:] and prior['after'][g]['exit']==0
assert not git('diff','--name-only',prior['commit'],'HEAD','--','scaffold/workspace/test_genie_dashboard.py','scaffold/workspace/genie_dashboard.py')
bad=[]
for key in requested or cmds:
    assert not os.path.lexists(ui/"STOP")
    cmd=cmds[key]
    log=P/(phase+'-'+tag+'-'+key+'.log')
    mem=check()
    with tempfile.TemporaryDirectory(dir=R/'runtime',prefix='hx15-extra-') as home:
        env={k:v for k,v in os.environ.items() if k.upper() in ('PATH','SYSTEMROOT','WINDIR','COMSPEC','PATHEXT','SYSTEMDRIVE','PROCESSOR_ARCHITECTURE','NUMBER_OF_PROCESSORS','OS','PROGRAMFILES','PROGRAMFILES(X86)')}
        env.update(dict.fromkeys(('USERPROFILE','HOME','LOCALAPPDATA','APPDATA','TEMP','TMP'),home))
        env.update(OTEL_SDK_DISABLED='true',DBOS_DISABLE_TELEMETRY='true',DO_NOT_TRACK='1',HF_HUB_OFFLINE='1',WSLENV='',GIT_OPTIONAL_LOCKS='0')
        start=time.monotonic()
        with log.open('xb') as f:
            run=subprocess.run(cmd,cwd=R,env=env,stdout=f,stderr=subprocess.STDOUT,stdin=subprocess.DEVNULL,timeout=540)
        duration=time.monotonic()-start
    publish(log.with_suffix('.json'),dict(command=cmd,revision=rev,branch=branch,seconds=duration,exit=run.returncode,
            available_ram_before=mem,log=log.name,sha256=sha(log)))
    if run.returncode:bad.append(key)
    print(key,run.returncode,round(duration,2),log.read_text(errors='replace')[-200:],flush=True)
    check()
sys.exit(bool(bad))
