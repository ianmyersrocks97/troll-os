"""Read-only validation of actual file mirror, including detached release and all pool objects."""
from pathlib import Path
import sys,hashlib,subprocess,json,lzma,gzip
sys.path.insert(0,str(Path(__file__).resolve().parent))
from indexes import verify,guard,keys,p,env,sha
guard()
d=p/'mirror1'
w=json.loads((p/'mirror1.json').read_bytes())
assert set(w['files'])==set(f.relative_to(d).as_posix() for f in d.rglob('*') if f.is_file())
assert w['packages']==379
for i,(rel,digest) in enumerate(w['files'].items()):
 if i%20==0:guard()
 path=d/rel;assert path.resolve().is_relative_to(d)
 assert sha(path)==digest
locks=p/'meta1/locks2.json'
assert sha(locks)=='08c0b66afaa539e0fc72cc9717a13117f700707eaee371b70b1c6538d72e7c59'
pinned=json.loads(locks.read_bytes())
assert pinned['inputs']==verify(p/'meta1')
for n,x in pinned['packages'].items():
 dirname='debian-security' if x['suite']=='trixie-security' else 'debian'
 assert w['files'][dirname+'/'+x['Filename']]==x['SHA256']
 assert w['files'][dirname+'/dists/'+x['suite']+'/InRelease']==pinned['inputs'][x['suite']]['release']
root=d/'debian/dists/trixie'
r=subprocess.run(['/usr/bin/gpgv','--status-fd','1','--keyring',keys,root/'Release.gpg',root/'Release'],capture_output=True,check=True,env=env,timeout=12)
assert r.stdout.count(b'VALIDSIG')==3
assert hashlib.sha256(gzip.decompress((root/'main/binary-amd64/Packages.gz').read_bytes())).hexdigest()==pinned['inputs']['trixie']['files']['main/binary-amd64/Packages'][0]
print('Detached main Release verified with three signatures. 379 archives checked, including every one of 367 current locks.')
