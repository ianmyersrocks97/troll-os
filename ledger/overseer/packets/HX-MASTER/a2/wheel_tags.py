"""Check candidate tags and pinned cache bytes offline. No wheel import or install."""
from pathlib import Path
import sys,re
sys.path.insert(0,str(Path(__file__).resolve().parent))
from checkpoint import *
guard()
prior=P.parent/'a1/images/wheel-check.json'
lock=R/'requirements.lock'
apt=L/'packets/W14-DUAL/a1/meta1/locks2.json'
assert sha(prior)=='4b9e22d9d4fc01757fa6c67c37c274b1d9463562e195a84c6e6472100ee31d99'
assert sha(apt)=='08c0b66afaa539e0fc72cc9717a13117f700707eaee371b70b1c6538d72e7c59'
assert sha(lock)=='ee13041e3fe3907ba983ea052275b3200dfdb00166cfabc105d185b272f20ef1'
assert read(apt)['packages']['python3']['Version']=='3.13.5-1'
assert read(prior)['command'][-1]=='/home/hexgenie/s0-06/wheels'
want=set(json.loads(read(prior)['log'])['dist_infos'])
assert len(want)==11
pins={}
for line in lock.read_text(encoding='utf8').splitlines():
    match=re.match(r'^([A-Za-z0-9_.-]+)==([\w.]+)',line)
    if match:
        name=match[1].replace('-','_').lower()+'-'+match[2]
        pins[name]=set()
    elif '--hash=sha256:' in line:
        pins[name].add(line.split('sha256:')[1].split()[0].strip('\\'))
script="""
from pathlib import Path
import hashlib,json,re,os
d=Path('/home/hexgenie/s0-06/wheels')
assert os.geteuid()!=0 and d.resolve(strict=True)==d
result={}
for f in d.glob('*.whl'):
    assert re.fullmatch(r'[a-zA-Z0-9][a-zA-Z0-9_.+-]*[.]whl',f.name) and f.resolve(strict=True)==f and f.is_file()
    if (f.name.split('-',2)[0].lower()+'-'+f.name.split('-',2)[1]+'.dist-info') not in expected:continue
    assert 0<f.stat().st_size<100000000
    with f.open('rb') as s:result[f.name]=hashlib.file_digest(s,'sha256').hexdigest()
print(json.dumps(result))
"""
env={k:v for k,v in os.environ.items() if k.upper() in ('SYSTEMROOT','COMSPEC','WINDIR','PATH','SYSTEMDRIVE','PATHEXT','PROCESSOR_ARCHITECTURE','OS')}
env['WSLENV']=''
guard()
raw=subprocess.check_output(['wsl.exe','-d','hexgenie','-u','hexgenie','--exec','/usr/bin/python3','-IB','-'],
    env=env,input=('expected='+repr(sorted(want))+'\n'+script).encode(),timeout=40)
guard()
files=json.loads(raw)
assert 0<len(files)<60
seen=set()
results={}
for whl,hashval in files.items():
    stub,python,abi,plat=whl[:-4].rsplit('-',3)
    assert stub.lower().split('-')[0]+'-'+stub.split('-')[1]+'.dist-info' in want
    assert hashval in pins[stub.lower()]
    seen.add(stub.lower()+'.dist-info')
    if abi=='none' and plat=='any' and 'py3' in python.split('.'):status='universal tag only'
    elif python==abi=='cp312':status='incompatible cp312'
    else:status='other, needs separate verification'
    results[whl]=dict(sha256=hashval,target=status)
assert seen==want
report=dict(utc=datetime.datetime.now(datetime.timezone.utc).isoformat(),head=git('rev-parse','HEAD'),
    scope='Only the eleven distributions previously verified in the approved WSL cache. Hash and tag evidence. No marker resolution or candidate admission.',
    sources={x.relative_to(R).as_posix():sha(x) for x in (prior,lock,apt)},target='Debian amd64 Python 3.13.5-1',files=results,
    unresolved=sorted(k for k in want if not any(n.lower().startswith(k[:-10]+'-') and r['target']=='universal tag only' for n,r in results.items())))
print(len(results),report['unresolved'])
publish(P/'wheel-tags.json',report)
