"""Offline tests. Supply reviewed source directories via optional command arguments."""
import runpy
from pathlib import Path
import shutil
import sys
import tempfile
import unittest
from unittest.mock import patch

IMAGE = Path(__file__).resolve().parents[1]
overlay = runpy.run_path(str(IMAGE / "scripts/a2_overlay.py"))
HIVE = IMAGE / "hive"
T3 = IMAGE / "t3"
if not (HIVE / "hive").exists() and not (T3 / "lock.json").exists():
    HIVE = IMAGE.parent / "artifacts/reviewed/os-image/hive"
    T3 = IMAGE.parent / "artifacts/reviewed/os-image/t3"


class Overlay(unittest.TestCase):
    def test_existing_target_refused(self):
        with self.assertRaises(ValueError):
            overlay["combine"](IMAGE, IMAGE, IMAGE)

    def test_missing_package_refused(self):
        with self.assertRaises((ValueError, FileNotFoundError)):
            overlay["plan"](IMAGE / "hive", IMAGE / "absent")

    def test_verified_snapshot(self):
        with tempfile.TemporaryDirectory(dir=IMAGE) as tmp:
            work = Path(tmp)
            pins = overlay["prepare"](HIVE, T3, work)
            self.assertEqual(pins, overlay["plan"](HIVE, T3))
            self.assertEqual(len(pins), 23)
            for key, expected in overlay["PINS"].items():
                self.assertEqual(pins["os-image/" + key], expected)
            for group in ("hive", "t3"):
                key = f"os-image/{group}/stage.py"
                self.assertIn("stage", runpy.run_path(str(work / key)))

    def test_both_stagers_must_match_before_any_execution(self):
        for name in ("hive/stage.py", "t3/stage.py", "hive/payload.json", "t3/lock.json"):
            with self.subTest(file=name), tempfile.TemporaryDirectory(dir=IMAGE) as tmp:
                work = Path(tmp)
                for key in overlay["PINS"]:
                    group, item = key.split("/")
                    dest = work / key
                    dest.parent.mkdir(exist_ok=True)
                    shutil.copyfile((HIVE if group == "hive" else T3) / item, dest)
                (work / name).write_bytes(b"raise SystemExit('unreviewed input')")
                target = work / "snapshot"
                target.mkdir()
                with patch("runpy.run_path", side_effect=AssertionError("premature execution")):
                    with self.assertRaisesRegex(ValueError, "input pin mismatch"):
                        overlay["prepare"](work / "hive", work / "t3", target)
                self.assertEqual(list(target.iterdir()), [])


if __name__ == "__main__":
    if len(sys.argv) == 3 and not sys.argv[1].startswith("-"):
        HIVE, T3 = (Path(p).resolve(strict=True) for p in sys.argv[1:])
        del sys.argv[1:]
    unittest.main()
