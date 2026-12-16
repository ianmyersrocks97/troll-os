"""Session 15 serial dispatch through queue.py only. No automatic merge or launch."""
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent))
from checkpoint import *
BR='hx/next03-20261213'
PY=Path('D:/Plans/hexGenieOS/runtime/python-no-build-s0-02-fix/Scripts/python.exe')
def queue(*args,meta=None):
    guard()
    assert git('branch','--show-current')==BR and sha(PY)==read(P.parent/'a1/integrity.json')['interpreter']
    cmd=[str(PY),'-IB','tools/overseer/queue.py',*args]
    if meta is not None:cmd+=['--meta',json.dumps(meta)]
    result=subprocess.run(cmd,cwd=R,env=dict(os.environ,GIT_OPTIONAL_LOCKS='0'),capture_output=True)
    if result.returncode:raise ValueError(result.stderr.decode()[-420:])
    return result.stdout.decode()
def dispatch(parent,task,title,criteria,paths,runtime):
    guard()
    assert git('branch','--show-current')==BR
    packet=L/'packets'/task/'a1'
    branch=f'hive/{task}-a1'
    assert not packet.exists() and packet.resolve()==packet and not git('branch','--list',branch)
    assert not read(L/'summary.json')['running'] and not git('status','--porcelain','--','scaffold','tools')
    packet.mkdir(parents=True)
    publish(packet/'criteria.json',dict(id=task,criteria=criteria,runtime=runtime))
    brief=packet/'brief.md'
    brief.write_text('# '+task+' | '+title+'\n\nEXTEND in the I-02 serial checkout at '+str(R)+' on '+branch+'.\n\n'+'\n\n'.join(criteria)+'\n\nOnly edit '+', '.join(paths)+'. No new providers, real documents, desktop access, network beyond synthetic loopback denial probes, inherited secrets, system settings, owner writes, installed software changes or model loads. All resources disposable. Stop on STOP. Preserve prior attempts. Independent Claude review after the exact Codex build.\n',encoding='utf8')
    (packet/'.gitattributes').write_bytes(b'* -text\n*.diff -diff\n')
    if read(L/'QUEUE.json')['execution']!='ACTIVE':
        queue('mode','ACTIVE','--blocker','Session 15 local-only campaign. W31 isolation and W28 real CPU prerequisites first.')
    queue('split',parent,meta=dict(id=task,title=title,touches=paths,criteria=criteria))
    print(queue('set',task,'DISPATCHED','--evidence',brief.relative_to(R).as_posix(),meta=dict(attempt=1,worktree=str(R),branch=branch,builder_family='codex',acceptance=criteria,runtime=runtime)))
    advance(task,'DISPATCHED','Serial lease from '+parent+'. Exact build and reviewer required.',criteria,[brief,packet/'criteria.json',P/'controller-c.json',P/'admission-a.json'],f'git switch -c {branch}','Serial build after the local ledger commit',allowed=paths+[packet.relative_to(R).as_posix(),P.relative_to(R).as_posix(),'runtime/hx15-*'])
if __name__=='__main__':
    dispatch('W07','W31-BOX','Windows disposable AppContainer denial and cancellation controls for the CPU route',[
        'Locate the Session 14 WinError 2 by operation. Launch only a synthetic probe under a verified zero-capability AppContainer in a one-process memory-limited kill-on-close Job Object with an explicit environment.',
        'Test readable input, outside read and write denial and TCP loopback denial separately. Compare against reachable positive controls. No user documents or provider credentials. Report only observed enforcement.',
        'Prove prompt cancellation of a running probe and cleanup. Fail closed on invalid scope and unavailable controls. Verify repeat launches leave no duplicate outputs, receipts or profiles. No model admission or host policy change.'
    ],['tools/windows_isolation.py','tools/WindowsIsolationProbe.cs','tools/test_windows_isolation.py'],True)
