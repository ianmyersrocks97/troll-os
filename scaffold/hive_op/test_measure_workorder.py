"""measure_workorder: deterministic Part A script. No tokenizer needed (tokens must be recorded NOT_RUN, not invented)."""
import json
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import measure_workorder as m  # noqa: E402

tw = m.tw
RES = m.measure()  # real workorders/, flag off vs on, bytes/chars only


class Measure(unittest.TestCase):
    def test_every_order_measured_both_arms_and_gate_passes(self):
        names = [r["order"] for r in RES["orders"]]
        self.assertIn("_smoke.md", names)
        self.assertEqual(set(names), {p.name for p in m.order_files()})
        for r in RES["orders"]:
            for arm in ("english", "hive_op"):
                for role in ("builder", "verifier"):
                    x = r["arms"][arm][role]
                    self.assertGreater(x["bytes"], 0)
                    self.assertGreaterEqual(x["bytes"], x["chars"])
                    self.assertEqual(x["tokens"], {})  # no tokenizer given: nothing invented
            self.assertTrue(r["gate"]["pass"], r["order"])
            self.assertEqual(r["mode"]["mode"], "hive-op")
        self.assertTrue(RES["totals"]["safety_gate_all_pass"])
        self.assertIn("NOT_RUN", RES["tokens_status"])

    def test_breakdown_sums_to_envelope(self):
        for r in RES["orders"]:
            b = r["breakdown"]
            self.assertEqual(b["p_lines_text"] + b["binding_d_text"] + b["untrusted_d_text"] + b["json_overhead"], b["envelope_total"])
            self.assertEqual(r["arms"]["hive_op"]["builder"]["bytes"], b["header"] + b["envelope_total"] + b["trailing"])

    def test_gate_fails_when_a_safety_sentence_is_dropped(self):
        wo = "## Objective\nDo the thing.\n"
        off, on = m.T.capture(wo), m.T.capture(wo, {tw.FLAG: "1"})
        agents = (m.ROOT / "AGENTS.md").read_text(encoding="utf-8")
        self.assertTrue(m.safety_gate(wo, off, on, agents)["pass"])
        bad = {k: v.replace("Never commit, merge, push,", "Be nice,") for k, v in on.items()}
        g = m.safety_gate(wo, off, bad, agents)
        self.assertFalse(g["pass"])
        self.assertTrue(g["missing"])

    def test_fallback_has_no_breakdown(self):
        self.assertIsNone(m.breakdown("plain English prompt"))

    def test_json_serialisable(self):
        json.dumps(RES)


if __name__ == "__main__":
    unittest.main()
