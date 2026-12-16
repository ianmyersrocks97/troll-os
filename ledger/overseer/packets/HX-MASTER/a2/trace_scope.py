"""Freeze obligations against the hash-matched master and Session 14 source receipts."""
import csv, io, re, sys, collections
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from checkpoint import *
guard()
master=Path(sys.argv[1])
a=P.parent/'a1'
idx=a/'intake'
q=read(L/'QUEUE.json')
orders={x['id']:x for x in q['tasks']}
source=read(a/'queue-in.json')
release=read(R/'receipts/release-readiness-session14.json')
rows_a=read(idx/'appendix-a.json')
rows_b=read(idx/'appendix-b.json')
assert sha(master)==read(a/'start.json')['master_sha256']==rows_a['master_sha256']==rows_b['master_sha256']
lines=master.read_text(encoding='utf8').splitlines()
targets=source['targets']
assert (len(targets),len(rows_a['rows']),len(rows_b['rows']))==(24,20,114)
assert len(set(r['id'] for r in rows_b['rows']))==38
envs=list(dict.fromkeys(r['environment'] for r in rows_b['rows']))
assert envs==['Windows host','Fedora bootc','Debian live-build']
def rel(p):return p.relative_to(R).as_posix()
def canonical(url):
    url=url.removesuffix('.git').rstrip('/')
    m=re.match(r'https://github.com/([^/#]+/[^/#]+)',url,re.I)
    return 'github:'+m[1].lower() if m else url
def artifact(path):return dict(path=rel(path),sha256=sha(path))
common='Pin and license dependencies. Register permissions, run typed workspace request, verify artifact outside worker, deny invalid input, interrupt, reopen, disable, roll back and verify incumbent.'
table={}
def put(name,url,source_id,platform,work,kind,obligation,status,evidence,test,version='',adapter='NOT_RUN'):
    key=(canonical(url),platform)
    assert kind in ('required','optional pilot','duplicate','excluded')
    row=dict(component=name,canonical=key[0],source_ids=source_id,platform=platform,work_order=work,
        classification=kind,platform_obligation=obligation,status=status,evidence=evidence,acceptance=test,
        source_pin=version or 'unconfirmed',adapter=adapter,last_passing_integration='none verified')
    if key in table:
        prior=table[key]
        assert (prior['source_ids'],source_id)==('TGT-07','A3.1')
        prior.update(source_ids='TGT-07 + A3.1 (duplicate)',work_order='HI-05 / W30',
            platform_obligation='DeerFlow metadata only. HI-05 specialist outcome still open.',
            status='BLOCKED / METADATA_ONLY',evidence=prior['evidence']+' | '+evidence,
            acceptance='Reconcile upstream metadata without a second acquisition. No installation or runtime trial.')
        return
    table[key]=row
for i,entry in targets.items():
    file=R/entry['receipt']
    assert sha(file)==entry['sha256']
    rec=read(file)
    assert rec['disposition']==entry['disposition']==orders[i]['disposition']
    assert [rec['lane']]==orders[i]['deps']
    lane=rec['lane']
    kind='excluded' if i=='TGT-24' else ('optional pilot' if lane in ('HI-07','HI-09') else 'required')
    for platform in envs:
        obligation='Mandatory lane outcome. Candidate choice depends on admissibility and incumbent gap.'
        if lane in ('HI-07','HI-09'):obligation='Conditional gap comparison only.'
        if kind=='excluded':obligation='Archive only. Preserve source and receipt.'
        put(rec['name'],rec['upstream'],i,platform,lane,kind,obligation,rec['disposition'],rel(file),
            str(orders[lane]['criteria'])+' '+str(rec['pilot_gate']) if kind!='excluded' else 'No execution.',
            rec['pin'])
for r in rows_a['rows']:
    i=r['id'];urls=r['upstreams']
    assert lines[r['source_line']-1].strip()==r['requirements'].strip(),i
    select={'A1.2':[0,1],'A1.4':[0,2],'A2.3':[0,1]}.get(i,[0])
    for j in select:
        u=urls[j]
        for platform in envs:
            kind='required'
            obligation='Evaluate under '+r['phase']+'. No replacement without measured benefit and review.'
            work={'A1':'P5 / W31','A2':'W29','A3':'W30'}[i[:2]]
            status='BLOCKED G1'
            if i in ('A1.6','A1.8','A1.5'):kind='optional pilot'
            if i in ('A1.9','A3.4','A3.5') or (i=='A1.2' and platform==envs[0]) or (i=='A1.3' and platform!=envs[0]):
                kind='excluded'
                obligation={'A1.9':'No capture or bundle.','A3.4':'OD16. No H3 download. Preserve stock fallback.','A3.5':'Capacity block. Metadata only.'}.get(i,'Different operating system.')
                status='EXCLUDED'
            elif i.startswith('A1.'):
                status='BLOCKED OD2' if platform==envs[0] else 'BLOCKED G2 / isolated guest'
                obligation='Trial for the P5 role when supported. No host capture or injection.'
            elif i=='A3.1':kind='duplicate'
            elif i=='A3.6':status='BLOCKED activation and environment'
            refs=r.get('metadata',[])
            version=next((m.get('revision') for m in refs if m.get('id') in ({'portal'} if i=='A1.2' and j==1 else {'silero'} if i=='A1.4' and j==2 else {refs[0]['id']})),None)
            if not refs and j==0:version=r.get('revision')
            if i=='A2.3' and j==1:version=read(idx/'lfm.json').get('revision')
            put(u['name'],u['url'],i,platform,work,kind,obligation,status,rel(idx/'appendix-a.json')+'#'+i,
                ('Master line '+str(r['source_line'])+'. '+(obligation if kind=='excluded' else common)),version,r['adapter'])
for platform in envs:
    put('Cua optional OmniParser detector','cua:optional-omniparser','A1.1/detector',platform,'P5 / W31',
        'excluded','Keep separate from the standalone driver.','EXCLUDED',rel(idx/'review.json')+'#cua',
        'Audit packaging for absence. AGPL detector not admitted.')
for r in rows_b['rows']:
    n=int(r['id'][1:]);group=r['group']
    assert r['identity'] in lines[r['source_line']-1],r['id']
    work='P6d / W31' if n<=4 else 'P6e / W12' if n in (29,30,31) else 'P6 / HI-09'
    kind='excluded' if n in (25,26,27,28) else 'optional pilot'
    state='EXCLUDED' if kind=='excluded' else 'UNRUN'
    obligation=group+'. Assess per-platform compatibility. No distribution.'
    if n==1:state='BLOCKED unresolved identity'
    if n==4:state='BLOCKED independent authorized input'
    if n in (32,33):state='BLOCKED identity review'
    if n in (2,3,29,30,31):state='BLOCKED G1 and measured gap'
    put(r['identity'],r['lead'],r['id'],r['environment'],work,kind,obligation,state,
        rel(idx/'appendix-b.json')+'#'+r['id']+'@'+r['environment'],
        'Master line '+str(r['source_line'])+'. '+('No default automation.' if kind=='excluded' else common),
        (r.get('source_metadata') or {}).get('revision') or r.get('version'),r['adapter'])
assert len(table)==(24+20+38-1+3+1)*3
assert all(sum(row['platform']==p for row in table.values())==85 for p in envs)
buffer=io.StringIO(newline='')
writer=csv.DictWriter(buffer,fieldnames=list(next(iter(table.values()))))
writer.writeheader()
for key in sorted(table):
    row=table[key]
    assert all(isinstance(s,str) and not s.startswith(('=','+','-','@','\t','\r')) for s in row.values())
    writer.writerow(row)
dest=P/'software.csv'
if dest.exists():assert dest.read_bytes()==buffer.getvalue().encode()
else:
    temp=P/'software.tmp'
    with temp.open('xb') as f:
        f.write(buffer.getvalue().encode())
        f.flush();os.fsync(f.fileno())
    os.rename(temp,dest)
trace={}
for i,x in orders.items():
    criteria=x.get('acceptance') or x.get('criteria')
    evidence=x.get('evidence',[])
    if not criteria and i.startswith('S0-'):
        wo=R/'workorders'/(i+'.md')
        text=wo.read_text(encoding='utf8')
        criteria=re.split(r'(?im)^## Acceptance[^\n]*\n',text)[-1].split('\n## ')[0].strip()
        evidence=[rel(wo)]
    if i.startswith('TGT-'):criteria='Disposition only. See software.csv and required lane '+x['deps'][0]
    assert criteria,i
    trace[i]=dict(work_order=i,parent=x.get('parent'),depends_on=x['deps'],status=x['state'],
        acceptance=criteria,source=x['source'],evidence=evidence,unmet=x.get('blocker'))
def section(first,last):
    return [dict(line=n,criterion=lines[n-1]) for n in range(first,last+1)
            if lines[n-1].strip() and not lines[n-1].startswith('#')]
phases={}
for name,first,last,work,deps in [
    ('P0',155,173,'HX-MASTER',[]),('G1',174,212,'W28 / W07 / W31',['P0']),
    ('G2',213,308,'W28 / W15',['G1']),('G3',309,367,'W14 / W34',['G1']),
    ('G4',368,394,'W20 / W34',['G3']),('G5',395,439,'W15 / W31',['G2']),
    ('P6',440,469,'W29 / W30 / HI-00..10',['G1 for trials']),
    ('P7',470,487,'W31..W35',['per row']),('P8',488,510,'HX-MASTER',[])]:
    phases[name]=dict(work_order=work,depends_on=deps,acceptance=section(first,last),status='OPEN')
assert len(release['gates'])==20 and len(release['appendix_C'])==17
result=dict(scope_revision=BASE,master_sha256=sha(master),session15_directive=read(P/'resume.json')['v2'],
    inventory_revision=git('rev-parse','HEAD'),queue=artifact(L/'QUEUE.json'),software=artifact(dest),
    assessment='Required denotes the work-order outcome or scoped trial, never unconditional installation. Optional candidates remain visible. No component admitted on metadata alone.',
    unresolved=['Zvec identity','Raven Evolver is a named HI-08 role without an independent TGT receipt. Do not alias to Raven.','VANTA historical location','OD1 synthetic only','OD2 and OD18 host effects','OD13 independent custodian'],
    acquisition_sources=[artifact(idx/'appendix-a.json'),artifact(idx/'appendix-b.json'),artifact(a/'queue-in.json')],
    counts=dict(targets=24,appendixA=20,appendixB=38,platforms=envs,canonical_components=len(table)//3,rows=len(table)),
    child_prerequisites={'W07':['W31-BOX','W28-CPU: base comparison, isolated gateway and one verified completion','W07-ALT: independent fallback and restoration'],
        'W28':['W28-NOTES','W28-CPU','G1 fault matrix'],'W14':['W14-DEB: new security lock, scans and root','W14-FED: allocation and verified layers','G1','guest launch and recovery']},
    development=trace,phases=phases,journey=section(31,55),limits=section(116,139),
    release_source=artifact(R/'receipts/release-readiness-session14.json'),W23=release['gates'],appendix_C=release['appendix_C'])
publish(P/'scope.json',result)
print(len(trace),len(table),len(phases),release['counts'])
