"""Offline readback only. No VM, acquisition, production promotion or secret key."""
from pathlib import Path
import os,hashlib,json,subprocess,sys
p=Path('ledger/overseer/packets/W14-DUAL/a1')
assert Path.cwd()==Path('D:/hive-work/hx-resume-20261213/integration') and p.resolve()==Path(__file__).resolve().parent
assert sys.flags.isolated and not sys.flags.optimize and sys.dont_write_bytecode
def guard():
 assert not any(os.path.lexists(d/'STOP') for d in [p,p.parents[1]/'W14-PROMPT/a1',p.parents[2],Path.cwd()])
def read(f):return json.loads((p/f).read_bytes())
def sha(f):
 guard()
 assert f.resolve()==f.absolute() and f.is_file()
 with f.open('rb') as a:return hashlib.file_digest(a,'sha256').hexdigest()
guard()
pins=read('../../W28/a1/wheel.json')[0]
assert Path(sys.executable)==Path(pins['python']) and sha(Path(sys.executable))==pins['sha256'] and sha(Path(pins['base_python']))==pins['base_sha256']
assert sha(Path('requirements.lock'))==pins['lock']
built='250d1c3f3adfa9367856ccfffdbd33e9b9faa0a1'
assert subprocess.run(['git','merge-base','--is-ancestor',built,'HEAD']).returncode==0
it=read('integration.json')
assert it['built_commit']==built and (p/'review.md').read_text(encoding='utf8').startswith('ACCEPT\nfamily=claude')
for phase in ('before','after'):
 checks=it[phase];assert len(checks)==6
 for n,r in checks.items():assert r['exit']==0 and sha(p/r['log'])==r['sha256'] and r['command']==it['before'][n]['command']
 log={j['test']:j for j in map(json.loads,(p/checks['test']['log']).read_bytes().splitlines())}
 assert log['finished']['private_lab_removed'] and log['resume_and_replay']['no_duplicate_effects'] and log['resume_and_replay']['no_duplicate_receipts']
 assert log['checkpoint_restart']['job']==log['resume_and_replay']['job']!=log['checklist']['job']
 assert log['checkpoint_restart']['before']!=log['checkpoint_restart']['after']
 assert log['refusals']['absent_state'] and log['refusals']['duplicate_worker']
 for passage in log['checkpoint_restart']['passages']:
  path=passage['path'];assert path in ('os-image/hive/notes/v1.md','os-image/hive/notes/v2.md')
  b=Path(path).read_bytes().replace(b'\r\n',b'\n')
  assert hashlib.sha256(b).hexdigest()==passage['sha256']
  assert b[passage['offset']:][:passage['length']].decode().strip()==passage['text']
for name in ('test','contract','security'):
 w=read('win-'+name+'.json');assert w['exit']==0 and sha(p/('win-'+name+'.log'))==w['sha256']
runs=read('regression/runs.json')
fixture=read('regression/fixture.json')
assert [i['log'] for i in runs if i['exit']] == ['test_comparison_fixture-test.log']
assert b'ValueError: interpreter' in (p/'regression/test_comparison_fixture-test.log').read_bytes()
assert len(runs)==16 and len(fixture)==3 and all(i['command'][0]==pins['base_python'] and i['exit']==0 for i in fixture)
for rec in runs+fixture:
 assert sha(p/'regression'/rec['log'])==rec['sha256']
for record in read('hive-v1-final.json')['stage']:
 assert record['files']==88 and sha(p/record['file'])==record['sha256']=='fc5a197a923cbc4f788fe685e1834719e904136b41fddcb40b7fc55e08e3fa2a'
for distro,row in read('contexts2/inputs.json').items():
 a,b=row['inputs'];assert sha(p/'contexts2'/a['path'])==sha(p/'contexts2'/b['path'])==a['sha256']==b['sha256']
s=p/'sign3';record=read('sign3/result.json');assert record['private_material_removed']
cos=Path('D:/Plans/hexGenieOS/runtime/tools/cosign/3.1.6/cosign-windows-amd64.exe')
assert sha(cos)==record['cosign_sha256']=='0a5abb35f16b18266d6f3991cb69f8933c4449c1eafb475ae57bde554b273ddf'
pub=s/'verifier/cosign.pub'
assert sha(pub)==record['key_sha256']
for key,h in read('sign3/media/inputs.json')['sha256'].items():assert sha(p/key)==h
for sig,name,accept in [('inputs.sig','inputs.json',True),('absent.sig','inputs.json',False),('inputs.sig','changed.json',False)]:
 guard()
 r=subprocess.run([cos,'verify-blob','--offline','--key',pub,'--signature',s/'media'/sig,'--insecure-ignore-tlog=true',s/'media'/name],timeout=30,capture_output=True,env={k:v for k,v in os.environ.items() if k.upper() in ('SYSTEMROOT','WINDIR','TEMP','TMP','SYSTEMDRIVE')})
 assert (r.returncode==0)==accept
bootids=set()
for tag in ('builder2','builder4','builder5'):

 a=read(tag+'/verified.json');o=read(tag+'/host-observed.json')
 assert a['stream']==o['console_sha256'] and o['markers']==1 and o['preserved_backing'] and o['no_scratch'] and o['kvm'] and o['exit']==0
 assert o['shutdown']==[dict(guest=True,reason='guest-shutdown')] and o['argv'][o['argv'].index('-nic')+1]=='none'
 assert a['sql']['boot_id'] not in bootids and a['sql']['network']==['lo']
 bootids.add(a['sql']['boot_id'])
 for c,ok in [(o['challenge'],True),('0'*32,False)]:
  r=subprocess.run([sys.executable,'-IB','os-image/tests/guest_probe.py','check',c],input=(p/tag/'observation.bin').read_bytes(),capture_output=True,timeout=20)
  assert (r.returncode==0)==ok
  if ok:assert json.loads(r.stdout)==a['sql']
 assert all(a['negative_exits'][k]!=0 for k in ('missing','duplicate','stale'))
assert read('builder4/verified.json')['debian']['inventory']==read('root2/readback.json')['inventory']
conf=read('builder5/verified.json')['configuration']
assert conf['passed'] and conf['fields']==read('config-criteria.json')['fields'] and conf['version']['stdout']==read('config-criteria.json')['version_sha256']
assert read('after.json')['disks']==read('before.json')['disks']
assert sha(p/'deb1/packages.raw')==read('deb1/manifest.json')['sha256']
q=p.parents[1]/'W14-PROMPT/a1'
assert subprocess.run(['git','merge-base','--is-ancestor','5c497f17f0da652d78f8950163286bf3a7772ce4','HEAD']).returncode==0
for phase in ['before','after']:
 checks=json.loads((q/(phase+'-checks.json')).read_bytes())
 assert len(checks)==6
 for k,z in checks.items():assert not z['exit'] and sha(q/z['log'])==z['sha256']
 events={j['test']:j for j in map(json.loads,(q/checks['test']['log']).read_bytes().splitlines())}
 assert events['checkpoint_restart']['question']=='Using only these local notes, what changed between the two versions? Cite each change and save an editable summary.'
 assert events['source_stage']['payload_sha256']==read('hive-v1-final.json')['stage'][0]['payload_sha256']
 assert events['failed_initialization']['restart_required'] and events['failed_initialization']['state_untouched']
 assert events['resume_and_replay']['no_duplicate_effects'] and events['resume_and_replay']['no_duplicate_receipts'] and events['finished']['private_lab_removed']
 assert (q/'review.md').read_text(encoding='utf8').startswith('ACCEPT\nfamily=claude')
 # Recheck this exact question and both source spans independently of the test harness.
 cp=events['checkpoint_restart']
 assert cp['job']==events['resume_and_replay']['job']!=events['checklist']['job']
 assert cp['before']!=cp['after'] and events['resume_and_replay']['attempts']==2
 assert events['cancel']['after_restart'] and events['edited_reopen']['revision']==1
 assert [(u['path'],u['offset'],u['length']) for u in cp['passages']]==[('os-image/hive/notes/v1.md',54,57),('os-image/hive/notes/v2.md',52,59)]
 for passage in cp['passages']:
  b=Path(passage['path']).read_bytes().replace(b'\r\n',b'\n')
  assert hashlib.sha256(b).hexdigest()==passage['sha256']
  assert b[passage['offset']:][:passage['length']].decode().strip()==passage['text']
for folder in [p,q]:
 merged=json.loads((folder/'integration.json').read_bytes())
 assert json.loads((folder/'protected.json').read_bytes())['matched']
 assert subprocess.check_output(['git','rev-parse',merged['commit']+'^2']).decode().strip()==merged['built_commit']
 assert subprocess.run(['git','merge-base','--is-ancestor',merged['commit'],'HEAD']).returncode==0
for name,digest in read('config-criteria.json')['files'].items():assert sha(p/name)==digest
assert 'ACCEPT' in (p/'config-review.md').read_text(encoding='utf8').splitlines()[0]
assert read('root2/summary.json')['matches']==355 and read('guestroot2/summary.json')['severities']['Critical']==32
assert len(read('scan-delta.json')['guestroot2']['critical'])==32 and len(read('critical-tracker.json'))==28
assert not read('source1/sources.json')['missing']
assert read('meta1/cache2.json')['lock']==sha(p/'meta1/locks2.json')
import tarfile
def contents(path):
 with tarfile.open(path,'r:') as t:
  members=t.getmembers()
  assert len(set(m.name for m in members))==len(members) and all(m.isdir() or m.isfile() for m in members)
  assert all(not m.name.startswith('/') and '..' not in Path(m.name).parts and m.uid==m.gid==0 for m in members)
  return {m.name:hashlib.sha256(t.extractfile(m).read()).hexdigest() for m in members if m.isfile() and m.mode==0o444}
files=contents(p/'hive-v1-final-a.tar')
assert len(files)==88 and hashlib.sha256(json.dumps(files,sort_keys=True,separators=(',',':')).encode()).hexdigest()==read('hive-v1-final.json')['stage'][0]['payload_sha256']
uuids=set()
for base,row in read('contexts2/inputs.json').items():
 prefix='overlay/' if base=='fedora' else 'config/includes.chroot/'
 uuids.add(row['test_state_uuid'])
 for variant in row['inputs']:
  path=p/'contexts2'/variant['path']
  observed=contents(path)
  assert all(observed[prefix+k]==h for k,h in files.items())
  with tarfile.open(path,'r:') as t:
   assert row['test_state_uuid'].encode() in t.extractfile(prefix+'usr/lib/systemd/system/var-lib-hexgenie.mount').read()
assert len(uuids)==2
for f,x in read('artifacts.json').items():
 target=p/f;assert target.resolve().is_relative_to(p.resolve()) and target.stat().st_size==x['bytes'] and sha(target)==x['sha256'],f
print('Verified HIVE development receipts, two staged copies per base, signed input controls and',len(bootids),'stock builder records. No product proof.')
