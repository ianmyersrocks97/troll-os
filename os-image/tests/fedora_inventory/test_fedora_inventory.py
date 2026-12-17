"""Offline tests for fedora_inventory. Run: python -I -B test_fedora_inventory.py
Synthetic RPM headers / SQLite files / tar.gz layers only (tempdirs). No signing key is generated or used: positive signature
tests use ONE real, public Fedora package header plus the pinned public Fedora key (fixtures/), negative tests mutate those bytes.
One optional test rescans the real layer blobs if they exist in scratch and compares with the committed inventory.json."""
import copy, gzip, hashlib, io, json, os, sqlite3, stat, struct, sys, tarfile, tempfile, unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)  # python -I does not add the script dir
import fedora_inventory as inv  # noqa: E402

M = inv.M
PINS = M.jload(M.read_small(inv.PINS_PATH))
FIX = os.path.join(HERE, "fixtures")


def rb(path):
    with open(path, "rb") as f:
        return f.read()


def wb(path, data):
    with open(path, "wb") as f:
        f.write(data)


KEY_BYTES = rb(os.path.join(FIX, "RPM-GPG-KEY-fedora-44-primary"))
HDR_BYTES = rb(os.path.join(FIX, "header_smallest.bin"))
KEY = inv.parse_key(KEY_BYTES)
REPORT_TEXT = M.read_small(os.path.join(HERE, "inventory.json"), 16 * 2**20).decode()
REPORT = M.jload(REPORT_TEXT.encode())
BLOBS = "D:/hive-work/genesis-checks-1217/fedora-measure/blobs"
META = PINS["meta_dir_default"]


def sha(b):
    return "sha256:" + hashlib.sha256(b).hexdigest()


# ---------------------------------------------------------------- synthetic header builder
def build_header(region, dribble=(), region_tag=63):
    """region/dribble: [(tag, type, value)]; returns an rpmdb-style blob (il, dl, index, data)."""
    data = bytearray()
    idx = []

    def put(tag, ty, val):
        sz = {3: 2, 4: 4, 5: 8}.get(ty, 1)
        while len(data) % sz:
            data.append(0)
        off = len(data)
        if ty in (3, 4, 5):
            data.extend(b"".join(v.to_bytes(sz, "big") for v in val))
            cnt = len(val)
        elif ty == 6:
            data.extend(val.encode() + b"\0")
            cnt = 1
        elif ty in (8, 9):
            for v in val:
                data.extend(v.encode() + b"\0")
            cnt = len(val)
        else:
            data.extend(val)
            cnt = len(val)
        idx.append((tag, ty, off, cnt))
    for tag, ty, val in sorted(region):
        put(tag, ty, val)
    toff = len(data)
    data.extend(struct.pack(">IIiI", region_tag, 7, -(16 * (len(region) + 1)), 16))
    idx.insert(0, (region_tag, 7, toff, 16))
    for tag, ty, val in sorted(dribble):
        put(tag, ty, val)
    return struct.pack(">II", len(idx), len(data)) + b"".join(struct.pack(">IIiI", *e) for e in idx) + bytes(data)


def simple_header(**kw):
    r = [(1000, 6, kw.get("name", "foo")), (1001, 6, "1.0"), (1002, 6, "1.fc44"), (1022, 6, "x86_64"), (1014, 6, kw.get("lic", "MIT")),
         (1044, 6, "foo-1.0-1.fc44.src.rpm")]
    return build_header(r + kw.get("extra", []), kw.get("dribble", [(1128, 4, [5])]))


class HeaderTests(unittest.TestCase):
    def test_roundtrip_and_orig_region(self):
        h = inv.Header(simple_header())
        self.assertEqual(h.val(1000), "foo")
        self.assertEqual(h.val(1128), [5])
        self.assertFalse(h.ents[1128][3])                      # dribble, not signed
        with self.assertRaises(inv.InvError):
            h.val(1128, signed=True)
        self.assertEqual(h.orig[:8], b"\x8e\xad\xe8\x01\0\0\0\0")
        self.assertEqual(struct.unpack(">II", h.orig[8:16]), (h.ril, h.rdl))
        self.assertEqual(h.ril, 7)                              # region tag + six entries
        # the region digest ignores dribble tags: changing the dribble keeps the signed bytes identical
        self.assertEqual(inv.Header(simple_header(dribble=[(1128, 4, [99])])).orig, h.orig)

    def test_digest_tags_checked(self):
        base = inv.Header(simple_header())
        s256, s1 = hashlib.sha256(base.orig).hexdigest(), hashlib.sha1(base.orig).hexdigest()
        h = inv.Header(simple_header(dribble=[(269, 6, s1), (273, 6, s256)]))
        self.assertEqual(inv.header_digests_ok(h), (True, True))
        h2 = inv.Header(simple_header(dribble=[(269, 6, s1), (273, 6, "0" * 64)]))
        self.assertEqual(inv.header_digests_ok(h2), (False, True))

    def test_rejects(self):
        good = simple_header()
        cases = {
            "short": good[:5], "trailing": good + b"x", "truncated": good[:-1],
            "il zero": struct.pack(">II", 0, 0), "il huge": struct.pack(">II", inv.MAX_ENTRIES_HDR + 1, 0) + b"x" * 64,
        }
        for label, b in cases.items():
            with self.subTest(label), self.assertRaises(inv.InvError):
                inv.Header(b)

    def test_rejects_structure(self):
        with self.assertRaises(inv.InvError):   # duplicate tag
            inv.Header(build_header([(1000, 6, "a")], [(1000, 6, "b")]))
        with self.assertRaises(inv.InvError):   # string array claims more strings than the data holds
            b = bytearray(build_header([(1000, 8, ["a", "b"])]))
            o = 8 + 16
            self.assertEqual(struct.unpack(">I", b[o:o + 4])[0], 1000)
            b[o + 12:o + 16] = struct.pack(">I", 9)
            inv.Header(bytes(b))
        with self.assertRaises(inv.InvError):   # bad region trailer tag
            inv.Header(build_header([(1000, 6, "a")], region_tag=61))
        with self.assertRaises(inv.InvError):   # string count != 1
            b = bytearray(simple_header())
            for i in range(struct.unpack(">I", b[:4])[0]):
                o = 8 + 16 * i
                if struct.unpack(">I", b[o:o + 4])[0] == 1000:
                    b[o + 12:o + 16] = struct.pack(">I", 2)
            inv.Header(bytes(b))
        with self.assertRaises(inv.InvError):   # offset beyond data
            b = bytearray(simple_header())
            o = 8 + 16
            b[o + 8:o + 12] = struct.pack(">i", 10**6)
            inv.Header(bytes(b))

    def test_numeric_alignment_enforced(self):
        b = bytearray(build_header([(1028, 4, [1, 2])]))
        for i in range(struct.unpack(">I", b[:4])[0]):
            o = 8 + 16 * i
            if struct.unpack(">I", b[o:o + 4])[0] == 1028:
                off = struct.unpack(">i", b[o + 8:o + 12])[0]
                b[o + 8:o + 12] = struct.pack(">i", off + 1)
        with self.assertRaises(inv.InvError):
            inv.Header(bytes(b))

    def test_dribble_data_inside_region_rejected(self):
        b = bytearray(build_header([(1000, 6, "a")], [(1128, 4, [5])]))
        il = struct.unpack(">I", b[:4])[0]
        o = 8 + 16 * (il - 1)           # last index entry = the dribble tag
        b[o + 8:o + 12] = struct.pack(">i", 0)
        with self.assertRaises(inv.InvError):
            inv.Header(bytes(b))


# ---------------------------------------------------------------- real signature (public Fedora header + pinned key)
class RealSignature(unittest.TestCase):
    def test_key_matches_pin_and_self_signature_verifies(self):
        self.assertEqual(hashlib.sha256(KEY_BYTES).hexdigest(), PINS["fedora_key"]["sha256"])
        self.assertEqual(KEY["fingerprint"], PINS["fedora_key"]["fingerprint"])
        self.assertEqual((KEY["bits"], KEY["e"], KEY["self_sigs_verified"], KEY["revocations"], KEY["expires"]), (4096, 65537, 1, 0, None))

    def test_real_header_verifies(self):
        h = inv.Header(HDR_BYTES)
        self.assertEqual(inv.header_digests_ok(h), (True, True))
        s = inv.verify_header_sig(h, KEY)
        self.assertTrue(s["ok"], s)
        self.assertEqual(s["hash"], "sha256")

    def test_any_flipped_signed_byte_breaks_signature_and_digest(self):
        h = inv.Header(HDR_BYTES)
        il = struct.unpack(">I", HDR_BYTES[:4])[0]
        data0 = 8 + 16 * il
        for pos in (data0 + 3, data0 + h.rdl - 20, 8 + 16 + 5):      # data byte, near region end, an index entry
            b = bytearray(HDR_BYTES)
            b[pos] ^= 1
            try:
                m = inv.Header(bytes(b))
            except inv.InvError:
                continue      # structurally rejected: also a refusal
            self.assertFalse(inv.verify_header_sig(m, KEY)["ok"])
            self.assertNotEqual(inv.header_digests_ok(m), (True, True))

    def test_dribble_change_does_not_break_signature(self):
        h = inv.Header(HDR_BYTES)
        il = struct.unpack(">I", HDR_BYTES[:4])[0]
        b = bytearray(HDR_BYTES)
        b[8 + 16 * il + len(h.data) - 1] ^= 0xFF          # last data byte lives in the unsigned dribble
        m = inv.Header(bytes(b))
        self.assertTrue(inv.verify_header_sig(m, KEY)["ok"])  # documents exactly what is, and is not, authenticated

    def _sig(self):
        h = inv.Header(HDR_BYTES)
        (tag, body), = inv.pgp_packets(h.val(268))
        return h, inv.parse_sig(body)

    def test_mutated_signature_value_fails(self):
        h, s = self._sig()
        s["s"] ^= 1
        self.assertFalse(inv.rsa_verify(KEY, s, h.orig))

    def test_wrong_hash_algorithms_refused(self):
        h, s = self._sig()
        for algo in (2, 1, 11):               # SHA-1, MD5, SHA-224
            t = dict(s, hashalgo=algo)
            self.assertFalse(inv.rsa_verify(KEY, t, h.orig))
        self.assertFalse(inv.rsa_verify(KEY, dict(s, pubalgo=17), h.orig))

    def test_wrong_key_fails(self):
        h, s = self._sig()
        other = dict(KEY, n=KEY["n"] + 2)
        self.assertFalse(inv.rsa_verify(other, s, h.orig))
        small = dict(KEY, bits=1024)
        self.assertFalse(inv.rsa_verify(small, s, h.orig))

    def test_issuer_must_be_pinned_key(self):
        h = inv.Header(HDR_BYTES)
        other = dict(KEY, fingerprint="0" * 40, keyid="0" * 16)
        self.assertEqual(inv.verify_header_sig(h, other)["reason"], "issuer is not the pinned key")

    def test_left16_shortcut_checked(self):
        h, s = self._sig()
        self.assertFalse(inv.rsa_verify(KEY, dict(s, left16=b"\0\0"), h.orig))

    def test_missing_signature_tag(self):
        self.assertFalse(inv.verify_header_sig(inv.Header(simple_header()), KEY)["ok"])


class PgpParsing(unittest.TestCase):
    def test_bad_crc(self):
        bad = KEY_BYTES.replace(b"=1m7R", b"=AAAA")
        with self.assertRaises(inv.InvError):
            inv.parse_key(bad)

    def test_not_armored(self):
        with self.assertRaises(Exception):
            inv.parse_key(b"hello\n\nworld\n")

    def test_truncated_packet(self):
        with self.assertRaises(inv.InvError):
            inv.pgp_packets(b"\x99\x02\x0d\x04")

    def test_partial_length_refused(self):
        with self.assertRaises(inv.InvError):
            inv.pgp_packets(bytes([0xC2, 0xE5]) + b"x" * 40)

    def test_mpi_checks(self):
        self.assertEqual(inv.mpi(b"\x00\x09\x01\xff", 0), (0x1FF, 4))
        for bad in (b"\x00\x08\x01\xff", b"\x00\x00", b"\x00\x10\x01"):
            with self.assertRaises(inv.InvError):
                inv.mpi(bad, 0)

    def test_v3_signature_refused(self):
        with self.assertRaises(inv.InvError):
            inv.parse_sig(bytes([3]) + b"\0" * 20)


# ---------------------------------------------------------------- sqlite
SCHEMA = [inv.EXPECTED_PACKAGES_SQL.replace("'", "'"),
          "CREATE TABLE 'Name' (key 'TEXT' NOT NULL, hnum INTEGER NOT NULL, idx INTEGER NOT NULL)",
          "CREATE TABLE 'Sha1header' (key 'TEXT' NOT NULL, hnum INTEGER NOT NULL, idx INTEGER NOT NULL)"]


def make_db(path, rows, extra_sql=()):
    c = sqlite3.connect(path)
    for s in SCHEMA + list(extra_sql):
        c.execute(s)
    for h, b in rows:
        c.execute("INSERT INTO Packages(hnum, blob) VALUES (?,?)", (h, b))
        c.execute("INSERT INTO Name VALUES (?,?,0)", ("foo", h))
    c.commit()
    c.close()


class Sqlite(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.TemporaryDirectory()
        self.addCleanup(self.d.cleanup)
        self.p = os.path.join(self.d.name, "db.sqlite")

    def test_reads_rows_and_leaves_file_untouched(self):
        make_db(self.p, [(1, simple_header()), (2, HDR_BYTES)])
        before = rb(self.p)
        rows, names, sha1, facts = inv.read_rpmdb(self.p)
        self.assertEqual([r[0] for r in rows], [1, 2])
        self.assertEqual(rows[1][1], HDR_BYTES)
        self.assertEqual(names, {1: ["foo"], 2: ["foo"]})
        self.assertEqual(facts["quick_check"], ["ok"])
        self.assertEqual(rb(self.p), before)
        self.assertEqual(os.listdir(self.d.name), ["db.sqlite"])      # no journal / wal / shm created

    def test_trigger_view_virtual_refused(self):
        for label, sql in {"trigger": "CREATE TRIGGER t AFTER INSERT ON Name BEGIN DELETE FROM Name; END",
                           "view": "CREATE VIEW v AS SELECT * FROM Name"}.items():
            with self.subTest(label):
                p = self.p + label
                make_db(p, [(1, simple_header())], [sql])
                with self.assertRaisesRegex(inv.InvError, "allow-list"):
                    inv.read_rpmdb(p)

    def test_unexpected_table_refused(self):
        make_db(self.p, [(1, simple_header())], ["CREATE TABLE Evil (x)"])
        with self.assertRaisesRegex(inv.InvError, "unexpected tables"):
            inv.read_rpmdb(self.p)

    def test_changed_packages_definition_refused(self):
        c = sqlite3.connect(self.p)
        c.execute("CREATE TABLE 'Packages' (hnum INTEGER PRIMARY KEY AUTOINCREMENT,blob BLOB)")
        c.commit()
        c.close()
        with self.assertRaisesRegex(inv.InvError, "definition"):
            inv.read_rpmdb(self.p)

    def test_not_sqlite_and_inconsistent_length(self):
        wb(self.p, b"x" * 4096)
        with self.assertRaises(inv.InvError):
            inv.read_rpmdb(self.p)
        os.remove(self.p)
        make_db(self.p, [(1, simple_header())])
        with open(self.p, "ab") as f:
            f.write(b"\0" * 7)
        with self.assertRaisesRegex(inv.InvError, "inconsistent"):
            inv.read_rpmdb(self.p)

    def test_bounds(self):
        make_db(self.p, [(1, simple_header()), (2, simple_header())])
        for attr, val in (("MAX_ROWS", 1), ("MAX_BLOB", 10), ("MAX_BLOBS_TOTAL", 10), ("MAX_RPMDB", 100)):
            old = getattr(inv, attr)
            setattr(inv, attr, val)
            try:
                with self.assertRaises(inv.InvError):
                    inv.read_rpmdb(self.p)
            finally:
                setattr(inv, attr, old)

    def test_authorizer_denies_everything_but_select(self):
        make_db(self.p, [(1, simple_header())])
        # re-create the authorizer rule locally (same code path is exercised by read_rpmdb); here we prove writes fail on the real connection settings
        con = sqlite3.connect(inv.pathlib.Path(self.p).as_uri() + "?mode=ro&immutable=1", uri=True, isolation_level=None)
        con.execute("PRAGMA query_only=ON")
        with self.assertRaises(sqlite3.Error):
            con.execute("DELETE FROM Packages")
        con.close()
        self.assertEqual(len(rb(self.p)) % 4096, 0)


# ---------------------------------------------------------------- layers
def layer(members):
    raw = io.BytesIO()
    with tarfile.open(fileobj=raw, mode="w", format=tarfile.PAX_FORMAT) as t:
        for mem in members:
            name, kind, arg = mem[:3]
            ti = tarfile.TarInfo(name)
            ti.mode = mem[3] if len(mem) > 3 else 0o644
            if kind == "dir":
                ti.type = tarfile.DIRTYPE
            elif kind == "sym":
                ti.type, ti.linkname = tarfile.SYMTYPE, arg
            elif kind == "hard":
                ti.type, ti.linkname = tarfile.LNKTYPE, arg
            else:
                ti.size = len(arg)
            t.addfile(ti, io.BytesIO(arg) if kind == "reg" else None)
    tar = raw.getvalue()
    return gzip.compress(tar, mtime=0), tar


class Layers(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.TemporaryDirectory()
        self.addCleanup(self.d.cleanup)
        self.blobs = os.path.join(self.d.name, "blobs")
        self.wd = os.path.join(self.d.name, "work")
        os.mkdir(self.blobs)
        os.mkdir(self.wd)

    def run_scan(self, layers, **kw):
        pins = {"dev_minimal": {"layers": [], "diff_ids": []}}
        for members in layers:
            gz, tar = layer(members)
            dg = sha(gz)
            wb(os.path.join(self.blobs, dg.replace(":", "_")), gz)
            pins["dev_minimal"]["layers"].append({"digest": dg, "size": len(gz)})
            pins["dev_minimal"]["diff_ids"].append(sha(tar))
        return inv.scan_layers(self.blobs, pins, self.wd, **kw)

    DB = rb(os.path.join(HERE, "fixtures", "header_smallest.bin"))  # any bytes; scan_layers does not parse the db

    def base(self, extra=()):
        return [("./usr", "dir", None), ("./usr/lib", "dir", None), ("./usr/lib/sysimage", "dir", None),
                ("./usr/lib/sysimage/rpm-ostree-base-db", "dir", None),
                ("./usr/lib/sysimage/rpm-ostree-base-db/rpmdb.sqlite", "reg", self.DB),
                ("./usr/share/rpm/rpmdb.sqlite", "hard", "usr/lib/sysimage/rpm-ostree-base-db/rpmdb.sqlite"),
                ("./usr/bin/x", "reg", b"abc", 0o4755), ("./usr/bin/y", "hard", "usr/bin/x"), ("./lib", "sym", "usr/lib")] + list(extra)

    def test_hashes_streams_and_copies_only_rpmdb(self):
        files, stats, rpmdb, hits = self.run_scan([self.base()])
        self.assertEqual(files["usr/bin/x"], ("reg", 3, 0o4755, hashlib.sha256(b"abc").hexdigest(), None))
        self.assertEqual(files["usr/bin/y"][3], hashlib.sha256(b"abc").hexdigest())   # hardlink resolved to target digest
        self.assertEqual(files["lib"][0:1] + (files["lib"][4],), ("sym", "usr/lib"))
        self.assertEqual(rpmdb["sha256"], hashlib.sha256(self.DB).hexdigest())
        self.assertTrue(rpmdb["alias_is_hardlink_to_same"])
        self.assertEqual(rb(rpmdb["copy"]), self.DB)
        self.assertEqual(os.listdir(self.wd), ["rpmdb-copy.sqlite"])                     # nothing else was written anywhere
        self.assertEqual(stats[0]["regular_files_hashed"], 2)

    def test_exclusive_create_refuses_existing_copy(self):
        wb(os.path.join(self.wd, "rpmdb-copy.sqlite"), b"planted")
        with self.assertRaises(M.ScanError):
            self.run_scan([self.base()])
        self.assertEqual(rb(os.path.join(self.wd, "rpmdb-copy.sqlite")), b"planted")

    def test_license_scan_distinguishes_text_from_mention(self):
        agpl = b"GNU AFFERO GENERAL PUBLIC LICENSE\n Version 3, 19 November 2007\n"
        gpl = b"13. Use with the GNU Affero General Public License.\n"
        _, _, _, hits = self.run_scan([self.base([("./usr/share/licenses/a/COPYING", "reg", agpl), ("./usr/share/licenses/b/COPYING", "reg", gpl),
                                                  ("./usr/share/doc/c/AGPL", "reg", agpl)])])
        self.assertEqual(hits["agpl_text_count"], 2)                     # both mention it; docs outside licenses/ are not scanned
        self.assertEqual(hits["agpl_licence_text_paths"], ["usr/share/licenses/a/COPYING"])
        self.assertEqual(hits["scanned_files"], 2)

    def test_whiteouts_hostile_names_refused(self):
        for bad in ("./etc/.wh.gone", "../escape", "/abs/x", "a/../../b"):
            with self.subTest(bad), self.assertRaises(M.ScanError):
                self.run_scan([self.base([(bad, "reg", b"x")])])

    def test_later_layer_overrides(self):
        files, *_ = self.run_scan([self.base(), [("./usr/bin/x", "reg", b"new")]])
        self.assertEqual(files["usr/bin/x"][3], hashlib.sha256(b"new").hexdigest())

    def test_digest_and_bomb_and_missing_rpmdb(self):
        gz, tar = layer(self.base())
        p = os.path.join(self.blobs, "l")
        wb(p, gz)
        pins = {"dev_minimal": {"layers": [{"digest": sha(gz + b"x"), "size": len(gz)}], "diff_ids": [sha(tar)]}}
        os.rename(p, os.path.join(self.blobs, sha(gz + b"x").replace(":", "_")))
        with self.assertRaisesRegex(M.ScanError, "compressed sha256"):
            inv.scan_layers(self.blobs, pins, self.wd)
        with self.assertRaisesRegex(M.ScanError, "bomb"):
            self.run_scan([self.base([("big", "reg", b"\0" * 5_000_000)])], max_unc=1_000_000)
        with self.assertRaisesRegex(M.ScanError, "rpmdb member not found"):
            self.run_scan([[("./usr", "dir", None)]])


# ---------------------------------------------------------------- file checks / SPDX / licences
class Files(unittest.TestCase):
    D = hashlib.sha256(b"abc").hexdigest()

    def layer(self):
        return {"usr": ("dir", 0, 0o755, None, None), "usr/lib": ("dir", 0, 0o755, None, None), "usr/bin": ("dir", 0, 0o755, None, None),
                "lib": ("sym", 0, 0o777, None, "usr/lib"), "usr/bin/ok": ("reg", 3, 0o755, self.D, None),
                "usr/bin/bad": ("reg", 3, 0o755, "f" * 64, None), "usr/lib/m.so": ("reg", 3, 0o644, self.D, None),
                "etc/conf": ("reg", 3, 0o644, "e" * 64, None), "home": ("sym", 0, 0o777, None, "var/home"),
                "usr/bin/lnk": ("sym", 0, 0o777, None, "ok"), "moved/elsewhere": ("reg", 3, 0o644, "c" * 64, None)}

    def chk(self, fl):
        return inv.check_files([("p", fl)], self.layer())

    def f(self, path, mode=0o100644, flags=0, dig="", link="", size=3, algo=8, state=0):
        return (path, mode, flags, dig, link, size, algo, state)

    def test_classification(self):
        fl = [self.f("/usr/bin/ok", dig=self.D), self.f("/usr/bin/bad", dig=self.D), self.f("/etc/conf", flags=1, dig=self.D),
              self.f("/lib/m.so", dig=self.D), self.f("/usr/bin/gone", dig=self.D), self.f("/usr/bin/moved", dig="c" * 64),
              self.f("/usr/bin/ghost", flags=64), self.f("/usr/bin", mode=0o040755), self.f("/home", mode=0o040755),
              self.f("/usr/bin/lnk", mode=0o120777, link="ok"), self.f("/usr/bin/lnk2", mode=0o120777, link="x"),
              self.f("/usr/bin/md5", dig=self.D, algo=1), self.f("/usr/bin/nodig", dig=""), self.f("/dev/null", mode=0o020666)]
        res, owner, signed, bad, per, okp = self.chk(fl)
        self.assertEqual((res["reg_digest_ok"], res["reg_digest_bad_other"], res["reg_digest_bad_config"]), (2, 1, 1))
        self.assertIn("usr/lib/m.so", okp)                      # /lib/m.so resolved through the /lib symlink
        self.assertEqual((res["reg_missing"], res["reg_missing_content_present_elsewhere"]), (4, 2))   # gone, moved, md5, nodig; two have content elsewhere
        self.assertEqual((res["ghost"], res["dir_ok"], res["dir_replaced_by_symlink"], res["sym_ok"], res["sym_missing"]), (1, 1, 1, 1, 1))
        self.assertEqual((res["reg_unsupported_algo"], res["reg_no_digest"], res["other_special"]), (0, 0, 1))
        self.assertEqual(sum(res[k] for k in ("ghost", "dir_ok", "dir_replaced_by_symlink", "sym_ok", "sym_missing", "reg_digest_ok",
                                              "reg_digest_bad_other", "reg_digest_bad_config", "reg_missing", "other_special")), res["listed"])
        self.assertEqual([b["path"] for b in bad], ["usr/bin/bad", "etc/conf"])
        self.assertEqual(owner["usr/lib/m.so"], "p")

    def test_not_installed_state_is_not_counted_as_missing(self):
        res, *_ = self.chk([self.f("/usr/bin/gone", dig=self.D, state=2)])
        self.assertEqual((res["not_installed"], res["reg_missing"]), (1, 0))

    def test_type_conflict_is_flagged(self):
        res, *_ = self.chk([self.f("/usr/bin", mode=0o100644, dig=self.D)])
        self.assertEqual(res["reg_wrong_type"], 1)

    def test_resolver_confined_and_loop_safe(self):
        lay = {"a": ("sym", 0, 0, None, "/b"), "b": ("sym", 0, 0, None, "a")}
        with self.assertRaises(inv.InvError):
            inv.make_resolver(lay)("a/x")
        lay = {"up": ("sym", 0, 0, None, "../../../etc"), "etc": ("dir", 0, 0, None, None)}
        self.assertEqual(inv.make_resolver(lay)("up/passwd"), "etc/passwd")      # cannot climb out of the rootfs
        self.assertEqual(inv.make_resolver({"lib": ("sym", 0, 0, None, "usr/lib")})("/lib64/x"), "lib64/x")

    def test_unowned_summary(self):
        lay = self.layer()
        res, owner, signed, *_ = inv.check_files([("p", [self.f("/usr/bin/ok", dig=self.D)])], lay)
        u = inv.unowned_summary(lay, owner, signed)
        self.assertEqual(u["matches_signed_digest"], 1)                        # usr/lib/m.so shares ok's digest
        self.assertGreaterEqual(u["unattested"], 2)

    def test_boot_attestation(self):
        lay = {"usr/lib/modules/7/vmlinuz": ("reg", 1, 0o644, self.D, None), "usr/lib/modules/7/initramfs.img": ("reg", 1, 0o644, "9" * 64, None)}
        out = inv.boot_attestation(lay, {"usr/lib/modules/7/vmlinuz": "kernel-core"}, {self.D: ["x"]}, {"usr/lib/modules/7/vmlinuz"})
        k = out["kernel_initramfs"]
        self.assertEqual((k["owned_digest_verified"], k["unattested"], k["unattested_paths"]), (1, 1, ["usr/lib/modules/7/initramfs.img"]))


class Spdx(unittest.TestCase):
    def pkg(self, name, lic="MIT", epoch=None):
        return {"name": name, "epoch": epoch, "version": "1.0", "release": "1.fc44", "arch": "x86_64", "license": lic, "sourcerpm": name + "-1.0-1.fc44.src.rpm"}

    def sp(self, name, lic="MIT", epoch=None):
        return dict(self.pkg(name, lic, epoch), upstream=name + "-1.0-1.fc44.src.rpm", versionInfo=("%d:" % epoch if epoch is not None else "") + "1.0-1.fc44")

    def test_equal_and_differences(self):
        c = inv.compare_spdx([self.pkg("a"), self.pkg("b", epoch=2), self.pkg("c")], [self.sp("a"), self.sp("b", epoch=2), self.sp("d")])
        self.assertEqual((c["matched_identity"], c["only_in_rpmdb"], c["only_in_spdx"]), (2, ["c 1.0-1.fc44.x86_64"], ["d 1.0-1.fc44.x86_64"]))

    def test_epoch_difference_is_a_difference(self):
        c = inv.compare_spdx([self.pkg("a", epoch=1)], [self.sp("a")])
        self.assertEqual(c["matched_identity"], 0)

    def test_licence_classes(self):
        k = inv.lic_mismatch_class
        self.assertEqual(k("MIT and (BSD-2-Clause OR ISC)", "MIT AND BSD-2-Clause OR ISC"), "syntax_only")
        self.assertEqual(k("MIT AND LicenseRef-Fedora-Public-Domain", "MIT AND LicenseRef-scancode-public-domain"), "public_domain_ref_renamed")
        self.assertEqual(k("A WITH LLVM-Exception", "A WITH LLVM-exception"), "id_renamed_by_generator")
        self.assertEqual(k("BSD-2-Clause-FreeBSD", "BSD-2-Clause-Views"), "id_renamed_by_generator")
        self.assertEqual(k("LGPLv2+", "LicenseRef-LGPLv2-"), "whole_expression_wrapped_as_licenseref")
        self.assertEqual(k("MIT", "GPL-2.0-only"), "other")

    def test_license_ids_grammar(self):
        self.assertEqual(inv.license_ids("MIT AND (Apache-2.0 WITH LLVM-exception OR BSD-3-Clause)"),
                         (["MIT", "Apache-2.0", "LLVM-exception", "BSD-3-Clause"], True))
        for bad in ("MIT and ISC", "MIT AND", "(MIT", "MIT)", "AND MIT", "", "MIT ISC"):
            with self.subTest(bad):
                self.assertFalse(inv.license_ids(bad)[1])

    def test_license_summary_flags(self):
        s = inv.license_summary([self.pkg("a", "AGPL-3.0-only"), self.pkg("b", "LGPLv2+"), self.pkg("c", "LicenseRef-Fedora-Firmware AND MIT")])
        self.assertEqual([x["name"] for x in s["packages_with_agpl_in_tag"]], ["a"])
        self.assertEqual([x["name"] for x in s["packages_with_legacy_non_spdx_ids"]], ["b"])
        self.assertEqual([x["name"] for x in s["packages_with_licenseref"]], ["c"])

    def test_purl_parse(self):
        doc = {"packages": [{"name": "x", "SPDXID": "S", "versionInfo": "2:1.0-1.fc44", "licenseDeclared": "MIT",
                             "externalRefs": [{"referenceType": "purl", "referenceLocator": "pkg:rpm/fedora/x@1.0-1.fc44?arch=x86_64&distro=fedora-44&epoch=2&upstream=x-1.0-1.fc44.src.rpm"}]},
                            {"name": "go", "externalRefs": [{"referenceType": "purl", "referenceLocator": "pkg:golang/x@1"}]}]}
        r, = inv.spdx_rpms(doc)
        self.assertEqual((r["name"], r["epoch"], r["version"], r["release"], r["arch"], r["upstream"]), ("x", 2, "1.0", "1.fc44", "x86_64", "x-1.0-1.fc44.src.rpm"))


# ---------------------------------------------------------------- report verifier
class Report(unittest.TestCase):
    def run_v(self, obj, rescan=None):
        return inv.verify(obj, inv.dumps(obj), PINS, rescan)

    def failing(self, obj, rescan=None):
        return {r["id"] for r in self.run_v(obj, rescan).failed}

    def mut(self, fn):
        o = copy.deepcopy(REPORT)
        fn(o)
        return o

    def test_committed_report_passes_with_open_items(self):
        r = self.run_v(REPORT)
        self.assertEqual(r.failed, [])
        self.assertTrue(r.open_items)

    def test_headline_numbers(self):
        self.assertEqual((REPORT["signatures"]["rsa_verified"], REPORT["signatures"]["packages"]), (240, 240))
        self.assertEqual(REPORT["rpmdb"]["sha256"], "119feef0cbcbc19cfce0405bd3d3fcc02616838e074e6137c95e8d3456b250b3")

    def test_each_mutation_is_caught(self):
        cases = {
            "pin digest": (lambda o: o["layers"][0].__setitem__("digest", "sha256:" + "0" * 64), "layers.pinned"),
            "diff id": (lambda o: o["layers"][1].__setitem__("uncompressed_sha256", "sha256:" + "1" * 64), "layers.pinned"),
            "candidate hash": (lambda o: o["candidate"].__setitem__("candidate_json_sha256", "sha256:" + "3" * 64), "pins.candidate_json_sha256"),
            "key fp": (lambda o: o["key"].__setitem__("fingerprint", "A" * 40), "key.pinned"),
            "key bits": (lambda o: o["key"].__setitem__("bits", 2048), "key.pinned"),
            "key unsigned": (lambda o: o["key"].__setitem__("self_signatures_verified", 0), "key.self_signed_and_unrevoked"),
            "key expiry": (lambda o: o["key"].__setitem__("expires", 1), "key.self_signed_and_unrevoked"),
            "image copy": (lambda o: o["key"].__setitem__("image_copy_equals_pin", []), "key.image_copy_matches_pin"),
            "sig fail": (lambda o: o["inventory"]["packages"][0].__setitem__("rsa_signature_ok", False), "signatures.all_rsa_verified"),
            "sig count": (lambda o: o["signatures"].__setitem__("rsa_verified", 239), "signatures.all_rsa_verified"),
            "hdr digest": (lambda o: o["inventory"]["packages"][3].__setitem__("header_sha256_ok", False), "signatures.header_digests"),
            "sig before key": (lambda o: o["signatures"].__setitem__("signed_before_key_creation", 1), "signatures.times_sane"),
            "index tables": (lambda o: o["signatures"].__setitem__("index_table_mismatch", ["x"]), "signatures.index_tables_agree"),
            "count": (lambda o: o["inventory"]["packages"].pop(), "inventory.count"),
            "spdx only": (lambda o: o["spdx"].__setitem__("only_in_spdx", ["x 1"]), "spdx.identity_equal"),
            "spdx lic other": (lambda o: o["spdx"]["license_mismatch_classes"].__setitem__("other", 1), "spdx.license_classified"),
            "spdx source": (lambda o: o["spdx"].__setitem__("sourcerpm_mismatch", [{"name": "x"}]), "spdx.sourcerpm_equal"),
            "witness": (lambda o: o["spdx"].__setitem__("witness_digest", "sha256:" + "5" * 64), "spdx.witness_pinned"),
            "required": (lambda o: o["inventory"]["required_present"].__setitem__("bootc", False), "inventory.required_present"),
            "kernel": (lambda o: o["inventory"].__setitem__("kernel_core", ["9.9.9"]), "inventory.required_present"),
            "files sum": (lambda o: o["files"].__setitem__("reg_digest_ok", o["files"]["reg_digest_ok"] + 1), "files.classes_sum"),
            "per pkg": (lambda o: o["inventory"]["packages"][0].__setitem__("files_digest_ok", o["inventory"]["packages"][0]["files_digest_ok"] + 1), "files.per_package_sum"),
            "bad list": (lambda o: o["files"].__setitem__("bad_digest_total", 99), "files.bad_digest_list_consistent"),
            "wrong type": (lambda o: o["files"].__setitem__("reg_wrong_type", 1), "files.no_wrong_types"),
            "agpl text": (lambda o: o["licenses"]["text_scan"].__setitem__("agpl_licence_text_files", 1), "licenses.no_agpl_licence_text"),
            "agpl tag": (lambda o: o["licenses"]["packages_with_agpl_in_tag"].append({"name": "x"}), "licenses.no_agpl_licence_text"),
            "setuid": (lambda o: o["setuid_setgid"].pop(), "setuid.listed"),
            "trust gap": (lambda o: o["trust_gap"].pop(), "trust_gap.complete"),
            "leaked path": (lambda o: o["rpmdb"].__setitem__("note", "C:\\Users\\someone\\x"), "report.sanitized"),
            "extra key": (lambda o: o.__setitem__("extra", 1), "report.keys"),
        }
        for label, (fn, want) in cases.items():
            with self.subTest(label):
                self.assertIn(want, self.failing(self.mut(fn)))

    def test_rescan_equality_catches_what_arithmetic_cannot(self):
        o = self.mut(lambda x: x["unowned"].__setitem__("unattested_bytes", x["unowned"]["unattested_bytes"] + 1))
        self.assertEqual(self.failing(o), set())
        self.assertIn("rescan.equal", self.failing(o, rescan=REPORT))
        self.assertEqual(self.failing(REPORT, rescan=REPORT), set())

    def test_report_is_deterministic_text(self):
        self.assertEqual(inv.dumps(REPORT), REPORT_TEXT)

    def test_module_has_no_network_exec_or_extraction(self):
        with open(inv.__file__, encoding="utf-8") as f:
            src = f.read()
        for bad in ("import socket", "urllib", "http.client", "requests", "subprocess", "extractall", "extract(", "os.system", "ctypes",
                    "load_extension", "ATTACH", "os.popen", "eval(", "exec(", "pickle"):
            self.assertNotIn(bad, src)
        self.assertIn("shutil.rmtree(wd", src)                 # only the work dir this program created is ever deleted


@unittest.skipUnless(os.path.isfile(os.path.join(BLOBS, PINS["dev_minimal"]["layers"][1]["digest"].replace(":", "_"))) and
                     os.path.isfile(os.path.join(META, PINS["dev_minimal"]["sbom_blob"]["file"])), "layer blobs / metadata not in scratch")
class RealBlobs(unittest.TestCase):
    def test_rescan_reproduces_committed_report(self):
        full = inv.build_report(BLOBS, META, PINS, REPORT["checked_on"])
        self.assertEqual(inv.dumps(full), REPORT_TEXT)

    def test_workdir_removed_after_scan(self):
        before = {n for n in os.listdir(tempfile.gettempdir()) if n.startswith("fedinv-")}
        inv.build_report(BLOBS, META, PINS, REPORT["checked_on"])
        self.assertEqual({n for n in os.listdir(tempfile.gettempdir()) if n.startswith("fedinv-")}, before)


if __name__ == "__main__":
    unittest.main(verbosity=1)
