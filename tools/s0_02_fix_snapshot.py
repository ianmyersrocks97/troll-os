"""Capture pre-fix bytes for exact review diffs and preservation checks; no Git writes."""
import datetime,hashlib,json,pathlib

ROOT=pathlib.Path(__file__).resolve().parents[1]
OUT=ROOT/'evidence/s0-02-fix'
OWNED=['AGENTS.md','docs/ACQUISITIONS.md','workorders/S0-02.md','tools/admit_model.py','tools/check_admission.py','tools/audit_lock.py','tools/prepare_pins.py','tools/finalize_s0_02.py']
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()

def main():
    OUT.mkdir(exist_ok=True)
    snapshot=OUT/'before';snapshot.mkdir(exist_ok=True)
    records=[]
    for name in OWNED:
        source=ROOT/name;target=snapshot/name;target.parent.mkdir(parents=True,exist_ok=True)
        with target.open('xb') as f:f.write(source.read_bytes())
        records.append({'path':name,'sha256':sha(source)})
    historical=[ROOT/'pins.yaml',ROOT/'requirements.lock',ROOT/'receipts/HX-S0-02.builder.json',ROOT/'receipts/HX-S0-02.verifier.json']
    historical+=list((ROOT/'evidence/s0-02').rglob('*'))+list((ROOT/'evidence/s0-02-verifier').rglob('*'))
    preserved=[{'path':p.relative_to(ROOT).as_posix(),'sha256':sha(p)} for p in historical if p.is_file()]
    (OUT/'before.json').write_text(json.dumps({'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'owned_before':records,'preserved':preserved},indent=2),encoding='utf-8')
    print(json.dumps({'snapshot':str(snapshot),'preserved_count':len(preserved),'owned_count':len(records)}))

if __name__=='__main__':main()
