import os,sys
import json
from pathlib import Path
import runpy
import tempfile
import unittest
from unittest.mock import Mock, patch
from types import SimpleNamespace
import subprocess

HERE = Path(__file__).resolve().parent
policy = runpy.run_path(str(HERE / 'supervised.py'))
publish, check_file = policy['publish'], policy['check_file']
stage = runpy.run_path(str(HERE / 'stage.py'))['stage']


class Packaging(unittest.TestCase):
    def test_settings(self):
        with tempfile.TemporaryDirectory(dir=HERE) as tmp:
            base = Path(tmp)
            publish(base)
            publish(base)
            config = base / "settings.json"
            check_file(config, None)
            config.write_text('{"defaultRuntimeMode":"full-access"}')
            publish(base)
            with self.assertRaises(ValueError):
                check_file(config, None)
            self.assertIn("full-access", config.read_text())
            config.write_text('{"defaultRuntimeMode":"full-access","defaultRuntimeMode":"approval-required"}')
            with self.assertRaises(ValueError):
                check_file(config, None)

    def test_competing_publication(self):
        with tempfile.TemporaryDirectory(dir=HERE) as tmp:
            base = Path(tmp)
            target = base / "settings.json"
            def collide(src, dst):
                self.assertEqual(json.loads(Path(src).read_bytes()), {"defaultRuntimeMode":"approval-required"})
                target.write_bytes(b"existing")
                raise FileExistsError()
            with patch("os.link", side_effect=collide):
                publish(base)
            self.assertEqual(list(base.iterdir()), [target])
            self.assertEqual(target.read_bytes(), b"existing")

    def test_hardlink(self):
        with tempfile.TemporaryDirectory(dir=HERE) as tmp:
            base = Path(tmp)
            publish(base)
            target = base / "settings.json"
            os.link(target, base / "duplicate")
            with self.assertRaises(ValueError):
                check_file(target, None)

    @unittest.skipUnless(sys.platform == "linux", "POSIX account aliases and nofollow")
    def test_atomic_home_and_redirects(self):
        with tempfile.TemporaryDirectory(dir=HERE) as tmp:
            root = Path(tmp)
            ordinary, atomic = root / "home", root / "var/home"
            home = atomic / "tester"
            home.mkdir(parents=True)
            ordinary.symlink_to(atomic)
            self.assertEqual(policy["canonical"](ordinary / "tester", ordinary, atomic), home)
            # WSL DrvFS does not expose Linux mode bits. Exercise ownership separately.
            profile = policy["profile"]
            with patch.dict(profile.__globals__, owned=lambda *_: None):
                profile(home, os.getuid(), True)
                profile(home, os.getuid(), False)
                target = home / ".t3/userdata/settings.json"
                target.rename(root / "protected")
                target.symlink_to(root / "protected")
                with self.assertRaises(ValueError):
                    profile(home, os.getuid(), True)
                target.unlink()
                target.parent.rmdir()
                target.parent.symlink_to(root)
                with self.assertRaises(OSError):
                    profile(home, os.getuid(), True)
            (atomic / "alias").symlink_to(home)
            with self.assertRaises(ValueError):
                policy["canonical"](ordinary / "alias", ordinary, atomic)

    def test_unsafe_owner(self):
        from types import SimpleNamespace
        for uid,mode in [(0,0o700),(1000,0o777)]:
            with self.assertRaises(ValueError):
                policy["owned"](SimpleNamespace(st_uid=uid,st_mode=mode),1000)

    def test_offline_only(self):
        check = policy["network"]
        reject = "0"*32 + " 00 " + "0 "*6 + "00200200 lo"
        check("kvm", ["lo"], ["Iface Destination"], [reject])
        for guest,devices,routes,ipv6 in [
            ("wsl",["lo"],["Iface"],[]), ("kvm",["lo","eth0"],["Iface"],[]),
            ("kvm",["lo"],["Iface","eth0"],[]), ("qemu",["lo"],["Iface"],["bad"]),
            ("kvm",["lo"],["Iface"],[reject.replace("lo","eth0")])]:
            with self.assertRaises(ValueError):
                check(guest,devices,routes,ipv6)

    def test_listener_refuses_preexisting_or_wildcard(self):
        listen = policy["listener"]
        for address in ("0100007F", "00000000"):
            tcp = f"header\n0: {address}:0EBD remote 0A x x x 1000 y 123"
            with patch.object(Path, "read_text", return_value=tcp), patch("os.getuid", return_value=1000, create=True):
                with self.assertRaises(ValueError):
                    listen()

    def test_http_ready(self):
        ready = policy["ready"]
        with patch("http.client.HTTPConnection") as http, patch.dict(ready.__globals__, listener=lambda p: p==321):
            response = http.return_value.getresponse.return_value
            response.status = 200
            response.read.return_value = b"<!doctype html><html>"
            ready(321)
            http.assert_called_once_with("127.0.0.1", 3773, timeout=2)
            for code,body in [(500,b"<html>"),(200,b"not HTML")]:
                response.status = code
                response.read.return_value = body
                with patch("time.monotonic", side_effect=[1,2,40]), patch("time.sleep"):
                    with self.assertRaises(ValueError):
                        ready(321)

    def test_corrupt(self):
        with tempfile.TemporaryDirectory(dir=HERE) as tmp:
            for name in json.loads((HERE / 'lock.json').read_bytes())['artifacts']:
                (Path(tmp) / name).write_bytes(b'wrong')
            with self.assertRaisesRegex(ValueError, 'wrong digest'):
                stage(Path(tmp))

    def test_rejects_hive_collision(self):
        bad = [(Path("usr/lib/hexgenie/unexpected"), b"x", False)]
        with patch.dict(stage.__globals__, entries=lambda cache: bad):
            with self.assertRaisesRegex(ValueError, 'reserved HIVE'):
                stage(None)

    def test_explicit_stop_only(self):
        supervise = policy["supervise"]
        for status in (0, 130, 1, -15, subprocess.TimeoutExpired("fixture", 12)):
            child = Mock(pid=111)
            child.poll.return_value = None
            child.wait.side_effect = [status]
            check = Mock(return_value="/user.slice/hexgenie-t3.service")
            release = Mock()
            with patch.dict(supervise.__globals__, check_peer=check, released=release), \
                    patch("os.killpg", create=True) as kill:
                receive = Mock(side_effect=[None, SimpleNamespace(si_pid=222)])
                if status in (0, 130):
                    supervise(child, receive)
                    release.assert_called_once_with(check.return_value, 222)
                else:
                    with self.assertRaises((ValueError, subprocess.TimeoutExpired)):
                        supervise(child, receive)
                    release.assert_not_called()
                check.assert_called_once_with(222, "stop")
                kill.assert_called_once_with(111, policy["signal"].SIGTERM)
                child.wait.assert_called_once_with(timeout=12)

    def test_spontaneous_exit_and_stop_race_fail(self):
        supervise = policy["supervise"]
        for polls in ([130], [1], [0], [None, 130]):
            child = Mock(pid=111)
            child.poll.side_effect = polls
            with patch.dict(supervise.__globals__, check_peer=Mock()), patch("os.killpg", create=True) as kill:
                with self.assertRaises(ValueError):
                    supervise(child, lambda: SimpleNamespace(si_pid=222))
                kill.assert_not_called()

    def test_stop_rejects_unrecognized_sender(self):
        supervise = policy["supervise"]
        child = Mock(pid=111)
        child.poll.return_value = None
        with patch.dict(supervise.__globals__, check_peer=Mock(side_effect=ValueError)), \
                patch("os.killpg", create=True) as kill:
            with self.assertRaises(ValueError):
                supervise(child, lambda: SimpleNamespace(si_pid=222))
            kill.assert_not_called()

    def test_release_requires_no_leftovers(self):
        members = f"{os.getpid()} 222"
        occupied = "header\n0: 0100007F:0EBD remote 0A"
        for data in ([members+" 333"], [members, occupied], [members, "header", occupied]):
            with patch.object(Path, "read_text", side_effect=data), self.assertRaises(ValueError):
                policy["released"]("/fixture", 222)
        with patch.object(Path, "read_text", side_effect=[members, "header", "header"]):
            policy["released"]("/fixture", 222)

    def test_service(self):
        service = (HERE / 'hexgenie-t3.service').read_text()
        self.assertNotIn('/usr/lib/hexgenie/', service)
        self.assertNotIn('SuccessExitStatus', service)
        self.assertIn('ExecStop=/usr/bin/python3 -IB /usr/lib/hexgenie-t3/supervised.py stop', service)
        for target in ('node/bin', 'supervised.py'):
            self.assertIn('/usr/lib/hexgenie-t3/' + target, service)
        self.assertIn('/usr/lib/hexgenie-t3/t3/t3',policy['BINARY'])
        for item in ('supervised.py serve', 'DO_NOT_TRACK=1', 'T3CODE_TELEMETRY_ENABLED=false',
                     'ExecStartPost=', 'supervised.py ready', 'ExecStartPre=', 'T3CODE_LAN=false'):
            self.assertIn(item, service)


if __name__ == '__main__':
    unittest.main()
