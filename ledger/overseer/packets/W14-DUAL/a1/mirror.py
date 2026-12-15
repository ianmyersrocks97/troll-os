"""Local file mirror of reviewed locks. No apt hooks, no install, no package execution."""
from pathlib import Path
import sys,hashlib,json,os,re,shutil
sys.path.insert(0,str(Path(__file__).resolve().parent))
from cache import old_cache,check,prev,obj,d,out,save,sha,guard
from fetch import get
guard()
known=old_cache()
cfg=json.loads((d/'locks2.json').read_bytes());old=json.loads((prev/'offline-plans.json').read_bytes())
assert sha((d/'locks2.json').read_bytes())=='08c0b66afaa539e0fc72cc9717a13117f700707eaee371b70b1c6538d72e7c59'
dest=out/sys.argv[1];dest.mkdir()
def emit(rel,b,h):
 guard()
 path=dest/rel
 assert path.resolve().is_relative_to(dest) and path.resolve()==path and sha(b)==h
 if path.exists():assert sha(path.read_bytes())==h;return
 path.parent.mkdir(exist_ok=True,parents=True)
 save(path,b)
 assert sha(path.read_bytes())==h
def group(s):return 'debian-security' if s=='trixie-security' else 'debian'
metadata={}
for s,pin in cfg['inputs'].items():
 rel=Path(group(s))/'dists'/s
 inrel=(d/(s+'.InRelease')).read_bytes()
 emit(rel/'InRelease',inrel,pin['release'])
 name='main/binary-amd64/Packages.xz'
 b=(prev/'main_binary-amd64_Packages.xz' if s=='trixie' else d/(s+'.xz')).read_bytes()
 h=pin['files'][name][0]
 emit(rel/name,b,h);emit(rel/Path(name).parent/'by-hash/SHA256'/h,b,h)
 metadata[s]=pin['release']
 if s=='trixie':
  data=get(pin['url']+'Release',1200000)
  # Canonical signed payload can have dash-escaping.
  text=inrel.split(b'\n\n',1)[1].split(b'-----BEGIN PGP SIGNATURE-----')[0]
  assert data==re.sub(rb'(?m)^- ',b'',text)
  emit(rel/'Release',data,sha(data))
  signature=get(pin['url']+'Release.gpg',60000)
  emit(rel/'Release.gpg',signature,sha(signature))
  key='main/binary-amd64/Packages.gz'
  ref,n=re.search(rb'(?m)^ ([a-f0-9]{64})\s+(\d+) main/binary-amd64/Packages\.gz$',data).groups()
  emit(rel/key,get(pin['url']+key,int(n)),ref.decode())
  metadata['trixie-release']=sha(data)
for n,x in list(cfg['packages'].items())+list(old['packages'].items()):
 h=x['SHA256'];f=known.get(h,obj/h);check(f,x)
 assert x['Filename'].startswith('pool/') and '..' not in x['Filename'].split('/')
 emit(Path(group(x.get('suite')))/x['Filename'],f.read_bytes(),h)
files={f.relative_to(dest).as_posix():sha(f.read_bytes()) for f in dest.rglob('*') if f.is_file()}
save(out/(sys.argv[1]+'.json'),json.dumps(dict(scope='Partial air-gap pool, including older main archives for bootstrapping only. No install, signed source coverage in source1. Do not downgrade locked security inputs.',suites=metadata,count=len(files),packages=sum(k.endswith('.deb') for k in files),files=files),indent=2).encode())
print(len(files),sum(k.endswith('.deb') for k in files))
