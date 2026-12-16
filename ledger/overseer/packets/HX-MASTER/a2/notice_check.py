"""Read package metadata only, record script hashes, notice links, file manifests, and source versions."""
from pathlib import Path
import sys,re,hashlib,tarfile,io,json,os,posixpath,collections
sys.path.insert(0,str(Path(__file__).resolve().parent))
from checkpoint import P,L,guard,sha as file_sha
d=L/'packets/W14-DUAL/a1/meta1'
obj=d/'objects'
def sha(raw):return hashlib.sha256(raw).hexdigest()
def save(f,b):
 guard()
 assert f.parent==m and f.resolve()==f
 with f.open('xb') as o:o.write(b)
def check(f,x):
 guard()
 assert f.resolve()==f and f.is_relative_to(d.parent) and f.is_file() and f.stat().st_nlink==1
 assert f.stat().st_size==int(x['Size']) and file_sha(f)==x['SHA256']
guard()
m=P/'notices'
m.mkdir()
lock=P/'bootstrap-security.json'
assert file_sha(lock)=='286576c7c595185f050cfb22f32743ce9d632189f671fefcf508cd7a252595ca'
config=json.loads(lock.read_bytes());known={x['SHA256']:d.parent/config['paths'][n] for n,x in config['packages'].items()}
rows={};hits={};notices={};links={};contents={}
for n,x in config['packages'].items():
 guard()
 h=x['SHA256'];path=known.get(h,obj/h);check(path,x)
 row=rows[n]=dict(content_hash=h,source=x['Source'] or n,scripts={},files=0,bytes=0)
 digest=hashlib.sha256()
 with path.open('rb') as f:
  assert f.read(8)==b'!<arch>\n'
  sections=[]
  while head:=f.read(60):
   assert len(head)==60 and head[-2:]==b'\x60\n'
   name=head[:16].strip().decode();sections.append(name)
   size=int(head[48:58]);start=f.tell()
   if name=='debian-binary':
    assert size==4 and f.read(size)==b'2.0\n'
    continue
   assert re.fullmatch(r'(control|data)\.tar\.(xz|gz)',name)
   with tarfile.open(fileobj=f,mode='r|*') as a:
    for item in a:
     entry=item.name.removeprefix('./')
     assert not entry.startswith('/') and '..' not in entry.split('/')
     if name.startswith('control'):
      if item.isfile():
       assert item.size<10000000
       b=a.extractfile(item).read()
       if entry=='control':
        fields=dict(l.split(': ',1) for l in b.decode().splitlines() if l and not l.startswith(' ') and ': ' in l)
        assert (n,x['Version'],x['Architecture'])==tuple(fields[k] for k in ['Package','Version','Architecture'])
        row['control']=sha(b)
       if entry in ('preinst','postinst','prerm','postrm','config','triggers'):row['scripts'][entry]=sha(b)
      continue
     row['files']+=1;row['bytes']+=item.size
     assert row['files']<140000 and row['bytes']<1200000000
     digest.update(json.dumps([entry,item.type.hex(),item.mode,item.uid,item.gid,item.linkname,item.size],separators=(',',':')).encode()+b'\n')
     if entry=='usr/share/doc/'+n and item.issym():
      target=posixpath.normpath(posixpath.join('usr/share/doc',item.linkname))
      assert re.fullmatch('usr/share/doc/[A-Za-z0-9.+-]+',target)
      links[n]=target.rsplit('/',1)[1]
     if entry=='usr/share/doc/'+n+'/copyright' and item.isfile():
      assert item.size<16000000
      b=a.extractfile(item).read();notices[n]=sha(b)
      lines=b.decode('utf-8','replace').splitlines()
      for i,line in enumerate(lines):
       if re.search(r'\bAGPL\b|\bAffero\b',line,re.I):
        hits.setdefault(n,[]).append(dict(line=i+1,context=lines[max(0,i-2):i+3],sha256=sha(line.encode())))
     if entry in ['usr/bin/lb','usr/sbin/debootstrap','usr/bin/python3','usr/bin/Xorg','usr/bin/xinit','usr/bin/evilwm'] or entry.startswith('boot/vmlinuz-'):
      contents[entry]=n
   f.seek(start+size+size%2)
  assert len(sections)==3 and 'control' in row
  row['path_mode_inventory']=digest.hexdigest()
for n,r in rows.items():
 target=links.get(n,n);r['notice_provider']=target;r['notice_sha256']=notices.get(target)
plans={}
for k,plan in config['plans'].items():
 names=plan['packages']
 plans[k]=dict(count=len(names),links={n:links[n] for n in names if n in links},missing=[n for n in names if not rows[n]['notice_sha256'] or rows[n]['notice_provider'] not in names],references=[n for n in names if rows[n]['notice_provider'] in hits],with_control_scripts=sum(bool(rows[n]['scripts']) for n in names))
print(len(notices),len(links),[(k,v['missing'],v['references']) for k,v in plans.items()],contents)
for filename,data in [('inventory',rows),('references',hits),('scope',dict(plans=plans,files=contents,scope='Archive inspection only. Package-owned direct notices and same-plan documentation symlinks. No scripts executed or packages installed.'))]:
 save(m/(filename+'.json'),json.dumps(data,indent=2,sort_keys=True).encode())
