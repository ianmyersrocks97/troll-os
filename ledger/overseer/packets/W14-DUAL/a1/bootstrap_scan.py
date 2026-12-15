"""Offline pre-build inventory from verified package controls. Never a final-root scan."""
from pathlib import Path
import os,sys,subprocess,hashlib,zipfile,json,collections,re
sys.path.insert(0,str(Path(__file__).resolve().parent))
from cache import d,sha,save,guard,obj,check
from cache import old_cache
base=Path('D:/Plans/hexGenieOS/runtime')
pins=json.loads(Path('pins.yaml').read_bytes())
guard()
z=d/sys.argv[1];z.mkdir()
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
 return f
syft=tool('syft');grype=tool('grype')
env={k:v for k,v in os.environ.items() if k.upper() in ['SYSTEMROOT','WINDIR','COMSPEC','SYSTEMDRIVE']}
env.update(HOME=str(z),USERPROFILE=str(z),TMP=str(z),TEMP=str(z),APPDATA=str(z),LOCALAPPDATA=str(z),SYFT_CHECK_FOR_APP_UPDATE='false',GRYPE_CHECK_FOR_APP_UPDATE='false',GRYPE_DB_AUTO_UPDATE='false',GRYPE_DB_CACHE_DIR=str(base/'grype-db'),GRYPE_EXTERNAL_SOURCES_ENABLE='false',GRYPE_DB_VALIDATE_BY_HASH_ON_START='true')
def run(cmd,log):
 guard()
 result=subprocess.run(cmd,capture_output=True,env=env,cwd=z,timeout=180)
 save(z/(log+'.txt'),result.stderr)
 print(log,result.returncode,result.stderr[-250:])
 assert result.returncode==0
 return result.stdout
db=json.loads(run([grype,'db','status','-o','json'],'db'))
assert db.get('valid') and '2d4bbda8d937495a62940a73ccc7a7f960424fa2067ca081289f533424c5fddf' in str(db)
info['database']=db
save(z/'tools.json',json.dumps(info,indent=2).encode())
lock=d/'bootstrap.json'
assert sha(lock.read_bytes())=='1bdfd227d1737db55ba63a95806f8fcaf9c5b0373891a942769ae88d12471a46'
conf=json.loads(lock.read_bytes())
audit=json.loads((d/'bootstrap-audit/inventory.json').read_bytes())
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
