"""Run with the pinned interpreter -IB. No service, credentials, GUI, or installed model."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

if sys.platform == "win32":
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import windows_isolation as box


@unittest.skipUnless(sys.platform == "win32", "Windows only")
class IsolationTests(unittest.TestCase):
    def test_scope_and_fallback(self):
        box.guard()
        with self.assertRaisesRegex(RuntimeError, "outside disposable"):
            box.guard(box.ROOT)
        with tempfile.TemporaryDirectory(dir=box.RUNTIME, prefix="hx15-box-") as folder:
            home = Path(folder)
            (home / "STOP").touch()
            with self.assertRaisesRegex(RuntimeError, "STOP"):
                box.guard(home)
        with patch.object(box, "digest", return_value="bad"), patch.object(box, "profile") as launch:
            with self.assertRaisesRegex(RuntimeError, "input changed"):
                box.check()
            launch.assert_not_called()
        with patch.object(box, "positive", side_effect=TimeoutError), patch.object(box, "_child") as child:
            with self.assertRaises(TimeoutError):
                box.check()
            # Only cancellation is independent of the listener. Never try a weaker network path.
            self.assertEqual([c.args[3] for c in child.call_args_list], ["wait"])

    def test_disposable_restarts(self):
        box.guard()
        before = set(box.RUNTIME.glob("hx15-box-*"))
        with tempfile.TemporaryDirectory(dir=box.RUNTIME, prefix="hx15-test-") as folder:
            env = dict.fromkeys(("TEMP", "TMP", "USERPROFILE", "APPDATA", "LOCALAPPDATA", "HOME"), folder)
            env.update(SystemRoot=r"C:\Windows", SystemDrive="C:", WINDIR=r"C:\Windows",
                       PATH=r"C:\Windows\System32", HX_PARENT_ONLY="synthetic")
            for attempt in range(2):
                box.guard()
                cmd = [sys.executable, "-IB", str(Path(box.__file__).resolve())]
                run = subprocess.run(cmd, cwd=box.ROOT, stdin=subprocess.DEVNULL,
                                     capture_output=True, timeout=75, env=env)
                self.assertEqual(run.returncode, 0, run.stderr[-600:])
                self.assertEqual(len(run.stdout.splitlines()), 1)
                result = json.loads(run.stdout)
                print(json.dumps(dict(attempt=attempt + 1, result=result)), flush=True)
                self.assertEqual(result["probe"]["exit"] & 7, 7)
                self.assertIn(result["probe"]["exit"], (15, 23, 39))
                self.assertEqual(result["parent_connections"], 2)
                self.assertEqual(result["received_probe_connections"], 0)
                self.assertTrue(0 < result["probe"]["peak_bytes"] < box.LIMIT)
                for proc in (result["probe"], result["cancel"]):
                    self.assertEqual(proc["capabilities"], 0)
                    self.assertTrue(proc["appcontainer"])
                    self.assertFalse(proc["handles_inherited"])
                self.assertGreaterEqual(result["cancel"]["observed_reads"], 10000)
                self.assertEqual(result["cancel"]["exit"], 0)
                self.assertLess(result["cancel"]["cancel_ms"], 2500)
                self.assertTrue(result["disposable_removed"])
                self.assertEqual(result["profile_delete_hresult"], 0)
                self.assertEqual(before, set(box.RUNTIME.glob("hx15-box-*")))
                self.assertFalse(list(Path(folder).rglob("receipt*")))


if __name__ == "__main__":
    unittest.main(verbosity=2)
