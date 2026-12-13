"""Create pins from saved official release metadata; no installation."""
from __future__ import annotations
import base64, concurrent.futures, datetime, hashlib, json, pathlib, urllib.request
from collect_supply_chain import fetch, OUT, ROOT

def read(name): return json.loads((OUT / (name + '.json')).read_text(encoding='utf-8'))
def get(url, headers=None):
    req=urllib.request.Request(url,headers={'User-Agent':'hexGenieOS-S0-02', **(headers or {})})
    with urllib.request.urlopen(req,timeout=60) as r: return r.read(),dict(r.headers)

def main():
    now=datetime.datetime.now(datetime.timezone.utc).isoformat()
    tools={}
    specs={
      'uv':('uv-release','uv-x86_64-pc-windows-msvc.zip','Apache-2.0 OR MIT'),
      'llama-swap':('llama-swap-release','llama-swap_282_windows_amd64.zip','MIT'),
      'cosign':('cosign-release','cosign-windows-amd64.exe','Apache-2.0'),
      'syft':('syft-release','syft_1.57.2_windows_amd64.zip','Apache-2.0'),
      'grype':('grype-release','grype_0.122.1_windows_amd64.zip','Apache-2.0'),
      'otel-collector':('otel-release','otelcol-contrib_0.167.0_windows_amd64.tar.gz','Apache-2.0'),
      'toolhive':('toolhive-release','toolhive_0.79.1_windows_amd64.zip','Apache-2.0'),
    }
    for name,(source,filename,license) in specs.items():
        d=read(source); asset=next(a for a in d['assets'] if a['name']==filename)
        tools[name]={'version':d['tag_name'].lstrip('v'),'source_url':d['html_url'],'url':asset['browser_download_url'],
          'sha256':asset['digest'].removeprefix('sha256:'),'license':license,'checked_at':now,
          'verification':'GitHub official release asset digest; downloaded bytes must match before execution',
          'evidence':f'evidence/s0-02/upstream/{source}.json','status':'PINNED_NOT_INSTALLED'}
    # llama.cpp releases contain platform labels that have changed; select CUDA 12 x64 explicitly.
    d=read('llama-cpp-release')
    candidates=[a for a in d['assets'] if 'win' in a['name'].lower() and 'cuda' in a['name'].lower()]
    (OUT/'llama-cpp-cuda-candidates.json').write_text(json.dumps(candidates,indent=2),encoding='utf-8')
    for a in candidates: print('CUDA candidate',a['name'],a.get('digest'))
    for package,source in [('litellm','litellm-pypi'),('inspect-ai','inspect-ai-pypi'),('dbos','dbos-pypi'),('PyYAML','pyyaml-pypi')]:
        d=read(source); version=d['info']['version']; assets=d['releases'][version]
        tools[package]={'version':version,'source_url':f'https://pypi.org/project/{package}/{version}/',
          'artifacts':[{'filename':a['filename'],'url':a['url'],'sha256':a['digests']['sha256']} for a in assets],
          'license':d['info'].get('license_expression') or d['info'].get('license') or 'MIT (upstream LICENSE; verify wheel)',
          'checked_at':now,'verification':'Official PyPI JSON SHA-256; transitive requirements.lock uses --require-hashes --no-build',
          'evidence':f'evidence/s0-02/upstream/{source}.json','status':'PINNED_NOT_INSTALLED'}
    d=read('srt-npm')
    tools['srt']={'version':d['version'],'source_url':d.get('repository'),'url':d['dist']['tarball'],
      'integrity':d['dist']['integrity'],'license':d['license'],'checked_at':now,
      'verification':'npm SHA-512 SRI; SHA-256 recorded on download before install','status':'PINNED_NOT_INSTALLED'}
    model=read('nanbeige-hf'); a=next(x for x in model['siblings'] if x['rfilename']=='Nanbeige4.3-3B-Q4_K_M.gguf')
    models={'nanbeige':{'path':'C:/hexGenieOS/models/'+a['rfilename'],'filename':a['rfilename'],
      'source':'huggingface','repository':'Nanbeige/Nanbeige4.3-3B-GGUF','revision':model['sha'],
      'url':f"https://huggingface.co/Nanbeige/Nanbeige4.3-3B-GGUF/resolve/{model['sha']}/{a['rfilename']}",
      'sha256':a['lfs']['sha256'],'size_bytes':a['size'],'license':model['cardData']['license'],
      'checked_at':now,'status':'PINNED_NOT_DOWNLOADED','evidence':'evidence/s0-02/upstream/nanbeige-hf.json'}}
    pins={'schema_version':1,'work_id':'HX-S0-02','checked_at':now,'disposition':'ADOPT: upstream tools; NEW: standard-library model admission because no listed upstream tool enforces this project pin and storage contract',
      'tools':tools,'models':models,'storage_budget':'docs/STORAGE_BUDGET.md','gateway':{'status':'PENDING_OCI_PIN_AND_SCAN'}}
    (ROOT/'pins.yaml').write_text(json.dumps(pins,indent=2)+'\n',encoding='utf-8')
    queries=[]
    for name,pin in tools.items():
        if name in ['litellm','inspect-ai','dbos','PyYAML']:q={'package':{'name':name,'ecosystem':'PyPI'},'version':pin['version']}
        elif name=='srt':q={'package':{'name':'@anthropic-ai/sandbox-runtime','ecosystem':'npm'},'version':pin['version']}
        else:
            modules={'uv':('crates.io','uv'),'llama-swap':('Go','github.com/mostlygeek/llama-swap'),'cosign':('Go','github.com/sigstore/cosign/v3'),
              'syft':('Go','github.com/anchore/syft'),'grype':('Go','github.com/anchore/grype'),'otel-collector':('Go','github.com/open-telemetry/opentelemetry-collector-releases'),'toolhive':('Go','github.com/stacklok/toolhive')}
            ecosystem,module=modules[name];q={'package':{'name':module,'ecosystem':ecosystem},'version':('v' if ecosystem=='Go' else '')+pin['version']}
        queries.append((name,q))
    def osv(item):
        name,q=item; url='https://api.osv.dev/v1/query'
        try:
            req=urllib.request.Request(url,data=json.dumps(q).encode(),headers={'Content-Type':'application/json','User-Agent':'hexGenieOS-S0-02'})
            with urllib.request.urlopen(req,timeout=60) as r:data=r.read()
            (OUT/(name+'-osv.json')).write_bytes(data)
            return {'name':name,'request':q,'response':json.loads(data),'checked_at':now,
              'coverage_note':'Exact package query does not cover all binary/container dependencies; image SBOM scan separately required.'}
        except Exception as e:return {'name':name,'request':q,'error':str(e)}
    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool: results=list(pool.map(osv,queries))
    (OUT/'advisories.json').write_text(json.dumps(results,indent=2),encoding='utf-8')
    for r in results: print(r['name'],[v['id'] for v in r.get('response',{}).get('vulns',[])],r.get('error'))
    for r in results:
        tools[r['name']]['advisories']={'source':'https://api.osv.dev/v1/query','query':r['request'],'ids':[v['id'] for v in r.get('response',{}).get('vulns',[])],
          'status':'ERROR' if 'error' in r else 'NO_MATCH' if not r['response'].get('vulns') else 'REVIEW_REQUIRED','evidence':'evidence/s0-02/upstream/advisories.json'}
    (ROOT/'pins.yaml').write_text(json.dumps(pins,indent=2)+'\n',encoding='utf-8')

if __name__=='__main__':main()
