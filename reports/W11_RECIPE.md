# W11 | Transfer a site preview between portfolios

**EXTEND** the W01 work-order path. Two independently checked development jobs
produced one X02 **candidate**. Activation, installation, promotion and release
are NOT_RUN. The operator route stays unchanged.

## Reproduce

From the assigned integration root, with Windows Python 3.11 and both pinned
preflights present, run each group once.

```powershell
python -IB scaffold/runner/test_site_recipe.py test
python -IB scaffold/runner/test_site_recipe.py contract
python -IB scaffold/runner/test_site_recipe.py security
```

The launcher starts only the approved S0-02-fix interpreter, with an allowlisted
environment, a private profile and HIVE_RESOURCE_FIXTURE=1. It checks W05 and
W11 preflight hashes, interpreter, package RECORDs, lock, public SQL fixture,
catalog, bridge files, adapter and 118 HIVE source/data pins. The baseline
command is inert. The receipt helper loads the verified closure. Only the
private Store database is admitted. Child network and process calls and
out-of-scratch writes are denied. Each child closes the Store before handing
back hashes. The parent retains those witnesses in memory, checks the entire
closed tree before reopening and removes the temporary tree on exit.
The launcher needs access to the assigned packet. There is no service,
background process or external registry.

## What transferred

1. The host authorizes only `prints` and `glass`, with fixed input manifests
   and distinct goals. Both have five files and four local references. The
   DecisionGateway checks scoped permission. Work orders still enforce their
   own approvals, budgets, disk admission and current descriptors.
2. The original `work_orders.submit` and `run_job` completed the prints
   portfolio. `workflow_graph.compile_recipe` refused a queued job and
   accepted the VERIFIED work order. The resulting `hive-typed-recipe-v1`
   has retrieve, execute, verify, execute, verify and combine in order.
   Execution uses only `site.audit` with styles and `site.preview` with package.
3. A new interpreter reopened the same SQLite Store and checked the source
   job, definition, input, recipe, empty registry, selected descriptors,
   step evidence and outputs. `submit_recipe` bound the original recipe to a
   new goal and the glass portfolio. After one committed step, Store STOP
   held the job unchanged. Compilation of that paused job failed.
4. A third interpreter checked the same evidence, preserved the first
   invocation and ran only the preview. Both finished jobs replayed with
   identical job records, output trees and ledger hashes. The attempt count
   advanced from two to three to four. Terminal rows advanced from one to
   one to two. Native usage chains verified throughout.

The independent check requires the exact HTML references and one level of
linked CSS URLs, complete Markdown and JSON evidence, and sorted ZIP members
with the approved bytes. Secondary pages in these fixtures have no links.
The native audit does not traverse nested pages. A fresh fallback control
completed both original built-ins without creating or using a recipe.

## Builder measurements

The packet at `ledger/overseer/packets/W11/a1` retains the measured logs.
All three commands exited zero. Times are seconds. Prep includes child checks,
fixture preparation and imports. Execution includes checks and replay.
Wall includes launcher overhead and cleanup. Storage is logical closed-tree
bytes at the largest recorded boundary within each group.

| Log | Prep | Execution | Wall | Bytes | Attempts | Terminal rows |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| builder-test.log | 6.389 | 7.485 | 14.906 | 192132 | 4 | 2 |
| builder-contract.log | 2.500 | 2.547 | 5.437 | 116444 | 2 | 1 |
| builder-security.log | 2.594 | 9.187 | 12.406 | 256901 | 6 | 2 |

The main test observed 0.563 and 0.469 active work-order seconds. Each
accepted step had one attempt. HIVE model calls and input, cached and
output tokens were zero, with no paid route. Builder subscription tokens,
RAM and VRAM peaks were unavailable. No local model or GPU workload ran.

- Source `wo-50965a4bb281d627` produced 522 bytes of ZIP content.
- Recipe `artifacts/a3565c9b1246b27708d73939cdd5b3ca05d0c45fb7ec4251970be435df41d55a.json`
  remained identical across all three processes.
- Transfer `wo-291730a1587e5de4` produced 543 bytes of ZIP content.
  Both the audit and the archive changed. The log retains full input, job,
  definition, projection, binding, invocation, observation, output and ledger
  identities. Scratch paths and ZIP timestamps make some identities run-specific.
- Fallback `wo-4312ea4f281476ad` used an independent Store.
- The two additional security attempts accurately reported a missing and an
  escaping CSS URL on five-file fixtures. HIVE accepted those audits. The
  independent checker refused both reports before packaging. Other controls
  rejected stale descriptor and recipe preconditions, reordered stages, drift
  after submission, aliases, a wrong checkpoint, an old ZIP and a same-size
  CSS substitution. The descriptor control uses a changed in-memory snapshot
  against the real validator. Pinned source and stored recipes stay intact.

## Limits and decision

The driver admits only a trusted, exclusive test host. The audit hook and
hashes do not isolate arbitrary Python or a concurrent hostile writer.
Bounds are five 1 KiB input files, 16 KiB per output file, 20 seconds per
job, one attempt per step, 70 seconds per child and a 20 MiB work-order
disk estimate with native admission. Checkpoints enforce 20 MiB and 256
entries. These are measured boundaries, without a kernel disk quota.

The pinned Agent Skills front matter and sidecar link HIVE-437 solely as
catalog metadata. X02 counts two distinct verified jobs with changed input.
Replays count once. Wrong job, edition, input, output or recipe evidence is
refused. Five passes alone never qualify. Promotion would also require a real
sealed holdout and a different-family verifier. This driver cannot promote.
No holdout or independent review was performed here. W09 family coverage,
W10's separately tested provisioner, real sites, deployment and public
visibility remain outside this proof. No dependency was installed.
