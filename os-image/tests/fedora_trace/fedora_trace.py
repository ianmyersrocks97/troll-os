"""Inert trace of the files fedora_inventory could not attest: the delivered initramfs, 12 changed files, 16 absent files, 107 unattested files.

Scan (writes the report):  python -I -B fedora_trace.py --scan --blobs DIR --meta DIR --out FILE --date YYYY-MM-DD [--entries FILE]
Verify the report offline: python -I -B fedora_trace.py [--report trace.json] [--rescan --blobs DIR --meta DIR]

Nothing from the layers is executed, mounted or extracted to a tree. The only bytes held in memory are: the initramfs member (and its
decoded cpio), the intel-ucode inputs, a few small policy/config files and treefile.json. The initramfs is walked (cpio headers, file
bytes hashed, nothing written) and every regular file is compared with the signed per-file SHA-256 digests of the verified RPM headers
(same RSA/digest checks as fedora_inventory). Account databases (passwd/group/shadow/gshadow ...) are never hashed or parsed here.
A file that differs from a signed digest, or that no signed header lists, is reported as such and NEVER trusted.
Exit: 0 consistent and nothing open, 1 a check FAILED, 2 consistent but trust gaps remain.
"""
import bz2, collections, gzip, hashlib, io, json, lzma, os, re, stat, struct, sys, tarfile, tempfile, shutil, zlib

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)                                     # python -I does not add the script dir
sys.path.insert(0, os.path.join(HERE, "..", "fedora_inventory"))
import fedora_inventory as INV  # noqa: E402  (Header, file_table, verify_header_sig, parse_key, check_files, make_resolver, read_rpmdb, scan_layers)
import zstd_pure as Z  # noqa: E402

M = INV.M
T = INV.T
HOST_RE = re.compile(r"[A-Za-z]:[\\/]|ianmy|\bUsers[\\/]|Bearer |authorization:", re.I)      # word-bounded: dracut module names such as "sysusers" are text, not a path
MAX_INITRAMFS = 256 * 2**20          # member bytes
MAX_DECODED = 1 << 30                # decoded bytes per compressed segment
MAX_CPIO_ENTRIES = 300_000
MAX_CAPTURE = 320 * 2**20
LIST_CAP = 300
ACCOUNT_BASE = {"passwd", "group", "shadow", "gshadow", "subuid", "subgid", "passwd-", "group-", "shadow-", "gshadow-", "opasswd"}
BUILD_TEXT_RE = re.compile(r"^usr/lib/dracut/(build-parameter\.txt|modules\.txt|dracut-\d[^/]*)$")
INITRAMFS_RE = re.compile(r"^usr/lib/modules/[^/]+/initramfs\.img$")
SCRIPT_TAGS = {"PREIN": 1023, "POSTIN": 1024, "PREUN": 1025, "POSTUN": 1026, "PRETRANS": 1151, "POSTTRANS": 1152}
TREEFILE = "usr/share/rpm-ostree/treefile.json"
INVENTORY_JSON = os.path.join(HERE, "..", "fedora_inventory", "inventory.json")

TRUST_GAP = [
    "Every verdict here rests on the same signed RPM headers as fedora_inventory (RSAHEADER over the original header, pinned Fedora 44 key). "
    "The package payloads were never available offline, so a changed or regenerated file can only be classified, not reconstructed or re-attested.",
    "A file whose bytes equal a signed digest is evidence of identical bytes, not of how or why the initramfs was assembled; the assembly "
    "(dracut run, module selection, ordering, timestamps, owner/mode) is unattested and unrepeatable from this data.",
    "Unattested, regenerated and changed files stay untrusted. Equality to recipe text (treefile.json) or to another image file only shows "
    "the image is self-consistent; treefile.json itself is not signed by Fedora.",
    "The zstd decoder is a bounded pure-Python implementation validated by libzstd-made vectors and by the frame content checksum plus the "
    "signed-digest matches on real data; it is not a hardened decoder and runs in this process (no sandbox).",
    "Hard links, xattrs, SELinux labels, owners, mtimes and ELF-level equivalence (stripped / relinked binaries) were not compared; account "
    "databases were deliberately left unread.",
    "The cosign signature of the image is still unverified; layer bytes are pinned by registry digest over TLS only.",
]


class TraceError(Exception):
    pass


def is_account(path):
    """Account databases (never hashed or parsed): etc/passwd ..., and the nss-altfiles copies in usr/lib. usr/bin/passwd is a program."""
    d, _, b = path.rpartition("/")
    return b in ACCOUNT_BASE and d in ("etc", "usr/etc", "usr/lib")


def sha(b):
    return hashlib.sha256(b).hexdigest()


# ============================================================================ second layer pass: bounded in-memory capture
def capture(blobs, pins, wanted):
    """Stream the layers again (length, sha256 and diff_id re-verified) and return {name: bytes} for wanted(name, size) -> cap (0 = skip)."""
    d = pins["dev_minimal"]
    got, total = {}, 0
    for i, (lay, diff) in enumerate(zip(d["layers"], d["diff_ids"])):
        path = os.path.join(blobs, lay["digest"].replace(":", "_"))
        if M.sha_file(path, lay["size"]) != lay["digest"]:
            raise TraceError("layer sha256 differs from pin")
        n = 0
        try:
            with open(path, "rb") as f:
                tap = M.Tap(gzip.GzipFile(fileobj=f, mode="rb"), M.MAX_UNCOMPRESSED)
                with tarfile.open(fileobj=io.BufferedReader(tap, 1 << 20), mode="r|") as tf:
                    for ti in tf:
                        n += 1
                        if n > M.MAX_ENTRIES:
                            raise TraceError("too many tar entries")
                        name = M.norm(ti.name).strip("/")
                        if len(name) > M.MAX_NAME or "\x00" in name or ".." in name.split("/"):
                            raise TraceError("hostile path name")
                        if ti.islnk():                         # tar hard link: same bytes as an earlier member (shared, not copied)
                            tgt = M.norm(ti.linkname).strip("/")
                            if tgt in got and wanted(name, len(got[tgt])):
                                got[name] = got[tgt]
                            continue
                        if not ti.isreg():
                            continue
                        cap = wanted(name, ti.size)
                        if not cap:
                            continue
                        if ti.size > cap or total + ti.size > MAX_CAPTURE:
                            raise TraceError("capture bound exceeded for " + name)
                        b = tf.extractfile(ti).read(ti.size)
                        if len(b) != ti.size:
                            raise TraceError("short read for " + name)
                        got[name] = b
                        total += len(b)
                while tap.read(1 << 20):
                    pass
        except (tarfile.TarError, EOFError, OSError, zlib.error) as e:
            raise TraceError("%s: %s" % (type(e).__name__, e))
        if "sha256:" + tap.h.hexdigest() != diff:
            raise TraceError("diff_id differs from pin")
    return got


# ============================================================================ cpio (newc) walker, bounded, no extraction
HDR_RE = re.compile(rb"07070[12][0-9A-Fa-f]{104}")


def parse_cpio(buf, start=0):
    """Returns (entries, end). entry = dict(name, mode, ino, nlink, dev, size, off). Fails closed on any irregularity."""
    pos, ents, n = start, [], len(buf)
    while True:
        if pos + 110 > n or not HDR_RE.fullmatch(buf, pos, pos + 110):
            raise TraceError("bad or truncated cpio header at %d" % pos)
        f = [int(buf[pos + 6 + 8 * i:pos + 14 + 8 * i], 16) for i in range(13)]
        ino, mode, _uid, _gid, nlink, _mt, fsize, dmaj, dmin, _rma, _rmi, nsize, _chk = f
        if not 1 <= nsize <= M.MAX_NAME + 1:
            raise TraceError("cpio name length out of range")
        ns, ne = pos + 110, pos + 110 + nsize
        if ne > n or buf[ne - 1] != 0:
            raise TraceError("cpio name not NUL terminated")
        ds = (ne + 3) & ~3
        de = ds + fsize
        if de > n:
            raise TraceError("cpio data overruns the archive")
        name = bytes(buf[ns:ne - 1])
        pos = (de + 3) & ~3
        if name == b"TRAILER!!!":
            return ents, pos
        if len(ents) >= MAX_CPIO_ENTRIES:
            raise TraceError("too many cpio entries")
        ents.append({"name": name, "mode": mode, "ino": ino, "nlink": nlink, "dev": (dmaj, dmin), "size": fsize, "off": ds})


def clean_name(raw):
    s = raw.decode("utf-8", "surrogateescape")
    while s.startswith("./"):
        s = s[2:]
    s = s.strip("/")
    if "\x00" in s or ".." in s.split("/") or len(s) > M.MAX_NAME:
        raise TraceError("hostile cpio name")
    return s


def decompress(kind, data, pos, max_out):
    """Returns (plain bytes, new pos, info). kind in zstd gzip xz bzip2."""
    mv = memoryview(data)[pos:]
    if kind == "zstd":
        out = bytearray()
        flag = data[pos + 4] if pos + 4 < len(data) else 0
        newpos = Z.decode_frame(data, pos, max_out, out)
        return bytes(out), newpos, {"content_checksum_present": bool(flag & 4), "single_segment": bool(flag & 32)}
    dec = {"gzip": lambda: zlib.decompressobj(31), "xz": lambda: lzma.LZMADecompressor(), "bzip2": lambda: bz2.BZ2Decompressor()}[kind]()
    try:
        out = dec.decompress(mv, max_out + 1) if kind != "gzip" else dec.decompress(bytes(mv), max_out + 1)
    except (OSError, EOFError, lzma.LZMAError, zlib.error, ValueError) as e:
        raise TraceError("%s decode failed: %s" % (kind, type(e).__name__))
    eof = dec.eof
    if len(out) > max_out or not eof or getattr(dec, "unconsumed_tail", b""):
        raise TraceError("%s stream over bound or truncated" % kind)
    return bytes(out), len(data) - len(dec.unused_data), {}


MAGICS = [(b"\x28\xb5\x2f\xfd", "zstd"), (b"\x1f\x8b", "gzip"), (b"\xfd7zXZ\x00", "xz"), (b"BZh", "bzip2"),
          (b"\x04\x22\x4d\x18", "lz4"), (b"\x02\x21\x4c\x18", "lz4"), (b"\x5d\x00\x00", "lzma")]


def walk_initramfs(data, max_out=MAX_DECODED):
    """Returns (segments, entries). Each entry has path, kind, size, mode, sha (None for account files), link, seg. Never writes anything."""
    segs, entries, pos, n = [], [], 0, len(data)
    nz = re.compile(rb"[^\x00]")
    while pos < n:
        m = nz.search(data, pos)
        if not m:
            segs.append({"type": "zero_padding", "offset": pos, "bytes": n - pos})
            break
        if m.start() - pos > 1 << 20:
            raise TraceError("implausible zero padding")
        if m.start() > pos:
            segs.append({"type": "zero_padding", "offset": pos, "bytes": m.start() - pos})
        pos = m.start()
        head = bytes(data[pos:pos + 8])
        seg = {"index": len(segs), "offset": pos}
        if head[:5] == b"07070":
            ents, end = parse_cpio(data, pos)
            seg.update(type="cpio", compressed_bytes=None, plain_bytes=end - pos, plain_sha256=sha(bytes(data[pos:end])), plain=data, base=pos)
            pos = end
        else:
            kind = next((k for mg, k in MAGICS if head.startswith(mg)), None)
            if kind is None:
                segs.append({"type": "unknown", "offset": pos, "head_hex": head[:4].hex(), "gap": "format not recognised; remainder not scanned (%d bytes)" % (n - pos)})
                break
            if kind in ("lz4", "lzma"):
                segs.append({"type": kind, "offset": pos, "gap": "%s decoding is not implemented; remainder not scanned (%d bytes)" % (kind, n - pos)})
                break
            plain, newpos, info = decompress(kind, data, pos, max_out)
            seg.update(type=kind, compressed_bytes=newpos - pos, plain_bytes=len(plain), plain_sha256=sha(plain), plain=plain, base=0, **info)
            pos = newpos
            # a decoded stream is itself a cpio (possibly several back to back, zero padded)
            ents, off, allents = [], 0, []
            while off < len(plain):
                m2 = nz.search(plain, off)
                if not m2:
                    break
                if plain[m2.start():m2.start() + 5] != b"07070":
                    raise TraceError("decoded %s stream is not a cpio archive" % kind)
                e, off = parse_cpio(plain, m2.start())
                allents += e
            ents = allents
        buf, hashed = seg.pop("plain"), 0
        base = seg.pop("base", 0)
        mv = memoryview(buf)
        datas = {}
        for e in ents:                                    # newc hard links: the data sits on the last link only
            if e["nlink"] > 1 and e["size"]:
                datas[(e["dev"], e["ino"])] = e
        counts = collections.Counter()
        for e in ents:
            path = clean_name(e["name"])
            mode = e["mode"]
            ft = stat.S_IFMT(mode)
            rec = {"seg": seg["index"], "path": path, "mode": mode & 0o7777, "size": e["size"], "link": None, "sha": None, "nlink": e["nlink"]}
            if ft == stat.S_IFREG:
                src = e if e["size"] or e["nlink"] <= 1 else datas.get((e["dev"], e["ino"]), e)
                rec["kind"] = "reg"
                rec["size"] = src["size"]
                if is_account(path):
                    rec["account_class"] = True
                else:
                    rec["sha"] = hashlib.sha256(mv[src["off"]:src["off"] + src["size"]]).hexdigest()
                    hashed += src["size"]
                    if path.startswith("kernel/x86/microcode/") and src["size"] <= 64 * 2**20:
                        rec["blob"] = bytes(mv[src["off"]:src["off"] + src["size"]])
                    elif BUILD_TEXT_RE.match(path) and src["size"] <= 1024:
                        rec["text"] = bytes(mv[src["off"]:src["off"] + src["size"]]).decode("utf-8", "replace")
                    elif path.endswith("/modules.dep") and src["size"] <= 512 * 1024:
                        rec["dep_text"] = bytes(mv[src["off"]:src["off"] + src["size"]]).decode("utf-8", "replace")
            elif ft == stat.S_IFDIR:
                rec["kind"] = "dir"
            elif ft == stat.S_IFLNK:
                if e["size"] > 4096:
                    raise TraceError("symlink target too long")
                rec["kind"] = "sym"
                rec["link"] = bytes(mv[e["off"]:e["off"] + e["size"]]).decode("utf-8", "surrogateescape")
            else:
                rec["kind"] = "special"
            counts[rec["kind"]] += 1
            entries.append(rec)
        seg.update(entries=len(ents), kinds=dict(sorted(counts.items())), regular_bytes_hashed=hashed)
        segs.append(seg)
    return segs, entries


# ============================================================================ recipe text (treefile.json) as inert data
PATH_TOKEN = re.compile(r"(?<![\w$.-])(/[A-Za-z0-9_.@+%/\-]+)")


def recipe_effects(scripts):
    """Static text analysis of postprocess scripts. Returns (ops{'/path':[(script, op)]}, files{path:(script, body bytes)}). Nothing is run."""
    ops, files = collections.defaultdict(list), {}

    def add(p, i, op):
        if p and not p.endswith("/dev/null") and (i, op) not in ops[p]:
            ops[p].append((i, op))

    def key(p):
        return "/" + p.lstrip("/")
    for i, text in enumerate(scripts):
        env = dict(re.findall(r"^([A-Za-z_]\w*)=(\S+)\s*$", text, re.M))

        def sub(p):
            p = p.strip("\"'")
            return re.sub(r"^\$\{?(\w+)\}?$", lambda m: env.get(m.group(1), m.group(0)), p)
        lines = text.split("\n")
        k = 0
        while k < len(lines):
            s = lines[k].strip()
            hd = re.search(r"<<-?\s*(['\"]?)([A-Za-z_][A-Za-z0-9_]*)\1", s)
            tgt = re.match(r"cat\s*>>?\s*(\S+)\s*<<", s) or re.search(r"<<-?\s*['\"]?\w+['\"]?\s*>>?\s*(\S+)", s)
            if hd and tgt:
                tag, quoted, body = hd.group(2), bool(hd.group(1)), []
                k += 1
                while k < len(lines) and lines[k].strip("\r") != tag:
                    body.append(lines[k])
                    k += 1
                path = sub(tgt.group(1))
                append = bool(re.match(r"cat\s*>>", s)) or bool(re.search(r"<<-?\s*['\"]?\w+['\"]?\s*>>", s))
                add(key(path), i, "append" if append else "write")
                text_body = "\n".join(body) + "\n"
                if "$" not in path and not append and (quoted or ("$" not in text_body and "`" not in text_body)):
                    files[path.lstrip("/")] = (i, text_body.encode())
                k += 1
                continue
            for m in re.finditer(r"(?<![<>0-9&])>>?\s*(/[^\s>|;&]+)", s):
                add(m.group(1), i, "append" if ">>" in m.group(0) else "write")
            m = re.match(r"rm\s+(?:-\w+\s+)*(.+)", s)
            if m:
                for p in PATH_TOKEN.findall(m.group(1)):
                    add(p, i, "rm")
            if s.startswith("sed -i"):
                toks = [t for t in s.split() if re.fullmatch(r"/[A-Za-z0-9_.@+/\-]+", t) and t != "/dev/null"]
                if toks:
                    add(toks[-1], i, "sed")
            m = re.search(r"\btee\s+((?:/\S+\s*)+)", s)
            if m:
                for p in m.group(1).split():
                    if p.startswith("/"):
                        add(p, i, "tee")
            m = re.match(r"(mkdir|chmod|ln)\s", s)
            if m:
                for p in PATH_TOKEN.findall(s):
                    add(p, i, m.group(1))
            k += 1
        for m in re.finditer(r'echo -e "((?:[^"\\]|\\.)*)"\s*\|\s*tee\s+([^\n>]+)', text, re.S):
            body = m.group(1).replace("\\\n", "")
            if re.search(r"\\(?!n)", body):
                continue
            for p in m.group(2).split():
                if p.startswith("/"):
                    files[p.lstrip("/")] = (i, (body.replace("\\n", "\n") + "\n").encode())
        # echo "text" >> file (new file): content = text + newline; only a byte-equal layer file counts as reproduced
        for m in re.finditer(r'echo( -e)? "((?:[^"\\]|\\.)*)"\s*>>\s*("?[^\s"]+"?)', text, re.S):
            body, path = m.group(2).replace("\\\n", ""), sub(m.group(3))
            if m.group(1):
                if re.search(r"\\(?!n)", body):
                    continue
                body = body.replace("\\n", "\n")
            elif "\\" in body or "$" in body:
                continue
            if path.startswith("/") and "$" not in path:
                add(path, i, "append")
                files.setdefault(path.lstrip("/"), (i, (body + "\n").encode()))
    return dict(ops), files


def treefile_view(raw):
    t = M.jload(raw)
    scripts = [s for s in t.get("postprocess", []) if isinstance(s, str)]
    ops, files = recipe_effects(scripts)
    return {"remove_from_packages": [x for x in t.get("remove-from-packages", []) if isinstance(x, list)],
            "postprocess_count": len(scripts), "scripts": scripts, "ops": ops, "files": files,
            "add_files": [(x[0], x[1]) for x in t.get("add-files", []) if isinstance(x, list) and len(x) == 2], "boot_location": t.get("boot-location"),
            "keys": sorted(t), "check_passwd": t.get("check-passwd"), "etc_group_members": len(t.get("etc-group-members", [])),
            "sha256": sha(raw)}


def recipe_mentions(tv, path):
    base = path.rsplit("/", 1)[-1]
    out = []
    for i, text in enumerate(tv["scripts"]):
        for line in text.split("\n"):
            if "/" + path in line or (len(base) > 4 and base in line):
                out.append({"script": i, "line": line.strip()[:160]})
                break
    return out


# ============================================================================ signed headers (same checks as fedora_inventory)
def load_signed(meta, pins, rpmdb_copy):
    kp = pins["fedora_key"]
    kb = M.read_small(os.path.join(meta, kp["file"]))
    if hashlib.sha256(kb).hexdigest() != kp["sha256"]:
        raise TraceError("key file hash differs from pin")
    key = INV.parse_key(kb)
    if key["fingerprint"] != kp["fingerprint"]:
        raise TraceError("key fingerprint differs from pin")
    rows, _n, _s, facts = INV.read_rpmdb(rpmdb_copy)
    pkgs, pf, scripts = [], [], {}
    for hnum, blob in rows:
        h = INV.Header(blob)
        d256, d1 = INV.header_digests_ok(h)
        sg = INV.verify_header_sig(h, key)
        if not (d256 and d1 and sg["ok"]):
            raise TraceError("header %d failed digest or signature verification" % hnum)
        p = INV.pkg_record(hnum, h)
        pkgs.append(p)
        pf.append((p["name"], INV.file_table(h)))
        scripts[p["name"]] = {tn: v for tn, tg in SCRIPT_TAGS.items() for v in [h.val(tg)] if isinstance(v, str)}
    return pkgs, pf, scripts, facts


def split_scripts(scripts, name, path):
    base = path.rsplit("/", 1)[-1]
    hits, first = {}, None
    for tn, text in scripts.get(name, {}).items():
        ls = [ln for ln in text.split("\n") if base in ln or path in ln]
        if ls:
            hits[tn] = len(ls)
            first = first or ls[0].strip()[:140]
    return hits, first


# ============================================================================ context: everything derived from the two layers + signed headers
def build_context(blobs, meta, pins, work):
    files, lstats, rpmdb, _hits = INV.scan_layers(blobs, pins, work)
    copy = rpmdb.pop("copy")
    pkgs, pf, scripts, facts = load_signed(meta, pins, copy)
    res, owner, signed_digests, bad, _per, ok_paths = INV.check_files(pf, files)
    resolve = INV.make_resolver(files)
    layer_digests = collections.defaultdict(list)
    for p, r in files.items():
        if r[0] in ("reg", "hard") and r[3]:
            layer_digests[r[3]].append(p)
    # signed tables by resolved path (regular files with digest, symlinks, dirs)
    by_path, links, dirs = collections.defaultdict(list), {}, set()
    absent = []
    for name, fl in pf:
        for path, mode, flags, dig, link, size, algo, state in fl:
            p = resolve(path)
            if stat.S_ISREG(mode):
                by_path[p].append({"pkg": name, "dig": dig.lower() if algo == 8 and dig else None, "flags": flags, "size": size, "mode": mode & 0o7777})
                if not flags & INV.F_GHOST and state == 0 and p not in files:
                    relocated = bool(algo == 8 and dig and dig.lower() in layer_digests)
                    absent.append({"path": p, "pkg": name, "dig": dig.lower() if dig else None, "algo": algo, "flags": flags, "size": size,
                                   "mode": mode & 0o7777, "relocated": relocated})
            elif stat.S_ISLNK(mode):
                links[p] = link
            elif stat.S_ISDIR(mode):
                dirs.add(p)

    def want(name, size):
        if INITRAMFS_RE.match(name):
            return MAX_INITRAMFS
        if name == TREEFILE:
            return 1 << 20
        if name.startswith("etc/selinux/targeted/active/modules/200/") and name.endswith("/hll") and size <= 256 * 1024:
            return 256 * 1024
        if name.startswith("usr/lib/firmware/intel-ucode/") or name.startswith("usr/lib/firmware/amd-ucode/"):
            return 8 << 20
        if (name.startswith("usr/lib/dracut/") or name == "usr/bin/dracut") and name in ok_paths and size <= 512 * 1024:
            return 512 * 1024
        if name.startswith("usr/share/selinux/packages/"):
            return 4 << 20
        if any(b["path"] == name for b in bad) and not is_account(name) and size <= 8 << 20:
            return 8 << 20
        return 0
    cap = capture(blobs, pins, want)
    dracut_text = {n: b for n, b in cap.items() if n.startswith("usr/lib/dracut/") or n == "usr/bin/dracut"}
    return {"dracut_text": dracut_text, "files": files, "lstats": lstats, "rpmdb": rpmdb, "sqlite": facts, "pkgs": pkgs, "pf": pf, "scripts": scripts, "res": res,
            "owner": owner, "signed_digests": signed_digests, "bad": bad, "ok_paths": ok_paths, "resolve": resolve, "layer_digests": layer_digests,
            "by_path": by_path, "links": links, "dirs": dirs, "absent": absent, "capture": cap}


# ============================================================================ initramfs vs signed payload digests
def classify_initramfs(entries, ctx):
    files, by_path, signed_digests, layer_digests = ctx["files"], ctx["by_path"], ctx["signed_digests"], ctx["layer_digests"]
    layer_map = {}
    for e in entries:      # the initramfs' own symlinks (bin -> usr/bin ...) decide where a path really lives
        layer_map[e["path"]] = (e["kind"], e["size"], e["mode"], e["sha"], e["link"])
    res_in = INV.make_resolver(layer_map)
    cls, bytes_by, prefix_by, listing = collections.Counter(), collections.Counter(), collections.defaultdict(collections.Counter), collections.defaultdict(list)
    seen_paths = collections.Counter()
    contrib = collections.defaultdict(lambda: [0, 0])
    for e in entries:
        seen_paths[e["path"]] += 1
        if e["kind"] == "dir":
            cls["dir"] += 1
            continue
        if e["kind"] == "special":
            cls["special_device_or_fifo"] += 1
            continue
        rp = res_in(e["path"]) if e["path"] else ""
        if e["kind"] == "sym":
            lk = ctx["links"].get(rp)
            lrec = files.get(rp)
            if lk is not None and lk == e["link"]:
                c = "sym_equal_signed"
            elif lrec and lrec[0] == "sym" and lrec[4] == e["link"]:
                c = "sym_equal_layer_unsigned"
            else:
                c = "sym_not_in_signed_headers"
            cls[c] += 1
            if c == "sym_not_in_signed_headers" and len(listing[c]) < LIST_CAP:
                listing[c].append([e["path"], e["link"]])
            continue
        sz, d = e["size"], e["sha"]
        if e.get("account_class"):
            c = "account_class_not_read"
        elif sz == 0:
            c = "empty_file_at_empty_signed_path" if any(s["size"] == 0 and s["dig"] == d for s in by_path.get(rp, [])) else "empty_file_unlisted"
        else:
            signed_here = by_path.get(rp, [])
            if any(s["dig"] == d for s in signed_here):
                c = "signed_exact_path"
            elif d in signed_digests:
                c = "signed_digest_other_path"
            elif signed_here and any(s["dig"] for s in signed_here):
                c = "signed_path_digest_differs"
            elif d in ctx["layer_digests"]:
                c = "equals_unsigned_image_file"
            else:
                c = "no_signed_counterpart"
        if c in ("signed_exact_path", "signed_digest_other_path") and d:
            pk = next((x["pkg"] for x in by_path.get(rp, []) if x["dig"] == d), None) or ctx["owner"].get(signed_digests[d][0])
            contrib[pk][0] += 1
            contrib[pk][1] += sz
        cls[c] += 1
        bytes_by[c] += sz
        top = "/".join(rp.split("/")[:3]) if rp else ""
        prefix_by[c][top] += sz
        if c not in ("signed_exact_path",) and len(listing[c]) < LIST_CAP:
            row = {"path": e["path"], "size": sz, "sha256": d}
            if c in ("no_signed_counterpart", "signed_path_digest_differs", "empty_file_unlisted"):
                base = e["path"].rsplit("/", 1)[-1]
                tok = "depmod" if base.startswith("modules.") else "ldconfig" if base == "ld.so.cache" else base
                toks = [tok] + (["ossl"] if base == "openssl.cnf" else [])
                row["signed_dracut_files_mentioning"] = {"tokens": toks, "files": [n for n, b in sorted(ctx["dracut_text"].items())
                                                                                  if any(t.encode() in b or t in n for t in toks)][:4]}
            if c == "signed_path_digest_differs":
                lrec = files.get(rp)
                row["layer_same_path_sha256"] = lrec[3] if lrec and lrec[0] in ("reg", "hard") else None
                row["equals_layer_same_path"] = bool(lrec and lrec[3] == d)
                row["signed_packages"] = sorted({s["pkg"] for s in signed_here})
            if c == "signed_digest_other_path":
                row["signed_paths"] = signed_digests[d][:3]
            if c == "equals_unsigned_image_file":
                row["layer_paths"] = layer_digests[d][:3]
            listing[c].append(row)
    dup = sorted(p for p, n in seen_paths.items() if n > 1)
    dep = {}
    for e in entries:
        if e.get("dep_text") is not None:
            kdir = e["path"].rsplit("/", 1)[0] + "/"
            mods = set()
            for ln in e["dep_text"].split("\n"):
                if ":" in ln:
                    head, _, tail = ln.partition(":")
                    mods.add(head.strip())
                    mods.update(x for x in tail.split() if x)
            mods = {m for m in mods if m}
            have = {x["path"]: x for x in entries if x["path"].startswith(kdir)}
            by = {m: (kdir + m) for m in mods}
            dep = {"modules_dep": e["path"], "listed_modules": len(mods), "present_in_initramfs": sum(1 for m in mods if by[m] in have),
                   "present_and_signed_exact": sum(1 for m in mods if by[m] in have and have[by[m]]["sha"] in signed_digests),
                   "kernel_modules_in_initramfs": sum(1 for q in have if q.endswith((".ko", ".ko.xz", ".ko.zst", ".ko.gz")))}
    return {"modules_dep_consistency": dep, "contributing_packages": {k: {"files": v[0], "bytes": v[1]} for k, v in sorted(contrib.items(), key=lambda kv: (-kv[1][1], kv[0]))},
            "classes": dict(sorted(cls.items())), "bytes_by_class": dict(sorted(bytes_by.items())),
            "top_prefix_bytes": {c: dict(sorted(v.items(), key=lambda kv: (-kv[1], kv[0]))[:12]) for c, v in sorted(prefix_by.items()) if c != "signed_exact_path"},
            "listing": {c: v for c, v in sorted(listing.items())}, "duplicate_paths": dup[:50], "duplicate_path_count": len(dup)}


def ucode_blocks(b):
    """Intel microcode container -> [(offset, length, sha256)] or None if the bytes are not a clean chain of update blocks."""
    out, off = [], 0
    while off < len(b):
        if off + 48 > len(b) or struct.unpack_from("<I", b, off)[0] != 1:
            return None
        data_size, total = struct.unpack_from("<II", b, off + 28)
        ln = total if data_size else 2048
        if ln < 48 or ln % 16 or off + ln > len(b):
            return None
        out.append((off, ln, sha(b[off:off + ln])))
        off += ln
    return out


def microcode_check(entries, ctx):
    cap = ctx["capture"]
    out = {}
    for e in [e for e in entries if e["kind"] == "reg" and e["path"].startswith("kernel/x86/microcode/")]:
        base = e["path"].rsplit("/", 1)[-1]
        vendor = "intel-ucode" if base == "GenuineIntel.bin" else "amd-ucode" if base == "AuthenticAMD.bin" else None
        row = {"path": e["path"], "size": e["size"], "sha256": e["sha"], "vendor_dir": vendor, "inputs": 0, "inputs_bytes": 0, "inputs_signed_digest_verified": None,
               "match": None, "block_multiset_equal": None, "blocks_in_bin": None}
        if vendor:
            names = sorted(n for n in cap if n.startswith("usr/lib/firmware/%s/" % vendor))
            row["inputs"], row["inputs_bytes"] = len(names), sum(len(cap[n]) for n in names)
            row["inputs_signed_digest_verified"] = bool(names) and all(n in ctx["ok_paths"] for n in names)
            orders = (("concat_name_bytewise_sorted", names), ("concat_name_bytewise_reverse", names[::-1]),
                      ("concat_name_hyphens_ignored_sorted", sorted(names, key=lambda n: (n.replace("-", ""), n))))
            for label, order in orders:
                if names and sha(b"".join(cap[n] for n in order)) == e["sha"]:
                    row["match"] = label
                    break
            bb = ucode_blocks(e["blob"]) if e.get("blob") else None
            if bb is not None and names:
                ib = collections.Counter(h for n in names for _o, _l, h in (ucode_blocks(cap[n]) or []))
                row["blocks_in_bin"] = len(bb)
                row["block_multiset_equal"] = collections.Counter(h for _o, _l, h in bb) == ib and sum(ib.values()) == len(bb)
        out[base] = row
    return out


# ============================================================================ the 12 changed, 16 absent, 107 unattested
def deletion_probe(content, target):
    """Does deleting ONE contiguous run of lines from the layer file give the signed digest? (layer = signed + lines added later). Bounded."""
    lines = content.split(b"\n")
    n = len(lines)
    if n > 200 or len(content) > 24 * 1024:
        return {"tested": False, "reason": "over probe bound (%d lines, %d bytes)" % (n, len(content)), "restores_signed_digest": False}
    for i in range(n):
        for j in range(i + 1, n + 1):
            if j - i < n and sha(b"\n".join(lines[:i] + lines[j:])) == target:
                return {"tested": True, "lines": n, "restores_signed_digest": True, "first_line": i, "count": j - i,
                        "deleted_lines": [x.decode("utf-8", "replace")[:120] for x in lines[i:j]][:6]}
    return {"tested": True, "lines": n, "restores_signed_digest": False}


def analyze_changed(ctx, tv):
    files, cap, out = ctx["files"], ctx["capture"], []
    for b in ctx["bad"]:
        p, pkg = b["path"], b["package"]
        sig = next((s for s in ctx["by_path"][p] if s["pkg"] == pkg), None)
        rec = files[p]
        acct = is_account(p)
        row = {"path": p, "package": pkg, "config_flag": b["config"], "account_class": acct, "signed_size": b["expected_size"], "layer_size": b["layer_size"],
               "signed_sha256": sig["dig"] if sig else None, "layer_sha256": None if acct else rec[3], "trust": "none (changed data, not Fedora's bytes)"}
        ev = []
        if not acct:
            same = [q for q in ctx["layer_digests"].get(rec[3], []) if q != p][:6]
            if same:
                row["same_bytes_as_layer_paths"] = same
        ops = tv["ops"].get("/" + p, [])
        if ops:
            ev.append({"kind": "recipe_postprocess_op", "ops": ["script %d: %s" % o for o in ops]})
        if p in tv["files"]:
            body = tv["files"][p][1]
            row["recipe_text_equals_layer"] = (not acct) and sha(body) == rec[3]
            ev.append({"kind": "recipe_writes_this_path", "script": tv["files"][p][0], "equals_layer_bytes": row["recipe_text_equals_layer"]})
        sh, first = split_scripts(ctx["scripts"], pkg, p)
        if sh:
            ev.append({"kind": "signed_scriptlet_mentions_file", "scriptlets": sh, "first_line": first})
        content = cap.get(p)
        if content is not None and sig and sig["dig"]:
            pr = deletion_probe(content, sig["dig"])
            row["line_deletion_probe"] = pr
            if pr.get("restores_signed_digest"):
                ev.append({"kind": "layer_equals_signed_plus_added_lines", "lines": pr["deleted_lines"]})
            n_ro = sum(1 for ln in content.split(b"\n") if b"rpm-ostree" in ln)
            if n_ro:
                ev.append({"kind": "layer_text_cites_rpm_ostree", "lines": n_ro})
        if p.startswith("etc/selinux/targeted/policy/") or p.startswith("etc/selinux/targeted/contexts/files/"):
            alt = [q for q in ctx["layer_digests"].get(rec[3], []) if q.startswith("etc/selinux/targeted/active/")]
            if alt:
                ev.append({"kind": "equals_active_policy_store_file", "paths": alt[:3]})
        row["evidence"] = ev
        kinds = {e["kind"] for e in ev}
        row["class"] = ("recipe_reproduced" if row.get("recipe_text_equals_layer") else
                        "layer_equals_signed_plus_added_lines" if "layer_equals_signed_plus_added_lines" in kinds else
                        "recipe_edit_candidate" if "recipe_postprocess_op" in kinds else
                        "store_rebuild_candidate" if "equals_active_policy_store_file" in kinds else
                        "package_scriptlet_candidate" if "signed_scriptlet_mentions_file" in kinds else
                        "account_database_not_inspected" if acct else "unexplained")
        out.append(row)
    return out


def analyze_absent(ctx, tv):
    files, rows = ctx["files"], []
    relocated = collections.Counter()
    for a in ctx["absent"]:
        if a["relocated"]:
            relocated["/".join(a["path"].split("/")[:3])] += 1
            continue
        p = a["path"]
        alt = None
        if p.startswith("var/lib/selinux/targeted/active/"):
            alt = "etc/selinux/targeted/active/" + p[len("var/lib/selinux/targeted/active/"):]
        arec = files.get(alt) if alt else None
        ev = []
        for rp in tv["remove_from_packages"]:
            if len(rp) > 1 and any(re.fullmatch(x.lstrip("/"), p) or re.fullmatch(x, "/" + p) for x in rp[1:]):
                ev.append({"kind": "treefile_remove_from_packages_regex_match", "package_named_by_recipe": rp[0],
                           "signed_owner": a["pkg"], "package_name_matches_owner": rp[0] == a["pkg"]})
        ops = tv["ops"].get("/" + p, [])
        if ops:
            ev.append({"kind": "recipe_postprocess_op", "ops": ["script %d: %s" % o for o in ops]})
        if p.startswith("boot/"):
            nb = sum(1 for q in files if q == "boot" or q.startswith("boot/"))
            ev.append({"kind": "boot_tree_not_in_image", "layer_entries_under_boot": nb, "treefile_boot_location": tv.get("boot_location")})
        if arec:
            ev.append({"kind": "same_name_in_relocated_policy_store", "path": alt, "size": arec[1], "equals_signed_digest": arec[3] == a["dig"]})
        row = {"path": p, "package": a["pkg"], "signed_size": a["size"], "signed_sha256": a["dig"], "flags": a["flags"], "mode": oct(a["mode"]),
               "config": bool(a["flags"] & INV.F_CONFIG), "evidence": ev, "trust": "none (absent: nothing to verify)"}
        k = {e["kind"] for e in ev}
        row["class"] = ("recipe_removal_explained" if k & {"treefile_remove_from_packages_regex_match", "recipe_postprocess_op"} else
                        "boot_tree_not_in_image" if "boot_tree_not_in_image" in k else
                        "policy_store_member_changed" if "same_name_in_relocated_policy_store" in k else "unexplained")
        rows.append(row)
    rows.sort(key=lambda r: r["path"])
    return rows, dict(sorted(relocated.items()))


def decode_container(b):
    for mg, kind in MAGICS:
        if b.startswith(mg):
            try:
                if kind == "gzip":
                    return kind, zlib.decompress(b, 31, 1 << 26)
                if kind == "bzip2":
                    return kind, bz2.decompress(b)
                if kind == "xz":
                    return kind, lzma.decompress(b)
                if kind == "zstd":
                    return kind, Z.decode_all(b, 1 << 26)
            except Exception as e:  # noqa: BLE001  (any decoder failure is a finding, never a crash)
                return kind, None
    return "raw", b


def analyze_selinux(ctx):
    files, cap = ctx["files"], ctx["capture"]
    act = "etc/selinux/targeted/active/"
    allm = sorted({p.split("/")[6] + "/" + p.split("/")[5] for p in files if p.startswith(act + "modules/") and p.count("/") == 7 and p.endswith("/hll")})
    mods = [m for m in allm if files[act + "modules/%s/%s/hll" % (m.split("/")[1], m.split("/")[0])][3] not in ctx["signed_digests"]]
    rows = []
    for ent in mods:
        name, prio = ent.split("/")
        hll = files[act + "modules/%s/%s/hll" % (prio, name)]
        row = {"module": name, "priority": prio, "hll_sha256": hll[3], "hll_size": hll[1], "source": None}
        for cand in ("usr/share/selinux/packages/%s.pp.bz2" % name, "usr/share/selinux/packages/targeted/%s.pp" % name, "usr/share/selinux/packages/%s.pp" % name):
            if cand in cap:
                kind, plain = decode_container(cap[cand])
                hb = cap.get(act + "modules/%s/%s/hll" % (prio, name))
                hll_plain = None
                if hb is not None and hb.startswith(b"BZh"):
                    try:
                        hll_plain = bz2.decompress(hb)
                    except (OSError, ValueError):
                        hll_plain = None
                row["source"] = {"path": cand, "signed_digest_verified": cand in ctx["ok_paths"], "container": kind, "decoded": plain is not None,
                                 "decoded_sha256": sha(plain) if plain is not None else None, "equals_hll": plain is not None and sha(plain) == hll[3],
                                 "hll_is_bzip2": hb is not None and hb.startswith(b"BZh"),
                                 "hll_bzip2_decodes_to_signed_module": plain is not None and hll_plain is not None and hll_plain == plain,
                                 "hll_equals_bzip2_level_5_recompression": plain is not None and any(sha(bz2.compress(plain, lv)) == hll[3] for lv in (5,))}
                break
        rows.append(row)
    store = {}
    for a, b in (("etc/selinux/targeted/policy/policy.35", act + "policy.kern"), ("etc/selinux/targeted/policy/policy.35", act + "policy.linked"),
                 ("etc/selinux/targeted/contexts/files/file_contexts", act + "file_contexts"),
                 ("etc/selinux/targeted/contexts/files/file_contexts.homedirs", act + "file_contexts.homedirs")):
        ra, rb = files.get(a), files.get(b)
        store["%s == %s" % (a.rsplit("/", 1)[-1], b.rsplit("/", 1)[-1])] = bool(ra and rb and ra[3] == rb[3])
    return {"modules_in_store": len(allm), "modules_equal_signed_digest": len(allm) - len(mods), "modules_not_signed": rows, "store_file_equalities": store}


UNATTESTED_RULES = [
    ("rpm_database", lambda p: p.startswith("usr/lib/sysimage/rpm-ostree-base-db/") or p == "usr/share/rpm/rpmdb.sqlite"),
    ("initramfs_image", lambda p: bool(INITRAMFS_RE.match(p))),
    ("depmod_output", lambda p: p.startswith("usr/lib/modules/") and p.rsplit("/", 1)[-1].startswith("modules.")),
    ("selinux_policy_store", lambda p: p.startswith("etc/selinux/targeted/active/")),
    ("account_class_not_read", is_account),
    ("bootc_base_imagectl_files", lambda p: "bootc-base-imagectl" in p),
    ("ostree_bootupd_rpmostree_metadata", lambda p: p.startswith(("usr/lib/ostree/", "usr/lib/bootupd/", "usr/share/rpm-ostree/", "usr/lib/rpm-ostree/", "usr/lib/rpm/"))),
    ("rpm_ostree_generated_tmpfiles", lambda p: p.startswith("usr/lib/tmpfiles.d/rpm-ostree-")),
    ("alternatives_state", lambda p: p.startswith("etc/alternatives-admindir/")),
    ("authselect_state", lambda p: p.startswith(("etc/authselect/", "usr/share/authselect/"))),
    ("build_info", lambda p: p.startswith("usr/share/buildinfo/")),
]


def analyze_unattested(ctx, tv):
    files, rows, cnt, nbytes = ctx["files"], [], collections.Counter(), collections.Counter()
    for p, (k, size, mode, dig, link) in sorted(files.items()):
        if k not in ("reg", "hard") or p in ctx["owner"] or dig in ctx["signed_digests"]:
            continue
        recipe = tv["files"].get(p)
        add_src = next((q for src, dst in tv["add_files"] if dst.lstrip("/") == p for q in files
                        if q.startswith("usr/share/doc/bootc-base-imagectl/") and q.endswith("/" + src) and files[q][3] == dig), None)
        if recipe is not None and not is_account(p) and sha(recipe[1]) == dig:
            c, ev = "recipe_text_reproduced", {"script": recipe[0]}
        elif add_src:
            c, ev = "recipe_add_file_equals_shipped_source", {"source": add_src}
        else:
            c = next((n for n, f in UNATTESTED_RULES if f(p)), "other")
            ev = {}
            if tv["ops"].get("/" + p):
                ev["recipe_ops"] = ["script %d: %s" % o for o in tv["ops"]["/" + p]]
        cnt[c] += 1
        nbytes[c] += size
        rows.append({"path": p, "size": size, "sha256": None if is_account(p) else dig, "class": c, **ev})
    return {"total": len(rows), "by_class": dict(sorted(cnt.items())), "bytes_by_class": dict(sorted(nbytes.items())), "files": rows}


# ============================================================================ report
def build_report(blobs, meta, pins, date, workdir=None, entries_out=None):
    d = pins["dev_minimal"]
    own = workdir is None
    wd = tempfile.mkdtemp(prefix="fedtrace-") if own else workdir
    try:
        ctx = build_context(blobs, meta, pins, wd)
    finally:
        if own:
            shutil.rmtree(wd, ignore_errors=True)
    files, cap = ctx["files"], ctx["capture"]
    inits = sorted(p for p in files if INITRAMFS_RE.match(p))
    if len(inits) != 1 or inits[0] not in cap:
        raise TraceError("expected exactly one captured initramfs member")
    ipath = inits[0]
    img = cap[ipath]
    if sha(img) != files[ipath][3]:
        raise TraceError("captured initramfs differs from the layer scan hash")
    segs, entries = walk_initramfs(img)
    tv = treefile_view(cap[TREEFILE]) if TREEFILE in cap else {"remove_from_packages": [], "scripts": [], "ops": {}, "files": {}, "postprocess_count": 0, "add_files": [], "boot_location": None, "keys": [], "check_passwd": None, "etc_group_members": 0, "sha256": None}
    cls = classify_initramfs(entries, ctx)
    table = "\n".join(sorted("%s\t%s\t%d\t%s" % (e["kind"], e["path"], e["size"], e["sha"] or e["link"] or "") for e in entries))
    if entries_out:
        with open(entries_out, "w", newline="\n") as f:
            f.write("seg\tkind\tmode\tsize\tsha256_or_link\tpath\n")
            for e in entries:
                f.write("%d\t%s\t%o\t%d\t%s\t%s\n" % (e["seg"], e["kind"], e["mode"], e["size"], e["sha"] or e["link"] or ("account-class-not-read" if e.get("account_class") else ""), e["path"]))
    mc = microcode_check(entries, ctx)
    build_text = {e["path"]: e["text"][:600] for e in entries if "text" in e}
    for e in entries:
        e.pop("blob", None)
        e.pop("text", None)
        e.pop("dep_text", None)
    changed = analyze_changed(ctx, tv)
    absent, relocated = analyze_absent(ctx, tv)
    unat = analyze_unattested(ctx, tv)
    r = ctx["res"]
    rep = {
        "schema_version": 1, "work": "fedora_trace: initramfs payload comparison and cause evidence for the unattested files of candidate A (inert, offline)",
        "checked_on": date,
        "candidate": {"repo": d["repo"], "manifest": d["manifest"]["digest"], "candidate_json_sha256": "sha256:" + sha(M.read_small(M.PINS_PATH))},
        "inventory_report_sha256": "sha256:" + sha(M.read_small(INVENTORY_JSON, 16 * 2**20)),
        "layers": ctx["lstats"],
        "signed_headers": {"packages": len(ctx["pkgs"]), "all_rsa_and_header_digests_verified": True,
                           "signed_regular_digests": len(ctx["signed_digests"]), "reg_digest_ok": r["reg_digest_ok"], "reg_digest_bad": r["reg_digest_bad_config"] + r["reg_digest_bad_other"],
                           "reg_missing": r["reg_missing"], "reg_missing_content_present_elsewhere": r["reg_missing_content_present_elsewhere"]},
        "initramfs": {"member": ipath, "member_bytes": len(img), "member_sha256": sha(img), "layer_hash_equal": True,
                      "segments": segs, "entry_table_sha256": sha(table.encode()), "entries": len(entries),
                      "regular_files": sum(1 for e in entries if e["kind"] == "reg"), "regular_bytes": sum(e["size"] for e in entries if e["kind"] == "reg"),
                      "comparison": cls, "microcode": mc, "build_text": build_text},
        "changed_files": {"count": len(changed), "by_class": dict(sorted(collections.Counter(x["class"] for x in changed).items())), "files": changed},
        "absent_files": {"count": len(absent), "by_class": dict(sorted(collections.Counter(x["class"] for x in absent).items())), "files": absent,
                         "relocated_signed_content_present_elsewhere": sum(relocated.values()), "relocated_by_prefix": relocated},
        "unattested_files": unat,
        "selinux_store": analyze_selinux(ctx),
        "recipe": {"treefile_sha256": tv["sha256"], "postprocess_scripts": tv["postprocess_count"], "keys": tv["keys"], "remove_from_packages": tv["remove_from_packages"],
                   "check_passwd": tv["check_passwd"], "etc_group_members": tv["etc_group_members"], "reproducible_files": sorted(tv["files"])},
        "capabilities_left_open": CAPABILITIES_OPEN,
        "trust_gap": TRUST_GAP,
    }
    return rep


CAPABILITIES_OPEN = [
    "Offline package payloads: no .rpm file is available, so a changed (12) or regenerated file cannot be compared with Fedora's actual bytes. An offline build needs the exact signed .rpm set (PAYLOADDIGEST is in every header) staged by hash.",
    "initramfs regeneration: dracut (dracut-install, bash, the module scripts) must run inside the isolated builder against the signed payloads to reproduce the unmatched generated files (ld.so.cache, modules.* from depmod, the dracut build record, fips/systemd configs, the rewritten openssl.cnf); the dracut configuration, module list and ordering are visible only through recipe text and the initramfs' own build record, not signed.",
    "SELinux policy store rebuild: semodule/libsemanage run (priority-200 modules container, passt, pasta, pesto, passt-repair) is needed to regenerate policy.kern, file_contexts and the 1280 relocated store files; not executed here.",
    "depmod output (modules.dep/alias/symbols and .bin forms) and ldconfig/iconvconfig caches are generated; reproduction needs kmod and glibc tools run in the builder.",
    "rpm-ostree compose behaviour (passwd/group generation from check-passwd, rpmdb rewrite, relocation of the policy store, /var removal) is not signed and not reproduced.",
    "Hard-link, xattr, SELinux label, owner/mode and ELF-equivalence comparisons (stripped or relinked binaries inside the initramfs) are not performed.",
    "lz4 and legacy-lzma initramfs segments, zstd dictionaries and zstd frames above a 1 GiB window are not decodable by this scanner (reported as gaps, never skipped silently).",
]


def dumps(o):
    return json.dumps(o, indent=1, sort_keys=True) + "\n"


# ============================================================================ offline verifier of the report
def verify(rep, text, pins, rescan=None):
    r = M.Report()
    d = pins["dev_minimal"]
    need = {"schema_version", "work", "checked_on", "candidate", "inventory_report_sha256", "layers", "signed_headers", "initramfs", "changed_files", "absent_files",
            "unattested_files", "selinux_store", "recipe", "capabilities_left_open", "trust_gap"}
    if not r.check("report.keys", isinstance(rep, dict) and set(rep) == need, sorted(set(rep) ^ need) if isinstance(rep, dict) else "?"):
        return r
    r.check("report.sanitized", not HOST_RE.search(text), "no host paths, user names or credentials")
    r.check("pins.candidate_json_sha256", rep["candidate"]["candidate_json_sha256"] == "sha256:" + sha(M.read_small(M.PINS_PATH)))
    r.check("pins.manifest", rep["candidate"]["manifest"] == d["manifest"]["digest"])
    r.check("layers.pinned", [(l["digest"], l["compressed_bytes"], l["diff_id"], l["uncompressed_sha256"]) for l in rep["layers"]] ==
            [(x["digest"], x["size"], y, y) for x, y in zip(d["layers"], d["diff_ids"])])
    try:
        inv = M.jload(M.read_small(INVENTORY_JSON, 16 * 2**20))
        r.check("inventory.report_pinned", rep["inventory_report_sha256"] == "sha256:" + sha(M.read_small(INVENTORY_JSON, 16 * 2**20)), "built against this inventory.json")
        f = inv["files"]
        sh = rep["signed_headers"]
        r.check("inventory.numbers_reproduced", sh["reg_digest_ok"] == f["reg_digest_ok"] and sh["reg_digest_bad"] == f["bad_digest_total"] == rep["changed_files"]["count"] and
                sh["reg_missing"] == f["reg_missing"] and sh["reg_missing_content_present_elsewhere"] == f["reg_missing_content_present_elsewhere"],
                "digest ok / bad / missing / relocated equal fedora_inventory")
        r.check("inventory.unattested_reproduced", rep["unattested_files"]["total"] == inv["unowned"]["unattested"], "%d unattested" % rep["unattested_files"]["total"])
        r.check("inventory.absent_reproduced", rep["absent_files"]["count"] == f["reg_missing"] - f["reg_missing_content_present_elsewhere"],
                "%d absent with no copy elsewhere" % rep["absent_files"]["count"])
    except (OSError, ValueError, KeyError) as e:
        r.add("inventory.cross_check", "FAIL", "cannot cross-check inventory.json: %s" % type(e).__name__)
    i = rep["initramfs"]
    cl = i["comparison"]["classes"]
    r.check("initramfs.every_entry_classified", sum(cl.values()) == i["entries"], "%d entries in %d classes" % (i["entries"], len(cl)))
    r.check("initramfs.regular_sum", sum(v for k, v in cl.items() if k not in ("dir", "special_device_or_fifo") and not k.startswith("sym_")) == i["regular_files"])
    r.check("initramfs.segments_decoded", all("gap" not in s for s in i["segments"]), "%d segments, no undecodable remainder" % len(i["segments"]))
    r.check("initramfs.zstd_checksum", all(s.get("content_checksum_present", True) for s in i["segments"] if s.get("type") == "zstd"), "zstd frame checksum present and verified")
    r.check("initramfs.member_hash_equals_layer", i["layer_hash_equal"] and re.fullmatch(r"[0-9a-f]{64}", i["member_sha256"]) is not None)
    r.check("changed.untrusted", all(x["trust"].startswith("none") for x in rep["changed_files"]["files"]) and all(x["trust"].startswith("none") for x in rep["absent_files"]["files"]))
    r.check("changed.account_not_hashed", all(x["layer_sha256"] is None for x in rep["changed_files"]["files"] if x["account_class"]) and
            all(x["sha256"] is None for x in rep["unattested_files"]["files"] if x["class"] == "account_class_not_read"), "account databases never hashed or parsed")
    r.check("unattested.sums", sum(rep["unattested_files"]["by_class"].values()) == rep["unattested_files"]["total"] == len(rep["unattested_files"]["files"]))
    r.check("trust_gap.complete", rep["trust_gap"] == TRUST_GAP)
    # findings that stay open
    unm = cl.get("no_signed_counterpart", 0) + cl.get("signed_path_digest_differs", 0) + cl.get("equals_unsigned_image_file", 0)
    r.add("initramfs.unmatched_files", "UNVERIFIED" if unm else "INFO",
          "%d regular files match a signed payload digest; %d do not (no signed counterpart %d, signed path but different bytes %d, equals an unsigned image file %d)" %
          (cl.get("signed_exact_path", 0) + cl.get("signed_digest_other_path", 0), unm, cl.get("no_signed_counterpart", 0), cl.get("signed_path_digest_differs", 0), cl.get("equals_unsigned_image_file", 0)))
    for k, v in rep["changed_files"]["by_class"].items():
        r.add("changed.%s" % k, "UNVERIFIED", "%d changed signed files: %s" % (v, k))
    for k, v in rep["absent_files"]["by_class"].items():
        r.add("absent.%s" % k, "UNVERIFIED" if k == "unexplained" else "INFO", "%d absent signed files: %s" % (v, k))
    for c in rep["capabilities_left_open"]:
        r.add("capability_open", "UNVERIFIED", c[:140])
    for g in rep["trust_gap"]:
        r.add("trust_gap", "UNVERIFIED", g[:140])
    if rescan is not None:
        r.check("rescan.equal", json.loads(dumps(rescan)) == rep, "fresh offline scan equals the committed report")
    return r


def main(argv):
    a = lambda k: argv[argv.index(k) + 1] if k in argv else None
    pins = M.jload(M.read_small(M.PINS_PATH))
    meta = a("--meta") or pins["meta_dir_default"]
    if "--scan" in argv:
        rep = build_report(a("--blobs"), meta, pins, a("--date"), a("--workdir"), a("--entries"))
        with open(a("--out"), "w", newline="\n") as f:
            f.write(dumps(rep))
        return 0
    rp = a("--report") or os.path.join(HERE, "trace.json")
    text = M.read_small(rp, 16 * 2**20).decode("utf-8")
    obj = M.jload(text.encode("utf-8"))
    rescan = build_report(a("--blobs"), meta, pins, obj["checked_on"]) if "--rescan" in argv else None
    rr = verify(obj, text, pins, rescan)
    for row in rr.rows:
        print("%-10s %-34s %s" % (row["status"], row["id"], row["detail"][:140]))
    return 1 if rr.failed else (2 if rr.open_items else 0)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
