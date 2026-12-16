"""Join the original development denominator, initiative additions, and current unmet dependencies."""
from pathlib import Path
import sys, collections
sys.path.insert(0,str(Path(__file__).resolve().parent))
from checkpoint import *
guard()
def taskmap(doc):
    d={r['id']:r for r in doc['tasks']}
    assert len(d)==len(doc['tasks'])
    return d
def snapshot(rev):
    return taskmap(json.loads(git('show',rev+':ledger/overseer/QUEUE.json')))
current=taskmap(read(L/'QUEUE.json'))
s=read(L/'summary.json')
assert s['queue_sha256']==sha(L/'QUEUE.json') and s['running']==s['ready']==s['waiting']==s['parked']==0
old=snapshot('9464adc')
base=snapshot(BASE)
assert len(old)==129 and len(base)==137 and len(current)==144 and set(old)<set(base)<set(current)
assert all(current[k]['state']==v['state'] for k,v in base.items())
assert all(current[k]['state']==v['state'] for k,v in old.items())
scope=read(P/'scope-v3.json')
inventory=scope['session15_queue']['snapshot']
q=snapshot(inventory['snapshot_revision'])
assert set(current)-set(q)=={'W23-REPLAY','W24-REPLAY'} and all(current[k]['state']==v['state'] for k,v in q.items())
assert set(q)==set(scope['development'])|set(scope['session15_queue']['additional_tasks'])
assert s['done']==120 and s['blocked']==24
def line(k):
    v=current[k]
    proof=L/'packets'/k/('a%d'%v['attempt'])/'integration.json'
    receipt=read(proof)
    assert receipt['built_commit']==v['built_commit'] and v['reviewer_family']=='claude' and v['state']=='DONE'
    assert all(i['exit']==0 for i in receipt['after'].values())
    return dict(id=k,parent=v['parent'],depends_on=v['deps'],status=v['state'],evidence=proof.relative_to(R).as_posix(),
                sha256=sha(proof),acceptance=v['acceptance'],reviewed=v['built_commit'],integration=receipt['commit'])
added=[line(k) for k in sorted(set(current)-set(base))]
earlier=read(P.parent/'a1/unblocks.json')
updates={
    'W07':'Obtain approved local base-model tokenizer metadata and chat template at an authoritative revision for the primary, then an isolated CPU gateway and HIVE grant. Repeat independently for a second eligible model. No live route switch. GPU concurrency and host sleep require a suitable disposable host.',
    'W14':'Fedora exceeds capacity even with zero packages. Need a reviewed layout within 60 GB and signed offline layers. Debian has the eleven security upgrades. Need final root and Python ABI, notices and disposition of 266 remaining findings. Both need an admitted gateway, model, guest build and recovery after G1.',
    'W20':'Two service metadata chains match but the old OS is distinct from the Fedora base. Bind actual layers and a new installed SBOM to signed build artifacts. D13 and licence decisions, healthy upgrade, failed upgrade and rollback must precede physical consideration.',
    'W21':'56 current hashes agree with the previous session, 27 with the first record. Recover original digests for the other 29, approved APKs and an isolated offline renderer.',
    'W22':'Need isolated source and target, an approved disposable Android emulator and an authorized second host. The available emulator is for another project. No use of that profile.',
    'W23':'Resolve real inference and outstanding G1 cases. G2 composition and installed cross-journey checks follow. The historical release validator is a separate development check.',
    'W26':'Per-import digest grant and two verdict checks verified only for the trusted synthetic trial. Supply approved scanner engines and definitions, independent participants and a host-enforced production gate.',
    'W27':'Two attempts, one input and a single receipt verified on one host. Real trials still need consenting peers, isolation and an attribution policy. Historical copy totals remain unknown.'
}
for row in earlier['rows']:
    i=row['id']
    if i=='HI-08':row['next_action']='No admitted generator or independent trials for MetaHarness, Raven Evolver or TGT-21. Resolve the damaged TGT-21 label against the original upstream.'
    assert current[i]['state']==row['ledger']
    row['next_action']=updates.get(i,row['next_action'])
    row['queue_prerequisites']=current[i]['deps']
    row['development_children']=[item['id'] for item in added if item['parent']==i]
assert {x['id'] for x in earlier['rows']}=={k for k,t in current.items() if t['state']!='DONE'}
def count(block):
    return dict(total=len(block),states=dict(collections.Counter(t['state'] for t in block.values())))
data=dict(utc=datetime.datetime.now(datetime.timezone.utc).isoformat(),head=git('rev-parse','HEAD'),
    scope='Supersedes the task count only. See scope-v3.json for the 142-order snapshot, all phases and the 255 unchanged software rows.',
    source=sha(P/'scope-v3.json'),original=count(old),session14=count(base),current=count(current),
    added=added,preexisting_additions=sorted(set(base)-set(old)),matrix_delta=['W23-REPLAY','W24-REPLAY'],
    original_unblocks=sha(P.parent/'a1/unblocks.json'),first_causes=earlier['rows'])
publish(P/'dependencies-final.json',data)
print(data['original'],data['current'],len(added),len(data['first_causes']))
