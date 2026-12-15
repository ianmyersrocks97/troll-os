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
from collections import Counter
def build_ids(f):
 return {b['value'] for b in (f.get('executable') or {}).get('identifiers',[]) if b.get('kind')=='elf-gnu-build-id' and b.get('value')}
unknown=[q for q in z['files'] if sha_of(q) is None]
hashed=[q for q in z['files'] if sha_of(q)]
sigs=set().union(*(build_ids(q) for q in all_matches))
unknown_sigs=set().union(*(build_ids(q) for q in unknown))
all_sigs=set().union(*(build_ids(q) for q in hashed))
out=dict(sbom=pin, file_records=len(z['files']),with_sha256=len(hashed),without_sha256=len(unknown),missing_in_ostree=sum(map(isos,unknown)),unknown_with_build_id=sum(bool(build_ids(q)) for q in unknown),known_elf_ids=len(sigs),distinct_unknown_elf_ids=len(unknown_sigs),previously_unmatched_elf_ids=len(unknown_sigs-all_sigs),overlap_with_flagged_ids=len(sigs&unknown_sigs),scope='Counts from historical Syft metadata only. Build IDs are a lead, never a substitute for a content hash. Missing entries remain unknown. No source files, layer contents or scan finding values accessed.')
assert out['without_sha256']==404 and out['missing_in_ostree']==404
print(json.dumps(out,indent=2))
