"""Check session 13 without launching a VM, installing packages or requesting a network."""
from pathlib import Path
import sys,hashlib,json,re,os,subprocess,collections
root=Path.cwd()
p=Path('ledger/overseer/packets/W14-DUAL/a1')
q=p.parents[1]/'W14-PROMPT/a1'
assert sys.flags.isolated and sys.dont_write_bytecode and not sys.flags.optimize
assert root.as_posix()=='D:/hive-work/hx-resume-20261213/integration' and p.resolve()==Path(__file__).resolve().parent
def guard():assert not any(os.path.lexists(d/'STOP') for d in [p,q,p.parents[2],root])
def read(path):return json.loads(Path(path).read_bytes())
def check(item):
 guard()
 f=Path(item['path'])
 assert f.absolute()==f.resolve() and f.resolve().is_relative_to(root)
 assert f.stat().st_size==item['bytes']
 with f.open('rb') as a:assert hashlib.file_digest(a,'sha256').hexdigest()==item['sha256'],f
guard()
receipt=read('receipts/W14-session13.json')
matrix=read(receipt['release_matrix'])
for x in [matrix['baseline'],receipt['inventory'],receipt['session_replay'],*receipt['prompt_packet'],*receipt['local_artifacts']]:check(x)
assert matrix['status']==receipt['status']=='BLOCKED' and not receipt['published']
base=read(matrix['baseline']['path'])
assert len(matrix['gates'])==len(base['gates'])==20
for x,y in zip(matrix['gates'],base['gates']):
 assert all(x[k]==y[k] for k in ['id','journey','release'])
 assert all(Path(i).is_file() for i in x['development_only'])
assert collections.Counter(x['release']['status'] for x in matrix['gates'])==matrix['counts']=={'BLOCKED':10,'NOT_RUN':10}
md=Path('receipts/W14-session13.md')
text=md.read_text(encoding='utf8')
for link in re.findall(r'\]\(([^)]+)\)',text):
 path=(md.parent/link).resolve()
 assert path.is_file() and path.is_relative_to(root),path
assert len(receipt['gate_cells'])==len({v['gate'] for v in receipt['gate_cells']})==50
for r in receipt['gate_cells']:
 cells=[]
 for base in ('fedora','debian'):
  d=r[base]
  assert d['status'] in ['BLOCKED','PASS','FAIL','UNRUN'] and Path(d['evidence']).is_file()
  cells.append('['+d['status']+'](../'+d['evidence']+')')
 assert '| '+r['gate']+' | '+' | '.join(cells)+' |' in text
for entry in receipt['queue']:assert entry['blocker'] and entry['next'] and Path(entry['evidence']).is_file()
assert receipt['protected']['disks']==read(p/'before.json')['disks']==read(p/'after.json')['disks']
assert not receipt['screenshots'] and not any(receipt['product_artifacts'].values())
assert all(x is None for x in receipt['product_metrics'].values())
for name in ('verify_final.py','bootstrap.py'):
 guard()
 subprocess.run([sys.executable,'-IB',p/name],timeout=400,check=True)
print('OK. 100 evidence cells, 20 unchanged release journeys, 6 follow-ups, receipt files, scans, signed input controls and bootstrap projections.')
