"""Open regression. A successful fixture request must produce a HIVE job."""
from pathlib import Path
import json,sys,os
p=Path(__file__).resolve().parent
assert Path.cwd()==Path('D:/hive-work/hx-resume-20261213/integration')
assert not any(os.path.lexists(d/'STOP') for d in [p,p.parents[2],Path.cwd()])
sys.path.insert(0,str(Path.cwd()/'scaffold/workspace'))
from test_genie import profile,invoke
q=json.loads((p/'fixtures/manifest.json').read_bytes())['question']
with profile() as home:
    result=invoke(home,'ask','harbor',q)
    assert result['job'].startswith('wo-') and not result['duplicate']
    print(result['job'])
