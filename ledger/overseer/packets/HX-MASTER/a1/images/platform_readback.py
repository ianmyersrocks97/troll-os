"""Fast read-only platform checkpoint. A separate full SHA-256 check covers the retained build file."""
from pathlib import Path
import json,sys,os,hashlib,struct,shutil,time
root=Path('/mnt/d/hive-work/hx-resume-20261213/integration')
p=root/'ledger/overseer/packets/W14-DUAL/a1'
g=p.parents[1]/'W14-GUEST/a1'
out=p.parents[1]/'HX-MASTER/a1/images'
def guard():
    assert root==Path.cwd()==root.resolve() and Path(__file__).parent==out==out.resolve() and os.getuid()==os.geteuid()==1000
    assert sys.flags.isolated and not sys.flags.optimize and sys.dont_write_bytecode
    assert not any(os.path.lexists(d/'STOP') for d in (root,p.parents[2],p,g,out.parent,out))
def sha(f):
    guard()
    assert f.resolve()==f
    with f.open('rb') as r:return hashlib.file_digest(r,'sha256').hexdigest()
guard()
old=json.loads((p/'after.json').read_bytes())
inputs=json.loads((g/'inputs.json').read_bytes())
home=Path('/home/hexgenie')
r=dict(utc=time.strftime('%FT%TZ',time.gmtime()),command=['wsl.exe','-d','hexgenie','-u','hexgenie','--exec','/usr/bin/python3','-IB',str(Path(__file__).relative_to(root))],script=sha(Path(__file__)),kernel=os.uname().release,kvm_device_access=os.access('/dev/kvm',os.R_OK|os.W_OK),modules=sorted(i.name for i in Path('/sys/module').glob('kvm*')),physical_volume_available=shutil.disk_usage(root).free,virtual_volume_available=shutil.disk_usage(home).free,tools={},disks={})
for f,prior in old['disks'].items():
    guard()
    d=Path(f)
    assert d.is_relative_to(home/'hx-vm') and d.resolve()==d and d.name in ('build.qcow2','Fedora-Cloud-Base-Generic-44-1.7.x86_64.qcow2')
    st=d.stat()
    snapshot=dict(inode=st.st_ino,mtime_ns=st.st_mtime_ns,size=st.st_size,allocated=st.st_blocks*512)
    assert snapshot.items()<=prior.items()
    with d.open('rb') as b:
        magic,version,offset,length,bits,capacity=struct.unpack('>4sIQIIQ',b.read(32))
        assert magic==b'QFI\xfb' and length<=1024
        b.seek(offset)
        name=b.read(length).decode() if length else None
    assert name is None or name in old['disks']
    snapshot.update(virtual_capacity=capacity,backing=name,session13_sha256=prior['sha256'],fresh_hash='See host-*.json only when completed')
    r['disks'][f]=snapshot
for key in ('qemu-system-x86_64','qemu-img','python3'):
    ref=old['tools'][key]
    assert sha(Path(ref['path']).resolve())==ref['sha256']
    r['tools'][key]=ref
r['prior_probe']=dict(version=json.loads((g/'host.json').read_bytes())['executable'],machine='pc,accel=kvm,usb=off',cpu='host',firmware='-L search path. No explicit BIOS or CPU baseline for a product.')
r['bios']={}
for key,h in inputs['files'].items():
    if key.startswith('usr/share/seabios/bios'):
        assert sha(home/'hx-probe/root'/key)==h
        r['bios'][key]=h
r['prior_plan_bytes']={k:v for k,v in json.loads((p/'contexts2/inputs.json').read_bytes())['fedora'].items() if isinstance(v,int) and k!='application_files'}
r['planning_limit']='Conservative W14 reservation and cap, independent of filesystem free bytes. See host-*.json for fresh allocation.'
guard()
with (out/time.strftime('platform-%Y%m%dT%H%M%SZ.json',time.gmtime())).open('x') as f:json.dump(r,f,indent=2)
print(r['kernel'],r['kvm_device_access'],r['modules'],r['bios'],r['prior_plan_bytes'])

