import hashlib,json,pathlib,collections,re,datetime
from pathlib import Path
e=Path('D:/Plans/hexGenieOS/evidence')
r=e/'s0-09-cycle2-parent-closeout-20261213/sbom-os-v1.json'
b=r.read_bytes();h=hashlib.sha256(b).hexdigest();assert h=='e18e158509fc5d447dcc50e9cbefc090b6934ddcf9efe4f1d6038ddddde29381'
z=json.loads(b);a=z['artifacts'];rpms=[q for q in a if q['type']=='rpm'];byname={q['name']:q for q in rpms}
dry=e/'s0-09-continuation/gates-v1/agpl-dependents.txt';raw=dry.read_bytes();data=raw.decode().split('== dnf-removal-sim')[1]
rows=[line.split()[:3] for line in data.splitlines() if '<unknown>' in line]
agpl={q['name'] for q in rpms if any('AGPL-' in v['value'] for v in q['licenses'])}
from collections import defaultdict
import stat
providers=defaultdict(set)
for i,q in enumerate(rpms):
 for c in q['metadata'].get('provides') or (): providers[c].add(i)
 for f in (q['metadata'].get('files') or ()): providers[f['path']].add(i)
seed={i for i,q in enumerate(rpms) if q['name'] in agpl}
gone=seed.copy(); steps=[]
while True:
 lost={k for k,v in providers.items() if v<=gone}
 add={i: sorted(set(q['metadata'].get('requires') or ())&lost) for i,q in enumerate(rpms) if i not in gone}
 add={i:edges for i,edges in add.items() if edges}
 if not add: break
 steps.append({rpms[i]['name']:edges for i,edges in add.items()})
 gone.update(add)
names={rpms[i]['name'] for i in gone}
visible={x[0] for x in rows}
def files_of(indices):
 out=defaultdict(set)
 for i in indices:
  q=rpms[i]
  for f in q['metadata'].get('files') or ():
   digest=f.get('digest') or {}
   if stat.S_ISREG(f.get('mode',0)) and digest.get('algorithm')=='sha256' and re.fullmatch('[0-9a-f]{64}',digest.get('value','')) and f.get('size',0)>0:
    out[(digest['value'],f['size'])].add((q['name'],f['path']))
 return out
review=files_of(seed); other=files_of(set(range(len(rpms)))-gone)
matches=[];live={};ostree={}
for q in z['files']:
 p=q['location']['path']
 for d in q.get('digests') or ():
  if d['algorithm']!='sha256':continue
  k=d['value'],q['metadata']['size']
  if k not in review or k in other:continue
  if p in {p0 for _,p0 in review[k]}:live[k]=p
  if p.startswith('/sysroot/ostree/repo/objects/'): ostree.setdefault(k,[]).append((p,q['location']['layerID']))
for k in sorted(live.keys() & ostree.keys()):
 matches.append(dict(rpm_names=sorted({n for n,_ in review[k]}),packaged_path=live[k],sha256=k[0],bytes=k[1],ostree_objects=sorted(ostree[k])))
assert hashlib.sha256(raw).hexdigest()=='d5f647e8de0d1a1ab53e8992ac2c03a7f278102a15ace0318ba88889e2e4f553'
assert z['source']['id']=='866c66e5279e31d034993838c6bb56e182f6d070bd4b0fca665203aad270ec7c'
assert len(a)==7606 and len(seed)==len(agpl)==18 and len(names)==len(gone)==35 and len(visible)==len(rows)==33
assert names-visible=={'ghostscript','ghostscript-tools-fontutils'} and not (visible-names) and re.search(r'Removing:\s+35 packages',data)
assert len([q for q in rpms if q['name'] in names])==35
def evr(n):
 m=byname[n]['metadata']
 return str(m['epoch'] or 0)+':'+m['version']+'-'+m['release']
assert all(evr(n)==ev and arch==byname[n]['metadata']['architecture'] for n,arch,ev in rows)
retained={'bootc','podman','openssh-server','systemd','kernel-core','ostree'}
assert retained<=set(byname)-names and len(live)==len(review)==421
assert len(matches)==4 and all(lid in {l['digest'] for l in z['source']['metadata']['layers']} for q in matches for _,lid in q['ostree_objects'])
assert all(len(q['ostree_objects'])==1 for q in matches)
out=dict(source=z['source']['id'],historical_inventory_sha256=h,removal_simulation_sha256=hashlib.sha256(raw).hexdigest(),inventory_rpms=len(rpms),agpl_count=len(seed),projected_package_count=len(gone),simulated_count=35,observed_rows=len(rows),unprinted_names_inferred=sorted(names-visible),flagged_packages=sorted(agpl),dependencies_losing_providers_by_round=steps,versions={n:evr(n) for n in sorted(names)},outside_projection={n:evr(n) for n in sorted(retained)},regular_positive_size_distinct_matches=len(live),file_identities=[dict(sha256=k[0],bytes=k[1],paths=sorted(v)) for k,v in sorted(review.items())],ostree_duplicate_matches=matches,ostree_match_bytes=sum(it['bytes'] for it in matches),release_ready=False,method='Historical inventory only. Start from the declared AGPL RPM set. Add packages losing every recorded provider of an exact requirement or file path until stable. No dependency solver, version logic, scriptlets, or package execution. Compare listed dry-run rows by name, epoch, version, release and architecture. Match nonempty regular-file RPM SHA-256 and size to inventory files at package paths and under the OSTree object root. Exclude identities shared by retained RPMs. Check recorded layer IDs. No content inspection, image rebuild, boot test or legal determination. Absent matches cannot clear other layers or an image.')
print(json.dumps(out,indent=2,sort_keys=True))
