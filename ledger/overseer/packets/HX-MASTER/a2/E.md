# ANNEX E: Proofs

**E1. End-to-end desktop task.** On Windows, open two sealed disposable documents in the Notes workflow. Play the voice file "Compare these and make a checklist." While it prepares, the user-simulator types "Only include changed deadlines and cite both documents." Show the intended action through Genie. Interrupt before export, change focus, transfer the task to Android, resume on the correct target, save once and reopen after restarting HIVE. Export means writing a new file outside the Notes application; save means persisting in place. Check every deadline and citation against the sealed answer key, compare source hashes, and check that the superseded instruction left nothing in watched folders, temp, app autosave and recents, clipboard, relay queue or Android storage. Prove "save once" with a crash injected between dispatch and acknowledgement. The user-simulator is a separate logged channel that takeover logic must treat as real input. Pass is 5 consecutive runs, 2 cold and 3 warm. Repeat on both guest images with the per-OS app binding.

Then extract a parameterized recipe, bound to app name, version and window signature, and reuse the same capabilities in a slide-deck workflow. Compare the existing HIVE route, HIVE with Freefall actions and delegated Freefall on identical inputs, timed at the same six boundaries. Correctness first: zero wrong-target effects and full answer-key match. Then keep a route only if median completion time is at least 15% better over 30 paired runs. Smallest means fewest processes and dependencies. If delegated Freefall cannot be scope-constrained, compare its dry-run plans only and label it non-comparable. Disable the adapter and show the original path still works.

**E2. First boot.** Boot the bootc image with no network and no interaction. It must, unattended: probe GPU, VRAM, RAM and disk; run one GPU and one CPU-only inference; start HIVE and Genie; import a bundle if one is present; replay the retained tasks; start the T3 Code service; schedule idle learning; write `selftest.json` and logs to the boot drive; show the result on screen. Pass in a VM now, with GPU items marked physical-pending. Pass on hardware when the owner boots `HEXGENIE-SPARE`.

**E3. Transfer parity.** Export on Windows, import in the booted image, run the same retained suite on both. Report every difference. Pass is zero unexplained differences and an intact git history.

**E4. Self-hosting.** Inside the booted image, offline: open the HexGenieOS repo in T3 Code, have the local-router agent make a one-line change in a worktree, run the tests, pass the promotion rule and commit. Then demonstrate rollback of that change.

---

