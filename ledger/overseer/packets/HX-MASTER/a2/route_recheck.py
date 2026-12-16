"""Compare only the existing W21 allowlist. Discard target strings and capture counts only."""
from pathlib import Path
import sys, re
sys.path.insert(0,str(Path(__file__).resolve().parent))
from checkpoint import *
from dispatch import PY,BR
guard()
assert Path(sys.executable)==PY and sha(PY)==read(P.parent/'a1/integrity.json')['interpreter']
assert git('branch','--show-current')==BR
old=P.parent/'a1/w21.json'
prev=read(old)
script=L/'packets/W28/a1/route-hashes.py'
source=L/'packets/W21/a1/s9-public-links.json'
assert sha(script)==prev['script']=='8a00d9a66153713f134790fc17b60a36d416379911c9adab28147e80165ea674'
assert sha(source)==prev['result']['previous_sha256']
assert not any(os.path.lexists(d/'STOP') for d in (script.parent,source.parent))
assert prev['result']['root'].replace(chr(92),'/')=='D:/Repos/mominc-mbs.github.io'
items=read(source)
targets=items['public_targets']|items['active_game_routes']
assert len(targets)==56 and all('..' not in r and not {':',chr(92)}.intersection(r) for r in targets)
cmd=[str(PY),'-IB',str(script.relative_to(R))]
guard()
p=subprocess.run(cmd,stdin=subprocess.DEVNULL,capture_output=True,cwd=R,timeout=45)
assert p.returncode==0 and not p.stderr
raw=json.loads(p.stdout)
guard()
def table(data):
    d={v['path']:v for v in data['targets']}
    assert len(d)==len(data['targets'])==56 and d.keys()==targets.keys()
    return d
oldset=table(prev['result'])
new=table(raw)
counts=dict(found=sum(v['found'] for v in new.values()),
            size_matches=sum(bool(v.get('size_equal')) for v in new.values()),
            earlier_available=sum(t.get('sha256') is not None for t in targets.values()),
            earlier_match=sum(v.get('hash_equal') is True for v in new.values()),
            last_session_match=sum(v.get('sha256')==oldset[k]['sha256'] for k,v in new.items()))
assert raw['previous_sha256']==sha(source)
result=dict(utc=raw['utc'],head=git('rev-parse','HEAD'),script=sha(script),prior=sha(old),inputs=sha(source),
            command=cmd,exit=p.returncode,counts=counts,legacy_unknown=56-counts['earlier_available'],
            scope='Local hash comparison only. No content, routes, tokens or individual results in this record. No rendering, transfer, live URL, device or APK check.')
publish(P/'route-counts.json',result)
print(counts)
assert counts==dict(found=56,size_matches=56,earlier_available=27,earlier_match=27,last_session_match=56)
