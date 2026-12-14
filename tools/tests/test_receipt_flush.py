"""Offline scoped collector receipts. Only synthetic events and packet-local fixtures."""
from contextvars import Context
import json
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scaffold/runner"))
with patch.dict(sys.modules, yaml=SimpleNamespace(safe_load=json.loads)):
    import run_workorder as runner
    import test_usage_receipts as fixture

telemetry = runner.telemetry
PORT = 50123
EARLY = [fixture.span(inp=17, out=9), fixture.log(cache_read_tokens=0, cache_creation_tokens=0)]
LATE = fixture.log(**{"event.sequence": 3}, input_tokens=3, output_tokens=2,
                   cache_read_tokens=0, cache_creation_tokens=0)


def steps():
    return [{"role": role, "class": "A", "exit_code": 0, "stop_reason": None,
             "events": [dict(event="finish", state="WAITING_VERIFICATION", role=role,
                             attempt_id=fixture.ATTEMPT, run_id=fixture.ATTEMPT + "-" + role,
                             work_id=fixture.WID)]} for role in ("builder", "verifier")]


def attempt(complete=True, events=None):
    return runner._attempt_tokens(fixture.WID, fixture.ATTEMPT, steps() if events is None else events, complete)


def days(*rows):
    return [runner._DailyLedger(b"".join(json.dumps(row).encode() + b"\n" for row in rows))]


class Offline(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch("socket.socket", side_effect=AssertionError))
        self.enterContext(patch("subprocess.Popen", side_effect=AssertionError))
        self.now = 100.0
        self.sent = {}
        self.send = Mock(side_effect=self.accept)
        self.snapshot = self.enterContext(patch.object(runner, "_ledger_snapshot",
                                                       side_effect=lambda: days(*EARLY, *self.sent.values())))
        self.enterContext(patch.object(telemetry, "time", SimpleNamespace(
            time_ns=lambda: 1797000000000000000, monotonic=lambda: self.now, sleep=self.sleep)))

    def sleep(self, seconds):
        self.assertGreater(seconds, 0)
        self.assertLessEqual(seconds, 0.2)
        self.now += seconds

    def accept(self, signal, payload, deadline):
        self.sent[signal] = payload
        return True

    def unknown(self, result):
        counts, reason = result
        self.assertEqual(counts, {"input_tokens": None, "output_tokens": None})
        self.assertTrue(reason)
        self.assertNotIn("canary", reason)


class Flush(Offline):
    def test_late_verifier_and_reexports(self):
        self.assertEqual(attempt(), (dict(input_tokens=37, output_tokens=14), None))
        self.snapshot.reset_mock()

        def export():
            trace, log = self.sent.values()
            return [days(*EARLY), days(*EARLY, trace),
                    days(*EARLY, trace, LATE, LATE, log, *EARLY)][self.snapshot.call_count - 1]

        self.snapshot.side_effect = export
        with telemetry.collector_scope(PORT, receipt_sender=self.send):
            self.assertEqual(attempt(), (dict(input_tokens=40, output_tokens=16), None))
        self.assertEqual(self.snapshot.call_count, 3)
        self.assertEqual([(c.args[0], c.args[2]) for c in self.send.call_args_list],
                         [("traces", 105.0), ("logs", 105.0)])
        self.assertGreater(self.now, 100.0)

    def test_reverse_roles_delayed_trace(self):
        initial = [fixture.log(fixture.BUILDER), fixture.span(fixture.VERIFIER)]
        late = fixture.span(fixture.VERIFIER, "review", 7, 2)

        def export():
            log = self.sent["logs"]
            if self.snapshot.call_count == 1:
                return days(*initial, log)
            return days(*initial, log, late, self.sent["traces"])

        self.snapshot.side_effect = export
        with telemetry.collector_scope(PORT, receipt_sender=self.send):
            self.assertEqual(attempt(), (dict(input_tokens=41, output_tokens=11), None))
        self.assertEqual(self.snapshot.call_count, 2)

    def test_fresh_markers_and_unmetered_schema(self):
        with telemetry.collector_scope(PORT, receipt_sender=self.send):
            self.assertIsNone(attempt()[1])
            old = list(self.sent.values())
            self.snapshot.side_effect = lambda: days(*EARLY, *old)
            self.unknown(attempt())
        self.assertNotEqual(old, list(self.sent.values()))
        self.assertAlmostEqual(self.now, 105)
        for signal, payload in self.sent.items():
            text = json.dumps(payload)
            for forbidden in ("token", "api_request", "executor.class", fixture.WID, fixture.ATTEMPT):
                self.assertNotIn(forbidden, text)
            if signal == "traces":
                event = payload["resourceSpans"][0]["scopeSpans"][0]["spans"][0]
                self.assertEqual(event["startTimeUnixNano"], event["endTimeUnixNano"])
                stamp = event["startTimeUnixNano"]
            else:
                event = payload["resourceLogs"][0]["scopeLogs"][0]["logRecords"][0]
                stamp = event["timeUnixNano"]
            self.assertRegex(stamp, r"^[1-9][0-9]{18}$")
            for key, size in (("traceId", 32), ("spanId", 16)):
                self.assertRegex(event[key], rf"^[0-9a-f]{{{size}}}$")
                self.assertNotEqual(int(event[key], 16), 0)


class Contract(Offline):
    def test_missing_sender_context_isolation_and_unwind(self):
        with telemetry.collector_scope(PORT, receipt_sender=self.send):
            with self.assertRaises(InterruptedError), telemetry.collector_scope(PORT + 1):
                self.unknown(attempt())
                self.snapshot.assert_not_called()
                raise InterruptedError
            self.assertIsNone(Context().run(attempt)[1])
            self.send.assert_not_called()
            self.assertIsNone(attempt()[1])
            self.assertNotIn("hive.receipt", json.dumps(runner.child_env(fixture.WID, "BUILD", fixture.BUILDER)))
        self.assertIsNone(attempt()[1])
        self.assertEqual(self.send.call_count, 2)
        self.assertEqual(self.snapshot.call_count, 3)

    def test_ineligible_never_sends(self):
        broken = steps()
        broken[-1]["events"][-1]["run_id"] = fixture.BUILDER
        with telemetry.collector_scope(PORT, receipt_sender=self.send):
            self.unknown(attempt(False))
            self.unknown(attempt(events=broken))
        self.send.assert_not_called()
        self.snapshot.assert_not_called()

    def test_nonacceptance_error_or_overrun(self):
        for reply in (False, 1, None, ValueError("canary")):
            with self.subTest(reply=reply), telemetry.collector_scope(PORT, receipt_sender=self.send):
                self.send.side_effect = [True, reply]
                self.unknown(attempt())

        def late(signal, payload, deadline):
            self.now = deadline
            return True

        with telemetry.collector_scope(PORT, receipt_sender=late):
            self.unknown(attempt())
        self.snapshot.assert_not_called()

    def test_snapshot_overrun(self):
        def slow():
            self.now += 5
            return days(*EARLY, *self.sent.values())
        self.snapshot.side_effect = slow
        with telemetry.collector_scope(PORT, receipt_sender=self.send):
            self.unknown(attempt())


class Verdict(unittest.TestCase):
    def test_sender_failure_preserves_failed_verdict(self):
        packet = ROOT / "ledger/overseer/packets/REC-05-FLUSH/a1"
        self.enterContext(patch.object(fixture, "PACKET", packet))
        host = fixture.Receipts()
        self.addCleanup(host.doCleanups)
        host.setUp()
        host.verdict = "FAIL"
        fixture.write(host.day, *EARLY)
        send = Mock(side_effect=RuntimeError("canary"))
        with telemetry.collector_scope(PORT, receipt_sender=send):
            record = host.receipt(status="FAIL")
        send.assert_called_once()
        self.assertEqual(record["status_reason"], runner.FRESH_VERDICT)


class Security(Offline):
    def test_missing_partial_or_split_markers(self):
        for mode in ("none", "logs", "traces", "alternating"):
            def export():
                if mode == "none":
                    return days(*EARLY)
                key = ("logs", "traces")[self.snapshot.call_count % 2] if mode == "alternating" else mode
                return days(*EARLY, self.sent[key])
            self.now = 100
            self.snapshot.side_effect = export
            with self.subTest(mode=mode), telemetry.collector_scope(PORT, receipt_sender=self.send):
                self.unknown(attempt())
                self.assertAlmostEqual(self.now, 105)

    def test_duplicate_markers_or_bad_usage(self):
        for extra in (lambda: self.sent["traces"], lambda: self.sent["logs"],
                      lambda: fixture.span(inp=-1), lambda: fixture.span(inp=999), lambda: "canary"):
            self.snapshot.side_effect = lambda: days(*EARLY, *self.sent.values(), extra())
            with self.subTest(extra=extra), telemetry.collector_scope(PORT, receipt_sender=self.send):
                self.unknown(attempt())

    def test_malformed_marker_or_substring_spoof(self):
        for fault in ("tag", "shape", "extra", "duplicate", "suffix", "id", "timestamp", "resource", "wrong-kind"):
            def corrupt():
                obj = self.sent["logs"]["resourceLogs"][0]
                row = obj["scopeLogs"][0]["logRecords"][0]
                tags = row["attributes"]
                if fault == "tag":
                    tags[0]["value"]["intValue"] = "0"
                elif fault == "shape":
                    tags[0]["stray"] = "canary"
                elif fault == "extra":
                    tags.extend(fixture.attributes({"input_tokens": 7}))
                elif fault == "duplicate":
                    tags.append(tags[0])
                elif fault == "suffix":
                    tags[-1]["value"]["stringValue"] += "suffix"
                elif fault == "id":
                    row["spanId"] = "0" * 16
                elif fault == "timestamp":
                    row["timeUnixNano"] = "1"
                elif fault == "resource":
                    obj["resource"]["attributes"].clear()
                else:
                    tags[0]["value"]["stringValue"] = "hive.receipt.traces"
                return days(*EARLY, *self.sent.values())
            self.snapshot.side_effect = corrupt
            with self.subTest(fault=fault), telemetry.collector_scope(PORT, receipt_sender=self.send):
                self.unknown(attempt())


if __name__ == "__main__":
    cases = {"test": ["Flush"], "contract": ["Contract", "Verdict"], "security": ["Security"]}
    if len(sys.argv) == 2 and sys.argv[1] in cases:
        sys.argv[1:] = cases[sys.argv[1]]
    unittest.main(testRunner=unittest.TextTestRunner(stream=sys.stdout, verbosity=2))
