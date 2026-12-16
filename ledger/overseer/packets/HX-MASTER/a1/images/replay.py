"""Run W14 offline checks without record mode. Use once per attempt directory."""
from pathlib import Path
import hashlib,json,os,subprocess,sys,time
root=Path('D:/hive-work/hx-resume-20261213/integration')
p=Path('ledger/overseer/packets/W14-DUAL/a1')
out=Path('ledger/overseer/packets/HX-MASTER/a1/images')
def guard():
    assert not any(os.path.lexists(d/'STOP') for d in (root,Path('ledger/overseer'),p,out.parent,out))
    assert root.resolve()==root==Path.cwd() and (root/out).resolve()==root/out==Path(__file__).parent
    assert sys.flags.isolated and sys.dont_write_bytecode and not sys.flags.optimize
def sha(f):
    guard()
    assert f.resolve()==f.absolute()
    with f.open('rb') as r:return hashlib.file_digest(r,'sha256').hexdigest()
def git(*args):
    guard()
    return subprocess.check_output(['git',*args],cwd=root,text=True).strip()
guard()
assert Path(git('rev-parse','--show-toplevel'))==root
branch=git('branch','--show-current')
head=git('rev-parse','HEAD')
assert (branch=='hx/next03-20261213' and head.startswith('98a2d30')) or branch.startswith('hive/W28-')
git('merge-base','--is-ancestor','98a2d30','HEAD')
pins=json.loads((p.parents[1]/'W28/a1/wheel.json').read_bytes())[0]
assert Path(sys.executable)==Path(pins['python']) and sha(Path(sys.executable))==pins['sha256']
assert sha(Path(pins['base_python']))==pins['base_sha256'] and sha(Path('requirements.lock'))==pins['lock']
wsl=['wsl.exe','-d','hexgenie','-u','hexgenie','--exec']
guard()
assert subprocess.check_output([*wsl,'/usr/bin/sha256sum','/usr/bin/python3'],cwd=root).split()[0]==b'6aadb2fdb67d93edade833a074619e6be6b060d25ef47b0cebb6f0aa952bd410'
if __name__=='__main__':
    assert len(sys.argv)==1
    def utc():return time.strftime('%FT%TZ',time.gmtime())
    artifacts=json.loads((p/'artifacts.json').read_bytes())
    guard()
    with (out/('replay-'+time.strftime('%Y%m%dT%H%M%SZ',time.gmtime())+'.jsonl')).open('x') as f:
        def save(data):
            guard()
            print(json.dumps(data),file=f,flush=True)
            print(data,flush=True)
        save(dict(utc=utc(),branch=branch,head=head,python=pins['sha256'],script=sha(Path(__file__)),
                  disposition='REUSE_EXACT',scope='Offline W14 readback and empty-state APT simulation. No VM. No enforced network claim.'))
        for name in ('fetch.py','cache.py','indexes.py','verify_final.py','verify_mirror.py','bootstrap.py','closure.py'):
            assert sha(p/name)==artifacts[name]['sha256']
        for name in ('verify_final.py','verify_mirror.py','bootstrap.py','closure.py'):
            args=([*wsl,'/usr/bin/python3'] if name in ('closure.py','verify_mirror.py') else [sys.executable])+['-IB',(p/name).as_posix()]
            stamp=utc()
            guard()
            result=subprocess.run(args,capture_output=True,timeout=180,cwd=root)
            save(dict(start=stamp,end=utc(),argv=args,sha256=sha(p/name),exit=result.returncode,
                      stdout=result.stdout.decode(errors='replace'),stderr=result.stderr.decode(errors='replace')))
            if result.returncode:raise SystemExit(result.returncode)

