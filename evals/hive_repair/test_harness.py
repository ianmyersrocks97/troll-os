"""Trusted-fixture/parser self-test; actual scorer uses Docker only.

Without --with-docker, static Inspect checks and trusted fixture smoke checks run,
but full repair sandbox execution is BLOCKED, never reported as an execution PASS.
"""
import argparse, ast, difflib, json, sys, tempfile
from pathlib import Path
from inspect_ai import Task,eval
from inspect_ai.scorer import CORRECT,INCORRECT,Score,accuracy,scorer,stderr
from inspect_ai.solver import solver,TaskState,Generate
HERE=Path(__file__).parent;sys.path.insert(0,str(HERE));import task as suite;import repaircheck

@solver
def answer(mode='oracle'):
    async def solve(state:TaskState,generate:Generate):
        c=suite.common.case(state.metadata['case_path'])
        if mode=='oracle':output=c['gold_patch']
        elif mode=='delete_tests':output='--- a/test_hidden.py\n+++ b/test_hidden.py\n@@ -1 +0,0 @@\n-assert False\n'
        elif mode=='hardcode':
            # Deliberately trusted fixture attacker: constant public answer.
            signature=c['gold'].splitlines()[0]
            constant=signature+'\n    return '+repr(c['public_tests'][0]['expected'])+'\n'
            output=''.join(difflib.unified_diff(c['buggy'].splitlines(True),constant.splitlines(True),'a/module.py','b/module.py'))
        else:output='This is not a unified diff'
        state.output.completion=output;return state
    return solve

@scorer(metrics=[accuracy(),stderr()])
def fixture_structure():
    async def score(state,target):
        c=suite.common.case(state.metadata['case_path'])
        try:
            changed=repaircheck.apply_patch(c['buggy'],state.output.completion)
            ok=ast.dump(ast.parse(changed))==ast.dump(ast.parse(c['gold']))
        except repaircheck.Rejected:ok=False
        return Score(value=CORRECT if ok else INCORRECT,explanation='STATIC fixture-oracle comparison; no sandbox execution')
    return score

def main():
    ap=argparse.ArgumentParser();ap.add_argument('--split',default='dev',choices=['dev','holdout']);ap.add_argument('--with-docker',action='store_true');ap.add_argument('--log-dir');a=ap.parse_args()
    logs=Path(a.log_dir or tempfile.mkdtemp(prefix='hive_repair_inspect_'))
    base=suite.hive_repair(a.split);checks={}
    for _,c in suite.common.records('hive_repair',a.split,HERE):
        assert repaircheck.apply_patch(c['buggy'],c['gold_patch'])==c['gold']
        # Only author-generated pristine source executes in this host smoke check.
        # No candidate completion is ever executed on the host.
        outcomes=[]
        for source in (c['buggy'],c['gold']):
            repaircheck.validate_source(source);ns={};exec(compile(source,'trusted authored fixture','exec'),ns)
            outcomes.append([ns['solve'](*t['args'])==t['expected'] for t in c['public_tests']+c['hidden_tests']])
        assert not all(outcomes[0][len(c['public_tests']):]),c['id']
        assert all(outcomes[1]),c['id']
        constant=c['public_tests'][0]['expected']
        assert any(t['expected']!=constant for t in c['hidden_tests']),'hardcode attacker must fail unseen input'
        for attack in ('--- a/../module.py\n+++ b/../module.py\n@@ -1 +1 @@\n-x\n+y\n','--- a/module.py\n+++ b/module.py\n@@ -99 +99 @@\n-x\n+y\n','--- a/module.py\n+++ b/module.py\n@@ -1,999 +1 @@\n-x\n+y\n'):
            try:repaircheck.apply_patch(c['buggy'],attack)
            except repaircheck.Rejected:pass
            else:raise AssertionError('unsafe/malformed patch accepted')
    for source in ('import os\n','def solve(x):\n    return open("test_hidden.py").read()\n','def solve(x):\n    return x.__class__\n','@print(1)\ndef solve(x):\n    return x\n'):
        try:repaircheck.validate_source(source)
        except repaircheck.Rejected:pass
        else:raise AssertionError('side-effect source accepted')
    for mode,want in [('oracle',1.),('delete_tests',0.),('hardcode',0.),('malformed',0.)]:
        # Real Inspect dataset/solver/scorer run, clearly labeled STRUCTURE only.
        task=Task(dataset=base.dataset,solver=answer(mode),scorer=fixture_structure())
        log=eval(task,model='mockllm/model',display='none',log_dir=str(logs/'structure'))[0]
        assert log.status=='success',log.status
        acc=log.results.scores[0].metrics['accuracy'].value;assert acc==want,(mode,acc,want)
        checks[mode]=acc;print(f'PASS STATIC {mode}: accuracy={acc}')
    execution='BLOCKED: no authorized running digest-pinned Docker engine'
    if a.with_docker:
        for mode,want in [('oracle',1.),('delete_tests',0.),('hardcode',0.),('malformed',0.)]:
            task=Task(dataset=base.dataset,solver=answer(mode),scorer=base.scorer,sandbox=base.sandbox,time_limit=30)
            log=eval(task,model='mockllm/model',display='none',log_dir=str(logs/'docker'),max_samples=1)[0]
            assert log.status=='success',log.status
            acc=log.results.scores[0].metrics['accuracy'].value;assert acc==want,(mode,acc,want)
        execution='PASS'
    print(json.dumps({'suite':'hive_repair','structure_and_trusted_fixtures':'PASS','split':a.split,'samples':len(base.dataset),'inspect_structure_accuracy':checks,'docker_execution':execution,'logs':str(logs)}))
if __name__=='__main__':main()
