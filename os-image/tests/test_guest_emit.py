"""Offline emitter controls. Identity, ownership and kernel channels use a synthetic root.
All 89 installed payload bytes, the pinned SQL child and the host verifier are real.
No VM, service, privilege transition or host setting is involved.
"""
import base64
from datetime import datetime, timezone
from hashlib import sha256
import json
import os
from pathlib import Path
import runpy
import subprocess
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE))
import guest_emit as guest
import guest_emit_bundle as builder
import product_probe as host

NOW = datetime(2026, 12, 17, 4, 0, tzinfo=timezone.utc)
IMAGE = "hexgenieos-isolated.20261217.test"
EXPECTED = {"image_id": IMAGE, "media_sha256": "ab"*32}
BOOT = "efac3627-5a6d-4d31-b944-677edf2db315"
TOKEN = "0123456789abcdef0123456789abcdef"
CMD = b"console=ttyS0 root=LABEL=test hexgenie.challenge=" + TOKEN.encode() + b"\n"
STAGE = runpy.run_path(str(HERE.parent / "hive/stage.py"))
REAL_RUN = subprocess.run


def child(*args, **kwargs):
    # Windows lacks preexec_fn. Preserve the real subprocess, its -IB -S flags and SQL code.
    kwargs.pop("preexec_fn")
    if os.name == "nt":
        kwargs["env"] = {"SystemRoot": os.environ["SystemRoot"], "WINDIR": os.environ["WINDIR"]}
    return REAL_RUN(*args, **kwargs)


def product():
    host.guard()
    manifest_bytes = (ROOT / "os-image/hive/payload.json").read_bytes().replace(b"\r\n", b"\n")
    files = {guest.MANIFEST: manifest_bytes}
    manifest = json.loads(manifest_bytes)
    cmp = Path("C:/hive-work/cmp") if os.name == "nt" else Path("/mnt/c/hive-work/cmp")
    for group, base in (("cmp", cmp), ("project", ROOT)):
        for key, expected in manifest[group].items():
            data = STAGE["source"](base, key)
            if group == "project":
                data = data.replace(b"\r\n", b"\n")
            host.require(sha256(data).hexdigest() == expected, "bad source")
            p = Path(key)
            dest = STAGE["DEST"]
            target = dest[p.suffix] / p.name if p.suffix in dest else STAGE["APP"] / p
            files[target.as_posix()] = data
    host.require({k: sha256(v).hexdigest() for k, v in files.items()} == host.inventory())
    return files


def put(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)


def fake_identity(profile):
    return dict(os=profile["os"], machine="x86_64", python=profile["python"], sqlite=profile["sqlite"],
                uid=65534, gid=65534)


class SyntheticGuest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.files = product()
        cls.overlay = builder.bundle(IMAGE)
        _, cls.w14, cls.base = host.stock()
        cls.profiles = host.profiles(host.load_evidence(), cls.base)

    def setUp(self):
        temp = TemporaryDirectory(prefix="hex-guest-emit-")
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        for target, data in dict(self.files, **self.overlay).items():
            put(self.root / target, data)
        self.boot = self.root / "proc/sys/kernel/random/boot_id"
        self.cmdline = self.root / "proc/cmdline"
        self.fw = self.root / guest.RAW
        put(self.boot, (BOOT + "\n").encode())
        put(self.cmdline, CMD)
        proc = self.root / "proc" / str(os.getpid())
        self.status = proc / "status"
        self.mode = proc / "attr/apparmor/current"
        self.enforce = self.root / "sys/fs/selinux/enforce"
        put(self.status, b"".join((field+b":\t"+b"0"*16+b"\n")
                                 for field in (b"CapInh", b"CapPrm", b"CapEff", b"CapAmb")))
        put(self.mode, b"hexgenie-guest-proof (enforce)\n")
        put(self.enforce, b"1")
        put(self.root / "sys/module/apparmor/parameters/enabled", b"Y\n")
        (self.root / "sys/class/net/lo").mkdir(parents=True)
        (self.root / guest.RUNTIME).mkdir(parents=True)
        self.profile = self.profiles["fedora44"]
        # No privileged operations. Tests substitute only kernel/ownership evidence.
        context = patch.object(guest, "identity", side_effect=lambda _: fake_identity(self.profile))
        context.start()
        self.addCleanup(context.stop)
        permissions = patch.object(guest, "protection", return_value=None)
        permissions.start()
        self.addCleanup(permissions.stop)
        marker = patch.object(guest, "claim", side_effect=lambda root, value:
                              guest.create_marker(root / guest.RUNTIME, value))
        marker.start()
        self.addCleanup(marker.stop)
        control = patch.object(guest.subprocess, "run", side_effect=child)
        control.start()
        self.addCleanup(control.stop)

    def issue(self, pid):
        return host.issue(pid, NOW, rng=lambda n: bytes.fromhex(TOKEN))

    def test_full_fedora_kernel_record_and_replay(self):
        issued = self.issue("fedora44")
        console = guest.collect(self.root)
        record = host.verify(issued, EXPECTED, console, NOW)
        self.assertEqual(record["inventory"], host.inventory())
        self.assertEqual(len(record["inventory"]), 89)
        self.assertEqual(record["result"]["observed"], self.w14.EXPECTED)
        self.assertEqual(record["result"]["files"], self.w14.FILES)
        self.assertEqual(record["archive"], self.w14.ARCHIVE)
        self.assertEqual(record["boot_id"], BOOT)
        self.assertEqual(record["image_id"], IMAGE)
        self.assertEqual(console, host.PREFIX + base64.b64encode(host.wire(record)) + b"\n")
        self.assertLess(len(console), host.LINE_LIMIT)
        self.assertEqual(len(console.splitlines()), 1)
        with self.assertRaises(FileExistsError):
            guest.collect(self.root)
        for seen in ({BOOT}, {TOKEN}):
            with self.assertRaises(ValueError):
                host.verify(issued, EXPECTED, console, NOW, seen)
        with self.assertRaises(ValueError):
            host.verify(issued, dict(EXPECTED, image_id="wrong-image"), console, NOW)
        print("Fedora simulated root, real SQL and host verification", len(console), "bytes")

    def test_full_debian_firmware_record(self):
        self.profile = self.profiles["debian13"]
        self.cmdline.write_bytes(b"console=ttyS0\n")
        put(self.fw, TOKEN.encode() + b"\x00")
        console = guest.collect(self.root)
        record = host.verify(self.issue("debian13"), EXPECTED, console, NOW)
        self.assertEqual(record["os"], "debian:13")
        self.assertEqual(record["result"]["observed"], self.w14.EXPECTED)
        with self.assertRaises(ValueError):
            host.verify(self.issue("fedora44"), EXPECTED, console, NOW)
        print("Debian simulated root, real SQL and host verification", len(console), "bytes")

    def test_challenge_channels(self):
        self.assertEqual(guest.challenge(self.root), TOKEN)
        for value in (b"", b"foo\n", CMD.rstrip() + b" " + CMD, CMD.replace(b"=", b"-"),
                      CMD.replace(b"0123", b"012A"), CMD.replace(TOKEN.encode(), b"ab"*16),
                      CMD.rstrip() + b"extra", CMD + b"second line", b"x"*8193):
            self.cmdline.write_bytes(value)
            with self.assertRaises(ValueError):
                guest.challenge(self.root)
        self.cmdline.write_bytes(CMD)
        put(self.fw, TOKEN.encode())
        self.assertEqual(guest.challenge(self.root), TOKEN)
        for value in (b"", bytes(32), b"1"*32, TOKEN.encode()+b"\x00\x00",
                      b"0"*31+b"1", b"*"*32, TOKEN.encode()+b"\n"):
            self.fw.write_bytes(value)
            with self.assertRaises(ValueError):
                guest.challenge(self.root)

    def test_reject_payload_changes(self):
        for name in (guest.MANIFEST, "usr/lib/systemd/user/hexgenie-hive.service",
                     "usr/share/applications/hexgenie-pantheon.desktop", guest.APP+"/src/hive/roles.py"):
            if name not in self.files:
                name = guest.APP + "/src/hive/__init__.py"
            path = self.root / name
            prior = path.read_bytes()
            path.write_bytes(prior+b" ")
            with self.assertRaises(ValueError):
                guest.inventory(self.root)
            path.unlink()
            with self.assertRaises(OSError):
                guest.inventory(self.root)
            path.write_bytes(prior)
        for name in (guest.APP+"/hidden.py", "usr/lib/systemd/user/hexgenie-unreviewed.service",
                     "usr/share/applications/hexgenie-alternate.desktop"):
            path = self.root / name
            put(path, b"unlisted")
            with self.assertRaises(ValueError):
                guest.inventory(self.root)
            path.unlink()
        (self.root / guest.APP / "empty-extra").mkdir()
        with self.assertRaises(ValueError):
            guest.inventory(self.root)

    def test_hard_link_rejected(self):
        source = self.root / guest.MANIFEST
        os.link(source, self.root / "second-name")
        with self.assertRaises(ValueError):
            guest.inventory(self.root)

    def test_fails_before_sql_on_bad_inputs(self):
        with patch.object(guest, "sql") as dispatched:
            for rel in ("STOP", "ledger/overseer/STOP", guest.RIG + "/STOP", guest.RUNTIME + "/STOP"):
                stop = self.root / rel
                put(stop, b"")
                with self.assertRaises(ValueError):
                    guest.collect(self.root)
                stop.unlink()
            for value in (b"", BOOT.replace("-4", "-1", 1).encode(), BOOT.upper().encode()):
                self.boot.write_bytes(value)
                with self.assertRaises(ValueError):
                    guest.collect(self.root)
            self.boot.write_bytes(BOOT.encode())
            iface = self.root / "sys/class/net/eth0"
            iface.mkdir()
            with self.assertRaises(ValueError):
                guest.collect(self.root)
            iface.rmdir()
            script = self.root / guest.RIG / "fixture/comparison_fixture.py"
            script.write_bytes(b"print('unapproved')")
            with self.assertRaises(ValueError):
                guest.collect(self.root)
            dispatched.assert_not_called()

    def test_kernel_enforcement_and_capabilities(self):
        for profile in ("fedora44", "debian13"):
            guest.kernel_controls(self.root, profile)
        for file, value, pid in ((self.enforce, b"0", "fedora44"),
                                 (self.mode, b"unconfined\n", "debian13"),
                                 (self.mode, b"profile (complain)\n", "debian13"),
                                 (self.status, b"", "fedora44"),
                                 (self.status, self.status.read_bytes().replace(b"0\n", b"1\n"), "debian13")):
            previous = file.read_bytes()
            file.write_bytes(value)
            with self.assertRaises(ValueError):
                guest.kernel_controls(self.root, pid)
            file.write_bytes(previous)

    def test_wrong_runtime_denied(self):
        for change in (dict(os="fedora:43"), dict(machine="aarch64"), dict(uid=0), dict(gid=0),
                       dict(python="3.11.9"), dict(sqlite="3.45.1")):
            with patch.object(guest, "identity", return_value=dict(fake_identity(self.profile), **change)):
                with self.assertRaises((ValueError, KeyError)):
                    guest.collect(self.root)
        for value in (b"", b"invalid name", b"other\r\n", b"A"*129):
            put(self.root / guest.RIG / "image-id", value)
            with self.assertRaises(ValueError):
                guest.collect(self.root)

    def test_reject_mutation_during_child(self):
        real = guest.sql

        def changed(*args):
            result = real(*args)
            self.boot.write_bytes(b"40da929e-0cba-4f31-be32-5bd4d97f87d9")
            return result
        with patch.object(guest, "sql", side_effect=changed):
            with self.assertRaises(ValueError):
                guest.collect(self.root)

    def test_sql_oracle_and_packet_integrity(self):
        record = dict(files=guest.FILES, trial=TOKEN, observed=self.w14.EXPECTED)
        raw = guest.wire(record)
        self.assertEqual(guest.result(raw, TOKEN), record)
        for item in (dict(record, trial="ab"*16), dict(record, files={}), dict(record, passed=True),
                     dict(record, observed=self.w14.EXPECTED[::-1]), dict(record, observed=[])):
            with self.assertRaises(ValueError):
                guest.result(guest.wire(item), TOKEN)
        for bad in (b"", raw + b"\n", b"["*2049, b'{"trial":"bad",' + raw[1:]):
            with self.assertRaises(ValueError):
                guest.result(bad, TOKEN)


class Dispatch(unittest.TestCase):
    def test_protection_and_unprivileged_execution(self):
        guest.protection(SimpleNamespace(st_uid=0, st_mode=0o444), True)
        for user, mode, strict in ((65534, 0o444, True), (0, 0o644, True), (0, 0o775, False)):
            with self.assertRaises(ValueError):
                guest.protection(SimpleNamespace(st_uid=user, st_mode=mode), strict)
        with self.assertRaises(ValueError):
            guest.identity(Path("synthetic"))
        for args in ([], ["fake-path"], ["--challenge", TOKEN]):
            run = REAL_RUN([sys.executable, "-IB", "-S", str(HERE / "guest_emit.py"), *args],
                           input=b"", capture_output=True, timeout=15)
            self.assertNotEqual(run.returncode, 0)
            self.assertFalse(run.stdout)
            self.assertEqual(run.stderr.strip(), b"guest evidence unavailable")

    def test_builder_needs_an_image_id_and_pinned_source(self):
        for bad in (None, 42, "image id", "a"*129, "image\n", "../image"):
            with self.assertRaises(ValueError):
                builder.bundle(bad)
        with patch.object(builder, "PIN", "0"*64):
            with self.assertRaises(ValueError):
                builder.bundle(IMAGE)


if __name__ == "__main__":
    unittest.main(verbosity=2)
