ACCEPT
family=claude model=claude-sonnet-5-5 built_sha=43cf568dba7410ee86a4c035d43765ceb8367023

**Criterion 1 (pass).** `test_checked_plan.py` `compare` (L479-524) runs all 1,024 masks. It checks an oracle that doesn't use HIVE ordering, a changed-label permutation and a changed input order. Both the native and checked paths ran.
- `before-contract.log` shows 64 empty combines refused and 315 complete.
- It also shows 645 incomplete: allowed natively, refused by the checked path. There were 0 wrong orders.
- `matrix` (L527-555) covers cycles, the 16 and 17 node limits, and repeated edges (native allows them, checked refuses them). 15 malformed nodes were refused.
- Latency is 15 ms native against 30 ms checked. Cost is 0 tokens. No scheduler claim is made.

**Criterion 2 (pass).**
- `checked_plan.py` `Host.proposal` and `submit` (L293-320) bind the two verified W11 job IDs, with witness digests and `check_parent` (L322-344).
- `before-test.log` shows replay across three interpreters with identical parent, graph and usage hashes.
- The parent stays PENDING and `advance` is refused.
- 4 attempts, 2 terminal rows and 1 graph. Child usage is zero.

**Criterion 3 (pass).**
- W04 grants are bounded to 60 s, with 11 permission and STOP refusals (`denied_grants`, L598-612).
- `substitutions` (L615-664) covers 20 proposal substitutions, and `cancel` (L667-720) covers gateway denial, cancelled work, stale input and uncertain jobs.
- Before-run logs: all exits are 0.

**Isolation and security.**
- Isolation comes from a private scratch directory, a fixture environment and audit hooks.
- The report says this is not a sandbox.
- Tamper tests write to scratch outputs and restore them. They don't edit Store records.

**Objections (minor).**
- Report timings are from builder runs and differ slightly from the before logs.
- The disk bound is an estimate with no kernel quota.

The report claims no completed parent and no candidate activation.