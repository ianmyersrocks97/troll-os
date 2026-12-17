"""Offline a2 development guest. Extends W14-GUEST/a1/host-boot.py."""
import secrets,base64,tarfile,fcntl
from pathlib import Path
import os,sys,stat,json,subprocess,hashlib,datetime,time,struct,re,shutil,tempfile
p=Path('/mnt/d/hive-work/hexgenie-tasks/a2/14')
h=Path('/home/hexgenie')
if sys.flags.optimize: raise RuntimeError("Assertions required")
assert Path.cwd()==p and p.resolve()==p and h==Path.home() and os.getuid()==os.geteuid()==1000 and sys.flags.isolated and not sys.flags.optimize
work=p/'ledger/overseer/packets/W14-GUEST/a1'
out=p/'guests'
assert out.resolve()==out
out.mkdir(exist_ok=True)
lease=(out/'vm.lock')
assert not lease.is_symlink()
lock=lease.open('a')
fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
def guard():
 assert all(not os.path.lexists(f) for f in [Path(__file__).resolve().parents[2]/'STOP',Path(__file__).resolve().parents[2]/'ledger/overseer/STOP',p/'STOP',p/'ledger/overseer/STOP',work/'STOP',out/'STOP',p.parent/'integration/STOP',p.parent/'integration/ledger/overseer/STOP']) and work.resolve()==work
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
# WSL installed this Noble security update before the build. Check its exact
# package, local distribution metadata, package verifier and replacement bytes.
lib="/usr/lib/x86_64-linux-gnu/libbpf.so.1.3.0"
lib_sha="d0671e9adc6b6c74669a23a2242dae8011c711254ec46d4410a8aa82e21fcb0a"
ver="1:1.3.0-2ubuntu0.1"
assert run(["/usr/bin/dpkg-query","-W","-f=${Version}","libbpf1:amd64"],env=env).decode()==ver
assert run(["/usr/bin/dpkg","--verify","libbpf1:amd64"],env=env)==b""
assert b"SHA256: 1c0677a80d29c4b7c0a3c6904893bac922f60d1e4cc0d731024b4722a8d9d30b" in run(["/usr/bin/apt-cache","show","libbpf1="+ver],env=env)
for paths in host['libraries'].values():
 if lib in paths:
  assert paths[lib]=="0e9998e17e38d78e5ce953f89a5e6a7c8b457d3e1bfe71e3ec5a1cfb05bbd1c3"
  paths[lib]=lib_sha
 for name,digest in paths.items():pin(Path(name),digest)

rev,clean=sys.argv[1:3]
assert re.fullmatch('[0-9a-f]{40}',rev) and clean in ('clean','dirty')
dirty=clean=='dirty'
del sys.argv[1:3]
assert len(sys.argv) in (2,4,5,7) and re.fullmatch('[a-z]+[0-9]{1,2}',sys.argv[1])
if (len(sys.argv)==5 and sys.argv[4] not in ('--sandbox','--t3-user','--audit-carrier','--stage-overlay')) or (len(sys.argv)==7 and sys.argv[4]!='--nanbeige'):
 raise ValueError('unknown guest profile')
tag=sys.argv[1]
trial=out/tag
guard()
trial.mkdir()
assert trial.resolve()==trial
payload=None
payload_hash=None
payload_size=0
service=len(sys.argv)==5 and sys.argv[4]=='--t3-user'
audit=len(sys.argv)==5 and sys.argv[4]=='--audit-carrier'
sandbox=len(sys.argv)==5 and sys.argv[4]=='--sandbox'
builder=len(sys.argv)==5 and sys.argv[4]=='--stage-overlay'
carrier=None
carrier_hash=None
if audit:
 carrier=p/'artifacts/bootc-media.sqfs'
 carrier_hash='19325ebe4179d3d487dc373b4c83c2e4c6539e13469a3d715c44b6426b99138a'
 assert carrier.resolve()==carrier and carrier.stat().st_nlink==1
 assert carrier.stat().st_size==3868778496 and carrier.stat().st_size%512==0
 pin(carrier,carrier_hash)
model=None
model_hash=None
if len(sys.argv)==7:
 assert sys.argv[4]=='--nanbeige'
 model=Path(sys.argv[5])
 model_hash=sys.argv[6]
 assert model==p.parent/'05/artifacts/nanbeige.raw' and model_hash=='14b98ff23dbc977cfb06a845235c267a9212ac48ad681b1de831c90a671c749b' and model.stat().st_nlink==1
 assert re.fullmatch(r'[a-zA-Z0-9_./-]+',str(model)) and re.fullmatch('[0-9a-f]{64}',model_hash)
 assert model.stat().st_size==2793675776
 pin(model,model_hash)
 with model.open("rb") as fd:
  fd.seek(2793675360)
  assert fd.read()==bytes(416)

if len(sys.argv)>2:
 payload=Path(sys.argv[2])
 assert payload.resolve()==payload and payload.is_relative_to(p.parent)
 assert payload.relative_to(p.parent).parts[1]=='artifacts' and payload.stat().st_nlink==1
 assert re.fullmatch(r'[a-zA-Z0-9_./-]+',str(payload)) and re.fullmatch('[0-9a-f]{64}',sys.argv[3])
 payload_hash=sys.argv[3]
 payload_size=payload.stat().st_size
 assert payload_size%512==0 and 0<payload_size<=1073741824
 if audit:
  assert payload==p/'artifacts/check_bootc_medium.tar'
  assert payload_hash=='26f1b7eabde1c029a7249dcc3eade03b1a554afe04f45ddce81b390dc0a57d59'
 if service:
  assert payload==p.parent/'17/artifacts/t3stop2.tar' and not dirty
  assert payload_hash=='953b19502ed76518db6cf544e981f0c16d68d0e8de9742423f551f791a1bf907'
 if builder:
  assert payload==p.parent/'integration/artifacts/overlay2.tar'
  assert payload_hash=='6cb939f857ed48ffd46df927f4fd7a0ae40aca58bcd0f526e7b4a173e1a1c8c8'
  assert not dirty
 pin(payload,payload_hash)
 names=set()
 total=0
 with tarfile.open(payload,'r:') as archive:
  for entry in archive:
   path=Path(entry.name)
   assert not path.is_absolute() and '..' not in path.parts and (entry.isfile() or entry.isdir())
   assert str(path) not in names and len(names)<20000
   names.add(str(path))
   total+=entry.size
   assert total<=1073741824
 assert ('probe.py' if sandbox else 'run.sh') in names
# Only the reviewed gateway archive on a clean model run needs more time for
# rootless OCI import. All media hashes and input ceilings are checked above.
gateway=(bool(model) and not dirty and (payload,payload_hash) in (
         (p.parent/'integration/artifacts/pantheon-gateway/gw3.tar',
          'c2ed68818e33243a8f0967f19fe125ad24dcd9b8260d25eff76460f56477e0fa'),
         (p.parent/'integration/artifacts/pantheon-gateway/gw9.tar',
          '3b6eb2e3d570259f430b710fa96dd4adff2701cd0c519e554f5202c073f1662f'),
         (p.parent/'integration/artifacts/pantheon-gateway/gw7.tar',
          '92d67e53beea1b08951d8954061d9813f2bbd01807d663abeadb1aa826b25b34'),
         (p.parent/'integration/artifacts/pantheon-gateway/gw6.tar',
          'a703466be24246862a6f3b7bdb50b35d7fba726956997b79f7b3a9f391a3065f'),
         (p.parent/'integration/artifacts/pantheon-gateway/gw5.tar',
          'ba1320f531848d43e43cbd01ce6679f09b14d0cea8da115bcac9d6d3aef2ac3d'),
         (p.parent/'integration/artifacts/pantheon-gateway/gw4.tar',
          'd6ab64fe7f8da2d2095393548ba4c98985d257bc4494887548cb864efc381070')))
framed=gateway and (tag,payload_hash) in (("gw8","92d67e53beea1b08951d8954061d9813f2bbd01807d663abeadb1aa826b25b34"),("gw9","3b6eb2e3d570259f430b710fa96dd4adff2701cd0c519e554f5202c073f1662f"))
probe=Path(__file__).resolve().with_name("a2_guest_probe.py") if framed else p/'os-image/scripts/a2_guest_probe.py'
assert probe.is_file() and probe.resolve()==probe
challenge=secrets.token_hex(16)
code=(f"framed={framed}\nchallenge={challenge!r}\npayload_hash={payload_hash!r}\npayload_size={payload_size}\nbuilder={builder}\naudit={audit}\nservice={service}\nsandbox={sandbox}\nmodel_mode={bool(model)}\ngateway={gateway}\n" + probe.read_text())
config="""#cloud-config
users:
  - name: fedora
    lock_passwd: true
    shell: /bin/bash
disable_root: true
ssh_pwauth: false
ssh_genkeytypes: []
allow_public_ssh_keys: false
runcmd:
  - |
    /usr/bin/python3 -IBS - <<'HX_PROBE'
""" + "".join("    " + line + "\n" for line in code.splitlines()) + """    HX_PROBE
power_state:
  mode: poweroff
  delay: now
"""
data={"user-data":config,"meta-data":f"instance-id: a2-{challenge}\nlocal-hostname: hive-test.localdomain\n"}
expected=dict(challenge=challenge,fixture=sha(probe))
def original():
 d=h/'hx-vm/build/build.qcow2'
 assert d.resolve()==d
 return dict(inode=d.stat().st_ino,mtime_ns=d.stat().st_mtime_ns,size=d.stat().st_size)
assert original()==host['prior']
pin(base,basepin)
stamp=(base.stat().st_ino,base.stat().st_mtime_ns,base.stat().st_size)
assert os.access('/dev/kvm',os.R_OK|os.W_OK)
assert shutil.disk_usage(p).free>157000000000 and host['reserved_conservative']+7000000000<=250000000000
assert int(re.search(r'MemAvailable:\s+(\d+)',Path('/proc/meminfo').read_text())[1])>(9000000 if model else 5000000)
sdk=trial/'tmp'
sdk.mkdir()
env.update(TMPDIR=str(sdk),HOME=str(sdk),XDG_CACHE_HOME=str(sdk))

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
args=[str(q),'-no-user-config','-nodefaults','-no-reboot','-machine','pc,accel=kvm,usb=off','-cpu','host','-smp','2','-m',('6144' if model else '3072' if payload and not sandbox else '2048'),'-display','none','-monitor','none','-qmp','stdio','-nic','none','-serial','file:'+str(console),'-sandbox','on,obsolete=deny,elevateprivileges=deny,spawn=deny,resourcecontrol=deny']
for name in ['usr/share/qemu','usr/share/seabios','usr/lib/ipxe/qemu']:args+=['-L',str(qr/name)]
args+=['-drive','file='+str(overlay)+',format=qcow2,if=virtio,cache=writeback','-drive','file='+str(cd)+',format=raw,if=virtio,readonly=on']
if payload:args+=['-drive','file='+str(payload)+',format=raw,if=virtio,readonly=on']
if carrier:args+=['-drive','file='+str(carrier)+',format=raw,if=virtio,readonly=on']
if model:args+=['-drive','file='+str(model)+',format=raw,if=virtio,readonly=on']
assert all(f.is_file() and f.resolve()==f and f.stat().st_nlink==1 for f in [cd,overlay])
def restrict():
 resource.setrlimit(resource.RLIMIT_FSIZE,(6100000000,6100000000))
 resource.setrlimit(resource.RLIMIT_CORE,(0,0))
 os.nice(8)
guard()
start=time.monotonic()
witness=dict(begin=now(),revision=rev,dirty=dirty,libbpf=dict(version=ver,sha256=lib_sha),payload=payload_hash,service=service,builder=builder,carrier=carrier_hash,model=model_hash,sandbox=sandbox,challenge=expected['challenge'],source_sha256=expected['fixture'],runner_sha256=sha(Path(__file__)),backing=basepin,capacity=info['virtual-size'],seed_medium_sha256=sha(cd),argv=args)
output=b'';err=b'';status='normal'
with subprocess.Popen(args,env=env,stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,cwd=sdk,preexec_fn=restrict) as vm:
 try:
  vm.stdin.write(b'{"execute":"qmp_capabilities"}\n{"execute":"query-kvm"}\n{"execute":"query-status"}\n')
  vm.stdin.flush()
  while vm.poll() is None:
   guard()
   elapsed=time.monotonic()-start
   if elapsed>(550 if model or audit or builder else 300) or overlay.stat().st_size>6000000000 or (console.exists() and console.stat().st_size>4194304):
    status='limit';break
   if (framed or gateway and tag=="gw7") and elapsed>=120 and "pause_start" not in witness:
    witness["pause_start"]=elapsed
    vm.stdin.write(b'{"execute":"stop"}\n{"execute":"query-status","id":"paused"}\n')
    vm.stdin.flush()
    for _ in range(5):
     guard()
     time.sleep(0.4)
    vm.stdin.write(b'{"execute":"cont"}\n{"execute":"query-status","id":"continued"}\n')
    vm.stdin.flush()
    witness["pause_end"]=time.monotonic()-start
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
if "pause_start" in witness:
 witness["pause_status"]={ev["id"]:ev.get("return",{}).get("status") for ev in events if ev.get("id") in ("paused","continued")}
witness['errors_sha256']=hashlib.sha256(err).hexdigest()
if vm.returncode:print('QEMU',err[:480].decode('utf8','replace'))
raw=console.read_bytes() if console.exists() and console.stat().st_size<=4194304 else b''
witness['console_bytes']=len(raw);witness['console_sha256']=hashlib.sha256(raw).hexdigest()
witness['diagnostics']={k:raw.lower().count(k.encode()) for k in ('fedora','cloud-init','datasourcenocloud','kernel panic','power down','failed','login:','traceback','no bootable device','cidata','hx_a2:')}
rows=re.findall(rb'^HX_A2:([a-zA-Z0-9+/=]{4,6400})\r?\n',raw,re.M)
if framed:
 copies=re.findall(rb'HX_COPY:([a-f0-9]{64}):([a-zA-Z0-9+/=]{4,6400}):HX_END',raw)
 valid=[data for digest,data in copies if hashlib.sha256(data).hexdigest().encode()==digest]
 witness["serial_valid"]=len(valid)
 rows=list(set(valid)) if 2<=len(valid)<=3 and raw.count(b'HX_A2:framed-v1')==1 else []
if len(rows)==1:
 obs=json.loads(base64.b64decode(rows[0],validate=True))
 if obs.get('challenge')==challenge:
  witness['guest']=obs
witness['observed']='guest' in witness and 'failure' not in witness['guest']
if payload:pin(payload,payload_hash)
if model:pin(model,model_hash)
if carrier:pin(carrier,carrier_hash)
pin(base,basepin)
assert stamp==(base.stat().st_ino,base.stat().st_mtime_ns,base.stat().st_size) and original()==host['prior']
witness['preserved_backing']=True;witness['previous_build_unchanged_metadata']=True
for f in [cd,overlay,console,src/'user-data',src/'meta-data']:
 if not f.exists():continue
 assert f.is_file() and f.resolve()==f and f.is_relative_to(sdk) and sdk.parent==trial and trial.parent==out and f.stat().st_nlink==1
 f.unlink()
src.rmdir();sdk.rmdir()
witness['no_scratch']=not os.path.lexists(sdk)
dump(trial/'host-observed.json',witness)
print(json.dumps({k:v for k,v in witness.items() if k not in ('argv','runner_sha256','errors_sha256','source_sha256')}))
assert witness['observed'] and vm.returncode==0 and status=='normal' and witness['kvm'] and witness['shutdown']==[dict(guest=True,reason='guest-shutdown')] and witness['no_scratch']
obs=witness['guest']
assert obs['offline'] and obs['host_mounts']==0 and obs['seed_read_only'] and obs['release']==44
assert re.fullmatch('[0-9a-f]{32}',obs['boot_id'])
assert obs['result_sha256']==hashlib.sha256(b'retained\nstopped\nrefused\n').hexdigest()
if payload:assert obs['payload']['exit']==0 and obs['payload']['checks']
