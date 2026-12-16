# CPU readiness review

Claude Sonnet 5.5 accepted the static header checks and the separate CPU evidence validator. Nine upstream tests and four preflight tests passed again after integration. Direct local header comparison covers architecture, BOS, EOS and context size. Ambiguous IDs fail validation. The official comparison reproduced the stored receipt.

Run the pinned Python with -IB ops/g1_cpu_preflight.py. Exit 2 means the historical evidence was verified but operation remains blocked. Exit 3 means the evidence failed verification. Neither can enable a model. The template mismatch, unverified token slots, real worker isolation, actual completion through HIVE, save and reopen, and alternate route recovery remain open.
