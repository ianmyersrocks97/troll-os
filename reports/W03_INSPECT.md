# W03-INSPECT | Two development checks

**EXTEND** the [durable verification boundary](../scaffold/durable/hive_pipeline.py)
with [verify and replay](../scaffold/durable/inspect_verification.py). Inspect AI
0.3.297 owns both decorated scorers. The [existing host validator](W03_EXTRACT.md)
owns extraction shape and normalized support. The independent checkers and
[HIVE runtime, capability and Pantheon verification owners](W01_OWNERSHIP.md)
remain unchanged. This adapter has no registry, DBOS step, Store or receipt writer.

## Host contract

From the assigned integration root under Windows system Python 3.11 with `-IB`,
call `verify(job, {"completion": text}, policy=policy, binding_key=key)`.
The trusted host supplies a detached job, a fixed policy from the table and a
private random 32-byte key retained for replay. Project only completion text
from the durable output. Use exact built-in types, no extra fields and nonblank
UTF-8 strings. Completion is at most 2,048 characters. Job fields are `work_id`
(1–128 characters), `version` (string `1`), `route` and the single input below.

| Route | Host policy | Input | Inspect scorer |
|---|---|---|---|
| HIVE-156 | `inspect-readonly-count-v1` | `question` equal to the public customer-count question in `owned_pipeline.py` | `readonly_result_match` |
| HIVE-429 | `inspect-city-spans-v1` | `document` equal to one of the two synthetic `_DOCUMENTS` | `facts_and_spans` |

* SQL accepts one ASCII SELECT over the customers table with `COUNT(*)`,
  `COUNT(1)` or `COUNT(*) - 1`. Case may vary. A single exact
  lowercase sql fence with LF delimiters is optional. No suffix, comment,
  second statement or caller-selected database is accepted. The host can determine
  which expressions count every row from this grammar. Inspect uses the existing
  bounded read-only checker on the pinned public `shop.sqlite` and fixed count.
* Extraction requires unique JSON keys and the [exact fact schema](W03_EXTRACT.md).
  The host checks normalized quote support and offsets, then tests whether
  only the labelled fact was cited. It derives the target from the synthetic
  input. Only the scorer child creates the exclusive case file in fresh scratch.
* A valid evaluation returns `route`, `policy`, `inspect`, `scorer`, `schema`,
  `exact`, `accuracy`, `passed` and `binding`. Passing requires schema validity,
  exact semantics and single-sample Inspect accuracy 1.0. A sound negative
  has accuracy 0.0, `passed=False` and a binding. Invalid data, unsupported
  tests or rubric grading, stale pins, child faults, nonbinary metrics and
  disagreement yield `None`. No model, solver or Inspect eval loop runs.
* Keep evidence private. `replay(original, job, out, policy=policy, binding_key=key)`
  accepts only a complete prior pass after fresh scoring and constant-time
  HMAC-SHA256 comparison. The tag covers the job, target, exact completion,
  evaluator, decision, adapter hash, task and data pins and preflight digests.
  Replay invokes only the evaluator and records no external effect.

## Verification

Run [the checks](../scaffold/durable/test_inspect_verification.py) at
`D:/hive-work/hx-resume-20261213/integration` with the private packet present.

```powershell
python -IB scaffold/durable/test_inspect_verification.py test
python -IB scaffold/durable/test_inspect_verification.py contract
python -IB scaffold/durable/test_inspect_verification.py security
```

The host checks the W05 preflight, W03 probes, interpreter, lock, known RECORDs,
974 Inspect package files, local checker and task bytes and public database
before and after scoring. Each request starts a fresh pinned `-IB -S` child
with a 50-second timeout, an empty packet-local scratch directory, isolated
profile and no inherited model settings. It appends only the approved package
tree, skips bytecode caches, loads the checked task bytes and refuses shadow
checker imports. Python audit guards deny network and process launches and
restrict writes to scratch. Both coroutines must finish without suspension.
A fresh request challenge binds the response to the current pipe exchange.

Builder logs are private in `ledger/overseer/packets/W03-INSPECT/a1/builder-<mode>.log`.
The two scoring tests exercise six real completions, including an off-by-one
count and a wrong quote at real offsets. Four contract tests cover malformed
inputs, policy refusal and replay substitutions. Four security tests cover
producer fields, shadows, pin drift, metric disagreement, child faults and
cleanup. Fault controls use in-memory substitutions.

The trusted host, installed runtime and private packet remain assumptions.
Local hashes are limited to the named artifacts. Python guards do not isolate
arbitrary native code or a hostile producer. Live routes and sealed evaluation
remain **NOT_RUN**. W03 still needs human anchors and a separate engine context.
