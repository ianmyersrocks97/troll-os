# W04 | Local receipt authority

**EXTEND** the [W01 permission boundary](W01_OWNERSHIP.md) with a host adapter.
The pinned HIVE `DecisionGateway` owns the permission decision. The existing
`receipt_effect.write_once` owns publication. [Acquisitions](../docs/ACQUISITIONS.md)
lists Cedar, ToolHive and srt. Cedar lacks a pin here and the sandboxes are
unavailable. This adapter has no general tool, policy or shell interface.

## Handoff

1. A trusted Windows driver starts a fresh pinned interpreter with an isolated
   environment. It owns a fresh private workspace on a local drive, supplies
   `policy.yaml` with `policy_version: 1`, and constructs one `ReceiptHost(workspace)`.
   The host loads the verified executor closure and checks both gateway and
   context-policy source hashes and module identities. Its STOP flag belongs
   to this private workspace.
2. The driver creates an empty child named `stage-` plus 16 random lowercase hex
   digits. It supplies a frozen `Grant` from its own approval, including the
   trusted HX work ID, operation `stage_receipt`, absolute destination
   `<child>/receipt.json`, input digest and Unix expiry in nanoseconds. The
   optional `vault:stage:<1..9999>` slot is opaque host metadata. It is never
   resolved, copied to HIVE or written to disk. This operation needs no secret.
3. The driver calls `submit = host.bind(directory=child, grant=grant)`. Only
   `submit(data)` handles untrusted data. Never issue a grant from that data
   or expose the host, grant, gateway or a Python execution surface to it.
   The driver can call `grant.revoke()` at any time. Replays require fresh
   authorization checks using the same grant.
4. The approved digest is lowercase SHA-256 of the exact four-field input
   encoded as sorted, compact ASCII JSON. For example, the test approves
   `{"filename":"receipt.json","operation":"stage_receipt","purpose":"preview","work_id":"HX-W04"}`.
   Only `preview` or `preflight` is valid for purpose. Each requires its own
   digest. No free text, extra authority, egress, arbitrary paths, prompt or
   credentials are accepted. The driver constructs a fixed NOT_RUN stub receipt.

The gateway receives the host's tool, root, absolute filename and approved
digest. Only a matching PERMISSION_CHECK ALLOW for policy version 1 proceeds.
The adapter walks physical ancestors, checks directory identity and refuses
links, reparse points, nonregular or multiply linked files. An exact existing
receipt permits replay. Different bytes, including partial writes, remain
untouched. Outcomes are `created`, `exists_identical`, `conflict` or `denied`.
After an I/O error inspect the private file before retrying. A denial by itself
cannot attest that an interrupted publication left no artifact.

## Evidence and limits

Run `python -IB scaffold/runner/test_stage_receipt.py` with each group at the
assigned integration root. The test launcher checks the recorded interpreter,
lock, RECORD and fixture hashes, then runs under the pinned interpreter with
a private packet directory, an allowlisted environment and telemetry disabled.

| Group | Builder result | Coverage |
|---|---|---|
| test | 2 passed | Real gateway, creation, replay, conflict and prefix preservation |
| contract | 5 passed | Invalid grants, expiry, revocation at use and during check, emergency stop, gateway refusal and faults |
| security | 6 passed | Real DrvFS symlinks and Windows hardlink, directory replacement, protected paths, egress and content attacks, snapshot and synthetic canary |

The fixture uses bounded unprivileged hexgenie WSL calls solely to create and
remove synthetic links. The tests make no live route, model or owner-state
changes. The adapter assumes one trusted driver and an exclusive workspace.
It does not protect against hostile concurrent filesystem changes or arbitrary
code in the trusted process. No production activation or independent verdict
is implied. The original runner and direct receipt writer are unchanged.
