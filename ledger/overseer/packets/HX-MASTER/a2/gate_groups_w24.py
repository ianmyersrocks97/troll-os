"""Serialize established pre/post commands under the exact original launcher and the task lease."""
from pathlib import Path
import os,sys,time,tempfile,shutil,ctypes
sys.path.insert(0,str(Path(__file__).resolve().parent))
from checkpoint import *
from dispatch import BR,PY
guard()
task,phase,tag,revision,*only=sys.argv[1:]
matrix={'W24-REPLAY':('W24-STAGE',),'W23-REPLAY':('W23-EVIDENCE',),'W31-FAULTS':('W03-COMPOSITE','W18-LOCAL'),'W33-IMPORT':('W26-QUARANTINE',),'W33-METER':('W27-SIM',)}
subjects=matrix[task]
w=L/'packets'/task/'a1'
branch={'before':'hive/'+task+'-a1','after':BR}[phase]
assert tag.isalpha() and len(revision)==40 and sha(PY)==read(P.parent/'a1/integrity.json')['interpreter']
pin=read(L/'packets/W28/a1/wheel.json')[0]
assert sha(Path(pin['base_python']))==pin['base_sha256']
mapping={'W24-STAGE':[pin['base_python'],'-IB','tools/check_staged_release.py'],
         'W23-EVIDENCE':[pin['base_python'],'-IB','tools/check_release_readiness.py'],
         'W03-COMPOSITE':['wsl.exe','--distribution','hexgenie','--user','hexgenie','--cd','/mnt/d/hive-work/hx-resume-20261213/integration','--exec','/usr/bin/python3','-IB','scaffold/durable/test_composite_verification.py'],
         'W18-LOCAL':[pin['base_python'],'-IB','scaffold/workspace/test_provider_settings.py'],
         'W26-QUARANTINE':[str(PY),'-IB','scaffold/runner/test_skill_quarantine.py'],
         'W27-SIM':[pin['base_python'],'-IB','tools/test_contribution_scenarios.py']}
def check():
    guard()
    assert git('branch','--show-current')==branch and git('rev-parse','HEAD')==revision
    assert not os.path.lexists(w/'STOP') and not git('status','--porcelain','--','tools','scaffold','os-image')
    mem=(ctypes.c_uint64*8)()
    mem[0]=64
    assert ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(mem)) and mem[2]>8*1024**3
    assert shutil.disk_usage('C:/').free>50000000000 and shutil.disk_usage(R).free>64464000000
    return mem[2]
def launch(item,group):
    mem=check()
    cmd=mapping[item]+[group]
    ref,=[s[-1] for s in read(P/'final-milestone.json')['runs'] if [item,group] in s[-1]['refs']]
    assert Path(cmd[0])==Path(ref['command'][0]) and cmd[1:]==ref['command'][1:] and ref['exit']==0
    log=w/('-'.join([phase,tag,item,group])+'.log')
    with tempfile.TemporaryDirectory(dir=R/'runtime',prefix='hx15-control-') as profile:
        env={k:v for k,v in os.environ.items() if k.upper() in ('PATH','SYSTEMROOT','WINDIR','COMSPEC','PATHEXT','SYSTEMDRIVE','PROCESSOR_ARCHITECTURE','NUMBER_OF_PROCESSORS','OS','PROGRAMFILES','PROGRAMFILES(X86)')}
        env.update(dict.fromkeys(('HOME','APPDATA','LOCALAPPDATA','USERPROFILE','TMP','TEMP'),profile))
        env.update(OTEL_SDK_DISABLED='true',DBOS_DISABLE_TELEMETRY='true',DO_NOT_TRACK='1',HF_HUB_OFFLINE='1',WSLENV='',GIT_OPTIONAL_LOCKS='0')
        start=time.monotonic()
        with log.open('xb') as f:
            run=subprocess.run(cmd,cwd=R,env=env,stdin=subprocess.DEVNULL,stdout=f,stderr=subprocess.STDOUT,timeout=390)
        seconds=time.monotonic()-start
    row=dict(command=cmd,branch=branch,revision=revision,exit=run.returncode,log=log.name,sha256=sha(log),seconds=seconds,ram_free_before=mem)
    publish(log.with_suffix('.json'),row)
    print(item,group,run.returncode,round(seconds,2),flush=True)
    check()
    if run.returncode:print(log.read_text(errors='replace')[-400:],flush=True)
    return row
groups=('security','contract','test')
records={}
for item in subjects:
    records[item]={}
    for group in groups:
        if only and group not in only:continue
        records[item][group]=launch(item,group)
assert all(r['exit']==0 for block in records.values() for r in block.values())
if not only:
    combined=dict(records[subjects[-1]])
    r=records[subjects[0]]
    combined.update(fallback=r['security'],no_duplicate_effects=r['test'],no_duplicate_receipts=r['contract'])
    publish(w/(phase+'-'+tag+'.json'),combined)
