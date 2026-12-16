from inventory import *
import time,http.client,base64,urllib.parse
caps=j(out/'metadata-caps.json')
assert (out/'limited-local.json').is_file()
policy=caps['per_target']
for k,repo in caps['targets'].items():
 if (out/(k+'.json')).exists():continue
 t=time.monotonic()
 doc=dict(id=k,repo=repo,utc=utc(),calls=[],bytes=0,terms=[],revision=None,release_utc=None,status='METADATA_ONLY',signature='unverified')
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
 def read():
  if k=='lfm':
   data=json.loads(get('https://huggingface.co/api/models/'+repo+'?blobs=true'))
   pin=data['sha'];assert re.fullmatch('[0-9a-f]{40}',pin)
   doc.update(revision=pin,gated=data.get('gated'),updated=data.get('lastModified'),card_terms=data.get('cardData',{}).get('license'))
   if data.get('gated') is not False:raise ValueError('gated or unknown')
   for x in data['siblings']:
    if x['rfilename'] in ('LICENSE','LICENSE.md','LICENSE.txt'):
     license_entry(x['rfilename'],get('https://huggingface.co/'+repo+'/raw/'+pin+'/'+x['rfilename']),x.get('blobId'))
   return
  api='https://api.github.com/repos/'+repo
  if k=='B01':
   release=get(api+'/releases/latest')
   if release:
    item=json.loads(release);doc.update(version=item['tag_name'],release_utc=item['published_at'])
    assert re.fullmatch('[A-Za-z0-9_.-]{1,64}',item['tag_name'])
  src=get(api+'/commits?per_page=1'+('&sha='+doc['version'] if 'version' in doc else ''))
  if not src:raise ValueError('identity unresolved')
  item=json.loads(src)[0];pin=item['sha'];assert re.fullmatch('[0-9a-f]{40}',pin)
  doc.update(revision=pin,commit_utc=item['commit']['committer']['date'],host_signature_claim=item['commit'].get('verification',{}).get('verified'),tree=item['commit']['tree']['sha'],upstream=item['html_url'])
  raw='https://raw.githubusercontent.com/'+repo+'/'+pin+'/'
  v=get(api+'/license?ref='+pin)
  if v:
   z=json.loads(v);license_entry(z['path'],base64.b64decode(z['content']),z['sha'],z['license']['spdx_id'])
  if k in ['cua','B01','B02','B03','B04','B32','B33'] or not v:
   tree=json.loads(get(api+'/git/trees/'+pin))
   assert tree['sha']==doc['tree']
   doc['top_names']=[x['path'] for x in tree['tree']][:80]
   for x in tree['tree']:
    if x['type']!='blob' or x.get('size',0)>180000:continue
    file=x['path']
    if file.lower() in ['license','license.md','license.txt','copying','copying.lesser','notice','notice.md','license.lgpl','license.mit'] and not any(e['path']==file for e in doc['terms']):
     license_entry(file,get(raw+file),x['sha'])
    if file in ('package.json','pyproject.toml','Cargo.toml','SKILL.md','README.md'):
     b=get(raw+file)
     if b is None:continue
     assert hashlib.sha1(b'blob '+str(len(b)).encode()+b'\0'+b).hexdigest()==x['sha']
     words=['telemetry','cactus-needle','needle 3','needle-3','@ag-ui','zvec-grep','zg','book-to-skill','slideshow','ocr','template','cua-driver','api','pip install','npm install','postinstall']
     doc.setdefault('manifest_markers',{})[file]=dict(blob=x['sha'],keywords=[w for w in words if w in b.decode(errors='replace').lower()])
     if file=='package.json':
      pkg=json.loads(b);doc['package']={name:pkg.get(name) for name in ('name','version','license','packageManager')}
 try:read()
 except Exception as e:
  doc['error']=type(e).__name__+(' '+str(e) if type(e)==ValueError else '')
 doc['elapsed_seconds']=round(time.monotonic()-t,3)
 save(k+'.json',doc)
 print(k,doc['revision'],doc.get('error'),[x['upstream_id'] for x in doc['terms']],flush=True)
 if doc['calls'] and doc['calls'][-1].get('code') in (429,403):break