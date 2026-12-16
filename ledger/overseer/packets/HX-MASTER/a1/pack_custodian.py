"""Minimal evaluator handoff. No private inputs, model data, auth directories or user content."""
from pathlib import Path
import sys,json,datetime,os,hashlib,zipfile,subprocess,tempfile
P=Path(__file__).resolve().parent
R=P.parents[4]
L=P.parents[2]
def guard():
    assert Path.cwd()==R==Path('D:/hive-work/hx-resume-20261213/integration')
    assert not any(os.path.lexists(d/'STOP') for d in [R,L,P])
def sha(raw):return hashlib.sha256(raw).hexdigest()
guard()
manifest=L/'packets/W25/a1/s9-shadow-plan.json'
assert sha(manifest.read_bytes())=='a22e4f6b1180e4c24331731a918bb3e7b1d5feee2d81c3a5ea10d9dfc26ef838'
spec=json.loads(manifest.read_bytes())
sources=[R/f for f in spec['files']]+[manifest,P/'custodian.py',P/'custodian.md',L/'packets/W28/a1/evaluation-freeze.json',R/'catalog/HIVE_catalog_620_flagged_v2.csv',R/'scaffold/durable/extraction_shadow.py']
for group in spec['integrations']:
    folder=L/'packets'/group/('a2' if group=='W03-COMPOSITE' else 'a1')
    sources.extend([folder/'integration.json',folder/'review.md'])
entries={}
for f in sources:
    guard()
    assert f.resolve()==f and f.is_relative_to(R) and f.is_file() and f.stat().st_size<=2<<20
    entries[f.relative_to(R).as_posix()]=f.read_bytes()
assert len(entries)==len(sources)
entries['SHA256SUMS']=(''.join(f'{sha(b)}  {n}\n' for n,b in sorted(entries.items()))).encode()
dest=R/'receipts/W25-custodian-s14.zip'
guard()
with zipfile.ZipFile(dest,'x') as out:
    for n,b in sorted(entries.items()):out.writestr(zipfile.ZipInfo(n,(2026,12,15,0,0,0)),b,compress_type=zipfile.ZIP_DEFLATED)
with zipfile.ZipFile(dest) as package:
    assert package.testzip() is None
    assert all(package.read(n)==b for n,b in entries.items())
    with tempfile.TemporaryDirectory(dir=R/'runtime',prefix='s14-kit-') as temp:
        folder=Path(temp)
        assert folder.resolve()==folder and folder.parent==R/'runtime' and folder.name.startswith('s14-kit-')
        package.extractall(folder)
        guard()
        location='/mnt/d/'+folder.as_posix()[3:]
        cmd=['wsl.exe','-d','hexgenie','-u','hexgenie','--cd',location,'--exec','/usr/bin/python3','-IB',(P/'custodian.py').relative_to(R).as_posix(),'--rehearse']
        proc=subprocess.run(cmd,capture_output=True,timeout=90)
        receipt=dict(utc=datetime.datetime.now(datetime.timezone.utc).isoformat(),sha256=sha(dest.read_bytes()),bytes=dest.stat().st_size,files=len(entries),command=cmd,exit=proc.returncode,result=json.loads(proc.stdout or proc.stderr))
        print(receipt['exit'],receipt['sha256'],receipt['result']['metrics'] if not proc.returncode else receipt['result'])
    assert not folder.exists()
guard()
with (P/'custodian-package.json').open('x',encoding='utf8') as f:json.dump(receipt,f,indent=2)
assert receipt['exit']==0 and receipt['result']==json.loads((P/'custodian-test.json').read_bytes())[0]['out']
