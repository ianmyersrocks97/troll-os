# Scoped Class A receipt flush

EXTEND S0-07/S0-08. Wrap the existing runner call in
`with telemetry.collector_scope(port, receipt_sender=send):`. The trusted host
owns and verifies a dedicated, pinned loopback collector. Both clients must
finish exporting before the runner reconciles usage.

The host supplies `send(signal, payload, deadline)` in process. Send the JSON-ready
OTLP dictionary to the owned `/v1/traces` or `/v1/logs` path selected by
`signal` (`"traces"` or `"logs"`). Respect the absolute `time.monotonic()`
deadline and return exactly `True` only on HTTP acceptance without partial
success. No sender is passed to children.

After validating both steps, the runner sends one unmetered marker per pipeline
and waits for both fresh identities in one bounded ledger snapshot. Delivery
and polling share five seconds. The same snapshot feeds both rollups. Missing
senders, invalid evidence or timeout leave both counts unknown with a reason.
Verdicts and unscoped behavior stay unchanged.

This assumes ordered delivery per pipeline and one trusted owner. It cannot
detect events a client never sent or prove crash durability or live CLI activity.
Run `python -IB tools/tests/test_receipt_flush.py test` and repeat with
`contract` and `security` for offline controls.
