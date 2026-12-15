# W03-RUBRIC | Synthetic calibration rehearsal

**EXTEND** the [durable extraction verifier](W03_EXTRACT.md) for [W02](W02_CATALOG.md)
master HIVE-566. The [adapter](../scaffold/durable/rubric_verification.py) uses
the HIVE-429 city example from [W03-INSPECT](W03_INSPECT.md). ALT pointers remain
separate. The current host has no admitted human anchors or independent human
calibration. **Rubric score stays unknown** (`None`) on every path. Human review,
live Inspect and routes, sealed evaluation and wider W03 acceptance remain
**NOT_RUN**. No grader, learning, admission, registry, Store or receipt writer.

## Host boundary

Call `verify(job, out, binding_key=key, today=day)` under isolated Python 3.11.
Only `out` comes from the producer, exactly one completion string of at most
2,048 characters. Use the existing detached version 1 job with `_DOCUMENT`,
a private random 32-byte key and a trusted integer day. The host fixes the
target and loads the LF-pinned incumbent from checked bytes. Its unchanged
`verify` validates the scorer bytes, exact facts and span support. A bound
incumbent verdict survives missing or bad review evidence as a separate
fallback. A null incumbent means no usable deterministic decision.

The optional `synthetic` argument accepts only the in-memory control format
in the [tests](../scaffold/durable/test_rubric_verification.py). A host HMAC
binds the exact incumbent tag (job, target, completion and decision), example
thresholds, rubric and calibration versions, roles, dates, anchors, pairs and
marks. Recompute the proposal SHA-256 and compare the ordered document hashes
against two fixed disjoint five-item sets outside this case. The producer,
anchor and two reviewers have separate synthetic roles. Trusted inputs,
interpreter, key custody and process separation are assumptions. Neither
role names nor tags establish human identity, independence or genuine
held-out provenance. There is no human authorization path here.

## Example controls only

City coverage and support use grades 0 for missing, 1 for present without
support and 2 for supported. These thresholds illustrate test boundaries
and carry no operational authority. Reference precedes calibration, which
cannot postdate the proposal review. Maximum ages are 90, 30 and 7 days
respectively. Each cohort needs all three anchor levels among complete pairs.

| Aggregate over reference and simulated held-out calibration | Inclusive example bound |
|---|---|
| Lowest fraction of items with both labels | ≥ 80% |
| Lowest reviewer match rate against anchors on complete pairs | ≥ 75% |
| Lowest reviewer agreement rate on complete pairs | ≥ 75% |
| Largest absolute change in one reviewer's anchor match rate | ≤ 20 percentage points |

Exact fractions determine the comparisons. Proposal marks must agree and
average at least 75% of the scale. A synthetic `would_meet` also requires
the exact incumbent pass. A perfect rehearsal still reports
`missing_human_anchors`. Keep aggregate diagnostics private. Use
`audit_matches` with the original tag and detached inputs to rescore and
compare the HMAC over day, evidence and outcome. Matching an abstention
only confirms reproducibility. No labels or identifiers enter diagnostics.

## Builder checks

Python 3.11.9, all exited 0 at the assigned integration root. Private logs
are under `ledger/overseer/packets/W03-RUBRIC/a1/builder-<mode>.log`.

```text
python -IB scaffold/durable/test_rubric_verification.py test
python -IB scaffold/durable/test_rubric_verification.py contract
python -IB scaffold/durable/test_rubric_verification.py security
```

Four scoring tests cover the real wrong-city span with maximum marks,
missing evidence, exact boundaries, disagreement and drift hidden by equal
means. Four contract tests cover dates, panel and item reuse, stale claims
and replay substitutions even at identical aggregate scores. Two evaluations
and one replay made three incumbent calls, opened only the scorer for reading
and preserved inputs. Three security tests cover malformed and nonfinite
values, forged outcomes, altered limits, pins and redaction.
