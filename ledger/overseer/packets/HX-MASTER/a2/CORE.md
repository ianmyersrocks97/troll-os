# HexGenieOS × HIVE | Self-hosting OS, Freefall integration and parallel build

16 December 2026 • Version a2 • Supersedes the 16 December "Freefall integration and parallel build" prompt • Paste this entire file into the coding agent with access to the existing HexGenieOS checkout. On first read, save each Annex to `packets/HX-MASTER/a2/` and retrieve it by section afterwards.

# CORE

## Execute now

Continue the existing build from the newest verified revision. Implement, run, inspect, repair and retest. All 17 track rows in Annex D are active now. This file lifts six earlier project restrictions for this build only: sequencing, fixture-only, stage approval, campaign time, iteration count and the zero-dollar rule. Record the lift once in the owner ledger with this file's SHA-256, build ID a2 and expiry 30 December 2026. Preserve history. Reconcile running jobs by ID and lease before starting missing work. Do not restart completed work, create a second scheduler, stop at a checkpoint or wait for another "continue."

Every decision this build needs is already made in Annex A. Do not ask the owner to choose anything. Where a decision says NONE, use the local equivalent and move on. A few steps need the owner's hands rather than a decision. They are listed at the end, are optional, and never block other work.

Not lifted: security controls, privacy rules, sealed material, the write scope, effect confirmation and gate order. Where repository instructions conflict with this file, this file wins only for the six lifted restrictions. Otherwise the stricter rule applies. G2 engineering starts now where independent. G2 is not reported as passed before G1.

## What this build is for

1. One installable HexGenieOS image that carries HIVE and Genie and works on first boot with no setup choices.
2. It improves itself from first boot under the no-regression rule.
3. The working Windows system moves into it through a verified transfer bundle, on this one machine, with Windows left intact until parity is proven. There is no second computer.
4. T3 Code runs inside it, so development of the OS continues from inside the OS and from the phone.
5. Freefall is a replaceable desktop capability, per Annex C.

## Recover state without resetting it

Read applicable repository instructions, current branch, HEAD, dirty paths, running workers and latest receipts including Session 15 or later. Resolve `ledger/overseer/{HANDOFF.md,summary.json,OWNER_QUEUE.md}`, `packets/HX-MASTER/a1/{scope.md,thresholds.json,unblocks.json}`, the release matrix and actual G1/G2 definitions. Reconcile WO-01–36, W14-GUEST, W23, W28, W34 and newer IDs. Reuse matching records. Session 14 fixture passes and the old 285 MiB free GPU sample are historical. Inspect current evidence before changing any status. Preserve prior failures and sealed fixtures. If a referenced file is missing, mark the dependent work blocked. Do not reconstruct it.

## Priority

- Path A: Freefall acquire → MCP connect → HIVE contract → Windows proof.
- Path B: bootc image → first-boot self-test → transfer bundle → parity → T3 Code inside.

Desktop-input and GPU leases go to Path A first, then tracks 09, 02, 05, 06. Path B is CPU, VM and headless work and runs alongside. Serialize shared desktop input, GPU leases and writes to overlapping files. A substantive action is a receipt with command, exit code, artifact hash and revision. A queue entry alone does not count as started. If something is missing, complete the available portion, record the exact dependency and wake condition, then take the next ready task.

## Stop-the-line

On any wrong-target effect, input after stop, write outside the write scope, unexpected outbound connection, action in a non-allowlisted window, or builder read of sealed material: release input, set every surface to Guide, suspend Background and Drive on every track, and write an incident record with evidence. Continue only tracks that send no desktop input. Resume input work only after the cause has a failing test that now passes.

## Run budget and done

Each run: at most 10 hours wall clock, 6,000,000 model tokens, 3 distinct methods per failure. On any cap, write the handoff and end. Append a heartbeat line to OWNER_QUEUE.md every 30 minutes. A track is complete only when its required proof has a receipt at the exact revision. Write a `done_when` line per track into `packets/HX-MASTER/a2/scope.md` before starting it.

---

