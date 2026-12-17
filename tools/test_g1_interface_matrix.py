"""Offline checks for tools/g1_interface_matrix.py. Reads repo files only; runs nothing.

Run: D:/Plans/hexGenieOS/runtime/python-no-build-s0-02-fix/Scripts/python.exe -IB tools/test_g1_interface_matrix.py -v
"""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import g1_interface_matrix as m


class Matrix(unittest.TestCase):
    def test_missing_matrix_is_not_run(self):
        self.assertFalse((m.ROOT / m.MATRIX).exists(), "the matrix now exists; replace this test with a PASS case")
        out = m.check()
        self.assertEqual(out, dict(status="NOT_RUN", missing_evidence=[m.MATRIX], runtime_tests_executed=False,
                                   release_assessment="unchanged"))

    def test_pinned_spec_still_checked_when_matrix_missing(self):
        def reader(name):
            data = m.read(name)
            return data + b"\n" if name == m.SPEC else data
        with self.assertRaisesRegex(ValueError, "review changed input"):
            m.check(reader)

    def test_present_matrix_is_read_and_validated(self):
        def reader(name):
            return b"# not a traceability matrix\n" if name == m.MATRIX else m.read(name)
        with self.assertRaisesRegex(ValueError, "uncovered definitions"):
            m.check(reader, exists=lambda name: True)

    def test_unsafe_matrix_refused(self):
        with self.assertRaisesRegex(ValueError, "unsafe or missing evidence"):
            m.check(exists=lambda name: True)   # claimed present, but read() finds no regular file

    def test_spec_inventory(self):
        rows = m.spec_rows(m.read(m.SPEC).replace(b"\r\n", b"\n").decode("utf-8"))
        self.assertEqual(sum(tag in m.ORIGINS for _, tag, _ in rows.values()), 135)


if __name__ == "__main__":
    unittest.main()
