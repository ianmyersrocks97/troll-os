"""Offline tests for t3host/unit.py and hexgenie-t3.service. Nothing live: no guest, QEMU, QMP or serial port.

Run (pinned interpreters only; the guard below refuses anything else):
    D:/Plans/hexGenieOS/runtime/python-no-build-s0-02-fix/Scripts/python.exe -IB os-image/tests/t3host/test_unit.py -v
    wsl.exe -d hexgenie -u hexgenie --exec /usr/bin/python3 -IB -S os-image/tests/t3host/test_unit.py -v
Frames are synthetic, built with the sibling t3guest/probe.py encoder so the two sides cannot drift apart.
Static reads: hexgenie-t3.service, t3guest/probe.py.
"""
from hashlib import sha256
import os
from pathlib import Path
import sys
import threading
import unittest

PINNED = os.path.normcase("D:/Plans/hexGenieOS/runtime/python-no-build-s0-02-fix/Scripts/python.exe")


def guard():
    windows = os.path.normcase(os.path.abspath(sys.executable)) == os.path.normcase(os.path.abspath(PINNED))
    wsl = sys.platform == "linux" and sys.executable == "/usr/bin/python3" and sys.flags.no_site
    if not ((windows or wsl) and sys.flags.isolated and sys.dont_write_bytecode):
        raise SystemExit("refusing: run with the pinned python -IB (or wsl hexgenie python3 -IB -S)")


guard()
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(1, str(HERE.parent / "t3guest"))
import unit as u                      # noqa: E402
import probe as p                     # noqa: E402

CH, BOOT = "0123456789abcdef0123456789abcdee", "3f1c2d4e-5a6b-4c7d-8e9f-0a1b2c3d4e5f"
OTHER = "4f1c2d4e-5a6b-4c7d-8e9f-0a1b2c3d4e5f"


def doc(**over):
    d = dict(u.FIXED, challenge=CH, boot_id=BOOT, checks=dict.fromkeys(u.CHECKS, True),
             mem_mib=5888, elapsed_ms=120000, state_entries=3)
    d.update(over)
    return d


def frame(pre=b"", post=b"", **over):
    return pre + p.encode(doc(**over)) + post


class Contract(unittest.TestCase):
    def test_matches_probe(self):
        self.assertEqual(u.FIELDS, set(p.FIELDS))
        self.assertEqual(u.CHECKS, p.CHECKS)
        self.assertEqual(u.PREFIX, p.PREFIX)
        self.assertEqual(u.MAX_FRAME, p.MAX_FRAME)
        self.assertEqual((u.APP, u.INDEX, u.CLIENT), (p.APP_SHA256, p.INDEX_SHA256, p.CLIENT_SHA256))
        self.assertEqual((u.FIXED["version"], u.FIXED["body_bytes"]), (p.VERSION, p.CLIENT_SIZE))
        self.assertEqual(p.decode(frame()), doc())   # the guest's own decoder agrees


class Accept(unittest.TestCase):
    def test_positive(self):
        spent = set()
        out = u.accept(frame(b"[ 1.0] booting\r\n", b"[ 9.0] reboot: Power down\n"), CH, spent)
        h = sha256(BOOT.encode()).hexdigest()
        self.assertEqual(out["boot_id_sha256"], h)
        self.assertEqual(spent, {h})
        self.assertNotIn("boot_id", out)
        self.assertNotIn("challenge", out)
        self.assertEqual(u.accept(frame()[:-1] + b"\r\n", CH, set())["status"], "PASS")   # ONLCR boundary

    def test_replay_refused(self):
        spent = set()
        u.accept(frame(), CH, spent)
        for snapshot in (spent, {BOOT}):
            with self.subTest(snapshot=snapshot), self.assertRaisesRegex(ValueError, "reused boot"):
                u.accept(frame(), CH, set(snapshot))
        self.assertEqual(len(spent), 1)

    def test_invalid_replay_snapshot(self):
        for snapshot in ([], frozenset(), {1}, {"x"}, {"A" * 64}, set(f"{i:064x}" for i in range(32768))):
            with self.subTest(n=len(snapshot)), self.assertRaisesRegex(ValueError, "invalid replay snapshot"):
                u.accept(frame(), CH, snapshot)

    def test_challenge(self):
        for bad in ("0" * 32, "00" * 16, CH.upper(), CH[:-1], CH + "0", None, b"x" * 32):
            with self.subTest(bad=bad), self.assertRaisesRegex(ValueError, "invalid challenge"):
                u.accept(frame(), bad, set())
        with self.assertRaisesRegex(ValueError, "challenge or boot identity"):
            u.accept(frame(), "1123456789abcdef0123456789abcdee", set())
        for over in (dict(challenge=None), dict(boot_id=None), dict(boot_id="3f1c2d4e-5a6b-1c7d-8e9f-0a1b2c3d4e5f")):
            with self.subTest(over=over), self.assertRaisesRegex(ValueError, "challenge or boot identity"):
                u.accept(frame(**over), CH, set())
        # A second visible boot identity anywhere on the wire is conflicting evidence.
        with self.assertRaisesRegex(ValueError, "challenge or boot identity"):
            u.accept(frame(('{"boot_id": "%s"}\n' % OTHER).encode()), CH, set())

    def test_guest_evidence(self):
        cases = [dict(checks=dict(dict.fromkeys(u.CHECKS, True), residue=False), status="FAIL"),
                 dict(status="FAIL"), dict(app_sha256="0" * 64), dict(version="0.1.17"), dict(http_status=404),
                 dict(xfo="other"), dict(csp_frame_ancestors="self"), dict(extra_listeners=1), dict(block_devices=1),
                 dict(body_bytes=23679)]
        for over in cases:
            with self.subTest(over=over), self.assertRaisesRegex(ValueError, "guest evidence"):
                u.accept(frame(**over), CH, set())

    def test_bounds(self):
        for over in (dict(mem_mib=5631), dict(mem_mib=6145), dict(elapsed_ms=0), dict(elapsed_ms=300001),
                     dict(state_entries=10000), dict(mem_mib=None)):
            with self.subTest(over=over), self.assertRaisesRegex(ValueError, "observation out of range"):
                u.accept(frame(**over), CH, set())
        self.assertEqual(u.accept(frame(elapsed_ms=300000, mem_mib=6144), CH, set())["elapsed_ms"], 300000)

    def test_fatal_markers(self):
        for name, marker in u.FATAL.items():
            with self.subTest(name), self.assertRaisesRegex(ValueError, "conflicting serial evidence"):
                u.accept(frame(b"x " + marker.upper() + b"\n"), CH, set())

    def test_malformed_frames(self):
        good = frame()
        body = good[len(u.PREFIX):-1]
        cases = {
            "missing": b"booting\n", "two": good + good, "lowercase second": good + b"hx_t3\n",
            "unframed": b"x" + good, "incomplete": good[:-1], "empty": u.PREFIX + b"\n",
            "spaces": u.PREFIX + body.replace(b",", b", ", 1) + b"\n",
            "duplicate": u.PREFIX + body[:-1] + b',"xfo":"DENY"}\n',
            "float": frame(mem_mib=5888.0), "extra": u.PREFIX + body[:-1] + b',"zz":1}\n',
            "missing check": frame(checks=dict.fromkeys(u.CHECKS[:-1], True)),
            "int check": frame(checks=dict(dict.fromkeys(u.CHECKS, True), stop=1)),
            "not bytes": good.decode(), "oversize": b"x\n" * (u.LIMIT // 2) + good,
            "long": u.PREFIX + b"{" + b" " * u.MAX_FRAME + b"}\n", "non-ascii": u.PREFIX + b'{"\xff":1}\n',
            "bool count": u.PREFIX + body.replace(b'"state_entries":3', b'"state_entries":true') + b"\n",
        }
        for name, console in cases.items():
            with self.subTest(name), self.assertRaises(ValueError):
                u.accept(console, CH, set())

    def test_concurrent_accept_burns_once(self):
        spent, results, gate = set(), [], threading.Barrier(8)

        def go():
            gate.wait()
            try:
                results.append(u.accept(frame(), CH, spent))
            except ValueError:
                results.append(None)
        threads = [threading.Thread(target=go) for _ in range(8)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual(sum(r is not None for r in results), 1)
        self.assertEqual(len(spent), 1)


class Accounting(unittest.TestCase):
    def test_observed_boot_ids(self):
        self.assertEqual(u.observed_boot_ids(frame()), {BOOT})
        partial = b'junk "boot_id" : "%s" more' % OTHER.encode()
        self.assertEqual(u.observed_boot_ids(frame(partial + b"\n")), {BOOT, OTHER})
        self.assertEqual(u.observed_boot_ids(b'"boot_id":"not-a-uuid-not-a-uuid-not-a-uuid-xx"'), set())
        many = b"".join(b'"boot_id":"%08x-0000-4000-8000-000000000000"\n' % i for i in range(17))
        with self.assertRaisesRegex(ValueError, "too many"):
            u.observed_boot_ids(many)
        for bad in ("text", b"x" * (u.LIMIT + 1)):
            with self.assertRaisesRegex(ValueError, "serial bound"):
                u.observed_boot_ids(bad)

    def test_diagnostics_never_return_guest_text(self):
        secret = b"Traceback (most recent call last) SECRET_TOKEN=abc ttyS0\n"
        out = u.diagnostics(secret + frame(checks=dict(dict.fromkeys(u.CHECKS, True), csp=False, stop=False),
                                           status="FAIL"))
        self.assertEqual((out["bounded"], out["frame"], out["failed"]), (True, True, ["csp", "stop"]))
        self.assertEqual(out["counts"]["traceback"], 1)
        self.assertEqual(out["counts"]["serial"], 1)
        self.assertNotIn(b"SECRET", repr(out).encode())
        self.assertEqual(set(out["counts"]), set(u.HINTS) | set(u.FATAL))
        self.assertEqual(u.diagnostics(b"garbage")["frame"], False)
        self.assertEqual(u.diagnostics("str"), dict(bounded=False, frame=False, counts={}, failed=[]))


class Shutdown(unittest.TestCase):
    def test_exact_witness(self):
        self.assertIs(u.require_shutdown(dict(u.QMP), 0), True)
        bad = [dict(u.QMP, kvm=False), dict(u.QMP, drives=[{"file": "x"}]), dict(u.QMP, vcpus=True),
               dict(u.QMP, pci_classes=[0x600, 0x601, 0x101]), dict(u.QMP, events=["SHUTDOWN"]),
               dict(u.QMP, shutdown=[dict(guest=False, reason="host-qmp-quit")]),
               {k: v for k, v in u.QMP.items() if k != "serial"}, dict(u.QMP, extra=1), [], None]
        for qmp in bad:
            with self.subTest(qmp=qmp), self.assertRaisesRegex(ValueError, "guest shutdown"):
                u.require_shutdown(qmp, 0)
        for code in (1, -9, None, False, 0.0):
            with self.subTest(code=code), self.assertRaisesRegex(ValueError, "guest shutdown"):
                u.require_shutdown(dict(u.QMP), code)


def unit_file():
    rows, section = [], None
    for line in (HERE / "hexgenie-t3.service").read_text("ascii").splitlines():
        if not line.strip() or line.startswith("#"):
            continue
        if line.startswith("["):
            section = line.strip("[]")
            continue
        key, _, value = line.partition("=")
        rows.append((section, key, value))
    return rows


class UnitFile(unittest.TestCase):
    """The contract in t3guest/README.md "What the guest must provide"."""

    def setUp(self):
        self.rows = unit_file()
        self.one = {}
        for section, key, value in self.rows:
            self.one.setdefault((section, key), []).append(value)

    def get(self, key, section="Service"):
        values = self.one.get((section, key), [])
        self.assertEqual(len(values), 1, key)
        return values[0]

    def test_identity_and_privileges(self):
        for key, want in (("User", "65534"), ("Group", "65534"), ("SupplementaryGroups", ""),
                          ("NoNewPrivileges", "yes"), ("CapabilityBoundingSet", ""), ("AmbientCapabilities", ""),
                          ("RestrictSUIDSGID", "yes"), ("LockPersonality", "yes"), ("PrivateDevices", "yes"),
                          ("Type", "oneshot"), ("Restart", "no")):
            self.assertEqual(self.get(key), want, key)
        self.assertEqual(set(self.get("RestrictAddressFamilies").split()), {"AF_UNIX", "AF_INET", "AF_INET6"})
        self.assertNotIn(("Service", "Environment"), self.one)
        self.assertNotIn(("Service", "EnvironmentFile"), self.one)

    def test_argv_is_exactly_the_probe(self):
        self.assertEqual(self.get("ExecStart"), f"{p.PYTHON} -IB -S {p.PROBE_PATH}")
        self.assertEqual(sum(k.startswith("Exec") for _, k, _ in self.rows), 1)

    def test_stdio_and_state(self):
        for key, want in (("StandardInput", "null"), ("StandardOutput", "tty"), ("TTYPath", "/dev/ttyS0"),
                          ("StandardError", "null"), ("KillMode", "control-group"),
                          ("RuntimeDirectory", "hexgenie-t3"), ("RuntimeDirectoryMode", "0700"),
                          ("RuntimeDirectoryPreserve", "no")):
            self.assertEqual(self.get(key), want, key)
        self.assertEqual("/run/" + self.get("RuntimeDirectory"), p.RUN)

    def test_network_is_loopback_only(self):
        # PrivateNetwork gives a namespace whose only interface is lo, brought up by systemd before ExecStart.
        self.assertEqual(self.get("PrivateNetwork"), "yes")
        self.assertEqual(self.get("IPAddressDeny"), "any")
        self.assertEqual(self.get("IPAddressAllow"), "127.0.0.1/32")
        self.assertEqual(self.get("SocketBindAllow"), f"ipv4:tcp:{p.PORT}")
        for section, key, value in self.rows:
            self.assertFalse(key in ("After", "Wants", "Requires") and "network" in value, (key, value))

    def test_limits_cover_probe_budget(self):
        timeout = int(self.get("TimeoutStartSec"))
        self.assertGreaterEqual(timeout, p.T_TOTAL)
        self.assertLessEqual(u.BOUNDS["elapsed_ms"][1], timeout * 1000)
        self.assertTrue(self.get("MemoryMax") and self.get("TasksMax"))
        self.assertEqual((self.get("LimitCORE"), self.get("LimitFSIZE"), self.get("LimitNOFILE")), ("0", "1G", "4096"))

    def test_one_shot_boot(self):
        for key in ("SuccessAction", "FailureAction"):
            self.assertEqual(self.get(key, "Unit"), "poweroff")
        self.assertEqual(self.get("ConditionVirtualization", "Unit"), "vm")
        self.assertIn("hexgenie.challenge", self.one[("Unit", "ConditionKernelCommandLine")])


if __name__ == "__main__":
    unittest.main()
