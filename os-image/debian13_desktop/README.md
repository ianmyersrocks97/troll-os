# Debian desktop proof

Focus 19 builds one x86-64 Debian 13 disk with GRUB for BIOS and a removable-media UEFI boot path. Use the existing unprivileged `hexgenie` account in the dedicated WSL distribution with KVM. Check the inputs in [common.py](common.py) before running. The builder and boot runner write **their own virtual disks** inside that account's home. The offline guest sees no virtual network card. The runner refuses a modified base image.

## Local verification

Run in a clean, standalone checkout with this directory as the current directory. The build expects the reviewed Debian keyring, signed indexes, package and wheel caches, builder8 kernel and initrd, QEMU tools, local source checkouts and Genesis bundle. The inputs already have fixed SHA-256 pins. Do not regenerate locks as part of a proof run.

```sh
python3 -B trixie_pins.py verify
python3 -B image_audit.py
python3 -B disk_builder.py build
python3 -B kvm_runner.py
python3 -B kvm_runner.py --uefi
```

Run a single build or test at a time. Archive results before another build. The two firmware tests take separate writable qcow2 overlays of the same as-built RAW. Both compare its hash before and after. Each boots slot A, checks the kiosk and coordinator, rejects a wrong update key and installs a deliberately unhealthy update on B. The second boot must reject B. The third must return to A, verify the state canary and reach the coordinator again.

* The two read-only roots are 6 GiB each. A 2 GiB state partition persists across rollback. The 256 MiB EFI system partition coexists with the BIOS and shared boot partitions. A previous 2 GiB root layout cannot be upgraded by a slot update. Any physical reflash needs an explicit owner decision and backup.
* `trixie-desktop.lock.json` separates the signed main and non-free-firmware indexes. Only `firmware-sof-signed` is admitted from the latter. Check the independent notice hash in the software bill of materials. Driverless printing uses the client, daemon, core drivers, IPP tools and server common data. The builder runs `cupsd -t` and checks the required programs. This does not test a printer.
* The offline proof build includes a dedicated test overlay, temporary app permits, synthetic workloads and development RAUC material. The product payload excludes the proof overlay and its permits. `disk_builder.py build --product` builds a separate product candidate and replaces the working disk. Never distribute a proof build as a release.
* The two evidence reports are `focus6-kvm-evidence.json` and `focus19-uefi-kvm-evidence.json` under the runtime in [common.py](common.py). Compare source commits, payload and disk hashes, check all three boot records per report and retain the build result and console logs. A single good boot cannot establish rollback.
* Inspect [GPU-AND-SECURE-BOOT.md](GPU-AND-SECURE-BOOT.md) for the separate offline compiler, module provenance and enrollment boundary. An OVMF boot here does not establish Secure Boot or hardware compatibility.

## What the guest exercises

The coordinator uses a private Unix socket and DBOS. The first boot interrupts an active three-item workflow after persisted progress. It checks the restarted process, workflow identity, prior commits, output contents and exactly one export for each item. The host Stop bindings are separate from the WebKit page. The kiosk loads the 3D Home Room (`HomeRoom.html`, the pinned `node build.mjs --spatial` build with placeholder art; `HX_ROOM_HTML` points a clean WSL checkout at the host build, and the packager refuses a stale file). If the guest has no usable WebGL2 the room falls back to its 2.5D Canvas2D view inside the same page. The Coordinator still serves the flat `HexGenieOS.html`. If `HomeRoom.html` is missing, cut off, fails to load or crashes its web process three times in ten minutes, the kiosk re-pins the same rules (one exact URI, top frame, a capability per document, read-only) to the flat `HexGenieOS.html` and says so in a native label; Super+Z tries the room again. On the kiosk, Escape, F2 and the Home key return to the Home Room. The packager refuses a room build whose bytes or recorded sources differ from `spatial/kiosk-room.pin.json`. Native page-to-host messaging and kiosk recovery are Focus 21 (H1a); the proof gates add eight room rows around the 13 H1a rows: `room_document`, `room_render`, `room_csp`, `room_fallback` before them and `room_recovery`, `room_home`, `room_load_fallback`, `room_crash_fallback` after them.

The hosted service templates run a sealed local deployment with a dedicated account per host. AppArmor profiles stack on execution. The service has private networking, devices and temporary files, no ambient privileges and no access to coordinator state. The guest probes a real Flatpak, rootless Podman with runc, and the browser isolation container with a first-party probe executable. This last probe does not exercise a full browser.

The coordinator's Offline Switch talks to a separate peer-checked policy service. Only this service applies the fixed nftables table. A cold install has 30 seconds to load modules. Later commands are bounded to two seconds. Clearing Offline retains the per-user no-grant rules. The proof checks counters with real datagrams across on, off and on again. It also requires successful positive controls outside confinement. The display preflight compares the live listener inode inside the launching unit before entering each sandbox, then checks both display paths and the coordinator and policy sockets from inside it.

No third-party applications, launch permits, model weights or GPU modules are granted by the desktop proof. Real Wi-Fi, audio, Bluetooth, removable storage, printing, user-approved applications, Secure Boot and display hardware need separate physical results.
