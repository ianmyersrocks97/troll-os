import sys,io,hashlib,json,re,tarfile,subprocess
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from indexes import p,prior,guard,env,dump,verify,sha
guard()
lists=Path('/home/hexgenie/hx-probe/apt/state/lists')
report={}
def sign(name,key,doc,fingerprint):
 guard()
 a=subprocess.run(['/usr/bin/gpgv','--status-fd','1','--keyring',key,doc],capture_output=True,timeout=25,env=env)
 valid=re.findall(r'^\[GNUPG:\] VALIDSIG (\w+)',a.stdout.decode(),re.M)
 assert fingerprint in valid and b'BADSIG' not in a.stdout
 report[name]=dict(key=sha(key),file=sha(doc),valid=valid,exit=a.returncode)
 return doc.read_bytes()
def unpack(pkg,name,ring):
 a=subprocess.check_output(['/usr/bin/dpkg-deb','--fsys-tarfile',pkg],env=env,timeout=20)
 with tarfile.open(fileobj=io.BytesIO(a)) as archive:
  member=archive.getmember('./usr/share/keyrings/'+name)
  assert member.isfile() and archive.extractfile(member).read()==ring.read_bytes()
def pkg(index,path):
 package=path.name.split('_')[0]
 sec=index.split(b'\nPackage: '+package.encode()+b'\n',1)[1].split(b'\n\n')[0]
 h=re.search(rb'\nSHA256: ([a-f0-9]{64})\n',sec)[1].decode()
 assert sha(path)==h and b'/'+path.name.encode()+b'\n' in sec
 return h
report['full']=verify(p/'meta1')
release=sign('ubuntu',Path('/usr/share/keyrings/ubuntu-archive-keyring.gpg'),lists/'archive.ubuntu.com_ubuntu_dists_noble_InRelease','F6ECB3762474EDA9D21B7022871920D1991BC93C')
assert report['ubuntu']['exit']==0
idx=lists/'archive.ubuntu.com_ubuntu_dists_noble_universe_binary-amd64_Packages'
assert sha(idx)=='687ffc969e7700137677b9cfe2f614ee2d638052a91a7c9bf31f3f6a3040a99a' and re.search(sha(idx).encode()+rb'\s+\d+ universe/binary-amd64/Packages\n',release)
ring=prior/'debian-archive-keyring.gpg'
deb=prior/'debian-archive-keyring_2023.4ubuntu1_all.deb'
report['older_ring']=pkg(idx.read_bytes(),deb);unpack(deb,ring.name,ring)
rel=sign('bootstrap',ring,prior/'trixie.InRelease','4CB50190207B4758A3F73A796ED0E7B82643E131')
assert hashlib.sha256(rel).hexdigest()==report['full']['trixie']['release']
import lzma
b=(prior/'main_binary-amd64_Packages.xz').read_bytes()
assert hashlib.sha256(b).hexdigest()==report['full']['trixie']['files']['main/binary-amd64/Packages.xz'][0]
x=lzma.decompress(b).split(b'\nPackage: debian-archive-keyring\n',1)[1].split(b'\n\n')[0]
deb=prior/'trixie-ring.deb'
assert b'SHA256: '+sha(deb).encode() in x
report['2025_ring']=sha(deb)
unpack(deb,'debian-archive-keyring.pgp',prior/'debian-2025.gpg')
report['scope']='Historical Ubuntu trust path, one historical verifiable Debian signer and two unknown keys. The verified 2025 keyring then validates all current signatures.'
dump(p/sys.argv[1],report)
print(report['bootstrap'],report['2025_ring'])
