"""After-integration readback for W14, EOL and host capacity. No VM launch or inference."""
from pathlib import Path
import json,os,datetime,subprocess,hashlib,sys,time
P=Path(__file__).resolve().parent
L=P.parents[2];R=P.parents[4]; N=L/'packets/W28-NOTES/a1'
def guard():
    assert Path.cwd()==R==Path('D:/hive-work/hx-resume-20261213/integration')
    assert not any(os.path.lexists(x/'STOP') for x in [R,L,P,N])
def sha(x):return hashlib.sha256(x).hexdigest()
def read(f):return json.loads(f.read_bytes())
def now():return datetime.datetime.now(datetime.timezone.utc).isoformat()
def git(*a):
    guard()
    return subprocess.check_output(['git','--no-optional-locks',*a])
rev=git('rev-parse','HEAD').decode().strip()
assert rev=='36eb1d9b34e229736972b3d5a0a1ad9fb33aead4' and git('branch','--show-current').strip()==b'hx/next03-20261213'
assert sha(Path(sys.executable).read_bytes())==read(P/'integrity.json')['interpreter']
logs=[]
def command(cmd):
    guard()
    started=now(); t=time.monotonic()
    x=subprocess.run(cmd,stdin=subprocess.DEVNULL,capture_output=True,timeout=220)
    record=dict(utc=started,command=cmd,exit=x.returncode,stdout=x.stdout.decode(errors='replace'),stderr=x.stderr.decode(errors='replace'),seconds=round(time.monotonic()-t,3),sha256=sha(x.stdout))
    logs.append(record)
    print(cmd[-1],x.returncode,record['stdout'][:135],flush=True)
    assert x.returncode==0
command([sys.executable,'-IB','ledger/overseer/packets/W14-GUEST/a1/replay.py'])
command([sys.executable,'-IB','ledger/overseer/packets/W14-DUAL/a1/verify_final.py'])
command(['nvidia-smi','--query-gpu=memory.used,memory.free,temperature.gpu,utilization.gpu','--format=csv'])
eol=git('ls-files','--eol')
bad=[line for line in eol.splitlines() if b'text eol=lf' in line and line.startswith((b'i/crlf',b'i/mixed'))]
assert not bad,bad[:2]
staged=git('diff','--name-only',read(P/'start.json')['base'],rev,'--','scaffold','reports').decode().splitlines()
assert len(staged)==5
assert len(read(P/'journey-reopen/proof.json')['results'])==5
for original,reopen in zip(read(P/'journey-first/proof.json')['results'],read(P/'journey-reopen/proof.json')['results'],strict=True):
    assert original['members']==reopen['members'] and original['artifact']==reopen['artifact'] and original['render']['sha256']==reopen['render']['sha256']
    for m in reopen['members'].values():assert sha((R/m['path']).read_bytes())==m['sha256']
guard()
with (P/'postflight.json').open('x',encoding='utf8') as f:json.dump(dict(utc=now(),head=rev,logs=logs,eol=dict(sha256=sha(eol),tracked=len(eol.splitlines()),conflicts=bad),changes=staged,readback_files=25),f,indent=2)
