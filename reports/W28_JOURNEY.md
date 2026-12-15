# W28 | Ask Genie on the local Pantheon desk

**EXTEND** W15, W04, W05, W06 and W08. This manual Windows path uses the existing HIVE operator and verifier registries. The two project fixtures exercise real execution, interruption and export. D1 remains open for Ian's two corpus folders and preferred formats. This build grants no new customer-data access, production approval or release clearance.

## Try it

Run from `D:/hive-work/hx-resume-20261213/integration` with the approved Windows installation and the original W05, W15 and W19 evidence present.

```powershell
$py = 'D:/Plans/hexGenieOS/runtime/python-no-build-s0-02-fix/Scripts/python.exe'
& $py -IB scaffold/workspace/genie.py desk
```

Press Enter after each key. Choose **1** for the brief or **2** for the comparison. **R** shows sources, query terms and file hashes. **P** shows the plan and permission scope. **M** queues that recipe. **H** holds it, **U** releases the hold, and **D** drains runnable work once. **O** verifies and reopens the selected result. **T** lists both jobs and their next actions. **Q** closes the controller. The command prompt works without the desk.

```powershell
& $py -IB scaffold/workspace/genie.py submit brief
& $py -IB scaffold/workspace/genie.py submit compare
& $py -IB scaffold/workspace/genie.py drain
& $py -IB scaffold/workspace/genie.py restart
$jobs = & $py -IB scaffold/workspace/genie.py status | ConvertFrom-Json
foreach ($item in $jobs) { & $py -IB scaffold/workspace/genie.py open $item.job }
```

`hold`, `resume`, `cancel` and `withdraw` each take the job ID. **C** cancels unfinished work. **W** withdraws access even after acceptance. Both are terminal for this fixture identity. A duplicate submission cannot restore consent. Copy the editable report elsewhere yourself before editing if you want to preserve the verified original. Edited originals fail verification and are retained during withdrawal.

Find each saved bundle in `runtime/w28-genie/desk/<job>/saved/`. Open `report.html` locally or print it. The other files are `report.md`, `evidence.json` and `receipt.json`. The profile is ignored by Git. There is no autostart, server, endpoint, model, GPU workload or change to Laya, Ruflo or any incumbent. Use `restart` after reboot. A project, ledger, profile or Store STOP blocks entry and dispatch. Never clear someone else's STOP. To roll back at the application level, quit Genie, leave its private profile in place, and launch the unchanged W15 sample with `& $py -IB scaffold/workspace/test_pantheon_desk.py desk`. W15 is a separate temporary site demonstration. It cannot read or migrate Genie jobs.

## What the two recipes share

| Recipe | Closed source set | Purpose |
| --- | --- | --- |
| brief | `docs/RECEIPT_RECONCILIATION.md` and `docs/REPAIR_LEASE_RELEASE.md` | Explain the recorded replay and cancellation behavior using cited passages. |
| compare | `reports/W08_DATA.md` and `reports/W08_PDF.md` | Compare the stated CSV and PDF contracts side by side. |

The scope comes from the W28 fixture brief. Each file has a raw SHA-256 pin including its checkout line endings. The host freezes nonblank UTF-8 lines with original byte locations. The registered C07 `pantheon.lexrank` operator uses tokenized BM25 on each fixed pool. This is deterministic extractive research over pinned files. There is no free-form planning, semantic index, model grading, relevance benchmark or external lookup. The injected-instruction control treats the passage as data.

`pan.support`, `submit`, `run`, `inspect_bound` and `list_bound` use one canonical HIVE work order. The registered operator runs under its original process and observation checks. Both S05 operator-envelope references must accept the independently specified line IDs. The document verifier separately rereads the source bytes, recomputes offsets and lengths, checks canonical evidence, compares the Markdown and parses the exported HTML. HIVE-049 is limited to this static template. The W08 PDF adapter supports bar geometry only, so these reports use HTML. W08 HIVE-023 packs the sorted report members in memory. Its canonical archive digest identifies the bundle. The W05 receipt records the S05 result, policy references and file hashes. Reopen repeats the checks and rejects changed bytes.

## Durability and controls

- Idempotency binds the recipe and plan version, input pins, capability digests and consent scope. One job ID links the Pantheon intent, Store, DBOS, result and receipt. HIVE's typed `delivery/<job>` events bind immutable before/after references for the delivery checkpoint. A torn projection, wrong database identity or changed application digest stops recovery. Application source digests normalize Windows newlines.
- The existing Windows process owner bounds the child at 90 seconds. The 95-second fenced lease checks both monotonic and wall deadlines. Re-entry takes a fresh generation under exclusive locks. HIVE has a 40-active-second CPU-only work order, at most two tries per ranking and 20 MiB disk admission. Hardware reservations use the development fixture. W06 preflight measures available RAM, free disk and CPU against 2 GiB, 1 GiB and 85% limits. No GPU or OBS sensors are invoked.
- Each job gets a private DBOS 3.7.0 SQLite system database, portable JSON serialization, a pinned application version and two recovery attempts. SQLite is for this single-host, serial local path pending D7. HIVE owns the queue. DBOS owns the two rank steps, seal and delivery. A fresh controller runs a finite drain. Two identical failures park the job for inspection. Three dispatches exhaust the allowance. No implicit unpark, busy loop or automatic consent renewal.
- A queued request can be held, resumed, cancelled, withdrawn or claimed. A claim can advance through staging to acceptance, yield to controls, recover under a new generation or park. Terminal acceptance can be withdrawn. A 24-hour job deadline limits fresh claims, including after holds. The exact transition table is `LEGAL`. DBOS errors and unavailable verifier or changed-source conditions fail closed.
- Process dispatch, ranking, staging, publication, reconciliation, acceptance and reopen use the scoped W04 gateway. Generated files are flushed and moved create-only with Windows write-through and bounded retries on sharing violations. Publication renames the verified directory on its own volume. On interruption after rename, the original receipt and export are checked before HIVE acceptance. Only run the fixed launcher in its trusted private profile. Python audit hooks and local hashes do not provide an OS sandbox against hostile native code or concurrent writers.
- Withdrawal tombstones the HIVE record first. It removes only matching managed input payloads and generated report, evidence and export bytes. The audit history, verifier observations, hashes and receipts remain. Modified files are preserved. Repeating withdrawal retries cleanup. There is no embedding, memory admission or remote cache. This is logical withdrawal, with no secure erasure claim.

## Builder checks

```powershell
& $py -IB -u scaffold/workspace/test_genie.py contract
& $py -IB -u scaffold/workspace/test_genie.py test
& $py -IB -u scaffold/workspace/test_genie.py security
```

The contract group creates a fresh private profile for each crash. To reproduce the before-publication path manually, choose a new eight-character lowercase trial suffix and keep the same prefix for every command. Use `compare` and `fault after` in another fresh profile for the other side. Fault arguments are refused on the desk profile.

```powershell
$trial = 'trial-' + [guid]::NewGuid().ToString('N').Substring(0,8)
$entry = @('-IB','scaffold/workspace/genie.py','_trial',$trial)
$request = & $py @entry submit brief | ConvertFrom-Json
& $py @entry fault before
& $py @entry restart
& $py @entry open $request.job
& $py @entry drain
```

## Observations and limits

The builder logs are local under `ledger/overseer/packets/W28/a1/`. Tests use disposable, separate profiles and the real native programs. Their IDs demonstrate reproducibility of the method. Use the persistent profile's own IDs when reopening work.

- `red-before.log` shows the missing entry point. The first launcher probes exposed Windows command-line audit formatting and asyncio's private socket pair. The allowed command lines are now exact. Only the standard library socket pair may bind and connect on loopback for the DBOS event loop. No listener is exposed by this application.
- `builder-contract-1.log` caught an illegal transition when recording a staged interruption. Recording that checkpoint without advancing it is now allowed. `builder-test-1.log` passed. The three concurrent second runs hit the 60-second process guard during storage contention. Those failed runs are retained. The final groups ran serially, reused one Store connection per synchronous step and adopted W05's 90-second process bound. The HIVE task budget stayed at 40 active seconds.
- `builder-contract-3.log` passed in 78.61 seconds. Before publication, `wo-bd670d7dcffb2715` exited 83 after 14.547 worker seconds and recovered in 10.093. After publication, `wo-7ee99e11aedc04dc` exited 84 after 13.328 and recovered in 9.375. The original receipt file identity survived. The DBOS process exited inside the delivery step. Its foreground launcher then returned. Each restart used a fresh controller. Both jobs had exactly two accepted rankings, one native result and one accepted delivery, even after resubmission.
- `builder-test-3.log` passed in 86.16 seconds. Keyboard input exercised both recipes, visible source and plan views, repeated submission, hold/release, drain, status and reopen. Direct CLI restart and open retained both manifest hashes and file identities. Changing a report prevented reopen. After withdrawal, no generated plaintext file digest from the two verified bundles was found anywhere in the profile. A user-edited Markdown copy remained intact and both reopens and duplicate submission were refused.
- `builder-security-3.log` passed in 121.12 seconds. Real cancellation, lease fencing, blocked cross-scope requests, a competing database writer, a torn private checkpoint, STOP, repeated pressure and denied verification all failed closed. The test injected disk exhaustion, malformed HTML and stale ownership at the delivery boundary. No fault case published. The code-version control perturbed the computed application fingerprint in the test process and refused a fresh claim. No pinned module was edited.

These are single-host builder observations, with Windows Job Object child containment. The trials did not cover machine power loss, real sleep/resume, hostile database substitution, an actual full volume, long-path stress or simultaneous GPU jobs. The keyboard check drove stdin through the displayed prompts. There is no claim of a human usability test, full W32 layout engine, phone connection, hardware validation or an independently graded Inspect result. The direct command fallback was exercised. Relaunching the original W15 surface is the rollback procedure and was outside these three W28 checks. Subscription token counts, GPU time, peak resources and cost per verified result were unavailable. No paid API was used. Review by a different family and any release decision remain separate.
