from inventory import *
import time,http.client,base64,urllib.parse
caps=j(out/'metadata-caps.json')
assert (out/'limited-local.json').is_file()
policy=caps['per_target']
for k,repo in caps['targets'].items():
 if k not in ('cua','lfm'):continue
 doc=j(out/(k+'-more.json'))
 t=time.monotonic()
 t-=doc['elapsed_seconds']
 def get(url):
  check()
  u=urllib.parse.urlsplit(url)
  assert u.scheme=='https' and u.netloc in caps['allowed_hosts'] and len(doc['calls'])<policy['max_calls']
  rem=policy['max_metadata_wall_seconds']-(time.monotonic()-t)
  assert rem>1
  c=http.client.HTTPSConnection(u.netloc,timeout=min(rem,6))
  log={'url':url,'utc':utc()};doc['calls'].append(log)
  try:
   check()
   c.request('GET',url.split(u.netloc)[1],headers={'User-Agent':'MetadataReview/1.0','Accept-Encoding':'identity'})
   r=c.getresponse();log['code']=r.status
   if r.getheader('X-RateLimit-Remaining'):log['quota']=r.getheader('X-RateLimit-Remaining')
   if r.status==404:return
   if r.status!=200:raise ValueError('HTTP '+str(r.status))
   budget=policy['max_metadata_bytes']-doc['bytes'];assert budget>0
   if r.getheader('Content-Length'):assert int(r.getheader('Content-Length'))<=budget
   b=bytearray()
   while len(b)<budget:
    check()
    assert time.monotonic()-t<policy['max_metadata_wall_seconds']
    p=r.read(min(65536,budget-len(b)))
    if not p:break
    b.extend(p);doc['bytes']+=len(p)
   assert len(b)<budget
   log.update(bytes=len(b),sha256=sha(b))
   return bytes(b)
  finally:c.close()
 def license_entry(name,b,oid,spdx=None):
  if oid:assert hashlib.sha1(b'blob '+str(len(b)).encode()+b'\0'+b).hexdigest()==oid
  markers=[x for x,y in [('MIT',b'permission is hereby granted, free of charge'),('Apache-2.0',b'apache license'),('GPL',b'gnu general public license'),('LGPL',b'gnu lesser general public license'),('AGPL',b'gnu affero general public license'),('commercial',b'commercial'),('attribution',b'attribution')] if y in b.lower()]
  doc['terms'].append(dict(path=name,url=doc['calls'][-1]['url'],sha256=sha(b),bytes=len(b),git_blob_verified=oid,upstream_id=spdx,markers=markers))
 if k=='cua':
  for x in ['README.md','rust/Cargo.toml','python/pyproject.toml']:
   b=get('https://raw.githubusercontent.com/trycua/cua/'+doc['revision']+'/libs/cua-driver/'+x)
   if b:print(x,[line[:160] for line in b.decode().splitlines() if re.search('MIT|license|licence|telemetry',line,re.I)][:6])
 else:
  b=get(doc['terms'][0]['url']);assert sha(b)==doc['terms'][0]['sha256']
  print([line[:500] for line in b.decode().splitlines() if re.search('threshold|commercial license|output|train',line,re.I)][:8])
 doc['elapsed_seconds']=round(time.monotonic()-t,3)
 save(k+'-terms.json',doc)