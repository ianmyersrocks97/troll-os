# W06 a1 BUILT

Local branch `hive/W06-a1`, commit `8a97ee15eb8f426a8527be6700692beccffca194`.
Files are `scaffold/runner/resource_window.py`, `scaffold/runner/test_resource_window.py` and `reports/W06_RESOURCES.md`.
No outstanding builder failure. Independent verification pending.

From the integration root, with logs relative to this packet

- `python -IB scaffold/runner/test_resource_window.py test` exited 0, `builder-test.log`.
- `python -IB scaffold/runner/test_resource_window.py contract` exited 0, `builder-contract.log`.
- `python -IB scaffold/runner/test_resource_window.py security` exited 0, `builder-security.log`.

1. Test verified 40 customers and repeated fixture SHA-256 checks. Measured wall 5.406 s, child window 2.875 s, child CPU 0.15625 s. Contract stopped a real child at 0.735 s with a 0.65 s polled budget and exhausted two pressure attempts.
2. Test recorded 11 host samples and four authenticated GetStats reads, 244 frames rendered, none skipped, output idle. One Driver Store, renewed bounded context, zero debit, one receipt unchanged on replay. Report contains limits and observed ranges.
3. Security denied 23 inputs before launch, verified killed PIDs, resumed after pressure, canceled scoped work and fenced stale ownership and lease expiry before publication. Controls used fixture sensors. No inference, service or routing changes.

Local model input/output tokens 0/0 and paid API USD 0. Child peak RAM/VRAM and GPU minutes null because samples are host/device-wide. Sampled whole-device VRAM maximum 16,709,869,568 bytes. Builder subscription token counts, full session time and peaks null because session telemetry is unavailable. Subscription cost per call null, unmetered.
