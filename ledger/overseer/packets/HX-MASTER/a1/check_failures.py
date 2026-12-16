"""Prepare a bounded rerun of failed receipt invocations after load changes."""
from pathlib import Path
import json,sys,hashlib,subprocess,os,datetime,base64,time,concurrent.futures as cf,threading
P=Path(__file__).resolve().parent
R=P.parents[4]
def guard():
    assert Path.cwd()==R==Path('D:/hive-work/hx-resume-20261213/integration')
    assert not any(os.path.lexists(d/'STOP') for d in (P,P.parents[2],R))
def git(*a):
    guard()
    return subprocess.check_output(['git','--no-optional-locks',*a],text=True).strip()
def read(p):return json.loads(p.read_bytes())
def sha(b):return hashlib.sha256(b).hexdigest()
guard()
base=git('rev-parse','HEAD')
branch=git('branch','--show-current')
assert branch in ['hx/next03-20261213','hive/W28-NOTES-a1']
pins=read(P.parents[1]/'W28/a1/wheel.json')[0]
assert sys.flags.isolated and not sys.flags.optimize and sys.dont_write_bytecode
for key,k in [('base_python','base_sha256'),('python','sha256')]:
    assert sha(Path(pins[key]).read_bytes())==pins[k]
src=read(P/(sys.argv[1]+'.json'))
assert src['counts']['unrun']==0
assert sys.argv[2].isalnum() and 1<=int(sys.argv[3])<=3
jobs={}
for row in src['failed']:
    cmd=row['command']
    group,typ=row['refs'][0]
    assert typ in ['test','security','contract'] and group.replace('-','').isalnum()
    expected=read(next((P.parents[1]/group).glob('a*/integration.json')))['after'][typ]['command']
    if expected[0]=='python':expected[0]=pins['base_python']
    assert cmd==expected and cmd[1]=='-IB' and len(cmd)==4 and cmd[-1]==typ and Path(cmd[0]) in [Path(pins[key]) for key in ['base_python','python']]
    if len(sys.argv)>4 and group not in sys.argv[4:]:continue
    jobs.setdefault(group,[]).append(row)
lock=threading.Lock()
def do(batch):
    for row in batch:
        guard()
        cmd=row['command']
        script=Path(cmd[2])
        assert script.resolve().is_relative_to(R) and script.suffix=='.py' and 'test' in script.name
        rev=git('rev-parse','HEAD')
        assert rev==base and git('branch','--show-current')==branch
        start=time.monotonic()
        utc=datetime.datetime.now(datetime.timezone.utc).isoformat()
        try:
            proc=subprocess.run(cmd,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,timeout=390)
            out=proc.stdout;rc=proc.returncode
        except subprocess.TimeoutExpired as exc:out=exc.stdout or b'';rc=124
        record=dict(utc=utc,revision=rev,command=cmd,refs=row['refs'],exit=rc,sha256=sha(out),seconds=round(time.monotonic()-start,3),log=base64.b64encode(out).decode(),prior=row['pointer'])
        with lock:
            print(json.dumps(record),file=f,flush=True)
            print(row['refs'][0],rc,record['seconds'],flush=True)
            done.append(rc)
done=[]
assert jobs
with (P/(sys.argv[2]+'.jsonl')).open('x',encoding='utf8',newline='\n') as f:
    solo=[jobs.pop(k) for k in ['W03-TEST','W06','W08','W10','W08-TOOLS'] if k in jobs]
    with cf.ThreadPoolExecutor(int(sys.argv[3])) as pool:
        for fut in [pool.submit(do,jobs[k]) for k in sorted(jobs,key=lambda k:k not in ('W17','W22-CHANNELS','W15-FOCUS'))]:fut.result()
    for b in solo:do(b)
assert git('rev-parse','HEAD')==base
sys.exit(int(any(done)))
