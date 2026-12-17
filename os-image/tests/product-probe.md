# Product guest probe (host side)

`product_probe.py` issues a challenge and verifies the console record of a **product** guest, for Fedora 44 (`fedora44`) and Debian 13 (`debian13`). It is separate from `guest_probe.py`, which proves only the stock Fedora Cloud build guest. Nothing here boots, mounts, contacts or configures a guest. Stdlib only, offline.

Scope comes from the owner's 2026-12-15 approval (`ledger/overseer/packets/W14-GUEST/a1/approval.md`, hash-pinned): disposable, offline, virtual guests only. No release, signing, physical boot or production choice is implied. `guard()` refuses any `STOP` file or a changed approval.

## What it reuses

| Reused | From | How |
| --- | --- | --- |
| Stock record literals (`os`, `machine`, `python`, `sqlite`, `uid`, `gid`, `network`, `fresh_marker`) | `guest_probe.check` | read from its source with `ast`, never copied |
| Six SQL observations, archive and file pins | `test_comparison_fixture.py` | loaded after the same `CONTROLLER` SHA-256 check the stock probe uses |
| Payload destinations and pins | `os-image/hive/stage.py`, `payload.json` | exact path to SHA-256 map the product must ship (89 entries) |

## Profiles come from evidence, not constants

| | `fedora44` | `debian13` |
| --- | --- | --- |
| Media lock | `Fedora-Cloud-Base-Generic-44-1.7.x86_64.qcow2`, 583,729,152 bytes, `28680fe5…90b7f` (W14 `fedora.json` equals `inputs.json`) | none exists. Signed trixie `InRelease` `bfacad4c…`, index `be3d7d96…`, live-build `58e09779…` (`signed-build-inputs.json` equals `bootstrap-security.json`) |
| Python / SQLite | 3.14.3 / 3.51.2 (stock probe) | 3.13.5 (`abi-projection.json`) / 3.46.1 (`sqlite3=3.46.1-7+deb13u2` in the security lock) |
| Expiry | none | 2026-12-22T14:12:13Z, earliest `until` of the signed suites. Issue and verify refuse at or after it |

Any missing, duplicate or disagreeing lock raises `ValueError`. The five evidence files and the approval are pinned over LF-normalised bytes. Re-pin only after reviewing regenerated evidence.

## Challenge, no cloud-init

`issue(profile, now)` returns a 128-bit token from `secrets` (all-equal bytes refused), UTC issue and expiry times (TTL at most 3600 s) and two proposed delivery channels:

- QEMU `fw_cfg` string `opt/hexgenie/challenge`, read from `/sys/firmware/qemu_fw_cfg/by_name/opt/hexgenie/challenge/raw`
- kernel argument `hexgenie.challenge=<token>`, read from `/proc/cmdline`

The module only describes them. It builds no VM command.

## Console record

The guest prints one line `HIVE_PRODUCT_V1:` plus base64 of canonical JSON (sorted keys, compact). Fields, exact set: `profile, challenge, boot_id, os, machine, python, sqlite, uid, gid, network, fresh_marker, archive, result, image_id, inventory, payload_sha256`.

`inventory` is the complete installed payload map from `inventory()`. `payload_sha256` uses the same formula as `stage.py`. `image_id` equals the coordinator's `expected["image_id"]`. `expected["media_sha256"]` is the digest of the disk the coordinator launched. It must be 64 hex characters and must not equal any stock or release lock for that profile. The guest cannot report it, so the caller records it.

`verify(issued, expected, console, now, seen)` rejects, among others:

- a stock `HIVE_W14_` line anywhere in the console, even next to a product line
- two product lines, bad base64, non-canonical or duplicate-key JSON, console over 4 MiB
- missing, extra, self-declared (`passed`) or mismatched fields, wrong profile, OS, Python or SQLite
- missing, empty, changed, extra or renamed inventory entries, wrong payload digest or image id
- expired, future or over-long challenges, a boot id that is not UUIDv4, a challenge or boot id already in `seen`
- expired Debian locks, missing or malformed `expected`, product media equal to the stock lock

`seen` is a set the caller keeps. The CLI keeps it in a JSON ledger file.

## Run

```
python -IB os-image/tests/test_product_probe.py [test|contract|security|stock|all]
python -IB os-image/tests/product_probe.py issue fedora44
python -IB os-image/tests/product_probe.py verify issued.json expected.json ledger.json < console.log
```

Both CLI forms exit with `product probe rejected` on any failure. Tests use synthetic guests and synthetic evidence, plus one read-only pass over the pinned real packets.

The old `test_guest_probe.py` cannot run in this checkout, and this is unchanged by this work. `guest_probe.guard` is bound to `D:/hive-work/hx-resume-20261213/integration` and its Python. The `stock` mode instead runs the real `guest_probe.check` with only its guard and fixture loader redirected, and confirms the stock record is still accepted, its negatives still rejected, and stock proof never passes as product proof (either profile).

Mutation check: 17 of 18 single-line removals of a control (media-vs-stock, replay sets, expiry, TTL, inventory, canonical form, profile fields, STOP, approval, evidence pins, lock cross-checks, UUIDv4, stock marker) are caught by at least one test. The 18th, the extra-field check, is redundant with the canonical-bytes check.

## Still to exercise in a real guest

None of the following has been run. All of it needs an authorized disposable guest.

1. **Product images do not exist.** No bootable Fedora bootc or Debian live-build image is built. Fedora is over its 60 GB allocation by 1,256,394,752 bytes, and Debian needs a trusted offline builder. The expected `image_id` and `media_sha256` are inputs from a future build.
2. The [guest emitter](guest_emit.md) passed its host tests with the actual payload and a simulated guest identity. Prove that its full line reaches the console. The verifier allows 98,304 base64 characters. The stock serial limit was 3,072.
3. **Challenge channel.** Prove that fw_cfg or the kernel argument reaches the product guest, with `qemu_fw_cfg` available and no cloud-init, on both Fedora and Debian. Check fresh delivery on repeat boots.
4. **Debian identity.** `debian:13`, Python 3.13.5 and SQLite 3.46.1 come from package locks, not from a booted guest. The Debian dependency wheels (Greenlet, Psycopg Binary, PyYAML at cp313) are still unresolved. Fedora's product `os`, Python and SQLite will equal the stock guest. Only inventory and `image_id` tell them apart.
5. **Self-report limit.** A guest reports its own inventory. A stock guest with the payload copied in could forge it. Close this with a host-controlled fresh overlay on the verified product media, a changed boot id on each repeat, and a hash of the guest disk or installed tree taken by the coordinator after shutdown.
6. **Unprivileged SQL child.** `uid` and `gid` 65534, loopback-only network, six observations, fresh marker, clean shutdown and no retained writes, all inside the product image with SELinux or AppArmor enforcing.
7. **Debian lock refresh.** All suite signatures must be revalidated before 2026-12-22T14:12:13Z. This module refuses expired locks and does not refresh them.
