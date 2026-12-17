"""Offline synthetic tests for probe.py. Nothing live: no app, guest, chroot, mount, network, device or user data.

Run (pinned interpreters only; the guard below refuses anything else):
    D:/Plans/hexGenieOS/runtime/python-no-build-s0-02-fix/Scripts/python.exe -IB os-image/tests/t3guest/test_probe.py -v
    wsl.exe -d hexgenie -u hexgenie --exec /usr/bin/python3 -IB -S os-image/tests/t3guest/test_probe.py -v
Everything the probe does to the system goes through one `Live` object that only main() builds; these
tests give run() a scripted fake instead, and a module-wide poison makes any accidental live call fail.
Static reads: sibling t3package/index.tsv (pins), probe.py source.
"""
import ast
import hashlib
import json
import os
from pathlib import Path
import stat
import sys
from types import SimpleNamespace
import unittest
from unittest import mock

PINNED = os.path.normcase("D:/Plans/hexGenieOS/runtime/python-no-build-s0-02-fix/Scripts/python.exe")


def guard():
    windows = os.path.normcase(os.path.abspath(sys.executable)) == os.path.normcase(os.path.abspath(PINNED))
    wsl = sys.platform == "linux" and sys.executable == "/usr/bin/python3" and sys.flags.no_site
    if not ((windows or wsl) and sys.flags.isolated and sys.dont_write_bytecode):
        raise SystemExit("refusing: run with the pinned python -IB (or wsl hexgenie python3 -IB -S)")


guard()
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(1, str(HERE.parent / "t3package"))
import probe as p                      # noqa: E402
import t3package as t3                 # noqa: E402

CH, BOOT = "0123456789abcdef0123456789abcdee", "3f1c2d4e-5a6b-4c7d-8e9f-0a1b2c3d4e5f"
POISON = []


def setUpModule():
    def boom(*a, **k):
        raise AssertionError("live call attempted")
    for target in ("subprocess.Popen", "subprocess.run", "os.system", "socket.create_connection",
                   "http.client.HTTPConnection", "os.killpg", "os.mkdir", "os.write"):
        POISON.append(mock.patch(target, boom, create=True))
        POISON[-1].start()
    POISON.append(mock.patch.object(p, "Live", boom))
    POISON[-1].start()


def tearDownModule():
    for patcher in POISON:
        patcher.stop()


def sha(b):
    return hashlib.sha256(b).hexdigest()


def st(mode, size=0, uid=0, gid=0, nlink=1):
    return SimpleNamespace(st_mode=mode, st_uid=uid, st_gid=gid, st_nlink=nlink, st_size=size)


HDR = "  sl  local_address rem_address   st tx_queue rx_queue tr tm->when retrnsmt   uid  timeout inode\n"


def row(addr, port, state="0A", inode=4242):
    return f"   0: {addr}:{port:04X} 00000000:0000 {state} 00000000:00000000 00:00000000 00000000     0        0 {inode} 1 0 100 0 0 10 0\n"


BIN, CLIENT = b"\x7fELF-fake-binary", b"<!doctype html><title>fake client</title>"
GOOD_FILES = {"t3": (BIN, 0o555), "client/index.html": (CLIENT, 0o444), "lib/a.so": (b"lib", 0o555), "node_modules/x/y.js": (b"js", 0o444)}


class FChild:
    def __init__(self, sysx, argv, capture):
        self.sysx, self.argv, self.capture, self.pid = sysx, argv, capture, 4000 + len(sysx.spawned)
        self.web = "--mode" in argv
        self.head, self.overflow, self.open, self.dead = sysx.version_head if not self.web else b"", False, [], False
        if self.web and sysx.listens:
            sysx.up = True

    def poll(self):
        return None if self.web and not self.dead else self.sysx.version_code

    def pump(self, seconds):
        self.sysx.t += seconds

    def drain(self, seconds):
        pass

    def kill_group(self, grace):
        self.dead = True
        if self.web:
            self.sysx.up = False
            self.sysx.leftover = self.sysx.leftover_after_stop
        return self.sysx.stop_ok


class Fake:
    """Scripted stand-in for Live. Defaults describe a perfect guest."""

    def __init__(self, files=GOOD_FILES):
        self.t, self.spawned, self.up, self.listens, self.leftover, self.leftover_after_stop = 1000.0, [], False, True, False, False
        self.version_head, self.version_code, self.stop_ok, self.mkdirs = b"0.1.16\n", 0, True, []
        self.cmdline = b"console=ttyS0 hexgenie.challenge=" + CH.encode() + b"\n"
        self.boot, self.uptime = BOOT.encode() + b"\n", b"12.3 11.0\n"
        self.caps = {k: "0000000000000000" for k in ("CapInh", "CapPrm", "CapEff", "CapBnd", "CapAmb")}
        self.nnp, self.flags, self.ifaces = "1", b"0x49\n", ["lo"]
        self.pyinfo = dict(isolated=True, nobytecode=True, nosite=True, platform="linux", impl="cpython",
                           executable=p.PYTHON, argv=[p.PROBE_PATH], file=p.PROBE_PATH)
        self.idinfo = dict(uids=(65534,) * 3, gids=(65534,) * 3, groups=[], ppid=1)
        self.env, self.serial, self.limits, self.present = ["PATH", "INVOCATION_ID", "LANG"], True, True, set()
        self.run_entries, self.run_mode, self.run_uid = [], 0o700, 65534
        self.status, self.headers, self.body, self.trunc = 200, [("X-Frame-Options", "DENY"), ("Content-Security-Policy", "default-src 'self'; frame-ancestors 'none'")], CLIENT, False
        self.extra_tcp, self.fail_read, self.fail_get = "", None, False
        self.tree = {b"/opt/hexgenie-t3": (st(stat.S_IFDIR | 0o555), None)}
        for rel, (data, mode) in files.items():
            parts = rel.split("/")
            for i in range(1, len(parts)):
                self.tree.setdefault(b"/opt/hexgenie-t3/" + "/".join(parts[:i]).encode(), (st(stat.S_IFDIR | 0o555), None))
            self.tree[b"/opt/hexgenie-t3/" + rel.encode()] = (st(stat.S_IFREG | mode, len(data)), data)

    # --- system view
    def now(self):
        return self.t

    def pid(self):
        return 77

    def net(self, name):
        if name == "tcp":
            return HDR + (row("0100007F", p.PORT) if self.up else "") + self.extra_tcp + ("" if not self.leftover else row("0100007F", p.PORT, inode=9))
        return HDR

    def read(self, path, limit, missing_ok=False):
        if self.fail_read == path:
            raise OSError("/etc/shadow SECRET-TOKEN")
        files = {
            "/proc/self/status": ("Name:\tpython3\n" + "".join(f"{k}:\t{v}\n" for k, v in self.caps.items()) + f"NoNewPrivs:\t{self.nnp}\n").encode(),
            "/sys/class/net/lo/flags": self.flags, "/proc/cmdline": self.cmdline, "/proc/uptime": self.uptime,
            "/proc/sys/kernel/random/boot_id": self.boot, "/proc/meminfo": b"MemTotal:        6029312 kB\n",
            "/proc/net/dev": b"Inter-|   Receive\n face |bytes\n    lo: 0 0\n", "/proc/net/route": b"Iface\tDestination\n",
            "/proc/net/tcp": self.net("tcp").encode(), "/proc/net/tcp6": self.net("tcp6").encode(),
            "/proc/net/udp": self.net("udp").encode(), "/proc/net/udp6": None,
        }
        if path not in files:
            raise FileNotFoundError(path)
        if files[path] is None and not missing_ok:
            raise FileNotFoundError(path)
        return files[path]

    def listdir(self, path):
        if path == "/sys/class/net":
            return self.ifaces
        if path == "/sys/block":
            return ["loop0", "ram0"]
        if path == p.RUN:
            return self.run_entries
        raise FileNotFoundError(path)

    def exists(self, path):
        return path in self.present

    def lstat(self, path):
        if path == p.RUN.encode():
            return st(stat.S_IFDIR | self.run_mode, uid=self.run_uid, gid=self.run_uid)
        return self.tree[path][0]

    def scandir(self, path):
        depth = path.count(b"/") + 1
        return [(k.rsplit(b"/", 1)[1], v[0]) for k, v in sorted(self.tree.items()) if k.startswith(path + b"/") and k.count(b"/") == depth]

    def hash_file(self, path, stat_):
        return sha(self.tree[path][1])

    def py(self):
        return self.pyinfo

    def ids(self):
        return self.idinfo

    def environ_names(self):
        return self.env

    def serial_ok(self):
        return self.serial

    def mkdir(self, path):
        self.mkdirs.append(path)

    def setlimits(self):
        return self.limits

    def spawn(self, argv, env, capture):
        assert argv[0] == p.APP_BIN and set(env) == set(p.child_env())
        child = FChild(self, argv, capture)
        self.spawned.append((argv, dict(env), capture))
        return child

    def connect(self):
        return self.up

    def get(self, timeout):
        if self.fail_get:
            raise OSError("/home/ian/.t3 SECRET-TOKEN")
        return self.status, self.headers, self.body, self.trunc

    def group_pids(self, pgid):
        return [pgid] if self.up else []

    def socket_inodes(self, pid):
        return {4242}

    def procs(self):
        return [(1, 0, "S"), (77, 65534, "R")] + ([(4001, 65534, "S")] if self.up or self.leftover else [])

    def count_tree(self, path, cap):
        return 5


def trial(fake, **pins):
    """Run with constants re-pinned to the synthetic tree, return (fake, line, decoded frame)."""
    rows = p.walk(Fake())
    base = dict(INDEX_SHA256=sha(p.index_bytes(rows)), INDEX_ROWS=len(rows), APP_SIZE=len(BIN), APP_SHA256=sha(BIN),
                CLIENT_SIZE=len(CLIENT), CLIENT_SHA256=sha(CLIENT))
    base.update(pins)
    with mock.patch.multiple(p, **base):
        line = p.run(fake)
        return line, p.decode(line)


class Pure(unittest.TestCase):
    def test_cmdline(self):
        good = b"console=ttyS0 hexgenie.challenge=" + CH.encode() + b"\n"
        self.assertEqual(p.parse_cmdline(good), CH)
        for bad in (b"console=ttyS0\n", good.replace(b"\n", b" hexgenie.challenge=" + CH.encode() + b"\n"),
                    b"x hexgenie.challenge=" + CH.upper().encode(), b"hexgenie.challenge=" + CH[:31].encode(),
                    b"hexgenie.challenge=" + b"00" * 16, b"xhexgenie.challenge=" + CH.encode(),
                    b"hexgenie.challenge=" + CH.encode() + b"0", b"hexgenie.challenge=" + CH.encode() + b" \xc3\xa9",
                    b"a=hexgenie.challenge=" + CH.encode(), b"", b" " * 9000, "text"):
            self.assertIsNone(p.parse_cmdline(bad), bad)

    def test_boot_id(self):
        self.assertEqual(p.parse_boot_id(BOOT.encode() + b"\n"), BOOT)
        for bad in (BOOT.encode(), BOOT.upper().encode() + b"\n", b"3f1c2d4e-5a6b-1c7d-8e9f-0a1b2c3d4e5f\n",
                    b"3f1c2d4e-5a6b-4c7d-7e9f-0a1b2c3d4e5f\n", b"x" * 37, None):
            self.assertIsNone(p.parse_boot_id(bad))

    def test_caps(self):
        base = Fake()
        raw = base.read("/proc/self/status", 1)
        self.assertTrue(p.caps_ok(raw))
        self.assertFalse(p.caps_ok(raw.replace(b"CapBnd:\t0000000000000000", b"CapBnd:\t000001ffffffffff")))
        self.assertFalse(p.caps_ok(raw.replace(b"CapEff:\t0000000000000000", b"CapEff:\t0000000000000001")))
        self.assertFalse(p.caps_ok(raw.replace(b"NoNewPrivs:\t1", b"NoNewPrivs:\t0")))
        self.assertFalse(p.caps_ok(raw + b"CapAmb:\t0000000000000000\n"))
        self.assertFalse(p.caps_ok(raw.replace(b"NoNewPrivs:\t1\n", b"")))
        self.assertFalse(p.caps_ok(raw.replace(b"CapAmb:\t0000000000000000\n", b"")))

    def test_network(self):
        dev, route = b"Inter\n face\n    lo: 0 0\n", b"Iface\tDestination\n"
        self.assertTrue(p.network_ok(["lo"], "0x49\n", dev, route))
        self.assertFalse(p.network_ok(["lo", "eth0"], "0x49", dev, route))
        self.assertFalse(p.network_ok(["lo"], "0x48", dev, route))          # not UP
        self.assertFalse(p.network_ok(["lo"], "0x1", dev, route))           # not LOOPBACK
        self.assertFalse(p.network_ok(["lo"], "0x49", dev + b"  eth0: 1\n", route))
        self.assertFalse(p.network_ok(["lo"], "0x49", dev, route + b"eth0\t00000000\n"))
        self.assertFalse(p.network_ok(["lo"], "zz", dev, route))
        self.assertFalse(p.network_ok(["lo"], "0x49", b"\xff", route))

    def test_sockets(self):
        raw = (HDR + row("0100007F", 3773) + row("0100007F", 9000, inode=7)).encode()
        self.assertEqual(p.parse_sockets(raw, False), [("0100007F", 3773, "0A", 4242), ("0100007F", 9000, "0A", 7)])
        self.assertEqual(p.parse_sockets(None, True), [])
        with self.assertRaises(p.Bad):
            p.parse_sockets((HDR + "garbage 1 2 3\n").encode(), False)
        loop6 = "00000000000000000000000001000000"
        self.assertTrue(p.is_loopback("0100007F", False) and p.is_loopback("0101007F", False))
        self.assertFalse(p.is_loopback("00000000", False) or p.is_loopback("0100000A", False))
        self.assertTrue(p.is_loopback(loop6, True) and not p.is_loopback("0" * 32, True))
        good = [("0100007F", 3773, "0A", 4242, False)]
        ok, listeners, want = p.socket_state(good, [])
        self.assertEqual((ok, listeners, want), (True, {4242}, 4242))
        self.assertEqual(p.socket_state(good + [("00000000", 80, "0A", 5, False)], [])[0], False)
        self.assertEqual(p.socket_state([("00000000", 3773, "0A", 4242, False)], [])[2], None)
        self.assertEqual(p.socket_state(good, [("00000000", 68, "07", 6, False)])[0], False)
        self.assertEqual(p.socket_state(good, [("00000000", 0, "07", 6, False)])[0], True)   # unbound udp socket
        self.assertEqual(p.socket_state(good + good, [])[2], None)                          # ambiguous owner
        self.assertEqual(p.socket_state(good + [("0100007F", 5, "01", 9, False)], [])[0], True)

    def test_http_classes(self):
        h = lambda **k: [(a.replace("_", "-"), b) for a, b in k.items()]
        self.assertEqual(p.xfo_class(h(X_Frame_Options="DENY")), "DENY")
        self.assertEqual(p.xfo_class(h(x_frame_options="SAMEORIGIN")), "other")
        self.assertEqual(p.xfo_class([]), "absent")
        self.assertEqual(p.xfo_class([("X-Frame-Options", "DENY"), ("x-frame-options", "DENY")]), "multiple")
        self.assertEqual(p.csp_class([("Content-Security-Policy", "default-src 'self'; Frame-Ancestors 'none'")]), "none")
        self.assertEqual(p.csp_class([("Content-Security-Policy", "frame-ancestors 'self'")]), "self")
        self.assertEqual(p.csp_class([("Content-Security-Policy", "frame-ancestors 'none' https://x")]), "other")
        self.assertEqual(p.csp_class([("Content-Security-Policy", "frame-ancestors *")]), "other")
        self.assertEqual(p.csp_class([("Content-Security-Policy", "default-src 'none'")]), "absent")
        self.assertEqual(p.csp_class([("Content-Security-Policy-Report-Only", "frame-ancestors 'none'")]), "absent")
        self.assertEqual(p.csp_class([("Content-Security-Policy", "frame-ancestors 'none'; frame-ancestors 'none'")]), "multiple")
        self.assertEqual(p.csp_class([("Content-Security-Policy", "frame-ancestors 'none'")] * 2), "multiple")

    def test_version(self):
        for head in (b"0.1.16\n", b"t3 v0.1.16\n", b"T3 Code 0.1.16"):
            self.assertTrue(p.version_ok(head, 0), head)
        for head, code in ((b"0.1.16\n", 1), (b"10.1.16\n", 0), (b"0.1.160\n", 0), (b"0.1.16.1\n", 0), (b"0.1.15\n", 0),
                           (b"\xff0.1.16", 0), (b"0.1.16 " + b"x" * 600, 0), (b"", 0)):
            self.assertFalse(p.version_ok(head, code), head)

    def test_index_bytes_matches_t3package(self):
        rows = [("", "d", 0, 0o755, ""), ("t3", "f", 5, 0o755, "a" * 64), ("client", "d", 0, 0o755, ""),
                ("client/\u00e9.js", "f", 1, 0o644, "b" * 64), ("client/z.js", "f", 2, 0o644, "c" * 64), ("client/Z", "f", 0, 0o644, "d" * 64)]
        ref = t3.index_bytes([(f"{t3.ROOT_DIR}/{r[0]}".rstrip("/"), *r[1:]) for r in rows])
        self.assertEqual(p.index_bytes(rows), ref)

    def test_pins_match_the_package_verifier_and_index(self):
        self.assertEqual((p.ROOT_DIR, p.APP_SIZE, p.APP_SHA256, p.INDEX_SHA256, p.VERSION),
                         (t3.ROOT_DIR, 170626673, t3.T3_SHA256, t3.INDEX_SHA256, "0.1.16"))
        raw = (HERE.parent / "t3package/index.tsv").read_bytes()
        self.assertEqual(sha(raw), p.INDEX_SHA256)
        lines = raw.decode().split("\n")[:-1]
        self.assertEqual(len(lines), p.INDEX_ROWS)
        found = {r.split("\t")[0]: r.split("\t") for r in lines}
        self.assertEqual(found[f"{p.ROOT_DIR}/t3"][1:], ["f", str(p.APP_SIZE), "0755", p.APP_SHA256])
        self.assertEqual(found[f"{p.ROOT_DIR}/client/index.html"][1:], ["f", str(p.CLIENT_SIZE), "0644", p.CLIENT_SHA256])
        self.assertEqual(found[p.ROOT_DIR][1:], ["d", "0", "0755", "-"])

    def test_gate_covers_everything_before_the_app_runs(self):
        names = p.CHECKS
        self.assertEqual(len(set(names)), len(names))
        self.assertEqual(p.GATE, names[:names.index("version")])
        for n in ("python", "identity", "caps", "state", "limits", "tree", "binary", "client_file", "providers", "network"):
            self.assertIn(n, p.GATE)


class Frames(unittest.TestCase):
    def doc(self, **over):
        checks = {n: True for n in p.CHECKS}
        d = dict(schema=p.SCHEMA, checks=checks, status="PASS", challenge=CH, boot_id=BOOT, app_sha256=p.APP_SHA256,
                 tree_sha256=p.INDEX_SHA256, version=p.VERSION, http_status=200, body_bytes=p.CLIENT_SIZE,
                 body_sha256=p.CLIENT_SHA256, xfo="DENY", csp_frame_ancestors="none", extra_listeners=0,
                 state_entries=12, mem_mib=5888, block_devices=0, elapsed_ms=4321)
        d.update(over)
        return d

    def test_roundtrip_and_acceptance(self):
        line = p.encode(self.doc())
        self.assertTrue(line.startswith(b"HX_T3_V1:") and line.endswith(b"\n") and line.count(b"\n") == 1)
        line.decode("ascii")
        self.assertLess(len(line), 1200)
        self.assertEqual(p.decode(line), self.doc())
        self.assertEqual(p.accept(line, CH, BOOT), self.doc())

    def test_worst_case_size_is_far_below_the_bound(self):
        line = p.encode(self.doc(elapsed_ms=10 ** 9, state_entries=10 ** 9, mem_mib=10 ** 9, body_bytes=10 ** 9))
        self.assertLess(len(line), p.MAX_FRAME // 2)

    def test_decode_rejects_noncanonical_and_malformed(self):
        line = p.encode(self.doc())
        body = line[len(p.PREFIX):-1]
        d = json.loads(body)
        bads = [line[:-1], line + b"\n", line + b"x", b" " + line, line.replace(b"HX_T3_V1:", b"HX_T3_V2:"), line + line,
                p.PREFIX + json.dumps(d, indent=1).encode() + b"\n", p.PREFIX + json.dumps(d).encode() + b"\n",
                p.PREFIX + b"[]\n", p.PREFIX + b"nan\n", p.PREFIX + b"{" * 5000 + b"\n", line.decode(), b"x" * 3000]
        for bad in bads:
            with self.assertRaises(p.Bad, msg=bad[:40]):
                p.decode(bad)

    def test_decode_rejects_inconsistent_values(self):
        cases = [dict(status="FAIL"), dict(checks={**self.doc()["checks"], "xfo": False}), dict(checks={"python": True}),
                 dict(checks={**self.doc()["checks"], "python": 1}), dict(schema="x"), dict(challenge=CH.upper()),
                 dict(boot_id="x"), dict(app_sha256="A" * 64), dict(body_bytes=-1), dict(body_bytes=True), dict(xfo="deny"),
                 dict(csp_frame_ancestors="*"), dict(version="0.1.15"), dict(elapsed_ms=1.5)]
        for over in cases:
            doc = self.doc(**over)
            line = p.PREFIX + json.dumps(doc, sort_keys=True, separators=(",", ":")).encode() + b"\n"
            with self.assertRaises(p.Bad, msg=over):
                p.decode(line)
        with self.assertRaises(p.Bad):
            p.decode(p.PREFIX + json.dumps({**self.doc(), "extra": 1}, sort_keys=True, separators=(",", ":")).encode() + b"\n")

    def test_accept_demands_binding_and_pins(self):
        for over in (dict(challenge="f" * 31 + "e"), dict(boot_id="0" * 8 + BOOT[8:]), dict(app_sha256="0" * 64),
                     dict(tree_sha256="0" * 64), dict(body_sha256="0" * 64), dict(http_status=404), dict(xfo="other"),
                     dict(csp_frame_ancestors="self"), dict(body_bytes=1)):
            with self.assertRaises(p.Bad, msg=over):
                p.accept(p.encode(self.doc(**over)), CH, BOOT)
        failed = self.doc(status="FAIL", checks={**self.doc()["checks"], "residue": False})
        with self.assertRaises(p.Bad):
            p.accept(p.encode(failed), CH, BOOT)
        self.assertEqual(p.decode(p.encode(failed))["status"], "FAIL")


class Walk(unittest.TestCase):
    def test_good_tree(self):
        rows = p.walk(Fake())
        self.assertEqual(sorted(r[0] for r in rows), ["", "client", "client/index.html", "lib", "lib/a.so", "node_modules", "node_modules/x", "node_modules/x/y.js", "t3"])
        self.assertEqual(dict((r[0], r) for r in rows)["t3"], ("t3", "f", len(BIN), 0o755, sha(BIN)))

    def bad(self, mutate):
        f = Fake()
        mutate(f)
        with self.assertRaises(p.Bad):
            p.walk(f)

    def test_rejections(self):
        T = b"/opt/hexgenie-t3/"
        self.bad(lambda f: f.tree.__setitem__(T + b"t3", (st(stat.S_IFLNK | 0o777), b"")))
        self.bad(lambda f: f.tree.__setitem__(T + b"t3", (st(stat.S_IFREG | 0o4755, 1), b"x")))
        self.bad(lambda f: f.tree.__setitem__(T + b"t3", (st(stat.S_IFREG | 0o775, 1), b"x")))
        self.bad(lambda f: f.tree.__setitem__(T + b"t3", (st(stat.S_IFREG | 0o700, 1), b"x")))
        self.bad(lambda f: f.tree.__setitem__(T + b"t3", (st(stat.S_IFREG | 0o555, 1, uid=65534), b"x")))
        self.bad(lambda f: f.tree.__setitem__(T + b"t3", (st(stat.S_IFREG | 0o555, 1, gid=65534), b"x")))
        self.bad(lambda f: f.tree.__setitem__(T + b"t3", (st(stat.S_IFREG | 0o555, 1, nlink=2), b"x")))
        self.bad(lambda f: f.tree.__setitem__(T + b"t3", (st(stat.S_IFCHR | 0o555, 0), b"")))
        self.bad(lambda f: f.tree.__setitem__(T + b"client", (st(stat.S_IFDIR | 0o775), None)))
        self.bad(lambda f: f.tree.__setitem__(b"/opt/hexgenie-t3", (st(stat.S_IFDIR | 0o555, uid=65534), None)))
        self.bad(lambda f: f.tree.__setitem__(T + b"\xff", (st(stat.S_IFREG | 0o444, 0), b"")))
        self.bad(lambda f: f.tree.__setitem__(T + b"huge", (st(stat.S_IFREG | 0o444, p.MAX_TREE_BYTES + 1), b"")))

    def test_owner_write_is_removed(self):
        T = b"/opt/hexgenie-t3/"
        for mode in (0o644, 0o755):
            self.bad(lambda f: f.tree.__setitem__(T + b"t3", (st(stat.S_IFREG | mode, 1), b"x")))
        self.bad(lambda f: f.tree.__setitem__(T + b"client", (st(stat.S_IFDIR | 0o755), None)))

    def test_bounds(self):
        f = Fake()
        deep = b"/opt/hexgenie-t3"
        for i in range(p.MAX_DEPTH + 2):
            deep += b"/d"
            f.tree[deep] = (st(stat.S_IFDIR | 0o555), None)
        with self.assertRaises(p.Bad):
            p.walk(f)
        g = Fake()
        for i in range(p.MAX_MEMBERS + 1):
            g.tree[b"/opt/hexgenie-t3/n%d" % i] = (st(stat.S_IFREG | 0o444, 0), b"")
        with self.assertRaises(p.Bad):
            p.walk(g)


class Trial(unittest.TestCase):
    def passing(self):
        fake = Fake()
        line, doc = trial(fake)
        return fake, line, doc

    def test_perfect_guest_passes(self):
        fake, line, doc = self.passing()
        self.assertEqual(doc["status"], "PASS", {k: v for k, v in doc["checks"].items() if not v})
        self.assertEqual((doc["challenge"], doc["boot_id"], doc["version"], doc["http_status"], doc["xfo"], doc["csp_frame_ancestors"]),
                         (CH, BOOT, "0.1.16", 200, "DENY", "none"))
        self.assertEqual((doc["mem_mib"], doc["block_devices"], doc["extra_listeners"], doc["state_entries"]), (5888, 0, 0, 5))
        self.assertEqual(len(fake.spawned), 2)
        (vargv, venv, vcap), (wargv, wenv, wcap) = fake.spawned
        self.assertEqual(vargv, [p.APP_BIN, "--version"])
        self.assertEqual(wargv, [p.APP_BIN, "--mode", "web", "--host", "127.0.0.1", "--port", "3773", "--no-browser"])
        self.assertEqual((vcap, wcap), (True, False))
        self.assertEqual(venv, wenv)
        self.assertEqual(venv["T3CODE_DISABLE_AUTO_UPDATE"], "1")
        self.assertEqual((venv["T3CODE_TELEMETRY_ENABLED"], venv["T3CODE_OTEL_SDK_DISABLED"], venv["DO_NOT_TRACK"]), ("false", "true", "1"))
        self.assertEqual(venv["PATH"], "/usr/bin:/bin")
        for k, v in venv.items():
            if k.startswith(("XDG_", "T3CODE_HOME", "HOME", "TMPDIR")):
                self.assertTrue(v.startswith(p.RUN + "/"), k)
        self.assertEqual(fake.mkdirs[:3], [p.RUN + "/home", p.RUN + "/t3", p.RUN + "/tmp"])

    def test_group_list_cannot_add_a_distinct_group(self):
        for groups in ([], [65534], [0], [65534, 4], [65534, 65534]):
            with self.subTest(groups=groups):
                guest = Fake()
                guest.idinfo["groups"] = groups
                _, report = trial(guest)
                allowed = groups in ([], [65534])
                self.assertIs(report["checks"]["identity"], allowed)
                self.assertEqual(len(guest.spawned), 2 if allowed else 0)

    def test_environment_is_a_whitelist_without_ambient_state(self):
        env = p.child_env()
        self.assertEqual(sorted(env), sorted(["PATH", "HOME", "T3CODE_HOME", "TMPDIR", "XDG_CONFIG_HOME", "XDG_DATA_HOME", "XDG_CACHE_HOME",
                                              "XDG_STATE_HOME", "XDG_RUNTIME_DIR", "T3CODE_DISABLE_AUTO_UPDATE", "T3CODE_TELEMETRY_ENABLED",
                                              "T3CODE_OTEL_SDK_DISABLED", "DO_NOT_TRACK"]))
        self.assertFalse([k for k in env if p.SECRET_NAME.search(k)])

    INJECT = {
        "python": lambda f: f.pyinfo.update(isolated=False),
        "identity": lambda f: f.idinfo.update(uids=(0, 65534, 65534)),
        "caps": lambda f: f.caps.update(CapBnd="000001ffffffffff"),
        "serial": lambda f: setattr(f, "serial", False),
        "network": lambda f: setattr(f, "ifaces", ["lo", "eth0"]),
        "cmdline": lambda f: setattr(f, "cmdline", b"console=ttyS0\n"),
        "boot": lambda f: setattr(f, "uptime", b"99999.0 1.0\n"),
        "env": lambda f: f.env.append("OPENAI_API_KEY"),
        "providers": lambda f: f.present.add("/usr/local/bin/codex"),
        "state": lambda f: setattr(f, "run_entries", ["old"]),
        "limits": lambda f: setattr(f, "limits", False),
        "tree": lambda f: f.tree.__setitem__(b"/opt/hexgenie-t3/extra", (st(stat.S_IFREG | 0o444, 1), b"x")),
        "binary": lambda f: f.tree.__setitem__(b"/opt/hexgenie-t3/t3", (st(stat.S_IFREG | 0o555, 3), b"bad")),
        "client_file": lambda f: f.tree.__setitem__(b"/opt/hexgenie-t3/client/index.html", (st(stat.S_IFREG | 0o444, 3), b"bad")),
        "version": lambda f: setattr(f, "version_head", b"9.9.9\n"),
        "launch": lambda f: setattr(f, "listens", False),
        "sockets": lambda f: setattr(f, "extra_tcp", row("00000000", 8080, inode=88)),
        "get": lambda f: setattr(f, "status", 302),
        "body": lambda f: setattr(f, "body", CLIENT + b" "),
        "xfo": lambda f: setattr(f, "headers", [("Content-Security-Policy", "frame-ancestors 'none'")]),
        "csp": lambda f: setattr(f, "headers", [("X-Frame-Options", "DENY"), ("Content-Security-Policy", "frame-ancestors 'self'")]),
        "stop": lambda f: setattr(f, "stop_ok", False),
        "residue": lambda f: setattr(f, "leftover_after_stop", True),
    }

    def test_every_check_can_fail_and_fails_closed(self):
        self.assertEqual(set(self.INJECT), set(p.CHECKS))
        for name, inject in self.INJECT.items():
            with self.subTest(name):
                fake = Fake()
                inject(fake)
                line, doc = trial(fake)
                self.assertEqual(doc["status"], "FAIL")
                self.assertFalse(doc["checks"][name], name)
                spawned = len(fake.spawned)
                if name in p.GATE:
                    self.assertEqual(spawned, 0, "the app must never run when the guest or tree is wrong")
                elif name == "version":
                    self.assertEqual(spawned, 1)
                if name in ("python", "identity", "caps", "state", "limits"):
                    self.assertFalse(doc["checks"]["tree"], "later phases do not run after a failed gate")

    def test_nothing_unseen_is_reported_passing(self):
        fake = Fake()
        fake.fail_read = "/proc/cmdline"
        line, doc = trial(fake)
        self.assertEqual((doc["status"], doc["challenge"], len(fake.spawned)), ("FAIL", None, 0))
        self.assertFalse(doc["checks"]["cmdline"])

    def test_exceptions_in_later_phases_still_stop_children_and_emit_once(self):
        fake = Fake()
        fake.fail_get = True
        line, doc = trial(fake)
        self.assertEqual(doc["status"], "FAIL")
        self.assertFalse(doc["checks"]["get"])
        self.assertTrue(doc["checks"]["stop"] and doc["checks"]["residue"])
        self.assertFalse(fake.up)
        self.assertEqual(line.count(b"\n"), 1)

    def test_frame_never_carries_paths_logs_or_exception_text(self):
        fake = Fake()
        fake.fail_get = True
        fake.version_head = b"SECRET-TOKEN /home/ian/.t3 sk-ant-xyz\n"
        line, _ = trial(fake)
        fake2 = Fake()
        fake2.fail_read = "/proc/self/status"
        line2, _ = trial(fake2)
        fake3 = Fake()
        fake3.version_head = fake.version_head
        line3, _ = trial(fake3)
        for blob in (line, line2, line3):
            for needle in (b"SECRET", b"/home", b"/etc", b"/opt", b"/run", b"sk-", b"Traceback", b"t3code"):
                self.assertNotIn(needle, blob)

    def test_challenge_and_boot_id_are_echoed_and_bound(self):
        fake, line, doc = self.passing()
        self.assertEqual(p.decode(line)["challenge"], CH)
        other = Fake()
        other.cmdline = b"hexgenie.challenge=" + b"ab01" * 8 + b"\n"
        _, doc2 = trial(other)
        self.assertEqual(doc2["challenge"], "ab01" * 8)
        with self.assertRaises(p.Bad):
            p.accept(p.encode(doc2), CH, BOOT)

    def test_busy_port_before_launch_blocks_the_web_run(self):
        fake = Fake()
        fake.extra_tcp = row("0100007F", p.PORT, inode=31)
        _, doc = trial(fake)
        self.assertEqual(doc["status"], "FAIL")
        self.assertEqual(len(fake.spawned), 1)           # only --version; web never started
        self.assertFalse(doc["checks"]["launch"])

    def test_version_exit_failure_and_hang_fail(self):
        for attrs in (dict(version_code=1), dict(version_code=None)):
            fake = Fake()
            fake.__dict__.update(attrs)
            _, doc = trial(fake)
            self.assertFalse(doc["checks"]["version"], attrs)
            self.assertEqual(len(fake.spawned), 1)

    def test_total_budget_stops_before_the_app_starts(self):
        fake = Fake()
        calls = iter(range(10 ** 6))
        fake.now = lambda: 1000.0 + (400 if next(calls) > 0 else 0)
        _, doc = trial(fake)
        self.assertEqual((doc["status"], len(fake.spawned)), ("FAIL", 0))


class Static(unittest.TestCase):
    SRC = (HERE / "probe.py").read_text(encoding="utf-8")

    def test_imports_are_stdlib_and_small(self):
        tree = ast.parse(self.SRC)
        names = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                names |= {a.name for a in node.names}
            elif isinstance(node, ast.ImportFrom):
                names.add(node.module)
        self.assertEqual(names, {"hashlib", "json", "os", "re", "stat", "sys", "subprocess", "select", "signal", "time",
                                 "resource", "socket", "http.client"})

    def test_no_shell_eval_or_unsafe_calls(self):
        for needle in ("shell=True", "os.system", "eval(", "exec(", "pickle", "urllib", "requests", "input(", "print(",
                       "getenv", "environ.get", "environ[", "expanduser", "chmod", "setuid", "setgid", "sudo"):
            self.assertNotIn(needle, self.SRC, needle)
        self.assertEqual(self.SRC.count("subprocess.Popen"), 1)
        self.assertEqual(self.SRC.count('"GET"'), 1)
        self.assertEqual(self.SRC.count("conn.request("), 1)

    def test_main_refuses_off_linux_and_import_has_no_side_effects(self):
        with mock.patch.object(p.sys, "platform", "win32"):
            with self.assertRaises(SystemExit):
                p.main()
        self.assertEqual(p.__name__, "probe")

    def test_no_bare_open_builtin(self):
        self.assertFalse([n for n in ast.walk(ast.parse(self.SRC)) if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id == "open"])

    def test_files_are_ascii_lf(self):
        for name in ("probe.py", "test_probe.py", "README.md"):
            blob = (HERE / name).read_bytes()
            self.assertNotIn(b"\r", blob, name)
            self.assertTrue(blob.endswith(b"\n") and not blob.endswith(b"\n\n"), name)
            blob.decode("utf-8")

    def test_probe_is_a_sibling_new_file_only(self):
        self.assertEqual(sorted(x.name for x in HERE.iterdir() if x.is_file()), ["README.md", "probe.py", "test_probe.py"])


if __name__ == "__main__":
    unittest.main()
