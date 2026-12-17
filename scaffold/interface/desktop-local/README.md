# HexGenieOS local Notes desk

This Windows launcher adds Run samples in Work on the developer machine. The browser has no HTTP listener. It receives one verified build in memory on an offline reserved origin. The ordinary standalone HTML and Android WebView have no native Notes binding.

Open PowerShell in the Genesis checkout and run

```powershell
node scaffold/interface/genesis/build.mjs --desktop --check
node scaffold/interface/desktop-local/host.mjs --open
```

If the local build is absent, run the first command without `--check` to generate the pinned file. The launcher needs the existing Windows Node, Playwright, Chrome, isolated Python runtime, W28 pins, development checkout and public fixtures. No package download is needed on that machine. The launcher checks the Node binary, dependency manifest and lock files, embedded HTML bytes, the reply verifier, interpreter and worker files. It does not check every installed library or establish trust in the host operating system.

## Try it

Open Work and choose Run samples. Compare Harbor or Orchard, pick two changes, and create a checklist. Inspect a source to check the excerpt, line and byte range against the verified local record. Add to draft inserts an editable copy. Undo and Redo act on that copy. Check status reopens the sample list. Restart sample work rechecks completed items and resumes eligible incomplete work. The controller serves fixed synthetic pairs only and makes no model calls.

A visible launch uses a dedicated browser profile under the private checks directory. Its local saves belong to that profile. Close the window to finish. The worker has a separate durable sample profile. Headless experience tests start with an empty browser profile each time but retain the worker's sample history. The opt-in test creates or reopens the four fixed sample jobs. The test never reads a personal Chrome profile.

## Checks

```powershell
node --test --test-concurrency=1 scaffold/interface/desktop-local/bridge.test.mjs scaffold/interface/desktop-local/experience.test.mjs
$env:HG_LIVE_NOTES = '1'
node --test --test-concurrency=1 --test-name-pattern='opt-in local desktop' scaffold/interface/desktop-local/experience.test.mjs
Remove-Item -LiteralPath Env:HG_LIVE_NOTES
```

The [live trial receipt](../../../receipts/g1_live_desktop.json) identifies the first tested host and bundle. It covers headless offline Chrome, keyboard interaction, four durably saved reports, citations, restart, re-open, editing and Undo/Redo. The regular tests include simulated contention, slow results after navigation, keyboard-only interaction and small screens.

## Boundaries

Only six [bounded commands](../../../ops/typed_bridge/README.md) can cross the pipe. Every result passes the projection checks in Node and again inside the document. A job must appear in that window's verified history before it can be opened. The host cannot send a draft, command string, executable name, file name or other free text to the worker. No general Python or T3 Code API is available to the document. Each operation starts a new isolated Python process and checks the result with the original HIVE and DBOS records. The worker and browser have separate time limits. Leaving the panel discards the view's late results. Closing during an active job lets the bounded worker finish.

Browser offline mode, a one-document allowlist and content security policy restrict the page. These restrictions apply to the application. They leave Windows firewall rules unchanged and cannot protect against another process running as the same account. The screenshots and test receipts for Android refer to the standalone variant.
