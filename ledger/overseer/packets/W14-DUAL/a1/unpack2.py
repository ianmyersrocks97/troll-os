"""Safe readback of immutable W14 builder media. Never executes any package content."""
import hashlib,tarfile,io,json,os,sys,base64,re
from pathlib import Path,PurePosixPath
def digest(b):return hashlib.sha256(b).hexdigest()
def parts(b):
 a=io.BytesIO(b);assert a.read(8)==b'!<arch>\n'
 while h:=a.read(60):
  assert h[-2:]==b'\x60\n'
  n=int(h[48:58]);assert 0<n<=len(b)
  buf=a.read(n);assert len(buf)==n
  yield h[:16].strip().decode(),buf
  if n%2:a.read(1)
def unpack(media,receive,guard):
 assert digest(media)=='3fffe2261211d266888b284397f5012fc0453474a56504892325747860a92451'
 def verify(b,h):
  if digest(b)!=h:raise ValueError('hash')
 with tarfile.open(fileobj=io.BytesIO(media),mode='r:') as t:
  members=t.getmembers()
  assert len(members)==145 and all(m.isfile() and m.size<30000000 for m in members)
  manifest=t.extractfile(members[0]).read()
  verify(manifest,'08c0b66afaa539e0fc72cc9717a13117f700707eaee371b70b1c6538d72e7c59')
  j=json.loads(manifest)
  names=j['plans']['livebuilder']['packages']
  assert [a.name for a in members]==['locks2.json']+[n+'.deb' for n in names]
  for m,n in zip(members[1:],names):
   b=t.extractfile(m).read()
   x=j['packages'][n]
   assert len(b)==int(x['Size'])
   verify(b,x['SHA256'])
  try:verify(bytes([b[0]^1])+b[1:],x['SHA256'])
  except ValueError:pass
  else:raise ValueError('negative control')
  rows={};links={};controls={};total=0
  for m,n in zip(members[1:],names):
   guard()
   for section,buf in parts(t.extractfile(m).read()):
    if section=='debian-binary':assert buf==b'2.0\n';continue
    assert section.startswith(('data.tar.','control.tar.'))
    with tarfile.open(fileobj=io.BytesIO(buf),mode='r|*') as a:
     for item in a:
      path=item.name.removeprefix('./')
      assert not path.startswith('/') and '..' not in PurePosixPath(path).parts and '\\' not in path
      if section.startswith('control'):
       if path=='control' and item.isreg():controls[n]=a.extractfile(item).read()
       continue
      if item.isdir():continue
      if item.issym() or item.islnk():
       links[path]=[item.type.decode(),item.linkname];continue
      assert item.isreg() and item.size<120000000
      total+=item.size;assert total<600000000
      data=a.extractfile(item).read()
      assert path not in rows or rows[path]==digest(data),path
      if path not in rows:receive(path,data,item.mode)
      rows[path]=digest(data)
  assert len(controls)==144 and 'usr/bin/lb' in rows
  return dict(verified=len(names),tamper_rejected=True,regular=len(rows),bytes=total,links=len(links),inventory=digest(json.dumps([rows,links],sort_keys=True,separators=(',',':')).encode()),lb=rows['usr/bin/lb']),controls,links,rows
def guest():
 assert os.getuid()==0 and os.listdir('/sys/class/net')==['lo'] and Path('/sys/block/vdc/ro').read_text().strip()=='1'
 with open('/dev/vdc','rb') as source:media=source.read(62238720)
 readfd,writefd=os.pipe()
 pid=os.fork()
 if pid:
  os.close(writefd)
  payload=os.read(readfd,2500)
  assert os.waitpid(pid,0)==(pid,0) and len(payload) in range(100,2450)
  with open('/dev/ttyS0','wb',buffering=0) as out:out.write(bytes([10])+b'HX_DEB:'+base64.b64encode(payload)+bytes([10]))
  return
 os.close(readfd)
 os.setgroups([]);os.setgid(65534);os.setuid(65534)
 assert os.getuid()==os.getgid()==65534
 root=Path('/var/tmp/w14-debian-readback')
 root.mkdir(mode=0o700)
 def write(name,b,mode):
  dest=root/name
  dest.parent.mkdir(parents=True,exist_ok=True)
  with dest.open('xb') as f:f.write(b)
  dest.chmod(0o400)
  assert digest(dest.read_bytes())==digest(b)
 result=unpack(media,write,lambda:None)[0]
 result.update(challenge='@CHALLENGE@',boot_id=Path('/proc/sys/kernel/random/boot_id').read_text().strip(),uid=os.getuid(),readonly=True)
 os.write(writefd,json.dumps(result).encode())
 os._exit(0)
