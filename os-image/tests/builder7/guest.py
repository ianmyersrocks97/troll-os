"""Builder7 guest functions. Injected after builder6's guest code; b7_run() follows b6_run()."""
import base64
import errno
import hashlib
import json
import lzma
import os
from pathlib import Path
import re
import selectors
import shutil
import signal
import stat
import time

B7_COUNT = 78
B7_MIRROR_FILES = 391
B7_DIR = "b7"                     # B6_ROOT/b7, root-only scratch
B7_TARGET = "/b7/target"          # path of the new base inside the tool chroot
B7_COMMAND = ("/usr/sbin/debootstrap", "--force-check-sig",
              "--keyring=/usr/share/keyrings/debian-archive-keyring.pgp", "--arch=amd64",
              "--variant=minbase", "--components=main", "trixie", B7_TARGET, "file:///mirror/debian")
B7_PROBE = ("/bin/sh", "-ec", "/usr/bin/mount -t tmpfs tmpfs /b7/probe && "
            "/usr/bin/mknod -m 600 /b7/probe/n c 1 3 && echo ok >/b7/probe/n && /usr/bin/umount /b7/probe")
B7_INDEX_PATH = "mirror/debian/dists/trixie/main/binary-amd64/Packages.xz"
B7_INDEX_XZ = "be3d7d96a040eda0505c1808cccc67f183bbc05dff0842c50f88e6c396557412"
B7_INDEX = "2efd6103f013081f8118f4c9f228739bc97bff2e4e1de496f80458c7e72a24ac"
B7_WALL, B7_PROBE_WALL, B7_AUDIT_WALL = 420, 30, 90
B7_MIN_FREE, B7_STOP_FREE, B7_MIN_MEM_KB = 1200000000, 150000000, 3400000
B7_OUT_MAX, B7_ERR_MAX, B7_AUDIT_MAX = 262144, 65536, 1 << 20
B7_STAGES = ("layout", "expect", "tools", "prepare", "probe", "install", "audit", "judge", "clean", "done")
B7_FSTYPES_BAD = frozenset(("9p", "virtiofs", "nfs", "nfs4", "cifs", "smb3", "fuse", "fuseblk", "vboxsf"))
B7_DEV_OK = {"null": (1, 3), "zero": (1, 5), "full": (1, 7), "random": (1, 8), "urandom": (1, 9),
             "tty": (5, 0), "console": (5, 1), "ptmx": (5, 2)}
B7_DEV_NAMES = frozenset(B7_DEV_OK) | {"pts", "shm", "fd", "stdin", "stdout", "stderr"}
# Capabilities the install does not need. The VM, not these drops, is the isolation boundary.
B7_CAPS_DROP = (9, 10, 11, 12, 13, 14, 15, 16, 17, 19, 20, 24, 25, 26, 28, 30, 32, 33, 34, 35, 36, 37, 38, 39, 40)
B7_REQUIRE_CAPDROP = True
B7_RLIMITS = (("CORE", 0), ("CPU", 300), ("FSIZE", 96 << 20), ("AS", 3 << 30), ("NOFILE", 1024))
B7_CLONE = 0x00020000 | 0x04000000 | 0x08000000 | 0x20000000 | 0x40000000   # NS UTS IPC PID NET
B7_MS = dict(RDONLY=1, NOSUID=2, NODEV=4, NOEXEC=8, REMOUNT=32, BIND=4096, REC=16384, PRIVATE=262144)
B7_TRIM = ("tree", "md5", "debootstrap", "limits", "warnings", "detail")
B7_STATE = {}


class B7Error(Exception):
    def __init__(self, code, detail=None):
        super().__init__(code)
        self.code, self.detail = code, detail


def b7_require(ok, code, detail=None):
    if not ok:
        raise B7Error(code, detail)


def b7_code(exc):
    """Short fixed-shape failure label plus the innermost b7 function name."""
    if isinstance(exc, B7Error):
        code = exc.code
    elif isinstance(exc, OSError):
        code = "os-" + errno.errorcode.get(exc.errno, "E%s" % exc.errno)
    elif isinstance(exc, ValueError):
        code = "b6:" + re.sub(r"[^A-Za-z0-9 :._-]", "?", str(exc))[:30]
    else:
        code = type(exc).__name__[:30]
    tb, last = exc.__traceback__, None
    while tb is not None:
        if tb.tb_frame.f_code.co_name != "b7_require":
            last = tb
        tb = tb.tb_next
    where = "%s:%d" % (last.tb_frame.f_code.co_name, last.tb_lineno) if last else ""
    return code[:48], where[:40]


def b7_serial(line):
    with open("/dev/ttyS0", "wb", buffering=0) as serial:
        view = memoryview(line)
        while view:
            n = serial.write(view)
            b7_require(n, "serial")
            view = view[n:]


def b7_checkpoint(stage):
    b7_require(stage in B7_STAGES, "stage")
    B7_STATE["stage"] = stage
    b7_serial(b"\nHX_B7_STAGE:" + stage.encode("ascii") + b"\n")


def b7_pairs(pairs):
    """sha256 over sorted 'name NUL value LF' rows; the host recomputes this from its own map."""
    return hashlib.sha256("".join("%s\0%s\n" % kv for kv in sorted(pairs)).encode("ascii")).hexdigest()


def b7_expected():
    exp = B7_EXPECTED
    b7_require(type(exp) is dict and len(exp) == B7_COUNT and all(
        type(k) is str and type(v) is str and re.fullmatch(r"[a-z0-9][a-z0-9+.-]{0,63}", k)
        and re.fullmatch(r"(?:[0-9]+:)?[0-9][A-Za-z0-9.+~-]{0,63}", v) for k, v in exp.items()), "expected map")
    b7_require(hashlib.sha256("".join(n + "\n" for n in sorted(exp)).encode("ascii")).hexdigest() == B6_NAMES,
               "expected names")
    return b7_pairs(exp.items())


def b7_mountinfo(text):
    rows = []
    for line in text.splitlines():
        left, sep, right = line.partition(" - ")
        f, r = left.split(" "), right.split(" ")
        b7_require(sep and len(f) >= 6 and len(r) >= 2, "mountinfo")
        point = re.sub(r"\\([0-7]{3})", lambda m: chr(int(m[1], 8)), f[4])
        rows.append(dict(point=point, opts=frozenset(f[5].split(",")), tags=tuple(f[6:]), fstype=r[0]))
    return rows


def b7_mount_policy(rows, root):
    root, best = str(root), None
    for row in rows:
        b7_require(row["fstype"] not in B7_FSTYPES_BAD, "forbidden mount")
        p = row["point"]
        if (root == p or root.startswith(p.rstrip("/") + "/")) and (best is None or len(p) > len(best["point"])):
            best = row
    b7_require(best is not None and not {"ro", "nodev", "noexec"} & best["opts"], "tool mount options")
    return best["fstype"]


def b7_layout(final=False):
    b6_layout()
    b7_require(B6_ROOT.resolve(strict=True) == B6_ROOT, "tool root")
    fs = b7_mount_policy(b7_mountinfo(Path("/proc/self/mountinfo").read_text()), B6_ROOT)
    mem = int(re.search(r"MemTotal:\s+(\d+) kB", Path("/proc/meminfo").read_text())[1])
    free = shutil.disk_usage(B6_ROOT).free
    b7_require(mem >= B7_MIN_MEM_KB and (final or free >= B7_MIN_FREE), "resources", dict(mem=mem, free=free))
    return dict(fs=fs, mem_kb=mem, free=free)


def b7_mirror(root):
    """Re-derive builder6's signed-mirror inventory; the staged tree must be untouched."""
    files = {}
    for top, dirs, names in os.walk(root / "mirror"):
        for d in [Path(top)] + [Path(top) / x for x in dirs]:
            st = d.lstat()
            b7_require(stat.S_ISDIR(st.st_mode) and st.st_uid == 0 and st.st_mode & 0o7777 == 0o555, "mirror dir")
        for name in names:
            path = Path(top) / name
            st = path.lstat()
            b7_require(stat.S_ISREG(st.st_mode) and st.st_mode & 0o7777 == 0o444 and st.st_uid == 0
                       and st.st_nlink == 1, "mirror file")
            with path.open("rb") as f:
                files[path.relative_to(root).as_posix()] = (st.st_size, hashlib.file_digest(f, "sha256").hexdigest())
    inventory = hashlib.sha256("".join("%s\0%d\0%s\n" % (n, s, d) for n, (s, d) in sorted(files.items()))
                               .encode("ascii")).hexdigest()
    b7_require(len(files) == B7_MIRROR_FILES and inventory == B6_INVENTORY, "mirror inventory")
    return files


def b7_rows(raw, expected, files):
    """Exactly one signed-index row per approved name; bind it to the staged pool archive."""
    seen = {}
    for block in raw.split(b"\n\n"):
        row = dict(re.findall(rb"(?m)^(Package|Version|Architecture|SHA256|Size|Filename): (.*)$", block))
        name = row.get(b"Package", b"").decode("ascii", "replace")
        if name in expected:
            seen.setdefault(name, []).append(row)
    out = {}
    for name, version in sorted(expected.items()):
        rows = seen.get(name, [])
        b7_require(len(rows) == 1, "index rows", name)
        row = {k.decode(): v.decode("ascii", "replace") for k, v in rows[0].items()}
        arch = row.get("Architecture")
        b7_require(row.get("Version") == version and arch in ("amd64", "all")
                   and re.fullmatch(r"[0-9a-f]{64}", row.get("SHA256", "")) and row.get("Size", "").isdigit()
                   and row.get("Filename", "").startswith("pool/main/"), "index row", name)
        b7_require(files.get("mirror/debian/" + row["Filename"]) == (int(row["Size"]), row["SHA256"]),
                   "pool archive", name)
        out[name] = dict(arch=arch, sha=row["SHA256"], size=int(row["Size"]),
                         deb=("%s_%s_%s.deb" % (name, version, arch)).replace(":", "%3a"))
    return out


def b7_index(root, expected, files):
    path = root / B7_INDEX_PATH
    b7_require(stat.S_ISREG(path.lstat().st_mode) and path.lstat().st_size < 16000000, "index file")
    xz = path.read_bytes()
    b7_require(hashlib.sha256(xz).hexdigest() == B7_INDEX_XZ, "index pin")
    inflate = lzma.LZMADecompressor()
    raw = inflate.decompress(xz, 60000000)
    b7_require(inflate.eof and hashlib.sha256(raw).hexdigest() == B7_INDEX, "index data")
    return b7_rows(raw, expected, files)


def b7_prepare(root):
    scratch = root / B7_DIR
    b7_require(not os.path.lexists(scratch) and not os.path.lexists(scratch / "target"), "scratch exists")
    scratch.mkdir(mode=0o700)
    B7_STATE["created"] = True
    (scratch / "probe").mkdir(mode=0o700)
    # The only device in the tool root is a real /dev/null; probe that this filesystem honours devices.
    null = root / "dev/null"
    if not (null.is_char_device() and not null.is_symlink()):
        null.unlink()
        os.mknod(null, 0o666 | stat.S_IFCHR, os.makedev(1, 3))
    null.chmod(0o666)
    st = null.lstat()
    b7_require(stat.S_ISCHR(st.st_mode) and (os.major(st.st_rdev), os.minor(st.st_rdev)) == (1, 3), "dev null")
    node = scratch / "probe-null"
    os.mknod(node, 0o600 | stat.S_IFCHR, os.makedev(1, 3))
    fd = os.open(node, os.O_WRONLY | os.O_NOFOLLOW)
    try:
        b7_require(os.write(fd, b"x") == 1, "device write")
    finally:
        os.close(fd)
        node.unlink()


def b7_libc():
    import ctypes
    return ctypes.CDLL(None, use_errno=True)


def b7_sys(libc, name, *args):
    import ctypes
    if getattr(libc, name)(*[ctypes.c_ulong(a) if type(a) is int else a for a in args]) != 0:
        raise OSError(ctypes.get_errno(), name)


def b7_apply(libc, mounts):
    """mounts: ('proc'|'bind-ro', source, target). Runs only inside the private namespace."""
    ms = B7_MS
    for kind, src, dst in mounts:
        d = os.fsencode(dst)
        if kind == "proc":
            b7_sys(libc, "mount", b"proc", d, b"proc", ms["NOSUID"] | ms["NODEV"] | ms["NOEXEC"], None)
        elif kind == "bind-ro":
            b7_sys(libc, "mount", os.fsencode(src), d, None, ms["BIND"] | ms["REC"], None)
            b7_sys(libc, "mount", None, d, None, ms["REMOUNT"] | ms["BIND"] | ms["RDONLY"] | ms["NOSUID"]
                   | ms["NODEV"], None)
        else:
            raise OSError(errno.EINVAL, kind)


def b7_caps(libc):
    import ctypes
    for cap in B7_CAPS_DROP:
        if libc.prctl(ctypes.c_ulong(24), ctypes.c_ulong(cap), ctypes.c_ulong(0), ctypes.c_ulong(0),
                      ctypes.c_ulong(0)) != 0 and ctypes.get_errno() != errno.EINVAL and B7_REQUIRE_CAPDROP:
            raise OSError(ctypes.get_errno(), "capbset")


def b7_note(st, step, number):
    try:
        os.write(st, ("X%s:%d\n" % (step, number or 0)).encode("ascii"))
    except OSError:
        pass


def b7_worker(st, libc, root, argv, env):
    step = "stdin"
    try:
        fd = os.open("/dev/null", os.O_RDONLY)
        os.dup2(fd, 0)
        os.close(fd)
        step = "chroot"
        os.chroot(root)
        os.chdir("/")
        step = "rlimit"
        import resource
        for name, n in B7_RLIMITS:
            resource.setrlimit(getattr(resource, "RLIMIT_" + name), (n, n))
        step = "caps"
        b7_caps(libc)
        step = "exec"
        os.execve(argv[0], list(argv), dict(env))
    except OSError as exc:
        b7_note(st, step, exc.errno)
    except BaseException:
        b7_note(st, step, 0)
    finally:
        os._exit(127)


def b7_init(st, libc, root, argv, env, mounts):
    """PID 1 of the new namespaces: make mounts private, mount, run the worker, report its status."""
    step = "private"
    try:
        b7_sys(libc, "mount", None, b"/", None, B7_MS["REC"] | B7_MS["PRIVATE"], None)
        step = "propagation"
        rows = b7_mountinfo(Path("/proc/self/mountinfo").read_text())
        if any(t.startswith("shared:") for r in rows for t in r["tags"]):
            raise OSError(errno.EBUSY, "shared")
        step = "mount"
        b7_apply(libc, mounts)
        step = "worker"
        worker = os.fork()
        if worker == 0:
            b7_worker(st, libc, root, argv, env)
        while True:
            pid, raw = os.waitpid(-1, 0)
            if pid == worker:
                os.write(st, ("S%d\n" % os.waitstatus_to_exitcode(raw)).encode("ascii"))
                os._exit(0)
    except OSError as exc:
        b7_note(st, step, exc.errno)
    except BaseException:
        b7_note(st, step, 0)
    finally:
        os._exit(123)


def b7_isolate(st, root, argv, env, mounts):
    step = "setsid"
    try:
        os.setsid()
        libc = b7_libc()
        step = "unshare"
        b7_sys(libc, "unshare", B7_CLONE)
        step = "fork"
        init = os.fork()
        if init == 0:
            b7_init(st, libc, root, argv, env, mounts)
        os.write(st, ("P%d\n" % init).encode("ascii"))
        os.waitpid(init, 0)
        return 0
    except OSError as exc:
        b7_note(st, step, exc.errno)
    except BaseException:
        b7_note(st, step, 0)
    return 122


def b7_status(raw):
    out = dict(init=None, code=None, fail=None)
    for line in raw.decode("ascii", "replace").splitlines():
        m = re.fullmatch(r"(?:P(\d{1,10})|S(-?\d{1,10})|X([a-z]{1,12}):(\d{1,6}))", line)
        if m and m[1]:
            out["init"] = int(m[1])
        elif m and m[2]:
            out["code"] = int(m[2])
        elif m and m[3] and out["fail"] is None:
            out["fail"] = [m[3], int(m[4])]
    return out


def b7_stop(pid, init):
    for fn, target in ((os.kill, init), (os.killpg, pid)):
        if target:
            try:
                fn(target, signal.SIGKILL)
            except ProcessLookupError:
                pass
    for _ in range(100):
        try:
            if os.waitpid(pid, os.WNOHANG)[0]:
                break
        except ChildProcessError:
            break
        time.sleep(0.05)
    else:
        raise B7Error("child stuck")
    for _ in range(100):
        if not init or not os.path.exists("/proc/%d" % init):
            return
        time.sleep(0.05)
    raise B7Error("namespace alive")


def b7_spawn(root, argv, env, mounts, wall):
    """Run argv as root in fresh mnt/pid/ipc/uts/net namespaces, chrooted at root. Bounded and killed on exit."""
    out_r, out_w = os.pipe()
    err_r, err_w = os.pipe()
    st_r, st_w = os.pipe()
    pid = os.fork()
    if pid == 0:
        code = 121
        try:
            os.dup2(out_w, 1)
            os.dup2(err_w, 2)
            code = b7_isolate(st_w, root, argv, env, mounts)
        finally:
            os._exit(code)
    for fd in (out_w, err_w, st_w):
        os.close(fd)
    bufs, caps, flags = {out_r: bytearray(), err_r: bytearray(), st_r: bytearray()}, {
        out_r: B7_OUT_MAX, err_r: B7_ERR_MAX, st_r: 4096}, set()
    started = time.monotonic()
    with selectors.DefaultSelector() as sel:
        for fd in bufs:
            sel.register(fd, selectors.EVENT_READ)
        try:
            while sel.get_map():
                left = started + wall - time.monotonic()
                if left <= 0:
                    flags.add("timeout")
                    break
                if shutil.disk_usage(root).free < B7_STOP_FREE:
                    flags.add("lowdisk")
                    break
                for key, _ in sel.select(min(left, 0.5)):
                    chunk = os.read(key.fd, 65536)
                    room = caps[key.fd] - len(bufs[key.fd])
                    if not chunk:
                        sel.unregister(key.fd)
                    else:
                        bufs[key.fd].extend(chunk[:max(room, 0)])
                        if len(chunk) > room:
                            flags.add("truncated")
        finally:
            status = b7_status(bytes(bufs[st_r]))
            try:
                b7_stop(pid, status["init"])
            finally:
                for fd in (out_r, err_r, st_r):
                    os.close(fd)
    return dict(code=status["code"], init=status["init"], fail=status["fail"], out=bytes(bufs[out_r]),
                err=bytes(bufs[err_r]), flags=sorted(flags), wall=round(time.monotonic() - started, 1))


def b7_log_ok(out):
    text = out.decode("ascii", "replace")
    keys = re.findall(r"(?m)^I: Valid Release signature \(key id ([0-9A-F]{40})\)$", text)
    warn = re.findall(r"(?m)^([EW]: .*)$", text)
    b7_require(len(keys) == 1 and keys[0] in B6_SIGNERS and "I: Base system installed successfully." in text
               and not warn, "install log", warn[:3])
    return keys[0]


def b7_run_ok(res, code="spawn"):
    b7_require(res["code"] == 0 and not res["fail"] and not res["flags"] and not res["err"].strip(),
               code, dict(code=res["code"], fail=res["fail"], flags=res["flags"]))


def b7_in_root(root, func, wall=B7_AUDIT_WALL):
    """Fork, chroot into root and run func() (read-only Python only, nothing is executed from root)."""
    r, w = os.pipe()
    pid = os.fork()
    if pid == 0:
        code = 4
        try:
            os.close(r)
            import resource
            for name, n in (("CORE", 0), ("CPU", 120), ("AS", 1 << 30)):
                resource.setrlimit(getattr(resource, "RLIMIT_" + name), (n, n))
            os.chroot(root)
            os.chdir("/")
            data, code = json.dumps(func(), sort_keys=True, separators=(",", ":")).encode("ascii"), 0
        except BaseException as exc:
            data = json.dumps(dict(error=list(b7_code(exc)))).encode("ascii")
        try:
            view = memoryview(data)
            while view:
                view = view[os.write(w, view):]
        finally:
            os._exit(code)
    os.close(w)
    buf, deadline = bytearray(), time.monotonic() + wall
    try:
        with selectors.DefaultSelector() as sel:
            sel.register(r, selectors.EVENT_READ)
            while sel.get_map():
                b7_require(time.monotonic() < deadline and len(buf) <= B7_AUDIT_MAX, "audit bounds")
                for _ in sel.select(0.5):
                    chunk = os.read(r, 65536)
                    if chunk:
                        buf.extend(chunk)
                    else:
                        sel.unregister(r)
    finally:
        os.close(r)
        try:
            os.kill(pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        os.waitpid(pid, 0)
    data = json.loads(bytes(buf))
    b7_require("error" not in data, "audit child", data.get("error"))
    return data


def b7_survey(index, root="/"):
    """Read-only facts about the finished target. Runs chrooted at it (root='/') in the guest."""
    def at(rel):
        return os.path.join(root, rel)

    def read(rel, limit):
        with open(at(rel), "rb") as f:
            data = f.read(limit + 1)
        b7_require(len(data) <= limit, "file size", rel)
        return data

    def digest(rel):
        with open(at(rel), "rb") as f:
            return [os.fstat(f.fileno()).st_size, hashlib.file_digest(f, "sha256").hexdigest()]

    out = {}
    rows = []
    for block in read("var/lib/dpkg/status", 4000000).decode("utf-8", "replace").split("\n\n"):
        f = dict(re.findall(r"(?m)^(Package|Version|Architecture|Status): (.*)$", block))
        if f:
            rows.append([f.get("Package"), f.get("Version"), f.get("Architecture"), f.get("Status")])
    out["status"] = rows
    cache, files, extra = at("var/cache/apt/archives"), {}, []
    for name in sorted(os.listdir(cache)):
        if name.endswith(".deb") and stat.S_ISREG(os.lstat(os.path.join(cache, name)).st_mode):
            files[name] = digest("var/cache/apt/archives/" + name)
        elif name not in ("lock", "partial"):
            extra.append(name[:60])
    out["archives"], out["extra"] = files, extra[:10]
    bad, nomd5, nfiles, nbytes, pkgs = [], [], 0, 0, 0
    for pkg, _ver, arch, state in rows:
        if state != "install ok installed":
            continue
        sums = [n for n in ("%s.md5sums" % pkg, "%s:%s.md5sums" % (pkg, arch))
                if os.path.exists(at("var/lib/dpkg/info/" + n))]
        if not sums:
            nomd5.append(pkg)
            continue
        pkgs += 1
        for line in read("var/lib/dpkg/info/" + sums[0], 8000000).decode("utf-8", "replace").splitlines():
            m = re.fullmatch(r"([0-9a-f]{32})  (.+)", line)
            ok = bool(m) and not m[2].startswith("/") and ".." not in m[2].split("/")
            if ok:
                try:
                    h = hashlib.md5(usedforsecurity=False)
                    with open(at(m[2]), "rb") as f:
                        while chunk := f.read(1 << 20):
                            h.update(chunk)
                            nbytes += len(chunk)
                    ok = h.hexdigest() == m[1]
                except OSError:
                    ok = False
            nfiles += 1
            b7_require(nfiles <= 60000 and nbytes <= 1500000000, "md5 bounds")
            if not ok and len(bad) < 20:
                bad.append([pkg, (m[2] if m else line)[:80]])
            elif not ok:
                bad.append(None)
    out["md5"] = dict(pkgs=pkgs, files=nfiles, bytes=nbytes, bad=[b for b in bad if b][:8], nbad=len(bad),
                      nomd5=nomd5[:10], nnomd5=len(nomd5))
    kinds = dict(reg=0, dir=0, sym=0, bytes=0)
    devs, special, usr, entries = [], [], hashlib.sha256(), 0
    for top, dirs, names in os.walk(root):
        dirs.sort()
        for name in sorted(dirs + names):
            path = os.path.join(top, name)
            rel = os.path.relpath(path, root)
            st = os.lstat(path)
            entries += 1
            b7_require(entries <= 200000, "tree bounds")
            mode = st.st_mode
            if stat.S_ISREG(mode):
                kinds["reg"] += 1
                kinds["bytes"] += st.st_size
            elif stat.S_ISDIR(mode):
                kinds["dir"] += 1
            elif stat.S_ISLNK(mode):
                kinds["sym"] += 1
            if top == os.path.join(root, "dev") and not stat.S_ISDIR(mode):
                kind = ("c" if stat.S_ISCHR(mode) else "b" if stat.S_ISBLK(mode) else "l" if stat.S_ISLNK(mode)
                        else "f" if stat.S_ISREG(mode) else "o")
                devs.append([name, kind, os.major(st.st_rdev) if kind == "c" else 0,
                             os.minor(st.st_rdev) if kind == "c" else 0])
            elif not (stat.S_ISREG(mode) or stat.S_ISDIR(mode) or stat.S_ISLNK(mode)):
                special.append(rel[:60])
            if rel.startswith("usr/") or rel == "usr":
                link = os.readlink(path) if stat.S_ISLNK(mode) else ""
                usr.update(("%s\0%o\0%d\0%d\0%s\n" % (rel, mode, st.st_uid, st.st_gid, link)).encode("utf-8", "replace"))
    out.update(kinds=kinds, devs=devs[:40], special=special[:10], usr_tree=usr.hexdigest())
    osr = dict(re.findall(r'(?m)^(ID|VERSION_ID|VERSION_CODENAME)="?([^"\n]*)"?$',
                          read("usr/lib/os-release", 4096).decode("ascii", "replace")))
    src = read("etc/apt/sources.list", 4096).decode("ascii", "replace")
    out.update(os_release=osr, sources=[len(src), re.findall(r"(?m)^\s*deb\s+(\S+)", src)[:4]],
               keyring=digest("usr/share/keyrings/debian-archive-keyring.pgp"),
               residue=dict(proc=len(os.listdir(at("proc"))), sys=len(os.listdir(at("sys"))),
                            debootstrap=os.path.lexists(at("debootstrap")), mirror=os.path.lexists(at("mirror"))),
               apt=[os.path.exists(at("usr/bin/" + n)) for n in ("apt-get", "apt-config", "dpkg")],
               log=digest("var/log/bootstrap.log"))
    return out


def b7_judge(survey, expected, index):
    """Compare a survey with the approved map and signed index. Returns (failures, evidence)."""
    bad = {}

    def fail(kind, *items):
        bad.setdefault(kind, []).extend(str(i)[:60] for i in items)

    rows = survey["status"]
    names = [r[0] or "" for r in rows]
    if sorted(names) != sorted(expected) or len(set(names)) != len(names):
        fail("package set", *sorted(set(names) ^ set(expected))[:5], *[n for n in set(names) if names.count(n) > 1][:3])
    for name, ver, arch, state in rows:
        if name in expected and (ver != expected[name] or arch != index[name]["arch"]):
            fail("package version", name)
        if state != "install ok installed":
            fail("package state", "%s=%s" % (name, state))
    archives = survey["archives"]
    wanted = {v["deb"]: [v["size"], v["sha"]] for v in index.values()}
    if archives != wanted or survey["extra"]:
        fail("archives", *sorted(set(archives) ^ set(wanted))[:4], *[k for k in wanted if k in archives and archives[k] != wanted[k]][:4],
             *survey["extra"][:3])
    md5 = survey["md5"]
    if md5["nbad"] or md5["pkgs"] + md5["nnomd5"] != len(expected) or md5["pkgs"] < len(expected) - 8:
        fail("file hashes", *["%s:%s" % tuple(b) for b in md5["bad"][:4]], *md5["nomd5"][:3])
    for name, kind, major, minor in survey["devs"]:
        if name not in B7_DEV_NAMES or (name in B7_DEV_OK and (kind, major, minor) != ("c",) + B7_DEV_OK[name]):
            fail("device list", name)
        if name not in B7_DEV_OK and kind not in ("l", "f", "o"):
            fail("device list", name)
    if survey["special"]:
        fail("special files", *survey["special"][:4])
    res = survey["residue"]
    if res["proc"] or res["sys"] or res["debootstrap"] or res["mirror"]:
        fail("residue", *[k for k, v in res.items() if v])
    os_r = survey["os_release"]
    if (os_r.get("ID"), os_r.get("VERSION_ID"), os_r.get("VERSION_CODENAME")) != ("debian", "13", "trixie"):
        fail("os release", str(os_r))
    if any(not u.startswith("file:") for u in survey["sources"][1]):
        fail("network source", *survey["sources"][1])
    if not all(survey["apt"]):
        fail("apt tools")
    evidence = dict(installed_sha256=b7_pairs((r[0], r[1]) for r in rows if r[3] == "install ok installed"),
                    archives_sha256=hashlib.sha256("".join("%s\0%s\n" % (k, v[1]) for k, v in sorted(archives.items()))
                                                   .encode("ascii")).hexdigest(),
                    usr_tree_sha256=survey["usr_tree"], keyring_sha256=survey["keyring"][1],
                    tree=dict(survey["kinds"]), md5=dict(pkgs=md5["pkgs"], files=md5["files"], bytes=md5["bytes"],
                                                        nomd5=md5["nnomd5"]),
                    log_sha256=survey["log"][1], log_bytes=survey["log"][0])
    return {k: v[:6] for k, v in bad.items()}, evidence


def b7_tail(path, limit):
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except OSError:
        return b""
    try:
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode):
            return b""
        os.lseek(fd, max(0, st.st_size - limit), os.SEEK_SET)
        return os.read(fd, limit)
    finally:
        os.close(fd)


def b7_avc(raw):
    """Keep SELinux denials from kernel log text: they usually name the blocked syscall and domain."""
    lines = [l for l in raw.decode("ascii", "replace").splitlines() if "avc:" in l and "denied" in l]
    return "\n".join(re.sub(r"^[^;]*;[^;]*;[^;]*;", "", l)[:220] for l in lines[-6:]).encode("ascii", "replace")


def b7_kmsg():
    try:
        fd = os.open("/dev/kmsg", os.O_RDONLY | os.O_NONBLOCK)
    except OSError:
        return b""
    data = bytearray()
    try:
        while len(data) < 4194304:
            data.extend(os.read(fd, 8192))
    except OSError:
        pass
    finally:
        os.close(fd)
    return bytes(data)


def b7_diag(parts):
    """Emit bounded diagnostics as HX_B7_DIAG:<name>:<seq>:<base64> lines (printable ASCII only)."""
    budget = 16384
    for name, data in parts:
        data = re.sub(rb"[^\x20-\x7e\n]", b"?", data[-4096:])[:budget]
        budget -= len(data)
        for seq in range(0, len(data), 1500):
            line = "\nHX_B7_DIAG:%s:%d:%s\n" % (name, seq // 1500, base64.b64encode(data[seq:seq + 1500]).decode())
            b7_serial(line.encode("ascii"))


def b7_fit(res):
    """Keep the marker under the host's 3060-character base64 limit by dropping optional detail."""
    for key in (None,) + B7_TRIM:
        if key:
            res.pop(key, None)
            res["trimmed"] = True
        line = b"\nHX_B7:" + base64.b64encode(json.dumps(res, sort_keys=True, separators=(",", ":")).encode("ascii")) + b"\n"
        if len(line) < 3000:
            return line
    raise B7Error("marker size")


def b7_finish(root, keep):
    scratch = root / B7_DIR
    if B7_STATE.get("created") and not keep:
        b7_require(scratch.is_dir() and not scratch.is_symlink(), "scratch type")
        shutil.rmtree(scratch)
        b7_require(not os.path.lexists(scratch), "scratch residue")
    b6_layout()
    return not keep


def b7_run(challenge=None, boot_id=None, keep=False):
    """Install and verify the 78-package base. Never raises: one HX_B7 marker reports ok or the failure."""
    started, root = time.monotonic(), B6_ROOT
    B7_STATE.clear()
    res = dict(ok=False, status="failed", count=B7_COUNT, challenge=challenge, boot_id=boot_id, stage="start")
    failure, spawned, target = None, {}, root / B7_DIR / "target"
    try:
        b7_checkpoint("layout")
        boot_id = boot_id or Path("/proc/sys/kernel/random/boot_id").read_text().strip()
        b7_require(re.fullmatch("[a-f0-9]{32}", str(challenge)), "challenge")
        res.update(challenge=challenge, boot_id=boot_id)
        before = b7_layout()
        b7_checkpoint("expect")
        res["expected_sha256"] = digest = b7_expected()
        b7_checkpoint("tools")
        for name, pin in B6_PINS.items():
            path = root / name
            b7_require(path.resolve(strict=True) == path and path.stat().st_uid == 0 and not path.stat().st_mode & 0o222
                       and hashlib.sha256(path.read_bytes()).hexdigest() == pin, "tool pin", name)
        link = root / "usr/share/debootstrap/scripts/trixie"
        b7_require(link.is_symlink() and os.readlink(link) == "sid", "trixie link")
        b7_require(not os.path.lexists(root / "lab/builder6-target"), "builder6 residue")
        index = b7_index(root, B7_EXPECTED, b7_mirror(root))
        b7_checkpoint("prepare")
        b7_prepare(root)
        b7_checkpoint("probe")
        mounts = (("proc", None, str(root / "proc")),)
        probe = spawned["probe"] = b7_spawn(root, B7_PROBE, B6_ENV, mounts, B7_PROBE_WALL)
        b7_run_ok(probe, "probe")
        b7_layout()
        b7_checkpoint("install")
        run = spawned["install"] = b7_spawn(root, B7_COMMAND, B6_ENV, mounts, B7_WALL)
        b7_run_ok(run, "install")
        b7_log_ok(run["out"])
        b7_layout(final=True)
        b7_checkpoint("audit")
        survey = b7_in_root(target, lambda: b7_survey(index))
        b7_checkpoint("judge")
        bad, evidence = b7_judge(survey, B7_EXPECTED, index)
        res.update(evidence)
        b7_require(not bad, "verification", bad)
        B7_STATE.update(target=str(target), chroot_target=B7_TARGET, expected_sha256=digest, index=index,
                        mirror=str(root / "mirror"), mounts=mounts)
        res.update(ok=True, status="base-installed-verified")
        res["debootstrap"] = dict(rc=run["code"], wall=run["wall"], stdout_sha256=hashlib.sha256(run["out"]).hexdigest(),
                                  stdout_bytes=len(run["out"]))
        res["limits"] = dict(namespaces=["mnt", "pid", "ipc", "uts", "net"], caps_dropped=len(B7_CAPS_DROP),
                             free_before=before["free"], fs=before["fs"], mem_kb=before["mem_kb"])
    except Exception as exc:
        failure = exc
        res["code"], res["where"] = b7_code(exc)
        res["detail"] = re.sub(r"[^\x20-\x7e]", "?", str(getattr(exc, "detail", "") or ""))[:240]
    res["stage"] = B7_STATE.get("stage", "start")
    diag = []
    if failure is not None:
        try:
            for name in ("probe", "install"):
                if name in spawned:
                    diag += [(name + "-out", spawned[name]["out"][-2048:]), (name + "-err", spawned[name]["err"][-1024:])]
            diag += [("log", b7_tail(target / "debootstrap/debootstrap.log", 3072)),
                     ("log2", b7_tail(target / "var/log/bootstrap.log", 3072)), ("avc", b7_avc(b7_kmsg()))]
            res["x"] = {n: [spawned[n]["code"], spawned[n]["fail"], spawned[n]["flags"]] for n in spawned}
        except Exception:
            pass
    try:
        b7_checkpoint("clean")
        res["target_removed"] = b7_finish(root, keep and failure is None)
        res["cleaned"] = True
    except Exception as exc:
        res["cleaned"], res["ok"], res["status"] = False, False, "failed"
        res.setdefault("code", b7_code(exc)[0])
    res["free_after"] = shutil.disk_usage(root).free
    res["elapsed"] = round(time.monotonic() - started, 1)
    try:
        b7_diag([(n, d) for n, d in diag if d])
    except Exception:
        res["diag_lost"] = True
    b7_serial(b7_fit(res))
    if res["ok"]:
        b7_checkpoint("done")
    return res
