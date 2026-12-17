# Rest and On return

Rest runs a small, optional review in the visible desk. It checks two synthetic samples already included in Work. No document, saved message, current draft or conversation is inspected. Rest has no access to an agent, model, HIVE selection, downloads or unopened packs. There is no overnight service.

## Try it

1. In Settings open **Rest**, or type `sleep`. Choose Harbor workshop, Orchard field day or both. Set a limit of one to three checks per sample, up to six in total.
2. To return after closing the desk, check **Remember progress and decisions on this device**. Leaving it off keeps the review in this page only.
3. Choose **Start local review**. Each completed check advances the count once. You can continue editing in Work. The reviewer yields between checks and uses the browser's idle callback when available. A browser without that callback runs one small check per timer turn.
4. Return to Rest to pause, resume or cancel. Hiding the page automatically pauses a running review. Cancellation leaves completed checks available. Closing the page ends the run. Nothing resumes by itself.
5. Choose **Wake**, or type `inbox`. The three cards show what was checked, what could be improved and which decisions remain. If a saved review exists, **Verify saved results** checks the bundled sources again before showing any saved choice.
6. Read the source under a proposal. Choose **Keep**, **Later** or **Reject**. You can act on all outstanding items together, undo the last decision, or reopen any item. Kept items appear as a preview.
7. **Append kept to Notes** adds the preview to the end of your working copy. Each press adds one copy. Undo in Work reverses the entire addition. Only **Save on device** persists the changed Notes draft.

**Clear review** in Rest, On return or Settings → Local storage and permissions stops the current check and asks before removing decisions. Existing Notes stay intact. If browser storage is unavailable the desk reports the limitation.

## Evidence and bounds

The source is the build-pinned `receipts/g1-notes-view.json`. Within each pair, the review examines the changed deadline first, then the new task, then the retired task. The result uses the later source for active tasks and marks removed items as retired without a checkbox. No number measures confidence or learning.

For each check, the browser hashes the exact serialized pair using SHA-256, compares the digest with the compiled pin and parses the checked bytes. It checks the cited text, line, byte length, offset, source digest and checklist membership against the bundled Markdown. This verifies consistency of the synthetic reports. The original files are never reopened. Missing Web Crypto or a failed verification blocks import.

`hexgenie.v1.rest` contains only a format version, sample scope, work limit, phase and ordered decisions. Saved records are bounded to 1,024 code units. Active work is recorded as paused. Saved data carries no permission to run and no importable proposal text. Only verified, frozen objects issued in the current page can enter Notes. A single append is limited to six distinct proposals and 1,400 UTF-16 code units. It refuses to exceed the editor's 32,000-unit limit. Desk choices never promote a rule or change a model.

## Checks

Run these from the worktree root with a current standalone build. Set `HG_REST_HTML` to use a separate test HTML file.

```powershell
node --test scaffold/interface/genesis/rest.test.mjs
node --test scaffold/interface/genesis/rest.browser.test.mjs
```

The tests exercise changed evidence, verification interrupted during hashing, reset, budget boundaries, decision undo, reopening, private draft separation, append undo and responsive layouts in offline Chromium.
