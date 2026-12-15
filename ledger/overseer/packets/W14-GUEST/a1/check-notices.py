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
audit=json.loads((d/'package-inspection.json').read_bytes())
assert audit['plan']==sha(raw) and audit['verified_controls']==189
extra={}
contexts={}
for n in audit['exact_notice_missing']+list(audit['notice_token_matches']):
 guard()
 x=z['packages'][n]
 f=locate(n,x)
 assert f.resolve()==f and f.stat().st_nlink==1 and f.stat().st_size==int(x['Size'])
 with f.open('rb') as a:
  assert hashlib.file_digest(a,'sha256').hexdigest()==x['SHA256']
  a.seek(0)
  for section,size in members(a):
   if not section.startswith(b'data.tar'):continue
   with tarfile.open(fileobj=a,mode='r|*') as tar:
    for m in tar:
     path=m.name.removeprefix('./')
     if not path.startswith('usr/share/doc/'):continue
     if path=='usr/share/doc/'+n and m.issym():
      print(n,'link ->',m.linkname)
      alt=m.linkname.removeprefix('./')
      if re.fullmatch(r'[a-z0-9+.-]+',alt) and alt in audit['copyright_sha256']:
       same=all(alt in a['packages'] for a in z['plans'].values() if n in a['packages'])
       if same:extra[n]=dict(target=alt,sha256=audit['copyright_sha256'][alt])
     if path.endswith('/copyright') and m.isreg() and m.size<=16000000:
      if n in audit['exact_notice_missing']:print(n,path)
      blob=tar.extractfile(m).read()
      for index,line in enumerate(blob.splitlines(),1):
       if re.search(rb'(?i)\bAGPL\b|\bAffero\b',line):
        print(n,index,line[:145])
        contexts.setdefault(n,[]).append(dict(path=path,line=index,line_hash=sha(line)))
missing=sorted(set(audit['exact_notice_missing'])-set(extra))
print('Indirectly mapped',len(extra),'missing',missing)
guard()
out=dict(utc=datetime.datetime.now(datetime.timezone.utc).isoformat(),plan=sha(raw),scope='Package document directory symlinks resolved by exact name within the same proposed package plan. No filesystem links followed. No determination of license or redistribution rights.',indirect=extra,unresolved=missing,mentions=contexts)
with (d/'notice-paths.json').open('x') as f:json.dump(out,f,indent=2,sort_keys=True);f.write('\n')