# Games on the private Troll OS desktop

Press Super and search for **Troll OS Sandbox** or **HAUNT Companion**. Asking Trollie to open Box World or HAUNT searches the same installed apps. Select the result to launch it.

* **Troll OS Sandbox** opens Box World directly in Firefox ESR. Its one local HTML file contains the models, fitted weights, effects, hand tracking and notices. It needs WebGL2 for the 3D experience. F7 opens Effects, including Fine symbols and Gore physics → Monsters & NPCs.
* **HAUNT Companion** opens an offline transfer and pairing guide with the Android APK. The game runs on the phone. Start the LAN session on the existing Case File host. Desktop impact pairing needs the sandbox and host on the same computer. This image does not start a server or open firewall ports.

## Refresh an owner image

This extends the private Gesture Lab packaging pattern. The sealed Home Room remains separate. The normal product and proof builds omit the games. The release tool rejects an image containing the private games directory even if the owner marker is missing.

On the release workstation, use a clean, committed game checkout, build the full client with its normal pins and verify the HTML. Stage only the tested APK and full HTML. From the repository root in PowerShell, run

```powershell
$env:CITY_ROOT = 'D:/hive-work/city-pin-b42edd3'
node client/build.mjs --check
python -B os-image/debian13_desktop/real_os/games/bundle.py stage --sandbox client/WorldTree.local.html --apk C:/AR-Party-Horror/builds/android/haunt-p3-v49.apk --out D:/outputs/troll-os-games-1229
```

The stage command checks the embedded weights against the committed rig archive. It uses Unity's Android SDK to verify the package ID, version and signing certificate against HAUNT v48. Use `--android` for a different AndroidPlayer directory. It saves only the two artifacts in a versioned local cache. Review and commit the updated `games/owner-games.pin.json` with the matching client changes. Keep the APK and HTML outside Git.

In the integrated checkout, run the same checks the owner payload uses before starting a disk build. From `os-image/debian13_desktop/real_os`, run

```sh
python3 -B games/bundle.py check
python3 -B -m unittest test_games test_trollie_requests test_hand_lab
```

The default cache is `D:/outputs/troll-os-games-1229` on Windows and `/mnt/d/outputs/troll-os-games-1229` in WSL. Set `HX_OWNER_GAMES` to the cache root if it moves. The existing private `build.py build --owner` command checks the committed client tree and exact artifact sizes and hashes. The guest installer rechecks the installed files in `/usr/share/troll-os/games`. No existing raw disk or installer is updated by staging.
