"""Configuration-only contract for a fresh, verified offline Fedora builder. Runs in the guest."""
def configure(media):
 import subprocess,resource
 expected={'LB_DISTRIBUTION':'trixie','LB_ARCHITECTURE':'amd64','LB_SECURITY':'true','LB_UPDATES':'true','LB_APT_SECURE':'true','LB_MIRROR_BOOTSTRAP':'file:///mirror/debian','LB_MIRROR_CHROOT':'file:///mirror/debian','LB_MIRROR_CHROOT_SECURITY':'file:///mirror/debian-security'}
 argv=['/usr/bin/lb','config','--mode','debian','--distribution','trixie','--architecture','amd64','--binary-image','iso-hybrid','--bootloaders','syslinux','--debian-installer','none','--archive-areas','main','--apt-recommends','false','--apt-secure','true','--security','true','--updates','true','--firmware-binary','false','--firmware-chroot','false','--mirror-bootstrap','file:///mirror/debian','--mirror-chroot','file:///mirror/debian','--mirror-chroot-security','file:///mirror/debian-security','--mirror-binary','file:///mirror/debian','--mirror-binary-security','file:///mirror/debian-security','--bootappend-live','boot=live components console=ttyS0,115200n8']
 assert os.getuid()==0 and os.listdir('/sys/class/net')==['lo']
 root=Path('/var/tmp/hx-lb-tool')
 root.mkdir(mode=0o755)
 def write(name,b,mode):
  dest=root/name;dest.parent.mkdir(parents=True,exist_ok=True)
  assert dest.parent.resolve()==dest.parent
  with dest.open('xb') as f:f.write(b)
  dest.chmod(0o555 if mode&0o111 else 0o444)
  assert digest(dest.read_bytes())==digest(b)
 # All archives are verified before any extraction. No links are created during file writes.
 r,_,links,rows=unpack(media,write,lambda:None)
 assert r['inventory']=='f2abdefda377c579ba9ca7f8855e068f46c76c31c2e3508e247d6f7adf066db6'
 assert r['lb']=='3dead87e114a90ca11953edc362435bc69771c72e7d3f28dc92d1f16656d66d6'
 for n in ['dev','tmp','lab','etc','proc','var/lib/dpkg']:(root/n).mkdir(exist_ok=True,parents=True)
 for n in ['tmp','lab']:
  (root/n).chmod(0o700);os.chown(root/n,65534,65534)
 null=root/'dev/null';null.touch(exist_ok=False);null.chmod(0o666)
 for path,target in [('usr/bin/awk','mawk'),('usr/bin/which','which.debianutils')]:
  assert path not in rows and path not in links and 'usr/bin/'+target in rows
  links[path]=['2',target]
 for path,(typ,target) in sorted(links.items()):
  if not (path in ('bin','lib','lib64','sbin') or path.startswith(('usr/bin/','usr/lib/','usr/lib64/','usr/sbin/'))):continue
  if typ!='2' or target.startswith('/'):continue
  dest=root/path
  dest.parent.mkdir(parents=True,exist_ok=True)
  assert dest.parent.resolve()==dest.parent and not os.path.lexists(dest)
  src=(dest.parent/target).resolve()
  assert src.is_relative_to(root) and src!=dest
  dest.symlink_to(target)
 for path in ('lib64/ld-linux-x86-64.so.2','bin/sh','usr/bin/lb','usr/bin/awk'):
  assert (root/path).resolve(strict=True).is_relative_to(root)
 def limit():
  os.chroot(root);os.chdir('/lab')
  os.setgroups([]);os.setgid(65534);os.setuid(65534)
  assert os.getuid()==os.getgid()==65534
  for k,v in [(resource.RLIMIT_CORE,0),(resource.RLIMIT_CPU,15),(resource.RLIMIT_FSIZE,2097152),(resource.RLIMIT_AS,536870912),(resource.RLIMIT_NOFILE,64),(resource.RLIMIT_NPROC,64)]:
   resource.setrlimit(k,(v,v))
 env={'PATH':'/usr/sbin:/usr/bin:/sbin:/bin','LC_ALL':'C','LANG':'C','HOME':'/lab','TMPDIR':'/tmp','SOURCE_DATE_EPOCH':'1797292800','NO_COLOR':'1'}
 def invoke(args):
  a=subprocess.run(args,env=env,preexec_fn=limit,close_fds=True,stdin=subprocess.DEVNULL,capture_output=True,timeout=25)
  return dict(exit=a.returncode,stdout=digest(a.stdout),stderr=digest(a.stderr),last=a.stderr[-200:].decode(errors='replace'))
 version=invoke(['/usr/bin/lb','--version'])
 assert version['exit']==0 and version['stdout']==digest(b'20250505+deb13u1\n'),version
 result=invoke(argv)
 found={}
 cfg=root/'lab/config'
 if cfg.is_dir() and cfg.resolve()==cfg:
  for path in cfg.iterdir():
   if path.is_symlink() or not path.is_file():continue
   assert path.stat().st_size<2097152 and path.resolve()==path
   for k,v in re.findall(r'^(LB_[A-Z_]+)="([^"]*)"$',path.read_text(errors='replace'),re.M):
    if k in expected:
     assert k not in found or found[k]==v
     found[k]=v
 msg=dict(version=version,config=result,fields=found,challenge='@CHALLENGE@',boot_id=Path('/proc/sys/kernel/random/boot_id').read_text().strip(),uid=65534)
 msg['passed']=result['exit']==0 and expected==found and os.listdir('/sys/class/net')==['lo']
 with open('/dev/ttyS0','wb',buffering=0) as serial:serial.write(b'\nHX_LB:'+base64.b64encode(json.dumps(msg).encode())+b'\n')

