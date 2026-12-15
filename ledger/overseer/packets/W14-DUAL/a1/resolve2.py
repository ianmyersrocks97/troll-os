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
 plans={};wanted={}
 for kind in ['builder','guest','livebuilder','pantheon']:
  guard()
  legacy=kind in ('builder','guest')
  targets=set(before['plans']['builder' if kind in ('builder','livebuilder') else 'guest']['requested'])
  if kind=='livebuilder':targets.update('file rsync wget bzip2 dosfstools mtools fdisk zstd gzip eject kmod udev apt-utils gpgv gnupg-utils util-linux-extra'.split())
  if kind=='pantheon':
   targets.discard('cloud-init')
   targets.update('libpam-systemd dbus-user-session xserver-xorg-core xserver-xorg-input-libinput xinit xauth x11-xkb-utils xkb-data xserver-xorg-video-fbdev xserver-xorg-video-vesa evilwm fonts-dejavu-core python3-gi gir1.2-gtk-3.0 python3-yaml e2fsprogs'.split())

  cmd=[str(apt),'-s','--no-install-recommends','install',*sorted(targets)]
  res=subprocess.run(cmd,env=env,capture_output=True,cwd=w,timeout=40)
  if res.returncode:print(res.stderr[-600:]);raise RuntimeError(kind)
  found=dict(re.findall(r'^Inst (\S+) \((\S+) ',res.stdout.decode(),re.M))
  assert b'Remv ' not in res.stdout and len(found)==res.stdout.count(b'\nInst ') and all(n.split('=')[0] in found for n in targets)
  assert not (w/'status').stat().st_size
  assert all(wanted.get(n,v)==v for n,v in found.items())
  wanted.update(found)
  plans[kind]=dict(requested=sorted(targets),packages=sorted(found))
 packages={}
 for s,idx in idxs.items():
  for stanza in idx.read_bytes().split(b'\n\n'):
   n=stanza.partition(b'\n')[0][9:].decode()
   if n not in wanted:continue
   obj=dict(line.split(': ',1) for line in stanza.decode().splitlines() if ': ' in line and not line.startswith(' '))
   if obj['Version']!=wanted[n]:continue
   assert obj['Architecture'] in ('amd64','all') and re.fullmatch(r'pool/(?:updates/)?main/[\w.+~/-]+\.deb',obj['Filename']) and '..' not in obj['Filename'].split('/')
   assert re.fullmatch(r'[0-9a-f]{64}',obj['SHA256'])
   if n in packages:assert packages[n]['SHA256']==obj['SHA256'];continue
   packages[n]=dict(suite=s,**{k:obj.get(k) for k in ['Version','Architecture','Filename','Size','SHA256','Source','Installed-Size']})
 assert wanted.keys()==packages.keys(),wanted.keys()-packages.keys()
 for key,plan in plans.items():
  plan['bytes']=sum(int(packages[n]['Size']) for n in plan['packages'])
  plan['installed_KiB']=sum(int(packages[n]['Installed-Size']) for n in plan['packages'])
  print(key,len(plan['packages']),plan['bytes'],plan['installed_KiB'])
 prev=before['packages']
 updated=set(plans['guest']['packages']+plans['builder']['packages'])
 changes={n:[prev.get(n,{}).get('Version'),packages[n]['Version'] if n in updated else None] for n in updated.union(prev) if n not in updated or n not in prev or packages[n]['SHA256']!=prev[n]['SHA256']}
 deps={n:packages[n] for n in sorted(set(plans['pantheon']['packages']+plans['livebuilder']['packages']))}
 print('different',len(changes),'union',len(packages),'expanded',len(deps),'total',sum(int(x['Size']) for x in packages.values()))
 dump(dest/sys.argv[1],dict(inputs=papers,solver=sha(apt),prior_plan=sha(old),prior_delta=changes,plans=plans,packages=packages))
