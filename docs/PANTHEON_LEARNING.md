# Pantheon learning replay

Local development on 7ce978b, Windows pinned Python, no unattended task. The [machine receipt](../artifacts/pantheon-learning.json) contains the test output, code hashes, 99 original measurements and replay checks. Six existing and seven new tests passed. A disposable date format failure drove a bounded tool-setting proposal. The candidate never received expected labels. These are public synthetic examples within the driver. They provide no independent verification.

| Pantheon | Existing track | Result | Next condition |
| --- | --- | --- | --- |
| WO-02 / AQ-02 | a2 06, W28 | Two parent-bound comparison edits only. Verifier, budget and model edits rejected. | Admit a pinned isolated Harness² build and use a separate verifier. |
| WO-08 / AQ-10 | W11, W26 | HIVE-437 round-tripped through its pinned Markdown and sidecar. A revoked import failed. No activation. | Verify ECC provenance and signed pack inputs through W26. |
| WO-09 / AQ-09 | a2 06 | Simulated user activity paused after 47 of 99 rows. A fresh process rechecked 47 and finished. The second restart retested all 99. Unknown OBS or activity yields. Morning projection marks the proposal HYP. | Wire live protected-app telemetry and trusted scheduler persistence before unattended use. |
| WO-10 / AQ-04 | U03, U18 | Typed source and seat bindings, exact quoted line checks, partials, duplicate suppression, dispute retention and retry only for missing sides. Claims stay unverified. | Review pinned DeerFlow source. Compare two admitted seats against one plus verifier at equal cost. |
| WO-15 / AQ-13 | a2 06 | One factor, two alternatives. Index tied the anchor at 31/33 and was dropped. Slash-date handling reached 33/33 with all 30 retained. Injected regression rejected. Original recipe remains active. | Independent unseen evaluation and budget comparison before any promotion. |
| WO-16 / AQ-15 | a2 07 | Frozen disposable w28-replay-v1 line-pair baseline. 30 retained, one discovery, two probes. | Select and freeze a public set and admit a single model. Human review and independent 20-case panel remain separate. |

Measured comparison time was 3.8048 ms in total. The prefix and full rechecks took 0.6057 ms and 4.2174 ms. These exclude process startup and test harness overhead. No model calls, media, tokens or provider spend. Tokens per independently verified success is undefined.

## Reproduction

Use the pinned isolated Python runtime from the checkout root.

```powershell
$py = 'D:/Plans/hexGenieOS/runtime/python-no-build-s0-02-fix/Scripts/python.exe'
& $py -IB -m unittest discover -s scaffold/runner -p 'test_idle_replay.py' -v
& $py -IB -m unittest discover -s scaffold/runner -p 'test_pantheon_learning.py' -v
'[]' | & $py -IB scaffold/runner/pantheon_learning.py
```

The CLI accepts a trusted supervisor's score-row array on standard input and emits JSON on standard output. It has no install, admission, scheduler or model side effects. Original timings are accounting metadata from the caller. Every score and output hash is recomputed before completion.
