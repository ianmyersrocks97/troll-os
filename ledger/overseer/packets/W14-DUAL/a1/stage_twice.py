"""Two clean source-only stages on Linux. Never installs, mounts or writes an OS."""
import os,sys,json,io,hashlib,tempfile,subprocess,tarfile,stat
from pathlib import Path
root=Path('/mnt/d/hive-work/hx-resume-20261213/integration')
p=root/'ledger/overseer/packets/W14-DUAL/a1'
assert root==Path.cwd()==root.resolve() and p.resolve()==p and os.getuid()==1000
def sha(b):return hashlib.sha256(b).hexdigest()
def guard():
 assert not any(os.path.lexists(d/'STOP') for d in (root,p,p.parents[2]))
def run(tag):
 guard()
 with tempfile.TemporaryDirectory(dir='/dev/shm',prefix='w14stage-') as tmp:
  overlay=Path(tmp)/'stage'
  cmd=['/usr/bin/python3','-IB','os-image/hive/stage.py','--cmp','/mnt/c/hive-work/cmp','--target',str(overlay)]
  try:
   data=json.loads(subprocess.check_output(cmd,timeout=100))
   assert data['payload_sha256']==sys.argv[1]
   tar=p/(tag+'.tar')
   manifest={}
   with tar.open('xb') as f,tarfile.open(fileobj=f,mode='w',format=tarfile.USTAR_FORMAT) as a:
    for path in sorted(overlay.rglob('*')):
     assert not path.is_symlink()
     name=path.relative_to(overlay).as_posix()
     assert name=='usr' or name.startswith('usr/')
     entry=tarfile.TarInfo(name);entry.mtime=0
     if path.is_dir():
      entry.type=tarfile.DIRTYPE;entry.mode=0o755;a.addfile(entry);continue
     assert path.is_file() and path.stat().st_nlink==1 and stat.S_IMODE(path.stat().st_mode)==0o444
     b=path.read_bytes();manifest[name]=sha(b)
     entry.size=len(b);entry.mode=0o444
     a.addfile(entry,io.BytesIO(b))
   with tarfile.open(tar) as a:
    assert all(m.uid==m.gid==0 and m.mtime==0 and not (m.mode&0o022) for m in a)
    assert {m.name:sha(a.extractfile(m).read()) for m in a if m.isfile()}==manifest
   assert sha(json.dumps(manifest,sort_keys=True,separators=(',',':')).encode())==sys.argv[1]
   return {**data,'sha256':sha(tar.read_bytes()),'size':tar.stat().st_size,'file':tar.name,'command':cmd}
  finally:
   if overlay.exists():
    for folder,_,_ in os.walk(overlay):Path(folder).chmod(0o700)
a,b=[run(sys.argv[2]+suffix) for suffix in ['-a','-b']]
assert a['sha256']==b['sha256']
with (p/(sys.argv[2]+'.json')).open('x') as f:json.dump(dict(stage=[a,b],scope='Reproducible application-only tar; neither bootable nor installed'),f,indent=2)
print(a)
