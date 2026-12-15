"""Re-check saved W14-GUEST observations and seed bytes locally. No VM or download."""
from pathlib import Path
import sys, os, json, hashlib, subprocess
assert sys.flags.isolated and sys.dont_write_bytecode and not sys.flags.optimize
assert Path.cwd().resolve()==Path('D:/hive-work/hx-resume-20261213/integration')
d=Path('ledger/overseer/packets/W14-GUEST/a1')
assert d.resolve()==Path(__file__).resolve().parent and not any(os.path.lexists(f/'STOP') for f in (Path('.'),d,Path('ledger/overseer')))
def sha(b):return hashlib.sha256(b).hexdigest()
def read(f):return json.loads(f.read_bytes())
def git(*args):return subprocess.check_output(['git','--no-optional-locks',*args])
built='2682a66680958aa52f00132130521403c57d07d1'
merged='192755d8543d3786121f84be2496674ab510a43d'
assert git('rev-parse',merged+'^2').decode().strip()==built

def add_status(b):
 j=json.loads(b)
 cfg=j['user-data']
 assert cfg.count('\npower_state:\n')==1
 audit="""    /usr/bin/python3 -IB -S - <<'W14_STATUS'
    import re, subprocess
    lines = subprocess.check_output(['/usr/bin/systemctl','--failed','--plain','--no-legend','--no-pager','list-units'], timeout=10).decode('utf8').splitlines()
    names = [line.split()[0] for line in lines if line.strip()]
    assert len(names) <= 12 and all(re.fullmatch(r'[a-zA-Z0-9_.@-]{1,80}', name) for name in names)
    with open('/dev/ttyS0','wb',buffering=0) as stream:
        stream.write(('\\nW14STATUS:' + ','.join(names) + '\\n').encode('ascii'))
    W14_STATUS"""
 j['user-data']=cfg.replace('\npower_state:\n','\n'+audit+'\npower_state:\n')
 b=json.dumps(j).encode()
 return b

for name in ('os-image/tests/guest_probe.py','os-image/tests/test_guest_probe.py','reports/W14_GUEST.md'):
 blob=git('show',built+':'+name)
 assert blob==git('show','HEAD:'+name)
 assert Path(name).read_bytes() in [blob,blob.replace(b'\n',b'\r\n')]
probe_blob=git('show',built+':os-image/tests/guest_probe.py')
assert sha(probe_blob)=='f28a58b1c00c9133bf149b47a44dda19961f1f9542e8d100c99d7c0505b6f4e0'
probe=Path('os-image/tests/guest_probe.py')
ids=set()
chals=set()
out={}
ref='16020698eac74ba0f043671ad47776882c394dbf58d36167680a73e4e013b9c8'
back='28680fe5b371a5a82ebf43a31926e086a168e59949d03969c5093e7071f90b7f'
last=None
for tag in ['boot1','boot2','fault1','recovery1','merged1','health1']:
 t=d/tag
 w=read(t/'host-observed.json')
 a=read(t/'target.json')
 c=a['challenge']
 assert c==w['challenge'] and c not in chals
 chals.add(c)
 actual=probe_blob if tag not in ('merged1','health1') else probe_blob.replace(b'\n',b'\r\n')
 assert sha(actual)==w['source_sha256']==a['fixture']
 if tag=='merged1' or tag=='health1':
  full=read(t/'full-check.json')
  assert full['merge']==merged and full['full_stream_verified'] and full['console_sha256']==w['console_sha256']
  assert full['duplicate_marker_rejected'] and full['missing_marker_rejected']
 assert w['runner_sha256']==sha((d/('host-boot.py' if tag!='fault1' else 'fault-boot.py')).read_bytes())
 assert w['backing']==back and w['no_scratch'] and not os.path.lexists(t/'tmp') and w['preserved_backing'] and w['previous_build_unchanged_metadata']
 assert w['shutdown']==[dict(guest=True,reason='guest-shutdown')] and w['termination']=='normal' and w['kvm'] and w['exit']==0 and w['markers']==1 and w['console_bytes']<=4194304 and not w['diagnostics']['kernel panic']
 assert w['argv'][w['argv'].index('-nic')+1]=='none'
 assert not last or w['begin']>last
 last=w['done']
 b=subprocess.check_output([sys.executable,'-IB',str(probe),'seed',c],timeout=15)
 entry=out[tag]=dict(duration=w['elapsed_seconds'],observation_sha256=sha((t/'host-observed.json').read_bytes()),challenge=c,guest_shutdown=True,no_scratch=True)
 if tag=='fault1':
  j=json.loads(b)
  head='#cloud-config\n'
  assert j['user-data'].startswith(head)
  j['user-data']=j['user-data'].replace(head,head+'write_files:\n  - path: /var/tmp/hive-w14-guest-canary\n    permissions: "0600"\n    content: stale-guest-state\n',1)
  b=json.dumps(j).encode()
  assert w['trial_error']==['marker'] and not w['observed'] and not (t/'observation.bin').exists() and w['diagnostics']['hive_w14_v1']==0 and w['diagnostics']['hive_w14_err']==1
  entry['rejected_preexisting_marker']=True
 else:
  assert w['observed'] and w['diagnostics']['hive_w14_v1']==1 and w['diagnostics']['hive_w14_err']==0
  raw=(t/'observation.bin').read_bytes()
  def replay(ch):
   return subprocess.run([sys.executable,'-IB',str(probe),'check',ch],input=raw,capture_output=True,timeout=15)
  proc=replay(c)
  stale=replay(read(d/('boot2' if tag=='boot1' else 'boot1')/'target.json')['challenge'])
  assert not proc.returncode and proc.stdout==(t/'verified.json').read_bytes() and stale.returncode!=0 and not stale.stdout
  r=json.loads(proc.stdout)
  assert r['fresh_marker'] and r['network']==['lo'] and r['uid']==r['gid']==65534
  assert r['boot_id'] not in ids and r['challenge']==r['result']['trial']==c
  ids.add(r['boot_id'])
  got=sha(json.dumps(r['result']['observed'],sort_keys=True,separators=(',',':')).encode('ascii'))
  assert got==ref and len(r['result']['observed'])==6
  entry.update(oracle=got,boot_id=r['boot_id'],cross_trial_rejected=True,verified_sha256=sha(proc.stdout))
 if tag=='health1':b=add_status(b)
 assert sha(b)==a['seed']
assert len(ids)==5 and len(chals)==6
for tag,v in read(d/'guest-pair.json')['trials'].items():assert v==out[tag]
print('Verified five different boots with six SQL observations each and one rejection before SQL. Evidence replay only.')
