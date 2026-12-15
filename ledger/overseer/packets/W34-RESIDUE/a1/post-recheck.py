from pathlib import Path
import sys,subprocess,hashlib,json,datetime,copy,time
assert Path.cwd()==Path('D:/hive-work/hx-resume-20261213/integration')
root=Path('ledger/overseer/packets')
pin='e18e158509fc5d447dcc50e9cbefc090b6934ddcf9efe4f1d6038ddddde29381'
manifest='866c66e5279e31d034993838c6bb56e182f6d070bd4b0fca665203aad270ec7c'
image='e1c3c87b3063ccebe64eab515fd9a9dd6b5d65b5b71175bacace71244ba81928'
repo='localhost/hexgenieos-image@sha256:f0c5d5f4dce9e7bf5917f9843872767add08b8b4dd804feda87623febdf8b669'
blob=Path('D:/Plans/hexGenieOS/evidence/s0-09-cycle2-parent-closeout-20261213/sbom-os-v1.json').read_bytes()
def sha(v):return hashlib.sha256(v).hexdigest()
assert sha(blob)==pin
z=json.loads(blob)
w=json.loads((root/'W34-ROLLBACK/a1/package-witness.json').read_bytes())
assert w['historical_inventory_sha256']==pin
known={x['sha256'] for x in w['file_identities']}
def sha_of(q):
 return next((d['value'] for d in q.get('digests',[]) if d['algorithm']=='sha256'),None)
def isos(q):
 return q['location']['path'].startswith('/sysroot/ostree/repo/objects/')
all_matches=[q for q in z['files'] if sha_of(q) in known]
copies=[q for q in all_matches if isos(q)]
assert len(known)==421 and len(all_matches)==429 and len(copies)==4
assert {q['location']['path'] for q in copies}=={v[0] for row in w['ostree_duplicate_matches'] for v in row['ostree_objects']}
assert sum(q['metadata']['size'] for q in copies)==23576328
def wire(obj): return json.dumps(obj,separators=(',',':')).encode()
def reduced(files):
 # Synthetic files array, no package declarations. No live inventory rewritten.
 return {**z,'artifacts':[],'artifactRelationships':[],'files':files}
def changed(x,path):
 c=copy.deepcopy(x);c['location']['path']=path
 return c
cases={}
def run(name,data,exitcode,args=None):
 assert not Path('ledger/overseer/STOP').exists()
 t=time.monotonic()
 cmd=[sys.executable,'-IB','os-image/scripts/check_residue.py']
 if args is None: args=['candidate',sha(data),manifest,image,repo]
 p=subprocess.run([*cmd,*args],input=data,stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=60)
 print(name,p.returncode,round(time.monotonic()-t,1),flush=True)
 o=json.loads(p.stdout)
 assert o["status"]=="BLOCKED" and all(o[k] is False for k in ['build','sign','vm','release','legal_clearance','coverage_complete'])
 if exitcode!=2:
  c=o['counts']
  assert c['reference']==421 and c['reference_sha256']==sha(json.dumps(sorted((row["sha256"],row["bytes"]) for row in w["file_identities"]),separators=(',',':')).encode())
  assert c['matched_records']=={'stored historical inventory':429,'same inventory as later candidate':429,'package rows stripped':4,'only renamed copies':4,'same name different payload':0}[name]
  if c['matched_records']==429: assert (c['packaged_paths'],c['ostree'],c['incomplete'])==(425,4,404)
  if name=='only renamed copies': assert c['other']==4
 else:assert o['finding']=='INVALID_EVIDENCE'
 assert p.returncode==exitcode and b'not-a-real-path' not in p.stdout+p.stderr
 cases[name]=dict(exit=p.returncode,command=cmd+args,sha256=sha(data),stdout=json.loads(p.stdout))
run('stored historical inventory',b'',0,['historical'])
run('same inventory as later candidate',blob,1)
run('package rows stripped',wire(reduced(copies)),1)
changed_set=[changed(q,'/not-a-real-path/'+str(j)) for j,q in enumerate(copies)]
run('only renamed copies',wire(reduced(changed_set)),1)
normal=next(q for q in z['files'] if sha_of(q) and sha_of(q) not in known and q['metadata']['size']>0)
run('same name different payload',wire(reduced([changed(normal,'/usr/bin/gs')])),0)
run('incomplete coverage',wire(reduced([next(q for q in z['files'] if sha_of(q) is None)])),2)
m=wire(reduced(copies))
run('wrong expected manifest',m,2,['candidate',sha(m),'3'*64,image,repo])
run('wrong inventory pin',m,2,['candidate','3'*64,manifest,image,repo])
x=copy.deepcopy(copies[0]);x['metadata']['size']+=1
run('wrong size',wire(reduced([x])),2)
run('duplicate observed object',wire(reduced([copies[0],copies[0]])),2)
run('ambiguous JSON',b'{"source":{},'+m[1:],2)
packet=root/'W34-RESIDUE/a1'
assert cases==json.loads((packet/'observations.json').read_bytes())['results']
c=reduced(copies); c['artifacts']=[z['artifacts'][0]]*2
run('duplicate artifact ID',wire(c),2)
for label,ls in [('no layers',[]), ('bad layer digest',[dict(digest='sha256:dead')])]:
 c=reduced(copies);c['source']={**c['source'],'metadata':{**c['source']['metadata'],'layers':ls}}
 run(label,wire(c),2)
assert cases['only renamed copies']['stdout']['counts']['matched_distinct']==4
unmatched=len(known)-cases['only renamed copies']['stdout']['counts']['matched_distinct']
assert unmatched==417
rev=subprocess.check_output(['git','--no-optional-locks','rev-parse','HEAD']).decode().strip()
script=Path('os-image/scripts/check_residue.py')
assert sha(script.read_bytes().replace(b'\r\n',b'\n'))=='6eb6efe2500d683d8236a7880ec49b323b21b1ddd3fa1d5564783757f779395a'
assert rev=='8dc9df79a830be9c0d39bd9e5fc3e5b549a31fbf'
with (packet/'post-recheck.json').open('x',encoding='utf8') as f:
 json.dump(dict(utc=datetime.datetime.now(datetime.timezone.utc).isoformat(),revision=rev,script_sha256_lf=sha(script.read_bytes().replace(b'\r\n',b'\n')),inputs_script_sha256=sha((packet/'post-recheck.py').read_bytes()),original_controls_sha256=sha((packet/'observations.json').read_bytes()),identical_replays=11,additional_checks=3,unmatched_in_four_copy_control=unmatched,scope='Archived bytes only. Candidate controls generated in memory by post-recheck.py. Unmatched does not prove absent.',results=cases),f,indent=2)
print('14 OK',rev)