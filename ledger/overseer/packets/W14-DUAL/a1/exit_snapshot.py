"""Read-only KVM, previous images, pin and resource witness. No mounts."""
from pathlib import Path
import os,sys,hashlib,shutil,time,json,subprocess
root=Path('/mnt/d/hive-work/hx-resume-20261213/integration')
out=root/'ledger/overseer/packets/W14-DUAL/a1'
old=out.parents[1]/'W14-GUEST/a1'
home=Path('/home/hexgenie')
def guard():
 assert os.getuid()==os.geteuid()==1000 and Path.cwd()==root==root.resolve() and out.resolve()==out and sys.flags.isolated and not sys.flags.optimize
 assert not any(os.path.lexists(x/'STOP') for x in [root,root/'ledger/overseer',out])
def sha(p):
 assert p.resolve()==p and p.is_file()
 h=hashlib.sha256()
 with p.open('rb') as r:
  while b:=r.read(128<<20):
   guard(); h.update(b)
 return h.hexdigest()
def main():
 guard()
 tag=sys.argv[1];assert tag in ('before','after')
 host=json.loads((old/'host.json').read_bytes())
 data={'utc':time.strftime('%Y-%m-%dT%H:%M:%SZ',time.gmtime()),'uid':os.getuid(),'root':str(root),'kvm':os.access('/dev/kvm',os.R_OK|os.W_OK),'disk_free':{str(d):shutil.disk_usage(d).free for d in (root,home)},'memory':Path('/proc/meminfo').read_text().splitlines()[:3],'reserved':host['reserved_conservative'],'cap':60000000000,'disks':{},'tools':{}}
 for path in [home/'hx-vm/dl/Fedora-Cloud-Base-Generic-44-1.7.x86_64.qcow2',home/'hx-vm/build/build.qcow2']:
  st=path.stat();d=data['disks'][str(path)]=dict(inode=st.st_ino,mtime_ns=st.st_mtime_ns,size=st.st_size,allocated=st.st_blocks*512,sha256=sha(path))
  if path.name=='build.qcow2':assert host['prior'].items()<=d.items()
  else:assert d['sha256']=='28680fe5b371a5a82ebf43a31926e086a168e59949d03969c5093e7071f90b7f'
 for cmd in ['python3','gpgv','apt-get','dpkg-deb','cosign','skopeo','podman','bootc','bootc-image-builder','lb','debootstrap','xorriso','qemu-img','qemu-system-x86_64','grype','syft','Xvfb']:
  where=shutil.which(cmd,path='/usr/bin:/bin:'+str(home/'hx-probe/root/usr/bin'))
  data['tools'][cmd]=None if not where else dict(path=where,sha256=sha(Path(where).resolve()))
 if tag=='after':
  before=json.loads((out/'before.json').read_bytes())
  assert all(before[k]==data[k] for k in ('disks','tools','uid','kvm'))
 with (out/(tag+'.json')).open('x') as f:json.dump(data,f,indent=2)
 print(data['disks'],[k for k,v in data['tools'].items() if v])
if __name__=='__main__':main()
