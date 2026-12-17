"""Offline host tests. No guest entry point, system manager or privileged operation is run."""
import base64
import configparser
from copy import deepcopy
from datetime import datetime, timedelta, timezone
import io
import json
from pathlib import Path
import sys
import tarfile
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
        ok = b"CapEff:\t00000000000000e0\nCapAmb:\t0000000000000000\nCapPrm:\t00000000000000e0\n"
        ok += b"CapBnd:\t00000000000000e0\nNoNewPrivs:\t1\n"
        accept.process_status(ok)
        for bad in (ok + ok, ok.replace(b"e0", b"e1"), ok.replace(b":\t1", b":\t0"), b""):
            with self.assertRaises(ValueError):
                accept.process_status(bad)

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


if __name__ == "__main__":
    unittest.main()
