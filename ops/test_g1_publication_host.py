"""Offline checks for ops/g1_publication_host.py.

Run from the checkout root: <pinned runtime>/Scripts/python.exe -IB ops/test_g1_publication_host.py -v

Nothing live: process creation and sockets are poisoned, no approval pin is
created, and the reservation lock is redirected to a private temporary folder.
--check runs on the real tree; it only hashes and imports reviewed modules.
"""
from contextlib import contextmanager, redirect_stdout
import importlib
import importlib.machinery
from io import StringIO
import json
import os
from pathlib import Path
import py_compile
import re
import shutil
import socket
import subprocess
import sys
import tempfile
from types import ModuleType
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
PYTHON = Path("D:/Plans/hexGenieOS/runtime/python-no-build-s0-02-fix/Scripts/python.exe")
if Path(sys.executable) != PYTHON or not sys.flags.isolated or Path.cwd() != ROOT:
    raise SystemExit(f"run from {ROOT} with {PYTHON} -IB")
sys.path.insert(0, str(ROOT))

from ops import g1_publication_host as host


@contextmanager
def inject(name, module):
    """Replace one sys.modules entry and restore only it (patch.dict restores every entry)."""
    missing = object()
    old = sys.modules.get(name, missing)
    sys.modules[name] = module
    try:
        yield
    finally:
        if old is missing:
            sys.modules.pop(name, None)
        else:
            sys.modules[name] = old


def poisoned(*a, **k):
    raise AssertionError("live effect attempted")


class Base(unittest.TestCase):
    def setUp(self):
        for target in ("subprocess.Popen", "socket.socket.connect", "socket.create_connection"):
            p = patch(target, poisoned)
            p.start()
            self.addCleanup(p.stop)
        # In production __main__ is the pinned host itself; here it would be this unpinned test file.
        main = inject("__main__", host)
        main.__enter__()
        self.addCleanup(main.__exit__, None, None, None)
        self.assertIsNone(host.ACTIVE)
        self.addCleanup(lambda: self.assertIsNone(host.ACTIVE))

    def main(self, *argv):
        out = StringIO()
        with redirect_stdout(out):
            host.main(list(argv))
        return out.getvalue().split()


class Fingerprint(Base):
    def test_stable_and_complete(self):
        first, second = host.inputs(), host.inputs()
        self.assertEqual(first, second)
        self.assertEqual(set(first), set(host.PROGRAMS))
        self.assertEqual(len(host.PROGRAMS), len(set(host.PROGRAMS)))
        fp = host.fingerprint(first)
        self.assertEqual(self.main("--fingerprint"), ["source_sha256", fp])
        self.assertEqual(self.main("--fingerprint"), ["source_sha256", fp])

    def test_tampered_program_changes_fingerprint_and_refuses_check(self):
        fp = host.fingerprint(host.inputs())
        real, victim = host.file, host.ROOT / "ops/g1_abi.py"
        with patch.object(host, "file", lambda p, *a: real(p, *a) + (b"#" if p == victim else b"")):
            self.assertNotEqual(host.fingerprint(host.inputs()), fp)
            with self.assertRaisesRegex(ValueError, "different sources"):
                self.main("--check", fp)

    def test_unexpected_initializer_refused(self):
        for directory in ("scaffold/durable", "scaffold/runner", "ops"):
            rogue = host.ROOT / directory / "__init__.py"
            real = os.path.lexists
            with self.subTest(directory), patch.object(host.os.path, "lexists", lambda p: p == rogue or real(p)):
                with self.assertRaisesRegex(ValueError, "unexpected initializer"):
                    host.inputs()


class Check(Base):
    def test_check_passes_on_real_tree(self):
        source = host.inputs()
        fp = host.fingerprint(source)
        word, review = self.main("--check", fp)
        self.assertEqual(word, "review_sha256")
        self.assertTrue(host.hash_ok(review))
        self.assertEqual(self.main("--check", fp), [word, review])
        with self.assertRaisesRegex(ValueError, "different sources"):
            self.main("--check", "0" * 64)

    def test_unlisted_module_refused(self):
        source = host.inputs()
        host.load_runtime(source)  # import the real runtime first, so rogues only add entries
        tmp = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(shutil.rmtree, tmp)
        (tmp / "outside.py").write_text("")
        for name, path in (("ops.rogue_listed_nowhere", host.ROOT / "ops/g1_publication_source/test_source.py"),
                           ("scaffold.rogue_outside", tmp / "outside.py")):
            rogue = ModuleType(name)
            rogue.__file__ = str(path)
            with self.subTest(name), inject(name, rogue):
                with self.assertRaisesRegex(ValueError, "unverified module"):
                    host.load_runtime(source)
        # Each module the runtime really imports must be pinned: dropping any one refuses.
        host.load_runtime(source)
        for dropped in ("scaffold/durable/receipt_effect.py", "ops/g1_cpu_preflight.py"):
            with self.subTest(dropped):
                with self.assertRaisesRegex(ValueError, "unverified module"):
                    host.load_runtime({k: v for k, v in source.items() if k != dropped})

    def test_bare_name_repo_module_refused(self):
        source = host.inputs()
        host.load_runtime(source)
        tmp = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(shutil.rmtree, tmp)
        (tmp / "telemetry.py").write_bytes((host.ROOT / "tools/telemetry.py").read_bytes() + b"\n#")
        unpinned = host.ROOT / "ops/g1_publication_source/test_source.py"
        self.assertNotIn("ops/g1_publication_source/test_source.py", host.PROGRAMS)
        cases = {"rogue_bare_module": unpinned,                    # bare name, file inside the repo
                 "rogue.nested": unpinned,                         # any dotted name, file inside the repo
                 "telemetry": tmp / "telemetry.py",                # pinned bare name, tampered copy outside
                 "ops.g1_abi": tmp / "telemetry.py"}               # repo name, file outside the repo
        for name, path in cases.items():
            rogue = ModuleType(name)
            rogue.__file__ = str(path)
            with self.subTest(name), inject(name, rogue):
                with self.assertRaisesRegex(ValueError, "unverified module"):
                    host.load_runtime(source)
        # A file-less module claiming a repo name, and a namespace package spoofed elsewhere.
        spoof = ModuleType("ops.g1_successor")
        spoof.__spec__ = importlib.machinery.ModuleSpec("ops.g1_successor", None, is_package=True)
        spoof.__spec__.submodule_search_locations = [str(tmp)]
        origin = ModuleType("rogue_origin")
        origin.__spec__ = importlib.machinery.ModuleSpec("rogue_origin", None, origin=str(unpinned))
        for name, rogue in (("telemetry", ModuleType("telemetry")), ("tools", ModuleType("tools")),
                            ("ops.g1_successor", spoof), ("rogue_origin", origin)):
            with self.subTest(name), inject(name, rogue):
                with self.assertRaisesRegex(ValueError, "unverified module"):
                    host.load_runtime(source)

    def test_every_loaded_repo_module_pinned(self):
        source = host.inputs()
        host.load_runtime(source)
        loaded = set()
        for name, module in list(sys.modules.items()):
            f = getattr(module, "__file__", None)
            if f and Path(f).resolve().is_relative_to(host.ROOT):
                loaded.add(Path(f).resolve().relative_to(host.ROOT).as_posix())
        self.assertLessEqual(loaded, set(host.PROGRAMS))
        for bare in ("ops/check_s0_05_routes.py", "tools/g1_upstream.py", "tools/telemetry.py"):
            self.assertIn(bare, loaded)  # really imported, under a bare name
        # Dropping any loaded module from the pinned set refuses (identity's 28 refuse first, by inventory).
        for dropped in sorted(loaded):
            with self.subTest(dropped):
                with self.assertRaisesRegex(ValueError, "^(unverified module|dependency inventory)$"):
                    host.load_runtime({k: v for k, v in source.items() if k != dropped})

    def test_transitive_modules_tamper_refused(self):
        fp = host.fingerprint(host.inputs())
        real = host.file
        for victim in ("ops/check_s0_05_routes.py", "tools/g1_upstream.py", "tools/telemetry.py"):
            self.assertIn(victim, host.PROGRAMS)
            path = host.ROOT / victim
            with self.subTest(victim), patch.object(host, "file", lambda p, *a: real(p, *a) + (b"#" if p == path else b"")):
                self.assertNotEqual(host.fingerprint(host.inputs()), fp)
                with self.assertRaisesRegex(ValueError, "different sources"):
                    self.main("--check", fp)

    def test_outside_bare_module_allowed(self):
        source = host.inputs()
        host.load_runtime(source)
        self.assertFalse(Path(json.__file__).resolve().is_relative_to(host.ROOT))
        stdlib = ModuleType("rogue_stdlib_alias")
        stdlib.__file__ = json.__file__
        site = ModuleType("rogue_site_alias")
        site.__file__ = str(next(Path(sys.prefix, "Lib/site-packages").glob("*.py")))
        for rogue in (stdlib, site):
            with self.subTest(rogue.__name__), inject(rogue.__name__, rogue):
                host.load_runtime(source)


class LiveRefused(Base):
    def setUp(self):
        super().setUp()
        self.assertFalse(os.path.lexists(host.PIN), "an approval pin exists; these tests assume none")
        for name in ("reserve", "snapshot", "load_runtime"):
            p = patch.object(host, name, poisoned)
            p.start()
            self.addCleanup(p.stop)

    def test_run_and_verify_without_review_pin(self):
        for command in ("--run", "--verify"):
            for target in host.TRIALS:
                with self.subTest(command=command, target=target):
                    with self.assertRaises(FileNotFoundError):
                        self.main(command, target, "a" * 64)

    def test_malformed_requests(self):
        for argv in (["--run"], ["--run", "rehearse"], ["--run", "rehearse", "x"], ["--run", "other", "a" * 64],
                     ["--run", "rehearse", "a" * 64, "extra"], ["--launch", "rehearse", "a" * 64], []):
            with self.subTest(argv=argv), self.assertRaises(ValueError):
                self.main(*argv)

    def test_wrong_or_mismatched_pin(self):
        tmp = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(shutil.rmtree, tmp)
        pin = tmp / "review.json"
        data = dict(base="1" * 40, source_sha256="2" * 64, review_sha256="3" * 64,
                    rehearsal_sha256=None, actions=["rehearse"])
        pin.write_bytes(host.wire(data) + b"\n")
        token = host.digest(pin.read_bytes())
        with patch.object(host, "PIN", pin):
            with self.assertRaisesRegex(ValueError, "wrong approval"):
                self.main("--run", "rehearse", "b" * 64)
            with self.assertRaisesRegex(ValueError, "unapproved action"):
                self.main("--run", "harbor", token)
            with self.assertRaisesRegex(ValueError, "review changed"):
                self.main("--run", "rehearse", token)

    def test_attested_only_in_host_process(self):
        self.assertFalse(host.attested({}, lambda: True))


class Lock(Base):
    def setUp(self):
        super().setUp()
        work = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(shutil.rmtree, work)
        for name, value in (("WORK", work), ("LOCK", work / "builder6-running")):
            p = patch.object(host, name, value)
            p.start()
            self.addCleanup(p.stop)
        self.approval = dict(review_sha256="4" * 64, mode="rehearse")

    def reserve(self):
        return host.reserve("rehearse", self.approval, {}, "5" * 64)

    def test_reserve_and_release(self):
        with self.reserve() as (home, check):
            self.assertTrue(host.LOCK.is_dir())
            self.assertTrue((home / "started.json").is_file())
            self.assertEqual(host.ACTIVE[0], "rehearse")
            self.assertFalse(host.attested(self.approval, check))  # not __main__
        self.assertFalse(os.path.lexists(host.LOCK))
        with self.assertRaises(FileExistsError):  # one trial per receipt
            with self.reserve():
                pass
        self.assertFalse(os.path.lexists(host.LOCK))

    def test_released_on_error(self):
        with self.assertRaisesRegex(RuntimeError, "boom"):
            with self.reserve():
                raise RuntimeError("boom")
        self.assertFalse(os.path.lexists(host.LOCK))

    def test_occupied_lock_refused_and_kept(self):
        host.LOCK.mkdir()
        with self.assertRaisesRegex(ValueError, "already running"):
            with self.reserve():
                self.fail("entered while occupied")
        self.assertTrue(host.LOCK.is_dir())

    def test_replaced_lock_fails_closed(self):
        with self.assertRaisesRegex(ValueError, "reservation changed"):
            with self.reserve():
                host.LOCK.rmdir()
                host.LOCK.mkdir()
        self.assertTrue(host.LOCK.is_dir())  # someone else's reservation is not removed

    def test_stop_file_refuses(self):
        stop = host.LOCK / "STOP"
        real = os.path.lexists
        with patch.object(host.os.path, "lexists", lambda p: p == stop or real(p)):
            with self.assertRaisesRegex(ValueError, "STOP"):
                host.inputs()


class Bytecode(Base):
    """-B only stops writing .pyc files; a cache that is read would run unreviewed bytecode."""

    def tmp(self):
        tmp = Path(tempfile.mkdtemp()).resolve()  # fixtures never go inside the repo
        self.addCleanup(shutil.rmtree, tmp)
        return tmp

    def package(self, mode):
        """pyc_pkg/mod.py says SOURCE; its cached .pyc (unchecked hash, or matching timestamp+size) says POISON."""
        tmp = self.tmp()
        pkg = tmp / "pyc_pkg"
        (pkg / "__pycache__").mkdir(parents=True)
        src, bad = pkg / "mod.py", tmp / "bad.py"
        src.write_bytes(b'V = "SOURCE"\n')
        bad.write_bytes(b'V = "POISON"\n')
        st = src.stat()
        os.utime(bad, ns=(st.st_atime_ns, st.st_mtime_ns))
        py_compile.compile(str(bad), cfile=str(pkg / "__pycache__" / f"mod.{sys.implementation.cache_tag}.pyc"),
                           doraise=True, invalidation_mode=mode)
        return tmp

    def load(self, tmp, name):
        for key in (name, name.split(".")[0]):
            sys.modules.pop(key, None)
        self.addCleanup(lambda: [sys.modules.pop(k, None) for k in (name, name.split(".")[0])])
        importlib.invalidate_caches()
        with patch.object(sys, "path", [str(tmp), *sys.path]):
            return importlib.import_module(name)

    MODES = (py_compile.PycInvalidationMode.UNCHECKED_HASH, py_compile.PycInvalidationMode.TIMESTAMP)

    def test_cached_pyc_not_executed_after_load_runtime(self):
        source = host.inputs()
        for mode in self.MODES:
            with self.subTest(mode.name):
                tmp = self.package(mode)
                with patch.object(sys, "pycache_prefix", None):  # the fixture really poisons a plain -IB import
                    self.assertEqual(self.load(tmp, "pyc_pkg.mod").V, "POISON")
                host.load_runtime(source)
                self.assertEqual(self.load(tmp, "pyc_pkg.mod").V, "SOURCE")
                self.assertEqual(sys.pycache_prefix, str(host.PYCACHE))
                self.assertFalse(os.path.lexists(host.PYCACHE))

    def test_module_already_loaded_from_cache_refused(self):
        for mode in self.MODES:
            with self.subTest(mode.name):
                tmp = self.package(mode)
                with patch.object(sys, "pycache_prefix", None):
                    mod = self.load(tmp, "pyc_pkg.mod")
                self.assertEqual(mod.V, "POISON")
                # __file__ and spec.origin still name the pinned .py; only the cache gives it away.
                self.assertEqual(Path(mod.__file__), tmp / "pyc_pkg/mod.py")
                with patch.object(host, "ROOT", tmp):
                    with self.assertRaisesRegex(ValueError, "unverified module"):
                        host.verify_module("pyc_pkg.mod", mod, {"pyc_pkg/mod.py": "x"})
        clean = self.tmp()
        (clean / "pyc_pkg").mkdir()
        (clean / "pyc_pkg/mod.py").write_bytes(b'V = "SOURCE"\n')
        with patch.object(sys, "pycache_prefix", None):
            mod = self.load(clean, "pyc_pkg.mod")
        with patch.object(host, "ROOT", clean):  # the same module compiled from source passes
            host.verify_module("pyc_pkg.mod", mod, {"pyc_pkg/mod.py": "x"})

    def test_sourceless_module_refused(self):
        tmp = self.tmp()
        (tmp / "sl_src.py").write_bytes(b'V = "SOURCELESS"\n')
        py_compile.compile(str(tmp / "sl_src.py"), cfile=str(tmp / "sl_mod.pyc"), doraise=True)
        (tmp / "sl_src.py").unlink()
        mod = self.load(tmp, "sl_mod")
        self.assertIs(type(mod.__loader__), importlib.machinery.SourcelessFileLoader)
        with patch.object(host, "ROOT", tmp):  # refused even when its path is listed
            with self.assertRaisesRegex(ValueError, "unverified module"):
                host.verify_module("sl_mod", mod, {"sl_mod.pyc": "x"})

    def test_pycache_in_any_pinned_package_refused(self):
        self.assertEqual(len(host.PACKAGES), 11)
        self.assertIn("ops/g1_publication_source", host.PACKAGES)
        self.assertEqual({str(Path(p).parent.as_posix()) for p in host.PROGRAMS} - set(host.PACKAGES), set())
        real = os.path.lexists
        for directory in host.PACKAGES:
            rogue = host.ROOT / directory / "__pycache__"
            with self.subTest(directory), patch.object(host.os.path, "lexists", lambda p: p == rogue or real(p)):
                with self.assertRaisesRegex(ValueError, f"^bytecode cache {re.escape(directory)}$"):
                    host.inputs()
        # An existing redirect target could hold bytecode too.
        with patch.object(host.os.path, "lexists", lambda p: p == host.PYCACHE or real(p)):
            with self.assertRaisesRegex(ValueError, "^bytecode cache$"):
                host.load_runtime(host.inputs())

    def test_pycache_prefix_set_before_first_repo_import(self):
        source = host.inputs()
        seen = []

        class Spy:
            def find_spec(self, name, path=None, target=None):
                if name.split(".")[0] in host.REPO_NAMES:
                    seen.append((name, sys.pycache_prefix))

        keep = {"ops.g1_publication_host", "__main__"}
        with patch.object(sys, "pycache_prefix", None), patch.dict(sys.modules), \
                patch.object(sys, "path", list(sys.path)), patch.object(sys, "meta_path", [Spy(), *sys.meta_path]):
            for name, module in list(sys.modules.items()):
                f = getattr(module, "__file__", None)
                if name not in keep and (name.split(".")[0] in host.REPO_NAMES
                                         or f and Path(f).resolve().is_relative_to(host.ROOT)):
                    del sys.modules[name]
            host.load_runtime(source)  # really re-imports the whole runtime from source
            fresh = [m for n, m in sys.modules.items() if n not in keep and getattr(m, "__cached__", None)
                     and Path(m.__file__).resolve().is_relative_to(host.ROOT)]
        self.assertGreater(len(seen), 10)
        self.assertEqual(seen[0][0], "ops")
        self.assertEqual({prefix for _, prefix in seen}, {str(host.PYCACHE)})
        self.assertGreater(len(fresh), 10)
        for m in fresh:  # every recompiled repo module looks for bytecode only under the missing folder
            self.assertTrue(Path(m.__cached__).is_relative_to(host.PYCACHE), m.__name__)


class Guard(Base):
    """reserve()'s check() re-verifies the modules and the bytecode redirect, not just the files."""

    def test_check_reverifies_modules(self):
        work = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(shutil.rmtree, work)
        source = host.inputs()
        host.load_runtime(source)
        approval = dict(review_sha256="4" * 64, mode="rehearse")
        for name, value in (("WORK", work), ("LOCK", work / "builder6-running"),
                            ("inputs", lambda: source), ("read_approval", lambda *a: approval)):
            p = patch.object(host, name, value)
            p.start()
            self.addCleanup(p.stop)
        with host.reserve("rehearse", approval, source, "5" * 64) as (home, check):
            self.assertIs(check(), True)
            rogue = ModuleType("ops.rogue_late_import")
            rogue.__file__ = str(host.ROOT / "ops/g1_publication_source/test_source.py")
            with inject(rogue.__name__, rogue), self.assertRaisesRegex(ValueError, "unverified module"):
                check()
            with patch.object(sys, "pycache_prefix", None), self.assertRaisesRegex(ValueError, "inputs changed"):
                check()
            self.assertIs(check(), True)


class Validators(Base):
    """Refusals of controls() and rehearsal_release(); the accepting path needs a real rehearsal."""

    def test_controls_refusals(self):
        def row(model, mode, status):
            return dict(model=model, mode=mode, status=status, model_loaded=False, backend_requests=1,
                        other_backend_requests=0, response_sent=True,
                        manifest=dict(evidence_sha256=host.LEGACY, release=None))
        good = {m: [row(m, "disabled", "REFUSED"), row(m, "smoke", "VOCAB_ONLY")] for m in ("nanbeige", "incumbent")}
        with self.assertRaisesRegex(ValueError, "control routes"):
            host.controls({"nanbeige": good["nanbeige"]}, host.LEGACY)
        for key, value in (("status", "PASS"), ("model_loaded", True), ("backend_requests", 2), ("model", "incumbent")):
            rows = json.loads(json.dumps(good))
            rows["nanbeige"][0][key] = value
            with self.subTest(key), self.assertRaisesRegex(ValueError, "invalid control"):
                host.controls(rows, host.LEGACY)
        with self.assertRaisesRegex(ValueError, "invalid control"):
            host.controls(good, "0" * 64)

    def test_rehearsal_release_refusals(self):
        tmp = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(shutil.rmtree, tmp)
        identity = dict(source_sha256="6" * 64)
        approval = dict(base="1" * 40, review_sha256=host.fingerprint(identity))
        receipt = dict(result="PASS", mode="rehearse", model_calls=0, review_base=approval["base"],
                       review_sha256=approval["review_sha256"], evidence=identity, routes={}, teardown={},
                       authority=dict(erased=False, steps=[["start", "a"], ["ready", "b"],
                                                           ["rehearse", "c"], ["finished", "d"]]), **host.HOLD)

        def attempt(changes, message, raw=None):
            body = json.loads(json.dumps(receipt))
            body.update(changes)
            path = tmp / f"r{len(os.listdir(tmp))}.json"
            path.write_bytes(raw if raw is not None else host.wire(body) + b"\n")
            with self.subTest(message, changes=list(changes)), patch.object(host, "REHEARSAL", path):
                with self.assertRaisesRegex(ValueError, message):
                    host.rehearsal_release(dict(approval, rehearsal_sha256=host.digest(path.read_bytes())), identity)

        attempt({}, "control routes")  # every receipt check passes; empty routes then refuse
        attempt({}, "unverified rehearsal", raw=json.dumps(receipt).encode() + b"\n")  # not canonical
        for changes in ({"result": "FAIL"}, {"model_calls": 1}, {"review_base": "2" * 40},
                        {"evidence": dict(source_sha256="7" * 64)}, {"activation": True},
                        {"authority": dict(erased=False, steps=[["ready", "b"], ["start", "a"],
                                                                ["rehearse", "c"], ["finished", "d"]])}):
            attempt(changes, "unverified rehearsal")
        path = tmp / "wrong.json"
        path.write_bytes(host.wire(receipt) + b"\n")
        with patch.object(host, "REHEARSAL", path), self.assertRaisesRegex(ValueError, "wrong rehearsal"):
            host.rehearsal_release(dict(approval, rehearsal_sha256="8" * 64), identity)


if __name__ == "__main__":
    unittest.main()
