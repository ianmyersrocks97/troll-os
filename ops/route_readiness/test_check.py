"""Offline replays once per process. Every corruption is in memory."""
from contextlib import redirect_stdout
from copy import deepcopy
import io
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import check as c


def documents(raw):
    values = {key: c.parse(data) for key, data in raw.items() if key.endswith((".json", ".yaml"))}
    lines = c.M+"faults-after.jsonl"
    values[lines] = [c.parse(row) for row in raw[lines].splitlines()]
    return values


class Readiness(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.raw = c.snapshot()
        cls.replays = c.replay()
        cls.docs = documents(cls.raw)

    def test_actual_readback_has_no_admission(self):
        report = c.assess(self.raw, self.replays)
        self.assertEqual(self.raw, c.snapshot())
        self.assertEqual(report["evidence"], "VERIFIED")
        self.assertFalse(report["permanent_activation"] or report["release_authorized"])
        self.assertEqual(report["release_gate"], "NOT_RUN")
        self.assertEqual(report["production_admission"], "BLOCKED")
        self.assertEqual(report["frozen"]["W07"], "BLOCKED_OWNER")
        self.assertEqual(report["frozen"]["G1"], "OPEN")
        self.assertEqual(report["frozen"]["frozen_alternate"], "NO_ALTERNATIVE")
        self.assertEqual(report["fixtures"]["comparison_citations_checked"], 8)
        self.assertEqual(report["fixtures"]["model_calls"], 0)
        self.assertEqual(len(report["historical_fault_scope"]), 16)
        self.assertEqual(report["runtime"]["eligible_routes_established"], 0)
        rows = report["constrained_trials"]
        self.assertEqual(rows["orchard"]["completion_order"], ["incumbent", "nanbeige"])
        self.assertEqual(rows["harbor"]["completion_order"], ["nanbeige"])
        self.assertEqual(sum(t["output_tokens"] for t in rows.values()), 62)
        self.assertEqual(sum(t["input_tokens"] for t in rows.values()), 472)
        self.assertFalse(report["quality"]["activation_credit"])
        encoded = c.wire(report)
        for phrase in (b"wo-", b"report.md", b"api_key", b"request_id", b"controller_sha256",
                       b"127.0.0.1", b"sha256", b"D:/", b"Current date:"):
            self.assertNotIn(phrase, encoded)

    def test_exact_project_group_before_any_child(self):
        real = c.read
        for file in (c.SCOPE[0], c.HISTORY[0], c.TRIAL):
            def tamper(path, *args):
                return real(path, *args) + (b" " if path == c.ROOT/file else b"")
            with self.subTest(file=file), patch.object(c, "read", tamper), \
                    patch.object(c, "replay") as replay, self.assertRaises(ValueError):
                c.check()
            replay.assert_not_called()

    def test_upstream_drift_and_control_stop(self):
        real = c.read
        def tamper(path, *args):
            raw = real(path, *args)
            return raw[:-1] + b"\xff" if path == c.CACHE/"incumbent/chat_template.jinja" else raw
        with patch.object(c, "read", tamper), patch.object(c, "replay") as replay, self.assertRaises(ValueError):
            c.check()
        replay.assert_not_called()
        with patch.object(c.os.path, "lexists", return_value=True), self.assertRaises(ValueError):
            c.guard()

    def test_direct_assessment_cannot_substitute_a_tree(self):
        for bad in (self.raw | {"unrequested": b"foreign"}, self.raw | {c.VIEW: b"unreviewed"}):
            with self.assertRaises(ValueError):
                c.assess(bad, self.replays)

    def test_reject_drift_after_child(self):
        changed = self.raw | {c.VIEW: self.raw[c.VIEW] + b"\n"}
        with patch.object(c, "snapshot", side_effect=[self.raw, changed]), \
                patch.object(c, "replay", return_value=self.replays), self.assertRaises(ValueError):
            c.check()

    def test_frozen_scope_is_not_reclassified(self):
        for field in ("queue", "integration", "evaluation", "gate", "release"):
            docs = deepcopy(self.docs)
            if field == "queue":
                next(r for r in docs["ledger/overseer/QUEUE.json"]["tasks"] if r["id"] == "W07")["state"] = "DONE"
            elif field == "integration":
                docs[c.P+"W31-BOX/a1/integration.json"]["after"]["test"]["exit"] = False
            elif field == "evaluation":
                docs[c.P+"W28/a1/evaluation-freeze.json"]["release_credit"] = True
            elif field == "gate":
                docs[c.M+"scope-v3.json"]["phases"]["G1"]["status"] = "PASS"
            elif field == "release":
                docs[c.R+"release-readiness-session15.json"]["gates"][11]["release"]["status"] = "PASS"
            with self.subTest(field=field), self.assertRaises(ValueError):
                c.history(docs)

    def test_model_substitution_and_typed_fields(self):
        for section, key, value in (
            ("G1-upstream", "template_equal", True), ("g1_token_probe", "unused_type5", 0),
            ("g1_token_probe", "eligible", 0), ("g1_token_probe", "upstream_revision", "0"*40),
            ("g1_token_framed", "opening_ids", [200005, 200008]),
            ("g1_token_candidates", "zero_tensor_sha256", "0"*64),
        ):
            docs = deepcopy(self.docs)
            docs[c.R+section+".json"]["models"]["incumbent"][key] = value
            with self.subTest(key=key), self.assertRaises(ValueError):
                c.provenance(docs, self.replays["static"])

    def test_reject_spliced_or_mutated_receipts(self):
        for change in ("swap", "count", "activate", "restore"):
            copies = deepcopy(self.replays)
            if change == "swap":
                copies["harbor"] = copies["orchard"]
            elif change == "count":
                copies["harbor"]["projection"]["verified_completions"] = True
            elif change == "activate":
                copies["orchard"]["projection"]["activation"] = True
            elif change == "restore":
                copies["orchard"]["evidence"]["restoration_sha256"] = "a"*64
            with self.subTest(change=change), self.assertRaises(ValueError):
                c.assess(self.raw, copies)

    def test_even_a_repinned_public_view_needs_the_original_verified_projection(self):
        file = c.R+"g1_model_views.json"
        altered = deepcopy(self.docs[file])
        altered[0]["model_calls"] = 2
        raw = self.raw | {file: c.wire(altered)}
        changed = c.digest({name: raw[name] for name in c.HISTORY})
        with patch.dict(c.PINS, history=changed), self.assertRaises(ValueError):
            c.assess(raw, self.replays)

    def test_refusal_is_not_a_live_fault_or_an_additional_delivery(self):
        for change in ("loaded", "substitution", "classification", "request", "duplicate", "wrong_prior"):
            docs = deepcopy(self.docs)
            trial = docs[c.TRIALS["orchard"]]
            if change == "loaded":
                trial["routes"][0]["model_loaded"] = True
            elif change == "substitution":
                trial["routes"][1]["model"] = "nanbeige"
            elif change == "classification":
                trial["routes"][1]["constrained"] = False
            elif change == "request":
                trial["routes"][2]["request_id"] = "0"*64
            elif change == "duplicate":
                trial["source"]["acceptances"] = 2
            elif change == "wrong_prior":
                docs[c.R+"g1_orchard_failure2.json"]["receipt"] = True
            with self.subTest(change=change), self.assertRaises(ValueError):
                c.trial("orchard", self.raw, docs, self.replays)

    def test_citation_recovery_and_separate_synthetic_faults(self):
        for change in ("offset", "line", "length", "citation", "controller", "model", "acceptance", "fault"):
            docs = deepcopy(self.docs)
            view = docs[c.R+"g1-notes-view.json"]
            ref = view["pairs"][1]["compare"]["changes"][0]["after"]
            recovery = docs[c.R+"g1-notes-recovery.json"][0]
            if change in ("offset", "line", "length"):
                ref[change] += 1
            elif change == "citation":
                ref["text"] = "substituted"
            elif change == "controller":
                recovery["controller_sha256"] = "a"*64
            elif change == "model":
                recovery["result"]["model_calls"] = 1
            elif change == "acceptance":
                recovery["result"]["acceptances"] = True
            elif change == "fault":
                docs[c.M+"faults-after.jsonl"][2]["observed"]["saved"] = True
            with self.subTest(change=change), self.assertRaises(ValueError):
                c.fixtures(self.raw, docs)

    def test_fail_closed_cli_rejects_options_and_redacts_errors(self):
        for args in (["--activate"], ["--input", "foreign"], []):
            out = io.StringIO()
            with patch.object(c, "check", side_effect=ValueError("opaque host error")) as action, redirect_stdout(out):
                self.assertEqual(c.main(args), 3)
            if args:
                action.assert_not_called()
            self.assertEqual(c.parse(out.getvalue().encode()), dict(**c.HOLD, evidence="UNVERIFIED"))
        with patch.object(c, "check", return_value=c.assess(self.raw, self.replays)), redirect_stdout(io.StringIO()):
            self.assertEqual(c.main([]), 2)

    def test_no_free_form_commands_or_success_on_bad_exit(self):
        self.assertEqual(set(c.COMMANDS), {"static", "harbor", "orchard", "view"})
        for args, _ in c.COMMANDS.values():
            self.assertTrue(set(args) <= {"-IB", "-S", c.STATIC, c.VIEW, c.TRIAL, "--harbor", "--orchard",
                                          "--check", "--evidence"})
        proc = c.subprocess.CompletedProcess([], 0, stdout=b'{"status":"PASS"}', stderr=b"")
        with patch.object(c.subprocess, "run", return_value=proc), self.assertRaises(ValueError):
            c.replay()

    def test_strict_parser(self):
        for value in (b'{"key":1,"key":2}', b'{"value":NaN}', b'{"value":1e999}', b'[Infinity]'):
            with self.assertRaises(ValueError):
                c.parse(value)


if __name__ == "__main__":
    unittest.main()
