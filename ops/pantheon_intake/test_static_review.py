"""Offline regression checks. Only the planted control goes to the local scanner."""
import json
from pathlib import Path
import unittest
from unittest.mock import patch
import static_review as review


class StaticReview(unittest.TestCase):
    def test_negative_control(self):
        result = review.scan("planted-no-op", review.PLANTED)
        self.assertEqual(result["warnings"], ["instruction"])
        self.assertFalse(result["activated"])

    def test_no_unknown_or_altered_candidate_enters_scanner(self):
        with patch.object(review.subprocess, "run", side_effect=AssertionError("spawned")):
            for name, data in [("unknown", review.PLANTED), ("planted-no-op", review.PLANTED + b" "),
                               ("coding-standards", review.PLANTED), ("verification-loop", b"x" * 65537)]:
                with self.assertRaises(ValueError):
                    review.scan(name, data)

    def test_transform_and_redirect_are_refused(self):
        with patch.object(review.http.client, "HTTPSConnection") as conn:
            response = conn.return_value.getresponse.return_value
            response.read.return_value = b"changed"
            for status in (200, 302):
                response.status = status
                with self.assertRaises(ValueError):
                    review.read("affaan-m/ECC", "LICENSE", review.PINS["affaan-m/ECC"][1])
            self.assertEqual(conn.return_value.close.call_count, 2)

    def test_snapshot(self):
        record = json.loads(Path(__file__).with_name("review.json").read_bytes())
        self.assertEqual([s["sha256"] for s in record["skills"][:-1]], list(review.SKILLS.values()))
        self.assertEqual(record["skills"][-1], review.scan("planted-no-op", review.PLANTED))
        self.assertEqual(len(record["skills"]), 5)
        self.assertTrue(all(not s["activated"] and not s["authenticated"] for s in record["skills"]))
        self.assertEqual([row["sha256"] for row in record["deerflow"]], list(review.DESIGN.values()))
        self.assertFalse(record["agentshield"]["ran"])
