"""Verify the sole observed Ubuntu library change without modifying WSL."""
import ctypes
import io
from pathlib import Path
import re
import subprocess
import tarfile

from evidence import need, pin, sha

LIBRARY = Path("/usr/lib/x86_64-linux-gnu/libbpf.so.1.3.0")
OLD = "0e9998e17e38d78e5ce953f89a5e6a7c8b457d3e1bfe71e3ec5a1cfb05bbd1c3"
NEW = "d0671e9adc6b6c74669a23a2242dae8011c711254ec46d4410a8aa82e21fcb0a"
DEB = "libbpf1_1.3.0-2ubuntu0.1_amd64.deb"
PACKAGE = "1c0677a80d29c4b7c0a3c6904893bac922f60d1e4cc0d731024b4722a8d9d30b"
SIGNER = "F6ECB3762474EDA9D21B7022871920D1991BC93C"
LISTS = Path("/var/lib/apt/lists")
STEM = "security.ubuntu.com_ubuntu_dists_noble-security_"
RING = Path("/usr/share/keyrings/ubuntu-archive-keyring.gpg")
ZSTD = Path("/usr/lib/x86_64-linux-gnu/libzstd.so.1.5.5")


def library_member(data):
    """Read the pinned ar in memory. No package entry or script is executed."""
    need(len(data) == 165934 and sha(data) == PACKAGE and data[:8] == b"!<arch>\n", "libbpf archive")
    stream = io.BytesIO(data[8:])
    sections = {}
    while header := stream.read(60):
        name = header[:16].strip().rstrip(b"/")
        size = int(header[48:58])
        need(len(header) == 60 and header.endswith(b"\x60\n") and 0 < size <= len(data)
             and name not in sections, "ar member")
        sections[name] = stream.read(size)
        need(len(sections[name]) == size, "ar length")
        if size % 2:
            stream.read(1)
    need(sections[b"debian-binary"] == b"2.0\n", "Debian format")
    if b"data.tar.zst" in sections:
        # This exact shared library is independently pinned by W14-GUEST/host.json.
        pin(ZSTD, "05321a36c964ac042689b635bb13a90d4cc550c4d4cef8d099f8f3a413333114")
        zstd = ctypes.CDLL(str(ZSTD)).ZSTD_decompress
        zstd.argtypes = (ctypes.c_void_p, ctypes.c_size_t, ctypes.c_void_p, ctypes.c_size_t)
        zstd.restype = ctypes.c_size_t
        out = ctypes.create_string_buffer(2 << 20)
        source = sections[b"data.tar.zst"]
        count = zstd(out, len(out), source, len(source))
        need(0 < count <= len(out), "bounded zstd")
        blob = out.raw[:count]
    else:
        blob = sections[b"data.tar.xz"]
    with tarfile.open(fileobj=io.BytesIO(blob), mode="r:*") as archive:
        hits = [m for m in archive if m.name.removeprefix("./") == LIBRARY.as_posix()[1:]]
        need(len(hits) == 1 and hits[0].isreg() and hits[0].size == 387728, "libbpf member")
        return archive.extractfile(hits[0]).read()


def verify(archive, gpgv, env):
    """Any difference other than this authenticated update remains a hard failure."""
    release = LISTS / (STEM + "InRelease")
    index = LISTS / (STEM + "main_binary-amd64_Packages")
    pin(RING, "80a36b0a6de2f69f49d2df75ef473ccde121e9e190b9ea01d20a4f63778d5c31")
    pin(release, "ec6be29b1c41304a09dfd82ec2090c74bcba6b277536dc259fbce96073a81599")
    pin(index, "c61241d6459fb95ef2b8a8b1ad309ee2a7b88fbff7df69d15672bb1b67204e87", 7119322)
    signed = release.read_bytes()
    result = subprocess.run([gpgv, "--status-fd", "1", "--keyring", RING, "-"], env=env,
                            input=signed, capture_output=True, timeout=15, check=True)
    need(re.findall(rb"(?m)^\[GNUPG:\] VALIDSIG ([0-9A-F]+) ", result.stdout) == [SIGNER.encode()]
         and b"\nOrigin: Ubuntu\n" in signed and b"\nSuite: noble-security\n" in signed, "noble signature")
    records = index.read_bytes()
    row = re.findall(rb"(?m)^ ([a-f0-9]{64}) +(\d+) main/binary-amd64/Packages$", signed.split(b"SHA256:\n")[1])
    need(row == [(sha(records).encode(), str(len(records)).encode())], "noble index")
    entries = [s for s in records.split(b"\n\n") if s.startswith(b"Package: libbpf1\n")]
    need(len(entries) == 1 and dict(re.findall(rb"(?m)^(Version|Architecture|Size|SHA256|Filename): (\S+)$",
         entries[0])) == {b"Version": b"1:1.3.0-2ubuntu0.1", b"Architecture": b"amd64", b"Size": b"165934",
                         b"Filename": b"pool/main/libb/libbpf/" + DEB.encode(), b"SHA256": PACKAGE.encode()},
         "noble package")
    pin(archive, PACKAGE, 165934)
    pin(LIBRARY, NEW, 387728)
    need(library_member(archive.read_bytes()) == LIBRARY.read_bytes(), "installed library differs from archive")
    return dict(library=str(LIBRARY), old=OLD, current=NEW, package=DEB, package_sha256=PACKAGE,
                release_sha256=sha(signed), packages_sha256=sha(records), signer=SIGNER)
