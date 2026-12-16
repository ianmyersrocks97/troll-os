"""Projection for the recorded Linux CPython 3.13 markers only. Not a general resolver."""
from pathlib import Path
import sys,re
sys.path.insert(0,str(Path(__file__).resolve().parent))
from foundation_final import *
safe()
f=P/'wheel-markers.json'
assert sha(f)=='3013e9158a8ecc054b0886a9d6c0b389f55dcbf4dbcb323010b5b9ff169c2b5b'
meta=read(f)
assert meta['sources']==sha(P/'wheel-tags.json')
tags=read(P/'wheel-tags.json')['files']
# Only the comparison operators and release forms found in this immutable metadata.
def release(s):
    m=re.fullmatch(r'(\d+)(?:\.(\d+))?(?:\.(\d+))?(?:\.post(\d+))?',s)
    assert m
    return tuple(int(k) if k is not None else (0 if i<3 else -1) for i,k in enumerate(m.groups()))
def applies(marker,extras):
    if not marker:return True
    if marker.startswith('implementation_name != "pypy" and '):
        marker=marker.split(' and ',1)[1]
    if marker.startswith('extra == '):
        x=re.fullmatch('extra == "([^"]+)"',marker)
        assert x
        return x[1] in extras
    if marker.startswith('platform_machine == '):
        assert 'platform_machine == "x86_64"' in marker and set(re.sub(r'platform_machine == "[^"]+"| or |[()]','',marker))==set()
        return True
    assert marker in ('python_version < "3.8"','python_version < "3.13"','sys_platform == "win32"')
    return False
def supports(python):
    for spec in python.split(','):
        spec=spec.strip()
        if spec in ('!=3.0.*','!=3.1.*','!=3.2.*'):continue
        assert spec.startswith('>=') and release('3.13.5')>=release(spec[2:])
files={}
for name,d in meta['files'].items():
    supports(d['python'])
    project,version=name.split('-')[:2]
    index=project.lower().replace('_','-')
    row=dict(version=version,requirements=d['requirements'])
    assert files.setdefault(index,row)==row
extras={'dbos':set()}
edges=[]
while True:
    previous={k:set(v) for k,v in extras.items()}
    edges=[]
    for parent,wanted in previous.items():
        for req in files[parent]['requirements']:
            name,_,marker=req.partition('; ')
            if not applies(marker,wanted):continue
            match=re.fullmatch(r'([a-z0-9-]+)(?:\[([a-z]+)\])? *(?:(>=|==)([\d.post]+))?',name)
            assert match
            key,extra,op,minimum=match.groups()
            found=files[key]['version']
            if op=='==':assert found==minimum
            if op=='>=':assert release(found)>=release(minimum)
            extras.setdefault(key,set()).update([extra] if extra else [])
            edges.append(dict(parent=parent,child=key,requires=req,found=found))
    if extras==previous:break
assert extras.keys()==files.keys() and len(files)==11
assert {k:sorted(v) for k,v in extras.items() if v}=={'psycopg':['binary'],'sqlalchemy':['asyncio']}
universal=sorted(n for n in tags if tags[n]['target']=='universal tag only')
missing=sorted(set(files)-{n.split('-')[0].replace('_','-') for n in universal})
assert missing==['greenlet','psycopg-binary','pyyaml']
result=dict(revision=REV,source=info(f),platform='Linux x86_64 CPython 3.13.5',root='dbos==3.7.0',
            projects=len(files),extras={k:sorted(v) for k,v in extras.items()},edges=edges,
            universal_candidates=universal,need_compatible_artifacts={n:files[n]['version'] for n in missing},
            status='BLOCKED',limits='Static projection from eleven cached distributions. Recheck actual candidate wheel metadata, environment markers, license, hashes, ABI and imports in the offline guest. No new package or build admitted.')
publish(P/'abi-projection.json',result)
print(len(edges),len(universal),result['need_compatible_artifacts'])
