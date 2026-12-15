from pathlib import Path
import sys,os,hashlib,lzma,json,re,subprocess,shutil
root=Path('/mnt/d/hive-work/hx-resume-20261213/integration')
d=root/'ledger/overseer/packets/W14-GUEST/a1/debian'
def guard():
 assert Path.cwd()==root and d.resolve()==d and not any(os.path.lexists(f/'STOP') for f in (root,root/'ledger/overseer',d.parent))
 assert os.geteuid()==os.getuid()==1000 and sys.flags.isolated and not sys.flags.optimize
guard()
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
rel=d/'trixie.InRelease'
comp=d/'main_binary-amd64_Packages.xz'
keys=d/'debian-2025.gpg'
pin=json.loads((d/'signed-build-inputs.json').read_bytes())
assert sha(rel)==pin['inrelease']['document_sha256']=='bfacad4ca61899ce20d4a0d439f29339f66541561b67506364efb88e27dee870'
assert sha(keys)==pin['inrelease']['keyring_sha256']=='506b815cbb32d9b6066b4a2aa524071e071761e7e7f68c3ac74f3061ba852017'
assert sha(comp)==pin['index']=='be3d7d96a040eda0505c1808cccc67f183bbc05dff0842c50f88e6c396557412'
apt=Path('/usr/bin/apt-get')
assert sha(apt)=='87279ca48820a0423c2ee8b25dba48af0ad7d9f46c16f1e3cfdc07934dcf5ae1'
assert sha(Path('/usr/bin/gpgv'))=='f14d026b9eae172c432e015bce227483293b4966f2f3fdcfa582f71d3dbb2ae8'
env=dict(LANG='C',LC_ALL='C',PATH='/usr/bin:/bin',HOME='/nonexistent')
signed=subprocess.run(['/usr/bin/gpgv','--keyring',keys,'--status-fd','1',rel],env=env,capture_output=True,check=True,timeout=15)
assert signed.stdout.count(b'VALIDSIG ')==3
section=rel.read_text().split('SHA256:\n')[1]
def verify_index(p,suffix):
 h,n=re.search(r'(?m)^ ([a-f0-9]{64})\s+(\d+) main/binary-amd64/Packages'+suffix+r'$',section).groups()
 assert sha(p)==h and p.stat().st_size==int(n)
verify_index(comp,r'\.xz')
import tempfile
with tempfile.TemporaryDirectory(prefix='resolve-',dir=d) as tmp:
 w=Path(tmp)
 assert w.resolve()==w and w.parent==d
 for name in ['empty','lists','archives','parts','states','logs','cache']:(w/name).mkdir()
 (w/'status').touch()
 (w/'sources.list').write_text('deb [arch=amd64 signed-by='+str(keys)+'] file:/w14-local-debian trixie main\n')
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
 env.update(APT_CONFIG=str(w/'apt.conf'),TMPDIR=tmp)
 prefix=w/'lists/_w14-local-debian_dists_trixie_'
 shutil.copyfile(rel,str(prefix)+'InRelease')
 idx=Path(str(prefix)+'main_binary-amd64_Packages')
 with lzma.open(comp) as source,idx.open('xb') as dest:shutil.copyfileobj(source,dest)
 verify_index(idx,'')
 base={'apt','debian-archive-keyring','ca-certificates'}
 for stanza in idx.read_bytes().split(b'\n\n'):
  if b'\nEssential: yes\n' in stanza or b'\nPriority: required\n' in stanza:
   base.add(stanza.split(b'\n',1)[0][9:].decode())
 assert {'bash','dpkg','tar','coreutils','base-files','gzip','mount','util-linux'}<=base
 print('Common base',len(base))
 plans={}
 for kind,targets in [('builder',['live-build=1:20250505+deb13u1','apt','debian-archive-keyring','xz-utils','ca-certificates','squashfs-tools','xorriso','isolinux','syslinux-common','grub-pc-bin','grub-efi-amd64-bin']),('guest',['linux-image-amd64','live-boot','live-config','live-config-systemd','systemd-sysv','python3','cloud-init','initramfs-tools','debian-archive-keyring'])]:
  guard()
  targets=sorted(base.union(targets))
  cmd=[str(apt),'-s','--no-install-recommends','install',*targets]
  result=subprocess.run(cmd,env=env,capture_output=True,timeout=45,cwd=w)
  if result.returncode:print(result.stderr[-500:]);raise RuntimeError('Solver failed')
  assert b'Remv ' not in result.stdout
  names=dict(re.findall(r'^Inst ([^ ]+) \(([^ ]+) ',result.stdout.decode(),re.M))
  assert len(names)>20 and len(names)==result.stdout.count(b'\nInst ') and not (w/'status').stat().st_size
  assert all(n.split('=')[0] in names for n in targets)
  plans[kind]=dict(requested=targets,versions=names)
  print(kind,len(names))
 required=set().union(*(v['versions'] for v in plans.values()))
 resolved={}
 for stanza in idx.read_bytes().split(b'\n\n'):
  name=stanza.split(b'\n',1)[0][9:].decode()
  if name not in required:continue
  item=dict(line.split(': ',1) for line in stanza.decode().splitlines() if ': ' in line and not line.startswith(' '))
  assert item['Architecture'] in ['amd64','all'] and item['Filename'].startswith('pool/main/') and name not in resolved
  assert re.fullmatch('[a-f0-9]{64}',item['SHA256'])
  for plan in plans.values():
   if name in plan['versions']:assert item['Version']==plan['versions'][name]
  resolved[name]={k:item[k] for k in ['Version','Architecture','Filename','Size','SHA256']}
 assert set(resolved)==required
 for name,plan in plans.items():
  plan['packages']=sorted(plan.pop('versions'))
  plan['bytes']=sum(int(resolved[n]['Size']) for n in plan['packages'])
  print(name,plan['bytes'])
 guard()
 data=dict(scope='Offline apt-get 2.8.4 simulation only, empty status, no recommends, trixie main amd64. Includes Essential and Priority required plus apt, archive keyring and CA packages. Hypothetical build and guest inputs. No actual host, security updates, package admission, installation, build or guest boot implied.',solver=sha(apt),inrelease=sha(rel),index=sha(comp),base=sorted(base),plans=plans,packages=resolved)
 with (d/'offline-plans.json').open('x') as f:json.dump(data,f,sort_keys=True,indent=2);f.write('\n')
 print('Distinct',len(resolved),'archive bytes',sum(int(v['Size']) for v in resolved.values()))