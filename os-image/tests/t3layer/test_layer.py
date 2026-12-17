"""Offline layer tests. The opt-in archive round trip never extracts a member."""
from contextlib import nullcontext
import gzip
from hashlib import sha256
import io
from pathlib import Path
import struct
import sys
import tarfile
import unittest
from unittest.mock import patch
import zlib

HERE = Path(__file__).absolute().parent
sys.path.insert(0, str(HERE))
import layer as l

PROBE = b"# inert test fixture\n"
UNIT = b"# inert test unit\n"
ROOT = "t3-0.1.16-linux-x64"
APP = b"opt/hexgenie-t3"
LONG = "client/" + "z" * 97 + ".css"
# An executable bit is data. None of these contents are runnable.
ROWS = [(ROOT, 0o755, None), (ROOT + "/t3", 0o755, b"sample text\n"),
        (ROOT + "/client", 0o755, None), (ROOT + "/client/index.html", 0o644, b"one"),
        (ROOT + "/" + LONG, 0o644, b"abcdefghijklmnopqrstuvwxyz" * 23562),
        (ROOT + "/empty", 0o644, b"")]
REAL_ARCHIVE = None


def digest(data):
    return sha256(data).hexdigest()


def archive(rows):
    out = io.BytesIO()
    with tarfile.open(fileobj=out, mode="w", format=tarfile.GNU_FORMAT) as tar:
        for path, mode, data in rows:
            item = tarfile.TarInfo(path)
            item.mode = mode
            item.mtime, item.uid, item.gid = 10000, 801, 802
            item.type = tarfile.DIRTYPE if data is None else tarfile.REGTYPE
            item.size = 0 if data is None else len(data)
            tar.addfile(item, None if data is None else io.BytesIO(data))
    return gzip.compress(out.getvalue(), mtime=0)


def recipe(tool, blob):
    rows = {p: ("d", 0, m, "") if data is None else ("f", len(data), m, digest(data))
            for p, m, data in ROWS}
    indexed = tool.index_bytes([(p, *r) for p, r in rows.items()])
    return l._Plan(tool, len(blob), digest(blob), digest(indexed),
                   digest("".join(p + "\n" for p in rows).encode("ascii")), rows)


def frame(raw, *, level=1):
    # Emulate an attacker who can recompute gzip framing after altering newc.
    z = zlib.compressobj(level, zlib.DEFLATED, -15)
    wire = (b"\x1f\x8b\x08\0\0\0\0\0\x04\xff" + z.compress(raw) + z.flush() +
            struct.pack("<II", zlib.crc32(raw), len(raw)))
    return wire + bytes(-len(wire) % 4)


def records(raw):
    offset = 0
    while offset < len(raw):
        fields = [int(raw[i:i + 8], 16) for i in range(offset + 6, offset + 110, 8)]
        name = raw[offset + 110:offset + 109 + fields[11]]
        body = (offset + 110 + fields[11] + 3) & ~3
        end = (body + fields[6] + 3) & ~3
        yield offset, name, fields, raw[body:body + fields[6]], body, end
        offset = end


class Chunks(io.BytesIO):
    def read(self, size=-1):
        if size < 0 or size > 65536:
            raise AssertionError("unbounded read")
        return super().read(min(size, 13))

    def write(self, data):
        return super().write(data[:17])


class Synthetic(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.blob = archive(ROWS)
        cls.plan = recipe(l._tool(), cls.blob)

    def setUp(self):
        access = patch.object(l, "_inventory", return_value=self.plan)
        access.start()
        self.addCleanup(access.stop)
        self.wire, self.result = self.make()
        self.cpio = gzip.decompress(self.wire)

    def make(self, blob=None, sink=None, probe=PROBE, unit=UNIT):
        sink = io.BytesIO() if sink is None else sink
        raw = io.BytesIO(self.blob if blob is None else blob)
        with patch.object(l, "_original", return_value=nullcontext(raw)):
            result = l.build(sink, HERE / "wsl-runtime.tar.gz", probe, unit)
        return sink.getvalue(), result

    def reject(self, data):
        with self.assertRaises(l.Reject):
            l.verify(io.BytesIO(data), PROBE, UNIT)

    def test_exact_physical_layout_and_mode_projection(self):
        rows = list(records(self.cpio))
        expected = [(APP + p[len(ROOT):].encode(), 0o40555 if d is None else
                     0o100555 if m == 0o755 else 0o100444, d or b"") for p, m, d in ROWS]
        expected += [(b"usr/lib/hexgenie-t3", 0o40555, b""),
                     (b"usr/lib/hexgenie-t3/probe.py", 0o100444, PROBE),
                     (b"etc/systemd/system/hexgenie-t3.service", 0o100444, UNIT),
                     (b"TRAILER!!!", 0, b"")]
        self.assertEqual(len(expected), len(rows))
        for i, ((offset, path, fields, data, body, end), (name, mode, content)) in enumerate(zip(rows, expected)):
            self.assertEqual(path, name)
            self.assertEqual(data, content)
            self.assertEqual(fields, [i + 1 if mode else 0, mode, 0, 0, 1, 0, len(data), 0, 0, 0, 0, len(path)+1, 0])
            self.assertEqual((offset % 4, body % 4, end % 4), (0, 0, 0))
            self.assertFalse(self.cpio[offset + 110 + len(path):body].strip(b"\0"))
            self.assertFalse(self.cpio[body + len(data):end].strip(b"\0"))
        self.assertEqual(rows[-1][-1], len(self.cpio))
        self.assertEqual(self.wire, frame(self.cpio))
        self.assertEqual(self.result["cpio_sha256"], digest(self.cpio))
        self.assertEqual(self.result["sha256"], digest(self.wire))
        self.assertEqual(self.result["gzip_sha256"], digest(self.wire[:self.result["gzip_size"]]))
        self.assertEqual((self.result["files"], self.result["directories"], self.result["executables"]), (6, 3, 1))

    def test_independent_readback_and_determinism(self):
        self.assertEqual(self.make(), (self.wire, self.result))
        with patch.object(l, "_Writer", side_effect=AssertionError("verification must not use writer")), \
             patch.object(l, "_original", side_effect=AssertionError("verification must not reopen archive")):
            self.assertEqual(l.verify(Chunks(self.wire), PROBE, UNIT), self.result)

    def test_append_to_four_residues_and_short_write(self):
        for n in range(4):
            base = b"base" + b"x" * n
            sink = Chunks(base)
            sink.seek(len(base))
            wire, result = self.make(sink=sink)
            self.assertEqual(wire, base + bytes(-n % 4) + self.wire)
            self.assertEqual(result["size"], len(wire) - len(base))
            self.assertEqual(result["sha256"], digest(wire[len(base):]))
            self.assertEqual(len(wire) % 4, 0)
            sink.seek(len(base))
            self.assertEqual(l.verify(sink, PROBE, UNIT), result)
            if n:
                bad = io.BytesIO(base + b"X" + wire[len(base) + 1:])
                bad.seek(len(base))
                with self.assertRaises(l.Reject):
                    l.verify(bad, PROBE, UNIT)

    def test_all_alignment_counts_and_large_probe(self):
        pads = set()
        for size in range(1, 65):
            probe = bytes(range(size))
            wire, result = self.make(probe=probe)
            self.assertEqual(l.verify(io.BytesIO(wire), probe, UNIT), result)
            pads.add(result["trailing_padding"])
            if len(pads) == 4:
                break
        self.assertEqual(pads, {0, 1, 2, 3})
        probe = b"#" * (1 << 20)
        wire, result = self.make(probe=probe)
        self.assertEqual(l.verify(io.BytesIO(wire), probe, UNIT), result)

    def test_wrong_companions_and_limits(self):
        for probe, unit in ((b"", UNIT), (PROBE, b""), ("str", UNIT), (PROBE, bytearray(UNIT)),
                            (bytes(1048577), UNIT), (PROBE, bytes(65537))):
            with self.assertRaises(l.Reject):
                self.make(probe=probe, unit=unit)
            with self.assertRaises(l.Reject):
                l.verify(io.BytesIO(self.wire), probe, unit)
        for probe, unit in ((PROBE.swapcase(), UNIT), (PROBE, UNIT + b"\n")):
            with self.assertRaises(l.Reject):
                l.verify(io.BytesIO(self.wire), probe, unit)

    def test_gzip_and_terminal_bytes(self):
        n = self.result["gzip_size"]
        for end in (0, 1, 9, n//2, n-9, n-1, len(self.wire)-1):
            self.reject(self.wire[:end])
        for suffix in (b"\0", b"\0"*4, b"garbage", self.wire, gzip.compress(b"")):
            self.reject(self.wire + suffix)
        for pos in (0, 2, 3, 5, 8, 9, n//2, n-8, n-1, len(self.wire)-1):
            changed = bytearray(self.wire)
            changed[pos] ^= 1
            self.reject(changed)
        # Identical cpio with valid CRC/ISIZE but noncanonical DEFLATE.
        other = frame(self.cpio, level=0)
        self.assertEqual(gzip.decompress(other), self.cpio)
        self.reject(other)
        self.reject(frame(self.cpio + bytes(4)))
        self.reject(frame(self.cpio[:-4]))

    def test_newc_header_mutations_even_with_valid_outer_hashes(self):
        def changed(offset, index, value):
            p = offset + 6 + 8 * index
            return frame(self.cpio[:p] + (b"%08X" % value) + self.cpio[p + 8:])
        rows = list(records(self.cpio))
        for i, value in enumerate((77, 0o40755, 1, 1, 2, 1, 9, 1, 1, 1, 1, 0xffffffff, 1)):
            self.reject(changed(0, i, value))
        for mode in (0o100755, 0o100644, 0o100444, 0o104555, 0o120555, 0o60555, 0o20555, 0o10555):
            self.reject(changed(rows[1][0], 1, mode))
        for row in rows[-4:]:
            self.reject(changed(row[0], 4, 2))
        self.reject(changed(rows[-2][0], 1, 0o100555))
        self.reject(changed(rows[-1][0], 0, 1))
        self.reject(frame(b"070702" + self.cpio[6:]))
        self.reject(frame(self.cpio[:-124]))
        self.reject(frame(self.cpio.replace(b"TRAILER!!!", b"TRAILER!!?", 1)))
        lowercase = self.cpio.replace(b"0000000B", b"0000000b", 1)
        self.assertNotEqual(lowercase, self.cpio)
        self.reject(frame(lowercase))

    def test_wrong_name_case_kind_duplicate_file_bytes_and_alignment(self):
        for old, new in ((APP, APP.upper()), (APP, b"/" + APP[1:]),
                         (b"/client/", b"/../ent/"), (b"/index.html", b"/index\0html"),
                         (b"probe.py", b"Probe.py"), (b"sample text", b"sample TEXT"),
                         (b"inert test fixture", b"inert test Fixture")):
            changed = self.cpio.replace(old, new, 1)
            self.assertNotEqual(changed, self.cpio)
            self.reject(frame(changed))
        rows = list(records(self.cpio))
        pad_offsets = [rows[0][0] + 110 + len(rows[0][1]), rows[3][5] - 1]
        for offset in pad_offsets:
            self.assertEqual(self.cpio[offset], 0)
            self.reject(frame(self.cpio[:offset] + b"x" + self.cpio[offset + 1:]))
        first = self.cpio[:rows[0][-1]]
        self.reject(frame(first + self.cpio))

    def test_compressed_source_and_mutated_tar_inputs(self):
        # Deliberately bypass only the preflight. The streamed checks must
        # independently catch same-size metadata, path, order and content drift.
        raw = gzip.decompress(self.blob)
        same = bytearray(self.blob)
        same[5] ^= 1
        changes = [bytes(same), self.blob[:-3], self.blob + b"\0", gzip.compress(raw + b"X"),
                   gzip.compress(raw[:512] + bytes(1024)), gzip.compress(b"X" + raw[1:])]
        for path, mode, data in [
                (ROOT + "/T3", 0o755, b"sample text\n"), (ROOT + "/../t3", 0o755, b"sample text\n"),
                (ROOT + "/t3", 0o777, b"sample text\n"), (ROOT + "/t3", 0o755, b"SAMPLE TEXT\n"),
                (ROOT + "/t3", 0o755, None)]:
            changes.append(archive([ROWS[0], (path, mode, data), *ROWS[2:]]))
        changes.extend((archive(ROWS[:-1]), archive([*ROWS, ROWS[1]])))
        for data in changes:
            with self.assertRaises(l.Reject):
                self.make(data)

    def test_order_and_index_pins_are_independent(self):
        for bad in (self.plan._replace(index_hash="0" * 64), self.plan._replace(order_hash="0" * 64)):
            with patch.object(l, "_inventory", return_value=bad):
                with self.assertRaises(l.Reject):
                    self.make()
                self.reject(self.wire)
        ordered = archive([ROWS[0], ROWS[5], *ROWS[1:5]])
        changed = self.plan._replace(archive_size=len(ordered), archive_hash=digest(ordered))
        with patch.object(l, "_inventory", return_value=changed):
            with self.assertRaisesRegex(l.Reject, "order"):
                self.make(ordered)

    def test_source_pin_precedes_any_write(self):
        # A changed gzip timestamp retains identical tar data and byte length.
        from types import SimpleNamespace
        before = SimpleNamespace(st_size=len(self.blob), st_ino=17, st_dev=1)
        wrong = bytearray(self.blob)
        wrong[5] ^= 1
        sink = io.BytesIO()
        with patch.object(l, "_regular", return_value=before), \
             patch.object(self.plan.tool, "_open", return_value=(io.BytesIO(wrong), before)):
            with self.assertRaisesRegex(l.Reject, "archive pin"):
                l.build(sink, HERE / "wsl-runtime.tar.gz", PROBE, UNIT)
        self.assertEqual(sink.getvalue(), b"")

    def test_nonadvancing_position_and_unpositioned_streams(self):
        class Stuck(io.BytesIO):
            def tell(self):
                return 0

        class Pipe:
            def __init__(self):
                self.buf = io.BytesIO()
                self.write, self.getvalue = self.buf.write, self.buf.getvalue

        with self.assertRaisesRegex(l.Reject, "output length"):
            self.make(sink=Stuck())
        with self.assertRaisesRegex(l.Reject, "input length"):
            l.verify(Stuck(self.wire), PROBE, UNIT)
        self.assertEqual(self.make(sink=Pipe()), (self.wire, self.result))

    def test_invalid_streams_and_byte_caps(self):
        for answer in (0, -1, None, True, 1 << 20):
            class BadWrite:
                def write(self, _):
                    return answer
            with self.assertRaises(l.Reject):
                self.make(sink=BadWrite())
        with self.assertRaises(l.Reject):
            self.make(sink=io.BytesIO(b"existing bytes"))
        for answer in (None, 1, b"a" * 80000, bytearray(b"x")):
            class BadRead:
                def read(self, _):
                    return answer
            with self.assertRaises(l.Reject):
                l.verify(BadRead(), PROBE, UNIT)
        for key in ("RAW_MAX", "WIRE_MAX"):
            with patch.object(l, key, 1024):
                with self.assertRaises(l.Reject):
                    self.make()
                self.reject(self.wire)

    def test_truncation_at_each_record_boundary(self):
        for offset, _, _, _, body, end in records(self.cpio):
            for cut in [offset, offset + 107, body - 1, end - 1]:
                self.reject(frame(self.cpio[:cut]))


class Reviewed(unittest.TestCase):
    def test_pinned_index_without_reading_the_app(self):
        plan = l._inventory()
        self.assertEqual(len(plan.entries), 4698)
        self.assertEqual(plan.entries[ROOT + "/t3"][2:], (0o755, plan.tool.T3_SHA256))
        self.assertEqual(plan.index_hash, plan.tool.INDEX_SHA256)

    def test_input_identity_checks_before_writing(self):
        for archive_path in (Path("wsl-runtime.tar.gz"), HERE / "WSL-runtime.tar.gz", HERE / "layer.py",
                             HERE / ".." / "wsl-runtime.tar.gz"):
            output = io.BytesIO()
            with self.assertRaises(l.Reject):
                l.build(output, archive_path, PROBE, UNIT)
            self.assertEqual(output.getvalue(), b"")

    def test_real_source_opt_in(self):
        if REAL_ARCHIVE is None:
            self.skipTest("supply --archive with the original installed archive to run the inert scan")
        with io.BytesIO() as result:
            built = l.build(result, REAL_ARCHIVE, PROBE, UNIT)
            result.seek(0)
            verified = l.verify(result, PROBE, UNIT)
            self.assertEqual(built, verified)
            self.assertEqual((built["members"], built["files"], built["directories"], built["executables"]),
                             (4701, 4414, 287, 41))
            self.assertEqual(built["file_bytes"], 538983982 + len(PROBE) + len(UNIT))
            self.assertEqual(built["cpio_size"], 539816632)
            self.assertEqual(built["cpio_sha256"], "07b75132c9f88819a1ab101a5c687c845408e85a4211125dfe8349a935532083")
            print("in-memory layer", built["size"], built["sha256"])


if __name__ == "__main__":
    if len(sys.argv) >= 3 and sys.argv[1] == "--archive":
        REAL_ARCHIVE = Path(sys.argv[2])
        del sys.argv[1:3]
    unittest.main()
