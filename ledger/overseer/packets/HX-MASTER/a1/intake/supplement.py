from inventory import *
import time,http.client,base64,urllib.parse
caps=j(out/'metadata-caps.json')
assert (out/'limited-local.json').is_file()
policy=caps['per_target']
save('alias-caps.json',dict(utc=utc(),scope='B03 canonical owner alias cactus-compute/cactus. Same cumulative caps as B03. P6 pilot identity resolution only. Readme corroboration and LiquidAI licence web read attempt reserved within transfer limits.',per_target=policy))
for k,repo in caps['targets'].items():
 if k not in ('B03','portal','cua','lfm'):continue
 doc=j(out/(k+('-tree.json' if k!='lfm' else '.json')))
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
 try:
  pin=doc['revision'];api='https://api.github.com/repos/'+repo
  if k=='B03':
   repo='cactus-compute/cactus';api='https://api.github.com/repos/'+repo
   item=json.loads(get(api+'/commits?per_page=1'))[0];pin=item['sha']
   assert re.fullmatch('[0-9a-f]{40}',pin)
   doc.update(alias_revision=pin,alias_repo=repo,alias_commit_utc=item['commit']['committer']['date'])
   v=get(api+'/license?ref='+pin)
   if v:
    z=json.loads(v);license_entry(z['path'],base64.b64decode(z['content']),z['sha'],z['license']['spdx_id'])
   b=get('https://raw.githubusercontent.com/'+repo+'/'+pin+'/README.md')
   doc['needle_markers']=[w for w in ['needle','needle 3','telemetry','cactus-needle','cactus-compute'] if w in b.decode().lower()]
  elif k=='lfm':
   b=get(doc['terms'][0]['url']);assert sha(b)==doc['terms'][0]['sha256']
   print('terms', [s[:430] for s in b.decode(errors='replace').splitlines() if re.search('revenue|million|territor|distill|attribution|output',s,re.I)][:10])
  else:
   path='LICENSES' if k=='portal' else 'libs'
   entries=json.loads(get(api+'/contents/'+path+'?ref='+pin))
   doc['subpaths']=[x['path'] for x in entries]
   if k=='cua':
    for ent in entries:
     if 'driver' in ent['name']:
      items=json.loads(get(api+'/contents/'+ent['path']+'?ref='+pin))
      doc['driver_files']=[x['path'] for x in items]
      for x in items:
       if x['name'].startswith('LICENSE'):
        license_entry(x['path'],get('https://raw.githubusercontent.com/'+repo+'/'+pin+'/'+x['path']),x['sha'])
   else:
    for x in entries[:5]:
     if re.fullmatch(r'LICENSES/[a-zA-Z0-9.-]+\.txt',x['path']):license_entry(x['path'],get('https://raw.githubusercontent.com/'+repo+'/'+pin+'/'+x['path']),x['sha'])
 except Exception as e:doc['error']=type(e).__name__
 doc['elapsed_seconds']=round(time.monotonic()-t,3)
 save(k+'-more.json',doc)
 print(k,doc.get('error'),doc.get('subpaths'),doc.get('driver_files'),doc.get('needle_markers'),[x['upstream_id'] for x in doc['terms']])