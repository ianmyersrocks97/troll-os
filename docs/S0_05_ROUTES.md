# Offline serving evidence for S0-05 and W07

**EXTEND** the audit produced by `ops/run_s0_05_eval.py`. The existing harness owns evaluation, gateway requests and restoration. LiteLLM owns routing. This stdlib companion checks public dev metadata in memory. It grants no authority and makes no changes to either component. Skip the check to stop using it. No configuration or state needs rollback.

## Reproduce

At the assigned worktree root with Python 3.11, run each group separately.

```text
python -IB ops/test_s0_05_routes.py test
python -IB ops/test_s0_05_routes.py contract
python -IB ops/test_s0_05_routes.py security
```

The first group requires the unchanged, committed public capture at `ledger/overseer/packets/S0-05/a1/s9-public-route-evidence.json`. Its SHA-256 is `00702de20919f122f97426495709d6ea624d5db944914214e274a0aea574db55`. Missing or altered bytes fail closed. All other examples use invented IDs, timestamps, scores and deployment IDs. They read no dataset and perform no inference. The synthetic fault has five incumbent successes and eleven alternate successes. The negative controls include an exchange of serving identities between the first and last samples with totals and success flags unchanged, two HTTP 200 responses for one sample, and a failed restore with reported state equality.

## Trusted host contract

Call `check(expected, inspect, headers, samples, result)` in `ops/check_s0_05_routes.py`. It returns a consistency summary or raises `ValueError`. Missing evidence means no verdict. Never construct expectations from the evidence under test.

* Bind `Expected` to an independently established HX-S0-05 dev run, suite, requested alias, single binary scorer, ordered pairs of dataset `id` and Inspect hook `sample_id`, and distinct gateway deployment IDs for the two models. Each ID column must be unique. Supply independent SHA-256 digests of the three byte streams in argument order. A digest computed only after receiving untrusted data adds no provenance. The rows lack run IDs. Their association and the authenticity of the digest manifest belong to the host.
* Pass `fault_after=None` for baselines. An explicit positive boundary strictly inside the run selects fault mode only for SQL on `hive-default`. Require the full incumbent prefix, successful fault attempt between observed responses, every subsequent success on the alternate, successful restore exit and reported identical state. A default baseline can be mixed. Direct `local-second` requests must stay on that backend.
* Supply `Inspect` from a separately bound, completely parsed log with run association, suite, dev split, requested model (`openai/` plus alias), status and ordered `InspectSample` records. Retain the distinct IDs, error state, binary scores, body model alias and complete `output.metadata.gateway_backend`. The latter must equal the successful response header record, including deployment ID and timestamp. The harness sample row contains no deployment ID. Do not reconstruct missing metadata from the header file.
* Accept only reviewable metadata. Use exact response-header and sample JSONL from the harness, then a narrow JSON projection of its result using the original names in `check_report`. Preserve all log entries with status, samples and metrics total and completed samples. Preserve nulls, errors, hook failures, counts and flags. Keep fault time, attempted flag, exit and after-sample count, plus restore exit. The trusted projector must reject parse errors, duplicates, nonfinite values, contradictory or incomplete records before projection. Exclude paths, location, commands, command output, prompts, answers, OBS payloads and free text. No evidence-selected path is opened. Only fixed public summaries and test outcomes are printed.
* Each stream is limited to 65,536 UTF-8 bytes. Use exactly 16 SQL or 14 extraction samples with one binary score per sample (`C` or `I`, or numeric one or zero). IDs use simple ASCII tokens or nonnegative integers. Unknown shapes require separate review. There can be at most four times as many header rows as samples. Contiguous HTTP 408, 429, 500, 502, 503 or 504 retries may precede exactly one 200. A retry may have fully absent backend details or a complete known binding. Retry statuses are counted separately. The harness takes the last 200, which alone cannot exclude earlier successes.

The local model and API base pairs come from `scaffold/config/litellm.config.yaml`, following the header interpretation in `scaffold/gateway/measure_s003.py`. The incumbent is `openai/openai/gpt-oss-20b` at `http://127.0.0.1:1234/v1`. The alternate is `openai/nanbeige4.3-3b` at `http://127.0.0.1:8080/v1`. These are comparison strings only. Neither aliases nor pin metadata establish which weights actually ran.

## Project a host-bound Inspect log

Use `ops.project_s0_05_routes.check(expected, origin, log, headers, samples, result)` inside the verifier's pinned Inspect 0.3.297 environment. The adapter is optional and offline. It returns the existing checker's summary or raises a fixed `ValueError`. It has no command or file interface.

1. Bind one public dev trial before processing any claims. Supply the checker's `Expected` with the outer run name and independent SHA-256 digests of the **original** header JSONL, sample JSONL and full 29-field harness result JSON, in that order. Supply `Origin(run_id, eval_id, task_id, task)` with the independently recorded Inspect identifiers and task name for that suite. All four run, evaluation and task IDs, including the outer name, must be distinct. Pin the ordered dataset ID and Inspect UUID pairs, scorer and deployment IDs as above.
2. The host must separately authenticate and bind the fully materialized `EvalLog` to that same trial. This function does **not** authenticate raw `.eval` bytes. It cannot detect an authentic old trial replayed with its entire old manifest. Never derive identities from a filename, the result, a header or the log under test. The log location is compared as text only.
3. Pass the three original byte streams unchanged. The adapter checks digests before parsing. Each stream has the 65,536-byte limit above. Result data, including discarded fields, allow at most 12 nesting levels, 128 entries per container, 8,192 UTF-8 bytes per string, no NULs and finite numbers of magnitude below 2^53. It compares the full single log summary with Inspect results, checks successful command shapes when a fault is expected, and hashes only the reduced result anew for the existing checker. Command output, locations, OBS, GPU paths, free text and sample bodies stay out of the projection.
4. Require a single epoch, sequential samples, zero Inspect error retries and a complete unchanged run. The full sample list and planned, total and completed counts must agree. Inspect can leave `logged_samples` null on ordinary runs. Any explicit count must agree too. Reject invalidations, early stops, limits hit, errors and model fallbacks. Match the score, response alias, elapsed time, output count and input count including both cache fields. Null usage stays null. The sample's own `output.metadata.gateway_backend` must match the response, including deployment. HTTP retries remain subject to the original rules.

Previously, a matching pair of wrong task names could pass under the host's suite. Before reducing any evidence, the adapter now requires `Expected.suite`, `Origin.task` and `EvalLog.eval.task` to be identical plain strings, either `hive_sql` or `hive_extract`. It accepts no aliases or normalization. This is a synthetic dev contract. The host must still authenticate real inputs and establish the actual evaluator task names. Sealed scoring remains **NOT_RUN**.

Run these groups from the same worktree with Windows Python 3.11. Each also runs its corresponding original group.

```text
python -IB ops/test_s0_05_projection.py test
python -IB ops/test_s0_05_projection.py contract
python -IB ops/test_s0_05_projection.py security
```

The wrapper checks the pinned S0-02 interpreter, lock, Inspect RECORD and source hashes against the W05 and S0-05 preflights. It runs a bounded child with Python network and subprocess calls denied and a disposable profile under the task packet. These checks use synthetic Inspect objects and the committed aggregate capture. They establish offline consistency only. They do not validate a live switch, authenticate an executable, recompute a score from a response or establish recovery. To roll back, omit the adapter and supply trusted, manually reduced inputs to the unchanged checker. The live evidence and independent review requirements below still apply.

## Public history

`historical(capture)` checks the six pinned aggregate observations separately against expected run IDs, suite sizes, statuses, model counts and recomputed accuracy. **Every historical per-sample verdict is unknown.** The SQL metadata rerun is a separate observation of the same task. No repair data are present.

| Suite and observation | Requested | Incumbent | Alternate | Correct | Wall seconds |
|---|---|---:|---:|---:|---:|
| SQL mixed baseline | hive-default | 13 | 3 | 16/16 | 33.461 |
| SQL direct | local-second | 0 | 16 | 11/16 | 11.923 |
| Extraction baseline | hive-default | 14 | 0 | 0/14 | 59.494 |
| Extraction direct | local-second | 0 | 14 | 0/14 | 37.244 |
| SQL reported fault | hive-default | 5 | 11 | 11/16 | 27.176 |
| SQL metadata rerun | local-second | 0 | 16 | 11/16 | 11.947 |

Whole-run wall times include multiple backends in mixed runs. GPU minutes and peak VRAM are whole-device observations, subject to sampling gaps and other users. Non-streaming calls expose neither TTFT nor decode-only throughput. Null GPU fields indicate missing measurements and missing sample fields are counted separately from measured zeros. No OBS or token reconciliation is inferred. As recorded in `docs/TELEMETRY.md`, original fault OTLP retained gateway startup tags. The metadata rerun cannot recover that run's raw request attribution.

The historical receipt describes a graceful server stop. The projection cannot authenticate raw logs, demonstrate a crash, prove present-day switching, measure OTLP coverage or independently establish restoration. S0-05 remains **BLOCKED** and fresh execution **NOT_RUN**. Isolated VERIFY still needs authorized fresh evidence, independent run and deployment bindings, before/after comparison against S0-01, verified repair isolation, private suite checks, measurement review and a different-family verdict. No holdout, model, owner settings or credential access is part of this check.
