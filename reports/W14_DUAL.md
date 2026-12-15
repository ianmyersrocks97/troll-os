# W14-DUAL · local notes on Linux

EXTEND W28 on 5c7f70a. The only admitted work is deterministic comparison and checklist generation from the same two packaged notes. No arbitrary path, upload, command or model route is exposed. The offline fallback remains usable when the model is unavailable. No service was installed or enabled during development.

## Source overlay

Use a new absolute staging path. Run as the existing unprivileged hexgenie user from the integration root.

```powershell
wsl.exe -d hexgenie -u hexgenie --exec /usr/bin/python3 -IB os-image/hive/stage.py --cmp /mnt/c/hive-work/cmp --target /tmp/new-hive-overlay
```

The packager reads the explicit os-image/hive/payload.json whitelist. Original public bytes match the reviewed executor_dependencies.json and W15 s9-pantheon.json source hashes. The pinned pyproject.toml identifies the HIVE source layout. Registry fingerprinting needs windows_speech.ps1 as inert, read-only data. Project files stage with LF endings. The manifest SHA-256 is 424dd80aaaee95c2119231f2123e2db4f0493d3b7805ee93af133046fb8db080. The sorted destination-to-SHA-256 JSON for all 88 files hashes to cdeb8c4d3680a3a283fec43edb8b269553721b9aa7e9d222f8b0670bc53b6b01. The image builder should check both values, own the overlay as root, preserve read-only contents and exclude bytecode. A writable image tree fails closed.

The service is a systemd user unit at /usr/lib/systemd/user/hexgenie-hive.service. The desktop entry goes to /usr/share/applications. Target user hexgenie has uid 1000, private /run/user/1000 and a separately mounted /var/lib/hexgenie with pre-created work/ owned by that user at mode 0700. The service creates no mount or substitute profile. A missing volume permits diagnostic errors only. The socket lives at /run/user/1000/hexgenie.sock and checks both peers. Each command uses one JSON line followed by a write-side shutdown. A single foreground worker serializes actions. Directory locks reject a second worker. Pause and cancellation are barrier controls. An active rank subprocess finishes before the next action can be handled.

## Protocol v1

In the guest, pipe one of the following objects to the installed diagnostic client. Use the job from the start response. The GTK client calls the same socket function. Health returns the last bound task and job list.

```sh
echo '{"v":1,"op":"health"}' | /usr/bin/python3 -IB /usr/lib/hexgenie/scaffold/workspace/linux_genie.py call
```

```json
{"v":1,"op":"start","recipe":"compare","scope":"offline-project-documents-v1","sources":["v1.md","v2.md"],"question":"Using only these local notes, what changed between the two versions? Cite each change and save an editable summary."}
{"v":1,"op":"start","recipe":"checklist","scope":"offline-project-documents-v1","sources":["v1.md","v2.md"],"question":"Using only these local notes, make a booking deadline checklist."}
{"v":1,"op":"review","job":"wo-0000000000000000"}
{"v":1,"op":"pause","job":"wo-0000000000000000"}
{"v":1,"op":"resume","job":"wo-0000000000000000"}
{"v":1,"op":"save","job":"wo-0000000000000000","revision":0,"markdown":"Edited output"}
{"v":1,"op":"reopen","job":"wo-0000000000000000"}
{"v":1,"op":"cancel","job":"wo-0000000000000000"}
```

W14-PROMPT makes the comparison question above the desktop default. The original wording “Using only these local notes, what changed in the booking deadline?” still selects the same job. The question is optional in v1. When supplied it must match an approved string for its recipe exactly, including punctuation and whitespace.

Setup acquires a private lock and installs confinement before opening the notebook. If setup fails after locking, the controller releases that lock and refuses subsequent requests with `restart_required`. Restart the worker after correcting the dependency. The security command injects a confinement failure in a separate test interpreter and checks the refusal and untouched state.

Start retrieves and holds. With pause unchecked the GUI also sends resume. Review returns the exact UTF-8 byte ranges, offsets 54 and 52 with lengths 57 and 59 in v1.md and v2.md respectively. Resume checks the evidence, composes and publishes once. Replayed starts return the same task. Cancellation of held work leaves a tombstone for that recipe. Save requires the current integer revision and at most 16384 UTF-8 bytes. An edit is a separate create-only Markdown artifact, linked through the same Store record. Reopen checks the original verified report and the edited bytes. The deterministic verifier makes no claim about the correctness of human edits.

## Execution and verification

The isolated Linux process binds POSIX file identity, directory validation, renameat2 no-replace publication, note descriptors and the pinned decision gateway into the original W28 modules. It uses the native FileHost permission check, Journey submission, fences, control, rank, acceptance, packing, commit and reopen. HIVE Pantheon binds C07 through its original registry, submits work_orders, executes the registered lexrank subprocess and S05 checks and records evidence in the HIVE SQLite Store. The retrieval checkpoint and edit references use the same event projection. No additional queue, executor or memory service runs.

```powershell
wsl.exe -d hexgenie -u hexgenie --exec /usr/bin/python3 -IB scaffold/workspace/test_linux_genie.py --security
wsl.exe -d hexgenie -u hexgenie --exec /usr/bin/python3 -IB scaffold/workspace/test_linux_genie.py
```

The full command includes the security checks and stages a fresh private lab under /dev/shm. It kills and restarts its own isolated worker, compares exact evidence, verifies one accepted result, unchanged envelope and receipt identities, rejects stale edits and tampering, and checks cancellation after restart. The prior W14-DUAL run is in ledger/overseer/packets/W14-DUAL/a1/linux-contract.log. W14-PROMPT logs are under ledger/overseer/packets/W14-PROMPT/a1/. The lab is ephemeral. This tests process recovery only. On this host an earlier /tmp probe hit the unchanged W28 lease after slow fsync calls.

## Remaining evidence

WSL has Python 3.12.3, SQLite 3.45.1 and PyYAML 6.0.1. The public packaging file specifies PyYAML 6.0.3. No dependencies were installed. The image requires Python 3.11+ with sqlite3 and yaml, plus python3-gi and gir1.2-gtk-3.0 for the desktop. GTK 3 introspection is absent in this WSL environment. GTK display and keyboard behavior, guest boot, systemd activation, real mount recovery, power-loss durability and Windows regression execution are NOT_RUN here. Existing W28 sources, checks and fixtures are unchanged.

DBOS is absent. The native W28 submission reserves its dbos.sqlite identity file, but this subset runs only the synchronous Journey steps and HIVE checkpoints. DBOS recovery, W05 resource preflight, live accounting and all model paths remain NOT_RUN. HIVE_RESOURCE_FIXTURE=1 preserves W28's isolated accounting and prohibits live model access. The operator executions, policy decisions, S05 verdicts and saved files are real. The independent reviewer owns the verdict.
