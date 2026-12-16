"""Preserve the 20 W23 IDs and report candidate cells separately."""
from pathlib import Path
import json,sys,os,hashlib,datetime,collections
P=Path(__file__).resolve().parent
R=P.parents[4]
L=P.parents[2]
assert R==Path.cwd()==Path('D:/hive-work/hx-resume-20261213/integration')
def guard():assert not any(os.path.lexists(d/'STOP') for d in [R,P,L])
def read(f):
    guard()
    return json.loads(f.read_bytes().decode('utf-8-sig'))
def sha(f):return hashlib.sha256(f.read_bytes()).hexdigest()
guard()
src=R/'receipts/release-readiness-session13.json'
w23=read(src)
assert sha(R/w23['baseline']['path'])==w23['baseline']['sha256']
assert sha(Path(sys.argv[1]))==read(P/'start.json')['master_sha256']
names=[s.split('|')[1].strip() for s in Path(sys.argv[1]).read_text(encoding='utf-8').split('## Appendix C · Release gate table')[1].split('Report separately:')[0].splitlines() if s.startswith('| ')][1:]
assert len(names)==17
platforms=['Fedora bootc','Debian ISO','Debian A/B disk']
disks=next((P/'images').glob('host-*.json'))
inputs=next((P/'images').glob('inputs-*.json'))
excess=read(disks)['resources']['excess']
assert excess>0
def cell(state,source,reason):
    assert source.is_file() and state in {'UNRUN','BLOCKED','FAIL','PASS'}
    return dict(status=state,evidence=source.relative_to(R).as_posix(),reason=reason)
def grade(n,plat):
    if n==0:
        if plat==platforms[0]:
            return cell('BLOCKED',disks,f'Over conservative allocation by {excess:,} bytes before staging. Signature, inventory and D13 reviews outstanding.')
        return cell('BLOCKED',inputs,'Resolve bootstrap versus security versions, cp313 closure, file-level terms and remaining root findings.')
    if n==4:return cell('BLOCKED',P/'scope.md','OD9 entitlement and matching offline CPU inference runtime unresolved.')
    if n==3:return cell('BLOCKED',P/'images/wheel-check.json','Only the development cp312 wheel set verified. No installed guest plus admitted model.')
    if n==2:return cell('BLOCKED',P/'scope.md','No reviewed product artifact to launch. Historical stock builder probes only.')
    if n>=10 and plat==platforms[1]:
        return cell('UNRUN',P/'scope.md','Not applicable to the ISO. G4 belongs to the installed A/B candidate. Excluded from totals.') | dict(applicable=False)
    if n>=10:return cell('UNRUN',P/'scope.md','G3 and a booted candidate required for signed update and rollback tests.')
    return cell('UNRUN',P/'scope.md','Requires matched offline product builds, dedicated state, real inference and desktop.')
matrix=[dict(gate=g,candidates={plat:grade(i,plat) for plat in platforms}) for i,g in enumerate(names)]
gates=w23['gates']
assert {r['id'] for r in gates}=={f'L{i:02d}' for i in range(1,21)}
for r in gates:
    if r['release']['status']=='NOT_RUN':r['release']['status']='UNRUN'
    r['release']['evidence']=src.relative_to(R).as_posix()+'#'+r['id']
counts=collections.Counter(g['release']['status'] for g in gates)
assert counts=={'BLOCKED':10,'UNRUN':10}
report=dict(schema='hexgenie.w23.session14/v1',utc=datetime.datetime.now(datetime.timezone.utc).isoformat(),work_id='W23',status='BLOCKED',baseline=w23['baseline'],prior=sha(src),counts=counts,gates=gates,appendix_C=matrix,exclusions=dict(independent_evaluation=cell('BLOCKED',P/'scope.md','OD13 independent custodian outstanding'),physical=cell('BLOCKED',P/'scope.md','No physical boot authority'),production_signing=cell('BLOCKED',P/'scope.md','Prohibited by A5'),deployment=cell('BLOCKED',P/'scope.md','No selected product or launch authority')))
guard()
with (R/'receipts/release-readiness-session14.json').open('x',encoding='utf8',newline='\n') as f:json.dump(report,f,indent=2);f.write('\n')
print(counts,len(matrix),len(platforms))
