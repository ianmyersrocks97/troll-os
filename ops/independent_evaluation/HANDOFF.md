# W25 independent evaluation handoff (builder notes)

Status: **ready to hand over; nothing here has been run on a Linux host or on Ian's device.**
Scope: package the existing public W25 kit with verified public helpers so Ian can run the existing
IAN-EVALUATION checklist on a separate Linux PC. No new cases, no ratings, no change to any pin, score or
constraint. Receipt evidence only: it shows files are intact, never custody or identity. Admission stays false.

## What `handoff.py` does

```sh
D:/Plans/hexGenieOS/runtime/python-no-build-s0-02-fix/Scripts/python.exe -IB ops/independent_evaluation/handoff.py build --out D:/hive-work/genesis-checks-1217/handoff
D:/Plans/hexGenieOS/runtime/python-no-build-s0-02-fix/Scripts/python.exe -IB ops/independent_evaluation/handoff.py verify W25-handoff.zip
```

- `build` is create-only (never overwrites), reads `receipts/W25-custodian-s14.zip` and the two helpers,
  refuses a kit or helper that differs from its pin, builds the ZIP twice to prove it is deterministic,
  verifies it, and only then writes `W25-handoff.zip` and `W25-handoff.zip.sha256`.
- The ZIP holds exactly six members under `w25-handoff/` (stored, fixed 1980 timestamp, mode 0644, no extras):

| Member | What | Pinned how |
|---|---|---|
| `START-HERE.md` | the guide below | `GUIDE` text in `handoff.py`, test enforced equal |
| `W25-custodian-s14.zip` | original kit, byte for byte (115,935 bytes, 24 entries) | SHA-256 `cbd5e67a...a75d`, plus all 23 of its own `SHA256SUMS` lines |
| `preflight.py` | machine, kernel, Landlock (optional probe), zip and extracted-kit checks | SHA-256 + size in `HELPERS` |
| `w25_result_check.py` | the genuine W25 result-line checker | SHA-256 + size in `HELPERS` |
| `check_extraction.py` | read-only check that the handoff was unpacked correctly (generated) | content equals `checker_source()` |
| `SHA256SUMS` | coreutils-style sums of the other five | computed, verified |

- Deliberately **not** shipped: `ratings_rehearsal.py` (a draft calculator, never a genuine W03 or W25 return),
  the helper tests, `README.md`, cases, ratings, receipts, memory or any private path.
- The ZIP hash is pinned in `handoff.py` (`EXPECTED_ZIP_SHA256`, built on the pinned Python 3.11.9) and sent to
  Ian separately, because a ZIP cannot contain its own hash.

## Tests

```sh
D:/Plans/hexGenieOS/runtime/python-no-build-s0-02-fix/Scripts/python.exe -IB ops/independent_evaluation/test_handoff.py
D:/Plans/hexGenieOS/runtime/python-no-build-s0-02-fix/Scripts/python.exe -IB ops/independent_evaluation/test_independent_evaluation.py
```

Real inputs: only the public kit zip (read, hashed, extracted to a temp dir, never executed) and the public
helper sources. Everything else is fake: made-up result lines with the public pins, throw-away corpus hashes.
Covered: exact allowlist and member metadata, byte-identical kit, deterministic rebuild from another working
directory, create-only output, tamper and missing-file cases for the ZIP and for an unpacked folder, kit
`SHA256SUMS`, helper pins against the kit's own `custodian.py` constants and IAN-EVALUATION, the shipped
checker and preflight run from an unpacked copy, source scans (no network, no subprocess, no deletes, read-only
checker). The symlink case skips where the host forbids symlinks.

## Known limits

- Nothing was run on Linux, including the Landlock probe (a helper-owned query, not a kit check).
- The kit itself was not executed (no rehearsal, no sealed run): custodian code stays untouched.
- `preflight.py` treats any Landlock ABI above 7 as NOT_CHECKED and matches the kernel as `6.18.x` by regex.
- ZIP bytes are pinned for Python 3.11.9; another Python minor may write different (still valid) headers.
  `verify` checks structure and content, so it still passes; only the hash pin would differ.
- The ZIP is not signed. Its hash must reach Ian by a channel other than the ZIP.

## Guide shipped as `START-HERE.md`

# W25 independent evaluation: start here

You will test a sealed scorer on cases that only you hold, on your own Linux PC. This folder has the
public W25 kit (unchanged) and small helper scripts. It contains no cases, no labels and no ratings.

**What this can and cannot do**

- It checks that the files are intact and that your PC matches what the kit needs.
- It cannot prove who you are, that you are independent, or who ran it. You confirm independence to the
  owner yourself, in writing, before the sealed run.
- It can never grant admission. Every output says `admission: false`.
- The builder has not run any of this on Linux. It was tested on Windows with made-up data only.

**What you need**: a Linux x86-64 PC, user id 1000, `/usr/bin/python3` 3.12.3, kernel 6.18.x. Landlock ABI 7
is checked only if you ask (step 4). It does not run on Windows.

## Step 1. Check the ZIP

```sh
sha256sum W25-handoff.zip
```

Compare with the hash the owner sent you **separately**. A ZIP cannot contain its own hash. Different? Stop.

## Step 2. Unpack into a new, empty folder

```sh
mkdir ~/w25-unpack && cd ~/w25-unpack
python3 -IB -c "import sys, zipfile; zipfile.ZipFile(sys.argv[1]).extractall('.')" /path/to/W25-handoff.zip
cd w25-handoff
```

## Step 3. Check the unpacking

```sh
python3 -IB check_extraction.py
sha256sum -c SHA256SUMS
```

Expect `RESULT: PASS` and five `OK` lines. Any FAIL: stop and report the file names only.

## Step 4. Check this PC

```sh
python3 -I preflight.py --zip W25-custodian-s14.zip
sudo mkdir -p /srv/hive-verify/s14-kit && sudo chown "$(id -u):$(id -g)" /srv/hive-verify/s14-kit
python3 -IB -c "import zipfile; zipfile.ZipFile('W25-custodian-s14.zip').extractall('/srv/hive-verify/s14-kit')"
(cd /srv/hive-verify/s14-kit && sha256sum -c SHA256SUMS)
python3 -I preflight.py --kit /srv/hive-verify/s14-kit
python3 -I preflight.py --probe-landlock-abi --kit /srv/hive-verify/s14-kit
```

- The `sha256sum -c` line must show 23 `OK`.
- Preflight exit codes: `0` all PASS, `1` a FAIL (stop), `2` nothing failed but something was NOT_CHECKED.
- Without `--probe-landlock-abi` the Landlock ABI is `NOT_CHECKED` (exit 2). The kit has no Landlock check
  of its own. The probe is this helper's own query-only call, so treat PASS as a hint and ask the owner.
- Always run the extraction in `/srv/hive-verify/`: the sealed run refuses any other place.

## Step 5. Public rehearsal (optional)

```sh
cd /srv/hive-verify/s14-kit
/usr/bin/python3 -IB ledger/overseer/packets/HX-MASTER/a1/custodian.py --rehearse > ~/rehearsal.json
python3 -I ~/w25-unpack/w25-handoff/w25_result_check.py ~/rehearsal.json --rehearsal
```

Expect exit 0 from both, and `"valid": true`. This uses only the 10 public examples, so it is not independent
evidence. If a value differs, stop and report only the field name.

## Step 6. Your unseen cases (offline, only you)

- One JSON array of 20 to 1,000 records, at most 8 MiB. Each record has exactly `id`, `document`, `sha256`
  and `target`. The full rules are in the kit's own docs and are enforced when the sealed run starts.
- Record the file's SHA-256 **before** the run and keep the exact bytes: `sha256sum unseen-cases.json` gives
  your `CORPUS_SHA`.
- Cases, labels and ratings must never go to the builder, into chat, or into any file the builder can read.

## Step 7. Sealed run

```sh
cd /srv/hive-verify/s14-kit
cat /private/path/unseen-cases.json | /usr/bin/python3 -IB ledger/overseer/packets/HX-MASTER/a1/custodian.py --sealed CORPUS_SHA > ~/result.json
```

- Use your real `CORPUS_SHA`. The input must be a pipe, not a file redirect.
- Success is exit 0 and one JSON line. Any failure is exit 2 with `{"status":"BLOCKED","admission":false}` and
  no reason, by design.

## Step 8. Check the line before you send it

```sh
python3 -I ~/w25-unpack/w25-handoff/w25_result_check.py ~/result.json --corpus-sha CORPUS_SHA
```

Expect `"valid": true` and `"digest_ok": true`. `favorable_development_observation` is true only when the
exact-match gain is above 0 with no regressions and none unknown. Even then admission stays false.

## Step 9. What to send back

Send only: the one result line, your `CORPUS_SHA`, the step 8 output, and the values from the step 4
preflight. Never send documents, labels, per-case results, ratings or ids.

## Ratings

This kit scores exact labels for name, city and code. It cannot read free-form human ratings, and no ratings
tool is included: the project has not defined a genuine ratings return. Do not send ratings. Turning them into
the kit's label format is your own offline step.

## Limits

- Receipt evidence only. The files show what was packed and that it is intact, not who ran it.
- Counts from as few as 20 cases are coarse. Treat the result as a development observation.
- The builder did not run the rehearsal, the sealed run or any step on a Linux host.
