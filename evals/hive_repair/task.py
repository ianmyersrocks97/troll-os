"""HIVE-173: patch pure-function Python packages inside a pinned Docker sandbox."""
import json, os, sys
from pathlib import Path
from inspect_ai import Task, task
from inspect_ai.dataset import MemoryDataset, Sample
from inspect_ai.scorer import CORRECT, INCORRECT, Score, Target, accuracy, scorer, stderr
from inspect_ai.solver import TaskState, generate, system_message
from inspect_ai.util import sandbox
HERE=Path(__file__).parent
sys.path.insert(0,str(HERE.parent)); import common
sys.path.insert(0,str(HERE)); import repaircheck

@scorer(metrics=[accuracy(),stderr()])
def pristine_tests_pass():
    async def score(state:TaskState,target:Target):
        c=common.case(state.metadata['case_path'])
        try: patched=repaircheck.apply_patch(c['buggy'],state.output.completion)
        except repaircheck.Rejected as e: return Score(value=INCORRECT,explanation=str(e))
        sb=sandbox()
        # Establish that hidden tests catch the original, on an uncontaminated copy.
        await sb.write_file('/workspace/module.py',c['buggy'])
        await sb.write_file('/workspace/test_hidden.py',repaircheck.test_script(c['hidden_tests']))
        original=await sb.exec(['python','-B','-I','-c',"import sys; sys.path.insert(0,'/workspace'); exec(open('/workspace/test_hidden.py').read())"],timeout=5)
        if original.returncode==0: return Score(value=INCORRECT,explanation='invalid fixture: original passed hidden tests')
        await sb.write_file('/workspace/module.py',patched)
        # Recreate both test files from trusted records after applying source patch.
        await sb.write_file('/workspace/test_public.py',repaircheck.test_script(c['public_tests']))
        await sb.write_file('/workspace/test_hidden.py',repaircheck.test_script(c['hidden_tests']))
        for name in ('test_public.py','test_hidden.py'):
            result=await sb.exec(['python','-B','-I','-c',f"import sys; sys.path.insert(0,'/workspace'); exec(open('/workspace/{name}').read())"],timeout=5)
            if result.returncode!=0: return Score(value=INCORRECT,explanation='pristine '+name+' failed')
        return Score(value=CORRECT,explanation='original failed; patched source passed pristine full tests')
    return score

@task
def hive_repair(split:str='dev'):
    samples=[]
    for path,c in common.records('hive_repair',split,HERE):
        prompt=f"Fix one seeded bug. {c['description']}\nmodule.py:\n```python\n{c['buggy']}```\nPublic tests:\n{repaircheck.test_script(c['public_tests'])}"
        samples.append(Sample(id=c['id'],input=prompt,target='',metadata={'case_path':str(path)}))
    return Task(dataset=MemoryDataset(samples,name='hive_repair_'+split),solver=[system_message('Return only a unified diff for a/module.py to b/module.py. Keep pure functions; no imports, I/O or test edits.'),generate()],scorer=pristine_tests_pass(),sandbox=('docker',str(HERE/'compose.yaml')),time_limit=30)
