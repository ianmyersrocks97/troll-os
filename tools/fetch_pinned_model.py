"""Create-only model acquisition; storage and immutable source pin checked before network transfer."""
import datetime,hashlib,json,pathlib,shutil,urllib.request
from prepare_pins import ROOT,OUT,get
from admit_model import budget_document,total_regular_bytes,check_no_links,require,admit

def main():
    pinfile=ROOT/'pins.yaml';pins=json.loads(pinfile.read_text(encoding='utf-8'));p=pins['models']['nanbeige']
    require(len(p['revision'])==40 and len(p['sha256'])==64,'immutable model pin required')
    budget=budget_document(ROOT/pins['storage_budget']);root=pathlib.Path(budget['hotset_root']);target=pathlib.Path(p['path'])
    require(target.parent==root,'target outside approved model cache')
    root.mkdir(parents=True,exist_ok=True);check_no_links(root)
    total=total_regular_bytes(root);free=shutil.disk_usage(root).free
    check={'checked_at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'root':str(root),'existing_bytes':total,
      'free_bytes':free,'download_bytes':p['size_bytes'],'max_total_bytes':budget['max_total_bytes'],'min_free_bytes':budget['min_free_bytes'],
      'pins_sha256':hashlib.sha256(pinfile.read_bytes()).hexdigest(),'checks':{'total':total+p['size_bytes']<=budget['max_total_bytes'],'free_after':free-p['size_bytes']>=budget['min_free_bytes']}}
    (ROOT/'evidence/s0-02/model-storage-preflight.json').write_text(json.dumps(check,indent=2),encoding='utf-8')
    require(all(check['checks'].values()),'model storage preflight failed')
    require(not target.exists(),'refuse to overwrite existing model')
    partial=target.with_suffix('.gguf.s0-02-download')
    require(not partial.exists(),'download exists; reconcile rather than overwrite')
    digest=hashlib.sha256();count=0
    with urllib.request.urlopen(p['url'],timeout=120) as response,partial.open('xb') as output:
        while chunk:=response.read(8*1024*1024):
            count+=len(chunk);require(count<=p['size_bytes'],'download exceeds pinned size')
            require(shutil.disk_usage(root).free-len(chunk)>=budget['min_free_bytes'],'free-space minimum would be crossed')
            output.write(chunk);digest.update(chunk)
    require(count==p['size_bytes'] and digest.hexdigest()==p['sha256'],'download size/SHA256 differs from pin')
    partial.rename(target)
    result=admit(target,pinfile)
    (ROOT/'evidence/s0-02/nanbeige-admission.json').write_text(json.dumps(result,indent=2),encoding='utf-8')
    print('ADMIT '+json.dumps(result))

if __name__=='__main__':main()
