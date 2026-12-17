# Offline mirror media (`file:///mirror/debian`, `file:///mirror/debian-security`)

`mirror_media.py` stages the locked Debian archives into a deterministic media tree plus tar and verifies them from content alone. Disposition: **EXTEND**, reusing the W14-DUAL/a1 `mirror.py` file set, `deb_media.py` fixed-metadata tar approach and `indexes.py` signer rules. Stdlib, offline. It downloads, installs, mounts and executes nothing, and it writes only under `D:/hive-work/genesis-checks-1217/mirror`. No new trust root or claim.

## Inputs (read-only, pinned in code)

The keyring and 406 MB package pool live outside Git. The verifier first looks under this checkout. When the artifacts are absent it uses the preserved evidence in `D:/hive-work/hx-resume-20261213/integration/ledger/overseer/packets`, also available under `/mnt/d` in the dedicated hexgenie WSL distro. It honors STOP in both trees and in the staging area. A missing pool causes the artifact tests to skip. A skip supplies no acceptance evidence.

The 2026-12-17 check on this machine verified 391 of 391 records in the staged tar, using the original Linux `/usr/bin/gpgv` with SHA-256 `f14d026b9eae172c432e015bce227483293b4966f2f3fdcfa582f71d3dbb2ae8`. It verified the three signed indexes and the detached release signature. Replay from the development root with

```powershell
wsl.exe -d hexgenie -- /usr/bin/python3 -IB -S /mnt/d/hive-work/genesis-1217/os-image/tests/mirror_media.py verify /mnt/d/hive-work/genesis-checks-1217/mirror/full-a/mirror.tar --gpgv /usr/bin/gpgv --require-signature
```


| Input | Path under `ledger/overseer/packets/` | SHA-256 |
| --- | --- | --- |
| Current locks (367 packages, 3 signed suites) | `W14-DUAL/a1/meta1/locks2.json` | `08c0b66a…b7e72c59` |
| Older bootstrap plan (189) | `W14-GUEST/a1/debian/offline-plans.json` | `f212a312…2b07e49` |
| Debian keyring | `W14-GUEST/a1/debian/debian-2025.gpg` | `506b815c…a852017` |
| Signed `InRelease` trixie / updates / security | `W14-DUAL/a1/meta1/*.InRelease` | `bfacad4c…` / `bb602794…` / `1d3346b5…` |
| Actual mirror (391 files, 379 `.deb`, 406 MB) | `W14-DUAL/a1/mirror1/` | not itself pinned; verified, not trusted |

Drift in any pin raises `ValueError`. A `STOP` file at the integration root, `ledger/overseer` or the packet refuses staging.

## Commands

```
python -IB mirror_media.py stage <mirror1-dir> <new-dir-under-WORK> [--gpgv PATH]
python -IB mirror_media.py verify <tree-dir | mirror.tar> [--require-signature]
python -IB test_mirror_media.py                       # 18 checks, about 45 s
MIRROR_MEDIA_FULL=1 python -IB test_mirror_media.py   # also stages the full mirror twice
```

Run from the integration root: the dir and the tar are read-only inputs. `stage` verifies the source first, copies exactly the lock-derived file set, writes `mirror/` and `mirror.tar`, then re-verifies both. The tar is USTAR with sorted flat members `mirror/<rel>`, uid/gid 0, mode 0444, mtime 0 and no directory entries. Extracting at `/` gives `file:///mirror/debian` and `file:///mirror/debian-security`. `stage.json` holds no timestamps, so identical input gives identical bytes.

## What verification checks (independent of the mirror's own manifest)

- File set equals the set derived from the locks: no missing, no unexpected files, no bad tar member (link, device, traversal, unsorted, non-normalised metadata).
- Every pool object matches lock SHA-256 and size. Old and current locks that name one path must agree.
- Each `InRelease`: Codename, Origin, Date not in the future, `Valid-Until` not passed and equal to the lock. `Packages.xz` matches the signed Release and the lock, and `Packages` matches too. The trixie `Release` equals the unescaped `InRelease` payload, and `Packages.gz` equals `Packages.xz` content.
- Every locked pool object appears in the signed suite index with the same SHA-256 and size. This catches a stale or wrong lock, not only a tampered file.
- Signatures, when `gpgv` is present: keyring pin, at least two distinct valid signers including the expected suite signer, and the detached trixie `Release.gpg`. Otherwise the result is `signature: not_run`, never `verified`.

## Gaps this does not close

- Only the three suites in the locks. No `Contents`, source or other architectures. Older bootstrap archives (12 beyond the 367 locks) are checked against the older plan and the trixie index only.
- `gpgv` here is Git for Windows' `gpgv.exe` (`f4d13204…c427b`), not the WSL binary pinned by `indexes.py` (`f14d026b…`). Re-run `verify` under WSL `/usr/bin/python3 -IB` with its `gpgv` for the pinned-binary claim.
- Validity ends **2026-12-22T14:12:13Z** (earliest `Valid-Until`). After that `verify` fails `stale`. Refreshing needs new signed metadata and locks, which are an external download and grant.
- The tar is not mounted or booted. Guest use (`apt` with `file:///mirror/...`, extraction, ownership) is `NOT_RUN`.
- The mirror and media carry the open High/Unknown advisories recorded in the W14 security scan. No waiver is implied.
