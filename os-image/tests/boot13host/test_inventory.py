"""Synthetic newc fixtures only. No image creation, package calls or guest execution."""
from contextlib import contextmanager
from dataclasses import dataclass, replace
from hashlib import sha256, shake_256
from io import BytesIO
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch
import zlib

sys.path.insert(0, str(Path(__file__).absolute().parent))
import inventory as inv
del sys.path[0]

KPATH = Path("/fake/vmlinuz")
ZPATH = Path("/fake/root.cpio.gz")
KNAME = "boot/vmlinuz-6.12.121+deb13-amd64"
DNAME = "usr/lib/systemd/systemd"
PARSER = "usr/sbin/apparmor_parser"
KERNEL = bytes(510) + b"\x55\xaa\0\0HdrS" + shake_256(b"kernel").digest(4000)
SYSTEMD = b"\x7fELF" + bytes(400)
SMALL_DISK = 256 << 10
TRAILER = b"070701" + b"00000000" * 4 + b"00000001" + b"00000000" * 6 + b"0000000B00000000TRAILER!!!\0" + bytes(3)


def sha(blob):
    return sha256(blob).hexdigest()


@dataclass(frozen=True)
class Entry:
    mode: int = 0o100644
    data: bytes = b""
    uid: int = 0
    gid: int = 0
    mtime: int = 0
    device: tuple = (0, 0)
    group: str = ""
    links: int = 1


def fixture():
    # A small independent owner/mode model with a representative from every root.
    names = [PARSER, "usr/share/doc/apparmor/copyright", "etc/systemd/system/hexgenie-policy.service",
             "etc/systemd/system/hexgenie-emitter.service", "etc/systemd/system/hexgenie-check.service",
             "etc/apparmor.d/hexgenie-emitter", "usr/libexec/hexgenie-product-probe/guest_emit.py",
             "usr/libexec/hexgenie-product-probe/image-id", "usr/lib/hexgenie-boot13/stamp.py",
             "usr/lib/hexgenie-linux-notes13/notes.py", "usr/lib/hexgenie-runtime13/site/typing_stubs.py",
             "usr/lib/hexgenie/read-me", "usr/share/hexgenie-offline/HexGenieOS.html",
             "usr/share/applications/hexgenie-desk.desktop", "usr/lib/systemd/user/hexgenie-user.service"]
    names.extend(f"usr/lib/hexgenie/note-{i}" for i in range(781 - len(names)))
    overlay = {}
    tree = {key: Entry(0o40755, links=2) for key in (
        ".", "dev", "sys", "proc", "run", "tmp", "boot", "etc", "usr", "usr/bin", "usr/lib",
        "usr/lib/systemd", "var", "var/log", "var/cache", "var/tmp", "var/lib", "var/lib/dbus")}
    for name in names:
        body = name.encode("ascii") if name != "usr/lib/hexgenie/read-me" else b""
        mode = 0o555 if name == PARSER else 0o444
        overlay[name] = (mode, memoryview(body), sha(body))
        tree[name] = Entry(0o100000 | mode, body)
        parts = name.split("/")
        for i in range(1, len(parts)):
            d = "/".join(parts[:i])
            private = d.startswith(("usr/lib/hexgenie", "usr/libexec/hexgenie-product", "usr/share/hexgenie-"))
            tree.setdefault(d, Entry(0o40555 if private else 0o40755, links=2))
    tree.update({
        "init": Entry(0o120777, b"/lib/systemd/systemd"), "lib": Entry(0o120777, b"usr/lib"),
        "dev/console": Entry(0o20600, device=(5, 1)), "dev/null": Entry(0o20666, device=(1, 3)),
        "etc/passwd": Entry(data=b"root:x:0:0::/root:/bin/sh\n"),
        "etc/shadow": Entry(0o100640, b"root:!*:1:0:::::\ndaemon:!!:0:\n", gid=42),
        "etc/machine-id": Entry(0o100444), "var/lib/dbus/machine-id": Entry(0o120777, b"/etc/machine-id"),
        KNAME: Entry(0o100600, KERNEL), DNAME: Entry(0o100755, SYSTEMD),
        "usr/bin/link-a": Entry(group="a", links=2), "usr/bin/link-b": Entry(group="b", links=2),
        "usr/bin/link-c": Entry(group="a", links=2, data=b"one"),
        "usr/bin/link-d": Entry(group="b", links=2, data=b"two"),
        "usr/bin/utility": Entry(0o104755, data=b"ordinary package setuid file"),
        "usr/bin/large": Entry(data=b"01234567" * (85 << 10)),
        "etc/unresolved": Entry(0o120777, b"/unknown-but-never-followed"),
    })
    return tree, overlay


def encode(tree):
    """A deliberately independent small serializer for testing the reader."""
    data, positions, inodes = bytearray(), {}, {}
    for name in sorted(tree, key=lambda n: [] if n == "." else n.split("/")):
        entry = tree[name]
        positions[name] = len(data)
        ino = inodes.setdefault((entry.group, "" if entry.group else name), len(inodes) + 1)
        filename = name.encode("utf8") + b"\0"
        fields = [ino, entry.mode, entry.uid, entry.gid, entry.links, entry.mtime, len(entry.data),
                  0, 0, *entry.device, len(filename), 0]
        data.extend(("070701" + "".join(f"{n:08X}" for n in fields)).encode("ascii") + filename)
        data.extend(bytes(-len(data) % 4))
        data.extend(entry.data)
        data.extend(bytes(-len(data) % 4))
    data.extend(TRAILER)
    return bytes(data), positions


def wrap(data):
    # zlib writes a host-dependent OS byte. Match Builder8's fixed Linux
    # gzip header on every test host without relaxing the archive verifier.
    packed = zlib.compress(data, 6, 31)
    return packed[:9] + b"\x03" + packed[10:]


def receipt(raw, count, packed=None, kernel=KERNEL, disk=SMALL_DISK):
    if packed is None:
        packed = wrap(raw)
    media = kernel + packed
    whole = sha256(media)
    left = disk - len(media)
    assert left > 0
    while left:
        n = min(left, 1 << 20)
        whole.update(bytes(n))
        left -= n
    return dict(kernel_bytes=len(kernel), kernel_sha256=sha(kernel), initrd_bytes=len(packed),
                initrd_sha256=sha(packed), newc_bytes=len(raw), newc_sha256=sha(raw), entries=count,
                verified_bytes=len(raw), media_sha256=sha(media), disk_sha256=whole.hexdigest())


class Bounded(BytesIO):
    def read(self, n=-1):
        if n < 0 or n > inv.CHUNK:
            raise AssertionError("unbounded input read")
        return super().read(n)


class Verification(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tree, cls.overlay = fixture()
        cls.raw, cls.positions = encode(cls.tree)
        cls.gzip = wrap(cls.raw)
        cls.record = receipt(cls.raw, len(cls.tree), cls.gzip)

    def run_check(self, *, tree=None, raw=None, packed=None, kernel=KERNEL, changes=None,
                  overlay=None, disk=SMALL_DISK, count=None):
        if tree is not None:
            raw, _ = encode(tree)
        if raw is None:
            raw = self.raw
        if packed is None:
            packed = wrap(raw)
        entries = count if count is not None else len(tree if tree is not None else self.tree)
        record = receipt(raw, entries, packed, kernel, disk)
        if changes:
            record.update(changes)

        @contextmanager
        def contents(path, length):
            blob = {KPATH: kernel, ZPATH: packed}[path]
            if len(blob) != length:
                raise ValueError("file size changed")
            with Bounded(blob) as file:
                yield file

        with patch.object(inv, "KERNEL", (KNAME.encode(), len(kernel), sha(kernel))), \
             patch.object(inv, "SYSTEMD", (len(SYSTEMD), sha(SYSTEMD))), \
             patch.object(inv, "DISK", disk), patch.object(inv, "regular", contents):
            return inv.check(KPATH, ZPATH, record, self.overlay if overlay is None else overlay)

    def reject_entry(self, key, **changes):
        tree = dict(self.tree)
        tree[key] = replace(tree.get(key, Entry()), **changes)
        with self.subTest(key=key, fields=list(changes)), self.assertRaises(ValueError):
            self.run_check(tree=tree)

    def test_exact_summary_and_real_disk_extent(self):
        self.assertEqual(inv.DISK, 512 << 20)
        result = self.run_check(disk=inv.DISK)
        self.assertEqual(result["overlay_files"], 781)
        self.assertEqual(result["entries"], len(self.tree))
        self.assertEqual(result["checked_bytes"], len(self.raw))
        self.assertEqual(result["static"], "PASS")
        rows = [[name, mode, len(body), h] for name, (mode, body, h) in sorted(self.overlay.items())]
        self.assertEqual(result["overlay_index_sha256"], sha(json.dumps(rows, separators=(",", ":")).encode()))
        for key in ("media_sha256", "kernel_sha256", "initrd_sha256", "newc_sha256"):
            self.assertEqual(result[key], self.record[key])
        self.assertNotIn("/", json.dumps(result))

    def test_bounded_inflate_under_many_block_sizes(self):
        for n in (1024, 4097, 32768):
            with patch.object(inv, "CHUNK", n):
                self.assertEqual(self.run_check()["static"], "PASS")

    def test_transfer_limits_and_all_digests(self):
        for key in self.record:
            value = "f" * 64 if key.endswith("sha256") else self.record[key] + 1
            with self.subTest(key=key), self.assertRaises(ValueError):
                self.run_check(changes={key: value})
        for key, bad in (("kernel_bytes", True), ("entries", 200001), ("entries", 0), ("entries", 850.0),
                         ("initrd_bytes", 480 << 20), ("verified_bytes", 1 << 30),
                         ("kernel_bytes", 32 << 20), ("newc_sha256", "A" * 64), ("extra", True)):
            with self.subTest(key=key), self.assertRaises(ValueError):
                self.run_check(changes={key: bad})
        with self.assertRaises(ValueError):
            inv.dimensions(self.record)  # fake kernel must never pass the production pin

    def test_declared_uncompressed_bound_and_gzip_attacks(self):
        changed = self.gzip[:4] + b"\x01" + self.gzip[5:]
        for bad in (self.gzip[:-2], self.gzip + b"suffix", self.gzip + self.gzip,
                    changed, self.gzip[:-8] + bytes(8), b"corrupt" + self.gzip[7:]):
            with self.assertRaises(ValueError):
                self.run_check(packed=bad)
        with self.assertRaises(ValueError):
            self.run_check(changes={"verified_bytes": 128 << 10, "newc_bytes": 128 << 10})

    def test_separate_kernel_and_embedded_systemd(self):
        for start in (0x1FE, 0x202):
            bad = bytearray(KERNEL)
            bad[start] ^= 1
            with self.assertRaises(ValueError):
                self.run_check(kernel=bytes(bad))
        self.reject_entry(KNAME, data=bytes(len(KERNEL)))
        self.reject_entry(DNAME, data=bytes(len(SYSTEMD)))
        self.reject_entry(DNAME, mode=0o100644)
        self.reject_entry(DNAME, mode=0o100777)
        self.reject_entry(DNAME, uid=1000)
        self.reject_entry("lib", data=b"usr/lib64")
        self.reject_entry("init", data=b"/usr/lib/systemd/systemd")
        self.reject_entry("init", mtime=1)
        self.reject_entry("etc/initrd-release", data=b"initrd")
        tree = dict(self.tree)
        tree["lib"] = tree["lib/systemd"] = Entry(0o40755, links=2)
        tree["lib/systemd/systemd"] = tree.pop(DNAME)
        self.assertEqual(self.run_check(tree=tree)["static"], "PASS")


    def test_newc_fields_padding_names_and_exact_trailer(self):
        # Every altered archive gets a freshly computed outer transfer record.
        pos = self.positions[PARSER]
        for field, value in ((0, 0), (7, 1), (8, 42), (9, 5), (10, 3), (11, 4097), (12, 1)):
            start = pos + 6 + field * 8
            bad = self.raw[:start] + f"{value:08X}".encode() + self.raw[start + 8:]
            with self.subTest(field=field), self.assertRaises(ValueError):
                self.run_check(raw=bad)
        indices = [0, 6, pos + 110, pos + 110 + len(PARSER), len(self.raw) - 1, len(self.raw) - len(TRAILER) + 21]
        indices += [self.positions["init"] + 110 + 5, self.positions["usr/bin/link-d"] - 1]
        for offset in indices:
            bad = bytearray(self.raw)
            bad[offset] = 0xff
            with self.subTest(offset=offset), self.assertRaises(ValueError):
                self.run_check(raw=bytes(bad))
        for raw in (self.raw[:-len(TRAILER)], self.raw + b"junk", self.raw + TRAILER):
            with self.assertRaises(ValueError):
                self.run_check(raw=raw)

    def test_components_parent_order_and_collision(self):
        for path in ("etc/../file", "etc/./file", "/absolute", "etc//file", "etc/a\nb",
                     "etc/\x7f", "etc/t\x00est", "etc/" + "a" * 256, "etc/unknown/child",
                     "etc/passwd/child", "etc/unresolved/child", "TRAILER!!!", "a/" * 64 + "end"):
            self.reject_entry(path, data=b"body")
        # Two equal-length paths are substituted without changing metadata.
        for change in (b"usr/bin/link-a", b"usr/bin/link-z"):
            bad = self.raw.replace(b"usr/bin/link-b\0", change + b"\0", 1)
            with self.assertRaises(ValueError):
                self.run_check(raw=bad)
        self.reject_entry("usr/lib", mode=0o120777, data=b"somewhere", links=1)
        self.reject_entry("etc", mode=0o40777)

    def test_pruned_directories_and_exact_device_set(self):
        for key in ("dev", "sys", "proc", "run", "tmp", "var/log", "var/tmp", "var/cache"):
            self.reject_entry(key + "/leak", data=b"unsafe")
        for key in ("run", "tmp", "proc", "sys", "dev/console", "dev/null", "init", DNAME, KNAME):
            tree = dict(self.tree)
            del tree[key]
            with self.subTest(missing=key), self.assertRaises(ValueError):
                self.run_check(tree=tree)
        for mode in (0o10600, 0o20600, 0o60600, 0o140600, 0o1000000):
            self.reject_entry("etc/invalid", mode=mode)
        self.reject_entry("dev/console", device=(5, 0))
        self.reject_entry("dev/null", uid=1)
        self.reject_entry("dev/null", mode=0o100666)
        self.reject_entry("dev/null", data=b"x")

    def test_ordered_hardlinks_require_final_body_and_identical_metadata(self):
        self.reject_entry("usr/bin/link-a", data=b"early body")
        for field in ("mtime", "uid", "gid", "links"):
            self.reject_entry("usr/bin/link-c", **{field: 3})
        self.reject_entry("usr/bin/link-a", links=1)
        self.reject_entry("usr/bin/link-d", group="other")
        self.reject_entry("etc/shadow", links=2, group="unresolved")
        tree = {**self.tree, "usr/bin/link-c": Entry(group="a", links=2)}
        self.assertEqual(self.run_check(tree=tree)["static"], "PASS")

    def test_projection_are_exact_immutable_regular_files(self):
        for change in (dict(uid=1), dict(gid=1), dict(mode=0o100755), dict(mode=0o100444),
                       dict(mode=0o120777), dict(data=b"x" * len(PARSER)), dict(data=b"")):
            self.reject_entry(PARSER, **change)
        self.reject_entry("usr/lib/hexgenie", mode=0o40755)
        self.reject_entry("usr/lib/hexgenie/extra", data=b"unexpected")
        self.reject_entry("usr/share/applications/hexgenie-copy.desktop", data=b"unexpected")
        self.reject_entry("etc/apparmor.d/hexgenie-emitter", mode=0o100666)
        missing = dict(self.tree)
        del missing["usr/lib/hexgenie/note-1"]
        with self.assertRaises(ValueError):
            self.run_check(tree=missing)

    def test_invalid_overlay_inputs_rejected_before_streaming(self):
        mode, data, digest = self.overlay[PARSER]
        for record in ((0o444, data, digest), (mode, b"", digest), (mode, data, "f" * 64),
                       (mode, bytearray(data), digest), (mode, memoryview(bytearray(data)), digest),
                       (mode, data[::2], digest), (mode, data), [mode, data, digest]):
            with self.assertRaises(ValueError):
                inv.projection({**self.overlay, PARSER: record})
        for name in ("etc/passwd", "/abs", "usr/lib/hexgenie/../foo", "usr/lib/hexgenie/read-me/child"):
            with self.assertRaises(ValueError):
                inv.projection({**self.overlay, name: (0o444, b"", sha(b""))})
        incomplete = dict(self.overlay)
        del incomplete[PARSER]
        with self.assertRaises(ValueError):
            inv.projection(incomplete)

    def test_credentials_and_machine_identifiers_cannot_be_exported(self):
        for key in ("etc/shadow", "etc/shadow-", "etc/gshadow", "etc/gshadow-", "etc/passwd", "etc/passwd-"):
            for content in (b"root::bad\n", b"daemon:$6$example:bad\n", b"invalid\n"):
                self.reject_entry(key, data=content)
        self.reject_entry("etc/shadow", data=b"*" * (inv.MIB + 1))
        for name in ("etc/machine-id", "var/lib/dbus/machine-id"):
            self.reject_entry(name, mode=0o100444, data=b"1" * 32 + b"\n")
        self.reject_entry("var/lib/dbus/machine-id", data=b"/tmp/identity")
        for name in ("etc/id_ed25519", "etc/ssh_host_ecdsa_key", "etc/.gnupg", "etc/.ssh", "etc/login_history",
                     "etc/.pgpass", "etc/authorized_keys2", "etc/credential.secret", "etc/random-seed",
                     "etc/.git-credentials", "etc/.netrc", "etc/id_rsa"):
            self.reject_entry(name, data=b"private")
        for path in (b"etc/ssl/private/key", b"var/lib/systemd/credential.secret/x", b"usr/lib/.ssh/id"):
            with self.assertRaises(ValueError):
                inv.path_parts(path, False)

    def test_regular_descriptor_and_input_failure_contract(self):
        here = Path(__file__).resolve()
        size = here.stat().st_size
        with inv.regular(here, size) as source:
            self.assertEqual(source.read(3), b'"""')
        for path, extent in ((here, size + 1), (here.parent, size), (Path("../not-an-input"), size)):
            with self.assertRaises(ValueError):
                with inv.regular(path, extent):
                    self.fail("opened a disallowed input")
        with patch.object(inv, "KERNEL", (KNAME.encode(), len(KERNEL), sha(KERNEL))):
            # No caller-provided file is opened if the metadata is invalid.
            with self.assertRaises(ValueError):
                inv.check(here.parent / "missing-kernel", here, self.record, self.overlay)


if __name__ == "__main__":
    unittest.main()
