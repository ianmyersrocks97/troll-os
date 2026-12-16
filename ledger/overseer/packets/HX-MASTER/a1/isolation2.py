"""W31 read-only controls and local W21 rehash, never launch a browser or bind a listener."""
import sys,json,hashlib,subprocess,datetime,os
from pathlib import Path
P=Path(__file__).resolve().parent
W=P.parents[1]/'W28/a1'
def sha(f):return hashlib.sha256(f.read_bytes()).hexdigest()
def guard():
    assert Path.cwd()==P.parents[4]==Path('D:/hive-work/hx-resume-20261213/integration')
    assert all(not os.path.lexists(d/'STOP') for d in [Path.cwd(),P,P.parents[2],W])
def check(cmd,dest):
    guard()
    script=Path(cmd[-1])
    assert script.resolve().parent==W and script.name in ['route-hashes.py','isolated-v2.py']
    # The two historical helpers were local evidence only. Pin their inspected bytes.
    assert sha(script)=={'isolated-v2.py':'a2e681a1dbdb5db2dad9fcb51eb486c5f0202a2ca512d4bb8eca7c1d4ccac631',
                         'route-hashes.py':'8a00d9a66153713f134790fc17b60a36d416379911c9adab28147e80165ea674'}[script.name]
    guard()
    proc=subprocess.run(cmd,capture_output=True,timeout=90)
    data=dict(utc=datetime.datetime.now(datetime.timezone.utc).isoformat(),command=cmd,script=sha(script),exit=proc.returncode,stdout=hashlib.sha256(proc.stdout).hexdigest(),stderr=proc.stderr.decode(errors='replace')[:500])
    if not proc.returncode:data['result']=json.loads(proc.stdout)
    guard()
    with (P/dest).open('x') as f:json.dump(data,f,indent=2)
    if proc.returncode: print(data['stderr']);return
    if 'targets' in data['result']:
        rows=data['result']['targets']
        prior=json.loads((W/'w21-hashes.json').read_bytes())
        old={r['path']:r['sha256'] for r in prior['targets']}
        print('W21',len(rows),'present',sum(r['found'] for r in rows),'match last',sum(r.get('sha256')==old.get(r['path']) for r in rows))
    else: print(data['result'])
guard()
pair=Path('ledger/overseer/packets/W28/a1')
check(['wsl.exe','-d','hexgenie','-u','hexgenie','--exec','/usr/bin/python3','-IB',str((pair/'isolated-v2.py').as_posix())],'isolation-wsl.json')
check([sys.executable,'-IB',str(pair/'route-hashes.py')],'w21.json')
