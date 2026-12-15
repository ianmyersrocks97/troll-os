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
import resource,signal
host=json.loads((work/'host.json').read_bytes())
for paths in host['libraries'].values():
 for name,digest in paths.items():pin(Path(name),digest)
assert len(sys.argv)==2 and re.fullmatch('[a-z]+[0-9]{1,2}',sys.argv[1])
tag=sys.argv[1]
work=p/'ledger/overseer/packets/W14-DUAL/a1'
guard()
trial=work/tag
assert trial.resolve()==trial and trial.is_dir()
seedfile=trial/'seed.json'
expected=json.loads((trial/'target.json').read_bytes())
pin(seedfile,expected['seed'])
pin(p/'os-image/tests/guest_probe.py',expected['fixture'])
def original():
 d=h/'hx-vm/build/build.qcow2'
 assert d.resolve()==d
 return dict(inode=d.stat().st_ino,mtime_ns=d.stat().st_mtime_ns,size=d.stat().st_size)
assert original()==host['prior']
pin(base,basepin)
stamp=(base.stat().st_ino,base.stat().st_mtime_ns,base.stat().st_size)
assert os.access('/dev/kvm',os.R_OK|os.W_OK)
assert shutil.disk_usage(p).free>102000000000 and host['reserved_conservative']+7000000000<=60000000000
assert int(re.search(r'MemAvailable:\s+(\d+)',Path('/proc/meminfo').read_text())[1])>5000000
sdk=trial/'tmp'
sdk.mkdir()
env.update(TMPDIR=str(sdk),HOME=str(sdk),XDG_CACHE_HOME=str(sdk))
data=json.loads(seedfile.read_bytes())
assert sorted(data)==['meta-data','user-data'] and expected['challenge'] in data['meta-data'] and expected['challenge'] in data['user-data']
assert all(0<len(txt)<128000 and txt.isascii() for txt in data.values())
src=sdk/'src'
src.mkdir()
for name,v in data.items():
 with (src/name).open('xb') as f:f.write(v.encode())
cd=sdk/'cidata.raw'
opts={'driver':'vvfat','dir':str(src),'label':'CIDATA','floppy':True,'fat-type':12,'rw':False}
run([qi,'convert','-O','raw','json:'+json.dumps(opts),cd],env=env)
vol=cd.read_bytes()
assert len(vol)==1474560 and vol[43:54]==b'CIDATA     ' and all(v.encode() in vol for v in data.values())
overlay=sdk/'only-writable-guest.qcow2'
run([qi,'create','-q','-f','qcow2','-F','qcow2','-b',base,overlay],env=env)
info=json.loads(run([qi,'info','--output=json','-f','qcow2',overlay],env=env))
assert info['virtual-size']==5368709120 and info['backing-filename']==str(base)
console=sdk/'console'
args=[str(q),'-no-user-config','-nodefaults','-no-reboot','-machine','pc,accel=kvm,usb=off','-cpu','host','-smp','2','-m','2048','-display','none','-monitor','none','-qmp','stdio','-nic','none','-serial','file:'+str(console),'-sandbox','on,obsolete=deny,elevateprivileges=deny,spawn=deny,resourcecontrol=deny']
for name in ['usr/share/qemu','usr/share/seabios','usr/lib/ipxe/qemu']:args+=['-L',str(qr/name)]
args+=['-drive','file='+str(overlay)+',format=qcow2,if=virtio,cache=writeback','-drive','file='+str(cd)+',format=raw,if=virtio,readonly=on']
assert all(f.is_file() and f.resolve()==f and f.stat().st_nlink==1 for f in [cd,overlay])
def restrict():
 resource.setrlimit(resource.RLIMIT_FSIZE,(6100000000,6100000000))
 resource.setrlimit(resource.RLIMIT_CORE,(0,0))
 os.nice(8)
guard()
start=time.monotonic()
witness=dict(begin=now(),challenge=expected['challenge'],source_sha256=expected['fixture'],runner_sha256=sha(Path(__file__)),backing=basepin,capacity=info['virtual-size'],seed_medium_sha256=sha(cd),argv=args)
output=b'';err=b'';status='normal'
with subprocess.Popen(args,env=env,stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,cwd=sdk,preexec_fn=restrict) as vm:
 try:
  vm.stdin.write(b'{"execute":"qmp_capabilities"}\n{"execute":"query-kvm"}\n{"execute":"query-status"}\n')
  vm.stdin.flush()
  while vm.poll() is None:
   guard()
   elapsed=time.monotonic()-start
   if elapsed>180 or overlay.stat().st_size>6000000000 or (console.exists() and console.stat().st_size>4194304):
    status='limit';break
   time.sleep(0.4)
 finally:
  if vm.poll() is None:
   vm.terminate()
   try: vm.wait(timeout=6)
   except subprocess.TimeoutExpired:vm.kill()
  output,err=vm.communicate(timeout=10)
witness.update(exit=vm.returncode,elapsed_seconds=round(time.monotonic()-start,3),termination=status,done=now(),overlay_bytes=overlay.stat().st_size)
events=[json.loads(line) for line in output.splitlines() if line.strip().startswith(b'{')]
witness['shutdown']=[ev.get('data',{}) for ev in events if ev.get('event')=='SHUTDOWN']
witness['kvm']=any(type(ev.get('return')) is dict and ev['return'].get('enabled') is True and ev['return'].get('present') is True for ev in events)
witness['qmp_events']=[ev['event'] for ev in events if 'event' in ev]
witness['errors_sha256']=hashlib.sha256(err).hexdigest()
if vm.returncode:print('QEMU',err[:480].decode('utf8','replace'))
raw=console.read_bytes() if console.exists() and console.stat().st_size<=4194304 else b''
witness['console_bytes']=len(raw);witness['console_sha256']=hashlib.sha256(raw).hexdigest()
witness['markers']=raw.count(b'HIVE_W14_')
witness['diagnostics']={k:raw.lower().count(k.encode()) for k in ('fedora','cloud-init','datasourcenocloud','kernel panic','power down','failed','login:','traceback','hive_w14_err','hive_w14_v1','no bootable device','cidata')}
errors=re.findall(rb'HIVE_W14_ERR:([a-z]{1,24})',raw)
if errors:witness['trial_error']=[x.decode() for x in errors if x in (b'identity',b'sql',b'archive',b'postcheck')]
# Keep only the bounded development observation for offline review. No raw boot log is archived.
rows=re.findall(rb'^HIVE_W14_V1:[a-zA-Z0-9+/=]{4,3060}\r?\n',raw,re.M)
if len(rows)==1 and witness['markers']==1:
 with (trial/'observation.bin').open('xb') as f:f.write(rows[0])
witness['observed']=len(rows)==1 and witness['markers']==1
import base64
envrows=re.findall(rb'^HX_ENV:([a-zA-Z0-9+/=]{4,3000})\r?\n',raw,re.M)
witness['observed']=len(rows)==1 and witness['markers']==1 and len(envrows)==1 and raw.count(b'HX_ENV:')==1
witness['unit_events']=[l[:230] for l in raw.decode(errors='replace').splitlines() if 'Failed to start' in l or 'preset' in l.lower()][:20]
witness['warnings']={k:raw.lower().count(k.encode()) for k in ('sshd','failed to start','preset','warning','denied','error','dependency failed','timed out')}
if witness['observed']:
 report=json.loads(base64.b64decode(envrows[0],validate=True))
 witness['environment']=report
 with (trial/'console.tmp').open('xb') as f:f.write(raw)

pin(base,basepin)
assert stamp==(base.stat().st_ino,base.stat().st_mtime_ns,base.stat().st_size) and original()==host['prior']
witness['preserved_backing']=True;witness['previous_build_unchanged_metadata']=True
for f in [cd,overlay,console,src/'user-data',src/'meta-data']:
 if not f.exists():continue
 assert f.is_file() and f.resolve()==f and f.is_relative_to(sdk) and sdk.parent==trial and trial.parent==work and f.stat().st_nlink==1
 f.unlink()
src.rmdir();sdk.rmdir()
witness['no_scratch']=not os.path.lexists(sdk)
dump(trial/'host-observed.json',witness)
print(json.dumps({k:v for k,v in witness.items() if k not in ('argv','runner_sha256','errors_sha256','source_sha256')}))
assert witness['observed'] and vm.returncode==0 and status=='normal' and witness['kvm'] and witness['shutdown']==[dict(guest=True,reason='guest-shutdown')] and witness['no_scratch']
