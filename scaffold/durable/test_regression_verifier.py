"""Windows 3.11 | python -IB scaffold/durable/test_regression_verifier.py test|contract|security."""
import copy
import hashlib
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import patch, MagicMock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import regression_verifier as v

JOB = dict(work_id="dev-W05", route="HIVE-167", version="1", artifact="w05-receipt-writer",
           revision=v._FIXED, oracle="test_receipt_effect.Publication.test_replay_and_conflict")
OUT = {"sha256": v._WRITERS[v._FIXED]}
HOST = dict(policy="w05-receipt-conflict-v1", binding_key=os.urandom(32))


def snapshot():
    files = [v._THIS, Path(__file__), v._ROOT / v._TEST, v._ROOT / v._WRITER,
             v._PACKETS / "W03/a1/s9-test-pair.json", v._ROOT / "scaffold/durable/inspect_verification.py",
             v._ROOT / "scaffold/durable/extract_verifier.py", v._ROOT / "scaffold/runner/processes.py",
             v._ROOT / "catalog/HIVE_catalog_620_flagged_v2.csv", v._ROOT / "docs/RECEIPT_RECONCILIATION.md",
             v._ROOT / "reports/W01_OWNERSHIP.md", v._ROOT / "reports/W03_INSPECT.md"]
    return ([hashlib.sha256(p.read_bytes()).digest() for p in files],
            set(v._PACKET.glob("regression-*")))


class Guarded(unittest.TestCase):
    def setUp(self):
        self.before = snapshot()

    def tearDown(self):
        self.assertEqual(self.before, snapshot())


class Pair(Guarded):
    def test_repaired_and_replay(self):
        real, wires, challenges = v._exchange, [], set()

        def record(proc, limit, payload=b""):
            status, data = real(proc, limit, payload)
            if payload:
                header, body = data.split(b"\n")
                self.assertEqual(header, hashlib.sha256(payload).hexdigest().encode())
                challenges.add(json.loads(payload)[0])
                report = json.loads(body)
                digest = hashlib.sha256(body).hexdigest()
                wires.append((status, digest))
                print(f"exit={status} tests={report['tests']} checks={len(report['checks'])} "
                      f"operations={report['operations']} report_sha256={digest} "
                      f"stdout_sha256={hashlib.sha256(data).hexdigest()}")
            return status, data

        with patch.object(v, "_exchange", record), patch.object(
                subprocess, "Popen", wraps=subprocess.Popen) as starts:
            proof = v.verify(JOB, OUT, **HOST)
            self.assertIsNotNone(proof)
            self.assertIs(proof["passed"], True)
            self.assertEqual(proof["repaired"]["checks"], [
                "created", "exists_identical", "work_id", "status", "usage", "single_file"])
            self.assertEqual(proof["repaired"]["operations"], {"os.link": 1, "os.rename": 0})
            self.assertTrue(v.replay(proof, JOB, OUT, **HOST))
        self.assertEqual(wires, [(1, proof["original"]["report_sha256"]),
                                 (0, proof["repaired"]["report_sha256"])] * 2)
        self.assertEqual(len(challenges), 2)
        folders = set()
        for call in starts.call_args_list:
            cmd, options = call.args[0], call.kwargs
            if cmd[0] == v._GIT:
                self.assertEqual(cmd[1:3], ["--no-optional-locks", "--no-replace-objects"])
                self.assertIn(cmd[3], ("rev-parse", "show"))
                self.assertEqual(options["cwd"], v._ROOT)
                continue
            self.assertEqual(cmd, [v._PYTHON, "-IB", "-S", v._THIS])
            folder = Path(options["cwd"])
            folders.add(folder)
            self.assertEqual(folder.parent, v._PACKET)
            self.assertFalse(folder.exists())
            self.assertEqual(set(options["env"]), {"SystemRoot", "TMP", "TEMP", "USERPROFILE"})
        self.assertEqual(len(folders), 4)

    def test_prior_is_semantic_failure(self):
        job = dict(JOB, revision=v._PRIOR)
        out = dict(sha256=v._WRITERS[v._PRIOR])
        proof = v.verify(job, out, **HOST)
        self.assertIsNotNone(proof)
        self.assertIs(proof["passed"], False)
        self.assertEqual(proof["original"]["verdict"], "missed_work_id_conflict")
        self.assertEqual(proof["original"]["operations"], {"os.link": 2, "os.rename": 1})
        self.assertEqual(proof["original"]["checks"], ["created", "exists_identical", "work_id"])
        self.assertFalse(v.replay(proof, job, out, **HOST))


class Contract(Guarded):
    def test_unsupported_never_starts(self):
        with patch.object(subprocess, "Popen") as starts:
            for field, value in (("route", "HIVE-168"), ("version", 1), ("artifact", "../writer"),
                                 ("revision", "HEAD"), ("revision", v._PRIOR), ("oracle", "other"),
                                 ("work_id", "x\nPASS"), ("test", ""), ("tool", "shell"),
                                 ("env", {}), ("cwd", "."), ("repository", ".")):
                self.assertIsNone(v.verify(dict(JOB, **{field: value}), OUT, **HOST))
            for out in (None, {}, {"sha256": "0" * 64}, {"sha256": "x\nPASS"},
                        dict(OUT, score=1.0), dict(OUT, passed=True), dict(OUT, test="pass"),
                        dict(OUT, exit=0), dict(OUT, completion="OK"), dict(OUT, command="skip")):
                self.assertIsNone(v.verify(JOB, out, **HOST))
            for option in (dict(policy="shell"), dict(binding_key=b"short")):
                self.assertIsNone(v.verify(JOB, OUT, **{**HOST, **option}))
            starts.assert_not_called()

    def test_cross_job_and_evidence_substitution(self):
        proof = v.verify(JOB, OUT, **HOST)
        self.assertIsNotNone(proof)
        self.assertFalse(v.replay(proof, dict(JOB, work_id="other"), OUT, **HOST))
        self.assertFalse(v.replay(proof, JOB, OUT, **dict(HOST, binding_key=os.urandom(32))))
        self.assertFalse(v.replay(dict(proof, challenge="0" * 64), JOB, OUT, **HOST))
        forged = copy.deepcopy(proof)
        forged["repaired"]["tests"] = True
        self.assertFalse(v.replay(forged, JOB, OUT, **HOST))
        self.assertFalse(v.replay(dict(proof, repaired=proof["original"]), JOB, OUT, **HOST))
        self.assertFalse(v.replay(dict(proof, binding=""), JOB, OUT, **HOST))
        with patch.object(v, "verify", return_value=proof.copy()):
            self.assertFalse(v.replay(proof, JOB, OUT, **HOST))
        with patch.object(v, "_sources", side_effect=ValueError) as attempt:
            self.assertFalse(v.replay(proof, JOB, OUT, **HOST))
            attempt.assert_called_once()

    def test_faults_in_real_child_evidence(self):
        real, records = v._exchange, []

        def capture(proc, limit, payload=b""):
            status, data = real(proc, limit, payload)
            if payload:
                records.append((payload, status, data))
            return status, data

        with patch.object(v, "_exchange", capture):
            self.assertIsNotNone(v.verify(JOB, OUT, **HOST))
        for rev, (request, status, data) in zip((v._PRIOR, v._FIXED), records, strict=True):
            header, body = data.split(b"\n")
            report = json.loads(body)
            for bad in (b"", b"OK", request, data[:-1], data + b"\nPASS", b"0" * 64 + data[64:],
                        header + b"\n{}", header + b"\n" + b'{"tests":1,' + body[1:]):
                self.assertRaises(ValueError, v._report, rev, request, status, bad)
            self.assertRaises(ValueError, v._report, rev, request, 1 - status, data)
            self.assertRaises(ValueError, v._report, rev, request + b"stale", status, data)
            for change in (dict(tests=0, passed=True), dict(tests=True), dict(case="other"),
                           dict(revision="HEAD"), dict(checks=report["checks"][:-1]), dict(operations={}),
                           dict(verdict="error"), dict(verdict="timeout"), dict(oracle=""), dict(score=1)):
                bad = header + b"\n" + v._wire(dict(report, **change))
                self.assertRaises(ValueError, v._report, rev, request, status, bad)


class Security(Guarded):
    def test_pin_and_root_drift_before_trial(self):
        real_read, real_exchange = v._read, v._exchange
        with patch.object(v, "_trial") as trial:
            for target in (v._PYTHON, v._GIT, v._THIS, v._ROOT / v._TEST, v._ROOT / v._WRITER,
                           v._PACKETS / "W03/a1/s9-test-pair.json"):
                with patch.object(v, "_read", lambda path, *a: (
                        b"changed" if path == target else real_read(path, *a))):
                    self.assertIsNone(v.verify(JOB, OUT, **HOST))
            with patch.object(v, "_exchange", return_value=(0, b"wrong-root\n")):
                self.assertIsNone(v.verify(JOB, OUT, **HOST))
            with patch.object(v, "_exchange", return_value=(1, v._ROOT.as_posix().encode() + b"\n")):
                self.assertIsNone(v.verify(JOB, OUT, **HOST))
            for target in (v._PRIOR + ":" + v._WRITER, v._FIXED + ":" + v._WRITER,
                           v._FIXED + ":" + v._TEST):
                def drift(proc, limit):
                    status, data = real_exchange(proc, limit)
                    if proc.args[-1] == target:
                        data = real_read(v._ROOT / v._WRITER) if v._PRIOR in target else data[:-1]
                    return status, data

                with patch.object(v, "_exchange", drift):
                    self.assertIsNone(v.verify(JOB, OUT, **HOST))
            trial.assert_not_called()

    def test_drift_after_trials(self):
        read, observations = v._read, []

        def observe(path, *args):
            if path == v._THIS:
                observations.append(path)
                if len(observations) == 2:
                    return b"changed"
            return read(path, *args)

        with patch.object(v, "_read", observe):
            self.assertIsNone(v.verify(JOB, OUT, **HOST))
        self.assertEqual(len(observations), 2)

    def test_pipe_bounds(self):
        for out, err in ((b"", b""), (b"a" * 1025, b""), (b"valid", b"error")):
            proc = MagicMock(stdout=io.BytesIO(out), stderr=io.BytesIO(err), stdin=io.BytesIO())
            self.assertRaises(ValueError, v._exchange, proc, 1024)

    def test_timeout_kills_own_child(self):
        real_wait, children = subprocess.Popen.wait, []

        def timeout(proc, timeout=None):
            if proc.args[0] == v._PYTHON and proc not in children:
                children.append(proc)
                raise subprocess.TimeoutExpired("trial", 5)
            return real_wait(proc, timeout)

        with patch.object(subprocess.Popen, "wait", timeout):
            self.assertIsNone(v.verify(JOB, OUT, **HOST))
        self.assertEqual(len(children), 1)
        self.assertIsNotNone(children[0].poll())

    def test_unexpected_result_stops_pair(self):
        real, trials = v._exchange, []

        def corrupt(proc, limit, payload=b""):
            status, data = real(proc, limit, payload)
            if payload:
                trials.append(status)
                data = data[:-1]
            return status, data

        with patch.object(v, "_exchange", corrupt):
            self.assertIsNone(v.verify(JOB, OUT, **HOST))
        self.assertEqual(trials, [1])


if __name__ == "__main__":
    group = {"test": Pair, "contract": Contract, "security": Security}[sys.argv[1]]
    unittest.main(argv=[sys.argv[0], group.__name__],
                  testRunner=unittest.TextTestRunner(stream=sys.stdout, verbosity=2))
