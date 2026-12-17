# Work · Local editor handoff

Work includes Notes, a ticket form described by JSON and a text map for Lantern Crossing. You can type, ask for a built-in edit, check the preview, undo and redo in each tab. The commands shown under **Commands** use local rules. The two cited reports come from the verified fixture in the desk build.

## Edit a copy in T3 Code

1. In Work, select a tab and write something. Open **Compare with T3 Code or another editor** under the three panels.
2. Choose **Download editor copy**. Keep the original in a dedicated folder you control. Depending on the tab, the download is `Genie-notes.md`, `Ticket.json` or `Lanterns.txt`. The browser handles the download. Check that it completed.
3. Open that folder yourself in T3 Code or another text editor. Edit a duplicate and save it under another name in UTF-8. You can keep changing your draft in Work.
4. Choose **Compare edited file** and select the edited duplicate. Review the original, your draft, the edited passages and the proposed result. Highlighting identifies incoming text. The change list also shows deletions.
5. For each overlap choose **Keep mine** or **Use file**. Changes to different words on one line can be combined. If you edit the draft during review, **Compare again** starts a fresh comparison and clears earlier choices.
6. Choose **Apply reviewed changes**. This makes a single edit in Work. **Undo** restores the exact previous draft and **Redo** reapplies it. Save on device when ready. Export a new copy to carry the result back to the other editor.

**Close review** leaves the original available. **Clear comparison** releases both comparison copies. Starting a new comparison replaces the previous review, even if decoding fails. **Open text file** is a separate action that loads the selected text directly as one undoable edit.

T3 Code stays in a separate application. The desk never opens a project, thread, provider, command or clipboard. It receives only the files selected using its pickers and retains no file handles. It has no way to verify which editor produced a file. Check you chose the matching original. Other applications may have their own sync or provider settings.

## Reopening and storage

**Save on device** writes only the current tab into browser storage alongside already saved tabs. After a reload, reopen Work and select the same tab. Use **Choose original** to restore the starting point from the untouched download, then choose the edited duplicate again. Comparison copies, choices, edit history and conversation are memory-only. Saving a draft does not write to the selected file. Undoing a saved change requires another save to keep the reverted draft after reload.

The existing `hexgenie.v1.draft` storage entry accepts legacy Notes strings and stores new saves as `work-drafts-v1`. Settings → Local storage and permissions → Forget saved drafts removes this entry and the saved message. Open working copies remain in memory.

Ctrl+S or Command+S saves Notes locally. For App code and Game level the existing shortcut requests an export in the browser. Use **Save on device** to persist those tabs locally. The offline Android proof disables all Work pickers and downloads. The shortcut there saves locally when storage permits.

## Limits and checks

- Files are decoded as UTF-8 text, with a leading UTF-8 byte order mark removed and CR or CRLF normalized to LF. Invalid UTF-8 and null characters are rejected. Each draft is limited to 32,000 UTF-16 code units.
- Comparison uses word boundaries, punctuation and whitespace. Same-position insertions and overlapping replacements require a decision if the sides differ. Identical changes appear once. An insertion touching a deletion also requires review.
- The diff stops at 256 edit steps, 400,000 matched token comparisons per side or 64 change groups. Beyond these limits Work presents the whole version as one change. App and game previews validate the proposed schema before apply. Files are always displayed as text.
- A review changes nothing on its own. The proposed text remains available to inspect before a user action. An empty replacement is called out explicitly.

From the repository root, run

```powershell
node --test --test-concurrency=1 scaffold/interface/genesis/work.test.mjs scaffold/interface/genesis/work-compare.test.mjs
node --test scaffold/interface/genesis/work.browser.test.mjs
```

The browser suite accepts `HG_WORK_HTML` pointing to a separately built local HTML file. It uses offline Chromium with disposable contexts, in-memory picker files and downloads, and a locally fulfilled reserved origin to check the Android restrictions. It does not launch T3 Code, contact a server or verify an Android device.
