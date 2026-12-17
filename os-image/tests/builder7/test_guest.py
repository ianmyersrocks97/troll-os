"""Builder7 guest tests. Fake data only: no VM, fork, chroot, mount, mknod, exec or package execution."""
import ast
import base64
import hashlib
import io
import json
import os
from pathlib import Path
import re
import sys
import tempfile
import textwrap
import types
import unittest
from unittest import mock

HERE = Path(__file__).resolve().parent
B6 = (HERE.parent / "builder6" / "guest.py").read_text(encoding="ascii")
B7 = (HERE / "guest.py").read_text(encoding="ascii")
SEED = Path("D:/hive-work/hx-resume-20261213/integration/ledger/overseer/packets/W14-DUAL/a1/builder5/checked-seed.json")
NAMES = ["fake-%02d" % i for i in range(78)]
VERSIONS = {n: ("2:" if i == 3 else "") + "1.%d-1" % i for i, n in enumerate(NAMES)}
TOKEN, BOOT = "e" * 32, "0f5d8d4c-2b3f-4c43-9b53-1f5a4d3c2b1a"
STATE = "install ok installed"
FORBIDDEN = ("fork", "chroot", "mknod", "execve", "kill", "killpg", "unshare", "setsid", "waitpid")


def sha(b):
    return hashlib.sha256(b).hexdigest()


def namespace(**extra):
    """What the seed does: builder6 source, then builder7 source, then the seed's own B7_EXPECTED."""
    ns = {"__name__": "injected"}
    exec(compile(B6 + "\n" + B7, "<injected>", "exec"), ns)
    ns["B6_NAMES"] = sha("".join(n + "\n" for n in sorted(NAMES)).encode())
    ns["B7_EXPECTED"] = dict(VERSIONS)
    ns.update(extra)
    return types.SimpleNamespace(**ns), ns


def put(path, text):
    path.write_bytes(text.encode("ascii") if isinstance(text, str) else text)


def fake_tree(root, mutate=None):
    """A believable finished target: dpkg state, md5sums, cached archives, os-release, empty /proc and /sys."""
    mutate = mutate or (lambda *a: None)
    files = {}
    for sub in ("var/lib/dpkg/info", "var/cache/apt/archives", "usr/lib", "usr/bin", "usr/share/keyrings",
                "etc/apt", "var/log", "proc", "sys", "dev"):
        (root / sub).mkdir(parents=True, exist_ok=True)
    blocks, index = [], {}
    for name in NAMES:
        payload = ("payload of " + name).encode()
        (root / "usr/lib" / name).write_bytes(payload)
        put(root / "var/lib/dpkg/info" / (name + ".md5sums"), "%s  usr/lib/%s\n" % (hashlib.md5(payload).hexdigest(), name))
        blocks.append("Package: %s\nStatus: %s\nVersion: %s\nArchitecture: amd64\nDescription: x\n" % (
            name, STATE, VERSIONS[name]))
        deb = ("deb bytes of " + name).encode()
        fname = ("%s_%s_amd64.deb" % (name, VERSIONS[name])).replace(":", "%3a")
        (root / "var/cache/apt/archives" / fname).write_bytes(deb)
        index[name] = dict(arch="amd64", sha=sha(deb), size=len(deb), deb=fname)
    put(root / "var/lib/dpkg/status", "\n".join(blocks))
    put(root / "usr/lib/os-release", 'ID=debian\nVERSION_ID="13"\nVERSION_CODENAME=trixie\n')
    put(root / "etc/apt/sources.list", "")
    (root / "usr/share/keyrings/debian-archive-keyring.pgp").write_bytes(b"keyring")
    put(root / "var/log/bootstrap.log", "log\n")
    for tool in ("apt-get", "apt-config", "dpkg"):
        (root / "usr/bin" / tool).write_bytes(b"x")
    mutate(root, index)
    return index


def survey(root, index, ns):
    return ns.b7_survey(index, str(root))


class Shape(unittest.TestCase):
    def test_source_is_injectable(self):
        self.assertTrue(B7.isascii() and "\t" not in B7 and "HX_UNPACK" not in B7 and "HX_PY" not in B7
                        and "W14_PY" not in B7 and "\r" not in B7)
        self.assertLess(len(B7), 40000)
        tree = ast.parse(B7)
        for node in tree.body:   # definitions and constants only: nothing runs on injection
            self.assertIsInstance(node, (ast.Import, ast.ImportFrom, ast.Assign, ast.FunctionDef, ast.ClassDef, ast.Expr))
            if isinstance(node, ast.Expr):
                self.assertIsInstance(node.value, ast.Constant)   # the module docstring only
            if isinstance(node, ast.Assign):
                self.assertFalse(any(isinstance(n, ast.Call) and getattr(n.func, "id", "") not in
                                     ("frozenset", "dict", "str") for n in ast.walk(node.value)))
        body = textwrap.dedent(textwrap.indent(B6 + "\n" + B7, "    "))
        compile(body, "<NoCloud:builder7>", "exec")

    def test_user_data_budget(self):
        if not SEED.exists():
            self.skipTest("builder5 seed not present")
        base = len(json.loads(SEED.read_text())["user-data"])
        literal = len("B7_EXPECTED = {" + ",".join("'%s': '%s'" % (n, "9" * 22) for n in NAMES) + "}")
        total = base + len(textwrap.indent(B6 + B7, "    ")) + literal + 600
        self.assertLess(total, 128000, total)

    def test_no_network_or_host_reach(self):
        for word in ("socket", "urllib", "http://", "https://", "wget", "curl", "ssh", "/mnt", "subprocess",
                     "shell=True", "os.system", "popen", "eval(", "exec("):
            self.assertNotIn(word, B7, word)
        self.assertIn("execve", B7)   # only the worker, after chroot, in the fresh namespaces

    def test_commands(self):
        ns, _ = namespace()
        self.assertEqual(ns.B7_COMMAND, (
            "/usr/sbin/debootstrap", "--force-check-sig", "--keyring=/usr/share/keyrings/debian-archive-keyring.pgp",
            "--arch=amd64", "--variant=minbase", "--components=main", "trixie", "/b7/target", "file:///mirror/debian"))
        # Same flags as the proven resolver run, minus --print-debs, with a root-only target.
        self.assertEqual([a for a in ns.B6_COMMAND if a not in ("--print-debs", "/lab/builder6-target")],
                         [a for a in ns.B7_COMMAND if a != "/b7/target"])
        self.assertNotIn("--no-check-gpg", ns.B7_COMMAND)
        self.assertEqual(ns.B7_COMMAND[-1], "file:///mirror/debian")
        self.assertIn("mknod -m 600 /b7/probe/n c 1 3", ns.B7_PROBE[2])
        self.assertEqual(set(ns.B7_DEV_OK), {"null", "zero", "full", "random", "urandom", "tty", "console", "ptmx"})
        self.assertEqual(ns.B7_CLONE, 0x00020000 | 0x04000000 | 0x08000000 | 0x20000000 | 0x40000000)
        self.assertTrue(set(ns.B7_CAPS_DROP).isdisjoint({0, 1, 2, 3, 4, 5, 6, 7, 8, 18, 21, 23, 27, 29, 31}))

    def test_b6_proof_unchanged(self):
        self.assertEqual(sha(B6.encode()), "0d4fbe0b6d0e2d3e4c8c845e8d30aa4872a6313c20053541e2d845759804e36b")


class Expected(unittest.TestCase):
    def test_map(self):
        ns, _ = namespace()
        digest = ns.b7_expected()
        self.assertEqual(digest, ns.b7_pairs(VERSIONS.items()))
        self.assertEqual(digest, sha("".join("%s\0%s\n" % kv for kv in sorted(VERSIONS.items())).encode()))

    def test_rejections(self):
        for label, change in (("short", lambda d: d.pop("fake-00")), ("extra", lambda d: d.update(x="1")),
                              ("name", lambda d: (d.pop("fake-01"), d.update({"Fake-01": "1"}))),
                              ("version", lambda d: d.update({"fake-01": "bad version"})),
                              ("empty", lambda d: d.update({"fake-01": ""})),
                              ("type", lambda d: d.update({"fake-01": 1}))):
            ns, g = namespace()
            change(g["B7_EXPECTED"])
            with self.assertRaises(ns.B7Error, msg=label):
                ns.b7_expected()
        ns, g = namespace()
        del g["B7_EXPECTED"]
        with self.assertRaises(NameError):
            ns.b7_expected()
        ns, g = namespace(B7_EXPECTED=[("a", "1")])
        with self.assertRaises(ns.B7Error):
            ns.b7_expected()


MOUNTS = """22 1 253:1 / / rw,relatime shared:1 - xfs /dev/vda1 rw,attr2
23 22 0:5 / /proc rw,nosuid,nodev,noexec,relatime shared:2 - proc proc rw
24 22 0:19 / /var/tmp/with\\040space rw,nosuid,nodev - tmpfs tmpfs rw
"""


class Mounts(unittest.TestCase):
    def test_parse_and_policy(self):
        ns, _ = namespace()
        rows = ns.b7_mountinfo(MOUNTS)
        self.assertEqual([r["point"] for r in rows], ["/", "/proc", "/var/tmp/with space"])
        self.assertEqual(rows[0]["tags"], ("shared:1",))
        self.assertEqual(ns.b7_mount_policy(rows, "/var/tmp/hx-lb-tool"), "xfs")
        # a path-prefix lookalike must not match a mount
        rows2 = ns.b7_mountinfo(MOUNTS.replace("/var/tmp/with\\040space", "/var/tmp/hx"))
        self.assertEqual(ns.b7_mount_policy(rows2, "/var/tmp/hx-lb-tool"), "xfs")

    def test_rejections(self):
        ns, _ = namespace()
        for label, text in (("nodev", MOUNTS.replace("rw,relatime shared:1", "rw,nodev shared:1")),
                            ("noexec", MOUNTS.replace("rw,relatime shared:1", "rw,noexec shared:1")),
                            ("ro", MOUNTS.replace("/ rw,relatime", "/ ro,relatime")),
                            ("9p", MOUNTS + "25 22 0:30 / /srv rw - 9p host rw\n"),
                            ("virtiofs", MOUNTS + "25 22 0:30 / /srv rw - virtiofs share rw\n"),
                            ("nfs", MOUNTS + "25 22 0:30 / /srv rw - nfs4 s:/x rw\n")):
            with self.assertRaises(ns.B7Error, msg=label):
                ns.b7_mount_policy(ns.b7_mountinfo(text), "/var/tmp/hx-lb-tool")
        with self.assertRaises(ns.B7Error):
            ns.b7_mountinfo("garbage line")

    def test_layout_resources(self):
        if os.name == "nt":
            self.skipTest("POSIX mount paths")
        ns, g = namespace(b6_layout=lambda: None)
        usage = types.SimpleNamespace(free=3000000000)
        with tempfile.TemporaryDirectory() as t:
            g["B6_ROOT"] = Path(t).resolve()
            texts = {"/proc/self/mountinfo": "1 0 0:1 / / rw - xfs d rw\n", "/proc/meminfo": "MemTotal:  3900000 kB\n"}
            with mock.patch.object(Path, "read_text", lambda self, *a, **k: texts[str(self).replace("\\", "/")]), \
                    mock.patch("shutil.disk_usage", return_value=usage):
                self.assertEqual(ns.b7_layout()["mem_kb"], 3900000)
                usage.free = 1000
                with self.assertRaises(ns.B7Error):
                    ns.b7_layout()
                self.assertEqual(ns.b7_layout(final=True)["free"], 1000)
                texts["/proc/meminfo"] = "MemTotal:  2000000 kB\n"
                with self.assertRaises(ns.B7Error):
                    ns.b7_layout(final=True)


def packages(index, mutate=None):
    blocks = [b"Package: other\nVersion: 9\nArchitecture: amd64\n"]
    files = {}
    for n, v in VERSIONS.items():
        pool = "pool/main/%s/%s/%s" % (n[0], n, index[n]["deb"].replace("%3a", ""))
        blocks.append(("Package: %s\nVersion: %s\nInstalled-Size: 5\nArchitecture: %s\nFilename: %s\nSize: %d\n"
                       "SHA256: %s\nDescription: a\n Size: 77\n" % (n, v, index[n]["arch"], pool, index[n]["size"],
                                                                    index[n]["sha"])).encode())
        files["mirror/debian/" + pool] = (index[n]["size"], index[n]["sha"])
    return b"\n\n".join(blocks) + b"\n", files


class IndexRows(unittest.TestCase):
    def setUp(self):
        with tempfile.TemporaryDirectory() as t:
            self.index = fake_tree(Path(t))
        self.raw, self.files = packages(self.index)

    def test_rows(self):
        ns, _ = namespace()
        out = ns.b7_rows(self.raw, VERSIONS, self.files)
        self.assertEqual(out, self.index)
        self.assertEqual(out["fake-03"]["deb"], "fake-03_2%3a1.3-1_amd64.deb")

    def test_mutations(self):
        ns, _ = namespace()
        cases = {
            "missing": lambda r, f: (r.replace(b"Package: fake-05\n", b"Package: gone\n"), f),
            "duplicate": lambda r, f: (r + b"\n\nPackage: fake-05\nVersion: 1.5-1\nArchitecture: amd64\n", f),
            "version": lambda r, f: (r.replace(b"Version: 1.7-1", b"Version: 1.7-2"), f),
            "arch": lambda r, f: (r.replace(b"Architecture: amd64\nFilename: pool/main/f/fake-07",
                                            b"Architecture: arm64\nFilename: pool/main/f/fake-07"), f),
            "pool-sha": lambda r, f: (r, dict(f, **{k: (v[0], "0" * 64) for k, v in list(f.items())[:1]})),
            "pool-gone": lambda r, f: (r, {k: v for k, v in list(f.items())[1:]}),
            "sha-form": lambda r, f: (r.replace(b"SHA256: " + self.index["fake-09"]["sha"].encode(), b"SHA256: zz"), f),
        }
        for label, mutate in cases.items():
            raw, files = mutate(self.raw, self.files)
            with self.assertRaises(ns.B7Error, msg=label):
                ns.b7_rows(raw, VERSIONS, files)

    def test_index_pins(self):
        import lzma
        ns, g = namespace()
        with tempfile.TemporaryDirectory() as t:
            root = Path(t)
            path = root / g["B7_INDEX_PATH"]
            path.parent.mkdir(parents=True)
            path.write_bytes(lzma.compress(self.raw))
            with self.assertRaises(ns.B7Error):          # wrong xz pin
                ns.b7_index(root, VERSIONS, self.files)
            g["B7_INDEX_XZ"] = sha(path.read_bytes())
            with self.assertRaises(ns.B7Error):          # wrong decompressed pin
                ns.b7_index(root, VERSIONS, self.files)
            g["B7_INDEX"] = sha(self.raw)
            self.assertEqual(ns.b7_index(root, VERSIONS, self.files), self.index)
            bomb = lzma.compress(b"A" * 70000000)
            path.write_bytes(bomb)
            g["B7_INDEX_XZ"] = sha(bomb)
            with self.assertRaises(ns.B7Error):          # decompression is bounded, not eof
                ns.b7_index(root, VERSIONS, self.files)


class Survey(unittest.TestCase):
    def check(self, mutate=None):
        ns, _ = namespace()
        with tempfile.TemporaryDirectory() as t:
            root = Path(t)
            index = fake_tree(root, mutate)
            got = survey(root, index, ns)
            json.dumps(got)    # the real survey crosses a pipe as JSON
            return ns.b7_judge(json.loads(json.dumps(got)), VERSIONS, index)

    def test_good(self):
        bad, evidence = self.check()
        self.assertEqual(bad, {})
        self.assertEqual(evidence["md5"]["pkgs"], 78)
        self.assertEqual(evidence["installed_sha256"], namespace()[0].b7_pairs(VERSIONS.items()))
        self.assertEqual(evidence["log_bytes"], 4)

    def test_mutations(self):
        def status(fn):
            def go(root, index):
                p = root / "var/lib/dpkg/status"
                put(p, fn(p.read_bytes().decode("ascii")))
            return go

        def write(rel, text, mode="w"):
            def go(root, index):
                put(root / rel, text)
            return go

        cases = {
            "package set": status(lambda s: s.replace("Package: fake-10\n", "Package: other-10\n")),
            "package version": status(lambda s: s.replace("Version: 1.11-1", "Version: 1.11-2")),
            "package state": status(lambda s: s.replace("Status: install ok installed", "Status: install ok half-configured", 1)),
            "duplicate": status(lambda s: s + "\nPackage: fake-00\nStatus: install ok installed\nVersion: 1.0-1\nArchitecture: amd64\n"),
            "file hashes": lambda root, i: (root / "usr/lib/fake-20").write_bytes(b"tampered"),
            "file hashes missing": lambda root, i: (root / "usr/lib/fake-21").unlink(),
            "archives": lambda root, i: (root / "var/cache/apt/archives/extra.deb").write_bytes(b"x"),
            "archives hash": lambda root, i: (root / ("var/cache/apt/archives/" + i["fake-30"]["deb"])).write_bytes(b"swapped"),
            "archives other": lambda root, i: (root / "var/cache/apt/archives/notes.txt").write_bytes(b"x"),
            "device list": lambda root, i: (root / "dev/sda").write_bytes(b""),
            "device list null": lambda root, i: (root / "dev/null").write_bytes(b""),
            "residue": lambda root, i: (root / "proc/1").write_bytes(b""),
            "residue mirror": lambda root, i: (root / "mirror").mkdir(),
            "os release": write("usr/lib/os-release", 'ID=debian\nVERSION_ID="12"\nVERSION_CODENAME=bookworm\n'),
            "network source": write("etc/apt/sources.list", "deb http://deb.debian.org/debian trixie main\n"),
            "apt tools": lambda root, i: (root / "usr/bin/apt-get").unlink(),
        }
        for label, mutate in cases.items():
            bad, _ = self.check(mutate)
            self.assertTrue(bad, label)
        self.assertEqual(sorted(self.check(cases["os release"])[0]), ["os release"])
        self.assertEqual(sorted(self.check(cases["network source"])[0]), ["network source"])
        self.assertEqual(sorted(self.check(cases["file hashes"])[0]), ["file hashes"])
        self.assertEqual(sorted(self.check(cases["device list"])[0]), ["device list"])
        self.assertEqual(sorted(self.check(cases["residue"])[0]), ["residue"])
        self.assertEqual(sorted(self.check(cases["archives"])[0]), ["archives"])
        self.assertIn("package state", self.check(cases["package state"])[0])
        self.assertIn("package set", self.check(cases["package set"])[0])

    def test_judge_devices(self):
        ns, _ = namespace()
        with tempfile.TemporaryDirectory() as t:
            index = fake_tree(Path(t))
            base = json.loads(json.dumps(survey(Path(t), index, ns)))
        good = [["null", "c", 1, 3], ["zero", "c", 1, 5], ["full", "c", 1, 7], ["random", "c", 1, 8],
                ["urandom", "c", 1, 9], ["tty", "c", 5, 0], ["console", "c", 5, 1], ["ptmx", "c", 5, 2],
                ["fd", "l", 0, 0], ["stdin", "l", 0, 0]]
        self.assertEqual(ns.b7_judge(dict(base, devs=good), VERSIONS, index)[0], {})
        for label, devs in (("wrong major", good[:1] + [["zero", "c", 9, 9]]), ("block", [["vda", "b", 0, 0]]),
                            ("extra char", [["mem", "c", 1, 1]]), ("fd char", [["fd", "c", 1, 1]]),
                            ("null symlink", [["null", "l", 0, 0]])):
            self.assertIn("device list", ns.b7_judge(dict(base, devs=devs), VERSIONS, index)[0], label)
        self.assertIn("special files", ns.b7_judge(dict(base, special=["x"]), VERSIONS, index)[0])


class Pieces(unittest.TestCase):
    def test_status_lines(self):
        ns, _ = namespace()
        self.assertEqual(ns.b7_status(b"P42\nS0\n"), dict(init=42, code=0, fail=None))
        self.assertEqual(ns.b7_status(b"P42\nXmount:13\nS-9\n"), dict(init=42, code=-9, fail=["mount", 13]))
        self.assertEqual(ns.b7_status(b"junk\nXbad step:1\nS99999999999\n"), dict(init=None, code=None, fail=None))
        self.assertEqual(ns.b7_status(b""), dict(init=None, code=None, fail=None))

    def test_log(self):
        ns, g = namespace()
        key = g["B6_SIGNERS"][1]
        good = ("I: Retrieving apt\nI: Valid Release signature (key id %s)\nI: Base system installed successfully.\n" % key).encode()
        self.assertEqual(ns.b7_log_ok(good), key)
        for label, text in (("warning", good + b"W: Failure trying to run: chroot\n"), ("error", good + b"E: boom\n"),
                            ("no success", good.replace(b"Base system installed successfully.", b"x")),
                            ("two keys", good + good), ("unknown key", good.replace(key.encode(), b"A" * 40)),
                            ("unsigned", good.replace(b"Valid Release", b"Invalid Release"))):
            with self.assertRaises(ns.B7Error, msg=label):
                ns.b7_log_ok(text)

    def test_run_ok(self):
        ns, _ = namespace()
        ok = dict(code=0, fail=None, flags=[], err=b"", out=b"")
        ns.b7_run_ok(ok)
        for change in (dict(code=1), dict(code=None), dict(fail=["mount", 13]), dict(flags=["timeout"]),
                       dict(flags=["lowdisk"]), dict(err=b"mount: warning")):
            with self.assertRaises(ns.B7Error):
                ns.b7_run_ok(dict(ok, **change), "install")

    def test_codes(self):
        ns, _ = namespace()
        try:
            ns.b7_require(False, "some code")
        except ns.B7Error as exc:
            code, where = ns.b7_code(exc)
        self.assertEqual(code, "some code")
        self.assertTrue(where.startswith("test_codes:"), where)    # not b7_require
        self.assertEqual(ns.b7_code(PermissionError(13, "x"))[0], "os-EACCES")
        self.assertEqual(ns.b7_code(ValueError("device\nproperties"))[0], "b6:device?properties")
        self.assertEqual(ns.b7_code(KeyError("k"))[0], "KeyError")

    def test_avc_and_diag(self):
        ns, g = namespace()
        raw = (b"6,1,2,-;avc:  denied  { mount } for pid=9 comm=\"mount\" scontext=system_u:system_r:cloud_init_t:s0 "
               b"tclass=filesystem permissive=0\n6,2,3,-;other line\n" * 3)
        text = ns.b7_avc(raw)
        self.assertIn(b"denied", text)
        self.assertNotIn(b"other line", text)
        sent = []
        g["b7_serial"] = sent.append
        ns.b7_diag([("install-out", b"I: ok\x00\xff" + b"A" * 9000), ("avc", text), ("log", b"")])
        data = b"".join(sent)
        self.assertLessEqual(len(data), 16384 * 2)
        rows = re.findall(rb"\nHX_B7_DIAG:([a-z-]+):(\d+):([A-Za-z0-9+/=]+)\n", data)
        self.assertTrue(rows and all(len(r[2]) <= 2000 for r in rows))
        joined = b"".join(base64.b64decode(r[2]) for r in rows if r[0] == b"install-out")
        self.assertEqual(len(joined), 4096)     # tail only
        self.assertNotIn(b"\x00", joined)
        self.assertTrue(all(len(s) < 2200 for s in sent))

    def test_fit(self):
        ns, _ = namespace()
        res = dict(ok=True, status="s", count=78, challenge=TOKEN, boot_id=BOOT, stage="done", expected_sha256="a" * 64,
                   installed_sha256="b" * 64, detail="x" * 2500, md5=dict(a=1), tree=dict(b="y" * 900))
        line = ns.b7_fit(dict(res))
        self.assertLess(len(line), 3000)
        row = json.loads(base64.b64decode(line.strip().split(b":", 1)[1]))
        self.assertTrue(row["trimmed"] and row["ok"] and "detail" not in row and row["installed_sha256"] == "b" * 64)
        with self.assertRaises(ns.B7Error):
            ns.b7_fit(dict(res, challenge="z" * 4000))

    def test_apply_and_caps(self):
        ns, _ = namespace()
        calls = []

        class Libc:
            def __getattr__(self, name):
                def call(*args):
                    calls.append((name,) + tuple(getattr(a, "value", a) for a in args))
                    return 0
                return call
        ns.b7_apply(Libc(), (("proc", None, "/r/proc"), ("bind-ro", "/r/mirror", "/t/mirror")))
        m = ns.B7_MS
        self.assertEqual(calls[0], ("mount", b"proc", b"/r/proc", b"proc", 14, None))
        self.assertEqual(calls[1], ("mount", b"/r/mirror", b"/t/mirror", None, m["BIND"] | m["REC"], None))
        self.assertEqual(calls[2][4] & (m["REMOUNT"] | m["RDONLY"] | m["BIND"]), m["REMOUNT"] | m["RDONLY"] | m["BIND"])
        with self.assertRaises(OSError):
            ns.b7_apply(Libc(), (("devpts", None, "/x"),))
        calls.clear()
        ns.b7_caps(Libc())
        self.assertEqual([c[2] for c in calls], list(ns.B7_CAPS_DROP))
        self.assertTrue(all(c[:2] == ("prctl", 24) for c in calls))

        class Failing(Libc):
            def __getattr__(self, name):
                return lambda *a: -1
        with mock.patch("ctypes.get_errno", return_value=1):
            with self.assertRaises(OSError):
                ns.b7_caps(Failing())
        _, g = namespace()
        g["B7_REQUIRE_CAPDROP"] = False
        with mock.patch("ctypes.get_errno", return_value=1):
            g["b7_caps"](Failing())

    def test_mirror_inventory(self):
        if os.name == "nt":
            self.skipTest("mode bits need POSIX")
        ns, g = namespace()
        with tempfile.TemporaryDirectory() as t:
            root = Path(t).resolve()
            (root / "mirror/debian").mkdir(parents=True)
            body = root / "mirror/debian/f"
            body.write_bytes(b"data")
            body.chmod(0o444)
            for d in (root / "mirror/debian", root / "mirror"):
                d.chmod(0o555)
            digest = sha(("mirror/debian/f\0%d\0%s\n" % (4, sha(b"data"))).encode())
            g.update(B7_MIRROR_FILES=1, B6_INVENTORY=digest)
            if os.getuid() != 0:
                self.skipTest("mirror files must be root-owned")
            self.assertEqual(ns.b7_mirror(root), {"mirror/debian/f": (4, sha(b"data"))})


class Guard:
    """Fail the test if anything tries a process, namespace, device or kill primitive."""
    def __enter__(self):
        def boom(*a, **k):
            raise AssertionError("forbidden primitive in a static test")
        self.patches = [mock.patch.object(os, n, boom) for n in FORBIDDEN if hasattr(os, n)]
        self.patches.append(mock.patch("subprocess.Popen", boom))
        for p in self.patches:
            p.start()

    def __exit__(self, *a):
        for p in self.patches:
            p.stop()


def spawn_result(**kw):
    return dict(dict(code=0, init=5, fail=None, out=b"", err=b"", flags=[], wall=1.0), **kw)


class Orchestration(unittest.TestCase):
    """b7_run with every dangerous step replaced by canned data."""

    def build(self, tmp, install=None, probe=None, mutate=None, index_mutate=None, finish_error=None):
        root = Path(tmp).resolve()
        ns, g = namespace()
        g.update(B6_ROOT=root, B6_PINS={})
        tree = root / "b7/target"
        tree.mkdir(parents=True)
        index = fake_tree(tree, mutate)
        serial, spawns, finished = [], [], []
        real_survey = g["b7_survey"]
        key = g["B6_SIGNERS"][0]
        log = ("I: Valid Release signature (key id %s)\nI: Base system installed successfully.\n" % key).encode()

        def spawn(r, argv, env, mounts, wall):
            spawns.append((argv, mounts, wall))
            return (probe or spawn_result()) if len(spawns) == 1 else (install or spawn_result(out=log))

        def prepare(r):
            g["B7_STATE"]["created"] = True

        def finish(r, keep):
            finished.append(keep)
            if finish_error:
                raise finish_error
            return not keep
        g.update(b7_serial=serial.append, b6_layout=lambda: None, b7_spawn=spawn, b7_prepare=prepare,
                 b7_layout=lambda final=False: dict(fs="xfs", mem_kb=3900000, free=2500000000),
                 b7_mirror=lambda r: {}, b7_index=lambda r, e, f: index_mutate(index) if index_mutate else index,
                 b7_in_root=lambda r, fn, wall=0: json.loads(json.dumps(real_survey(index, str(tree)))),
                 b7_finish=finish, b7_kmsg=lambda: b"", b7_tail=lambda p, n: b"tail of " + p.name.encode())
        # trixie link check without a real symlink
        real_link, real_readlink = Path.is_symlink, os.readlink
        self.addCleanup(lambda: None)
        patches = [mock.patch.object(Path, "is_symlink", lambda p: p.name == "trixie" or real_link(p)),
                   mock.patch("os.readlink", lambda p: "sid" if str(p).endswith("trixie") else real_readlink(p))]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)
        return ns, g, serial, spawns, finished

    def markers(self, serial):
        data = b"".join(serial)
        found = re.findall(rb"\nHX_B7:([A-Za-z0-9+/=]{4,3060})\n", data)
        self.assertEqual(len(found), 1)
        self.assertEqual(data.count(b"HX_B7:"), 1)
        return json.loads(base64.b64decode(found[0], validate=True)), re.findall(rb"HX_B7_STAGE:([a-z]+)", data), data

    def test_success(self):
        with tempfile.TemporaryDirectory() as t, Guard():
            ns, g, serial, spawns, finished = self.build(t)
            (Path(t) / "usr/share/debootstrap/scripts").mkdir(parents=True)
            (Path(t) / "usr/share/debootstrap/scripts/trixie").write_bytes(b"")
            res = ns.b7_run(TOKEN, BOOT)
            row, stages, data = self.markers(serial)
            self.assertTrue(res["ok"] and row["ok"], row)
            self.assertEqual(row["status"], "base-installed-verified")
            self.assertEqual([s.decode() for s in stages], list(ns.B7_STAGES[:-1]) + ["done"])
            self.assertEqual(row["challenge"], TOKEN)
            self.assertEqual(row["boot_id"], BOOT)
            self.assertEqual(row["expected_sha256"], row["installed_sha256"])
            self.assertEqual(row["expected_sha256"], ns.b7_pairs(VERSIONS.items()))
            self.assertTrue(row["cleaned"] and row["target_removed"] and finished == [False])
            self.assertEqual([s[0] for s in spawns], [ns.B7_PROBE, ns.B7_COMMAND])
            self.assertEqual(spawns[1][2], ns.B7_WALL)
            self.assertEqual(spawns[0][1], (("proc", None, str(Path(t).resolve() / "proc")),))
            self.assertNotIn(b"HX_B7_DIAG", data)
            self.assertEqual(len(ns.B7_STATE.get("index", {})), 78)

    def test_keep_leaves_state_for_next_step(self):
        with tempfile.TemporaryDirectory() as t, Guard():
            ns, g, serial, spawns, finished = self.build(t)
            (Path(t) / "usr/share/debootstrap/scripts").mkdir(parents=True)
            (Path(t) / "usr/share/debootstrap/scripts/trixie").write_bytes(b"")
            res = ns.b7_run(TOKEN, BOOT, keep=True)
            self.assertTrue(res["ok"] and finished == [True] and res["target_removed"] is False)
            self.assertEqual(ns.B7_STATE["chroot_target"], "/b7/target")
            self.assertTrue(ns.B7_STATE["target"].endswith("target"))

    def fail_case(self, **kw):
        with tempfile.TemporaryDirectory() as t, Guard():
            ns, g, serial, spawns, finished = self.build(t, **kw)
            (Path(t) / "usr/share/debootstrap/scripts").mkdir(parents=True)
            (Path(t) / "usr/share/debootstrap/scripts/trixie").write_bytes(b"")
            res = ns.b7_run(TOKEN, BOOT)
            row, stages, data = self.markers(serial)
            self.assertFalse(res["ok"] or row["ok"])
            self.assertEqual(row["status"], "failed")
            return row, spawns, finished, data

    def test_probe_failure_stops_before_install(self):
        row, spawns, finished, data = self.fail_case(probe=spawn_result(code=None, fail=["mount", 13], out=b"", err=b"mount: denied"))
        self.assertEqual((row["code"], row["stage"]), ("probe", "probe"))
        self.assertEqual(len(spawns), 1)
        self.assertEqual(finished, [False])      # cleanup requested and the marker still emitted
        self.assertIn("mount", row["detail"])
        self.assertIn(b"HX_B7_DIAG:probe-err:0:", data)

    def test_install_failures(self):
        row, spawns, finished, data = self.fail_case(install=spawn_result(code=2, out=b"E: Failed", err=b""))
        self.assertEqual((row["code"], row["stage"]), ("install", "install"))
        self.assertIn(b"HX_B7_DIAG:install-out:0:", data)
        self.assertIn(b"HX_B7_DIAG:log:0:", data)
        row, *_ = self.fail_case(install=spawn_result(flags=["timeout"], code=None))
        self.assertEqual(row["code"], "install")
        row, *_ = self.fail_case(install=spawn_result(out=b"I: Base system installed successfully.\nW: odd\n"))
        self.assertEqual(row["code"], "install log")

    def test_verification_failure_is_reported(self):
        row, spawns, finished, data = self.fail_case(mutate=lambda root, i: (root / "usr/lib/fake-20").write_bytes(b"x"))
        self.assertEqual((row["code"], row["stage"]), ("verification", "judge"))
        self.assertIn("file hashes", row["detail"])
        self.assertEqual(finished, [False])

    def test_index_mismatch_fails_before_mutation(self):
        def bad(index):
            raise ValueError("pool archive")
        row, spawns, finished, data = self.fail_case(index_mutate=bad)
        self.assertEqual((row["stage"], spawns), ("tools", []))

    def test_cleanup_failure_fails_closed(self):
        with tempfile.TemporaryDirectory() as t, Guard():
            ns, g, serial, spawns, finished = self.build(t, finish_error=ns_error())
            (Path(t) / "usr/share/debootstrap/scripts").mkdir(parents=True)
            (Path(t) / "usr/share/debootstrap/scripts/trixie").write_bytes(b"")
            res = ns.b7_run(TOKEN, BOOT)
            row, _, _ = self.markers(serial)
            self.assertFalse(row["ok"] or row["cleaned"])

    def test_bad_inputs_never_raise(self):
        for token in (None, "short", "G" * 32):
            with tempfile.TemporaryDirectory() as t, Guard():
                ns, g, serial, spawns, finished = self.build(t)
                res = ns.b7_run(token, BOOT)
                row, _, _ = self.markers(serial)
                self.assertEqual((row["ok"], row["code"], spawns), (False, "challenge", []))
        with tempfile.TemporaryDirectory() as t, Guard():
            ns, g, serial, spawns, finished = self.build(t)
            g["B7_EXPECTED"].pop("fake-00")
            ns.b7_run(TOKEN, BOOT)
            row, _, _ = self.markers(serial)
            self.assertEqual((row["code"], row["stage"], spawns), ("expected map", "expect", []))


def ns_error():
    return OSError(16, "busy")


if __name__ == "__main__":
    unittest.main()
