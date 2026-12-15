from pathlib import Path
import os,sys,stat,json,subprocess,hashlib,datetime,time,struct,re,shutil,tempfile
p=Path('/mnt/d/hive-work/hx-resume-20261213/integration')
h=Path('/home/hexgenie')
assert Path.cwd()==p and p.resolve()==p and h==Path.home() and os.getuid()==os.geteuid()==1000 and sys.flags.isolated and not sys.flags.optimize
work=p/'ledger/overseer/packets/W14-GUEST/a1'
old=Path('/mnt/d/Plans/hexGenieOS')
def guard():
 assert all(not os.path.lexists(f) for f in [p/'STOP',p/'ledger/overseer/STOP',work/'STOP']) and work.resolve()==work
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
import io,tarfile
db=work/'debian'
def public_deb(pkg,member,out):
 buf=run(['/usr/bin/dpkg-deb','--fsys-tarfile',pkg],timeout=45)
 with tarfile.open(fileobj=io.BytesIO(buf)) as t:
  m=t.getmember('./usr/share/keyrings/'+member)
  assert m.isfile() and m.size<60000000
  b=t.extractfile(m).read()
 if not out.exists():
  with out.open('xb') as f:f.write(b)
 assert out.read_bytes()==b
def verify(ring,document):
 a=subprocess.run(['/usr/bin/gpgv','--status-fd','1','--keyring',str(ring),str(document)],capture_output=True,timeout=40)
 statuses=[s.split() for s in a.stdout.decode(errors='replace').splitlines() if s.startswith('[GNUPG:] ')]
 v=[s[2] for s in statuses if s[1]=='VALIDSIG']
 errors=[s[1] for s in statuses if s[1] in ['BADSIG','ERRSIG','NO_PUBKEY','EXPKEYSIG','EXPSIG','REVKEYSIG','NODATA']]
 return dict(document=document.name,document_sha256=sha(document),keyring=ring.name,keyring_sha256=sha(ring),exit=a.returncode,valid_signatures=v,errors=errors)
signed=json.loads((work/'inputs.json').read_bytes())
path=qa/'state/lists/archive.ubuntu.com_ubuntu_dists_noble_universe_binary-amd64_Packages'
ref=next(t['indexes']['universe/binary-amd64/Packages']['sha256'] for t in signed['ubuntu'] if t['file']=='archive.ubuntu.com_ubuntu_dists_noble_InRelease')
pin(path,ref)
listing=path.read_bytes()
info=dict(ubuntu_verified_index=ref,rings={})
for name in ['debian-archive-keyring','debian-keyring']:
 pkg,=db.glob(name+'_*_all.deb')
 section=listing.split(b'\nPackage: '+name.encode()+b'\n',1)[1].split(b'\n\n')[0]
 digest=re.search(rb'\nSHA256: ([a-f0-9]{64})\n',section)[1].decode()
 pin(pkg,digest)
 assert b'/'+pkg.name.encode()+b'\n' in section
 out=db/(name+'.gpg')
 public_deb(pkg,name+'.gpg',out)
 info['rings'][name]=dict(package_sha256=digest,ring_sha256=sha(out))
ds=db/'live-build_20250505+deb13u1.dsc'
pin(ds,'06a47dd5b8f1d451b3fa71d4ec9efeb85633dc4eae57478d8439621011214e49')
info['original']=[verify(db/'debian-keyring.gpg',ds)]
for suite in ['trixie','bookworm']:
 info['original'].append(verify(db/'debian-archive-keyring.gpg',db/(suite+'.InRelease')))
print(json.dumps(info['original']))
dump(db/'verified-rings.json',info)