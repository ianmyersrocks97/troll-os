"""Public policy only. Do not invoke the generator, even with fake data."""
from pathlib import Path
import runpy
import unittest

module = runpy.run_path(str(Path(__file__).with_name("guest_custodian.py")))
policy = dict(guest_boot_id="synthetic", builder_uid=1000, evaluator_uid=1001,
              builder_family="alpha", evaluator_family="beta", builder_read_denied=True,
              offline=True, fresh_snapshot=True, run_id="a"*32)


class Policy(unittest.TestCase):
    def test_distinct(self):
        self.assertEqual(module["authorize"](policy, 1001, "hx-eval", "synthetic"), "a"*32)

    def test_fail_closed(self):
        for field, value in (("builder_uid", 1001), ("builder_uid", 0), ("evaluator_uid", True),
                             ("builder_read_denied", False), ("guest_boot_id", "old"),
                             ("offline", 1), ("fresh_snapshot", False), ("run_id", "../bad"),
                             ("evaluator_family", "alpha")):
            with self.subTest(field=field), self.assertRaises(PermissionError):
                module["authorize"]({**policy, field: value}, 1001, "hx-eval", "synthetic")

    def test_builder_refused(self):
        with self.assertRaises(PermissionError):
            module["authorize"](policy, 1001, "builder", "synthetic")

    def test_only_public_rubric(self):
        self.assertEqual(module["public_verdict"](False, "citations"), {"pass": False, "rubric": "citations"})
        with self.assertRaises(PermissionError):
            module["public_verdict"](True, "answers or raw output")


if __name__ == "__main__":
    unittest.main()
