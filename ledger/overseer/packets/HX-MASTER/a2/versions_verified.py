"""Cross-check every interpreter correction and command against the original receipt groups."""
from pathlib import Path
import hashlib,base64,sys,collections
sys.path.insert(0,str(Path(__file__).resolve().parent))
from checkpoint import *
guard()
a=P.parent/'a1'
baseline=read(a/'baseline-complete.json')
post=read(a/'post-summary.json')
final=read(P/(sys.argv[1]+'.json'))
pins=read(L/'packets/W28/a1/wheel.json')[0]
assert sha(Path(pins['base_python']))==pins['base_sha256']
assert sha(Path(pins['python']))==pins['sha256']
def key(row):return (tuple(tuple(x) for x in row['refs'] if x[0] not in ('W23-REPLAY','W24-REPLAY')),tuple(row['command'][1:]))
def index(data):
    rows={key(g[-1]):g[-1] for g in data['runs']}
    assert len(rows)==len(data['runs'])==146 and sum(len(row['refs']) for row in rows.values())==(165 if data is final else 159)
    return rows
b,c,f=map(index,(baseline,post,final))
assert b.keys()==c.keys()==f.keys()
aliases=[]
for row in f.values():
    for ref in row['refs']:
        if ref[0] not in ('W23-REPLAY','W24-REPLAY'):continue
        prior,script={'W23-REPLAY':('W23-EVIDENCE','check_release_readiness'),'W24-REPLAY':('W24-STAGE','check_staged_release')}[ref[0]]
        assert [prior,ref[1]] in row['refs'] and row['command'][-2:]==['tools/'+script+'.py',ref[1]]
        aliases.append(dict(ref=ref,existing=[prior,ref[1]],command=row['command'],pointer=row['pointer']))
for role in ('W23-REPLAY','W24-REPLAY'):
    assert sorted(x['ref'][1] for x in aliases if x['ref'][0]==role)==['contract','security','test']
def verify(base,row):
    file,line=row['pointer'].split('#L')
    path=base/file
    assert path.resolve()==path and path.parent==base
    raw=json.loads(path.read_bytes().splitlines()[int(line)-1])
    assert all(raw[k]==v for k,v in row.items() if k!='pointer')
    assert hashlib.sha256(base64.b64decode(raw['log'],validate=True)).hexdigest()==row['sha256']
for k in f:
    assert Path(b[k]['command'][0])==Path(c[k]['command'][0])==Path(f[k]['command'][0])
    assert b[k]['exit']==c[k]['exit']==0
    for base,rec in ((a,b[k]),(a,c[k]),(P,f[k])):verify(base,rec)
rows=[]
for mismatch in baseline['wrong_interpreter']:
    verify(a,mismatch)
    k=key(mismatch)
    assert Path(mismatch['command'][0])!=Path(f[k]['command'][0])
    rows.append(dict(refs=mismatch['refs'],excluded=mismatch['pointer'],wrong=mismatch['command'][0],
                  corrected=b[k]['pointer'],post=c[k]['pointer'],current=f[k]['pointer'],exit=f[k]['exit'],command=f[k]['command']))
assert len(rows)==80 and len({r['excluded'] for r in rows})==80
print(len(rows),final['counts'])
publish(P/(sys.argv[1]+'-interpreters.json'),dict(head=git('rev-parse','HEAD'),counts=final['counts'],unchanged_unique_commands=146,original_exclusions=len(rows),original_references=159,additional_references=aliases,crosswalk=rows))
