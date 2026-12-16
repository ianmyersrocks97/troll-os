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
replay=L/'packets/W14-GUEST/a1/replay.py'
assert sha(replay)=='b9b5873ccf2514dbac829a021bbef8f826ac374307f228336b4b37b864a3741d'
assert sha(R/'os-image/tests/guest_probe.py')=='18e14419d11da49757796f57ce1fe543c7e9b3c33e1c1409b117ba6e48e59580'
cmds={'guest':[str(PY),'-IB',replay.relative_to(R).as_posix()],
      'saved':[str(PY),'-IB',(P/'delivery.py').relative_to(R).as_posix(),phase+'-'+tag],
      'linux':['wsl.exe','-d','hexgenie','-u','hexgenie','--exec','/usr/bin/python3','-IB','scaffold/workspace/test_linux_genie.py']}
for task,src in (('notes','test_genie_notes'),('desk','test_genie'),('recovery','test_genie_recovery')):
    for grp in ('test','contract','security'):
        cmds[task+'-'+grp]=[str(PY),'-IB','scaffold/workspace/'+src+'.py',grp]
bad=[]
for key in requested or cmds:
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
