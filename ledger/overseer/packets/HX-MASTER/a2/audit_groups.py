"""Match the original group identities and interpreter pins. Never execute an evidence command."""
import json,sys,base64,hashlib,collections,re
from pathlib import Path
p=Path(__file__).resolve().parent
assert Path.cwd()==p.parents[4] and not any((d/'STOP').exists() for d in (p,p.parents[2],Path.cwd()))
pins=json.loads((p.parents[1]/'W28/a1/wheel.json').read_bytes())[0]
def command(c):
    exe=pins['base_python'] if c[0]=='python' else c[0]
    return tuple([exe.replace(chr(92),'/'),*c[1:]])
groups={}
for f in sorted(p.parents[1].glob('W*/a*/integration.json')):
    d=json.loads(f.read_bytes())
    if not re.match(r'W(0\d|1\d|2[0-7])(?:-|$)',d['id']):continue
    for key in ['test','contract','security']:
        groups[(d['id'],key)]=command(d['after'][key]['command'])
wanted=set(groups.values())
runs=collections.defaultdict(list)
wrong=[]
for source in sys.argv[2:]:
    for line,b in enumerate((p/(source+'.jsonl')).read_bytes().splitlines(),1):
        r=json.loads(b)
        assert hashlib.sha256(base64.b64decode(r.pop('log'),validate=True)).hexdigest()==r['sha256']
        r.update(pointer=source+'.jsonl#L'+str(line))
        c=command(r['command'])
        if c not in wanted:
            wrong.append(r)
            continue
        assert {tuple(ref) for ref in r['refs']}=={ref for ref in groups if groups[ref]==c}
        runs[c].append(r)
for vals in runs.values():vals.sort(key=lambda r:r['utc'])
missing=sorted(wanted-set(runs))
failed=[v[-1] for v in runs.values() if v[-1]['exit']]
brief=dict(expected=len(wanted),references=len(groups),captured=len(runs),pass_count=len(runs)-len(failed),failed=len(failed),unrun=len(missing),excluded_interpreter_attempts=len(wrong))
print(brief)
print('failed',[(r['refs'][0],r['exit']) for r in failed])
print('unrun',sorted(set(k[0] for k,v in groups.items() if v in missing)))
if sys.argv[1]!='-':
    out=dict(counts=brief,missing=missing,failed=failed,runs=list(runs.values()),wrong_interpreter=wrong)
    with (p/(sys.argv[1]+'.json')).open('x',encoding='utf8') as f:json.dump(out,f,indent=2)
sys.exit(int(bool(missing or failed)))
