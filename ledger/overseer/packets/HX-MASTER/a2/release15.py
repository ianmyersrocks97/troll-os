"""Advance the separate W23 release matrix using only compatible in-tree evidence."""
from pathlib import Path
import sys,datetime,collections
sys.path.insert(0,str(Path(__file__).resolve().parent))
from checkpoint import *
guard()
scope=read(P/'scope-v3.json')
prior=scope['release_source']
assert sha(R/prior['path'])==prior['sha256']
doc=read(R/prior['path'])
assert len(doc['gates'])==20 and len(doc['appendix_C'])==17 and doc['status']=='BLOCKED'
def path(file):
    f=R/file
    assert f.is_file() and f.resolve()==f
    return f.relative_to(R).as_posix()
def packet(task):
    return path(L/'packets'/task/'a1/integration.json')
def proof(file):
    return path(P/file)
delta={'L01':[proof('fedora.json'),proof('bootstrap-security.json'),proof('scan-a.json')],
       'L04':[proof('admission-a.json'),proof('controller-c.json'),packet('W31-BOX')],
       'L05':[packet('W31-FAULTS')], 'L08':[packet('W28-REC')], 'L10':[packet('W33-IMPORT')],
       'L12':[packet('W28-REC'),proof('supervisor-a.json'),proof('faults-after.jsonl')],
       'L13':[packet('W33-METER')], 'L14':[packet('W31-FAULTS')]}
for row in doc['gates']:
    assert row['release']['status'] in ('BLOCKED','UNRUN') and row['release']['evidence']
    row['session15_development_only']=delta.get(row['id'],[])
assert collections.Counter(r['release']['status'] for r in doc['gates'])==doc['counts']==dict(BLOCKED=10,UNRUN=10)
first=doc['appendix_C'][0]['candidates']
fed=read(P/'fedora.json')
deb=read(P/'scan-a.json')['summary']['plans']['standard']
assert fed['prestage_excess']==1256394752 and deb['matches']==266 and deb['severities']['High']==70
first['Fedora bootc'].update(evidence=proof('fedora.json'),reason='Over allocation by 1,256,394,752 bytes before packages. Need a reviewed build layout, offline verified layers and D13 review.')
for name in ('Debian ISO','Debian A/B disk'):
    first[name].update(evidence=proof('scan-a.json'),lock=proof('bootstrap-security.json'),
        reason='Eleven conflicts resolved in the offline candidate. 266 lock matches remain including 70 High. Need a cp313 closure, root scan, terms review and an installable candidate.')
for build,item in doc['appendix_C'][3]['candidates'].items():
    item.update(reason='No admitted CPU model with independent base template comparison or isolated route. No booted product.',evidence=proof('admission-a.json'))
cells=[cell for row in doc['appendix_C'] for cell in row['candidates'].values()]
applies=[c for c in cells if c.get('applicable',True)]
assert len(cells)==51 and len(applies)==44 and all(path(c['evidence']) and c['status'] in ('BLOCKED','UNRUN') for c in cells)
doc.update(schema='hexgenie.w23.session15/v1',utc=datetime.datetime.now(datetime.timezone.utc).isoformat(),prior=prior['sha256'],prior_matrix=prior,
    development_revision=git('rev-parse','HEAD'),production_base=None,release_url=None,
    applicable_counts=dict(collections.Counter(c['status'] for c in applies)),inapplicable_debian_iso=7,
    note='Current gates evaluated separately. No common installed candidate, release activation, independent evaluation or deployment. Development changes are evidence pointers only.')
publish(R/'receipts/release-readiness-session15.json',doc)
print(doc['counts'],doc['applicable_counts'])
