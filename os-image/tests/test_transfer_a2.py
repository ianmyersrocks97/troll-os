"""Disposable fixtures only. No real profile, desktop, systemd, GPU or guest."""
import json
import os
from pathlib import Path
import runpy
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
HIVE = ROOT / 'os-image/hive/hive'


class Transfer(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory(dir=ROOT)
        self.addCleanup(work.cleanup)
        self.base = Path(work.name)
        self.src = self.base / 'portable'
        self.arc = self.base / 'data.hx'
        self.dst = self.base / 'imported'
        self.key = os.urandom(32)
        self.repo = self.base / 'fixture'
        self.repo.mkdir()
        for layer in ['memory', 'ledger', 'receipts', 'adapters', 'config', 'skills']:
            self.put(layer + '/test.json', {'example': 'disposable-sentinel'})
        self.put('t3/projects.json', ['demo'])
        self.put('recipes/test.json', {'capability': 'notes.open',
                 'bindings': {'windows': 'mock.exe', 'linux': 'mock'}})
        self.put('registry/map.json', [{'windows': r'C:\Store\example.gguf', 'linux': 'models/example.gguf'}])
        self.put('models/example.gguf', b'X' * 1100000)
        self.git('init', '-q', '--template=')
        for text in ('one', 'two'):
            (self.repo / 'file').write_text(text)
            self.git('add', 'file')
            self.git('-c', 'user.name=Fixture', '-c', 'user.email=fixture@example.invalid',
                     '-c', 'commit.gpgsign=false', 'commit', '-qm', text)
        self.put('repo/history.bundle', self.git('bundle', 'create', '-', '--all'))

    def git(self, *args):
        return subprocess.check_output(['git', '-C', str(self.repo), *args],
                                       env={**os.environ, 'GIT_CONFIG_GLOBAL': os.devnull,
                                            'GIT_CONFIG_NOSYSTEM': '1'})

    def put(self, name, obj):
        p = self.src / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(obj if isinstance(obj, bytes) else json.dumps(obj).encode())

    def invoke(self, mode, success=True, key=None):
        args = [self.src, self.arc] if mode == 'export' else [self.arc, self.dst]
        p = subprocess.run([sys.executable, '-IB', HIVE, mode, *args],
                           input=key or self.key, capture_output=True, timeout=30)
        self.assertEqual(p.returncode == 0, success, p.stderr)

    def test_round_trip(self):
        self.invoke('export')
        self.assertNotIn(b'disposable-sentinel', self.arc.read_bytes())
        self.invoke('import')
        for p in self.src.rglob('*'):
            if p.is_file():
                self.assertEqual(p.read_bytes(), (self.dst / p.relative_to(self.src)).read_bytes())
        self.git('clone', '--bare', '-q', str(self.dst / 'repo/history.bundle'), 'archive.git')
        self.assertEqual(self.git('rev-list', '--all'), self.git('-C', 'archive.git', 'rev-list', '--all'))
        self.invoke('import', False)
        self.invoke('export', False)

    def test_guest_proof_denies_partial_matches(self):
        mod = runpy.run_path(str(HIVE))
        proof = dict(virt="kvm", release="ID=fedora\nVERSION_ID=44", links={"lo"}, ro=("1", "1"),
                     uid=1000, owner=1000, mode=0o40700,
                     mounts="tmpfs /opt/hx tmpfs rw,nodev,nosuid 0 0")
        self.assertTrue(mod["guest_proof"](**proof))
        for field, wrong in dict(virt="wsl", release="ID=ubuntu", links={"lo", "eth0"},
                                 ro=("1", "0"), uid=0, owner=0, mode=0o755,
                                 mounts="tmpfs /tmp tmpfs rw 0 0").items():
            self.assertFalse(mod["guest_proof"](**{**proof, field: wrong}))
        self.assertEqual(mod["reserve"](self.base, 1024), 150_000_000_000)

    def test_simulated_small_guest(self):
        mod = runpy.run_path(str(HIVE))
        export, restore = mod["export_bundle"], mod["import_bundle"]
        with patch("shutil.disk_usage", return_value=SimpleNamespace(free=600 * 1024**2)):
            with self.assertRaises(ValueError):
                export(self.src, self.arc, self.key)
            with patch.dict(export.__globals__, reserve=lambda *_: mod["GUEST_FLOOR"]):
                export(self.src, self.arc, self.key)
                restore(self.arc, self.dst, self.key)
                self.assertTrue((self.dst / "manifest.json").is_file())

    def test_credential_and_safe_retry(self):
        mod = runpy.run_path(str(HIVE))
        self.invoke('export')
        self.arc.rename(self.base / "transfer.hx")
        key = self.base / "transfer.key"
        with patch.dict(os.environ, CREDENTIALS_DIRECTORY=str(self.base)):
            with self.assertRaises(ValueError):
                mod["import_once"](self.base)
            key.write_bytes(self.key)
            mod["import_once"](self.base)
            manifest = self.dst / "manifest.json"
            before = manifest.stat().st_mtime_ns
            mod["import_once"](self.base)
            self.assertEqual(before, manifest.stat().st_mtime_ns)
            (self.dst / "config/test.json").write_text("{}")
            with self.assertRaises(ValueError):
                mod["import_once"](self.base)
        unit = HIVE.with_name("hexgenie-selftest.service").read_text()
        self.assertIn("LoadCredential=transfer.key\n", unit)
        self.assertIn("ConditionPathExists=!/var/lib/hexgenie/firstboot/selftest.done", unit)

    def test_no_git_if_scratch_would_break_reserve(self):
        mod = runpy.run_path(str(HIVE))
        self.invoke('export')
        with patch('shutil.disk_usage', return_value=SimpleNamespace(free=mod['HOST_FLOOR'] + 3 * mod['CHUNK'])), \
                patch('subprocess.run') as launch:
            with self.assertRaises(ValueError):
                mod['export_bundle'](self.src, self.base / 'too-small.hx', self.key)
            with self.assertRaises(ValueError):
                mod['import_bundle'](self.arc, self.dst, self.key)
            launch.assert_not_called()
            self.assertFalse(self.dst.exists())
            self.assertFalse((self.base / 'too-small.hx').exists())

    def test_import_retry_idle_and_environment(self):
        mod = runpy.run_path(str(HIVE))
        self.invoke('export')
        self.arc.rename(self.base / 'transfer.hx')
        broker = self.base / 'broker'
        broker.mkdir()
        (broker / 'transfer.key').write_bytes(self.key)
        real = subprocess.run
        fail = True
        events = []
        attempts = []
        def fake(args, **kwargs):
            env = kwargs['env']
            attempts.append(dict(env))
            if Path(args[0]).name.lower() in ('git', 'git.exe'):
                events.append('git')
                return real(args, **kwargs)
            events.append(' '.join(args))
            code = int(fail and 'is-active' in args and args[-1] == 'hexgenie-t3.service')
            return subprocess.CompletedProcess(args, code, b'')
        with patch.dict(os.environ, CREDENTIALS_DIRECTORY=str(broker), TEST_HIVE_SECRET='synthetic-only',
                        HIVE_TOKEN='synthetic-only', GIT_CONFIG_COUNT='9999', LD_PRELOAD='synthetic-only',
                        DBUS_SESSION_BUS_ADDRESS='unix:path=/synthetic-only'), \
                patch('subprocess.run', side_effect=fake), patch.object(os, 'sysconf', create=True, return_value=100):
            self.assertEqual(mod['selftest'](self.base), 2)
            r = json.loads((self.base / 'selftest.json').read_bytes())
            self.assertEqual(r['import'], 'pass')
            self.assertEqual(r['hexgenie-t3.service.active'], 'failed')
            self.assertEqual(r['idle'], 'blocked')
            self.assertFalse(any('hexgenie-idle.timer' in x for x in events))
            self.assertFalse((self.base / 'selftest.done').exists())
            self.assertIn('git', events)
            manifest = self.dst / 'manifest.json'
            before = manifest.stat().st_mtime_ns
            fail = False
            events.clear()
            self.assertEqual(mod['selftest'](self.base), 0)
            self.assertEqual(before, manifest.stat().st_mtime_ns)
            self.assertIn('git', events)
            self.assertIn('/usr/bin/systemctl --user is-active --quiet hexgenie-idle.timer', events)
            self.assertTrue((self.base / 'selftest.done').is_file())
        for env in attempts:
            self.assertFalse(set(env) & {'CREDENTIALS_DIRECTORY', 'TEST_HIVE_SECRET', 'HIVE_TOKEN',
                                         'GIT_CONFIG_COUNT', 'LD_PRELOAD'})
            self.assertNotIn('synthetic-only', json.dumps(env))

    def test_health_lost_after_start(self):
        test = runpy.run_path(str(HIVE))['selftest']
        probes = []
        def guest(args, **kwargs):
            if 'is-active' in args:
                probes.append(args[-1])
            rc = int('is-active' in args and args[-1] == 'hexgenie-hive.service' and
                     probes.count('hexgenie-hive.service') == 2)
            return subprocess.CompletedProcess(args, rc, b'')
        with patch('subprocess.run', side_effect=guest), patch.object(os, 'sysconf', create=True, return_value=100):
            self.assertEqual(test(self.base), 2)
        report = json.loads((self.base / 'selftest.json').read_bytes())
        self.assertEqual(report['hexgenie-hive.service.ready'], 'failed')
        self.assertFalse((self.base / 'selftest.done').exists())

    def test_invalid_credential_blocks_hooks(self):
        mod = runpy.run_path(str(HIVE))
        self.invoke('export')
        self.arc.rename(self.base / 'transfer.hx')
        (self.base / 'transfer.key').write_bytes(os.urandom(32))
        seen = []
        def guest(args, **kwargs):
            seen.append(args[0])
            return subprocess.CompletedProcess(args, 0, b'')
        with patch.dict(os.environ, CREDENTIALS_DIRECTORY=str(self.base)), \
                patch('subprocess.run', side_effect=guest), patch.object(os, 'sysconf', create=True, return_value=100):
            self.assertEqual(mod['selftest'](self.base), 2)
        self.assertEqual(seen, ['/usr/bin/nvidia-smi', '/usr/bin/systemd-detect-virt'])
        self.assertFalse(self.dst.exists())
        self.assertFalse((self.base / 'selftest.done').exists())

    def test_corruption(self):
        self.invoke('export')
        original = self.arc.read_bytes()
        self.invoke('import', False, os.urandom(32))
        for data in (original[:-1], original + b'x', original[:200] + b'BAD' + original[203:]):
            self.arc.write_bytes(data)
            self.invoke('import', False)
            self.assertFalse(self.dst.exists())

    def test_damaged_history(self):
        archive = self.src / 'repo/history.bundle'
        archive.write_bytes(archive.read_bytes()[:-10])
        self.invoke('export', False)
        self.assertFalse(self.arc.exists())

    def test_vm_dispatch(self):
        test = runpy.run_path(str(HIVE))['selftest']
        def guest(args, **kwargs):
            self.assertFalse(args[0].endswith('gpu-inference'))
            return subprocess.CompletedProcess(args, 0, b'')
        with patch('subprocess.run', side_effect=guest), patch.object(os, 'sysconf', create=True, return_value=100):
            self.assertEqual(test(self.base), 0)
        result = json.loads((self.base / 'selftest.json').read_text())
        self.assertEqual(result['gpu-inference'], 'physical-pending')
        self.assertEqual(result['replay'], 'pass')
        self.assertTrue((self.base / 'selftest.done').exists())

    def test_filtered(self):
        self.put('config/test.json', {'accessToken': 'denied'})
        self.invoke('export', False)
        self.assertFalse(self.arc.exists())

    def test_unsafe_paths(self):
        validate = runpy.run_path(str(HIVE))['validate']
        for path in ('models/../bad.gguf', '/tmp/test.json', 'config/con.json', 't3/auth.json',
                     'config/x:bad.json', 'config/cookie.json', 'config/evil\\test.json'):
            with self.assertRaises(ValueError):
                validate(path)

    def test_boot_blocked(self):
        test = runpy.run_path(str(HIVE))['selftest']
        with patch('subprocess.run', side_effect=OSError), patch.object(os, 'sysconf', create=True, return_value=100):
            self.assertEqual(test(self.base), 2)
        self.assertFalse((self.base / 'selftest.done').exists())
        self.assertEqual(json.loads((self.base / 'selftest.json').read_text())['status'], 'blocked')


if __name__ == '__main__':
    unittest.main()

