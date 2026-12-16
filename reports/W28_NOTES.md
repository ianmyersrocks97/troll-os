# Windows synthetic notes

W28-NOTES extends the typed Genie controller. This is the deterministic fixture path only. The production journey still needs admitted local inference, independent review and the remaining G1 checks. Startup is manual.

## Use the controller

From the integration worktree in PowerShell, use the pinned Windows interpreter. The fixture profile stays in `runtime/w28-genie/notes`. The original `ask` command accepts only `harbor`, `orchard` or `atlas`. The separate `sample` command generates a fresh disposable pair inside the profile.

```powershell
$python = 'D:/Plans/hexGenieOS/runtime/python-no-build-s0-02-fix/Scripts/python.exe'
$app = 'scaffold/workspace/genie.py'
& $python -IB $app notes help
$question = 'Using only these local notes, what changed between the two versions? Cite each change and save an editable summary.'
$comparison = & $python -IB $app notes ask harbor $question | ConvertFrom-Json
& $python -IB $app notes drain
& $python -IB $app notes open $comparison.job
$list = & $python -IB $app notes checklist $comparison.job C1 C3 'Make those my checklist.' | ConvertFrom-Json
& $python -IB $app notes restart
& $python -IB $app notes open $list.job
```

Use the IDs shown by `open` to select two changes. Their order is normalized. `status` lists the jobs. `restart` recovers pending work and skips committed jobs. `hold`, `resume`, `cancel` and `withdraw` each take one job ID. Withdrawal revokes matching derived checklists and removes unchanged generated inputs and exports. Preserve edits separately from the committed copy. Reopening checks every sealed byte.

## What is verified

* The controller pins the reviewed manifest and admits only the two exact paths and hashes for the requested pair. No external paths, free-form instructions, credential access, model calls or network are needed.
* Whole UTF-8 lines form windows of at most 1,536 bytes. The comparison excludes shared occurrences and links changed ISO dates with matching surrounding text. An unrelated removal and addition remain separate. The scope is line-level changes in these pinned fixtures. It does not detect moves or perform semantic inference.
* The two Pantheon C07 operations verify every changed passage against the S05 reference contract. The same DBOS workflow, HIVE Store, permission checks, fenced publication, HIVE-049 document binding and HIVE-023 packaging apply to comparison and checklist. Reuse means the same engines run on each job. The checklist validates its parent and rechecks the sources.
* `open` exposes exact text, project-relative source paths, SHA-256, line numbers, zero-based byte offsets and byte lengths. Each job seals `evidence.json`, editable `report.md`, static `report.html`, `report.pdf` and a receipt. The bounded single-page PDF text profile parses the xref, page tree, stream length, operators and cited text before acceptance. W08's bar-chart PDF profile is unchanged.
* Existing desk and local commands retain their document bindings. Windows binds the adapter in a dedicated process, leaving the Linux payload unchanged. No extra task store or approval service is introduced.

## Reproduce on disposable profiles

```powershell
& $python -IB ledger/overseer/packets/HX-MASTER/a1/question.py
& $python -IB scaffold/workspace/test_genie_notes.py test
& $python -IB scaffold/workspace/test_genie_notes.py contract
& $python -IB scaffold/workspace/test_genie_notes.py security
```

The test group checks both pairs, two selected changes, bounded oversized input and the explicit no-model fallback. Contract tests interrupt both sides of publication and inspect the Store, operator attempt counts and on-disk receipt identities for duplicate effects and receipts. Security tests cover bad instructions, invalid selections, changed bytes, malformed documents, cancellation and consent withdrawal.

## Pantheon WO-06 and WO-13 on Windows

Run from `D:/hive-work/hexgenie-tasks/a2/integration` with the interpreter and app paths above. The original pinned preflight in the Session 15 checkout is still required. The a2 launcher checks the same pinned dependency bytes with Windows line endings normalized before importing local code.

```powershell
$draft = & $python -IB $app notes sample | ConvertFrom-Json
$revision = & $python -IB $app notes correct $draft.job 'Only include changed deadlines and cite both documents.' | ConvertFrom-Json
& $python -IB $app notes hold $revision.job
& $python -IB $app notes resume $revision.job
& $python -IB $app notes restart
& $python -IB $app notes open $revision.job
& $python -IB $app notes slides $revision.job
```

Correction is available before publication on the generated sample. Wait for a running worker to stop or hold at a checkpoint. Correction locks the worker slot and records the replacement instruction in the same HIVE cancellation event as the original job. The replacement links to that job and rechecks its tombstone and source hashes. Repeating the correction recovers the same successor. An ordinary cancellation never grants correction rights. Withdrawal of the original also withdraws the successor.

Only paired, changed ISO deadlines become tasks. Slash dates are reported for review and never scheduled. The slide view returns structured JSON with both citations per slide and the verified artifact digest. It does not publish a second checklist. This fixture format supports two changed rows per document. Untrusted text does not select the files or actions.

```powershell
& $python -IB $app notes status
& $python -IB scaffold/workspace/test_genie_notes.py deadlines
```

The trial forcibly exits two workers before publication, rejects an invalid correction and a resume against the superseded job, then reopens the corrected export in another process. The target check exercises typed job routing. It supplies no evidence of GUI focus transfer, physical Android handoff, guest execution, personal documents or model quality.

### Pre-change deliveries

`& $python -IB scaffold/workspace/test_genie_notes.py legacy` creates a disposable Harbor export using the two hash-pinned historical Notes modules, reviewed DBOS app ID and current a2 packer bytes. A fresh controller opens the accepted export and verifies that its seal has not changed. The test denies resubmission, a forged grant and a staged record, then withdraws the export twice to exercise cleanup retry.

Only the exact historical application, Notes adapter, whole fixture specification and known file-pack digests qualify. Read access still requires a committed, accepted result and all existing source and receipt checks. Historical work cannot resume through this path. A committed tombstone remains eligible only to retry withdrawal.
