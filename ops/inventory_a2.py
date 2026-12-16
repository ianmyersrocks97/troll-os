"""Local, read-only inventory. No inference, auth headers, redirects or proxy."""
from pathlib import Path
import hashlib, json, http.client
admission=json.loads(Path('ledger/overseer/packets/HX-MASTER/a2/admission-a.json').read_bytes())['models']
results=[]
for port,path in [(1234,'/api/v0/models'),(4000,'/v1/models'),(0,'/')]:
    conn=http.client.HTTPConnection('127.0.0.1',port,timeout=3)
    try:
        conn.request('GET',path)
        res=conn.getresponse()
        row=dict(port=port,status=res.status)
        if res.status==200 and port==1234:
            row['catalog']=[{k:v for k,v in m.items() if k in ('id','quantization','type','max_context_length','state','arch')} for m in json.loads(res.read(1048576))['data']]
        results.append(row)
    except (OSError,ValueError) as exc:results.append(dict(port=port,error=type(exc).__name__))
    finally:conn.close()
for root in ('C:/hexGenieOS/models','D:/LMStudio/models'):
    for p in Path(root).rglob('*'):
        if p.suffix.lower() not in ('.gguf','.safetensors') or p.resolve()!=p:continue
        with p.open('rb') as f:h=hashlib.file_digest(f,'sha256').hexdigest()
        meta=next((m for m in admission.values() if m['sha256']==h),{})
        results.append(dict(file=p.name,sha256=h,bytes=p.stat().st_size,**{k:meta.get(k) for k in ('license','tokenizer_metadata_sha256','template_sha256','context','modality','quantization')}))
print(json.dumps(results,indent=2))

