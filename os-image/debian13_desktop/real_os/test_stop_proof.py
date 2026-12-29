"""proof/troll-stop-proof.py may only ever signal the process it means. Needs Linux; the proof itself runs in a virtual PC.
python3 -B -m unittest test_stop_proof"""
import importlib.util
import os
import subprocess
import sys
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
if sys.platform == "win32":
    raise unittest.SkipTest("needs Linux")


sys.path.insert(0, str(HERE / "overlay/usr/libexec/hexgenie"))      # in the image they are one folder


def load():
    spec = importlib.util.spec_from_file_location("stop_proof", HERE / "proof/usr/libexec/hexgenie/test/troll-stop-proof.py")
    it = importlib.util.module_from_spec(spec); spec.loader.exec_module(it)
    it.safe = mock.Mock(stopped=lambda: False)
    return it


class FrozenGuard(unittest.TestCase):
    def proof(self, *pids):
        """The proof with these answers for the guard's MainPID, one after the other. Returns (it, what it signalled)."""
        it, pids, sent = load(), list(pids), []
        it.show = lambda unit, what: {"MainPID": lambda: str(pids.pop(0) if len(pids) > 1 else pids[0]), "ActiveState": lambda: "active"}.get(what, lambda: "0")()
        with mock.patch.object(it.time, "sleep"), mock.patch.object(it, "until", lambda what, seconds: what()), \
             mock.patch.object(os, "kill", lambda *a: sent.append(a)), mock.patch.object(it.signal, "pidfd_send_signal", lambda *a: sent.append(a)):
            try:
                it.frozen_guard()
            except Exception:  # noqa: BLE001 - as main() does
                it.checks["frozen_guard_finished"] = False
        return it, sent

    def setUp(self):
        self.job = subprocess.Popen(["sleep", "300"]); self.addCleanup(self.job.wait); self.addCleanup(self.job.kill)

    def test_no_guard_is_a_failed_check_and_nobody_is_signalled(self):
        it, sent = self.proof(0)
        self.assertEqual(sent, []); self.assertIn(False, it.checks.values())

    def test_a_guard_that_changed_is_a_failed_check_and_nobody_is_signalled(self):
        for later in ((self.job.pid, self.job.pid, 0), (self.job.pid, self.job.pid, os.getppid()), (self.job.pid, 0)):
            with self.subTest(later[1:]):
                it, sent = self.proof(*later)
                self.assertEqual(sent, []); self.assertIn(False, it.checks.values())

    def test_one_that_shows_no_life_afterwards_is_no_success(self):
        it, sent = self.proof(self.job.pid, self.job.pid, self.job.pid, os.getppid())
        self.assertEqual(len(sent), 1); self.assertTrue(it.checks["a_frozen_guard_is_begun_anew"]); self.assertFalse(it.checks["the_new_one_works"])

    @unittest.skipIf(subprocess.run(["systemctl", "--user", "show-environment"], capture_output=True).returncode, "no systemd of one's own")
    def test_the_real_thing(self):
        """With a small program in the guard's place that says that it lives, and the systemd of this account."""
        it, unit = load(), f"hx-proof-{os.getpid()}.service"
        beat = "import os,socket,time\ns=socket.socket(1,2)\nwhile 1:\n s.sendto(b'WATCHDOG=1',os.environ['NOTIFY_SOCKET'].replace('@',chr(0)));time.sleep(.5)"
        self.addCleanup(subprocess.run, ["systemctl", "--user", "stop", unit], capture_output=True)
        subprocess.run(["systemd-run", "--user", "--quiet", "--collect", "--unit", unit, "-p", "Type=exec", "-p", "WatchdogSec=3", "-p", "WatchdogSignal=SIGKILL",
                        "-p", "Restart=always", "-p", "RestartSec=1", "-p", "NotifyAccess=main", sys.executable, "-c", beat], check=True)
        it.show = lambda _, what: subprocess.run(["systemctl", "--user", "show", "-P", what, unit], capture_output=True, text=True, check=True).stdout.strip()
        wait = it.time.sleep
        with mock.patch.object(it.time, "sleep", lambda s: wait(min(s, 2))):
            it.frozen_guard()
        self.assertEqual(list(it.checks.values()), [True] * 3, it.facts)


if __name__ == "__main__":
    unittest.main()
