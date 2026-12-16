"""Keep source line identities distinct from components and from development queue entries."""
from pathlib import Path
import csv, re, sys, io
sys.path.insert(0,str(Path(__file__).resolve().parent))
from checkpoint import *
guard()
old=read(P/'scope-v2.json')
ref=old['inventory_revision']
def snapshot(commit):
    raw=subprocess.check_output(['git','--no-optional-locks','show',commit+':ledger/overseer/QUEUE.json'])
    tasks={x['id']:x for x in json.loads(raw)['tasks']}
    return dict(path='ledger/overseer/QUEUE.json',sha256=hashlib.sha256(raw).hexdigest(),snapshot_revision=commit,
                snapshot_task_count=len(tasks),digest_covers='Git blob contents at snapshot_revision. Check current QUEUE.json separately.'),tasks
historical,prior=snapshot(ref)
assert historical['sha256']==old['queue']['sha256'] and len(prior)==138 and set(prior)==set(old['development'])
old['queue']=historical
rows=list(csv.DictReader(io.StringIO((P/'software-v2.csv').read_text(encoding='utf8'))))
assert len(rows)==255 and sha(P/'software-v2.csv')==old['software']['sha256']
mapping={}
for env in old['counts']['platforms']:
    region=[r for r in rows if r['platform']==env]
    assert len(region)==len({r['canonical'] for r in region})==85
    group={}
    for r in region:
        for ident in re.findall(r'A\d\.\d',r['source_ids']):
            group.setdefault(ident,[]).append(dict(component=r['component'],canonical=r['canonical'],source_ids=r['source_ids']))
    assert len(group)==20 and {k for k,v in group.items() if len(v)>1}=={'A1.1','A1.2','A1.4','A2.3'}
    assert len([r for r in region if r['source_ids'].startswith('A')])==23
    assert group['A3.1'][0]['source_ids'].startswith('TGT-07 ')
    assert not mapping or group==mapping
    mapping=group
old['appendixA_components']=dict(source_lines=20,standalone_rows_per_platform=23,shared_with_targets=1,
    accounting='20 lines less A3.1 shared with TGT-07 plus four separate components on A1.1 (derived excluded detector), A1.2, A1.4 and A2.3. The result is 23 A-only components, 24 targets and 38 B components on each platform.',by_line=mapping)
head=git('rev-parse','HEAD')
snap,tasks=snapshot(head)
assert git('branch','--show-current')=='hx/next03-20261213' and sha(L/'QUEUE.json')==snap['sha256']
for key in prior:
    assert prior[key]['state']==tasks[key]['state']
delta={}
for key in sorted(set(tasks)-set(prior)):
    t=tasks[key]
    assert t['state']=='DONE' and t['reviewer_family']=='claude' and t['acceptance'] and t['parent'] in tasks
    item=L/'packets'/key/('a%d'%t['attempt'])/'integration.json'
    rec=read(item)
    assert rec['built_commit']==t['built_commit'] and all(x['exit']==0 for x in rec['after'].values())
    delta[key]=dict(parent=t['parent'],status=t['state'],depends_on=t['deps'],acceptance=t['acceptance'],
                   evidence=item.relative_to(R).as_posix(),sha256=sha(item),reviewed=t['built_commit'],integrated=rec['commit'])
old['session15_queue']=dict(snapshot=snap,additional_tasks=delta,unchanged_states=len(prior),
    scope='Development outcomes only. The original development and software inventory still describe their declared snapshot.')
old['previous_scope_sha256']=sha(P/'scope-v2.json')
old['counts']['appendixA_unit']='source lines'
old['counts']['A_only_components_per_platform']=23
publish(P/'scope-v3.json',old)
print(len(rows),len(prior),list(delta))

