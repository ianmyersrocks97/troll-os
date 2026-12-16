"""Offline pre-build inventory from verified package controls. Never a final-root scan."""
from pathlib import Path
import os,sys,subprocess,hashlib,zipfile,json,collections,re
sys.path.insert(0,str(Path(__file__).resolve().parent))
from checkpoint import P,R,L,guard,sha as file_sha
import shutil,tempfile
def sha(b):return hashlib.sha256(b).hexdigest()
def save(f,b):
 guard()
 assert f.resolve()==f and f.is_relative_to(z)
 with f.open('xb') as o:o.write(b)
assert file_sha(R/'pins.yaml')=='5edd01af540d26e6cbff3d8439cc0d18ba57c015385936f8606a6b8d44e5f6ef'
assert file_sha(P/'notices/inventory.json')=='712c9d5a1129cbec0ae121122e4d464794438d91c56900185ae3b94df4be9fb5'
base=Path('D:/Plans/hexGenieOS/runtime')
pins=json.loads(Path('pins.yaml').read_bytes())
guard()
assert re.fullmatch(r'scan-[a-z]',sys.argv[1]) and (R/'runtime').resolve()==R/'runtime'
z=R/'runtime'/('hx15-'+sys.argv[1]);z.mkdir()
assert z.resolve()==z and shutil.disk_usage(z).free>74000000000
d=L/'packets/W14-DUAL/a1/meta1'
expected=json.loads((d/'bootstrap-scan/tools.json').read_bytes())
info={}
def tool(name):
 t=pins['tools'][name]
 f=Path(t['runtime_path'])/(name+'.exe')
 a=base/'downloads'/t['url'].split('/')[-1]
 assert sha(a.read_bytes())==t['sha256'] and f.resolve()==f
 with zipfile.ZipFile(a) as archive:
  h=sha(archive.read(f.name))
  assert sha(f.read_bytes())==h
 info[name]=dict(version=t['version'],binary=str(f),sha256=h,archive=t['sha256'])
 doc=json.loads((base.parent/t['evidence']).read_bytes())
 entry,=[x for x in doc['assets'] if x['name']==a.name]
 assert entry['digest']=='sha256:'+t['sha256'] and doc['tag_name']=='v'+t['version']
 assert info[name]==expected[name]
 import base64
 metadata=json.loads((base.parent/t['license_evidence']).read_bytes())
 with zipfile.ZipFile(a) as archive:terms=archive.read('LICENSE')
 assert sha(terms)=='c71d239df91726fc519c6eb72d318ec65820627232b2f796219e87dcf35d0ab4'
 assert terms==base64.b64decode(metadata['content']) and t['license']=='Apache-2.0'
 info[name].update(terms_sha256=sha(terms),license=t['license'],metadata_spdx=metadata['license']['spdx_id'])
 return f
syft=tool('syft');grype=tool('grype')
env={k:v for k,v in os.environ.items() if k.upper() in ['SYSTEMROOT','WINDIR','COMSPEC','SYSTEMDRIVE']}
env.update(HOME=str(z),USERPROFILE=str(z),TMP=str(z),TEMP=str(z),APPDATA=str(z),LOCALAPPDATA=str(z),SYFT_CHECK_FOR_APP_UPDATE='false',GRYPE_CHECK_FOR_APP_UPDATE='false',GRYPE_DB_AUTO_UPDATE='false',GRYPE_EXTERNAL_SOURCES_ENABLE='false',GRYPE_DB_VALIDATE_BY_HASH_ON_START='true')
def run(cmd,log):
 guard()
 result=subprocess.run(cmd,capture_output=True,env=env,cwd=z,timeout=180)
 save(z/(log+'.txt'),result.stderr)
 print(log,result.returncode,result.stderr[-250:])
 assert result.returncode==0
 return result.stdout
def project():
 db=json.loads(run([grype,'db','status','-o','json'],'db'))
 assert db.get('valid') and '2d4bbda8d937495a62940a73ccc7a7f960424fa2067ca081289f533424c5fddf' in str(db)
 info['database']=db
 save(z/'tools.json',json.dumps(info,indent=2).encode())
 lock=P/'bootstrap-security.json'
 assert sha(lock.read_bytes())=='286576c7c595185f050cfb22f32743ce9d632189f671fefcf508cd7a252595ca'
 conf=json.loads(lock.read_bytes())
 audit=json.loads((P/'notices/inventory.json').read_bytes())
 assert len(audit)==len(conf['packages'])==144
 summary={}
 for k in ('standard','minimal'):
  items=conf['plans'][k]['packages'];dest=z/k
  status=dest/'var/lib/dpkg/status'
  status.parent.mkdir(parents=True);(dest/'etc').mkdir()
  save(dest/'etc/os-release',b'ID=debian\nVERSION_ID="13"\nNAME="Debian GNU/Linux"\nVERSION_CODENAME=trixie\n')
  st=''
  for n in items:
   x=conf['packages'][n];assert audit[n]['control'] and audit[n]['content_hash']==x['SHA256']
   st+='Package: '+n+'\nStatus: install ok installed\nArchitecture: '+x['Architecture']+'\nVersion: '+x['Version']+'\n'+('Source: '+x['Source']+'\n' if x['Source'] else '')+'\n'
  save(status,st.encode())
  b=run([syft,'scan','dir:'+str(dest),'-q','-o','syft-json'],k+'-sbom')
  save(z/(k+'.syft.json'),b);sbom=json.loads(b)
  found={r['name']:r['version'] for r in sbom['artifacts'] if r['type']=='deb'}
  print('indexed',len(found),sbom['distro'].get('id'),flush=True)
  assert found=={n:conf['packages'][n]['Version'] for n in items} and sbom['distro']['id']=='debian'
  b=run([grype,'sbom:'+str(z/(k+'.syft.json')),'-q','-o','json'],k+'-scan')
  save(z/(k+'.grype.json'),b)
  rows=json.loads(b)['matches']
  report=[dict(package=r['artifact']['name'],id=r['vulnerability']['id'],severity=r['vulnerability']['severity'],fix=r['vulnerability']['fix']) for r in rows]
  save(z/(k+'.findings.json'),json.dumps(report,indent=2).encode())
  summary[k]=dict(packages=len(found),matches=len(report),severities=collections.Counter(r['severity'] for r in report),fixable=sum(r['fix']['state']=='fixed' for r in report))
  print(summary[k])
 save(z/'summary.json',json.dumps(dict(scope='Lock metadata projection only. No root filesystem or installation implied.',plans=summary),indent=2).encode())

guard()
with tempfile.TemporaryDirectory(dir=z,prefix='cache-') as cache:
 dest=Path(cache)/'6'
 dest.mkdir()
 for n in ('vulnerability.db','import.json'):
  guard()
  f=base/'grype-db/6'/n
  assert f.resolve()==f
  shutil.copyfile(f,dest/n)
  assert file_sha(f)==file_sha(dest/n)
 env.update(GRYPE_DB_CACHE_DIR=cache,GOMAXPROCS='2',SYFT_PARALLELISM='2',GRYPE_DB_AUTO_UPDATE='false',GRYPE_EXTERNAL_SOURCES_ENABLE='false',GRYPE_CHECK_FOR_APP_UPDATE='false',SYFT_CHECK_FOR_APP_UPDATE='false',DO_NOT_TRACK='1',NO_PROXY='*')
 project()
assert not Path(cache).exists()
from checkpoint import publish
publish(P/(sys.argv[1]+'.json'),dict(summary=json.loads((z/'summary.json').read_bytes()),lock=file_sha(P/'bootstrap-security.json'),tools=json.loads((z/'tools.json').read_bytes()),files={f.name:file_sha(f) for f in z.glob('*.json')},raw=z.relative_to(R).as_posix()))
