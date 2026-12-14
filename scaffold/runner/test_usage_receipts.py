"""Offline, serialized S0-07 Class A receipts at the real direct-step boundary."""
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
PACKET = HERE.parents[1] / 'ledger/overseer/packets/REC-05-RECEIPT/a1'
sys.path.insert(0, str(HERE))
with patch.dict(sys.modules, yaml=SimpleNamespace(safe_load=json.loads)):
    import run_workorder as runner

WID = 'HX-RECEIPT'
ATTEMPT = 'e' * 32
BUILDER, VERIFIER = (ATTEMPT + '-' + role for role in ('builder', 'verifier'))
DAY = '2026-12-13.jsonl'


def attributes(data):
    return [dict(key=k, value={'stringValue': v} if isinstance(v, str) else {'intValue': str(v)})
            for k, v in data.items()]


def span(run=BUILDER, ident='trace', inp=10, out=4, cls='A', work=WID, **extra):
    tags = attributes({'executor.class': cls, 'work_id': work, 'hive.run_id': run})
    counts = attributes({'gen_ai.usage.input_tokens': inp, 'gen_ai.usage.output_tokens': out,
                         'gen_ai.response.model': 'canary-model', **extra})
    event = dict(traceId=ident, spanId='canary-span', attributes=counts)
    return dict(resourceSpans=[dict(resource=dict(attributes=tags), scopeSpans=[dict(spans=[event])])])


def log(run=VERIFIER, **extra):
    tags = attributes({'executor.class': 'A', 'work_id': WID, 'hive.run_id': run})
    counts = attributes({'event.name': 'api_request', 'event.sequence': 2, 'session.id': 'canary-session',
                         'input_tokens': 20, 'output_tokens': 5, 'cache_read_tokens': 3,
                         'cache_creation_tokens': 1, **extra})
    event = dict(timeUnixNano='101', attributes=counts)
    return dict(resourceLogs=[dict(resource=dict(attributes=tags), scopeLogs=[dict(logRecords=[event])])])


def write(path, *rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(''.join(json.dumps(r) + '\n' for r in rows), encoding='utf-8')


class Receipts(unittest.TestCase):
    def setUp(self):
        self.assertTrue(PACKET.resolve().is_relative_to(HERE.parents[1]))
        self.base = Path(self.enterContext(tempfile.TemporaryDirectory(dir=PACKET)))
        self.repo, self.out = self.base / 'checkout', self.base / 'receipts'
        self.root = self.base / 'trusted'
        self.day = self.root / 'ledger/otel' / DAY
        self.wo, self.config = self.base / 'order.md', self.base / 'test.json'
        self.wo.write_text(f'work_id: {WID}\nprompt-canary\n')
        (self.repo / '.git').mkdir(parents=True)
        cfg = dict(executors={name: {'family': name, 'class': 'A', 'cmd': [name], 'stdin': True,
                                     'test_only': True} for name in ('one', 'two')},
                   lanes=dict(FIXTURE=dict(builder='one', verifier='two')), limits=dict(wall_clock_max_min=1))
        self.config.write_text(json.dumps(cfg))
        self.enterContext(patch.object(runner, 'ROOT', self.root))
        self.enterContext(patch.object(runner.uuid, 'uuid4', return_value=SimpleNamespace(hex=ATTEMPT)))
        self.enterContext(patch.object(runner, 'git', self.git))
        self.enterContext(patch.object(runner, 'snapshot', return_value={'head': 'fixture'}))
        self.enterContext(patch.object(runner, 'owned_run', self.child))
        self.launch = self.enterContext(patch.object(subprocess, 'Popen', side_effect=AssertionError))
        self.verdict, self.exit_code = 'PASS', 0

    def git(self, repo, *args):
        if args == ('rev-parse', '--show-toplevel'):
            return str(self.repo)
        if args[:3] == ('worktree', 'add', '-b'):
            self.wt = Path(args[4])
            self.assertEqual(self.wt.parent, self.base / 'hive-worktrees')
            (self.wt / '.git').mkdir(parents=True)
        else:
            self.assertEqual((repo, args[0]), (self.wt, 'status'))
        return ''

    def child(self, argv, cwd, env, prompt, stdout, stderr, seconds, guard):
        verifier = argv == ['two']
        run = VERIFIER if verifier else BUILDER
        self.assertTrue(env['OTEL_RESOURCE_ATTRIBUTES'].endswith('hive.run_id=' + run))
        self.assertEqual(Path(cwd), self.wt)
        stop = guard()
        if verifier and not stop and self.verdict:
            path = self.wt / '.hive' / f'{WID}.verdict.json'
            write(path, dict(work_id=WID, run_id=ATTEMPT, status=self.verdict, evidence=['canary-verdict']))
            now = time.time_ns() + 1_000_000
            os.utime(path, ns=(now, now))

        def artifact(path):
            write(path, dict(content='canary-log', input_tokens=99999, output_tokens=99999))
            data = path.read_bytes()
            return dict(path=str(path), bytes=len(data), sha256=hashlib.sha256(data).hexdigest())

        return dict(exit_code=self.exit_code, stop_reason=stop, elapsed_seconds=0.01,
                    stdout=artifact(stdout), stderr=artifact(stderr), tree_control='fixture')

    def receipt(self, expected=None, status='PASS', **kw):
        result = runner.run_order(self.repo, self.wo, 'FIXTURE', self.config, self.out, allow_test=True, **kw)
        self.launch.assert_not_called()
        path, = self.out.glob(f'{WID}-*.json')
        text = path.read_text()
        self.assertNotIn('canary', text)
        record = json.loads(text)
        self.assertEqual(record, result)
        self.assertEqual(record['status'], status)
        self.assertEqual(record['errors'], [])
        self.assertEqual(record['main_preservation']['status'], 'PASS')
        self.assertEqual(runner.attempt_count(self.out, WID), 1)
        usage = record['usage']
        self.assertIsNone(usage['paid_usd'])
        self.assertGreaterEqual(usage['wall_minutes'], 0)
        reasons = {u['field']: u['reason'] for u in record['unknowns']}
        self.assertEqual(reasons['usage.paid_usd'], 'subscription (not metered per call)')
        for field, value in zip(('input_tokens', 'output_tokens'), expected or (None, None)):
            self.assertEqual(usage[field], value)
            if value is None:
                self.assertTrue(reasons['usage.' + field])
            else:
                self.assertNotIn('usage.' + field, reasons)
        return record

    def test_both_roles_and_reexports(self):
        write(self.day, span(), log(), span(ident='review', inp=7, out=2), span(cls='B', ident='other'),
              span(ident='past', run='previous-builder'), span(work='HX-OTHER', ident='different'))
        write(self.day.with_name('2026-12-12.jsonl'), span(), log())
        record = self.receipt((41, 11))
        self.assertEqual([step['events'][-1]['run_id'] for step in record['steps']], [BUILDER, VERIFIER])
        self.assertIn('S0-07', record['token_source'])

    def test_failed_verdict_still_measured(self):
        self.verdict = 'FAIL'
        write(self.day, log(BUILDER), span(VERIFIER))
        self.receipt((34, 9), 'FAIL')

    def test_zero_is_measured(self):
        write(self.day, span(inp=0, out=0), span(VERIFIER, 'other', 0, 0))
        self.receipt((0, 0))

    def test_same_snapshot(self):
        write(self.day, span(), log())
        real = runner.ledger_rollup.rollup
        def change_export(*args, **kw):
            result = real(*args, **kw)
            if kw['run_id'] == BUILDER:
                write(self.day, span(inp=900), log(input_tokens=800))
            return result
        with patch.object(runner.ledger_rollup, 'rollup', side_effect=change_export) as calls:
            self.receipt((34, 9))
        self.assertEqual([c.kwargs['run_id'] for c in calls.call_args_list], [BUILDER, VERIFIER])

    def test_contract_no_ledger(self):
        self.receipt()

    def test_contract_missing_role_wrong_ids_or_class(self):
        write(self.day, span(), log('other-verifier'), span(VERIFIER, 'b', cls='B'),
              span(VERIFIER, 'wrong', work='HX-OTHER'))
        self.receipt()

    def test_contract_cross_role_identity(self):
        write(self.day, span(), span(VERIFIER), log())
        self.receipt()

    def test_contract_conflicting_replay(self):
        write(self.day, span(), log(), log(output_tokens=77))
        self.receipt()

    def test_contract_partial_invalid_count(self):
        write(self.day, span(), log(), span(ident='extra', inp=-1))
        self.receipt()

    def test_contract_missing_run_with_measured_sibling(self):
        write(self.day, span(), log(), span(run='', ident='partial'))
        self.receipt()

    def test_contract_missing_verdict(self):
        self.verdict = None
        write(self.day, span(), log())
        record = self.receipt(status='FAIL')
        self.assertEqual(record['status_reason'], 'missing verifier verdict')

    def test_contract_unsupported(self):
        write(self.day, span(), log(), log(**{'event.name': 'unsupported'}))
        self.receipt()

    def test_contract_malformed(self):
        write(self.day, span(), log())
        with self.day.open('a') as f:
            f.write('{"canary":')
        self.receipt()

    def test_contract_inconsistent_rollup(self):
        write(self.day, span(), log())
        real = runner.ledger_rollup.rollup
        def mismatch(*args, **kw):
            result = real(*args, **kw)
            result['usage']['output_tokens'] += 1
            return result
        with patch.object(runner.ledger_rollup, 'rollup', side_effect=mismatch):
            self.receipt()

    def test_contract_child_failure(self):
        self.exit_code = 8
        write(self.day, span(), log())
        record = self.receipt(status='FAIL')
        self.assertEqual(record['status_reason'], 'CLI nonzero exit')
        self.assertEqual(len(record['steps']), 1)

    def test_contract_verifier_cancelled(self):
        write(self.day, span(), log())
        guard = iter([None, None, None, 'PAUSED_USER_ACTIVITY']).__next__
        record = self.receipt(status='BLOCKED', guard=guard)
        self.assertEqual(record['status_reason'], 'PAUSED_USER_ACTIVITY')
        self.assertEqual(record['steps'][-1]['events'][-1]['state'], 'CANCELLED')

    def test_security_ignore_untrusted_sources(self):
        write(self.repo / 'ledger/otel' / DAY, span(), log())
        write(self.day.with_name('executor.jsonl'), span(), log())
        with patch.dict(os.environ, HIVE_LEDGER=str(self.repo), OTEL_FILE=str(self.repo)):
            self.receipt()

    def test_security_no_raw_payloads(self):
        write(self.day, span(**{'prompt': 'canary-prompt'}), log(**{'secret': 'canary-secret'}))
        record = self.receipt((34, 9))
        self.assertNotIn(str(self.root), json.dumps(record))

    def test_security_hard_link(self):
        target = self.base / 'untrusted.jsonl'
        write(target, span(), log())
        self.day.parent.mkdir(parents=True)
        os.link(target, self.day)
        self.receipt()

    def test_security_reparse_directory_not_opened(self):
        write(self.day, span(), log())
        original = Path.lstat
        def reparse(path):
            if path == self.day.parent:
                return SimpleNamespace(st_mode=0, st_file_attributes=0x400)
            return original(path)
        with patch.object(Path, 'lstat', reparse), patch.object(runner.os, 'scandir', wraps=os.scandir) as scan:
            self.receipt()
        self.assertNotIn(self.day.parent, [c.args[0] for c in scan.call_args_list])

    def test_security_conflicting_resource_and_event(self):
        write(self.day, span(**{'hive.run_id': VERIFIER}), log())
        self.receipt()

    def test_security_size_bound_before_read(self):
        write(self.day, span(), log())
        original = Path.lstat
        def large(path):
            info = original(path)
            if path == self.day:
                return SimpleNamespace(st_mode=info.st_mode, st_nlink=1, st_dev=info.st_dev,
                                       st_ino=info.st_ino, st_size=2**40, st_mtime_ns=info.st_mtime_ns)
            return info
        with patch.object(Path, 'lstat', large), patch.object(runner.os, 'fstat', wraps=os.fstat) as opened:
            self.receipt()
        opened.assert_not_called()

    def test_security_read_error_redacted(self):
        write(self.day, span(), log())
        with patch.object(runner.ledger_rollup, 'rollup', side_effect=OSError('canary-file')):
            self.receipt()


if __name__ == '__main__':
    mode, = sys.argv[1:]
    if mode not in ('test', 'contract', 'security'):
        raise SystemExit(2)
    tests = unittest.defaultTestLoader.loadTestsFromTestCase(Receipts)
    def group(test):
        part = test.id().split('.')[-1].split('_')[1]
        return part if part in ('contract', 'security') else 'test'
    suite = unittest.TestSuite(t for t in tests if group(t) == mode)
    result = unittest.TextTestRunner(verbosity=2, stream=sys.stdout).run(suite)
    raise SystemExit(0 if result.testsRun and result.wasSuccessful() else 1)
