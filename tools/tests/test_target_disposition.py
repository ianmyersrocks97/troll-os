"""Exercise selected gate functions with synthetic bytes only. Never import the live CLI."""
import ast
import hashlib
import json
import re
import stat
import sys
import unittest
from copy import deepcopy
from pathlib import Path, PurePosixPath
from types import SimpleNamespace


class MemoryPath(PurePosixPath):
    def resolve(self):
        return self

    def is_file(self):
        return self in self.files

    def stat(self):
        return SimpleNamespace(st_mode=stat.S_IFREG if self.is_file() else stat.S_IFDIR,
                               st_size=len(self.files.get(self, b'')), st_nlink=1, st_file_attributes=0)

    def lstat(self):
        return self.unsafe.get(self, self.stat())

    def read_bytes(self):
        if not self.is_file():
            raise FileNotFoundError(self)
        return self.files[self]

    def read_text(self, encoding):
        return self.read_bytes().decode(encoding)


ROOT = MemoryPath('/synthetic')
LED = ROOT / 'ledger'
BUILD, MERGE, BASE = 'b'*40, 'c'*40, 'a'*40
BRANCH = 'fixture/integration'
SOURCE = Path(__file__).resolve().parents[1] / 'overseer/queue.py'
NAMES = {'require', 'read', 'packet', 'checkfile', 'receipt', 'target_json', 'target_file',
         'target_decision', 'gate', 'change'}
TREE = ast.parse(SOURCE.read_text(encoding='utf-8'))
DEFS = [f for f in TREE.body if isinstance(f, ast.FunctionDef) and f.name in NAMES]
if len(DEFS) != len(NAMES) or {f.name for f in DEFS} != NAMES:
    raise ValueError('Unexpected helper definitions')
CODE = compile(ast.Module(body=DEFS, type_ignores=[]), '<isolated gate>', 'exec')


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def encode(obj):
    return json.dumps(obj, sort_keys=True, indent=2).encode()


class Fixture:
    def __init__(self, task='TGT-04', runtime=False, state='INTEGRATED', **fields):
        MemoryPath.files, MemoryPath.unsafe = {}, {}
        self.events, self.git_calls = [], []
        self.matched = True
        self.name = 'receipts/targets/' + task + '.json'
        self.path = ROOT / self.name
        self.packet = LED / 'packets' / task / 'a1'
        self.t = dict(id=task, attempt=1, state=state, runtime=runtime, branch='hive/'+task+'-a1',
                      builder_family='codex', reviewer_family='claude', built_commit=BUILD,
                      prior_hold={'disposition': 'BLOCKED'}, disposition=None, evidence=['existing'],
                      acceptance=['test', 'contract', 'security'])
        self.spec = dict(id=task, criteria=self.t['acceptance'][:], runtime=runtime)
        self.data = dict(id=task, built_commit=BUILD, commit=MERGE, before={}, after={}, evidence={}, hashes={})
        self.review = f'ACCEPT\nfamily=claude\n{BUILD}'
        MemoryPath.files[LED/'baseline.json'] = b'baseline'
        self.saved = dict(continuation_head=MERGE, matched=True, baseline_sha256=digest(b'baseline'))
        self.row = dict(id=task[-2:], disposition='BLOCKED', reason='Reviewed offline.', eligible=False,
                        runtime='NOT_RUN', tested_fallback=False, admission='No new runtime admission',
                        terms_status='REVIEW_REQUIRED', incumbent_decision='KEEP_INCUMBENT',
                        evidence={'ignored:/do/not/open': 'fixture'}, manifests=0)
        self.row.update(fields)
        self.blobs = {BUILD: json.dumps(self.row), MERGE: encode(self.row).decode()}
        self.entry = '100644 blob '+ 'd'*40 + '\t'+self.name
        MemoryPath.files[self.path] = b'\xef\xbb\xbf' + encode(self.row)
        checks = self.t['acceptance'] + (['fallback', 'no_duplicate_effects', 'no_duplicate_receipts'] if runtime else [])
        for when, rev, branch in [('before', BUILD, self.t['branch']), ('after', MERGE, BRANCH)]:
            for check in checks:
                name = f'{when}-{check}.log'
                command = ['python', '-IB', 'tools/audit_challengers.py', check, task[-2:], self.name]
                self.data[when][check] = dict(branch=branch, revision=rev, command=command, exit=0, log=name)
                MemoryPath.files[self.packet/name] = (json.dumps(self.row, separators=(',', ':'))+'\r\n').encode()
                if when == 'after':
                    self.data['evidence'][check] = name
        self.env = dict(ROOT=ROOT, LED=LED, HEAD=MERGE, BRANCH=BRANCH, re=re, json=json, stat=stat,
                        hashlib=hashlib, sha=lambda p: digest(p.read_bytes()), git=self.git,
                        protect=lambda: dict(matched=self.matched), now=lambda: 'fixture',
                        log=lambda **entry: self.events.append(entry))
        exec(CODE, self.env)

    def git(self, repo, *args):
        if repo != ROOT:
            raise AssertionError(repo)
        self.git_calls.append(args)
        if args == ('merge-base', MERGE, BASE):
            return BASE
        if args == ('merge-base', MERGE, MERGE):
            return MERGE
        if args == ('show', '-s', '--format=%P', MERGE):
            return BASE+' '+BUILD
        for rev in (BUILD, MERGE):
            if args == ('ls-tree', rev, '--', self.name):
                return self.entry
            if args == ('cat-file', 'blob', rev+':'+self.name):
                return self.blobs[rev]
        raise AssertionError(args)

    def seal(self):
        # Bind the altered fixture too, so negative cases exercise more than hash mismatches.
        def hash_log(name):
            return digest(MemoryPath.files.get(self.packet/name, b''))
        for when in ('before', 'after'):
            for check in self.data[when].values():
                check['sha256'] = hash_log(check['log'])
        self.data['hashes'] = {k: hash_log(v) for k, v in self.data['evidence'].items()}
        MemoryPath.files[self.packet/'criteria.json'] = encode(self.spec)
        for name, raw in [('integration.json', encode(self.data)), ('review.md', self.review.encode()),
                          ('protected.json', encode(self.saved))]:
            MemoryPath.files[self.packet/name] = raw
            self.t[name+'_sha256'] = digest(raw)

    def gate(self):
        return self.env['gate'](self.t)

    def complete(self):
        self.env['change'](self.t, 'DONE')


class Cases(unittest.TestCase):
    def reject(self, f, message=None):
        before = deepcopy(f.t)
        for call in (f.gate, f.complete):
            with self.assertRaisesRegex((ValueError, KeyError, TypeError, OSError), message or '.*'):
                call()
            self.assertEqual(f.t, before)
            self.assertEqual(f.events, [])


class Test(Cases):
    def test_static_outcomes_and_released_hold(self):
        for outcome in ('BLOCKED', 'ARCHIVE', 'KEEP_INCUMBENT', 'DEFERRED'):
            f = Fixture('TGT-24' if outcome == 'ARCHIVE' else 'TGT-04', disposition=outcome)
            if outcome == 'DEFERRED':
                f.t['evidence'].append(f.name)
            f.seal()
            original = deepcopy(f.t)
            fields = dict(disposition=outcome, justification=f.row['reason'], evidence=['existing', f.name])
            self.assertEqual(f.gate(), fields)
            self.assertEqual(f.t, original)
            self.assertFalse(f.events)
            f.complete()
            self.assertEqual(f.t, dict(original, **fields, state='DONE', blocker=None, updated='fixture'))
            self.assertEqual(len(f.events), 1)
            for rev in (BUILD, MERGE):
                self.assertIn(('cat-file', 'blob', rev+':'+f.name), f.git_calls)

    def test_historical_runtime_and_non_target(self):
        for args in [('TGT-04', False, 'DONE'), ('TGT-04', True, 'INTEGRATED'), ('A-06', False, 'INTEGRATED')]:
            f = Fixture(*args, runtime_claim='ignored')
            del MemoryPath.files[f.path]
            f.data['after']['contract']['command'] = f.data['before']['contract']['command'] = ['other']
            f.seal()
            before = deepcopy(f.t)
            self.assertEqual(f.gate(), {})
            self.assertEqual(f.t, before)
            if args[2] == 'DONE':
                with self.assertRaises(ValueError):
                    f.complete()
                self.assertEqual(f.t, before)
            else:
                f.complete()
                self.assertEqual(f.t, dict(before, state='DONE', blocker=None, updated='fixture'))


class Contract(Cases):
    def test_wrong_identity_or_approval(self):
        for change in [dict(id='05'), dict(id=4), dict(eligible=0), dict(eligible=True), dict(runtime='PASS'),
                       dict(approved=True), dict(launch=True), dict(admission='approved'),
                       dict(tested_fallback=True), dict(terms_status='APPROVED'),
                       dict(incumbent_decision='REPLACE'), dict(disposition='REUSE_VERIFIED'),
                       dict(disposition='INTEGRATED_DEV'), dict(disposition='unknown'),
                       dict(reason=None), dict(reason=' \n '), dict(reason=7)]:
            with self.subTest(change=change):
                f = Fixture(**change)
                f.seal()
                self.reject(f)

    def test_wrong_contract_and_relative_filename(self):
        for slot, value in [(0, 'other'), (1, '-B'), (2, 'other.py'), (3, 'test'), (4, '05'),
                            (5, 'receipts/targets/TGT-05.json'), (5, './receipts/targets/TGT-04.json'),
                            (5, '/receipts/targets/TGT-04.json'), (5, '../TGT-04.json'),
                            (5, 'receipts/targets/TGT-04.json:stream')]:
            f = Fixture()
            for when in ('before', 'after'):
                f.data[when]['contract']['command'][slot] = value
            f.seal()
            self.reject(f, 'Wrong target contract')

    def test_revision_branch_criteria_and_identity(self):
        for alter in [lambda f: f.data.update(id='TGT-05'), lambda f: f.spec.update(id='TGT-05'),
                      lambda f: f.spec.update(runtime=True), lambda f: f.data.update(built_commit=BASE),
                      lambda f: f.data.update(commit=BASE),
                      lambda f: f.data['before']['contract'].update(revision=MERGE),
                      lambda f: f.data['after']['contract'].update(revision=BUILD),
                      lambda f: f.data['after']['contract'].update(branch='other'),
                      lambda f: f.data['before']['contract'].update(branch='other'),
                      lambda f: f.data['evidence'].update(contract='after-test.log'),
                      lambda f: f.data['after']['contract'].update(log='after-test.log')]:
            f = Fixture()
            alter(f)
            f.seal()
            self.reject(f)

    def test_canonical_content_at_each_revision_and_on_disk(self):
        for where in [BUILD, MERGE, 'file', 'before-contract.log', 'after-contract.log']:
            f = Fixture()
            changed = encode(dict(f.row, manifests=False))  # False == 0 in Python, distinct JSON
            if where in f.blobs:
                f.blobs[where] = changed.decode()
            else:
                MemoryPath.files[f.path if where == 'file' else f.packet/where] = changed
            f.seal()
            self.reject(f, 'Target receipt mismatch')


class Security(Cases):
    def test_duplicate_nested_keys_malformed_nonfinite_and_missing_reason(self):
        for where in [BUILD, MERGE, 'file', 'before-contract.log', 'after-contract.log']:
            for change in [lambda raw: b'{"id":"other",'+raw[1:],
                           lambda raw: raw.replace(b'"evidence": {', b'"evidence": {"a":0,"a":0,'),
                           lambda raw: raw.replace(b'"manifests": 0', b'"manifests": NaN'),
                           lambda raw: b'{', lambda raw: b'[]']:
                f = Fixture()
                changed = change(encode(f.row))
                if where in f.blobs:
                    f.blobs[where] = changed.decode()
                else:
                    MemoryPath.files[f.path if where == 'file' else f.packet/where] = changed
                f.seal()
                self.reject(f)
        f = Fixture()
        del f.row['reason']
        MemoryPath.files[f.packet/'after-contract.log'] = encode(f.row)
        f.seal()
        self.reject(f, 'reason')

    def test_ambiguous_integration_record(self):
        f = Fixture()
        f.seal()
        path = f.packet/'integration.json'
        MemoryPath.files[path] = b'{"id":"TGT-05",'+path.read_bytes()[1:]
        f.t['integration.json_sha256'] = digest(path.read_bytes())
        self.reject(f, 'Ambiguous target data')

    def test_paths_links_and_missing_file(self):
        for name in ('../after-contract.log', '/unsafe', 'after-contract.log:alt', './after-contract.log'):
            f = Fixture()
            f.data['after']['contract']['log'] = name
            f.seal()
            self.reject(f, 'Unsafe target evidence')
        for part in ('file', 'parent', 'log'):
            f = Fixture()
            path = {'file': f.path, 'parent': f.path.parent, 'log': f.packet/'after-contract.log'}[part]
            info = path.stat()
            if part == 'file':
                info.st_nlink = 2
            elif part == 'parent':
                info.st_file_attributes = stat.FILE_ATTRIBUTE_REPARSE_POINT
            else:
                info.st_mode = stat.S_IFLNK
            MemoryPath.unsafe[path] = info
            f.seal()
            self.reject(f, 'target (file|path)')
        f = Fixture()
        del MemoryPath.files[f.path]
        f.seal()
        self.reject(f)
        f = Fixture()
        f.entry = f.entry.replace('100644', '120000')
        f.seal()
        self.reject(f, 'regular target blob')

    def test_prior_review_exit_hash_protection_and_runtime_gates(self):
        for change, message in [
                (lambda f: f.t.update(builder_family='claude'), 'independent family'),
                (lambda f: setattr(f, 'review', 'REJECT'), 'signed-off revision'),
                (lambda f: f.data['before']['test'].update(exit=1), 'test check'),
                (lambda f: f.data['after']['contract'].update(exit=False), 'contract check'),
                (lambda f: f.saved.update(matched=False), 'Protection receipt'),
                (lambda f: setattr(f, 'matched', False), 'Protected-state drift')]:
            f = Fixture()
            change(f)
            f.seal()
            self.reject(f, message)
        f = Fixture()
        f.seal()
        MemoryPath.files[f.packet/'after-contract.log'] += b' '
        self.reject(f, 'Criterion evidence changed')
        for typ in ('fallback', 'no_duplicate_effects', 'no_duplicate_receipts'):
            f = Fixture(runtime=True)
            f.data['after'][typ]['exit'] = 1
            f.seal()
            self.reject(f, typ+' check')


if __name__ == '__main__':
    suite = {'test': Test, 'contract': Contract, 'security': Security}[sys.argv[1]]
    result = unittest.TextTestRunner(stream=sys.stdout, verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(suite))
    sys.exit(not result.wasSuccessful())
