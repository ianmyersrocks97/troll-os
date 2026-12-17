"""Builder8 install tests. Fake data only: no VM, fork, chroot, mount, mknod, exec, kill or package execution.

Run: python -IB -S os-image/tests/builder8/test_install.py -v   (set TMP/TEMP to a scratch folder first)
"""
import ast
import copy
import gzip
import hashlib
import io
import json
import lzma
import os
from pathlib import Path
import re
import tempfile
import textwrap
import types
import unittest
from unittest import mock

HERE = Path(__file__).resolve().parent
B6 = (HERE.parent / "builder6" / "guest.py").read_text(encoding="ascii")
B7 = (HERE.parent / "builder7" / "guest.py").read_text(encoding="ascii")
B8 = (HERE / "install.py").read_text(encoding="ascii")
REAL_PLAN = HERE / "package-plan.json"
KERNEL = "6.1.2+deb13-amd64"
FORBIDDEN = ("fork", "chroot", "mknod", "execve", "kill", "killpg", "unshare", "setsid", "waitpid")
STATE = "install ok installed"
MB = 1 << 20


def sha(b):
    return hashlib.sha256(b).hexdigest()


def namespace(counts=(6, 4, 9)):
    """What the guest sees: builder6, builder7 and builder8 source in one set of globals."""
    ns = {"__name__": "injected"}
    exec(compile(B6 + "\n" + B7 + "\n" + B8, "<injected>", "exec"), ns)
    ns["B8_COUNTS"] = counts
    return types.SimpleNamespace(**ns), ns


# ---- fake world --------------------------------------------------------------------------------------------------

def row(name, version, suite="trixie", arch="amd64", data=None):
    data = data or ("deb %s %s" % (name, version)).encode()
    group = "debian-security" if suite == "trixie-security" else "debian"
    pool = "pool/updates/main" if suite == "trixie-security" else "pool/main"
    base = "%s_%s_%s.deb" % (name, version.partition(":")[2] or version, arch)
    return dict(name=name, version=version, arch=arch, path="%s/%s/%s/%s/%s" % (group, pool, name[0], name, base),
                size=len(data), sha256=sha(data), installed_kib=10 + len(name), suite=suite), data


def fake_plan():
    base_names = ["alpha", "bravo", "charlie", "delta", "echo", "foxtrot"]
    base, debs = [], {}
    for n in base_names:
        r, d = row(n, "1.0-1")
        base.append(r)
        debs[r["path"]] = d
    new = [row("bravo", "1.0-2", "trixie-security"), row("linux-image-" + KERNEL, "6.1.2-1", "trixie-security"),
           row("initramfs-tools", "0.1", arch="all"), row("kmod", "1:34-2")]
    install = []
    for r, d in new:
        install.append(r)
        debs[r["path"]] = d
    target = [r for r in base if r["name"] != "bravo"] + install
    boot = b"VMLINUZ" * 20
    payload = {
        "/boot/vmlinuz-" + KERNEL: dict(package="linux-image-" + KERNEL, size=len(boot), sha256=sha(boot)),
        "/boot/config-" + KERNEL: dict(package="linux-image-" + KERNEL, size=7, sha256=sha(b"CONFIG\n")),
        "/usr/bin/kmod": dict(package="kmod", size=3, sha256=sha(b"elf")),
    }
    plan = dict(base=base, install=install, target=sorted(target, key=lambda r: r["name"]), kernel=KERNEL,
                payload=payload, disk=dict(min_free_bytes=300000000))
    return plan, debs, dict(boot=boot)


def cpio(entries):
    out = b""
    for i, (name, data) in enumerate(entries + [("TRAILER!!!", b"")]):
        nb = name.encode() + b"\0"
        fields = (i, 0o100644, 0, 0, 1, 0, len(data), 0, 0, 0, 0, len(nb), 0)
        out += b"070701" + b"".join(b"%08X" % v for v in fields) + nb + b"\0" * ((-(110 + len(nb))) % 4)
        out += data + b"\0" * ((-len(data)) % 4)
    return out


def initrd_bytes(modules=("virtio_blk", "ext4"), init=True):
    base = "usr/lib/modules/%s/kernel/" % KERNEL
    where = dict(virtio_blk="drivers/block/virtio_blk.ko.xz", ext4="fs/ext4/ext4.ko.xz")
    entries = [(".", b"")] + ([("init", b"#!/bin/sh\n")] if init else [])
    entries += [(base + where[m], b"mod" + m.encode()) for m in modules]
    return gzip.compress(cpio(entries))


def write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data.encode("ascii") if isinstance(data, str) else data)


def packages_text(rows):
    blocks = []
    for r in rows:
        group = "debian-security/" if r["suite"] == "trixie-security" else "debian/"
        blocks.append("Package: %s\nVersion: %s\nArchitecture: %s\nInstalled-Size: %d\nFilename: %s\nSize: %d\n"
                      "SHA256: %s\nDescription: fake\n continued line\n" % (
                          r["name"], r["version"], r["arch"], r["installed_kib"], r["path"][len(group):],
                          r["size"], r["sha256"]))
    return "\n".join(blocks).encode("ascii")


def build_mirror(root, plan, debs, tweak=None):
    """Signed-looking mirror: deb pool plus InRelease and Packages.xz for each suite. Returns the file inventory."""
    for path, data in debs.items():
        write(root / "mirror" / path, data)
    for suite in ("trixie", "trixie-security"):
        group = "debian-security" if suite == "trixie-security" else "debian"
        rows = [r for r in plan["base"] + plan["install"] if r["suite"] == suite]
        raw = packages_text(rows)
        if tweak:
            raw = tweak(suite, raw)
        xz = lzma.compress(raw)
        rel = "mirror/%s/dists/%s/" % (group, suite)
        write(root / rel / "main/binary-amd64/Packages.xz", xz)
        release = "Origin: Debian\nSuite: x\nSHA256:\n %s %d main/binary-amd64/Packages\n %s %d main/binary-amd64/Packages.xz\n" % (
            sha(raw), len(raw), sha(xz), len(xz))
        write(root / rel / "InRelease", release)
    return inventory(root)


def inventory(root):
    out = {}
    for p in sorted((root / "mirror").rglob("*")):
        if p.is_file():
            out[p.relative_to(root).as_posix()] = (p.stat().st_size, sha(p.read_bytes()))
    return out


def write_status(tree, rows, extra_status=None):
    blocks = []
    for r in rows:
        name, ver = r["name"], r["version"]
        payload = ("payload of %s %s" % (name, ver)).encode()
        write(tree / "usr/lib" / name, payload)
        write(tree / "var/lib/dpkg/info" / (name + ".md5sums"), "%s  usr/lib/%s\n" % (
            hashlib.md5(payload).hexdigest(), name))
        blocks.append("Package: %s\nStatus: %s\nVersion: %s\nArchitecture: %s\nDescription: x\n" % (
            name, (extra_status or {}).get(name, STATE), ver, r["arch"]))
    write(tree / "var/lib/dpkg/status", "\n".join(blocks))


def fake_target(tree, plan, debs):
    """The builder7 target: 78-style base installed, cached debs, release files."""
    for sub in ("var/cache/apt/archives", "usr/lib", "usr/bin", "usr/share/keyrings", "etc/apt", "var/log", "proc",
                "sys", "dev", "boot", "tmp", "var/tmp", "usr/sbin", "etc"):
        (tree / sub).mkdir(parents=True, exist_ok=True)
    write_status(tree, plan["base"])
    for r in plan["base"]:
        write(tree / "var/cache/apt/archives" / ("%s_%s_%s.deb" % (r["name"], r["version"], r["arch"])).replace(":", "%3a"),
              debs[r["path"]])
    write(tree / "usr/lib/os-release", 'ID=debian\nVERSION_ID="13"\nVERSION_CODENAME=trixie\n')
    write(tree / "etc/apt/sources.list", "")
    write(tree / "usr/share/keyrings/debian-archive-keyring.pgp", b"keyring")
    write(tree / "var/log/bootstrap.log", "log\n")
    for tool in ("apt-get", "apt-config", "dpkg"):
        write(tree / "usr/bin" / tool, b"x")


def apply_install(tree, plan, extra, initrd=None, status=None):
    """What a good apt run leaves behind."""
    write_status(tree, plan["target"], status)
    write(tree / ("boot/vmlinuz-" + KERNEL), extra["boot"])
    write(tree / ("boot/config-" + KERNEL), b"CONFIG\n")
    write(tree / ("boot/initrd.img-" + KERNEL), initrd if initrd is not None else initrd_bytes())
    write(tree / "usr/bin/kmod", b"elf")
    write(tree / ("usr/lib/modules/%s/modules.dep" % KERNEL), b"dep")
    write(tree / "etc/machine-id", "0123456789abcdef0123456789abcdef\n")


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
    return dict(dict(code=0, init=5, fail=None, out=b"", err=b"", flags=[], wall=3.0), **kw)


SMOKE_OUT = {"/usr/bin/dpkg": b"", "/usr/bin/python3": b"py 3.13 sqlite 3.46.1\n", "/usr/bin/udevadm": b"257.13-1~deb13u1\n"}


class World:
    """Everything b8_install touches, with the dangerous steps replaced by canned or in-process data."""

    def __init__(self, tmp, plan=None, **kw):
        self.root = Path(tmp).resolve()
        self.ns, self.g = namespace()
        self.plan, self.debs, self.extra = fake_plan()
        if plan:
            self.plan = plan
        self.tree = self.root / "b7/target"
        self.tree.mkdir(parents=True)
        fake_target(self.tree, self.plan, self.debs)
        self.files = build_mirror(self.root, self.plan, self.debs, kw.get("tweak"))
        self.serial, self.spawns, self.limits, self.layouts = [], [], [], []
        g, base = self.g, self.plan["base"]
        g.update(B6_ROOT=self.root, B7_EXPECTED={r["name"]: r["version"] for r in base}, B8_INITRD_MIN=64)
        g["B7_STATE"].clear()
        g["B7_STATE"].update(
            target=str(self.tree), mirror=str(self.root / "mirror"), chroot_target="/b7/target",
            expected_sha256=self.ns.b7_pairs((r["name"], r["version"]) for r in base),
            index={r["name"]: dict(arch=r["arch"], sha=r["sha256"], size=r["size"], deb=self.ns.b8_deb(r)) for r in base})
        self.apt = kw.get("apt")
        self.effect = kw.get("effect") or (lambda: apply_install(self.tree, self.plan, self.extra))
        self.smoke = kw.get("smoke") or {}
        self.free = kw.get("free", [2400000000, 1900000000, 1900000000])
        pre, survey, after = g["b8_pre"], g["b7_survey"], g["b8_after"]
        t = str(self.tree)
        g.update(b7_serial=self.serial.append, b7_layout=self.layout, b7_mirror=lambda r: dict(self.files),
                 b7_spawn=self.spawn, b7_in_root=lambda r, fn, wall=0: json.loads(json.dumps(fn())),
                 b8_pre=lambda root="/": pre(root=t), b7_survey=lambda index, root="/": survey(index, t),
                 b8_after=lambda spec, root="/": after(spec, root=t), b7_kmsg=lambda: b"",
                 b7_tail=lambda p, n: b"tail of " + p.name.encode())

    def layout(self, final=False):
        self.layouts.append(final)
        free = self.free[min(len(self.layouts) - 1, len(self.free) - 1)]
        return dict(fs="xfs", mem_kb=6000000, free=free)

    def spawn(self, root, argv, env, mounts, wall):
        self.spawns.append((root, argv, env, mounts, wall))
        self.limits.append(self.g["B7_RLIMITS"])
        if argv[0] == "/usr/bin/apt-get":
            self.effect()
            return self.apt or spawn_result(out=b"Setting up kmod\nN: noise\n", err=b"W: _apt sandbox\n")
        return self.smoke.get(argv[0]) or spawn_result(out=SMOKE_OUT[argv[0]])

    def run(self):
        return self.ns.b8_install(copy.deepcopy(self.plan))

    def stages(self):
        return [s.decode() for s in re.findall(rb"HX_B8_STAGE:([a-z]+)", b"".join(self.serial))]


# ---- tests -------------------------------------------------------------------------------------------------------

class Shape(unittest.TestCase):
    def test_source_is_injectable(self):
        self.assertTrue(B8.isascii() and "\t" not in B8 and "\r" not in B8)
        for bad in ("HX_UNPACK", "HX_PY", "W14_PY"):
            self.assertNotIn(bad, B8)
        tree = ast.parse(B8)
        for node in tree.body:
            self.assertIsInstance(node, (ast.Import, ast.ImportFrom, ast.Assign, ast.FunctionDef, ast.Expr))
            if isinstance(node, ast.Expr):
                self.assertIsInstance(node.value, ast.Constant)
            if isinstance(node, ast.Assign):   # constants only, nothing runs on injection
                self.assertFalse(any(isinstance(n, ast.Call) and getattr(n.func, "id", "") not in
                                     ("frozenset", "dict", "str", "tuple") and getattr(n.func, "attr", "") != "compile"
                                     for n in ast.walk(node.value)))
        compile(textwrap.dedent(textwrap.indent(B6 + "\n" + B7 + "\n" + B8, "    ")), "<NoCloud:builder8>", "exec")

    def test_no_new_names_collide(self):
        def top(src):
            return {n.name for n in ast.parse(src).body if isinstance(n, (ast.FunctionDef, ast.ClassDef))} | {
                t.id for n in ast.parse(src).body if isinstance(n, ast.Assign) for t in n.targets
                if isinstance(t, ast.Name)}
        mine = top(B8)
        self.assertFalse(mine & (top(B6) | top(B7)))
        self.assertTrue(all(n.startswith(("b8_", "B8_")) for n in mine), sorted(n for n in mine if not n.startswith(("b8_", "B8_"))))

    def test_no_network_or_host_reach(self):
        for word in ("socket", "urllib", "http://", "https://", "wget", "curl", "ssh", "/mnt", "subprocess",
                     "shell=True", "os.system", "popen", "eval(", "exec(", "os.chroot", "unshare", "os.fork",
                     "mknod", "ctypes", "--allow-downgrades", "--force-depends", "COMPRESS=zstd", "dpkg -i"):
            self.assertNotIn(word, B8, word)

    def test_commands(self):
        ns, _ = namespace((78, 40, 111))
        self.assertEqual(ns.B8_APT[:2], ("/usr/bin/apt-get", "install"))
        for flag in ("--no-install-recommends", "--no-remove", "Dpkg::Use-Pty=0", "Dpkg::Options::=--force-confold",
                     "Dpkg::Options::=--force-confdef"):
            self.assertIn(flag, ns.B8_APT)
        self.assertEqual(ns.B8_CONF, b"COMPRESS=gzip\nMODULES=most\n")
        self.assertEqual(ns.B8_POLICY, b"#!/bin/sh\nexit 101\n")
        self.assertEqual(ns.B8_COUNTS, (78, 40, 111))
        self.assertLessEqual(ns.B8_WALL, 720)
        self.assertEqual(set(ns.B8_MODULES), {"virtio_blk", "ext4"})
        env = ns.b8_env()
        self.assertEqual((env["DEBIAN_FRONTEND"], env["SYSTEMD_OFFLINE"]), ("noninteractive", "1"))


class RealPlan(unittest.TestCase):
    """The committed 78 -> 111 plan, with a builder7 state derived from its own base list."""

    def setUp(self):
        if not REAL_PLAN.exists():
            self.skipTest("package-plan.json not present")
        self.plan = json.loads(REAL_PLAN.read_text())
        self.ns, self.g = namespace((78, 40, 111))
        base = self.plan["base"]
        self.g["B7_EXPECTED"] = {r["name"]: r["version"] for r in base}
        self.g["B7_STATE"].update(
            expected_sha256=self.ns.b7_pairs((r["name"], r["version"]) for r in base),
            index={r["name"]: dict(arch=r["arch"], sha=r["sha256"], size=r["size"], deb=self.ns.b8_deb(r)) for r in base})

    def test_accepts_the_plan(self):
        info = self.ns.b8_plan(self.plan)
        self.assertEqual((len(info["base"]), len(info["install"]), len(info["target"])), (78, 40, 111))
        self.assertEqual(info["upgraded"], ["libc-bin", "libc6", "libssl3t64", "libzstd1", "login.defs",
                                            "openssl-provider-legacy", "passwd"])
        self.assertEqual(info["kernel"], "6.12.121+deb13-amd64")
        self.assertEqual(info["min_free"], 671088640)
        fsize = self.ns.b8_fsize(info)
        self.assertTrue(108753088 < fsize <= 112 * MB and fsize % MB == 0 and fsize > 96 * MB, fsize)
        self.assertEqual(max(r["size"] for r in info["install"].values()), 108753088)

    def test_real_plan_mutations(self):
        def bad(mutate, code):
            plan = copy.deepcopy(self.plan)
            mutate(plan)
            with self.assertRaises(self.ns.B7Error) as cm:
                self.ns.b8_plan(plan)
            self.assertEqual(cm.exception.code.split(" ")[0], code, cm.exception.code)
        bad(lambda p: p["install"].pop(), "b8-plan")
        bad(lambda p: p["target"].pop(), "b8-plan")
        bad(lambda p: p["payload"].pop("/boot/vmlinuz-" + p["kernel"]), "b8-payload")
        bad(lambda p: p.update(kernel="6.12.121+deb13-arm64"), "b8-plan")


class PlanChecks(unittest.TestCase):
    def setUp(self):
        self.ns, self.g = namespace()
        self.plan, self.debs, _ = fake_plan()
        base = self.plan["base"]
        self.g["B7_EXPECTED"] = {r["name"]: r["version"] for r in base}
        self.g["B7_STATE"].update(
            expected_sha256=self.ns.b7_pairs((r["name"], r["version"]) for r in base),
            index={r["name"]: dict(arch=r["arch"], sha=r["sha256"], size=r["size"], deb=self.ns.b8_deb(r)) for r in base})

    def reject(self, mutate, startswith="b8-"):
        plan = copy.deepcopy(self.plan)
        mutate(plan)
        with self.assertRaises(self.ns.B7Error) as cm:
            self.ns.b8_plan(plan)
        self.assertTrue(cm.exception.code.startswith(startswith), cm.exception.code)
        return cm.exception

    def test_good(self):
        info = self.ns.b8_plan(self.plan)
        self.assertEqual((info["upgraded"], info["kernel"]), (["bravo"], KERNEL))
        self.assertEqual(info["min_free"], 671088640)   # the plan's own floor never lowers ours

    def test_shapes(self):
        self.reject(lambda p: p.update(base="x"))
        self.reject(lambda p: p["base"].append(p["base"][0]))
        self.reject(lambda p: p["install"].pop())
        self.reject(lambda p: p["base"][0].update(extra=1))
        self.reject(lambda p: p["base"][0].update(sha256="G" * 64))
        self.reject(lambda p: p["base"][0].update(size=True))
        self.reject(lambda p: p["base"][0].update(size=0))
        self.reject(lambda p: p["base"][0].update(arch="arm64"))
        self.reject(lambda p: p["base"][0].update(suite="sid"))
        self.reject(lambda p: p["base"][0].update(version="bad version"))
        self.reject(lambda p: p["base"][0].update(name="Bad_Name"))
        self.reject(lambda p: p["base"][0].update(path=p["base"][0]["path"].replace("pool/main", "pool/../main")))
        self.reject(lambda p: p["base"][0].update(path="/etc/passwd"))
        self.reject(lambda p: p["base"][0].update(path=p["base"][0]["path"].replace(".deb", "_x.deb")))
        self.reject(lambda p: p["base"][0].update(suite="trixie-security"))     # group does not match the path
        self.reject(lambda p: p["install"][0].update(path=p["base"][1]["path"]))

    def test_relations(self):
        self.reject(lambda p: p["target"].__setitem__(0, dict(p["target"][0], sha256="a" * 64)))
        self.reject(lambda p: p["install"][0].update(version="1.0-1", path=p["install"][0]["path"].replace("1.0-2", "1.0-1")))
        self.reject(lambda p: [t.update(arch="all") for t in p["target"] + p["install"] if t["name"] == "bravo"])
        self.reject(lambda p: p["target"].__setitem__(0, dict(p["target"][1], name="zulu")))
        self.reject(lambda p: p["base"][0].update(sha256="b" * 64) or p["target"][0].update(sha256="b" * 64))

    def test_base_must_equal_builder7(self):
        self.g["B7_STATE"]["index"]["alpha"]["sha"] = "c" * 64
        self.reject(lambda p: None)
        self.g["B7_STATE"]["index"]["alpha"]["sha"] = self.plan["base"][0]["sha256"]
        self.g["B7_EXPECTED"]["alpha"] = "9.9-1"
        self.reject(lambda p: None)
        self.g["B7_EXPECTED"]["alpha"] = "1.0-1"
        self.g["B7_STATE"]["expected_sha256"] = "d" * 64
        self.reject(lambda p: None)

    def test_kernel_and_payload(self):
        self.reject(lambda p: p.update(kernel="x"))
        self.reject(lambda p: p.update(kernel="9.9.9+deb13-amd64"))
        self.reject(lambda p: p["payload"].pop("/boot/config-" + KERNEL))
        self.reject(lambda p: p["payload"].update({"/etc/../shadow": dict(package="kmod", size=1, sha256="a" * 64)}))
        self.reject(lambda p: p["payload"].update({"etc/relative": dict(package="kmod", size=1, sha256="a" * 64)}))
        self.reject(lambda p: p["payload"]["/usr/bin/kmod"].update(package="nosuch"))
        self.reject(lambda p: p["payload"]["/usr/bin/kmod"].update(sha256="x"))
        self.reject(lambda p: p["payload"]["/usr/bin/kmod"].update(link="a"))
        self.reject(lambda p: p["payload"].update({"/sbin": dict(package="kmod", link="/etc/x\n")}))
        self.reject(lambda p: p.update(disk=dict(min_free_bytes="big")))
        self.reject(lambda p: p.update(payload={}))
        self.ns.b8_plan(dict(self.plan, payload=dict(self.plan["payload"], **{"/sbin": dict(package="kmod", link="usr/sbin")})))

    def test_fsize_covers_largest_deb(self):
        info = self.ns.b8_plan(self.plan)
        big = max(r["size"] for r in info["install"].values())
        self.assertEqual(self.ns.b8_fsize(info) % MB, 0)
        self.assertGreaterEqual(self.ns.b8_fsize(info), big + self.ns.B8_FSIZE_SLACK)
        self.assertLess(self.ns.b8_fsize(info), big + self.ns.B8_FSIZE_SLACK + MB)


class Spawn(unittest.TestCase):
    def test_only_fsize_changes_and_it_is_restored(self):
        ns, g = namespace()
        seen = []

        def fake(root, argv, env, mounts, wall):
            seen.append(dict(g["B7_RLIMITS"]))
            if argv == ("boom",):
                raise RuntimeError("boom")
            return dict(code=0)
        g["b7_spawn"] = fake
        default = dict(ns.B7_RLIMITS)
        ns.b8_spawn("t", ("x",), (), 5, 113246208)       # the real plan's 108,753,088-byte kernel deb needs this
        ns.b8_spawn("t", ("x",), (), 5, 1 << 20)         # never lowers B7's own limit
        ns.b8_spawn("t", ("x",), (), 5)
        self.assertEqual(seen[0], dict(default, FSIZE=113246208))
        self.assertEqual(seen[1], default)
        self.assertEqual(seen[2], default)
        with self.assertRaises(RuntimeError):
            ns.b8_spawn("t", ("boom",), (), 5, 113246208)
        self.assertEqual(dict(g["B7_RLIMITS"]), default)
        self.assertEqual(default["FSIZE"], 96 << 20)


class MirrorChain(unittest.TestCase):
    def build(self, tweak=None):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name).resolve()
        self.ns, self.g = namespace()
        self.plan, self.debs, _ = fake_plan()
        base = self.plan["base"]
        self.g["B7_EXPECTED"] = {r["name"]: r["version"] for r in base}
        self.g["B7_STATE"].update(
            expected_sha256=self.ns.b7_pairs((r["name"], r["version"]) for r in base),
            index={r["name"]: dict(arch=r["arch"], sha=r["sha256"], size=r["size"], deb=self.ns.b8_deb(r)) for r in base})
        self.files = build_mirror(self.root, self.plan, self.debs, tweak)
        return self.ns.b8_plan(self.plan)

    def test_good(self):
        info = self.build()
        self.ns.b8_files(self.files, info)
        chain = self.ns.b8_chain(self.root, self.files, info)
        self.assertEqual((chain["suites"], chain["rows"]), (2, 10))
        self.assertRegex(chain["sha256"], "^[0-9a-f]{64}$")

    def test_file_drift(self):
        info = self.build()
        for mutate in (lambda f, p: f.pop(p), lambda f, p: f.update({p: (f[p][0], "0" * 64)}),
                       lambda f, p: f.update({p: (f[p][0] + 1, f[p][1])})):
            files = dict(self.files)
            mutate(files, "mirror/" + info["install"]["kmod"]["path"])
            with self.assertRaises(self.ns.B7Error) as cm:
                self.ns.b8_files(files, info)
            self.assertEqual((cm.exception.code, cm.exception.detail), ("b8-mirror file", "kmod"))

    def chain_error(self, tweak=None, mutate=None, **limits):
        info = self.build(tweak)
        if mutate:
            mutate()
            self.files = inventory(self.root)
        self.g.update(limits)
        with self.assertRaises(self.ns.B7Error) as cm:
            self.ns.b8_chain(self.root, self.files, info)
        return cm.exception

    def test_index_mismatches(self):
        def swap(suite, raw):
            return raw.replace(b"Version: 0.1", b"Version: 0.2") if suite == "trixie" else raw
        self.assertEqual(self.chain_error(swap).code, "b8-index row")
        self.assertEqual(self.chain_error(lambda s, raw: raw.replace(b"Size: ", b"Size: 9")).code, "b8-index row")
        self.assertEqual(self.chain_error(lambda s, raw: raw.replace(b"Installed-Size", b"X-Installed-Size")).code, "b8-index row")
        self.assertEqual(self.chain_error(lambda s, raw: raw.replace(b"Filename: pool/main/", b"Filename: pool/other/")).code,
                         "b8-index row")
        self.assertEqual(self.chain_error(lambda s, raw: raw.replace(b"Package: kmod", b"Package: kmodx")).code, "b8-index rows")
        self.assertEqual(self.chain_error(lambda s, raw: raw + b"\n" + raw.split(b"\n\n")[0]).code, "b8-index rows")

    def test_release_and_data_mismatches(self):
        def release(text):
            def go():
                path = self.root / "mirror/debian/dists/trixie/InRelease"
                path.write_bytes(text(path.read_bytes().decode()).encode())
            return go
        self.assertEqual(self.chain_error(mutate=release(lambda t: t.replace("main/binary-amd64/Packages.xz", "main/x"))).code,
                         "b8-release index")
        self.assertEqual(self.chain_error(mutate=release(lambda t: t + t.split("\n")[-2] + "\n")).code, "b8-release dup")
        self.assertEqual(self.chain_error(mutate=release(lambda t: t.replace(" main/binary-amd64/Packages\n", "0 main/binary-amd64/Packages\n"))).code,
                         "b8-index data")
        self.assertEqual(self.chain_error(mutate=lambda: (self.root / "mirror/debian/dists/trixie/InRelease").unlink()).code,
                         "b8-index files")
        self.assertEqual(self.chain_error(B8_INDEX_MAX=40).code, "b8-index data")          # decompression bomb bound
        self.assertEqual(self.chain_error(B8_RELEASE_MAX=10).code, "b8-index files")


class Files(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name).resolve()
        self.ns, self.g = namespace()

    def test_put_and_unprepare(self):
        self.ns.b8_put(self.root, "etc/initramfs-tools/conf.d/hx-b8", b"A=1\n", 0o644)
        self.assertEqual((self.root / "etc/initramfs-tools/conf.d/hx-b8").read_bytes(), b"A=1\n")
        with self.assertRaises(FileExistsError):
            self.ns.b8_put(self.root, "etc/initramfs-tools/conf.d/hx-b8", b"B\n", 0o644)   # never overwrite
        (self.root / "usr/sbin").mkdir(parents=True)
        self.ns.b8_put(self.root, "usr/sbin/policy-rc.d", self.ns.B8_POLICY, 0o755)
        self.assertEqual((self.root / "usr/sbin/policy-rc.d").read_bytes(), b"#!/bin/sh\nexit 101\n")
        (self.root / "mirror").mkdir()
        self.ns.b8_unprepare(self.root)
        self.assertFalse(os.path.lexists(self.root / "usr/sbin/policy-rc.d") or os.path.lexists(self.root / "mirror"))
        self.ns.b8_unprepare(self.root)   # idempotent
        (self.root / "mirror").mkdir()
        (self.root / "mirror/leftover").write_bytes(b"x")
        with self.assertRaises(OSError):
            self.ns.b8_unprepare(self.root)   # a mountpoint that is not empty is residue
        (self.root / "usr/sbin/policy-rc.d").mkdir()
        with self.assertRaises(self.ns.B7Error):
            self.ns.b8_unprepare(self.root)

    def test_put_refuses_a_link_parent(self):
        (self.root / "real").mkdir()
        try:
            os.symlink(self.root / "real", self.root / "etc")
        except (OSError, NotImplementedError):
            self.skipTest("symlinks not available")
        with self.assertRaises(self.ns.B7Error):
            self.ns.b8_put(self.root, "etc/x", b"x", 0o644)
        self.assertFalse((self.root / "real/x").exists())


class Initrd(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / "initrd"
        self.ns, self.g = namespace()
        self.g.update(B8_INITRD_MIN=16)
        self.defaults = {k: self.g[k] for k in ("B8_INITRD_MIN", "B8_INITRD_MAX", "B8_CPIO_MAX", "B8_CPIO_ENTRIES")}

    def check(self, data, **limits):
        self.path.write_bytes(data)
        self.g.update(self.defaults)
        self.g.update(limits)
        return self.ns.b8_initrd(str(self.path), KERNEL)

    def code(self, data, **limits):
        with self.assertRaises(self.ns.B7Error) as cm:
            self.check(data, **limits)
        return cm.exception.code

    def test_good(self):
        data = initrd_bytes()
        got = self.check(data)
        self.assertEqual((got["init"], got["virtio_blk"], got["ext4"], got["entries"], got["size"], got["sha256"]),
                         (True, True, True, 4, len(data), sha(data)))

    def split_archive(self):
        name = "usr/lib/modules/%s/kernel/drivers/block/virtio_blk.ko.xz" % KERNEL
        ext = "usr/lib/modules/%s/kernel/fs/ext4/ext4.ko.xz" % KERNEL
        raw = cpio([("./" + name, b"xz module"), (ext, b"xz ext4")])
        return name, raw + bytes(-len(raw) % 512), initrd_bytes(modules=())

    def test_real_layout(self):
        name, early, main = self.split_archive()
        rec = self.check(early + main)
        self.assertEqual([rec[k] for k in ("plain", "entries", "virtio_blk", "ext4", "init")],
                         [2, 4, True, True, True])
        self.assertEqual(rec["raw"], len(early) + len(gzip.decompress(main)))
        self.assertEqual(rec["sha256"], sha(early + main))
        self.assertEqual(self.code(early + main, B8_CPIO_ENTRIES=3), "b8-initrd entries")
        self.assertEqual(self.code(early + main, B8_CPIO_MAX=rec["raw"]-1), "b8-initrd stream")
        self.assertEqual(self.code(early + initrd_bytes()), "b8-initrd module")
        self.assertEqual(self.code(early[:-1] + b"x" + main), "b8-initrd alignment")
        self.assertEqual(self.code(early + early + main), "b8-initrd not gzip")
        self.assertEqual(self.code(early), "b8-initrd not gzip")

    def test_required_module_payloads(self):
        name, early, main = self.split_archive()
        self.path.write_bytes(early + main)
        pin = dict(size=9, sha256=sha(b"xz module"))
        self.assertTrue(self.ns.b8_initrd(self.path, KERNEL, {"/" + name: pin})["virtio_blk"])
        self.path.write_bytes(early.replace(b"xz module", b"xx module") + main)
        with self.assertRaises(self.ns.B7Error) as cm:
            self.ns.b8_initrd(self.path, KERNEL, {"/" + name: pin})
        self.assertEqual(cm.exception.code, "b8-initrd module digest")

    def test_end_of_stream_and_padding(self):
        data = gzip.decompress(initrd_bytes())
        padded = data + bytes(-len(data) % 512)
        self.assertTrue(self.check(gzip.compress(padded))["init"])
        for extra in (b"x", initrd_bytes(), gzip.compress(b"")):
            self.assertEqual(self.code(initrd_bytes() + extra), "b8-initrd tail")
        self.assertEqual(self.code(gzip.compress(padded + b"x")), "b8-initrd tail")
        self.assertEqual(self.code(gzip.compress(data + b"junk")), "b8-initrd tail")
        main = initrd_bytes()
        self.assertEqual(self.code(main[:-8] + bytes([main[-8] ^ 1]) + main[-7:]), "b8-initrd stream")

    def test_bad_early_names_and_headers(self):
        for name, reason in (("init", "prefix"), ("a/../b.xz", "path"), ("/etc/passwd.xz", "path"),
                             ("a\0a.xz", "name"), ("a//b.xz", "path")):
            data = cpio([(name, b"x")])
            self.assertEqual(self.code(data + bytes(-len(data) % 512) + initrd_bytes()), "b8-initrd " + reason)
        dup = cpio([("init", b"one"), ("init", b"two")])
        self.assertEqual(self.code(gzip.compress(dup)), "b8-initrd duplicate")
        self.assertEqual(self.code(gzip.compress(dup.replace(b"one\0", b"one1"))), "b8-initrd padding")

    def test_rejections(self):
        self.assertEqual(self.code(b"\x28\xb5\x2f\xfd" + b"\0" * 200), "b8-initrd not gzip")        # zstd frame
        self.assertEqual(self.code(b"\xfd7zXZ\0" + b"\0" * 200), "b8-initrd not gzip")
        noise = b"".join(hashlib.sha256(bytes([i])).digest() for i in range(20))
        self.assertEqual(self.code(gzip.compress(noise)), "b8-initrd cpio")
        self.assertEqual(self.code(initrd_bytes()[:-30]), "b8-initrd stream")
        got = self.check(initrd_bytes(modules=("ext4",)))
        self.assertFalse(got["virtio_blk"] and got["ext4"] is False)
        self.assertEqual((got["virtio_blk"], got["ext4"]), (False, True))
        self.assertFalse(self.check(initrd_bytes(init=False))["init"])
        bad = gzip.compress(b"070701" + b"ZZZZZZZZ" * 13)
        self.assertEqual(self.code(bad + bytes(70)), "b8-initrd header")
        self.assertEqual(self.code(initrd_bytes(), B8_CPIO_ENTRIES=2), "b8-initrd entries")
        self.assertEqual(self.code(initrd_bytes(), B8_CPIO_MAX=300), "b8-initrd stream")          # decompression bomb
        self.assertEqual(self.code(initrd_bytes(), B8_INITRD_MIN=10 ** 9), "b8-initrd file")
        self.assertEqual(self.code(initrd_bytes(), B8_INITRD_MAX=10), "b8-initrd file")
        wrong = gzip.compress(cpio([("usr/lib/modules/other-amd64/kernel/fs/ext4/ext4.ko.xz", b"x"), ("init", b"")]))
        self.assertFalse(self.check(wrong)["ext4"])                                                   # other kernel's module
        lookalike = gzip.compress(cpio([("usr/lib/modules/%s/kernel/fs/ext4/not_ext4.ko.xz" % KERNEL, b"x"), ("init", b"")]))
        self.assertFalse(self.check(lookalike)["ext4"])


class Audit(unittest.TestCase):
    """b8_pre, b8_after and b8_judge on a fake finished tree."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name).resolve()
        self.tree = self.root / "target"
        self.ns, self.g = namespace()
        self.g.update(B8_INITRD_MIN=64)
        self.plan, self.debs, self.extra = fake_plan()
        base = self.plan["base"]
        self.g["B7_EXPECTED"] = {r["name"]: r["version"] for r in base}
        self.g["B7_STATE"].update(
            expected_sha256=self.ns.b7_pairs((r["name"], r["version"]) for r in base),
            index={r["name"]: dict(arch=r["arch"], sha=r["sha256"], size=r["size"], deb=self.ns.b8_deb(r)) for r in base})
        self.info = self.ns.b8_plan(self.plan)
        fake_target(self.tree, self.plan, self.debs)

    def pre(self):
        return json.loads(json.dumps(self.ns.b8_pre(str(self.tree))))

    def judge(self, mutate=None, survey_mutate=None):
        spec = dict(kernel=KERNEL, payload=self.plan["payload"])
        survey = json.loads(json.dumps(self.ns.b7_survey(self.g["B7_STATE"]["index"], str(self.tree))))
        extra = json.loads(json.dumps(self.ns.b8_after(spec, str(self.tree))))
        if survey_mutate:
            survey_mutate(survey, extra)
        return self.ns.b8_judge(survey, extra, self.info)

    def installed(self, **kw):
        apply_install(self.tree, self.plan, self.extra, **kw)

    def test_preflight(self):
        self.ns.b8_judge_pre(self.pre(), self.info)
        write(self.tree / "boot/vmlinuz-old", b"x")
        with self.assertRaises(self.ns.B7Error) as cm:
            self.ns.b8_judge_pre(self.pre(), self.info)
        self.assertEqual(cm.exception.code, "b8-preflight state")
        (self.tree / "boot/vmlinuz-old").unlink()
        for rel in ("etc/initramfs-tools", "usr/sbin/policy-rc.d", "mirror", "debootstrap"):
            (self.tree / rel).mkdir()
            with self.assertRaises(self.ns.B7Error):
                self.ns.b8_judge_pre(self.pre(), self.info)
            (self.tree / rel).rmdir()
        write(self.tree / "proc/x", b"1")
        with self.assertRaises(self.ns.B7Error):
            self.ns.b8_judge_pre(self.pre(), self.info)
        (self.tree / "proc/x").unlink()
        for text in ("Package: alpha\nStatus: install ok installed\nVersion: 9\nArchitecture: amd64\n",
                     "Package: alpha\nStatus: install ok unpacked\nVersion: 1.0-1\nArchitecture: amd64\n"):
            write(self.tree / "var/lib/dpkg/status", text)
            with self.assertRaises(self.ns.B7Error):
                self.ns.b8_judge_pre(self.pre(), self.info)

    def good(self, **kw):
        self.installed(**kw)
        write(self.tree / B8_CONF_REL, self.ns.B8_CONF)
        bad, ev = self.judge()
        return bad, ev

    def test_success_evidence(self):
        bad, ev = self.good()
        self.assertEqual(bad, {})
        self.assertEqual(ev["installed_sha256"], ev["target_sha256"])
        self.assertEqual(ev["target_sha256"], self.ns.b7_pairs((r["name"], r["version"]) for r in self.plan["target"]))
        self.assertEqual(ev["counts"], dict(base=6, install=4, target=9, upgraded=1))
        self.assertEqual((ev["kernel"], ev["initrd"]["compress"], ev["initrd"]["modules"]), (KERNEL, "gzip", ["virtio_blk", "ext4"]))
        self.assertEqual(ev["vmlinuz"], dict(size=140, sha256=sha(self.extra["boot"])))
        self.assertEqual(ev["cached_delta"], 0)
        self.assertEqual(ev["md5"]["pkgs"], 9)
        self.assertEqual(ev["machine_id"], dict(exists=True, bytes=33))
        self.assertEqual(ev["boot"], ["config-" + KERNEL, "initrd.img-" + KERNEL, "vmlinuz-" + KERNEL])
        json.dumps(ev)

    def failure(self, kind, survey_mutate=None, after=None):
        self.installed()
        write(self.tree / B8_CONF_REL, self.ns.B8_CONF)
        if after:
            after()
        bad, ev = self.judge(survey_mutate=survey_mutate)
        self.assertIsNone(ev)
        self.assertIn(kind, bad, bad)
        self.assertTrue(all(len(v) <= 6 and all(len(x) <= 60 for x in v) for v in bad.values()))
        return bad

    def test_package_failures(self):
        self.failure("package set", after=lambda: write_status(self.tree, self.plan["target"][:-1]))
        self.failure("package set", after=lambda: write_status(self.tree, self.plan["target"] + [row("extra", "1")[0]]))
        self.failure("package set", after=lambda: write_status(self.tree, self.plan["target"] + [self.plan["target"][0]]))
        self.failure("package version", after=lambda: write_status(
            self.tree, [dict(r, version="9") if r["name"] == "kmod" else r for r in self.plan["target"]]))
        self.failure("package version", after=lambda: write_status(      # the legacy upgrade did not happen
            self.tree, [dict(r, version="1.0-1") if r["name"] == "bravo" else r for r in self.plan["target"]]))
        self.failure("package state", after=lambda: write_status(self.tree, self.plan["target"], {"kmod": "install ok unpacked"}))

    def test_file_failures(self):
        self.failure("file hashes", after=lambda: write(self.tree / "usr/lib/kmod", b"tampered"))
        self.g["B8_MAX_NOMD5"] = 3      # packages without md5sums are tolerated only up to this many
        self.failure("file hashes", after=lambda: [(self.tree / "var/lib/dpkg/info" / (n + ".md5sums")).unlink()
                                                   for n in ("alpha", "bravo", "charlie", "delta")])
        self.failure("archives", after=lambda: write(self.tree / "var/cache/apt/archives/stray.deb", b"x"))
        self.failure("archives", after=lambda: (self.tree / "var/cache/apt/archives/alpha_1.0-1_amd64.deb").unlink())
        self.failure("archives", after=lambda: write(self.tree / "var/cache/apt/archives/alpha_1.0-1_amd64.deb", b"other"))
        self.failure("archives", after=lambda: write(self.tree / "var/cache/apt/archives/kmod_1%3a34-2_amd64.deb", b"wrong"))
        self.failure("archives", after=lambda: write(self.tree / "var/cache/apt/archives/README", b"x"))
        self.failure("payload", after=lambda: write(self.tree / ("boot/vmlinuz-" + KERNEL), b"other kernel"))
        self.failure("payload", after=lambda: (self.tree / "usr/bin/kmod").unlink())
        self.failure("payload", after=lambda: write(self.tree / "usr/bin/kmod", b"elfx"))
        self.failure("dpkg leftovers", after=lambda: write(self.tree / "etc/os-release.dpkg-new", b"x"))
        self.failure("dpkg leftovers", after=lambda: write(self.tree / "etc/foo.conf.dpkg-dist", b"x"))
        self.failure("dpkg leftovers", after=lambda: write(self.tree / "usr/lib/x/y.dpkg-tmp", b"x"))

    def test_tolerated_archives(self):
        """apt may cache a delta deb: allowed only when it is exactly the planned file."""
        bad, ev = self.good()
        write(self.tree / "var/cache/apt/archives/kmod_1%3a34-2_amd64.deb", self.debs[self.plan["install"][-1]["path"]])
        bad, ev = self.judge()
        self.assertEqual((bad, ev["cached_delta"]), ({}, 1))

    def test_boot_failures(self):
        self.failure("boot files", after=lambda: (self.tree / ("boot/initrd.img-" + KERNEL)).unlink())
        self.failure("boot files", after=lambda: (self.tree / ("boot/config-" + KERNEL)).unlink())
        self.failure("boot files", after=lambda: write(self.tree / ("boot/initrd.img-%s.dpkg-bak" % KERNEL), b"x"))
        self.failure("initrd", after=lambda: write(self.tree / ("boot/initrd.img-" + KERNEL), b"\x28\xb5\x2f\xfd" + bytes(100)))
        self.failure("initrd", after=lambda: write(self.tree / ("boot/initrd.img-" + KERNEL), initrd_bytes(modules=("ext4",))))
        self.failure("initrd", after=lambda: write(self.tree / ("boot/initrd.img-" + KERNEL), initrd_bytes(init=False)))
        self.failure("initramfs config", after=lambda: (self.tree / B8_CONF_REL).write_bytes(b"COMPRESS=zstd\n"))
        self.failure("initramfs config", after=lambda: (self.tree / B8_CONF_REL).unlink())
        self.failure("modules.dep", after=lambda: (self.tree / ("usr/lib/modules/%s/modules.dep" % KERNEL)).write_bytes(b""))

    def test_residue_and_devices(self):
        self.failure("residue", after=lambda: (self.tree / "mirror").mkdir())
        self.failure("residue", after=lambda: write(self.tree / "usr/sbin/policy-rc.d", self.ns.B8_POLICY))
        self.failure("residue", after=lambda: write(self.tree / "proc/leak", b"x"))
        self.failure("device list", survey_mutate=lambda s, e: s["devs"].append(["sda", "b", 8, 0]))
        self.failure("device list", survey_mutate=lambda s, e: s["devs"].append(["notes", "f", 0, 0]))
        self.failure("device list", survey_mutate=lambda s, e: s["devs"].append(["null", "c", 9, 9]))
        self.failure("special files", survey_mutate=lambda s, e: s["special"].append("run/sock"))
        self.failure("network source", survey_mutate=lambda s, e: s["sources"][1].append("http://deb.debian.org/debian"))
        self.failure("os release", survey_mutate=lambda s, e: s["os_release"].update(VERSION_ID="12"))
        self.failure("apt tools", survey_mutate=lambda s, e: s.update(apt=[True, False, True]))

    def test_extra_character_nodes_are_not_fatal(self):
        self.good()
        bad, ev = self.judge(survey_mutate=lambda s, e: s["devs"].append(["loop-control", "c", 10, 237]))
        self.assertEqual(bad, {})

    def test_bound(self):
        ev = dict(a="x" * 100, boot=["a"] * 5, timing=dict(a=1))
        self.assertEqual(self.ns.b8_bound(dict(ev)), ev)
        big = dict(ev, boot=["b" * 900], timing="t" * 900, tree="r" * 500)
        out = self.ns.b8_bound(dict(big))
        self.assertTrue(out["trimmed"] and "boot" not in out and "timing" in out)   # least useful key goes first
        self.assertLessEqual(len(json.dumps(out, sort_keys=True, separators=(",", ":"))), self.ns.B8_BOUND)
        with self.assertRaises(self.ns.B7Error):
            self.ns.b8_bound(dict(ev, must_stay="z" * 3000))

    def test_link_payload(self):
        self.plan["payload"]["/usr/sbin"] = dict(package="kmod", link="../bin")
        self.installed()
        write(self.tree / B8_CONF_REL, self.ns.B8_CONF)
        try:
            (self.tree / "usr/sbin").rmdir() if not any((self.tree / "usr/sbin").iterdir()) else None
            os.symlink("../bin", self.tree / "usr/sbin")
        except (OSError, NotImplementedError):
            self.skipTest("symlinks not available")
        self.info = self.ns.b8_plan(self.plan)
        self.assertEqual(self.judge()[0], {})
        (self.tree / "usr/sbin").unlink()
        (self.tree / "usr/sbin").mkdir()
        self.assertIn("payload", self.judge()[0])


B8_CONF_REL = "etc/initramfs-tools/conf.d/hx-b8"


class Orchestration(unittest.TestCase):
    """b8_install with every dangerous step replaced by canned data; helper files are the real code's."""

    def world(self, **kw):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        w = World(tmp.name, **kw)
        w.g["B8_INITRD_MIN"] = 64
        return w

    def test_success(self):
        with Guard():
            w = self.world()
            ev = w.run()
        self.assertTrue(ev["ok"])
        self.assertEqual(ev["status"], "target-installed-verified")
        self.assertEqual(w.stages(), list(w.ns.B8_STAGES))
        self.assertEqual(ev["installed_sha256"], ev["target_sha256"])
        self.assertEqual(ev["counts"]["target"], 9)
        self.assertEqual(len(json.dumps(ev, sort_keys=True, separators=(",", ":"))), len(json.dumps(
            ev, sort_keys=True, separators=(",", ":"))))
        self.assertLessEqual(len(json.dumps(ev, sort_keys=True, separators=(",", ":"))), w.ns.B8_BOUND)
        self.assertEqual((ev["smoke"]["python"], ev["smoke"]["udev"]), ("py 3.13 sqlite 3.46.1", "257.13-1~deb13u1"))
        self.assertEqual(ev["apt"]["rc"], 0)
        self.assertEqual(ev["limits"]["free_before"], 2400000000)
        # exactly one apt run, then three smoke checks, all inside the b7 target
        argvs = [s[1] for s in w.spawns]
        self.assertEqual([a[0] for a in argvs], ["/usr/bin/apt-get", "/usr/bin/dpkg", "/usr/bin/python3", "/usr/bin/udevadm"])
        apt = argvs[0]
        debs = ["/mirror/" + r["path"] for r in sorted(w.plan["install"], key=lambda r: r["name"])]
        self.assertEqual(apt, w.ns.B8_APT + tuple(debs))
        self.assertEqual(len(debs), 4)
        self.assertTrue(all(s[0] == w.tree for s in w.spawns))
        mounts = w.spawns[0][3]
        self.assertEqual(mounts, (("proc", None, str(w.tree / "proc")), ("bind-ro", str(w.root / "mirror"), str(w.tree / "mirror"))))
        self.assertEqual(w.spawns[1][3], (("proc", None, str(w.tree / "proc")),))
        self.assertTrue(120 <= w.spawns[0][4] <= 720 - 110)
        self.assertEqual(w.spawns[1][4], 30)
        self.assertEqual(w.spawns[0][2]["DEBIAN_FRONTEND"], "noninteractive")
        self.assertEqual(dict(w.limits[0])["FSIZE"], 96 << 20)   # the fake debs are tiny: B7's floor stays
        self.assertEqual(dict(w.limits[0])["CPU"], 300)
        self.assertEqual(w.g["B7_RLIMITS"], w.ns.B7_RLIMITS)
        self.assertEqual(dict(w.g["B7_RLIMITS"])["FSIZE"], 96 << 20)    # restored after every spawn
        self.assertEqual(w.layouts, [False, True, True])
        # helper files and the mountpoint are gone; the config that drives gzip stays
        self.assertFalse(os.path.lexists(w.tree / "usr/sbin/policy-rc.d") or os.path.lexists(w.tree / "mirror"))
        self.assertEqual((w.tree / B8_CONF_REL).read_bytes(), b"COMPRESS=gzip\nMODULES=most\n")
        data = b"".join(w.serial)
        self.assertNotIn(b"HX_B7_DIAG", data)
        self.assertNotIn(b"HX_B7:", data)
        self.assertEqual(data.count(b"HX_B7_STAGE"), 0)
        self.assertEqual(w.g["B8_STATE"]["initrd"], "/boot/initrd.img-" + KERNEL)

    def fail(self, code, **kw):
        with Guard():
            w = self.world(**kw)
            with self.assertRaises(w.ns.B7Error) as cm:
                w.run()
        err = cm.exception
        self.assertEqual(err.code, code)
        self.assertLessEqual(len(err.code), 48)
        self.assertLessEqual(len(err.detail), 240)
        self.assertTrue(err.detail.isascii() and err.detail.isprintable())
        self.assertNotIn(b"HX_B7:", b"".join(w.serial))
        self.assertFalse(os.path.lexists(w.tree / "usr/sbin/policy-rc.d") or os.path.lexists(w.tree / "mirror"), "helpers left")
        self.assertEqual(dict(w.g["B7_RLIMITS"])["FSIZE"], 96 << 20)
        return w, err

    def test_apt_failure_reports_and_cleans(self):
        w, err = self.fail("b8-apt", apt=spawn_result(code=100, out=b"E: Unable to correct problems", err=b"dpkg: error"),
                           effect=lambda: None)
        self.assertIn("stage=install", err.detail)
        self.assertEqual(len(w.spawns), 1)
        data = b"".join(w.serial)
        for name in (b"b8-install-out", b"b8-install-err", b"b8-dpkg", b"b8-term"):
            self.assertIn(b"HX_B7_DIAG:" + name + b":0:", data)

    def test_apt_timeout_and_low_disk(self):
        self.fail("b8-apt", apt=spawn_result(code=None, flags=["timeout"]), effect=lambda: None)
        self.fail("b8-apt", apt=spawn_result(code=None, flags=["lowdisk"]), effect=lambda: None)
        self.fail("b8-apt", apt=spawn_result(fail=["mount", 13], code=None), effect=lambda: None)
        self.fail("b8-apt", apt=spawn_result(out=b"Reading...\nE: Sub-process /usr/bin/dpkg returned an error code (1)\n"),
                  effect=lambda: None)

    def test_apt_noise_is_tolerated(self):
        w = self.world(apt=spawn_result(out=b"x" * 1000, err=b"W: a\nN: b\n", flags=["truncated"]))
        self.assertTrue(w.run()["ok"])

    def test_supported_udev_forms(self):
        for version in (b"257", b"257.13"):
            with self.subTest(version=version), Guard():
                self.assertEqual(self.world(smoke={"/usr/bin/udevadm": spawn_result(out=version + b"\n")}).run()["smoke"]["udev"],
                                 version.decode())

    def test_smoke_failures(self):
        for text in (b"258\n", b"257.13-1~deb13u2\n", b"257\nerror\n", b"257.130\n"):
            self.fail("b8-smoke output", smoke={"/usr/bin/udevadm": spawn_result(out=text)})
        self.fail("b8-smoke output", smoke={"/usr/bin/python3": spawn_result(out=b"py 3.12 sqlite 3.1\n")})
        self.fail("b8-smoke output", smoke={"/usr/bin/dpkg": spawn_result(out=b"dpkg: problems\n")})
        self.fail("b8-smoke", smoke={"/usr/bin/udevadm": spawn_result(code=1)})
        self.fail("b8-smoke", smoke={"/usr/bin/python3": spawn_result(out=SMOKE_OUT["/usr/bin/python3"], err=b"Traceback")})

    def test_verification_failures(self):
        w, err = self.fail("b8-verification", effect=lambda: None)         # apt "succeeded" but changed nothing
        self.assertIn("package set", err.detail)
        self.assertIn("stage=audit", err.detail)
        w = self.world()
        w.effect = lambda: apply_install(w.tree, w.plan, w.extra, initrd=b"\x28\xb5\x2f\xfd" + bytes(100))
        with Guard(), self.assertRaises(w.ns.B7Error) as cm:
            w.run()
        self.assertEqual(cm.exception.code, "b8-verification")
        self.assertIn("initrd", cm.exception.detail)
        w = self.world()
        w.effect = lambda: apply_install(w.tree, w.plan, w.extra, status={"kmod": "install ok half-configured"})
        with Guard(), self.assertRaises(w.ns.B7Error) as cm:
            w.run()
        self.assertIn("package state", cm.exception.detail)

    def test_stops_before_any_mutation(self):
        def spawned(code, **kw):
            with Guard():
                w = self.world(**kw)
                with self.assertRaises(w.ns.B7Error) as cm:
                    w.run()
            self.assertEqual(cm.exception.code, code)
            self.assertEqual(w.spawns, [])
            self.assertFalse(os.path.lexists(w.tree / "usr/sbin/policy-rc.d") or os.path.lexists(w.tree / "mirror")
                             or os.path.lexists(w.tree / "etc/initramfs-tools"))
            return w
        # a changed mirror deb
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        w = World(tmp.name)
        key = "mirror/" + w.plan["install"][0]["path"]
        w.files[key] = (w.files[key][0], "0" * 64)
        with Guard(), self.assertRaises(w.ns.B7Error) as cm:
            w.run()
        self.assertEqual((cm.exception.code, w.spawns, w.stages()), ("b8-mirror file", [], ["plan", "mirror"]))
        # the inventory check itself failing
        tmp2 = tempfile.TemporaryDirectory()
        self.addCleanup(tmp2.cleanup)
        w = World(tmp2.name)

        def boom(root):
            raise w.ns.B7Error("mirror inventory")
        w.g["b7_mirror"] = boom
        with Guard(), self.assertRaises(w.ns.B7Error) as cm:
            w.run()
        self.assertEqual((cm.exception.code, w.spawns), ("b8-mirror inventory", []))
        # index disagrees with the plan
        spawned("b8-index row", tweak=lambda s, raw: raw.replace(b"Version: 0.1", b"Version: 0.2"))
        # tree is not the verified base
        tmp3 = tempfile.TemporaryDirectory()
        self.addCleanup(tmp3.cleanup)
        w = World(tmp3.name)
        write(w.tree / "boot/vmlinuz-1", b"x")
        with Guard(), self.assertRaises(w.ns.B7Error) as cm:
            w.run()
        self.assertEqual((cm.exception.code, w.spawns, w.stages()), ("b8-preflight state", [], ["plan", "mirror", "preflight"]))
        # not enough disk
        spawned("b8-resources", free=[600000000])

    def test_bad_inputs(self):
        for mutate in (lambda p: p["install"].pop(), lambda p: p.pop("payload"), lambda p: p["base"][0].update(sha256="x")):
            tmp = tempfile.TemporaryDirectory()
            self.addCleanup(tmp.cleanup)
            plan = fake_plan()[0]
            mutate(plan)
            w = World(tmp.name, plan=plan)
            calls = []
            w.g["b7_mirror"] = lambda r: calls.append(1)
            with Guard(), self.assertRaises(w.ns.B7Error) as cm:
                w.ns.b8_install(plan)
            self.assertEqual((w.stages(), calls, w.spawns), (["plan"], [], []))
            self.assertTrue(cm.exception.code.startswith("b8-"))
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        w = World(tmp.name)
        with Guard():
            for junk in (None, [], "x", 5):
                with self.assertRaises(w.ns.B7Error):
                    w.ns.b8_install(junk)

    def test_state_and_time_guards(self):
        for key in ("target", "mirror", "chroot_target", "expected_sha256"):
            tmp = tempfile.TemporaryDirectory()
            self.addCleanup(tmp.cleanup)
            w = World(tmp.name)
            w.g["B7_STATE"][key] = "elsewhere"
            with Guard(), self.assertRaises(w.ns.B7Error) as cm:
                w.run()
            self.assertEqual((cm.exception.code, w.spawns), ("b8-b7 state", []))
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        w = World(tmp.name)
        w.g["B8_WALL"] = 150
        with Guard(), self.assertRaises(w.ns.B7Error) as cm:
            w.run()
        self.assertEqual((cm.exception.code, w.spawns), ("b8-time budget", []))
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        w = World(tmp.name)
        now = [0.0]
        w.effect = lambda: (apply_install(w.tree, w.plan, w.extra), now.__setitem__(0, 800.0))   # apt "took" 800 s
        with Guard(), mock.patch("time.monotonic", lambda: now[0]), self.assertRaises(w.ns.B7Error) as cm:
            w.run()
        self.assertEqual(cm.exception.code, "b8-wall")

    def test_diag_is_bounded_and_ascii(self):
        w, err = self.fail("b8-apt", apt=spawn_result(code=1, out=b"\xff\x00" * 5000 + b"tail", err=b"e" * 9000),
                           effect=lambda: None)
        data = b"".join(w.serial)
        lines = re.findall(rb"\nHX_B7_DIAG:([a-z0-9-]+):(\d+):([A-Za-z0-9+/=]+)\n", data)
        self.assertTrue(lines)
        self.assertLessEqual(sum(len(l[2]) for l in lines) * 3 // 4, 16384 + 3 * len(lines))
        self.assertTrue(all(len(l[2]) <= 2000 for l in lines))


if __name__ == "__main__":
    unittest.main()
