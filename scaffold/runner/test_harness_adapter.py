"""HI-01 offline runner boundary. No Git operations, live lanes or external packages."""
import collections
import contextlib
import ctypes
import datetime as dt
import hashlib
import json
import os
from pathlib import Path
import shutil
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
    import processes  # the module run_workorder bound owned_run from (patch.dict drops it from sys.modules afterwards)

REAL_POPEN = subprocess.Popen
REAL_KERNEL = getattr(processes, '_kernel', None)
WID = 'HX-FIXTURE'
CHILD = """import pathlib,sys,time
assert 'prompt-canary' in sys.stdin.read()
with pathlib.Path('effects.log').open('a') as f:
    print(sys.argv[1], file=f)
print('fixture',flush=True)
if sys.argv[1]=='sleep':time.sleep(15);sys.exit(87)
if sys.argv[1]=='fail':sys.exit(3)
"""


def pid_exited(pid):
    """True once `pid` is gone. SYNCHRONIZE only; an exited process either cannot be opened or is signalled."""
    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    kernel.OpenProcess.restype = ctypes.c_void_p
    kernel.OpenProcess.argtypes = [ctypes.c_uint32, ctypes.c_int, ctypes.c_uint32]
    kernel.WaitForSingleObject.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
    kernel.CloseHandle.argtypes = [ctypes.c_void_p]
    handle = kernel.OpenProcess(0x100000, 0, pid)
    if not handle:
        return True
    try:
        return kernel.WaitForSingleObject(handle, 0) == 0
    finally:
        kernel.CloseHandle(handle)


class Kernel:
    """The real kernel32 with chosen calls replaced (`over`), counting every call in `calls`. The seam for teardown faults."""

    def __init__(self, **over):
        self.real, self.over, self.calls = REAL_KERNEL(), over, collections.Counter()

    def __getattr__(self, name):
        fn = self.over.get(name) or getattr(self.real, name)

        def call(*args):
            self.calls[name] += 1
            return fn(*args)
        return call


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
        # 60 s is the product cap (wall_clock_max_min=1). The budget covers child start-up and is shared by
        # builder and verifier; a loaded machine took up to 6 s to start one python child, so only the
        # tests that are about the limit pass a small one.
        return runner.run_order(self.repo, self.wo, 'FIXTURE', self.config, self.out,
                                allow_test=allow, seconds=kw.pop('seconds', 60), **kw)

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
            record = self.order(seconds=5)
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
        # Cancel-to-receipt covers the guard poll (0.2 s), tree teardown (deadline processes.TEARDOWN_SECONDS) and the
        # runner's own post-processing (git status etc.), which is slow on a loaded machine. The 15 s child sleep is
        # separately ruled out below (exit code 87 = it ran to its natural end), so this bound only caps teardown.
        self.assertLess(teardown, processes.TEARDOWN_SECONDS + 10)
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

    def ready_clock(self, bound=60):
        """Monotonic clock for owned_run that starts counting once the child has done its effect.

        owned_run counts its limit from spawn, so child start-up is part of it (see
        test_time_limit_counts_from_spawn). Start-up here is 0.2 s normally but up to 6 s on a loaded
        machine, so a short limit can expire before the child has done anything. This test is about
        what happens after the limit, so it starts the clock at the child's first effect. If the child
        never gets ready the clock runs anyway after `bound` seconds, so the test fails.
        Returns (clock, ready) where ready[0] is the real time the clock started.
        """
        begin, ready = time.monotonic(), []

        def monotonic():
            now = time.monotonic()
            if not ready and (self.wt and self.effects() or now - begin > bound):
                ready.append(now)
            return now - ready[0] if ready else 0.0
        return monotonic, ready

    def clock_patch(self, monotonic):
        """Replace `time` in processes (the limit) and run_workorder (the order's own budget)."""
        fake = SimpleNamespace(monotonic=monotonic, sleep=time.sleep, time_ns=time.time_ns)
        stack = contextlib.ExitStack()
        stack.enter_context(patch.dict(runner.owned_run.__globals__, time=fake))
        stack.enter_context(patch.dict(runner.__dict__, time=fake))
        return stack

    def test_no_duplicate_effects_timeout(self):
        monotonic, ready = self.ready_clock()
        real, given = runner.owned_run, []

        def spy(*args):
            given.append(args[6])
            return real(*args)
        with self.clock_patch(monotonic), patch.object(runner, 'owned_run', spy):
            record = self.order('sleep', seconds=1.5)
        self.assertEqual((record['status'], record['status_reason']), ('BLOCKED', 'TIME_LIMIT'))
        self.assertEqual((len(self.children), self.effects()), (1, ['sleep']))
        # Product behaviour: the 1.5 s limit really ran from readiness (>= 1.5 on the patched clock, which also
        # drives the step's elapsed_seconds), the step ended within limit + one guard poll (0.2 s) + the teardown
        # deadline, and the child was killed rather than left to its natural end (exit 87 after 15 s).
        step, = record['steps']
        self.assertEqual(given, [1.5])
        self.assertGreaterEqual(step['elapsed_seconds'], 1.5)
        self.assertLessEqual(step['elapsed_seconds'], 1.5 + 0.2 + processes.TEARDOWN_SECONDS + 1)
        self.assertNotEqual(self.children[0].returncode, 87)
        # Real time since readiness additionally includes the runner's post-processing; this bound only catches a hang.
        self.assertLess(time.monotonic() - ready[0], 1.5 + processes.TEARDOWN_SECONDS + 10)
        self.check_receipt(record)

    def test_time_limit_counts_from_spawn(self):
        # Deterministic: a clock that advances 20 s per reading, limit 60 s. The limit's start stamp must be
        # the first reading, taken before the child is spawned, so start-up time is inside the limit.
        readings, at_spawn, given = [], [], []
        real = runner.owned_run

        def monotonic():
            readings.append(0)
            return len(readings) * 20.0

        def spy(*args):
            given.append(args[6])
            return real(*args)

        def spawn(*args, **kw):
            at_spawn.append(len(readings))
            return self.launch(*args, **kw)
        with patch.dict(real.__globals__, time=SimpleNamespace(monotonic=monotonic, sleep=time.sleep)), \
                patch.object(runner, 'owned_run', spy), patch.object(subprocess, 'Popen', spawn):
            record = self.order('sleep', seconds=60)
        self.assertEqual(at_spawn, [1])
        self.assertEqual((record['status'], record['status_reason']), ('BLOCKED', 'TIME_LIMIT'))
        step, = record['steps']
        self.assertGreaterEqual(step['elapsed_seconds'], given[0])
        self.check_receipt(record)

    @unittest.skipUnless(os.name == 'nt', 'Windows Job Object teardown')
    def test_killed_tree_is_gone_when_owned_run_returns(self):
        # owned_run reports a killed tree as stopped only once every member has exited. Parent plus 8
        # children, each child records its own pid; the guard kills as soon as all 8 exist. Repeated,
        # because a member that outlives the return shows up only some of the time.
        member = "import os,time;open('pid%d'%os.getpid(),'w').close();time.sleep(60)"
        parent = ("import pathlib,subprocess,sys,time\n"
                  f"for _ in range(8):subprocess.Popen([sys.executable,'-IB','-c',{member!r}])\n"
                  "while len(list(pathlib.Path().glob('pid*')))<8:time.sleep(.01)\n"
                  "open('ready','w').close();time.sleep(60)\n")
        for n in range(6):
            tree = self.base / f'tree{n}'
            tree.mkdir()
            with patch.object(subprocess, 'Popen', REAL_POPEN):  # the fixture launcher only accepts CHILD
                record = runner.owned_run([sys.executable, '-IB', '-c', parent], str(tree), dict(os.environ), '',
                                          self.base / f'tree{n}.out', self.base / f'tree{n}.err', 60,
                                          lambda: 'END' if (tree / 'ready').exists() else None)
            self.assertEqual(record['stop_reason'], 'END')
            pids = [int(p.name[3:]) for p in tree.glob('pid*')]
            self.assertEqual(len(pids), 8)
            self.assertEqual([pid for pid in pids if not pid_exited(pid)], [])

    def settle(self, path):
        """After a fault-injected teardown the real tree may still be exiting and hold its cwd; wait for that."""
        def rm():
            deadline = time.monotonic() + 30
            while path.exists():
                try:
                    shutil.rmtree(path)
                except OSError:
                    self.assertLess(time.monotonic(), deadline)
                    time.sleep(.1)
        self.addCleanup(rm)

    def tree_run(self, name, guard_seconds=60):
        """owned_run on a real child that records its pid, then sleeps. Returns (result or exception, pid)."""
        tree = self.base / name
        tree.mkdir()
        self.settle(tree)
        child = "import os,time;open('pid','w').write(str(os.getpid()));open('ready','w').close();time.sleep(60)"
        try:
            with patch.object(subprocess, 'Popen', REAL_POPEN):
                outcome = runner.owned_run([sys.executable, '-IB', '-c', child], str(tree), dict(os.environ), '',
                                           self.base / f'{name}.out', self.base / f'{name}.err', guard_seconds,
                                           lambda: 'END' if (tree / 'ready').exists() else None)
        except processes.TeardownIncomplete as exc:
            outcome = exc
        return outcome

    @unittest.skipUnless(os.name == 'nt', 'Windows Job Object teardown')
    def test_teardown_that_cannot_be_confirmed_is_never_clean(self):
        # Each fault is injected at the kernel32 seam, so nothing waits for real. The tree is still really killed
        # (the terminate is real, or kill-on-close follows), only the confirmation is made to fail.
        def terminate_reports_failure(job, code):
            REAL_KERNEL().TerminateJobObject(job, code)
            return 0
        faults = {
            'member still alive at the deadline': (dict(WaitForSingleObject=lambda h, ms: 258), 6, 'still alive'),
            'wait failed': (dict(WaitForSingleObject=lambda h, ms: 0xFFFFFFFF), 6, 'wait on pid'),
            'terminate failed': (dict(TerminateJobObject=terminate_reports_failure), 6, 'TerminateJobObject failed'),
            'list query failed': (dict(QueryInformationJobObject=lambda *a: 0), 5, 'list query failed'),
            'member cannot be opened (access denied)': (dict(OpenProcess=lambda *a: None), 5, 'cannot be opened'),
        }
        for name, (over, error, text) in faults.items():
            with self.subTest(name), patch.object(processes, '_kernel', lambda: Kernel(**over)), \
                    patch.object(processes, '_last_error', lambda: error):
                outcome = self.tree_run('fault%d' % len(list(self.base.glob('fault*'))))
            self.assertIsInstance(outcome, processes.TeardownIncomplete)
            # The stop reason is not lost: it is on the result and in the exception class name run_order records.
            self.assertEqual(outcome.result['stop_reason'], 'END')
            self.assertEqual(type(outcome).__name__, 'TeardownIncomplete_END')
            self.assertIn('TEARDOWN_INCOMPLETE', str(outcome))
            self.assertTrue(any(text in problem for problem in outcome.problems), outcome.problems)

    @unittest.skipUnless(os.name == 'nt', 'Windows Job Object teardown')
    def test_member_already_gone_counts_as_gone(self):
        # OpenProcess failing with ERROR_INVALID_PARAMETER (87) means the process no longer exists: confirmed gone.
        with patch.object(processes, '_kernel', lambda: Kernel(OpenProcess=lambda *a: None)), \
                patch.object(processes, '_last_error', lambda: 87):
            outcome = self.tree_run('gone')
        self.assertNotIsInstance(outcome, Exception)
        self.assertEqual(outcome['stop_reason'], 'END')

    @unittest.skipUnless(os.name == 'nt', 'Windows Job Object teardown')
    def test_clean_exit_does_no_teardown_work(self):
        kernel = []
        tree = self.base / 'quick'
        tree.mkdir()
        self.settle(tree)
        with patch.object(processes, '_kernel', lambda: kernel.append(Kernel()) or kernel[0]), \
                patch.object(subprocess, 'Popen', REAL_POPEN):
            record = runner.owned_run([sys.executable, '-IB', '-c', 'pass'], str(tree), dict(os.environ), '',
                                      self.base / 'quick.out', self.base / 'quick.err', 60)
        self.assertEqual((record['exit_code'], record['stop_reason']), (0, None))
        calls = kernel[0].calls
        self.assertEqual((calls['TerminateJobObject'], calls['OpenProcess'], calls['WaitForSingleObject']), (0, 0, 0))
        self.assertEqual(calls['QueryInformationJobObject'], 1)

    @unittest.skipUnless(os.name == 'nt', 'Windows Job Object teardown')
    def test_unconfirmed_teardown_fails_the_step_in_the_receipt(self):
        # End to end through run_order: a TIME_LIMIT whose tree cannot be confirmed gone must not look like a clean
        # BLOCKED/TIME_LIMIT step; the order is a FAIL whose reason names both the teardown and the stop reason.
        monotonic, ready = self.ready_clock()
        with self.clock_patch(monotonic), \
                patch.object(processes, '_kernel', lambda: Kernel(WaitForSingleObject=lambda h, ms: 258)):
            record = self.order('sleep', seconds=1.5)
        self.settle(self.wt)
        self.assertEqual(record['status'], 'FAIL')
        self.assertIn('TeardownIncomplete_TIME_LIMIT', record['status_reason'])
        self.assertEqual(record['errors'], [{'stage': 'execution', 'error': 'TeardownIncomplete_TIME_LIMIT'}])
        self.assertEqual(record['steps'], [])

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
