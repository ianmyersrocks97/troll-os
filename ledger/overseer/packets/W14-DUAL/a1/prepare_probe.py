from pathlib import Path
import json,sys,subprocess,hashlib,secrets,os,textwrap,re
sys.path.insert(0,str(Path(__file__).resolve().parent))
from fetch import out,guard,sha,save
guard()
prior=out.parents[1]/'W14-GUEST/a1'
source=prior/'host-boot.py'
assert sha(source.read_bytes())=='ad44895ab211434bc1b23fb707ba42219fd8688cb2a86f62a49e1c8a6451f689'
probe=Path('os-image/tests/guest_probe.py')
blob=subprocess.check_output(['git','show','192755d:os-image/tests/guest_probe.py'])
assert sha(blob)=='f28a58b1c00c9133bf149b47a44dda19961f1f9542e8d100c99d7c0505b6f4e0' and probe.read_bytes() in (blob,blob.replace(b'\n',b'\r\n'))
assert re.fullmatch('builder[0-9]{1,2}',sys.argv[1])
t=out/sys.argv[1];t.mkdir()
c=secrets.token_hex(16)
j=json.loads(subprocess.check_output([sys.executable,'-IB',str(probe),'seed',c]))
audit="""import os,json,base64,sys,shutil,subprocess,hashlib
from pathlib import Path
assert os.getuid()==0 and sorted(os.listdir('/sys/class/net'))==['lo']
tools='podman buildah rpm bootc bootc-image-builder ostree skopeo dnf cosign lb debootstrap dpkg-deb xorriso xz gzip tar bash gpgv systemd-nspawn chroot python3 mount mksquashfs setpriv'.split()
def read(*args):
 return subprocess.run(args,capture_output=True,timeout=15).stdout.decode(errors='replace').splitlines()
units=read('systemctl','--failed','--plain','--no-legend','--no-pager','list-units')
data=dict(challenge='CHALLENGE',boot_id=Path('/proc/sys/kernel/random/boot_id').read_text().strip(),tools={n:shutil.which(n) for n in tools},root_free=shutil.disk_usage('/').free,failed=[s.split()[0] for s in units if s.strip()],os=Path('/etc/os-release').read_text().splitlines()[:5],network=sorted(os.listdir('/sys/class/net')),rpm=read('rpm','-q','podman','dnf5','bootc','ostree','python3','kernel-core','cloud-init','glibc'))
msg=base64.b64encode(json.dumps(data).encode())
assert len(msg)<3000
with open('/dev/ttyS0','wb',buffering=0) as serial:serial.write(b'\\nHX_ENV:'+msg+b'\\n')
""".replace('CHALLENGE',c)
j['user-data']=j['user-data'].replace('\npower_state:',"\n    /usr/bin/python3 -IB -S - <<'HX_PY'\n"+textwrap.indent(audit,'    ')+"    HX_PY\npower_state:")
b=json.dumps(j).encode()
save(t/'seed.json',b);save(t/'target.json',json.dumps(dict(seed=sha(b),challenge=c,fixture=sha(probe.read_bytes()),blob=sha(blob))).encode())
s=source.read_text().replace("trial=work/tag","work=p/'ledger/overseer/packets/W14-DUAL/a1'\nguard()\ntrial=work/tag")
s=s.replace("or overlay.stat()", "or overlay.stat()")
i=s.index('witness[\'observed\']=');end=s.index('\npin(base,basepin)',i)
s=s[:end]+'''
import base64
envrows=re.findall(rb'^HX_ENV:([a-zA-Z0-9+/=]{4,3000})\\r?\\n',raw,re.M)
witness['observed']=len(rows)==1 and witness['markers']==1 and len(envrows)==1 and raw.count(b'HX_ENV:')==1
witness['warnings']={k:raw.lower().count(k.encode()) for k in ('sshd','failed to start','preset','warning','denied','error','dependency failed','timed out')}
if witness['observed']:
 report=json.loads(base64.b64decode(envrows[0],validate=True))
 witness['environment']=report
 cmd=['/usr/bin/python3','-IB',str(p/'os-image/tests/guest_probe.py'),'check']
 def check(ch,payload):
  return subprocess.run(cmd+[ch],input=payload,capture_output=True,timeout=15)
 v=check(expected['challenge'],raw)
 witness['full_stream_exit']=v.returncode
 witness['duplicate_rejected']=check(expected['challenge'],raw+rows[0]).returncode!=0
 witness['missing_rejected']=check(expected['challenge'],raw.replace(rows[0],b'')).returncode!=0
 witness['stale_rejected']=check('0'*32,raw).returncode!=0
 if v.returncode==0:
  record=json.loads(v.stdout)
  witness['correlated']=record['boot_id']==report['boot_id'] and record['challenge']==report['challenge']==expected['challenge'] and report['network']==['lo']
  dump(trial/'sql.json',record)
''' +s[end:]
s+="\\nassert witness['correlated'] and all(witness[x+'_rejected'] for x in ['duplicate','missing','stale'])\\n".replace('\\n','\n')
save(t/'launch.py',s.encode())
