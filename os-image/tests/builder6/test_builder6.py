"""Builder6 tests. No VM, chroot, mount, install or package execution."""
import ast
import base64
import io
import json
import os
from pathlib import Path
import sys
import tarfile
import tempfile
import textwrap
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import run
import evidence
import guest
import host_library

HIVE = Path("D:/hive-work" if os.name == "nt" else "/mnt/d/hive-work")
A1 = HIVE / "hx-resume-20261213/integration/ledger/overseer/packets/W14-DUAL/a1"
BUILDER = A1 / "builder5"
MIRROR = HIVE / "genesis-checks-1217/mirror/full-a/mirror.tar"
LIBRARY = HIVE / "genesis-checks-1217/builder6-inputs" / host_library.DEB
TOKEN = "d" * 32
BOOT = "ff706891-7109-489e-a3a4-01c98df7423b"
LOG = (f"I: Valid Release signature (key id {guest.B6_SIGNERS[1]})\n"
       "I: Validating Packages \nI: Resolving dependencies of required packages...\n"
       "I: Resolving dependencies of base packages...\nI: Deleting target directory\n").encode()


def serial(rows):
    return b"".join(k.encode() + b":" + base64.b64encode(evidence.canonical(v)) + b"\r\n"
                    for k, v in rows.items())


def qmp_records(scratch):
    files = [scratch / "overlay.qcow2", scratch / "cidata.raw", run.PACKAGES, run.MIRROR]
    drives = [dict(inserted=dict(file=str(p), ro=i != 0, drv="raw" if i else "qcow2"))
              for i, p in enumerate(files)]
    return [dict(id=op, **{"return": result}) for op, result in
            (("qmp_capabilities", {}), ("query-kvm", dict(enabled=True, present=True)),
             ("query-status", dict(running=True)), ("query-block", drives))] + [
                 dict(event="SHUTDOWN", data=dict(guest=True, reason="guest-shutdown"))]


def qmp_bytes(records):
    return b"\n".join(evidence.canonical(row) for row in records)


class Controls(unittest.TestCase):
    def test_exact_command(self):
        self.assertEqual(guest.B6_COMMAND, (
            "/usr/sbin/debootstrap", "--print-debs", "--force-check-sig",
            "--keyring=/usr/share/keyrings/debian-archive-keyring.pgp", "--arch=amd64",
            "--variant=minbase", "--components=main", "trixie", "/lab/builder6-target",
            "file:///mirror/debian"))
        self.assertFalse(any("proxy" in k.lower() for k in guest.B6_ENV))
        args = run.argv(Path("/fixture"))
        disks = [args[i + 1] for i, a in enumerate(args) if a == "-drive"]
        self.assertEqual(len(disks), 4)
        self.assertIn("overlay.qcow2", disks[0])
        self.assertTrue(all(d.endswith(",format=raw,if=virtio,readonly=on") for d in disks[1:]))
        self.assertIn("packages.raw", disks[2])
        self.assertIn("mirror.tar", disks[3])
        self.assertEqual(args[args.index("-nic") + 1], "none")
        self.assertTrue(set(args).isdisjoint({"-fsdev", "-virtfs", "-netdev", "-incoming", "-device"}))
        self.assertIn("pc,accel=kvm,usb=off", args)
        self.assertIn("on,obsolete=deny,elevateprivileges=deny,spawn=deny,resourcecontrol=deny", args)

    def test_qmp(self):
        path = Path("/fixture")
        self.assertTrue(run.qmp(qmp_bytes(qmp_records(path)), path)["kvm"])
        for mutation in ("extra", "writable", "emulated", "quit", "numeric", "path"):
            msgs = qmp_records(path)
            drives = msgs[3]["return"]
            if mutation == "extra":
                drives.append(drives[0])
            elif mutation == "writable":
                drives[-1]["inserted"]["ro"] = False
            elif mutation == "emulated":
                msgs[1]["return"]["enabled"] = False
            elif mutation == "quit":
                msgs[-1]["data"]["reason"] = "host-qmp-quit"
            elif mutation == "numeric":
                msgs[1]["return"]["enabled"] = 1
            else:
                drives[-1]["inserted"]["file"] = "other"
            with self.assertRaises(ValueError, msg=mutation):
                run.qmp(qmp_bytes(msgs), path)

    def test_archive_member(self):
        item = tarfile.TarInfo("mirror/debian/dists/trixie/InRelease")
        item.size, item.mode = 100, 0o444
        guest.b6_member(item, "")
        with self.assertRaises(ValueError):
            guest.b6_member(item, item.name)
        for key, value in (("type", tarfile.SYMTYPE), ("type", tarfile.LNKTYPE), ("mode", 0o644),
                           ("uid", 1), ("size", 110000001), ("linkname", "escape"),
                           ("name", "mirror/debian/pool/../../etc/shadow"), ("name", "/absolute"),
                           ("name", "mirror/debian/dists//bad"), ("name", "mirror/debian/dists/a/b\\x")):
            with mock.patch.object(item, key, value), self.assertRaises(ValueError):
                guest.b6_member(item, "")

    def test_bad_media_never_extracts(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d).resolve()
            with self.assertRaisesRegex(ValueError, "mirror pin"):
                guest.b6_stage(io.BytesIO(b"wrong"), path)
            self.assertEqual(list(path.iterdir()), [])
        with self.assertRaisesRegex(ValueError, "libbpf archive"):
            host_library.library_member(b"changed")

    def test_review_mismatch_never_starts(self):
        with mock.patch.object(run, "preflight") as pre, mock.patch.object(run.subprocess, "Popen") as p:
            with self.assertRaisesRegex(ValueError, "review mismatch"):
                run.run_reviewed("0" * 64)
            pre.assert_not_called()
            p.assert_not_called()

    def test_cleanup_preserves_unknown_files_and_hardlinks(self):
        with tempfile.TemporaryDirectory() as d:
            trial = Path(d).resolve()
            work = trial / "tmp"
            work.mkdir()
            old = trial / "existing"
            old.write_bytes(b"keep")
            os.link(old, work / "console")
            with self.assertRaises(ValueError):
                run.clean(work, trial)
            self.assertEqual(old.read_bytes(), b"keep")
            (work / "console").unlink()
            (work / "surprise").touch()
            with self.assertRaises(OSError):
                run.clean(work, trial)
            self.assertTrue((work / "surprise").exists())
            (work / "surprise").unlink()
            (work / "overlay.qcow2").touch()
            run.clean(work, trial)
            self.assertFalse(work.exists())

    def test_abort_cleans_only_trial(self):
        with tempfile.TemporaryDirectory() as d:
            checks = Path(d).resolve()
            trial = checks / ("builder6-" + TOKEN)
            with mock.patch.object(run, "CHECKS", checks), mock.patch.object(run, "guard"), \
                 mock.patch.object(run, "prepare", side_effect=InterruptedError), \
                 mock.patch.object(run, "monitor") as monitor, mock.patch("builtins.print"):
                with self.assertRaises(InterruptedError):
                    run.execute(dict(challenge=TOKEN), {}, {}, [], "")
                monitor.assert_not_called()
            self.assertFalse((trial / "tmp").exists())
            record = json.loads((trial / "evidence.json").read_bytes())
            self.assertEqual(record["status"], "failed")
            self.assertTrue(record["cleaned"])

    def test_stop_and_expiry(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d).resolve()
            replacements = dict.fromkeys(("FROZEN", "DUAL", "GUEST", "BUILDER", "HERE", "SOURCE", "CHECKS"), root)
            replacements.update(MIRROR=root / "mirror/full-a/mirror.tar", LIBRARY_DEB=root / "inputs/lib.deb")
            with mock.patch.multiple(run, **replacements), mock.patch.object(run, "now") as clock:
                clock.return_value = run.EXPIRES - run.datetime.timedelta(seconds=1)
                run.guard()
                (root / "STOP").touch()
                with self.assertRaisesRegex(ValueError, "STOP"):
                    run.guard()
                (root / "STOP").unlink()
                clock.return_value = run.EXPIRES
                with self.assertRaisesRegex(ValueError, "expired"):
                    run.guard()


@unittest.skipUnless(BUILDER.is_dir() and MIRROR.is_file(), "external pinned W14 inputs absent")
class RealInputs(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.names = evidence.roster(MIRROR)

    def records(self):
        rows = evidence.baseline(BUILDER, TOKEN, BOOT)
        output = ("\n".join(self.names) + "\n").encode()
        row = guest.b6_result(0, output, LOG)
        row.update(challenge=TOKEN, boot_id=BOOT, uid=65534, gid=65534, source=guest.B6_MEDIA,
                   inventory=guest.B6_INVENTORY, read_only=True, network=["lo"], target_removed=True)
        self.assertLess(len(base64.b64encode(json.dumps(row, sort_keys=True).encode())), 2990)
        rows["HX_B6"] = row
        return rows

    def test_minbase(self):
        self.assertEqual(len(self.names), 78)
        self.assertTrue({"apt", "base-files", "dpkg", "debian-archive-keyring"} <= set(self.names))
        self.assertNotIn("live-build", self.names)
        self.assertEqual(evidence.sha(("\n".join(self.names) + "\n").encode()), guest.B6_NAMES)

    def test_checked_seed(self):
        seed = evidence.make_seed(BUILDER, TOKEN)
        body = seed["user-data"]
        self.assertEqual(body.count(TOKEN), 4)
        self.assertEqual(seed["meta-data"].count(TOKEN), 1)
        self.assertNotIn(evidence.OLD, body)
        self.assertTrue(body.endswith("power_state:\n  mode: poweroff\n  delay: now\n"))
        code = textwrap.dedent(body.split("<<'HX_UNPACK'\n")[1].split("\n    HX_UNPACK\n")[0])
        tree = ast.parse(code)
        config = next(node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == "configure")
        self.assertIsInstance(config.body[-2], ast.Assert)
        self.assertEqual(config.body[-1].value.func.id, "b6_closure")
        self.assertEqual([n.value.func.id for n in tree.body[-3:]], ["b6_checkpoint", "b6_layout", "guest"])
        for invalid in (evidence.OLD, "0" * 32, TOKEN + "\n", "unsafe"):
            with self.assertRaises(ValueError):
                evidence.make_seed(BUILDER, invalid)

    def test_pinned_debootstrap_without_execution(self):
        media = A1 / "deb1/packages.raw"
        evidence.pin(media, run.RAW_HASH, 62238720)
        with tarfile.open(media, "r:") as ar:
            raw = ar.extractfile("debootstrap.deb").read()
        self.assertEqual(evidence.sha(raw), "8c02cb8ad712eb67afb0d23fab175c562804cc97eda70b70cb0f3bc2a21732d7")
        deb = io.BytesIO(raw[8:])
        while header := deb.read(60):
            size = int(header[48:58])
            payload = deb.read(size)
            if header.startswith(b"data.tar."):
                break
            deb.read(size % 2)
        with tarfile.open(fileobj=io.BytesIO(payload)) as archive:
            for key, digest in guest.B6_PINS.items():
                if "keyrings" not in key:
                    self.assertEqual(evidence.sha(archive.extractfile("./" + key).read()), digest)
            self.assertEqual(archive.getmember("./usr/share/debootstrap/scripts/trixie").linkname, "sid")
            script = archive.extractfile("./usr/sbin/debootstrap").read()
        self.assertIn(b'WHAT_TO_DO="finddebs printdebs kill_target"', script)
        self.assertIn(b"if am_doing_phase first_stage second_stage; then", script)
        self.assertIn(b"--force-check-sig|--force-check-gpg)", script)

    def test_complete_serial_and_all_replay_controls(self):
        rows = self.records()
        result = evidence.verify_stream(serial(rows), BUILDER, TOKEN, self.names)
        self.assertEqual(len(result["rejected"]), 11)
        self.assertEqual(result["rows"], rows)

    def test_cross_boot_tamper_and_wrong_roster(self):
        for marker, field, value in (("HX_B6", "boot_id", evidence.OLD_BOOT), ("HX_DEB", "uid", 0),
                                     ("HX_B6", "packages", self.names[:-1]), ("HX_LB", "passed", 1),
                                     ("HX_ENV", "network", ["lo", "eth0"]), ("HX_B6", "read_only", 1),
                                     ("HX_B6", "source", "0" * 64), ("HX_B6", "signer", "1" * 40),
                                     ("HIVE_W14_V1", "archive", "1" * 64)):
            rows = self.records()
            rows[marker][field] = value
            with self.assertRaises(ValueError, msg=field):
                evidence.check(serial(rows), BUILDER, TOKEN, self.names)
        with self.assertRaises(ValueError):
            evidence.parse(b'{"uid":0,"uid":65534}')

    def test_bad_resolution(self):
        raw = " ".join(self.names).encode()
        for code, output, log in ((1, raw, LOG), (0, raw + b" apt", LOG), (0, raw[:-5], LOG),
                                   (0, raw, LOG + b"W: unsigned\n"), (0, raw, b""),
                                   (0, raw, LOG.replace(b"Validating", b"Skipping")),
                                   (0, raw, LOG.replace(guest.B6_SIGNERS[1].encode(), b"0" * 40))):
            with self.assertRaises(ValueError):
                guest.b6_result(code, output, log)

    @unittest.skipUnless(sys.platform == "linux" and LIBRARY.is_file(), "dedicated WSL archive absent")
    def test_authenticated_host_update(self):
        evidence.pin(run.GPGV, run.PINS[run.GPGV])
        proof = host_library.verify(LIBRARY, run.GPGV, run.SAFE_ENV)
        self.assertEqual(proof["current"], host_library.NEW)
        self.assertEqual(proof["signer"], host_library.SIGNER)


if __name__ == "__main__":
    unittest.main()
