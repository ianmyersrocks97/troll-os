"""Fedora 44 guest only. Verify pinned signed packages before reading allowlisted files."""
from pathlib import Path
import hashlib
import io
import os
import re
import stat
import struct
import subprocess
import tempfile


def need(ok, what):
    if not ok:
        raise ValueError(what)


def verify(path, digest):
    need(os.geteuid() == 1000 and 'VERSION_ID=44' in Path('/etc/os-release').read_text(), 'guest')
    need([p.name for p in Path('/sys/class/net').iterdir()] == ['lo'], 'network')
    need(path.is_file() and path.resolve() == path.absolute() and path.stat().st_size <= 32000000, 'RPM path')
    data = path.read_bytes()
    need(hashlib.sha256(data).hexdigest() == digest, 'RPM pin')
    key = Path('/etc/pki/rpm-gpg/RPM-GPG-KEY-fedora-44-primary')
    need(key.is_file() and key.stat().st_uid == 0, 'RPM key')
    with tempfile.TemporaryDirectory(dir=Path.cwd()) as db:
        def rpm(*cmd):
            p = subprocess.run(['/usr/bin/rpmkeys','--dbpath',db,*cmd], capture_output=True, timeout=10,
                               env={'PATH':'/usr/bin:/bin', 'HOME':db, 'LANG':'C', 'LC_ALL':'C'})
            need(p.returncode == 0, 'RPM signature command')
            return p.stdout + p.stderr
        rpm('--import', str(key))
        result = rpm('--checksig', '--verbose', str(path.absolute()))
        need(re.search(rb'(?im)signature[^\n]*:\s*OK\b', result) and
             not re.search(rb'(?i)NOKEY|NOT OK|BAD|NOTTRUSTED|UNTRUSTED|FAILED', result), 'RPM signature')
    need(path.read_bytes() == data, 'RPM changed')
    return data


def entries(stream):
    # newc entries are aligned to 4 bytes. Names are data, never filesystem paths.
    def take(n):
        need(0 <= n <= 128 << 20 and stream.tell() + n <= 256 << 20, 'archive bound')
        data = stream.read(n)
        need(len(data) == n, 'truncated member')
        return data
    for _ in range(50000):
        h = take(110)
        need(h[:6] in (b'070701', b'070702'), 'newc')
        raw = [int(h[i:i+8],16) for i in range(6,110,8)]
        size, length = raw[6], raw[11]
        need(1 <= length <= 4096, 'path length')
        name = take(length)
        need(name.endswith(b'\0') and b'\0' not in name[:-1], 'path encoding')
        name = name[:-1].decode().removeprefix('./')
        take(-stream.tell() % 4)
        if name == 'TRAILER!!!':
            return
        need(not name.startswith('/') and '..' not in name.split('/'), 'path traversal')
        content = take(size)
        take(-stream.tell() % 4)
        if stat.S_ISREG(raw[1]) and content:
            yield name, content
    raise ValueError('too many entries')


def files(path, digest):
    """Yield regular, nonempty files. Select explicit names. Never run scriptlets."""
    data = verify(Path(path), digest)
    from compression import zstd
    need(data[:4] == bytes.fromhex('edabeedb'), 'RPM lead')
    i = 96
    for stage in range(2):
        need(data[i:i+4] == bytes.fromhex('8eade801'), 'RPM header')
        n,s = struct.unpack_from('>II', data, i+8)
        i += 16+n*16+s
        if not stage:
            i = (i+7)//8*8
        need(i < len(data), 'RPM header bound')
    need(data[i:i+4] == bytes.fromhex('28b52ffd'), 'zstd expected')
    with zstd.ZstdFile(io.BytesIO(data[i:]), 'rb') as f:
        yield from entries(f)

