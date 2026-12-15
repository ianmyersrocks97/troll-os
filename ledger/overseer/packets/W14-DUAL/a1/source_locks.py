"""Map exact binary versions to signed Debian source index SHA-256 lists."""
import sys,json,hashlib,re,lzma,os
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from fetch import guard,out,sha,save,get
guard()
d=out/'meta1';dest=out/sys.argv[1];dest.mkdir()
assert sha((d/'locks2.json').read_bytes())=='08c0b66afaa539e0fc72cc9717a13117f700707eaee371b70b1c6538d72e7c59'
lock=json.loads((d/'locks2.json').read_bytes())
required={}
for n,x in lock['packages'].items():
 m=re.fullmatch(r'([^ ]+)(?: \(([^)]+)\))?',x['Source'] or n)
 key=(m[1],m[2] or x['Version'])
 required.setdefault(key,[]).append(n)
results={};indexes={}
for suite,item in lock['inputs'].items():
 guard()
 rel=(d/(suite+'.InRelease')).read_bytes();assert sha(rel)==item['release']
 pin,size=re.search(rb'(?m)^ ([a-f0-9]{64})\s+(\d+) main/source/Sources.xz$',rel.split(b'SHA256:\n')[1]).groups()
 key='main/source/Sources.xz'
 b=get(item['url']+key,int(size))
 assert sha(b)==pin.decode() and len(b)==int(size)
 indexes[suite]=dict(release=item['release'],index=sha(b),size=len(b))
 save(dest/(suite+'.xz'),b)
 for block in lzma.decompress(b,memlimit=180000000).split(b'\n\n'):
  n=block.partition(b'\n')[0][9:].decode()
  if not block or n not in {i[0] for i in required}:continue
  v=re.search(rb'(?m)^Version: (.+)$',block)[1].decode()
  if (n,v) not in required:continue
  path=re.search(rb'(?m)^Directory: (.+)$',block)[1].decode()
  files={f.decode():[h.decode(),int(sz)] for h,sz,f in re.findall(rb'(?m)^ ([0-9a-f]{64}) (\d+) (\S+)$',block)}
  assert files and any(k.endswith('.dsc') for k in files)
  results[n+'='+v]=dict(suite=suite,directory=path,files=files,packages=required[n,v])
missing={n+'='+v:r for (n,v),r in required.items() if n+'='+v not in results}
save(dest/'sources.json',json.dumps(dict(signed_inputs=indexes,binary_count=len(lock['packages']),source_count=len(results),missing=missing,locks=results),indent=2).encode())
print(len(results),len(required),list(missing)[:12])
assert not missing
