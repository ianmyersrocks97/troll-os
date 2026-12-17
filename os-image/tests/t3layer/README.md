# Private T3 RAM layer

This stdlib-only module builds and independently checks an additional Linux initramfs frame for a later private guest test. Import has no application or file access. The caller supplies the original reviewed T3 0.1.16 linux-x64 archive, exact approved probe and unit bytes, and a disposable binary stream. The module never starts an application, runs an archive member, mounts a filesystem, installs software, enables a unit, calls a service or extracts a file to disk. The compressed layer itself contains the private app. Keep it in memory and out of the repository. This check gives no launch, license or distribution clearance.

## Interface

Use Python with `-IB`. Both calls are synchronous. They leave the caller's stream open and return matching dictionaries on success.

```python
from io import BytesIO
from pathlib import Path
import layer

# archive_path, probe_bytes and unit_bytes are already selected and pinned by the caller.
with BytesIO() as memory:
    offset = memory.tell()
    built = layer.build(memory, Path(archive_path), probe_bytes, unit_bytes)
    memory.seek(offset)
    verified = layer.verify(memory, probe_bytes, unit_bytes)
    if verified != built:
        raise ValueError("Layer evidence changed")
```

- `archive` must be an absolute local path named `wsl-runtime.tar.gz`. A link, reparse point, aliased file, incorrect size or incorrect digest fails the input check.
- `probe` and `unit` must be nonempty bytes objects up to 1 MiB and 64 KiB respectively. The module checks their exact bytes on readback. The caller owns their content approval and pinning.
- Use an empty stream for a standalone layer. To append to an existing RAM stream, position it at EOF and save that offset before calling `build`. The writer adds zero to three leading NUL bytes so the gzip header is four-byte aligned, emits one gzip member and adds the minimum trailing NULs to align the next frame. A stream without `tell()` must already begin on a four-byte boundary.
- Seek to that same saved offset for `verify`. It reads the last layer through EOF and rejects further frames or bytes. A sliced standalone copy of a layer with leading alignment bytes must first skip those leading bytes, or supply the original offset in the stream. Its wire evidence includes whichever alignment bytes are actually in scope.
- Use only a disposable destination. A late read, validation or output failure can leave an incomplete stream. Discard it on **any** exception or unequal evidence. The caller must check the preceding root independently, including that required parents are real directories and the new destinations are unused.
- `size` and `sha256` cover the appended bytes including alignment. `gzip_size` and `gzip_sha256` exclude alignment. `cpio_size` and `cpio_sha256` cover the uncompressed record stream through its aligned trailer. The evidence also identifies both padding lengths, counts, payload bytes, input and index pins, and companion digests. During independent verification, archive identity denotes the reviewed index's source. Readback does not reopen the original archive or attest the earlier root.

## Layout and checks

| Guest destination | Contents | Mode |
|---|---|---|
| `/opt/hexgenie-t3` | All 4,698 indexed entries, replacing the original top directory | Directories 0555, original executable files 0555, other files 0444 |
| `/usr/lib/hexgenie-t3` | New directory | 0555 |
| `/usr/lib/hexgenie-t3/probe.py` | Caller-supplied probe | 0444 |
| `/etc/systemd/system/hexgenie-t3.service` | Caller-supplied unit | 0444 |

The layer has 287 directories and 4,414 regular files, including 41 executables. Every entry has owner and group zero, one link, a unique consecutive inode, timestamp zero and zero device fields. All names are relative in the cpio. The layer contains no entries for `/opt`, `/usr`, `/usr/lib`, `/etc`, `/etc/systemd` or `/etc/systemd/system`. There are no links, special files or activation records.

The builder checks the pinned sibling verifier source, catalog and index, authenticates the original 199,321,355 compressed bytes before emitting a header, then rechecks them as the tar is streamed. It uses the package verifier's bounded tar reader, name and header checks, stream hash and canonical index encoding. Every actual file is hashed against its exact indexed name, type, source mode and size. App files are never held whole. The original compressed SHA-256 is `f1ba7ef3a640126cfdffd328e2ddbc3d634aa251189889f10b2242a481d413ca`. The sorted index SHA-256 is `8ea6e15547b74b9eee75cde106e7f9f1dde7252d2a99d4dcd016afc280b87cd1`. An independent stdlib tar scan also established the physical order of the names. Its SHA-256 covers each full ASCII member name followed by LF, omitting trailing directory slashes and GNU extension records.

The verifier parses uppercase `070701` headers and validates every field, path, payload, alignment byte and the exact `TRAILER!!!` record without invoking the writer. It checks immutable modes **before** restoring the owner-write bit solely in the virtual source-index rows. It compares the reconstructed index and physical order to their pins. Compressed data is bounded to 256 MiB and raw newc to 576 MiB. The reader limits each inflation step, checks gzip CRC and length, and recompresses the raw stream separately to catch otherwise ignored DEFLATE bits or alternate encodings. Compression uses raw zlib level 1 with fixed gzip metadata. Consumers should recheck determinism if zlib changes.

## Offline tests

From the repository root, the ordinary suite uses synthetic archives and reviewed metadata. The final test requires the explicit `--archive` argument. It uses `BytesIO` and two inert comment strings, and releases the buffer on completion.

```powershell
$python = 'D:/Plans/hexGenieOS/runtime/python-no-build-s0-02-fix/Scripts/python.exe'
$test = 'os-image/tests/t3layer/test_layer.py'
& $python -IB -S $test -v
$archive = Join-Path $env:LOCALAPPDATA 'Programs/t3code/resources/wsl-runtime.tar.gz'
& $python -IB -S $test --archive $archive -v
# For the WSL check, supply the same installed archive's absolute /mnt/c path.
$guestTest = '/mnt/d/hive-work/genesis-1217/os-image/tests/t3layer/test_layer.py'
$guestArchive = '/mnt/c/' + $archive.Substring(3).Replace('\','/')
wsl.exe -d hexgenie -u hexgenie --exec /usr/bin/python3 -IB -S $guestTest --archive $guestArchive -v
```

The negative cases cover unexpected names, owner-writable and privileged modes, wrong order and hashes, duplicate and missing members, changed companion data, truncated records, extra frames, alternate compression, byte caps, short writes and a stream that lies about advancing. The append checks cover all four possible starting offsets and end-padding lengths.

On 17 December 2026 all 17 tests passed in both Windows Python 3.11.9 with zlib 1.3.1 and WSL Python 3.12.3 with zlib 1.3. Both produced the following figures for `b"# inert test fixture\n"` and `b"# inert test unit\n"`. Replacing the placeholders changes the layer's identity.

| Measurement | Replayed value |
|---|---|
| App payload only | 538,983,982 bytes |
| Raw newc | 539,816,632 bytes |
| Raw newc SHA-256 | `07b75132c9f88819a1ab101a5c687c845408e85a4211125dfe8349a935532083` |
| Gzip member | 218,448,618 bytes |
| Standalone alignment | 0 bytes before and 2 after |
| Aligned layer | 218,448,620 bytes |
| Aligned SHA-256 | `f457d65ee0c311283b985c8ceb09ba91d945ae837e83f569b5795035f62432c6` |
