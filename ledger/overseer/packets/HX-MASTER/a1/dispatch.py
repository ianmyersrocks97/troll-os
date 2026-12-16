"""W28 task preparation through the existing queue and serial checkout."""
from pathlib import Path
import json,sys,subprocess,os
P=Path(__file__).resolve().parent
L=P.parents[2]
R=Path('D:/hive-work/hx-resume-20261213/integration')
BR='hx/next03-20261213'
ID='W28-NOTES'
W=L/'packets'/ID/'a1'
branch='hive/'+ID+'-a1'
def guard():
    assert Path.cwd()==R and R.resolve()==R and not any(os.path.lexists(d/'STOP') for d in [R,L,P,W])
    assert subprocess.check_output(['git','--no-optional-locks','rev-parse','--show-toplevel'],text=True).strip()==R.as_posix()
    assert subprocess.check_output(['git','--no-optional-locks','branch','--show-current'],text=True).strip()==BR
def ledger(*args,meta=None):
    guard()
    cmd=[sys.executable,'-IB','tools/overseer/queue.py',*args]
    if meta:cmd.extend(['--meta',json.dumps(meta)])
    subprocess.run(cmd,check=True)
criteria=[
 'Accept the frozen A2 comparison request from the Windows Genie controller and reject unknown scopes, pair IDs or instructions. Use the existing Pantheon authority, HIVE store and DBOS workflow on synthetic fixtures. Preserve legacy commands.',
 'Render a deterministic local change list with exact before and after source byte spans. Verify the artifact, editable Markdown and a parsed PDF before publication. Derive a checklist of two selected changes using the same capabilities on two pairs. Handle the oversized pair within bounded input and explicitly report no model summary.',
 'Test fresh-process restart, reopen by ID, idempotency, cancellation and guards on malformed output, changed input, missing consent and untrusted passages. Prove recovery and duplicate controls without enabling any new model, network or GUI effect. Preserve historical failures and separate G1 from this development task.']
paths=['scaffold/workspace/genie.py','scaffold/workspace/test_genie_notes.py','scaffold/runner/genie_notes.py','scaffold/durable/genie_notes.py','reports/W28_NOTES.md']
guard()
if sys.argv[1]=='brief':
    W.mkdir(parents=True)
    (W/'criteria.json').write_bytes((json.dumps(dict(id=ID,criteria=criteria,runtime=True),indent=2)+'\n').encode())
    (W/'.gitattributes').write_bytes(b'* -text\n*.diff -diff\n')
    (W/'brief.md').write_bytes(('# W28-NOTES a1\n\nEXTEND W28 after the failure in ../../HX-MASTER/a1/red.json. The fixture manifest SHA-256 is bd0cc7c5c58a17809a42ef633545635dd7b087bd4b7dbb3ecf30eac8979b67be. This task addresses the Windows typed connection. G1 still requires an admitted live model and the full fault matrix.\n\n'+'\n\n'.join(criteria)+'\n\nOnly edit '+', '.join(paths)+'. Use the exact W28 Python with -IB. No external services, GPU, drivers, secrets, publishing, effects outside the profile, real documents, evaluation cases, answer keys or owner edits. Never change an existing verifier, gate, policy or test. Leave the pinned Linux payload intact. Parent handles the ledger and independent review.\n').encode())
elif sys.argv[1]=='dispatch':
    assert json.loads((W/'criteria.json').read_bytes())['criteria']==criteria
    q=json.loads((L/'QUEUE.json').read_bytes())
    assert not any(t['id']==ID or t['state']=='DISPATCHED' for t in q['tasks'])
    ledger('mode','ACTIVE','--blocker','Master prompt local development. W28 typed route, P0 and independent prep evidence only.')
    ledger('split','W23',meta=dict(id=ID,title='A2 typed Windows comparison and checklist via W28',touches=paths,criteria=criteria))
    ledger('set',ID,'DISPATCHED','--evidence',str((W/'brief.md').relative_to(R).as_posix()),meta=dict(attempt=1,worktree=str(R),branch=branch,builder_family='codex',acceptance=criteria,runtime=True))
else:raise ValueError('use brief or dispatch')
