# W17 | A Windows copy of a verified preview

**EXTEND** W15's local Desk with one optional Windows export. This L03 development check uses keyboard events in headless Textual Pilot. No desktop window, installation, publishing or production activation. Neither the ZIP nor the sample profile survives the check.

## What the operator sees

1. Choose **1 Prints** or **2 Glass**. Use **P** for Plan, **D** to queue, **A** to audit links and **Z** to pack the five files. **O** shows the local outputs and receipts. The verified local preview works by itself.
2. Press **X** for Windows export. The review shows the sample, the temporary Windows Preview folder, the single file `preview.zip` and the read-only Windows PowerShell / .NET checker. **Esc** or **C** backs out. **Q** closes the session. Exiting a review never removes an already saved copy.
3. **W** approves saving this ZIP once. The copy is unverified until **V** separately approves readback. Neither Enter, Tab, a theme change nor changing the displayed page can authorize either action. Each review lasts at most 20 seconds. After cancellation or expiry start again with **X**. The trusted parent checks the deadline even if the last screen is still painted.
4. A verified replay needs **X** and **V** again. The host checks the current work, permission, file identity and bytes, app pins and previous proof. It reports the prior check and launches nothing. An interrupted save with a known creation witness still requires explicit readback. An interrupted checker leaves the file unverified.

## Authority and recovery

- The isolated W15 child still owns its Desk and the real Task/Pantheon workflow. It uses W15's existing scratch exception. The W17 supervisor creates a separate disposable Windows Preview folder beside the checker's private profile and a decoy. It has no user folder picker. This is an allowlisted synthetic host operation.
- The parent drives Pilot, checks that the requested key actually reached the desk, verifies the approved W11 sample and binds the task, project witness, tool revision, manifest, result, ZIP, physical directories, operation, expiry, destination, checker command and installed file identities. A one-use W04 Grant stays in the parent. Over a private pipe the child rechecks the current W15 result and invokes W08 FileHost's real W04 gateway. A display string or a data field cannot grant access.
- The driver uses W08 physical checks, including exact spelling, single links and stable identities. It denies reparse points and alternate data streams on the output. The two system files have existing servicing links. Their installed link counts and SHA-256 pins are checked separately. The CLR can report different casing for the same system assembly, whose loaded file hash is also checked.
- Following W05's create-only pattern, a flushed private file is published by a same-volume Windows rename that fails if the destination exists. No conflicting file is quarantined, replaced or adopted. This is ZIP publication only. The Store, usage and result receipts remain with HIVE. No secondary ledger or receipt writer.
- The checker opens only the known ZIP in read mode and returns five ordered pairs of SHA-256 hashes over UTF-8 names and entry contents. The host compares the exact 650-byte proof with independently approved sample data. It never extracts files, renders HTML, prints bodies or echoes native error text.
- Both fixed children start suspended in a Windows kill-on-close Job. The Pilot tree has a 75-second deadline and the checker has 12 seconds. The parent uses a five-second reap timeout. The isolated W15 hook denies subprocess and network events after creation of the stdlib event loop. The checker has an allowlisted environment, no stdin and one constant command.

## Reproduction

Run from the assigned integration worktree on the pinned Windows Python 3.11 host. These checks need the local W05, W11, W15 and W17 evidence and pinned runtime. No foreground mode is provided.

```powershell
python -IB scaffold/workspace/test_host_export.py test
python -IB scaffold/workspace/test_host_export.py contract
python -IB scaffold/workspace/test_host_export.py security
```

## Evidence and limits

The builder used three local logs under `ledger/overseer/packets/W17/a1`. Times include preflight and cleanup. Checks overlapped, so their durations do not add up to elapsed development time. ZIP timestamps and temporary paths make ZIP and job identities specific to each run. The ordered member hashes are repeatable.

| Log | Exit | Wall seconds | Coverage |
| --- | ---: | ---: | --- |
| `builder-test.log` | 0 | 62.547 | Two complete Pilot round trips |
| `builder-contract.log` | 0 | 101.062 | Interruptions, restart, replay, fallback and ordinary Cancel |
| `builder-security.log` | 0 | 158.625 | Refusals, physical controls and live checker cancellation |

Each sample required two gateway decisions, one creation and one reaped checker. The two real readbacks matched all five members.

| Sample | Pilot size | Job | ZIP bytes | Checker seconds |
| --- | --- | --- | ---: | ---: |
| Prints | 80x24 | `wo-12bb8ad5722c8511` | 939 | 0.657 |
| Glass | 62x20 | `wo-e1ec42223b1fe008` | 966 | 0.515 |

The interrupt checks injected an exception at each side of the rename. The first kept a complete stage and left the destination empty. The second kept one unverified file. A new Pilot interpreter reopened the unchanged W15 Store, obtained fresh approval, then checked the copy. A subsequent authorized replay left both the creation and checker counts at one. W15 direct Pantheon completed both steps and replayed with zero new steps or result receipts. Ordinary C still blocked Pack after the first step.

Pilot examined painted text and the focus marker at each key. Without a completed job, **X** failed. Skipping **X**, Escape, C, Enter on Cancel, changing the sample, changing display settings, a shifted idle deadline, an expired typed grant, STOP and a stale audit all produced no Windows effect. A synthetic credential-shaped string in the corrupted audit did not appear on screen or in child output. Errors use fixed text. Builder logs contain only structural results, timings and digests.

Negative cases covered a menu-only request, revocation, rebound grants, wrong app pin, destination replacement, extra files, a real hardlink, a real NTFS alternate stream, a valid same-name five-file substitute ZIP and a false ordered proof with correct names and a wrong body digest. The host rejected an existing byte-identical foreign ZIP without modifying it. A separately authorized checker was revoked after launch and reaped without credit or retry. Every case checked its sibling sentinel before cleanup.

This assumes one trusted operator, an exclusive local NTFS workspace, the pinned Windows installation and a surviving supervisor. The restart test replaced the Pilot process. It did not force a machine crash or lose the parent. There is no durable external approval or recovery service. Unknown bytes stay unverified. Process jobs, Python audit hooks and path rechecks cannot guarantee confinement against compromised native code, a hostile concurrent writer or sudden loss of the parent. Private profile redirection is not an OS sandbox. Resource accounting is a fixture. No human usability trial, broader Windows integration, independent review or release readiness is implied. Builder token counts and RAM and VRAM peaks were unavailable.
