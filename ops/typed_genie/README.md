# Typed Genie for Pantheon Notes

Compare two versions of a local **synthetic sample** and turn any two cited changes into a checklist. Harbor and Orchard are the only inputs. The questions below are fixed. No personal notes, paths, URLs, free-form prompts, shell commands, credentials or provider responses are accepted.

The result comes from deterministic local computation. Each submission uses the released W28 Notes controller, the HIVE work order, two verified Pantheon ranking steps, DBOS delivery and the existing Markdown, HTML and PDF export. No inference is requested. Production admission stays `BLOCKED` and activation stays off.

## Try it in Windows PowerShell

Use the pinned interpreter in the Genesis development checkout. The first comparison creates a local profile. The help command creates nothing.

```powershell
Set-Location -LiteralPath 'D:\hive-work\genesis-1217'
$python = 'D:\Plans\hexGenieOS\runtime\python-no-build-s0-02-fix\Scripts\python.exe'
$genie = 'ops\typed_genie\genie.py'
& $python -IB $genie help
& $python -IB $genie ask harbor "Using only these local notes, what changed between the two versions? Cite each change and save an editable summary."
& $python -IB $genie status
```

Copy the printed job ID into `$job`. The example ID below is a placeholder. Every invocation starts a fresh controller process.

```powershell
$job = 'wo-0123456789abcdef'
& $python -IB $genie open $job
& $python -IB $genie cite $job C1 before
& $python -IB $genie cite $job C1 after
& $python -IB $genie checklist $job C1 C3 "Make those my checklist."
& $python -IB $genie restart
```

Each change has an ID. Choose two distinct IDs from the comparison. The checklist gets its own job ID. Opening it also verifies the parent comparison. A removed line has no after passage and an added line has no before passage. Each citation gives a path relative to the released integration tree, a SHA-256 file digest, a one-based line number and a zero-based UTF-8 byte offset and byte length. Line endings are excluded from the quoted length.

For Orchard, the short form expands to the same fixed question. This example reads the controller's structured reply and reuses the actual job ID.

```powershell
$orchard = & $python -IB $genie --json compare orchard | ConvertFrom-Json
if ($orchard.ok -and $orchard.result.verified) {
    $orchardId = $orchard.result.job
    & $python -IB $genie checklist $orchardId C2 C3
    & $python -IB $genie open $orchardId
}
```

The console prints paths to the verified Markdown and PDF. **Copy the Markdown before editing** if you want the original to remain verifiable. A modified original closes verified access to that result and any dependent checklist. The controller does not replace your changes.

## Queue, restart and stop

- `queue compare harbor` and `queue checklist JOB C1 C2` submit work without launching the worker. Repeat submission resolves to the existing job. Selection order does not create a second checklist.
- `run JOB` processes one job. `hold JOB` and `resume JOB` pause and requeue work. A paused job stays paused across restart.
- `status` lists IDs and rechecks accepted results. `restart` visits pending work, retries within the released controller's limits and rechecks accepted results. A staged directory alone gives no access. A new process must regain authority and reconcile the seal.
- `cancel JOB --confirm` permanently cancels unfinished work. `withdraw JOB --confirm` revokes a result and cascades from a comparison to its checklists. It removes unchanged generated material, preserves edits and retains audit records. The same recipe cannot be resubmitted after cancellation or withdrawal in this profile.
- A profile `STOP` flag or an existing project stop prevents processing. The command never removes these flags. A changed adapter, dependency, policy, input, receipt, output or workflow closes the affected path. Review the original version and local resources before retrying. A parked job requires review.

Use `--json` before a command to read the `typed-genie-v1` envelope. An exit code of 0 means the requested operation returned normally. Check `result.verified` for actual acceptance. A queued, held or withdrawn job has no verified output. Code 2 means a request was refused or verification could not finish. Code 3 means execution remained interrupted or parked, or an inventory contained unavailable jobs. Diagnostic replies omit underlying exception text.

## Local boundaries and verification

The only persistent application profile is `D:\hive-work\genesis-checks-1217\typed-genie\notes`. The existing released launcher fixes its own storage inside `D:\hive-work\hx-resume-20261213\integration`. This host uses that release's pinned modules in place and relocates application state to the separate development profile. It never opens the sealed trial profiles. The established W28 local permission decision still runs for every governed action. No network gateway or model route runs.

The host requires Python 3.11.9 with `-IB`, the exact G1 adapters, W28 release, existing pinned interpreter dependencies, pre-existing checks directory and the released HIVE sources at `C:\hive-work\cmp`. It honors the G1 launcher's disk and free-memory floors. It does not install dependencies or change host configuration. The worker runs in a Windows kill-on-close job and only the existing fixed ranking and verifier argv are admitted. The Python audit hook restricts application writes and subprocesses, with the existing Windows asyncio private socketpair exception. These checks assume trusted local code and an owner-controlled filesystem. They provide no general sandbox for arbitrary programs.

Opening a result requires all of the following.

1. W28 revalidates consent, exact input digests, the current capability plan, both S05 verdicts, the HIVE result, the receipt, and all four export members.
2. A separate byte-line comparison independently reconstructs the complete changes and selected subset from the pinned source pair. It never consults answer keys. Duplicate lines count separately. Unchanged embedded instructions disappear with the other common lines.
3. Read-only HIVE and DBOS checks require one committed delivery, one ranking attempt per step, one successful workflow and the ordered rank, rank, seal and deliver outputs. The two saved verdict IDs, seal and delivered artifact must match the actual receipt. DBOS recovery count is distinct from controller dispatch count because an owner can exit before DBOS starts.
4. The G1 adapter rebuilds the canonical archive and request, then independently reopens the job with no completion. Only correlation hashes appear in the result. There is no answer, inferred classification or dispatch authority.

The source of the displayed comparison is the verified sample itself. Earlier inference receipts described in [MODEL-PROOF.md](../../docs/genesis-1217/MODEL-PROOF.md) are independent historical trials and never satisfy a new job. A future separately approved inference driver would need its own route, model, tokenizer and worker admission. It would have to recreate the packet with `g1_journey.request`, keep the trusted request ID, and use `g1_journey.resolve` against a fresh authorized reopen. This CLI accepts no completion or inference switch.

## Reproduce the tests

From the same checkout and interpreter, run the fast offline checks first. The integration commands each create a private, randomly named `trial-xxxxxxxx` profile in the checks directory. They never use the normal `notes` profile. The full round trip takes several minutes.

```powershell
& $python -IB ops\typed_genie\test_genie.py
& $python -IB ops\typed_genie\test_fencing.py --integration
& $python -IB ops\typed_genie\test_roundtrip.py --integration
```

The fencing test changes a disposable input and checks denial before dispatch. It then transfers a real HIVE lease, checks that the previous owner cannot publish, cancels the job and checks that a stale adapter fingerprint prevents a fresh restart. It never changes the adapter source.

The round trip executes actual local HIVE and DBOS work for both pairs and checklists. It ends workers before and after publication, exits a controller with a live lease, and reopens by job ID in fresh processes. Checks include duplicate submissions, immutable file hashes and file identities, blocked staging reads, pause and resume, cancellation, edit preservation, cascading withdrawal and STOP. Successful runs remove only their own validated disposable tree. A failed run leaves its private trial intact for diagnosis.

This is a developer-only compute path. It does not establish the complete G1 release gate, inference acceptance for these jobs, physical reboot recovery, GPU contention, guest packaging or access to real documents.
