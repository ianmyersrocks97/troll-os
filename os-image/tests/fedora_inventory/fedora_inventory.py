"""Inert rpmdb inventory + RPM header-signature + file-digest check for Fedora 44 minimal candidate A (stdlib only).

Scan (writes the report):  python -I -B fedora_inventory.py --scan --blobs DIR --meta DIR --out FILE --date YYYY-MM-DD [--workdir DIR]
Verify the report offline: python -I -B fedora_inventory.py [--report inventory.json] [--rescan --blobs DIR --meta DIR]

What it does (nothing from the layers is executed, mounted or bulk-extracted):
  * rehash the two pinned compressed layers (length + sha256) and the unpacked tar streams (diff_id), bounded;
  * stream the tar once: regular-file bytes are only hashed (sha256) and, for usr/share/licenses/*, searched for AGPL
    text; the ONE member usr/lib/sysimage/rpm-ostree-base-db/rpmdb.sqlite is copied (<= 64 MiB) to an exclusive
    O_EXCL temp file in a fresh work dir that this program deletes at the end;
  * open that copy SQLite immutable + read-only + query_only + trusted_schema=OFF + an authorizer that only permits
    SELECT/READ, a schema allow-list and a work bound; read the `Packages` header blobs only;
  * parse every RPM header with strict bounds, rebuild the signed region, check SHA-256/SHA-1 header digests and the
    RSA header signature against the single pinned Fedora 44 primary key (pure-Python PKCS#1 v1.5 verify);
  * compare the inventory with the SPDX witness (pinned sha256), compare every signed FILEDIGEST with the hashed layer
    file, classify files nobody owns, check boot artifacts and licence tags / licence-text AGPL strings.
No network access, child processes, signing-key use or extraction. No waiver, admission or legal conclusion is made.
Exit: 0 consistent and nothing open, 1 a check FAILED, 2 consistent but trust gaps remain.
"""
import base64, datetime, gzip, hashlib, hmac, io, json, os, pathlib, re, shutil, sqlite3, stat, struct, sys, tarfile, tempfile, zlib

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "fedora_measure"))  # python -I does not add the script dir
sys.path.insert(0, os.path.join(HERE, "..", "fedora_min"))
import verify_fedora_measure as M  # noqa: E402  (Tap, ScanError, sha_file, jload, read_small, Report, norm, boot_class)
import verify_fedora_min as OLD  # noqa: E402  (_crc24)

PINS_PATH = M.PINS_PATH
RPMDB_PATH = "usr/lib/sysimage/rpm-ostree-base-db/rpmdb.sqlite"
RPMDB_ALIAS = "usr/share/rpm/rpmdb.sqlite"
MAX_RPMDB = 64 * 2**20
MAX_ROWS = 20000
MAX_BLOB = 16 * 2**20
MAX_BLOBS_TOTAL = 256 * 2**20
MAX_ENTRIES_HDR = 200000
MAX_DL = 64 * 2**20
MAX_FILES_PKG = 300000
MAX_LICENSE_READ = 4 * 2**20
MAX_LICENSE_TOTAL = 128 * 2**20
MAX_SPDX = 32 * 2**20
MAX_SQL_CALLS = 2_000_000          # progress-handler calls (1 per 1000 VM ops) before the query is aborted
LIST_CAP = 200
AGPL_RE = re.compile(rb"affero|agpl", re.I)                       # any mention (GPL-3.0 s.13 and EUPL mention it)
AGPL_TITLE_RE = re.compile(rb"GNU AFFERO GENERAL PUBLIC LICENSE\s+Version 3")  # the licence text itself
HOST_RE = re.compile(r"[A-Za-z]:[\\/]|ianmy|Users[\\/]|Bearer |authorization:", re.I)

T = dict(NAME=1000, VERSION=1001, RELEASE=1002, EPOCH=1003, BUILDTIME=1006, VENDOR=1011, SIZE=1009, LICENSE=1014,
         ARCH=1022, FILESIZES=1028, FILESTATES=1029, FILEMODES=1030, FILEFLAGS=1037, FILEDIGESTS=1035, FILELINKTOS=1036,
         SOURCERPM=1044, DIRINDEXES=1116, BASENAMES=1117, DIRNAMES=1118, FILEDIGESTALGO=5011, LONGFILESIZES=5008,
         RSAHEADER=268, SHA1HEADER=269, SHA256HEADER=273, PAYLOADDIGEST=5092)
F_CONFIG, F_GHOST, F_LICENSE = 1, 64, 128

TRUST_GAP = [
    "The Fedora 44 primary key is trusted only because its file sha256 and v4 fingerprint equal the pins in fedora_min/"
    "candidate.json (fetched over TLS from src.fedoraproject.org) and the fingerprint equals the one recorded for the Fedora "
    "Cloud guest signer in the W14 packet. No offline web-of-trust, no key ceremony, no second source for the key file.",
    "The RSAHEADER signature authenticates each package's ORIGINAL header region (names, versions, licence tags, file "
    "lists, FILEDIGESTS, modes). It does not cover rpmdb 'dribble' tags (FILESTATES, install time, IMA signatures); those are unauthenticated.",
    "Package payload bytes (cpio) and PAYLOADDIGEST cannot be checked: no .rpm files exist offline. Layer file bytes are "
    "checked only through the signed per-file digests; files not listed by any signed header are not attested by Fedora.",
    "The upstream cosign signature on the image is still UNVERIFIED (no public key published). The layer bytes are pinned by "
    "registry-served digest over TLS, not by a Fedora signature on the image.",
    "Licences: tags are Fedora-declared strings, not validated against an offline SPDX list; AGPL text search covers only "
    "usr/share/licenses; Go module licences (180 NOASSERTION in the SBOM) and kernel-module LicenseRef classes stay unresolved. No D13 clearance, no counsel sign-off.",
    "Immutable SQLite parsing of the rpmdb copy is hardened but the file is hash-pinned input from an untrusted registry; the "
    "parser runs in this process (no sandbox/VM). Run it only in the pinned -I runtime or the unprivileged hexgenie WSL user.",
]


class InvError(Exception):
    pass


# ======================================================================= RPM header
class Header:
    """Strict parser for an rpmdb header blob (no magic): il, dl, il*16 index, data."""
    TYPE_SIZE = {1: 1, 2: 1, 3: 2, 4: 4, 5: 8}

    def __init__(self, blob):
        if len(blob) < 8:
            raise InvError("short header")
        il, dl = struct.unpack(">II", blob[:8])
        if not 1 <= il <= MAX_ENTRIES_HDR or dl > MAX_DL or len(blob) != 8 + 16 * il + dl:
            raise InvError("header lengths il=%d dl=%d blob=%d" % (il, dl, len(blob)))
        idx, self.data = blob[8:8 + 16 * il], blob[8 + 16 * il:]
        self.il, self.dl = il, dl
        raw = [struct.unpack(">IIiI", idx[i * 16:i * 16 + 16]) for i in range(il)]
        t0, ty0, off0, c0 = raw[0]
        if t0 not in (62, 63) or ty0 != 7 or c0 != 16 or off0 < 0 or off0 + 16 > dl:
            raise InvError("no region tag first")
        tr = struct.unpack(">IIiI", self.data[off0:off0 + 16])
        if tr[0] != t0 or tr[1] != 7 or tr[3] != 16 or tr[2] >= 0 or tr[2] % 16:
            raise InvError("bad region trailer")
        self.ril, self.rdl = -tr[2] // 16, off0 + 16
        if not 1 <= self.ril <= il:
            raise InvError("region index count out of range")
        self.ents = {}
        for i, (tag, ty, off, cnt) in enumerate(raw):
            if tag in self.ents:
                raise InvError("duplicate tag %d" % tag)
            end = self._extent(ty, off, cnt)
            in_region = i < self.ril
            if in_region and (end > self.rdl or (i > 0 and end > off0)):
                raise InvError("region tag %d data beyond region or over its trailer" % tag)
            if not in_region and off < self.rdl:
                raise InvError("dribble tag %d data inside region" % tag)
            self.ents[tag] = (ty, off, cnt, in_region)
        self.orig = b"\x8e\xad\xe8\x01\0\0\0\0" + struct.pack(">II", self.ril, self.rdl) + idx[:16 * self.ril] + self.data[:self.rdl]
        self.index_raw = raw

    def _extent(self, ty, off, cnt):
        d, dl = self.data, self.dl
        if off < 0 or cnt < 0 or ty > 9:
            raise InvError("bad entry")
        if ty in self.TYPE_SIZE:
            sz = self.TYPE_SIZE[ty]
            if off % sz or off + sz * cnt > dl:
                raise InvError("numeric entry out of range")
            return off + sz * cnt
        if ty == 7:
            if off + cnt > dl:
                raise InvError("bin entry out of range")
            return off + cnt
        if ty in (6, 8, 9):
            if ty == 6 and cnt != 1:
                raise InvError("string count != 1")
            pos = off
            for _ in range(cnt):
                e = d.find(b"\0", pos)
                if e < 0:
                    raise InvError("unterminated string")
                pos = e + 1
            return pos
        if cnt:
            raise InvError("null-typed entry with data")
        return off

    def has(self, tag):
        return tag in self.ents

    def val(self, tag, signed=False):
        """Value of a tag; signed=True insists it lies in the signed region."""
        e = self.ents.get(tag)
        if e is None:
            return None
        ty, off, cnt, inreg = e
        if signed and not inreg:
            raise InvError("tag %d is outside the signed region" % tag)
        d = self.data
        if ty in self.TYPE_SIZE:
            sz = self.TYPE_SIZE[ty]
            f = {1: "B", 2: "B", 3: "H", 4: "I", 5: "Q"}[ty]
            return list(struct.unpack(">%d%s" % (cnt, f), d[off:off + sz * cnt]))
        if ty == 7:
            return bytes(d[off:off + cnt])
        out, pos = [], off
        for _ in range(cnt):
            e2 = d.find(b"\0", pos)
            out.append(d[pos:e2].decode("utf-8", "surrogateescape"))
            pos = e2 + 1
        return out[0] if ty == 6 else out


def header_digests_ok(h):
    s256, s1 = h.val(T["SHA256HEADER"]), h.val(T["SHA1HEADER"])
    return (isinstance(s256, str) and s256.lower() == hashlib.sha256(h.orig).hexdigest(),
            isinstance(s1, str) and s1.lower() == hashlib.sha1(h.orig).hexdigest())


# ======================================================================= OpenPGP (v4 RSA only)
def pgp_packets(raw):
    i, out = 0, []
    while i < len(raw):
        h = raw[i]
        i += 1
        if not h & 0x80:
            raise InvError("bad packet header")
        if h & 0x40:
            tag, o = h & 0x3F, raw[i]
            if o < 192:
                n, i = o, i + 1
            elif o < 224:
                n, i = ((o - 192) << 8) + raw[i + 1] + 192, i + 2
            elif o == 255:
                n, i = int.from_bytes(raw[i + 1:i + 5], "big"), i + 5
            else:
                raise InvError("partial packet length")
        else:
            tag, lt = (h >> 2) & 15, h & 3
            w = {0: 1, 1: 2, 2: 4}.get(lt)
            if w is None:
                raise InvError("indeterminate packet length")
            n, i = int.from_bytes(raw[i:i + w], "big"), i + w
        if i + n > len(raw):
            raise InvError("truncated packet")
        out.append((tag, raw[i:i + n]))
        i += n
    return out


def mpi(b, pos):
    bits = int.from_bytes(b[pos:pos + 2], "big")
    n = (bits + 7) // 8
    v = int.from_bytes(b[pos + 2:pos + 2 + n], "big")
    if len(b) < pos + 2 + n or bits == 0 or v.bit_length() != bits:
        raise InvError("bad MPI")
    return v, pos + 2 + n


def subpackets(x):
    i, out = 0, []
    while i < len(x):
        n = x[i]
        i += 1
        if n >= 192 and n < 255:
            n, i = ((n - 192) << 8) + x[i] + 192, i + 1
        elif n == 255:
            n, i = int.from_bytes(x[i:i + 4], "big"), i + 4
        if n < 1 or i + n > len(x):
            raise InvError("bad subpacket")
        out.append((x[i] & 0x7F, x[i + 1:i + n]))
        i += n
    return out


def parse_sig(body):
    if len(body) < 10 or body[0] != 4:
        raise InvError("only v4 signatures supported (got %s)" % (body[0] if body else None))
    sigtype, pubalgo, hashalgo = body[1], body[2], body[3]
    hl = int.from_bytes(body[4:6], "big")
    hashed = body[6:6 + hl]
    ul = int.from_bytes(body[6 + hl:8 + hl], "big")
    unhashed = body[8 + hl:8 + hl + ul]
    rest = body[8 + hl + ul:]
    if len(hashed) != hl or len(unhashed) != ul or len(rest) < 2:
        raise InvError("truncated signature")
    s, end = mpi(rest, 2)
    if end != len(rest):
        raise InvError("trailing bytes after signature MPI")
    return {"type": sigtype, "pubalgo": pubalgo, "hashalgo": hashalgo, "hashed": hashed, "left16": rest[:2], "s": s,
            "hsub": subpackets(hashed), "usub": subpackets(unhashed)}


DIGEST_INFO = {8: ("sha256", bytes.fromhex("3031300d060960864801650304020105000420")),
               9: ("sha384", bytes.fromhex("3041300d060960864801650304020205000430")),
               10: ("sha512", bytes.fromhex("3051300d060960864801650304020305000440"))}


def sig_digest(sig, data):
    name, _ = DIGEST_INFO[sig["hashalgo"]]
    trailer = bytes([4, sig["type"], sig["pubalgo"], sig["hashalgo"]]) + len(sig["hashed"]).to_bytes(2, "big") + sig["hashed"]
    h = hashlib.new(name, data)
    h.update(trailer + b"\x04\xff" + len(trailer).to_bytes(4, "big"))
    return h.digest()


def rsa_verify(key, sig, data):
    """True only for a PKCS#1 v1.5 RSA signature with SHA-2 over data (v4 trailer included). SHA-1/MD5 are refused."""
    if sig["pubalgo"] != 1 or sig["hashalgo"] not in DIGEST_INFO or key["bits"] < 2048:
        return False
    dg = sig_digest(sig, data)
    if dg[:2] != sig["left16"]:
        return False
    k = (key["n"].bit_length() + 7) // 8
    if not 0 < sig["s"] < key["n"]:
        return False
    di = DIGEST_INFO[sig["hashalgo"]][1] + dg
    want = b"\x00\x01" + b"\xff" * (k - 3 - len(di)) + b"\x00" + di
    return hmac.compare_digest(pow(sig["s"], key["e"], key["n"]).to_bytes(k, "big"), want)


def dearmor(armored):
    lines = armored.decode("ascii").replace("\r", "").split("\n")
    if lines[0].strip() != "-----BEGIN PGP PUBLIC KEY BLOCK-----":
        raise InvError("not an armored public key")
    i = 1
    while lines[i].strip():
        i += 1
    body, crc = [], None
    for ln in lines[i + 1:]:
        if ln.startswith("-----END"):
            break
        if ln.startswith("="):
            crc = base64.b64decode(ln[1:])
        elif ln.strip():
            body.append(ln.strip())
    raw = base64.b64decode("".join(body), validate=True)
    if crc is None or int.from_bytes(crc, "big") != OLD._crc24(raw):
        raise InvError("armor CRC24 missing or wrong")
    return raw


def parse_key(armored):
    """Parse the pinned key file: one v4 RSA primary key, its user ids and self-signatures (verified here)."""
    pk_body, uids, sigs = None, [], []
    for tag, body in pgp_packets(dearmor(armored)):
        if tag == 6 and pk_body is None:
            pk_body = body
        elif tag == 13:
            uids.append(body)
        elif tag == 2:
            sigs.append(parse_sig(body))
        else:
            raise InvError("unexpected packet tag %d (subkeys/others unsupported here)" % tag)
    if pk_body is None or pk_body[0] != 4 or pk_body[5] != 1:
        raise InvError("need a v4 RSA primary key")
    n, p = mpi(pk_body, 6)
    e, p = mpi(pk_body, p)
    if p != len(pk_body):
        raise InvError("trailing key bytes")
    key = {"n": n, "e": e, "bits": n.bit_length(), "created": int.from_bytes(pk_body[1:5], "big"),
           "fingerprint": hashlib.sha1(b"\x99" + len(pk_body).to_bytes(2, "big") + pk_body).hexdigest().upper(),
           "uids": [u.decode("utf-8") for u in uids], "body": pk_body}
    key["keyid"] = key["fingerprint"][-16:].lower()
    selfok, expire, flags, revoked = 0, None, None, 0
    for s in sigs:
        if s["type"] in (0x20, 0x28, 0x30):
            revoked += 1
        if 0x10 <= s["type"] <= 0x13 and uids:
            for u in uids:
                data = b"\x99" + len(pk_body).to_bytes(2, "big") + pk_body + b"\xb4" + len(u).to_bytes(4, "big") + u
                if rsa_verify(key, s, data):
                    selfok += 1
                    for t, v in s["hsub"]:
                        if t == 9:
                            expire = key["created"] + int.from_bytes(v, "big")
                        if t == 27:
                            flags = v[0]
                    break
    key.update(self_sigs_verified=selfok, expires=expire, key_flags=flags, revocations=revoked)
    return key


def verify_header_sig(h, key):
    """Verify RSAHEADER over the rebuilt signed region. Returns dict(ok, time, reason)."""
    raw = h.val(T["RSAHEADER"])
    if not isinstance(raw, bytes):
        return {"ok": False, "reason": "no RSAHEADER"}
    try:
        pk = pgp_packets(raw)
        if len(pk) != 1 or pk[0][0] != 2:
            return {"ok": False, "reason": "not a single signature packet"}
        s = parse_sig(pk[0][1])
    except InvError as e:
        return {"ok": False, "reason": str(e)}
    if s["type"] != 0:
        return {"ok": False, "reason": "signature type %d" % s["type"]}
    fpr = [v for t, v in s["hsub"] if t == 33]
    kid = [v for t, v in (s["hsub"] + s["usub"]) if t == 16]
    ctime = [int.from_bytes(v, "big") for t, v in s["hsub"] if t == 2]
    ok_issuer = (bool(fpr) and all(v == b"\x04" + bytes.fromhex(key["fingerprint"]) for v in fpr)) or \
                (not fpr and bool(kid) and all(v.hex() == key["keyid"] for v in kid))
    if not ok_issuer:
        return {"ok": False, "reason": "issuer is not the pinned key"}
    if len(ctime) != 1:
        return {"ok": False, "reason": "signature creation time missing/duplicated"}
    ok = rsa_verify(key, s, h.orig)
    return {"ok": ok, "time": ctime[0], "hash": DIGEST_INFO[s["hashalgo"]][0], "reason": None if ok else "RSA verify failed"}


# ======================================================================= layers (one streaming pass)
def scan_layers(blobs, pins, workdir, max_unc=M.MAX_UNCOMPRESSED, max_entries=M.MAX_ENTRIES):
    """Returns (files, layer_stats, rpmdb_info, license_hits). Raises M.ScanError on any length/hash/bound failure."""
    d = pins["dev_minimal"]
    files, stats, hits = {}, [], {"scanned_files": 0, "scanned_bytes": 0, "agpl_text_paths": [], "agpl_text_count": 0, "agpl_licence_text_paths": []}
    rpmdb = {}
    for i, (lay, diff) in enumerate(zip(d["layers"], d["diff_ids"])):
        path = os.path.join(blobs, lay["digest"].replace(":", "_"))
        got = M.sha_file(path, lay["size"])
        if got != lay["digest"]:
            raise M.ScanError("compressed sha256 %s != pinned %s" % (got, lay["digest"]))
        n = regs = hashed = 0
        try:
            with open(path, "rb") as f:
                tap = M.Tap(gzip.GzipFile(fileobj=f, mode="rb"), max_unc)
                with tarfile.open(fileobj=io.BufferedReader(tap, 1 << 20), mode="r|") as tf:
                    for ti in tf:
                        n += 1
                        if n > max_entries:
                            raise M.ScanError("more than %d entries" % max_entries)
                        name = M.norm(ti.name).strip("/")
                        if len(name) > M.MAX_NAME or "\x00" in name or name.startswith("/") or ".." in name.split("/"):
                            raise M.ScanError("hostile path name in layer %d" % i)
                        base = name.rsplit("/", 1)[-1]
                        if base.startswith(".wh."):
                            raise M.ScanError("whiteout markers are not supported by this inventory (fail closed)")
                        mode = ti.mode
                        if ti.isreg():
                            h, lic, nb, out = hashlib.sha256(), bytearray(), 0, None
                            want_lic = name.startswith("usr/share/licenses/") and hits["scanned_bytes"] < MAX_LICENSE_TOTAL
                            if name == RPMDB_PATH:
                                if ti.size > MAX_RPMDB:
                                    raise M.ScanError("rpmdb larger than %d bytes" % MAX_RPMDB)
                                tmp = os.path.join(workdir, "rpmdb-copy.sqlite")
                                out = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0), 0o600)
                            src = tf.extractfile(ti)
                            try:
                                while True:
                                    c = src.read(1 << 20)
                                    if not c:
                                        break
                                    h.update(c)
                                    nb += len(c)
                                    if out is not None:
                                        os.write(out, c)
                                    if want_lic and len(lic) < MAX_LICENSE_READ:
                                        lic += c[:MAX_LICENSE_READ - len(lic)]
                            finally:
                                if out is not None:
                                    os.close(out)
                            if nb != ti.size:
                                raise M.ScanError("short read for " + name)
                            if want_lic:
                                hits["scanned_files"] += 1
                                hits["scanned_bytes"] += len(lic)
                                if AGPL_TITLE_RE.search(bytes(lic)):
                                    hits["agpl_licence_text_paths"].append(name)
                                if AGPL_RE.search(bytes(lic)):
                                    hits["agpl_text_count"] += 1
                                    if len(hits["agpl_text_paths"]) < LIST_CAP:
                                        hits["agpl_text_paths"].append(name)
                            regs += 1
                            hashed += nb
                            files[name] = ("reg", ti.size, mode, h.hexdigest(), None)
                            if name == RPMDB_PATH:
                                rpmdb = {"member": name, "bytes": nb, "sha256": h.hexdigest(), "copy": tmp}
                        elif ti.isdir():
                            files[name] = ("dir", 0, mode, None, None)
                        elif ti.issym():
                            files[name] = ("sym", 0, mode, None, ti.linkname)
                        elif ti.islnk():
                            tgt = files.get(M.norm(ti.linkname).strip("/"))
                            files[name] = ("hard", tgt[1] if tgt else 0, mode, tgt[3] if tgt else None, M.norm(ti.linkname).strip("/"))
                        else:
                            files[name] = ("other", 0, mode, None, None)
                while tap.read(1 << 20):
                    pass
        except (tarfile.TarError, EOFError, OSError, zlib.error) as e:
            raise M.ScanError("%s: %s" % (type(e).__name__, e))
        if "sha256:" + tap.h.hexdigest() != diff:
            raise M.ScanError("uncompressed sha256 sha256:%s != pinned diff_id %s" % (tap.h.hexdigest(), diff))
        stats.append({"index": i, "digest": lay["digest"], "compressed_bytes": lay["size"], "diff_id": diff,
                      "uncompressed_sha256": "sha256:" + tap.h.hexdigest(), "uncompressed_tar_bytes": tap.n,
                      "tar_members": n, "regular_files_hashed": regs, "regular_bytes_hashed": hashed})
    if not rpmdb:
        raise M.ScanError("rpmdb member not found: " + RPMDB_PATH)
    alias = files.get(RPMDB_ALIAS)
    rpmdb["alias_is_hardlink_to_same"] = bool(alias and alias[0] == "hard" and alias[4] == RPMDB_PATH and alias[3] == rpmdb["sha256"])
    return files, stats, rpmdb, hits


# ======================================================================= SQLite (inert read)
EXPECTED_PACKAGES_SQL = "CREATE TABLE 'Packages' (hnum INTEGER PRIMARY KEY AUTOINCREMENT,blob BLOB NOT NULL)"
EXPECTED_TABLES = {"Packages", "sqlite_sequence", "sqlite_stat1", "Name", "Basenames", "Group", "Requirename", "Providename",
                   "Conflictname", "Obsoletename", "Triggername", "Dirnames", "Installtid", "Sigmd5", "Sha1header",
                   "Filetriggername", "Transfiletriggername", "Recommendname", "Suggestname", "Supplementname", "Enhancename"}


def sqlite_file_facts(path):
    size = os.path.getsize(path)
    with open(path, "rb") as f:
        hdr = f.read(100)
    if size > MAX_RPMDB or len(hdr) < 100 or hdr[:16] != b"SQLite format 3\0":
        raise InvError("not a bounded SQLite file")
    ps = int.from_bytes(hdr[16:18], "big")
    ps = 65536 if ps == 1 else ps
    pages = int.from_bytes(hdr[28:32], "big")
    if ps < 512 or ps & (ps - 1) or size % ps or pages != size // ps:
        raise InvError("SQLite header page size/count inconsistent with file length")
    return {"bytes": size, "page_size": ps, "pages": pages, "write_version": hdr[18], "read_version": hdr[19],
            "wal_mode_flag": hdr[18] == 2 or hdr[19] == 2}


def read_rpmdb(path):
    """Returns (rows[(hnum, blob)], index_names{hnum:name}, index_sha1{hnum:hex}, facts). Read-only, bounded, authorized SELECTs only."""
    facts = sqlite_file_facts(path)
    uri = pathlib.Path(os.path.abspath(path)).as_uri() + "?mode=ro&immutable=1"
    con = sqlite3.connect(uri, uri=True, isolation_level=None)
    try:
        con.execute("PRAGMA query_only=ON")
        con.execute("PRAGMA trusted_schema=OFF")
        qc = [r[0] for r in con.execute("PRAGMA quick_check")]
        schema = con.execute("SELECT type,name,sql FROM sqlite_master").fetchall()
        if len(schema) > 500 or any(t not in ("table", "index") for t, _, _ in schema) or \
                any(s and "VIRTUAL" in s.upper() for _, _, s in schema):
            raise InvError("schema contains objects outside the allow-list (view/trigger/virtual)")
        tables = {n for t, n, _ in schema if t == "table"}
        if not tables <= EXPECTED_TABLES or "Packages" not in tables:
            raise InvError("unexpected tables: %s" % sorted(tables - EXPECTED_TABLES))
        if [s for t, n, s in schema if n == "Packages"] != [EXPECTED_PACKAGES_SQL]:
            raise InvError("Packages table definition differs from the expected one")
        calls = [0]

        def prog():
            calls[0] += 1
            return 1 if calls[0] > MAX_SQL_CALLS else 0
        con.set_progress_handler(prog, 1000)

        def auth(action, a1, a2, db, src):
            if action in (sqlite3.SQLITE_SELECT, sqlite3.SQLITE_READ):
                return sqlite3.SQLITE_OK
            if action == sqlite3.SQLITE_FUNCTION and a2 in ("length", "count"):
                return sqlite3.SQLITE_OK
            return sqlite3.SQLITE_DENY
        con.set_authorizer(auth)
        rows, total = [], 0
        for hnum, blob in con.execute("SELECT hnum, blob FROM Packages ORDER BY hnum"):
            if len(rows) >= MAX_ROWS or not isinstance(blob, bytes) or len(blob) > MAX_BLOB:
                raise InvError("Packages row bounds exceeded")
            total += len(blob)
            if total > MAX_BLOBS_TOTAL:
                raise InvError("Packages blob total exceeded")
            rows.append((hnum, blob))
        names = {}
        for key, hnum in con.execute("SELECT key, hnum FROM Name"):
            names.setdefault(hnum, []).append(key)
        sha1 = {}
        for key, hnum in con.execute("SELECT key, hnum FROM Sha1header"):
            sha1.setdefault(hnum, []).append(key)
        facts.update(quick_check=qc, schema_objects=len(schema), tables=sorted(tables), rows=len(rows), blob_bytes=total,
                     sql_progress_calls=calls[0])
        return rows, names, sha1, facts
    finally:
        con.close()


# ======================================================================= inventory / SPDX / licences
def pkg_record(hnum, h):
    g = lambda k: h.val(T[k], signed=True)
    epoch = g("EPOCH")
    return {"hnum": hnum, "name": g("NAME"), "epoch": epoch[0] if epoch else None, "version": g("VERSION"), "release": g("RELEASE"),
            "arch": g("ARCH"), "license": g("LICENSE"), "sourcerpm": g("SOURCERPM"), "vendor": g("VENDOR"),
            "buildtime": (g("BUILDTIME") or [None])[0], "size": (g("SIZE") or [None])[0]}


def nevra(p):
    return "%s%s-%s.%s" % (("%d:" % p["epoch"]) if p["epoch"] is not None else "", p["version"], p["release"], p["arch"])


def unq(s):
    return re.sub(r"%([0-9A-Fa-f]{2})", lambda m: chr(int(m.group(1), 16)), s)


def spdx_rpms(doc):
    out, lic_refs = [], {}
    for p in doc["packages"]:
        for r in p.get("externalRefs", []):
            if r.get("referenceType") == "purl" and r["referenceLocator"].startswith("pkg:rpm/"):
                loc = r["referenceLocator"][len("pkg:rpm/"):]
                path, _, q = loc.partition("?")
                ns, _, nv = path.partition("/")
                name, _, vr = nv.partition("@")
                qs = dict(kv.partition("=")[::2] for kv in q.split("&") if kv)
                ver, _, rel = unq(vr).rpartition("-")
                out.append({"name": unq(name), "epoch": int(qs["epoch"]) if "epoch" in qs else None, "version": ver, "release": rel,
                            "arch": qs.get("arch"), "upstream": unq(qs.get("upstream", "")), "license": p.get("licenseDeclared"),
                            "versionInfo": p.get("versionInfo"), "spdxid": p.get("SPDXID")})
    return out


LIC_ALIAS = {"bsd-2-clause-freebsd": "bsd-2-clause-views"}   # deprecated id the SPDX generator rewrote


def lic_norm(x, rename_pd=False, fold=False):
    """Syntax-only normal form: operators upper-cased, parentheses removed (SPDX generators rewrite these)."""
    toks = [t.upper() if t.lower() in ("and", "or", "with") else t for t in (x or "").replace("(", " ").replace(")", " ").split()]
    out = " ".join(toks)
    if rename_pd:
        out = out.replace("LicenseRef-Fedora-Public-Domain", "LicenseRef-scancode-public-domain")
    if fold:
        out = " ".join(LIC_ALIAS.get(t.lower(), t.lower()) for t in out.split())
    return out


def lic_mismatch_class(rpm_l, spdx_l):
    if lic_norm(rpm_l) == lic_norm(spdx_l):
        return "syntax_only"                       # case of and/or or parentheses differ
    if lic_norm(rpm_l, True) == lic_norm(spdx_l, True):
        return "public_domain_ref_renamed"
    if lic_norm(rpm_l, True, True) == lic_norm(spdx_l, True, True):
        return "id_renamed_by_generator"           # id case / deprecated id rewritten
    if (spdx_l or "").startswith("LicenseRef-") and " " not in spdx_l:
        return "whole_expression_wrapped_as_licenseref"
    return "other"


def compare_spdx(pkgs, spdx):
    key = lambda p: (p["name"], p["epoch"], p["version"], p["release"], p["arch"])
    a, b = {}, {}
    for p in pkgs:
        a.setdefault(key(p), []).append(p)
    for p in spdx:
        b.setdefault(key(p), []).append(p)
    lic_mis, src_mis, vi_mis = [], [], []
    for k in sorted(set(a) & set(b), key=str):
        p, s = a[k][0], b[k][0]
        if p["license"] != s["license"]:
            lic_mis.append({"name": p["name"], "class": lic_mismatch_class(p["license"], s["license"]), "rpm_license": p["license"], "spdx_license": s["license"]})
        if (p["sourcerpm"] or "") != s["upstream"]:
            src_mis.append({"name": p["name"], "rpm_sourcerpm": p["sourcerpm"], "spdx_upstream": s["upstream"]})
        if nevra(p).rsplit(".", 1)[0] != s["versionInfo"]:
            vi_mis.append({"name": p["name"], "rpm": nevra(p), "spdx_versionInfo": s["versionInfo"]})
    fmt = lambda k: "%s %s" % (k[0], ("%s:" % k[1] if k[1] is not None else "") + "%s-%s.%s" % k[2:])
    return {"rpmdb_packages": len(pkgs), "spdx_rpm_packages": len(spdx), "matched_identity": len(set(a) & set(b)),
            "only_in_rpmdb": sorted(fmt(k) for k in set(a) - set(b)), "only_in_spdx": sorted(fmt(k) for k in set(b) - set(a)),
            "duplicate_identities_rpmdb": sum(1 for v in a.values() if len(v) > 1), "duplicate_identities_spdx": sum(1 for v in b.values() if len(v) > 1),
            "license_mismatch": lic_mis, "license_mismatch_classes": dict(sorted(__import__("collections").Counter(m["class"] for m in lic_mis).items())), "sourcerpm_mismatch": src_mis, "versioninfo_mismatch": vi_mis,
            "license_equal": len(set(a) & set(b)) - len(lic_mis)}


OPS = {"AND", "OR", "WITH"}


def license_ids(expr):
    """Split an SPDX-style expression into ids; ok=False when the simple grammar (id (op id)*, parens balanced) fails."""
    toks = re.findall(r"\(|\)|[^\s()]+", expr or "")
    depth, ids, ok, expect_id = 0, [], bool(toks), True
    for t in toks:
        if t == "(":
            depth += 1
            ok &= expect_id
        elif t == ")":
            depth -= 1
            ok &= depth >= 0 and not expect_id
        elif t in OPS:
            ok &= not expect_id
            expect_id = True
        else:
            ok &= expect_id
            ids.append(t)
            expect_id = False
    return ids, bool(ok and depth == 0 and not expect_id)


def license_summary(pkgs):
    ids, bad, refs, agpl, legacy = {}, [], [], [], []
    for p in pkgs:
        l = p["license"]
        i, ok = license_ids(l)
        if not ok:
            bad.append({"name": p["name"], "license": l})
        for x in i:
            ids[x] = ids.get(x, 0) + 1
        if any(x.startswith("LicenseRef-") for x in i):
            refs.append({"name": p["name"], "license": l})
        if any(re.match(r"^[AL]?GPLv\d", x) or x.endswith("+") for x in i):
            legacy.append({"name": p["name"], "license": l})
        if re.search(r"agpl|affero", l or "", re.I):
            agpl.append({"name": p["name"], "license": l})
    return {"distinct_ids": len(ids), "id_counts": dict(sorted(ids.items())), "unparsable_expressions": bad,
            "packages_with_licenseref": refs, "packages_with_legacy_non_spdx_ids": legacy, "packages_with_agpl_in_tag": agpl,
            "validated_against_spdx_list": False}


# ======================================================================= file checks
def file_table(h):
    dirs, bases, di = h.val(T["DIRNAMES"], True), h.val(T["BASENAMES"], True), h.val(T["DIRINDEXES"], True)
    if bases is None:
        return []
    sizes = h.val(T["LONGFILESIZES"], True) if h.has(T["LONGFILESIZES"]) else h.val(T["FILESIZES"], True)
    cols = {"modes": h.val(T["FILEMODES"], True), "flags": h.val(T["FILEFLAGS"], True), "digests": h.val(T["FILEDIGESTS"], True),
            "links": h.val(T["FILELINKTOS"], True), "sizes": sizes, "di": di}
    algo = h.val(T["FILEDIGESTALGO"], True)
    n = len(bases)
    if n > MAX_FILES_PKG or any(c is None or len(c) != n for c in cols.values()) or dirs is None or any(i >= len(dirs) for i in di):
        raise InvError("inconsistent file tables")
    states = h.val(T["FILESTATES"]) if h.has(T["FILESTATES"]) else None   # dribble: unauthenticated, used only to explain absence
    return [(dirs[di[i]] + bases[i], cols["modes"][i], cols["flags"][i], cols["digests"][i], cols["links"][i], cols["sizes"][i],
             algo[0] if algo else 1, states[i] if states and len(states) == n else 0) for i in range(n)]


def make_resolver(layer):
    """Resolve symlinked ancestors (/lib -> usr/lib, /bin -> usr/bin ...) inside the layer map, confined to the rootfs, bounded."""
    cache = {}

    def resolve_dir(d):
        if d in cache:
            return cache[d]
        parts, out, budget = [x for x in d.split("/") if x], [], 40
        while parts:
            c = parts.pop(0)
            if c == ".":
                continue
            if c == "..":
                if out:
                    out.pop()
                continue
            r = layer.get("/".join(out + [c]))
            if r and r[0] == "sym":
                budget -= 1
                if budget < 0:
                    raise InvError("symlink loop resolving " + d)
                t = r[4] or ""
                if t.startswith("/"):
                    out = []
                parts = [x for x in t.split("/") if x] + parts
            else:
                out.append(c)
        cache[d] = "/".join(out)
        return cache[d]

    def resolve(path):
        d, _, base = path.lstrip("/").rpartition("/")
        rd = resolve_dir(d)
        return (rd + "/" + base) if rd else base
    return resolve


def check_files(pkgs_files, layer):
    """pkgs_files = [(pkgname, [file tuples])]. Returns (result, owner{resolved path: pkg}, signed digests, bad list, per-pkg, ok_paths)."""
    res = dict(listed=0, ghost=0, not_installed=0, dir_ok=0, dir_bad=0, sym_ok=0, sym_bad=0, reg_digest_ok=0, reg_digest_bad_config=0,
               reg_digest_bad_other=0, reg_no_digest=0, reg_unsupported_algo=0, reg_missing=0, reg_wrong_type=0, other_special=0,
               dir_missing=0, sym_missing=0, size_differs_digest_ok=0, dir_replaced_by_symlink=0)
    owner, signed_digests, bad, missing, ok_paths = {}, {}, [], {}, set()
    layer_digests = {r[3] for r in layer.values() if r[3]}
    res_extra = 0
    samples = {k: [] for k in ("reg_missing_content_absent", "dir_bad", "dir_replaced_by_symlink", "dir_missing", "sym_missing", "reg_missing", "reg_wrong_type")}
    per = {}
    resolve = make_resolver(layer)

    def note(cls, p, extra=""):
        if len(samples[cls]) < 40:
            samples[cls].append(p + extra)
    for name, fl in pkgs_files:
        c = per.setdefault(name, dict(files=len(fl), digest_ok=0, digest_bad=0, missing=0, ghost=0))
        for path, mode, flags, dig, link, size, algo, state in fl:
            p = resolve(path)
            res["listed"] += 1
            owner.setdefault(p, name)
            if flags & F_GHOST:
                res["ghost"] += 1
                c["ghost"] += 1
                continue
            if state != 0:
                res["not_installed"] += 1
                continue
            rec = layer.get(p)
            if stat.S_ISDIR(mode):
                if rec is None:
                    res["dir_missing"] += 1
                    note("dir_missing", p)
                elif rec[0] == "dir":
                    res["dir_ok"] += 1
                elif rec[0] == "sym":
                    res["dir_replaced_by_symlink"] += 1   # ostree/bootc layout (/home -> var/home ...): expected, listed
                    note("dir_replaced_by_symlink", p, " -> %s" % rec[4])
                else:
                    res["dir_bad"] += 1
                    note("dir_bad", p, " (layer has %s)" % rec[0])
            elif stat.S_ISLNK(mode):
                if rec is None:
                    res["sym_missing"] += 1
                    note("sym_missing", p)
                elif rec[0] == "sym" and rec[4] == link:
                    res["sym_ok"] += 1
                else:
                    res["sym_bad"] += 1
            elif stat.S_ISREG(mode):
                if algo == 8 and dig:
                    signed_digests.setdefault(dig.lower(), []).append(p)
                if rec is None:
                    res["reg_missing"] += 1
                    c["missing"] += 1
                    if algo == 8 and dig and dig.lower() in layer_digests:
                        res_extra += 1
                    else:
                        note("reg_missing_content_absent", p)
                    note("reg_missing", p)
                    top = "/".join(p.split("/")[:2])
                    missing[top] = missing.get(top, 0) + 1
                elif rec[0] not in ("reg", "hard"):
                    res["reg_wrong_type"] += 1
                    note("reg_wrong_type", p, " (layer has %s)" % rec[0])
                elif not dig:
                    res["reg_no_digest"] += 1
                elif algo != 8:
                    res["reg_unsupported_algo"] += 1
                elif rec[3] == dig.lower():
                    res["reg_digest_ok"] += 1
                    c["digest_ok"] += 1
                    ok_paths.add(p)
                    if rec[1] != size:
                        res["size_differs_digest_ok"] += 1
                else:
                    cfg = bool(flags & F_CONFIG)
                    res["reg_digest_bad_config" if cfg else "reg_digest_bad_other"] += 1
                    c["digest_bad"] += 1
                    bad.append({"path": p, "package": name, "config": cfg, "expected_size": size, "layer_size": rec[1]})
            else:
                res["other_special"] += 1
    res["reg_missing_content_present_elsewhere"] = res_extra
    res["missing_by_prefix"] = dict(sorted(missing.items(), key=lambda kv: (-kv[1], kv[0]))[:30])
    res["samples"] = {k: sorted(v) for k, v in samples.items()}
    bad.sort(key=lambda b: (b["config"], b["path"]))
    return res, owner, signed_digests, bad, per, ok_paths


def unowned_summary(layer, owner, signed_digests):
    cnt = dict(regular=0, regular_bytes=0, matches_signed_digest=0, matches_signed_bytes=0, unattested=0, unattested_bytes=0,
               symlinks=0, symlinks_unowned_ok_dirs=0)
    by_prefix, big = {}, []
    for p, (k, size, mode, dig, link) in layer.items():
        if p in owner:
            continue
        if k == "sym":
            cnt["symlinks"] += 1
        elif k in ("reg", "hard"):
            cnt["regular"] += 1
            cnt["regular_bytes"] += size
            if dig in signed_digests:
                cnt["matches_signed_digest"] += 1
                cnt["matches_signed_bytes"] += size
            else:
                cnt["unattested"] += 1
                cnt["unattested_bytes"] += size
                by_prefix["/".join(p.split("/")[:3])] = by_prefix.get("/".join(p.split("/")[:3]), 0) + size
                big.append((size, p))
    big.sort(key=lambda t: (-t[0], t[1]))
    cnt["unattested_largest"] = [[p, s] for s, p in big[:25]]
    cnt["unattested_bytes_by_prefix"] = dict(sorted(by_prefix.items(), key=lambda kv: (-kv[1], kv[0]))[:25])
    return cnt


def boot_attestation(layer, owner, signed_digests, per_digest_ok):
    out = {}
    for p, (k, size, mode, dig, link) in sorted(layer.items()):
        bc = M.boot_class(p)
        if not bc or k not in ("reg", "hard") or bc[0] in ("grub_files", "bootupd_metadata"):
            continue
        c = out.setdefault(bc[0], {"files": 0, "owned_digest_verified": 0, "content_matches_signed_digest_unowned": 0, "unattested": 0, "unattested_paths": []})
        c["files"] += 1
        if p in owner and p in per_digest_ok:
            c["owned_digest_verified"] += 1
        elif dig in signed_digests:
            c["content_matches_signed_digest_unowned"] += 1
        else:
            c["unattested"] += 1
            if len(c["unattested_paths"]) < 20:
                c["unattested_paths"].append(p)
    return out


def setuid_summary(layer, owner, ok_paths):
    rows = []
    for p, (k, size, mode, dig, link) in layer.items():
        if k in ("reg", "hard") and mode & 0o6000:
            rows.append({"path": p, "mode": oct(mode & 0o7777), "owner": owner.get(p), "digest_verified": p in ok_paths})
    return sorted(rows, key=lambda r: r["path"])


# ======================================================================= scan -> report
def build_report(blobs, meta, pins, date, workdir=None):
    d = pins["dev_minimal"]
    own = workdir is None
    wd = tempfile.mkdtemp(prefix="fedinv-") if own else workdir
    try:
        files, lstats, rpmdb, hits = scan_layers(blobs, pins, wd)
        rows, idx_names, idx_sha1, facts = read_rpmdb(rpmdb.pop("copy"))
    finally:
        if own:
            shutil.rmtree(wd, ignore_errors=True)
    # key + SPDX (pinned by hash)
    kp = pins["fedora_key"]
    kbytes = M.read_small(os.path.join(meta, kp["file"]))
    if hashlib.sha256(kbytes).hexdigest() != kp["sha256"]:
        raise InvError("pinned key file hash differs")
    key = parse_key(kbytes)
    if key["fingerprint"] != kp["fingerprint"]:
        raise InvError("key fingerprint differs from pin")
    sp = d["sbom_blob"]
    sbytes = M.read_small(os.path.join(meta, sp["file"]), MAX_SPDX)
    if "sha256:" + hashlib.sha256(sbytes).hexdigest() != sp["digest"]:
        raise InvError("SPDX witness hash differs from pin")
    spdx_doc = M.jload(sbytes)
    spdx = spdx_rpms(spdx_doc)
    spdx_low = sbytes.lower()
    # headers
    pkgs, pf, sigfail, hdr_bad, sigtimes, hashes = [], [], [], [], [], {}
    for hnum, blob in rows:
        h = Header(blob)
        p = pkg_record(hnum, h)
        d256, d1 = header_digests_ok(h)
        sg = verify_header_sig(h, key)
        p["header_sha256_ok"], p["header_sha1_ok"], p["rsa_signature_ok"] = d256, d1, bool(sg["ok"])
        p["signature_time"] = sg.get("time")
        p["signed_region_sha256"] = hashlib.sha256(h.orig).hexdigest()
        p["index_name_ok"] = idx_names.get(hnum) == [p["name"]]
        p["index_sha1_ok"] = idx_sha1.get(hnum) == [h.val(T["SHA1HEADER"])]
        if not (d256 and d1):
            hdr_bad.append(p["name"])
        if not sg["ok"]:
            sigfail.append({"name": p["name"], "reason": sg.get("reason")})
        else:
            sigtimes.append(sg["time"])
        ft = file_table(h)
        p["has_payload_digest_tag"] = h.has(T["PAYLOADDIGEST"])
        p["license_files"] = sum(1 for f in ft if f[2] & F_LICENSE)
        pkgs.append(p)
        pf.append((p["name"], ft))
    res, owner, signed_digests, bad, per, ok_paths = check_files(pf, files)
    for p in pkgs:
        p.update(files_listed=per[p["name"]]["files"], files_digest_ok=per[p["name"]]["digest_ok"],
                 files_digest_bad=per[p["name"]]["digest_bad"], files_missing=per[p["name"]]["missing"], files_ghost=per[p["name"]]["ghost"])
    agpl_owner = {}
    for pth in hits["agpl_text_paths"]:
        agpl_owner[pth] = owner.get(pth)
    kernels = [p for p in pkgs if p["name"] == "kernel-core"]
    nobody = [p["name"] for p in pkgs if p["license_files"] == 0]
    sig_t = sorted(sigtimes)
    rep = {
        "schema_version": 1, "work": "fedora_inventory: rpmdb inventory, RPM header signatures and file digests of candidate A (inert, offline)",
        "checked_on": date,
        "candidate": {"repo": d["repo"], "manifest": d["manifest"]["digest"],
                      "candidate_json_sha256": "sha256:" + hashlib.sha256(M.read_small(PINS_PATH)).hexdigest(), "kernel_core_sbom": d["kernel_core"]},
        "layers": lstats, "rpmdb": dict(rpmdb, sqlite=facts),
        "key": {"file_sha256": "sha256:" + kp["sha256"], "fingerprint": key["fingerprint"], "bits": key["bits"], "uids": key["uids"],
                "created_utc": datetime.datetime.fromtimestamp(key["created"], datetime.timezone.utc).strftime("%Y-%m-%d"),
                "expires": key["expires"], "key_flags": key["key_flags"], "self_signatures_verified": key["self_sigs_verified"],
                "revocation_signatures": key["revocations"],
                "image_copies": sorted([{"path": p, "sha256": "sha256:" + r[3]} for p, r in files.items()
                                        if p.startswith("etc/pki/rpm-gpg/") and r[0] in ("reg", "hard") and r[3]], key=lambda x: x["path"]),
                "image_copy_equals_pin": sorted(p for p, r in files.items() if p.startswith("etc/pki/rpm-gpg/") and r[3] == kp["sha256"])},
        "signatures": {"packages": len(pkgs), "rsa_verified": sum(p["rsa_signature_ok"] for p in pkgs), "failures": sigfail,
                       "header_digest_failures": hdr_bad, "signature_time_min_utc": datetime.datetime.fromtimestamp(sig_t[0], datetime.timezone.utc).strftime("%Y-%m-%d") if sig_t else None,
                       "signature_time_max_utc": datetime.datetime.fromtimestamp(sig_t[-1], datetime.timezone.utc).strftime("%Y-%m-%d") if sig_t else None,
                       "signed_before_key_creation": sum(1 for t in sig_t if t < key["created"]),
                       "index_table_mismatch": sorted(p["name"] for p in pkgs if not (p["index_name_ok"] and p["index_sha1_ok"]))},
        "inventory": {"packages": pkgs,
                      "required_present": {r: any(p["name"] == r for p in pkgs) for r in d["required_rpms"]},
                      "kernel_core": [nevra(p) for p in kernels]},
        "spdx": dict(compare_spdx(pkgs, spdx), witness_digest=sp["digest"], agpl_or_affero_in_witness=len(re.findall(rb"agpl|affero", spdx_low))),
        "licenses": dict(license_summary(pkgs), packages_without_license_file=sorted(nobody),
                         text_scan={"files_scanned": hits["scanned_files"], "bytes_scanned": hits["scanned_bytes"], "agpl_or_affero_files": hits["agpl_text_count"], "agpl_licence_text_files": len(hits["agpl_licence_text_paths"]),
                                    "agpl_licence_text_paths": sorted(hits["agpl_licence_text_paths"]),
                                    "paths": [{"path": k, "owner": v} for k, v in sorted(agpl_owner.items())]}),
        "files": dict(res, bad_digest=bad[:LIST_CAP], bad_digest_total=len(bad)),
        "unowned": unowned_summary(files, owner, signed_digests),
        "boot": boot_attestation(files, owner, signed_digests, ok_paths),
        "setuid_setgid": setuid_summary(files, owner, ok_paths),
        "trust_gap": TRUST_GAP,
    }
    return rep


def dumps(o):
    return json.dumps(o, indent=1, sort_keys=True) + "\n"


# ======================================================================= offline verifier of the report
def verify(rep_obj, text, pins, rescan=None):
    r = M.Report()
    d = pins["dev_minimal"]
    need = {"schema_version", "work", "checked_on", "candidate", "layers", "rpmdb", "key", "signatures", "inventory", "spdx", "licenses",
            "files", "unowned", "boot", "setuid_setgid", "trust_gap"}
    if not r.check("report.keys", isinstance(rep_obj, dict) and set(rep_obj) == need, sorted(set(rep_obj) ^ need) if isinstance(rep_obj, dict) else "?"):
        return r
    r.check("report.sanitized", not HOST_RE.search(text), "no host paths, user names or credentials")
    r.check("pins.candidate_json_sha256", rep_obj["candidate"]["candidate_json_sha256"] == "sha256:" + hashlib.sha256(M.read_small(PINS_PATH)).hexdigest())
    r.check("pins.manifest", rep_obj["candidate"]["manifest"] == d["manifest"]["digest"])
    L = rep_obj["layers"]
    r.check("layers.pinned", [(l["digest"], l["compressed_bytes"], l["diff_id"], l["uncompressed_sha256"]) for l in L] ==
            [(x["digest"], x["size"], y, y) for x, y in zip(d["layers"], d["diff_ids"])], "length+sha256 and diff_id equal pins")
    k, kp = rep_obj["key"], pins["fedora_key"]
    r.check("key.pinned", k["fingerprint"] == kp["fingerprint"] and k["file_sha256"] == "sha256:" + kp["sha256"] and k["bits"] == 4096)
    r.check("key.self_signed_and_unrevoked", k["self_signatures_verified"] >= 1 and k["revocation_signatures"] == 0 and k["expires"] is None,
            "self-sig verified; no revocation; no expiry subpacket" if k["expires"] is None else "expires %s" % k["expires"])
    r.check("key.image_copy_matches_pin", bool(k["image_copy_equals_pin"]), "image's own copy equals pinned file: %s" % k["image_copy_equals_pin"])
    inv = rep_obj["inventory"]["packages"]
    s = rep_obj["signatures"]
    r.check("inventory.count", len(inv) == s["packages"] == rep_obj["spdx"]["spdx_rpm_packages"] == rep_obj["rpmdb"]["sqlite"]["rows"],
            "%d packages" % len(inv))
    r.check("signatures.all_rsa_verified", s["rsa_verified"] == len(inv) and not s["failures"] and all(p["rsa_signature_ok"] for p in inv),
            "%d/%d RSA header signatures verify against the one pinned key" % (s["rsa_verified"], len(inv)))
    r.check("signatures.header_digests", not s["header_digest_failures"] and all(p["header_sha256_ok"] and p["header_sha1_ok"] for p in inv))
    r.check("signatures.times_sane", s["signed_before_key_creation"] == 0)
    r.check("signatures.index_tables_agree", not s["index_table_mismatch"])
    sp, lic = rep_obj["spdx"], rep_obj["licenses"]
    r.check("spdx.identity_equal", sp["matched_identity"] == len(inv) and not sp["only_in_rpmdb"] and not sp["only_in_spdx"] and
            not sp["duplicate_identities_rpmdb"] and not sp["duplicate_identities_spdx"], "name/epoch/version/release/arch sets equal")
    r.check("spdx.license_classified", sp["license_mismatch_classes"].get("other", 0) == 0 and
            sp["license_equal"] + len(sp["license_mismatch"]) == len(inv), "header LICENSE vs SPDX licenseDeclared: %d equal, differences %s" %
            (sp["license_equal"], sp["license_mismatch_classes"]))
    r.check("licenses.no_agpl_licence_text", lic["text_scan"]["agpl_licence_text_files"] == 0 and not lic["packages_with_agpl_in_tag"],
            "no AGPL licence text file and no AGPL id in any signed RPM licence tag (not a legal conclusion)")
    r.check("spdx.sourcerpm_equal", not sp["sourcerpm_mismatch"] and not sp["versioninfo_mismatch"])
    r.check("spdx.witness_pinned", sp["witness_digest"] == d["sbom_blob"]["digest"])
    r.check("inventory.required_present", all(rep_obj["inventory"]["required_present"].values()) and
            rep_obj["inventory"]["kernel_core"] == ["%s.x86_64" % d["kernel_core"]], "required %s" % list(rep_obj["inventory"]["required_present"]))
    r.check("inventory.names_unique_per_arch", len({(p["name"], p["arch"]) for p in inv}) == len(inv))
    f = rep_obj["files"]
    classes = ["ghost", "not_installed", "dir_ok", "dir_bad", "dir_replaced_by_symlink", "dir_missing", "sym_ok", "sym_bad", "sym_missing", "reg_digest_ok",
               "reg_digest_bad_config", "reg_digest_bad_other", "reg_no_digest", "reg_unsupported_algo", "reg_missing", "reg_wrong_type", "other_special"]
    r.check("files.classes_sum", sum(f[c] for c in classes) == f["listed"] == sum(p["files_listed"] for p in inv), "%d listed file entries all classified" % f["listed"])
    r.check("files.per_package_sum", sum(p["files_digest_ok"] for p in inv) == f["reg_digest_ok"] and
            sum(p["files_digest_bad"] for p in inv) == f["reg_digest_bad_config"] + f["reg_digest_bad_other"] and
            sum(p["files_missing"] for p in inv) == f["reg_missing"])
    r.check("files.bad_digest_list_consistent", f["bad_digest_total"] == f["reg_digest_bad_config"] + f["reg_digest_bad_other"] and
            f["bad_digest_total"] >= len(f["bad_digest"]) and
            sum(1 for b in f["bad_digest"] if not b["config"]) <= f["reg_digest_bad_other"])
    r.check("files.relocated_subset", f["reg_missing_content_present_elsewhere"] <= f["reg_missing"])
    r.check("files.no_wrong_types", f["reg_wrong_type"] == 0 and f["dir_bad"] == 0 and f["sym_bad"] == 0, "no type conflicts between signed headers and layer")
    r.check("setuid.listed", all(x["owner"] for x in rep_obj["setuid_setgid"]) and len(rep_obj["setuid_setgid"]) == 8)
    r.check("licenses.sum_ids", sum(lic["id_counts"].values()) >= len(inv) and lic["distinct_ids"] == len(lic["id_counts"]))
    r.check("trust_gap.complete", rep_obj["trust_gap"] == TRUST_GAP)
    # findings that stay open (never PASS)
    r.add("files.digest_mismatches", "INFO" if f["reg_digest_bad_other"] == 0 else "UNVERIFIED",
          "bad digest: %d config, %d non-config; %d missing; %d files without digest" % (f["reg_digest_bad_config"], f["reg_digest_bad_other"], f["reg_missing"], f["reg_no_digest"]))
    u = rep_obj["unowned"]
    r.add("files.unowned", "UNVERIFIED" if u["unattested"] else "INFO",
          "%d regular files / %d B are not covered by any signed header or signed digest" % (u["unattested"], u["unattested_bytes"]))
    ag = lic["text_scan"]["agpl_or_affero_files"] + len(lic["packages_with_agpl_in_tag"]) + sp["agpl_or_affero_in_witness"]
    r.add("licenses.agpl_strings", "UNVERIFIED" if ag else "INFO",
          "AGPL/Affero strings: %d licence-text files, %d RPM tags, %d SPDX hits (a text hit is not a licence conclusion)" %
          (lic["text_scan"]["agpl_or_affero_files"], len(lic["packages_with_agpl_in_tag"]), sp["agpl_or_affero_in_witness"]))
    r.add("licenses.legacy_ids", "UNVERIFIED" if lic["packages_with_legacy_non_spdx_ids"] else "INFO",
          "%d RPM tags use legacy non-SPDX ids (%s)" % (len(lic["packages_with_legacy_non_spdx_ids"]), ", ".join(x["name"] for x in lic["packages_with_legacy_non_spdx_ids"])))
    r.add("licenses.licenseref", "UNVERIFIED" if lic["packages_with_licenseref"] else "INFO", "%d RPM tags carry LicenseRef-*" % len(lic["packages_with_licenseref"]))
    for gap in rep_obj["trust_gap"]:
        r.add("trust_gap", "UNVERIFIED", gap[:140])
    if rescan is not None:
        r.check("rescan.equal", json.loads(dumps(rescan)) == rep_obj, "fresh offline scan equals the committed report")
    return r


def main(argv):
    a = lambda k: argv[argv.index(k) + 1] if k in argv else None
    pins = M.jload(M.read_small(PINS_PATH))
    meta = a("--meta") or pins["meta_dir_default"]
    if "--scan" in argv:
        rep = build_report(a("--blobs"), meta, pins, a("--date"), a("--workdir"))
        with open(a("--out"), "w", newline="\n") as f:
            f.write(dumps(rep))
        return 0
    rp = a("--report") or os.path.join(HERE, "inventory.json")
    text = M.read_small(rp, 16 * 2**20).decode("utf-8")
    rep_obj = M.jload(text.encode("utf-8"))
    rescan = build_report(a("--blobs"), meta, pins, rep_obj["checked_on"]) if "--rescan" in argv else None
    r = verify(rep_obj, text, pins, rescan)
    for row in r.rows:
        print("%-10s %-34s %s" % (row["status"], row["id"], row["detail"][:140]))
    return 1 if r.failed else (2 if r.open_items else 0)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
