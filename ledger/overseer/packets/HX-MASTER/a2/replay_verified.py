"""Replay receipt groups. Isolate temp-sensitive suites as in W28 post-regression."""
import json, pathlib, sys, hashlib, datetime, time, subprocess as sp, concurrent.futures as cf, re, os, base64
P=pathlib.Path('ledger/overseer')
here=pathlib.Path(__file__).resolve().parent
def guard():
    assert pathlib.Path.cwd()==pathlib.Path('D:/hive-work/hx-resume-20261213/integration')
    assert not any(os.path.lexists(d/'STOP') for d in [pathlib.Path.cwd(),P,here,pathlib.Path('profile'),pathlib.Path('profile/state')])
guard()
pins=json.loads((P/'packets/W28/a1/wheel.json').read_bytes())[0]
assert sys.flags.isolated and sys.dont_write_bytecode and not sys.flags.optimize
assert pathlib.Path(sys.executable)==pathlib.Path(pins['python']) and hashlib.sha256(pathlib.Path(sys.executable).read_bytes()).hexdigest()==pins['sha256']
def git(*args):
    guard()
    return sp.check_output(['git','--no-optional-locks',*args],text=True).strip()
rev=git('rev-parse','HEAD')
assert git('branch','--show-current')=='hx/next03-20261213'
assert hashlib.sha256(pathlib.Path(pins['base_python']).read_bytes()).hexdigest()==pins['base_sha256']
tasks={}
for path in sorted((P/'packets').glob('W*/a*/integration.json')):
    d=json.loads(path.read_bytes())
    if not re.match(r'W(0\d|1\d|2[0-7])(?:-|$)',d['id']): continue
    for group in ('test','contract','security'):
        cmd=d['after'][group]['command']
        if cmd[0]=='python': cmd[0]=pins['base_python']
        if cmd[:2]==['wsl.exe','-d']:
            assert cmd[:9]==['wsl.exe','-d','hexgenie','-u','hexgenie','--exec','/usr/bin/python3','-IB','scaffold/workspace/test_linux_genie.py'] and cmd[9:] in [[],['--security']]
        else:
            assert cmd[:-2] in [[pins['base_python'],'-IB'],[pins['python'],'-IB'],[pins['python'].replace(chr(92),'/'),'-IB'],['wsl.exe','--distribution','hexgenie','--user','hexgenie','--cd','/mnt/d/hive-work/hx-resume-20261213/integration','--exec','/usr/bin/python3','-IB']]
            assert re.fullmatch('[a-zA-Z0-9_/-]+[.]py',cmd[-2]) and cmd[-1]==group
        tasks.setdefault(tuple(cmd),[]).append([d['id'],group])
reference=here.parent/'a1/post.jsonl'
assert hashlib.sha256(reference.read_bytes()).hexdigest()=='28bf754be4f87ea19f00100d7f5cd4d3d67596c17267fd18fa7db32a7514333f'
expected={tuple(r['command']):r['refs'] for r in map(json.loads,reference.read_text().splitlines())}
# W23-REPLAY and W24-REPLAY reuse six literal W23 commands. Count those references without
# executing the same command twice. Never drop a baseline reference.
assert len(expected)==len(tasks)==146 and sum(map(len,tasks.values()))==165
legacy={cmd:[r for r in refs if r[0] not in ('W23-REPLAY','W24-REPLAY')] for cmd,refs in tasks.items()}
assert legacy==expected and sum(map(len,legacy.values()))==159
for role,prior,script in [('W23-REPLAY','W23-EVIDENCE','check_release_readiness'),('W24-REPLAY','W24-STAGE','check_staged_release')]:
    extras=[(cmd,ref) for cmd,refs in tasks.items() for ref in refs if ref[0]==role]
    assert sorted(ref[1] for cmd,ref in extras)==['contract','security','test']
    for cmd,ref in extras:
        assert [prior,ref[1]] in legacy[cmd] and cmd[-2:]==('tools/'+script+'.py',ref[1])
import tempfile,shutil,ctypes
def check_resources():
    guard()
    for drive,floor in {'C:/':50000000000,'D:/':64464000000}.items():
        assert shutil.disk_usage(drive).free>floor
    stats=(ctypes.c_uint64*8)()
    stats[0]=64
    assert ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(stats)) and stats[2]>8*1024**3
def execute(cmd):
    check_resources()
    assert git("rev-parse","HEAD")==rev
    with tempfile.TemporaryDirectory(dir=pathlib.Path.cwd()/'runtime',prefix='hx15-reg-') as home:
        env={k:v for k,v in os.environ.items() if k.upper() in ('PATH','SYSTEMROOT','WINDIR','COMSPEC','PATHEXT','SYSTEMDRIVE','PROCESSOR_ARCHITECTURE','NUMBER_OF_PROCESSORS','OS','PROGRAMFILES','PROGRAMFILES(X86)')}
        env.update(dict.fromkeys(('USERPROFILE','HOME','LOCALAPPDATA','APPDATA','TEMP','TMP'),home))
        env.update(OTEL_SDK_DISABLED='true',DBOS_DISABLE_TELEMETRY='true',DO_NOT_TRACK='1',HF_HUB_OFFLINE='1',WSLENV='',GIT_OPTIONAL_LOCKS='0')
        return sp.run(cmd,env=env,stdin=sp.DEVNULL,stdout=sp.PIPE,stderr=sp.STDOUT,timeout=390)
batch={}
for cmd,refs in tasks.items():
    key=refs[0][0]
    if key in ('W03-TEST','W08','W10','W08-TOOLS','W06','W19-PAIR'):key='exclusive'
    elif key.startswith('W03'):key='verification'
    elif key.startswith('W14-DUAL'):key='linux'
    if len(sys.argv)<3 or any(x[0] in sys.argv[2:] for x in refs):
        batch.setdefault(key,[]).append(cmd)
def run(commands):
    for cmd in commands:
        guard()
        start=time.monotonic()
        utc=datetime.datetime.now(datetime.timezone.utc).isoformat()
        try:
            proc=execute(cmd)
            out=proc.stdout; code=proc.returncode
        except sp.TimeoutExpired as e:out=e.stdout or b'';code=124
        item=dict(utc=utc,revision=rev,refs=tasks[cmd],command=cmd,exit=code,seconds=round(time.monotonic()-start,3),sha256=hashlib.sha256(out).hexdigest(),log=base64.b64encode(out).decode())
        with lock:
            print(json.dumps(item),file=dest,flush=True)
            all_results.append(item)
            if code:print(item['refs'],code,flush=True)
import threading
lock=threading.Lock()
all_results=[]
assert re.fullmatch('[a-z0-9-]+',sys.argv[1])
with (here/(sys.argv[1]+'.jsonl')).open('x',encoding='utf8',newline='\n') as dest:
    exclusive=batch.pop('exclusive',[])
    with cf.ThreadPoolExecutor(4) as pool:
        for future in [pool.submit(run,b) for k,b in sorted(batch.items(),key=lambda x:x[0] not in ('verification','linux'))]:future.result()
    run(exclusive)
assert rev==git('rev-parse','HEAD') and all_results
print(rev,len(all_results),sum(len(r['refs']) for r in all_results),sum(r['exit']!=0 for r in all_results))
sys.exit(any(r['exit'] for r in all_results))
