"""Make a raw, read-only, hash-locked package disk. No package execution."""
import sys,os,json,hashlib,tarfile,io,re,collections
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from cache import d,obj,old_cache,check,sha,save,guard,out
guard()
known=old_cache()
lock=d/'locks2.json'
assert sha(lock.read_bytes())=='08c0b66afaa539e0fc72cc9717a13117f700707eaee371b70b1c6538d72e7c59'
conf=json.loads(lock.read_bytes())
entries=conf['plans']['pantheon']['packages']
assert len(entries)==292
files={n:conf['packages'][n] for n in entries}
dest=out/sys.argv[1];dest.mkdir()
def simple(t,name,b):
 i=tarfile.TarInfo(name);i.size=len(b);i.mode=0o444;i.mtime=0;t.addfile(i,io.BytesIO(b))
raw=dest/'packages.raw'
def pkg(x):
 h=x['SHA256'];f=known.get(h,obj/h);check(f,x);return f
with raw.open('xb') as f,tarfile.open(mode='w',fileobj=f,format=tarfile.USTAR_FORMAT) as t:
 simple(t,'locks2.json',lock.read_bytes())
 for n,x in files.items():simple(t,n+'.deb',pkg(x).read_bytes())
assert raw.stat().st_size%512==0
