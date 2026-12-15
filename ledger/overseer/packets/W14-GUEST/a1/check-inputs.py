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
import tarfile,io,urllib.parse,collections
def signature(key,path,fp):
 raw=run(['/usr/bin/gpgv','--status-fd','1','--keyring',key,path]).decode().splitlines()
 assert len([s for s in raw if s.startswith('[GNUPG:] VALIDSIG '+fp+' ')])==1
 return dict(file=path.name,sha256=sha(path),signer=fp)
proof={'started':now()}
source=old/'os-image/pins/os-pins.yaml';pin(source,'de609e85ee71eaa0e266cf7f70535fa15d08d3c9862aa66d3c061bff89fdfecd')
qprobe=old/'evidence/s0-09-builder/user-qemu-probe.json';pin(qprobe,'a760fc4e49f7ba1ab061809d1d1441e33f2beb582ee7070a2feaa9fab5cb6723')
pins=json.loads(source.read_bytes())
proof['qemu_pin']=sha(qprobe)
proof['provision_pin']=sha(source)
proof['fedora']=signature(vd/'fedora.gpg',vd/'CHECKSUM','36F612DCF27F7D1A48A835E4DBFCF71C6D9F90A6')
assert f'SHA256 ({base.name}) = {basepin}' in (vd/'CHECKSUM').read_text().splitlines()
assert basepin==pins['guest_base']['sha256'] and base.stat().st_size==pins['guest_base']['size_bytes']==583729152
pin(base,basepin)
proof['backing']=dict(bytes=base.stat().st_size,sha256=basepin)
need={urllib.parse.unquote(r['file']):r['sha256'] for r in json.loads(qprobe.read_bytes())['debs']+[pins['user_qemu']['extra_deb']]}
debs={urllib.parse.unquote(d.name):d for d in (qa/'cache/archives').glob('*.deb')}
assert need.keys()==debs.keys() and len(need)==28
for k,f in debs.items():pin(f,need[k])
wanted=set(need.values());signed=set()
proof['ubuntu']=[]
lists=qa/'state/lists'
for path in sorted(lists.glob('*InRelease')):
 guard()
 a=signature('/usr/share/keyrings/ubuntu-archive-keyring.gpg',path,'F6ECB3762474EDA9D21B7022871920D1991BC93C')
 lines=path.read_text().splitlines()
 start=lines.index('SHA256:')+1
 a['indexes']={}
 for line in lines[start:]:
  if not line.startswith(' '):break
  ref,size,rel=line.split()
  if rel not in ('main/binary-amd64/Packages','universe/binary-amd64/Packages','restricted/binary-amd64/Packages','multiverse/binary-amd64/Packages'):continue
  local=lists/(path.name.removesuffix('InRelease')+rel.replace('/','_'))
  if not local.exists():continue
  pin(local,ref)
  assert local.stat().st_size==int(size)
  body=local.read_bytes()
  matches={h for h in wanted if b'\nSHA256: '+h.encode()+b'\n' in body}
  signed.update(matches);a['indexes'][rel]={'sha256':ref,'count':len(matches)}
 proof['ubuntu'].append(a)
print('Signed debs',len(signed),'missing',[k for k,v in need.items() if v not in signed],flush=True)
assert signed==wanted
# Read package archives as data. No maintainer script is invoked.
payload={};links={};copyrights=[];members=0
for key,deb in sorted(debs.items()):
 guard()
 raw=run(['/usr/bin/dpkg-deb','--fsys-tarfile',deb],timeout=60)
 with tarfile.open(mode='r:',fileobj=io.BytesIO(raw)) as t:
  for m in t:
   nm=m.name.removeprefix('./')
   if not nm or nm=='.' or m.isdir():continue
   assert not Path(nm).is_absolute() and '..' not in Path(nm).parts
   if m.issym():links[nm]=m.linkname
   elif m.isfile() or m.islnk():
    with t.extractfile(m) as src:payload[nm]=hashlib.file_digest(src,'sha256').hexdigest()
    if nm.endswith('/copyright'):copyrights.append(nm)
   else:raise RuntimeError(nm)
   members+=1
print('Regular files',len(payload),'links',len(links),'notices',len(copyrights),flush=True)
drift=[nm for nm,digest in payload.items() if not (qr/nm).is_file() or (qr/nm).is_symlink() or sha(qr/nm)!=digest]
badlinks=[nm for nm,dest in links.items() if not (qr/nm).is_symlink() or os.readlink(qr/nm)!=dest]
extra=[str(x.relative_to(qr)) for x in qr.rglob('*') if (x.is_symlink() or x.is_file()) and str(x.relative_to(qr)) not in payload and str(x.relative_to(qr)) not in links]
print('changes',drift[:12],badlinks[:12],extra[:16],flush=True)
assert not drift and not badlinks and not extra
proof.update(archive_members=members,packages=need,reported_notices=copyrights,files=payload,symlinks=links)
assert os.access('/dev/kvm',os.R_OK|os.W_OK)
for binary,ref in [(q,'774bfda7b6e41beece5b3abff3568b08b268e0df126eb3b301c1d533a25f2510'),(qi,'2009372c8d815295cb54d3866cf55b045433e478fef971475b863ac3dbfb9682')]:pin(binary,ref)
proof.update(verified=now(),scope='Existing pinned archived Ubuntu dependency set and signed Fedora Cloud 44 backing only. No new installation. No release permission or legal conclusion.')
dump(work/'inputs.json',proof)
print('input verification complete',now())