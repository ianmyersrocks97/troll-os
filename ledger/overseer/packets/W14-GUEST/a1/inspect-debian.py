from pathlib import Path
import os,sys,hashlib,tarfile,re,json,io,datetime,collections
p=Path('/mnt/d/hive-work/hx-resume-20261213/integration')
d=p/'ledger/overseer/packets/W14-GUEST/a1/debian'
def guard():
 assert p==Path.cwd().resolve() and d.resolve()==d and os.geteuid()==os.getuid()==1000 and sys.flags.isolated and not sys.flags.optimize
 assert not any(os.path.lexists(f/'STOP') for f in (p,p/'ledger/overseer',d.parent))
guard()
def sha(b):return hashlib.sha256(b).hexdigest()
raw=(d/'offline-plans.json').read_bytes()
assert sha(raw)=='f212a312dd38d5b6d0c2e4910940100e7239fa236148fe7fad99b5fa42b07e49'
z=json.loads(raw)
def locate(n,x):
 if n in ('live-build','cpio','debootstrap'):return d/Path(x['Filename']).name
 return d/'trixie-ring.deb' if n=='debian-archive-keyring' else d/'objects'/x['SHA256']
def members(a):
 assert a.read(8)==b'!<arch>\n'
 while h:=a.read(60):
  assert len(h)==60 and h[-2:]==b'\x60\n'
  size=int(h[48:58])
  pos=a.tell()
  yield h[:16].strip(),size
  a.seek(pos+size+size%2)
files={}
hits={}
mentions={}
signals={'python3':r'usr/bin/python3$','sqlite_extension':r'usr/lib/python3\.[0-9]+/lib-dynload/_sqlite3[^/]*\.so$','boot_kernel':r'boot/vmlinuz-[0-9].+','live_boot_hook':r'usr/share/initramfs-tools/hooks/live$','cloud_init':r'usr/bin/cloud-init$','live_build':r'usr/bin/lb$','sshd':r'usr/sbin/sshd$','squashfs':r'usr/bin/mksquashfs$'}
missing=[]
short={}
for n,x in z['packages'].items():
 guard()
 f=locate(n,x)
 assert f.resolve()==f and f.stat().st_nlink==1 and f.stat().st_size==int(x['Size'])
 with f.open('rb') as a:
  assert hashlib.file_digest(a,'sha256').hexdigest()==x['SHA256']
  a.seek(0)
  entries=[]
  for section,size in members(a):
   entries.append(section)
   if section==b'debian-binary':
    assert size==4 and a.read(4)==b'2.0\n'
    continue
   assert section in [b'control.tar.xz',b'data.tar.xz',b'control.tar.gz',b'data.tar.gz']
   if section.startswith(b'control'):
    assert size<5000000
    with tarfile.open(fileobj=io.BytesIO(a.read(size)),mode='r:*') as tar:
     c=[m for m in tar if m.name in ['./control','control']]
     assert len(c)==1 and c[0].isreg() and c[0].size<1000000
     content=tar.extractfile(c[0]).read()
     for label,expected in [('Package',n),('Version',x['Version']),('Architecture',x['Architecture'])]:
      assert re.findall(rb'^'+label.encode()+rb': (.+)$',content,re.M)==[expected.encode()]
    continue
   count=total=0
   with tarfile.open(fileobj=a,mode='r|*') as tar:
    for m in tar:
     path=m.name.removeprefix('./')
     assert not path.startswith('/') and '..' not in Path(path).parts
     count+=1
     total+=m.size
     assert count<120000 and total<1073741824
     for k,pattern in signals.items():
      if re.fullmatch(pattern,path):hits.setdefault(k,[]).append([n,path])
     if path=='usr/share/doc/'+n+'/copyright':
      if m.isreg() and m.size<=16000000:
       blob=tar.extractfile(m).read()
       assert len(blob)==m.size
       files[n]=sha(blob)
       terms=re.findall(rb'(?i)\bAGPL\b|\bAffero\b',blob)
       if terms:mentions[n]=len(terms)
      else:short[n]='linked or oversized notice'
    if n not in files and n not in short:missing.append(n)
  assert len(entries)==3 and entries[1].startswith(b'control') and entries[2].startswith(b'data')
print('Checked',len(z['packages']),'regular package-specific notices',len(files),'other',len(short),'not found at exact path',len(missing),'hits',mentions)
print('Files',hits)
arms={k:{signal:sorted({n for n,_ in paths if n in arm['packages']}) for signal,paths in hits.items()} for k,arm in z['plans'].items()}
guard()
out=dict(utc=datetime.datetime.now(datetime.timezone.utc).isoformat(),scope='Read-only metadata check on signed-index candidates. No scripts, extraction to disk, admission or installation. License token searches on exact regular per-package notice paths only. Mentions require review. A missing token does not establish absence or rights.',plan=sha(raw),verified_controls=len(z['packages']),paths=hits,arms=arms,copyright_sha256=files,other_notice=short,exact_notice_missing=missing,notice_token_matches=mentions)
with (d/'package-inspection.json').open('x') as f:json.dump(out,f,indent=2,sort_keys=True);f.write('\n')