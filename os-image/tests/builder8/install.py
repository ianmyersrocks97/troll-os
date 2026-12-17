"""Builder8 guest functions. Injected after builder6 and builder7; b8_install(plan) follows b7_run(keep=True)."""
import hashlib
import json
import lzma
import os
from pathlib import Path
import re
import stat
import time
import zlib

B8_COUNTS = (78, 40, 111)          # base, install delta, target
B8_STAGES = ("plan", "mirror", "preflight", "install", "audit", "done")
B8_WALL, B8_RESERVE, B8_MIN_WALL = 720, 110, 120      # whole call, kept back for smoke/audit/clean, shortest install
B8_MIN_FREE, B8_FSIZE_SLACK = 671088640, 4 << 20
B8_SUITES = {"trixie": "debian", "trixie-updates": "debian", "trixie-security": "debian-security"}
B8_ROW_KEYS = frozenset(("name", "version", "arch", "path", "size", "sha256", "installed_kib", "suite"))
B8_NAME = r"[a-z0-9][a-z0-9+.-]{0,63}"
B8_VERSION = r"(?:[0-9]+:)?[0-9][A-Za-z0-9.+~-]{0,63}"
B8_PATH = r"(?:debian/pool|debian-security/pool/updates)/main/[A-Za-z0-9+./_~%-]{1,240}\.deb"
B8_KERNEL = r"[0-9][0-9A-Za-z.+~-]{0,40}-amd64"
B8_FILE = r"/[A-Za-z0-9._+~-]+(?:/[A-Za-z0-9._+~-]+){0,12}"
B8_INDEX_MAX, B8_RELEASE_MAX = 160000000, 1 << 20
B8_POLICY = b"#!/bin/sh\nexit 101\n"
B8_CONF = b"COMPRESS=gzip\nMODULES=most\n"      # conf.d is read after initramfs.conf (which says zstd)
B8_CONF_PATH = "etc/initramfs-tools/conf.d/hx-b8"
B8_INITRD_MIN, B8_INITRD_MAX, B8_CPIO_MAX, B8_CPIO_ENTRIES = 1 << 20, 160 << 20, 600 << 20, 40000
B8_MODULES = ("virtio_blk", "ext4")
B8_MAX_NOMD5 = 16
B8_TEMP = re.compile(r"\.dpkg-(?:new|tmp|old|bak|dist|remove)$")
B8_APT = ("/usr/bin/apt-get", "install", "-y", "-q", "--no-install-recommends", "--no-remove",
          "-o", "APT::Install-Suggests=0", "-o", "Acquire::Languages=none", "-o", "Dpkg::Use-Pty=0",
          "-o", "APT::Color=0", "-o", "Dpkg::Options::=--force-confdef", "-o", "Dpkg::Options::=--force-confold",
          "-o", "Dpkg::Options::=--force-unsafe-io")
B8_SMOKE = (("audit", ("/usr/bin/dpkg", "--audit"), rb""),
            ("python", ("/usr/bin/python3", "-I", "-B", "-c",
                        "import sqlite3,ssl,sys;print('py','%d.%d'%sys.version_info[:2],'sqlite',sqlite3.sqlite_version)"),
             rb"py 3\.13 sqlite [0-9]+(?:\.[0-9]+)+\n"),
            ("udev", ("/usr/bin/udevadm", "--version"), rb"257(?:\.13(?:-1~deb13u1)?)?\n"))
B8_TRIM = ("boot", "timing", "tree", "smoke", "limits", "mirror")
B8_BOUND = 2000
B8_STATE = {}


def b8_require(ok, code, detail=None):
    if not ok:
        raise B7Error("b8-" + code, detail)


def b8_stage(name):
    b8_require(name in B8_STAGES, "stage")
    B8_STATE["stage"] = name
    b7_serial(("\nHX_B8_STAGE:%s\n" % name).encode("ascii"))


def b8_deb(row):
    """Name the cache file the way builder7's index does."""
    return ("%s_%s_%s.deb" % (row["name"], row["version"], row["arch"])).replace(":", "%3a")


def b8_row(row, where):
    b8_require(type(row) is dict and row.keys() == B8_ROW_KEYS, "row shape", where)
    n, v, a, p, s = row["name"], row["version"], row["arch"], row["path"], row["size"]
    h, k, su = row["sha256"], row["installed_kib"], row["suite"]
    b8_require(type(n) is str and re.fullmatch(B8_NAME, n) and type(v) is str and re.fullmatch(B8_VERSION, v)
               and a in ("amd64", "all") and su in B8_SUITES and type(p) is str and re.fullmatch(B8_PATH, p)
               and ".." not in p.split("/") and p.startswith(B8_SUITES[su] + "/")
               and type(s) is int and 0 < s <= 128 << 20 and type(h) is str and re.fullmatch("[0-9a-f]{64}", h)
               and type(k) is int and 0 <= k < 1 << 22
               and p.rsplit("/", 1)[1] == "%s_%s_%s.deb" % (n, v.partition(":")[2] or v, a), "row field", where)


def b8_plan(plan):
    """Shape and consistency of the already-verified plan. Returns name-keyed maps."""
    b8_require(type(plan) is dict and all(type(plan.get(k)) is list for k in ("base", "install", "target")), "plan type")
    maps = {}
    for key, want in zip(("base", "install", "target"), B8_COUNTS):
        b8_require(len(plan[key]) == want, "plan count", "%s=%d" % (key, len(plan[key])))
        maps[key] = {}
        for row in plan[key]:
            b8_row(row, key)
            b8_require(row["name"] not in maps[key], "plan duplicate", row["name"])
            maps[key][row["name"]] = row
    base, inst, target = maps["base"], maps["install"], maps["target"]
    b8_require(set(target) == set(base) | set(inst), "plan names", sorted(set(target) ^ (set(base) | set(inst)))[:4])
    paths = [r["path"] for m in (base, inst) for r in m.values()]
    b8_require(len(paths) == len(set(paths)), "plan paths")
    for name, row in target.items():
        if name in inst:
            b8_require(row == inst[name] and (name not in base or (
                base[name]["version"] != row["version"] and base[name]["arch"] == row["arch"])), "plan upgrade", name)
        else:
            b8_require(row == base[name], "plan base", name)
    # The base must be exactly what builder7 installed and verified.
    index = B7_STATE.get("index")
    b8_require(type(index) is dict and set(index) == set(base) == set(B7_EXPECTED)
               and all(base[n]["version"] == v for n, v in B7_EXPECTED.items())
               and all((index[n]["arch"], index[n]["sha"], index[n]["size"]) ==
                       (base[n]["arch"], base[n]["sha256"], base[n]["size"]) for n in base)
               and b7_pairs((n, r["version"]) for n, r in base.items()) == B7_STATE.get("expected_sha256"),
               "plan base")
    kernel, payload = plan.get("kernel"), plan.get("payload")
    b8_require(type(kernel) is str and re.fullmatch(B8_KERNEL, kernel) and "linux-image-" + kernel in target
               and type(payload) is dict and payload, "plan kernel")
    for path, entry in payload.items():
        b8_require(type(path) is str and re.fullmatch(B8_FILE, path) and ".." not in path.split("/")
                   and type(entry) is dict and entry.get("package") in target, "payload entry", str(path)[:60])
        if "link" in entry:
            b8_require(entry.keys() == {"package", "link"} and type(entry["link"]) is str
                       and re.fullmatch(r"[A-Za-z0-9._+/~-]{1,200}", entry["link"]), "payload link", path)
        else:
            b8_require(entry.keys() == {"package", "size", "sha256"} and type(entry["size"]) is int
                       and entry["size"] > 0 and type(entry["sha256"]) is str
                       and re.fullmatch("[0-9a-f]{64}", entry["sha256"]), "payload file", path)
    for need in ("/boot/vmlinuz-" + kernel, "/boot/config-" + kernel):
        b8_require(need in payload and "sha256" in payload[need], "payload kernel", need)
    disk = plan.get("disk")
    floor = disk.get("min_free_bytes", 0) if type(disk) is dict else 0
    b8_require(type(floor) is int and 0 <= floor <= 2 << 30, "plan disk")
    return dict(base=base, install=inst, target=target, upgraded=sorted(n for n in inst if n in base),
                kernel=kernel, payload=payload, min_free=max(B8_MIN_FREE, floor))


def b8_files(files, info):
    """Every deb we may touch is byte-identical to the inventory builder7 already re-verified."""
    for row in list(info["base"].values()) + list(info["install"].values()):
        b8_require(files.get("mirror/" + row["path"]) == (row["size"], row["sha256"]), "mirror file", row["name"])


def b8_index(root, files, group, suite, rows):
    """InRelease lists both index files; the index has exactly one row per approved name."""
    prefix = "mirror/%s/dists/%s/" % (group, suite)
    release, xz = prefix + "InRelease", prefix + "main/binary-amd64/Packages.xz"
    b8_require(release in files and xz in files and files[release][0] <= B8_RELEASE_MAX, "index files", suite)
    listed = {}
    text = (root / release).read_bytes().decode("utf-8", "replace")
    for sha, size, name in re.findall(r"(?m)^ ([0-9a-f]{64}) +([0-9]+) (main/binary-amd64/Packages(?:\.xz)?)$", text):
        b8_require(name not in listed, "release dup", suite)
        listed[name] = (int(size), sha)
    b8_require(set(listed) == {"main/binary-amd64/Packages", "main/binary-amd64/Packages.xz"}
               and listed["main/binary-amd64/Packages.xz"] == files[xz], "release index", suite)
    inflate = lzma.LZMADecompressor()
    raw = inflate.decompress((root / xz).read_bytes(), B8_INDEX_MAX)
    b8_require(inflate.eof and (len(raw), hashlib.sha256(raw).hexdigest()) == listed["main/binary-amd64/Packages"],
               "index data", suite)
    want, seen = {r["name"] for r in rows}, {}
    for block in raw.split(b"\n\n"):
        name = block.partition(b"\n")[0][9:].decode("ascii", "replace")
        if block.startswith(b"Package: ") and name in want:
            seen.setdefault(name, []).append(dict(re.findall(
                rb"(?m)^(Package|Version|Architecture|SHA256|Size|Installed-Size|Filename): (.*)$", block)))
    for row in rows:
        found = seen.get(row["name"], [])
        b8_require(len(found) == 1, "index rows", row["name"])
        f = {k.decode(): v.decode("ascii", "replace") for k, v in found[0].items()}
        b8_require(f.get("Version") == row["version"] and f.get("Architecture") == row["arch"]
                   and group + "/" + f.get("Filename", "") == row["path"] and f.get("SHA256") == row["sha256"]
                   and f.get("Size") == str(row["size"]) and f.get("Installed-Size") == str(row["installed_kib"]),
                   "index row", row["name"])
    return files[xz][1]


def b8_chain(root, files, info):
    by = {}
    for row in list(info["base"].values()) + list(info["install"].values()):
        by.setdefault(row["suite"], []).append(row)
    heads = {suite: b8_index(root, files, B8_SUITES[suite], suite, rows) for suite, rows in sorted(by.items())}
    return dict(suites=len(heads), rows=sum(map(len, by.values())),
                sha256=hashlib.sha256("".join("%s\0%s\n" % kv for kv in sorted(heads.items())).encode("ascii")).hexdigest())


def b8_dpkg(raw):
    rows = []
    for block in raw.decode("utf-8", "replace").split("\n\n"):
        f = dict(re.findall(r"(?m)^(Package|Version|Architecture|Status): (.*)$", block))
        if f:
            rows.append([f.get("Package"), f.get("Version"), f.get("Architecture"), f.get("Status")])
    return rows


def b8_pre(root="/"):
    """Read-only facts about the builder7 target before any change (runs chrooted in it)."""
    def at(rel):
        return os.path.join(root, rel)

    def count(rel):
        try:
            return len(os.listdir(at(rel)))
        except OSError:
            return -1

    with open(at("var/lib/dpkg/status"), "rb") as f:
        raw = f.read(4000001)
    b8_require(len(raw) <= 4000000, "status size")
    return dict(status=b8_dpkg(raw), boot=sorted(os.listdir(at("boot")))[:12], proc=count("proc"), sys=count("sys"),
                present=[r for r in ("etc/initramfs-tools", "usr/sbin/policy-rc.d", "mirror", "debootstrap")
                         if os.path.lexists(at(r))])


def b8_judge_pre(pre, info):
    base = info["base"]
    rows, names = pre["status"], [r[0] or "" for r in pre["status"]]
    bad = sorted(set(names) ^ set(base))[:5] + [n for n in set(names) if names.count(n) > 1][:3]
    bad += [r[0] for r in rows if r[0] in base and (r[1], r[2], r[3]) != (
        base[r[0]]["version"], base[r[0]]["arch"], "install ok installed")][:5]
    b8_require(not bad and not pre["boot"] and pre["proc"] == 0 and pre["sys"] in (0, -1) and not pre["present"],
               "preflight state", dict(bad=bad[:6], boot=pre["boot"][:3], present=pre["present"]))


def b8_put(target, rel, data, mode):
    """Create a new root-owned file below target without following links; make plain parent directories."""
    cur = target
    for part in Path(rel).parts[:-1]:
        cur = cur / part
        if not os.path.lexists(cur):
            os.mkdir(cur)
            os.chmod(cur, 0o755)
        b8_require(stat.S_ISDIR(os.lstat(cur).st_mode), "put parent", rel)
    fd = os.open(target / rel, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0)
                 | getattr(os, "O_BINARY", 0), mode)
    try:
        b8_require(os.write(fd, data) == len(data), "put write", rel)
    finally:
        os.close(fd)
    os.chmod(target / rel, mode)


def b8_unprepare(target):
    """Remove the helper files and the empty mountpoint. The mount itself died with its namespace."""
    policy, mirror = target / "usr/sbin/policy-rc.d", target / "mirror"
    if os.path.lexists(policy):
        b8_require(stat.S_ISREG(os.lstat(policy).st_mode), "policy type")
        os.unlink(policy)
    if os.path.lexists(mirror):
        b8_require(stat.S_ISDIR(os.lstat(mirror).st_mode), "mountpoint type")
        os.rmdir(mirror)


def b8_env():
    return dict(B6_ENV, HOME="/root", DEBIAN_FRONTEND="noninteractive", DEBCONF_NONINTERACTIVE_SEEN="true",
                DEBIAN_PRIORITY="critical", APT_LISTCHANGES_FRONTEND="none", SYSTEMD_OFFLINE="1",
                DPKG_COLORS="never")


def b8_spawn(target, argv, mounts, wall, fsize=0):
    """b7_spawn with a larger RLIMIT_FSIZE (only), restored afterwards. Mounts are proc and read-only binds."""
    saved = B7_RLIMITS
    if fsize:
        globals()["B7_RLIMITS"] = tuple((k, max(n, fsize) if k == "FSIZE" else n) for k, n in saved)
    try:
        return b7_spawn(target, argv, b8_env(), mounts, wall)
    finally:
        globals()["B7_RLIMITS"] = saved


def b8_fsize(info):
    """RLIMIT_FSIZE for the install: the largest planned deb plus slack, whole MiB (B7's own 96 MiB is too small)."""
    need = max(r["size"] for r in info["install"].values()) + B8_FSIZE_SLACK
    return -(-need // (1 << 20)) << 20


def b8_apt_ok(res):
    text = (res["out"] + b"\n" + res["err"]).decode("ascii", "replace")
    errs = re.findall(r"(?m)^E: .*$", text)
    b8_require(res["code"] == 0 and not res["fail"] and not {"timeout", "lowdisk"} & set(res["flags"]) and not errs,
               "apt", dict(code=res["code"], fail=res["fail"], flags=res["flags"], e=errs[:2]))


def b8_initrd(path, kernel, payload=None):
    """Read Debian's optional plain module cpio and exactly one gzip main cpio, without extracting."""
    st = os.lstat(path)
    b8_require(stat.S_ISREG(st.st_mode) and B8_INITRD_MIN <= st.st_size <= B8_INITRD_MAX, "initrd file", st.st_size)
    pats = {m: re.compile(r"(?:usr/)?lib/modules/%s/(?:.*/)?%s\.ko(?:\.[a-z0-9]+)?$" % (re.escape(kernel), m))
            for m in B8_MODULES}
    required = {m: [(p, d) for p, d in (payload or {}).items() if pat.fullmatch(p[1:])]
                for m, pat in pats.items()}
    found = dict.fromkeys(B8_MODULES, False)
    total = entries = plain = 0
    has_init = False
    with open(path, "rb") as f:
        digest = hashlib.file_digest(f, "sha256").hexdigest()
        f.seek(0)

        def read_cpio(read, main):
            nonlocal total, entries, has_init
            seen = set()
            start = total

            def take(n):
                nonlocal total
                total += n
                b8_require(total <= B8_CPIO_MAX, "initrd stream")
                data = read(n)
                b8_require(len(data) == n, "initrd stream")
                return data

            while True:
                head = take(110)
                b8_require(head[:6] == b"070701", "initrd cpio")
                b8_require(re.fullmatch(b"[0-9a-fA-F]{104}", head[6:]) and int(head[-8:], 16) == 0, "initrd header")
                mode, size, nlen = (int(head[i:i + 8], 16) for i in (14, 54, 94))
                b8_require(1 < nlen <= 4096, "initrd name")
                raw = take(nlen)
                b8_require(raw.endswith(b"\0") and b"\0" not in raw[:-1], "initrd name")
                name = os.fsdecode(raw[:-1])
                b8_require(not any(take((-(110 + nlen)) % 4)), "initrd padding")
                if name == "TRAILER!!!":
                    b8_require(size == 0, "initrd trailer")
                    return (start - total) % 512
                name = name[2:] if name.startswith("./") else name
                b8_require(name == "." or not {"", "..", "."}.intersection(name.split("/")), "initrd path")
                b8_require(name not in seen, "initrd duplicate")
                seen.add(name)
                entries += 1
                b8_require(entries <= B8_CPIO_ENTRIES, "initrd entries")
                # mkinitramfs 0.148.4 places pre-compressed files and their parent directories first.
                b8_require(main or (stat.S_ISDIR(mode) and not size) or
                           (stat.S_ISREG(mode) and name.endswith((".xz", ".zst"))), "initrd prefix")
                if name == "init":
                    has_init = main and stat.S_ISREG(mode) and size > 0
                module = next((m for m, p in pats.items() if p.fullmatch(name)), None)
                h = hashlib.sha256() if module else None
                left = size
                while left:
                    data = take(min(left, 1 << 20))
                    left -= len(data)
                    if h:
                        h.update(data)
                b8_require(not any(take((-size) % 4)), "initrd padding")
                if module:
                    b8_require(not found[module] and stat.S_ISREG(mode) and size > 0, "initrd module")
                    if required[module]:
                        [(expected, pin)] = required[module]
                        b8_require(expected in ("/" + name, "/usr/" + name) and pin["size"] == size
                                   and pin["sha256"] == h.hexdigest(), "initrd module digest", module)
                    found[module] = True

        if f.peek(6)[:6] == b"070701":
            pad = read_cpio(f.read, False)
            b8_require(entries and f.read(pad) == bytes(pad), "initrd alignment")
            total += pad
            plain = entries
        signature = f.peek(6)[:6]
        b8_require(signature.startswith(b"\x1f\x8b"), "initrd not gzip", signature.hex())
        # Limit both the decoder's output per call and total consumption. Check CRC and reject extra members.
        gz = zlib.decompressobj(31)
        buf = bytearray()

        def read_gzip(n):
            while len(buf) < n and not gz.eof:
                block = gz.unconsumed_tail or f.read(65536)
                b8_require(block, "initrd stream")
                try:
                    buf.extend(gz.decompress(block, 65536))
                except zlib.error:
                    b8_require(False, "initrd stream")
            data = bytes(buf[:n])
            del buf[:n]
            return data

        pad = read_cpio(read_gzip, True)
        tail = read_gzip(pad + 1)
        b8_require(tail in (b"", bytes(pad)) and gz.eof and not gz.unused_data and not f.read(1),
                   "initrd tail")
        total += len(tail)
        b8_require(total <= B8_CPIO_MAX, "initrd stream")
    return dict(size=st.st_size, sha256=digest, entries=entries, plain=plain, init=has_init, raw=total, **found)


def b8_after(spec, root="/"):
    """Read-only facts the generic builder7 survey does not cover. Runs chrooted in the target."""
    def at(rel):
        return os.path.join(root, rel)

    def count(rel):
        try:
            return len(os.listdir(at(rel)))
        except OSError:
            return -1

    kernel, out, bad = spec["kernel"], {}, []
    for path, entry in sorted(spec["payload"].items()):
        p = at(path.lstrip("/"))
        try:
            st = os.lstat(p)
            if "link" in entry:
                ok = stat.S_ISLNK(st.st_mode) and os.readlink(p) == entry["link"]
            else:
                ok = stat.S_ISREG(st.st_mode) and st.st_size == entry["size"]
                if ok:
                    with open(p, "rb") as f:
                        ok = hashlib.file_digest(f, "sha256").hexdigest() == entry["sha256"]
        except OSError:
            ok = False
        if not ok:
            bad.append(path[:60])
    out["payload"] = [len(spec["payload"]), bad[:8]]
    out["boot"] = sorted(os.listdir(at("boot")))[:16]
    try:
        out["initrd"] = b8_initrd(at("boot/initrd.img-" + kernel), kernel, spec["payload"])
    except (B7Error, OSError) as exc:
        out["initrd"] = dict(error="%s %s" % (getattr(exc, "code", type(exc).__name__), getattr(exc, "detail", "")))
    left = []
    for top, dirs, names in os.walk(root):
        left += [os.path.relpath(os.path.join(top, n), root)[:80] for n in dirs + names if B8_TEMP.search(n)]
    out["left"] = left[:8]
    try:
        with open(at(B8_CONF_PATH), "rb") as f:
            out["conf"] = f.read(4097) == B8_CONF
    except OSError:
        out["conf"] = False
    try:
        out["modules_dep"] = os.lstat(at("usr/lib/modules/%s/modules.dep" % kernel)).st_size
    except OSError:
        out["modules_dep"] = 0
    mid = at("etc/machine-id")
    out["machine_id"] = [os.path.lexists(mid), os.lstat(mid).st_size if os.path.lexists(mid) else 0]
    out["tmp"] = [count("tmp"), count("var/tmp")]
    out["present"] = [r for r in ("usr/sbin/policy-rc.d", "mirror") if os.path.lexists(at(r))]
    return out


def b8_judge(survey, extra, info):
    """Compare the generic survey plus b8_after facts with the plan. Returns (failures, evidence)."""
    bad, target, kernel = {}, info["target"], info["kernel"]

    def fail(kind, *items):
        bad.setdefault(kind, []).extend(str(i)[:60] for i in items)

    rows = survey["status"]
    names = [r[0] or "" for r in rows]
    if sorted(names) != sorted(target) or len(set(names)) != len(names):
        fail("package set", *sorted(set(names) ^ set(target))[:5], *[n for n in set(names) if names.count(n) > 1][:3])
    for name, ver, arch, state in rows:
        if name in target and (ver != target[name]["version"] or arch != target[name]["arch"]):
            fail("package version", name)
        if state != "install ok installed":
            fail("package state", "%s=%s" % (name, state))
    wanted = {b8_deb(r): [r["size"], r["sha256"]] for r in info["base"].values()}
    later = {b8_deb(r): [r["size"], r["sha256"]] for r in info["install"].values()}
    cache = survey["archives"]
    if survey["extra"] or any(cache.get(k) != v for k, v in wanted.items()) or any(
            k not in wanted and cache[k] != later.get(k) for k in cache):
        fail("archives", *sorted(set(cache) ^ set(wanted))[:4], *survey["extra"][:3])
    md5 = survey["md5"]
    if md5["nbad"] or md5["pkgs"] + md5["nnomd5"] != len(target) or md5["nnomd5"] > B8_MAX_NOMD5:
        fail("file hashes", *["%s:%s" % tuple(b) for b in md5["bad"][:4]], *md5["nomd5"][:3])
    for name, kind, major, minor in survey["devs"]:
        if kind not in ("c", "l") or (name in B7_DEV_OK and (kind, major, minor) != ("c",) + B7_DEV_OK[name]):
            fail("device list", name)
    if survey["special"]:
        fail("special files", *survey["special"][:4])
    res = survey["residue"]
    if res["proc"] or res["sys"] or res["debootstrap"] or res["mirror"] or extra["present"]:
        fail("residue", *[k for k, v in res.items() if v], *extra["present"])
    os_r = survey["os_release"]
    if (os_r.get("ID"), os_r.get("VERSION_ID"), os_r.get("VERSION_CODENAME")) != ("debian", "13", "trixie"):
        fail("os release", str(os_r))
    if any(not u.startswith("file:") for u in survey["sources"][1]):
        fail("network source", *survey["sources"][1])
    if not all(survey["apt"]):
        fail("apt tools")
    if extra["payload"][1]:
        fail("payload", *extra["payload"][1][:6])
    ini = extra["initrd"]
    if "error" in ini or not (ini["init"] and all(ini[m] for m in B8_MODULES)):
        fail("initrd", ini.get("error", "content"), *[m for m in B8_MODULES if not ini.get(m)])
    boot = ["config-" + kernel, "initrd.img-" + kernel, "vmlinuz-" + kernel]
    if not set(boot) <= set(extra["boot"]) or any(B8_TEMP.search(n) for n in extra["boot"]):
        fail("boot files", *sorted(set(boot) - set(extra["boot"])), *extra["boot"][:3])
    if not extra["conf"]:
        fail("initramfs config")
    if not extra["modules_dep"]:
        fail("modules.dep")
    if extra["left"]:
        fail("dpkg leftovers", *extra["left"][:4])
    if bad:
        return {k: v[:6] for k, v in bad.items()}, None
    inst = sorted(info["install"].values(), key=lambda r: r["name"])
    boot_p = info["payload"]["/boot/vmlinuz-" + kernel]
    evidence = dict(
        installed_sha256=b7_pairs((r[0], r[1]) for r in rows if r[3] == "install ok installed"),
        target_sha256=b7_pairs((n, r["version"]) for n, r in target.items()),
        delta_sha256=hashlib.sha256("".join("%s\0%s\0%s\n" % (r["name"], r["version"], r["sha256"])
                                            for r in inst).encode("ascii")).hexdigest(),
        counts=dict(base=len(info["base"]), install=len(inst), target=len(target), upgraded=len(info["upgraded"])),
        kernel=kernel, vmlinuz=dict(size=boot_p["size"], sha256=boot_p["sha256"]),
        initrd=dict(size=ini["size"], sha256=ini["sha256"], entries=ini["entries"], compress="gzip",
                    plain=ini["plain"], modules=list(B8_MODULES)),
        md5=dict(pkgs=md5["pkgs"], files=md5["files"], bytes=md5["bytes"], nomd5=md5["nnomd5"]),
        usr_tree_sha256=survey["usr_tree"], tree=dict(survey["kinds"]),
        archives_sha256=hashlib.sha256("".join("%s\0%s\n" % (k, v[1]) for k, v in sorted(cache.items()))
                                       .encode("ascii")).hexdigest(),
        cached_delta=len([k for k in cache if k not in wanted]), payload_files=extra["payload"][0],
        machine_id=dict(exists=extra["machine_id"][0], bytes=extra["machine_id"][1]),
        tmp_entries=extra["tmp"], boot=extra["boot"])
    return {}, evidence


def b8_bound(ev):
    """Keep the evidence small enough for the host's marker by dropping optional detail."""
    for key in (None,) + B8_TRIM:
        if key:
            ev.pop(key, None)
            ev["trimmed"] = True
        if len(json.dumps(ev, sort_keys=True, separators=(",", ":"))) <= B8_BOUND:
            return ev
    raise B7Error("b8-evidence size")


def b8_diag(spawned, target):
    parts = []
    for name in ("install", "smoke"):
        if name in spawned:
            parts += [("b8-%s-out" % name, spawned[name]["out"][-2048:]),
                      ("b8-%s-err" % name, spawned[name]["err"][-1024:])]
    parts += [("b8-dpkg", b7_tail(target / "var/log/dpkg.log", 3072)),
              ("b8-term", b7_tail(target / "var/log/apt/term.log", 3072)), ("b8-avc", b7_avc(b7_kmsg()))]
    b7_diag([(n, d) for n, d in parts if d])


def b8_state():
    target = Path(B7_STATE.get("target", ""))
    b8_require(B7_STATE.get("target") == str(B6_ROOT / B7_DIR / "target")
               and B7_STATE.get("mirror") == str(B6_ROOT / "mirror")
               and B7_STATE.get("chroot_target") == B7_TARGET
               and re.fullmatch("[0-9a-f]{64}", str(B7_STATE.get("expected_sha256"))), "b7 state")
    b8_require(target.is_dir() and not target.is_symlink() and target.resolve(strict=True) == target, "target dir")
    return target


def b8_run(plan, started, spawned):
    target, time_left = b8_state(), lambda: B8_WALL - (time.monotonic() - started)
    timing, mount_proc = {}, ("proc", None, str(target / "proc"))
    b8_stage("plan")
    info = b8_plan(plan)
    b8_stage("mirror")
    root = B6_ROOT
    files = b7_mirror(root)
    b8_files(files, info)
    chain = b8_chain(root, files, info)
    timing["mirror"] = round(time.monotonic() - started, 1)
    b8_stage("preflight")
    before = b7_layout()
    b8_require(before["free"] >= info["min_free"], "resources", dict(free=before["free"], need=info["min_free"]))
    b8_judge_pre(b7_in_root(target, lambda: b8_pre()), info)
    b8_stage("install")
    debs = tuple("/mirror/" + r["path"] for r in sorted(info["install"].values(), key=lambda r: r["name"]))
    fsize = b8_fsize(info)
    wall = int(time_left() - B8_RESERVE)
    b8_require(wall >= B8_MIN_WALL, "time budget", wall)
    try:
        b8_put(target, "usr/sbin/policy-rc.d", B8_POLICY, 0o755)
        b8_put(target, B8_CONF_PATH, B8_CONF, 0o644)
        os.mkdir(target / "mirror")
        os.chmod(target / "mirror", 0o755)
        run = spawned["install"] = b8_spawn(target, B8_APT + debs, (mount_proc, ("bind-ro", B7_STATE["mirror"],
                                            str(target / "mirror"))), wall, fsize)
        b8_apt_ok(run)
        timing["install"] = run["wall"]
        smoke = {}
        for name, argv, shape in B8_SMOKE:
            res = spawned["smoke"] = b8_spawn(target, argv, (mount_proc,), 30)
            b7_run_ok(res, "smoke")
            b8_require(re.fullmatch(shape, res["out"]), "smoke output", name)
            smoke[name] = hashlib.sha256(res["out"]).hexdigest()[:16] if name == "audit" else res["out"].decode().strip()
    finally:
        b8_unprepare(target)
    if hasattr(os, "sync"):
        os.sync()
    b7_layout(final=True)
    b8_stage("audit")
    spec = dict(kernel=info["kernel"], payload=info["payload"])
    got = b7_in_root(target, lambda: dict(survey=b7_survey(B7_STATE["index"]), extra=b8_after(spec)),
                     wall=max(30, min(150, int(time_left() - 20))))
    bad, evidence = b8_judge(got["survey"], got["extra"], info)
    b8_require(not bad, "verification", bad)
    free = b7_layout(final=True)["free"]
    elapsed = round(time.monotonic() - started, 1)
    b8_require(elapsed <= B8_WALL, "wall", elapsed)
    evidence.update(ok=True, status="target-installed-verified", stages=list(B8_STAGES[:-1]),
                    apt=dict(rc=run["code"], wall=run["wall"], out_sha256=hashlib.sha256(run["out"]).hexdigest(),
                             out_bytes=len(run["out"]), err_bytes=len(run["err"]), flags=run["flags"], fsize=fsize),
                    smoke=smoke, mirror=dict(files=len(files), inventory=B6_INVENTORY, **chain),
                    limits=dict(wall=B8_WALL, install_wall=wall, free_before=before["free"], free_after=free,
                                min_free=info["min_free"]),
                    timing=dict(timing, rest=round(elapsed - timing["mirror"] - timing["install"], 1)), elapsed=elapsed)
    b8_stage("done")
    B8_STATE.update(target=str(target), kernel=info["kernel"], vmlinuz="/boot/vmlinuz-" + info["kernel"],
                    initrd="/boot/initrd.img-" + info["kernel"])
    return b8_bound(evidence)


def b8_install(plan):
    """Install the plan's 40 delta debs over the builder7 target. Returns bounded evidence or raises B7Error."""
    started = time.monotonic()
    B8_STATE.clear()
    spawned = {}
    try:
        return b8_run(plan, started, spawned)
    except Exception as exc:
        code, where = b7_code(exc)
        detail = "stage=%s %s %s" % (B8_STATE.get("stage", "start"), where, getattr(exc, "detail", "") or "")
        try:
            b8_diag(spawned, Path(B7_STATE.get("target", "/nonexistent")))
        except Exception:
            pass
        raise B7Error(code if code.startswith("b8-") else "b8-" + code[:40],
                      re.sub(r"[^\x20-\x7e]", "?", detail)[:240]) from None
