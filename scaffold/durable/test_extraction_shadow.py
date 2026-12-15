"""Run test, contract or security in the dedicated WSL checkout. Synthetic only."""
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import threading
import time
import types
import unittest
from unittest.mock import patch

path = Path(__file__).resolve().with_name("extraction_shadow.py")
shadow = types.ModuleType("extraction_shadow")
shadow.__file__ = str(path)
exec(compile(path.read_bytes(), str(path), "exec"), vars(shadow))
host = shadow._host
verify = shadow._verifier.verify


class Tracked(unittest.TestCase):
    def setUp(self):
        host._platform()
        shadow._Stop(None).check()
        self.key = os.urandom(32)
        self.fds = set(os.listdir("/proc/self/fd"))
        self.children = []
        self.scratch = []
        spawn = subprocess.Popen

        def launch(args, **options):
            self.assertTrue(args == host._COMMAND and options["env"] == host._ENV)
            self.assertTrue(options["close_fds"] and options["start_new_session"])
            directory = Path(options["cwd"])
            self.assertTrue(directory.parent == host._PACKET)
            self.scratch.append(directory)
            child = spawn(args, **options)
            self.children.append(child)
            return child

        self.enterContext(patch.object(subprocess, "Popen", launch))

    def tearDown(self):
        for child in self.children:
            self.assertIsNotNone(child.returncode)
            self.assertTrue(child.stdin.closed and child.stdout.closed)
            with self.assertRaises(ChildProcessError):
                os.waitpid(child.pid, os.WNOHANG)
        self.assertFalse(any(p.exists() for p in self.scratch))
        self.assertTrue(self.fds == set(os.listdir("/proc/self/fd")))


class Measurement(Tracked):
    def test_frozen_comparison_and_private_replay(self):
        stages, sent = [], []
        read, write = os.read, os.write
        batch, choose = shadow._batch, shadow._choose

        def open_batch(evaluation, previous=()):
            stages.append(("evaluation" if evaluation else "development", len(self.children)))
            return batch(evaluation, previous)

        def freeze(rows):
            stages.append(("freeze", len(self.children)))
            return choose(rows)

        def receive(fd, count):
            data = read(fd, count)
            if data == host._READY:
                sent.append(bytearray())
            return data

        def send(fd, data):
            self.assertTrue(len(sent) == len(self.children) > 0)
            self.assertTrue(fd == self.children[-1].stdin.fileno())
            size = write(fd, data)
            sent[-1].extend(data[:size])
            return size

        start = time.monotonic_ns()
        with (patch.object(os, "read", receive), patch.object(os, "write", send),
              patch.object(shadow, "_batch", open_batch), patch.object(shadow, "_choose", freeze),
              patch.object(host._verifier, "verify", wraps=verify) as scorer):
            original, report = shadow.run(binding_key=self.key)
        print(json.dumps(dict(measured=report, launches=len(self.children),
                              elapsed_ns=time.monotonic_ns() - start)), flush=True)
        dev, evaluation = report
        self.assertEqual(stages, [("development", 0), ("freeze", 18), ("evaluation", 18)])
        self.assertTrue(dev["choice"] == "correction" and evaluation is not None)
        self.assertTrue(not dev["unavailable"] and not evaluation["unavailable"])
        self.assertTrue(not dev["can_promote"] and not evaluation["can_promote"])
        self.assertTrue(all(child.returncode == 0 for child in self.children))
        self.assertEqual((len(sent), len(self.children), scorer.call_count), (38, 38, 38))
        train = batch(False)
        test = batch(True, train)
        schedule = [*shadow._schedule(train), *shadow._schedule(test, dev["choice"])]
        for i, ((identity, job, target, document), call) in enumerate(
                zip(schedule, scorer.call_args_list, strict=True)):
            self.assertTrue(sent[i] == document.encode())
            self.assertTrue(call.args[0] == job and call.args[2] == target)
            self.assertTrue(call.args[1].keys() == {"completion"})
            if i >= 18:
                self.assertTrue(identity["arm"] == ("baseline" if i % 4 in (2, 1) else "selected"))
        self.assertTrue([s["calls"] for s in dev["costs"].values()] == [6]*3)
        self.assertTrue([s["calls"] for s in evaluation["costs"].values()] == [10]*2)
        _, rows, _ = json.loads(original.development[32:])
        span = json.loads(rows[0]["completion"])["code"]["spans"][0]
        self.assertTrue(span["quote"] == train[0][0]["document"][span["start"]:span["end"]]
                        and span["start"] == 6 and span["end"] == 8)
        self.assertTrue(rows[0]["passed"] is False and rows[0]["binding"] is not None)
        # E08 has the same content twice. The original scorer must reject offset 6.
        self.assertTrue(evaluation["cases"]["E08"] == {"baseline": False, "selected": True})
        with (patch.object(host, "_produce", side_effect=AssertionError) as producer,
              patch.object(shadow, "_choose", side_effect=AssertionError),
              patch.object(host._verifier, "verify", wraps=verify) as fresh):
            self.assertTrue(shadow.replay(original, binding_key=self.key) == report)
            self.assertEqual(fresh.call_count, 38)
            self.assertIsNone(shadow.replay(original, binding_key=os.urandom(32)))
            self.check_changes(original)
            with patch.object(host._verifier, "_load", side_effect=ValueError):
                self.assertIsNone(shadow.replay(original, binding_key=self.key))
            producer.assert_not_called()
        self.assertEqual(len(self.children), 38)

    def check_changes(self, original):
        def changed(edit):
            data = json.loads(original.evaluation[32:])
            edit(data[1], data[2])
            return original._replace(evaluation=original.evaluation[:32] + shadow._encode(data))

        changes = [
            original._replace(evaluation=None),
            shadow.Evidence(*reversed(original)),
            changed(lambda r, s: r.pop()),
            changed(lambda r, s: r.__setitem__(1, r[0])),
            changed(lambda r, s: r.reverse()),
            changed(lambda r, s: s.update(choice="last")),
            changed(lambda r, s: s.update(can_promote=True)),
            changed(lambda r, s: r[0].update(calls=0)),
            changed(lambda r, s: r[0].update(projected=r[0]["job"])),
            changed(lambda r, s: r[0].update(completion=r[1]["completion"])),
            changed(lambda r, s: r[0].update(wall_ns=0)),
            changed(lambda r, s: r[0].update(passed=True)),
            changed(lambda r, s: r[0].update(activation=False)),
        ]
        for altered in changes:
            self.assertIsNone(shadow.replay(altered, binding_key=self.key))

    def test_rollback_separate_control(self):
        job = dict(work_id="rollback", route="HIVE-429", version="1",
                   document="name: J\ncorrection\nname: V\n")
        target = dict(name=dict(status="value", spans=[
            dict(quote="V", value="V", start=25, end=26)]), city=None, code=None)
        with patch.object(shadow, "project", side_effect=AssertionError):
            result = host.run(job, target, binding_key=self.key)
        self.assertTrue(result.passed is False and result.binding is not None)
        self.assertTrue(json.loads(result.completion)["name"]["spans"][0]["start"] == 6)
        self.assertEqual(len(self.children), 1)


class Contract(Tracked):
    def test_projection_grammar_and_unicode(self):
        text = ("name: U\r\ncorrection\r\nname: Й\r\ncorrection \nname: X\n"
                "city: Y\nCorrection\ncity: Z\ncode: \ncode: 🌼\ncorrection\n\ncode: F")
        self.assertTrue(shadow.project(text, "first") == text)
        self.assertTrue(shadow.project(text, "correction") == (
            "    : U\r\ncorrection\r\nname: Й\r\ncorrection \n    : X\n"
            "city: Y\nCorrection\n    : Z\ncode: \ncode: 🌼\ncorrection\n\n    : F"))
        self.assertTrue(shadow.project(text, "last") == (
            "    : U\r\ncorrection\r\n    : Й\r\ncorrection \nname: X\n"
            "    : Y\nCorrection\ncity: Z\ncode: \n    : 🌼\ncorrection\n\ncode: F"))
        for rule in shadow._RULES:
            self.assertTrue(shadow.project("🌼"*2048, rule) == "🌼"*2048)
            for doc in (b"bytes", None, "\udfff", " ", "x"*2049):
                with self.assertRaises(ValueError):
                    shadow.project(doc, rule)
        for rule in (None, b"last", "official", "Last"):
            with self.assertRaises(ValueError):
                shadow.project(text, rule)
        with self.assertRaises(TypeError):
            shadow.project(text, "first", target=True)

    def test_closed_input_and_no_alternate_cohorts(self):
        with self.assertRaises(TypeError):
            shadow.run(binding_key=self.key, documents=["undeclared"])
        with self.assertRaises(ValueError):
            shadow.run(binding_key=b"")
        for field in ("_DEVELOPMENT", "_EVALUATION"):
            with patch.object(shadow, field, getattr(shadow, field) + " "):
                with self.assertRaises(ValueError):
                    shadow._batch(field == "_EVALUATION")
        with self.assertRaises(ValueError):
            shadow._batch(True, shadow._batch(True))
        self.assertFalse(self.children)

    def test_injected_ties_losses_and_incomplete_evidence(self):
        rows = [dict(arm=r, passed=True) for r in shadow._RULES]
        self.assertEqual(shadow._choose(rows), "first")
        rows[0]["passed"] = False
        self.assertEqual(shadow._choose(rows), "first")
        rows[1]["passed"] = False
        self.assertEqual(shadow._choose(rows), "correction")
        rows[0]["passed"] = None
        self.assertIsNone(shadow._choose(rows))
        pairs = []
        for i, pair in enumerate(((True, False), (False, True), (False, True), (False, False))):
            for arm, passed in zip(("baseline", "selected"), pair):
                pairs.append(dict(arm=arm, case=i, passed=passed, calls=1, wall_ns=9, unavailable=None))
        loss = shadow._summary(pairs, "last", True)
        self.assertTrue(loss["wins"] == [1, 2] and loss["regressions"] == [0])
        self.assertTrue(loss["favorable"] is False)
        pairs[0].update(passed=None, unavailable="timeout")
        partial = shadow._summary(pairs, "last", True)
        self.assertTrue(partial["unknown"] == [0] and partial["favorable"] is None)
        self.assertTrue(partial["costs"]["baseline"]["wrong"] == 3)
        self.assertTrue(partial["costs"]["baseline"]["unavailable"] == 1)

    def test_injected_missing_scores_do_not_open_evaluation(self):
        with (patch.object(host, "_produce", side_effect=host.BoundaryError("timeout")) as fake,
              patch.object(shadow, "_batch", wraps=shadow._batch) as batch):
            evidence, (dev, measured) = shadow.run(binding_key=self.key)
            self.assertIsNone(measured)
            self.assertIsNone(dev["choice"])
            self.assertTrue(all(row["unavailable"] == 6 and row["wrong"] == 0
                                for row in dev["costs"].values()))
            self.assertIsNone(shadow.replay(evidence, binding_key=self.key))
            self.assertEqual((batch.call_count, fake.call_count), (1, 18))
        with (patch.object(host, "_produce", return_value="{}"),
              patch.object(host._verifier, "verify", return_value=dict(passed=False, binding=None))):
            trial = next(shadow._schedule(shadow._batch(False)))
            row = shadow._observe(*trial, self.key, shadow._Stop(None))
            self.assertTrue(row["unavailable"] == "verifier" and row["passed"] is None)
        self.assertFalse(self.children)


class Security(Tracked):
    def test_controlled_cancellation_after_real_second_handshake(self):
        event = threading.Event()
        read = os.read

        def interrupt(fd, count):
            data = read(fd, count)
            if data == host._READY and len(self.children) == 2:
                event.set()
            return data

        with (patch.object(os, "read", interrupt), patch.object(host._verifier, "verify", wraps=verify) as scored,
              self.assertRaisesRegex(host.BoundaryError, "cancelled")):
            shadow.run(binding_key=self.key, cancel=event)
        self.assertTrue(event.is_set())
        self.assertEqual(scored.call_count, 1)
        self.assertEqual([c.returncode for c in self.children], [0, -signal.SIGKILL])

    def test_injected_stop_paths_and_cancellation(self):
        exists = Path.exists
        for signal_path in (host._OVERSEER / "STOP", shadow._ROOT / "STOP",
                            shadow._PACKETS / "W25-SHADOW/a1/STOP"):
            def requested(path, **kwargs):
                return path == signal_path or exists(path, **kwargs)
            with patch.object(Path, "exists", requested), self.assertRaises(host.BoundaryError):
                shadow.run(binding_key=self.key)
        event = threading.Event()
        event.set()
        with self.assertRaises(host.BoundaryError):
            shadow.run(binding_key=self.key, cancel=event)
        self.assertFalse(self.children)

    def test_pin_drift_rejected_before_dispatch(self):
        for field in ("_SELF", "_PLAN", "_CATALOG", "_HOST"):
            with patch.object(shadow, field, "0"*64), self.assertRaises(ValueError):
                shadow.run(binding_key=self.key)
        for owner, field, bad in ((host, "_TIMEOUT", 5), (host._verifier, "_PIN", "f"*64)):
            with patch.object(owner, field, bad), self.assertRaises(ValueError):
                shadow.run(binding_key=self.key)
        self.assertFalse(self.children)


class Redacted(unittest.TextTestResult):
    def _exc_info_to_string(self, err, test):
        kind, _, trace = err
        sites = []
        while trace:
            sites.append(f"{trace.tb_frame.f_code.co_name}@{trace.tb_lineno}")
            trace = trace.tb_next
        return kind.__name__ + " " + " ".join(sites)


if __name__ == "__main__":
    mode, = sys.argv[1:]
    selected = {"test": Measurement, "contract": Contract, "security": Security}[mode]
    runner = unittest.TextTestRunner(stream=sys.stdout, verbosity=2, resultclass=Redacted)
    unittest.main(argv=[sys.argv[0], selected.__name__], testRunner=runner)
