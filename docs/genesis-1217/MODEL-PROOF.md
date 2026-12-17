# Offline model trial verification

Two committed developer trials verify offline. Each deliberately refused a control, then classified the three expected changes from 27 possible responses. The two Orchard completions used the same request and the same unchanged Notes export. Each underlying Notes archive was produced separately by deterministic code with zero model calls. Production admission remains **BLOCKED**, activation remains false and the release gate remains **NOT_RUN**.

| Fixture | Accepted sequence after refusal | Verified calls | Input tokens | Output tokens | Notes calls |
| --- | --- | ---: | ---: | ---: | ---: |
| Harbor | Primary | 1 | 152 | 21 | 0 |
| Orchard | Alternate, then primary | 2 | 320 | 41 | 0 |

The totals cover only the accepted trials. Two failed earlier Orchard attempts carry no verified completion credit.

The desk can display the historical summary while staying disconnected. The verifier has no authority to promote a model or start a trial.

## Run locally

Use the pinned Windows Python from the project root. Only the redacted JSON projection is intended for the desk. The explicit evidence commands below are for local audit.

```powershell
Set-Location -LiteralPath 'D:/hive-work/genesis-1217'
$python = 'D:/Plans/hexGenieOS/runtime/python-no-build-s0-02-fix/Scripts/python.exe'
& $python -IB ops/g1_trial_evidence.py --harbor
& $python -IB ops/g1_trial_evidence.py --orchard
& $python -IB ops/g1_trial_evidence.py --harbor --evidence
& $python -IB ops/g1_trial_evidence.py --orchard --evidence
& $python -IB ops/test_g1_trial_evidence.py -v
```

A successful check exits 0. Failed checks and unrecognized arguments return a redacted `UNVERIFIED` record and exit 2. The verdict describes the evidence only. `check("harbor")` and `check("orchard")` return `projection` and `evidence` for local callers. The default is Harbor. Both projections use `g1-trial-view-v1`. Only `--evidence` includes hashes, separated from the public projection. The projection digest covers compact ASCII JSON with sorted keys and no trailing newline.

| Fixture | SHA-256 of the public projection |
| --- | --- |
| Harbor | `70023e6f62f8068fcfdb727b12b0a7b625d82c543955fa5564170a3f5e52a937` |
| Orchard | `f75f17222665a4841f00ac64e35cb6b1313c9a4bea1bb1a8e7e143455392cdd5` |

## What is checked

1. A fixed Git batch reads the reviewed trial and rehearsal blobs and their original source revisions. Git replacement objects, lazy fetch, optional locks and protocols are disabled. Harbor comes from `310ec85` with source `2b1921f` and rehearsal release `a59ba86`. Orchard comes from `d0eb135` with source `53ee492` and rehearsal release `809e1c7`. The verifier checks both full receipt pins, the frozen release references, equality of all 19 broker source files between each reviewed tree and its rehearsal release, and the current computation modules against their committed bytes. It never loads trial code from a receipt.
2. The pinned model facts, adoption revisions, tokenizer proofs, native ABI digest, worker source hashes and rehearsal inventory must agree. Runtime tokenizer metadata is read from the existing pinned cache. The verifier opens no model weights and evaluates no templates.
3. The verifier reconstructs the four Notes archive members from the fixed fixture manifest, validates the Markdown citations, HTML and PDF, and repacks the canonical HIVE-023 archive in memory. It checks the public Notes view independently. The view preserves the same changes and redacts the job identity.
4. The original journey code regenerates the request and the expected change labels. The worker's `prepare` function re-tokenizes the prompt and all 27 framed choices. The verifier checks the token sequence fingerprints, independently reproduces the packed candidate hash and locates the exact expected answer. A withheld or mismatched classification cannot produce a verified projection.
5. For both vocabulary-only routes, both rehearsal controls and each trial route, the verifier reconstructs the policy binding and the deterministic HIVE `MODEL_ROUTE` result. It considers only the 90 fixed loopback policy values as strings. No port is probed. Each group must resolve to a single endpoint. A completed route must also bind the recorded worker executable and initial decision to the final launch envelope. No live decision or grant is requested.
6. The verifier checks cleanup, CPU-only operation, worker confinement, no reported outside connections, single delivery, and the immutable production hold. It checks the complete receipt digest again after reconstruction. A Python audit hook on the CLI blocks writes, sockets, further subprocesses and weight access during replay.

## Evidence limits

The archive, labels, token counts, request and decision digests are reproducible offline. Peak memory, process isolation, elapsed time, the per-run worker executable digest, controller restart, delivery events and the historical controller receipt digest are observations sealed in the reviewed record. This check does not reproduce those host events or prove a fresh inference. The system needs the approved Python environment, its tokenizer library, the pinned local vocabulary files and the local Git objects.

## Orchard failover

The v2 rehearsal at `809e1c7` covers two refused controls and two vocabulary-only probes with zero model calls. The verifier checks every route's response-sent flag, nonnegative unstarted resets and cumulative catalogue rejections and disconnects separately per backend. Disconnects cannot exceed rejections. Those probes contribute no model calls.

The first attempt failed and its automatic restoration failed. The separately pinned recovery records a manual restoration, matching runtime flags, original listeners and zero committed outputs. The second attempt restored the runtime but failed its transport check. Its diagnostic records no accepted receipt and no automatic retry. The verifier matches all four earlier records byte-for-byte against the earlier commit, then checks the observer, wrapper, historical model identity, runtime setting digest and chronology of the three attempts.

The third attempt encloses the entire accepted trial and records exit 0 and successful restoration. The alternate used 172 prompt and 20 response tokens. The restored primary used 148 prompt and 21 response tokens. Both must match the expected labels, with distinct model-specific token sequences. The trial's primary-route restoration and the surrounding host runtime restoration are different checks. The latter is a sealed historical observation. No live runtime is queried. The CLI accepts no files, model IDs, release pins, authority flags or dynamic revision arguments.
