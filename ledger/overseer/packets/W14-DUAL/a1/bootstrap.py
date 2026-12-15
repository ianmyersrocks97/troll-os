"""Close the priority-based main bootstrap projection using signed metadata. Data only."""
import sys,re,lzma,json,tarfile,io,concurrent.futures
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from cache import out,d,prev,guard,check,sha,save,get
guard()
assert sys.argv[1:] in ([],['record'])
record=len(sys.argv)>1
def read(name):return json.loads((out/name).read_bytes())
closure=(out/'closure.json').read_bytes()
assert sha(closure)=='f0e4cc2f64e577c51c52fbe8acccd52db7f8f71f884bdb97b2e8f1b95d77c43b'
plans=json.loads(closure)['plans']
versions=plans['main-standard-base']['versions']
missing=plans['main-standard-base']['missing']
assert len(missing)==35 and len(versions)==144
main=read('meta1/verified.json')['trixie']
assert main==json.loads(closure)['inputs']['trixie']
b=(prev/'main_binary-amd64_Packages.xz').read_bytes()
assert [sha(b),len(b)]==main['files']['main/binary-amd64/Packages.xz']
selected={}
for stanza in lzma.decompress(b,memlimit=180000000).split(b'\n\n'):
 n=stanza.partition(b'\n')[0][9:].decode()
 if n not in versions:continue
 obj=dict(line.split(': ',1) for line in stanza.decode().splitlines() if ': ' in line and not line.startswith(' '))
 x=selected[n]={k:obj.get(k) for k in ['Version','Source','Architecture','Filename','SHA256','Size','Installed-Size']}
 assert x['Architecture'] in ('amd64','all') and x['Version']==versions[n]
 assert re.fullmatch(r'pool/main/[\w.+~/-]+\.deb',x['Filename']) and '..' not in x['Filename'].split('/')
 if n in missing:assert all(x[k]==v for k,v in missing[n].items())
assert selected.keys()==versions.keys()
assert sum(int(selected[n]['Size']) for n in missing)==5798368
source=(out/'source1/trixie.xz').read_bytes()
rel=(d/'trixie.InRelease').read_bytes()
assert sha(rel)==main['release'] and (' '+sha(source)+' ') in rel.decode().split('SHA256:\n')[1].split(' main/source/Sources.xz')[0][-120:]
need={}
for n,x in selected.items():
 m=re.fullmatch(r'([^ ]+)(?: \(([^)]+)\))?',x['Source'] or n)
 need.setdefault((m[1],m[2] or x['Version']),[]).append(n)
sources={}
for block in lzma.decompress(source,memlimit=180000000).split(b'\n\n'):
 if not block:continue
 n=block.partition(b'\n')[0][9:].decode()
 v=re.search(rb'(?m)^Version: (.+)$',block)[1].decode()
 if (n,v) not in need:continue
 files={f.decode():[h.decode(),int(sz)] for h,sz,f in re.findall(rb'(?m)^ ([0-9a-f]{64}) (\d+) (\S+)$',block)}
 assert files and any(k.endswith('.dsc') for k in files)
 sources[n+'='+v]=dict(packages=need[n,v],files=files,directory=re.search(rb'(?m)^Directory: (.+)$',block)[1].decode())
assert len(sources)==len(need)
supp=out/'bootstrap1/debian'
def collect(n):
 guard()
 x=selected[n];f=(supp if n in missing else out/'mirror1/debian')/x['Filename']
 assert f.resolve()==f and f.is_relative_to(out)
 if n in missing and not f.exists() and record:
  data=get('https://deb.debian.org/debian/'+x['Filename'],int(x['Size']))
  assert sha(data)==x['SHA256'] and len(data)==int(x['Size'])
  f.parent.mkdir(parents=True,exist_ok=True)
  save(f,data)
 check(f,x)
 return n,f.relative_to(out).as_posix()
with concurrent.futures.ThreadPoolExecutor(4) as pool:paths=dict(pool.map(collect,sorted(selected)))
report=dict(scope='Main-only bootstrap projection for review. Keep this separate from the updated guest and builder. No installation, downgrade, or admission.',packages=selected,paths=paths,plans={'standard':dict(packages=sorted(versions)),'minimal':dict(packages=sorted(plans['main-minbase']['versions']))},sources=sources,extra=sorted(missing))
if record:save(d/'bootstrap.json',json.dumps(report,indent=2,sort_keys=True).encode())
else:assert report==read('meta1/bootstrap.json')
print(len(paths),len(missing),len(sources))
