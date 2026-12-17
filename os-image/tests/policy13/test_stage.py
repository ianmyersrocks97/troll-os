"""In-memory negative tests and real read-only replay of both inert supplements."""
from copy import deepcopy
from datetime import datetime
from io import BytesIO
import lzma
import os
from pathlib import Path
import sys
import tarfile
import unittest

sys.path.insert(0, str(Path(__file__).absolute().parent))
import stage as s


def no_effects(event, args):
    if (event == "open" and args[0] != os.devnull
            and args[2] & (os.O_WRONLY | os.O_RDWR | os.O_TRUNC | os.O_APPEND | os.O_CREAT)):
        raise PermissionError("read-only tests")
    if event == "subprocess.Popen":
        if os.fspath(args[0]) != "/usr/bin/gpgv":
            raise PermissionError("only the pinned signature verifier")
    if event.startswith(("socket.", "os.exec", "os.system", "os.chmod", "os.mkdir", "os.rename",
                         "os.remove", "os.symlink", "os.link", "os.rmdir", "os.truncate")):
        raise PermissionError("inert replay")


def toy(*members):
    data = BytesIO()
    with tarfile.open(fileobj=data, mode="w:", format=tarfile.USTAR_FORMAT) as archive:
        for name, attrs in members:
            member = tarfile.TarInfo(name)
            for k, v in attrs.items():
                setattr(member, k, v)
            archive.addfile(member)
    return lzma.compress(data.getvalue(), preset=0)


class Policy(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.p, cls.elf, cls.lock, cls.target, cls.rows = s.authenticate()
        cls.data = s.PACKAGE.read_bytes()
        cls.chosen = s.approved(cls.data, cls.rows["apparmor"], cls.lock)
        cls.media = s.media(cls.chosen, cls.lock)
        cls.pins = cls.p.load(cls.p.LOCK, cls.p.LOCK_HASH)["inputs"]

    def test_both_real_supplements_are_identical_and_static(self):
        a, b = s.verify(), s.verify("b")
        self.assertEqual(a, b)
        self.assertEqual(a["static"], "PASS")
        self.assertEqual(a["installed"], "NOT_RUN")
        self.assertEqual(a["guest_enforcement"], "NOT_RUN")
        self.assertEqual(a["media_sha256"], "4601a16bb8e4fc997bfca8af18274df442993572846002f88e680822ec2cbf5b")
        self.assertEqual(a["media_bytes"], 1679360)
        self.assertEqual(a["linkage"], dict(added_libraries=[], needed=["ld-linux-x86-64.so.2", "libc.so.6"],
                         parser_imports=179, provider_imports=20, version_checks=22,
                         interpreter="/lib64/ld-linux-x86-64.so.2"))
        for target in s.TARGETS.values():
            self.assertEqual(target.read_bytes(), self.media)
            self.assertEqual(target.stat().st_mode & 0o222, 0)

    def test_approved_media_contains_only_the_two_regular_files(self):
        with tarfile.open(fileobj=BytesIO(self.media), mode="r:") as t:
            self.assertEqual(t.getnames(), ["image/" + s.PARSER, "image/" + s.NOTICE])
            for m in t:
                mode, body = self.chosen[m.name]
                self.assertEqual((m.type, m.mode, m.uid, m.gid, m.mtime, m.uname, m.gname, m.pax_headers,
                                  m.linkname), (tarfile.REGTYPE, mode, 0, 0, 0, "", "", {}, ""))
                self.assertEqual(t.extractfile(m).read(), body)
                self.assertEqual(self.media[m.offset + 257:m.offset + 265], b"ustar\0" + b"00")
                self.assertFalse(m.mode & 0o222)
            self.assertEqual(self.media[-1024:], bytes(1024))

    def test_signed_suite_codename_origin_index_size_and_expiry(self):
        pin = self.pins["trixie"]
        release = (self.p.DUAL / "mirror1/debian/dists/trixie/InRelease").read_bytes()
        s.check_release(release, "trixie", pin, self.p)
        for marker in (b"Codename: trixie", b"Origin: Debian", b"Version: 13.8", b"9679304", b"56634892"):
            changed = release.replace(marker, b"x" * len(marker))
            self.assertNotEqual(changed, release)
            with self.assertRaises((ValueError, KeyError)):
                s.check_release(changed, "trixie", pin, self.p)
        with self.assertRaises(ValueError):
            self.p.dates(self.pins, datetime.fromisoformat(self.lock["expires"]))

    def test_unauthenticated_signer_and_keyring_fail(self):
        pin = self.pins["trixie"]
        path = self.p.DUAL / "mirror1/debian/dists/trixie/InRelease"
        with self.assertRaises(ValueError):
            s.signed(path, dict(pin, signers=["A" * 40, "F" * 40]), self.p, self.lock)
        for key in ("gpgv_sha256", "keyring_sha256"):
            with self.assertRaises(ValueError):
                s.signed(path, pin, self.p, dict(self.lock, **{key: "0" * 64}))

    def test_archive_is_selected_from_signed_index_and_verified_plan(self):
        self.assertEqual(len(self.target), 111)
        self.assertNotIn("apparmor", self.target)
        self.assertIn("libapparmor1", self.target)
        app = self.rows["apparmor"]
        self.assertEqual(app["Architecture"], "amd64")
        self.assertEqual(app["Filename"], "pool/main/a/apparmor/apparmor_4.1.0-1_amd64.deb")
        self.assertEqual(int(app["Size"]), len(self.data))
        self.assertEqual(app["SHA256"], s.sha(self.data))
        for field, invalid in (("Version", "3"), ("Depends", "bash"), ("Architecture", "i386")):
            with self.assertRaises(ValueError):
                s.approved(self.data, dict(app, **{field: invalid}), self.lock)
        for name in ("libc6", "debconf"):
            rows = deepcopy(self.rows)
            rows[name]["Version"] = "0"
            rows[name].pop("Provides", None)
            with self.assertRaises(ValueError):
                self.p.closure(rows, rows)

    def test_reject_damaged_ar_files_and_unapproved_bytes(self):
        raw = self.data
        for bad in (b"!" + raw[2:], raw[:-1], raw + b"x", raw.replace(b"2.0\n", b"1.0\n", 1),
                    raw.replace(b"data.tar.xz", b"data.tar.gz", 1), raw.replace(b"100644", b"100777", 1)):
            with self.assertRaises(ValueError):
                s.ar_parts(bad)
        damaged = raw[:-32] + bytes(32)
        with self.assertRaises(ValueError):
            s.approved(damaged, self.rows["apparmor"], self.lock)

    def test_traversal_links_devices_duplicates_and_size_bounds(self):
        regular = ("./safe", {})
        for roster in [[("/root", {})], [("./a/../b", {})], [("./x//y", {})], [regular, regular],
                       [("./x", {"uid": 7})], [("./x", {"mode": 0o4755})], [("./x", {"mode": 0o666})],
                       [("./x", {"type": tarfile.CHRTYPE})], [("./x", {"type": tarfile.FIFOTYPE})],
                       [("./x", {"type": tarfile.LNKTYPE, "linkname": "safe"})],
                       [("./x", {"type": tarfile.SYMTYPE, "linkname": "/escape"})]]:
            with self.subTest(roster=roster), self.assertRaises(ValueError):
                s.members(toy(*roster), 32768)
        valid = toy(regular)
        self.assertEqual(s.members(valid, 32768), ({"safe": (0o644, b"")}, {}))
        for raw, limit in ((valid, 64), (valid + valid, 32768), (valid[:-4], 32768)):
            with self.assertRaises(ValueError):
                s.members(raw, limit)

    def test_license_control_and_selected_member_checks(self):
        for key in ("control_sha256", "licenses", "parser", "notice"):
            bad = deepcopy(self.lock)
            if key == "licenses":
                bad[key]["*"] = "unaudited"
            elif key == "control_sha256":
                bad[key] = "0" * 64
            else:
                name = s.PARSER if key == "parser" else s.NOTICE
                bad["entries"]["image/" + name]["sha256"] = "0" * 64
            with self.assertRaises(ValueError):
                s.approved(self.data, self.rows["apparmor"], bad)

    def test_missing_provider_wrong_interpreter_and_loader_rejected(self):
        pin = self.target["libc6"]
        data = (self.p.DUAL / "mirror1" / pin["path"]).read_bytes()
        _, files, _ = s.inspect_deb(data, pin, self.rows["libc6"])
        providers = {k: files[s.BINARY + k][1] for k in self.lock["provider_sha256"]}
        parser = self.chosen["image/" + s.PARSER][1]
        for key in providers:
            missing = {k: v for k, v in providers.items() if k != key}
            with self.assertRaises(ValueError):
                s.linkage(parser, missing, self.elf, self.lock)
        with self.assertRaises(ValueError):
            s.linkage(parser.replace(b"/lib64/", b"/bad64/"), providers, self.elf, self.lock)
        with self.assertRaises(ValueError):
            s.linkage(parser.replace(b"GLIBC_2.38", b"GLIBC_9.99"), providers, self.elf, self.lock)
        with self.assertRaises(ValueError):
            s.linkage(parser.replace(b"malloc\0", b"xalloc\0"), providers, self.elf, self.lock)

    def test_media_mutations_unsafe_permissions_and_suffixes_fail(self):
        raw, chosen = self.media, self.chosen
        for pos in (0, 100, 156, 257, 1024, 1672200, -1):
            mutated = bytearray(raw)
            mutated[pos] ^= 1
            with self.assertRaises(ValueError):
                s.readback(bytes(mutated), chosen, self.lock)
        for bad in (raw[:-1], raw + bytes(512)):
            with self.assertRaises(ValueError):
                s.readback(bad, chosen, self.lock)
        for bad in ({}, dict(chosen, extra=(0o444, b"file")),
                    {**chosen, "image/" + s.PARSER: (0o755, chosen["image/" + s.PARSER][1])}):
            with self.assertRaises(ValueError):
                s.media(bad, self.lock)

    def test_no_user_supplied_files_or_overwrite(self):
        for slot in (None, "/tmp", "a.tar", "../b", "c", True):
            with self.assertRaises(ValueError):
                s.verify(slot)
        for path in (*s.TARGETS.values(), s.PACKAGE, s.WORK / "unapproved"):
            with self.assertRaises(ValueError):
                s.write_once(path, b"unapproved")


if __name__ == "__main__":
    sys.addaudithook(no_effects)
    unittest.main()
