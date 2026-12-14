"""Exercise the same synthetic verdict path against incumbent and reviewed runner.

The fixture classes and temporary test directory are from the reviewed commit.
No Git repositories are created. Configuration and routing use test identities.
"""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import unittest

root = Path.cwd()
rel = 'scaffold/runner/test_harness_adapter.py'
src = subprocess.check_output(['git','--no-optional-locks','show',
    'ba8d6b7e7f916c301e4aea85c58014efa8d7cd83:' + rel])
assert __debug__ and hashlib.sha256(src).hexdigest() == '94023873f80b0cf8fadd7b5fff119c4a464e95006f6a38f2828ae2ca92fb9099'
ctx = {'__name__':'verified_fixture', '__file__':str(root/rel)}
exec(compile(src,rel,'exec'),ctx)
child = r"""import json, pathlib, re, sys
prompt = sys.stdin.read()
assert 'prompt-canary' in prompt
effect = pathlib.Path('effects.log')
mode = sys.argv[1]
if mode == 'build':
    with effect.open('x') as f:
        f.write('build\n')
else:
    assert mode == 'review' and 'independent verifier' in prompt
    record = json.loads(re.findall(r'\{"work_id":.*?\}',prompt)[-1])
    assert record['work_id'] == 'HX-FIXTURE'
    assert effect.read_text() == 'build\n'
    record['evidence'] = ['Verified exactly one local fixture build marker']
    with effect.open('a') as f:
        f.write('review\n')
    with pathlib.Path('.hive/HX-FIXTURE.verdict.json').open('x') as f:
        json.dump(record,f)
"""
ctx['CHILD'] = child.replace('{','{{').replace('}','}}')
# The runner expands template braces before calling Popen.
original_launch = ctx['Boundary'].launch
class Compare(ctx['Boundary']):
    def launch(self, argv, **kw):
        with ctx['patch'].dict(ctx, CHILD=child):
            return original_launch(self, argv, **kw)
    def test_roundtrip(self):
        r = self.order()
        self.check_receipt(r)
        self.assertEqual(self.effects(),['build','review'])
        self.assertEqual([c.returncode for c in self.children],[0,0])
        self.assertEqual(r['status_reason'],'fresh explicit verifier verdict')
        self.assertEqual(r['status'],'PASS')
        self.assertEqual([s['role'] for s in r['steps']],['builder','verifier'])
        stages = [[e['event'] for e in s.get('events',[])] for s in r['steps']]
        if sys.argv[1] == 'integrated':
            self.assertEqual(stages, [['start','finish'],['start','finish']])
        else:
            self.assertEqual(stages, [[],[]])
        print(json.dumps(dict(phase=sys.argv[1],reason=r['status_reason'],events=stages,
                              children=len(self.children),effects=self.effects(),usage=r['usage'])))
result=unittest.TextTestRunner().run(Compare('test_roundtrip'))
sys.exit(not result.wasSuccessful())
