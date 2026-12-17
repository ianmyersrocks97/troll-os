# Builder8 archive: kernel + newc initrd exporter

`archive.py` adds `b8_archive(root, plan, stream)` to the builder7 guest namespace (ASCII only, every new name is
`b8_`/`B8`, plus the imports `struct` and `zlib`; a test proves no builder7 name is rebound). Read-only on `root`.
It never opens a device, mounts, mknods, execs, or touches the network.

## Interface

`b8_archive(root, plan, stream) -> dict`

- `root`: absolute `pathlib.Path` of the verified chroot (no mounts; a different `st_dev` anywhere is an error).
- `plan`: `plan['kernel']` (matches `[0-9][0-9A-Za-z.+~_-]{0,63}`) and
  `plan['payload']['/boot/vmlinuz-'+kernel]['sha256']` (64 lowercase hex; optional `size` must match).
- `stream`: caller-owned, writable, seekable. Short writes are handled; a write that returns 0/None is an error.

Layout written: `seek(0)`, kernel bytes, then the gzip stream immediately (no header, no padding). Nothing is
read back, closed, truncated or fsynced; `flush()` is called if present and `tell()` is checked if present.
Total bytes written = `kernel_bytes + initrd_bytes` < 32 MiB + 480 MiB, so a 512 MiB pre-zeroed sink always fits.

Return (exactly these keys): `kernel_bytes`, `kernel_sha256`, `initrd_bytes` (compressed file), `initrd_sha256`,
`newc_bytes`, `newc_sha256` (uncompressed, including trailer), `entries` (cpio members excluding `TRAILER!!!`,
including `.`, `init`, and the two device nodes). All hashes lowercase hex.

Failure: `B8Error` (a `ValueError`; message is a short fixed code, `.detail` has the path). All policy and size
limits are decided in a scan before the first write, so those failures leave the sink untouched. Failures during
streaming (limit, drift, sink error) leave the sink content undefined: discard it, do not reuse.

## Limits

newc < 1 GiB, gzip < 480 MiB (enforced while writing), kernel 0 < size < 32 MiB, at most 200000 entries,
depth < 64, path < 4096 bytes, name <= 255 bytes (valid UTF-8, no control characters).

## What is exported

- Whole root in sorted order (parents first), `.` first. Type, mode (with setuid/setgid/sticky), uid, gid, mtime
  (clamped to 32 bits) come from `lstat`. Nothing is rewritten, so ownership is exactly what the root has.
- Symlinks (including directory symlinks and dangling ones) are archived as links and never followed or resolved.
- Hardlinks: regular files sharing `(st_dev, st_ino)` get one cpio inode and `nlink` = number of links present in
  the archive; the data rides the last link, earlier links have size 0 (the Linux initramfs convention).
- Sparse files are read as dense logical bytes; the size budget bounds them.
- `/dev`, `/sys`, `/proc`, `/run`, `/tmp` must be real directories and are archived empty. So are `/var/log`,
  `/var/cache` and `/var/tmp` when present (logs, package caches, scratch). Only two nodes are synthesized in
  `/dev`: `console` (char 5,1, 0600) and `null` (char 1,3, 0666), both root. Nothing from the root's own `/dev`
  is read.
- `/init` is an explicit symlink to `/lib/systemd/systemd`. A pre-existing `init` is an error, and so is a missing
  executable systemd (`usr/lib/systemd/systemd` when `lib -> usr/lib`, else `lib/systemd/systemd`).
- The kernel is exported once raw and also stays in the archive under `/boot`; both copies must match the plan hash,
  and the image must carry the x86 boot signature (`55 AA` at 0x1FE, `HdrS` at 0x202).

## Rejected (fail closed, not silently dropped)

Fifos, sockets, device nodes and any other special file outside `/dev`; mount crossings; secret names anywhere
(`random-seed`, `credential.secret`, `ssh_host_*` private keys, `id_*`, `authorized_keys*`, `.netrc`,
`.git-credentials`, `.pgpass`, `*_history`, any `.ssh`/`.gnupg`, anything under `etc/ssl/private/` or
`var/lib/systemd/credential*`); password hashes or empty passwords in `etc/{passwd,shadow,gshadow}` (and `-`
backups); a non-empty machine-id (`etc/machine-id`, `var/lib/dbus/machine-id` must be empty or `uninitialized`);
files that change identity, size or mtime between scan and read, or grow/shrink while read.

## Determinism

No clock, no randomness: two runs over an unchanged root give identical bytes. The gzip frame is written by hand
(mtime 0, OS byte 3) so output does not depend on the platform's zlib OS code. Inode numbers are assigned in
archive order. File mtimes are kept (Python `.pyc` validity), so the hashes change when the root's mtimes change.

## Tests

`test_archive.py` (stdlib `unittest`): builds dummy roots under a temp dir, feeds `BytesIO` sinks, and checks the
result with an independent strict newc parser plus a kernel-style unpacker (hardlink and trailer rules), and
`gzip.decompress` for the frame. Cases: layout, hashes, tree equality with the source, /init and nodes, modes and
links, hardlinks, symlink escape, determinism, short writes, ownership retention (patched `B8_LSTAT`), all
limits and their exact edge, tiny sink, bad sinks, bad plans, kernel hash/signature/symlink, secrets,
credentials, fifo and socket, device and mount via patched `B8_LSTAT`, odd names, races, field overflow, and
parser self-checks.

- Windows pinned Python (`python.exe -IB`): only the constants test runs; the other 36 skip (no POSIX modes/links).
- WSL `hexgenie`, ordinary user: `/usr/bin/python3 -IB -S test_archive.py`, 37 tests, all run.

Not verified: the real kernel unpacking this archive, real `cpio`/`gunzip` tools, a real Debian root (no secret
or machine-id observed in one), and wall time/RAM at the 1 GiB bound.
