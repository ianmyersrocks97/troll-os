"""Pin lock identity and query OSV for every resolved exact Python dependency."""
import concurrent.futures,datetime,hashlib,json,re,urllib.request
from prepare_pins import ROOT,OUT,get

def main():
    lock=ROOT/'requirements.lock';text=lock.read_text(encoding='utf-8')
    packages=re.findall(r'^([A-Za-z0-9_.-]+)==([^\s;\\]+)',text,re.M)
    queries=[{'package':{'name':name,'ecosystem':'PyPI'},'version':version} for name,version in packages]
    request={'queries':queries};req=urllib.request.Request('https://api.osv.dev/v1/querybatch',data=json.dumps(request).encode(),headers={'Content-Type':'application/json'})
    with urllib.request.urlopen(req,timeout=60) as r:response=json.loads(r.read())
    result={'checked_at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'request':request,'response':response,
      'lock_sha256':hashlib.sha256(lock.read_bytes()).hexdigest()}
    (ROOT/'evidence/s0-02/lock-osv.json').write_text(json.dumps(result,indent=2),encoding='utf-8')
    findings=[{'package':q['package']['name'],'version':q['version'],'vulns':r.get('vulns',[])} for q,r in zip(queries,response['results']) if r.get('vulns')]
    pins=json.loads((ROOT/'pins.yaml').read_text(encoding='utf-8'))
    pins['python_lock']={'path':'requirements.lock','sha256':result['lock_sha256'],'package_count':len(packages),
      'verification':'uv pip compile --generate-hashes; install --require-hashes --no-build; exact resolved OSV batch query',
      'advisories':findings,'evidence':'evidence/s0-02/lock-osv.json'}
    for name,version in packages:
        if name.lower() not in [x.lower() for x in pins['tools']]:
            pins['tools'][name]={'version':version,'source_url':f'https://pypi.org/project/{name}/{version}/',
              'sha256_manifest':'requirements.lock','sha256_manifest_digest':result['lock_sha256'],
              'verification':'Exact version and all admissible distribution SHA-256s in hash-pinned lock',
              'license':'see installed dist-info METADATA and generated Python SBOM','status':'PINNED_LOCK_DEPENDENCY'}
    (ROOT/'pins.yaml').write_text(json.dumps(pins,indent=2)+'\n',encoding='utf-8')
    print(json.dumps({'package_count':len(packages),'lock_sha256':result['lock_sha256'],'advisories':findings},indent=2))

if __name__=='__main__':main()
