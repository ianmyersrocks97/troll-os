# HIVE reviews on Troll OS

Open **Ask Trollie → Models → HIVE**, or type **HIVE** in Ask Trollie. Use an adult profile. Turn on HIVE to start gathering evidence for that profile. Turn it off to stop collecting and reviewing. **Clear history** forgets the review evidence and briefing after confirmation. It leaves ordinary task history alone. Earlier backups can still contain these records after clearing or expiry.

## What runs

This extends the existing HIVE Store, sleep cycle and quiet maintenance clock. The core records the registered tool ID, a timestamp and a fixed outcome (blocked, failed or cleanup unconfirmed) when an approved local creator job fails. Cancellations and interrupted jobs discovered at startup are excluded because neither proves the tool failed. No prompts, file names, answers or error text are copied. Each profile retains at most 128 events. The review excludes anything older than seven days. An hourly sweep on the running clock expires inactive profiles too.

After the startup beat, the coordinator checks for new work each minute. Voice, a local job, a game, OBS, paused self-tuning or STOP can postpone work. A review uses the existing light sleep, deep sleep, guardrail draft and briefing code on a disposable copy of the evidence. It shows up to five recurring issues, with at most eight examples per issue used for consolidation. Suggestions do not change policy, models or tools. **Run when quiet** queues a fresh review even without new events. **Refresh** shows the latest result.

The service stays in the core's slice. No extra daemon, goal execution, model, download or payment is involved. The general supervisor and its maintenance hold are unchanged. One review can run at a time. The engine checks for interruption between operations and has a cooperative 30-second budget. Failed reviews back off for five minutes. Only a complete result for the unchanged profile, STOP generation and evidence replaces the previous one. The service manager owns the scratch directory. A killed review can recompute after recovery without saving a duplicate result or replaying a creator job.

## Combined image checks

1. Boot offline. Check that the coordinator is in the AI slice and owns its private runtime directory at `/run/hexgenie/hive-review`. Open the HIVE page in Trollie. Confirm the initial state is off.
2. Enable it on a disposable adult test profile. Use a file called `broken.png` containing only the 12 ASCII bytes `not an image`. Attach it to “Resize this photo to 40 by 32” and approve by keyboard. Repeat with a new approval. Both HIVE-242 jobs should reach failed with zero model calls. A planning refusal does not qualify. The exact compose and confirm calls are in `test_local_unreadable_photo_reaches_hive_without_a_model`.
3. Leave the desktop quiet with self-tuning active. Refresh after the second beat. Check the count, timestamp and one suggestion for the repeated failure. Check that another quiet beat does not change the timestamp. Verify the other adult profile remains off and a guest or child cannot see the briefing.
4. Request another review. Interrupt during processing via STOP. Verify the fresh core under STOP does no review work. After a deliberate clear, expect one published result and an empty scratch directory. Repeat with an unexpected core restart. Record a missed interruption window as untested.
5. Clear history, turn off, restart and confirm the cleared state. Confirm neither the HIVE supervisor nor any model or external process was launched by the review.
