"""Windows-only CPU boundary, no inference. Run from the worktree under Python -IB."""
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

if sys.platform == "win32":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from ops import g1_worker as worker


@unittest.skipUnless(sys.platform == "win32", "Windows only")
class Boundary(unittest.TestCase):
    def test_stop_and_disposable_scope(self):
        worker.guard()
        with self.assertRaisesRegex(RuntimeError, "outside disposable"):
            worker.guard(worker.ROOT)
        worker.RUNTIME.mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory(dir=worker.RUNTIME, prefix="g1-worker-") as folder:
            path = Path(folder)
            (path / "STOP").touch()
            with self.assertRaisesRegex(RuntimeError, "STOP"):
                worker.guard(path)

    def test_refuse_changed_pin_before_profile(self):
        with patch.object(worker.box, "digest", return_value="bad"), \
             patch.object(worker, "profile") as launch:
            with self.assertRaisesRegex(RuntimeError, "pin"):
                worker.check()
            launch.assert_not_called()

    def test_reject_wrong_request_and_acknowledgment(self):
        payload = worker.packet()
        self.assertEqual(len(payload), 689)
        digest = sha256(payload).hexdigest()
        ack = f"G1 ACK 689 {digest} 10013".encode("ascii")
        self.assertEqual(worker.ack(ack)[0]["sha256"], digest)
        for corrupt in [b"", ack + b"\n" + ack, ack.replace(b"689 ", b"688 "),
                        ack.replace(b"10013", b"0"), ack.replace(digest.encode(), b"0"*64)]:
            with self.assertRaises(RuntimeError):
                worker.ack(corrupt)
        with patch("ops.g1_journey.synthetic_request", return_value={"messages": []}):
            with self.assertRaisesRegex(RuntimeError, "packet changed"):
                worker.packet()

    def test_reject_oversized_output(self):
        with worker.pipe() as (source, sink):
            sink.write(b"x")
            with self.assertRaisesRegex(RuntimeError, "overflow"):
                worker.drain(source.fileno(), bytearray(worker.MAX_REPLY))

    def test_restart(self):
        worker.guard()
        before = set(worker.RUNTIME.glob("g1-worker-*"))
        for _ in range(2):
            with tempfile.TemporaryDirectory(dir=worker.RUNTIME, prefix="g1-test-") as tmp:
                env = dict.fromkeys(("HOME", "TEMP", "TMP", "USERPROFILE", "LOCALAPPDATA", "APPDATA"), tmp)
                env.update(SystemRoot=r"C:\Windows", WINDIR=r"C:\Windows", SystemDrive="C:",
                           PATH=r"C:\Windows\System32", HX_PARENT_ONLY="fixture-excluded")
                run = subprocess.run([sys.executable, "-IB", str(worker.ROOT / "ops/g1_worker.py")],
                                     cwd=worker.ROOT, env=env, stdin=subprocess.DEVNULL,
                                     capture_output=True, timeout=105)
                self.assertEqual(run.returncode, 0, run.stderr[-600:])
                self.assertEqual(len(run.stdout.splitlines()), 1)
                result = json.loads(run.stdout)
                print(json.dumps(result, sort_keys=True), flush=True)
                self.assertEqual(result["status"], "CPU_SMOKE_ONLY")
                self.assertFalse(result["activation"] or result["model_loaded"] or result["llama_gpu_offload"])
                self.assertEqual(result["handoff"]["sha256"], worker.PACKET_HASH)
                self.assertTrue(result["appcontainer"])
                self.assertEqual(result["capabilities"], 0)
                self.assertEqual(result["server_available_accelerators"], [])
                self.assertEqual(result["process_limit"], 1)
                self.assertEqual(result["cpu_rate_percent"], 20)
                self.assertEqual(result["ggml_cpu_add"], [8, -1, 7, 5])
                self.assertEqual(result["parent_connections"], 2)
                self.assertEqual(result["worker_connections"], 0)
                for key in ("child_launch", "outside_read", "outside_write", "input_write"):
                    self.assertEqual(result[key], "denied")
                for key in ("cancel", "server", "probe"):
                    self.assertTrue(0 < result[key]["peak_bytes"] < worker.LIMIT)
                self.assertLess(result["cancel"]["cancel_ms"], 2500)
                self.assertTrue(result["profile_deleted"] and result["work_removed"])
                self.assertEqual(before, set(worker.RUNTIME.glob("g1-worker-*")))


if __name__ == "__main__":
    unittest.main(verbosity=2)
