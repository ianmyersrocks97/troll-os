"""HI-01 offline runner boundary. No Git operations, live lanes or external packages."""
import datetime as dt
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
PACKET = HERE.parents[1] / 'ledger/overseer/packets/HI-01/a1'
sys.path.insert(0, str(HERE))
with patch.dict(sys.modules, yaml=SimpleNamespace(safe_load=json.loads)):
    import run_workorder as runner

WID = 'HX-FIXTURE'
CHILD = """import pathlib,sys,time
assert 'prompt-canary' in sys.stdin.read()
with pathlib.Path('effects.log').open('a') as f:
    print(sys.argv[1], file=f)
print('fixture',flush=True)
if sys.argv[1]=='sleep':time.sleep(15);sys.exit(87)
if sys.argv[1]=='fail':sys.exit(3)
"""


def artifact(path, data=b''):
    path.parent.mkdir(exist_ok=True)
    with path.open('xb') as f:
        f.write(data)
    return dict(path=str(path), bytes=len(data), sha256=hashlib.sha256(data).hexdigest())


def fake_builder(argv, cwd, env, prompt, stdout, stderr, seconds, guard):
    assert guard() is None and 0 < seconds <= 5
    return dict(exit_code=0, stop_reason=None, elapsed_seconds=0.01,
                stdout=artifact(stdout, b'{}'), stderr=artifact(stderr), tree_control='fixture')


def fake_reviewer(argv, cwd, env, prompt, stdout, stderr, seconds, guard):
    assert 'independent verifier' in prompt and guard() is None
    return dict(exit_code=9, stop_reason=None, elapsed_seconds=0.02,
                stdout=artifact(stdout), stderr=artifact(stderr, b'error'), tree_control='fixture')


class Boundary(unittest.TestCase):
    def setUp(self):
        self.assertTrue(PACKET.resolve().is_relative_to(HERE.parents[1]))
        self.base = Path(self.enterContext(tempfile.TemporaryDirectory(dir=PACKET)))
        self.repo = self.base / 'main'
        self.out = self.base / 'receipts'
        self.wo = self.base / 'order.md'
        self.config = self.base / 'test.json'
        self.wo.write_text(f'work_id: {WID}\nprompt-canary\n')
        (self.repo / '.git').mkdir(parents=True)
        self.wt = None
        self.children = []
        self.enterContext(patch.dict(sys.modules, run_workorder=runner))
        self.enterContext(patch.object(runner, 'snapshot', return_value=dict(head='fixture')))
        self.enterContext(patch.object(runner, 'git', self.git))
        self.enterContext(patch.object(subprocess, 'Popen', self.launch))
        self.enterContext(patch.dict(os.environ, OPENAI_API_KEY='env-canary'))

    def git(self, repo, *args):
        if args == ('rev-parse', '--show-toplevel'):
            return str(self.repo)
        if args[:3] == ('worktree', 'add', '-b'):
            self.wt = Path(args[4])
            self.assertEqual(self.wt.parent, self.base / 'hive-worktrees')
            (self.wt / '.git').mkdir(parents=True)
            return ''
        self.assertEqual((repo, args[0]), (self.wt, 'status'))
        return '?? effects.log\n' if self.effects() else ''

    def launch(self, argv, _popen=subprocess.Popen, **kw):
        self.assertEqual(argv[:-1], [sys.executable, '-IB', '-c', CHILD])
        self.assertIn(argv[-1], ('build', 'review', 'sleep', 'fail'))
        self.assertEqual(Path(kw['cwd']), self.wt)
        self.assertNotIn('OPENAI_API_KEY', kw['env'])
        if os.name == 'nt':
            self.assertTrue(kw['creationflags'] & subprocess.CREATE_NO_WINDOW)
        child = _popen(argv, **kw)
        self.children.append(child)
        return child

    def effects(self):
        path = self.wt / 'effects.log'
        return path.read_text().splitlines() if path.exists() else []

    def order(self, mode='build', *, change=None, allow=True, **kw):
        def executor(family, action):
            return {'family': family, 'class': 'A', 'stdin': True, 'test_only': True,
                    'cmd': [sys.executable, '-IB', '-c', CHILD, action]}
        cfg = dict(executors={'b': executor('one', mode), 'v': executor('two', 'review')},
                   lanes={'FIXTURE': dict(builder='b', verifier='v')},
                   limits=dict(wall_clock_max_min=1))
        cfg['executors']['b'].update(change or {})
        self.config.write_text(json.dumps(cfg))
        return runner.run_order(self.repo, self.wo, 'FIXTURE', self.config, self.out,
                                allow_test=allow, seconds=kw.pop('seconds', 5), **kw)

    def check_receipt(self, record):
        self.assertEqual(runner.attempt_count(self.out, WID), 1)
        receipt, = self.out.glob(f'{WID}-*.json')
        self.assertEqual(json.loads(receipt.read_text()), record)
        self.assertFalse(list((self.out / 'recovered').glob('*.json')))
        self.assertNotIn('canary', json.dumps(record))
        self.assertIsNone(record['usage']['input_tokens'])
        self.assertIsNone(record['usage']['output_tokens'])
        self.assertTrue(all(p.returncode is not None for p in self.children))

    def test_contract(self):
        with patch.object(runner, 'owned_run', side_effect=lambda *a: (
                fake_builder if a[0][-1] == 'build' else fake_reviewer)(*a)) as process:
            record = self.order()
        self.assertEqual((process.call_count, record['status']), (2, 'FAIL'))
        ids = set()
        for step, role, family, state in zip(record['steps'], ('builder', 'verifier'),
                ('one', 'two'), ('WAITING_VERIFICATION', 'FAILED'), strict=True):
            start, finish = step['events']
            self.assertEqual((start['event'], finish['event'], finish['state']), ('start', 'finish', state))
            for i, event in enumerate((start, finish), 1):
                self.assertEqual((event['work_id'], event['attempt_id']), (WID, record['run_id']))
                self.assertEqual(event['run_id'], record['run_id'] + '-' + role)
                self.assertEqual((event['role'], event['family'], event['sequence']), (role, family, i))
                self.assertEqual(dt.datetime.fromisoformat(event['utc']).utcoffset(), dt.timedelta())
                self.assertNotIn(event['event_id'], ids)
                ids.add(event['event_id'])
        self.check_receipt(record)

    def test_security(self):
        for change in ({'family': 'two'}, {'family': ''}, {'class': 'B'}, {'enabled': False}, {'stdin': False}):
            with self.assertRaises(ValueError):
                self.order(change=change)
        with self.assertRaises(ValueError):
            self.order(allow=False)
        for budget in (0, -1, float('inf'), float('nan')):
            with self.assertRaises(ValueError):
                self.order(seconds=budget)
        self.assertIsNone(self.wt)
        self.assertEqual(self.order(guard=lambda: 'END_WINDOW')['status_reason'], 'END_WINDOW')
        with patch.object(runner, 'child_env', return_value={'OTEL_RESOURCE_ATTRIBUTES': 'wrong-run'}):
            self.assertEqual(self.order()['status'], 'FAIL')
        self.assertFalse(self.children)

    def test_security_forged_completion(self):
        def forged(*args):
            return dict(fake_builder(*args), family='two', status='PASS', events=['prompt-canary'])
        with patch.object(runner, 'owned_run', side_effect=forged) as process:
            record = self.order()
        self.assertEqual((process.call_count, record['status'], record['steps']), (1, 'FAIL', []))
        self.check_receipt(record)

    def test_security_guard_cannot_be_ignored(self):
        def ignores_guard(*args):
            guard = args[-1]
            self.assertEqual(guard(), 'END_WINDOW')
            return fake_builder(*args[:-1], lambda: None)
        with patch.object(runner, 'owned_run', side_effect=ignores_guard) as process:
            record = self.order(guard=iter([None, 'END_WINDOW']).__next__)
        self.assertEqual((process.call_count, record['status'], record['steps']), (1, 'FAIL', []))
        self.check_receipt(record)

    def test_fallback(self):
        record = self.order()
        self.assertEqual(self.effects(), ['build', 'review'])
        self.assertEqual([p.returncode for p in self.children], [0, 0])
        self.assertEqual((record['status'], record['status_reason']), ('FAIL', 'missing verifier verdict'))
        for step in record['steps']:
            start, finish = step['events']
            self.assertEqual((start['provider'], finish['state']), ('direct', 'WAITING_VERIFICATION'))
            self.assertEqual(finish['artifacts']['stdout'], runner.digest(step['stdout']['path']))
        self.check_receipt(record)

    def test_no_duplicate_effects_cancel(self):
        def guard():
            if self.effects():
                self.cancelled_at = time.monotonic()
                return 'PAUSED_USER_ACTIVITY'
        record = self.order('sleep', guard=guard)
        teardown = time.monotonic() - self.cancelled_at
        self.assertEqual((record['status'], record['status_reason']), ('BLOCKED', 'PAUSED_USER_ACTIVITY'))
        self.assertLess(teardown, 5)
        self.assertEqual(self.effects(), ['sleep'])
        child, = self.children
        # Windows kill-on-close can yield exit code 0. A natural exit yields 87.
        self.assertNotEqual(child.returncode, 87)
        step, = record['steps']
        self.assertEqual([e['event'] for e in step['events']], ['start', 'cancel', 'finish'])
        self.assertEqual(step['events'][-1]['state'], 'CANCELLED')
        self.check_receipt(record)
        print(json.dumps(dict(events=step['events'], usage=record['usage'],
                              cancel_to_receipt_seconds=round(teardown, 4))))

    def test_no_duplicate_effects_timeout(self):
        record = self.order('sleep', seconds=1.5)
        self.assertEqual((record['status'], record['status_reason']), ('BLOCKED', 'TIME_LIMIT'))
        self.assertEqual((len(self.children), self.effects()), (1, ['sleep']))
        self.check_receipt(record)

    def test_no_duplicate_effects_failure(self):
        record = self.order('fail')
        self.assertEqual((record['status'], self.effects()), ('FAIL', ['fail']))
        self.assertEqual([p.returncode for p in self.children], [3])
        self.check_receipt(record)

    def test_no_duplicate_receipts(self):
        def lost(*args, process=runner.owned_run):
            process(*args)
            raise TimeoutError('prompt-canary')
        with patch.object(runner, 'owned_run', side_effect=lost) as process:
            record = self.order(queue_night='fixture')
        self.assertEqual((process.call_count, self.effects(), record['status']), (1, ['build'], 'FAIL'))
        self.assertEqual(record['errors'], [dict(stage='execution', error='TimeoutError')])
        self.assertEqual(runner.queue_progress(self.out, 'fixture'), ([runner.queue_event(record)], 1))
        self.check_receipt(record)

    def test_no_duplicate_receipts_attempt_replay(self):
        attempt_id = '1' * 32
        start = self.out / 'attempts' / WID / f'{attempt_id}.json'
        runner.dump(start, dict(run_id=attempt_id, status='BLOCKED'))
        with patch.object(runner.uuid, 'uuid4', return_value=SimpleNamespace(hex=attempt_id)):
            with self.assertRaises(FileExistsError):
                self.order()
        self.assertIsNone(self.wt)
        self.assertFalse(self.children)
        self.assertEqual(runner.attempt_count(self.out, WID), 1)
        self.assertFalse(list(self.out.glob('*.json')))

    def test_no_duplicate_receipts_incomplete_attempt(self):
        original = runner.dump
        def loss(path, value):
            if 'attempts' not in path.parts:
                raise OSError('fixture')
            original(path, value)
        with patch.object(runner, 'dump', side_effect=loss), self.assertRaises(runner.AttemptWriteError):
            self.order('fail', queue_night='fixture')
        events, _ = runner.queue_progress(self.out, 'fixture')
        self.assertFalse(runner.queue_eligible(self.wo, events))
        self.assertEqual((len(events), self.effects(), runner.attempt_count(self.out, WID)), (1, ['fail'], 1))
        self.assertFalse(list(self.out.glob('*.json')))


if __name__ == '__main__':
    mode, = sys.argv[1:] or ['test']
    if mode not in ('test', 'contract', 'security', 'fallback', 'no_duplicate_effects', 'no_duplicate_receipts'):
        raise SystemExit(2)
    loader = unittest.TestLoader()
    loader.testMethodPrefix = 'test' if mode == 'test' else 'test_' + mode
    suite = loader.loadTestsFromTestCase(Boundary)
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    raise SystemExit(0 if result.testsRun and result.wasSuccessful() else 1)
