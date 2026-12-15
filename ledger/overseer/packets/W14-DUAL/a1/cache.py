from pathlib import Path
import sys,json,hashlib,os,concurrent.futures,time
sys.path.insert(0,str(Path(__file__).resolve().parent))
from fetch import get,sha,save,out,guard
d=out/'meta1'
prev=out.parents[1]/'W14-GUEST/a1/debian'
obj=d/'objects'
def locate(n,x):
 if n in ('live-build','cpio','debootstrap'):return prev/Path(x['Filename']).name
 return prev/'trixie-ring.deb' if n=='debian-archive-keyring' else prev/'objects'/x['SHA256']
def check(f,x):
 guard()
 assert f.resolve()==f and f.is_file() and f.stat().st_nlink==1 and f.stat().st_size==int(x['Size']) and sha(f.read_bytes())==x['SHA256'],str(f)
def old_cache():
 raw=(prev/'offline-plans.json').read_bytes()
 assert sha(raw)=='f212a312dd38d5b6d0c2e4910940100e7239fa236148fe7fad99b5fa42b07e49'
 old=json.loads(raw)['packages']
 known={}
 for n,x in old.items():
  f=locate(n,x);check(f,x);known[x['SHA256']]=f
 assert len(known)==189 and sum(f.stat().st_size for f in known.values())==182757726
 return known
def one(pair):
 n,x=pair
 h=x['SHA256'];f=known.get(h,obj/h)
 try:
  if not f.exists():
   assert h not in known
   site='https://deb.debian.org/'+('debian-security/' if x['suite']=='trixie-security' else 'debian/')
   path=x['Filename'];assert path.startswith('pool/') and '..' not in path.split('/')
   b=get(site+path,int(x['Size']))
   assert sha(b)==h and len(b)==int(x['Size'])
   save(f,b)
  check(f,x);return n,'prior' if h in known else 'current'
 except Exception as e:return n,type(e).__name__+': '+str(e)[:135]
if __name__=='__main__':
 guard()
 known=old_cache();obj.mkdir(exist_ok=True)
 assert obj.resolve()==obj
 lock=d/sys.argv[1]
 assert sha(lock.read_bytes())==sys.argv[2].lower()
 records=json.loads(lock.read_bytes())['packages']
 assert sum(int(v['Size']) for v in records.values())<600000000
 with concurrent.futures.ThreadPoolExecutor(5) as pool:results=dict(pool.map(one,records.items()))
 errors={k:v for k,v in results.items() if v not in ['prior','current']}
 summary=dict(utc=time.strftime('%FT%TZ',time.gmtime()),old_verified=189,old_bytes=182757726,lock=sha(lock.read_bytes()),reused=list(results.values()).count('prior'),new_cache=list(results.values()).count('current'),total=len(results),errors=errors,verified_bytes=sum(int(x['Size']) for n,x in records.items() if n not in errors))
 print(str(summary)[:780])
 save(d/sys.argv[3],json.dumps(summary,indent=2).encode())
 assert not errors
