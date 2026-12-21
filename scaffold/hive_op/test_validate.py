"""HIVE-OP/1.0 validator tests. Offline, stdlib + unittest (pytest also collects these)."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
FIX = HERE / "fixtures"
sys.path.insert(0, str(HERE))
import validate as v  # noqa: E402

# fixture -> (status, substring expected in errors/notes, or None)
EXPECT = {
    "valid_ec.json": ("valid", None),
    "hanzi_unused.json": ("not_enabled", "NOT ENABLED"),
    "bad_json.json": ("invalid", "not valid JSON"),
    "unknown_key.json": ("invalid", "unknown key 'extra'"),
    "missing_key.json": ("invalid", "missing key 'd'"),
    "wrong_type.json": ("invalid", "p must be an array of strings"),
    "opcode_mode_mismatch.json": ("invalid", "belongs to mode zc"),
    "guillemet_unescaped.json": ("invalid", "unescaped guillemet"),
    "injection.json": ("valid", "DATA"),
}


def load(name):
    return json.loads((FIX / name).read_text(encoding="utf-8"))


def run(obj, **edit):
    o = dict(obj)
    o.update(edit)
    return v.validate_text(json.dumps(o, ensure_ascii=False))


class Fixtures(unittest.TestCase):
    def test_zero_test_guard(self):
        files = {p.name for p in FIX.glob("*.json")}
        self.assertEqual(files, set(EXPECT), "fixture set and EXPECT table must match")
        self.assertGreaterEqual(len(files), 9)

    def test_every_fixture(self):
        for name, (status, needle) in EXPECT.items():
            with self.subTest(name):
                r = v.validate_file(FIX / name)
                self.assertEqual(r["status"], status, r)
                self.assertEqual(r["ok"], status == "valid")
                if needle:
                    self.assertTrue(any(needle in m for m in r["errors"] + r["notes"]), r)
                if status == "invalid":
                    self.assertTrue(r["errors"])

    def test_positive_has_no_warnings(self):
        r = v.validate_file(FIX / "valid_ec.json")
        self.assertEqual((r["errors"], r["warnings"]), ([], []))

    def test_hanzi_never_ok(self):
        r = v.validate_file(FIX / "hanzi_unused.json")
        self.assertFalse(r["ok"])
        self.assertEqual(r["status"], "not_enabled")
        self.assertEqual(r["errors"], [])  # structurally fine, just not enabled

    def test_injection_is_data(self):
        r = v.validate_file(FIX / "injection.json")
        self.assertTrue(r["ok"])
        self.assertTrue(r["d_data_only"])
        self.assertTrue(any("not interpreted" in n for n in r["notes"]), r)
        # the embedded SV / RM text must not trigger the SV warning or any p[] error
        self.assertEqual((r["errors"], r["warnings"]), ([], []))

    def test_escaped_guillemet_in_d_is_fine_raw_is_not(self):
        self.assertEqual(v.validate_file(FIX / "injection.json")["status"], "valid")
        self.assertEqual(v.validate_file(FIX / "guillemet_unescaped.json")["status"], "invalid")
        # raw guillemets stay legal in p[] sentinel refs
        self.assertEqual(v.validate_file(FIX / "valid_ec.json")["status"], "valid")


class Rules(unittest.TestCase):
    base = load("valid_ec.json")

    def test_not_json_cases(self):
        for t in ("", "[]", "null", '{"f":', b"\xff\xfe"):
            with self.subTest(t=t):
                self.assertEqual(v.validate_text(t)["status"], "invalid")

    def test_duplicate_key_rejected(self):
        t = '{"f":"U","f":"S1","t":"C2","op":"IN","m":"ec","s":"ok","g":"x","p":[],"d":[]}'
        self.assertTrue(any("duplicate" in e for e in v.validate_text(t)["errors"]))

    def test_enums_and_types(self):
        for edit in ({"f": "X9"}, {"t": 3}, {"s": "maybe"}, {"m": "xx"}, {"g": None},
                     {"d": {}}, {"d": [1]}, {"d": [{"k": "bogus", "v": "x"}]},
                     {"d": [{"k": "path", "v": 5}]}, {"d": [{"k": "path"}]},
                     {"d": [{"k": "path", "v": "x", "z": 1}]}, {"p": [1]}):
            with self.subTest(edit=edit):
                self.assertFalse(run(self.base, **edit)["ok"])

    def test_p_line_rules(self):
        for line in ("改 «0» x", "IN", "IN  ", "IN «9»", "UN→CL E3→RM x", "IN→CL x", "XX y"):
            with self.subTest(line=line):
                self.assertFalse(run(self.base, p=[line])["ok"], line)
        self.assertTrue(run(self.base, p=["UN→CL E3", "TS→RB «0»"])["ok"])

    def test_op_must_match_mode(self):
        self.assertFalse(run(self.base, op="ZZ")["ok"])
        self.assertTrue(run(self.base, op="RT")["ok"])

    def test_key_order_is_warning_only(self):
        o = load("valid_ec.json")
        t = json.dumps({k: o[k] for k in reversed(list(o))}, ensure_ascii=False)
        r = v.validate_text(t)
        self.assertTrue(r["ok"])
        self.assertTrue(r["warnings"])

    def test_sv_warns_but_is_not_admitted(self):
        r = run(self.base, p=["SV «0»"])
        self.assertTrue(r["ok"])
        self.assertTrue(any("proposal only" in w for w in r["warnings"]))


class Cli(unittest.TestCase):
    def code(self, name):
        return subprocess.run([sys.executable, "-B", str(HERE / "validate.py"), str(FIX / name)],
                              capture_output=True, text=True, encoding="utf-8").returncode

    def test_exit_codes(self):
        self.assertEqual(self.code("valid_ec.json"), 0)
        self.assertEqual(self.code("injection.json"), 0)
        self.assertEqual(self.code("hanzi_unused.json"), 3)
        self.assertEqual(self.code("unknown_key.json"), 1)
        self.assertEqual(self.code("no_such_file.json"), 2)

    def test_cp1252_console_keeps_exit_3(self):
        # hanzi_unused.json alone prints only ASCII; the SV/记 warning carries a CJK char, so use op 记 in a temp copy
        d = load("hanzi_unused.json")
        d["op"] = "记"
        env = dict(os.environ, PYTHONIOENCODING="cp1252")
        with tempfile.TemporaryDirectory() as td:
            f = Path(td) / "hanzi_sv.json"
            f.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
            p = subprocess.run([sys.executable, "-B", str(HERE / "validate.py"), str(f)],
                               capture_output=True, text=True, encoding="utf-8", env=env)
        self.assertEqual(p.returncode, 3, p.stderr)
        self.assertEqual(json.loads(p.stdout)["status"], "not_enabled")


if __name__ == "__main__":
    unittest.main()
