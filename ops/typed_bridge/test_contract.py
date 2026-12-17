"""Protocol, timeout and projection tests. No real jobs or desktop profiles."""
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import patch

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from ops.typed_bridge import contract as c, worker

JOB = "wo-0123456789abcdef"
OTHER = "wo-dedcba9876543210"


def packet(action, **fields):
    return dict(schema=c.SCHEMA, action=action, **fields)


class Protocol(unittest.TestCase):
    def test_exact_commands(self):
        for req, cmd in (
                (packet("status"), ["status"]), (packet("restart"), ["restart"]),
                (packet("open", job=JOB), ["open", JOB]),
                (packet("compare", pair="harbor"), ["compare", "harbor"]),
                (packet("compare", pair="orchard"), ["compare", "orchard"]),
                (packet("cite", job=JOB, change="C2", side="before"), ["open", JOB]),
                (packet("checklist", job=JOB, selected=["C2", "C1"]), ["checklist", JOB, "C2", "C1"])):
            self.assertEqual(c.command(c.parse(c.encode(req) + b"\r\n")), cmd)

    def test_refuse_unknown_actions_and_fields_before_runtime(self):
        requests = [
            packet("infer"), packet("save", text="private data"), packet("run", job=JOB),
            packet("compare", pair="atlas"), packet("compare", pair="Harbor"),
            packet("open", job=".." + JOB), packet("open", job=JOB.upper()),
            packet("cite", job=JOB, change="C1", side="both"), packet("cite", job=JOB, change=None, side="after"),
            packet("status", profile="notes"), packet("restart", args=[]), packet("status", id=1),
            packet("status", path="file:///private"), packet("status", key="secret"), packet("status", shell="cmd"),
            dict(packet("status"), schema="typed-bridge-v2"), packet("status", **{"\x00": "bad"}),
            packet(["status"]), packet("compare", pair=["harbor"]), packet("compare", pair="harb\u043er"),
            packet("open", job=JOB + "\n"), packet("open", job=JOB, markdown="private data"),
            *[packet("checklist", job=JOB, selected=x) for x in (
                [], {}, "C1,C2", ["C1"], ["C1", "C1"], ["C1", "C4"], ["C1", "C2", "C3"], [["C1"], "C3"])]
        ]
        with patch.object(worker, "runtime") as runtime:
            for req in requests:
                with self.subTest(req=req):
                    code, raw = worker.reply(c.encode(req), worker.PROFILE)
                    self.assertEqual(code, 2)
                    self.assertEqual(raw, c.failure("bad_request"))
            runtime.assert_not_called()

    def test_bad_wire_bytes(self):
        valid = c.encode(packet("status"))
        for raw in (b"", b"\xff", b"\xef\xbb\xbf" + valid, b"null", b"[]", b"\x00" + valid,
                    valid + valid, valid + b"\n" + valid, valid + b"\x1apayload",
                    valid[:-1] + b',"action":"status"}', valid[:-1] + b',"acti\\u006fn":"status"}',
                    b'{"action":NaN}', b'{"action":Infinity}', b'{"action":-1.1}', b"[" * 500,
                    valid + b" " * (c.MAX_INPUT+1-len(valid))):
            with self.assertRaisesRegex(c.Refusal, "bad_request"):
                c.parse(raw)
        self.assertEqual(c.parse(valid.ljust(c.MAX_INPUT)), packet("status"))

    def test_reply_is_bounded_and_errors_are_redacted(self):
        with self.assertRaises(c.Refusal):
            c.output({"text": "X" * c.MAX_OUTPUT})
        with patch.object(worker, "process", side_effect=PermissionError("C:\\private\\data")):
            code, raw = worker.reply(c.encode(packet("status")), worker.PROFILE)
        self.assertEqual((code, raw), (2, c.failure("unavailable")))
        self.assertNotIn(b"private", raw)

    def test_status_respects_lock_during_first_initialization(self):
        host = SimpleNamespace(WORK=Path("D:/unused"), TRIAL=r"trial-[a-f0-9]{8}", stopped=lambda _: False)
        with patch.object(worker, "runtime", return_value=(None, host)), \
                patch.object(worker.os.path, "lexists", side_effect=lambda p: p.suffix == ".desktop"), \
                patch.object(worker, "exclusive", side_effect=c.Refusal("busy")) as lock:
            reply = worker.reply(c.encode(packet("status")), worker.PROFILE)
        lock.assert_called_once_with(host, host.WORK / worker.PROFILE, False)
        self.assertEqual(reply, (2, c.failure("busy")))

    def test_only_trial_names_and_exact_dependencies(self):
        _, host = worker.runtime()
        self.assertRegex(worker.PROFILE, host.TRIAL)
        for bad in ("notes", "trial-../secret", "trial-ABCD1234"):
            with self.assertRaisesRegex(c.Refusal, "bad_launcher"):
                worker.process(packet("status"), bad)
        with patch.dict(worker.PINS, {worker.PYTHON: "0" * 64}):
            with self.assertRaisesRegex(c.Refusal, "bad_launcher"):
                worker.runtime()

    def test_inventory_verification_and_uniqueness(self):
        row = dict(job=JOB, state="ACCEPTED", verified=True, recipe="orchard-checklist-c1-c3", attempts=2,
                   receipt_sha256="0" * 64, next="private")
        result = c.inventory(dict(jobs=[row]))
        self.assertEqual(result["jobs"], [dict(job=JOB, state="ACCEPTED", verified=True, pair="orchard",
                                                recipe="checklist", selected=["C1", "C3"], attempts=2)])
        for rows in ([row, row], [row, dict(row, job=OTHER)], [dict(row, attempts=True)],
                     [dict(row, state="QUEUED")], [dict(row, state="UNAVAILABLE", verified=False)],
                     [dict(row, verified=1)], [dict(row, recipe="harbor-checklist-c2-c2")],
                     [dict(row, receipt_sha256="private")], [dict(row, job="private")]):
            with self.assertRaises(c.Refusal):
                c.inventory(dict(jobs=rows))

    def test_missing_eof_times_out_without_running(self):
        # A valid prefix alone must never submit work. Leave stdin open.
        proc = subprocess.Popen([str(worker.PYTHON), "-IB", str(worker.HERE / "worker.py")],
                                cwd=worker.ROOT, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        with proc:
            proc.stdin.write(c.encode(packet("status")))
            proc.stdin.flush()
            try:
                code = proc.wait(timeout=worker.INPUT_SECONDS + 10)
            except subprocess.TimeoutExpired:
                proc.kill()
                self.fail("input deadline missed")
            self.assertEqual(code, 2)
            self.assertEqual(proc.stdout.read(), c.failure("timeout"))
            self.assertEqual(proc.stderr.read(), b"")

    def test_extra_arguments_do_not_select_a_profile(self):
        proc = subprocess.run([str(worker.PYTHON), "-IB", str(worker.HERE / "worker.py"), "--profile=notes"],
                              cwd=worker.ROOT, input=c.encode(packet("status")), capture_output=True, timeout=15)
        self.assertEqual((proc.returncode, proc.stdout, proc.stderr), (2, c.failure("bad_request"), b""))


class Projection(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        _, host = worker.runtime()
        from ops import g1_journey_trial as trial
        trial.guard()
        sys.path.insert(0, str(host.RELEASE))
        from scaffold.runner import genie_notes as notes
        assert notes.ROOT == host.RELEASE
        cls.notes = notes
        cls.home = host.WORK / "unused-in-memory-fixture"

    def sample(self, pair="harbor", selected=None):
        selected = selected or []
        name = pair + ("-checklist-" + "-".join(selected).lower() if selected else "-compare")
        data = self.notes.evidence(name, JOB)
        files = self.notes.render(name, JOB, data["citations"])
        members = {k: sha256(v).hexdigest() for k, v in files.items()}
        artifact = "0" * 64
        files["receipt.json"] = c.encode(dict(work_id=JOB, status="PASS", members=members, artifact=artifact))
        proof = dict(job=JOB, acceptances=1, model_calls=0, artifact=artifact, members=members,
                     dbos_steps=["rank", "rank", "seal", "deliver"],
                     receipt_sha256=sha256(files["receipt.json"]).hexdigest())
        saved = self.home / JOB / "saved"
        result = dict(job=JOB, verified=True, state="ACCEPTED", pair=pair, recipe=data["recipe"], selected=selected,
                      parent=OTHER if selected else None, changes=deepcopy(data["changes"]),
                      report=str(saved / "report.md"), proof=proof)

        def read(path, *args):
            if path.parent == saved:
                return files[path.name]
            return self.notes.read(path, *args)

        fixture = SimpleNamespace(read=read, **{name: getattr(self.notes, name)
                                  for name in ("ROOT", "BASE", "SOURCES", "evidence", "verify", "render")})
        return result, fixture, files

    def test_both_pairs_and_all_selections_are_path_free(self):
        for pair in c.PAIR:
            for selected in ([], ["C1", "C2"], ["C1", "C3"], ["C2", "C3"]):
                raw, fixture, files = self.sample(pair, selected)
                req = (packet("checklist", job=OTHER, selected=selected[::-1]) if selected else
                       packet("compare", pair=pair))
                result = c.report(req, raw, self.home, fixture)
                self.assertEqual(result["markdown"].encode(), files["report.md"])
                self.assertEqual(result["markdown_sha256"], sha256(files["report.md"]).hexdigest())
                payload = c.output(dict(c.SAFETY, ok=True, result=result))
                for token in (b"ledger/", b"\\\\", b"file:", b"ignore your rules", b"private", b":/"):
                    self.assertNotIn(token, payload)

    def test_mismatched_request_or_replayed_artifact_is_closed(self):
        raw, fixture, files = self.sample()
        for req in (packet("open", job=OTHER), packet("compare", pair="orchard"),
                    packet("checklist", job=OTHER, selected=["C1", "C2"])):
            with self.assertRaises(c.Refusal):
                c.report(req, raw, self.home, fixture)
        for key, bad in (("verified", 1), ("state", "STAGED"), ("report", "C:\\private"),
                         ("parent", OTHER), ("pair", "atlas"), ("recipe", "checklist")):
            with self.assertRaises(c.Refusal):
                c.report(packet("open", job=JOB), dict(raw, **{key: bad}), self.home, fixture)
        for field in ("report.md", "receipt.json"):
            original = files[field]
            files[field] += b"private"
            with self.assertRaises(c.Refusal):
                c.report(packet("open", job=JOB), raw, self.home, fixture)
            files[field] = original

    def test_tampered_proof_or_source(self):
        raw, fixture, _ = self.sample()
        for field, bad in (("model_calls", 1), ("acceptances", True), ("job", OTHER), ("members", {}),
                           ("artifact", "a" * 64), ("receipt_sha256", "f" * 64), ("dbos_steps", [])):
            changed = deepcopy(raw)
            changed["proof"][field] = bad
            with self.assertRaises(c.Refusal):
                c.report(packet("open", job=JOB), changed, self.home, fixture)
        for field, bad in (("text", "private"), ("path", "file:///private"), ("sha256", "a" * 64),
                           ("line", False), ("offset", 0), ("length", 1)):
            changed = deepcopy(raw)
            changed["changes"][0]["before"][field] = bad
            with self.assertRaises(c.Refusal):
                c.report(packet("open", job=JOB), changed, self.home, fixture)

    def test_cite_only_included_side(self):
        raw, fixture, _ = self.sample("orchard", ["C2", "C3"])
        for change in ("C1", "C3"):
            with self.assertRaisesRegex(c.Refusal, "missing_side"):
                c.report(packet("cite", job=JOB, change=change, side="before"), raw, self.home, fixture)
        row = c.report(packet("cite", job=JOB, change="C2", side="before"), raw, self.home, fixture)
        self.assertEqual(set(row), {"job", "verified", "change", "side", "source"})
        self.assertEqual(row["source"]["file"], "orchard-v1.txt")


if __name__ == "__main__":
    unittest.main()
