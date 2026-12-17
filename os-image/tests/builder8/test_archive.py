"""Builder8 archive tests. Inert dummy directories and in-memory sinks only: no boot, mknod, device,
network, privilege or package execution. Symlink, hardlink and fifo cases need a POSIX filesystem."""
import contextlib
import errno
import gzip
import hashlib
import io
import os
from pathlib import Path
import re
import shutil
import stat
import sys
import tempfile
import types
import unittest
from unittest import mock

HERE = Path(__file__).resolve().parent
SOURCE = (HERE / "archive.py").read_text(encoding="ascii")
A = types.ModuleType("b8_archive_under_test")
exec(compile(SOURCE, str(HERE / "archive.py"), "exec"), A.__dict__)
POSIX = os.name == "posix"
KERNEL = "6.12.121+deb13-amd64"
NOPLAN = object()
HEX = re.compile(r"[0-9a-f]{64}")


def sha(b):
    return hashlib.sha256(b).hexdigest()


def kernel_blob(n=4096):
    b = bytearray(os.urandom(n))
    b[0x1FE:0x200] = b"\x55\xaa"
    b[0x202:0x206] = b"HdrS"
    return bytes(b)


def put(root, rel, data=b"", mode=0o644):
    p = root / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(data)
    if POSIX:
        p.chmod(mode)
    return p


def make_root(base, kernel=None):
    """A small believable Debian-shaped root, plus junk that must not be exported."""
    root = Path(base) / "root"
    for d in ("dev", "sys", "proc", "run", "tmp", "boot", "etc", "usr/lib/systemd", "usr/bin", "var/log",
              "var/cache/apt", "var/tmp", "var/lib/dpkg", "root"):
        (root / d).mkdir(parents=True)
    kernel = kernel or kernel_blob()
    put(root, "boot/vmlinuz-" + KERNEL, kernel)
    put(root, "boot/config-" + KERNEL, b"CONFIG_RD_GZIP=y\n")
    put(root, "usr/lib/systemd/systemd", b"\x7fELF" + b"\0" * 60, 0o755)
    put(root, "usr/bin/su", b"su" * 100, 0o4755)
    put(root, "usr/bin/empty", b"", 0o644)
    put(root, "usr/bin/odd", b"x" * 5, 0o640)           # data padding
    put(root, "etc/passwd", b"root:x:0:0:root:/root:/bin/bash\n")
    put(root, "etc/shadow", b"root:*:19000:0:99999:7:::\ndaemon:!:19000::::::\n", 0o640)
    put(root, "etc/machine-id", b"", 0o444)
    put(root, "var/lib/dpkg/status", b"Package: x\n")
    # exported empty: contents of these must vanish
    put(root, "tmp/junk", b"junk")
    put(root, "dev/sda", b"not a node")
    put(root, "var/log/dpkg.log", b"log")
    put(root, "var/cache/apt/pkg.deb", b"deb")
    put(root, "run/seed", b"run")
    if POSIX:
        os.symlink("usr/lib", root / "lib")
        os.symlink("usr/bin", root / "bin")
        os.symlink("/etc/missing", root / "etc/dangling")
        os.link(root / "usr/bin/odd", root / "usr/bin/odd2")
        os.link(root / "usr/bin/odd", root / "usr/bin/odd3")
        os.link(root / "usr/bin/su", root / "var/lib/dpkg/su-hard")
    else:
        put(root, "lib/systemd/systemd", b"\x7fELF" + b"\0" * 60, 0o755)
    plan = dict(kernel=KERNEL, payload={"/boot/vmlinuz-" + KERNEL: dict(package="linux-image", size=len(kernel),
                                                                        sha256=sha(kernel))})
    return root, plan, kernel


def run(root, plan, stream=None):
    stream = stream if stream is not None else io.BytesIO()
    return A.b8_archive(root, plan, stream), stream


# ---- independent newc parser: written from the kernel's initramfs format notes, shares nothing with archive.py
def parse(blob):
    """Strict reader. Returns the list of members; applies the kernel's rules for hardlinks and trailer."""
    pos, out, trailer = 0, [], False
    while pos < len(blob):
        assert not trailer, "data after trailer"
        assert pos % 4 == 0 and blob[pos:pos + 6] == b"070701", "bad magic at %d" % pos
        raw = blob[pos + 6:pos + 110]
        assert len(raw) == 104 and re.fullmatch(rb"[0-9A-F]{104}", raw), "bad header"
        v = [int(raw[i:i + 8], 16) for i in range(0, 104, 8)]
        ino, mode, uid, gid, nlink, mtime, size, dmaj, dmin, rmaj, rmin, nsize, check = v
        assert check == 0 and (dmaj, dmin) == (0, 0)
        name = blob[pos + 110:pos + 110 + nsize]
        assert len(name) == nsize and name.endswith(b"\0") and b"\0" not in name[:-1]
        pos += 110 + nsize
        pos += -pos % 4
        data = blob[pos:pos + size]
        assert len(data) == size, "truncated data"
        pos += size
        pos += -pos % 4
        assert pos <= len(blob), "truncated padding"
        name = name[:-1]
        if name == b"TRAILER!!!":
            trailer = True
            continue
        out.append(dict(name=name.decode("utf-8"), ino=ino, mode=mode, uid=uid, gid=gid, nlink=nlink,
                        mtime=mtime, size=size, data=data, rdev=(rmaj, rmin)))
    assert trailer, "no trailer"
    return out


def unpack(members):
    """Simulate the kernel: dict name -> dict(type, mode, uid, gid, data/target). Hardlinks via (ino) when nlink>1;
    the kernel creates the file at the first link, links later ones, writes data wherever it appears."""
    tree, links = {}, {}
    for m in members:
        kind = stat.S_IFMT(m["mode"])
        n = m["name"]
        assert n == "." or (not n.startswith("/") and ".." not in n.split("/")), n
        if n != ".":
            assert os.path.dirname(n) in ("",) or tree.get(os.path.dirname(n), {}).get("type") == "dir", \
                "parent missing before " + n
        assert n not in tree, "duplicate " + n
        ent = dict(type={stat.S_IFDIR: "dir", stat.S_IFREG: "file", stat.S_IFLNK: "link",
                         stat.S_IFCHR: "chr"}[kind], mode=stat.S_IMODE(m["mode"]), uid=m["uid"], gid=m["gid"],
                   rdev=m["rdev"], mtime=m["mtime"], data=m["data"])
        if kind == stat.S_IFREG and m["nlink"] > 1:
            if m["ino"] in links:
                ent = links[m["ino"]]                      # same inode object
                if m["data"]:
                    ent["data"] = m["data"]
            else:
                links[m["ino"]] = ent
        else:
            assert m["nlink"] in (1, 2), "unexpected nlink " + n
        tree[n] = ent
    return tree


def decode(stream):
    raw = stream.getvalue()
    return raw


class Base(unittest.TestCase):
    def setUp(self):
        if not POSIX:
            self.skipTest("modes, links and ownership need a POSIX filesystem; run under WSL")
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root, self.plan, self.kernel = make_root(self.tmp.name)

    def snapshot(self):
        rows = []
        for dirpath, dirs, files in os.walk(self.root):
            for n in dirs + files:
                p = os.path.join(dirpath, n)
                st = os.lstat(p)
                rows.append((p, st.st_mode, st.st_size, st.st_mtime_ns, st.st_uid, st.st_nlink))
        return sorted(rows)


class RoundTrip(Base):
    def test_layout_and_result(self):
        before = self.snapshot()
        res, stream = run(self.root, self.plan)
        raw = stream.getvalue()
        self.assertEqual(self.snapshot(), before, "root was changed")
        self.assertEqual(set(res), {"kernel_bytes", "kernel_sha256", "initrd_bytes", "initrd_sha256",
                                    "newc_bytes", "newc_sha256", "entries"})
        self.assertTrue(all(type(res[k]) is int for k in ("kernel_bytes", "initrd_bytes", "newc_bytes", "entries")))
        for k in ("kernel_sha256", "initrd_sha256", "newc_sha256"):
            self.assertRegex(res[k], HEX)
        self.assertEqual(raw[:res["kernel_bytes"]], self.kernel)
        self.assertEqual(res["kernel_sha256"], sha(self.kernel))
        initrd = raw[res["kernel_bytes"]:]
        self.assertEqual(len(raw), res["kernel_bytes"] + res["initrd_bytes"])      # no header, no padding
        self.assertEqual(sha(initrd), res["initrd_sha256"])
        newc = gzip.decompress(initrd)                                              # stdlib checks CRC and size
        self.assertEqual((len(newc), sha(newc)), (res["newc_bytes"], res["newc_sha256"]))
        self.assertEqual(len(newc) % 4, 0)
        members = parse(newc)
        self.assertEqual(len(members), res["entries"])
        self.assertEqual(members[0]["name"], ".")
        self.assertEqual(initrd[:4], b"\x1f\x8b\x08\x00")
        self.assertEqual(initrd[4:10], b"\0\0\0\0\0\x03")                           # mtime 0, platform independent

    def test_tree_matches_source(self):
        res, stream = run(self.root, self.plan)
        tree = unpack(parse(gzip.decompress(stream.getvalue()[res["kernel_bytes"]:])))
        pruned = ("dev", "sys", "proc", "run", "tmp", "var/log", "var/cache", "var/tmp")
        expect = {".": self.root}
        for dirpath, dirs, files in os.walk(self.root):
            rel = os.path.relpath(dirpath, self.root).replace("\\", "/")
            inside = rel != "." and any(rel == p or rel.startswith(p + "/") for p in pruned)
            if inside:
                dirs[:] = []
                continue
            for n in dirs + files:
                expect[(rel + "/" + n) if rel != "." else n] = Path(dirpath) / n
        got = set(tree) - {"init", "dev/console", "dev/null"}
        self.assertEqual(got, set(expect))
        for name, path in expect.items():
            st, ent = os.lstat(path), tree[name]
            self.assertEqual(ent["mode"], stat.S_IMODE(st.st_mode) if POSIX or ent["type"] == "dir" else ent["mode"], name)
            self.assertEqual((ent["uid"], ent["gid"]), (st.st_uid, st.st_gid), name)
            if stat.S_ISREG(st.st_mode):
                self.assertEqual((ent["type"], ent["data"]), ("file", path.read_bytes()), name)
            elif stat.S_ISLNK(st.st_mode):
                self.assertEqual((ent["type"], ent["data"]), ("link", os.readlink(path).encode()), name)
            else:
                self.assertEqual((ent["type"], ent["data"]), ("dir", b""), name)
        for gone in ("tmp/junk", "dev/sda", "var/log/dpkg.log", "var/cache/apt/pkg.deb", "run/seed"):
            self.assertNotIn(gone, tree)
        for kept in ("dev", "sys", "proc", "run", "tmp", "var/log", "var/cache", "var/tmp"):
            self.assertEqual(tree[kept]["type"], "dir")

    def test_init_and_nodes(self):
        res, stream = run(self.root, self.plan)
        members = {m["name"]: m for m in parse(gzip.decompress(stream.getvalue()[res["kernel_bytes"]:]))}
        init = members["init"]
        self.assertEqual((init["mode"], init["data"], init["uid"], init["gid"], init["mtime"]),
                         (0o120777, b"/lib/systemd/systemd", 0, 0, 0))
        con, null = members["dev/console"], members["dev/null"]
        self.assertEqual((con["mode"], con["rdev"], con["uid"], con["gid"]), (0o20600, (5, 1), 0, 0))
        self.assertEqual((null["mode"], null["rdev"]), (0o20666, (1, 3)))
        self.assertEqual(sorted(n for n in members if n.startswith("dev")), ["dev", "dev/console", "dev/null"])

    @unittest.skipUnless(POSIX, "needs links")
    def test_special_bits_links_and_hardlinks(self):
        res, stream = run(self.root, self.plan)
        members = parse(gzip.decompress(stream.getvalue()[res["kernel_bytes"]:]))
        by = {m["name"]: m for m in members}
        self.assertEqual(by["usr/bin/su"]["mode"], 0o104755)                       # setuid kept
        self.assertEqual((by["bin"]["mode"], by["bin"]["data"]), (0o120777, b"usr/bin"))   # directory link kept
        self.assertEqual(by["etc/dangling"]["data"], b"/etc/missing")              # dangling, never resolved
        trio = [by["usr/bin/odd"], by["usr/bin/odd2"], by["usr/bin/odd3"]]
        self.assertEqual(len({m["ino"] for m in trio}), 1)
        self.assertEqual({m["nlink"] for m in trio}, {3})
        self.assertEqual([m["size"] for m in trio], [0, 0, 5])                      # data rides the last link
        pair = [by["usr/bin/su"], by["var/lib/dpkg/su-hard"]]
        self.assertEqual(len({m["ino"] for m in pair}), 1)
        self.assertNotEqual(by["usr/bin/odd"]["ino"], by["usr/bin/su"]["ino"])
        tree = unpack(members)
        self.assertIs(tree["usr/bin/odd"], tree["usr/bin/odd3"])
        self.assertEqual(tree["usr/bin/odd2"]["data"], b"xxxxx")
        # the kernel is both exported and archived under /boot, unchanged
        self.assertEqual(by["boot/vmlinuz-" + KERNEL]["data"], self.kernel)

    def test_deterministic_and_order(self):
        a, s1 = run(self.root, self.plan)
        b, s2 = run(self.root, self.plan)
        self.assertEqual(a, b)
        self.assertEqual(s1.getvalue(), s2.getvalue())
        names = [m["name"] for m in parse(gzip.decompress(s1.getvalue()[a["kernel_bytes"]:]))]
        self.assertEqual(names[1:], sorted(names[1:], key=lambda n: n.encode().split(b"/")))

    def test_symlink_not_followed(self):
        outside = Path(self.tmp.name) / "outside"
        outside.mkdir()
        (outside / "secret.txt").write_bytes(b"HOST-SECRET")
        if not POSIX:
            self.skipTest("needs symlinks")
        os.symlink(outside, self.root / "usr/escape")
        os.symlink(outside / "secret.txt", self.root / "usr/escape-file")
        res, stream = run(self.root, self.plan)
        newc = gzip.decompress(stream.getvalue()[res["kernel_bytes"]:])
        self.assertNotIn(b"HOST-SECRET", newc)
        tree = unpack(parse(newc))
        self.assertEqual(tree["usr/escape"]["type"], "link")
        self.assertNotIn("usr/escape/secret.txt", tree)

    def test_short_writes_and_flush(self):
        class Slow(io.BytesIO):
            def write(self, b):
                return super().write(bytes(b)[:7])
        ref, s1 = run(self.root, self.plan)
        slow = Slow()
        res, _ = run(self.root, self.plan, slow)
        self.assertEqual(res, ref)
        self.assertEqual(slow.getvalue(), s1.getvalue())

    def test_writes_at_zero_into_prezeroed_sink(self):
        sink = io.BytesIO(b"\0" * (512 << 20)) if False else io.BytesIO(b"\xAA" * 4096)
        sink.seek(1000)                                                  # caller position is ignored
        res, _ = run(self.root, self.plan, sink)
        self.assertEqual(sink.getvalue()[:res["kernel_bytes"]], self.kernel)

    @unittest.skipUnless(POSIX, "needs ownership")
    def test_root_ownership_retained_not_invented(self):
        real = os.lstat

        def fake(path, *a, **k):
            st = real(path, *a, **k)
            ns = types.SimpleNamespace(**{n: getattr(st, n) for n in dir(st) if n.startswith("st_")})
            ns.st_uid, ns.st_gid = (0, 0) if not str(path).endswith("odd") else (1234, 4321)
            return ns
        with mock.patch.object(A, "B8_LSTAT", fake):
            res, stream = run(self.root, self.plan)
        members = {m["name"]: m for m in parse(gzip.decompress(stream.getvalue()[res["kernel_bytes"]:]))}
        self.assertEqual({(m["uid"], m["gid"]) for n, m in members.items() if n != "usr/bin/odd"}, {(0, 0)})
        self.assertEqual((members["usr/bin/odd"]["uid"], members["usr/bin/odd"]["gid"]), (1234, 4321))

    def test_namespace_injection(self):
        ns = {"__name__": "injected"}
        base = (HERE.parent / "builder7" / "guest.py").read_text(encoding="ascii")
        exec(compile(base, "<guest>", "exec"), ns)
        before = dict(ns)
        exec(compile(SOURCE, "<archive>", "exec"), ns)
        for k, v in before.items():
            if not k.startswith("__"):
                self.assertIs(ns[k], v, "archive.py rebound " + k)
        added = {k for k in ns if k not in before and not k.startswith("__")}
        self.assertTrue(all(k.startswith(("b8_", "B8")) for k in added - {"struct", "zlib"}), added)
        SOURCE.encode("ascii")


class Constants(unittest.TestCase):
    def test_constants(self):
        self.assertEqual((A.B8_NEWC_MAX, A.B8_GZ_MAX, A.B8_KERNEL_MAX), (1 << 30, 480 << 20, 32 << 20))
        self.assertLessEqual(A.B8_KERNEL_MAX + A.B8_GZ_MAX, 512 << 20)
        SOURCE.encode("ascii")


class Limits(Base):
    def fails_clean(self, code, **patches):
        stream = io.BytesIO()
        with mock.patch.multiple(A, **patches):
            with self.assertRaises(A.B8Error) as cm:
                A.b8_archive(self.root, self.plan, stream)
        self.assertEqual(str(cm.exception), code)
        return stream

    def test_newc_limit_refused_before_any_write(self):
        s = self.fails_clean("b8 newc limit", B8_NEWC_MAX=2000)
        self.assertEqual(s.getvalue(), b"")

    def test_newc_limit_exact_edge(self):
        res, _ = run(self.root, self.plan)
        with mock.patch.object(A, "B8_NEWC_MAX", res["newc_bytes"] + 1):
            run(self.root, self.plan)                       # strictly below the cap is fine
        s = self.fails_clean("b8 newc limit", B8_NEWC_MAX=res["newc_bytes"])
        self.assertEqual(s.getvalue(), b"")

    def test_compressed_limit_enforced_while_writing(self):
        put(self.root, "usr/bin/random", os.urandom(300000))
        self.fails_clean("b8 compressed limit", B8_GZ_MAX=100000)

    def test_kernel_limit(self):
        s = self.fails_clean("b8 kernel file", B8_KERNEL_MAX=len(self.kernel))   # not below the cap
        self.assertEqual(s.getvalue(), b"")

    def test_entry_limit(self):
        self.fails_clean("b8 entry limit", B8_MAX_ENTRIES=10)

    def test_depth_limit(self):
        self.fails_clean("b8 tree too deep", B8_MAX_DEPTH=2)

    def test_total_never_exceeds_sink(self):
        class Sink(io.BytesIO):
            cap = 0

            def write(self, b):
                if self.tell() + len(b) > self.cap:
                    raise OSError(errno.ENOSPC, "full")
                return super().write(b)
        res, _ = run(self.root, self.plan)
        sink = Sink()
        sink.cap = res["kernel_bytes"] + res["initrd_bytes"]
        run(self.root, self.plan, sink)                     # exactly fits
        small = Sink()
        small.cap = sink.cap - 1
        with self.assertRaises(OSError):
            run(self.root, self.plan, small)

    def test_sparse_file_is_bounded_by_size_budget(self):
        if not POSIX:
            self.skipTest("needs sparse files")
        with open(self.root / "usr/bin/hole", "wb") as f:
            f.truncate(3 << 20)
        with mock.patch.object(A, "B8_NEWC_MAX", 1 << 20):
            with self.assertRaisesRegex(A.B8Error, "newc limit"):
                A.b8_archive(self.root, self.plan, io.BytesIO())
        res, stream = run(self.root, self.plan)             # read as logical zeros, same bytes
        self.assertIn(b"\0" * 4096, gzip.decompress(stream.getvalue()[res["kernel_bytes"]:]))

    def test_bad_sinks(self):
        for sink, code in ((object(), "b8 stream"),):
            with self.assertRaisesRegex(A.B8Error, code):
                A.b8_archive(self.root, self.plan, sink)

        class Stuck(io.BytesIO):
            def write(self, b):
                return 0
        with self.assertRaisesRegex(A.B8Error, "short write"):
            A.b8_archive(self.root, self.plan, Stuck())

        class Readonly(io.BytesIO):
            def writable(self):
                return False
        with self.assertRaisesRegex(A.B8Error, "b8 stream"):
            A.b8_archive(self.root, self.plan, Readonly())

        class Lies(io.BytesIO):
            def tell(self):
                return 1
        with self.assertRaisesRegex(A.B8Error, "position"):
            A.b8_archive(self.root, self.plan, Lies())


class Malformed(Base):
    def bad(self, code, root=None, plan=NOPLAN, **patches):
        stream = io.BytesIO()
        with (mock.patch.multiple(A, **patches) if patches else contextlib.nullcontext()):
            with self.assertRaises(A.B8Error) as cm:
                A.b8_archive(root or self.root, self.plan if plan is NOPLAN else plan, stream)
        self.assertEqual(str(cm.exception), code)
        self.assertEqual(stream.getvalue(), b"", "policy failure must precede any write")

    def test_plan(self):
        for plan in (None, [], {}, dict(kernel=1), dict(kernel="../x", payload={}), dict(kernel=KERNEL),
                     dict(kernel=KERNEL, payload=[]), dict(kernel=KERNEL, payload={})):
            self.bad("b8 plan kernel" if not (isinstance(plan, dict) and plan.get("kernel") == KERNEL)
                     else "b8 plan kernel hash", plan=plan)
        key = "/boot/vmlinuz-" + KERNEL
        for digest in (sha(self.kernel).upper(), sha(self.kernel)[:63], "", 5, None):
            self.bad("b8 plan kernel hash", plan=dict(kernel=KERNEL, payload={key: dict(sha256=digest)}))
        self.bad("b8 plan kernel size", plan=dict(kernel=KERNEL, payload={key: dict(sha256=sha(self.kernel), size="9")}))
        self.bad("b8 kernel size", plan=dict(kernel=KERNEL, payload={key: dict(sha256=sha(self.kernel), size=1)}))

    def test_kernel_checks(self):
        key = "/boot/vmlinuz-" + KERNEL
        self.bad("b8 kernel hash", plan=dict(kernel=KERNEL, payload={key: dict(sha256=sha(b"other"))}))
        bad = bytearray(self.kernel)
        bad[0x202] = 0
        (self.root / ("boot/vmlinuz-" + KERNEL)).write_bytes(bytes(bad))
        self.bad("b8 kernel signature", plan=dict(kernel=KERNEL, payload={key: dict(sha256=sha(bytes(bad)))}))
        os.remove(self.root / ("boot/vmlinuz-" + KERNEL))
        self.bad("b8 kernel file")

    @unittest.skipUnless(POSIX, "needs symlinks")
    def test_kernel_symlink_rejected(self):
        k = self.root / ("boot/vmlinuz-" + KERNEL)
        real = self.root / "boot/real"
        k.rename(real)
        os.symlink("real", k)
        self.bad("b8 kernel file")

    def test_root_argument(self):
        self.bad("b8 root path", root=str(self.root))
        self.bad("b8 root path", root=Path("relative"))
        self.bad("b8 root not a directory", root=self.root / "etc/passwd")

    @unittest.skipUnless(POSIX, "needs symlinks")
    def test_system_dirs_must_be_real(self):
        shutil.rmtree(self.root / "tmp")
        os.symlink("/var/tmp", self.root / "tmp")
        self.bad("b8 missing system dir")
        os.remove(self.root / "tmp")
        self.bad("b8 missing system dir")

    def test_init_conflict(self):
        put(self.root, "init", b"#!/bin/sh\n", 0o755)
        self.bad("b8 init already exists")

    def test_systemd_must_exist(self):
        os.remove(self.root / "usr/lib/systemd/systemd")
        self.bad("b8 systemd missing")

    def test_secrets_rejected(self):
        cases = {"etc/ssh/ssh_host_ed25519_key": b"k", "var/lib/systemd/random-seed": b"s",
                 "root/.ssh/id_ed25519": b"k", "root/.bash_history": b"ls", "etc/ssl/private/x.pem": b"k",
                 "var/lib/systemd/credential.secret": b"k", "home/u/.gnupg/pubring.kbx": b"k"}
        keep = {p for p in self.root.rglob("*") if p.is_dir()} | {self.root}
        for rel, data in cases.items():
            put(self.root, rel, data)
            self.bad("b8 secret path")
            p = self.root / rel
            p.unlink()
            while not any(p.parent.iterdir()) and p.parent not in keep:
                p = p.parent
                p.rmdir()
        put(self.root, "etc/ssh/ssh_host_ed25519_key.pub", b"public ok")   # public halves are allowed
        run(self.root, self.plan)

    def test_credentials_rejected(self):
        shadow = self.root / "etc/shadow"
        shadow.write_bytes(b"root:$y$j9T$abc$def:19000:0:99999:7:::\n")
        self.bad("b8 account credential")
        shadow.write_bytes(b"root::19000:0:99999:7:::\n")                  # empty password is a login too
        self.bad("b8 account credential")
        shadow.write_bytes(b"root:*:19000:0:99999:7:::\n")
        (self.root / "etc/passwd").write_bytes(b"root:$1$hash:0:0::/root:/bin/sh\n")
        self.bad("b8 account credential")
        (self.root / "etc/passwd").write_bytes(b"root:x:0:0::/root:/bin/sh\n")
        # Mutate only the temporary fixture, which starts with the shipped read-only mode.
        (self.root / "etc/machine-id").chmod(0o644)
        (self.root / "etc/machine-id").write_bytes(b"0123456789abcdef0123456789abcdef\n")
        self.bad("b8 machine-id set")
        (self.root / "etc/machine-id").write_bytes(b"uninitialized\n")
        run(self.root, self.plan)

    @unittest.skipUnless(POSIX, "needs mkfifo and sockets")
    def test_special_files_never_opened(self):
        os.mkfifo(self.root / "usr/pipe")                                   # open() would block forever
        self.bad("b8 special file")
        os.remove(self.root / "usr/pipe")
        import socket
        s = socket.socket(socket.AF_UNIX)
        self.addCleanup(s.close)
        s.bind(str(self.root / "usr/sock"))
        self.bad("b8 special file")

    def test_device_nodes_rejected_outside_dev(self):
        real = os.lstat

        def fake(path, *a, **k):
            st = real(path, *a, **k)
            ns = types.SimpleNamespace(**{n: getattr(st, n) for n in dir(st) if n.startswith("st_")})
            if str(path).endswith("passwd"):
                ns.st_mode = stat.S_IFCHR | 0o666
            return ns
        self.bad("b8 special file", B8_LSTAT=fake)
        # inside /dev nothing is read at all, so a real node there is dropped and replaced by the safe two
        res, stream = run(self.root, self.plan)

    @unittest.skipUnless(POSIX, "needs odd names")
    def test_names(self):
        for raw in (b"bad\xffname", b"line\nbreak", b"tab\tname"):
            p = os.path.join(os.fsencode(self.root), b"usr", raw)
            open(p, "wb").close()
            self.bad("b8 name not utf-8" if raw == b"bad\xffname" else "b8 bad name")
            os.remove(p)

    def test_mount_crossing(self):
        real = os.lstat

        def fake(path, *a, **k):
            st = real(path, *a, **k)
            ns = types.SimpleNamespace(**{n: getattr(st, n) for n in dir(st) if n.startswith("st_")})
            if str(path).endswith("passwd"):
                ns.st_dev += 1
            return ns
        self.bad("b8 mount crossing", B8_LSTAT=fake)

    def test_file_changing_between_scan_and_read(self):
        real = A.b8_chunks

        def racing(path, row):
            if row["rel"] == b"usr/bin/odd" or row["rel"] == b"usr/bin/odd3":
                with open(path, "ab") as f:
                    f.write(b"more")
            return real(path, row)
        with mock.patch.object(A, "b8_chunks", racing):
            with self.assertRaisesRegex(A.B8Error, "file changed"):
                A.b8_archive(self.root, self.plan, io.BytesIO())

    def test_size_drift_detected(self):
        real = os.lstat

        def fake(path, *a, **k):
            st = real(path, *a, **k)
            ns = types.SimpleNamespace(**{n: getattr(st, n) for n in dir(st) if n.startswith("st_")})
            if str(path).endswith("su-hard"):
                ns.st_size += 1
            return ns
        with mock.patch.object(A, "B8_LSTAT", fake):
            with self.assertRaisesRegex(A.B8Error, "file changed"):
                A.b8_archive(self.root, self.plan, io.BytesIO())

    def test_field_overflow(self):
        real = os.lstat

        def fake(path, *a, **k):
            st = real(path, *a, **k)
            ns = types.SimpleNamespace(**{n: getattr(st, n) for n in dir(st) if n.startswith("st_")})
            if str(path).endswith("passwd"):
                ns.st_uid = 1 << 32
            return ns
        with mock.patch.object(A, "B8_LSTAT", fake):
            with self.assertRaisesRegex(A.B8Error, "field overflow"):
                A.b8_archive(self.root, self.plan, io.BytesIO())


class ParserSelfCheck(unittest.TestCase):
    """The reader must itself reject bad archives, or the round-trip tests would prove nothing."""
    def test_rejects(self):
        base = Base("run")
        base.setUp()
        try:
            res, stream = run(base.root, base.plan)
            good = gzip.decompress(stream.getvalue()[res["kernel_bytes"]:])
            parse(good)
            for bad in (good[:-4], good[:-124], b"X" + good[1:], good + b"\0" * 4, good[:200] + b"g" + good[201:],
                        good.replace(b"TRAILER!!!", b"TRAILER!!?")):
                with self.assertRaises(AssertionError):
                    parse(bad)
            with self.assertRaises(Exception):
                gzip.decompress(stream.getvalue()[res["kernel_bytes"]:-1])    # damaged gzip trailer
        finally:
            base.tearDown() if hasattr(base, "tearDown") else None
            base.tmp.cleanup()


if __name__ == "__main__":
    unittest.main(verbosity=1)
