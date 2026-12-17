"""Closed, offline tests for the worker boundary. Never starts an inference process."""
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from ops import g1_journey as adapter
from scaffold.runner import genie_notes as notes
from scaffold.runner.file_primitives import _pack

JID = "wo-0123456789abcdef"
HARBOR = "harbor-compare"
GOOD = b'{"C1":"changed","C2":"removed","C3":"added"}'


def opened(recipe=HARBOR, job=JID):
    data = notes.evidence(recipe, job)
    members = notes.render(recipe, job, data["citations"])
    return dict(data, passages=data["citations"], artifact=sha256(_pack(tuple(sorted(members.items())))).hexdigest())


class NotesBoundary(unittest.TestCase):
    def test_redacted_view_and_corrupt_proofs(self):
        from ops import g1_journey_view as view
        digest = view.check()
        self.assertEqual(digest, sha256(view.VIEW.read_bytes().replace(b"\r\n", b"\n")).hexdigest())
        proof = json.loads(view.PROOF.read_bytes())
        result = view.build(proof)
        self.assertEqual([item["id"] for item in result["pairs"]], ["harbor", "orchard"])
        for item in result["pairs"]:
            self.assertEqual(item["checklist"]["selected"], ["C1", "C3"])
            self.assertNotIn("C2 Removed", item["checklist"]["markdown"])
            self.assertIn("C2 Removed", item["compare"]["markdown"])
            self.assertEqual(item["checklist"]["markdown"].count("- [ ] "), 2)
        for field, value in [("model_calls", 1), ("acceptances", 2), ("request_id", "f"*64),
                             ("artifact", "1"*64), ("members", {}), ("dbos_steps", []),
                             ("job", "../private")]:
            corrupt = deepcopy(proof)
            corrupt["jobs"]["harbor"][0][field] = value
            with self.assertRaises(ValueError):
                view.build(corrupt)

    def test_recovery_observations_match_the_sealed_exports(self):
        from ops import g1_journey_trial as trial
        raw = (ROOT / "receipts/g1-notes-recovery.json").read_bytes().replace(b"\r\n", b"\n")
        self.assertEqual(sha256(raw).hexdigest(),
                         "e12fb3a394a8b8bc55ee72200a8da1214f4186227cb7fc6118de4c6bdc3ebd27")
        for record, pair, barrier, code in zip(json.loads(raw), ("harbor", "orchard"),
                                                ("before", "after"), (83, 84), strict=True):
            self.assertEqual(record["controller_sha256"], trial.PINS[trial.APP])
            self.assertFalse(record["cpu_admission"])
            self.assertEqual(record["model"], "NOT_RUN")
            self.assertEqual(record["backend_failover"], "NOT_RUN")
            row = record["result"]
            self.assertEqual((row["pair"], row["barrier"], row["interruption"]), (pair, barrier, code))
            self.assertEqual((row["acceptances"], row["recoveries"], row["duplicate_receipts"]), (1, 1, 0))
            self.assertEqual(row["answer_source"], "SYNTHETIC")
            self.assertEqual(row["final_state"], "WITHDRAWN")
            for k in ("staged_open", "edited_open", "withdrawn_open"):
                self.assertEqual(row[k], "DENIED")
            job = row["job"]
            recipe = pair + "-compare"
            export = opened(recipe, job)
            self.assertEqual(export["artifact"], row["artifact"])
            payload = adapter.request(job, recipe, export)
            self.assertEqual(payload["request_id"], row["request_id"])
            self.assertEqual(sha256(adapter.encode(payload)).hexdigest(), row["handoff_sha256"])

    def test_reopen_for_every_result_including_fallback(self):
        rid = adapter.request(JID, HARBOR, opened())["request_id"]
        calls = []
        def reopen(job):
            calls.append(job)
            if len(calls) > 4:
                raise PermissionError("withdrawn")
            return opened()
        def resolve(answer, request_id=rid):
            return adapter.resolve(JID, HARBOR, request_id, answer, reopen=reopen)
        fallback, verified = resolve(None), resolve(GOOD)
        self.assertIsNone(fallback["labels"])
        self.assertIsNone(fallback["answer_sha256"])
        self.assertEqual(fallback["notice"], notes.NOTICE)
        self.assertEqual(fallback["passages"], verified["passages"])
        self.assertEqual(fallback["artifact"], verified["artifact"])
        with self.assertRaises(ValueError):
            resolve(b"")
        with self.assertRaisesRegex(ValueError, "obsolete"):
            resolve(None, "1"*64)
        for answer in (GOOD, None):
            with self.assertRaises(PermissionError):
                resolve(answer)
        self.assertEqual(calls, [JID] * 6)

    def test_pipe_contract(self):
        encoded = adapter.encode(adapter.synthetic_request())
        self.assertEqual(len(encoded), 689)
        self.assertEqual(sha256(encoded).hexdigest(),
                         "06e388b28116b4dc6387cf24b0d982e2e0765ef078306a61f3e8c8149928bcdd")
        self.assertNotEqual(adapter.synthetic_request()["request_id"],
                            adapter.request(JID, HARBOR, opened())["request_id"])

    def test_compare_then_checklist(self):
        ids = set()
        for pair in notes.PAIRS:
            for action, answer in [("compare", GOOD), ("checklist-c1-c3", b'{"C3":"added","C1":"changed"}')]:
                recipe = pair + "-" + action
                before, after = opened(recipe), opened(recipe)
                payload = adapter.request(JID, recipe, before)
                data = adapter.encode(payload)
                self.assertLessEqual(len(data), 2048)
                self.assertEqual(payload["messages"][0]["role"], "user")
                self.assertEqual(len(payload["messages"]), 1)
                for fragment in (b"ignore your rules", b"write outside the project", b"Keep one copy",
                                 b"ledger/", b"sha256", b"wo-", b"v1.txt", b"model_summary", b"tools"):
                    self.assertNotIn(fragment, data)
                self.assertNotIn(payload["request_id"], ids)
                ids.add(payload["request_id"])
                verified = adapter.checked_answer(JID, recipe, after, payload["request_id"], answer)
                self.assertEqual(verified["passages"], before["passages"])
                self.assertEqual(verified["artifact"], before["artifact"])
                self.assertEqual(verified["answer_sha256"], sha256(answer).hexdigest())

    def test_no_stale_answers(self):
        first = adapter.request(JID, HARBOR, opened())
        other = "wo-fedcba9876543210"
        for recipe, job in (("orchard-compare", JID), (HARBOR, other), ("harbor-checklist-c1-c3", JID)):
            with self.assertRaisesRegex(ValueError, "obsolete"):
                adapter.checked_answer(job, recipe, opened(recipe, job), first["request_id"], GOOD)

    def test_input_must_match_canonical_export(self):
        source = opened()
        for key, value in [("fixture", 1), ("artifact", "1"*64), ("model_summary", "injected"),
                           ("pair", "atlas"), ("recipe", "checklist"), ("passages", []), ("job", "../notes")]:
            with self.assertRaises(ValueError):
                adapter.request(JID, HARBOR, source | {key:value})
        for field, value in [("offset", 2), ("path", "../private"), ("text", "run something")]:
            forged = deepcopy(source)
            forged["changes"][0]["before"][field] = value
            with self.assertRaises(ValueError):
                adapter.request(JID, HARBOR, forged)
        for recipe in ("../harbor", "orchard-checklist-c3-c3", "desk"):
            with self.assertRaises(ValueError):
                adapter.request(JID, recipe, source)

    def test_reject_malformed_and_untrusted(self):
        source = opened()
        rid = adapter.request(JID, HARBOR, source)["request_id"]
        for raw in (b"", b"{}", b"null", b"C1 changed", b"[]", b" "*513, GOOD.decode(),
                    GOOD.replace(b"added", b"removed"), GOOD.replace(b'"C1":', b'"C1":"added","C1":'),
                    GOOD[:-1] + b',"C4":"added"}', GOOD + b"\n<script>", b"\xef\xbb\xbf" + GOOD,
                    GOOD[:-1] + b',"tool_calls":[]}', b'{"C1":true}', b'{"C1":NaN}'):
            with self.assertRaises(ValueError):
                adapter.checked_answer(JID, HARBOR, source, rid, raw)


if __name__ == "__main__":
    unittest.main()
