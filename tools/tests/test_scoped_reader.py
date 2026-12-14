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
PACKET = ROOT / "ledger/overseer/packets/REC-05-ROOT/a3"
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


def scan(data, attempt, reverse):
    """Check every operation and marker independently of either rollup."""
    def tags(record):
        attrs = record["attributes"]
        values = {item["key"]: next(iter(item["value"].values())) for item in attrs}
        assert len(attrs) == len(values)
        return values

    markers, events = [], []
    for line in data.splitlines():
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
    return markers, events


def raw_counts(day, attempt, reverse, sent):
    markers, events = scan(day.read_bytes(), attempt, reverse)
    assert len(sent) == len(markers) == 4
    assert sorted(markers) == sorted(sent)
    assert sent[0][0] != sent[2][0]
    for first, second in (sent[:2], sent[2:]):
        assert first[0] == second[0] and (first[1], second[1]) == ("traces", "logs")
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

    @contextmanager
    def marker_growth(self, day, inject=None):
        original = runner._ledger_files
        sizes = []

        def hold_first_listing():
            files = original()
            size = files[day][2]
            sizes.append(size)
            if len(sizes) == 1:
                # Wait for the real collector to flush after taking the metadata.
                limit = time.monotonic() + 3
                while time.monotonic() < limit:
                    raw = day.read_bytes()
                    if len(raw) > size and raw.endswith(b"\n") and raw.count(b"hive.receipt.") % 2 == 0:
                        break
                    time.sleep(.005)
                else:
                    self.fail("marker append not observed")
            if inject:
                inject(len(sizes), files)
            return files

        with patch.object(runner, "_ledger_files", hold_first_listing):
            yield sizes
        self.assertGreater(sizes[1], sizes[0])

    def stable_early(self, active, reverse):
        """Wait for the independent raw prior values, unchanged across two reads."""
        deadline, previous = time.monotonic() + 5, None
        while time.monotonic() < deadline:
            raw = active.ledger.read_bytes() if active.ledger.exists() else b""
            if raw and raw == previous and raw.endswith(b"\n"):
                markers, events = scan(raw, self.attempt, reverse)
                if not markers and sorted(events) == [(0, 17, 9), (1, 20, 5)]:
                    return raw
            previous = raw
            time.sleep(.05)
        self.fail("missing initial exports")

    def reconcile(self, reverse):
        with self.launch() as (active, proc):
            for role in fixture.ROLES:
                fixture.export(active, proc, self.attempt + "-" + role, self.canary,
                               span=(role == "builder") != reverse)
            self.stable_early(active, reverse)
            # Both exports are now flushed, so the strict direct read must succeed once.
            self.assertTrue(fixture.recompute(runner._ledger_snapshot(), self.attempt, reverse, early=True))
            log_run = self.attempt + ("-builder" if reverse else "-verifier")
            fixture.export(active, proc, log_run, self.canary, late=True)
            with patch.object(fixture.sender, "_marker", wraps=fixture.sender._marker) as encoded:
                counts, reason = fixture.attempt(self.attempt)
                self.assertEqual((counts, reason), (fixture.TOTAL, None))
                self.assertEqual(encoded.call_count, 2)
                with self.marker_growth(active.ledger) as sizes:
                    replay = fixture.attempt(self.attempt)
                self.assertEqual(replay, (counts, None))
                self.assertGreaterEqual(len(sizes), 4)
                self.assertEqual(sizes[-1], sizes[-2])
                sent = []
                for call in encoded.call_args_list:
                    signal, payload = call.args
                    group, scope, records = t._SIGNALS[signal]
                    sent.append((payload[group][0][scope][0][records][0]["traceId"], signal))
            digest = t.sha(active.ledger)
        self.assertEqual(t.sha(active.ledger), digest)
        self.assertEqual(list(active.ledger.parent.iterdir()), [active.ledger])
        raw = raw_counts(active.ledger, self.attempt, reverse, sent)
        self.assertEqual(raw, counts)
        self.assertTrue(fixture.recompute([active.ledger], self.attempt, reverse))
        print("\n" + json.dumps(dict(synthetic=True, reverse_roles=reverse, work_id=fixture.WID,
            attempt=self.attempt, path=active.ledger.relative_to(PACKET).as_posix(), sha256=digest,
            config_sha256=active.config_sha256, pid=proc.pid, port=active.port,
            marker_snapshot=counts, replay=replay[0], raw_usage=raw, marker_pairs=2,
            append_bytes=sizes[:2], stable_bytes=sizes[-2:], checkout_attempts=len(self.refused))))


class Pipeline(Reader):
    def test_trace_builder(self):
        self.reconcile(False)


class Contract(Reader):
    def test_log_builder(self):
        self.reconcile(True)


class Security(Reader):
    def test_only_private_marker_reads_can_poll_again(self):
        day = self.root / "2001-01-01.jsonl"
        day.write_bytes(b"{}\n")
        info = day.stat()
        stale = {day: (info.st_dev, info.st_ino, 0, info.st_mtime_ns)}
        # Intercept before enumeration, never consult the ambient ledger.
        with patch.object(runner, "_ledger_files", return_value=stale) as lookup:
            with self.assertRaisesRegex(ValueError, "changing ledger"):
                runner._ledger_snapshot()
            send = Mock(return_value=True)
            with t.collector_scope(50123, receipt_sender=send):
                self.unknown(fixture.attempt(self.attempt))
            self.assertEqual(send.call_count, 2)
            self.assertEqual(lookup.call_count, 2)

    def test_early_append_stays_strict_then_stable(self):
        original = runner._ledger_files
        with self.launch() as (active, proc):
            fixture.export(active, proc, self.attempt + "-builder", self.canary, span=True)
            limit = time.monotonic() + 5
            while not (active.ledger.exists() and active.ledger.read_bytes().endswith(b"\n")):
                self.assertLess(time.monotonic(), limit, "first export missing")
                time.sleep(.01)
            calls = []

            def append_after_listing():
                files = original()
                calls.append(files[active.ledger][2])
                if len(calls) == 1:
                    # A real export lands after the first metadata and bytes were taken.
                    fixture.export(active, proc, self.attempt + "-verifier", self.canary)
                    limit = time.monotonic() + 5
                    while active.ledger.stat().st_size <= calls[0]:
                        self.assertLess(time.monotonic(), limit, "second export missing")
                        time.sleep(.005)
                return files

            with patch.object(runner, "_ledger_files", append_after_listing):
                with self.assertRaisesRegex(ValueError, "changing ledger"):
                    runner._ledger_snapshot()
            self.assertEqual(len(calls), 2)
            self.assertGreater(calls[1], calls[0])
            self.stable_early(active, False)
            self.assertTrue(fixture.recompute(runner._ledger_snapshot(), self.attempt, False, early=True))

    def test_drift_after_real_append(self):
        with self.launch() as (active, proc):
            day = active.ledger
            for role in fixture.ROLES:
                fixture.export(active, proc, self.attempt + "-" + role, self.canary, span=role == "builder")
            self.assertEqual(fixture.attempt(self.attempt), (dict(input_tokens=37, output_tokens=14), None))

            # Inject drift at the retry, leaving the real output intact.
            # A blind retry would see valid measurements on the following poll.
            def drift(index, files):
                if index != 3 and not (index == 4 and mode == "malformed"):
                    return
                device, inode, _, stamp, data, _ = files[day]
                if mode == "replace":
                    inode = self.root.stat().st_ino
                elif mode == "shrink":
                    data = data[:-1]
                elif mode == "mtime":
                    stamp += 1
                elif mode in ("rewrite", "prefix"):
                    data = data.replace(b"redacted", b"Redacted", 1)
                    if mode == "prefix":
                        data += b"\n"
                elif mode == "malformed":
                    data += b"{\n"
                elif mode == "missing":
                    files.clear()
                    return
                size = 32 * 1024 * 1024 + 1 if mode == "oversize" else len(data)
                meta = device, inode, size, stamp
                files[day] = *meta, data, meta

            modes = ("replace", "shrink", "mtime", "rewrite", "prefix", "missing", "malformed", "oversize")
            for mode in modes:
                with self.subTest(mode=mode), self.marker_growth(day, drift) as sizes:
                    self.unknown(fixture.attempt(self.attempt))
                    self.assertEqual(len(sizes), 4 if mode == "malformed" else 3)

            with patch.object(t, "time", wraps=time) as clock:
                def expire(index, files):
                    if index == 2:
                        clock.monotonic.return_value = time.monotonic() + 6
                with self.marker_growth(day, expire) as sizes:
                    self.unknown(fixture.attempt(self.attempt))
                    self.assertEqual(len(sizes), 2)

            def link(index, files):
                if index == 2:
                    (self.root / "alias").hardlink_to(day)

            with self.marker_growth(day, link) as sizes:
                self.unknown(fixture.attempt(self.attempt))
                self.assertEqual(len(sizes), 2)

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
