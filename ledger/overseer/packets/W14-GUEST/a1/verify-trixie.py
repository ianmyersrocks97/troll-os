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
import lzma
r=db/'trixie-ring.deb'
pin(r,'9ea7778e443144ca490668737a8ab22dd3e748bb99e805e22ec055abeb3c7fac')
public_deb(r,'debian-archive-keyring.pgp',db/'debian-2025.gpg')
report=verify(db/'debian-2025.gpg',db/'trixie.InRelease')
print(report)
assert not report['errors'] and report['exit']==0 and len(report['valid_signatures'])>=2
release=(db/'trixie.InRelease').read_text()
ref,size=re.search(r'(?m)^ ([a-f0-9]{64})\s+(\d+) main/binary-amd64/Packages.xz$',release.split('SHA256:\n')[1]).groups()
idx=db/'main_binary-amd64_Packages.xz'
pin(idx,ref)
assert idx.stat().st_size==int(size)
entries=lzma.decompress(idx.read_bytes(),memlimit=160000000)
pins=json.loads((p/'ledger/overseer/packets/W14/a1/s9-comparison-pins.json').read_bytes())['debian']
def pkg(name,filename):
 block=entries.split(b'\nPackage: '+name.encode()+b'\n',1)[1].split(b'\n\n',1)[0].decode()
 data={k:v for line in block.splitlines() if ': ' in line and not line.startswith(' ') for k,v in [line.split(': ',1)]}
 pin(filename,data['SHA256'])
 assert filename.stat().st_size==int(data['Size'])
 return {k:data.get(k) for k in ['Version','Filename','Size','SHA256','Depends','Recommends']}
ring=pkg('debian-archive-keyring',r)
lb=pkg('live-build',db/pins['binary'])
assert lb['SHA256']==pins['binary_sha256'] and lb['Version']==pins['version']
dsc=db/'live-build_20250505+deb13u1.dsc'
pin(dsc,pins['dsc_sha256'])
sig=verify(db/'debian-keyring.gpg',dsc)
assert sig['valid_signatures']==['AC24AAC7DDC420F18ECA6B91286BF7EFCD77241E'] and sig['exit']==0 and not sig['errors']
src=db/pins['source_archive'];pin(src,pins['source_archive_sha256'])
assert f' {sha(src)} {src.stat().st_size} {src.name}' in dsc.read_text().split('Checksums-Sha256:\n')[1].split('Files:')[0].splitlines()
print(lb)
dump(db/'signed-build-inputs.json',dict(utc=now(),inrelease=report,archive_keyring=ring,index=ref,binary=lb,source_signature=sig,source_archive_sha256=sha(src),scope='Signed trixie release, index, live-build binary, dsc and source bytes verified offline. Developer signature verified via Ubuntu-signed historical keyring snapshot. No dependency closure, install, execution, host integration, or VM inferred.'))