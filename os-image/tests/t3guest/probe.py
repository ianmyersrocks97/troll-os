"""Guest-side probe for one stock T3 0.1.16 web client in a disposable no-NIC Debian guest.

Runs as /usr/lib/hexgenie-t3/probe.py, uid=gid=65534, `python3 -IB -S`, stdlib only, once per boot.
It checks the guest, hashes the installed app tree, runs `t3 --version` and `t3 --mode web` as
children on loopback, does ONE `GET /`, tears the whole process group down, and prints exactly one
canonical ASCII line `HX_T3_V1:<json>\\n` (<= 2048 bytes) on stdout (the serial console).

Fail closed: every check starts False and becomes True only when its evidence was seen. The frame
carries fixed enums, integers and hex digests only: never log text, key material, paths, or
exception text. Application output is drained and discarded (only a bounded head is matched for the
version). No owner settings, provider state or user data are read; no provider job or key pairing is
started; the only request is `GET /` through http.client (no proxy, no redirect following).

Offline: importing this module has no side effects. Everything live goes through the `Live` class,
which only `main()` builds; tests substitute a fake with the same methods.
"""
import hashlib
import json
import os
import re
import stat
import sys

SCHEMA = "hexgenie-t3-probe-v1"
PREFIX = b"HX_T3_V1:"
MAX_FRAME = 2048

PROBE_PATH = "/usr/lib/hexgenie-t3/probe.py"
PYTHON = "/usr/bin/python3"
APP_ROOT = "/opt/hexgenie-t3"
APP_BIN = APP_ROOT + "/t3"
RUN = "/run/hexgenie-t3"
HOST, PORT = "127.0.0.1", 3773
NOBODY = 65534
VERSION = "0.1.16"

ROOT_DIR = "t3-0.1.16-linux-x64"          # the archive root the stager strips
APP_SIZE = 170626673
APP_SHA256 = "2b1bf68473172390ea36885fb73cb5ef1c93e1d5f8d6afcfc380ae607a1f3957"
CLIENT_SIZE = 23678                         # client/index.html in the archive index
CLIENT_SHA256 = "3a391f2ed19a3661b8813a950f12fe1d08369dd0c2876099ef37c080f7a25f75"
INDEX_SHA256 = "8ea6e15547b74b9eee75cde106e7f9f1dde7252d2a99d4dcd016afc280b87cd1"   # t3package index.tsv
INDEX_ROWS = 4698

MiB = 1 << 20
MAX_MEMBERS = 8192
MAX_DEPTH = 24
MAX_TREE_BYTES = 640 * MiB
MAX_BODY = 256 * 1024
LOG_LIMIT = 4 * MiB
HEAD_KEEP = 512
UPTIME_MAX = 900
T_TOTAL, T_TREE, T_VERSION, T_START, T_GET, T_STOP = 300.0, 150.0, 30.0, 90.0, 20.0, 8.0

CHECKS = ("python", "identity", "caps", "serial", "network", "cmdline", "boot", "env", "providers",
          "state", "limits", "tree", "binary", "client_file", "version", "launch", "sockets", "get",
          "body", "xfo", "csp", "stop", "residue")
PRE = CHECKS[:CHECKS.index("tree")]         # must all pass before the tree is read
GATE = CHECKS[:CHECKS.index("version")]     # must all pass before the app is ever executed
SECRET_NAME = re.compile(r"KEY|TOKEN|SECRET|PASSW|CREDENTIAL|AUTH|COOKIE|SESSION", re.I)
PROVIDER_NAMES = ("claude", "codex", "gemini", "opencode", "cursor-agent", "cursor", "copilot", "aider", "goose")
PATH_DIRS = ("/usr/bin", "/bin")
EXTRA_PATH_DIRS = ("/usr/local/bin", "/usr/local/sbin", "/usr/sbin", "/sbin")
HEX32 = re.compile(r"[0-9a-f]{32}\Z")
UUID4 = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}\Z")
VERSION_RE = re.compile(r"(?<![0-9A-Za-z.])v?" + re.escape(VERSION) + r"(?![0-9A-Za-z.])")


class Bad(ValueError):
    """Internal. Never reaches the frame as text."""


def need(ok, why="check"):
    if not ok:
        raise Bad(why)


def sha(blob):
    return hashlib.sha256(blob).hexdigest()


# ---------------------------------------------------------------- pure parsers

def parse_cmdline(raw):
    """The one hexgenie.challenge=<32 lowercase hex> token, or None."""
    if not (isinstance(raw, bytes) and 0 < len(raw) <= 8192 and re.fullmatch(rb"[\x20-\x7e\t]+\n?", raw)):
        return None
    hits = [a for a in raw.split() if b"hexgenie.challenge" in a]
    if len(hits) != 1 or not hits[0].startswith(b"hexgenie.challenge="):
        return None
    value = hits[0].partition(b"=")[2].decode("ascii")
    if HEX32.match(value) and len(set(bytes.fromhex(value))) > 1:
        return value
    return None


def parse_boot_id(raw):
    if isinstance(raw, bytes) and len(raw) == 37 and raw.endswith(b"\n"):
        try:
            text = raw[:-1].decode("ascii")
        except UnicodeDecodeError:
            return None
        return text if UUID4.match(text) else None
    return None


def caps_ok(raw):
    """All capability sets empty and NoNewPrivs=1, each field present exactly once."""
    lines = raw.splitlines()
    for key in (b"CapInh", b"CapPrm", b"CapEff", b"CapBnd", b"CapAmb"):
        vals = [s.split(b":", 1)[1].strip() for s in lines if s.startswith(key + b":")]
        if not (len(vals) == 1 and re.fullmatch(rb"[0-9a-f]{16}", vals[0]) and int(vals[0], 16) == 0):
            return False
    return [s.split() for s in lines if s.startswith(b"NoNewPrivs:")] == [[b"NoNewPrivs:", b"1"]]


def network_ok(ifaces, lo_flags, net_dev, route):
    """Exactly one interface, lo, UP and LOOPBACK, no route row, /proc/net/dev lists only lo."""
    try:
        flags = int(lo_flags.strip(), 16)
        names = [ln.split(":", 1)[0].strip() for ln in net_dev.decode("ascii").splitlines()[2:] if ln.strip()]
        rows = route.decode("ascii").splitlines()[1:]
    except (ValueError, UnicodeDecodeError, AttributeError):
        return False
    return ifaces == ["lo"] and flags & 0x9 == 0x9 and names == ["lo"] and not [r for r in rows if r.strip()]


def parse_sockets(raw, v6):
    """/proc/net/{tcp,tcp6,udp,udp6} -> [(address_hex, port, state, inode)]; None (file absent) -> []."""
    if raw is None:
        return []
    out = []
    for ln in raw.decode("ascii").splitlines()[1:]:
        f = ln.split()
        if not f:
            continue
        addr, _, port = f[1].partition(":")
        need(len(f) >= 10 and len(addr) == (32 if v6 else 8) and re.fullmatch(r"[0-9A-F]+", addr) and len(port) == 4,
             "socket row")
        out.append((addr, int(port, 16), f[3], int(f[9])))
    return out


def is_loopback(addr, v6):
    if not v6:
        return addr[6:8] == "7F"                              # 127.0.0.0/8, little-endian words
    return addr == "00000000000000000000000001000000"        # ::1


def socket_state(tcp, udp):
    """tcp/udp are lists of (addr, port, state, inode, v6). -> (ok, listener_inodes, expected_inode)."""
    listeners = [r for r in tcp if r[2] == "0A"]
    ok = all(is_loopback(r[0], r[4]) for r in listeners)
    ok = ok and all(is_loopback(r[0], r[4]) for r in udp if r[1] != 0)
    ok = ok and all(is_loopback(r[0], r[4]) for r in tcp if r[2] != "0A")
    want = [r for r in listeners if r[0] == "0100007F" and r[1] == PORT and not r[4]]
    return ok, {r[3] for r in listeners}, (want[0][3] if len(want) == 1 else None)


def header_values(headers, name):
    return [v for k, v in headers if k.lower() == name]


def xfo_class(headers):
    vals = header_values(headers, "x-frame-options")
    return "absent" if not vals else "multiple" if len(vals) > 1 else "DENY" if vals[0].strip() == "DENY" else "other"


def csp_class(headers):
    vals = header_values(headers, "content-security-policy")
    if not vals:
        return "absent"
    if len(vals) > 1:
        return "multiple"
    found = [d.split() for d in vals[0].split(";") if d.split() and d.split()[0].lower() == "frame-ancestors"]
    if not found:
        return "absent"
    if len(found) > 1:
        return "multiple"
    return {("'none'",): "none", ("'self'",): "self"}.get(tuple(found[0][1:]), "other")


def version_ok(head, code):
    try:
        text = head.decode("ascii")
    except UnicodeDecodeError:
        return False
    return code == 0 and len(head) < HEAD_KEEP and bool(VERSION_RE.search(text))


def index_bytes(rows):
    """rows = (relative_path, 'd'|'f', size, mode, sha256-or-''); same bytes as t3package.index_bytes."""
    out = []
    for rel, kind, size, mode, digest in rows:
        p = ROOT_DIR + ("/" + rel if rel else "")
        out.append((p.encode("utf-8"), f"{p}\t{kind}\t{size}\t{mode:04o}\t{digest or '-'}\n"))
    return "".join(t for _, t in sorted(out)).encode("utf-8")


def walk(s):
    """Strict walk of the installed app tree: root-owned regular files and directories only."""
    rows, total = [], 0
    top = APP_ROOT.encode()
    stack = [(top, "", 0, s.lstat(top))]
    while stack:
        path, rel, depth, st = stack.pop()
        need(len(rows) < MAX_MEMBERS and depth <= MAX_DEPTH, "bounds")
        need(st.st_uid == 0 and st.st_gid == 0 and stat.S_IMODE(st.st_mode) & 0o7222 == 0, "owner or mode")
        if stat.S_ISDIR(st.st_mode):
            need(stat.S_IMODE(st.st_mode) == 0o555, "dir mode")
            rows.append((rel, "d", 0, 0o755, ""))
            for name, est in s.scandir(path):
                try:
                    text = name.decode("utf-8")
                except UnicodeDecodeError:
                    raise Bad("name") from None
                need(text and "/" not in text and text not in (".", "..") and "\0" not in text, "name")
                stack.append((path + b"/" + name, rel + "/" + text if rel else text, depth + 1, est))
        else:
            need(stat.S_ISREG(st.st_mode) and st.st_nlink == 1 and stat.S_IMODE(st.st_mode) in (0o444, 0o555), "file kind")
            total += st.st_size
            need(total <= MAX_TREE_BYTES, "tree bytes")
            # Restore the one removed owner-write bit for comparison with the archive index only.
            rows.append((rel, "f", st.st_size, stat.S_IMODE(st.st_mode) | 0o200, s.hash_file(path, st)))
    return rows


def encode(doc):
    line = PREFIX + json.dumps(doc, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False).encode("ascii") + b"\n"
    need(len(line) <= MAX_FRAME, "frame length")
    return line


def decode(line):
    """Strict inverse of encode for host-side use. Raises Bad unless the line is canonical and well formed."""
    need(type(line) is bytes and line.startswith(PREFIX) and line.endswith(b"\n") and len(line) <= MAX_FRAME
         and line.count(b"\n") == 1, "frame")
    try:
        doc = json.loads(line[len(PREFIX):-1].decode("ascii"))
    except (ValueError, UnicodeDecodeError, RecursionError):
        raise Bad("json") from None
    need(type(doc) is dict and encode(doc) == line, "canonical")
    need(doc.get("schema") == SCHEMA and set(doc) == set(FIELDS), "fields")
    checks = doc["checks"]
    need(type(checks) is dict and tuple(sorted(checks)) == tuple(sorted(CHECKS))
         and all(type(v) is bool for v in checks.values()), "checks")
    need(doc["status"] == ("PASS" if all(checks.values()) else "FAIL"), "status")
    digest = lambda v: v is None or type(v) is str and re.fullmatch("[0-9a-f]{64}", v) is not None
    count = lambda v: v is None or type(v) is int and 0 <= v <= 10 ** 9
    need((doc["challenge"] is None or type(doc["challenge"]) is str and HEX32.match(doc["challenge"]))
         and (doc["boot_id"] is None or type(doc["boot_id"]) is str and UUID4.match(doc["boot_id"]))
         and digest(doc["app_sha256"]) and digest(doc["tree_sha256"]) and digest(doc["body_sha256"])
         and doc["version"] in (None, VERSION) and doc["xfo"] in XFO and doc["csp_frame_ancestors"] in CSP
         and all(count(doc[k]) for k in ("body_bytes", "elapsed_ms", "extra_listeners", "state_entries", "mem_mib",
                                         "block_devices", "http_status")), "values")
    return doc


XFO = ("absent", "multiple", "DENY", "other")
CSP = ("absent", "multiple", "none", "self", "other")
FIELDS = ("app_sha256", "block_devices", "boot_id", "challenge", "checks", "csp_frame_ancestors", "elapsed_ms",
          "extra_listeners", "http_status", "body_bytes", "body_sha256", "mem_mib", "schema", "state_entries",
          "status", "tree_sha256", "version", "xfo")


def accept(line, challenge, boot_id):
    """Host-side acceptance of a PASS frame for this trial (the host should re-implement, not trust, this)."""
    doc = decode(line)
    need(doc["challenge"] == challenge and doc["boot_id"] == boot_id and doc["status"] == "PASS", "binding")
    want = dict(app_sha256=APP_SHA256, tree_sha256=INDEX_SHA256, version=VERSION, http_status=200,
                body_sha256=CLIENT_SHA256, body_bytes=CLIENT_SIZE, xfo="DENY", csp_frame_ancestors="none")
    need(all(doc[k] == v for k, v in want.items()), "pins")
    return doc


# ---------------------------------------------------------------- the trial

def child_env():
    x = RUN + "/xdg"
    return {"PATH": ":".join(PATH_DIRS), "HOME": RUN + "/home", "T3CODE_HOME": RUN + "/t3", "TMPDIR": RUN + "/tmp",
            "XDG_CONFIG_HOME": x + "/config", "XDG_DATA_HOME": x + "/data", "XDG_CACHE_HOME": x + "/cache",
            "XDG_STATE_HOME": x + "/state", "XDG_RUNTIME_DIR": x + "/run",
            "T3CODE_DISABLE_AUTO_UPDATE": "1", "T3CODE_TELEMETRY_ENABLED": "false",
            "T3CODE_OTEL_SDK_DISABLED": "true", "DO_NOT_TRACK": "1"}


WORK_DIRS = ("home", "t3", "tmp", "xdg", "xdg/config", "xdg/data", "xdg/cache", "xdg/state", "xdg/run")
WEB_ARGV = [APP_BIN, "--mode", "web", "--host", HOST, "--port", str(PORT), "--no-browser"]


def sockets(s):
    rows = [r + (v6,) for name, v6 in (("tcp", False), ("tcp6", True)) for r in parse_sockets(s.read("/proc/net/" + name, 1 << 20, True), v6)]
    udp = [r + (v6,) for name, v6 in (("udp", False), ("udp6", True)) for r in parse_sockets(s.read("/proc/net/" + name, 1 << 20, True), v6)]
    return rows, udp


def preflight(s, r, o):
    py = s.py()
    r["python"] = (py["isolated"] and py["nobytecode"] and py["nosite"] and py["platform"] == "linux"
                   and py["impl"] == "cpython" and py["executable"] == PYTHON and py["argv"] == [PROBE_PATH]
                   and py["file"] == PROBE_PATH)
    i = s.ids()
    r["identity"] = (i["uids"] == (NOBODY,) * 3 and i["gids"] == (NOBODY,) * 3
                     and i["groups"] in ([], [NOBODY]) and i["ppid"] == 1)
    r["caps"] = caps_ok(s.read("/proc/self/status", 32768))
    r["serial"] = s.serial_ok()
    r["network"] = network_ok(s.listdir("/sys/class/net"), s.read("/sys/class/net/lo/flags", 32).decode("ascii"),
                              s.read("/proc/net/dev", 8192), s.read("/proc/net/route", 8192))
    o["challenge"] = parse_cmdline(s.read("/proc/cmdline", 8192))
    r["cmdline"] = o["challenge"] is not None
    o["boot_id"] = parse_boot_id(s.read("/proc/sys/kernel/random/boot_id", 37))
    up = float(s.read("/proc/uptime", 128).split()[0])
    r["boot"] = o["boot_id"] is not None and 0 <= up <= UPTIME_MAX
    r["env"] = not [n for n in s.environ_names() if SECRET_NAME.search(n)]
    dirs = PATH_DIRS + EXTRA_PATH_DIRS
    r["providers"] = not [n for d in dirs for n in PROVIDER_NAMES if s.exists(d + "/" + n)]
    st = s.lstat(RUN.encode())
    r["state"] = (stat.S_ISDIR(st.st_mode) and st.st_uid == st.st_gid == NOBODY and stat.S_IMODE(st.st_mode) == 0o700
                  and s.listdir(RUN) == [])
    if r["state"]:
        for d in WORK_DIRS:
            s.mkdir(RUN + "/" + d)
    r["limits"] = s.setlimits()
    for key, fn in (("mem_mib", lambda: int(re.search(rb"MemTotal:\s+(\d+) kB", s.read("/proc/meminfo", 8192)).group(1)) >> 10),
                    ("block_devices", lambda: len([n for n in s.listdir("/sys/block") if not n.startswith(("loop", "ram", "zram"))]))):
        try:
            o[key] = fn()
        except Exception:
            o[key] = None


def tree(s, r, o):
    rows = walk(s)
    table = {p: (t, n, m, h) for p, t, n, m, h in rows}
    o["tree_sha256"] = sha(index_bytes(rows))
    r["tree"] = o["tree_sha256"] == INDEX_SHA256 and len(rows) == INDEX_ROWS
    t3 = table.get("t3")
    o["app_sha256"] = t3[3] if t3 and t3[0] == "f" else None
    r["binary"] = t3 == ("f", APP_SIZE, 0o755, APP_SHA256)
    r["client_file"] = table.get("client/index.html") == ("f", CLIENT_SIZE, 0o644, CLIENT_SHA256)


def run_version(s, r, o):
    c = s.spawn([APP_BIN, "--version"], child_env(), True)
    ok = False
    try:
        end = s.now() + T_VERSION
        while c.poll() is None and s.now() < end and not c.overflow:
            c.pump(0.1)
        code = c.poll()
        if code is not None:
            c.drain(2.0)          # output written just before exit is still in the pipes
        ok = code is not None and not c.overflow and version_ok(c.head, code)
    finally:
        gone = c.kill_group(T_STOP)
    r["version"] = ok and gone
    if r["version"]:
        o["version"] = VERSION


def run_web(s, r, o, kids):
    rows, udp = sockets(s)
    before = {x[3] for x in rows if x[2] == "0A"}
    need(not [x for x in rows if x[1] == PORT and x[2] == "0A"], "port busy")
    o["before"] = before
    c = s.spawn(WEB_ARGV, child_env(), False)     # output goes to /dev/null: nothing to bound or leak
    kids.append(c)
    end = s.now() + T_START
    up = False
    while s.now() < end and c.poll() is None:
        c.pump(0.1)
        if s.connect():
            up = True
            break
    r["launch"] = up and c.poll() is None
    need(r["launch"], "launch")
    rows, udp = sockets(s)
    ok, listeners, want = socket_state(rows, udp)
    owned = want is not None and want in {i for p in s.group_pids(c.pid) for i in s.socket_inodes(p)}
    o["extra_listeners"] = len(listeners) - (1 if want is not None else 0)
    r["sockets"] = ok and owned
    need(r["sockets"], "sockets")
    status, headers, body, truncated = s.get(T_GET)
    o["http_status"] = status
    r["get"] = status == 200 and not truncated and c.poll() is None
    o["body_bytes"], o["body_sha256"] = len(body), sha(body)
    r["body"] = r["get"] and o["body_bytes"] == CLIENT_SIZE and o["body_sha256"] == CLIENT_SHA256
    o["xfo"], o["csp_frame_ancestors"] = xfo_class(headers), csp_class(headers)
    r["xfo"] = o["xfo"] == "DENY"
    r["csp"] = o["csp_frame_ancestors"] == "none"


def residue(s, r, o, kids):
    rows, udp = sockets(s)
    ok, listeners, _ = socket_state(rows, udp)
    me = s.pid()
    procs = [p for p in s.procs() if p[1] == NOBODY and p[0] != me and p[2] != "Z"]
    r["residue"] = (ok and listeners <= o.get("before", set()) and not procs and not s.connect()
                    and not [c for c in kids if s.group_pids(c.pid)])
    try:
        o["state_entries"] = s.count_tree(RUN, 10000)
    except Exception:
        o["state_entries"] = None


def run(s):
    """One full trial against `s` (Live or a fake). Always returns one frame line; never raises."""
    t0 = s.now()
    r, o, kids = {n: False for n in CHECKS}, {}, []
    try:
        preflight(s, r, o)
        if all(r[n] for n in PRE):
            tree(s, r, o)
        if all(r[n] for n in GATE) and s.now() - t0 < T_TOTAL:
            run_version(s, r, o)
            if r["version"]:
                run_web(s, r, o, kids)
    except Exception:
        pass        # unreached checks stay False; the reason is deliberately not reported
    finally:
        try:
            if kids:
                r["stop"] = all(c.kill_group(T_STOP) for c in kids)
            if kids:
                residue(s, r, o, kids)
        except Exception:
            pass
    doc = dict(schema=SCHEMA, checks=r, status="PASS" if all(r.values()) else "FAIL",
               challenge=o.get("challenge"), boot_id=o.get("boot_id"), app_sha256=o.get("app_sha256"),
               tree_sha256=o.get("tree_sha256"), version=o.get("version"), http_status=o.get("http_status"),
               body_bytes=o.get("body_bytes"), body_sha256=o.get("body_sha256"), xfo=o.get("xfo", "absent"),
               csp_frame_ancestors=o.get("csp_frame_ancestors", "absent"), extra_listeners=o.get("extra_listeners"),
               state_entries=o.get("state_entries"), mem_mib=o.get("mem_mib"), block_devices=o.get("block_devices"),
               elapsed_ms=min(int((s.now() - t0) * 1000), 10 ** 9))
    try:
        return encode(doc)
    except Bad:
        # cannot happen with fixed enums and ints; still never emit anything but a valid minimal frame
        return encode(dict(doc, checks={n: False for n in CHECKS}, status="FAIL", challenge=None, boot_id=None))


# ---------------------------------------------------------------- live system (only main() builds this)

class Child:
    """One spawned process in its own session/process group; output drained and discarded."""

    def __init__(self, argv, env, capture):
        import subprocess
        sink = subprocess.PIPE if capture else subprocess.DEVNULL
        self.p = subprocess.Popen(argv, executable=argv[0], env=env, cwd=RUN, shell=False, close_fds=True,
                                  stdin=subprocess.DEVNULL, stdout=sink, stderr=sink, start_new_session=True)
        self.pid, self.head, self.logged, self.overflow = self.p.pid, b"", 0, False
        self.open = [self.p.stdout.fileno(), self.p.stderr.fileno()] if capture else []
        for fd in self.open:
            os.set_blocking(fd, False)

    def poll(self):
        return self.p.poll()

    def pump(self, seconds):
        import select
        if not self.open:
            select.select([], [], [], seconds)
            return
        ready, _, _ = select.select(self.open, [], [], seconds)
        for fd in ready:
            try:
                blob = os.read(fd, 65536)
            except BlockingIOError:
                continue
            if not blob:
                self.open.remove(fd)
                continue
            self.logged += len(blob)
            self.head = (self.head + blob)[:HEAD_KEEP] if len(self.head) < HEAD_KEEP else self.head
            self.overflow = self.overflow or self.logged > LOG_LIMIT

    def drain(self, seconds):
        import time
        end = time.monotonic() + seconds
        while self.open and time.monotonic() < end and not self.overflow:
            self.pump(0.05)

    def kill_group(self, grace):
        import signal
        import time
        gone = False
        for sig in (signal.SIGTERM, signal.SIGKILL):
            try:
                os.killpg(self.pid, sig)
            except ProcessLookupError:
                gone = True
            end = time.monotonic() + grace
            while not gone and time.monotonic() < end:
                self.p.poll()
                try:
                    os.killpg(self.pid, 0)
                except ProcessLookupError:
                    gone = True
                time.sleep(0.05)
            if gone:
                break
        for stream in (self.p.stdout, self.p.stderr):
            try:
                stream and stream.close()
            except OSError:
                pass
        self.p.poll()
        return gone


class Live:
    def now(self):
        import time
        return time.monotonic()

    def pid(self):
        return os.getpid()

    def read(self, path, limit, missing_ok=False):
        try:
            fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC | os.O_NONBLOCK)
        except FileNotFoundError:
            if missing_ok:
                return None
            raise
        try:
            blob = b""
            while len(blob) <= limit:
                part = os.read(fd, limit + 1 - len(blob))
                if not part:
                    break
                blob += part
        finally:
            os.close(fd)
        need(len(blob) <= limit, "read bound")
        return blob

    def listdir(self, path):
        return sorted(os.listdir(path))

    def exists(self, path):
        return os.path.lexists(path)

    def lstat(self, path):
        return os.lstat(path)

    def scandir(self, path):
        with os.scandir(path) as it:
            return [(e.name, e.stat(follow_symlinks=False)) for e in it]

    def hash_file(self, path, st):
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC | os.O_NONBLOCK)
        try:
            need(os.path.samestat(os.fstat(fd), st), "file race")
            digest, got = hashlib.sha256(), 0
            while blob := os.read(fd, MiB):
                digest.update(blob)
                got += len(blob)
                need(got <= st.st_size, "file grew")
        finally:
            os.close(fd)
        need(got == st.st_size, "file short")
        return digest.hexdigest()

    def py(self):
        return dict(isolated=bool(sys.flags.isolated), nobytecode=bool(sys.dont_write_bytecode), nosite=bool(sys.flags.no_site),
                    platform=sys.platform, impl=sys.implementation.name, executable=sys.executable, argv=list(sys.argv),
                    file=globals().get("__file__"))

    def ids(self):
        return dict(uids=os.getresuid(), gids=os.getresgid(), groups=os.getgroups(), ppid=os.getppid())

    def environ_names(self):
        return list(os.environ)

    def serial_ok(self):
        return stat.S_ISCHR(os.fstat(1).st_mode)

    def mkdir(self, path):
        os.mkdir(path, 0o700)

    def setlimits(self):
        import resource
        for key, want in ((resource.RLIMIT_CORE, 0), (resource.RLIMIT_FSIZE, 1 << 30), (resource.RLIMIT_NOFILE, 4096)):
            hard = resource.getrlimit(key)[1]
            value = want if hard == resource.RLIM_INFINITY else min(want, hard)
            resource.setrlimit(key, (value, value))
            need(resource.getrlimit(key) == (value, value), "rlimit")
        return True

    def spawn(self, argv, env, capture):
        return Child(argv, env, capture)

    def connect(self):
        import socket
        try:
            with socket.create_connection((HOST, PORT), timeout=0.5):
                return True
        except OSError:
            return False

    def get(self, timeout):
        import http.client
        import time
        end = time.monotonic() + timeout
        conn = http.client.HTTPConnection(HOST, PORT, timeout=min(timeout, 10))
        try:
            conn.request("GET", "/", headers={"Host": f"{HOST}:{PORT}", "Accept": "text/html",
                                              "Connection": "close", "User-Agent": "hexgenie-t3-probe"})
            resp = conn.getresponse()
            body = b""
            while len(body) <= MAX_BODY and time.monotonic() < end:
                part = resp.read(min(65536, MAX_BODY + 1 - len(body)))
                if not part:
                    break
                body += part
            complete = resp.isclosed() or resp.length in (0, None) and not resp.read(1)
            return resp.status, resp.getheaders(), body[:MAX_BODY], len(body) > MAX_BODY or not complete
        finally:
            conn.close()

    def procs(self):
        out = []
        for name in os.listdir("/proc"):
            if not name.isdigit():
                continue
            try:
                text = self.read(f"/proc/{name}/status", 32768).decode("ascii", "replace")
                state = re.search(r"^State:\s+(\S)", text, re.M).group(1)
                uid = int(re.search(r"^Uid:\s+(\d+)", text, re.M).group(1))
            except (OSError, AttributeError, Bad):
                continue                                   # exited while scanning
            out.append((int(name), uid, state))
        return out

    def group_pids(self, pgid):
        out = []
        for pid, _, state in self.procs():
            try:
                stat_line = self.read(f"/proc/{pid}/stat", 4096).decode("ascii", "replace")
                pgrp = int(stat_line.rpartition(")")[2].split()[2])
            except (OSError, ValueError, IndexError, Bad):
                continue
            if pgrp == pgid and state != "Z":
                out.append(pid)
        return out

    def socket_inodes(self, pid):
        out = set()
        try:
            for fd in os.listdir(f"/proc/{pid}/fd"):
                m = re.fullmatch(r"socket:\[(\d+)\]", os.readlink(f"/proc/{pid}/fd/{fd}"))
                if m:
                    out.add(int(m.group(1)))
        except OSError:
            pass
        return out

    def count_tree(self, path, cap):
        n, stack = 0, [path]
        while stack and n <= cap:
            with os.scandir(stack.pop()) as it:
                for e in it:
                    n += 1
                    if e.is_dir(follow_symlinks=False):
                        stack.append(e.path)
        return min(n, cap)

    def emit(self, line):
        view = memoryview(line)
        while view:
            view = view[os.write(1, view):]


def main():
    if sys.platform != "linux":
        raise SystemExit(2)
    live = Live()
    live.emit(run(live))


if __name__ == "__main__":
    main()
