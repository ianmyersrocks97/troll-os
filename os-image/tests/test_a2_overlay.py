import runpy
from pathlib import Path
import unittest

IMAGE = Path(__file__).resolve().parents[1]
overlay = runpy.run_path(str(IMAGE / "scripts/a2_overlay.py"))


class Overlay(unittest.TestCase):
    def test_existing_target_refused(self):
        with self.assertRaises(ValueError):
            overlay["combine"](IMAGE, IMAGE, IMAGE)

    def test_missing_package_refused(self):
        with self.assertRaises((ValueError, FileNotFoundError)):
            overlay["plan"](IMAGE / "hive", IMAGE / "absent")


if __name__ == "__main__":
    unittest.main()
