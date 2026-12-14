# Scoped Windows receipt sender

**EXTEND** the [S0-07/S0-08 flush hook](SCOPED_RECEIPT_FLUSH.md). The trusted
host verifies the pinned collector executable and configuration, starts and
retains its own dedicated child, checks readiness, and owns shutdown. With
`tools` on the host import path, wrap the existing runner call as follows.

```python
import telemetry
from receipt_sender import receipt_sender

send = receipt_sender(process, port)
with telemetry.collector_scope(port, receipt_sender=send):
    result = run_existing_work_order()
```

Use the original Windows CPython 3.11 `subprocess.Popen` and the same OS-assigned
integer port in 49152–65535 throughout. Keep the callback in process. The host
must ensure both clients finish exporting before receipt reconciliation.
The sender neither launches nor stops anything.

Each marker uses one direct IPv4 socket to `127.0.0.1`. Windows must report the
child as the unique listener and owner of the exact established server-side
connection before the POST. The sender rechecks the live process handle.
Only the fixed traces and logs markers are encoded, up to 1 KiB each.
No proxy, redirect or retry is used.

Both calls and ledger polling share the original five-second monotonic deadline.
The pinned response must close cleanly with HTTP 200, a single matching
`Content-Length`, `application/json`, and either `{}` or `{"partialSuccess":{}}`.
The total reply limit is 8 KiB including up to 4 KiB of body. Unsupported
framing, ownership uncertainty, or a late reply fails closed. Acknowledgement
alone cannot confirm delivery. The runner still needs both marker identities in
one snapshot or reports unknown usage with a reason. Verdict rules are unchanged.

This assumes a trusted launcher, dedicated process and ordered exports. The
kernel snapshot cannot establish binary integrity, detect omitted client events
or guarantee crash durability. The synthetic tests do not measure S0-05 or
exercise CLI export.

Run `python -IB tools/tests/test_receipt_sender.py test` from the worktree root,
then repeat with `contract` and `security`. Tests use disposable child peers only.
