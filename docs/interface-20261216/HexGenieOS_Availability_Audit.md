# HexGenieOS | HIVE availability and interface audit

16 December 2026 · Document review and read-only Windows diagnostic handoff

**Finding.** The last documented GPU reading fails the reserve requirement. The cause of that occupancy remains unverified. The local inference route also lacks proof independent of GPU capacity. No live PC, repository, raw Session 15 receipt or process telemetry was available for this audit.

## What the evidence supports

| Question | Evidence | Decision |
|---|---|---|
| Is the 16 GiB card missing memory? | The Revolving Integration Prompt §1 attributes 285 MiB **free** to Session 14. Cadence §3 repeats the figure. Neither supplies current total or process allocation. | If total was 16,384 MiB, 1.74% was free. Check reported total before inferring missing capacity. This percentage says nothing about GPU compute utilization. |
| Could another GPU job start? | 2,048 − 285 = 1,763 MiB short before the new job. | If the reserve must remain after admission, require free memory ≥ current reserve + incremental peak. At the old reading a 32 MiB allowance would require recovering 1,795 MiB. Check actual thresholds and leases. |
| Which process held it? | No simultaneous process and model measurements. | Unknown. Check resident model instances, context allocations, other inference servers, OBS, browsers, desktop graphics and other workloads. No evidence yet of a leak or duplicated model. |
| Why might HIVE still be unavailable with free VRAM? | Cadence §§3,8 restrict this interface track to fixtures and flag tokenizer/template issues. The integration prompt requires an isolated CPU route and controller evidence. | A working server, installed model or selectable character alone cannot prove a successful task. Verify each layer separately. |
| Is 120/144 current? | Cadence §§1,9 cite 120/144 with no runnable work. The earlier integration prompt cites 113/137. Both leave 24 unfinished. | The arithmetic agrees on the count only. Compare IDs, dependencies and reason codes in the latest ledger before claiming all 24 depend on G1. |

## First local action • capture without changing the workload

Run on the Windows host in PowerShell. This samples for about one minute. Use existing tools only. Skip the LM Studio command unless the app is already running. Do not launch providers, stop servers, alter settings, interrupt OBS or displace MOM Inc work. Keep raw output local.

```powershell
Get-Date -Format o
if (Get-Command nvidia-smi.exe -ErrorAction SilentlyContinue) {
    nvidia-smi.exe
    1..12 | ForEach-Object {
        nvidia-smi.exe --query-gpu=timestamp,index,name,memory.total,memory.used,memory.free,utilization.gpu --format=csv
        Start-Sleep -Seconds 5
    }
    nvidia-smi.exe
}
if ((Get-Process -Name 'LM Studio' -ErrorAction SilentlyContinue) -and
    (Get-Command lms -ErrorAction SilentlyContinue)) {
    lms ps --json
}
Get-CimInstance Win32_OperatingSystem |
    Select-Object TotalVisibleMemorySize,FreePhysicalMemory
```

1. Match the RTX adapter by name in Task Manager → Performance. Record dedicated total and used separately from shared system RAM. In Details, enable PID, GPU engine and dedicated GPU memory. Sort by dedicated usage and capture the top consumers at the same time. Windows WDDM can hide process values in NVIDIA output. Missing means unknown. Shared allocations can appear in several processes, so use the adapter total for overall usage.
2. Match process IDs to applications and loaded instances. Record model IDs, configured context, offload and active jobs where observable. Do not equate model file size, reported model size or system RAM with dedicated GPU usage. Record the current reserve, active leases and projected job peak independently.
3. Compare two naturally occurring states, such as active inference and idle after completion. Keep OBS and other work unchanged. If an instance later unloads normally, measure before and after. Attribute a quantity only if the change is isolated and repeatable. Otherwise report the largest observed consumers and unexplained remainder. A single snapshot cannot reconstruct Session 14.
4. Return a redacted table with timestamp, adapter, total/free range, utilization, top processes, model instances, reserve, projected peak, admission outcome and missing evidence. Exclude secrets, private paths, prompts and command lines. If free memory now clears the threshold, retire the stale GPU warning and examine route eligibility.

## G1 verification • separate integration track

Read the current scope, decision records, thresholds, queue and actual G1 acceptance matrix. Respect the active permissions for each track. Use the following checks only where authorized. Keep interface fixtures isolated.

- Inventory the approved local CPU runtime, model hash and provenance, matching tokenizer, pinned chat template, context and output limits. Name the exact missing file or failed check. Do not infer a mismatch from a missing receipt.
- Once permitted, prove zero GPU offload, restricted file access, local-only routing and absence of inherited provider credentials. Trace one fresh typed request from HIVE through policy, job, backend, validated answer, save, restart and reopen. Use a disposable profile. An unavailable test backend must prevent success.
- Record actual latency, peak RAM/VRAM, measured input/output tokens and evidence references. Mark unavailable counters unknown. Check required recovery and review criteria separately. Keep GPU concurrency, failover and release unproven until independently demonstrated.

## Amend the cadence before scheduling

| Issue | Correction |
|---|---|
| Wave 1 depends on GPU order 05a despite the reserve failure | Split headless replay and keyboard evidence from rendered acceptance. Run the former on approved synthetic fixtures. Keep rendered acceptance pending until admission and measurement. Never shut down the owner's model server for the offline test. Use an isolated unavailable test endpoint. |
| Proposed changes conflict with existing work orders | Record revised dependencies explicitly. WO-07 text checks can precede 05a. WO-10 ASCII can follow 07, with full glyph links still dependent on 02. If letters return, WO-23 still needs 02 even when Wave 2 never triggered the atlas upgrade. Define which 05 variant supports WO-25. |
| One test per packet conflicts with recurring checks | Use one composite test per packet with named results for snapshot, captions, effects-off and source labels. Begin WO-34/36 at the first widget. Keep the separate review. |
| A replay might look like a current diagnosis | Show source session, timestamp, age and REPLAY. Move the WO-32 resource display into Wave 1 using recorded and unknown values. Keep live collection separate. Distinguish installed, loaded, permitted, routable and verified for each capability. |
| UI-only measurements could be mistaken for WO-35 | Require the full run with inference and OBS at the live grid size, 30 active fps, p95 visual CPU under 3 ms, input under 100 ms and added RAM and VRAM each under 32 MiB. The 32 MiB target is incremental. |
| Scope and renderer availability remain assumptions | Reconcile WO-01–36 against scope and ledger before enqueueing. Confirm editable sources. If absent, hold renderer edits and continue permitted independent checks. Preserve original receipts and separate interface counts. |

**Evidence discipline.** Use one bounded evidence packet per check. Retrieve only the relevant decision, threshold and failing rows. Cap each model-assisted review at 2,000 input and 400 output tokens, checkpoint in 150 tokens or fewer and hand off evidence references. Track actual tokens per resolved check. Use no model calls for measurement or replay.

## Sources

- HexGenieOS_Interface_Cadence.md §§1–6, 8–10, supplied attachment.
- [HexGenieOS_Unified_Experience.md](https://chatgpt.com/library?file_id=libfile_fde3_f-ad46ed491b5481919e1cfd1d1ff83467_08dd7e10f8d081918b684a802f5b489c&account_id=personal), U1 and WO-04–36.
- [HexGenieOS_HIVE_Revolving_Integration_Prompt.md](https://chatgpt.com/library?file_id=libfile_fde3_f-0d2d182632548191a5b68e901f42e57a_08dd7e10f8d081918b684a802f5b489c&account_id=personal), baseline and §1.
- [NVIDIA System Management Interface](https://docs.nvidia.com/deploy/nvidia-smi/) · [LM Studio loaded models](https://lmstudio.ai/docs/cli/local-models/ps) · [Microsoft GPU memory accounting](https://devblogs.microsoft.com/directx/gpus-in-the-task-manager/)
