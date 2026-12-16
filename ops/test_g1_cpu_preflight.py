"""Offline regression checks. Run python -IB ops/test_g1_cpu_preflight.py."""
from contextlib import redirect_stdout
from io import StringIO
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import g1_cpu_preflight as check


class Preflight(unittest.TestCase):
    def setUp(self):
        self.inputs = check.inputs()
        self.base = json.loads(self.inputs[0])["models"]
        self.static = json.loads(self.inputs[2])["models"]

    def test_evidence_is_not_a_grant(self):
        result = check.audit(*self.inputs)
        self.assertEqual(result["status"], "BLOCKED")
        self.assertFalse(result["activation"])
        self.assertEqual(result["failover"], "NO_ALTERNATIVE")
        self.assertEqual(result["controller"], "REFUSED_BEFORE_JOB")
        self.assertFalse(any(m["eligible"] for m in result["models"].values()))
        self.assertEqual(result["models"]["nanbeige"]["unspecified_slots"], 37)
        self.assertIn("FINAL_MESSAGE_GUARD_DIFFERS", result["models"]["incumbent"]["review"])
        self.assertNotIn("path", json.dumps(result))
        with redirect_stdout(StringIO()):
            self.assertEqual(check.main(), 2)

    def test_exact_pins_and_missing_data(self):
        for i in range(3):
            for changed in (b"", b"{}", self.inputs[i]+b" ", self.inputs[(i+1)%3]):
                with self.subTest(i=i, size=len(changed)):
                    args = list(self.inputs)
                    args[i] = changed
                    with self.assertRaises(ValueError):
                        check.audit(*args)

    def test_disallowed_claims_and_cross_artifact(self):
        row = self.static["nanbeige"]
        with self.assertRaises(ValueError):
            check.compare(row, self.base["incumbent"])
        for k, value in (("activation", "PASS"), ("ids_equal", 1), ("context", True),
                         ("token_mismatch_count", False), ("token_mismatch_count", 1),
                         ("template_equal", False), ("unspecified_slots", 0),
                         ("gguf_revision", "0"*40), ("gguf_tokenizer_metadata_sha256", "0"*64)):
            with self.subTest(k=k), self.assertRaises(ValueError):
                check.compare({**row, k: value}, self.base["nanbeige"])

    def test_refusal_redacts_failure(self):
        with patch.object(check, "inputs", side_effect=FileNotFoundError("private fixture")), \
                redirect_stdout(StringIO()) as output:
            self.assertEqual(check.main(), 3)
            self.assertEqual(json.loads(output.getvalue()), dict(status="EVIDENCE_REJECTED", activation=False))


if __name__ == "__main__":
    unittest.main()
