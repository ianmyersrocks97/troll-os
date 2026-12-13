"""Fresh exact OSV and digest cosign check, with command provenance in new evidence."""
import datetime,hashlib,json,pathlib,re,urllib.request
from install_python_runtime import ROOT,sha,clean_environment,run_recorded

def main():
    out=ROOT/'evidence/s0-02-fix';pins=json.loads((ROOT/'pins.yaml').read_text(encoding='utf-8'));lock=(ROOT/'requirements.lock').read_text(encoding='utf-8')
    packages=re.findall(r'^([A-Za-z0-9_.-]+)==([^\s;\\]+)',lock,re.M)
    queries=[{'package':{'name':name,'ecosystem':'PyPI'},'version':version} for name,version in packages]
    controls=[{'package':{'name':'litellm','ecosystem':'PyPI'},'version':v} for v in ['1.82.7','1.82.8','1.107.0']]
    request={'queries':queries+controls};req=urllib.request.Request('https://api.osv.dev/v1/querybatch',data=json.dumps(request).encode(),headers={'Content-Type':'application/json','User-Agent':'hexGenieOS-S0-02-fix'})
    at=datetime.datetime.now(datetime.timezone.utc).isoformat()
    with urllib.request.urlopen(req,timeout=60) as response:raw=response.read()
    result=json.loads(raw);matches=[{'query':q,'vulns':r.get('vulns',[])} for q,r in zip(queries,result['results']) if r.get('vulns')]
    record={'checked_at':at,'endpoint':'https://api.osv.dev/v1/querybatch','request':request,'response':result,'active_matches':matches,
      'control_positive_hits':[bool(r.get('vulns')) for r in result['results'][len(queries):]],'scope':'Exact178PyPIversions; not container dependency equivalence or future advisory guarantee'}
    with (out/'fresh-osv.json').open('x',encoding='utf-8') as f:json.dump(record,f,indent=2)
    assert not matches and all(record['control_positive_hits'])
    exe=ROOT/'runtime/tools/cosign/3.1.6/cosign-windows-amd64.exe';assert sha(exe)==pins['tools']['cosign']['sha256']
    env=clean_environment(ROOT/'runtime/s0-02-fix-temp')
    command=[str(exe),'verify','--certificate-identity','https://github.com/BerriAI/project-releaser/.github/workflows/release.yml@refs/heads/main',
      '--certificate-oidc-issuer','https://token.actions.githubusercontent.com',pins['gateway']['image']]
    result=run_recorded('fresh-cosign-verify',command,out/'commands',env)
    assert result['pass']
    signed=json.loads(pathlib.Path(result['stdout']['path']).read_text(encoding='utf-8'))
    assert signed and all(item['critical']['image']['docker-manifest-digest']==pins['gateway']['digest'] for item in signed)
    print(json.dumps({'fresh_osv_active_hits':0,'malware_controls_positive':True,'cosign_signature_verified':True,'checked_at':at}))

if __name__=='__main__':main()
