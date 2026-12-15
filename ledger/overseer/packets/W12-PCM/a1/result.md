# BUILT | W12-PCM a1

Branch `hive/W12-PCM-a1` at `5eb70f608d59f928092277974e8cf2b057fe669d`.
Changed only tools/compare_pcm.py, tools/tests/test_compare_pcm.py and reports/W12_PCM.md.
Evidence paths below are relative to ledger/overseer/packets/W12-PCM/a1/.

| Command | Exit | Evidence |
|---|---:|---|
| python -IB tools/tests/test_compare_pcm.py test | 0 | builder-test.log |
| python -IB tools/tests/test_compare_pcm.py contract | 0 | builder-contract.log |
| python -IB tools/tests/test_compare_pcm.py security | 0 | builder-security.log |

1. Independent rational oracle checked 98,617 frames across 16 cases. W08 exact. Candidate failed quantization in six cases including 24,576 of 65,536 unique words at quarter gain despite correct peaks. See test and contract.
2. Report records CPython, installed notice, W02/W08 pins, input/output, cold and counterbalanced warm results. Test records four fresh processes per arm, timings and traced peaks of 2,435,445 and 264,929 bytes.
3. Real scoped MediaHost and DecisionGateway allowed 16 requests and 16 replays without publication. Security covers revocation, STOP, stale and changed pins. Contract rejected 21 bad plans without children. Retain W08. Activation NOT_RUN.

Builder failure class none. Candidate semantic FAIL. Builder wall approximately 9 minutes, checks 7.593 seconds combined. Token counters, peak process RAM and VRAM unknown, no session counters available. Paid amount unknown under subscription. Independent review pending.
