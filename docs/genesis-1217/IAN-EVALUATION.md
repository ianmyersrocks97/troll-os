# IAN-EVALUATION | W25 custodian checklist (OD13)

Status: **checklist only. Nothing here has been run on your device.**
Scope: use the existing public W25 kit on a separate Linux machine, keep at least 20 unseen cases, and return only hashes and scores. No new cases. No ratings in this file.

## 0. Read this first

- The kit is `receipts/W25-custodian-s14.zip`. `receipts/` is git-ignored, so copy the **file itself** to your device. Do not paste it or send it through chat.
- The kit needs **Linux x86-64**, uid 1000, `/usr/bin/python3` 3.12.3, kernel 6.18, Landlock ABI 7. It does not run on Windows.
- The builder (any AI agent in this workspace) must never see your cases, labels, ratings or private output. Keep them out of this workspace and out of chat.
- Only the one result line in step 6 leaves your device. No per-case results, no documents, no labels.
- The kit cannot confirm your identity or independence. That is an owner confirmation (see section 5).

## 1. Check the public kit (no execution)

Expected zip SHA-256:

```
cbd5e67a7b354c2d5bdc89915f0c8f787e08545a3cf264e0d0b3df579865a75d
```

```sh
sha256sum W25-custodian-s14.zip
# expect: cbd5e67a... W25-custodian-s14.zip
```

Expected: that hash, 24 entries, 115,935 bytes.

## 2. Extract into a new, empty directory under `/srv/hive-verify/`

The sealed run requires this location. Extracting only reads the zip; do not run any script yet.

```sh
sudo mkdir -p /srv/hive-verify/s14-kit && sudo chown "$(id -u):$(id -g)" /srv/hive-verify/s14-kit
python3 -IB -c "import zipfile; zipfile.ZipFile('W25-custodian-s14.zip').extractall('/srv/hive-verify/s14-kit')"
cd /srv/hive-verify/s14-kit && sha256sum -c SHA256SUMS
```

Expected: 23 lines, each ending `OK`. Any `FAILED` means stop and report the file name only.

## 3. Check the environment

```sh
uname -m            # expect x86_64
id -u; id -g        # expect 1000 and 1000
/usr/bin/python3 -VV  # expect 3.12.3
uname -r            # expect 6.18.x
```

Landlock ABI 7: **no verified check command in the kit.** Mark it "not checked" in your notes unless the owner gives you one.

## 4. Public rehearsal (optional, confirms the kit on your device)

Run from the extracted root, once:

```sh
cd /srv/hive-verify/s14-kit
/usr/bin/python3 -IB ledger/overseer/packets/HX-MASTER/a1/custodian.py --rehearse
```

Expected: exit 0 and one JSON line with:

| Field | Expected |
|---|---|
| `rehearsal` | `true` |
| `admission` | `false` |
| `case_count` | `10` |
| `metrics.baseline.exact` / `wrong` | `4` / `6` |
| `metrics.selected.exact` / `wrong` | `10` / `0` |
| `metrics.exact_delta` | `6` |
| `metrics.regressions` / `unknown` | `0` / `0` |
| `hashes.policy` | `c105c7f47a8ffc8002e009be3ac72753290008eadcfee1b68b86eb99ef87ce6a` |
| `hashes.implementation` | `2c4fc9ddf5aa52eee8ea50c48259aba7866ddeac123b7740223a804d9305d94f` |
| `hashes.runner` | `6eb2da30861d2776cdecbff1d2c11e739834e2ca66153dcbefb1e41e32348474` |
| `hashes.rule` | `34627e3242f2ca21f540951cb5376600aebba58675654dd5f61e860c6948bffa` |
| `result_sha256` | `dace8cb3502579c1e18218b1815f63394d2cd7a641e6453398ae902858209751` |

If any value differs, stop. Report only the field name and the value. Do not continue to step 5.

The rehearsal uses only the 10 public development examples. It is **not** independent evidence.

## 5. Prepare your unseen cases (you, offline)

Requirements, all checked by the kit at run time:

- A JSON **array of 20 to 1,000 records**, total at most 8 MiB.
- Each record has **exactly** the keys `id`, `document`, `sha256`, `target`.
- `id`: unique, 1–128 characters, not used by any public example.
- `document`: 1–2,048 characters, UTF-8, not identical to any public example.
- `sha256`: lowercase SHA-256 of the UTF-8 bytes of `document`.
- `target`: exactly the keys `name`, `city`, `code`. Each is `null` (absent) or `{"status": "value" | "conflict", "spans": [...]}`.
  - `value` → exactly 1 span. `conflict` → exactly 2 spans with different values.
  - Each span has exactly `value`, `quote`, `start`, `end`.
  - `start` and `end` are Unicode code-point indexes; `end` is exclusive.
  - `quote` must equal `document[start:end]`, and `value` must match `quote` under the kit's normalizer.

Keep the exact bytes of this file. Record its SHA-256 **before** the run:

```sh
sha256sum unseen-cases.json      # record this value: CORPUS_SHA
```

A missing target, bad span, duplicate or public-example overlap, or count outside 20–1,000 blocks the whole run. The kit gives no per-record reason.

## 6. Sealed run (private)

Requirements: a copy of the kit under `/srv/hive-verify/` (step 2), with no builder mount or builder access. Pipe the same file:

```sh
cd /srv/hive-verify/s14-kit
cat /private/path/unseen-cases.json | /usr/bin/python3 -IB ledger/overseer/packets/HX-MASTER/a1/custodian.py --sealed CORPUS_SHA
```

- `CORPUS_SHA` must be the value from step 5.
- Input must be a pipe, not a file redirect.
- Expected success: exit 0 and one JSON line with `schema: hexgenie.w25.private-score.v1`, `rehearsal: false`, `admission: false`, `case_count` (your count), `metrics`, `hashes` and `result_sha256`.
- Any failure: exit 2 and stderr `{"status":"BLOCKED","admission":false}`. There are no details by design.

Check the result digest (exit 0 and `True`):

```sh
python3 -I -c "import json,hashlib,sys; o=json.loads(sys.stdin.read()); d=o.pop('result_sha256'); print(hashlib.sha256(json.dumps(o,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode()).hexdigest()==d)" < result.json
```

This checks integrity only. It does not prove custody.

## 7. Return (the only thing to send back)

Send only:

- The single JSON result line from step 6, or its `hashes` and `metrics` fields.
- The `CORPUS_SHA` and the digest check result (`True`/`False`).
- The environment checks from step 3 (values only).

Do **not** send: documents, labels, per-case outcomes, ratings, IDs, or any file from your holdout directory.

Interpretation: a favorable observation needs `exact_delta > 0`, `regressions == 0` and `unknown == 0`. Even then `admission` stays `false`. No run here grants admission.

## 8. Limitations

- The kit scores **exact span labels** (name, city, code) only. It does not import free-form human ratings.
- Converting your ratings into the target format is **your** offline step. **No offline validator for this exists in the kit.** Missing tool: report it before relying on it.
- W25 and W03 need human references. Sealed W25 scores do not supply them. The W03 rubric path remains `NOT_RUN`, with `None` scores (see `reports/W03_RUBRIC.md`).
- 20 cases is the minimum. Counts from so few cases are coarse. Treat them as a development observation.
- The public rehearsal and the 10 public examples are development evidence only (`reports/W25_SHADOW.md`).

## 9. Identity and custody (owner confirmation needed)

- You keep the unseen cases and labels. Nothing goes into this workspace, to agents, or into chat.
- Confirm in writing to the owner that you are independent of the builder before the sealed run. The kit cannot check this.
- The kit does not record who ran it. Record the date, machine, and operator in your own notes, not in this repo.

## 10. Checked by the builder (not by you)

- Zip SHA-256 matches the value above; 23 of 23 `SHA256SUMS` entries match the zip contents (checked with Python `zipfile`, no script executed).
- Pinned hashes in the zip match the constants in `custodian.py`: policy, implementation (`extraction_shadow.py`), runner (`custodian.py`), rule (`correction`), and the plan manifest.
- The public rehearsal in `ledger/overseer/packets/HX-MASTER/a1/custodian-package.json` has exit 0 on the development machine (WSL distro `hexgenie`). The sealed-mode check with a zero corpus SHA exited 2 with `BLOCKED`, as designed (`custodian-test.json`).
- **Not run by the builder:** the rehearsal, the sealed run, and any step on a Linux host.
