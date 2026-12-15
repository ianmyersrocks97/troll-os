# HI-06 and L07 | Complete fork and join plans

**EXTEND** the W01 HIVE graph submission boundary for one development
contract. Every listed task must contribute to one final combination through
exactly the approved dependencies. A name, job or edge may not be repeated.
The host accepts only the two verified portfolio jobs for submission.

## What the validator measured

HIVE `workflow_graph.validate_graph` at SHA-256
`d76cd79bdeacf6a89fdc2ad28766ec6421fa20f49ea4dc89e6a6bad5757bab0d`
provided all ordering. The checked path validated the restricted shape,
called the same function and checked that the set of referenced nodes
contained every non-combine node. A finite acyclic graph with that property
has no other sink. The test independently inspected forward edge choices
per source index, without using a returned ordering to decide completeness.
There are 15 x 7 x 3 x 1 = 315 qualifying subsets of ten forward pairs.
For each returned plan it compared all nodes and children, dependency lists,
and every edge's positions. The comparison repeated with changed labels and
a different input permutation. No definition from this matrix was submitted.

| Input and validation | Empty combine refused | Incomplete allowed | Incomplete refused | Complete accepted | Wrong orders | Total validation ms |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Original HIVE | 64 | 645 | 0 | 315 | 0 | 15.285 |
| Original checked | 64 | 0 | 645 | 315 | 0 | 29.872 |
| Permuted HIVE | 64 | 645 | 0 | 315 | 0 | 15.381 |
| Permuted checked | 64 | 0 | 645 | 315 | 0 | 30.154 |

Timing sums 1,024 validation calls per row, including refusals and excluding
fixture construction and scoring. Both paths rejected a cycle, accepted a
16-node chain and refused 17 nodes. HIVE retained a repeated dependency.
The checked path refused it and 15 malformed or out-of-profile nodes.
An independent child is compatible with the broader HIVE behavior. This
measurement establishes a narrower completeness requirement only.

## One Store, two completed children and one pending graph

1. A trusted driver used W04 ReceiptHost for a single private NOT_RUN
   preflight receipt. It checked denial under STOP and a substituted purpose,
   identical replay and revocation. Separately, the pinned DecisionGateway
   checked a genuine PERMISSION_CHECK before each authorized operation.
   A short-lived host Grant binds work ID, operation, exact Store destination
   and input digest. The fixture issues 45-second grants and rejects lifetimes
   over 60 seconds. No caller can supply a registry, action, path or order.
2. Direct HIVE work orders ran W11's two approved five-file sites. Each used
   site.audit styles and site.preview package. The W11 readers rechecked input
   identities, descriptors, artifacts, attempt packets and observations,
   including expected HTML and CSS references, Markdown, JSON and every ZIP
   member's bytes. The first interpreter finished prints and paused glass
   after its audit. Submission with that unfinished child was refused.
3. A new interpreter reopened the same Store, preserved the first glass
   invocation and completed the preview. The trusted proposal included both
   actual job IDs and their job, definition, observation and output witnesses.
   Only identical canonical bytes could reach the native graph submit call.
   The fixed parent uses the prints profile with a distinct review goal.
   Its own steps were never run and no combined result was produced.
4. The immutable definition and live graph agreed on the two named sibling
   identities and the exact join dependencies. The public advance call with
   no owner refused. A third interpreter rechecked all evidence and replayed
   the same submission and a direct completed prints job. Job, graph, tree,
   usage and terminal hashes matched. There were four attempts, two terminal
   rows, one preflight receipt and one graph. Its parent stayed QUEUED with
   a PENDING join. Both usage chains verified. No supervisor was registered.

In the recorded test, prints `wo-425145825e9499ea` and glass
`wo-cb46d7e6ae292edd` bound to parent `wo-489550064c036021`.
The graph digest remained
`78372eb095cf8d2b8be4cb2778cd8dc2e0cd614a43b308f89a33f980594b3050`.
IDs vary with private scratch. Checkpoint witnesses live in launcher memory
only. HIVE owns the Store, jobs, artifacts and graph.

The join test rejected 20 proposal substitutions, including detached and
reordered dependencies, disguised duplicates, wrong or unrelated jobs,
injected actions and substituted evidence. A previously approved proposal
failed after an equal-size audit substitution with the same reference count.
Eleven grant and STOP controls protected both submission and the paused
child step. A separate security run tested real gateway denial, changed
input, a wrong witness and native cancellation of unfinished glass.
The cancelled child stayed blocked with one attempt. Stale lease and
unexpected-state controls used in-memory copies at the same boundary.
No Store record was edited to simulate a lease or a successful dispatch.

## Replay and limits

From the assigned integration root with Windows Python 3.11, run each group.

```powershell
python -IB scaffold/runner/test_checked_plan.py test
python -IB scaffold/runner/test_checked_plan.py contract
python -IB scaffold/runner/test_checked_plan.py security
```

Builder logs are in `ledger/overseer/packets/HI-06-DAG/a1`. All commands
exited zero. Bytes measure the largest observed closed scratch tree.

| Log | Wall seconds | Bytes | Attempts | HIVE terminal rows |
| --- | ---: | ---: | ---: | ---: |
| builder-test.log | 18.828 | 192282 | 4 | 2 |
| builder-contract.log | 3.609 | 29755 | 0 | 0 |
| builder-security.log | 10.781 | 146523 | 3 | 1 |

The launcher checked W05 and W11 preflights, interpreter, lock, package
RECORDs, public SQL fixture, adapters and 118 source and data pins.
It used a fresh private profile per group with HIVE_RESOURCE_FIXTURE=1
before imports. The W11 audit hook denied network, nested processes,
other databases and outside writes. The trusted process assumed exclusive
scratch access. Audit hooks cannot isolate arbitrary hostile code.
Children had a 70-second timeout, work orders a 20-second budget with a
20 MiB disk estimate and one attempt per step. Closed trees had a 256-entry,
20 MiB check. These checks provide no kernel disk quota. All child processes
exited, Stores closed and scratch was removed.

HIVE recorded zero model calls and zero input, cached and output tokens,
with no paid route. Builder subscription counters, price and peak RAM/VRAM
were unavailable. TGT-01 Raven and TGT-03 Aden remain BLOCKED. Neither
candidate ran. No scheduler, recovery, dependency or pricing advantage
is established. Supervisor dispatch, parent execution, live activation
and release remain NOT_RUN.
