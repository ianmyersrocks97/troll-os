"""Resolve in an empty, non-root, network-free apt state. Nothing is installed."""
import sys,os,json,subprocess,tempfile,lzma,shutil,re
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from indexes import p,verify,guard,prior,keys,env,sha,dump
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
 plans={}
 lock=dest/'locks2.json'
 assert sha(lock)=='08c0b66afaa539e0fc72cc9717a13117f700707eaee371b70b1c6538d72e7c59'
 current=json.loads(lock.read_bytes())
 assert current['inputs']==papers
 mirror=p/'mirror1'
 main=idxs['trixie']
 required=set();important=set();available={}
 for stanza in main.read_bytes().split(b'\n\n'):
  name=stanza.partition(b'\n')[0][9:].decode()
  if not name:continue
  fields=dict(re.findall(rb'^(\S+): (.*)$',stanza,re.M))
  if fields.get(b'Priority')==b'required' or fields.get(b'Essential')==b'yes':required.add(name)
  if fields.get(b'Priority')==b'important':important.add(name)
  available[name]={key:fields[key.encode()].decode() for key in ['Version','SHA256','Filename','Size']}
 assert len(required)>20 and len(important)>5
 def solve(name,targets):
  guard()
  args=[str(apt),'-s','--no-install-recommends','install',*sorted(targets)]
  result=subprocess.run(args,env=env,capture_output=True,cwd=w,timeout=60,check=True)
  assert not (w/'status').stat().st_size and b'Remv ' not in result.stdout
  found=dict(re.findall(r'^Inst (\S+) \((\S+) ',result.stdout.decode(),re.M))
  assert len(found)==result.stdout.count(b'\nInst ') and all(n.split('=')[0] in found for n in targets)
  missing={};sizes=0
  for n,v in sorted(found.items()):
   entry=available[n] if name.startswith('main-') else current['packages'][n]
   assert entry['Version']==v
   assert re.fullmatch(r'pool/(?:updates/)?main/[\w.+~/-]+\.deb',entry['Filename'])
   src=mirror/('debian-security' if entry.get('suite')=='trixie-security' else 'debian')/entry['Filename']
   assert src.resolve().is_relative_to(mirror) and src.resolve()==src
   if not src.is_file():missing[n]=entry
   else:
    assert src.stat().st_size==int(entry['Size']) and sha(src)==entry['SHA256']
    sizes+=src.stat().st_size
  plans[name]=dict(count=len(found),archive_bytes_present=sizes,missing=missing,requested=sorted(targets),versions=found)
  print(name,len(found),'missing',len(missing),list(missing)[:12],flush=True)
 for kind in ['livebuilder','pantheon']:
  row=current['plans'][kind]
  solve(kind,[n+'='+current['packages'][n]['Version'] for n in row['packages']])
  assert not plans[kind]['missing'] and len(row['packages'])==plans[kind]['count']
 for suite in ('trixie-security','trixie-updates'):
  idxs[suite].unlink()
  (w/'lists'/('_w14-local-debian_dists_'+suite+'_InRelease')).unlink()
 (w/'sources.list').write_text('deb [arch=amd64 signed-by='+str(keys)+'] file:/w14-local-debian trixie main\n')
 solve('main-minbase',required|{'apt'})
 solve('main-standard-base',required|important|{'apt'})
 data=dict(scope='Non-root offline APT simulations only. Main-only priority projections are lower bounds, not debootstrap execution or live-build runtime closure. Final active plans require exact signed security and updates versions.',command=[str(apt),'-s','--no-install-recommends','install','<each requested entry>'],solver=sha(apt),inputs=papers,lock=sha(lock),plans=plans)
 if len(sys.argv)==1:assert data==json.loads((p/'closure.json').read_bytes())
 else:
  assert sys.argv[1:] == ['record']
  dump(p/'closure.json',data)
