# Independent custodian brief

Ian names a person independent of the builder. No professional credential is specified. The custodian must control an offline Linux environment the builder cannot inspect or administer, label text accurately and keep inputs and individual results private. Confirm identity, independence and access separation outside the scoring script.

## Before accepting

- Check Linux x86-64, kernel 6.18, Landlock ABI 7, Python 3.12.3 and UID/GID 1000. Keep builder access out of mounts, snapshots, logs and backups.
- Obtain the [frozen public kit](../receipts/W25-custodian-s14.zip) through an authorized channel. Verify SHA-256 cbd5e67a7b354c2d5bdc89915f0c8f787e08545a3cf264e0d0b3df579865a75d and all 23 entries in SHA256SUMS. Extract into a fresh directory below /srv/hive-verify/ preserving the layout and line endings. Keep private inputs outside that directory.
- Follow the [original protocol](../ledger/overseer/packets/HX-MASTER/a1/custodian.md). Rehearse on the public examples first. Expect 4/10 control, 10/10 correction, six wins and four ties. Confirm policy and implementation pins before the private run.

## Private work

1. Supply 20 to 1,000 unique unseen cases, at most 8 MiB total. Exclude public examples. Use a UTF-8 JSON array. Each object has exactly id, document, sha256 and target. Use distinct nonblank IDs up to 128 characters and distinct documents up to 2,048 characters. Hash the exact UTF-8 document bytes.
2. For each target, label name, city and code. Each is null if absent, or an object with status and spans. Use status "value" with one span, or "conflict" with two distinct normalized values. Each span has value, quote, start and end. The quote must match the exact document slice, using Unicode character positions starting at zero and excluding the end. The normalized quote and value must agree.
3. Freeze the input bytes. Record the corpus SHA-256 with the independent verifier before either arm runs. Send only the commitment through an authenticated channel. Do not edit the corpus after committing it.
4. From the extracted root, pipe the same bytes into the original runner. Use the prior commitment. The pipe must stay entirely on the offline machine.

~~~sh
cat "$PRIVATE_CASES" | /usr/bin/python3 -IB ledger/overseer/packets/HX-MASTER/a1/custodian.py --sealed "$COMMITMENT"
~~~

5. Keep all labels, cases, logs, comments and per-case ratings private. Return only the aggregate score JSON and hashes. Stop on refusal, a mismatch or any loss of isolation. Preserve failures. No tuning, selective retries or replacement cases.

The review requires improvement, no regressions and no unknowns. A digest verifies integrity only. Independent human references and two retained ratings per case for W03 remain a separate obligation. The sealed automated evaluator and desktop composition tests have separate criteria.
