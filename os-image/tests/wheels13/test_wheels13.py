"""Offline tests. No wheel is installed, extracted, loaded or placed on sys.path."""
import copy
import io
from pathlib import Path
import stat
import sys
import unittest
from unittest import mock
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parent))
import elf
import sources as s
import verify as v


class Guards(unittest.TestCase):
    def test_no_unapproved_request(self):
        with mock.patch.object(s.http.client, "HTTPSConnection") as connection:
            for host, path, limit, size in (("mirror.invalid", "/pypi/pyyaml/6.0.4/json", s.MAX_JSON, None),
                                            ("pypi.org", "/pypi/pyyaml/json", s.MAX_JSON, None),
                                            ("pypi.org", "/pypi/pyyaml/6.0.4/json?q=1", s.MAX_JSON, None),
                                            ("files.pythonhosted.org", "/x.tar.gz", s.MAX_WHEEL, 12),
                                            ("files.pythonhosted.org", "/packages/aa/bb/" + "f" * 60 +
                                             "/alien-1-cp313-cp313-manylinux_2_17_x86_64.whl", s.MAX_WHEEL, 5)):
                with self.assertRaises(ValueError):
                    s.fetch(host, path, limit, size)
            connection.assert_not_called()

    def test_reject_redirection_oversize_encoding_and_short_read(self):
        for code, size, encoding, payload in ((302, 6, "identity", b"abcdef"),
                                               (200, s.MAX_JSON + 1, "identity", b"x"),
                                               (200, 2, "gzip", b"ab"), (200, 1, "identity", b"")):
            with mock.patch.object(s.http.client, "HTTPSConnection") as connection:
                response = connection.return_value.getresponse.return_value
                response.status = code
                headers = {"Content-Length": str(size), "Content-Encoding": encoding}
                response.getheader.side_effect = lambda name, default=None: headers.get(name, default)
                response.read.return_value = payload
                with self.assertRaises(ValueError):
                    s.fetch("pypi.org", s.release_path("greenlet"), s.MAX_JSON)
                connection.return_value.close.assert_called_once()
                self.assertEqual(connection.return_value.request.call_count, 1)

    def test_lock_and_json_tamper(self):
        with self.assertRaisesRegex(ValueError, "lock pin"):
            s.versions(b"x==1\n")
        with self.assertRaisesRegex(ValueError, "duplicate"):
            s.parse(b'{"sha256":"good","sha256":"evil"}')

    def test_paths_and_types(self):
        for path in ("../outside.py", "bad//filename.py", "a\\b", "a/./b", "C:/root",
                     "/absolute", "start.pth", "sitecustomize.py", "bad\x00.py", "other.cmd"):
            with self.assertRaises(ValueError, msg=path):
                v.member(zipfile.ZipInfo(path))
        for mode in (stat.S_IFLNK | 0o777, stat.S_IFBLK, stat.S_IFIFO, 0o104755, 0o100666):
            info = zipfile.ZipInfo("data/a")
            info.external_attr = mode << 16
            with self.assertRaises(ValueError):
                v.member(info)
        for field, value in (("flag_bits", 1), ("compress_type", 99), ("file_size", 12 << 20),
                             ("file_size", 1000)):
            info = zipfile.ZipInfo("data/a")
            setattr(info, field, value)
            with self.assertRaises(ValueError):
                v.member(info)

    def test_record_integrity(self):
        good = b"file,sha256=" + b"A" * 43 + b",5\n"
        empty = b"RECORD,,\n"
        allowed = {"file", "RECORD"}
        self.assertEqual(len(v.records(good + empty, allowed, "RECORD")), 2)
        for value in (empty, good, good + good + empty, good + b"RECORD,,4\n",
                      good.replace(b"sha256", b"md5") + empty, good.replace(b"file", b"other") + empty):
            with self.assertRaises(ValueError):
                v.records(value, allowed, "RECORD")

    def test_bad_abi_or_manylinux(self):
        info = v.header(b"Wheel-Version: 1.0\nRoot-Is-Purelib: false\nTag: cp313-cp313-manylinux_2_17_x86_64\n\n")
        for tag in ("cp313-cp313t-manylinux_2_17_x86_64", "cp312-cp312-manylinux_2_17_x86_64",
                    "cp313-cp313-manylinux_2_42_x86_64", "cp313-cp313-manylinux_2_17_aarch64",
                    "cp313-cp313-musllinux_1_2_x86_64", "cp313-cp313-manylinux_2_24_x86_64"):
            with self.assertRaises(ValueError):
                v.tags("greenlet-3.5.6-" + tag + ".whl", info, True)
        with self.assertRaisesRegex(ValueError, "GLIBC"):
            v.abi_floor(["cp313-cp313-manylinux_2_17_x86_64"], {"obj": {"versions": {"libc": ["GLIBC_2.18"]}}})
        with self.assertRaisesRegex(ValueError, "duplicate"):
            v.header(b"Version: 1.0\nVersion: 9.9\n\n")

    def test_markers(self):
        self.assertTrue(v.applies('implementation_name != "pypy" and extra == "binary"', {"binary"}))
        self.assertFalse(v.applies('python_version < "3.13"', set()))
        self.assertFalse(v.applies('sys_platform == "win32"', set()))
        self.assertFalse(v.applies('extra == "docs"', set()))
        with self.assertRaisesRegex(ValueError, "unknown marker"):
            v.applies('python_version >= "3.14"', set())

    def test_foreign_elf(self):
        with self.assertRaises(ValueError):
            elf.inspect_elf(b"MZ" + bytes(80))
        wrong = bytearray(128)
        wrong[:7] = b"\x7fELF\x02\x01\x01"
        wrong[18] = 183
        with self.assertRaisesRegex(ValueError, "x86-64"):
            elf.inspect_elf(wrong)


@unittest.skipUnless(s.WORK.is_dir() and (s.WORK.parent / "mirror/full-a/mirror").is_dir(),
                     "external pinned Debian materials absent")
class Readback(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ctx = s.context()
        cls.public = s.parse(s.metadata_file("greenlet").read_bytes())
        cls.filename = cls.ctx["files"]["greenlet"]
        cls.entry = s.candidate("greenlet", cls.public, cls.ctx)
        cls.raw = (s.WORK / cls.filename).read_bytes()
        with mock.patch.object(s.http.client, "HTTPSConnection", side_effect=AssertionError("offline only")):
            cls.report = v.verify(sys.platform == "linux" and s.WSL_CACHE.is_dir())

    def test_measured_lock_bytes(self):
        actual = self.report
        self.assertEqual(v.json_bytes(v.supplement(actual)), (s.HERE / "supplement.lock.json").read_bytes())
        self.assertEqual(v.lock_text(actual), (s.HERE / "dbos-cp313.lock").read_bytes())
        self.assertEqual(len(actual["edges"]), 13)
        self.assertEqual(len(actual["objects"]), 20)
        self.assertEqual(actual["linkage"]["extensions"], 6)
        self.assertEqual(len(actual["linkage"]["bundled"]), 14)
        self.assertEqual(actual["linkage"]["version_checks"], 124)
        details = v.summary(actual)
        if actual["actual_wheels"] == 11:
            self.assertEqual((details["compressed_bytes"], details["regular_files"]), (8359647, 643))
        else:
            self.assertEqual((details["compressed_bytes"], details["regular_files"]), (5383328, 149))
        self.assertEqual(details["runtime"], "NOT_RUN")
        self.assertEqual(details["admission"], "NOT_RUN")

    def test_candidate_identity_url_version_and_hash(self):
        for field, value in (("filename", self.filename.replace("cp313", "cp313t")),
                             ("packagetype", "sdist"), ("yanked", True), ("size", True),
                             ("python_version", "cp312"), ("requires_python", ">=3.14"),
                             ("url", self.entry["url"].replace("org/", "org.evil/")),
                             ("url", self.entry["url"] + "?secret"),
                             ("url", self.entry["url"].replace("https:", "http:"))):
            public = copy.deepcopy(self.public)
            item = next(x for x in public["urls"] if x["filename"] == self.filename)
            item[field] = value
            with self.assertRaises(ValueError, msg=field):
                s.candidate("greenlet", public, self.ctx)
        for key in ("sha256", "blake2b_256"):
            public = copy.deepcopy(self.public)
            item = next(x for x in public["urls"] if x["filename"] == self.filename)
            item["digests"][key] = "0" * 64
            with self.assertRaises(ValueError):
                s.candidate("greenlet", public, self.ctx)

    def test_inert_data_integrity(self):
        self.assertEqual(s.verify_blob(self.entry, self.raw), None)
        for data in (self.raw[:-1], self.raw + b"x", b"!" + self.raw[1:]):
            with self.assertRaisesRegex(ValueError, "wheel bytes"):
                s.verify_blob(self.entry, data)
        with self.assertRaisesRegex(ValueError, "create-only"):
            s.save(s.WORK / self.filename, b"not written")
        self.assertEqual((s.WORK / self.filename).read_bytes(), self.raw)
        with zipfile.ZipFile(io.BytesIO(self.raw)) as bundle:
            for path, expected in v.DATA_ONLY.items():
                self.assertEqual(s.digest(bundle.read(path)), expected)
                self.assertEqual(bundle.getinfo(path).external_attr >> 16, 0o100644)

    def test_zip_content_rejected_even_if_outer_pin_bypassed(self):
        buf = io.BytesIO()
        with zipfile.ZipFile(io.BytesIO(self.raw)) as source, zipfile.ZipFile(buf, "w") as target:
            for info in source.infolist():
                payload = source.read(info)
                if info.filename.endswith("/METADATA"):
                    payload += b"unmatched"
                target.writestr(info, payload)
        with self.assertRaisesRegex(ValueError, "RECORD bytes"):
            v.verify_archive(buf.getvalue(), "greenlet", self.filename, self.ctx, set(), self.public)

    def test_license_and_metadata_conflict(self):
        for key, value in (("license_expression", "AGPL-3.0-only"), ("license_files", []),
                           ("requires_dist", ["other==3"])):
            public = copy.deepcopy(self.public)
            public["info"][key] = value
            with self.assertRaisesRegex(ValueError, "release metadata"):
                v.verify_archive(self.raw, "greenlet", self.filename, self.ctx, set(), public)
        public = dict(self.public, vulnerabilities=[{"id": "example"}])
        with self.assertRaisesRegex(ValueError, "vulnerability entry"):
            v.verify_archive(self.raw, "greenlet", self.filename, self.ctx, set(), public)

    def test_overlap_in_both_directions(self):
        for key in ("greenlet", "greenlet/__init__.py", "greenlet/__init__.py/extra"):
            with self.assertRaisesRegex(ValueError, "file overlap|file-as-directory"):
                v.verify_archive(self.raw, "greenlet", self.filename, self.ctx, {key}, self.public)

    def test_library_and_dependency_drift(self):
        objects, system = self.report["objects"], self.report["providers"]
        for mutation in ("RPATH", "missing", "version"):
            libs = copy.deepcopy(system)
            payload = copy.deepcopy(objects)
            if mutation == "RPATH":
                payload["psycopg_binary/pq" + v.EXT]["paths"] = ["/tmp"]
            if mutation == "missing":
                del libs["libgcc_s.so.1"]
            if mutation == "version":
                libs["libc.so.6"]["exports"] = []
            with self.assertRaises(ValueError):
                elf.linkage(payload, libs)
        wheels = copy.deepcopy(self.report["wheels"])
        wheels["dbos"]["requires_dist"].append("unlocked>=1")
        with self.assertRaisesRegex(ValueError, "unknown dependency"):
            v.closure(wheels, self.ctx["plan"])


class RuntimeBoundary(unittest.TestCase):
    def test_hive_and_dbos_are_distinct(self):
        cmp = Path("C:/hive-work/cmp" if sys.platform == "win32" else "/mnt/c/hive-work/cmp")
        if not (cmp / "pyproject.toml").is_file():
            self.skipTest("external HIVE payload absent")
        payload = s.parse(s.read(s.ROOT / "os-image/hive/payload.json", 1 << 20))
        pyproject = s.read(cmp / "pyproject.toml", 32768, payload["cmp"]["pyproject.toml"])
        self.assertIn(b'PyYAML==6.0.3', pyproject)
        self.assertEqual(s.VERSIONS["pyyaml"], "6.0.4")
        debian = s.parse(s.read(s.DUAL / "meta1/locks2.json", 1 << 20, s.DEBIAN))
        self.assertEqual(debian["packages"]["python3-yaml"]["Version"], "6.0.2-1+b2")
        for plan in ("guest", "pantheon"):
            names = set(debian["plans"][plan]["packages"])
            self.assertTrue({"python3", "python3-yaml"} <= names)
            self.assertTrue(names.isdisjoint({"python3-venv", "python3-pip"}))


if __name__ == "__main__":
    unittest.main()
