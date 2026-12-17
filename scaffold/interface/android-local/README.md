# HexGenieOS Android offline proof

The local package `dev.hexgenie.offlineproof` embeds [the Genesis desk](../genesis/HexGenieOS.html) byte for byte. It requires Android API 26 or newer with WebView, targets API 35, and declares no permissions. The launcher is its only exported entry point. The package is marked test-only and signed with a dedicated development certificate. Java and WebView debugging stay off.

The desk uses a reserved origin for private DOM storage. Raw file and content URLs, network loads, external navigation, popup windows, system permission dialogs, and file import or export are disabled. It has no native JavaScript bridge. Backup and device transfer are excluded. Use only synthetic test data. The dedicated Android 35 emulator ran the tests in the [device report](../../../receipts/g1_android_emulator.json). They covered the WebView, gesture handling, one-step undo, a test update, and a saved shape reopened after relaunch. Uninstall behavior and physical hardware remain untested.

## Build and verify

Run the following from the worktree root after rebuilding the Genesis desk.

```powershell
$py = 'D:/Plans/hexGenieOS/runtime/python-no-build-s0-02-fix/Scripts/python.exe'
& $py -IB scaffold/interface/android-local/build.py
& $py -IB scaffold/interface/android-local/build.py --check
& $py -IB scaffold/interface/android-local/test_build.py -v
```

These commands use the installed JDK 17 and Android SDK Build Tools 36.0.0 directly. They do not install dependencies, start services, or contact a device. The build pins the tools and the compiled native shell. Review those pins after a change to Android code, resources or tools. The desk can evolve independently.

The signed output and corresponding JSON receipt are under `D:/hive-work/genesis-checks-1217/android/` as `HexGenieOS-offline-test.apk` and `HexGenieOS-offline-test.json`. A 90-day test identity is created on first build under a Windows access list limited to the current user. Keep all signing material there and out of source control. With the same inputs and identity the APK should be reproducible.

The host checks validate APK v2 and v3 signatures, alignment, the exact package entry list, the desk digest, permissions, native bytecode and transfer rules. Regression tests reject a changed desk, altered shell, unsigned repack, extra assets, unexpected components and relaxed HTML policy. The build receipt records host checks only and keeps `device` set to `NOT_RUN`. The separate device report refers to one specific signed APK by digest.
