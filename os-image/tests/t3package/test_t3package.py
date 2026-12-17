"""Offline tests for t3package. Nothing is extracted, executed, installed or sent anywhere.

Run: python -IB os-image/tests/t3package/test_t3package.py -v
Synthetic archives and ELF images are built here by independent code (own tar and ELF writers),
and the original is cross-checked with stdlib tarfile. Tests that need the installed original skip
when it is absent. Scratch files only under D:/hive-work/genesis-checks-1217/t3package.
"""
import ast
import gzip
import hashlib
import io
import json
import os
from pathlib import Path
import struct
import sys
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import t3package as t3

ROOT = t3.ROOT_DIR
SCRATCH = Path("D:/hive-work/genesis-checks-1217/t3package")


def sha(b):
    return hashlib.sha256(b).hexdigest()


# ---------------------------------------------------------------- independent writers

def header(name, kind=b"0", size=0, mode=0o644, link=b"", magic=b"ustar\0", ver=b"00", uid=1001, gid=1001):
    raw = name if isinstance(name, bytes) else name.encode()
    b = bytearray(512)
    b[:len(raw[:100])] = raw[:100]
    for off, width, val in ((100, 8, mode), (108, 8, uid), (116, 8, gid), (124, 12, size), (136, 12, 1797068567)):
        b[off:off + width] = (b"%0*o" % (width - 1, val)) + b"\0"
    b[148:156] = b"        "
    b[156:157] = kind
    b[157:157 + len(link)] = link
    b[257:263], b[263:265] = magic, ver
    b[148:156] = b"%06o\0 " % sum(b)
    return bytes(b)


def entry(name, data=b"", kind=b"0", **kw):
    pad = -len(data) % 512
    return header(name, kind, len(data), **kw) + data + b"\0" * pad


def d(name, **kw):
    return entry(name.rstrip("/") + "/", b"", b"5", mode=kw.pop("mode", 0o755), **kw)


def tar(*parts, end=True):
    return b"".join(parts) + (b"\0" * 1024 + b"\0" * 9216 if end else b"")


def gz(blob):
    out = io.BytesIO()
    with gzip.GzipFile(fileobj=out, mode="wb", mtime=0) as f:
        f.write(blob)
    return out.getvalue()


T3_BODY = b"\x7fELF-not-really-an-ELF-but-fine-for-sha"  # magic mismatch (needs 7f 45 4c 46 + 02 01) handled below


def good(extra=()):
    return tar(d(ROOT), d(ROOT + "/client"), entry(ROOT + "/client/index.html", b"<html>"),
               entry(ROOT + "/README", b"hello"), *extra)


def elf_image(needed=(), runpath=None, soname=None, interp=None, glibc=None, machine=62, etype=3, extra_tail=0):
    """Own minimal ELF64 writer: one PT_LOAD over the whole file, PT_DYNAMIC, optional PT_INTERP."""
    strings, offs = b"\0", {}

    def s(text):
        nonlocal strings
        if text not in offs:
            offs[text] = len(strings)
            strings += text.encode() + b"\0"
        return offs[text]
    dyn = [(1, s(n)) for n in needed]
    if runpath:
        dyn.append((29, s(runpath)))
    if soname:
        dyn.append((14, s(soname)))
    verneed = b""
    if glibc:
        aux = b""
        for i, v in enumerate(glibc):
            aux += struct.pack("<IHHII", 0, 0, 2 + i, s(v), 0 if i == len(glibc) - 1 else 16)
        verneed = struct.pack("<HHIII", 1, len(glibc), s("libc.so.6"), 16, 0) + aux
    interp_b = (interp.encode() + b"\0") if interp else b""
    phnum = 2 + bool(interp)
    pos = 64 + 56 * phnum
    interp_off = pos
    pos += len(interp_b)
    str_off = pos
    pos += len(strings)
    pos = (pos + 7) & ~7
    ver_off = pos
    pos += len(verneed)
    pos = (pos + 7) & ~7
    dyn_off = pos
    dyn += [(5, str_off), (10, len(strings))]
    if glibc:
        dyn += [(0x6ffffffe, ver_off), (0x6fffffff, 1)]
    dyn.append((0, 0))
    dyn_b = b"".join(struct.pack("<qQ", k, v) for k, v in dyn)
    total = dyn_off + len(dyn_b)
    ph = struct.pack("<IIQQQQQQ", 1, 5, 0, 0, 0, total, total, 0x1000)
    if interp:
        ph += struct.pack("<IIQQQQQQ", 3, 4, interp_off, interp_off, interp_off, len(interp_b), len(interp_b), 1)
    ph += struct.pack("<IIQQQQQQ", 2, 6, dyn_off, dyn_off, dyn_off, len(dyn_b), len(dyn_b), 8)
    head = b"\x7fELF\x02\x01\x01" + b"\0" * 9 + struct.pack("<HHIQQQIHHHHHH", etype, machine, 1, 0, 64, 0, 0, 64, 56, phnum, 64, 0, 0)
    img = bytearray(total)
    img[:64] = head
    img[64:64 + len(ph)] = ph
    img[interp_off:interp_off + len(interp_b)] = interp_b
    img[str_off:str_off + len(strings)] = strings
    img[ver_off:ver_off + len(verneed)] = verneed
    img[dyn_off:dyn_off + len(dyn_b)] = dyn_b
    return bytes(img) + b"\0" * extra_tail


def scan_bytes(blob):
    return t3.scan(io.BytesIO(blob))


# ---------------------------------------------------------------- archive safety

class Safety(unittest.TestCase):
    def reject(self, blob, text=None):
        with self.assertRaises(t3.Reject) as cm:
            scan_bytes(blob)
        if text:
            self.assertRegex(str(cm.exception), text)

    def test_good_archive_and_identity(self):
        blob = gz(good())
        r = scan_bytes(blob)
        self.assertEqual([e[0] for e in r.entries], [ROOT, ROOT + "/client", ROOT + "/client/index.html", ROOT + "/README"])
        self.assertEqual(r.identity, t3.Identity(len(blob), sha(blob)))
        self.assertEqual(r.entries[2][4], sha(b"<html>"))
        self.assertEqual(r.index_sha256(), sha(r.index_bytes()))
        self.assertEqual(r.index_bytes(), scan_bytes(blob).index_bytes())  # deterministic

    def test_names(self):
        for name in ("../x", ROOT + "/../x", "/abs/x", ROOT + "//x", ROOT + "/./x", ROOT + "/a\\b", ROOT + "/c:x",
                     ROOT + "/a\x01b", ROOT + "/trail.", ROOT + "/trail ", "other-root/x", ROOT + "/" + "d/" * 30 + "f"):
            with self.subTest(name=name), self.assertRaises(t3.Reject):
                scan_bytes(gz(tar(d(ROOT), entry(name, b"x"))))

    def test_types(self):
        for kind, kw in ((b"2", dict(link=b"target")), (b"1", dict(link=b"x")), (b"3", {}), (b"4", {}), (b"6", {}),
                         (b"x", {}), (b"g", {}), (b"S", {}), (b"7", {})):
            with self.subTest(kind=kind):
                with self.assertRaises(t3.Reject):
                    scan_bytes(gz(tar(d(ROOT), entry(ROOT + "/n", b"", kind, **kw))))

    def test_link_name_and_device_fields_must_be_empty(self):
        with self.assertRaises(t3.Reject):
            scan_bytes(gz(tar(d(ROOT), entry(ROOT + "/n", b"x", link=b"sneaky"))))
        blob = bytearray(header(ROOT + "/n", size=0))
        blob[329:337] = b"0000001\0"
        blob[148:156] = b"        "
        blob[148:156] = b"%06o\0 " % sum(blob)
        with self.assertRaises(t3.Reject):
            scan_bytes(gz(tar(d(ROOT), bytes(blob))))

    def test_duplicates_collisions_parents(self):
        with self.assertRaisesRegex(t3.Reject, "duplicate"):
            scan_bytes(gz(tar(d(ROOT), entry(ROOT + "/a", b"1"), entry(ROOT + "/a", b"2"))))
        with self.assertRaisesRegex(t3.Reject, "case-fold"):
            scan_bytes(gz(tar(d(ROOT), entry(ROOT + "/Readme", b"1"), entry(ROOT + "/README", b"2"))))
        with self.assertRaisesRegex(t3.Reject, "NFC"):  # decomposed spelling is refused outright
            scan_bytes(gz(tar(d(ROOT), entry(ROOT + "/cafe\u0301", b"2"))))
        with self.assertRaisesRegex(t3.Reject, "case-fold"):  # and the composed twin differs only by case
            scan_bytes(gz(tar(d(ROOT), entry(ROOT + "/caf\u00e9", b"1"), entry(ROOT + "/CAF\u00c9", b"2"))))
        with self.assertRaisesRegex(t3.Reject, "parent"):
            scan_bytes(gz(tar(d(ROOT), entry(ROOT + "/missing/f", b"1"))))
        with self.assertRaisesRegex(t3.Reject, "parent"):  # a file cannot become a directory parent
            scan_bytes(gz(tar(d(ROOT), entry(ROOT + "/f", b"1"), entry(ROOT + "/f/g", b"2"))))
        with self.assertRaisesRegex(t3.Reject, "duplicate"):  # directory then file, same name
            scan_bytes(gz(tar(d(ROOT), d(ROOT + "/x"), entry(ROOT + "/x", b"1"))))
        with self.assertRaisesRegex(t3.Reject, "parent"):  # first member must be the root directory
            scan_bytes(gz(tar(entry(ROOT, b"1"))))

    def test_modes(self):
        for mode in (0o4755, 0o2755, 0o1755, 0o664, 0o666, 0o777, 0o600, 0o640):
            with self.subTest(mode=oct(mode)), self.assertRaises(t3.Reject):
                scan_bytes(gz(tar(d(ROOT), entry(ROOT + "/f", b"x", mode=mode))))
        with self.assertRaises(t3.Reject):
            scan_bytes(gz(tar(d(ROOT, mode=0o775))))
        self.assertTrue(scan_bytes(gz(tar(d(ROOT), entry(ROOT + "/f", b"x", mode=0o755)))))

    def test_header_integrity(self):
        for patch in ((148, b"000001\0 "), (257, b"POSIXx"), (124, b"9999999\0\0\0\0\0")):
            h = bytearray(header(ROOT + "/f", size=1))
            h[patch[0]:patch[0] + len(patch[1])] = patch[1]
            with self.subTest(patch=patch), self.assertRaises(t3.Reject):
                scan_bytes(gz(tar(d(ROOT), bytes(h) + b"x" + b"\0" * 511)))
        with self.assertRaises(t3.Reject):  # nonzero padding after data
            scan_bytes(gz(tar(d(ROOT), header(ROOT + "/f", size=1) + b"x" + b"y" + b"\0" * 510)))

    def test_gnu_long_name(self):
        long = ROOT + "/" + "n" * 120
        blob = tar(d(ROOT), entry("././@LongLink", long.encode() + b"\0", b"L"), entry(long[:100], b"zz"))
        self.assertEqual(scan_bytes(gz(blob)).entries[-1][0], long)
        for bad in (b"x" * 5000 + b"\0", b"no-terminator", b"a\0b\0"):
            with self.assertRaises(t3.Reject):
                scan_bytes(gz(tar(d(ROOT), entry("././@LongLink", bad, b"L"), entry("short", b"z"))))

    def test_stream_structure(self):
        good_blob = good()
        cases = {
            "truncated": gz(good_blob)[:-30],
            "no end marker": gz(tar(d(ROOT), end=False)),
            "garbage after end": gz(good_blob + b"junk"),
            "data after one zero block": gz(tar(d(ROOT), b"\0" * 512, entry(ROOT + "/f", b"x"))),
            "not gzip": good_blob,
            "empty": gz(b""),
            "only root": gz(tar(d(ROOT))),
        }
        for label, blob in cases.items():
            with self.subTest(label), self.assertRaises(t3.Reject):
                scan_bytes(blob)
        with self.assertRaises(t3.Reject):  # trailing bytes after the gzip stream are not silently ignored
            scan_bytes(gz(good_blob) + b"tail")

    def test_bounds(self):
        blob = gz(good())
        for name, value in (("MAX_MEMBERS", 3), ("MAX_FILE", 3), ("MAX_STREAM", 2048), ("MAX_ARCHIVE", 50), ("MAX_NAME", 20)):
            with self.subTest(name), mock.patch.object(t3, name, value), self.assertRaises(t3.Reject):
                scan_bytes(blob)
        bomb = gz(tar(d(ROOT), entry(ROOT + "/z", b"\0" * 3_000_000)))
        with mock.patch.object(t3, "MAX_STREAM", 1 << 20), self.assertRaises(t3.Reject):
            scan_bytes(bomb)

    def test_no_pax_or_owner_leak(self):
        r = scan_bytes(gz(good()))
        self.assertEqual(r.owners, {(1001, 1001)})
        self.assertNotIn("1001", t3.index_bytes(r.entries).decode())  # owner ids never reach the index


# ---------------------------------------------------------------- ELF

class Elf(unittest.TestCase):
    def test_dynamic_facts(self):
        f = t3.elf_facts(elf_image(["libc.so.6", "libm.so.6", "libstdc++.so.6"], runpath="$ORIGIN/lib:/opt/x",
                                    soname="libx.so.1", interp="/lib64/ld-linux-x86-64.so.2",
                                    glibc=["GLIBC_2.2.5", "GLIBC_2.34", "GLIBC_2.9"], extra_tail=7))
        self.assertEqual(f["needed"], ["libc.so.6", "libm.so.6", "libstdc++.so.6"])
        self.assertEqual((f["soname"], f["runpath"], f["rpath"]), ("libx.so.1", ["$ORIGIN/lib", "/opt/x"], []))
        self.assertEqual((f["interpreter"], f["glibc_max"], f["appended_bytes"], f["static"]), ("/lib64/ld-linux-x86-64.so.2", "2.34", 7, False))
        self.assertEqual(f["version_needs"], {"libc.so.6": ["GLIBC_2.2.5", "GLIBC_2.34", "GLIBC_2.9"]})  # numeric, not string, max

    def test_rejects_malformed(self):
        base = elf_image(["libc.so.6"])
        bad = {
            "arch": elf_image(machine=183),
            "type": elf_image(etype=1),
            "short": base[:40],
            "magic": b"\x7fELG" + base[4:],
            "32bit": base[:4] + b"\x01" + base[5:],
            "truncated segment": base[:-20],
        }
        for label, blob in bad.items():
            with self.subTest(label), self.assertRaises(t3.Reject):
                t3.elf_facts(blob)
        b = bytearray(base)  # program header count above the bound
        struct.pack_into("<H", b, 56, 500)
        with self.assertRaises(t3.Reject):
            t3.elf_facts(bytes(b))

    def test_tar_scan_collects_elf_scripts_and_licenses(self):
        pkg = json.dumps({"name": "demo", "version": "1.0.0", "license": "LGPL-3.0", "scripts": {"postinstall": "x"}}).encode()
        blob = gz(tar(d(ROOT), d(ROOT + "/node_modules"), d(ROOT + "/node_modules/demo"),
                      entry(ROOT + "/t3", elf_image(["libc.so.6"], interp="/lib64/ld-linux-x86-64.so.2"), mode=0o755),
                      entry(ROOT + "/node_modules/demo/package.json", pkg),
                      entry(ROOT + "/node_modules/demo/LICENSE", b"Permission is hereby granted, free of charge, to any person"),
                      entry(ROOT + "/node_modules/demo/run.sh", b"#!/usr/bin/env -S node --x\nbody", mode=0o755)))
        r = scan_bytes(blob)
        self.assertEqual(list(r.elf), [ROOT + "/t3"])
        self.assertEqual(r.scripts[ROOT + "/node_modules/demo/run.sh"], "#!/usr/bin/env -S node --x")
        self.assertEqual(t3.interpreter_of("#!/usr/bin/env -S node --x"), "node")
        self.assertEqual(t3.interpreter_of("#! /bin/sh"), "/bin/sh")
        self.assertEqual(r.licenses[ROOT + "/node_modules/demo/LICENSE"]["markers"], ["mit"])
        ev = t3.license_evidence(r)
        self.assertEqual(ev["copyleft_declared"], ["demo@1.0.0"])
        self.assertEqual(ev["lifecycle_scripts_declared"], ["demo@1.0.0:postinstall"])
        self.assertEqual(ev["product_root_license_files"], [])
        self.assertIn("Not a license determination", ev["statement"])


# ---------------------------------------------------------------- plan comparison

class Plan(unittest.TestCase):
    PLAN = {"arch": "amd64", "target": [{"name": n, "version": v} for n, v in
            (("libc6", "2.41-12+deb13u6"), ("libgcc-s1", "14.2.0-19"), ("libstdc++6", "14.2.0-19"), ("python3", "3.13.5-1"))]}

    def result(self, **files):
        r = t3.Scan()
        for name, blob in files.items():
            r.elf[f"{ROOT}/{name}"] = t3.elf_facts(blob)
        return r

    def test_provided_unmet_shipped_and_glibc(self):
        r = self.result(**{
            "t3": elf_image(["libc.so.6", "libgcc_s.so.1", "libshipped.so.1"], glibc=["GLIBC_2.34"], interp="/lib64/ld-linux-x86-64.so.2"),
            "lib/libshipped.so.1": elf_image(["libc.so.6"], soname="libshipped.so.1"),
            "x/libvk.so": elf_image(["libvulkan.so.1", "libmystery.so.9"]),
            "newer.node": elf_image(["libc.so.6"], glibc=["GLIBC_2.99"]),
            "musl/k.node": elf_image(["libc.musl-x86_64.so.1"]),
        })
        c = t3.compare_plan(r, self.PLAN)
        self.assertEqual(c["unmet_in_plan"], {"libmystery.so.9": ["unknown"], "libvulkan.so.1": ["libvulkan1"]})
        self.assertEqual(c["files_with_unmet"], {f"{ROOT}/x/libvk.so": ["libmystery.so.9", "libvulkan.so.1"]})
        self.assertEqual(c["glibc_requirement_exceeds_plan"], [f"{ROOT}/newer.node"])
        self.assertEqual(c["musl_files_not_for_debian"], [f"{ROOT}/musl/k.node"])
        self.assertEqual(c["needed_by_soname"]["libshipped.so.1"], "archive")
        self.assertEqual((c["glibc_max_required"], c["libc6"]), ("2.99", "2.41-12+deb13u6"))
        self.assertEqual(c["plan_has"], ["python3"])

    def test_plan_pin(self):
        if not t3.PLAN_PATH.exists():
            self.skipTest("builder8 plan absent")
        self.assertEqual(len(t3.read_plan()["target"]), 111)
        SCRATCH.mkdir(exist_ok=True)
        tampered = SCRATCH / f"plan-{os.getpid()}.json"
        try:
            tampered.write_bytes(t3.PLAN_PATH.read_bytes().replace(b"libc6", b"libc7", 1))
            with self.assertRaisesRegex(t3.Reject, "pinned"):
                t3.read_plan(tampered)
        finally:
            tampered.unlink(missing_ok=True)


# ---------------------------------------------------------------- source identity API

class Api(unittest.TestCase):
    def setUp(self):
        SCRATCH.mkdir(exist_ok=True)
        self.path = SCRATCH / f"src-{os.getpid()}.bin"
        self.path.write_bytes(b"original-bytes" * 1000)
        self.size, self.digest = self.path.stat().st_size, sha(self.path.read_bytes())

    def tearDown(self):
        self.path.unlink(missing_ok=True)

    def test_identify_path_and_stream(self):
        want = t3.Identity(self.size, self.digest)
        self.assertEqual(t3.identify(self.path), want)
        self.assertEqual(t3.identify(io.BytesIO(self.path.read_bytes())), want)
        self.assertEqual(want.size, self.size)

    def test_before_after_attachment(self):
        before = t3.snapshot(self.path)
        self.assertEqual(t3.check_unchanged(before, self.path).identity, before.identity)
        original = self.path.stat()
        self.path.write_bytes(b"X" + self.path.read_bytes()[1:])  # same size, new bytes
        os.utime(self.path, ns=(original.st_atime_ns, original.st_mtime_ns))  # even with the old mtime restored
        with self.assertRaisesRegex(t3.Reject, "bytes changed"):
            t3.check_unchanged(before, self.path)
        self.path.write_bytes(b"short")
        with self.assertRaises(t3.Reject):
            t3.check_unchanged(before, self.path)

    def test_metadata_only_change_is_flagged(self):
        before = t3.snapshot(self.path)
        st = self.path.stat()
        os.utime(self.path, ns=(st.st_atime_ns, st.st_mtime_ns + 5_000_000_000))
        with self.assertRaisesRegex(t3.Reject, "metadata"):
            t3.check_unchanged(before, self.path)

    def test_source_kinds_refused(self):
        with self.assertRaises(t3.Reject):
            t3.identify(SCRATCH)  # a directory
        link = SCRATCH / f"link-{os.getpid()}"
        try:
            try:
                os.symlink(self.path, link)
            except (OSError, NotImplementedError):
                self.skipTest("symlink creation not permitted")
            with self.assertRaises(t3.Reject):
                t3.identify(link)
        finally:
            if os.path.lexists(link):
                os.unlink(link)
        with mock.patch.object(t3, "MAX_ARCHIVE", 10), self.assertRaises(t3.Reject):
            t3.identify(self.path)
        with self.assertRaises(FileNotFoundError):
            t3.identify(SCRATCH / "absent.bin")

    def test_stream_check_and_iter_verified(self):
        blob = self.path.read_bytes()
        chk = t3.StreamCheck(len(blob), sha(blob))
        for i in range(0, len(blob), 4096):
            chk.update(blob[i:i + 4096])
        self.assertEqual(chk.finish(), t3.Identity(len(blob), sha(blob)))
        short = t3.StreamCheck(len(blob), sha(blob))
        short.update(blob[:-1])
        with self.assertRaises(t3.Reject):
            short.finish()
        longer = t3.StreamCheck(len(blob), sha(blob))
        with self.assertRaises(t3.Reject):
            longer.update(blob + b"!")
        flipped = t3.StreamCheck(len(blob), sha(blob))
        flipped.update(b"Z" + blob[1:])
        with self.assertRaises(t3.Reject):
            flipped.finish()
        self.assertEqual(b"".join(t3.iter_verified(self.path, 1000, self.size, self.digest)), blob)
        with self.assertRaises(t3.Reject):  # wrong pin is detected only after the last chunk, never silently
            list(t3.iter_verified(self.path, 1000, self.size, "0" * 64))
        with self.assertRaises(t3.Reject):
            list(t3.iter_verified(self.path, 0))

    def test_validate_requires_every_pin(self):
        blob = gz(tar(d(ROOT), entry(ROOT + "/t3", b"binary", mode=0o755)))
        r = scan_bytes(blob)
        pins = dict(ARCHIVE_SIZE=len(blob), ARCHIVE_SHA256=sha(blob), T3_SHA256=sha(b"binary"), INDEX_SHA256=r.index_sha256())
        with mock.patch.multiple(t3, **pins):
            self.assertEqual(t3.validate(io.BytesIO(blob)).index_sha256(), r.index_sha256())
            for key, wrong in (("ARCHIVE_SIZE", 1), ("ARCHIVE_SHA256", "0" * 64), ("T3_SHA256", "0" * 64), ("INDEX_SHA256", "0" * 64), ("INDEX_SHA256", "")):
                with self.subTest(key), mock.patch.object(t3, key, wrong), self.assertRaises(t3.Reject):
                    t3.validate(io.BytesIO(blob))
            other = gz(tar(d(ROOT), entry(ROOT + "/t3", b"binary", mode=0o755), entry(ROOT + "/extra", b"x")))
            with self.assertRaises(t3.Reject):
                t3.validate(io.BytesIO(other))

    def test_module_is_inert(self):
        tree = ast.parse(Path(t3.__file__).read_text(encoding="utf-8"))
        imported = {a.name.split(".")[0] for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
        imported |= {n.module.split(".")[0] for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)}
        self.assertFalse(imported & {"socket", "subprocess", "http", "urllib", "ssl", "ctypes", "importlib", "tarfile", "zipfile",
                                     "shutil", "tempfile", "multiprocessing", "pickle", "winreg", "requests"}, imported)
        calls = {(n.func.attr if isinstance(n.func, ast.Attribute) else getattr(n.func, "id", "")) for n in ast.walk(tree) if isinstance(n, ast.Call)}
        self.assertFalse(calls & {"system", "popen", "exec", "eval", "extract", "extractall", "unlink", "rmdir", "rename", "chmod", "makedirs", "mkdir", "run"}, calls)
        writers = [n.lineno for n in ast.walk(tree) if isinstance(n, ast.Attribute) and n.attr == "write_bytes"]
        main = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "main")
        self.assertTrue(writers and all(main.lineno <= w <= main.end_lineno for w in writers))
        opens = [n for n in ast.walk(tree) if isinstance(n, ast.Call) and getattr(n.func, "id", "") == "open"]
        self.assertTrue(all(isinstance(c.args[1], ast.Constant) and c.args[1].value == "rb" for c in opens if len(c.args) > 1))


# ---------------------------------------------------------------- committed catalog (no original needed)

class Committed(unittest.TestCase):
    def test_files_are_pinned_sanitized_and_deterministic(self):
        index, cat = t3.INDEX_PATH.read_bytes(), t3.CATALOG_PATH.read_bytes()
        self.assertEqual(sha(index), t3.INDEX_SHA256)
        doc = json.loads(cat)
        self.assertEqual(doc["source"]["index_sha256"], t3.INDEX_SHA256)
        self.assertEqual((doc["source"]["size"], doc["source"]["sha256"]), (t3.ARCHIVE_SIZE, t3.ARCHIVE_SHA256))
        self.assertEqual(cat, t3.catalog_bytes(doc))  # sorted keys, two-space indent, ASCII, one LF
        self.assertTrue(cat.endswith(b"}\n") and b"\r" not in cat + index)
        rows = index.decode("ascii").split("\n")
        self.assertEqual(rows.pop(), "")
        self.assertEqual(len(rows), doc["source"]["index_rows"])
        self.assertEqual(rows, sorted(rows, key=lambda r: r.split("\t")[0].encode()))
        seen = set()
        for row in rows:
            path, kind, size, mode, digest = row.split("\t")
            self.assertTrue(path.startswith(t3.ROOT_DIR) and path not in seen and kind in "df" and mode in ("0755", "0644"))
            self.assertEqual(digest == "-", kind == "d")
            seen.add(path)
        for secret in ("Users", "AppData", "C:", "D:", "\\", "runner", "ianmy", "@gmail", "/mnt/"):
            self.assertNotIn(secret.encode(), cat + index, secret)

    def test_recorded_facts(self):
        doc = json.loads(t3.CATALOG_PATH.read_bytes())
        a = doc["archive"]
        self.assertEqual((a["members"], a["files"], a["directories"], a["file_bytes"]), (4698, 4412, 286, 538983982))
        self.assertEqual(set(a["modes"]), {"d0755", "f0644", "f0755"})
        self.assertEqual(doc["source"]["t3_member_sha256"], t3.T3_SHA256)
        deb = doc["debian13"]
        self.assertEqual(deb["plan_sha256"], t3.PLAN_SHA256)
        self.assertEqual(list(deb["unmet_in_plan"]), ["libvulkan.so.1"])
        self.assertEqual(deb["glibc_requirement_exceeds_plan"], [])
        self.assertEqual(deb["interpreters"], ["/lib64/ld-linux-x86-64.so.2"])
        self.assertEqual(doc["license"]["product_root_license_files"], [])
        self.assertIn("Not a license determination", doc["license"]["statement"])
        self.assertEqual(doc["guest"]["main_binary"], f"{ROOT}/t3")
        self.assertEqual(doc["elf"]["t3"]["runpath"], ["$ORIGIN/lib"])


# ---------------------------------------------------------------- the installed original

def original():
    try:
        p = t3.default_archive()
    except t3.Reject:
        return None
    return p if p.is_file() else None


@unittest.skipUnless(original(), "installed T3 payload absent")
class Original(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.path = original()
        cls.first = t3.snapshot(cls.path)
        cls.result = t3.validate(cls.path)

    def test_identity_and_unchanged(self):
        self.assertEqual(self.first.identity, t3.Identity(t3.ARCHIVE_SIZE, t3.ARCHIVE_SHA256))
        self.assertEqual(t3.check_unchanged(self.first, self.path).identity, self.first.identity)

    def test_index_and_catalog_match_committed(self):
        self.assertEqual(self.result.index_bytes(), t3.INDEX_PATH.read_bytes())
        self.assertEqual(t3.catalog_bytes(t3.catalog(self.result)), t3.CATALOG_PATH.read_bytes())

    def test_independent_tarfile_cross_check(self):
        """stdlib tarfile and its own hashing, no code shared with the verifier's reader."""
        import tarfile
        rows = []
        with open(self.path, "rb") as raw, gzip.GzipFile(fileobj=raw) as z, tarfile.open(fileobj=z, mode="r|") as tf:
            for m in tf:
                self.assertTrue(m.isreg() or m.isdir())
                self.assertFalse(m.pax_headers or m.issparse())
                if m.isdir():
                    rows.append((m.name, "d", 0, m.mode, "-"))
                else:
                    h, f = hashlib.sha256(), tf.extractfile(m)
                    while b := f.read(1 << 20):
                        h.update(b)
                    rows.append((m.name, "f", m.size, m.mode, h.hexdigest()))
        text = "".join(f"{p}\t{k}\t{s}\t{mo:04o}\t{h}\n" for p, k, s, mo, h in sorted(rows, key=lambda r: r[0].encode())).encode()
        self.assertEqual(sha(text), t3.INDEX_SHA256)
        self.assertEqual(text, self.result.index_bytes())

    def test_headline_facts(self):
        r = self.result
        t3row = [e for e in r.entries if e[0] == f"{ROOT}/t3"][0]
        self.assertEqual((t3row[2], t3row[3], t3row[4]), (170626673, 0o755, t3.T3_SHA256))
        self.assertEqual(len(r.entries), 4698)
        self.assertEqual({e[0].split("/")[1] for e in r.entries if e[0].count("/")}, {"client", "lib", "node_modules", "resource-monitor", "t3"})
        self.assertEqual(len(r.elf), 33)
        self.assertEqual(r.elf[f"{ROOT}/t3"]["interpreter"], "/lib64/ld-linux-x86-64.so.2")
        self.assertEqual(r.owners, {(1001, 1001)})
        self.assertEqual(sorted(p for p, f in r.elf.items() if "libc.musl-x86_64.so.1" in f["needed"]),
                         [f"{ROOT}/node_modules/@koromix/koffi-linux-x64/musl_x64/koffi.node",
                          f"{ROOT}/node_modules/@yuuang/ffi-rs-linux-x64-musl/ffi-rs.linux-x64-musl.node"])

    def test_plan_comparison_against_original(self):
        if not t3.PLAN_PATH.exists():
            self.skipTest("builder8 plan absent")
        c = t3.compare_plan(self.result)
        self.assertEqual(c["glibc_max_required"], "2.34")
        self.assertEqual(sorted(c["unmet_in_plan"]), ["libvulkan.so.1"])
        self.assertEqual(len(c["musl_files_not_for_debian"]), 2)
        self.assertEqual(c["symbol_ceilings"]["required"]["GLIBCXX"], "3.4.22")

    def test_mutation_is_detected_in_a_streamed_copy(self):
        """Flip one byte of a streamed copy in memory: the stream check must refuse it."""
        chk = t3.StreamCheck()
        with open(self.path, "rb") as f:
            blob = f.read(1 << 20)
            chk.update(bytes([blob[0] ^ 1]) + blob[1:])
            while blob := f.read(1 << 20):
                chk.update(blob)
        with self.assertRaises(t3.Reject):
            chk.finish()


if __name__ == "__main__":
    t3.guard()
    unittest.main(verbosity=1)
