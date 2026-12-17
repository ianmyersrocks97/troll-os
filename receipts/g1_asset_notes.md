# W21 public destinations, replacement v2

W00 recorded a clean site tree at `37e507d47c7170b6e29d3366ca5daaa42a18f131`. A read-only comparison of the 29 public note blobs matched their original W21 sizes, the later [route hashes](../ledger/overseer/packets/HX-MASTER/a1/w21.json) and the current checkout byte for byte.
The [replacement](g1_asset_baseline_v2.json) leaves the 29 historical nulls intact. It binds each original ASCII route by SHA-256. All 56 routes resolve to 55 distinct files. Two aliases point to the same file. The verifier hashes raw bytes, including checkout line endings.
Run the following at the worktree root. The repeat check uses only pinned evidence and allowlisted local files.

    $py='D:/Plans/hexGenieOS/runtime/python-no-build-s0-02-fix/Scripts/python.exe'
    & $py -IB tools/g1_asset_test.py
    & $py -IB tools/g1_asset_baseline.py --check

The [prior hardware inventory](../ledger/overseer/packets/HX-MASTER/a1/hardware.json) identifies only another project's emulator. No ownership or provisioning evidence for `HIVE_Offline_API35` was found in the project records checked. Verify a dedicated disposable target, its source image and approved APK identities before device trials. Offline rendering, live routes, transfer, app operation, signed recovery and second-device consent remain outside this evidence.
