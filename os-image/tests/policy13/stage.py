"""Read-only policy13 verification for the WSL hexgenie user, plus two explicit writers.

Only --fetch-approved can request the fixed Debian archive. Neither archive,
parser nor package hook is executed or expanded onto the host filesystem.
"""
from datetime import datetime, timezone
from hashlib import md5, sha256
from io import BytesIO
import json
import lzma
import os
from pathlib import Path
import re
import stat
import struct
import subprocess
import sys
import tarfile

HERE = Path(__file__).absolute().parent
ROOT = HERE.parents[2]
HIVE = Path("/mnt/d/hive-work")
WORK = HIVE / "genesis-checks-1217/policy13"
SHARED = HIVE / "hx-resume-20261213/integration"
CHECKS = HERE.parent
GPGV = Path("/usr/bin/gpgv")
PACKAGE = WORK / "apparmor_4.1.0-1_amd64.deb"
TARGETS = {key: WORK / ("policy-" + key + ".tar") for key in "ab"}
PARSER = "usr/sbin/apparmor_parser"
NOTICE = "usr/share/doc/apparmor/copyright"
BINARY = "usr/lib/x86_64-linux-gnu/"
MANIFEST = "0ed8f57ef5fdeb187906957b4e6bda425813f33934242bbf390853bbd0c6bbce"
HELPERS = {"builder8/packages.py": "c8c31064b34cdbc98b429935ef2b4fdf39019fb300ccd867d7b8bf9f58eb8e7f",
           "wheels13/sources.py": "24056a2e0e491da50f281c4e205c9e9301724c9156bccef30f5bc935eefa8693",
           "wheels13/elf.py": "2ae670bb17d855bed7e6d1bcb0263384d9fdbb60f745c58b2fe97fe5d5f4c267"}


def need(ok, reason):
    if not ok:
        raise ValueError(reason)


def sha(data):
    return sha256(data).hexdigest()


def guard():
    need(sys.platform == "linux" and sys.executable == "/usr/bin/python3" and sys.flags.isolated
         and sys.flags.no_site and sys.dont_write_bytecode and __debug__
         and os.getuid() == os.geteuid() == 1000, "use unprivileged WSL python3 -IB -S")
    need(ROOT == HIVE / "genesis-1217" == Path.cwd(), "wrong checkout")
    for folder in (ROOT, HERE, ROOT / "ledger/overseer", ROOT / "ledger/overseer/packets/W14-DUAL/a1",
                   CHECKS / "builder8", CHECKS / "wheels13", WORK.parent, WORK, SHARED, SHARED / "ledger/overseer",
                   SHARED / "ledger/overseer/packets/W14-DUAL/a1", SHARED / "ledger/overseer/packets/W14-GUEST/a1"):
        need(folder.resolve() == folder and not os.path.lexists(folder / "STOP"), "STOP or redirected directory")


def helpers():
    guard()
    for file, expected in HELPERS.items():
        path = CHECKS / file
        need(path.resolve(strict=True) == path and path.stat().st_nlink == 1
             and 0 < path.stat().st_size < 65536 and sha(path.read_bytes()) == expected, "checker pin")
    paths = [str(CHECKS / name) for name in ("builder8", "wheels13")]
    sys.path[:0] = paths
    try:
        import packages
        import sources
        import elf
    finally:
        del sys.path[:2]
    for module, path in zip((packages, sources, elf), HELPERS, strict=True):
        need(Path(module.__file__) == CHECKS / path, "unexpected checker")
    packages.guard()
    return packages, elf


def fields(text):
    items = re.findall(r"(?m)^([A-Za-z0-9-]+): (.*)$", re.sub(r"\n[ \t]+", " ", text))
    need(len(dict(items)) == len(items), "duplicate Debian fields")
    return dict(items)


def signed(path, pin, p, lock):
    """Verify the exact InRelease with the W14 keyring. No GnuPG home or key discovery."""
    with (p.checked(GPGV, 4 << 20, lock["gpgv_sha256"]),
          p.checked(p.KEY, 2 << 20, lock["keyring_sha256"]),
          p.checked(path, 1 << 20, pin["release"]) as f):
        result = subprocess.run([GPGV, "--status-fd", "1", "--keyring", p.KEY, path],
                                env=dict(HOME="/nonexistent", LANG="C", LC_ALL="C", PATH="/usr/bin:/bin"),
                                stdin=subprocess.DEVNULL, capture_output=True, timeout=15)
        valid = re.findall(rb"(?m)^\[GNUPG:\] VALIDSIG ([A-F0-9]{40}) ", result.stdout)
        need(result.returncode == 0 and [s.decode("ascii") for s in valid] == pin["signers"]
             and len(set(valid)) >= 2, "Debian signature")
        return f.read()


def check_release(raw, suite, pin, p):
    body = raw.decode("utf-8").split("\n\n", 1)[1].split("-----BEGIN PGP SIGNATURE-----", 1)[0]
    body = re.sub(r"(?m)^- ", "", body)
    row = fields(body)
    need(row["Codename"] == suite and row["Origin"] == "Debian" and row["Date"] == pin["date"]
         and row.get("Valid-Until") == pin["until"] and "amd64" in row["Architectures"].split()
         and ("updates/main" if suite == "trixie-security" else "main") in row["Components"].split()
         and (suite != "trixie" or row["Version"] == "13.8"),
         "Debian release header")
    block = body.split("\nSHA256:\n", 1)[1]
    for suffix in ("", ".xz"):
        key = p.INDEX + suffix
        matches = re.findall(r"(?m)^ ([0-9a-f]{64}) +(\d+) " + re.escape(key) + "$", block)
        need(len(matches) == 1 and [matches[0][0], int(matches[0][1])] == pin["files"][key],
             "Debian package index not bound to signed release")


def index(p, lock, suite, pin, names):
    """Expose only the authenticated in-memory release/index pair to Builder8."""
    prefix = p.group(suite) + "/dists/" + suite + "/"
    folder = p.DUAL / "mirror1" / prefix
    release = signed(folder / "InRelease", pin, p, lock)
    check_release(release, suite, pin, p)
    key = p.INDEX + ".xz"
    digest, size = pin["files"][key]
    with p.checked(folder / key, size, digest) as f:
        compressed = f.read()
    need(len(compressed) == size, "index length")
    pair = {"mirror/" + prefix + "InRelease": release, "mirror/" + prefix + key: compressed}

    class Pair:
        def extractfile(self, path):
            return BytesIO(pair[path])

    return p.index(Pair(), suite, pin, names)


def authenticate():
    p, elf = helpers()
    lock = p.load(HERE / "sources.json", MANIFEST)
    plan = p.load(p.PLAN, lock["plan_sha256"])
    need(plan["lock_sha256"] == lock["w14_lock_sha256"] == p.LOCK_HASH and lock["keyring_sha256"] == p.KEY_HASH,
         "W14 trust roots")
    original = p.load(p.LOCK, p.LOCK_HASH)
    metadata = original["inputs"]
    expires = p.dates(metadata, datetime.now(timezone.utc))
    need(plan["expires"] == expires == lock["expires"], "expiry mismatch")
    main = metadata["trixie"]
    need(main["release"] == lock["inrelease_sha256"] and main["files"][p.INDEX][0] == lock["packages_sha256"]
         and main["files"][p.INDEX + ".xz"][0] == lock["packages_xz_sha256"], "main index pins")
    target = {r["name"]: r for r in plan["target"]}
    need(len(target) == len(plan["target"]) == 111 and "apparmor" not in target
         and target["libc6"]["version"] == lock["libc6"] and "libapparmor1" in target, "guest plan")
    spec = lock["archive"]
    expected = dict(target, apparmor=spec)
    files = {r["path"]: (r["sha256"], r["size"]) for r in expected.values()}
    rows = {}
    for suite, pin in metadata.items():
        p.guard()
        wanted = {n for n, r in expected.items() if r["suite"] == suite}
        result = index(p, lock, suite, pin, wanted)
        need(wanted == result.keys(), "missing signed package")
        for name, row in result.items():
            need(p.archive(row, suite, files) == expected[name], "signed package identity")
        rows.update(result)
    need(rows.keys() == expected.keys() and rows["apparmor"]["Depends"] == lock["depends"]
         and "Pre-Depends" not in rows["apparmor"], "AppArmor relations")
    p.closure(rows, rows)  # All declared hard dependencies and conflicts of the 112 records.
    guard()
    return p, elf, lock, target, rows


def ar_parts(raw):
    stream = BytesIO(raw)
    need(stream.read(8) == b"!<arch>\n", "Debian magic")
    parts = []
    for name in (b"debian-binary", b"control.tar.xz", b"data.tar.xz"):
        header = stream.read(60)
        need(len(header) == 60 and header[:16] == name.ljust(16) and header[58:] == b"\x60\n"
             and header[28:48] == b"0     0     100644  " and header[16:28].strip().isdigit()
             and header[48:58].strip().isdigit(), "ar metadata")
        length = int(header[48:58])
        need(0 < length <= 4 << 20, "ar bounds")
        data = stream.read(length)
        need(len(data) == length and (not length % 2 or stream.read(1) == b"\n"), "ar truncation")
        parts.append(data)
    need(parts[0] == b"2.0\n" and not stream.read(1), "ar version or suffix")
    return parts[1:]


def members(xz, limit):
    """Treat all package links as strings. Only regular member contents can be read."""
    decoder = lzma.LZMADecompressor(format=lzma.FORMAT_XZ, memlimit=96 << 20)
    raw = decoder.decompress(xz, max_length=limit + 1)
    need(len(raw) <= limit and decoder.eof and not decoder.unused_data, "xz bounds or suffix")
    files, links, seen = {}, {}, set()
    offset = 0
    with tarfile.open(fileobj=BytesIO(raw), mode="r:") as tar:
        for item in tar:
            name = item.name
            need(re.fullmatch(r"\.(?:/[A-Za-z0-9_.+@=-]+)*", name) and not {".", ".."}.intersection(name.split("/")[1:])
                 and name not in seen and len(seen) < 1024 and not item.pax_headers
                 and item.uid == item.gid == 0 and not item.mode & 0o6000 and not item.sparse
                 and item.offset == offset and item.offset_data == offset + 512
                 and item.type in (tarfile.REGTYPE, tarfile.DIRTYPE, tarfile.SYMTYPE), "tar metadata")
            seen.add(name)
            key = name.removeprefix("./")
            end = item.offset_data + item.size
            offset = end + (-item.size % 512)
            need(offset <= len(raw) and not any(raw[end:offset]), "package padding")
            if item.type == tarfile.REGTYPE:
                need(0 <= item.size <= 4 << 20 and not item.linkname and item.mode in (0o644, 0o755),
                     "regular member metadata")
                files[key] = (item.mode, raw[item.offset_data:end])
            elif item.type == tarfile.SYMTYPE:
                need(not item.size and not item.linkname.startswith("/"), "package symbolic link")
                links[key] = item.linkname
            else:
                need(not item.size and not item.linkname, "directory metadata")
    need(offset > 0 and len(raw) >= offset + 1024 and not any(raw[offset:]), "tar terminator")
    return files, links


def inspect_deb(raw, pin, row):
    need(len(raw) == pin["size"] and sha(raw) == pin["sha256"], "unapproved package bytes")
    control, content = ar_parts(raw)
    hooks, aliases = members(control, 1 << 20)
    need(not aliases, "control links")
    text = hooks["control"][1]
    header = fields(text.decode("utf-8"))
    for key in ("Package", "Version", "Architecture", "Depends", "Installed-Size", "Breaks", "Conflicts", "Pre-Depends"):
        need(header.get(key) == row.get(key), "control/index disagreement")
    files, links = members(content, 16 << 20)
    return hooks, files, links


def approved(archive, row, lock):
    hooks, files, links = inspect_deb(archive, lock["archive"], row)
    need(sha(hooks["control"][1]) == lock["control_sha256"] and len(files) == 383
         and links == {"usr/sbin/apparmor_status": "aa-status"}, "AppArmor archive structure")
    # Debian's MD5 list is an internal layout check only. Authentication is SHA-256 above.
    configs = {name.removeprefix("/") for name in hooks["conffiles"][1].decode("ascii").splitlines()}
    need(len(configs) == 255 and all(n.startswith("etc/") and n in files for n in configs), "config roster")
    expected = {k: md5(v[1], usedforsecurity=False).hexdigest() for k, v in files.items() if k not in configs}
    pairs = [line.split("  ", 1) for line in hooks["md5sums"][1].decode("ascii").splitlines()]
    need(len(pairs) == len(expected) and {k: h for h, k in pairs} == expected, "package checksums")
    sections = [fields(s) for s in files[NOTICE][1].decode("utf-8").split("\n\n")]
    for pattern, license_name in lock["licenses"].items():
        need([s["License"] for s in sections if s.get("Files") == pattern] == [license_name], "copyright")
    result = {}
    for key, old_mode, mode in ((PARSER, 0o755, 0o555), (NOTICE, 0o644, 0o444)):
        original, data = files[key]
        path = "image/" + key
        need(original == old_mode and lock["entries"][path] == dict(mode=format(mode, "04o"), size=len(data),
             sha256=sha(data)), "selected member pin")
        result[path] = (mode, data)
    need(result.keys() == lock["entries"].keys(), "unreviewed entry")
    return result


def interpreter(data):
    h = struct.unpack_from("<16sHHIQQQIHHHHHH", data)
    names = []
    for i in range(h[10]):
        kind, _, off, _, _, size, _, _ = struct.unpack_from("<IIQQQQQQ", data, h[5] + i * 56)
        if kind == 3:
            need(1 < size < 256 and off + size <= len(data) and data[off + size - 1] == 0, "ELF PT_INTERP")
            names.append(data[off:off + size - 1].decode("ascii"))
    need(len(names) == 1, "ELF interpreter count")
    return names[0]


def symbols(data):
    """Non-weak imports and globally visible dynamic symbol names. No loader invocation."""
    header = struct.unpack_from("<16sHHIQQQIHHHHHH", data)
    start, size, count = header[6], header[11], header[12]
    need(0 < count < 256 and size == 64 and start + count * size <= len(data), "ELF sections")
    sections = [struct.unpack_from("<IIQQQQIIQQ", data, start + i * size) for i in range(count)]
    dyn, = [x for x in sections if x[1] == 11]
    need(dyn[9] == 24 and dyn[5] % 24 == 0 and dyn[4] + dyn[5] <= len(data) and dyn[6] < count, "ELF symbols")
    strings = sections[dyn[6]]
    need(strings[1] == 3 and strings[4] + strings[5] <= len(data), "ELF symbol strings")
    table = data[strings[4]:strings[4] + strings[5]]
    given, required = set(), set()
    for pos in range(dyn[4], dyn[4] + dyn[5], 24):
        name, info, visibility, section, _, _ = struct.unpack_from("<IBBHQQ", data, pos)
        if name:
            label = table[name:table.index(b"\0", name)].decode("ascii")
            if section and info >> 4 in (1, 2) and visibility & 3 in (0, 3):
                given.add(label)
            if not section and info >> 4 == 1:
                required.add(label)
    return given, required


def linkage(parser, providers, elf, lock):
    executable = elf.inspect_elf(parser)
    need(interpreter(parser) == lock["interpreter"] and not executable["soname"]
         and executable["needed"] == sorted(providers), "interpreter or dependencies")
    loaded = {name: elf.inspect_elf(blob) for name, blob in providers.items()}
    for name, report in loaded.items():
        need(report["soname"] == name and report["sha256"] == lock["provider_sha256"][name],
             "ELF provider identity")
    checks = 0
    for report in [executable, *loaded.values()]:
        need(not report["paths"] and set(report["needed"]) <= loaded.keys(), "unresolved object or search path")
        for name, required in report["versions"].items():
            need(set(required) <= set(loaded[name]["exports"]), "missing ELF version namespace")
            checks += len(required)
    symbols_by_name = {name: symbols(data) for name, data in providers.items()}
    available = set().union(*(s[0] for s in symbols_by_name.values()))
    needs = [symbols(parser)[1], *(s[1] for s in symbols_by_name.values())]
    need(all(required <= available for required in needs), "unresolved dynamic symbol")
    return dict(interpreter=lock["interpreter"], needed=executable["needed"], version_checks=checks,
                parser_imports=len(needs[0]), provider_imports=sum(map(len, needs[1:])), added_libraries=[])


def material():
    p, elf, lock, target, rows = authenticate()
    with p.checked(PACKAGE, lock["archive"]["size"], lock["archive"]["sha256"]) as source:
        need(not os.fstat(source.fileno()).st_mode & 0o222, "archive is writable")
        chosen = approved(source.read(), rows["apparmor"], lock)

    def payload(name):
        pin = target[name]
        with p.checked(p.DUAL / "mirror1" / pin["path"], pin["size"], pin["sha256"]) as stream:
            _, files, links = inspect_deb(stream.read(), pin, rows[name])
        return files, links

    base, aliases = payload("base-files")
    libc, links = payload("libc6")
    need(aliases["lib64"] == "usr/lib64" and aliases["lib"] == "usr/lib"
         and links == {"usr/lib64/ld-linux-x86-64.so.2": "../lib/x86_64-linux-gnu/ld-linux-x86-64.so.2"},
         "merged /usr loader aliases")
    for name, pin in lock["common_license_sha256"].items():
        need(sha(base["usr/share/common-licenses/" + name][1]) == pin, "base license text")
    providers = {name: libc[BINARY + name][1] for name in lock["provider_sha256"]}
    info = linkage(chosen["image/" + PARSER][1], providers, elf, lock)
    p.guard()
    guard()
    return lock, chosen, info


def media(chosen, lock):
    """Canonical USTAR. Root ownership, read-only modes, ordered regular files only."""
    paths = {"image/" + PARSER: 0o555, "image/" + NOTICE: 0o444}
    need(chosen.keys() == paths.keys(), "media file set")
    output = BytesIO()
    with tarfile.open(fileobj=output, mode="w:", format=tarfile.USTAR_FORMAT, encoding="ascii") as tar:
        for path, mode in sorted(paths.items()):
            actual, data = chosen[path]
            need(actual == mode and lock["entries"][path] == dict(mode=format(actual, "04o"),
                 size=len(data), sha256=sha(data)), "media member")
            member = tarfile.TarInfo(path)
            member.mode, member.size, member.uid, member.gid, member.mtime = mode, len(data), 0, 0, 0
            tar.addfile(member, BytesIO(data))
    data = output.getvalue()
    need(len(data) == lock["media_bytes"] and sha(data) == lock["media_sha256"], "media identity")
    return data


def readback(data, chosen, lock):
    """Compare all bytes, including names, mode, zero padding, terminator and EOF."""
    need(data == media(chosen, lock), "supplement mismatch")


def write_once(path, data):
    guard()
    need(path in (*TARGETS.values(), PACKAGE) and WORK.is_dir() and not os.path.lexists(path),
         "create-only destination")
    source = (HERE / "sources.json").read_bytes()
    need(sha(source) == MANIFEST, "source pin")
    lock = json.loads(source)
    size, digest = ((lock["archive"]["size"], lock["archive"]["sha256"]) if path == PACKAGE
                    else (lock["media_bytes"], lock["media_sha256"]))
    need(len(data) == size and sha(data) == digest, "unapproved output")
    with path.open("xb") as f:
        need(f.write(data) == len(data), "short write")
        f.flush()
        os.fsync(f.fileno())
        st = os.fstat(f.fileno())
        need(stat.S_ISREG(st.st_mode) and st.st_nlink == 1, "regular destination required")
        try:
            os.fchmod(f.fileno(), 0o444)
        except PermissionError:
            # DrvFS reports root ownership for files created on this drive by
            # uid 1000. Do not elevate. Verification remains closed until sealed.
            need(st.st_uid == 0, "cannot seal output")
    guard()
    need(path.resolve(strict=True) == path and os.path.samestat(st, path.lstat()), "destination identity")
    need(st.st_size == size and path.read_bytes() == data, "write readback")
    if path.stat().st_mode & 0o222:
        print("Pending Windows read-only seal. Use --seal with Windows Python, then verify in WSL.", file=sys.stderr)
        raise SystemExit(3)


def seal(slot):
    """Set only Windows' read-only attribute on one exact scratch file, after pin checks."""
    need(sys.platform == "win32" and sys.flags.isolated and sys.dont_write_bytecode and __debug__
         and Path(sys.executable) == Path("D:/Plans/hexGenieOS/runtime/python-no-build-s0-02-fix/Scripts/python.exe")
         and ROOT == Path("D:/hive-work/genesis-1217") == Path.cwd(), "use pinned Windows Python -IB")
    need(slot in ("a", "b", "archive"), "unknown seal target")
    work = ROOT.parent / "genesis-checks-1217/policy13"
    shared = ROOT.parent / "hx-resume-20261213/integration"
    for base in (ROOT, HERE, ROOT / "ledger/overseer", work.parent, work, shared, shared / "ledger/overseer",
                 shared / "ledger/overseer/packets/W14-DUAL/a1", shared / "ledger/overseer/packets/W14-GUEST/a1"):
        need(base.resolve() == base and not os.path.lexists(base / "STOP"), "STOP or path redirection")
    body = (HERE / "sources.json").read_bytes()
    need(sha(body) == MANIFEST, "source pin")
    lock = json.loads(body)
    path = work / (PACKAGE.name if slot == "archive" else TARGETS[slot].name)
    size, pin = ((lock["archive"]["size"], lock["archive"]["sha256"]) if slot == "archive"
                 else (lock["media_bytes"], lock["media_sha256"]))
    st = path.lstat()
    need(path.resolve(strict=True) == path and stat.S_ISREG(st.st_mode) and st.st_nlink == 1
         and not st.st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT and st.st_size == size
         and sha(path.read_bytes()) == pin and os.path.samestat(st, path.lstat()), "unapproved seal target")
    if st.st_mode & 0o222:
        path.chmod(0o444)
    need(not path.stat().st_mode & 0o222 and sha(path.read_bytes()) == pin, "read-only seal failed")
    return dict(status="SEALED", sha256=pin, verified="NOT_RUN")


def process(slot, create):
    need(type(slot) is str and slot in TARGETS and type(create) is bool, "unknown operation")
    lock, chosen, info = material()
    path = TARGETS[slot]
    if create:
        write_once(path, media(chosen, lock))
    p, _ = helpers()
    with p.checked(path, lock["media_bytes"], lock["media_sha256"]) as f:
        need(not os.fstat(f.fileno()).st_mode & 0o222, "supplement is writable")
        readback(f.read(), chosen, lock)
    guard()
    return dict(schema="policy13-verified-v1", static="PASS", package=lock["archive"], linkage=info,
                entries=lock["entries"], media_bytes=lock["media_bytes"], media_sha256=lock["media_sha256"],
                expires=lock["expires"], installed="NOT_RUN", guest_enforcement="NOT_RUN")


def verify(slot="a"):
    """Reconstruct the supplement offline from the signed sources and check the staged file."""
    return process(slot, False)


def acquire():
    """Optional explicit, fixed acquisition only. Nothing else calls this on verification or build."""
    import http.client
    import ssl
    p, _, lock, _, rows = authenticate()
    pin = lock["archive"]
    need(pin["size"] == 710236 and pin["path"] == "debian/pool/main/a/apparmor/" + PACKAGE.name
         and not os.path.lexists(PACKAGE), "wrong or existing archive")
    WORK.mkdir(exist_ok=True)
    guard()
    conn = http.client.HTTPSConnection("deb.debian.org", timeout=15, context=ssl.create_default_context())
    try:
        conn.request("GET", "/" + pin["path"], headers={"Accept-Encoding": "identity", "Connection": "close"})
        reply = conn.getresponse()
        need(reply.status == 200 and reply.length == pin["size"] and not reply.chunked
             and reply.getheader("Content-Encoding") in (None, "identity"), "unexpected HTTP reply")
        data = reply.read(pin["size"])
    finally:
        conn.close()
    approved(data, rows["apparmor"], lock)
    write_once(PACKAGE, data)
    with p.checked(PACKAGE, pin["size"], pin["sha256"]):
        pass
    return pin


if __name__ == "__main__":
    args = sys.argv[1:]
    if args == ["--fetch-approved"]:
        report = acquire()
    elif len(args) == 2 and args[0] == "--seal":
        report = seal(args[1])
    elif not args:
        report = verify()
    else:
        need(len(args) == 2 and args[0] in ("--verify", "--build"), "use --verify or --build with a or b")
        report = process(args[1], args[0] == "--build")
    print(json.dumps(report, sort_keys=True, indent=2))
