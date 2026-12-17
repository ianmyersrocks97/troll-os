# Independent evaluation helpers (offline, public, optional)

For Ian, on the separate Linux PC, next to `docs/genesis-1217/IAN-EVALUATION.md` (which stays the authority).
Stdlib only, Python 3.8+, single files, copy the folder by file (not chat). Nothing here edits the
kit, `custodian.py`, frozen code or any repo file. Disposition: **NEW** (no listed tool fits an offline,
dependency-free check of the kit's own preconditions).

| File | Purpose | Touches |
|---|---|---|
| `preflight.py` | Machine/OS/ABI/kernel/Landlock check, zip + extracted-kit hash check | reads OS facts, hashes the zip/kit you name |
| `w25_result_check.py` | Validates the **one** `custodian.py --sealed` result line (the genuine, existing W25 return contract) | reads the one file you name |
| `ratings_rehearsal.py` | `missing`: facts the project has not supplied. `aggregate`: labelled **rehearsal draft** of ratings | reads one file; writes only with `--out` (create-only) |
| `test_independent_evaluation.py` | Tests with transient fake numbers/keys only | temp dir |

## Hard constraints (all enforced by the code or tests where marked)

- No network, installs, git writes, services, VM launch, subagents. (test: banned-token scan)
- The only child process is `/usr/bin/python3 -IB -VV` in `preflight.py`. Nothing from the kit is executed.
- Never put cases, labels, ratings, model output or sealed files in this repo, in chat, or in any file the
  builder can read. Run the helpers on your device only.
- No per-record value is ever printed: errors are a code and (for ratings) a record index.
- Draft output of `ratings_rehearsal.py` is **never** an admission and **never** a W03 or W25 return.
  `admission` is `false` in every output of every tool here; no tool can grant admission.
- Read-only: `preflight.py` and `w25_result_check.py` open files only for reading (test enforced).

## 1. Preflight (before extracting or running the kit)

```sh
python3 -I preflight.py --zip /path/to/W25-custodian-s14.zip           # step 1 of IAN-EVALUATION
python3 -I preflight.py --kit /srv/hive-verify/s14-kit                 # after step 2 (extraction)
python3 -I preflight.py --probe-landlock-abi --kit /srv/hive-verify/s14-kit   # everything
```

Checks (expected values copied from IAN-EVALUATION.md): Linux, `x86_64`, uid 1000, gid 1000,
`/usr/bin/python3` = 3.12.3, kernel `6.18.x`; zip SHA-256 `cbd5e67a…a75d`, 115,935 bytes, 24 entries;
kit under `/srv/hive-verify/`, 23 `SHA256SUMS` lines all matching (failing **file names only** are
listed; traversal/absolute names fail without being read); scratch dir
`ledger/overseer/packets/W03-HOST/a1` writable (`os.access`, nothing created).

Exit code: `0` all PASS, `1` any FAIL (stop), `2` no FAIL but items NOT_CHECKED.

**Landlock is the weak spot.** The kit has no verified Landlock check (IAN-EVALUATION §3). So:
- the LSM-list row only shows Landlock is enabled, not its ABI number;
- the ABI row is `NOT_CHECKED` unless you pass `--probe-landlock-abi`, which makes one query-only
  `landlock_create_ruleset(NULL, 0, VERSION)` call (no ruleset, no restriction, no state). That probe is
  **this helper's, not the kit's**: treat PASS as a hint, and ask the owner before relying on it.
  ABI above 7 is `NOT_CHECKED` because the kit text does not say "exactly 7" or "at least 7".
- Exit `2` on a real machine without the probe is expected and honest, not a failure.

## 2. After the sealed run: check the line you will send

```sh
python3 -I w25_result_check.py result.json --corpus-sha <CORPUS_SHA>
python3 -I w25_result_check.py rehearsal.json --rehearsal       # public rehearsal line
```

Verifies exact top-level keys, `schema == hexgenie.w25.private-score.v1`, `admission == false`,
`case_count` (10 for rehearsal, else 20–1000), metric key set and arithmetic
(`calls == exact+wrong+unavailable == case_count`; `wins+regressions+tied+unknown == case_count`;
`exact_delta == wins-regressions`), the four public pins (policy, implementation, runner, rule),
your `CORPUS_SHA`, and `result_sha256` (same digest as IAN-EVALUATION step 6). Output is a JSON verdict
with no case data. `favorable_development_observation` mirrors §7 (`exact_delta>0`, `regressions==0`,
`unknown==0`) and still means **admission false**. This proves shape and integrity only, not custody
or independence (owner confirmation, §9).

## 3. W03 human ratings: no genuine return contract exists

`python3 -I ratings_rehearsal.py missing` prints the gap list. Summary: the repo names no W03 ratings
return schema, scale, metrics, thresholds, reviewer/anchor/cohort rules, version pins, digest rule,
disclosure rule or custody path. Evidence: `reports/W03_RUBRIC.md` (score stays `None`; thresholds
"carry no operational authority"; "no human authorization path"; status NOT_RUN) and
IAN-EVALUATION §8 ("no offline validator for this exists in the kit").

Until the owner supplies those facts, `ratings_rehearsal.py aggregate` is a **separate rehearsal**:

- Input is *our* invented rehearsal shape, not a project contract: JSON array (≤ 8 MiB, ≤ 100,000
  records) of exactly `{"item": str 1–128, "reviewer": str 1–64, "grade": int 0..--scale-max}`;
  one grade per (item, reviewer); duplicate JSON keys, NaN/Infinity, bool/float grades rejected.
  `--scale-max` defaults to 2 only because W03_RUBRIC's example uses 0/1/2.
- Output schema `hexgenie.w03.rating-rehearsal-draft.v0` (ours): `rehearsal_draft: true`,
  `genuine_return: false`, `admission: false`, `contract: null`, `score: null`, counts, grade histogram,
  worst reviewer coverage and min/max pair agreement as exact fractions, `input_sha256`,
  `draft_sha256`. No item ids, reviewer names or grades-per-item.
- `--out` accepts only names ending `.rehearsal-draft.json`, create-only (`open(..., "x")`), so a draft
  cannot overwrite anything or be mistaken for a return file. **Do not send it back.** When the owner
  supplies the contract, replace this tool's schema/validator; do not relabel the draft.

## 4. Tests

```sh
python3 -IB ops/independent_evaluation/test_independent_evaluation.py
```

All data is generated in memory (arithmetic ids/grades, hashes of throw-away strings, a 3-file zip,
temporary directory). The tests use patched pins/constants, so no fake result resembles the real
public rehearsal digest. Last run on the build host (Windows, Python 3.11.9): 16 tests OK. The preflight
smoke on Windows correctly reported FAIL/NOT_CHECKED; **none of it has been run on the Linux PC**.

## Not done / known limits

- Preflight has not been run on Linux; the ABI probe's syscall number (444) is x86-64/generic and
  unverified against the target kernel here.
- Kernel match is the regex `^6\.18([.+-]|$)`; a distro suffix like `6.18.4-fake` passes.
- The STOP-file rule (custodian.md) is not checked: its location is not stated in public metadata.
- Converting ratings into W25 targets (IAN-EVALUATION §8) is still Ian's own offline step; no helper here does it.
