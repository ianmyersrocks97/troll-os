"""HIVE-OP step (b): prompt bytes seen by the builder/verifier through run_workorder.execute.
Flag off must be byte-identical to the golden prompts captured from the unmodified runner."""
import contextlib
import io
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
FIX = ROOT / "scaffold/hive_op/fixtures"
GOLDEN = FIX / "golden_prompts.golden"
ORDERS = {"_smoke": ROOT / "workorders/_smoke.md", "S0-08": ROOT / "workorders/S0-08.md",
          "wo_cites_rules": FIX / "wo_cites_rules.md", "wo_injection": FIX / "wo_injection.md"}
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(ROOT / "scaffold/hive_op"))
with patch.dict(sys.modules, yaml=SimpleNamespace(safe_load=json.loads)):
    import run_workorder as runner
import translate_workorder as tw

RUN_ID = "0" * 32


def capture(wo_text, env=None, repo=ROOT, steps=None):
    """Run runner.execute with a fake harness; return {'builder': prompt, 'verifier': prompt}.
    wo_text may be bytes (written as-is). steps, if given, receives the runner's step records."""
    seen = {}
    with tempfile.TemporaryDirectory(dir=os.environ.get("TEMP")) as tmp:
        tmp = Path(tmp)
        wo, wt = tmp / "order.md", tmp / "wt"
        wo.write_bytes(wo_text if isinstance(wo_text, bytes) else wo_text.encode("utf-8"))
        wt.mkdir()

        def step(process, *, role, prompt, raw, work_id, attempt_id, **kw):
            seen[role] = prompt
            raw.mkdir(parents=True, exist_ok=True)
            files = {s: raw / f"{role}.{s}" for s in ("stdout", "stderr")}
            for f in files.values():
                f.write_bytes(b"")
            art = {s: dict(path=str(f), bytes=0, sha256="0" * 64) for s, f in files.items()}
            return dict(exit_code=0, stop_reason=None, elapsed_seconds=0.0, tree_control="fixture", **art), []

        ex = {"b": dict(family="one", cmd=["x"]), "v": dict(family="two", cmd=["x"])}
        env = {k: v for k, v in os.environ.items() if k != tw.FLAG} | (env or {})
        with patch.dict(os.environ, env, clear=True), patch.object(runner, "git", lambda *a: ""), \
                patch.object(runner, "direct_step", step), \
                patch.object(runner, "validate_verdict", lambda *a: ("PASS", "fixture")):
            runner.execute(repo, wo, "HX-FIXTURE", wt, "b", {"head": "h"}, wt / ".hive/HX-FIXTURE.verdict.json",
                           RUN_ID, "FIXTURE", ex["b"], ex["v"], lambda: None, 0.0, 1e9, tmp / "out", [] if steps is None else steps)
    return seen


def capture_golden():  # run once on the UNMODIFIED runner to (re)create golden_prompts.golden
    out = {n: {"workorder": p.read_text(encoding="utf-8-sig")} for n, p in ORDERS.items()}
    for n in out:
        out[n].update(capture(out[n]["workorder"]))
    GOLDEN.write_text(json.dumps(out, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")


class FlagOff(unittest.TestCase):
    def test_off_values_are_byte_identical_to_golden(self):
        golden = json.loads(GOLDEN.read_text(encoding="utf-8"))
        self.assertGreaterEqual(len(golden), 4)
        for name, g in golden.items():
            for val in (None, "0", "", "true", "yes", "01", "1 ", " 1", "on", "ON", "2"):
                with self.subTest(order=name, flag=val):
                    got = capture(g["workorder"], {} if val is None else {tw.FLAG: val})
                    self.assertEqual(got, {"builder": g["builder"], "verifier": g["verifier"]})

    def test_flag_parser(self):
        self.assertTrue(tw.flag_on({tw.FLAG: "1"}))
        for val in ("0", "", "garbage", "true", " 1", "1 ", "11"):
            self.assertFalse(tw.flag_on({tw.FLAG: val}), val)
        self.assertFalse(tw.flag_on({}))


class FlagOn(unittest.TestCase):
    def test_on_sends_envelope_and_keeps_every_rule(self):
        golden = json.loads(GOLDEN.read_text(encoding="utf-8"))
        agents = (ROOT / "AGENTS.md").read_text(encoding="utf-8")
        for name, g in golden.items():
            with self.subTest(order=name):
                got = capture(g["workorder"], {tw.FLAG: "1"})
                self.assertTrue(got["builder"].startswith("HIVE-OP/1.0 ec envelope"))
                self.assertIn("BINDING", tw.to_text(got["builder"]))
                self.assertNotEqual(got["builder"], g["builder"])
                text = tw.to_text(got["builder"])
                safety = g["builder"][len(g["workorder"]):]  # the suffix exactly as the unmodified runner sent it
                self.assertIn(safety, text)
                # verifier = same envelope + the unchanged English verifier suffix
                self.assertEqual(got["verifier"], got["builder"] + g["verifier"][len(g["builder"]):])
                for key, rule in tw._hard_rules(agents).items():
                    if key.lower() in g["workorder"].lower():
                        self.assertIn(rule, text, key)

    def test_mode_and_reason_recorded_only_when_on(self):
        wo = ORDERS["S0-08"].read_text(encoding="utf-8-sig")
        for flag, text, want in ((None, wo, None), ("1", wo, {"mode": "hive-op", "reason": "ok"}),
                                 ("1", "just text, no headings\n", {"mode": "english", "reason": "fallback:no_headings"}),
                                 ("1", "  \n", {"mode": "english", "reason": "fallback:empty"}),
                                 ("1", "## Objective\n" + "x" * (tw.MAX_CHARS + 1), {"mode": "english", "reason": "fallback:too_large"})):
            with self.subTest(flag=flag, want=want):
                steps, err = [], io.StringIO()
                with contextlib.redirect_stderr(err):
                    capture(text, {} if flag is None else {tw.FLAG: flag}, steps=steps)
                self.assertEqual([s.get("hive_op") for s in steps], [want, want])
                self.assertEqual("hive_op" in steps[0], want is not None)
                line = "hive-op mode=%s reason=%s\n" % (want["mode"], want["reason"]) if want else ""
                self.assertEqual(err.getvalue(), line)

    def test_fallback_prompts_equal_flag_off_prompts(self):
        for text in ("plain text only\n", "## Objective\n" + "x" * (tw.MAX_CHARS + 1)):
            self.assertEqual(capture(text, {tw.FLAG: "1"}), capture(text, {}))


class NonUtf8(unittest.TestCase):
    """HEAD already raises UnicodeDecodeError for a non-UTF-8 order (execute and work_id_of both read utf-8-sig).
    Flag on must be exactly that: same exception, same path, no prompt sent, no envelope."""

    def test_flag_on_equals_flag_off(self):
        bad = b"work_id: HX-BAD\n## Objective\ncaf\xe9 \xff\xfe\n"
        got = {}
        for name, env in (("off", {}), ("on", {tw.FLAG: "1"})):
            steps, err = [], io.StringIO()
            with contextlib.redirect_stderr(err), self.assertRaises(UnicodeDecodeError) as cm:
                capture(bad, env, steps=steps)
            self.assertEqual((steps, err.getvalue()), ([], ""))  # nothing sent, nothing printed
            got[name] = (type(cm.exception), cm.exception.args)
        self.assertEqual(got["on"], got["off"])
        with tempfile.TemporaryDirectory(dir=os.environ.get("TEMP")) as tmp:
            f = Path(tmp) / "o.md"
            f.write_bytes(bad)
            with self.assertRaises(UnicodeDecodeError):  # the pre-flag reader the real entry path uses
                runner.work_id_of(f)


if __name__ == "__main__":
    unittest.main()
