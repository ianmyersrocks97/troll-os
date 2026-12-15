from pathlib import Path
import os,sys,stat,json,subprocess,hashlib,datetime,time,struct,re,shutil,tempfile
p=Path('/mnt/d/hive-work/hx-resume-20261213/integration')
h=Path('/home/hexgenie')
assert Path.cwd()==p and p.resolve()==p and h==Path.home() and os.getuid()==os.geteuid()==1000 and sys.flags.isolated and not sys.flags.optimize
work=p/'ledger/overseer/packets/W14-GUEST/a1'
old=Path('/mnt/d/Plans/hexGenieOS')
def guard():
 assert all(not os.path.lexists(f) for f in [p/'STOP',p/'ledger/overseer/STOP',work/'STOP']) and work.resolve()==work
guard()
def sha(f):
 with f.open('rb') as a:return hashlib.file_digest(a,'sha256').hexdigest()
def pin(f,ref):
 assert f.resolve()==f and f.is_file() and sha(f)==ref,f.name
def now():return datetime.datetime.now(datetime.timezone.utc).isoformat()
def dump(path,v):
 guard()
 with path.open('x') as f:json.dump(v,f,indent=2,sort_keys=True);f.write('\n')
qr=h/'hx-probe/root'
qa=h/'hx-probe/apt'
vd=h/'hx-vm/dl'
base=vd/'Fedora-Cloud-Base-Generic-44-1.7.x86_64.qcow2'
basepin='28680fe5b371a5a82ebf43a31926e086a168e59949d03969c5093e7071f90b7f'
q=qr/'usr/bin/qemu-system-x86_64'
qi=qr/'usr/bin/qemu-img'
env=dict(HOME='/nonexistent',PATH='/usr/bin:/bin',LANG='C',LC_ALL='C',LD_LIBRARY_PATH=str(qr/'usr/lib/x86_64-linux-gnu')+':'+str(qr/'lib/x86_64-linux-gnu'))
def run(args,timeout=25,**kw):
 guard()
 a=subprocess.run([str(x) for x in args],capture_output=True,timeout=timeout,**kw)
 if a.returncode:raise RuntimeError(str(args[0])+' exit '+str(a.returncode)+' '+a.stderr.decode(errors='replace')[:420])
 return a.stdout
inputs=json.loads((work/'inputs.json').read_bytes())
for rel,digest in inputs['files'].items():
 path=qr/rel
 assert path.is_file() and not path.is_symlink() and sha(path)==digest,rel
for rel,link in inputs['symlinks'].items():assert (qr/rel).is_symlink() and os.readlink(qr/rel)==link
assert not [a for a in qr.rglob('*') if (a.is_symlink() or a.is_file()) and str(a.relative_to(qr)) not in inputs['files'] and str(a.relative_to(qr)) not in inputs['symlinks']]
import collections
def lddmap(exe):
 listing=run(['/lib64/ld-linux-x86-64.so.2','--list',exe],env=env).decode()
 assert 'not found' not in listing
 files={}
 for row in listing.splitlines():
  if 'linux-vdso' in row:continue
  path=Path(row.split(' => ')[-1].strip().split(' ')[0]).resolve(strict=True)
  assert path.is_relative_to(qr) or path.is_relative_to('/usr/lib'),path
  files[str(path)]=sha(path)
 return files
ld={k.name:lddmap(k) for k in [q,qi]}
print('resolved',[(n,len(paths)) for n,paths in ld.items()])
version=run([q,'--version'],env=env).decode().splitlines()[0]
print(version)
assert '8.2.2' in version
assert 'kvm' in run([q,'-accel','help'],env=env).decode().split()
# No host disk or writable input. qemu-img info reads only the previously verified, signed cloud file.
pin(base,basepin)
info=json.loads(run([qi,'info','--output=json','-f','qcow2',base],env=env))
assert info['virtual-size']==5368709120 and 'backing-filename' not in info and not info.get('encrypted',False)
print('base',info['virtual-size'])
d=h/'hx-vm/build/build.qcow2'
assert d.resolve()==d
with d.open('rb') as f:header=f.read(32)
assert header[:4]==b'QFI\xfb'
capacity=struct.unpack('>Q',header[24:32])[0]
assert capacity==36000000000
def size(x):return x.stat().st_blocks*512
def usage(f):return sum(size(x) for x in f.rglob('*') if not x.is_symlink() and x.is_file())
old_usage=usage(h/'hx-vm')-size(d)+max(size(d),capacity)+usage(h/'hx-probe')+base.stat().st_size+info['virtual-size']
host_free=shutil.disk_usage(p).free
assert old_usage+7000000000<60000000000 and host_free-30046000000-7000000000>64464000000
# Bound overhead including tool downloads, boot backing, retained disk and an entire disposable overlay.
print('reserved',old_usage,host_free)
data=dict(utc=now(),libraries=ld,executable=version,base_info=info,retained_build_capacity=capacity,reserved_conservative=old_usage,additional_trial_max=7000000000,headroom=host_free,prior=dict(inode=d.stat().st_ino,mtime_ns=d.stat().st_mtime_ns,size=d.stat().st_size))
dump(work/'host.json',data)