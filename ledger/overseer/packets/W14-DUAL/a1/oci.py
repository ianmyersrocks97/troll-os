"""Check the locked manifest graph and model bytes. Public pulls only. No credentials persisted."""
import sys,json,hashlib,re,os,concurrent.futures,urllib.parse
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from fetch import guard,out,save,sha,get
guard()
base=Path('D:/Plans/hexGenieOS')
pinfile=base/'os-image/pins/os-pins.yaml'
pins=json.loads(pinfile.read_bytes());master=json.loads(Path('pins.yaml').read_bytes())
refs=dict(base=pins['base'],akmods=pins['nvidia_akmods'],bib=pins['bootc_image_builder'],cpu=pins['gateway_quadlet_images']['llama_swap_cpu'],gateway=pins['gateway_quadlet_images']['litellm'])
dest=out/sys.argv[1];dest.mkdir()
def inspect(pair):
 key,meta=pair;uri=meta['image']
 host,repo,h=re.fullmatch(r'(ghcr.io|quay.io)/([a-z0-9/-]+)@sha256:([0-9a-f]{64})',uri).groups()
 r=dict(ref=uri)
 try:
  headers={'Accept':'application/vnd.oci.image.manifest.v1+json, application/vnd.oci.image.index.v1+json, application/vnd.docker.distribution.manifest.list.v2+json, application/vnd.docker.distribution.manifest.v2+json'}
  if host=='ghcr.io':
   token=json.loads(get('https://ghcr.io/token?service=ghcr.io&scope=repository:'+repo+':pull',16000))['token']
   headers['Authorization']='Bearer '+token
  def load(name,h,kind='manifests'):
   assert re.fullmatch('[a-f0-9]{64}',h)
   b=get('https://'+host+'/v2/'+repo+'/'+kind+'/sha256:'+h,3500000,headers)
   assert sha(b)==h
   save(dest/(key+'-'+name+'.json'),b)
   r[name]=h
   return json.loads(b)
  m=load('manifest',h)
  if 'manifests' in m:
   sub,=[l for l in m['manifests'] if l['platform']['os']=='linux' and l['platform']['architecture']=='amd64']
   if 'amd64_manifest' in meta:assert sub['digest']==meta['amd64_manifest']
   m=load('amd64',sub['digest'].split(':')[1])
  r['compressed_bytes']=sum(l['size'] for l in m['layers'])
  r['layers']=len(m['layers'])
  c=load('config',m['config']['digest'].split(':')[1],'blobs')
  assert c['architecture']=='amd64' and c['os']=='linux' and len(c['rootfs']['diff_ids'])==r['layers']
  r['uncompressed_layer_ids']=c['rootfs']['diff_ids']
  r['labels']={k:v for k,v in (c['config'].get('Labels') or {}).items() if k in ('org.opencontainers.image.version','org.opencontainers.image.source','org.opencontainers.image.revision','ostree.commit','containers.bootc','org.opencontainers.image.licenses')}
 except Exception as e:r['error']=type(e).__name__+' '+str(getattr(e,'code',''))
 print(key,r.get('compressed_bytes'),r.get('error'),flush=True)
 return key,r
with concurrent.futures.ThreadPoolExecutor(3) as pool:results=dict(pool.map(inspect,refs.items()))
report=dict(scope='Public digest and config verification only, not signatures or layer scans',pins=sha(pinfile.read_bytes()),images=results,models={})
for name,x in [('smoke',pins['models']['cpu-fixture-stories15m-moe-q8']),('instruction',master['models']['nanbeige'])]:
 guard()
 f=base/'evidence/s0-09-builder/fixture'/x['filename'] if name=='smoke' else Path(x['path'])
 r=report['models'][name]={k:x[k] for k in ['revision','license','sha256','size_bytes','repository']}
 r['path']=str(f);r['installed']=f.is_file()
 if f.is_file():
  assert f.resolve()==f
  with f.open('rb') as a:
   assert a.read(4)==b'GGUF';a.seek(0);r['observed']=hashlib.file_digest(a,'sha256').hexdigest()
  assert f.stat().st_size==r['size_bytes'] and r['observed']==r['sha256']
 print(name,r['installed'])
report['min_existing_recipe_bytes']=43002783744+5368709120+12*1024**3
save(dest/'result.json',json.dumps(report,indent=2).encode())
