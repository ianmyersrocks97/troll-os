# Pantheon split and join review

WO-10 / AQ-04, U03 and U18. Source review only. The [pinned receipt](../ops/pantheon_intake/review.json) records the MIT license and SHA-256 for each reviewed DeerFlow file. No DeerFlow code ran.

## Borrow from DeerFlow

- **Separate context from file access.** [Delegation](https://github.com/bytedance/deer-flow/blob/9a6a6089b1b911595edbb06b3809a07440abde27/docs/guide/subagents.md#delegation-behavior) starts with an isolated task prompt by default. A snapshot carries more history. Children can still share workspace files. Give each Notes seat only its assigned document and quoted spans. Treat history sharing as a separate decision.
- **Track dependencies by item.** The [batch design](https://github.com/bytedance/deer-flow/blob/9a6a6089b1b911595edbb06b3809a07440abde27/backend/docs/BATCH_CONTINUATION.md) rejects cycles and missing predecessors before dispatch. A blocked branch consumes no worker. Preserve successful siblings. For Notes, start both document reads independently and wait for both before committing a change.
- **Bind delivery to bytes.** The [artifact handoff](https://github.com/bytedance/deer-flow/blob/9a6a6089b1b911595edbb06b3809a07440abde27/backend/packages/harness/deerflow/tools/artifact_handoff.py) restricts file locations and checks a bounded snapshot against an expected digest. Recheck the digest on receipt and after restart. The [report contract](https://github.com/bytedance/deer-flow/blob/9a6a6089b1b911595edbb06b3809a07440abde27/backend/packages/harness/deerflow/subagents/report_contract.py) treats the child's completion statement as a claim that needs evidence.

## Keep in HIVE

Use the existing [split and join functions](../scaffold/runner/pantheon_learning.py), Store, seat permissions and effect IDs. The supervisor owns the input hashes and checks the exact source line. Retain both sides of a conflict for review. Retry only a missing branch. A partial result cannot authorize export. No second queue, shared writable workspace or automatic snapshot import.

The local fixture covers two synthetic branches. Two admitted seats, a separate verifier and an unseen equal-budget comparison are still missing. Retain the single route on a tie.

## Related skill intake

WO-00 / WO-04 / WO-08, W26. The [ECC source](https://github.com/affaan-m/ECC/tree/bf100d562a6643406a67a0ec3c63a6b68058112f/skills) supplied coding standards, conventional commit review, verification loop and Python testing. Their Markdown and one local planted control all failed the W26 archive preflight. The four upstream inputs exceed the 1,536-byte envelope limit. None supplied a signed inventory. The [local document boundary](../scaffold/interface/intake.mts) also warned on the planted text and two upstream examples. A keyword match alone establishes no malicious behavior.

[AgentShield](https://github.com/affaan-m/agentshield/tree/b0891303bdcd6037376a94263d45cfd2ff3dfb98) identifies its package as ecc-agentshield 1.6.0. Only license and package metadata were checked. Its dependency set and isolated scanner runtime remain unverified. The five inputs never entered an installed runtime. No signed import, scanner efficacy, external code execution or skill activation is claimed.

Run offline tests from the checkout root with the pinned Python runtime and local Node 24. Repeating the public review separately reads pinned HTTPS files into memory and prints metadata.

```powershell
$py = 'D:/Plans/hexGenieOS/runtime/python-no-build-s0-02-fix/Scripts/python.exe'
& $py -IB -m unittest discover -s ops/pantheon_intake -p 'test_static_review.py'
& $py -IB ops/pantheon_intake/static_review.py
```
