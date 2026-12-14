"""Pinned Windows collector to the unmodified Class A receipt entry point."""
from contextlib import contextmanager
from contextvars import Context, copy_context
import json
from pathlib import Path
import secrets
import sys
import tempfile
import time
import unittest
from unittest.mock import Mock, patch

HERE = Path(__file__).absolute()
ROOT = HERE.parents[2]
PACKET = ROOT / "ledger/overseer/packets/REC-05-ROOT/a1"
assert __debug__ and sys.version_info[:2] == (3, 11) and sys.platform == "win32"
assert Path.cwd() == ROOT and PACKET.resolve(strict=True) == PACKET
assert not (ROOT / "ledger/overseer/STOP").exists()
sys.path.insert(0, str(HERE.parent))
import test_scoped_collector as fixture  # Synthetic exporter only. No YAML parsing.

runner, sc, t = fixture.runner, fixture.sc, fixture.t
assert runner.ROOT == ROOT == t.ROOT and t is sc.telemetry is fixture.sender.telemetry
for module, path in ((fixture, "tools/tests/test_scoped_collector.py"),
                     (runner, "scaffold/runner/run_workorder.py"), (t, "tools/telemetry.py"),
                     (sc, "tools/scoped_collector.py"), (fixture.sender, "tools/receipt_sender.py"),
                     (fixture.rollup, "tools/ledger_rollup.py")):
    assert Path(module.__file__).resolve(strict=True) == ROOT / path


def raw_counts(day, attempt, reverse):
    """Check every operation and marker independently of either rollup."""
    def tags(record):
        attrs = record["attributes"]
        values = {item["key"]: next(iter(item["value"].values())) for item in attrs}
        assert len(attrs) == len(values)
        return values

    markers, events = [], []
    for line in day.read_bytes().splitlines():
        envelope = json.loads(line)
        for signal, kind, rows in (("logs", "Logs", "logRecords"), ("traces", "Spans", "spans")):
            log = signal == "logs"
            for group in envelope.get("resource" + kind, []):
                base = tags(group["resource"])
                run = base["hive.run_id"]
                for scope in group["scope" + kind]:
                    for item in scope[rows]:
                        attrs = tags(item)
                        if base.get("service.name") == "hive.receipt":
                            assert item["traceId"] == run
                            assert attrs == {"request.id": run, "event.name": "hive.receipt." + signal}
                            markers.append((run, signal))
                            continue
                        assert base["executor.class"] == "A" and base["work_id"] == fixture.WID
                        assert run == attempt + ("-builder" if log == reverse else "-verifier")
                        if log:
                            assert attrs["session.id"] == run and attrs["event.name"] == "api_request"
                        prefix = "" if log else "gen_ai.usage."
                        events.append((int(attrs["event.sequence"]) if log else 0,
                                       int(attrs[prefix + "input_tokens"]), int(attrs[prefix + "output_tokens"])))
    assert len(markers) == 2 and {signal for _, signal in markers} == {"traces", "logs"}
    assert markers[0][0] == markers[1][0]
    assert sorted(events) == [(0, 17, 9), (1, 20, 5), (2, 3, 2)]
    return dict(input_tokens=sum(x for _, x, _ in events), output_tokens=sum(y for _, _, y in events))


class Reader(unittest.TestCase):
    def setUp(self):
        self.assertFalse((ROOT / "ledger/overseer/STOP").exists())
        self.root = Path(tempfile.mkdtemp(dir=PACKET, prefix="builder-reader-"))
        self.owner = fixture.listeners(port=4318)
        self.attempt = secrets.token_hex(16)
        self.canary = secrets.token_hex(16)
        self.refused = []
        original = runner.protected_path

        def guard(root, entry):
            # Refuse even an attempted fallback, before the first directory stat.
            if root != self.root or runner.ROOT != ROOT:
                self.refused.append(True)
                raise AssertionError("unexpected ledger root")
            return original(root, entry)

        self.enterContext(patch.object(runner, "protected_path", guard))
        self.default_route()

    def default_route(self):
        self.assertEqual(runner.ROOT, ROOT)
        self.assertEqual(fixture.route(), (t.ENDPOINT, None))
        self.assertIsNone(t._private_ledger.get())

    def tearDown(self):
        self.default_route()
        self.assertEqual(self.refused, [])
        self.assertEqual(fixture.listeners(port=4318), self.owner)
        for path in self.root.rglob("*"):
            if path.is_file():
                self.assertFalse(self.canary.encode() in path.read_bytes(), "test data escaped")

    def unknown(self, result):
        counts, reason = result
        self.assertEqual(counts, fixture.UNKNOWN)
        self.assertTrue(reason and self.canary not in reason)

    @contextmanager
    def launch(self):
        with patch.object(sc, "_ready", wraps=sc._ready) as ready:
            try:
                with sc.scoped_collector(self.root) as active:
                    proc, port = ready.call_args.args
                    self.assertEqual((active.pid, active.port), (proc.pid, port))
                    self.assertNotEqual(port, 4318)
                    self.assertEqual(fixture.route()[0], f"http://127.0.0.1:{port}")
                    self.assertTrue(callable(fixture.route()[1]))
                    Context().run(self.default_route)
                    copied = copy_context()
                    yield active, proc
            finally:
                if ready.called:
                    fixture.released(self.root, *ready.call_args.args)
                    self.default_route()
        self.expired(copied)

    def expired(self, copied):
        with self.assertRaises(ValueError):
            copied.run(runner._ledger_snapshot)
        with self.assertRaises(ValueError):
            copied.run(fixture.route)
        self.unknown(copied.run(fixture.attempt, self.attempt))

    def reconcile(self, reverse):
        with self.launch() as (active, proc):
            for role in fixture.ROLES:
                fixture.export(active, proc, self.attempt + "-" + role, self.canary,
                               span=(role == "builder") != reverse)
            deadline = time.monotonic() + 5
            while not fixture.recompute(runner._ledger_snapshot(), self.attempt, reverse, early=True):
                if time.monotonic() >= deadline:
                    self.fail("missing initial exports")
                time.sleep(.05)
            log_run = self.attempt + ("-builder" if reverse else "-verifier")
            fixture.export(active, proc, log_run, self.canary, late=True)
            counts, reason = fixture.attempt(self.attempt)
            self.assertEqual((counts, reason), (fixture.TOTAL, None))
            digest = t.sha(active.ledger)
        self.assertEqual(t.sha(active.ledger), digest)
        self.assertEqual(list(active.ledger.parent.iterdir()), [active.ledger])
        raw = raw_counts(active.ledger, self.attempt, reverse)
        self.assertEqual(raw, counts)
        self.assertTrue(fixture.recompute([active.ledger], self.attempt, reverse))
        print("\n" + json.dumps(dict(synthetic=True, reverse_roles=reverse, work_id=fixture.WID,
            attempt=self.attempt, path=active.ledger.relative_to(PACKET).as_posix(), sha256=digest,
            config_sha256=active.config_sha256, pid=proc.pid, port=active.port,
            marker_snapshot=counts, raw_usage=raw, marker_pairs=1, checkout_attempts=len(self.refused))))


class Pipeline(Reader):
    def test_trace_builder(self):
        self.reconcile(False)


class Contract(Reader):
    def test_log_builder(self):
        self.reconcile(True)


class Security(Reader):
    def test_workspace_substitution_before_launch(self):
        child = sc._child

        @contextmanager
        def replace_after_validation(*args, **kwargs):
            self.assertTrue(kwargs["validate"])
            with child(*args, **kwargs) as process:
                yield process
            folder = self.root / "ledger/otel"
            folder.rename(self.root / "old")
            folder.mkdir()

        with (patch.object(sc, "_child", replace_after_validation),
              self.assertRaisesRegex(ValueError, "workspace changed"), sc.scoped_collector(self.root)):
            self.fail("replacement accepted")

    def test_incomplete_wrong_run_and_wrong_work(self):
        with self.launch() as (active, proc):
            fixture.export(active, proc, self.attempt + "-builder", self.canary, span=True)
            fixture.export(active, proc, "previous-verifier", self.canary)
            self.unknown(fixture.attempt(self.attempt))
            fixture.export(active, proc, self.attempt + "-verifier", self.canary)
            other = "HX-OTHER"
            steps = [{"role": role, "class": "A", "exit_code": 0, "stop_reason": None,
                      "events": [dict(event="finish", state="WAITING_VERIFICATION", role=role,
                                      attempt_id=self.attempt, run_id=self.attempt + "-" + role, work_id=other)]}
                     for role in fixture.ROLES]
            self.unknown(runner._attempt_tokens(other, self.attempt, steps, True))
        self.assertTrue(fixture.recompute([active.ledger], self.attempt, False, early=True))

    def test_active_directory_change_route_mismatch_and_stop(self):
        with self.assertRaises(InterruptedError), self.launch() as (active, proc):
            copied = copy_context()
            folder = active.ledger.parent
            replacement = (self.root / "scratch").lstat()
            original = Path.lstat
            for changed in (self.root, folder.parent, folder):
                def lstat(path):
                    return replacement if path == changed else original(path)
                with patch.object(Path, "lstat", lstat):
                    with self.assertRaisesRegex(ValueError, "workspace changed"):
                        runner._ledger_files()
                    self.unknown(fixture.attempt(self.attempt))
            other = Mock()
            with t.collector_scope(active.port, receipt_sender=other):
                self.unknown(fixture.attempt(self.attempt))
                with self.assertRaises(ValueError):
                    runner._ledger_files()
            other.assert_not_called()
            self.assertEqual(fixture.route()[0], f"http://127.0.0.1:{active.port}")
            (self.root / "STOP").touch(exist_ok=False)
            self.unknown(fixture.attempt(self.attempt))
            with self.assertRaises(InterruptedError):
                runner._ledger_files()
        self.expired(copied)

    def test_extra_file_and_host_failure(self):
        with self.assertRaises(KeyboardInterrupt), self.launch() as (active, proc):
            copied = copy_context()
            extra = active.ledger.with_name("2001-01-01.jsonl")
            extra.touch(exist_ok=False)
            with self.assertRaises(ValueError):
                runner._ledger_snapshot()
            self.unknown(fixture.attempt(self.attempt))
            raise KeyboardInterrupt
        self.expired(copied)


if __name__ == "__main__":
    sys.argv[1] = {"test": "Pipeline", "contract": "Contract", "security": "Security"}[sys.argv[1]]
    unittest.main(testRunner=unittest.TextTestRunner(stream=sys.stdout, verbosity=2))
