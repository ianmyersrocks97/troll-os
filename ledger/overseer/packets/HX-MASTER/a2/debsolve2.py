"""Resolve in an empty, non-root, network-free apt state. Nothing is installed."""
import sys,os,json,subprocess,tempfile,lzma,shutil,re
from pathlib import Path
import hashlib,datetime
out=Path(__file__).resolve().parent
assert out==Path('/mnt/d/hive-work/hx-resume-20261213/integration/ledger/overseer/packets/HX-MASTER/a2')
lib=out.parents[1]/'W14-DUAL/a1'
assert hashlib.sha256((lib/'indexes.py').read_bytes()).hexdigest()=='eb5dc1046288a5a064227fd77737b7842f586e0c309998adb5a52e818de94bc0'
sys.path.insert(0,str(lib))
from indexes import p,verify,guard as previous,prior,keys,env,sha
def guard():
 previous()
 assert sys.dont_write_bytecode and not any(os.path.lexists(d/'STOP') for d in (out,out.parent/'a1',out.parents[4]/'profile',out.parents[4]/'profile/state'))
def read(f):return json.loads(f.read_bytes())
def hashed(f,h):
 assert sha(f)==h
 return read(f)
def safe_write(name,item):
 guard()
 dest=out/name
 assert dest.parent==out and not os.path.lexists(dest)
 temp=out/(name+'.part')
 with temp.open('x') as a:
  json.dump(item,a,indent=2,sort_keys=True)
  a.write('\n')
  a.flush()
  os.fsync(a.fileno())
 os.rename(temp,dest)
guard()
dest=p/'meta1'
apt=Path('/usr/bin/apt-get')
assert sha(apt)=='87279ca48820a0423c2ee8b25dba48af0ad7d9f46c16f1e3cfdc07934dcf5ae1'
old=prior/'offline-plans.json'
assert sha(old)=='f212a312dd38d5b6d0c2e4910940100e7239fa236148fe7fad99b5fa42b07e49'
before=json.loads(old.read_bytes())
papers=verify(dest)
assert papers==json.loads((dest/'verified.json').read_bytes())
with tempfile.TemporaryDirectory(prefix='w14-',dir='/tmp') as t:
 w=Path(t)
 for name in ['empty','lists','archives','parts','states','logs','cache']:(w/name).mkdir()
 (w/'status').touch()
 (w/'sources.list').write_text(''.join('deb [arch=amd64 signed-by='+str(keys)+'] file:/w14-local-debian '+s+' main\n' for s in papers))
 (w/'apt.conf').write_text(f'''Dir::Etc "{w}";
Dir::Etc::parts "parts";
Dir::Etc::preferencesparts "empty";
Dir::Etc::main "none";
Dir::Etc::sourceparts "empty";
Dir::Etc::sourcelist "sources.list";
Dir::State "{w}/states";
Dir::State::status "{w}/status";
Dir::State::lists "{w}/lists";
Dir::Cache "{w}/cache";
Dir::Cache::archives "{w}/archives";
Dir::Cache::pkgcache "";
Dir::Cache::srcpkgcache "";
Dir::Log "{w}/logs";
APT::Architecture "amd64";
APT::Architectures {{ "amd64"; }};
Acquire::Languages "none";
Debug::NoLocking "true";
''')
 env.update(APT_CONFIG=str(w/'apt.conf'),TMPDIR=t)
 idxs={}
 for s,paper in papers.items():
  guard()
  prefix=w/'lists'/('_w14-local-debian_dists_'+s+'_')
  shutil.copyfile(dest/(s+'.InRelease'),str(prefix)+'InRelease')
  idx=idxs[s]=Path(str(prefix)+'main_binary-amd64_Packages')
  comp=prior/'main_binary-amd64_Packages.xz' if s=='trixie' else dest/(s+'.xz')
  assert [sha(comp),comp.stat().st_size]==paper['files']['main/binary-amd64/Packages.xz']
  with lzma.open(comp) as source,idx.open('xb') as g:shutil.copyfileobj(source,g)
  assert [sha(idx),idx.stat().st_size]==paper['files']['main/binary-amd64/Packages']
 guard()
 before=hashed(dest/'bootstrap.json','1bdfd227d1737db55ba63a95806f8fcaf9c5b0373891a942769ae88d12471a46')
 current=hashed(dest/'locks2.json','08c0b66afaa539e0fc72cc9717a13117f700707eaee371b70b1c6538d72e7c59')
 sources=hashed(p/'source1/sources.json','e98a0312b767e85668441b1f6b39cdcce40a620fd7468d17b96a957450732d95')
 baseline=hashed(p/'closure.json','f0e4cc2f64e577c51c52fbe8acccd52db7f8f71f884bdb97b2e8f1b95d77c43b')
 assert current['inputs']==papers==baseline['inputs']
 known=current['packages']
 packages={k:dict(known.get(k,v)) for k,v in before['packages'].items()}
 changes={}
 paths={}
 for k,v in packages.items():
  guard()
  old=before['packages'][k]
  v.setdefault('suite','trixie')
  if v['SHA256']!=old['SHA256']:
   assert v['suite']=='trixie-security' and v['Version']!=old['Version']
   changes[k]={'old':old['Version'],'new':v['Version'],'prior_sha256':old['SHA256']}
  f=(p/'mirror1/debian-security'/v['Filename']) if v['suite']=='trixie-security' else p/before['paths'][k]
  assert f.resolve()==f and f.is_relative_to(p) and f.stat().st_size==int(v['Size']) and sha(f)==v['SHA256'],k
  paths[k]=f.relative_to(p).as_posix()
 assert len(changes)==11 and len(packages)==144
 # Compare the binary records and source identities directly to the signed indexes.
 selected={}
 for suite,idx in idxs.items():
  for block in idx.read_bytes().split(b'\n\n'):
   n=block.partition(b'\n')[0][9:].decode()
   if n not in packages or packages[n]['suite']!=suite:continue
   values={k.decode():v.decode() for k,v in re.findall(rb'^(\S+): (.*)$',block,re.M)}
   row=packages[n]
   if values.get('Version')!=row['Version']:continue
   assert all(values.get(k)==v for k,v in row.items() if k!='suite'),n
   assert n not in selected
   selected[n]=row
 assert selected==packages
 wanted={}
 for n,v in packages.items():
  match=re.fullmatch(r'([^ ]+)(?: \(([^)]+)\))?',v['Source'] or n)
  source=match[1]+'='+(match[2] or v['Version'])
  wanted.setdefault(source,[]).append(n)
 source_locks={}
 source_names={s.split('=')[0] for s in wanted}
 for suite,meta in sources['signed_inputs'].items():
  guard()
  idx=p/'source1'/(suite+'.xz')
  proof=(dest/(suite+'.InRelease')).read_text().split('SHA256:\n')[1]
  expected,sz=re.search(r'(?m)^ ([a-f0-9]{64})\s+(\d+) main/source/Sources.xz$',proof).groups()
  assert sha(idx)==expected==meta['index'] and idx.stat().st_size==int(sz)==meta['size']
  for block in lzma.decompress(idx.read_bytes(),memlimit=180000000).split(b'\n\n'):
   n=block.partition(b'\n')[0][9:].decode()
   if not n or n not in source_names:continue
   source=n+'='+re.search(rb'(?m)^Version: (.+)$',block)[1].decode()
   if source not in wanted:continue
   fields=dict(directory=re.search(rb'(?m)^Directory: (.+)$',block)[1].decode(),
               files={f.decode():[h.decode(),int(size)] for h,size,f in re.findall(rb'(?m)^ ([0-9a-f]{64}) (\d+) (\S+)$',block)})
   # Same source release can be present in multiple signed trees under different directories.
   suites={packages[n]['suite'] for n in wanted[source]}
   assert len(suites)==1,(source,suites)
   if suite not in suites:continue
   rec=before['sources'].get(source) if suite=='trixie' else sources['locks'].get(source)
   other=sources['locks'].get(source)
   if other:assert other['files']==fields['files'],source
   assert rec and fields['files'] and all(rec[k]==v for k,v in fields.items()),source
   source_locks[source]=dict(**fields,suite=suite,packages=sorted(wanted[source]))
 assert set(wanted)==set(source_locks)
 def solve(label,requested,expected):
  guard()
  argv=[str(apt),'-s','--no-download','--no-install-recommends','install',*sorted(requested)]
  call=subprocess.run(argv,env=env,cwd=w,capture_output=True,timeout=60)
  assert call.returncode==0,(label,call.returncode,call.stderr[-340:])
  assert not (w/'status').stat().st_size and b'Remv ' not in call.stdout
  found=dict(re.findall(r'^Inst (\S+) \((\S+) ',call.stdout.decode(),re.M))
  assert len(found)==call.stdout.count(b'\nInst ')
  assert found==expected,(label,set(found.items())^set(expected.items()))
  return dict(requested=sorted(requested),count=len(found),versions=found,simulation=hashlib.sha256(call.stdout).hexdigest())
 tests={}
 for label,ids in before['plans'].items():
  expected={k:packages[k]['Version'] for k in ids['packages']}
  original='main-'+('minbase' if label=='minimal' else 'standard-base')
  tests[label]=solve(label,baseline['plans'][original]['requested'],expected)
  tests[label+'-exact']=solve(label+'-exact',[k+'='+v for k,v in expected.items()],expected)
 for name,plan in current['plans'].items():
  expected={k:known[k]['Version'] for k in plan['packages']}
  tests[name]=solve(name,[k+'='+v for k,v in expected.items()],expected)
 for name in ['livebuilder','pantheon']:
  keys_union=set(current['plans'][name]['packages'])|set(packages)
  expected={k:(known[k] if k in known else packages[k])['Version'] for k in keys_union}
  tests['bootstrap-'+name]=solve(name+'-union',[k+'='+v for k,v in expected.items()],expected)
 extra=sorted(k for k,v in paths.items() if v.startswith('bootstrap1/'))
 assert len(extra)==31
 result=dict(utc=datetime.datetime.now(datetime.timezone.utc).isoformat(),packages=packages,paths=paths,
     extra=extra,plans=before['plans'],sources=source_locks,changes=changes,inputs=papers,checks=tests,apt=sha(apt),
     bytes=sum(int(v['Size']) for v in packages.values()),supplement_bytes=sum(int(packages[k]['Size']) for k in extra),
     scope='Proposed W14 bootstrap pin set, offline APT simulation and archive checks. No package execution, installation, debootstrap, image or migration. Paths relative to W14-DUAL/a1. Security and licence gates still open.')
 safe_write('bootstrap-security.json',result)
 print(len(changes),len(packages),len(source_locks),result['bytes'],result['supplement_bytes'],{k:v['count'] for k,v in tests.items()})
