"""Fetch public metadata only. No credentials, no installers, no promotion."""
from pathlib import Path
import hashlib,sys,os,json,re,time,urllib.request as u,urllib.parse as url,concurrent.futures
root=Path('D:/hive-work/hx-resume-20261213/integration')
out=root/'ledger/overseer/packets/W14-DUAL/a1'
def guard():
 assert root==Path.cwd()==root.resolve() and out.resolve()==out and sys.flags.isolated and not sys.flags.optimize
 assert not any(os.path.lexists(x/'STOP') for x in [root,root/'ledger/overseer',out])
def sha(data):return hashlib.sha256(data).hexdigest()
def save(p,b):
 guard()
 with p.open('xb') as f:f.write(b)
def get(uri,limit=2000000,headers={}):
 guard()
 assert uri.startswith('https://')
 with u.build_opener(u.ProxyHandler({})).open(u.Request(uri,headers=headers),timeout=25) as r:
  assert r.status==200 and r.url.startswith('https://')
  b=r.read(limit+1);assert 0<len(b)<=limit
  return b
def fetch(pair):
 name,uri=pair; record=dict(uri=uri)
 try:
  if name.startswith('ublue'):
   repo=uri.split('/v2/')[1].split('/manifests/')[0]
   t=json.loads(get('https://ghcr.io/token?service=ghcr.io&scope=repository:'+repo+':pull',16000))['token']
   b=get(uri,headers={'Authorization':'Bearer '+t,'Accept':'application/vnd.oci.image.manifest.v1+json, application/vnd.oci.image.index.v1+json'})
  else:b=get(uri)
  save(dest/name,b)
  record.update(sha256=sha(b),size=len(b))
  if '/manifests/' in uri:
   assert uri.endswith('sha256:'+sha(b))
   j=json.loads(b);record.update(verified_digest=True,layers=len(j.get('layers',[])),compressed_layer_bytes=sum(l['size'] for l in j.get('layers',[])),config=j.get('config'),children=j.get('manifests'))
 except Exception as e:record.update(error=type(e).__name__+' '+str(e)[:110] if not isinstance(e,u.HTTPError) else 'HTTP '+str(e.code))
 print(name,record.get('error',record.get('sha256')),flush=True)
 return name,record
if __name__=='__main__':
 guard()
 assert re.fullmatch(r'meta[0-9]+',sys.argv[1])
 dest=out/sys.argv[1];dest.mkdir()
 pairs={s+'.InRelease':'https://deb.debian.org/'+('debian-security' if s=='trixie-security' else 'debian')+'/dists/'+s+'/InRelease' for s in ['trixie','trixie-updates','trixie-security']}
 pairs.update({'ublue-base.json':'https://ghcr.io/v2/ublue-os/base-main/manifests/sha256:cbc24b71350ac4fb91d44c8e27fc7dc71c16e4bd6265b085be034193d8f2e7be','ublue-akmods.json':'https://ghcr.io/v2/ublue-os/akmods-nvidia-open/manifests/sha256:ce49b1e4fe09f9afa69bab910ab9422e9bb1df953ef40588b2ea52da03effc35','builder.json':'https://quay.io/v2/centos-bootc/bootc-image-builder/manifests/sha256:b928804ca5b4c221d420ce6c41e30874513175031a14da2226ea0f2f33ccf1e5'})
 with concurrent.futures.ThreadPoolExecutor(4) as pool:records=dict(pool.map(fetch,pairs.items()))
 save(dest/'readback.json',json.dumps(dict(utc=time.strftime('%FT%TZ',time.gmtime()),metadata=records),indent=2).encode())
