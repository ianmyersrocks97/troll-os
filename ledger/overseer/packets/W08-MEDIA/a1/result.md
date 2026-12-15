# BUILT W08-MEDIA a1

Branch `hive/W08-MEDIA-a1`, commit `87dea067ec63a215ddf7adf68ea923806f019feb`.
Changed `scaffold/runner/media_primitives.py`, `scaffold/runner/test_media_primitives.py`, `reports/W08_MEDIA.md`.
Staged diff check exit 0. Clean after commit. Independent review open.

From integration root, logs relative to `ledger/overseer/packets/W08-MEDIA/a1/`.

1. `python -IB scaffold/runner/test_media_primitives.py test` exit 0. `builder-test.log` has 3 passes, reference WAV 10 frames to 6, both assigned hashes matched, plus changed tone 96 to 64, peak 15360 to 10000 and RMS 10835.4854 to 7054.2767. Report documents independent decode, sample rounding and perceptual limits.
2. `python -IB scaffold/runner/test_media_primitives.py contract` exit 0. `builder-contract.log` has 4 passes covering catalog, file fallback, approval scope, false timing/order/level proofs and malformed RIFF. Workflow replay used real W04 decisions twice per operation with no publication.
3. `python -IB scaffold/runner/test_media_primitives.py security` exit 0. `builder-security.log` has 4 passes covering denial before decode, STOP, expiry, revocation, destination collision, limits and unsafe arguments. Contract reproduces 10 declared vs 9 actual frames. Workflow covers signed limits and silence.

Failure class none. Actual token counters, exact wall time and peak RAM/VRAM unknown, no instrumentation. Observed over 4m48s between clock checks. Subscription cost unmetered. Synthetic data only, no live activation.
