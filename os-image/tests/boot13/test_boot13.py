"""Offline host tests. No guest entry point, system manager or privileged operation is run."""
import ast
import base64
import builtins
import configparser
from copy import deepcopy
from datetime import datetime, timedelta, timezone
import io
import json
import os
from pathlib import Path
import re
import shlex
import subprocess
import sys
import tarfile
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import frames as f
import bundle
import accept
import verify

TOKEN = bytes(range(16)).hex()
BOOT = "12345678-9abc-4321-8abc-def012345678"
NOW = datetime(2026, 12, 17, 0, 0, tzinfo=timezone.utc)
MEDIA = {"image_id": f.IMAGE, "media_sha256": "8" * 64}
CMD = b"quiet console=ttyS0 rdinit=/lib/systemd/systemd systemd.unit=hexgenie-check.service hexgenie.challenge="


def trial():
    results = []
    for index, recipe in enumerate(("compare", "checklist"), 1):
        job = "wo-" + str(index) * 16
        docs, artifact = verify.checker.expected(recipe, job)
        members = {k: f.sha(v) for k, v in docs.items()}
        members["receipt.json"] = "c" * 64
        seal = f.sha(f.wire(dict(folder="files-" + job[3:], artifact=artifact, digest="c" * 64)) + b"\n")
        budget = dict(ram_bytes=3 << 30, disk_bytes=1 << 30, cpu_busy=1, cpu_total=2)
        results.append(dict(recipe=recipe, job=job, intent=str(index) * 64, artifact=artifact, seal=seal,
                            members=members, verdicts=["a" * 64, "b" * 64], dbos_attempts=2, dbos_steps=4,
                            hive_acceptances=1, reopened=True, publication_unchanged=True, budgets=[budget, budget]))
    return dict(schema="hexgenie-linux-notes13-v1", status="PASS", payload=verify.checker.c.PAYLOAD,
                inventory=verify.checker.c.INVENTORY, code=f.NOTES_CODE,
                application=verify.checker.lock()["application"], hive_yaml="6.0.3", dbos_yaml="6.0.4",
                dbos="3.7.0", accounting="fixture", model_calls=0, paid_usd=0, results=results)


class Host(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        p = verify.probe
        cls.issued = p.issue("debian13", NOW, rng=lambda n: bytes(range(n)))
        _, fixture, base = p.stock()
        profile = p.profiles(p.load_evidence(), base)["debian13"]
        cls.record = p.want(profile, cls.issued, MEDIA, BOOT, p.inventory(), fixture, base)
        cls.line = f.encode(f.PRODUCT, cls.record)
        cls.raw = f.wire(trial()) + b"\n"
        cls.notes = f.binding(TOKEN, BOOT, verify.OVERLAY, cls.line, cls.raw)
        cls.second = f.encode(f.NOTES, cls.notes)
        cls.console = b"kernel\n" + cls.line + b"\n" + cls.second + b"poweroff\n"
        cls.refused = f.REFUSED + b"product\n" + f.encode(f.NOTES, f.binding(TOKEN, BOOT, verify.OVERLAY,
                                                                                 None, cls.raw))

    def test_combined(self):
        doc = verify.verify(self.issued, MEDIA, self.console.replace(b"\n", b"\r\n"), NOW)
        self.assertEqual(doc["product"], self.record)
        self.assertEqual(doc["notes"], trial())
        self.assertEqual(doc["boot"]["product_line_sha256"], f.sha(self.line))
        self.assertEqual(doc["boot"]["notes_sha256"], f.sha(self.raw))
        self.assertEqual(doc["boot"]["boot_id"], BOOT)
        self.assertEqual(doc["boot"]["challenge"], TOKEN)

    def test_explicit_refusal_is_diagnostic_only(self):
        result = verify.verify_notes_only(self.issued, MEDIA, self.refused, NOW)
        self.assertIsNone(result["product"])
        self.assertIsNone(result["boot"]["product_line_sha256"])
        self.assertEqual(result["notes"], trial())
        with self.assertRaises(ValueError):
            verify.verify(self.issued, MEDIA, self.refused, NOW)
        for wrong in (self.console, self.line + self.refused, self.refused.split(b"\n", 1)[1],
                      self.refused + f.REFUSED + b"notes\n"):
            with self.assertRaises(ValueError):
                verify.verify_notes_only(self.issued, MEDIA, wrong, NOW)

    def test_issuance_and_replay(self):
        for call, data in ((verify.verify, self.console), (verify.verify_notes_only, self.refused)):
            for bad_time in (NOW - timedelta(seconds=1), NOW + timedelta(seconds=901)):
                with self.assertRaises(ValueError):
                    call(self.issued, MEDIA, data, bad_time)
            for used in ({TOKEN}, {BOOT}):
                with self.assertRaises(ValueError):
                    call(self.issued, MEDIA, data, NOW, used)
            issued = deepcopy(self.issued)
            issued["delivery"]["kernel_arg"] += "x"
            with self.assertRaises(ValueError):
                call(issued, MEDIA, data, NOW)
            for wrong in (dict(MEDIA, media_sha256=f.RUNTIME), dict(MEDIA, image_id="foreign"),
                          dict(MEDIA, media_sha256=verify.MEDIA)):
                with self.assertRaises(ValueError):
                    call(self.issued, wrong, data, NOW)

    def test_cross_binding(self):
        for key, value in (("challenge", "cdef" * 8), ("boot_id", "12345678-9abc-4e11-8abc-def012345678"),
                           ("overlay_sha256", "3" * 64), ("runtime_media_sha256", "a" * 64),
                           ("notes_media_sha256", "2" * 64), ("notes_sha256", "1" * 64),
                           ("product_line_sha256", None), ("package_count", 110), ("image_id", "wrong"),
                           ("pid1", "other"), ("network", ["eth0"]), ("package_plan_sha256", "b" * 64),
                           ("kernel", "future"), ("paths_sha256", "d" * 64), ("extra", "data")):
            bad = f.encode(f.NOTES, {**self.notes, key: value})
            with self.subTest(key=key), self.assertRaises(ValueError):
                verify.verify_notes(self.line + bad, self.record, MEDIA)
        with self.assertRaises(ValueError):
            verify.verify_notes(self.console, dict(self.record, uid=0), MEDIA)

    def test_application_checker_recomputes_documents(self):
        for key, value in (("dbos_steps", 3), ("publication_unchanged", 1), ("reopened", False),
                           ("artifact", "2" * 64)):
            packet = trial()
            packet["results"][0][key] = value
            second = f.encode(f.NOTES, f.binding(TOKEN, BOOT, verify.OVERLAY, self.line, f.wire(packet) + b"\n"))
            with self.assertRaises(ValueError):
                verify.verify_notes(self.line + second, self.record, MEDIA)

    def test_serial_spoofs(self):
        alien = f.NOTES + base64.b64encode(json.dumps(self.notes).encode()) + b"\n"
        for data in (self.console + self.second, self.line + self.console, self.second + self.line, self.second,
                     self.line, self.line + b"text " + self.second, self.line + self.second[:-1],
                     self.line + alien, self.line + f.NOTES + b"AAAA======\n",
                     self.console + f.REFUSED + b"product\n", self.console + f.STAMP + b"fake",
                     self.console + b"HIVE_W14_BAD", self.console + b"HIVE_NOTES99_OTHER",
                     self.line + f.NOTES + b"A" * 8193 + b"\n", self.console + bytes(f.MAX_CONSOLE)):
            with self.assertRaises(ValueError):
                verify.verify_notes(data, self.record, MEDIA)

    def test_stage_line_is_never_a_pass(self):
        """Direct host API callers reject a guest stop marker, as boot13host/ticket.py does."""
        for marker in (f.STAGE + b"identity:network\n", f.STAGE.lower() + b"exec:stdout\r\n",
                       b"x" + f.STAGE + b"import:other\n"):
            with self.subTest(marker=marker):
                with self.assertRaisesRegex(ValueError, "serial"):
                    verify.verify(self.issued, MEDIA, self.console + marker, NOW)
                with self.assertRaisesRegex(ValueError, "serial"):
                    verify.verify_notes(marker + self.console, self.record, MEDIA)
                with self.assertRaisesRegex(ValueError, "serial"):
                    verify.verify_notes_only(self.issued, MEDIA, self.refused + marker, NOW)

    def test_service_exit_stamp(self):
        suffix = f.STAMP + TOKEN.encode() + b"\n"
        self.assertEqual(accept.staged(self.line + suffix, TOKEN, BOOT), self.line)
        for raw in (self.line, suffix, self.line + suffix + suffix, self.line + self.line + suffix,
                    self.line + suffix + b"X", self.line + f.STAMP + b"d" * 32 + b"\n"):
            with self.assertRaises(ValueError):
                accept.staged(raw, TOKEN, BOOT)


class GuestContract(unittest.TestCase):
    def test_challenge(self):
        raw = CMD + TOKEN.encode()
        self.assertEqual(accept.cmdline(raw + b"\n"), TOKEN)
        self.assertEqual(accept.cmdline(raw.replace(b"ttyS0 ", b"ttyS0,115200n8 ")), TOKEN)
        for bad in (CMD, CMD + b"f" * 32, CMD + TOKEN.upper().encode(), raw + b" init=/bin/sh",
                    raw + b" ip=dhcp", raw + b" console=tty1", raw + b" hexgenie.challenge=" + TOKEN.encode(),
                    raw.replace(b"rdinit", b"init"), raw.replace(b"hexgenie-check", b"multi-user"),
                    raw.replace(b"challenge=", b'challenge="') + b'"', raw + b"\0", raw + b" " * 8192):
            with self.assertRaises(ValueError):
                accept.cmdline(bad)

    def test_supervisor_capabilities(self):
        ok = b"CapInh:\t0000000000000000\nCapEff:\t00000000000000e0\nCapAmb:\t0000000000000000\n"
        ok += b"CapPrm:\t00000000000000e0\nCapBnd:\t00000000000000e0\nNoNewPrivs:\t1\n"
        accept.process_status(ok)
        for bad in (ok + ok, ok.replace(b"e0", b"e1"), ok.replace(b":\t1", b":\t0"), b""):
            with self.assertRaises(ValueError):
                accept.process_status(bad)

    def test_capability_failures_name_their_set(self):
        """boot13 attempt 2 stopped at identity:capabilities. Each set and direction now has its own code."""
        ok = (b"CapInh:\t0000000000000000\nCapPrm:\t00000000000000e0\nCapEff:\t00000000000000e0\n"
              b"CapBnd:\t00000000000000e0\nCapAmb:\t0000000000000000\nNoNewPrivs:\t1\n")
        # The first case is the real systemd 255 result for the old unit (User=root plus seccomp options),
        # reproduced with systemd-run in WSL: CAP_SETUID gone from permitted and effective.
        prm, eff = b"CapPrm:\t00000000000000e0", b"CapEff:\t00000000000000e0"
        cases = ((((prm, b"CapPrm:\t0000000000000060"), (eff, b"CapEff:\t0000000000000060")), "cap-prm-missing"),
                 (((eff, b"CapEff:\t0000000000000060"),), "cap-eff-missing"),
                 (((eff, b"CapEff:\t00000000002000e0"),), "cap-eff-extra"),
                 (((b"CapBnd:\t00000000000000e0", b"CapBnd:\t000001ffffffffff"),), "cap-bnd-extra"),
                 (((b"CapBnd:\t00000000000000e0", b"CapBnd:\t0000000000000060"),), "cap-bnd-missing"),
                 (((prm, b"CapPrm:\t00000000000000e1"),), "cap-prm-extra"),
                 (((b"CapAmb:\t0000000000000000", b"CapAmb:\t0000000000000080"),), "cap-ambient"),
                 (((b"CapInh:\t0000000000000000", b"CapInh:\t0000000000000020"),), "cap-inheritable"),
                 (((b"CapInh:\t0000000000000000\n", b""),), "cap-format"),
                 (((b"CapBnd:\t00000000000000e0", b"CapBnd:\t00000000000000E0"),), "cap-format"),
                 (((b"NoNewPrivs:\t1", b"NoNewPrivs:\t0"),), "no-new-privs"))
        for edits, code in cases:
            with self.subTest(code=code):
                raw = ok
                for old, new in edits:
                    self.assertIn(old, raw)
                    raw = raw.replace(old, new)
                with self.assertRaisesRegex(ValueError, "^" + code + "$"):
                    accept.process_status(raw)
                self.assertIn(code, f.CODES)
                self.assertEqual(f.stage("identity", ValueError(code)), b"\nHX_BOOT13_STAGE:identity:" + code.encode() + b"\n")
        self.assertFalse({"capabilities", "privileges"} & f.CODES)

    @unittest.skipUnless(os.path.exists("/proc/self/status"), "needs a Linux procfs")
    def test_capability_fields_parse_real_procfs(self):
        raw = Path("/proc/self/status").read_bytes()
        for key in (b"CapInh", b"CapPrm", b"CapEff", b"CapBnd", b"CapAmb"):
            self.assertGreaterEqual(accept.capability(raw, key), 0)

    def test_check_unit_keeps_setuid_under_seccomp(self):
        """systemd 255+ drops CAP_SETUID from permitted after seccomp when User= is set, CAP_SETUID is not
        ambient and CAP_SYS_ADMIN is not kept. Reproduced in WSL (systemd 255); the guest runs 257.13,
        whose executor carries the same "Failed to drop CAP_SETUID" path. The Notes child needs setuid."""
        config = configparser.ConfigParser(strict=False, interpolation=None)
        config.read_string((HERE / "hexgenie-check.service").read_text())
        service = config["Service"]
        seccomp = {"RestrictAddressFamilies", "RestrictSUIDSGID", "LockPersonality", "SystemCallFilter",
                   "SystemCallArchitectures", "MemoryDenyWriteExecute", "RestrictNamespaces", "RestrictRealtime",
                   "ProtectKernelModules", "ProtectKernelTunables", "ProtectClock", "ProtectHostname"}
        self.assertTrue({k.lower() for k in seccomp} & set(service))
        self.assertEqual(service["CapabilityBoundingSet"].split(), ["CAP_KILL", "CAP_SETGID", "CAP_SETUID"])
        self.assertNotIn("user", service)
        self.assertNotIn("group", service)
        self.assertNotIn("dynamicuser", service)
        self.assertNotIn("ambientcapabilities", service)
        self.assertEqual(accept.CAPS, 0xe0)

    def test_111_exact_packages(self):
        pinned = json.loads(bundle.measurement())
        packages = pinned["packages"]
        self.assertEqual(len(pinned["paths"]), 29)
        data = "\n\n".join(f"Package: {name}\nStatus: install ok installed\nArchitecture: {a}\nVersion: {v}\n"
                           "Description: a fixture\n Package: ignored" for name, (v, a) in packages.items()).encode()
        accept.packages(data, packages)
        for bad in (data.replace(b"install ok installed", b"install ok unpacked", 1),
                    data.replace(b"Version: ", b"Version: x", 1), data.replace(b"amd64", b"i386", 1),
                    data + b"\n\n" + data, data.split(b"\n\n", 1)[1], data + b"\nStatus: install ok installed"):
            with self.assertRaises(ValueError):
                accept.packages(bad, packages)

    def test_every_early_exit_names_one_fixed_stage(self):
        """boot13 powered off with no line from the supervisor. Each exit must now name its stage."""
        sent = []
        ok = dict(identity=lambda: (TOKEN, BOOT), measure=lambda: "a" * 64, claim=lambda token: None,
                  read=lambda *a, **k: (_ for _ in ()).throw(FileNotFoundError(2, "x")), deliver=sent.append)
        cases = (
            (dict(identity=lambda: f.need(False, "network")), ValueError, b"identity:network"),
            (dict(measure=lambda: (_ for _ in ()).throw(PermissionError(13, "secret /usr/lib"))),
             PermissionError, b"measure:EACCES"),
            (dict(claim=lambda token: f.need(False, "free text " + token)), ValueError, b"claim:other"),
            (dict(notes=lambda: f.need(False, "notes-exit")), 1, b"notes:notes-exit"),
            (dict(deliver=lambda line: (_ for _ in ()).throw(OSError(5, "serial"))), OSError, b"product:EIO"),
            (dict(identity=iter(((TOKEN, BOOT), (TOKEN, "changed"))).__next__, notes=lambda: b"raw\n"), 1,
             b"postflight:postflight"),
        )
        with TemporaryDirectory() as tmp:
            serial = Path(tmp) / "ttyS0"
            for changes, outcome, marker in cases:
                serial.write_bytes(b"")
                sent.clear()
                with self.subTest(marker=marker), patch.object(accept, "CONSOLE", str(serial)), \
                        patch.multiple(accept, **{**ok, **changes}), patch.dict(accept.os.environ), \
                        patch.object(accept.os, "umask"):
                    if outcome == 1:
                        self.assertEqual(accept.main(), 1)
                        self.assertEqual(sent, [f.REFUSED + b"product\n", f.REFUSED + b"notes\n"])
                    else:
                        with self.assertRaises(outcome):
                            accept.main()
                        self.assertEqual(sent, [])
                    got = serial.read_bytes()  # The Windows host opens files in text mode; Linux is exact.
                    self.assertEqual(got.replace(b"\r\n", b"\n") if os.name == "nt" else got,
                                     b"\n" + f.STAGE + marker + b"\n")
        self.assertEqual(f.stage("elsewhere", KeyError("x")), b"\n" + f.STAGE + b"other:other\n")

    def test_passing_and_notes_only_runs_write_no_stage(self):
        sent = []
        used = lambda path, *a, **k: TOKEN.encode() if path == accept.USED else b"staged"
        refuse = lambda path, *a, **k: TOKEN.encode() if path == accept.USED else (
            _ for _ in ()).throw(FileNotFoundError(2, "x"))
        common = dict(identity=lambda: (TOKEN, BOOT), measure=lambda: "a" * 64, claim=lambda token: None,
                      notes=lambda: b"raw\n", deliver=sent.append)
        with TemporaryDirectory() as tmp:
            serial = Path(tmp) / "ttyS0"
            for read, staged, code, frames in ((used, lambda *a: b"LINE\n", 0, [b"LINE\n"]),
                                               (refuse, None, 1, [f.REFUSED + b"product\n"])):
                serial.write_bytes(b"")
                sent.clear()
                extra = dict(staged=staged) if staged else {}
                with self.subTest(code=code), patch.object(accept, "CONSOLE", str(serial)), \
                        patch.multiple(accept, read=read, **common, **extra), patch.dict(accept.os.environ), \
                        patch.object(accept.os, "umask"), patch.object(accept.f, "binding", lambda *a: {"ok": 1}):
                    self.assertEqual(accept.main(), code)
                self.assertEqual(sent, frames + [f.encode(f.NOTES, {"ok": 1})])
                self.assertEqual(serial.read_bytes(), b"")

    def test_stop_marker_survives_a_refused_device_and_never_masks(self):
        """Finding 2: no CAP_DAC_OVERRIDE may refuse /dev/ttyS0 although PID 1 opened it as fd 1."""
        line = f.stage("identity", ValueError("network"))
        tty = SimpleNamespace(st_mode=0o020620)
        for fd1, want in ((tty, line), (SimpleNamespace(st_mode=0o100644), b"")):
            writes = []
            def short(fd, data):
                writes.append((fd, bytes(data[:5])))
                return min(5, len(data))
            with self.subTest(mode=oct(fd1.st_mode)), \
                    patch.object(accept.os, "open", side_effect=PermissionError(13, "denied")), \
                    patch.object(accept.os, "fstat", return_value=fd1), patch.object(accept.os, "write", short), \
                    patch.multiple(accept, identity=lambda: f.need(False, "network")):
                with self.assertRaisesRegex(ValueError, "^network$"):
                    accept.main()
            self.assertEqual({fd for fd, _ in writes} | {1}, {1})
            self.assertEqual(b"".join(chunk for _, chunk in writes), want)
        for broken in (RuntimeError("write"), OSError(5, "io")):
            with patch.object(accept.os, "write", side_effect=broken), \
                    patch.object(accept, "CONSOLE", os.devnull):
                self.assertIsNone(accept.stop("claim", ValueError("claim")))
        with patch.object(accept.f, "stage", side_effect=TypeError("errno")):
            self.assertIsNone(accept.stop("claim", OSError()))

    def test_import_failure_names_its_stage(self):
        """A missing libsqlite3 or frames.py used to die on StandardError=null with no line at all."""
        real = builtins.__import__
        def broken(name, *args, **kwargs):
            if name == "sqlite3":
                raise ImportError("libsqlite3.so.0: cannot open /secret/path")
            return real(name, *args, **kwargs)
        source = (HERE / "accept.py").read_text()
        with TemporaryDirectory() as tmp:
            serial = Path(tmp) / "ttyS0"
            serial.write_bytes(b"")
            text = source.replace('CONSOLE = "/dev/ttyS0"', "CONSOLE = " + repr(str(serial)), 1)
            self.assertNotEqual(text, source)
            with patch.object(builtins, "__import__", broken), self.assertRaises(ImportError):
                exec(compile(text, "accept.py", "exec"), {"__name__": "probe"})
            got = serial.read_bytes()
        self.assertEqual(got.replace(b"\r\n", b"\n") if os.name == "nt" else got,
                         b"\n" + f.STAGE + b"import:other\n")
        self.assertIn("import", f.PHASES)

    def test_stage_vocabulary_covers_every_guard(self):
        for name in ("accept.py", "frames.py"):
            for node in ast.walk(ast.parse((HERE / name).read_text())):
                if isinstance(node, ast.Call) and getattr(node.func, "attr", getattr(node.func, "id", "")) == "need":
                    if isinstance(node.args[1], ast.Constant) and node.args[1].value != "missing-success-stamp":
                        self.assertIn(node.args[1].value, f.CODES)
        self.assertTrue(all(len(f.stage(p, ValueError(c))) <= 64 for p in f.PHASES for c in f.CODES))

    def test_no_side_effects_without_correct_guest(self):
        with self.assertRaises((ValueError, AttributeError)):
            accept.identity()
        with patch.object(accept.os.path, "lexists", return_value=True):
            with self.assertRaisesRegex(ValueError, "STOP"):
                accept.guard()


class Overlay(unittest.TestCase):
    def test_bytes_and_staging(self):
        raw, doc = bundle.build()
        self.assertEqual(bundle.build(), (raw, doc))
        self.assertEqual(doc, json.loads(bundle.LOCK.read_bytes()))
        self.assertEqual(doc["media_sha256"], verify.MEDIA)
        self.assertEqual(doc["overlay_sha256"], verify.OVERLAY)
        bundle.check(raw, doc)
        with tarfile.open(fileobj=io.BytesIO(raw), mode="r:") as tar:
            self.assertEqual(len(tar.getmembers()), 12)
            self.assertEqual(tar.extractfile("image/" + bundle.EMITTER + "image-id").read(),
                             (f.IMAGE + "\n").encode())
        for blob in (raw[:-1], raw + b"\0", raw[:700] + bytes([raw[700] ^ 1]) + raw[701:]):
            with self.assertRaises(ValueError):
                bundle.check(blob, doc)
        forged = bytearray(raw)
        forged[578] ^= 1
        with self.assertRaises(ValueError):
            bundle.check(bytes(forged), dict(doc, media_sha256=f.sha(forged)))

    def test_systemd_role_separation(self):
        def parse(name):
            text = (HERE / ("hexgenie-" + name + ".service")).read_text()
            config = configparser.ConfigParser(strict=False, interpolation=None)
            config.read_string(text)
            self.assertEqual(text.count("ConditionKernelCommandLine="), 3)
            self.assertEqual(config["Unit"]["ConditionVirtualization"], "vm")
            self.assertEqual(config["Service"]["NoNewPrivileges"], "yes")
            self.assertEqual(config["Service"]["RestrictAddressFamilies"], "AF_UNIX")
            self.assertNotIn("[Install]", text)
            self.assertNotIn("systemctl", text)
            return config
        probe, manager = parse("emitter"), parse("check")
        self.assertEqual(probe["Unit"]["Requires"], "hexgenie-policy.service")
        self.assertEqual(probe["Unit"]["After"], "hexgenie-policy.service")
        self.assertEqual(probe["Service"]["AppArmorProfile"], "hexgenie-emitter")
        self.assertEqual(probe["Service"]["User"], "nobody")
        self.assertEqual(probe["Service"]["Group"], "nogroup")
        self.assertEqual(probe["Service"]["CapabilityBoundingSet"], "")
        self.assertEqual(probe["Service"]["StandardOutput"], "append:" + str(accept.STAGED).replace("\\", "/"))
        self.assertEqual(manager["Unit"]["Wants"], "hexgenie-emitter.service")
        self.assertEqual(manager["Unit"]["After"], "hexgenie-emitter.service")
        self.assertEqual(manager["Unit"]["SuccessAction"], "poweroff")
        self.assertEqual(manager["Unit"]["FailureAction"], "poweroff")
        self.assertEqual(manager["Service"]["TTYPath"], "/dev/ttyS0")
        self.assertEqual(manager["Service"]["ExecStart"],
                         "/usr/bin/python3 -IB -S /usr/lib/hexgenie-boot13/accept.py")
        self.assertNotIn("ExecStopPost", probe["Service"])

    def hook(self):
        config = configparser.ConfigParser(strict=False, interpolation=None)
        config.read_string((HERE / "hexgenie-check.service").read_text())
        hook = config["Service"]["ExecStopPost"]
        self.assertTrue(hook.startswith("+/usr/bin/dash -c '") and hook.endswith("'"))
        # systemd expands every lone $ and % itself; only $$ and %% reach the shell as $ and %.
        self.assertNotRegex(hook.replace("$$", "").replace("%%", ""), "[$%]")
        argv = shlex.split(hook[1:])
        self.assertEqual(argv[:2], ["/usr/bin/dash", "-c"])
        self.assertEqual(len(argv), 3)
        return argv[2].replace("$$", "$").replace("%%", "%")

    def test_exec_hook_vocabulary(self):
        script = self.hook()
        self.assertEqual(set(re.findall(r"\bc=([a-z]+);", script)), set(f.EXEC))
        self.assertIn('"$SERVICE_RESULT" != success ] && [ "$EXIT_STATUS" != 1 ]', script)
        self.assertEqual(script.count("HX_BOOT13_STAGE:exec:"), 1)
        self.assertIn("exec", f.PHASES)
        self.assertTrue(f.EXEC.isdisjoint(f.CODES - {"other"}))
        self.assertTrue(all(len(b"\n" + f.STAGE + b"exec:" + c.encode() + b"\n") <= 64 for c in f.EXEC))
        transport = (HERE.parent / "boot13host/transport.py").read_text()
        self.assertIn("quiet loglevel=3 systemd.show_status=0 hexgenie.challenge=", transport)

    @unittest.skipUnless(os.name == "posix" and os.path.exists("/usr/bin/dash"), "needs the Linux dash")
    def test_exec_hook_names_pre_python_failures(self):
        script = self.hook()
        cases = (("success", "exited", "0", None), ("exit-code", "exited", "1", None),
                 ("exit-code", "exited", "203", "exec"), ("exit-code", "exited", "209", "stdout"),
                 ("exit-code", "exited", "127", "lib"), ("exit-code", "exited", "126", "lib"),
                 ("exit-code", "exited", "2", "usage"), ("exit-code", "exited", "218", "caps"),
                 ("exit-code", "exited", "228", "seccomp"), ("exit-code", "exited", "42", "other"),
                 ("timeout", "killed", "TERM", "timeout"), ("signal", "killed", "SEGV", "signal"),
                 ("core-dump", "dumped", "ABRT", "signal"), ("oom-kill", "killed", "KILL", "oom"),
                 ("resources", "exited", "0", "other"), ("exit-code", "exited", "203;touch x", "other"),
                 ("$(touch y)", "`touch z`", "1 ]", "other"))
        # systemd may pass \n either C-unescaped or literal; both must print the same line.
        for body in (script, script.replace("\\n", "\n")):
            for result, code, status, want in cases:
                with self.subTest(result=result, status=status), TemporaryDirectory() as tmp:
                    run = subprocess.run(["/usr/bin/dash", "-c", body], cwd=tmp, stdin=subprocess.DEVNULL,
                                         capture_output=True, timeout=10,
                                         env={"PATH": "/usr/bin:/bin", "SERVICE_RESULT": result,
                                              "EXIT_CODE": code, "EXIT_STATUS": status})
                    self.assertEqual((run.returncode, run.stderr, os.listdir(tmp)), (0, b"", []))
                    self.assertEqual(run.stdout, b"" if want is None else
                                     b"\n" + f.STAGE + b"exec:" + want.encode() + b"\n")


if __name__ == "__main__":
    unittest.main()
