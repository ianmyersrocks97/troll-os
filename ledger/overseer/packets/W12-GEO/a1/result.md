# BUILT | W12-GEO a1

Branch `hive/W12-GEO-a1` at `60f89a2d2dc12acdc781fe0e2a8e95bc14e2a687`.
Changed `tools/compare_geometry.py`, `tools/tests/test_compare_geometry.py`,
`reports/W12_GEOMETRY.md`. Staged whitespace check passed. Clean after commit.

Run at the assigned integration root. Logs in `ledger/overseer/packets/W12-GEO/a1/`.

- `python -IB tools/tests/test_compare_geometry.py test` exited 0 in 9.877 s, builder-test.log.
- `python -IB tools/tests/test_compare_geometry.py contract` exited 0 in 0.488 s, builder-contract.log.
- `python -IB tools/tests/test_compare_geometry.py security` exited 0 in 3.226 s, builder-security.log.

1. Three analytic prisms converted to binary STL on both paths. Independent decode and directed incidence caught an open seam with unchanged volume, dimensions and 12 distinct faces. Contract rejected 36 meshes, 19 outputs, 3 claims and 7 packets.
2. Four paired launches and five warm repeats each. All hashes matched. Median child wall 970 ms scalar and 1232 ms NumPy. Retain scalar. Report includes terms and limitations.
3. Verified all 1062 admitted payload files, STOP, drift, audit denials, cleanup and fresh scalar replay. No publication or activation. Audit controls assume trusted native code.

Failure class none. Final command wall 13.590 s combined. Total builder wall, token counters and peak RAM/VRAM unknown without instrumentation. Subscription cost unmetered.
