# W25-SHADOW | Corrections in open synthetic extraction

**EXTEND** [W03-HOST](W03_HOST.md) for one offline comparison. The fixed HIVE-429
child and the [exact verifier](W03_EXTRACT.md) are reused unchanged. **PASS**
for the development observation only. The original host remains the default.
No model, registration, learning state, routing, skill, Store or service changed.

## Reproduce

At the assigned checkout root with private packets present, run each command once.

```powershell
wsl.exe --distribution hexgenie --user hexgenie --cd /mnt/d/hive-work/hx-resume-20261213/integration --exec /usr/bin/python3 -IB scaffold/durable/test_extraction_shadow.py test
wsl.exe --distribution hexgenie --user hexgenie --cd /mnt/d/hive-work/hx-resume-20261213/integration --exec /usr/bin/python3 -IB scaffold/durable/test_extraction_shadow.py contract
wsl.exe --distribution hexgenie --user hexgenie --cd /mnt/d/hive-work/hx-resume-20261213/integration --exec /usr/bin/python3 -IB scaffold/durable/test_extraction_shadow.py security
```

The [comparison](../scaffold/durable/extraction_shadow.py) checks the preregistered
`ledger/overseer/packets/W25/a1/s9-shadow-plan.json` SHA-256
`a22e4f6b1180e4c24331731a918bb3e7b1d5feee2d81c3a5ea10d9dfc26ef838`,
its source and receipt pins, the catalog and the W11 candidate restriction.
The [checks](../scaffold/durable/test_extraction_shadow.py) print redacted
results only. Private logs are in `ledger/overseer/packets/W25-SHADOW/a1`.

## Frozen procedure

This artificial grammar applies only to these two open cohorts. Lowercase
`name`, `city` and `code` introduce facts with colon and space at line start.
A standalone lowercase `correction` line updates just the immediately following
field. The latest such update wins. Other repetitions leave the first value
in force. Absent facts are null. Each host target supplies its own manually
assigned quotes and Unicode starts. Ends are exclusive.

1. Rotate the three rules across six development jobs. `project(document, rule)`
   leaves `first` unchanged. For `last` and `correction`, replace only surplus
   four-letter labels with spaces. Keep values, line endings and offsets.
   Only the resulting document goes to the restricted worker.
2. Score all three fields together with the original job, target and raw
   completion. One wrong span loses the entire case. Select the unique highest
   exact count, keeping `first` on any top tie. Missing scores block selection.
   Seal this decision before decoding the ten new jobs. Both IDs and texts
   must be disjoint.
3. Alternate baseline first and selected first across those pairs. A favorable
   observation requires more exact successes, zero regressions and no unknowns.
   One producer invocation per arm per job, no retries. Costs count calls to
   the fixed host producer. The measured run also counted actual launches.

## Builder observation

| Batch | Rule | Producer calls | Exact | Wrong | Unavailable | Producer + verification seconds |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| Development | first | 6 | 2 | 4 | 0 | 0.585 |
| Development | last | 6 | 4 | 2 | 0 | 0.582 |
| Development | correction | 6 | 6 | 0 | 0 | 0.595 |
| Evaluation | first | 10 | 4 | 6 | 0 | 0.952 |
| Evaluation | frozen correction | 10 | 10 | 0 | 0 | 0.952 |

Development exact passes were D2 and D5 for first, D1/D4/D5/D6 for last,
and all six for correction. D1's first answer quoted a real, earlier value at
valid offsets. D2 exposed the last rule's false positive. The full run took
4.481 s including projection, checks and sealing, before replay and controls.

| Evaluation cases | First exact | Correction exact | Pairs |
| --- | ---: | ---: | ---: |
| E01, E03, E05, E07, E08, E10 | 0 | 1 | 6 wins |
| E02, E04, E06, E09 | 1 | 1 | 4 ties |

Zero regressions, double misses or unknown pairs. E03 changes two fields, E05
updates one twice and E10 ends with a distractor. E08 repeats identical content
at different positions. Only the later span passed. E04 and E09 test invalid
markers or intervening lines. E06 has no usable facts. These open examples
give no estimate of performance on independent or natural documents.

## Evidence and limits

Use a fresh private 32-byte key per run. `run(binding_key=key, cancel=event)`
returns private evidence and two summaries. Retain the original evidence and
key only in trusted memory. HMAC-SHA256 covers the staged records, source and
fixture identities, order, roles, rule, costs, outcomes and raw observations.
The evaluation tag includes the frozen development witness. Each verifier tag
also covers the original job, reference, answer, policy, scorer and decision.
`replay(original, binding_key=key)` rechecks the original scores including
bound misses, returning both summaries or `None`. Unavailable evidence earns
no score. A cancelled run aborts. Replay issues no producer calls or selection.

* `builder-test.log` exited 0 in 9.007 s. All 38 handshakes delivered document
  bytes only. Replay ran 38 fresh verifications. Changed costs, evidence,
  order, selection, key and activation claims were rejected. A separate
  rollback control bypassed the projection through the original host and
  reproduced its earlier-value error.
* `builder-contract.log` exited 0 in 2.334 s. Tests included invalid inputs,
  ties, regressions and injected missing evidence. These injected outcomes
  are excluded from the measurement.
* `builder-security.log` exited 0 in 0.693 s. Simulated STOP and pin drift
  blocked dispatch. Controlled cancellation after a real second handshake
  killed that child and prevented another launch. Tests checked reaping,
  closed pipes, stable descriptor counts and removed scratch.

One child at a time, at most 2,048 input characters, fixed four-second exchange,
96 MiB child address space and two CPU seconds after startup. W03 retains its
50,000-character and 200,000-byte transport limits, two scratch sentinels
(41 logical bytes total) and Landlock checks. No experiment files are created
by the comparison. These bounds assume the trusted checkout, interpreter,
host and key custody. There is no general isolation or kernel disk quota claim.
Peak RAM/VRAM and builder subscription tokens were unavailable. Experiment
model calls, model tokens and paid API spend were zero. GPU use was unnecessary.

The [W11](W11_RECIPE.md) sidecar remains `can_promote: false`. Promotion,
sealed retention, live routing, training and resource governor integration
remain **NOT_RUN**.
