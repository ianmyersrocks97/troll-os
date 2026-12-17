"""No guest, downloads, writes, external commands or extraction. Use Rules for synthetic tests only."""
from datetime import datetime, timezone
import io
import lzma
from pathlib import Path
from types import SimpleNamespace
import stat
import sys
import tarfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).absolute().parent))
import packages as p


class Rules(unittest.TestCase):
    def test_debian_version_order(self):
        for before, after in (("1~rc2", "1"), ("1.09", "1.10"), ("1-2", "1-11"),
                              ("1.2~a", "1.2~a1"), ("1.2a", "1.2+local"),
                              ("2.41-12+deb13u5", "2.41-12+deb13u6"), ("2:1-1", "10:0-1"),
                              ("3.5.10-1~deb13u1", "3.5.10-1"), ("1.0-1~", "1.0-1")):
            self.assertLess(p.version_cmp(before, after), 0)
            self.assertGreater(p.version_cmp(after, before), 0)
        self.assertEqual(p.version_cmp("1.02", "0:1.2-0"), 0)
        self.assertRaises(ValueError, p.version_cmp, "x:1", "1")

    def test_virtual_alternatives_and_cycle(self):
        rows = {"base": {"Version": "1", "Pre-Depends": "awk", "Depends": "old (>= 2) | code (= 7)"},
                "mawk": {"Version": "9", "Provides": "awk", "Depends": "base"},
                "old": {"Version": "1"}, "new": {"Version": "8", "Provides": "code (= 7)"}}
        self.assertEqual(p.closure(rows, ["base"]), ["base", "mawk", "new"])
        rows["new"]["Provides"] = "code"
        with self.assertRaisesRegex(ValueError, r"base Depends old .*code"):
            p.closure(rows, ["base"])
        rows["old"]["Version"] = "2"
        self.assertEqual(p.closure(rows, ["base"]), ["base", "mawk", "old"])
        del rows["mawk"]
        with self.assertRaisesRegex(ValueError, "base Pre-Depends awk"):
            p.closure(rows, ["base"])

    def test_unsatisfied_conflicts_and_invalid_policy(self):
        rows = {"base": {"Version": "2", "Conflicts": "tool", "Provides": "tool"},
                "other": {"Version": "1", "Provides": "tool"}}
        self.assertEqual(p.closure(rows, ["base"]), ["base"])
        with self.assertRaisesRegex(ValueError, "Conflicts"):
            p.closure(rows, rows)
        rows["base"] = {"Version": "2", "Breaks": "other (<< 1~)"}
        self.assertEqual(len(p.closure(rows, rows)), 2)
        rows["base"]["Breaks"] = "other (<< 2)"
        with self.assertRaisesRegex(ValueError, "Breaks"):
            p.closure(rows, rows)
        with self.assertRaisesRegex(ValueError, "missing required"):
            p.closure(rows, ["nothing"])
        for invalid in ("python3:arm64", "udev (== 2)", "a | b", "pkg [amd64]", "bad/path"):
            self.assertRaises(ValueError, p.spec, invalid)

    def test_exact_validity_boundary(self):
        inputs = {n: dict(date="Tue, 15 Dec 2026 00:00:00 UTC",
                          until=None if n == "trixie" else "Tue, 22 Dec 2026 00:00:00 UTC")
                  for n in ("trixie", "trixie-security", "trixie-updates")}
        stamp = lambda day: datetime(2026, 12, day, tzinfo=timezone.utc)
        self.assertEqual(p.dates(inputs, stamp(15)), "2026-12-22T00:00:00+00:00")
        for day, message in ((14, "future"), (22, "expired")):
            with self.assertRaisesRegex(ValueError, message):
                p.dates(inputs, stamp(day))
        inputs["trixie-updates"]["until"] = None
        with self.assertRaisesRegex(ValueError, "undated"):
            p.dates(inputs, stamp(16))

    def test_reject_host_links_and_changed_files(self):
        root = p.HERE
        def stat_result(name):
            if name == p.PLAN:
                return SimpleNamespace(st_mode=stat.S_IFREG, st_nlink=2)
            return SimpleNamespace(st_mode=stat.S_IFDIR)
        with patch.object(Path, "lstat", stat_result):
            self.assertRaisesRegex(ValueError, "regular file", p.regular, p.PLAN)
        for mode, attr in ((stat.S_IFLNK, 0), (stat.S_IFDIR, 0x400)):
            def fake(name):
                if name == root:
                    return SimpleNamespace(st_mode=mode, st_file_attributes=attr)
                return stat_result(name)
            with patch.object(Path, "lstat", fake):
                self.assertRaisesRegex(ValueError, "link or reparse", p.regular, p.PLAN)
        self.assertRaisesRegex(ValueError, "hash drift", p.load, p.PLAN, "0" * 64)
        with patch.object(p, "regular", side_effect=[p.regular(p.PLAN), ()]):
            with self.assertRaisesRegex(ValueError, "file changed"):
                with p.checked(p.PLAN, p.MIB):
                    pass

    def test_reject_missing_or_changed_archives(self):
        row = {"Package": "demo", "Architecture": "amd64", "Version": "1", "SHA256": "a" * 64,
               "Filename": "pool/main/d/demo/demo_1_amd64.deb", "Size": "100", "Installed-Size": "5"}
        path = "debian/" + row["Filename"]
        for files in ({}, {path: ("b" * 64, 100)}, {path: ("a" * 64, 101)}):
            self.assertRaisesRegex(ValueError, "missing or changed package", p.archive, row, "trixie", files)
        for bad in ("../demo.deb", "pool/main/../demo.deb", "/tmp/demo.deb", "pool/main/a\\b.deb"):
            self.assertRaisesRegex(ValueError, "bad package path", p.archive, dict(row, Filename=bad), "trixie", {})
        self.assertRaisesRegex(ValueError, "architecture", p.archive, dict(row, Architecture="arm64"), "trixie", {})

    def test_reject_unsafe_tar(self):
        cases = [("mirror/../deb", tarfile.REGTYPE), ("/mirror/x", tarfile.REGTYPE),
                 ("mirror/a", tarfile.SYMTYPE), ("mirror/a", tarfile.LNKTYPE),
                 ("mirror/a", tarfile.REGTYPE)]
        for name, kind in cases:
            buf = io.BytesIO()
            with tarfile.open(fileobj=buf, mode="w") as tar:
                for _ in range(2):
                    item = tarfile.TarInfo(name)
                    item.mode, item.type, item.size = 0o444, kind, int(kind == tarfile.REGTYPE)
                    tar.addfile(item, io.BytesIO(b"x"))
            buf.seek(0)
            with tarfile.open(fileobj=buf, mode="r:") as tar:
                self.assertRaisesRegex(ValueError, "invalid or duplicate", p.inventory, tar)

    def test_bad_payload(self):
        self.assertRaisesRegex(ValueError, "magic", p.data_stream, io.BytesIO(b"not ar"), 6)
        self.assertRaisesRegex(ValueError, "ar member", p.data_stream, io.BytesIO(b"!<arch>\n"), 8)
        elf = b"\x7fELF\x02\x01" + b"\0" * 12 + b">\0"
        for path, kind, data, message in ((p.CONFIG, "text", b"CONFIG_RD_GZIP=y\n", "configuration"),
                                           (p.IMAGE, "kernel", b"MZ", "signature"),
                                           (p.EXTENSION, "elf", elf, "SQLite"),
                                           (p.EXTENSION, "elf", b"#!/bin/sh", "ELF"),
                                           (p.OS_RELEASE, "text", b"ID=debian", "os-release"),
                                           ("x.ko.xz", "module", lzma.compress(elf), "mismatch")):
            self.assertRaisesRegex(ValueError, message, p.validate_file, path, kind, data)

    def test_block_edited_plan_and_stop(self):
        with patch.object(p, "derive", return_value={"stale": True}):
            self.assertRaisesRegex(ValueError, "stale or edited", p.read_plan)
        with patch.object(p.os.path, "lexists", return_value=True):
            self.assertRaisesRegex(ValueError, "STOP", p.read_plan)


class SignedSnapshot(unittest.TestCase):
    def test_exact_plan_and_media(self):
        plan = p.read_plan()
        self.assertEqual(p.sha(p.encode(plan)), "7e43425b58ba965bbd331977b623d4350977b28cb40b0836646f7a1a7946ed22")
        self.assertEqual(plan["target_sha256"], "8447a10dc674f5f80c0915a830162573ac097b20de365b58be55dac9ec9e88c4")
        self.assertEqual([len(plan[k]) for k in ("base", "install", "target")], [78, 40, 111])
        base, delta, target = ({r["name"]: r for r in plan[k]} for k in ("base", "install", "target"))
        self.assertEqual(base | delta, target)
        self.assertEqual(sorted(base.keys() & delta.keys()), plan["upgrades"])
        self.assertEqual(plan["upgrades"], ["libc-bin", "libc6", "libssl3t64", "libzstd1", "login.defs",
                                             "openssl-provider-legacy", "passwd"])
        self.assertTrue({"cloud-init", "live-boot", "live-config"} <= set(plan["w14_guest"]["excluded"]))
        self.assertFalse(set(plan["w14_guest"]["excluded"]) & target.keys())
        self.assertEqual(len(target) + len(plan["w14_guest"]["excluded"]), 155)
        self.assertTrue(set(p.PAYLOAD) <= target.keys())
        self.assertEqual(len(plan["payload"]), 29)
        self.assertIn("DEBIAN_VERSION_FULL=13.8\n", plan["os_release"])
        self.assertIn("CONFIG_EXT4_FS=m", plan["kernel_config"])
        self.assertEqual(plan["payload"][p.IMAGE]["size"], 12195776)
        self.assertEqual(plan["disk"]["install_bytes"]["archives"], 131184116)
        self.assertEqual(plan["disk"]["target_kib"], 283847)
        self.assertGreaterEqual(plan["disk"]["min_free_bytes"], sum(plan["disk"]["install_bytes"].values()))


if __name__ == "__main__":
    unittest.main()
