"""Reconstruct the inert package tree in a tar layer only. Scan contents, never run it."""
import io,tarfile,json,sys,os,subprocess,collections
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from fetch import guard,save,out,sha
from unpack import unpack
guard()
d=out/'meta1';report=out/sys.argv[1];report.mkdir()
raw=out/'deb1/packages.raw';assert raw.is_file() and raw.resolve()==raw
def put(t,n,b,mode=0o444):
 m=tarfile.TarInfo(n);m.size=len(b);m.mode=mode;t.addfile(m,io.BytesIO(b))
def encode(obj):return json.dumps(obj,separators=(',',':')).encode()
with (report/'layer.tar').open('xb') as f,tarfile.open(fileobj=f,mode='w') as layer:
 def store(n,b,mode):put(layer,n,b,mode)
 data,controls,links,rows=unpack(raw.read_bytes(),store,guard)
 assert not any(k in rows for k in links)
 for k,(typ,target) in links.items():
  m=tarfile.TarInfo(k);m.type=typ.encode();m.linkname=target;layer.addfile(m)
 assert 'var/lib/dpkg/status' not in rows
 status=b''.join(b.rstrip()+b'\nStatus: install ok unpacked\n\n' for b in controls.values())
 put(layer,'var/lib/dpkg/status',status)
save(report/'readback.json',encode(data))
save(report/'regular-files.json',encode(rows))
save(report/'links.json',encode(links))
print(data,flush=True)
layer=(report/'layer.tar').read_bytes();h=sha(layer)
config=encode(dict(architecture='amd64',os='linux',config={},rootfs=dict(type='layers',diff_ids=['sha256:'+h]),history=[dict(created_by='W14 analysis-only unconfigured package contents')]))
key=sha(config)+'.json'
with (report/'scan.tar').open('xb') as f,tarfile.open(fileobj=f,mode='w') as t:
 put(t,key,config);put(t,'layer.tar',layer);put(t,'manifest.json',encode([dict(Config=key,RepoTags=['w14-unpacked:inspection'],Layers=['layer.tar'])]))
env={k:v for k,v in os.environ.items() if k.upper() in ['SYSTEMROOT','WINDIR','COMSPEC','SYSTEMDRIVE']}
env.update(HOME=str(report),USERPROFILE=str(report),TMP=str(report),TEMP=str(report),APPDATA=str(report),LOCALAPPDATA=str(report),SYFT_CHECK_FOR_APP_UPDATE='false',GRYPE_CHECK_FOR_APP_UPDATE='false',GRYPE_DB_AUTO_UPDATE='false',GRYPE_DB_CACHE_DIR='D:/Plans/hexGenieOS/runtime/grype-db',GRYPE_EXTERNAL_SOURCES_ENABLE='false',GRYPE_DB_VALIDATE_BY_HASH_ON_START='true')
tools=json.loads((d/'scan1/tools.json').read_bytes())
def run(name,args):
 guard()
 f=Path(tools[name]['binary']);assert sha(f.read_bytes())==tools[name]['sha256']==dict(syft='5c9d2ba5affae29c3c5ba5796ad28fc72780189fafcb893544325902a298b17e',grype='663d5d39c88013ef043a159f7ccc3bf6a17a1bb1346edfc2272e2b7e241daf27')[name]
 proc=subprocess.run([f,*args],env=env,cwd=report,capture_output=True,timeout=300)
 print(name,proc.returncode,proc.stderr[-230:],flush=True)
 save(report/(name+'.stderr'),proc.stderr);assert not proc.returncode
 save(report/(name+'.json'),proc.stdout);return json.loads(proc.stdout)
sbom=run('syft',['scan','docker-archive:'+str(report/'scan.tar'),'-q','-o','syft-json','--scope','all-layers'])
actual={r['name']:r['version'] for r in sbom['artifacts'] if r['type']=='deb' and r['foundBy']=='dpkg-db-cataloger'}
print('sbom',len(actual),len(sbom['artifacts']),sbom['distro'].get('id'),flush=True)
assert len(sbom['artifacts'])==154
extra=[dict(name=r['name'],version=r['version'],type=r['type'],path=r['locations'][0]['path'],cataloger=r['foundBy']) for r in sbom['artifacts'] if r['foundBy']!='dpkg-db-cataloger']
assert len(extra)==10 and all(i['path'].lstrip('/') in rows for i in extra)
save(report/'supplement.json',encode(extra))
assert actual=={n:json.loads((d/'locks2.json').read_bytes())['packages'][n]['Version'] for n in controls} and sbom['distro']['id']=='debian'
matches=run('grype',['sbom:'+str(report/'syft.json'),'-q','-o','json'])['matches']
review=dict(scope='Inert builder package files and links. Unpacked control metadata only. No postinst/configuration or final ISO.',packages=len(actual),artifacts=len(sbom['artifacts']),matches=len(matches),severities=collections.Counter(m['vulnerability']['severity'] for m in matches),fixed=sum(m['vulnerability']['fix']['state']=='fixed' for m in matches),layer_sha256=h)
print(review);save(report/'summary.json',json.dumps(review,indent=2).encode())
