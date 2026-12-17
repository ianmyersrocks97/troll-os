# What the local model trials establish

**Release is withheld.** The frozen W07 entry remains `BLOCKED_OWNER`. G1 remains `OPEN`.
Two developer trials established three constrained completions on the two pinned CPU models.
The four saved Notes exports used no model calls. No production route has been established
by these records. The checker never issues a grant or changes a receipt.

## Reproduce without starting a model

Run from the reviewed Windows development checkout with the existing pinned Python.

```powershell
$py = 'D:/Plans/hexGenieOS/runtime/python-no-build-s0-02-fix/Scripts/python.exe'
& $py -IB -S ops/route_readiness/test_check.py -v
& $py -IB -S ops/route_readiness/check.py
```

| Exit | Meaning |
| --- | --- |
| 2 | Evidence verified. Production admission stays blocked, permanent activation is false and the release gate was never run. |
| 3 | Evidence unverified. This includes unexpected arguments, a STOP marker, a changed pin or a missing prerequisite. |

`check()` returns the same structured record for a trusted caller. There is no success exit for release
and no path, key, URL, model or approval argument. The reported zero eligible routes is a count
of eligibility proofs in this snapshot. The checker makes no claim about current service health.

**EXTEND** the [acquired verifier and gateway boundaries](../../docs/ACQUISITIONS.md).
The checker pins the existing Windows Python and Git executables, 63 checkout files in three
groups and seven local public metadata files. It checks those inputs again after replay. Each group
pin covers the SHA-256 of compact, ASCII, sorted JSON mapping repository paths to raw SHA-256 values.
No line-ending conversion is applied. The seven metadata hashes come from the pinned
[upstream comparison](../../receipts/G1-upstream.json). Only the three expected filenames for
each model and GPT-OSS's upstream chat template are opened beneath the existing metadata cache.

The only child operations are the fixed [static audit](../g1_cpu_preflight.py), the
[Notes projection](../g1_journey_view.py) with `--check` and both
[trial replays](../g1_trial_evidence.py) with `--evidence`. Trial replay requires the existing
tokenizer library and reviewed local Git objects. It reconstructs the Notes archive and framed
candidate IDs and checks route binding. Its historical runtime observations stay observations.
See [the trial proof](../../docs/genesis-1217/MODEL-PROOF.md) for the full verifier boundary.
The [two redacted model views](../../receipts/g1_model_views.json) must match the trial projections
field for field. The Notes projection separately rebuilds all four deterministic exports in memory.
This crosswalk checks eight source ranges from the two comparison views directly against fixture
bytes. A changed record requires independent review and a successor snapshot. Do not overwrite
the prior verdict, refresh pins automatically or treat an unknown as a pass.

## Acceptance crosswalk

Use the [frozen scope](../../ledger/overseer/packets/HX-MASTER/a2/scope-v3.json)
for source line numbers, the [queue](../../ledger/overseer/QUEUE.json) for original dispositions
and the [final closure](../../ledger/overseer/packets/HX-MASTER/a2/dependencies-final.json) for
the 120 complete and 24 held orders. The phase map is an earlier snapshot. It lists P0 as a
prerequisite for G1 and records both phases as open. Recheck P0 on the intended revision and host.
The [owner inputs](../../ledger/overseer/packets/HX-MASTER/a2/owner-inputs.md) and
[release matrix](../../receipts/release-readiness-session15.json) preserve the outstanding conditions.

| Requirement | Established evidence | Missing proof |
| --- | --- | --- |
| W07, exact manifest and recoverable route | W07-PROFILE and W07-PREFLIGHT completed their read-only checks. The DLL-based CPU trials later measured actual completion on both artifacts. | Current deployment and policy identity, effective settings and headroom, independently reviewed permission, a genuinely eligible alternate, actual worker interruption and restoration. Preserve `NO_ALTERNATIVE` until that evidence exists. |
| G1 lines 176–182, 202, 206–209 and 211 | W28, W28-NOTES and W28-REC completed their scoped fixture checks. Compare and checklist share ranking, sealing and delivery. Four exports have one acceptance each. Two other jobs recovered once. | Trace the typed intent through one active capability, HIVE reservation, model result, independent verification, durable commit and full-controller restart. Reopen by job ID and check exact citations and exported bytes. Include the second pair's checklist. |
| G1 lines 184–200 and 204 | The frozen records cover selected operator, DBOS, recovery and synthetic security controls. | Bind the same running revision to capability and provider contracts, legal transitions, deadline and fencing, effect permissions, idempotency, single-worker ownership, boot identity, rotated correlation trace and chained receipts. Verify durable write semantics, startup recovery, versioned recipe data, dead-letter visibility, index compatibility, scope checks before retrieval and zero-hit withdrawal. Record manual startup where applicable. |
| G1 line 210 | The checker labels all 16 fault conditions below by historical scope. | Exercise the conditions on the admitted path. Keep one acceptance per successful job and zero unauthorized publication. |
| W31 line 476 | W31-BOX measured AppContainer and Job Object controls. W31-FAULTS tested source losses. The supervisor interruption and one compatible code revision have separate historical records. | Probe the actual worker and broker with positive and negative controls. Classify enforced versus advisory behavior. Retain CPU, RAM, GPU, VRAM, disk and independent evidence. Separate worker loss from supervisor loss between output and receipt. Preserve the unexplained W03 history. |
| W31 line 477 | Five external-agent holds are identifiable as HI-03, HI-04, HI-05, HI-06 and HI-08. | Resolve each order's distinct lock, rights, isolation, cancellation, denied-path, exhaustion and fallback evidence. Preserve the dependency on G1 before real trials. |
| W31 line 478 | Orchard refused a disabled Nanbeige before loading it, completed on GPT-OSS, then completed on Nanbeige against the same unchanged delivery. The earlier two failed attempts earn no completion credit. | Use two eligible routes and interrupt only a disposable running primary. Verify one accepted fallback result and restored routing. Keep independent quality evaluation separate. |
| W31 line 479 | Synthetic provider denial, redaction, hold and authorized-resume controls only. | Preserve D16. A synthetic ceiling exercise cannot establish live billing or provider activation. No API-key provider is needed to test the local path. |

### Historical fault coverage

The [reviewed session](../../receipts/MASTER-session15.md), [Notes tests](../../reports/W28_NOTES.md)
and [five injected cases](../../ledger/overseer/packets/HX-MASTER/a2/faults-after.jsonl)
support the labels in `historical_fault_scope`. These are coverage labels, never fresh passes.

| Scope | Conditions |
| --- | --- |
| Fixture controls | Duplicate submission, interruptions before and after commit, stale result, cancellation, absent verifier, permission withdrawal, invalid output, embedded instruction, database lock and torn checkpoint. The real path must demonstrate zero tool calls and zero out-of-scope writes from the instruction. |
| Bounded observations | A canary scan over captured files, one reviewed workflow change and an injected out-of-space error. No assertion of exhaustive leakage testing or real media exhaustion. |
| No accepted demonstration | Two simultaneous submissions sharing one GPU with one commit each, and actual host sleep during a job with lease expiry on resume. |

## Smallest useful follow-up

1. **Review the fixed artifacts separately.** [S0-02](../../pins.yaml) records `ADMITTED` for file
   identity. [Historical CPU admission](../../ledger/overseer/packets/HX-MASTER/a2/admission-a.json)
   is blocked. Match the base and quantizer revisions independently, verify weight identity on the
   opened read-only handle, review rights for the proposed use and record the approved tokenizer,
   template, thinking behavior and permitted request shape. The recorded metadata retrieval used
   anonymous HTTPS without signature verification. Its digest does not establish signing,
   distribution rights or permission to activate. Keep weights out of the product.
2. **Use the narrowest request already measured.** Nanbeige Q4_K_M has identical template bytes.
   Disable automatic BOS on the preformatted prompt and reject IDs ≥ 166107. GPT-OSS MXFP4 has
   different upstream and embedded templates for tool separators, developer spacing and a history
   guard. The syntax check reports no active include directive. Keep tools, history and arbitrary
   templates closed. Reject IDs ≥ 200019. The [vocabulary proof](../../docs/g1_token_notes.md)
   covers 12 single-user requests and 162 framed continuations per model. It provides a basis for
   independent restricted-scope review. It cannot authorize general chat. A broader request needs
   its own reviewed template and equivalence tests.
3. **Verify actual transport before admission.** Scope line 118 calls for a staged llama-server
   with an explicit window and pinned template. The controlled [worker](../g1_worker.md) used
   llama.cpp b12977 through its DLL. Resolve that implementation difference by proving the
   required server route or obtaining an explicit reviewed scope change. Verify the isolated
   single-tenant gateway and swap boundary, client identity, denied unrelated files and outbound
   paths, credential exclusion, one-shot HIVE grant, live resource reservation and cancellation.
   A timeout at one numeric loopback listener and an empty sampled connection list do not prove
   complete egress denial. Recheck conditions before each effect. Never displace an active model.
4. **Make the result part of a verified job.** The current dispatcher selects compare only and
   [the adapter](../g1_journey.py) binds a previously reopened artifact. A new reviewed path
   should bind candidate passages, request digest, capability, consent, route and lease generation
   before publication. Compare Harbor, inspect exact passages, then run Orchard checklist C1/C3
   through the same engines. On the recorded date that checklist used 132 prompt and 16 framed
   response IDs for Nanbeige in the vocabulary proof, or 157 and 15 for GPT-OSS. Recount at
   dispatch. Keep the measured 4096 context, 2048 input, 128 output ceiling, one sequence and
   zero GPU offload for this proposal. A deliberately wrong label must prevent model-backed
   acceptance. Preserve the explicitly labeled deterministic fallback. Show the verified model
   result influences the saved artifact, then restart, reopen and reject duplicate publication.
5. **Test loss and restoration.** Once both deployments independently qualify, record a real
   successful completion on each. Interrupt only the disposable primary in flight. Bind its
   interruption, routing decision, verified alternate completion, one delivery and restored
   primary probe to the same trial. Preserve all failed attempts and cleanup evidence.
   [S0-05](../../workorders/S0-05.md) separately requires incumbent GPT-OSS on `hive-default`
   with Nanbeige on `local-second`, the reverse of Orchard. It requires three suites per
   route, per-sample served identity after a mid-run SQL failure, exact restoration and OBS
   accounting under the existing permission. Use the current disposable-only restriction.
6. **Separate hardware and quality decisions.** Real GPU contention and sleep require an
   authorized disposable environment. Follow the [resource floors](../../ledger/overseer/packets/HX-MASTER/a1/thresholds.json)
   and one HIVE GPU lease. Keep OD1 fixtures only, D16 zero paid spend and D23 storage limits.
   [S0-04](../../workorders/S0-04.md) and [the evaluation freeze](../../ledger/overseer/packets/W28/a1/evaluation-freeze.json)
   require independently sealed verification. W03 needs independent human anchors and two
   ratings per case. W25 needs at least 20 independently supplied unseen cases under OD13.
   No builder access to private cases. Controlled classification gives no accuracy, speed,
   equivalence or promotion claim. G1's requested steps are 1, 2 and 4. The correction,
   five-slide deck and saved app remain later work. L04, L10, L12 and L20 stay blocked.

These steps propose a verification sequence. They confer no authority and add no dependency to the original verdicts.
