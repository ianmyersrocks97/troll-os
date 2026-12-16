# Pantheon independent evaluation, 16 December 2026

**BLOCKED** for independent evaluation under OD13. This records the a2-07 handoff.
The master plan's workspace composition test also called G2 is separate.

**EXTEND** the locked Inspect AI installation and reuse the existing W25 kit.
No scorer, fixture, model setting or protected collection changed. No model or
provider was called. No result here grants admission.

| Public check | Observed result |
|---|---|
| Inspect AI 0.3.297 bundled theory_of_mind, all 100 in file order, 100 distinct inputs | First explicit object location was exact on 47/100 with the built-in case-sensitive exact match scorer. This measures a CPU rule on public state tracking questions. No training split, retries or model comparison. |
| W25 archive, 23 files checked against SHA256SUMS, dedicated hexgenie WSL | Public rehearsal matched the frozen result. Control 4/10, correction 10/10, six wins, four ties, no unknowns or regressions. |
| Automated checks | Five aggregate checks, four guest policy checks and seven learning checks passed. |

Use the locked Windows runtime at the checkout root. The rehearsal extracts
the verified archive into disposable scratch to preserve the original bytes.

~~~powershell
$py = 'D:/Plans/hexGenieOS/runtime/python-no-build-s0-02-fix/Scripts/python.exe'
& $py -IB tools/g2_public.py public
& $py -IB tools/g2_public.py rehearse
& $py -IB tools/test_g2_aggregate.py
& $py -IB tools/test_custodian_policy.py
& $py -IB -m unittest discover -s scaffold/runner -p test_pantheon_learning.py
~~~

## Independent return

1. The owner names an independent custodian. Keep all cases, targets, ratings,
   comments and private logs outside chat and builder files. Verify the
   detached offline environment, builder denial and evaluator independence.
2. Follow [the W25 protocol](../ledger/overseer/packets/HX-MASTER/a1/custodian.md)
   in a separate copy of the [frozen kit](W25-custodian-s14.zip). Record the
   corpus SHA-256 over 20 to 1,000 unique unseen cases through an authenticated
   channel before the run. Preserve the exact control and correction.
3. Only the documented aggregate and hashes return. Feed the aggregate JSON
   alone on stdin to the following command. Use the prior commitment, never a
   digest copied from the returned result.

~~~powershell
Get-Content -Raw $aggregatePath | & $py -IB tools/g2_aggregate.py $priorCommitment
~~~

The checker verifies shape, pins, commitment, digest and paired counts. It
cannot authenticate custody. Any nonzero exit means refusal. Separate human
review still requires independent anchors and two retained ratings per case
under [W03](../ledger/overseer/packets/W28/a1/evaluation-freeze.json). The
[a2 guest session](../docs/A2_CUSTODIAN.md) uses a distinct deadline task.
Its generated examples cannot replace the human panel. An admitted HIVE
model comparison on the public set remains unrun.
