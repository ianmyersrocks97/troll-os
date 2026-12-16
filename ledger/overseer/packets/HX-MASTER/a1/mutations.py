"""W28 review follow-up. Isolated, in-memory mutations only, using raw committed output as a control."""
import copy,datetime,hashlib,json,os,sys,subprocess
from pathlib import Path
from unittest.mock import patch
P=Path(__file__).resolve().parent; R=P.parents[4]; N=P.parents[1]/'W28-NOTES/a1'
def check():
    assert R==Path.cwd()==Path('D:/hive-work/hx-resume-20261213/integration')
    assert not any(os.path.lexists(d/'STOP') for d in (P,P.parents[2],R,N))
    assert sys.flags.isolated and not sys.flags.optimize and sys.dont_write_bytecode
    assert hashlib.sha256(Path(sys.executable).read_bytes()).hexdigest()==json.loads((P/'integrity.json').read_bytes())['interpreter']
check()
rev=subprocess.check_output(['git','--no-optional-locks','rev-parse','HEAD'],text=True).strip()
sys.path.insert(0,str(R))
from scaffold.runner import genie_notes as note
name='harbor-compare'
job='wo-80b057d07c78e7f3'
evidence=json.loads((R/'runtime/w28-genie/notes'/job/'saved/evidence.json').read_bytes())
results={}
def refused(label,func,why):
    check()
    try:func()
    except (ValueError,PermissionError) as e:
        assert why in str(e),(label,str(e))
        results[label]=str(e)
    else: raise AssertionError('accepted '+label)
source_ids=note.SOURCES[name]
original=note.read
for path,pin in [*source_ids,(note.BASE+'/manifest.json',note.MANIFEST)]:
    src=R/path
    assert note.sha(original(src))==pin
    with patch.object(note,'read',side_effect=lambda p:original(p)+(b' ' if p==src else b'')):
        refused(src.name,lambda:note.load(name),'untrusted fixture manifest' if path.endswith('.json') else 'source input hash changed')
    assert note.sha(original(src))==pin
changes,_=note.extract(name)
control=[]
for side in ('before','after'):
    rows=note.candidates(changes,side)
    control.append(dict(tool_id=note.TOOL,status='ok',result=dict(ranking=[dict(id=r['id'],source_index=i,rank=i+1,text_sha256=note.sha(r['text'].encode())) for i,r in enumerate(rows)])))
assert note.passages(name,control)==evidence['citations']
for i in (0,1):
    for k,value in [('tool_id','unregistered'),('status','error'),('source_index',1),('rank',2),('id','fake'),('text_sha256','0'*64)]:
        bad=copy.deepcopy(control)
        target=bad[i] if k in bad[i] else bad[i]['result']['ranking'][0]
        target[k]=value
        refused(str(i)+'-'+k,lambda:note.passages(name,bad),'wrong ranker' if k in bad[i] else 'unverified change')
    bad=copy.deepcopy(control)
    bad[i]['result']['ranking'].pop()
    refused(str(i)+'-missing-row',lambda:note.passages(name,bad),'shorter')
assert len(results)==17
check()
doc=dict(utc=datetime.datetime.now(datetime.timezone.utc).isoformat(),revision=rev,command=[sys.executable,'-IB',str(Path(__file__).relative_to(R))],type='unit, mutation in memory, one valid envelope pair, no on-disk input alteration',refused=results)
with (N/('mutations-'+rev[:8]+'.json')).open('x',encoding='utf8') as f:json.dump(doc,f,indent=2)
print('Refused',len(results),'changed inputs or envelopes, control matched')
