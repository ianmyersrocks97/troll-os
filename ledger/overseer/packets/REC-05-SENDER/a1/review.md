ACCEPT
family=claude model=claude-sonnet-5-5 built_sha=4b15871812b0500ed17a22674e31e3d880d90009

**Criterion 1 (ownership):** Met. `receipt_sender.py:156-171` accepts only a real `Popen` with a live `Handle`, an int port in 49152–65535 (so never 4318), and rechecks the PID and process state through the handle. `_owned` (`:98-110`) requires a unique listener owned by the child. After connect it requires the exact ESTABLISHED server-side tuple, also owned by the child (`:192-199`). Both checks run before `sendall`. Tests: `test_receipt_sender.py:433-453` (wrong, duplicate and missing owner send no bytes) and `:408-431` (dead or replaced handle).

**Criterion 2 (bounded send):** Met.
- Markers are rebuilt from the fixed payload (`:113-132`).
- Both signals share one capped deadline, with no proxy, redirect or retry.
- The reply is capped at 8 KiB (`:204-211`).
- `_accepted` (`:135-153`) requires HTTP 200, a single matching `Content-Length`, `application/json`, no chunking, and `{}` or `{"partialSuccess":{}}` only.
- Duplicate JSON keys and arrays are rejected, sockets sit in `with`, and all exceptions return `False` with no payload text.
- Contract and slow-reply tests cover 15 bad replies (`:389-405`).

**Criterion 3 (tests and collector):** Met. The tests drive the real callback against throwaway child peers, and `:347-385` checks exactly one send per signal and a shared deadline. `before-collector.log` and `before-collector-reverse.log` both show the pinned binary hash, an ephemeral port, 40/16 confirmed, the canary absent, the 4318 listener unchanged, and traces plus logs sent once each in both role orders. The original three test runs and the earlier flush tests all exit 0.

**Security and isolation:** Loopback only, no secrets or private data, and the sender launches nothing. Binary and config verification stay with the launcher.

**Remaining objections (non-blocking):**
- The real-collector probes are inline commands recorded in `before.json`, not committed tests.
- The sender cannot verify binary integrity or catch client events that were never sent. The doc states both limits.