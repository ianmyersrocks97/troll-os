# W25 custodian rehearsal and private scoring

Use a detached offline Linux environment under the independent custodian's control. Never send inputs, labels, source fragments or transcripts to the builder. No secret key, production activation or network is required. This package contains the existing public W25 examples and code only.

The pinned Linux producer checks x86-64, uid and gid 1000, Python 3.12.3, kernel 6.18 and Landlock ABI 7. Keep the directory layout and exact bytes. The working directory is the extracted root. Verify the SHA-256 file list before executing anything. The host must be able to write scratch data under `ledger/overseer/packets/W03-HOST/a1`. Do not mount the development workspace.

Run the public rehearsal once with this command.

```sh
/usr/bin/python3 -IB ledger/overseer/packets/HX-MASTER/a1/custodian.py --rehearse
```

The selected rule is fixed to `correction`, with `first` as the control. Use the original exact-span verifier, one call per arm, alternating order and no retries. W25 scores all three fields together. One wrong field or unsupported span fails the case. Execution failures are counted separately. The signed-off policy digest and the scorer digest must be fixed before the private run. Stop if a STOP file is present.

The private contract requires a separate copy under `/srv/hive-verify/` with no builder mount or access. The custodian retains their own inputs and canonical raw UTF-8 JSON SHA-256 before running either arm. A private data pipe connects to `custodian.py --sealed <corpus-sha256>`. Only a pipe is accepted. The input is an array of 20–1,000 unique records, at most 8 MiB total. Each record has exactly `id`, `document`, `sha256` of the UTF-8 document, and `target`. The target supplies the W25 name, city and code labels using the existing verifier's null or typed span structure. Spans use Unicode indexes and exclusive ends. Documents are bounded to 2,048 characters. No open development example is eligible.

Retain the private run under custodian controls. Only the aggregate counts, policy, rule, implementation, runner and corpus hashes and result digest leave that boundary. Confirm that the result digest matches the sorted, compact UTF-8 JSON object before adding the result digest. This digest checks integrity. Custody and identity require independent confirmation. A malformed input, missing target, stale pin or inconsistent count prevents scoring. A favorable observation requires improvement with no regressions and no unknowns. No runner can grant admission.

The public rehearsal and private-mode rejection were tested on the development machine. Independent scoring still requires an authorized custodian, the detached environment and a previously sealed external set.
