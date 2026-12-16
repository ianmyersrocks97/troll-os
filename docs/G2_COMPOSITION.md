# Saved meeting prep diagnostic

This private Windows check exercises the composition rows in [the build plan](../MASTER_BUILD_PLAN.md#p2-workspace-model). The [receipt](../receipts/G2-composition.json) records the code revision and hashes. Use the pinned Windows Python and the existing City Playwright installation.

```powershell
& 'D:/Plans/hexGenieOS/runtime/python-no-build-s0-02-fix/Scripts/python.exe' -IB scaffold/workspace/test_meeting_prep.py -v
```

[Project](../scaffold/workspace/meeting_prep.py) accepts a private SQLite connection and a host permission callback. It uses W28's hash-checked comparison on a closed synthetic pair. A saved manifest selects the ordered views and one of two fixed graphs. A separate project revision stores exactly two selected claims and their citation spans. The owner of the profile controls access. A manifest cannot grant it.

- Correcting the booking date leaves the quoted source intact. Changing a date after a manual checklist edit flags a conflict and keeps the edit. Undo appends a revision.
- Opening an app reads its saved views. Only explicit composition can write a new deck. A renderer outage or intervening edit discards the pending result. An unchanged retry reuses its draft.
- The deck contains editable Markdown and escaped HTML. Offline Chromium checks five sections with request interception. A second Python process reopens the SQLite database read-only and compares the full response.
- To switch to the checklist and source panels, call `save_layout(manifest(("checklist", "sources")), expected=current_app)`. The saved project and citations stay in place.

## Desktop preview

Run Pantheon.cmd in this checkout. Use **Meeting prep** beside Apply. It opens a saved Harbor draft with claims C1 and C3. Select C1, enter a date such as 2027-02-10 and click **Set date**. Select C3, enter the new task and click **Set task**. **Build five slides** saves the draft and displays Markdown. **Switch layout** alternates between the saved source/checklist layout and the slide layout. Close and reopen the panel to recover the last layout and edits. **Undo** restores the preceding revision as a new revision. A local stop blanks the panel. This preview uses the Forge private profile and a separate SQLite database.

This is a synthetic desktop diagnostic. It does not admit personal documents, modify source files, export files, or run inference through the W28 controller. Permission checks cover views inside the diagnostic. The trusted profile holder can still read the local database. G1, independent review, an approved additional pair, an actual source-file revision, installed desktop tests and independent human evaluation remain separate.
