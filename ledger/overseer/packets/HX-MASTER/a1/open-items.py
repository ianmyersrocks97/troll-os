"""Record the actionable prerequisite of each original open item without changing its historical record."""
from pathlib import Path
import os,json,datetime
P=Path(__file__).resolve().parent; L=P.parents[2]; R=P.parents[4]
assert R==Path.cwd()==Path('D:/hive-work/hx-resume-20261213/integration')
assert not any(os.path.lexists(d/'STOP') for d in (P,L,R))
categories={'engineering':'S0-04 S0-07 S0-08 S0-09 W09 W14 W23 HI-03 HI-04 HI-05 HI-06 HI-08','hardware':'W07 W19 W22','data':'S0-05 W03 W21 W25','decision':'W18 W20 W24 W26 W27'}
group={k:v for v,ids in categories.items() for k in ids.split()}
assert len(group)==24
new={
'W07':'NO_ALTERNATIVE on the present evidence. Requalify an isolated CPU route and an independent substitute with fixed template, tokenizer and real disposable completions.',
'W14':'Resolve Fedora allocation and signatures, reconcile Debian security and bootstrap locks, then obtain a common guest payload and admitted CPU model after G1.',
'W18':'D16 keeps providers disabled. Any activation needs separate provider, data and cost authority. No key requested.',
'W21':'All 56 routes match session 10. Recover original digests for the 29 historical size-only entries, APK evidence and a credential-isolated offline browser.',
'W22':'Provide a disposable approved accelerated Android target and an identified source build. The only visible AVD belongs to another project. Keep the School Hunt and Endless Corgi distinct.',
'W23':'Finish G1 real inference and controller faults before workspace composition and common-candidate testing.',
'W25':'Independent custodian must run the frozen scoring kit on at least 20 privately retained cases. Return only scores and hashes.',
'W26':'Require digest-bound consent and actual scanner evidence in the product path, plus an authorized independent participant. Trial verdicts were simulated.',
'W27':'Independent participants and a reviewed isolation and attribution policy remain absent. Fresh direct retry counters cannot repair unknown historical totals.',
'HI-05':'Reuse the pinned DeerFlow source metadata. P6 installation waits for G1, dependency resolution and an isolated compatible engine.'}
q=json.loads((P/'queue-in.json').read_bytes())
assert set(group)=={x['id'] for x in q['open']}
rows=[dict(id=r['id'],group=group[r['id']],status='BLOCKED',ledger=r['state'],deps=r['deps'],next_action=new.get(r['id'],r['blocker']),evidence='ledger/overseer/packets/HX-MASTER/a1/queue-in.json#'+r['id']) for r in q['open']]
with (P/'unblocks.json').open('x',encoding='utf8') as f:json.dump(dict(utc=datetime.datetime.now(datetime.timezone.utc).isoformat(),scope='Primary unmet prerequisite grouped separately from ledger classifications. No new authority.',rows=rows),f,indent=2)
