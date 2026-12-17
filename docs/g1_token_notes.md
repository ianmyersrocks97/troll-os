# G1 Notes token evidence

EXTEND the pinned upstream comparison with two disposable zero-tensor vocabularies. No tensor data, model calls, dynamic Jinja execution, permissions or admission. The old CPU preflight must still return 2.
The 37 Nanbeige and 1,069 GPT-OSS trailing slots are type 5. The upstream vocabularies omit them. All marker spellings encoded as ordinary IDs. Reject IDs at or above 166107 or 200019 respectively before decoding.
For 12 allowlisted single-user Notes messages per model, both templates project to the same bytes at the fixture date. GPT-OSS differs for tools, developer spacing and prior tool history. Its embedded template lacks the future final guard. Keep those routes closed. Never add an automatic BOS to the preformatted Nanbeige turn.
Compare actual input IDs through [the gate](../ops/g1_token_gate.py) using the trusted request ID, worker date and pinned tokenizer bytes. Reject unused output IDs and verify the answer separately. No activation follows from [fixture counts](../receipts/g1_token_probe.json) or the [108 candidate checks](../receipts/g1_token_candidates.json).
From this worktree run the following in PowerShell. Add `--populate` only to restore missing public metadata from the seven pinned files.

    $py='D:/Plans/hexGenieOS/runtime/python-no-build-s0-02-fix/Scripts/python.exe'; $cache='D:/hive-work/genesis-checks-1217/metadata'
    & $py -IB tools/g1_token_test.py
    & $py -IB tools/g1_token_probe.py --cache $cache --check
    & $py -IB tools/g1_token_candidates.py --cache $cache --check
