"""Synthetic aggregate arithmetic only. Never imports or calls the sealed runner."""
import hashlib
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from g2_aggregate import PINS, PUBLIC, validate

DIGEST = hashlib.sha256(b"synthetic test commitment").hexdigest()


def encode(data):
    body = json.dumps(data, sort_keys=True, separators=(",", ":")).encode()
    return json.dumps({**data, "result_sha256": hashlib.sha256(body).hexdigest()}).encode()


class Aggregate(unittest.TestCase):
    def setUp(self):
        self.data = dict(schema="hexgenie.w25.private-score.v1", rehearsal=False, admission=False,
                         case_count=20, hashes={**PINS, "corpus": DIGEST},
                         metrics=dict(baseline=dict(calls=20, exact=7, wrong=13, unavailable=0),
                                      selected=dict(calls=20, exact=10, wrong=10, unavailable=0),
                                      wins=4, regressions=1, exact_delta=3, tied=15, unknown=0))

    def test_unverified_even_when_consistent(self):
        result = validate(encode(self.data), DIGEST)
        self.assertFalse(result["admission"])
        self.assertEqual(result["independent_custody"], "NOT_VERIFIED")

    def test_missing_arm(self):
        m = self.data["metrics"]
        m.update(tied=14, unknown=1)
        m["baseline"].update(exact=6, unavailable=1)
        self.assertEqual(validate(encode(self.data), DIGEST)["metrics"], m)
        m["selected"].update(exact=12, wrong=8)
        self.assertRaises(ValueError, validate, encode(self.data), DIGEST)

    def test_schema_and_ownership(self):
        for patch in (dict(rehearsal=True), dict(admission=True), dict(case_count=19),
                      dict(text="private"), dict(hashes={**PINS, "runner": "0"*64, "corpus": DIGEST})):
            self.assertRaises(ValueError, validate, encode({**self.data, **patch}), DIGEST)
        for expected in (PUBLIC, "x", "0"*64):
            self.assertRaises(ValueError, validate, encode(self.data), expected)

    def test_tamper_duplicate_and_size(self):
        raw = encode(self.data)
        for broken in (raw.replace(b'20', b'21'), b'{"case_count":20,' + raw[1:], raw + b" "*4096):
            self.assertRaises(ValueError, validate, broken, DIGEST)

    def test_paired_count_consistency(self):
        for patch in (dict(wins=True), dict(exact_delta=4), dict(wins=5, tied=14, exact_delta=4),
                      dict(tied=14, unknown=1), dict(wins=5, regressions=2, tied=13, extra=0)):
            bad = {**self.data, "metrics": {**self.data["metrics"], **patch}}
            self.assertRaises(ValueError, validate, encode(bad), DIGEST)


if __name__ == "__main__":
    unittest.main()
