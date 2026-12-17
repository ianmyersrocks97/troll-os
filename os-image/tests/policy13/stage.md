# Debian 13 AppArmor parser supplement

The offline checks passed for two independently constructed USTAR files under `D:/hive-work/genesis-checks-1217/policy13/`. Both `policy-a.tar` and `policy-b.tar` contain 1,679,360 bytes with SHA-256 `4601a16bb8e4fc997bfca8af18274df442993572846002f88e680822ec2cbf5b`. The checks cover static inputs and linkage. Installation, a kernel policy load and an observed denial in the guest remain separate tests.

| Member | Mode | Bytes | SHA-256 |
| --- | --- | ---: | --- |
| `image/usr/sbin/apparmor_parser` | 0555 | 1,671,072 | `4a7dda265275dd26cd8d771b54d78c2958c842933fc698286581d4230811386d` |
| `image/usr/share/doc/apparmor/copyright` | 0444 | 6,065 | `52b7cf37d674ca47296cf6270a95ecda0ecbef976cc090d702acbd741e36b3b4` |

Both members are regular files in sorted order. Ownership is root, timestamps are zero, owner names are empty and padding is canonical. The supplement omits libraries already supplied by the target, boot hooks, service units, configuration, cache files, profiles, abstractions, ABI snippets, package scripts and links. It carries no authority to load a profile. Do not execute the parser or extract the archive on the host.

## Verify without network access

From `D:/hive-work/genesis-1217`, run the checks in the dedicated unprivileged WSL environment.

```powershell
$here = '/mnt/d/hive-work/genesis-1217/os-image/tests/policy13'
wsl.exe -d hexgenie -u hexgenie --exec /usr/bin/python3 -IB -S "$here/stage.py" --verify a
wsl.exe -d hexgenie -u hexgenie --exec /usr/bin/python3 -IB -S "$here/stage.py" --verify b
wsl.exe -d hexgenie -u hexgenie --exec /usr/bin/python3 -IB -S "$here/test_stage.py" -v
```

`verify()` checks slot A. `verify("b")` checks slot B. Both require the fixed checkout, original signed W14 files, pinned verifier and keyring, local read-only `.deb` and target archive. The returned mapping includes `static`, `package`, `media_bytes`, `media_sha256`, `entries`, `linkage`, `expires`, `installed` and `guest_enforcement`. Failure raises an exception. No caller-supplied paths or package names are accepted. The command-line test suite blocks network access, file writes and subprocesses other than the pinned signature verifier.

## Inputs and provenance

- The verifier pins `sources.json`, the Builder8 package checker and the Wheels13 static ELF reader. It checks all three W14 InRelease signatures against the expected signer sets using the approved WSL `/usr/bin/gpgv` and the W14-GUEST keyring. Each compressed and expanded package index must match both the signed release and the W14 lock.
- The signed Debian 13.8 trixie main amd64 index binds `apparmor` version `4.1.0-1` to [the Debian archive](https://deb.debian.org/debian/pool/main/a/apparmor/apparmor_4.1.0-1_amd64.deb), 710,236 bytes with SHA-256 `a08bf026cde3895f76d27cb5f9ba3d31d0ecf8b5b00cab9b70edaa7473d4b0a1`. This was the only download. The existing W14 mirror and frozen package plan are unchanged.
- The approved target contains 111 records. The check evaluates all 112 records together for hard dependencies and conflicts. AppArmor's declared debconf and libc6 requirements are satisfied. The first W14 suite expiry is **2026-12-22 14:12:13 UTC**. Verification refuses stale metadata. A later snapshot requires a separate review.
- Only authenticated bytes are parsed. The verifier checks the ar container, exact member order, XZ limits, tar metadata, control identity, complete configuration roster and internal package checksums. MD5 is used solely to cross-check Debian's internal file list. Signed SHA-256 pins authenticate the archive and the two selected files.
- Debian's preserved copyright notice identifies the general files as GPL-2+ and the `libraries/libapparmor/* parser/libapparmor_re/*` group as LGPL-2.1+. The base-files package supplies both referenced license texts. No external distribution or source-availability review is claimed.

## Static runtime fit

The ELF interpreter is `/lib64/ld-linux-x86-64.so.2`. The pinned base-files archive maps `/lib64` to `usr/lib64`. The target libc6 archive maps the loader alias to `../lib/x86_64-linux-gnu/ld-linux-x86-64.so.2`. The real loader and `libc.so.6` are in `/usr/lib/x86_64-linux-gnu/` from Debian libc6 `2.41-12+deb13u6`. No external libapparmor dependency is declared by this parser binary.

Static checks resolve both direct dependencies, the transitive loader dependency, 179 required parser symbols, 20 provider symbols and 22 required version namespaces against those actual target bytes. No dynamic search paths are needed. Symbol-name and version-namespace checks are distinct. The verifier never calls `ldd`, a dynamic loader, package manager, shell, parser or guest.

## Reproduce in empty slots

The existing outputs are create-only. Keep them for verification. On a clean checkout with the same approved inputs, the explicit acquisition below accepts only the fixed HTTPS host, path, byte count, control metadata and digest. There are no redirects, credentials or mirror updates. Skip acquisition when the matching archive exists.

```powershell
$here = '/mnt/d/hive-work/genesis-1217/os-image/tests/policy13'
$python = 'D:/Plans/hexGenieOS/runtime/python-no-build-s0-02-fix/Scripts/python.exe'
$script = 'os-image/tests/policy13/stage.py'
wsl.exe -d hexgenie -u hexgenie --exec /usr/bin/python3 -IB -S "$here/stage.py" --fetch-approved
if ($LASTEXITCODE -eq 3) { & $python -IB $script --seal archive }
if ($LASTEXITCODE -ne 0) { throw 'Acquisition failed' }
foreach ($slot in @('a', 'b')) {
    wsl.exe -d hexgenie -u hexgenie --exec /usr/bin/python3 -IB -S "$here/stage.py" --build $slot
    if ($LASTEXITCODE -eq 3) { & $python -IB $script --seal $slot }
    if ($LASTEXITCODE -ne 0) { throw 'Staging failed' }
    wsl.exe -d hexgenie -u hexgenie --exec /usr/bin/python3 -IB -S "$here/stage.py" --verify $slot
    if ($LASTEXITCODE -ne 0) { throw 'Verification failed' }
}
```

On this host DrvFS reports Windows files as owned by root. Unprivileged WSL can create the file but cannot change its mode. Exit 3 means the bytes await a read-only seal. The pinned Windows command checks the fixed path, regular-file identity, size and digest before changing only that file's read-only attribute. This operation grants no verification status. WSL verification requires the stored archive and supplement to have no write bits. Digests and full byte comparison detect replacement even if the host attribute changes.
