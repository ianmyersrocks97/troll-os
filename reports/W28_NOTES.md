# Windows synthetic notes

W28-NOTES extends the typed Genie controller. This is the deterministic fixture path only. The production journey still needs admitted local inference, independent review and the remaining G1 checks. Startup is manual.

## Use the controller

From the integration worktree in PowerShell, use the pinned Windows interpreter. The fixture profile stays in `runtime/w28-genie/notes`. Only the three reviewed pairs are admitted. Use `harbor`, `orchard` or `atlas`.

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
