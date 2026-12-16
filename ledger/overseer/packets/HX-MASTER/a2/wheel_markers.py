"""Read dependency markers only from hash-verified wheels, never extract or import them."""
from pathlib import Path
import sys, re
sys.path.insert(0,str(Path(__file__).resolve().parent))
from foundation_final import *
safe()
tag=P/'wheel-tags.json'
assert sha(tag)=='46de08611d933fd09e26f28fd3988cea7dcfba37da747ab3cc27b5869a21eb76'
table=read(tag)
assert all(sha(R/k)==v for k,v in table['sources'].items())
script="""
from pathlib import Path
import hashlib,sys,re,json,os,zipfile,email.parser
d=Path('/home/hexgenie/s0-06/wheels')
assert d.resolve(strict=True)==d and os.geteuid()!=0
data={}
for name,expected in pins.items():
    assert re.fullmatch(r'[a-zA-Z0-9][a-zA-Z0-9_.+-]*[.]whl',name)
    file=d/name
    assert file.resolve()==file and file.is_file() and file.stat().st_size<100000000
    with file.open('rb') as f:
        assert hashlib.file_digest(f,'sha256').hexdigest()==expected
        f.seek(0)
        with zipfile.ZipFile(f) as z:
            info,=[i for i in z.infolist() if i.filename.endswith('.dist-info/METADATA')]
            assert 0<info.file_size<=1000000
            raw=z.read(info)
            m=email.parser.BytesHeaderParser().parsebytes(raw)
            assert m['Name'].lower().replace('-','_')+'-'+m['Version']==name.lower().rsplit('-',3)[0]
            data[name]=dict(python=m['Requires-Python'],requirements=m.get_all('Requires-Dist',[]),metadata_sha256=hashlib.sha256(raw).hexdigest())
print(json.dumps(data))
"""
env={k:v for k,v in os.environ.items() if k.upper() in ('SYSTEMROOT','COMSPEC','WINDIR','PATH','SYSTEMDRIVE','PATHEXT','PROCESSOR_ARCHITECTURE','OS')}
env['WSLENV']=''
hashes={name:v['sha256'] for name,v in table['files'].items()}
out=json.loads(subprocess.check_output(['wsl.exe','-d','hexgenie','-u','hexgenie','--exec','/usr/bin/python3','-IB','-'],
    env=env,input=('pins='+repr(hashes)+'\n'+script).encode(),timeout=40))
safe()
assert out.keys()==hashes.keys() and len(out)==12
assert all(len(x)<1024 and '://' not in x and '@' not in x for v in out.values() for x in v['requirements'])
publish(P/'wheel-markers.json',dict(revision=REV,sources=sha(tag),files=out,
        limits='Existing cache metadata only. No assumption that dependencies declared by different ABI wheels will be identical. No resolver, imports from wheels or installation.'))
print(len(out),sum(len(v['requirements']) for v in out.values()))
