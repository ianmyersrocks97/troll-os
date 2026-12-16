"""Read project-controlled manifests and metadata only. No network or donor execution."""
import hashlib,json,sys,re,os,subprocess,shutil,datetime
from pathlib import Path
root=Path('D:/hive-work/hx-resume-20261213/integration')
out=root/'ledger/overseer/packets/HX-MASTER/a1/intake'
old=root/'ledger/overseer/packets/W28/a1'
a=root.parent/'acquisition'
rt=Path('D:/Plans/hexGenieOS/runtime')
py=rt/'python-no-build-s0-02-fix/Scripts/python.exe'
def utc():return datetime.datetime.now(datetime.timezone.utc).isoformat()
def sha(b):return hashlib.sha256(b).hexdigest()
def j(p):return json.loads(p.read_bytes())
def check():
 assert root==Path.cwd()==root.resolve() and out==out.resolve()
 if (root/'STOP').exists() or (root/'ledger/overseer/STOP').exists():raise SystemExit('STOP')
 assert all(shutil.disk_usage(d+':/').free>=v for d,v in [('C',50000000000),('D',64464000000)])
def save(n,data):
 check()
 with (out/n).open('x',encoding='utf8') as f:json.dump(data,f,indent=2,ensure_ascii=False)
def git(w,*args,data=None):
 check()
 assert w.resolve()==w and (w==root or w.parent==a/'sources' and (w/'.git').is_dir() and (w/'.git').resolve()==w/'.git')
 return subprocess.check_output(['git','--no-optional-locks','--no-lazy-fetch','-C',str(w),*args],input=data,timeout=40,stderr=subprocess.PIPE)
assert Path(sys.executable)==py and sha(py.read_bytes()).upper()=='21BB438C0D4A6F1F164B9A646F6EE000340185E5871180AEC06DB8D3F07C0082'
assert git(root,'rev-parse','--show-toplevel').decode().strip()==root.as_posix()
branch=git(root,'branch','--show-current').decode().strip()
assert branch=='hx/next03-20261213' or branch.startswith('hive/W28-')
git(root,'merge-base','--is-ancestor','98a2d30','HEAD')
head=git(root,'rev-parse','HEAD').decode().strip()
if __name__=='__main__':
 names={'cua':['cua-driver','cua_driver','trycua/cua'],'atspi':['at-spi','atspi','at-spi2-core'],'portal':['xdg-desktop-portal','pipewire','org.freedesktop.portal'],'flaui':['FlaUI','UIAutomationClient','UIAutomationCore','DXGI'],'sherpa':['sherpa-onnx','sherpa_onnx'],'silero':['silero-vad','silero_vad'],'playwright':['playwright','@playwright/test'],'opencv':['opencv','cv2'],'obs':['obs-websocket','obsws','obswebsocket'],'ufo':['microsoft/UFO','ufo2'],'screenpipe':['screenpipe'],'B01':['zvec-grep','zvec_grep','zvec-ai','zg'],'B02':['@ag-ui','ag-ui-protocol','ag-ui','ag_ui'],'B03':['cactus-compute','cactus-needle','needle3','needle-3','needle'],'B04':['book-to-skill','book_to_skill','virgiliojr94']}
 matches={k:[] for k in names}
 patterns={k:re.compile(rb'(?<![a-z0-9])(?:'+b'|'.join(re.escape(x.encode()) for x in values)+rb')(?![a-z0-9])',re.I) for k,values in names.items()}
 def search(path,b,label):
  for k,pat in patterns.items():
   m=pat.search(b)
   if m: matches[k].append(dict(place=path,kind=label,alias=m[0].decode(),sha256=sha(b)))
 donors={}
 for i in range(1,25):
  tid='%02d'%i; f=root/f'receipts/targets/TGT-{tid}.json';r=j(f)
  w=a/'sources'/tid
  if i==2:
   donors[tid]={'scope':'prior target receipt only, protected incumbent excluded'};continue
  assert w==Path(r['local_source'])
  rev=r['pin'];assert re.fullmatch('[a-f0-9]{40}',rev)
  remote=git(w,'config','--local','--get','remote.origin.url').decode().strip()
  assert git(w,'rev-parse','HEAD').decode().strip()==rev
  listing=git(w,'ls-tree','-rlz',rev)
  assert sha(listing)==r['tree_sha256']
  donors[tid]=dict(pin=rev,tree_sha256=sha(listing),remote_match=remote.removesuffix('.git').lower()==r['upstream'].removesuffix('.git').lower(),manifest_count=0)
  search(tid,remote.encode(),'remote')
  if i==7:
   git(w,'fsck','--no-reflogs','--no-dangling',rev)
   d=j(old/'deerflow-check.json')
   files={name:sha(git(w,'cat-file','blob',rev+':'+name)) for name in d['files']}
   assert d['revision']==rev and d['files']==files and d['tree_sha256']==sha(listing) and donors[tid]['remote_match']
   save('deerflow.json',dict(utc=utc(),id='HI-05/TGT-07',revision=rev,version=r['ref'],upstream=r['upstream'],file=str(w),fsck='PASS',tree_sha256=sha(listing),blobs=files,terms=r['source_terms'],receipt_sha256=sha(f.read_bytes()),status='acquired',disposition='REUSE_EXACT',runtime='NOT_RUN',blocker='blocked on isolation. No authorized Docker sandbox with digest pin, unclosed advisories and dependency review. Never use local mode.'))
  info=j(a/'receipts'/f'{tid}.json')
  for x in info.get('dependency_manifests',[]):
   if x['bytes']>16000000:continue
   blob=x['git_blob']; assert re.fullmatch('[0-9a-f]{40}',blob) and blob.encode() in listing
   b=git(w,'cat-file','blob',blob)
   search(tid+'/'+x['path'],b,'donor manifest');donors[tid]['manifest_count']+=1
  for line in listing.split(b'\0'):
   if b'\t' in line:
    filename=line.split(b'\t',1)[1]
    if filename.lower().endswith((b'skill.md',b'mcp.json',b'.exe',b'capability.yaml')):search(tid,filename,'donor path')
 counts={}
 for p in [rt/'downloads',rt/'tools',rt/'python-no-build-s0-02-fix/Lib/site-packages',py.parent,root/'runtime/w28-intake',Path('D:/LMStudio/models'),Path('C:/hexGenieOS/models')]:
  assert p==p.resolve()
  shallow=p.name=='site-packages'
  count=0
  for folder,dirs,files in os.walk(p):
   check()
   dirs[:]=[d for d in dirs if d[0]!='.' and (Path(folder)/d).resolve()==Path(folder)/d]
   for name in (dirs if shallow else files):
    count+=1
    search(str(p),name.encode(),'local name')
   if shallow:break
  counts[str(p)]=count
 for rel in git(root,'ls-files','-z','--','pins.yaml','scaffold','tools','receipts').split(b'\0'):
  if not rel:continue
  f=root/rel.decode()
  if f.name in ('pins.yaml','SKILL.md','.mcp.json','mcp.json','package.json','uv.lock','pyproject.toml') or f.suffix=='.lock' or 'adapter' in f.name.lower() or 'registry' in f.name.lower() or (f.parent==root/'receipts' and f.suffix=='.json' and f.name.startswith(('W13','W28','W32','W34'))):
   if f.is_file() and f.resolve()==f and f.stat().st_size<16000000:search(rel.decode(),f.read_bytes(),'project')
 for file in ['UIAutomationCore.dll','dxgi.dll']:
  f=Path('C:/Windows/System32')/file
  if f.is_file():search(str(f),file.encode(),'host dependency name only')
 save('limited-local.json',dict(utc=utc(),head=head,branch=branch,python=str(py),python_sha256=sha(py.read_bytes()),network='none used; no enforced network claim',scope='P0.10 names and manifest leads only. No user profiles, donor program execution, unrelated worktrees, system package or guest discovery. gguf volumes filename matching only. Alias matches including zg and needle are not acquisition or installation proof.',initial_status='unknown',aliases=names,donors=donors,name_counts=counts,hits=matches))
 print({k:len(v) for k,v in matches.items()})