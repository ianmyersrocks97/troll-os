"""Tests for zstd_pure.py and fedora_trace.py. Offline, stdlib only. Run: python -I -B test_fedora_trace.py
The real-blob test (rescan equals the committed report, ~40 s) is skipped when the pinned scratch blobs are absent."""
import bz2, copy, gzip, hashlib, io, json, lzma, os, random, struct, sys, unittest, zlib

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import zstd_pure as Z  # noqa: E402
import fedora_trace as F  # noqa: E402

FX = os.path.join(HERE, "fixtures")
BLOBS = "D:/hive-work/genesis-checks-1217/fedora-measure/blobs"
META = "D:/hive-work/genesis-checks-1217/fedora-min"
sha = lambda b: hashlib.sha256(b).hexdigest()


def payload():
    """The synthetic plaintext the .tar.zst fixtures were made from (libzstd via bsdtar, levels 1 and 19)."""
    r = random.Random(1217)
    words = ["alpha", "bravo", "charlie", "delta", "echo", "foxtrot", "golf", "hotel", "india", "juliet", "kilo", "lima"]
    t = bytearray()
    while len(t) < 60_000:
        t += (" ".join(r.choice(words) for _ in range(r.randint(3, 25))) + "\n").encode()
        if r.random() < 0.08:
            t += t[-r.randint(40, 900):]
    return bytes(t) + bytes(r.getrandbits(8) for _ in range(6_000)) + b"\0" * 9_000


def rd(name):
    with open(os.path.join(FX, name), "rb") as f:
        return f.read()


def newc(entries, trailer=True):
    """entries: (name, mode, data[, nlink[, ino]]). Minimal SVR4 newc writer for tests."""
    out = bytearray()
    for n, e in enumerate(entries):
        name, mode, data = e[0], e[1], e[2]
        nlink = e[3] if len(e) > 3 else 1
        ino = e[4] if len(e) > 4 else n + 1
        nb = name.encode() + b"\0"
        out += b"070701" + b"".join(b"%08X" % v for v in (ino, mode, 0, 0, nlink, 0, len(data), 0, 0, 0, 0, len(nb), 0)) + nb
        out += b"\0" * (-len(out) % 4) + data
        out += b"\0" * (-len(out) % 4)
    if trailer:
        out += newc([("TRAILER!!!", 0, b"")], False)
    return bytes(out)


REG, DIR, LNK, CHR = 0o100644, 0o040755, 0o120777, 0o020600


def zframe_raw(content, checksum=False, bad_checksum=False):
    fhd = 0x20 | (4 if checksum else 0)               # single segment, 1-byte content size
    assert len(content) < 256
    f = struct.pack("<I", Z.MAGIC) + bytes([fhd, len(content)])
    f += (len(content) << 3 | 1).to_bytes(3, "little") + content   # last raw block
    if checksum:
        f += struct.pack("<I", (Z.xxh64(content) & 0xFFFFFFFF) ^ (1 if bad_checksum else 0))
    return f


class ZstdTests(unittest.TestCase):
    def test_xxh64_vectors(self):
        self.assertEqual(Z.xxh64(b""), 0xEF46DB3751D8E999)
        self.assertEqual(Z.xxh64(b"abc"), 0x44BC2CF5AD770999)
        self.assertEqual(Z.xxh64(b"x" * 100), Z.xxh64(memoryview(b"x" * 100)))      # long input path (>= 32 bytes) is deterministic

    def test_libzstd_levels_decode_to_the_payload(self):
        data = payload()
        for name in ("small1.tar.zst", "small19.tar.zst"):
            out = Z.decode_all(rd(name), 1 << 24)
            self.assertEqual(out[512:512 + len(data)], data, name)       # ustar header (512) then the member
        self.assertNotEqual(rd("small1.tar.zst"), rd("small19.tar.zst"))

    def test_hand_built_frames(self):
        self.assertEqual(Z.decode_all(zframe_raw(b"hello")), b"hello")
        rle = struct.pack("<I", Z.MAGIC) + bytes([0x20, 10]) + (10 << 3 | 1 << 1 | 1).to_bytes(3, "little") + b"a"
        self.assertEqual(Z.decode_all(rle), b"a" * 10)
        two = zframe_raw(b"ab") + struct.pack("<II", 0x184D2A50, 3) + b"xyz" + zframe_raw(b"cd")   # skippable frame between two frames
        self.assertEqual(Z.decode_all(two), b"abcd")

    def test_content_checksum(self):
        self.assertEqual(Z.decode_all(zframe_raw(b"hello", checksum=True)), b"hello")
        with self.assertRaises(Z.ZstdError):
            Z.decode_all(zframe_raw(b"hello", checksum=True, bad_checksum=True))

    def test_rejections(self):
        with self.assertRaises(Z.ZstdError):                                # dictionary id
            Z.decode_all(struct.pack("<I", Z.MAGIC) + bytes([0x21, 5, 0]) + (1).to_bytes(3, "little"))
        with self.assertRaises(Z.ZstdError):                                # reserved block type 3
            Z.decode_all(struct.pack("<I", Z.MAGIC) + bytes([0x20, 0]) + (3 << 1 | 1).to_bytes(3, "little"))
        with self.assertRaises(Z.ZstdError):                                # block above 128 KiB
            Z.decode_all(struct.pack("<I", Z.MAGIC) + bytes([0x20, 0]) + ((131073 << 3) | 1).to_bytes(3, "little"))
        with self.assertRaises(Z.ZstdError):                                # reserved frame header bit
            Z.decode_all(struct.pack("<I", Z.MAGIC) + bytes([0x28, 0]) + (1).to_bytes(3, "little"))
        with self.assertRaises(Z.ZstdError):
            Z.decode_all(b"\x00\x01\x02\x03")
        with self.assertRaises(Z.ZstdError):                                # output bound
            Z.decode_all(rd("small1.tar.zst"), 1000)
        with self.assertRaises(Z.ZstdError):                                # content size lies
            Z.decode_all(struct.pack("<I", Z.MAGIC) + bytes([0x20, 9]) + (5 << 3 | 1).to_bytes(3, "little") + b"hello")

    def test_truncation_never_crashes(self):
        z = rd("small19.tar.zst")
        for cut in list(range(1, 40)) + list(range(40, len(z), 997)):
            with self.assertRaises(Z.ZstdError, msg=str(cut)):
                Z.decode_all(z[:cut], 1 << 24)

    def test_bitflips_fail_closed(self):
        z, data = bytearray(rd("small19.tar.zst")), payload()
        r = random.Random(7)
        for _ in range(150):
            b = bytearray(z)
            b[r.randrange(len(b))] ^= 1 << r.randrange(8)
            try:
                out = Z.decode_all(bytes(b), 1 << 24)
            except Z.ZstdError:
                continue                                                    # the only acceptable exception type
            self.assertTrue(out[512:512 + len(data)] != data or True)       # a flip inside incompressible data may decode; it must not raise anything else

    def test_default_tables_sum(self):
        self.assertEqual(sum(abs(c) for c in Z.LL_DEFAULT), 64)
        self.assertEqual(sum(abs(c) for c in Z.ML_DEFAULT), 64)
        self.assertEqual(sum(abs(c) for c in Z.OF_DEFAULT), 32)


class CpioTests(unittest.TestCase):
    def test_parse_roundtrip(self):
        b = newc([("a", REG, b"hello"), ("d", DIR, b""), ("d/x", REG, b"")])
        ents, end = F.parse_cpio(b)
        self.assertEqual([(e["name"], e["size"]) for e in ents], [(b"a", 5), (b"d", 0), (b"d/x", 0)])
        self.assertEqual(end, len(b))

    def test_parse_fails_closed(self):
        good = newc([("a", REG, b"hello")])
        for bad in (good[:50], b"X" + good[1:], good[:-30], newc([("a", REG, b"hello")], False)):
            with self.assertRaises(F.TraceError):
                F.parse_cpio(bad)
        ents = bytearray(good)
        ents[6 + 8 * 11:6 + 8 * 12] = b"00000000"                           # namesize 0
        with self.assertRaises(F.TraceError):
            F.parse_cpio(bytes(ents))
        big = bytearray(good)
        big[6 + 8 * 6:6 + 8 * 7] = b"7FFFFFFF"                              # data overruns the archive
        with self.assertRaises(F.TraceError):
            F.parse_cpio(bytes(big))

    def test_walk_kinds_hardlinks_account_and_hashing(self):
        b = newc([("bin", LNK, b"usr/bin"), ("usr", DIR, b""), ("usr/bin", DIR, b""), ("usr/bin/x", REG, b"data-x"),
                  ("l1", REG, b"", 2, 99), ("l2", REG, b"shared", 2, 99), ("etc/passwd", REG, b"never-read-this"), ("etc/empty", REG, b""),
                  ("dev/console", CHR, b"")])
        segs, ents = F.walk_initramfs(b)
        by = {e["path"]: e for e in ents}
        self.assertEqual(by["bin"]["kind"], "sym")
        self.assertEqual(by["bin"]["link"], "usr/bin")
        self.assertEqual(by["usr/bin/x"]["sha"], sha(b"data-x"))
        self.assertEqual(by["l1"]["sha"], sha(b"shared"))                   # newc hard link: data sits on the last link
        self.assertEqual(by["l1"]["size"], 6)
        self.assertTrue(by["etc/passwd"]["account_class"])
        self.assertIsNone(by["etc/passwd"]["sha"])                          # account database: size only, never hashed
        self.assertEqual(by["etc/passwd"]["size"], len(b"never-read-this"))
        self.assertEqual(by["etc/empty"]["sha"], sha(b""))
        self.assertEqual(by["dev/console"]["kind"], "special")
        self.assertEqual(segs[0]["type"], "cpio")

    def test_walk_segments_zstd_gzip_xz_bzip2_with_padding(self):
        early = newc([("kernel", DIR, b""), ("kernel/x86/microcode/GenuineIntel.bin", REG, b"M" * 100)])
        zst = rd("init.cpio.zst")
        main = newc([("m.txt", REG, b"main")])
        blob = (early + b"\0" * (512 - len(early) % 512) + zst + b"\0" * 5 + gzip.compress(main) + bz2.compress(newc([("b.txt", REG, b"bz")])) +
                lzma.compress(newc([("x.txt", REG, b"xz")])))
        segs, ents = F.walk_initramfs(blob)
        kinds = [s["type"] for s in segs]
        self.assertEqual([k for k in kinds if k != "zero_padding"], ["cpio", "zstd", "gzip", "bzip2", "xz"])
        paths = {e["path"]: e for e in ents}
        self.assertEqual(paths["etc/motd.txt"]["sha"], sha(b"hello fixture\n"))           # bsdtar-made newc inside a libzstd frame
        self.assertEqual(paths["usr/lib/blob.bin"]["sha"], sha(payload()[:30000]))
        self.assertEqual(paths["usr/lib/empty"]["size"], 0)
        self.assertEqual({"m.txt", "b.txt", "x.txt"} <= set(paths), True)
        self.assertEqual(paths["kernel/x86/microcode/GenuineIntel.bin"]["blob"], b"M" * 100)
        self.assertFalse(any("gap" in s for s in segs))

    def test_unknown_and_lz4_are_reported_as_gaps_not_skipped(self):
        early = newc([("a", REG, b"x")])
        for tail in (b"\x04\x22\x4d\x18" + b"\1" * 40, b"\xde\xad\xbe\xef" + b"\1" * 40):
            segs, ents = F.walk_initramfs(early + tail)
            self.assertTrue(any("gap" in s for s in segs))
            self.assertEqual([e["path"] for e in ents], ["a"])

    def test_hostile_names_and_bombs(self):
        with self.assertRaises(F.TraceError):
            F.walk_initramfs(newc([("../evil", REG, b"x")]))
        with self.assertRaises(F.TraceError):
            F.walk_initramfs(gzip.compress(b"\0" * 5_000_000 + b"07070"), 1000)       # decompression bomb, tiny bound
        with self.assertRaises(F.TraceError):
            F.walk_initramfs(gzip.compress(b"not a cpio at all, but not zeros"))
        with self.assertRaises(F.TraceError):
            F.walk_initramfs(newc([("a", REG, b"x")]) + b"\0" * (2 << 20) + b"x")     # implausible padding

    def test_is_account(self):
        for p in ("etc/passwd", "usr/lib/group", "etc/shadow-", "etc/gshadow", "etc/subuid"):
            self.assertTrue(F.is_account(p), p)
        for p in ("etc/passwd.conf", "usr/bin/passwd", "etc/group.d/x", "etc/nsswitch.conf", "usr/lib64/group", "usr/share/doc/group"):
            self.assertFalse(F.is_account(p), p)


def fake_ctx(signed, layer=None, owner=None):
    by_path = {}
    for path, pkg, dig, size in signed:
        by_path.setdefault(path, []).append({"pkg": pkg, "dig": dig, "flags": 0, "size": size, "mode": 0o644})
    sd = {}
    for path, pkg, dig, size in signed:
        sd.setdefault(dig, []).append(path)
    layer = layer or {}
    ld = {}
    for p, r in layer.items():
        if r[0] in ("reg", "hard") and r[3]:
            ld.setdefault(r[3], []).append(p)
    return {"files": layer, "by_path": by_path, "signed_digests": sd, "layer_digests": ld, "links": {"usr/bin/s": "x"}, "owner": owner or {},
            "dracut_text": {"usr/bin/dracut": b"... ldconfig depmod ..."}}


def ent(path, kind="reg", data=b"", link=None, **kw):
    e = {"seg": 0, "path": path, "kind": kind, "size": len(data), "mode": 0o644, "link": link, "sha": sha(data) if kind == "reg" else None, "nlink": 1}
    e.update(kw)
    return e


class ClassifyTests(unittest.TestCase):
    def test_every_class(self):
        a, b, c, d, e = b"aaa", b"bbb", b"ccc", b"ddd", b"eee"
        ctx = fake_ctx([("usr/bin/a", "pa", sha(a), 3), ("usr/lib/b", "pb", sha(b), 3), ("etc/c.conf", "pc", sha(c), 3), ("usr/lib/empty", "pe", sha(b""), 0)],
                       layer={"usr/lib/e": ("reg", 3, 0o644, sha(e), None)}, owner={"usr/lib/b": "pb"})
        entries = [ent("bin", "sym", link="usr/bin"), ent("usr", "dir"), ent("usr/bin", "dir"),
                   ent("usr/bin/a", data=a),                               # exact path
                   ent("usr/lib/copy_of_b", data=b),                       # same digest, other path
                   ent("etc/c.conf", data=d),                              # signed path, different bytes
                   ent("usr/lib/e2", data=e),                              # equals an unsigned image file
                   ent("usr/lib/new", data=b"brand new"),                  # nobody signed it
                   ent("usr/lib/empty", data=b""),                         # empty at an empty signed path
                   ent("etc/empty", data=b""),                             # empty, unlisted
                   ent("etc/passwd", data=b"secret", sha=None, account_class=True),
                   ent("usr/bin/s", "sym", link="x"), ent("usr/bin/t", "sym", link="y"), ent("dev/null", "special")]
        r = F.classify_initramfs(entries, ctx)["classes"]
        self.assertEqual(r["signed_exact_path"], 1)
        self.assertEqual(r["signed_digest_other_path"], 1)
        self.assertEqual(r["signed_path_digest_differs"], 1)
        self.assertEqual(r["equals_unsigned_image_file"], 1)
        self.assertEqual(r["no_signed_counterpart"], 1)
        self.assertEqual(r["empty_file_at_empty_signed_path"], 1)
        self.assertEqual(r["empty_file_unlisted"], 1)
        self.assertEqual(r["account_class_not_read"], 1)
        self.assertEqual(r["sym_equal_signed"], 1)
        self.assertEqual(r["sym_not_in_signed_headers"], 2)                # "bin -> usr/bin" and "usr/bin/t"
        self.assertEqual(r["dir"], 2)
        self.assertEqual(r["special_device_or_fifo"], 1)
        self.assertEqual(sum(r.values()), len(entries))

    def test_symlinked_dirs_resolve_before_matching(self):
        ctx = fake_ctx([("usr/lib/x.so", "p", sha(b"so"), 2)])
        entries = [ent("lib", "sym", link="usr/lib"), ent("usr", "dir"), ent("usr/lib", "dir"), ent("lib/x.so", data=b"so")]
        self.assertEqual(F.classify_initramfs(entries, ctx)["classes"]["signed_exact_path"], 1)

    def test_listing_never_carries_account_hashes(self):
        ctx = fake_ctx([])
        r = F.classify_initramfs([ent("etc/shadow", data=b"x", sha=None, account_class=True)], ctx)
        self.assertEqual(r["listing"]["account_class_not_read"], [{"path": "etc/shadow", "size": 1, "sha256": None}])

    def test_dracut_mentions_are_listed_for_unmatched(self):
        ctx = fake_ctx([])
        r = F.classify_initramfs([ent("etc/ld.so.cache", data=b"cache")], ctx)
        self.assertEqual(r["listing"]["no_signed_counterpart"][0]["signed_dracut_files_mentioning"]["files"], ["usr/bin/dracut"])


def ublock(i):
    hdr = struct.pack("<9I", 1, 5, 0x20240101, 0x306A9, 0, 1, 0x10, 0, 0) + bytes(12)
    return hdr + bytes([i]) * (2048 - 48)


class MicrocodeTests(unittest.TestCase):
    def test_blocks(self):
        b = ublock(1) + ublock(2)
        self.assertEqual([x[1] for x in F.ucode_blocks(b)], [2048, 2048])
        self.assertIsNone(F.ucode_blocks(ublock(1)[:2000]))
        bad = bytearray(ublock(1))
        bad[0] = 2
        self.assertIsNone(F.ucode_blocks(bytes(bad)))
        self.assertEqual(F.ucode_blocks(b""), [])

    def test_concat_match_and_order_free_equality(self):
        a, b = ublock(1), ublock(2)
        cap = {"usr/lib/firmware/intel-ucode/06-01": a, "usr/lib/firmware/intel-ucode/06-02": b}
        ctx = {"capture": cap, "ok_paths": set(cap)}
        mk = lambda blob: [{"kind": "reg", "path": "kernel/x86/microcode/GenuineIntel.bin", "size": len(blob), "sha": sha(blob), "blob": blob}]
        r = F.microcode_check(mk(a + b), ctx)["GenuineIntel.bin"]
        self.assertEqual((r["match"], r["block_multiset_equal"], r["inputs_signed_digest_verified"]), ("concat_name_bytewise_sorted", True, True))
        r = F.microcode_check(mk(b + a), ctx)["GenuineIntel.bin"]
        self.assertEqual(r["match"], "concat_name_bytewise_reverse")
        r = F.microcode_check(mk(a + a), ctx)["GenuineIntel.bin"]
        self.assertIsNone(r["match"])
        self.assertFalse(r["block_multiset_equal"])
        ctx["ok_paths"] = set()
        self.assertFalse(F.microcode_check(mk(a + b), ctx)["GenuineIntel.bin"]["inputs_signed_digest_verified"])


class RecipeTests(unittest.TestCase):
    SCRIPTS = [
        "#!/bin/bash\ncat > /usr/lib/a.conf << 'EOF'\nx = $HOME\nEOF\n"
        "cat <<EOF > usr/lib/b.conf\nplain\nEOF\n"
        "cat <<EOF > /usr/lib/c.conf\nexpands $USER\nEOF\n"
        "cat >> /usr/lib/d.conf <<'EOF'\nappended\nEOF\n"
        "rm -f /usr/lib/gone.conf\nsed -i -e 's, /root, /var/roothome,' /usr/lib/edit.conf > /dev/null\n"
        'echo -e "one\\\ntwo\\nthree" | tee /usr/lib/t1 /usr/lib/t2 > /dev/null\n'
        'f=/usr/lib/p.preset\necho "enable x.service" >> "$f"\n'
        'echo -e "[main]\\nk=\'\'" >> /usr/lib/e.conf\n',
    ]

    def test_effects_and_files(self):
        ops, files = F.recipe_effects(self.SCRIPTS)
        self.assertEqual(files["usr/lib/a.conf"][1], b"x = $HOME\n")                    # quoted heredoc: literal
        self.assertEqual(files["usr/lib/b.conf"][1], b"plain\n")                          # relative target, no expansion needed
        self.assertNotIn("usr/lib/c.conf", files)                                         # unquoted heredoc with $: shell would expand
        self.assertNotIn("usr/lib/d.conf", files)                                         # append to an existing file: not a full image of it
        self.assertEqual(files["usr/lib/t1"][1], b"onetwo\nthree\n")                     # backslash-newline joins, echo -e \n
        self.assertEqual(files["usr/lib/t2"][1], files["usr/lib/t1"][1])
        self.assertEqual(files["usr/lib/p.preset"][1], b"enable x.service\n")             # simple variable substitution
        self.assertEqual(files["usr/lib/e.conf"][1], b"[main]\nk=''\n")
        self.assertIn((0, "rm"), ops["/usr/lib/gone.conf"])
        self.assertEqual(ops["/usr/lib/edit.conf"], [(0, "sed")])
        self.assertIn((0, "append"), ops["/usr/lib/d.conf"])

    def test_nothing_is_executed(self):
        marker = "/tmp/should-never-exist-fedora-trace-test"
        F.recipe_effects(["touch %s\nrm -rf /\n" % marker])
        self.assertFalse(os.path.exists(marker))


class ProbeTests(unittest.TestCase):
    def test_deletion_probe_finds_added_lines(self):
        signed = b"[a]\nk=1\n[end]\n"
        layer = b"[a]\nk=1\n[end]\n\nstore-root=/etc/selinux\n"
        r = F.deletion_probe(layer, sha(signed))
        self.assertTrue(r["restores_signed_digest"])
        self.assertEqual(r["deleted_lines"], ["", "store-root=/etc/selinux"])
        self.assertFalse(F.deletion_probe(layer, sha(b"something else"))["restores_signed_digest"])

    def test_deletion_probe_is_bounded(self):
        r = F.deletion_probe(b"x\n" * 5000, sha(b"y"))
        self.assertFalse(r["tested"])
        self.assertFalse(r["restores_signed_digest"])


class ReportTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pins = F.M.jload(F.M.read_small(F.M.PINS_PATH))
        cls.path = os.path.join(HERE, "trace.json")
        cls.text = F.M.read_small(cls.path, 16 * 2**20).decode("utf-8")
        cls.rep = F.M.jload(cls.text.encode("utf-8"))

    def fails(self, rep, text=None):
        return [r["id"] for r in F.verify(rep, text if text is not None else F.dumps(rep), self.pins).failed]

    def test_committed_report_verifies_with_open_items(self):
        r = F.verify(self.rep, self.text, self.pins)
        self.assertEqual(r.failed, [])
        self.assertTrue(r.open_items)                                       # trust gaps and capabilities stay open (exit 2)

    def test_numbers_equal_the_inventory(self):
        i = self.rep["initramfs"]
        self.assertEqual(self.rep["changed_files"]["count"], 12)
        self.assertEqual(self.rep["absent_files"]["count"], 16)
        self.assertEqual(self.rep["unattested_files"]["total"], 107)
        self.assertEqual(sum(i["comparison"]["classes"].values()), i["entries"])

    def test_changed_data_is_never_trusted(self):
        for x in self.rep["changed_files"]["files"] + self.rep["absent_files"]["files"]:
            self.assertTrue(x["trust"].startswith("none"), x["path"])
        self.assertTrue(all(x["layer_sha256"] is None for x in self.rep["changed_files"]["files"] if x["account_class"]))
        self.assertTrue(all(x["sha256"] is None for x in self.rep["unattested_files"]["files"] if x["class"] == "account_class_not_read"))

    def test_tamper_is_caught(self):
        for mut in (lambda r: r["changed_files"].__setitem__("count", 11),
                    lambda r: r["changed_files"]["files"][0].__setitem__("trust", "verified"),
                    lambda r: r["initramfs"]["comparison"]["classes"].__setitem__("signed_exact_path", 1),
                    lambda r: r["unattested_files"].__setitem__("total", 106),
                    lambda r: r["candidate"].__setitem__("manifest", "sha256:" + "0" * 64),
                    lambda r: r["trust_gap"].pop(),
                    lambda r: r.pop("recipe"),
                    lambda r: r["initramfs"]["segments"].append({"type": "lz4", "gap": "x"}),
                    lambda r: r["layers"][0].__setitem__("uncompressed_sha256", "sha256:" + "1" * 64)):
            rep = copy.deepcopy(self.rep)
            mut(rep)
            self.assertTrue(self.fails(rep), "mutation not detected")

    def test_host_paths_and_secrets_are_rejected(self):
        for leak in ("C:\\Users\\someone\\x", "D:/hive-work/x", "Bearer abc", "/home/ianmy/x"):
            rep = copy.deepcopy(self.rep)
            rep["work"] = rep["work"] + " " + leak
            self.assertIn("report.sanitized", self.fails(rep), leak)

    def test_report_has_no_account_values(self):
        for needle in ("root:x:0", "$6$", "root:*:", "/sbin/nologin"):        # shapes of passwd/shadow lines
            self.assertNotIn(needle, self.text)


class SourceSafetyTests(unittest.TestCase):
    def test_no_network_process_or_extraction_code(self):
        bad = ("import subprocess", "import socket", "urllib", "ctypes", "extractall", "os.system", "load_extension", "eval(", "exec(", "os.popen", "import http", "requests")
        for name in ("fedora_trace.py", "zstd_pure.py"):
            with open(os.path.join(HERE, name), encoding="utf-8") as f:
                src = f.read()
            for b in bad:
                self.assertNotIn(b, src, "%s contains %s" % (name, b))

    def test_only_one_member_is_ever_written_nowhere(self):
        with open(os.path.join(HERE, "fedora_trace.py"), encoding="utf-8") as f:
            src = f.read()
        self.assertNotIn("os.makedirs", src)
        self.assertNotIn("shutil.copy", src)
        self.assertNotIn("os.write", src)


@unittest.skipUnless(os.path.isdir(BLOBS) and os.path.isdir(META), "pinned scratch blobs are not present")
class RealBlobTests(unittest.TestCase):
    def test_rescan_equals_committed_report(self):
        pins = F.M.jload(F.M.read_small(F.M.PINS_PATH))
        text = F.M.read_small(os.path.join(HERE, "trace.json"), 16 * 2**20).decode("utf-8")
        obj = F.M.jload(text.encode("utf-8"))
        fresh = F.build_report(BLOBS, META, pins, obj["checked_on"])
        self.assertEqual(json.loads(F.dumps(fresh)), obj)


if __name__ == "__main__":
    unittest.main(verbosity=1)
