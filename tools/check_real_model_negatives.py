"""Exercise the downloaded real GGUF and copy tamper; no inference or model load."""
import json,pathlib,shutil,subprocess,sys,tempfile
from prepare_pins import ROOT

def main():
    pins=ROOT/'pins.yaml';d=json.loads(pins.read_text(encoding='utf-8'));source=pathlib.Path(d['models']['nanbeige']['path'])
    results=[]
    def case(name,file,pinfile,expected):
        r=subprocess.run([sys.executable,str(ROOT/'tools/admit_model.py'),str(file),'--pin',str(pinfile),'--model','nanbeige'],capture_output=True,text=True)
        item={'case':name,'expected':expected,'exit_code':r.returncode,'stdout':r.stdout.strip(),'stderr':r.stderr.strip(),
          'pass':r.returncode==expected and r.stdout.startswith('ADMIT' if expected==0 else 'REJECT')}
        results.append(item);print(json.dumps(item),flush=True)
    case('untouched real upstream GGUF',source,pins,0)
    with tempfile.TemporaryDirectory(prefix='real-model-negatives-',dir=ROOT/'runtime') as tmp:
        root=pathlib.Path(tmp);copy=root/source.name;shutil.copyfile(source,copy)
        with copy.open('r+b') as f:f.seek(4096);old=f.read(1);f.seek(4096);f.write(bytes([old[0]^1]))
        case('copy with byte4096 flipped',copy,pins,1)
        pickle=root/'fixture.pt';pickle.write_bytes(b'fixture, not a real pickle')
        case('pickle extension rejected',pickle,pins,1)
        modified=json.loads(pins.read_text(encoding='utf-8'));modified['storage_budget']=str(ROOT/'docs/STORAGE_BUDGET.md')
        modified['models']['nanbeige'].pop('license');nolic=root/'no-license.yaml';nolic.write_text(json.dumps(modified),encoding='utf-8')
        case('real GGUF without recorded license',source,nolic,1)
        modified['models']['nanbeige']['license']='apache-2.0';modified['models']['nanbeige']['max_size_bytes']=1
        over=root/'over-budget.yaml';over.write_text(json.dumps(modified),encoding='utf-8')
        case('real GGUF over recorded budget',source,over,1)
    (ROOT/'evidence/s0-02/real-model-negatives.json').write_text(json.dumps(results,indent=2),encoding='utf-8')
    return 0 if all(r['pass'] for r in results) else 1

if __name__=='__main__':sys.exit(main())
