# Freefall a2 ? private local staging

## 01 Development workspace

done_when: Snapshot active work. One worktree and branch per track; merge into an integration branch in priority order; no force-push. Secret scan and ignore rules for recordings, models and images before the first commit. Baseline run. Prove clean rollback of this change in a disposable copy.

## 02 ASCII renderer

done_when: Reuse the verified City source. Bind live state, guide markers, progress, cancellation and errors. Compare screenshots at multiple DPI settings, keyboard navigation, frame times and GPU use. Add a plain-text alternative for screen readers, high contrast, markers that do not rely on colour, no flashing above 3 Hz. Run headless checks immediately.

## 03 Real interface data

done_when: Import redacted Session 15 recordings and failure cases, or capture fresh test traces on disposable content and label provenance. Replay focus loss, bad transcription and stale frames. Add the injection fixtures and canary test from Annex B.

## 04 Missing Letters

done_when: Recover intended behaviour from designs, commits and examples. Write a versioned specification with traceable assumptions, examples and failure cases. Implement behind a switch that defaults to off.

## 05 Local models

done_when: Record name, hash, quantization, license, tokenizer, template, context and modality for every installed model. Probe LM Studio and the authenticated local router independently. Prove a real CPU-only request through a per-load override or isolated runtime, with an empty diff on LM Studio settings afterwards. Run the vision fit test in seed order. Test a deliberately unavailable isolated endpoint.

## 06 GPU, sleep and self-improvement

done_when: Sample total and free VRAM, process ownership, OBS load, leases and incremental peak on the 5070 Ti. Start CPU replay immediately. Run idle learning in the Annex A order, foreground preemption and rollback trials. Suspend and resume in guests only. Promote only under the promotion rule.

## 07 Independent evaluation

done_when: Set up `hx-eval`, the sealed store, the generator and the hash commitment. Start sealed automated checks now. Prepare the 30-minute human rating batch and keep it pending.

## 08 Verification environments

done_when: Fresh isolated profiles and clean guest snapshots. Sealed suites run separately from development tests. Verify failure injection, offline operation, cancellation, recovery and reproducibility at the exact revision. Separate thresholds for CPU-only guests.

## 09 Windows interaction

done_when: In a guest first. Microphone and selected-window capture with visible indicators. Exercise UIA, scaled displays, background input, Drive, double-Esc and user takeover. Also: elevated target (must refuse), lock screen, mixed-DPI multi-monitor with negative coordinates, virtual desktops, minimized or occluded target, non-US layout and IME, modal dialog, unresponsive app. Snapshot and restore the clipboard around every action. Verify zero unintended input after stop.

## 10 Android

done_when: Start the API 35 emulator. Build, install, transfer a task, interrupt, reconnect and verify one result. Keep Android as a HIVE client. Verify the T3 Code server is reachable from the emulator through its documented remote-access path in supervised mode.

## 11 Cross-device

done_when: Isolated relay with host, guest and emulator as clients. Tasks end-to-end encrypted; the relay sees no content. Pairing by out-of-band code. Test revoke, disconnect, replay rejection, duplicate delivery and task resume. Report as virtual evidence.

## 12 Community compute

done_when: Opt-in idle worker on a disposable node with a nonprivate, independently verifiable job, in a VM or container with no network, no host files and CPU, RAM and time limits. Verify by redundant recompute. Credit once, reject duplicates. Credits are non-monetary. Test withdrawal and immediate foreground preemption.

## 13 External AI

done_when: Optional provider selection, metering and failure tests with a local mock now. A live synthetic benchmark only within the Annex A spend and data rules. Keys live in the OS credential store, never in repo, logs or receipts. Prove offline mode with a firewall block and connection log.

## 14 OS installation

done_when: Build the Fedora bootc image named HexGenieOS with HIVE, Genie, the optional adapter and T3 Code. Build NVIDIA's open kernel modules into the image (RTX 50-series needs them; verify against the driver README). Toolkit accessibility on. State session type; default Wayland with an X11 fallback session. No model weights in the image. Boot in a clean VM, run Annex E, reboot, verify persistence, update and rollback: a failed health check must roll back automatically. Build the Debian live image and run the same journey plus reset to pristine. Verify the AppImage path works without FUSE or use the source build. Write to `HEXGENIE-SPARE` only: confirm label, USB bus, size and serial immediately before writing, refuse any internal or system disk, verify by read-back.

## 15 Release

done_when: Private candidates, dependency notices, SBOM with a vulnerability scan, hashes, signing rehearsal with the disposable key, signed update manifests with downgrade protection, install, update, uninstall and rollback evidence. Uninstall leaves no services, hooks, rules or startup items. Telemetry off.

## 16 Transfer and first boot

done_when: Implement `hive export` on Windows and `hive import` in the OS. Bundle: HIVE memory, recipes, ledger, receipts index, adapters, model registry with model files copied from the existing store, configuration, skill packs, the repo as a git bundle with full history, and T3 Code state. Hash-manifested and encrypted. No secrets in plaintext; sign-ins are redone by the owner. Map Windows paths to Linux paths. Make recipes capability-level with per-OS app bindings. Implement the unattended first-boot self-test. Prove Annex E2 and E3.

## 17 T3 Code inside

done_when: Package [T3 Code](https://github.com/pingdotgg/t3code) (MIT) into both images, pinned by version and manifest hash. Install the server from the pinned package, not a piped installer. Run `t3` as a user service bound to loopback; the HexGenieOS shell opens it. Use a pinned Node that meets upstream's requirement. Default new threads to supervised mode. Set the telemetry opt-out and verify with a connection log. Leave Codex and Claude Code installed and signed out. Point OpenCode at HIVE's local router as the zero-cost default agent. Let HIVE open improvement threads through T3 Code's MCP server, each in its own worktree, merged only after the promotion rule passes. Stretch after proof: expose HIVE as an ACP agent. Prove Annex E4.

