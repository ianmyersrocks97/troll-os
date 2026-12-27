# HexGenieOS / HIVE post-build audit

**Daily-driver verdict — NO-GO for replacing the production desktop.** Keep the independent creator installation and run T3 outside the HIVE tree, graphical session and OS update boundary. The target is private Debian build `736929ee22` from 27 December 2026. I use “recovery revision” for this build, “input revision” for `06e33c90fb`, “corrective” for `673b5df487` and “reference” for `f510b373d5`. The results stay separate.

**An outage can look healthy.** I observed zero kiosk processes and no window while the kiosk state still read live and loaded. The boot health unit stayed active even when both Sway and the coordinator were stopped. Verify a real window, renderer, responsive page and authenticated coordinator before trusting the desktop. **Keep HIVE off the program feed during recovery.** On `736929ee22` the [draft had closed](D:/outputs/hx-parity-20261227/stop-dialog-refresh.json) by the first check 27 ms after both STOP indicators agreed. The [selected request](D:/outputs/hx-parity-20261227/refresh-window-05.json) and [request awaiting approval](D:/outputs/hx-parity-20261227/refresh-window-06.json) also disappeared in separate viewer trials. The [viewer can accept stale pixels](D:/outputs/hx-parity-20261227/refresh-viewer-controller.json) when deliberately reopened. Check it in private.

[Phone summary](D:/outputs/hx-parity-20261227/READINESS.md) · [OS gap matrix](#1-os-gap-matrix) · [Software verification checklist](#2-software-verification-checklist) · [Fail-safe and recovery runbook](#3-fail-safe-and-recovery-runbook) · [Reproduction and evidence](#4-reproduction-and-evidence)

| Decision | Evidence and next step |
|---|---|
| What actually booted? | **BIOS and UEFI passed on `736929ee22`.** Both private three-boot trials passed 22 of 22 desktop checks, including typing. Each rejected the wrong signer, tried an unhealthy B, recovered to A and reopened six files with matching sizes and hashes. Both measured 2 ms at the 95th percentile of in-page requests. The [private image](#build-and-source-checks) remains on release hold. |
| Can I keep creating? | **Keep the independent Windows setup.** During a [60.063 s guest outage](D:/outputs/hx-parity-20261227/refresh-cpu.json), the CPU recorder and receiver matched all 3,880 frames. Earlier OBS/NVENC recordings continued through two other outages. One complete drill passed and one missed the final controller check. No new OBS test ran on this disk. Real capture, licensed Resolve, external delivery and physical failover remain open. |
| Can I diagnose a dead HIVE desktop? | **The independent controller worked in the outage drill.** I read this project on the controller while the compositor and coordinator were down. [All 13 Windows and both Linux checks](D:/outputs/hx-parity-20261227/refresh-cpu.json) succeeded inside that interval. In a separate [30-minute test](D:/outputs/hx-parity-20261227/windows-half-hour-1-review.json), two local T3 checks failed. The Pixel reached T3 before the outage. A fresh outage login is unverified. The offline guest still lacks a proven interactive maintenance route from T3. |
| What is urgent on the existing host? | Windows T3 was listening on all IPv4 interfaces. A TCP application allow rule covered Private and Public profiles with any remote address. [Inspect before changing access](#reach-t3-without-the-hive-desktop). Verify a second operator path before restricting the current one. Internet reachability was never established. |

**During a fault**, start with the [offline outage card](D:/outputs/hx-parity-20261227/START-HERE.md). Use the [controller check](#reach-t3-without-the-hive-desktop) or [standalone media rescue](#keep-creating-and-recording) on the independent Windows installation. Both helpers have tested copies outside the HIVE checkout. Run only after checking their hashes. For a copy that can be checked without the source tree, keep the [standalone rescue ZIP](D:/outputs/hx-parity-20261227/Creator-Rescue-2.zip) and [verification instructions](#standalone-recovery-kit) on separate trusted storage.

### What I would fix first

1. **Keep an independent control path.** Establish an authenticated maintenance console and protected log export, then prove a fresh T3 login from a second tailnet device with the desktop down. Keep a physical recovery option.
2. **Separate creator workloads.** Leave HIVE isolated. Give OBS, Studio and the CPU fallback a production session, driver, storage, configuration, version policy and recovery image of their own. For uninterrupted output, use a second machine with its own path from camera to receiver.
3. **Prove the actual machine before changing boots.** Close the NVIDIA/Sway startup risk, signed driver and firmware gaps, backups, session recovery, audio and capture routing. Rehearse a rollback and a sustained local recording with the real devices. The [acceptance checks](#acceptance-criteria-for-a-daily-driver-decision) define the next decision.

### Target and limits

**Private x86-64 Debian 13 (trixie) proof.** This assesses the standalone Sway/WebKit kiosk and RAUC A/B design on `hx/os-first-1226` at `736929ee22f4ce1f1edb6d9826e8c0c024e5a602`, HIVE-AI `a640ebe5bf5cfb178e6779276d887eae6d53c133`. This is slot `os-first-speech-736929ee22-01`, RAW SHA-256 `686d142b2282566fb9e5f2b594156ebeef3fdfcd57de38f4c08d3de25e6b2bdd`. The earlier input revision used `os-first-speech-06e33c90fb-01` at `06e33c90fbd01d540c2800b1a55a00dfd8ee83f4`, RAW SHA-256 `bf91b4e3e93bf3eb27bb2cfe36e52a388ec0a253790c6f78c6f1394c84980bf7`. The corrective disk is `os-first-speech-673b5df487-01` at `673b5df4879b8d7735f15270d9f8efc4cba21800`. The earlier reference is `os-first-speech-f510b373d5-03` at `f510b373d56dbe06cceb965b97b46653665269ea`. Neither a Windows preview nor the Fedora bootc track qualifies this standalone build. Changes after the named revision need a separate check. The test image includes 17 proof-only files. No production URL, release signature or physical cutover is implied. The Windows installation is the independent controller for this lab. The Linux controller exercise runs in its own WSL userland. Both still share the same physical PC.

**Install and distribution decision.** The image passed its private package scan. The [build receipt](D:/outputs/hx-parity-20261227/refresh.json) retains three release holds. Resolve the libpcaudio0 notice discrepancy, restrict the PocketSphinx English exception to the private test image and review the corresponding source and source offer before redistribution.

The audit checkout starts at `e8abd75d95c08072dd4bdc4835e3ae37bff73ed5`. Source links there describe the baseline. The reference changed the builder, kiosk and proof fixtures relative to that baseline. The corrective payload changed the interface, app checks and speech handling while retaining the reference image code. The input revision changed the focus handoff, STOP checks, coordinator service environment, rendering limits and application examples. The recovery revision changed the local STOP response, room-map retries and spoken digits. Use the candidate commit above for exact reconstruction. I checked that the firmware scoring and package-lock helpers used for replay were unchanged between those commits. Physical NVIDIA, camera, license and recovery-console claims require direct evidence on the intended machine. All timestamps below are UTC unless specified.

The comparison records **16 Critical**, **7 Workflow Friction** and **1 Low Priority** gaps for this workload. Some reflect deliberate kiosk restrictions. Absence of a test is marked as unproven where the code or image does not establish absence. Each count represents a workflow category. The checklist separates actual results from installation recipes. A Linux vendor claim, a Windows run, WSL GPU translation, a Debian VM and a physical workstation are distinct levels of evidence.

## 1. OS gap matrix

**How to read this table.** Each cell describes the usable baseline on supported hardware or a clearly marked add-on. Arch supplies components for a user-built system. A package in a distribution repository does not mean it ships enabled. Apple silicon has its own video engines. The Mac column compares the workflow, with no assumption of RTX support. The Linux columns describe regular desktops, separate from the HIVE guest.

**Critical** blocks Ian’s daily work or recovery. **Workflow Friction** needs a workaround. **Low Priority** can wait. **Native** means an image, service, policy or driver change inside the existing design. **Flatpak/container** supplies an application once a suitable session and devices exist. **Architecture** changes a trust boundary, update domain, session or storage design.

| Capability | macOS | Windows 11 | Ubuntu Desktop | Fedora Workstation | Arch Linux | HexGenieOS / HIVE finding | Impact | Remediation |
|---|---|---|---|---|---|---|---|---|
| Recovery access with a dead desktop | Recovery, Terminal, optional SSH | WinRE, console, optional OpenSSH | TTY, recovery, SSH package | TTY, rescue, SSH service | TTY, live media, SSH package | Serial getty active but root locked, HIVE uses `nologin`, zero ordinary shell users and no SSH server. TTY2 inactive. No operator path from the out-of-tree controller to a wedged guest. | Critical | **Architecture** — dedicated authenticated maintenance channel, tested local console and independent controller. |
| Signed boot and fallback | Verified boot on supported Macs, Recovery | Secure Boot, WinRE, update removal | Signed shim, older kernels | Signed shim, older kernels | Owner configures signing and rescue | RAUC rejected a wrong signer and returned to A from an unhealthy B under both firmware modes on a private test key. No release trust chain or tested physical recovery media. | Critical | **Native + Architecture** — sign the whole boot path and modules, validate both roots and a separate rescue image on the target machine. |
| Persistent diagnostics | Console, crash reports | Event Viewer, dumps | Journal, crash tooling | Journal, coredumps | Journal, configurable retention | `/var/log` is volatile. A live health result and a prior boot verdict can differ. | Critical | **Native** — bounded redacted persistent journal and crash metadata. **Architecture** — authenticated export that survives a dead shell. |
| Accounts, lock and secrets | Users, lock, Keychain | Accounts, Hello, Credential Manager | Login, keyring, lock | Login, keyring, lock | PAM, add a locker and keyring | Managed kiosk identity. HIVE profile selection alone cannot protect an unattended vault or an admin session. | Critical | **Architecture** — separate creator, service and recovery identities with PAM, unlock policy and keyring. |
| Project confidentiality and restore | FileVault, Time Machine | Device Encryption where eligible, File History | Optional LUKS, backup tools | Optional LUKS, backup tools | Choose LUKS and backups | No proven encrypted state and restore path. Two read-only slots share 2 GiB of writable state. Slot fallback preserves shared data, including corrupt data or an incompatible database migration. | Critical | **Architecture** — encrypted media and state, separately escrowed recovery keys, versioned offline copies, restore to a clean target. |
| Installer and everyday updates | Software Update | Windows Update | APT, App Center | DNF, GNOME Software | pacman, rolling updates | Immutable roots, empty APT sources and masked refresh timers. No demonstrated signed creator-app promotion or user-facing recovery flow. | Workflow Friction | **Native + Flatpak/container** — reviewed A/B image releases and independent pinned app/runtime updates with rollback. |
| Wired and Wi-Fi access | Network settings | Network settings | NetworkManager | NetworkManager | Configure NetworkManager or networkd plus Wi-Fi | Proof has no NIC. NetworkManager disabled. The Realtek 8125 and MediaTek 7961 IDs matched `r8169` and `mt7921e`. All three Realtek and four Wi-Fi firmware names checked were missing. | Critical | **Native** — include verified firmware, Ethernet, Wi-Fi secrets, DHCP, DNS, time sync and reconnect. **Architecture** — activate only on a separate policy-controlled network plane. |
| VPN, SSH, firewall and remote support | Sharing, firewall, VPN client | Firewall, VPN client, OpenSSH option | SSH, UFW, VPN plugins | SSH, firewalld, VPN plugins | nftables and chosen services | Zero TCP listeners at boot, including loopback. No tested Tailscale or SSH entrance. HIVE runs in a private network namespace. | Critical | **Architecture** — host management outside HIVE. Tailnet access rules, host firewall and application authentication. Preserve the offline profile. |
| Desktop, multitasking, file picker | Finder, Dock, Spaces | Explorer, Start, Snap | GNOME, Files | GNOME, Files | Choose compositor and file manager | Sway runs the WebKit kiosk. No general launch menu, file manager, full desktop session or tested portal flow for external applications. | Critical | **Architecture** — separate supported creator login/session with a file portal and supervised app processes outside the kiosk. |
| Legacy GUI and display capture | Native frameworks | Win32, DXGI capture | Wayland, XWayland, version-dependent Xorg | Wayland, XWayland | Optional Xorg or XWayland | XWayland installed but disabled. No Xorg binary. GTK received 58/58 characters. First picture failed even with a 45 s delay. Reopening the test app restored both colors. X11 did not initialize. This Sway can exit on `nvidia-drm`. See 2B. | Critical | **Architecture** — retain isolated HIVE Wayland. Supply XWayland or a supported Xorg creator session, user D-Bus, PipeWire and portal backend separately. |
| RTX 5070 Ti, compute and video | Metal and VideoToolbox | NVIDIA driver, CUDA, NVENC | NVIDIA driver packages | Extra NVIDIA packaging | nvidia-open and matching userspace | PCI ID matched `nouveau` only. No NVIDIA modules, CUDA, NVENC or NVDEC libraries. No GPU presented in the lab. No working 5070 Ti stack demonstrated on the guest. | Critical | **Native** — match the open kernel modules, firmware and NVIDIA libraries to each bootable kernel. Verify CUDA, EGL/Vulkan, NVDEC and NVENC on hardware. |
| Multicam, USB capture and virtual webcam | AVFoundation, camera extensions | Media Foundation, virtual camera drivers | UVC, V4L2, loopback add-on | UVC, V4L2, loopback add-on | UVC, V4L2, loopback add-on | UVC and USB sound modules present. No camera nodes, `v4l2loopback` or V4L2 test CLI. Four Windows video paths including two Brio units. No simultaneous device, reconnect or virtual receiver test. | Critical | **Native + Flatpak/container** — expose selected devices in the creator session, sign loopback for both slots and prove OBS plus a receiving client. |
| Microphone, desktop audio and monitoring | Core Audio, Audio MIDI Setup | WASAPI, app mixer | PipeWire, session mixer | PipeWire, session mixer | Install PipeWire and policy | FFmpeg recorded distinct channels through the Pulse-compatible monitor of a virtual sink. No physical audio sources or observed portal process. Stopping the session stopped PipeWire and WirePlumber. | Critical | **Architecture** — creator-owned user audio services, saved device mapping, wired monitor and distinct 48 kHz mic/program tracks. |
| H.264, HEVC, AAC and edit intermediates | AVFoundation, HEVC on supported devices | H.264/AAC, HEVC extension or OEM | Codec options, FFmpeg | Restricted base, extra codecs | Choose FFmpeg and plugins | Guest x264, x265, AAC, PCM and DNxHR passed. Three NVENC paths failed. The default MOV conversion broke the 10-bit 4:2:2 AVC test. Resolve has separate support rules. | Critical | **Native + Flatpak/container** — version and verify an independent FFmpeg build, use the PCM and DNxHR paths below and keep masters external. |
| Project storage, scratch and removable disks | APFS, exFAT, Disk Utility | NTFS, exFAT, Disk Management | Files, UDisks, filesystem tools | Files, UDisks, filesystem tools | Assemble mount and filesystem tools | Only 1,926 MiB free on writable state. Kernel exFAT and NTFS3 modules present. No tested external-disk workflow. The kiosk limits selections to 8 MiB total and results to 32 MiB. Only 9 of 28 pairs of short clips fit. | Critical | **Architecture** — dedicated media, scratch and backup volumes above slot updates, controlled import by reference, quota and free-space checks. |
| Creator isolation and version control | Separate users, app versions | Standalone installers and profiles | Native, Flatpak, containers | Native, Flatpak, containers | Versioned packages, Flatpak | Hosted tests remove device, display, home and network access. They cannot run a full production OBS or Resolve session. | Critical | **Architecture** — keep production on a separate known-good boot or host. Flatpak can isolate dependencies after the display, audio, network and GPU boundaries are solved. |
| Failing kiosk, STOP and accessibility of recovery | Force Quit, relaunch, recovery | Task Manager, recovery | TTY, relaunch | TTY, relaunch | Session-dependent | Both modes passed typing and STOP. The new draft was closed at the first check after both STOP signals. Two viewer tests hid the request, but Show guest can restore stale pixels. The prior revision displayed selected text 11.4 s after the host command. Both shortcuts depend on Sway and working input. | Critical | **Native + Architecture** — supervise the kiosk independently, clear and disable stale drafts on STOP, test input and window readiness and provide management independent of the compositor. |
| Browser, sign-in, vault and review | Safari, local folders | Edge, local folders | Firefox, local folders | Firefox, local folders | Add browser and file manager | WebKit kiosk renders the room. General OAuth, file associations, vault plugins, clipboard and local-folder review have no equivalent verified route. | Workflow Friction | **Flatpak/container** — on the creator session start with a browser and a disposable Obsidian vault, narrow folder grants, no default plugins. |
| Containers, developer tools and local inference | Virtualized Linux engines | WSL2 or VM | Docker or Podman | Podman or Docker | Chosen engine | Podman service/socket masked. Offline jobs deliberately lack host IPC, GPU devices and networking. No approved persistent Docker, Postiz or model-service runtime on the proof. | Workflow Friction | **Architecture + container** — isolate a pinned compute host, data volumes and APIs. Give the kiosk narrow task interfaces and no engine socket. |
| Bluetooth, headset, sleep and reconnect | System controls | System controls | GNOME controls | GNOME controls | BlueZ, power tools | Bluetooth disabled. `btusb` and `btmtk` present, both checked MT7961 Bluetooth firmware names missing. Sleep, wake, headset routing and capture-device replug lack hardware evidence. | Workflow Friction | **Native** — include needed firmware and BlueZ in the creator profile. Test wake with displays, networking and a saved audio graph. |
| Multiple monitors, HiDPI and color | Displays, ColorSync | Display settings, HDR and ICC | Compositor and color tools | Compositor and color tools | Depends on compositor | A virtual Pixman output cannot validate calibrated monitoring, HDR metadata, mixed DPI, refresh or HDMI reconnect. | Workflow Friction | **Native** — test DRM/KMS, two monitors, ICC and SDR reference output first. Require a separate HDR validation before mastering. |
| Printing, scan and network shares | AirPrint, SMB | Print stack, SMB | CUPS, Files, SMB | CUPS, Files, SMB | Add CUPS and SMB tools | CUPS and Avahi masked. No normal SMB/NAS browse, scan, save or reconnect path demonstrated. | Workflow Friction | **Native** — opt-in restricted print and SMB access on the creator side, tested credentials and offline spool. |
| Accessibility and languages | VoiceOver, dictation, IMEs | Narrator, voice access, IMEs | Orca, IBus | Orca, IBus | Install accessibility tools | Windows synthetic speech misselected 48 IDs with ordinary numbers. All were held. Three-digit speech matched all 620 targets or expected refusals there. Screen-reader navigation, IME composition, multiple layouts and a keyboard-only rescue flow remain unproven. | Workflow Friction | **Native** — AT-SPI, screen reader, layout/IME configuration and focus/STOP tests with real input. |
| Consumer extras | AirDrop, Handoff | Nearby sharing, Phone Link | Optional integration | Optional integration | Optional integration | No validated cross-device handoff for this profile. | Low Priority | **Flatpak/container** — defer until authenticated sharing and recovery work. |

**Evidence for the comparison.** See the [Mac guide](https://support.apple.com/guide/mac-help/welcome/mac), [FileVault](https://support.apple.com/guide/mac-help/protect-data-on-your-mac-with-filevault-mh11785/mac), [Time Machine](https://support.apple.com/en-us/104984) and [Apple HEVC support](https://support.apple.com/en-us/116944). Microsoft documents [WinRE](https://support.microsoft.com/en-us/windows/experience/backup-recovery/windows-recovery-environment), [device encryption eligibility](https://support.microsoft.com/en-us/windows/security/encryption/device-encryption-in-windows), [media extensions](https://support.microsoft.com/en-us/windows/apps/windowsmediaplayer/codecs-faq) and [camera permissions](https://support.microsoft.com/en-us/windows/privacy/windows-camera-microphone-and-privacy).

Linux baselines come from [Ubuntu installation options](https://ubuntu.com/tutorials/install-ubuntu-desktop), [Ubuntu security features](https://documentation.ubuntu.com/security/security-features/), [Fedora Workstation](https://fedoraproject.org/workstation/), [Fedora FFmpeg](https://packages.fedoraproject.org/pkgs/ffmpeg/ffmpeg-free/), [Fedora OpenH264](https://fedoraproject.org/wiki/OpenH264), [Arch base](https://archlinux.org/packages/core/any/base/) with [PAM via util-linux](https://archlinux.org/packages/core/x86_64/util-linux/) and its [GNOME](https://archlinux.org/packages/extra/x86_64/gnome-shell/), [NetworkManager](https://archlinux.org/packages/extra/x86_64/networkmanager/) and [NVIDIA](https://archlinux.org/packages/extra/x86_64/nvidia-open/) packages.

**Local implementation.** The [builder](../../os-image/debian13_desktop/guest/builder.sh) establishes the package and service policy. The [Sway service](../../os-image/debian13_desktop/rootfs_overlay/etc/systemd/system/hexgenie-sway.service) and [session configuration](../../os-image/debian13_desktop/rootfs_overlay/etc/hexgenie/sway/config) control the display, shortcuts and audio. Check the [boot health logic](../../os-image/debian13_desktop/rootfs_overlay/usr/libexec/hexgenie/healthcheck.py), [hosted app launcher](../../os-image/debian13_desktop/rootfs_overlay/usr/libexec/hexgenie/host-launch.py) and [file handling](../../os-image/debian13_desktop/rootfs_overlay/usr/libexec/hexgenie/kiosk_files.py) before treating a catalog entry as an installed application.

## 2. Software verification checklist

**Status applies to the requested end-to-end workflow.** *Verified working* requires a completed and checked run in the named environment. *Needs workaround* means a useful path ran, with an explicit gap or dependency remaining. *Blocked* means the required workflow could not run on the target and has no tested equivalent here. The rightmost column is independent evidence. A registry entry or an executable name alone earns no runtime credit.

| Tool | Status | Exact target and session finding | What actually ran elsewhere |
|---|---|---|---|
| T3 Code | **Needs workaround** | Keep it outside the guest tree, update unit and display session. Headless HTTP/CLI needs neither Wayland nor X11. The controller can read saved proof evidence. A live authenticated peer-to-guest path is missing. | 0.1.16. Fresh Linux profile on Ubuntu 24.04.5 WSL2, no display, loopback-only server, add project, list threads, stop, restart and re-open. Windows T3 also answered locally. |
| Tailscale | **Needs workaround** | Guest has no mesh client, no production network and no SSH service. Headless. Needs TUN, identity state, a service manager, routing, DNS and access policy on the management host. | Windows 1.104.6 online. Two Pixel checks reached T3 over the tailnet. See [connection evidence](#reach-t3-without-the-hive-desktop). |
| Obsidian | **Blocked** | No general creator session or supported vault mount. Electron can use Wayland or X11. Filesystem permissions and plugin behavior need separate checks. | On Windows, the Start shortcut and URI point to the same 1.13.4 executable under Documents. The uninstall icon points at a missing Desktop file. Use Start, verify offline availability and back up the vault separately. No personal vault or sync state opened. |
| OBS Studio | **Needs workaround** | Use independent Windows OBS for now. Linux screen capture needs PipeWire plus a portal on Wayland or XSHM on X11. Missing live multicam, virtual output, audio monitoring and actual stream proof. | 32.2.2 Windows engine, two generated sources, swapped layout, H.264 NVENC, two independently decoded AAC tracks. Frame pacing varied. Windows 32- and 64-bit virtual camera filters registered. |
| DaVinci Resolve Studio | **Blocked** | No installed Studio application, activation, CUDA runtime or supported desktop. Prefer a separate qualified Linux workstation or the existing Windows editor once rehearsed. | Windows Resolve 21.0.4.5, its CUDA runtime DLL and two support libraries found. Edition/license, import, GPU timeline, render, restart and project restore untested. FFmpeg conversions passed independently. |
| Docker Engine | **Blocked** | No local Docker daemon. Podman CLI presence gives no Compose or NVIDIA runtime guarantee. Headless. | Windows CLI 29.8.2 and Desktop 4.95.0 installed. The Compose executable returned 5.6.0. [Both standard local pipe checks](D:/outputs/hx-parity-20261227/windows-docker.json) reported a missing endpoint. I left the daemon and production services alone. |
| FFmpeg | **Verified working** for the guest CPU fallback. **Needs workaround** for 10-bit AVC remux and frame-exact cuts on the Debian test file. **Blocked** for guest NVENC. | Debian 7.1.5 edited and decoded test files during a service outage. A 10-bit AVC/MOV remux needed explicit flags. NVENC was advertised but H.264, HEVC and AV1 all failed to start. No display needed for these file operations. | Windows FFmpeg 9.0 passed CPU, three NVENC codecs, CUDA decode, PCM and DNxHR conversions. Four-input CPU rehearsal passed on Windows and the Debian WSL bench after changing the cut. |
| Blender | **Needs workaround** | Use the separate GPU desktop. Linux foreground supports both display systems with matching build and drivers. Background rendering needs no compositor. | Windows 4.5.10 LTS passed GPU-only factory scene renders using CUDA and OptiX. GUI stability and long renders untested. |
| Unity | **Blocked** | Editor absent. Use Ubuntu GNOME and qualified NVIDIA userspace. Separate licensing, Hub, Vulkan, SDK and project checks remain. | I verified editor executables and assemblies for 6000.6.8f1 and 2022.3.62f3 on Windows. No build or license action. |
| Ollama | **Blocked** | Absent on guest. Local daemon needs its own compute boundary, persistent storage and a suitable driver. No GUI required. | Windows CLI 0.40.21. No model swap or inference request. |
| LM Studio | **Blocked** | No guest app, CPU-runtime check or accelerator allocation. AppImage GUI needs a desktop. Test Electron Wayland and X11 separately. The daemon can be headless. | 0.4.26+4 installed on Windows. One model listed as loaded at inventory. No inference or settings change. |
| faster-whisper | **Blocked** | No approved guest runtime/model pair. Headless. The built-in speech recognizer is a different engine. | Windows Python 3.11 passed 24 audio decode and feature checks. The direct path took the first track. CTranslate2 4.8.1 reported one CUDA device and FP16. No transcript, model or latency proof. |
| Postiz | **Blocked** | Host it elsewhere. It requires persistent networked services. Browser client uses the desktop’s normal display session. | Existing production deployment deliberately excluded. No posting, OAuth, worker execution or access to its private distribution. |
| Kdenlive | **Blocked** | Prospective Qt/MLT fallback for a real creator desktop. Test native Wayland and XCB. FFmpeg supplies the tested lightweight path. | No Kdenlive project round trip observed. |

**Jump to the commands.** [Staging prerequisites](#staging-prerequisites-and-installation) · [T3 and Tailscale](#a-management-host--t3-code-and-tailscale) · [NVIDIA, sessions and audio](#b-gpu-displays-pipewire-and-creator-packages) · [Obsidian, Kdenlive and OBS](#c-flatpak-desktop-checks) · [FFmpeg and Resolve](#d-ffmpeg-and-davinci-resolve-studio) · [Blender and Unity](#e-blender-and-unity) · [Docker and Postiz](#f-docker-gpu-containers-and-postiz) · [Ollama, LM Studio and faster-whisper](#g-ollama-lm-studio-and-faster-whisper)

### What the measurements establish

- **Installed inventory.** The reference BIOS guest on its read-only root reported Debian kernel `6.12.121+deb13-amd64`, 770 configured packages, Sway 1.10.1-2, XWayland 24.1.6, PipeWire 1.4.2, WirePlumber 0.5.8, RAUC 1.13 and systemd 257.13. Of the requested tools, only FFmpeg and FFprobe were available in the inspected guest paths. The system Flatpak list and `/opt` were empty. Distro packaging, application discovery and runtime eligibility are separate questions. The [reference inventory](D:/outputs/hx-parity-20261227/guest-trial.jsonl) and [corrective run](D:/outputs/hx-parity-20261227/corrected-trial.jsonl) agreed across all eight inventory groups, excluding timing. [Independent comparison](D:/outputs/hx-parity-20261227/corrected-comparison.json). On the input revision I [repeated all eight groups](D:/outputs/hx-parity-20261227/input-comparison.json), including 56 command lookups and 70 package names. Only free space on the read-only root changed, from 3,762 to 3,761 MiB. Writable state still had 1,926 MiB free. The [recovery revision](D:/outputs/hx-parity-20261227/refresh-comparison.json) matched all eight reference groups, including 56 command lookups and 70 package checks. Its only difference from the input revision was 1 MiB more free on the root volume. Writable state stayed at 1,926 MiB free.
- **A listener can invalidate a future boot.** On the test copy, the installed health checker counted zero TCP listeners, one with a temporary loopback listener, then zero again after close. Its zero-listener rule therefore conflicts with a normal T3 or SSH process listening in the main network namespace at health-check time. Starting a listener late is unreliable and would defeat the design. Keep the controller outside that boundary. The image has a TUN module but no enrolled mesh service. Both HIVE services use private networking. No additional NIC, route, inbound connection or host port forwarding was added.
- **The active desktop differs from its package list.** XWayland, the Pulse-compatible bridge, the portal and the wlroots backend were installed. I saw no processes with those service names at the first sample. Two processes were called `pipewire`. A [repeated client test](D:/outputs/hx-parity-20261227/input-focus.json) proved stereo through the Pulse socket on the virtual sink. The service name alone had been misleading. I observed no X11 socket, session bus variable or bus socket at either expected location. A separate Wayland GTK field received all 58 characters. The first app window accepted input while the frame counter stayed at 2 and the expected colors were absent. [Reopening](D:/outputs/hx-parity-20261227/input-immediate.json) produced the correct pictures before STOP. Sway reported a visible window in both cases. No portal-mediated frames, real audio source or physical monitor were demonstrated. A process sample cannot determine whether a service might be activated later. [Detailed session results](#independent-failure-exercise)

- **T3 reopened a saved project with no display.** The Linux exercise used the installed and hash-checked `t3-0.1.16-linux-x64` archive in a private temporary home, with no personal project or model provider. A fresh process reopened the temporary project after shutdown. A [separate service drill](D:/outputs/hx-parity-20261227/managed-t3.json) used a temporary systemd user unit with `Restart=on-abort` and a two-second restart delay. A project lookup failed before registration and succeeded after it. After a forced process exit, a new PID answered over loopback within 14.599 s of the signal. The CLI then listed the saved project’s threads without re-registering it. Cleanup confirmed the unit unloaded and the listener stopped. These tests cover a running WSL instance. They leave cold boot, logout and remote authentication open. [Foreground restart records](D:/outputs/hx-parity-20261227/linux-t3.json)
- **The Windows desktop served T3 directly.** The running desktop owned TCP 3773 on all IPv4 interfaces. Loopback and the host’s own Tailscale address returned the T3 page with HTTP 200. The desktop lacked a registered T3 background service at inventory. A wildcard binding warrants firewall review. It does not establish Internet exposure or authenticated remote control. [Sanitized host sample](D:/outputs/hx-parity-20261227/host-start.json)
- **The installed guest passed its CPU contingency tests.** I exercised `/usr/bin/ffmpeg` as an unprivileged user on the booted image while Sway and the coordinator were stopped. At 720p30, x264 and x265 each returned 60 decodable frames with two separate AAC tracks. The video-copy/PCM MOV, 10-bit 4:2:2 DNxHR HQX and H.264/AAC outputs also decoded with both tracks. In a separate 10-bit AVC remux, default `ai13` failed to decode despite a successful command and 60 reported frames. Explicit `-tag:v avc1 -f_strict unofficial` preserved the packet hash, decoded pictures and both 48 kHz PCM tracks. **Always decode the output.** All three advertised NVENC encoders failed to open on this GPU-less image. No physical NVIDIA result can be inferred from those errors.
- **The Windows GPU passed all seven encode profiles.** The RTX 5070 Ti reported 16,303 MiB through `nvidia-smi` on driver 610.88. The three-second 720p30 test checked 90 decoded frames and two distinct audio tracks for x264, x265, NVENC H.264, HEVC and AV1. Hardware runs forced CUDA download. H.264 and HEVC also survived a video-copy/PCM conversion, DNxHR HQX and H.264/AAC delivery. The two-second 1080p30 test added 10-bit 4:2:0 and 4:2:2 for both codecs. All four bitstreams preserved their video hashes through PCM remux. These generated patterns test the format, with no claim about real camera color or Resolve import. GPU-only Blender renders wrote separate checked PNGs in 8.391 s and 20.078 s including setup, respectively. [Media measurements](D:/outputs/hx-parity-20261227/windows-media.json) · [10-bit profiles](D:/outputs/hx-parity-20261227/windows-10bit.json)
- **The Debian binary reached the Windows GPU.** [Linux binary test](D:/outputs/hx-parity-20261227/debian-wsl-gpu.json) used the same `ffmpeg` package hash as the proof, `7:7.1.5-0+deb13u1`, 204 verified Debian dependency archives, the pinned base and a private loader. The Windows driver reached the Linux process through WSL `/dev/dxg`. The test unpacked temporary libraries and ran no installer. Early setup hit a WSL timeout and a missing PulseAudio subdirectory in my extraction, both resolved before this run.
- **Three requested 10-bit configurations failed on Debian.** All five 720p30 paths decoded all 60 expected frames and separate audio. H.264, HEVC and AV1 NVENC each passed forced CUDA decode. At 1080p30, HEVC Main 10 passed as 10-bit 4:2:0. HEVC Rext accepted the request but produced `yuv444p10le` instead of `yuv422p10le`. Both H.264 profiles `high10` and `high422` were rejected. Neither encoder advertised `p210le`. The profile run therefore returned failure. On this test set the same GPU passed all four configurations with Windows FFmpeg 9.0. Treat this as a software-stack compatibility difference. Never assume 4:2:2 solely from encoder success. [FFmpeg pixel-format behavior](https://ffmpeg.org/ffmpeg.html#Advanced-Video-options) explains the substitution. In a controlled pipeline use a compatible input layout and a strict option such as `-pix_fmt +p210le`, then check the encoded file with `ffprobe`.
- **All four camera patterns survived editing on Windows.** [Windows 9.0](D:/outputs/hx-parity-20261227/windows-ingest.json) completed every 60-frame CPU conversion and forced CUDA download for the four 10-bit fixtures. Downloads used `p010le` for 4:2:0 and `p210le` for 4:2:2. Each PCM remux preserved the video packet hash, each HQX master had 10-bit 4:2:2 video, and each H.264 delivery kept both test tracks.
- **Debian software decoding handled more profiles than the tested CUDA path.** [First Debian import](D:/outputs/hx-parity-20261227/debian-ingest.json) and [instrumented repeat](D:/outputs/hx-parity-20261227/debian-ingest-retest.json) used the very same source files. CPU decode succeeded for all four originals. Direct CPU conversion to 10-bit 4:2:2 DNxHR HQX with both PCM tracks and a new H.264/AAC review file succeeded in all four cases. Only HEVC 4:2:0 Main 10 passed the forced CUDA frame-download test, with 60 frames in `p010le`. Both H.264 variants and HEVC 4:2:2 failed the specified hardware-frame transfer. That result is specific to this Linux FFmpeg build and WSL device path. It does not establish a hardware decoder limitation.
- **A MOV with a reported frame count failed to decode.** Three default MOV remuxes worked. For H.264 High 4:2:2 at 1080p30 the Debian tool wrote a MOV tagged `ai13`, listed 60 frames, then failed readback with missing NAL start codes. This reproduced on two runs. A nominal container count and a zero mux exit did not prove decodability. The [tested format override](#d-ffmpeg-and-davinci-resolve-studio) preserved both video hashes and both PCM tracks.
- **OBS recorded two synthetic inputs, with uneven timing.** A private libobs process used the installed, hash-matched D3D11 engine, NVENC plugin and helpers. A 32-second run decoded 961 frames, but the engine logged 26/980 rendering stalls and 290/978 encoding skips. A subsequent 65-second run decoded 1,950 frames. Both tracks contained their own test tone before and after the layout swap. The running counters showed zero lag, yet embedded frame IDs revealed two repeated frames on the left. Stop request to probe result was about 39 seconds in that run. This includes file finalization and scanning. The first two development runs had helper resolution and test readback issues and are excluded. The separate portable OBS process reported only an empty stats scene, with zero output frames. Its idle FPS cannot establish stream stability. [OBS measurements](D:/outputs/hx-parity-20261227/windows-obs.json)
- **Recording continued after receiver loss.** A [local transport test](D:/outputs/hx-parity-20261227/windows-receiver.json) encoded synthetic 720p30 H.264/AAC once, saved MKV and sent MPEG-TS through a local pipe. Recorder and receiver agreed on 259 frames. When the receiver was stopped after reporting 120 frames, recording still completed at 259 decodable frames. After adding a bitrate cap and increasing the safety timeout, the [repeat](D:/outputs/hx-parity-20261227/windows-receiver-retest.json) produced 260 matching frames. Stopping the receiver at 120 still left 261 decoded recording frames. This exercises output separation within a process. It does not test RTMP, a network or a streaming platform. An early harness used separately paced audio and video with mismatched durations. The retained test uses a shared lavfi timebase.
- **The fallback cut survived a missing editor dependency.** I rendered a two-source edit with HIVE’s [F15 adapter](../../scaffold/adapters_factory/f15_video_nle.py) on Windows. I then made the external binaries unavailable to that test process. The same request raised `FileNotFoundError` and left no partial file. A separately resolved FFmpeg executable cut the unchanged originals. Both good outputs decoded to 24 red frames followed by 24 blue frames, with the expected 440 Hz and 880 Hz audio cues. This tests a lookup failure. Loss of the shared physical binary, driver or filesystem would need an independent copy. [Two-cut evidence](D:/outputs/hx-parity-20261227/windows-edit-fallback.json)
- **Two-second clips can exceed the native file limit.** I ran the [native picker test](./picker_probe.py) on the same eight generated two-second MP4 and MOV files used for the codec checks. The [Windows path](D:/outputs/hx-parity-20261227/refresh-picker-win.json) and [Linux descriptor path](D:/outputs/hx-parity-20261227/refresh-picker-linux.json) agreed on `736929ee22`. Both refused the older intent-client pin. The selection results were identical on the [prior Windows](D:/outputs/hx-parity-20261227/input-picker-win.json) and [prior Linux](D:/outputs/hx-parity-20261227/input-picker-linux.json) tests. All eight individual files survived byte comparison. The 8 MiB selection limit admitted **9 of 28 pairs**. Four of six MP4 pairs, five of 16 mixed pairs and none of the six MOV pairs fit. A file of exactly 8 MiB worked. A file one byte larger was hidden. Changing the simulated STOP generation invalidated an existing selection. The output metadata validator accepted a 32 MiB MP4 descriptor and refused one more byte, a small MOV and a small MKV. This checks the [profile picker and result contract](../../os-image/debian13_desktop/rootfs_overlay/usr/libexec/hexgenie/kiosk_files.py), with a simulated identity and generation. It does not prove upload, decoding, playback, service acceptance or disk export. These limits apply only to this route.
- **Four distinct USB video inputs.** The [first device list](D:/outputs/hx-parity-20261227/physical-id-inventory.json) gave product IDs. Two Brio 100 entries (`046d:094c`) appeared under different names. The earlier checklist counted that product only once. In [two follow-up inventories](D:/outputs/hx-parity-20261227/capture-layout.json) at 13:26 and 13:27 UTC, I matched separate USB parents, [device containers](https://learn.microsoft.com/en-us/windows-hardware/drivers/install/devpkey-device-containerid) and [location paths](https://learn.microsoft.com/en-us/windows-hardware/drivers/install/devpkey-device-locationpaths). Both Brio units had a video and an audio function. The C922 (`046d:085c`) and Elgato 4K S (`0fd9:00af`) had one of each too. Wireless ME RX (`19f7:0046`) had one audio function. Five physical devices, four video functions and five audio functions agreed across both samples. I collected no frames, audio, serial numbers or device instance IDs in the saved results.
- **I checked the fallback installation twice.** The [first](D:/outputs/hx-parity-20261227/fallback-files-a.json) and [second](D:/outputs/hx-parity-20261227/fallback-files-b.json) local reads had [32 matching program hashes](D:/outputs/hx-parity-20261227/fallback-files.json), including the out-of-tree T3 server and the OBS and FFmpeg components used here. The [read-only check](./verify_installs.ps1) covers known application paths on this computer. Hashes establish which files I found. Vendor authenticity, licensing, cloud file availability and runtime recovery need separate checks.
- **Current port map.** Windows showed the two Brio units on ports 8 and 12 of the path ending `PCI(0102)#PCI(0000)#USBROOT(0)`. Wireless ME was on port 5 of that path. The C922 and 4K S were on ports 4 and 5 of `PCI(0801)#PCI(0003)#USBROOT(0)`. Those are Windows device-tree paths. Trace the cables before labeling physical sockets or assigning Linux names. Controller sharing alone cannot quantify throughput, link speed or simultaneous delivery. Other observed IDs include Realtek Ethernet `10ec:8125`, MediaTek Wi-Fi `14c3:7961` and Bluetooth `0489:e0c8`. [Installed software](D:/outputs/hx-parity-20261227/windows-inventory.json)
- **Windows OBS virtual camera installed.** The [read-only checker](./capture_inventory.ps1) found one OBS capture filter in each [DirectShow registry view](https://learn.microsoft.com/en-us/windows/win32/directshow/layout-of-the-registry-keys), with each registered path pointing to the corresponding 32- or 64-bit module at version 32.2.2. It did not start either module or a receiving app. Five simulated conflicts were refused, including an orphaned interface and ambiguous device groups. Empty input and two identical products on separate ports gave the expected zero and two results.

### Reproduce the independent checks

Run from a new empty working directory with adequate local free space. These are the existing Windows and dedicated WSL test paths. The media probes use generated patterns. Leave `--nvenc` off when testing the CPU fallback and omit the GPU jobs if production owns the device. The OBS test is tied to the installed Windows 32.2.2 binaries. A changed digest calls for fresh review. Never run the failure probes on the production desktop or a live broadcast.

```powershell
$Audit = 'D:/hive-work/hx-parity-1227/docs/creator-audit'
$Py = 'D:/Plans/hexGenieOS/runtime/python-no-build-s0-02-fix/Scripts/python.exe'
& $Py -IB "$Audit/host_probe.py"
# Read-only. Check installed OBS filters and the five specific USB devices without activating them.
& "$Audit/capture_inventory.ps1"
& "$Audit/verify_installs.ps1"
# Both are read-only local endpoints. Missing pipes mean there is no usable server on that endpoint.
docker --host npipe:////./pipe/docker_engine version
docker --host npipe:////./pipe/dockerDesktopLinuxEngine version
wsl.exe -d hexgenie --user hexgenie --exec /usr/bin/python3 -IB /mnt/d/hive-work/hx-parity-1227/docs/creator-audit/t3_trial.py
wsl.exe -d hexgenie --user hexgenie --exec /usr/bin/python3 -IB /mnt/d/hive-work/hx-parity-1227/docs/creator-audit/managed_t3.py --temporary-service-test
nvidia-smi --query-gpu=name,driver_version,memory.free,utilization.gpu,utilization.encoder,temperature.gpu --format=csv
& $Py -IB "$Audit/media_probe.py" --seconds 2
& $Py -IB "$Audit/media_probe.py" --seconds 3 --nvenc
& $Py -IB "$Audit/profile_probe.py"
& $Py -IB "$Audit/recovery_probe.py"
& 'D:/Plans/hexGenieOS/runtime/python/Scripts/python.exe' -IB "$Audit/editor_probe.py"
& "$env:LOCALAPPDATA/Programs/Python/Python311/python.exe" -IB -u "$Audit/obs_probe.py" --seconds 65
& 'C:/Program Files/Blender Foundation/Blender 4.5/blender.exe' --background --factory-startup --disable-autoexec -t 2 --python-exit-code 1 --python "$Audit/blender_probe.py"
```

### Staging prerequisites and installation

**Future commands only.** The current read-only HIVE proof has no supported general installer path. None of the commands that provision software, devices, credentials or networks below were run against it or against the production workstation. Use fresh, approved lab hosts and a distinct non-root account per role. The controller remains on a different machine if the whole production OS can fail. For a Debian test workstation, use a mutable Debian 13 amd64 installation with a working systemd login. Use the vendor reference systems for Resolve and Unity. Run each section on its named machine.

**Prepare the installation files first.** `KIT` denotes an operator-supplied, read-only offline directory. This audit does not distribute installers, model weights, license keys or signing material. File and directory names below are a staging convention. The current [workspace pin file](../../pins.yaml) does not provide a complete Linux creator kit. The image’s [Debian lock](../../os-image/debian13_desktop/trixie-desktop.lock.json) covers its own package set. Those controls are distinct. First pin every additional payload, dependency, runtime and container digest through S0-02. Match the manifest to a separately trusted digest. Keep only the approved files in each directory, and include their complete dependency closure. Stop on a missing artifact, signature failure or unlisted file. Never relax the kiosk sandbox or use a floating download to make a test pass.

```bash
set -euo pipefail
umask 077
export KIT=/mnt/approved/hx-audit
export AUDIT="$HOME/hx-audit/docs/creator-audit"  # reviewed copy of this directory
export TESTDIR="$(mktemp -d "$HOME/hx-test.XXXXXXXX")"
: "${MANIFEST_SHA256:?Set the independently approved KIT manifest digest}"
(cd "$KIT" && printf '%s  SHA256SUMS\n' "$MANIFEST_SHA256" | sha256sum -c - && sha256sum --strict -c SHA256SUMS)
# Each group is a complete offline set for that machine, including its own dependencies.
install_set() {
    local group=$1
    local -a debs=("$KIT/debs/$group/"*.deb)
    test -f "${debs[0]}" || return 1
    for f in "${debs[@]}"; do
        test ! -L "$f" && grep -Fqx "$(sha256sum "$f" | cut -d' ' -f1)  ${f#"$KIT/"}" "$KIT/SHA256SUMS" || return 1
    done
    sudo apt-get --no-download --no-install-recommends --no-remove install "${debs[@]}"
}
```

The command groups below specify required inputs. Check the pin set before staging them. On persistent lab machines put test files on a disposable media volume with room for the codec intermediates. Use a new terminal with the same environment for individual long-running GUI and daemon commands.

#### A. Management host — T3 Code and Tailscale

- [ ] Use an independent Linux machine with Git, OpenSSH, ca-certificates, curl, a TUN device, active systemd user manager and a normal account with a separate home. The `control` package set includes `tailscale`, `tailscale-archive-keyring` if using the Debian repository, `openssh-server`, `openssh-client`, `git` and `curl`. Before enabling SSH require a verified administrator public key, host-key verification, a restrictive host firewall and tailnet grants limited to the designated controller. Do not enable password or root login.
- [ ] The Linux tarball below uses the same directory structure as the runtime tested here. Stage the complete reviewed bundle, including its supporting files. Use a dedicated checkout for OS source and a separate encrypted location for redacted reports. Neither resides under `/var/lib/hexgenie`. A clean controller account must have no incumbent T3 configuration or listener on port 3773. [T3 installation](https://github.com/pingdotgg/t3code/blob/v0.1.16/docs/user/install.md) · [Service and lingering](https://github.com/pingdotgg/t3code/blob/v0.1.16/docs/user/background-service.md) · [Tailscale Debian packages](https://pkgs.tailscale.com/stable/#debian-trixie)

```bash
# Keep the bench isolated while packages install. Some packages start their services automatically.
install_set control
sudo /usr/sbin/sshd -t
sudo /usr/sbin/sshd -T | grep -E '^(permitrootlogin|pubkeyauthentication|passwordauthentication|kbdinteractiveauthentication|allowtcpforwarding) '
# Confirm a working key, restrictive access policy and forwarding to the T3 loopback port before networking.
test -c /dev/net/tun
sudo systemctl enable --now tailscaled
sudo tailscale up                       # interactive enrollment on the new node only
tailscale status
tailscale ip -4
sudo /usr/sbin/sshd -t
sudo systemctl enable --now ssh
test "$(id -u)" -ne 0
test -z "$(ss -ltnH 'sport = :3773')"
test ! -e "$HOME/.t3"
mkdir -p "$HOME/.local/opt" "$HOME/.local/bin"
test ! -e "$HOME/.local/opt/t3-0.1.16-linux-x64"
tar -xzf "$KIT/t3-0.1.16-linux-x64.tar.gz" --no-same-owner -C "$HOME/.local/opt"
ln -s "$HOME/.local/opt/t3-0.1.16-linux-x64/t3" "$HOME/.local/bin/t3"
export PATH="$HOME/.local/bin:$PATH"
mkdir -m 700 "$HOME/.t3"
printf 'T3CODE_HOST=127.0.0.1\nT3CODE_PORT=3773\n' > "$HOME/.t3/service.env"
t3 --version
sudo loginctl enable-linger "$(id -un)"
t3 service install
t3 service status
systemctl --user is-active t3code.service
loginctl show-user "$(id -un)" -p Linger
ss -ltnp 'sport = :3773'
curl --noproxy '*' -fsS http://127.0.0.1:3773/ | grep -i 'T3 Code' >/dev/null
mkdir "$TESTDIR/control"
t3 project add "$TESTDIR/control" --title 'Recovery rehearsal'
t3 thread list --project "$TESTDIR/control" --json
t3 service restart
t3 service status
t3 thread list --project "$TESTDIR/control" --json
```

Pass when only loopback listens, a new SSH login after graphical logout can query the project, and the second-device test in section 3 succeeds again after a cold boot. Enrolling a node or getting an HTTP page by itself is insufficient. On Windows the [T3 task runs while signed in](https://github.com/pingdotgg/t3code/blob/v0.1.16/docs/user/background-service.md). A dedicated Linux controller avoids that session dependency.

#### B. GPU, displays, PipeWire and creator packages

- [ ] Verify PCI `10de:2c05`. NVIDIA specifies [two ninth-generation encoders](https://www.nvidia.com/en-us/geforce/graphics-cards/50-series/rtx-5070-family/) on the 5070 Ti and [Blackwell codec capabilities](https://docs.nvidia.com/video-technologies/video-codec-sdk/13.1/nvenc-application-note/index.html). The PCI ID appears in [570.124.04](https://download.nvidia.com/XFree86/Linux-x86_64/570.124.04/README/supportedchips.html). Use that list to identify the board. Qualify the actual deployment version separately. The Debian 550 choice in the project notes is unsuitable.
- [ ] On a separate clone, stage matching NVIDIA **open kernel modules**, GSP firmware, proprietary userspace, GLVND, EGL/GBM, Vulkan ICD, NVML, `libcuda.so.1`, `libnvidia-encode.so.1` and `libnvcuvid.so.1`. Include the target kernel headers, DKMS/build tooling or reviewed prebuilt modules, PCI tools, kmod, mokutil, mesa-utils and vulkan-tools. Match the module, firmware and library release. The project’s [620.70.10-1 compiler path](../../os-image/debian13_desktop/GPU-AND-SECURE-BOOT.md) produces unsigned modules outside the guest payload. Plan separate module signing and key enrollment under the physical-machine release process. Test secure boot with both kernels. Keep the existing bootable kernel intact. [NVIDIA Blackwell requirement](https://developer.nvidia.com/blog/nvidia-transitions-fully-towards-open-source-gpu-kernel-modules/) · [GSP version pairing](https://github.com/NVIDIA/open-gpu-kernel-modules)
- [ ] Enable DRM KMS in the **test image** using [NVIDIA’s KMS guidance](https://download.nvidia.com/XFree86/Linux-x86_64/580.126.18/README/kms.html) if absent, using `nvidia_drm.modeset=1` on the boot command line or the distribution’s equivalent. Reboot the clone normally through its reviewed boot entry. Look for `Y` or `1` below and a functional NVIDIA Vulkan device. NVENC and display acceleration are separate tests.

```bash
install_set gpu
# Continue on the clone after the separately approved module signing and reboot.
uname -r
lspci -nnk -d 10de:2c05
mokutil --sb-state
for m in nvidia nvidia_modeset nvidia_drm nvidia_uvm; do
    modinfo -F vermagic "$m"
    modinfo -F signer "$m"
done
cat /sys/module/nvidia_drm/parameters/modeset
nvidia-smi --query-gpu=name,pci.bus_id,driver_version,memory.free --format=csv
ldconfig -p | grep -E 'libcuda\.so\.1|libnvidia-encode\.so\.1|libnvcuvid\.so\.1|libEGL_nvidia'
vulkaninfo --summary
if test -n "${DISPLAY:-}"; then glxinfo -B; fi
```

- [ ] **Test Sway on a real NVIDIA connector.** The [HIVE launcher](../../os-image/debian13_desktop/rootfs_overlay/usr/libexec/hexgenie/sway-launch.sh) selects headless Pixman if it finds no connected DRM output. Otherwise it runs Sway directly. The [system service](../../os-image/debian13_desktop/rootfs_overlay/etc/systemd/system/hexgenie-sway.service) still exports `WLR_RENDERER=pixman` in both cases. A physical connector alone does not select GPU composition. In [Sway 1.10.1](https://github.com/swaywm/sway/blob/1.10.1/sway/server.c#L134-L166), a backend named `nvidia-drm` triggers an exit without `--unsupported-gpu`. [Debian’s patch list](https://sources.debian.org/patches/sway/1.10.1-2/) leaves that check in place. The stock launcher supplies no such option. The check uses the DRM name even with NVIDIA’s open kernel modules. This is a predicted hardware startup failure, pending a real test. On an isolated desktop clone, first verify the driver name, active connector and logs. Use a supported compositor for the production session. To isolate this specific Sway gate, use a spare local VT with no active compositor on that seat, a working recovery console and a reviewed test configuration. The flag opts into an unsupported configuration and cannot qualify it for a show. Check the actual renderer and accelerated clients independently.

```bash
sway --version
for s in /sys/class/drm/card*-*/status; do
    test ! -f "$s" || printf '%s %s\n' "$s" "$(cat "$s")"
done
journalctl -b -u hexgenie-sway.service --no-pager -n 120
# Lab desktop only. Run as the logged-in seat owner, never as root.
test -z "${WAYLAND_DISPLAY:-}" && test -z "${DISPLAY:-}" && \
  dbus-run-session -- sway --unsupported-gpu -c "$KIT/sway/creator-test.conf"
```

- [ ] `creator` contains `ffmpeg` with x264, x265, AAC, DNxHR and NVIDIA support, `flatpak`, `pipewire`, `pipewire-pulse`, `wireplumber`, `pipewire-bin`, `pulseaudio-utils`, `alsa-utils`, `dbus-user-session`, `xdg-desktop-portal`, a compositor-appropriate backend, `v4l-utils`, `usbutils`, `udev`, `v4l2loopback-dkms` and matching kernel headers. On Sway use `xdg-desktop-portal-wlr` for screencast and `xdg-desktop-portal-gtk` for file picking with the correct portal selection. GNOME and KDE use their own portal backends. Sign the virtual-camera module too. The commands assume a real logged-in user session and a **fresh clone** with `/dev/video42` free and no loaded loopback module.

```bash
install_set creator
printf 'session=%s desktop=%s\n' "$XDG_SESSION_TYPE" "$XDG_CURRENT_DESKTOP"
if test "$XDG_SESSION_TYPE" = wayland; then
    dbus-update-activation-environment --systemd WAYLAND_DISPLAY XDG_CURRENT_DESKTOP
fi
systemctl --user status pipewire.service pipewire-pulse.service wireplumber.service --no-pager
busctl --user introspect org.freedesktop.portal.Desktop /org/freedesktop/portal/desktop org.freedesktop.portal.ScreenCast
wpctl status
pactl list short sources
pactl list short sinks
lsusb -t
v4l2-ctl --list-devices
# Inspect locally. Stable IDs may contain serial numbers. Match paths to the physical labels.
for cam in /dev/v4l/by-path/*-video-index*; do
    test -e "$cam" || continue
    printf '%s -> %s\n' "$cam" "$(readlink -f "$cam")"
    udevadm info --query=property --name="$cam" | grep -E '^(ID_PATH|ID_VENDOR_ID|ID_MODEL_ID|ID_V4L_CAPABILITIES)='
    if udevadm info --query=property --name="$cam" | grep -q '^ID_V4L_CAPABILITIES=.*:capture:'; then
        v4l2-ctl -d "$cam" --list-formats-ext
    fi
done
modinfo -F signer v4l2loopback
test ! -e /dev/video42
test ! -d /sys/module/v4l2loopback
sudo modprobe v4l2loopback devices=1 video_nr=42 exclusive_caps=1 card_label='OBS Virtual Camera'
v4l2-ctl -d /dev/video42 --all
```

Do not unload a module from a running show. If an instance already exists, inspect its label and use it. Exclusive capabilities can hide a new device from consumers until OBS starts writing. [OBS virtual-camera instructions](https://obsproject.com/kb/virtual-camera-troubleshooting) · [Loopback options](https://github.com/v4l2loopback/v4l2loopback) · [Sway portal](https://github.com/emersion/xdg-desktop-portal-wlr)

#### C. Flatpak desktop checks

- [ ] Install the matching runtime, extensions and NVIDIA GL extension from the approved offline snapshot before these app bundles. Match `flatpak --gl-drivers` to the active NVIDIA driver after every update. The test account has no other user-installed apps, user data or production sync credentials. Trusted commit files below contain exact 64-digit OSTree commits. The [Flatpak command reference](https://docs.flatpak.org/en/latest/flatpak-command-reference.html) documents bundle install, commit inspection and masking. A mask controls updates. It cannot freeze the kernel, GPU, portal or PipeWire.

```bash
flatpak --gl-drivers
# runtimes.list contains each reviewed runtime/extension bundle basename in dependency order.
while IFS= read -r dep; do
    flatpak install --user --bundle "$KIT/flatpak/$dep"
done < "$KIT/flatpak/runtimes.list"
for id in md.obsidian.Obsidian com.obsproject.Studio org.kde.kdenlive; do
    flatpak install --user --bundle "$KIT/flatpak/$id.flatpak"
    test "$(flatpak info --user --show-commit "$id")" = "$(cat "$KIT/flatpak/$id.commit")"
    flatpak info --user --show-permissions "$id"
    flatpak mask --user "$id"
done
flatpak list --user --runtime
```

- [ ] **Open and reopen a local Obsidian vault.** [Installation options](https://obsidian.md/help/install) include Linux packages. Use [the reviewed community Flatpak](https://flathub.org/apps/md.obsidian.Obsidian) here. Open this new folder as a vault, keep restricted mode on, edit one note, follow a link, search, quit and reopen. Check ownership and verify no file was saved outside the test vault. For real review first make a disposable copy of the vault without plugins, account state or secrets. Obsidian writes workspace metadata even during a reading session.

```bash
mkdir "$TESTDIR/vault"
printf '# Review\n[[Second]]\n' > "$TESTDIR/vault/Review.md"
printf 'Local review fixture\n' > "$TESTDIR/vault/Second.md"
flatpak run --nofilesystem=host:reset --filesystem="$TESTDIR/vault:rw" md.obsidian.Obsidian --ozone-platform=wayland
# Run this separately in a genuine X11 session or with an approved XWayland server.
flatpak run --nofilesystem=host:reset --filesystem="$TESTDIR/vault:rw" md.obsidian.Obsidian --ozone-platform=x11
grep -F '[[Second]]' "$TESTDIR/vault/Review.md"
```

- [ ] **Verify both Brio positions before opening the show.** [Linux device numbers](https://docs.kernel.org/6.14/userspace-api/media/v4l/open.html) depend on discovery order. Map `by-path` and `by-id` links to the same capture nodes, excluding metadata-only nodes. Check each physical camera against its own slate, label its cable and port, and repeat after cold boot and one-at-a-time reconnect in rehearsal. Never substitute the other Brio automatically. Compare separate and simultaneous operation. Confirm the negotiated link with `lsusb -t` and the advertised formats with V4L2. The [Brio 100](https://www.logitech.com/en-us/shop/p/brio-100-webcam) is a Full HD model. [C922](https://www.logitech.com/en-us/shop/p/c922-pro-stream-webcam.960-001087) lists 1080p30 and 720p60. The [Elgato 4K S](https://help.elgato.com/hc/en-us/articles/37196014096017-Elgato-Game-Capture-4K-S-Technical-Specifications) specifies USB 3.0. Do not assume a vendor maximum will be available on this seat. If one source drops only when another starts, compare supported compressed modes, reduce resolution or frame rate, and recheck on a separate controller before the event.
- [ ] **Check OBS Studio capture and output.** In separate sessions start the corresponding command, add all four video sources through V4L2, pick supported camera formats and stable device identities, and add the Wireless ME and desktop monitor. Route the approved program mix first. Keep microphone, HDMI and desktop sources on separate 48 kHz tracks as needed. Mute unused onboard mics and verify the actual recording map. Use MKV and NVENC H.264. On Wayland authorize the screen picker and verify nonblack motion. On X11 use XSHM, then test window capture. Start virtual camera before opening a second receiving application. The V4L2 output carries video. Route the program mix separately in the receiving app, mute duplicate inputs, and verify the mix and lip sync on playback. Check the two ends and monitor the actual GPU during recording. [OBS screen sources](https://obsproject.com/kb/display-capture-sources) · [Official Linux installation](https://github.com/obsproject/obs-studio/wiki/Install-Instructions)

```bash
flatpak run --env=QT_QPA_PLATFORM=wayland com.obsproject.Studio
# Alternative display session
flatpak run --env=QT_QPA_PLATFORM=xcb com.obsproject.Studio
# In a second terminal with OBS actively feeding the test device
v4l2-ctl -d /dev/video42 --list-formats-ext
ffmpeg -v error -nostdin -xerror -f v4l2 -i /dev/video42 -t 10 -f null -
nvidia-smi dmon -s u -d 1 -c 30
```

- [ ] **Verify the feed on a private receiver.** Only on a disconnected rehearsal host after capture approval, set up a disposable OBS profile with no saved account. Inspect `ffmpeg -h protocol=rtmp` for listen support. Use a single, local RTMP input with an unused port and no real stream key. Start the receiver first. Set OBS Custom service to `rtmp://127.0.0.1:19355/live` with the throwaway stream name `rehearsal`. Use H.264/AAC. Start recording before starting the local output. Stop local output first, then recording. Confirm that your build supports the selected endpoint, check the received file, compare drop counters and listen for the expected stereo program mix. [FFmpeg RTMP options](https://ffmpeg.org/ffmpeg-protocols.html#rtmp) · [OBS setup](https://obsproject.com/kb/quick-start-guide)

```bash
test -z "$(ss -ltnH 'sport = :19355')"
ffmpeg -nostdin -n -rtmp_listen 1 -timeout 120 \
  -i rtmp://127.0.0.1:19355/live/rehearsal -map 0:v:0 -map 0:a:0 -c copy "$TESTDIR/received.mkv"
# A second terminal while listening must show only the intended loopback address.
ss -ltnp 'sport = :19355'
# After local output stops
ffprobe -v error -show_streams -count_frames -of json "$TESTDIR/received.mkv"
ffmpeg -v error -xerror -i "$TESTDIR/received.mkv" -map 0:v -map 0:a -f null -
```

- [ ] **Try Kdenlive as a second editor.** Use the [Kdenlive Linux bundle](https://flathub.org/apps/org.kde.kdenlive) with its matching MLT/FFmpeg runtime. In each session import the generated PCM MOV, trim it, add a title, render with CPU H.264/AAC, quit, reopen the project and decode the output. Test a second time with HIVE absent. Eliminate dependencies on HIVE effect packs, mount paths and export services.

```bash
flatpak run --env=QT_QPA_PLATFORM=wayland --filesystem="$TESTDIR:rw" org.kde.kdenlive
flatpak run --env=QT_QPA_PLATFORM=xcb --filesystem="$TESTDIR:rw" org.kde.kdenlive
ffmpeg -v error -xerror -i "$TESTDIR/kdenlive.mp4" -map 0:v:0 -map 0:a -f null -
```

#### D. FFmpeg and DaVinci Resolve Studio

- [ ] **Exercise FFmpeg on actual files.** Use the `creator` package set above, with `ffprobe`, native AAC and PCM, `libx264`, `libx265`, `dnxhd` and the NVENC encoders. Inspect the runtime libraries and actually encode/decode. Listing an encoder does not initialize the hardware. The independent CPU path intentionally avoids CUDA. The probe rejects missing streams, identical audio, wrong frame counts, decode errors and a changed copied video payload. [NVIDIA FFmpeg guidance](https://docs.nvidia.com/video-technologies/video-codec-sdk/13.1/ffmpeg-with-nvidia-gpu/index.html) · [FFmpeg stream selection](https://ffmpeg.org/ffmpeg.html)

```bash
ffmpeg -version
ffmpeg -hide_banner -hwaccels
ffmpeg -hide_banner -encoders | grep -E 'nvenc|libx26[45]|dnxhd|aac|pcm_s24le'
python3 -IB "$AUDIT/media_probe.py" --seconds 3 --keep "$TESTDIR/cpu"
# Run on an idle, approved NVIDIA workstation only.
python3 -IB "$AUDIT/media_probe.py" --seconds 3 --nvenc --keep "$TESTDIR/gpu"
python3 -IB "$AUDIT/profile_probe.py"
```

- [ ] **Check Resolve Studio’s Linux codec table.** Blackmagic’s [Resolve 21.1 codec list, Rocky Linux 8.6 CUDA, pp. 13–14](https://documents.blackmagicdesign.com/SupportNotes/DaVinci_Resolve_21_Supported_Codec_List.pdf#page=13) lists H.264 and H.265 in MOV, MKV, MP4 and MXF OP1A as Studio decode with NVIDIA acceleration and Studio plus NVIDIA for accelerated encode. It does not promise every profile, bit depth, chroma or camera implementation. [Page 17](https://documents.blackmagicdesign.com/SupportNotes/DaVinci_Resolve_21_Supported_Codec_List.pdf#page=17) shows no AAC decode or encode, restricts embedded audio to supported formats and lists PCM. Plan for silent AAC import and no AAC export on that Linux version. The installed [Windows 21.0.4 readme](C:/Program%20Files/Blackmagic%20Design/DaVinci%20Resolve/Documents/ReadMe.html) lists CUDA 12.8 or OpenCL 1.2 and an NVIDIA Studio driver floor of 581.57. Installed 610.88 is numerically newer. Neither the package label nor that comparison establishes the Studio license, driver channel or usable timeline. Do not apply the Windows driver floor to Linux.
- [ ] Use a separate, licensed, vendor-qualified Rocky Linux installation with NVIDIA userspace and CUDA appropriate to the **exact** Studio installer release. The Linux sections of Blackmagic’s [Studio 21.0.4](https://www.blackmagicdesign.com/support/content/readme/5e8ed1f827564634984496004809d558), [21.1](https://www.blackmagicdesign.com/support/content/readme/baf7c071c0524fbf8ccc961925c9f443) and [21.2.2](https://www.blackmagicdesign.com/support/content/readme/80ec658fb65a44f0b89513d6be9fd964) notes all specify Rocky Linux 8.6, 32 GB RAM, a discrete GPU with at least 4 GB VRAM, CUDA 12.8 or OpenCL 1.2 and NVIDIA Studio driver 580.119.02 or newer for this card. Allow 12 GB VRAM for background rendering, 16 GB for advanced AI and Desktop Video 12.9+ for Blackmagic monitoring. Recheck the actual installer’s readme. Back up the entire library and export individual projects first. Blackmagic warns that projects opened or created in those releases cannot be used in 20.3.2 even when that version can still read the library. Apply the 21.1 codec table only to that edition and run the files below on the target release. There is no vendor qualification here for Debian/Sway. Use a real X11 session first. `QT_QPA_PLATFORM=xcb` selects Qt’s X11 backend, including XWayland when independently available. It cannot add an X server or turn that path into native Wayland. Do not bypass installer checks or replace vendor libraries in place.

```bash
# On the licensed staging host. KIT contains the unmodified installer under this local name.
install -m 700 "$KIT/DaVinci_Resolve_Studio_Linux.run" "$TESTDIR/Resolve-Studio.run"
"$TESTDIR/Resolve-Studio.run"                    # interactive installer, follow its privilege prompts
nvidia-smi
ldd /opt/resolve/bin/resolve | tee "$TESTDIR/resolve-ldd.txt"
if grep -q 'not found' "$TESTDIR/resolve-ldd.txt"; then exit 1; fi
test -n "${DISPLAY:-}"
QT_QPA_PLATFORM=xcb /opt/resolve/bin/resolve
```

In an empty local project library, confirm Studio activation and **Preferences → System → Memory and GPU → CUDA** with the 5070 Ti. Exercise import, audio waveforms, grade, multitrack playback, seek, render H.264 then H.265, and render a DNxHR/PCM master. Compare the original AAC and converted clips. Close, reboot the staging host, restore an exported project and reopen media. Use `nvidia-smi dmon -s u -d 1 -c 60` during playback and export. Confirm hardware decode/encode activity, render integrity and audio sync for the real input profiles. A process in `nvidia-smi` alone is inconclusive.

**Ready-to-test files.** The [fixture manifest](D:/outputs/hx-parity-20261227/camera-fixtures/manifest.json) identifies the exact 2-second 1080p30 test patterns and hashes, all with two different tones. The MP4s contain AAC. The MOVs keep the same video packets with 48 kHz PCM. Copy both to an isolated Resolve library to distinguish video decode from audio support. These are generated signals. Use the actual cameras for timecode, variable frame rate, color and sync qualification.

| Source | H.264 4:2:0 10-bit | H.264 4:2:2 10-bit | HEVC 4:2:0 10-bit | HEVC 4:2:2 10-bit |
|---|---|---|---|---|
| AAC | [MP4](D:/outputs/hx-parity-20261227/camera-fixtures/high10.mp4) | [MP4](D:/outputs/hx-parity-20261227/camera-fixtures/high422.mp4) | [MP4](D:/outputs/hx-parity-20261227/camera-fixtures/main10.mp4) | [MP4](D:/outputs/hx-parity-20261227/camera-fixtures/rext.mp4) |
| PCM | [MOV](D:/outputs/hx-parity-20261227/camera-fixtures/high10.mov) | [MOV](D:/outputs/hx-parity-20261227/camera-fixtures/high422.mov) | [MOV](D:/outputs/hx-parity-20261227/camera-fixtures/main10.mov) | [MOV](D:/outputs/hx-parity-20261227/camera-fixtures/rext.mov) |

```bash
# Use a copy matching this exact manifest. A regenerated set needs its own recorded digest.
FIX="$TESTDIR/camera-fixtures"
DIGEST=d0119c630a8a9a5ebbc7f02385f2236e515b5164e0f177d492805f3fa5c20d34
python3 -IB "$AUDIT/ingest_probe.py" "$FIX" "$DIGEST"
python3 -IB "$AUDIT/ingest_probe.py" "$FIX" "$DIGEST" --cuda
ffprobe -v error -select_streams v:0 -show_entries stream=codec_name,profile,pix_fmt "$FIX/rext.mp4"
```

**H.264 10-bit 4:2:2 exception on the pinned Debian build.** The [7.1.5 MOV muxer](https://github.com/FFmpeg/FFmpeg/blob/n7.1.5/libavformat/movenc.c#L1693-L1741) chooses a tag from frame size, rate and chroma. Its [normal compliance branch](https://github.com/FFmpeg/FFmpeg/blob/n7.1.5/libavformat/movenc.c#L1818-L1834) can recalculate that tag even when specified manually. For this ordinary AVC source at 1920×1080, 30p, the resulting `ai13` MOV was unreadable. The [tag option](https://ffmpeg.org/ffmpeg.html#Advanced-options) alone also failed. The following exception was tested with **this exact fixture**, using the [format-specific compliance option](https://ffmpeg.org/ffmpeg-formats.html#Format-Options). It allows unofficial container extensions for this output. Do not apply it indiscriminately, especially to genuine AVC-Intra material or HEVC.

```bash
# $FIX holds the verified copy of the fixture set above. Both probes use temporary files.
python3 -IB "$AUDIT/mov_probe.py" "$FIX" "$DIGEST"
python3 -IB "$AUDIT/mov_probe.py" --from-pattern
in422="$FIX/high422.mp4"
out422="$TESTDIR/avc1-high422-pcm.mov"
ffmpeg -nostdin -n -v error -xerror -threads 2 -i "$in422" \
  -map 0:v:0 -map 0:a -c:v copy -tag:v avc1 -f_strict unofficial \
  -c:a pcm_s24le -ar 48000 "$out422"
ffprobe -v error -count_frames -show_entries stream=codec_name,codec_tag_string,pix_fmt,nb_read_frames,sample_rate \
  -of json "$out422"
ffmpeg -nostdin -v error -xerror -threads 2 -i "$out422" -map 0:v:0 -map 0:a -f null -
video_digest() {
    ffmpeg -nostdin -v error -xerror -i "$1" -map 0:v:0 -c:v copy -f hash -hash sha256 -
}
before=$(video_digest "$in422")
after=$(video_digest "$out422")
[[ "$before" =~ ^SHA256=[0-9a-f]{64}$ && "$before" = "$after" ]]
```

Expect `avc1`, 60 decoded frames, `yuv422p10le` and two distinct 48 kHz PCM streams for the supplied sample. [Debian results](D:/outputs/hx-parity-20261227/debian-avc-mov.json) confirmed the compressed video and decoded frames separately by SHA-256. The same Debian software decoded the Windows-created MOV correctly. A [second test with a local x264 source](D:/outputs/hx-parity-20261227/debian-avc-software.json) reproduced both the default failure and the repair without GPU encoding. [Windows 9.0](D:/outputs/hx-parity-20261227/windows-avc-mov.json) used `avc1` even by default. If the NLE still rejects the result or the file fails validation, make the DNxHR master **from the original**.

**Direct editing fallback.** Work on copies. Inspect the actual streams, then use the first path for video the editor can already decode. Use the second path for incompatible video as well. Both preserve multiple audio streams. For an MP4 delivery select the reviewed program mix explicitly. The last example assumes that mix is audio track 0. Never publish isolated mic tracks by accident.

```bash
infile="$TESTDIR/cpu/libx264.mp4"  # replace with a COPY of the source
ffprobe -v error -show_streams -show_format -of json "$infile"
ffmpeg -nostdin -n -i "$infile" -map 0:v:0 -map '0:a?' -c:v copy \
  -c:a pcm_s24le -ar 48000 "$TESTDIR/edit-pcm.mov"
ffmpeg -nostdin -v error -xerror -i "$TESTDIR/edit-pcm.mov" -map 0:v:0 -map '0:a?' -f null -
# Independent route from the source, including when the first route fails.
ffmpeg -nostdin -n -i "$infile" -map 0:v:0 -map '0:a?' -c:v dnxhd \
  -profile:v dnxhr_hqx -pix_fmt yuv422p10le -threads 2 \
  -c:a pcm_s24le -ar 48000 "$TESTDIR/edit-dnxhr.mov"
ffmpeg -nostdin -v error -xerror -i "$TESTDIR/edit-dnxhr.mov" -map 0:v:0 -map '0:a?' -f null -
ffmpeg -nostdin -n -i "$TESTDIR/edit-dnxhr.mov" -map 0:v:0 -map 0:a:0 \
  -c:v libx264 -threads 2 -crf 18 -preset medium -pix_fmt yuv420p \
  -c:a aac -b:a 256k -ar 48000 -movflags +faststart "$TESTDIR/delivery.mp4"
ffprobe -v error -count_frames -show_streams -show_format -of json "$TESTDIR/delivery.mp4"
ffmpeg -nostdin -v error -xerror -i "$TESTDIR/delivery.mp4" -map 0:v -map 0:a -f null -
```

DNxHR is much larger. Confirm disk space first. Keep originals, subtitle/data streams, camera sidecars and project timecode separately. Check variable-frame-rate phone clips for drift before converting to the intended project frame rate. The delivery example assumes SDR. Do a separate managed transform for HDR material. Do not infer HDR, timecode or color fidelity from a successful transcode.

**Variable-rate phone footage and edit timecode.** I tested a six-second 720p SDR pattern with 165 picture timestamps on a 30 Hz clock, 15 two-tick intervals, two AAC tracks at 44.1 and 48 kHz, three flashes with simultaneous tone bursts and a nonzero source timecode. This includes cadence changes, not an actual Pixel recording. The [Windows result](D:/outputs/hx-parity-20261227/timing-windows-review.json) and [Debian 7.1.5 result under WSL](D:/outputs/hx-parity-20261227/timing-debian-wsl-review.json) agreed on all the following.

- **The rescue files lost timecode.** The Windows helper and equivalent metadata-stripping Debian paths retained 165 pictures for PCM and HQX. The one-to-five-second review cut kept the selected audio and the expected 105 picture timestamps. All three stripped the timecode. Keep the source. Never use a review copy as the sole archive.
- **The timed HQX route preserved timecode.** Explicit passthrough and source timecode retained the 165 presentation times and the label `01:02:03:00`. A separate deliberate 30 fps conform produced 180 frames, repeating a white marker across two frames without shifting its onset. The three measured audio and video onsets differed by at most 0.042 ms on the tested files. These are short software measurements. They cannot establish real camera latency or long-project drift.
- **Check the end independently.** The generated Windows full edits decoded exactly 288,000 sample frames per mono track. The Debian edits had 671 and 768 extra samples, about 14 and 16 ms. All extra 24-bit values were zero. I repeated the timed transcode on both platforms and checked the last sample. A trim to the known endpoint retained every preceding 24-bit audio byte and identical compressed video. Never infer silence from duration alone. Each platform rejected twelve altered results.

**For the tested timing path**, first copy the source to private storage, inspect its clock, start offsets and timecode and verify the project rate. The example is for a single SDR AVC source with aligned starts, a known source timecode and audio present. Retain the original. This writes a new 10-bit 4:2:2 editing copy. It cannot reconstruct missing chroma or bit depth. Drop-frame, mixed-rate or offset cameras need their own timecode and sync check.

```bash
: "${SOURCE_COPY:?Full path of the trusted working copy}"
: "${SOURCE_TC:?Confirmed starting timecode for the source rate}"
ffprobe -v error -show_entries stream=index,codec_name,start_time,time_base,r_frame_rate,avg_frame_rate,sample_rate:stream_tags=timecode:format_tags=timecode -of json "$SOURCE_COPY"
out="$TESTDIR/clock-preserved.mov"
ffmpeg -nostdin -n -v error -xerror -threads 2 -i "$SOURCE_COPY" \
  -map 0:v:0 -map 0:a -c:v dnxhd -profile:v dnxhr_hqx -pix_fmt yuv422p10le -threads 2 \
  -fps_mode:v passthrough -timecode "$SOURCE_TC" -c:a pcm_s24le -ar 48000 \
  -map_metadata -1 -map_chapters -1 "$out"
ffprobe -v error -count_frames -show_streams -of json "$out"
ffmpeg -nostdin -v error -xerror -threads 2 -i "$out" -map 0:v:0 -map 0:a -f null -
```

The ordinary command intentionally makes no duration assumption. For the generated six-second case alone I inserted `-af 'aresample=48000,atrim=end_sample=288000'` before `-c:a`. For the separate fixed-rate case I replaced `-fps_mode:v passthrough` with `-vf fps=30:round=up -fps_mode:v cfr`. A new file needs a new output name. Check waveform, slate and final frame after importing into the actual editor.

#### E. Blender and Unity

- [ ] **Render on the GPU in Blender.** Extract the approved Linux x64 release archive as the test user. Use a build with Blackwell support. [Blender 4.4 Cycles changes](https://developer.blender.org/docs/release_notes/4.4/cycles/) and [Linux window systems](https://docs.blender.org/manual/en/latest/getting_started/installing/linux_windowing_environment.html) describe the relevant support. Test CUDA and OptiX independently, then launch the GUI separately on each available session. Unset the unused display variable for each test and verify the actual backend. Check the window system and GPU under Help → Save System Info.

```bash
mkdir "$TESTDIR/blender"
tar -xJf "$KIT/blender-linux-x64.tar.xz" --strip-components=1 -C "$TESTDIR/blender"
cd "$TESTDIR"
./blender/blender --background --factory-startup --disable-autoexec -t 2 \
  --python-exit-code 1 --python "$AUDIT/blender_probe.py"
env -u DISPLAY ./blender/blender --factory-startup --disable-autoexec
env -u WAYLAND_DISPLAY ./blender/blender --factory-startup --disable-autoexec
```

- [ ] **Create and relaunch a Unity project.** [Unity 6000.6 requirements](https://docs.unity3d.com/6000.6/Documentation/Manual/system-requirements.html) specify Ubuntu 22.04/24.04 GNOME and OpenGL 3.2+ or Vulkan. For NVIDIA Wayland use Ubuntu 24.04 and the specified 550+ vendor graphics stack **plus** actual Blackwell support. The graphics userspace still comes from NVIDIA when using open kernel modules. On 22.04 NVIDIA, test X11. Use a licensed editor and a preverified offline Linux x64 archive with `Editor/Unity` at its root. If managed via [Unity CLI](https://docs.unity.com/en-us/unity-cli/reference/editor-project-commands), pin the exact editor revision, modules and cached downloads first. Avoid unreviewed package downloads on first project open.

```bash
mkdir "$TESTDIR/unity"
tar -xJf "$KIT/Unity-6000.6.8f1-linux.tar.xz" -C "$TESTDIR/unity"
U="$TESTDIR/unity/Editor/Unity"
test -x "$U"
"$U" -batchmode -quit -createProject "$TESTDIR/Smoke" -force-vulkan -logFile "$TESTDIR/create.log"
"$U" -batchmode -quit -projectPath "$TESTDIR/Smoke" -force-vulkan -logFile "$TESTDIR/reopen.log"
grep -Ei 'vulkan|NVIDIA|GfxDevice|license|error' "$TESTDIR/reopen.log"
"$U" -projectPath "$TESTDIR/Smoke" -force-vulkan -logFile "$TESTDIR/interactive.log"
```

Confirm the editor selected the NVIDIA device. Resolve any license or compiler errors. Enter Play mode, build for the intended platform, launch and reopen. Repeat the interactive check in GNOME X11 and Wayland sessions, with separate log files. A Wayland desktop may still host X11 clients. For the Linux **standalone player** only, compare `"$TESTDIR/Build/Smoke.x86_64" -force-vulkan` with `"$TESTDIR/Build/Smoke.x86_64" -force-vulkan -force-wayland` on the appropriate sessions. The [player’s native Wayland flag](https://docs.unity3d.com/6000.6/Documentation/Manual/PlayerCommandLineArguments.html) is experimental. Do not use `-nographics` to certify GPU support. Android projects additionally need the matching Android Build Support, SDK, NDK and OpenJDK modules. Linux cannot perform the final Xcode signing/build required for iOS.

#### F. Docker, GPU containers and Postiz

- [ ] **Run Docker with a pinned GPU image.** Provision a dedicated, empty staging host. The `containers` set includes `containerd.io`, `docker-ce`, `docker-ce-cli`, `docker-buildx-plugin`, `docker-compose-plugin`, `nvidia-container-toolkit` and their locked dependencies. Review firewall policy and the daemon configuration before applying. The following configures the dedicated rootful test daemon. Run it only before starting any work on that host. Docker access is privileged. Never give the HIVE kiosk the socket. [Debian packages](https://docs.docker.com/engine/install/debian/) · [NVIDIA runtime](https://docs.nvidia.com/datacenter/cloud-native/container-toolkit/latest/install-guide.html) · [Video capability flags](https://docs.nvidia.com/datacenter/cloud-native/container-toolkit/latest/docker-specialized.html)

```bash
install_set containers
sudo nvidia-ctk runtime configure --runtime=docker
sudo systemctl enable docker
sudo systemctl restart docker
sudo docker version
sudo docker info --format '{{json .Runtimes}}'
sudo docker compose version
# The reviewed OCI reference must already exist in this lab's content store.
IMAGE="$(cat "$KIT/gpu-ffmpeg.ref")"
[[ "$IMAGE" =~ ^[^[:space:]]+@sha256:[0-9a-f]{64}$ ]]
sudo docker image inspect "$IMAGE" --format '{{.Id}}'
gpu_check() {
    sudo docker run --rm --network none --pull=never --gpus all \
      -e NVIDIA_DRIVER_CAPABILITIES=compute,utility,video \
      --entrypoint "$1" "$IMAGE" "${:2}"
}
gpu_check nvidia-smi
gpu_check ffmpeg -v error -f lavfi -i testsrc2=size=1280x720:rate=30 \
  -frames:v 90 -c:v h264_nvenc -f null -
```

Require both client and server versions, the right PCI device and a working encode. Repeat after a controlled staging reboot. `--gpus all` belongs only on this isolated single-GPU bench. Reserve production VRAM and keep inference out of live sessions.

- [ ] **Test Postiz in isolation.** Use a separate disposable VM with blocked outbound traffic and its own test secrets. The [upstream deployment](https://docs.postiz.com/self-host/installation/docker-compose) and [Compose example](https://github.com/gitroomhq/postiz-docker-compose/blob/main/docker-compose.yaml) require PostgreSQL, Redis and, for the newer stack, Temporal with its own backing services. Check the 2.12 migration boundary. The example also includes Elasticsearch and a separate Temporal Postgres. Review the exact revision. Remove public port bindings, fixed container names and shared production volumes, use private persistent volumes and bind only `127.0.0.1:4007:5000`. Use no personal OAuth clients, scheduled posts or production database. Keep the example’s floating images out of the lab.
- [ ] Preload every pinned image on that separate VM. Stage the reviewed Compose file with the app service named `postiz` and local, nonproduction configuration. Ensure secrets remain outside the shared evidence. The steps below use the lab’s own Docker context.

```bash
compose_test() {
    sudo docker compose --project-name hxpostizlab --env-file "$TESTDIR/postiz.lab.env" \
      --file "$KIT/postiz/compose.yaml" "$@"
}
compose_test config --quiet
compose_test config --images > "$TESTDIR/postiz-images.txt"
test -s "$TESTDIR/postiz-images.txt"
while IFS= read -r img; do
    [[ "$img" =~ ^[^[:space:]]+@sha256:[0-9a-f]{64}$ ]]
    sudo docker image inspect "$img" --format '{{.Id}}'
done < "$TESTDIR/postiz-images.txt"
compose_test up -d --no-build --pull never --wait --wait-timeout 300
compose_test ps
curl --noproxy '*' -fsS -o /dev/null -w '%{http_code}\n' http://127.0.0.1:4007/
# Save a local draft with no destination before this restart.
compose_test restart postiz
compose_test up -d --no-build --pull never --wait --wait-timeout 300
compose_test ps
```

Reopen the draft and verify media, queue health and persistence without scheduling or publishing. Check a full lab restart too. The service is headless and needs no GPU unless the deployment adds a separate media worker.

#### G. Ollama, LM Studio and faster-whisper

**Compute rules.** Use one engine at a time on an isolated staging machine, an approved small local model, an independently provisioned local-only gateway and a free GPU budget. Preserve at least 2 GiB of VRAM. No direct generation requests to the incumbent services and no cloud fallback. The following loopback ports are examples for the empty host. Check they are free first. Model formats, revisions and hashes require admission before loading. Keep models outside the OS roots.

- [ ] **Check Ollama with an admitted model.** The [Linux archive](https://docs.ollama.com/linux) contains `bin` and `lib`. Use the [NVIDIA GPU guidance](https://docs.ollama.com/gpu) and [local GGUF import](https://docs.ollama.com/import). The daemon uses no display server. Run the foreground service in one terminal and the management commands in another under the same test user.

```bash
mkdir "$TESTDIR/ollama" "$TESTDIR/models"
tar --zstd -xf "$KIT/ollama-linux-amd64.tar.zst" -C "$TESTDIR/ollama"
export OLLAMA_HOST=127.0.0.1:21434 OLLAMA_MODELS="$TESTDIR/models" OLLAMA_NO_CLOUD=1
"$TESTDIR/ollama/bin/ollama" serve
```

```bash
export OLLAMA_HOST=127.0.0.1:21434
printf 'FROM %s\n' "$KIT/models/admitted.gguf" > "$TESTDIR/Modelfile"
"$TESTDIR/ollama/bin/ollama" create hx-local-check -f "$TESTDIR/Modelfile"
"$TESTDIR/ollama/bin/ollama" list
# After a local gateway request
"$TESTDIR/ollama/bin/ollama" ps
```

- [ ] **Check both the LM Studio GUI and its server.** Use an isolated x64 workstation with AVX2, an AppImage-capable FUSE setup, a reviewed compatible CUDA runtime and local CLI. The vendor specifies [Ubuntu 20.04+ and caveats for newer releases](https://lmstudio.ai/docs/app/system-requirements). For a type-2 image using libfuse.so.2, include [libfuse2t64 on Ubuntu 24.04](https://docs.appimage.org/user-guide/troubleshooting/fuse.html) or [Debian 13](https://packages.debian.org/trixie/libfuse2t64). Start the app once with an empty profile and its staged runtime. Compare native Wayland and X11 with the corresponding Electron flag. Confirm actual session, rendering and file picker behavior. A working [headless daemon](https://lmstudio.ai/docs/app/basics/lmstudio-vs-llmster-vs-lms) does not qualify the GUI. Use [copy import](https://lmstudio.ai/docs/cli/local-models/import), [GPU load](https://lmstudio.ai/docs/cli/local-models/load) and [loopback serving](https://lmstudio.ai/docs/cli/serve/server-start).

```bash
# Ubuntu 24.04 or Debian 13. The appimage set includes libfuse2t64 and base FUSE support.
install_set appimage
test -c /dev/fuse
ldconfig -p | grep 'libfuse\.so\.2'
grep -qw avx2 /proc/cpuinfo
install -m 700 "$KIT/LM-Studio-x86_64.AppImage" "$TESTDIR/lmstudio"
"$TESTDIR/lmstudio" --ozone-platform=wayland
# Separate X11 run
"$TESTDIR/lmstudio" --ozone-platform=x11
export PATH="$HOME/.lmstudio/bin:$PATH"
lms --version
lms import "$KIT/models/admitted.gguf" --copy --yes
lms ls
: "${LM_KEY:?Use the exact approved key from lms ls}"
lms load "$LM_KEY" --gpu max --context-length 2048 --identifier hx-local-check
lms server start --bind 127.0.0.1 --port 21234
lms ps
```

For each engine route the approved QA alias to **only** that local endpoint. Match the alias in the gateway configuration, review its model mapping with all provider fallbacks disabled and use an independently provisioned private curl configuration. Run twice, restart the lab engine, repeat and check `ollama ps` or `lms ps` plus GPU memory. Compare the answer, loaded model, context, GPU allocation, latency and logs. Report CPU execution separately.

```bash
: "${QA_GATEWAY_PORT:?Set the approved local-only gateway port}"
[[ "$QA_GATEWAY_PORT" =~ ^[0-9]{1,5}$ ]]
curl -fsS --noproxy '*' --max-time 120 --config "$HOME/.config/hx-lab/gateway.curl" \
  -H 'Content-Type: application/json' \
  --data '{"model":"hx-local-check","messages":[{"role":"user","content":"Reply with only OK"}],"max_tokens":12,"stream":false}' \
  "http://127.0.0.1:$QA_GATEWAY_PORT/v1/chat/completions" > "$TESTDIR/answer.json"
python3 -IB -c 'import json,sys; print(json.load(open(sys.argv[1]))["choices"][0]["message"]["content"])' "$TESTDIR/answer.json"
```

- [ ] **Verify the faster-whisper runtime.** Use the approved Python runtime installer and an audited, wheel-only GPU lock with PyAV, tokenizers, faster-whisper, CTranslate2, CUDA 12 cuBLAS and cuDNN 9. [Upstream GPU dependencies](https://github.com/SYSTRAN/faster-whisper#gpu) apply to the matching CUDA 12 build. [CTranslate2 4.9.1](https://github.com/OpenNMT/CTranslate2/releases/tag/v4.9.1) added Blackwell targets to CUDA 12 release builds. The observed 4.8.1 import does not establish working kernels. Verify an appropriate build with FP16, and test CPU INT8 separately.
- [ ] A standard converted CTranslate2 model uses `model.bin`. The current HIVE model policy does not approve that format by default. **Do not load a model without an explicit decision for that model and revision.** The separate private PocketSphinx exception provides no approval for Whisper. Use an authorized local known-speech WAV and an expected phrase, with download and remote code disabled.

```bash
: "${LAB_PY:?Absolute path to the dedicated approved Python runtime}"
uv pip install --python "$LAB_PY" --no-index --find-links "$KIT/wheels" \
  --require-hashes --no-build -r "$KIT/faster-whisper.lock"
"$LAB_PY" -IB -c 'import faster_whisper, ctranslate2 as c; print(c.__version__,c.get_cuda_device_count(),c.get_supported_compute_types("cuda"))'
```

- [x] **Check the audio before transcribing.** In [24 Windows CPU runs](D:/outputs/hx-parity-20261227/fw-check-1.json) across eight dual-track inputs, the default decoder took audio stream 0 every time. Its 440 Hz calibration signal reached the feature extractor even when the desired signal was on stream 1. Selecting each stream explicitly produced the expected 440 or 880 Hz peak and different dominant frequency bands in all eight files. Both MP4/AAC and MOV/PCM worked. This exercised PyAV 18.1.0, faster-whisper 1.2.1 resampling and 80-band log-Mel features. It used no speech, model or microphone. It establishes neither word accuracy nor CUDA inference. The [test](./speech_ingest.py) checks the source and fixture hashes before use.

```powershell
& 'C:/Users/ianmy/AppData/Local/Programs/Python/Python311/python.exe' -IB `
  'D:/hive-work/hx-parity-1227/docs/creator-audit/speech_ingest.py' `
  'D:/outputs/hx-parity-20261227/camera-fixtures'
if ($LASTEXITCODE) { throw 'Do not trust track selection until reviewed' }
```

On the staging machine, check the stream order, listen to the intended mix and confirm that it is approved for transcription. FFmpeg’s `0:a:N` indexes audio streams from zero. Tags alone cannot identify what is mixed into that track. The following example uses a known two-track synthetic file. Change the track only after checking a real copy.

```bash
set -euo pipefail
clip="$FIX/high422.mp4"
ffprobe -v error -select_streams a -show_entries stream=index,codec_name,channels:stream_tags=title -of json "$clip"
program_track=1
ffmpeg -nostdin -n -v error -xerror -i "$clip" -map "0:a:$program_track" -vn \
  -map_metadata -1 -ac 1 -ar 16000 -c:a pcm_s16le "$TESTDIR/selected-program.wav"
ffprobe -v error -show_entries stream=codec_name,channels,sample_rate -of json "$TESTDIR/selected-program.wav"
```

- [ ] **Check actual recognition separately.** Use the approved spoken fixture and its reference for this step. The calibration tones above cannot prove transcription.

```bash
set -euo pipefail
# Only after approval of the exact local model and test clip
"$LAB_PY" -IB - "$KIT/models/approved-ct2" "$KIT/fixtures/voice.wav" "$KIT/fixtures/expected.txt" <<'PY'
import pathlib, sys, time
from faster_whisper import WhisperModel
model, wav, reference = sys.argv[1:]
expected = pathlib.Path(reference).read_text().strip().casefold()
for device, dtype in (("cuda", "float16"), ("cpu", "int8")):
    t = time.monotonic()
    engine = WhisperModel(model, device=device, compute_type=dtype, local_files_only=True)
    parts, info = engine.transcribe(wav, language="en", beam_size=5)
    text = " ".join(p.text.strip() for p in parts).casefold()
    if not expected or expected not in text or info.duration <= 0:
        raise RuntimeError(device + " transcription check failed")
    print(device, dtype, round(time.monotonic() - t, 3), "seconds", "matched")
    del engine
PY
```

If CUDA libraries are installed as Python wheels, make the matched `nvidia/cublas/lib` and `nvidia/cudnn/lib` directories visible in `LD_LIBRARY_PATH` **before** starting Python. If the OS supplies the libraries, check their versions through `ldconfig -p`. Merely creating the transcription generator does not execute the whole recording.

## 3. Fail-safe and recovery runbook

### What can survive which fault?

The recovery revision `736929ee22`, input revision `06e33c90fb`, corrective disk `673b5df487` and reference `f510b373d5` ran in separate disposable guests. These are individual samples. A new process, a mapped window and a loaded page are different recovery stages. Allow more time in production.

| Incident | Observed behavior | What to rely on today |
|---|---|---|
| HIVE edit or proxy fails | A process-local missing dependency stopped a [two-clip render](D:/outputs/hx-parity-20261227/windows-edit-fallback.json). The direct CPU cut passed on the same media. | On the independent workstation, open copies in the rehearsed editor. For a quick cut use the tested CLI below. |
| Built-in renderer fails | The kiosk supports reload, Canvas2D fallback and a separate flat page. Both firmware tests replaced the stalled renderer, restored the bridge and preserved jobs and STOP. After a WebKit child exit, the replacement and loaded page appeared in 5.55 s on the recovery revision, 5.05 s on both the input and corrective revisions and 5.55 s on the reference. | Press **Super+Z** once if the kiosk process still runs. A WebKit child crash and loss of the whole kiosk host are different events. |
| STOP with Ask Genie open | On `736929ee22` both indicators agreed within 1.477 s. The first sample 0.027 s later found the [draft closed](D:/outputs/hx-parity-20261227/stop-dialog-refresh.json). The viewer hid the selected request and the pending approval in two runs. On `06e33c90fb`, both STOP indicators agreed in 0.642 s. The draft closed by the 1.015 s sample after confirmation. A separate [reviewed plan](D:/outputs/hx-parity-20261227/input-window-04.json) disappeared by the first picture. In another [window sequence](D:/outputs/hx-parity-20261227/input-window-03.json), text remained visible 11.4 s after the shortcut with approval disabled. | Switch the feed away from HIVE, dismiss the draft without submitting, verify STOP independently and reopen the dialog only in private. Never infer that a retained control is safe to use. |
| Kiosk host exits | **Confirmed blank screen risk.** At 15 s no kiosk process or mapped window remained, while the status file still said live and loaded. Sway and the coordinator stayed active. On all three disks the separate reload exercise still left the kiosk absent 45 s later. A [separate test client](D:/outputs/hx-parity-20261227/input-immediate.json) still drew on Sway after the kiosk exited. This does not qualify a creator session. | Check for a real mapped window, then recover the Sway session from independent maintenance access if required. |
| Compositor exits | With the kiosk already missing, forcing Sway to exit produced a new Sway PID, one kiosk and one window in 4.19 s on the recovery revision, 3.64 s on both the input and corrective revisions and 3.68 s on the reference. The page was still loading at these samples. It reported loaded at the next observation. | External recording is the safe option. Expect Wayland clients and their capture grants to be interrupted. |
| HIVE coordinator exits | systemd replaced the main PID. The authenticated health request, existing kiosk and window were present after 7.42 s on the recovery revision, 8.02 s on the input revision, 10.35 s on the corrective disk and 7.99 s on the reference. No queued production job or export was submitted. | Recheck the authenticated socket, durable jobs, STOP and duplicate exports. Do not resubmit blindly. |
| HIVE and compositor both absent | Three snapshots spanning 60.063 s on the recovery revision, 60.066 s on the input revision, 60.064 s on the corrective disk and 60.058 s on the reference showed no Sway, kiosk, PipeWire or WirePlumber and no authenticated coordinator health. Boot health and kiosk flags stayed positive. Restart returned one window, healthy socket and sound processes after 4.948 s, 5.446 s, 5.45 s and 5.48 s respectively. The page was still loading at that observation. | Use the separate production host. A concurrent local T3 response is evidence of separation for this fault only. |
| Faulty system update | Both modes rejected the wrong key and recovered A after a bad signed B. Both reopened six unchanged files and preserved the state canary. The prior BIOS typing failure at `673b5df487` had prevented that file test. | Preserve the known-good image and a matching state backup. A rollback is downtime on that machine. |
| T3 opens but the provider or server exits | This audit's Windows provider exited at 05:31:48 UTC. T3 later reported a server restart and cancelled the audit shell. The local proof files and checkpoints remained accessible. | Use a second console, record the error, inspect active jobs and resume only unfinished work. A successful HTTP request alone cannot establish provider readiness. |
| Test T3 process killed | An ephemeral Linux user service reopened the same project after one automatic restart. [Measured drill](D:/outputs/hx-parity-20261227/managed-t3.json) | The production desktop has no equivalent proven supervisor. Keep an independent console, SSH and a second controller. |
| WSL stalls, user manager unavailable | A WSL launch timed out. The following Windows T3 sample succeeded. The WSL user bus later recovered without intervention. [WSL timeline](D:/outputs/hx-parity-20261227/wsl-availability.json) · [host check](D:/outputs/hx-parity-20261227/host-after-wsl-timeout.json) | Keep the controller on its own machine. Do not rely on reopening a cold WSL instance during an incident. |
| Production driver, storage, kernel, power or network fails | No physical failover demonstrated. | A second live computer or hardware encoder with independent input routing, storage, power and uplink is needed for uninterrupted output. A second boot slot or VM on the same computer cannot deliver that. |

**Recovery revision at `736929ee22` — recording and controller access survived the guest outage.** From 16:09:19 to 16:10:19 UTC the compositor and coordinator were both down for 60.063 s by the guest clock. Windows wrote a 129.333 s CPU H.264 file. The [independent receiver and playback check](D:/outputs/hx-parity-20261227/refresh-cpu.json) each counted 3,880 frames. While both services were down, recording advanced from frame 1,902 to 3,556 in 55 observations, and the local MPEG-TS receiver advanced from 1,898 to 3,573 in 56 observations. The [guest tests](D:/outputs/hx-parity-20261227/refresh-comparison.json) passed CPU H.264 and HEVC, the forced edit failure and fallback, local replay and explicit MOV remux. The automatic remux and all three NVENC attempts failed.

In this interval all 13 Windows T3 checks succeeded on both loopback and the host’s own Tailscale address. The independent Linux server and CLI answered at nine of nine checkpoints, including two inside the outage. [Three additional Windows checks and a project read](D:/outputs/hx-parity-20261227/refresh-controller.json) succeeded. This confirms access from the existing controller. It does not prove authentication from a second device. **OBS was excluded** from this CPU test and the combined production check remains false.

**Input revision at `06e33c90fb` — CPU recording and diagnostics survived.** From 14:43:13 to 14:44:13 UTC both guest services were down for 60.066 s by the guest clock. Windows recorded a 131.8 s H.264 file with 3,954 decoded frames. Its separate MPEG-TS receiver counted the same 3,954. During the outage the recorder advanced from frame 2,024 to 3,594 over 56 samples and the receiver from 2,039 to 3,578 over 55 samples. The Linux guest completed CPU H.264, HEVC, a direct edit fallback, local replay and the explicit MOV remux. All three guest NVENC starts failed. [Measured results](D:/outputs/hx-parity-20261227/input-cpu.json)

Windows T3 responded on loopback and its own tailnet address in all 10 complete samples inside this interval. The display-free Linux T3 server and CLI answered at all nine checkpoints, two entirely inside it. A [separate controller check](D:/outputs/hx-parity-20261227/input-controller.json) confirmed a working page and read access via an existing T3 session. No linked second machine or active Pixel socket was observed then. **No OBS run on this revision.** The all-in-one check consequently remains false. Do not carry a GPU result forward from the earlier tests.

**Corrective disk at `673b5df487` — output continued, combined check incomplete.** On 27 December at 12:46:07–12:47:07 UTC, both guest services were down for 60.064 s by the guest clock. The [observations](D:/outputs/hx-parity-20261227/corrected-trial.jsonl) include the controller, recording, receiver and restored window. The [verdict](D:/outputs/hx-parity-20261227/corrected-trial.json) fails because the final Windows controller check timed out after the recording ended. There is no immediate closing sample or captured WSL wrapper exit. A later check cannot substitute for them. The [separate CPU and T3 retest](D:/outputs/hx-parity-20261227/corrected-cpu.json) later completed with the controller reachable before, during and after a second 60 s outage. OBS was excluded from that retest.

- The **Windows OBS engine** used the H.264 NVENC texture encoder for five minutes at 720p30. Twelve samples entirely inside the outage advanced from 1,783 to 3,434 frames. The resulting file decoded as 9,001 frames in 300.033 s with two 48 kHz AAC tracks. The 75 s and 225 s checks confirmed the side swap and correct 440 Hz and 880 Hz channels. The engine reported one rendering delay, one encoding skip and zero output drops. Each view repeated two frame IDs. The left jumped twice, the right once. The first lagged and skipped counters were already nonzero at 12:45:29, before the outage.
- The **CPU recorder and receiver** each advanced across 55 complete in-window samples and agreed on 3,922 frames. The 130.773 s MKV decoded successfully. In the offline guest, the adapter failure and separate 48-frame cut, local 60-frame RTMP replay and explicit AVC remux passed. Default AVC remux failed again. The guest’s three NVENC attempts failed with no GPU available.
- **T3** returned the expected Windows page through loopback and the machine’s own tailnet address on all 11 interior checks. Both Linux CLI and HTML passed all nine checkpoints, including two entirely inside the outage. The Pixel was online in all 11 Windows samples, with zero direct T3 sockets. The [later Windows check](D:/outputs/hx-parity-20261227/controller-followup-4.json) at 12:51:25 again succeeded on both local addresses. The peer had no direct socket in that sample. The preexisting phone session and these observations do not certify a new sign-in.
- The **GPU was shared**. A separate builder wrote a 512 × 512 SDXL file at 12:47:46 while the OBS file test was still running. I checked its byte count, digest, creation receipt and dimensions in the [comparison](D:/outputs/hx-parity-20261227/corrected-comparison.json). [Four post-recovery GPU samples](D:/outputs/hx-parity-20261227/corrected-trial-gpu.json) showed 8,343–15,323 MiB free. This timing does not identify which processes used all memory, attribute the delays or prove that live production can safely share the GPU.

**Reference outage at `f510b373d5` on 27 December.** The [third run](D:/outputs/hx-parity-20261227/guest-trial.json) passed all seven checks for observed separation. Stopping both guest services between 11:00:45 and 11:01:45 UTC removed the coordinator socket response along with Sway, the kiosk, PipeWire and WirePlumber. Nothing was interrupted on the production desktop. These are sampled observations.

- On **independent Windows**, the installed OBS engine ran privately with NVENC for 360 s at 720p30. In the measured outage its counter advanced from 1,782 to 3,282 over 11 observations. Playback verification counted 10,800 video frames and two 48 kHz AAC tracks. The synthetic views exchanged sides and their separate tones remained distinguishable. Each view showed one repeated frame and one counter jump. There was one rendering delay and one encoding skip. The engine's zero reported output drops do **not** imply flawless video.
- **CPU backup and local delivery** ran concurrently. FFmpeg recorded 137.2 seconds of H.264/AAC and a separate process received and decoded the MPEG-TS output through a pipe. Both ended with 4,116 frames. Both advanced through 55 samples inside the outage. This exercises the local handoff. A real Ethernet or Wi-Fi failure, stream destination, public platform and independent uplink were outside this test.
- **Diagnostic reach** was sampled on both sides of every fault. All nine Linux T3 HTML/CLI checkpoints succeeded. Two ran entirely inside the outage. Eleven complete Windows checks returned the expected T3 page locally and on the host's own Tailscale address. The Pixel was online in those 11 samples but had no established direct connection to T3. The self-address checks do not cross a second device or establish a login. No agent request was executed in the test profile.
- **Inside the booted guest**, the shipped video adapter composed a 48-frame red/blue sequence. Removing FFmpeg from that test process’s executable search path then failed cleanly without a partial output. Invoking the working system FFmpeg separately reproduced 24 frames per color with 440 and 880 Hz sections, leaving both inputs unchanged. A second, non-root FFmpeg process also received a two-second local RTMP replay with 60 matching decoded frames and 48 kHz AAC. No TCP listener remained. These experiments require the guest's own shared libraries to work. The separately installed Windows recorder and rescue script are the stronger fallback for a broken distro package.

**Limit of the evidence.** These boot-time diagnostics ran inside expendable VMs. They demonstrated a particular separation of workloads. They provided no operator login. Losing power, the controller, disk, shared driver, license, capture input or both network paths can still interrupt production. Keep an independent source for any live program.

### Standalone recovery kit

Keep a private copy of [Creator-Rescue-2.zip](D:/outputs/hx-parity-20261227/Creator-Rescue-2.zip) outside HIVE’s update path. Store this trusted SHA-256 separately, ideally on the second controller.

`76cac3b6649985aba600092bd77e04734bf68ea1fe466bd53c64966f685c86b3`

The archive contains two Markdown cards, the controller and editing helpers, a two-second generated test MP4 with two test tones, and a relative checksum list. The Windows helper looks up the expected T3 and Tailscale installations. The editing helper requires the qualified Windows FFmpeg 9.0 binaries. The two checks are independent. The ZIP supplies no operating system, application installers, network enrollment, license, login, recovery key or project backup. Keep the independent workstation provisioned and rehearsed.

**Before a show**, open a fresh PowerShell window from a trusted local folder with room for the extraction. Compare the value above with your separate trusted copy. Change only the source path if using a second drive. Follow the extracted card’s five-file check before running either helper. If the machine refuses scripts, use the approved host policy or the manual commands in this runbook. Keep protection enabled.

```powershell
$Zip = 'D:/outputs/hx-parity-20261227/Creator-Rescue-2.zip'
if ((Get-FileHash -LiteralPath $Zip -Algorithm SHA256).Hash -ne '76CAC3B6649985ABA600092BD77E04734BF68EA1FE466BD53C64966F685C86B3') {
    throw 'Recovery archive changed'
}
$New = Join-Path (Get-Location).ProviderPath ('Studio rescue ' + [guid]::NewGuid().ToString('N'))
if (Test-Path -LiteralPath $New) { throw 'Use a fresh destination' }
Expand-Archive -LiteralPath $Zip -DestinationPath $New
Set-Location -LiteralPath $New
Get-Content -LiteralPath '.\START-HERE.md' -Encoding UTF8
```

**What the detached test proved.** At 15:51 UTC on 27 December I [checked a fresh extraction](D:/outputs/hx-parity-20261227/zip-rehearsal-2.json) in a private folder with spaces in its name. I limited PATH to Windows directories. Git, Python and FFmpeg were absent from the test shell’s PATH. The installed Windows T3 executable answered HTTP 200 with Tailscale online. The Pixel was visible with zero direct T3 sockets at that sample. No login was attempted.

The editing helper found its fixed binary paths. The one-second cut retained 30 frames and the second tone. The longer request on a two-second input yielded just the available 60 frames and the first tone. The PCM and 10-bit HQX outputs each retained 60 frames and both tracks. An independent decoder confirmed the routes and the unchanged compressed picture hash in the PCM copy. Modifying one extracted guide made verification fail. The original ZIP remained unchanged. The test did not remove the HIVE checkout, interrupt a show, reboot the computer or simulate loss of the physical host.

### Keep creating and recording

**Keep experiments disposable.** The [private viewer test](D:/outputs/hx-parity-20261227/window-replay.json) used an offline QEMU overlay. Its [verified worker](D:/outputs/hive-os-first-20261226/checks/debian-console-test.py) checked the backing digest and specified one temporary disk, a local Unix display connection, no network device and no shared filesystems. Keep production projects off that disk. Window closure discards the session. Software isolation still leaves the same CPU, storage, power supply and Windows host under load. Reserve a physically independent production path for any event that must continue through a host crash.

**Size a separate recording disk.** The [five-minute OBS trial](D:/outputs/hx-parity-20261227/corrected-trial.json) wrote 162,302,140 bytes in 300.033 s, about 4.33 Mbit/s across the file. Even this small 720p sample exceeded the picker limit. The measured 1,926 MiB of free HIVE state could hold at most 8.98 Mbit/s for 30 minutes if it were entirely consumed. **Never use that space for recording.** At an assumed 20 Mbit/s total, 30 minutes of recorded data uses about 4.19 GiB. Four independent recordings at 50 Mbit/s each require about 41.91 GiB for the same duration. Add the program mix if recorded separately, remuxes, cache, temporary files and a reserve. Measure the actual peak load on the production volume. For planning, bytes = total bits per second × seconds ÷ 8.

1. **If a show is live, keep the working production session open.** Switch to a prearranged holding scene or the independent encoder. Stop new HIVE work, leave the healthy OBS and audio processes alone and finish the recording. Never restart Sway, PipeWire, the GPU, networking, the hypervisor or the OS while they carry the only output. If HIVE alone fails, bypass it completely.
2. **Separate the production path.** Keep OBS, Resolve Studio and FFmpeg on the proven creator installation outside the disposable OS. The Windows system is the best-evidenced candidate for now. It still needs a real Studio and capture rehearsal. Give HIVE only copies or read-only originals and a separate write-only delivery directory with review. Keep projects, cache, recordings, credentials and the controller outside every HIVE slot and update job. Use separate physical hardware for driver and resource isolation. For an unbroken show, feed it in parallel with independent video and audio inputs and test the switch at the receiver.
3. **Freeze a working set for each show.** Record kernel/driver, all plugins, capture modes, device mappings and the precise OBS/Resolve/FFmpeg versions. Export both the [OBS profile](https://obsproject.com/kb/profiles) and [scene collection](https://obsproject.com/kb/scene-collections), protect stream keys and back up external assets separately. Export Resolve projects as `.drp`, take a project-library backup and copy a [`.dra` project archive](https://documents.blackmagicdesign.com/UserManuals/DaVinciResolveReferenceManual.pdf#page=92) with the needed media. Restore on a second account with the original volume disconnected. Verify fonts, LUTs, plugins, media links, timecode and audio tracks. Never let an experimental editor migrate the only project library.
4. **Record recoverably.** Use OBS MKV recording and a private [remux step](https://obsproject.com/kb/standard-recording-output-guide). Keep isolated audio tracks and a separate stereo program mix. Monitor the receiving application, audio meters and OBS Stats. If NVENC fails, use a pretested x264 scene/profile at a sustainable resolution. If the GPU display driver fails, switch computers. A CPU encoder cannot restore a dead capture source.
5. **Recover a partial file on a copy.** On Windows set `$Copy` to a copied damaged MKV on a healthy disk. The script writes to new filenames and refuses to overwrite files. Read the stream list first and replace audio index 0 if the program mix is on another track. The sample cut starts two seconds in and lasts four seconds.

```powershell
$Copy = Read-Host 'Full path to the copied MKV'
$Source = (Resolve-Path -LiteralPath $Copy -ErrorAction Stop).Path
$Folder = Split-Path -Parent $Source
$Recovered = Join-Path $Folder 'recovered.mkv'
$Cut = Join-Path $Folder 'review-cut.mp4'
ffprobe -v error -show_streams -show_format -of json $Source
ffmpeg -nostdin -n -i $Source -map 0:v:0 -map '0:a?' -c copy $Recovered
if ($LASTEXITCODE -ne 0) { throw 'Keep both originals and inspect the damaged container' }
ffmpeg -nostdin -v error -xerror -i $Recovered -map 0:v -map 0:a -f null -
if ($LASTEXITCODE -ne 0) { throw 'Review decode errors before editing' }
ffmpeg -nostdin -n -ss 00:00:02 -i $Recovered -t 4 -map 0:v:0 -map 0:a:0 -c:v libx264 -threads 2 -crf 18 -preset medium -pix_fmt yuv420p -c:a aac -b:a 256k -ar 48000 -movflags +faststart $Cut
if ($LASTEXITCODE -ne 0) { throw 'CPU edit failed' }
ffprobe -v error -count_frames -show_streams -show_format -of json $Cut
ffmpeg -nostdin -v error -xerror -i $Cut -map 0:v -map 0:a -f null -
if ($LASTEXITCODE -ne 0) { throw 'Cut failed decode verification' }
```

In a [Windows recovery test](D:/outputs/hx-parity-20261227/windows-recovery.json) a 12-second, 360-frame generated recording was copied at 77% of its byte length. FFmpeg warned about the premature end, then recovered 276 decodable frames and both AAC streams. The CPU edit yielded 120 frames and one audio stream. Both input hashes stayed unchanged. The missing tail was lost. This is one Matroska case, with no promise for a file missing essential headers. Reproduce it with `& $Py -IB "$Audit/recovery_probe.py"` in the test directory.

**Check sound at the cut point.** On both [Windows 9.0](D:/outputs/hx-parity-20261227/interrupted_mix-windows-2.jsonl) and [Debian 7.1.5 under WSL](D:/outputs/hx-parity-20261227/interrupted_mix-debian-wsl-1.jsonl), I [interrupted synthetic copies](./interrupted_mix.py) of the six-second four-input recording at three byte positions. Stream copy warned of a premature end and exited zero each time. The decoded picture sequence, PCM samples for each track and compressed packets of all seven streams matched the start of the corresponding original on each system. Each bench independently generated its own MKV. Both refused a copy containing only 64 bytes.

| Bytes kept | Pictures decoded out of 180 | Whole frames covered by all six audio streams | Picture continued past audio by |
|---|---|---|---|
| 20% | 35 | 33 | 57 ms |
| 55% | 101 | 99 | 60 ms |
| 90% | 162 | 160 | 67 ms |

Use the [decoded timestamps and verified counts](D:/outputs/hx-parity-20261227/interrupted-summary.json) to understand this example. Debian’s recovered video began 21 ms after its audio. On Windows they started together. In each test the last two pictures extended past the shortest audio track. Inspect the **actual** start and end of the tracks you need before trimming a real recording. Never subtract a fixed two frames by default. Work from a copy, preserve all recovered tracks privately, and confirm the review mix contains only intended program audio. A file cut short at a byte boundary does not simulate an interrupted filesystem write, a damaged disk or a power cut. I reran the intact recording, waveform and layout checks on [Windows](D:/outputs/hx-parity-20261227/four_input-windows-1.jsonl) and [Debian through WSL](D:/outputs/hx-parity-20261227/four_input-debian-wsl-1.jsonl) after adding this test. Both retained all 180 source and PCM pictures, all 120 review pictures and all 920 expected audio intervals.

**Offline editor when HIVE and the GUI are unavailable.** The [standalone rescue helper](D:/outputs/hx-parity-20261227/Rescue-Media.ps1) runs on the existing Windows installation and checks the absolute paths and hashes of both WinGet FFmpeg 9.0 binaries. It uses CPU codecs, needs no HIVE process, Python interpreter, network or NVIDIA runtime, and uses a new output file every time. Keep a verified copy and those exact binaries on the production side. Requalify after any binary change. Windows, a functioning disk and a trusted PowerShell are still dependencies. All three modes strip metadata and chapters. The [variable-rate trial](#d-ffmpeg-and-davinci-resolve-studio) lost source timecode. For timecode-dependent editing use the separate timed export and check the source against it.

Use a **healthy, trusted local copy**, one video stream with at least one audio stream, an existing C: or D: output folder and enough disk space. Inspect audio first. Review mode shares one explicitly chosen, zero-based audio track. PCM and HQX retain all audio and should remain private. Each example is independent. The review example deliberately selects track **1**, the second track of the supplied test pattern. Use the correct program index for real material.

```powershell
$Kit = 'D:/outputs/hx-parity-20261227/Rescue-Media.ps1'
if ((Get-FileHash -LiteralPath $Kit -Algorithm SHA256).Hash -ne 'CD89A48F6A0759CDB7F4AFCF0375175D97CF921E1487B67304C47C5C9FB4FD1B') {
    throw 'Recheck rescue helper integrity'
}
$Source = 'D:/outputs/hx-parity-20261227/camera-fixtures/high422.mp4'
$Folder = Read-Host 'Full path to an existing output folder with free space'
& $Kit -SourceCopy $Source -OutputFolder $Folder -Mode Review -ProgramTrack 1 -StartSeconds 1 -LengthSeconds 1
& $Kit -SourceCopy $Source -OutputFolder $Folder -Mode PCM
& $Kit -SourceCopy $Source -OutputFolder $Folder -Mode HQX
```

[Rehearsal and independent playback checks](D:/outputs/hx-parity-20261227/standalone-rescue.json) used a copy of a two-second H.264 10-bit 4:2:2 source and a Windows-only PATH. The one-second review decoded 30 frames and only the second tone. The 60-frame PCM version kept an identical video packet hash. The 60-frame DNxHR HQX version decoded as 10-bit 4:2:2. Both MOVs retained the two distinct tones in order. Three negative tests caught a missing file, an unspecified program track and an invalid track. The tool checks decodability and layout. Check duration, picture, color, lip sync, routing, privacy and final destination playback separately. It drops chapter and global metadata and does no color-managed HDR conversion. For damaged media use the recovery procedure above first.

### Four-input recording and review cut

I used [a CPU-only rehearsal](./four_input.py) to test the fallback against the number of sources on this desk. [Windows FFmpeg 9.0](D:/outputs/hx-parity-20261227/mix-windows-2.jsonl) used the standalone rescue helper. The [Debian 7.1.5 binary under WSL](D:/outputs/hx-parity-20261227/mix-debian-wsl-2.jsonl) came from the same FFmpeg archive as the booted image. Each bench generated its own source. These are FFmpeg tests, separate from the two-source OBS rehearsal. The one-second placeholder was programmed. No live switch, USB loss or real-time throughput was tested.

| Output on each bench | Picture at 1280 × 720, 30 fps | Sound |
|---|---|---|
| Generated MKV | 180 decoded frames. Two seconds with A, B, C and D visible, then a white substitute for B for one second, then A and B switched places for three seconds. | Stereo program plus five separate mono tracks. Both program channels contained D and E. |
| Private PCM MOV | Same sequence, all 180 frames and identical compressed video packet hash to the original on that bench. | Six tracks at 48 kHz, 24-bit PCM. All routes retained. |
| Review MP4 | 120 decoded frames from seconds 1 through 5, including the placeholder and the switch. | One AAC stereo track. The expected two signals were present on both channels. None of the three camera signals crossed the detector threshold. |

A and B represent the Brio positions, C the C922, D HDMI audio/video and E wireless audio. Only D and E were selected for the simulated program. That selection is a test assumption. Confirm the actual program track and monitor it end to end before sharing. [Both recorded results](D:/outputs/hx-parity-20261227/mix-verdict.json) passed 920 channel checks each, one per 100 ms of nominal duration per channel across all three files. The detector requires the intended signals above 10% of the largest of five test-tone amplitudes. It cannot exclude quieter leakage or verify sync with a speaker’s lips. [Negative controls](./four_controls.py) rejected seven layout or timing errors and 13 audio errors, including an extra microphone for a single interval.

**An apparent 21.3 ms mismatch came from the audio start.** In the first rehearsal, a one-second seek sometimes yielded fewer than 48,000 samples. The [final probe](./soak_probe.py) decodes a longer interval and checks a full 48,000 real samples per selected channel without inventing padding. A second rehearsal matched video but the unaligned PCM hashes differed. I reproduced the [cause on a fresh 12-second pair](D:/outputs/hx-parity-20261227/program-priming.json) with [the same sender](./priming_probe.py). Both containers held 564 AAC packets. The MKV’s first program packet at −0.021 s carried a 1,024-sample skip. MPEG-TS started at 0 without that instruction. Default decoding produced 576,512 versus 577,536 stereo sample frames. The shorter PCM matched the longer one byte-for-byte from offset 4,096 to the end. When both decoders included priming with `-flags2:a +skip_manual` the complete program hashes matched. The [12-second rehearsal](D:/outputs/hx-parity-20261227/windows-smoke.json) then matched 360 decoded pictures on each path. Its [30 deliberately changed copies](D:/outputs/hx-parity-20261227/windows-smoke-controls.json) were rejected.

**The first 30-minute CPU rehearsal passed the media checks and failed the combined check.** On 27 December from 14:55:10 to 15:25:10 UTC, Windows FFmpeg recorded 898,797,245 bytes at 1280×720 and 30 fps using four generated moving inputs. It wrote six audio tracks and sent the picture and stereo program alone through a local MPEG-TS pipe. The [record](D:/outputs/hx-parity-20261227/windows-half-hour-1.json) shows 54,000 pictures sent, received and replayed. The live and replay hashes matched for every reduced 160×90 RGB frame and the decoded stereo PCM including priming. I verified all four source markers at 1, 900 and 1,798 seconds and 210 short audio windows across the seven decoded channels. The largest gaps between progress advances were 3.047 s and 3.046 s. They measure reporting cadence, not frame pacing. The probe removed the temporary recording.

**T3 missed two consecutive samples while media continued.** The [independent evaluation](D:/outputs/hx-parity-20261227/windows-half-hour-1-review.json) shows 118 successful local page checks out of 120 during recording, plus a successful final check. At 14:57:10.653 and 14:57:25.489 UTC the expected process still owned the listener. The requests failed the page test in 4.000 and 4.031 s with a four-second HTTP timeout. Neither response code nor exception type was saved on this first run. The next sample succeeded at 14:57:40.474. Both progress traces advanced during each failed request. This identifies two failed observations. It does not establish a continuous outage or its cause. The [component scorer](./soak_explain.py) rejected 24 altered media records and six altered controller records while retaining exit 1 for the actual joint result.

I also [tested the instrumented probe](D:/outputs/hx-parity-20261227/windows-smoke-4.json) on a separate 12-second run with the same timeout, no retries and one request per sample. The [replay](D:/outputs/hx-parity-20261227/windows-smoke-4-review.json) verified 360 frames and rejected 33 changed copies. None of these Windows-only runs used the real cameras, OBS, a hardware encoder, a stream service or Resolve.

**The second 30-minute recording was complete, but the live timing check failed.** The [second run](D:/outputs/hx-parity-20261227/windows-half-hour-2.json), 15:28:23–15:58:26 UTC, preserved 54,000 sent, received and replayed frames, matching picture and stereo sample hashes, six tracks and all 210 audio windows. All 121 scheduled local T3 checks and the final check saw the expected owner and page. The slowest took 109 ms. The additional sample at 1,800.454 s came before the processes finished at 1,803.594 s. No request was retried.

The recorder’s preliminary flag was true because every successive progress report with new frames arrived within six seconds. The [independent review](D:/outputs/hx-parity-20261227/windows-half-hour-2-review.json) also checks elapsed seconds minus reported frames divided by 30. It retained the existing six-second absolute limit and returned **exit 1**. Sender progress lagged by up to 7.549 s across 35 late reports, receiver progress by 7.689 s across 37. The excursions fell between 234.25 and 270.985 s into the run. The first run’s worst offsets were 2.795 and 2.954 s. These samples can include reporting delay and do not measure a remote viewer’s latency. All 33 altered copies failed validation. **A complete file alone cannot qualify this machine for a live show.** Watch the receiving end and maintain a second path.

Use this as a reason to measure sync. **Do not trim 1,024 samples from camera media by default.** This offset belongs to this encoder and container pair. Inspect the first packets, verify a visible slate against audio, and check the end of each track separately. Use normal playback semantics for editing.

```bash
# An existing private working copy. Adapt the audio index to the program track.
: "${COPY:?Set the path to the private working copy}"
ffprobe -v error -select_streams a:0 -read_intervals '%+0.25' \
  -show_packets -show_streams -of json "$COPY"
```

**One frame mattered.** The [initial Debian test](D:/outputs/hx-parity-20261227/mix-seek-comparison.jsonl) at audit revision `abdea05cb6` used an input seek of one second and a four-second limit. Its source had 180 frames, with video starting at 0 and audio at −0.021 s. The cut delivered 119 frames and four seconds of audio. The last layout had 59 of 60 pictures. Two other trims each reported 120 in stream metadata but yielded 119 decoded images. Count the decoded output. Neither a zero exit code nor a nominal duration proves a complete cut.

**Working command for this fixed-rate Debian fixture.** With `$Copy` set to a copy of the known 30 fps, zero-video-start MKV and audio stream 0 independently identified as the program, the [frame trim](https://ffmpeg.org/ffmpeg-filters.html#trim) keeps frames 30–149. The [audio trim](https://ffmpeg.org/ffmpeg-filters.html#atrim) uses source time. Reinspect timestamps and sync before adapting this to another file. For variable frame rates or nonzero starts, select the cut by the actual source timeline and check the first and last frames. Do not impose this cadence on unknown footage.

```bash
ffmpeg -nostdin -n -v error -xerror -filter_threads 2 -threads 2 -copyts -i "$Copy" \
  -map 0:v:0 -map 0:a:0 -vf 'trim=start_frame=30:end_frame=150,settb=1/30,setpts=N' \
  -af 'atrim=start=1:end=5,asetpts=N/SR/TB' -r 30 -fps_mode cfr \
  -c:v libx264 -threads 2 -preset veryfast -crf 18 -pix_fmt yuv420p \
  -c:a aac -ar 48000 -b:a 192k -movflags +faststart "$TESTDIR/review-30.mp4"
ffprobe -v error -count_frames -show_entries stream=codec_type,codec_name,start_time,duration,nb_read_frames \
  -of json "$TESTDIR/review-30.mp4"
ffmpeg -nostdin -v error -xerror -threads 2 -i "$TESTDIR/review-30.mp4" -map 0:v:0 -map 0:a -f null -
```

**Repeat with generated data only.** Start in an empty, trusted D: lab directory. These commands use the reviewed helpers and pinned binaries at this audit's local paths. The Linux extraction checks the builder's signed package index and hashes. It needs the matching local package cache, unprivileged lab account and memory headroom. Each test disposes of its generated media.

```powershell
$Audit = 'D:/hive-work/hx-parity-1227/docs/creator-audit'
$Py = 'D:/Plans/hexGenieOS/runtime/python-no-build-s0-02-fix/Scripts/python.exe'
& $Py -IB "$Audit/four_controls.py"
if ($LASTEXITCODE) { throw 'Check routing controls' }
& $Py -IB "$Audit/four_input.py" windows
if ($LASTEXITCODE) { throw 'Windows review or PCM test failed' }
& $Py -IB "$Audit/interrupted_mix.py" windows
if ($LASTEXITCODE) { throw 'Interrupted Windows recording test failed' }
$WslAudit = '/mnt/d/hive-work/hx-parity-1227/docs/creator-audit'
wsl.exe --distribution hexgenie --user hexgenie --cd /home/hexgenie --exec /usr/bin/python3 -IB "$WslAudit/four_controls.py"
if ($LASTEXITCODE) { throw 'Linux controls failed' }
wsl.exe --distribution hexgenie --user hexgenie --cd /home/hexgenie --exec /usr/bin/python3 -IB "$WslAudit/four_input.py" debian-wsl
if ($LASTEXITCODE) { throw 'Debian review or PCM test failed' }
wsl.exe --distribution hexgenie --user hexgenie --cd /home/hexgenie --exec /usr/bin/python3 -IB "$WslAudit/interrupted_mix.py" debian-wsl
if ($LASTEXITCODE) { throw 'Interrupted Debian recording test failed' }
```

### Reach T3 without the HIVE desktop

**Check the page and the project, even with a valid listener.** A Windows controller [missed two adjacent local checks](D:/outputs/hx-parity-20261227/windows-half-hour-1-review.json) while the independent six-track recording and receiver continued. If T3 stops responding, leave the encoder alone and use the verified separate console or out-of-band path. Preserve the times and check the original project on recovery. The listener and the Windows icon cannot prove the server or provider can accept work.

**Phone check, 27 December UTC.** Ian confirmed the Google Pixel was connected. On the Windows controller, exactly one matching Android peer was online. At [03:17:26](D:/outputs/hx-parity-20261227/pixel-check-1.json) and [03:20:09](D:/outputs/hx-parity-20261227/pixel-check-2.json) that peer answered a Tailscale ping. I matched its tailnet address to one and then two established TCP sockets owned by the actual T3 executable on port 3773. Both local T3 page requests returned HTTP 200. This demonstrates live client transport. I did not collect credentials, infer a count of users from connections, test a cold login after a crash or establish that T3 could administer a network-isolated guest. A later read-only [T3 session-list check](D:/outputs/hx-parity-20261227/pixel-session.json) at 03:32 did not match a session by recorded tailnet address. Absence of that match does not invalidate the earlier TCP observations. It leaves session identity unproven. [T3 recorded a mobile message](D:/outputs/hx-parity-20261227/mobile-recovery.json) 16 seconds before the first network observation. A second mobile message at 08:06:24 UTC carried the provider-error screenshot and initiated the resumed run. That shows a working mobile workflow after the interruption. The later route and whether a fresh login occurred are unknown. Treat the Pixel as the client. Keep the controller outside HIVE.

**With Sway and HIVE down on `736929ee22`**, [three independent Windows checks](D:/outputs/hx-parity-20261227/refresh-controller.json) at 16:09:29, 16:09:55 and 16:10:07 UTC found the expected process and HTTP 200. At 16:09:29, I also read two items from the running T3 project with its existing client. No linked second machine appeared. The Pixel was online in all 13 in-window samples and all three separate checks, with no observed direct Pixel socket to the Windows listener in those samples. This leaves fresh remote authentication unverified. The two diagnostic reads 8.925 and 10.925 s after their respective observations correctly reported the missing compositor, window and renderer, and coordinator while boot health and the page flag still looked good.

**With Sway and HIVE down on the input revision**, [two standalone checks](D:/outputs/hx-parity-20261227/input-controller.json) at 14:43:29 and 14:43:49 UTC both returned the expected Windows executable and HTTP 200. At 14:43:48, T3 returned two items for the running project using the existing client, and its environment list contained no linked second machine. Only a sanitized count and outcome are saved. The Pixel was online in all ten complete Windows samples and both standalone checks, with zero direct sockets to the desktop in each. No test logged out the phone or re-paired it. Neither a VPN connection nor a request to the controller’s own address proves remote authentication.

**When T3 opens but the provider has stopped.** The [interruption record](D:/outputs/hx-parity-20261227/provider-interruption.json) and the supplied Pixel screenshot agree. At 05:31:48 UTC the provider exited with decimal `3221226505` (`0xC0000409`). Microsoft documents this as a [Windows fail-fast exception](https://learn.microsoft.com/en-us/cpp/intrinsics/fastfail). The code alone gives no specific cause. The last matching provider protocol entry in that window was at 05:30:50.736. Server traces available for this review began later. The selected Windows event IDs revealed no corresponding crash record. T3 also reported a server restart. The evidence does not assign that restart or the provider exit to HIVE, the phone or a particular hardware fault. After resumption at 08:06 UTC, the [controller recheck](D:/outputs/hx-parity-20261227/controller-after-restart.json) returned HTTP 200 with Tailscale online and no direct Pixel socket at the sample time.

1. Keep working encoders running. Mark the failed action, its last receipt and UTC time. Preserve the conversation and screenshot privately. Open a separate terminal on the independent controller. If the app is unreachable, use the tested SSH or physical console path.
2. Run the standalone controller check. Distinguish process, HTTP page, tailnet, authenticated workspace and an actual provider round trip. Check the target project before retrying. Read the protected controller logs in place. Traces can rotate quickly and may contain sensitive data. The examples below list metadata only.
3. Check the build's receipt, console footer, image identity and any surviving process before a retry. A cancelled client task can leave a working child or a partially written output. Preserve both. Never promote a partial disk or assume a job is safe to repeat. Resume using a new output directory with the same verified source and lock.
4. If the provider alone failed, first retry a harmless read-only request in the same project, for example reading the current branch and the last receipt. Compare the reply with the separate terminal. Reopen the original session and resume the missing work only when the result agrees. If this fails repeatedly, keep the independent shell available and collect a sanitized incident record for the controller maintainer. Restart a shared server only after checking other active work and securing another access method.

```powershell
$LogDir = Join-Path $HOME '.t3/userdata/logs'
$Since = (Get-Date).AddMinutes(-15)
Get-Date -Format o
Get-ChildItem -LiteralPath $LogDir -File | Sort-Object LastWriteTimeUtc -Descending |
    Select-Object -First 12 Name,Length,LastWriteTimeUtc
Get-ChildItem -LiteralPath (Join-Path $LogDir 'provider') -File |
    Where-Object LastWriteTime -ge $Since | Select-Object Length,LastWriteTimeUtc
foreach ($Log in 'Application','System') {
    Get-WinEvent -FilterHashtable @{LogName=$Log; StartTime=$Since; Id=1000,1001,1002,2004,41,6008,7031,7034,129,153} -ErrorAction SilentlyContinue |
        Select-Object TimeCreated,ProviderName,Id,LevelDisplayName
}
Get-Process -Name codex,wsl,ffmpeg,obs64 -ErrorAction SilentlyContinue |
    Select-Object ProcessName,Id,StartTime
git -C 'D:/hive-work/hx-parity-1227' status --short --branch
Get-Item -LiteralPath 'D:/hive-work/hx-parity-1227/receipts/HX-PARITY-1227.json' |
    Select-Object LastWriteTimeUtc,Length
```

**Pixel recovery sequence.** Open Tailscale on the Pixel, verify the intended tailnet and controller status, then foreground T3. Under **Settings → Environments**, select the existing controller and inspect the route. Prefer its approved Tailscale route during this test. [T3 can automatically change routes](https://github.com/pingdotgg/t3code/blob/v0.1.16/docs/user/remote-access.md). Disable Wi-Fi on the phone for the cellular test only if cellular data is available. Reopen a harmless project and read a new diagnostic from the controller with HIVE stopped. Note the time on both sides. Restore the phone’s previous network choice. Separately prove a fresh scoped login using a disposable client profile while retaining the working session. Keep codes, QR images and device identifiers private. If the phone is online but the page fails, use the local check below before changing anything.

**One read-only check with HIVE down.** Keep the [independent Windows controller check](D:/outputs/hx-parity-20261227/Check-Controller.ps1) on the management side. It needs Windows PowerShell 5.1 or later and the installed T3 desktop at its currently qualified path. It needs no HIVE checkout, Python runtime, WSL response or profile access. It queries services, verifies the listener’s executable path before requesting the local page, and reports only aggregate results. Adding `-CheckPixel` inspects existing sockets from the single matching peer. It sends no login request, changes no service and opens no listening port.

```powershell
$Check = 'D:/outputs/hx-parity-20261227/Check-Controller.ps1'
if ((Get-FileHash -LiteralPath $Check -Algorithm SHA256).Hash -ne 'EFE49E346DA7EFB9C895E85CCA17BB919BC00EF672FCE7EEFC0E32F2971FCC87') {
    throw 'Recheck controller helper integrity'
}
& $Check -CheckPixel
```

A local pass requires `ExpectedExecutablePath` and `T3PageHTTP200`. A mesh check requires `Running` and `TailscaleOnline=True`. For this direct Windows route look for `PixelMatch=One`, `PixelOnline=True` and a **positive** established count with the T3 client foregrounded. An idle phone may have zero connections. A reverse proxy or different client IP family may also change the observed path. Do a fresh project access test separately. `Authentication=NotTested` is intentional. A path match cannot authenticate an executable or a user. `AllIPv4Interfaces=True` flags the exposure review below.

The [helper rehearsal](D:/outputs/hx-parity-20261227/controller-helper.json) succeeded from a detached copy with only Windows directories on PATH. Four simulated negative controls covered a missing listener, another executable, ambiguous listeners and a service-query failure. All skipped the HTTP check. At 03:27 the Pixel still appeared online with zero established sockets, consistent with a [separate sampler](D:/outputs/hx-parity-20261227/pixel-idle.json). This is why mesh presence alone is insufficient.

**Today’s Windows host.** Run locally from Windows PowerShell or through an already-authorized administration session. Keep an existing working session open. The CLI launcher on this computer is outside the normal PATH. The first block checks status without restarting T3, WSL or Tailscale. Keep diagnostic output local. The T3 CLI can perform normal housekeeping on its own data when launched.

```powershell
$T3 = "$env:USERPROFILE/.t3/bin/t3.cmd"
$TS = "$env:ProgramFiles/Tailscale/tailscale.exe"
Get-Service -Name Tailscale,sshd,WslService
Get-NetTCPConnection -State Listen -LocalPort 3773 | Select-Object LocalAddress,LocalPort,OwningProcess
& $T3 --version
& $T3 service status
& $TS status
& $TS serve status
curl.exe --noproxy '*' --max-time 5 -fsS -o NUL -w '%{http_code}\n' http://127.0.0.1:3773/
& 'D:/Plans/hexGenieOS/runtime/python-no-build-s0-02-fix/Scripts/python.exe' -IB 'D:/hive-work/hx-parity-1227/docs/creator-audit/host_probe.py'
```

**Current exposure.** The [Windows firewall check](D:/outputs/hx-parity-20261227/windows-t3-firewall.json) found an enabled inbound TCP allow rule for this T3 executable on [Private and Public profiles](https://learn.microsoft.com/en-us/windows/win32/api/icftypes/ne-icftypes-net_fw_profile_type2), all interface types, any local port and any remote address. All profiles had default inbound blocking. The check used the [Windows Firewall policy API](https://learn.microsoft.com/en-us/windows/win32/api/netfw/nn-netfw-inetfwrule) at normal privilege after the NetSecurity port-filter query denied access. Rule inspection cannot establish effective public reachability or a login. This is broader than a tailnet-only design. **Keep the current session until a second path is proven.** Then, in a maintenance window, bind the replacement server to loopback, disable desktop network sharing where applicable, narrow the existing application rule, and repeat the allowed-peer and denied-peer tests. No firewall or sharing setting was changed here.

**Independent access path.** For a new controller, use section 2A. It runs T3 as a non-root Linux user service with lingering, separately from the HIVE build, guest user, display, data and restart policy. Tailscale and conventional OpenSSH run as independent system services. Use [tailnet grants](https://tailscale.com/docs/features/access-control/grants) for the designated identity and only the needed service. Keep a tested local console, offline recovery data and a backup administrator key in a separate safe place. If using [Tailscale SSH](https://tailscale.com/docs/features/tailscale-ssh) instead, configure its additional SSH policy first.

**From a second authorized tailnet machine**, verify the SSH host key by an independent channel first. Replace the example names and use an account authorized to inspect the controller. Start with a read-only test project, with no provider credentials or private files. These are OpenSSH commands for a Bash client.

```bash
CONTROL_HOST=creator-control
CONTROL_USER=operator
tailscale ping --c 3 "$CONTROL_HOST"
ssh -o StrictHostKeyChecking=yes -o BatchMode=yes -o ConnectTimeout=8 "$CONTROL_USER@$CONTROL_HOST" \
  'systemctl --user is-active t3code.service && "$HOME/.local/bin/t3" service status'
ssh -o StrictHostKeyChecking=yes -o ExitOnForwardFailure=yes -o ServerAliveInterval=15 \
  -N -L 127.0.0.1:13773:127.0.0.1:3773 "$CONTROL_USER@$CONTROL_HOST"
# From another terminal on the client, while the tunnel is open
curl --noproxy '*' --max-time 5 -fsS -o /dev/null -w '%{http_code}\n' http://127.0.0.1:13773/
```

For the **existing Windows host** use its authorized Windows SSH account and confirmed tailnet name for the tunnel. Skip the Linux service command. Windows OpenSSH being in the Running state does not establish authorized key access. [OpenSSH host checks](https://man.openbsd.org/ssh_config.5) and [Tailscale CLI](https://tailscale.com/docs/reference/tailscale-cli) are separate layers.

The HTTP page only checks the listener. To prove remote T3, pair the client privately, reopen a harmless project, query its thread list and view a redacted diagnostic. On a dedicated controller with MagicDNS, tailnet HTTPS, approved Serve operator rights and an **unused** port, the optional direct HTTPS path below replaces a tunnel for the paired client. Allow that port only to the designated identity. This path publishes a tailnet-only reverse proxy and issues a temporary pairing credential. Never run it as a passive health check. Never paste its link or QR into a ticket or log. No Funnel, public port forward or wildcard LAN listener is required. [T3 remote access](https://github.com/pingdotgg/t3code/blob/v0.1.16/docs/user/remote-access.md) · [Tailscale Serve](https://tailscale.com/docs/reference/tailscale-cli/serve)

```bash
# Dedicated management host only. Inspect for conflicts before provision.
tailscale serve status
t3 pair --tailscale --tailscale-serve-port 9443 --ttl 5m \
  --scope orchestration:read --scope diagnostics:read
tailscale serve status
```

Test after closing the GUI, signing out of the desktop, restarting HIVE, isolating Sway on a test copy, and rebooting the controller. Require a new authorized login from the real second device each time and denial from a designated unauthorized test identity. Check that the read-only pairing cannot modify files. Revoke the test session and remove **only the newly created** Serve route if it was temporary. The five-minute limit is for pairing. It does not revoke a session that has already paired. Patch work needs separate authorization and a working management route to the OS.

**Read a private trial from an independent terminal.** For a running exercise, the [status reader](./trial_status.py) uses only the local JSONL written by the controller and hashes of the trial scripts. It neither enters the guest nor sends a command to it. The log and script directory must be trusted. An existing accepted T3 terminal or a separate PowerShell window can read them. Use the exact path of the active log on the controller. Supply the pins from the verified build, never from the file being diagnosed.

```powershell
$Py = 'D:/Plans/hexGenieOS/runtime/python-no-build-s0-02-fix/Scripts/python.exe'
$Audit = 'D:/hive-work/hx-parity-1227/docs/creator-audit'
$Slot = 'os-first-speech-736929ee22-01'
$Commit = '736929ee22f4ce1f1edb6d9826e8c0c024e5a602'
$RawSHA = '686d142b2282566fb9e5f2b594156ebeef3fdfcd57de38f4c08d3de25e6b2bdd'
if (-not $env:HX_LIVE_TRIAL) { throw 'Set HX_LIVE_TRIAL to the full path of the active private creator-trial.jsonl' }
$ActiveLog = (Resolve-Path -LiteralPath $env:HX_LIVE_TRIAL -ErrorAction Stop).Path
& $Py -IB "$Audit/trial_status.py" $ActiveLog $Commit $RawSHA $Slot
$Status = $LASTEXITCODE
if ($Status -eq 2) { throw 'No usable recent observation. Check time, pins and writer. Keep the fallback active' }
if ($Status -eq 1) { Write-Warning 'Inspect missing components. Keep the program feed separate' }
if ($Status -ne 0 -and $Status -ne 1) { throw 'Diagnostic reader failed' }
```

Exit 0 means the last snapshot had the expected process, window, renderer, page flag and authenticated coordinator response. Confirm a real page interaction separately. Exit 1 identifies missing signals. Exit 2 refuses an ended trial, a partial write, evidence older than 45 seconds or an unverifiable sample. A missing window count means the compositor was unavailable to query. The [18 negative checks on the input revision](D:/outputs/hx-parity-20261227/input-status-controls.json) included stale and future times, a different disk, a missing stage and a failed reply. For a completed log, `--replay down` explicitly labels an archived observation. No live mode exists for a normal uninstrumented guest.

On `736929ee22`, I [captured eight live samples](D:/outputs/hx-parity-20261227/refresh-live-status.json) between 0.332 and 1.193 seconds after the respective observations arrived. Each matched the exact log prefix and the corresponding archived state. The reader correctly distinguished a healthy renderer restart, the missing kiosk under a positive page flag, a replacement desktop still loading, a healthy coordinator restart and the simultaneous outage. The final restored record and guest completion arrived close together. The reader refused a live result after completion. The [nine-stage replay](D:/outputs/hx-parity-20261227/refresh-status-controls.json) found one window and a responsive coordinator but a page still loading at restoration. Do not assume an exit-0 system service proves a working desktop.

**If T3 itself is down** on the independent Linux controller, use SSH or the local console. Capture its status before restarting it. Do not start a second writer against an active profile. The last command uses fresh disposable state for an emergency server and a separate port.

```bash
export PATH="$HOME/.local/bin:$PATH"
loginctl show-user "$(id -un)" -p Linger -p State
systemctl --user status t3code.service --no-pager
journalctl --user -b -u t3code.service --no-pager -n 100
systemctl is-active ssh tailscaled
ss -ltnp 'sport = :3773'
df -h "$HOME"
t3 service status
# After preserving logs, restart only a failed test controller, then verify the project again.
t3 service restart
t3 service status
# Alternate foreground rescue when the user service cannot run
test -z "$(ss -ltnH 'sport = :13774')"
emergency="$(mktemp -d "$HOME/t3-rescue.XXXXXXXX")"
mkdir "$emergency/read-only-review"
t3 serve --host 127.0.0.1 --port 13774 --base-dir "$emergency/state" \
  --no-browser "$emergency/read-only-review"
```

When the user bus is unavailable, skip service commands. Use the foreground option only if the host remains healthy. For that port change the tunnel destination to `127.0.0.1:13774`. The empty rescue project does not recover the original session database or grant access to a guest. On a full host crash use the other controller or physical console.

### Inspect HIVE and recover the OS

**Access boundary.** T3 can inspect the source and evidence available to its host. The proof VM has no NIC or host mount. A T3 session on Windows has no credentials for the guest serial login prompt. Today use the saved proof evidence on the host. A future physical installation needs an authenticated local maintenance console or a separately approved management interface outside Sway and HIVE. Keep its credentials out of the kiosk. If there is no trusted console, use tested rescue media and preserve the disk. There is no default password prescription here.

1. **If Sway still works**, use **Super+Escape** at a native seat. In a Windows viewer, use its explicit **STOP** button, then verify the guest independently. Windows key handling can differ. Use the media Stop key only after verifying that the keyboard actually sends **XF86Stop**. Use **Super+Z** once to request a WebView reload only if the kiosk host process still exists. The [reload helper](../../os-image/debian13_desktop/rootfs_overlay/usr/libexec/hexgenie/kiosk-reload.sh) writes a request flag. It cannot start a missing process. The [STOP helper](../../os-image/debian13_desktop/rootfs_overlay/usr/libexec/hexgenie/hardware-stop.sh) attempts a disk marker and a separate coordinator message. Move the program feed away from HIVE immediately. Verify both the marker and coordinator, and check the job list from a trusted console. The original dialog can keep the old controls and text in focus. If responsive, press **Escape** to dismiss it without submitting, then **Super+Space** in private to check STOP. If the indicators disagree, leave work paused and use the independent route. If Sway has exited, its bindings cannot run. Do not delete `/var/lib/hexgenie/STOP`, replay approvals or auto-resume cancelled jobs. Use the authorized Review STOP flow after recovery.

   The [proof keyboard](../../os-image/debian13_desktop/guest/h1a_kiosk_gates.py) gives its virtual key code 128 the `XF86Stop` symbol explicitly. A physical key can map to `Cancel` or another symbol. On a disposable desktop, check [the actual Sway input layout](https://manpages.debian.org/trixie/sway/sway-input.5.en.html). In a test session without a shortcut consuming the event, run [wev](https://manpages.debian.org/trixie/wev/wev.1.en.html) as `wev -f wl_keyboard:key` in a blank session, focus its window, and press only the intended test key. Close the tool without saving keyboard data. Then use [the deployed bindings](https://manpages.debian.org/trixie/sway/sway.5.en.html) on a disposable HIVE boot and check both the file and coordinator. A captured key symbol, an IPC call to the handler and an end-to-end test of the physical key prove different things.
2. **Collect evidence before reboot.** From Windows or a T3 terminal on the host, the following reads only the named slot. Confirm the build label and hashes in the first section before using evidence. Never attach raw logs, tokens, pairing URLs, private project names or source media to public reports. Both replay commands passed against the recovery revision. You can add `--firmware uefi` or `--firmware bios` to both full replay commands to investigate a specific failure. Require both modes before approving a candidate.

```powershell
$Audit = 'D:/hive-work/hx-parity-1227/docs/creator-audit'
$Py = 'D:/Plans/hexGenieOS/runtime/python-no-build-s0-02-fix/Scripts/python.exe'
$Slot = 'os-first-speech-736929ee22-01'
$Commit = '736929ee22f4ce1f1edb6d9826e8c0c024e5a602'
$Proof = "D:/Plans/hexGenieOS/runtime/debian13-focus6/focus19/proofs/$Slot"
$Capture = "D:/outputs/hive-os-first-20261226/os-path/proof-$Slot"
Get-ChildItem -LiteralPath $Proof | Select-Object Name,Length,LastWriteTimeUtc
& $Py -IB "$Audit/proof_review.py" $Proof $Commit --capture $Capture --build-only
if ($LASTEXITCODE -ne 0) { throw 'Untrusted or absent builder evidence' }
# After both firmware trials have completed, run both checks even if one set of gates failed
& $Py -IB "$Audit/proof_review.py" $Proof $Commit --capture $Capture
$FirmwareResult = $LASTEXITCODE
& $Py -IB "$Audit/creation_receipts.py" $Proof $Commit --capture $Capture
$FilesResult = $LASTEXITCODE
if ($FirmwareResult -ne 0 -or $FilesResult -ne 0) { throw 'Review failed or missing firmware and creator evidence' }
```

3. **Only inside an authorized maintenance shell**, check boot identity, mounts, journal, actual socket health, a visible window and sound service state. The following assumes privileged read access to service state on the installed OS. A missing command or a locked account is itself a diagnostic gap. The proof’s temporary test unit supplies no operator access. Do not run `healthcheck.py` as a command. Its entry point can mark a slot good or trigger a reboot.

```bash
date -u
cat /proc/cmdline
findmnt -n -o TARGET,SOURCE,FSTYPE,OPTIONS /
findmnt -n -o TARGET,SOURCE,FSTYPE,OPTIONS /var/lib/hexgenie
findmnt -n -o TARGET,SOURCE,FSTYPE,OPTIONS /var/log
df -h / /boot /var/lib/hexgenie /tmp
df -i /var/lib/hexgenie
rauc status --detailed
grub-editenv /boot/grub/grubenv list
systemctl --failed --no-pager
systemctl show hexgenie-sway.service hexgenie-coordinator.service hexgenie-healthcheck.service \
  -p Id -p ActiveState -p SubState -p Result -p MainPID -p NRestarts
journalctl --list-boots --no-pager
journalctl -b -u hexgenie-coordinator -u hexgenie-sway -u hexgenie-healthcheck \
  -u hexgenie-host-policy -u rauc --no-pager -n 200
journalctl -b -k --no-pager | grep -Ei 'oom|apparmor|denied|xid|nvrm|drm|I/O error|usb|v4l'
test -e /var/lib/hexgenie/STOP && printf '%s\n' 'STOP is latched'
test -S /run/hexgenie/coordinator.sock && printf '%s\n' 'Coordinator socket exists'
python3 -IB - <<'PY'
import json, runpy, time
from pathlib import Path
try:
    p = Path("/run/hexgenie/kiosk-state.json")
    row = json.loads(p.read_bytes())
    print("last_kiosk_state", {k:row.get(k) for k in ("live","loaded","generation","crashes","recovering")})
    print("last_kiosk_state_age_seconds", round(time.time()-p.stat().st_mtime,1))
except (OSError, ValueError, TypeError, AttributeError):
    print("kiosk_state_unavailable")
h = runpy.run_path("/usr/libexec/hexgenie/healthcheck.py")
print("tcp_listeners", h["tcp_listeners"]())
try:
    ok = h["coordinator_health"]()
except Exception as exc:
    print("health_request_failed", type(exc).__name__)
    ok = False
print("authenticated_health", bool(ok))
raise SystemExit(0 if ok else 1)
PY
swaymsg -s /run/hexgenie/sway-ipc.sock -t get_version
swaymsg -s /run/hexgenie/sway-ipc.sock -r -t get_tree | python3 -IB -c '
import json,sys
def count(n):
    return int(bool(n.get("app_id") or n.get("window"))) + sum(
        count(c) for k in ("nodes","floating_nodes") for c in n.get(k,[]))
print("mapped_clients",count(json.load(sys.stdin)))'
ps -C sway,WebKitWebProcess,pipewire,wireplumber,pipewire-pulse -o pid,comm
python3 -IB - <<'PY'
import os
from pathlib import Path
kiosk = b"/usr/libexec/hexgenie/hexgenie-kiosk.py"
seen = []
for proc in Path("/proc").glob("[0-9]*"):
    try:
        if Path(os.readlink(proc/"exe")).name.startswith("python") and kiosk in (proc/"cmdline").read_bytes().split(b"\0"):
            seen.append(int(proc.name))
    except OSError:
        continue
print("kiosk_processes",seen)
PY
```

Record time, active slot, failure symptoms and last known-good versions privately. `/var/log` is tmpfs in the [mount table](../../os-image/debian13_desktop/rootfs_overlay/etc/fstab). A previous boot’s journal may be unavailable. Preserve a redacted excerpt on separate approved storage first. A bound Unix socket alone can be stale. **This proof returned active boot health while both runtime services were stopped.** It also reported a live and loaded kiosk with no process or mapped window. Treat the boot unit and the last JSON record as history. Look for a mapped client, an actual renderer and an increasing generation after a reload. Check the screen in person when possible. Recheck a harmless project reopen, live input, STOP and independent control after each intervention.

4. **Restart the smallest failed component**, after isolating the fault and confirming no active capture or dependent job. Use just the block for the failed component. On the present proof they require the instrumented disposable overlay or preauthorized maintenance access.

   The [recovery revision](D:/outputs/hx-parity-20261227/refresh-repair.json) reached a loaded kiosk in 5.789 s after a Sway restart and completed a separate coordinator restart in 6.650 s while preserving the desktop (healthy 20.061 s later). The [input revision](D:/outputs/hx-parity-20261227/input-repair.json) reached a loaded kiosk in 6.458 s after a Sway restart. A separate coordinator restart took 7.180 s and left the desktop intact. The [corrective drill](D:/outputs/hx-parity-20261227/corrected-repair.json) reached a loaded kiosk in 7.737 s and completed a separate coordinator restart in 5.779 s. The [earlier trial](D:/outputs/hx-parity-20261227/desktop-repair.json) measured a loaded kiosk 6.371 s after the Sway restart. Restarting just the coordinator took 8.411 s and left the session intact. All four preserved STOP at each observation. These timings are individual observations. Allow more time for production recovery. Repeat step 3 after any restart. Require a real kiosk PID, window, WebKit process, loaded page, responding coordinator, working input and known STOP status before resuming.

```bash
# Coordinator failure, after preserving job state and confirming STOP
systemctl restart hexgenie-coordinator.service
systemctl is-active hexgenie-coordinator.service
```

```bash
# Session loss only. This closes GUI clients, interrupts audio and can invalidate capture grants.
systemctl restart hexgenie-sway.service
systemctl is-active hexgenie-sway.service
```

5. **Recover a bad system update.** First let the normal [GRUB attempt logic](../../os-image/debian13_desktop/rootfs_overlay/boot/grub/grub.cfg) and health gate handle the failed trial. [RAUC maps](../../os-image/debian13_desktop/rootfs_overlay/etc/rauc/system.conf) `rootfs.0` to A and `rootfs.1` to B. Require independent proof of a usable recovery system before selecting an initial B slot. The injected B image in the test is faulty by design. If neither slot is eligible, the current GRUB logic retries A. Do not allow repeated failure loops to consume the only recoverable copy.
6. **Manual fallback only with a known-good populated destination.** Preserve a consistent backup of shared state and media while writes are quiesced. Verify the intended image digest, compatibility of the current data schema, signatures, known-good history, trusted power and functioning rescue path. Check `rauc status --detailed` and `grub-editenv` again. The following example is for a failed B with a previously validated A. If the direction is reversed, `rootfs.1` is acceptable only after its own independent successful validation. Never mark a suspect slot good. [RAUC 1.13 commands](https://rauc.readthedocs.io/en/v1.13/using.html)

```bash
# Maintenance only. This guard requires the running slot to be B.
set -eu
grep -Fxq 'rauc.slot=B' < <(tr ' ' '\n' < /proc/cmdline)
rauc status mark-active rootfs.0
rauc status --detailed
grub-editenv /boot/grub/grubenv list
```

Only after confirming A is selected and the backup can be restored, run `systemctl reboot` from that maintenance console. A root-slot switch does not revert the shared `/boot`, mutable HIVE state, external media or user databases. Restore a compatible **copy** of state if necessary. On an unbootable machine, use independently validated rescue media with a trusted keyboard/display or authorized console. Identify volumes by labels and inspect read-only. Preserve an image before repair. No tested consumer rescue or bare-metal reinstall path is delivered by this proof.

### Patch and requalify without touching production

Use a new worktree based on the incident commit and preserve the live branch. Compare against the newer integration branch before proposing a fix. Keep the recorded HIVE source revision and City input available. Changing either creates a different candidate. These commands describe the reviewed recovery process. No integration, release signing, publishing or physical boot operation was performed.

```powershell
$Repo = 'D:/hive-work/hx-os-first-1226'
$Commit = '736929ee22f4ce1f1edb6d9826e8c0c024e5a602'
$Tag = (Get-Date).ToUniversalTime().ToString('yyyyMMddHHmmss')
$Fix = "D:/hive-work/hx-recover-$Tag"
git -C $Repo show --no-patch --format='%H %s' $Commit
git -C D:/Repos/hive-ai rev-parse HEAD
git -C $Repo worktree add -b "hx/recover-$Tag" $Fix $Commit
if ($LASTEXITCODE -ne 0) { throw 'No recovery worktree' }
Set-Location -LiteralPath $Fix
git status --short --branch
# Apply a reviewed fix in this tree, then regenerate and check its kiosk artifacts.
# For an exact replay with no changes, compare the generated room to the builder's recorded hash.
$env:CITY_ROOT = 'D:/hive-work/city-pin-b42edd3'
Push-Location -LiteralPath "$Fix/scaffold/interface/genesis"
try {
    node build.mjs
    if ($LASTEXITCODE) { throw 'Flat page build' }
    node build.mjs --spatial
    if ($LASTEXITCODE) { throw 'Room build' }
    node build.mjs --check
    if ($LASTEXITCODE) { throw 'Flat page drift' }
    node build.mjs --spatial --check
    if ($LASTEXITCODE) { throw 'Room drift' }
} finally { Pop-Location }
$env:HX_ROOM_HTML = "$Fix/scaffold/interface/genesis/Pantheon.local.html"
$env:HX_SCULTA_CACHE = 'D:/outputs/hive-os-first-20261226/work/sculta-audit'
$env:PYTEST_DISABLE_PLUGIN_AUTOLOAD = '1'
$env:OTEL_SDK_DISABLED = 'true'
& 'D:/Plans/hexGenieOS/runtime/python/Scripts/python.exe' -IB -m pytest -vv -rs --tb=short -p no:cacheprovider os-image/debian13_desktop/test_kvm_slot.py os-image/debian13_desktop/test_kiosk_lifecycle.py os-image/debian13_desktop/test_kiosk_fallback.py os-image/debian13_desktop/test_native_recovery.py os-image/debian13_desktop/test_native_stop_refresh.py os-image/debian13_desktop/test_native_intent.py os-image/debian13_desktop/test_creation_proof.py os-image/debian13_desktop/test_room_asset_audit.py scaffold/coordinator/test_spoken_settings.py scaffold/capabilities/test_gtk_desktop.py scaffold/capabilities/test_permission_runtime.py
if ($LASTEXITCODE) { throw 'Investigate failed tests' }
node --test scaffold/interface/genesis/spatial/world.test.mjs scaffold/interface/genesis/spatial/breath-budget.test.mjs scaffold/interface/genesis/speech-input.test.mjs
if ($LASTEXITCODE) { throw 'Investigate interface failures' }
git diff --check
git status --short
```

Review every skip. Recheck the room pin and commit the reviewed change and any required regenerated input in the recovery branch. The builder reads some payloads from Git HEAD. An uncommitted change can disappear from a seemingly successful image. Use the [isolated build procedure](D:/outputs/hive-os-first-20261226/os-path/BUILD-AND-BOOT.md) with the **new** source branch, SHA, fresh slot and correct pinned room. Use a clean Linux checkout of that commit, never the active Windows worktree, for the following phase. Run one image operation at a time. Budget the sparse disk, artifact disk and overlays before starting.

```bash
# Dedicated hexgenie WSL account, at the root of the clean Linux checkout
(
set -euo pipefail
test "$(id -un)" = hexgenie
test "$WSL_DISTRO_NAME" = hexgenie
test -r /dev/kvm
test -w /dev/kvm
lock="$HOME/.hx-os-first-1226-proof.flock"
test -f "$lock"
test ! -L "$lock"
test -O "$lock"
exec 9<"$lock"
flock --nonblock --exclusive 9 || { echo "Proof job already active" >&2; exit 1; }
running="$(ps -e -o comm=)"
if grep -q '^qemu-system' <<<"$running"; then echo "Other VM active" >&2; exit 1; fi
: "${EXPECTED_SHA:?Set reviewed recovery commit}"
: "${HX_ROOM_HTML:?Set absolute WSL path of the reviewed Pantheon.local.html}"
test "$(git rev-parse HEAD)" = "$EXPECTED_SHA"
test -z "$(git status --porcelain)"
test -f "$HX_ROOM_HTML"
export HX_ROOM_HTML
export HX_LOCAL_TOOLS=resources-speech
export HX_LOCAL_DEBS=/mnt/d/outputs/hive-os-first-20261226/os-path/proposed-debs
export HX_SCULTA_CACHE=/mnt/d/outputs/hive-os-first-20261226/work/sculta-audit
export HX_BUILD_SLOT="repair-${EXPECTED_SHA:0:10}-$(date -u +%Y%m%d%H%M%S)"
export HX_VARIANT="repair-$EXPECTED_SHA"
export PYTHONDONTWRITEBYTECODE=1
test ! -e "$HOME/hx-isolated-$HX_BUILD_SLOT"
test ! -e "/mnt/d/Plans/hexGenieOS/runtime/debian13-focus6/focus19/proofs/$HX_BUILD_SLOT"
df -h /mnt/c /mnt/d /home
out="/mnt/d/outputs/$HX_BUILD_SLOT"
printf 'Record the slot %s and capture directory %s before continuing\n' "$HX_BUILD_SLOT" "$out"
mkdir -m 700 "$out"
export TMPDIR="$out" TMP="$out" TEMP="$out"
cd os-image/debian13_desktop
python3 -B trixie_pins.py verify | tee "$out/pins.log"
python3 -B image_audit.py --out "$out/sbom.json" | tee "$out/audit.log"
python3 -IB -c 'import json,sys; sys.exit(json.load(open(sys.argv[1]))["pass"] is not True)' "$out/audit.log"
python3 -B disk_builder.py build | tee "$out/build.log"
work="$HOME/hx-isolated-$HX_BUILD_SLOT"
reports="/mnt/d/Plans/hexGenieOS/runtime/debian13-focus6/focus19/proofs/$HX_BUILD_SLOT"
cp "$work/build-result.json" "$work/build-console.log" "$out/"
cmp "$out/build-result.json" "$reports/focus6-build-result.json"
python3 -B kvm_runner.py | tee "$out/bios.log"
cp "$reports"/focus6-kvm-evidence.json "$reports"/focus6-boot?-console.log "$out/"
python3 -B kvm_runner.py --uefi | tee "$out/uefi.log"
cp "$reports"/focus19-uefi-kvm-evidence.json "$reports"/focus19-uefi-boot?-console.log "$out/"
)
```

The subshell stops at the first failed stage and releases its lock. A nonzero BIOS exit should leave its own records in the named proof folder. Check the saved source, console digests, free space and unchanged backing file before running a missing UEFI test under the same lock. Reuse the matching build slot for that test only. Do not repeat a completed install, reuse a failure directory for a replacement disk or continue after a backing mismatch. The diagnostic examples in this report use the captured proof directory. For a new repair, set `$Capture` to the Windows path of the freshly created `$out`, and update the slot, commit, and expected RAW digest together.

Use [the private variant rules](../../os-image/debian13_desktop/LOCAL_TOOLS.md) above only for the approved speech proof. Resolve any scanner failure with a reviewed source correction and rescan. Never bypass it. Archive the builder receipt, both firmware reports, serial hashes and before/after RAW hashes. Require A healthy → bad B rejected → A healthy, wrong-key rejection, intact state, usable kiosk and repeatable independent access. Rerun the creator drills. A separate product candidate requires a fresh slot, removal of the private speech option and all proof-only components, reviewed release keys and product tests.

For an **approved production update** use only a matching release-signed bundle. The [GRUB configuration](../../os-image/debian13_desktop/rootfs_overlay/boot/grub/grub.cfg) names versioned kernel and initrd files for both slots. Validate the boot entries when updating the kernel. The following is a future maintenance command sequence, never for the development bundle or the injected bad slot.

```bash
: "${BUNDLE:?Set the verified release bundle path}"
rauc status --detailed
rauc info --keyring=/etc/rauc/keyring.pem "$BUNDLE"
# Separately verify the recorded digest, inactive destination, backup, rollback and release approval.
rauc install "$BUNDLE"
rauc status --detailed
```

If installation succeeded, inspect the selected boot slot, then use `systemctl reboot` in the maintenance window. Recheck the new boot state, HIVE data, access and creator tests before trusting the update.

### Acceptance criteria for a daily-driver decision

These are proposed test thresholds for this studio. They are not measurements already obtained.

- [ ] Cold-boot the actual machine twice into the candidate and recover to a known-good compatible slot without losing a project. Repeat after one driver/kernel update. Verify stable Wi-Fi/Ethernet, sound, sleep/resume, the C922, both Brio positions, Elgato and Wireless ME. Check both display connections. Verify the exact typed request and both STOP signals on the actual keyboard, including after sleep and reconnect. If a media key is unavailable, mark it unsupported and prove the alternative. Repeat with a harmless open draft. Require both STOP signals, a cleared or closed field by the 4 s sample and no stale content, approval or duplicate task after reopening, reload and restart.
- [ ] Run a **30-minute** private rehearsal at the real scene resolution and FPS. Record all four video inputs, verify both Brio assignments and the isolated tracks, switch layouts, test an actual receiving virtual camera and a private local stream sink with no public keys. Check OBS rendering, encoding and network drops separately, validate motion and end-to-end lip sync at start and finish. Reject black sources, missing tracks, sustained lag or repeated reconnects.
- [ ] While that rehearsal runs on independent production hardware, fail the HIVE media task, kiosk, compositor and coordinator one at a time on the disposable target. Require continuing program output and new authenticated T3 access from both the desk and a second tailnet machine. Verify log access and a rollback without using the failed desktop.
- [ ] Restore a Resolve archive into a fresh library, edit actual H.264/HEVC camera originals and test PCM fallback, render and decode the result. Complete a separate FFmpeg or Kdenlive cut with HIVE unavailable. Demonstrate that a broken driver or host can be handled by the second machine.
- [ ] Run the remaining staged tool checks, including GPU inference, speech accuracy, Unity build, vault reopen and a private draft after Postiz restart. Promote only after fixing the critical items or recording an explicitly accepted external substitute.

## 4. Reproduction and evidence

**Audit worktree.** Local branch `hx/parity-1227` in [the dedicated audit checkout](D:/hive-work/hx-parity-1227/docs/creator-audit/). The tools sit outside the guest build and import only reviewed helpers where needed. [Evidence directory](D:/outputs/hx-parity-20261227/) · [Integrity manifest](D:/outputs/hx-parity-20261227/SHA256SUMS). Hashes detect a mismatch against this capture. They do not establish a release signature.

**Verify the local set before relying on it.** Keep the SHA-256 of the manifest independently, for example in the handoff on a second device. Set `HX_AUDIT_MANIFEST_SHA256` to that trusted value. This read-only check needs the original Windows paths and the audit checkout at the recorded revision. A missing checkout can prevent full verification during an outage. The offline card also carries checks for its two independent helpers.

```powershell
$Manifest = 'D:/outputs/hx-parity-20261227/SHA256SUMS'
$Expected = $env:HX_AUDIT_MANIFEST_SHA256
if ($Expected -notmatch '^[a-fA-F0-9]{64}$' -or
    (Get-FileHash -LiteralPath $Manifest -Algorithm SHA256 -ErrorAction Stop).Hash -ne $Expected) {
    throw 'Missing trusted digest or changed manifest'
}
$Count = 0
foreach ($Line in [IO.File]::ReadAllLines($Manifest)) {
    if ($Line -cnotmatch '^([0-9a-f]{64})  (D:/(?:outputs/hx-parity-20261227|hive-work/hx-parity-1227/docs/creator-audit)/.+)$') {
        throw 'Unexpected manifest entry'
    }
    $Digest,$Item = $Matches[1],$Matches[2]
    if ([IO.Path]::GetFullPath($Item).Replace('\','/') -cne $Item -or
        (Get-FileHash -LiteralPath $Item -Algorithm SHA256 -ErrorAction Stop).Hash -ne $Digest) {
        throw "Check the audit copy of $Item"
    }
    $Count++
}
if ($Count -eq 0) { throw 'Empty manifest' }
"Matched $Count files"
```

### Build and source checks

- **Recovery revision and package identity.** I compared [the new private disk](D:/outputs/hx-parity-20261227/refresh.json) and [the package inventory](D:/outputs/hx-parity-20261227/refresh-inputs.json) with the lock, source commit, image metadata and prior revision. The 14,854 MiB proof has 1,947 payload files plus 17 proof fixtures. All 770 packages configured. All 659 archives totaling 414,582,408 bytes agree with the prior private set, including FFmpeg `7:7.1.5-0+deb13u1`. Its new room SHA-256 `793f14994fed493054f0653ae8a0093966684ba4d0bb9790596d76bf06145edc` matches both the current source pin and the tested file. The earlier staged diagnostic has a different room and two different dialog files. Its kiosk host and coordinator server still match. The scanner’s local pass leaves the redistribution hold intact.
- **Source at `736929ee22`.** I checked all nine paths changed since `06e33c90fb`. [Windows tests](D:/outputs/hx-parity-20261227/refresh-source-2.json) passed 249 Python and 31 interface cases, including 12 STOP refresh checks and 77 spoken settings cases. The first run passed the same cases, then my result writer failed. I corrected the writer and repeated the run. [Linux](D:/outputs/hx-parity-20261227/refresh-linux-2.json) passed all 49 tests in the three platform-sensitive files, covering all 14 Windows skips and repeating 35. That makes **263 distinct Python cases**, plus the 31 interface cases. I also repeated the [33 simulated resource checks](D:/outputs/hx-parity-20261227/refresh-reserve-2.json) with external process and socket operations blocked in the test process. All passed. The original keyboard scorer stayed unchanged.
- **Recovery revision, BIOS.** [Identity and rollback](D:/outputs/hx-parity-20261227/refresh-bios.json) · [desktop and native checks](D:/outputs/hx-parity-20261227/refresh-bios-gates.json) · [reopened files](D:/outputs/hx-parity-20261227/refresh-bios-creator.json). Boot A passed the 22 desktop checks including keyboard handoff and all 35 native assertions. Both tested STOP bindings set both latches. After ten warmups, 200 page requests finished with no errors, 2 ms median, 2 ms 95th percentile and 8 ms maximum. The image refused the wrong signer. It accepted the signed faulty update into B, rejected that boot on health and returned to A with the canary intact. Six artifacts reopened with matching sizes and hashes, including the 419,179-byte movie. The scorer accepted all 44 fields plus its overall flag. Four corrupted or misattributed copies failed the independent replay.
- **Recovery revision, UEFI.** I [recomputed both firmware verdicts](D:/outputs/hx-parity-20261227/refresh-firmware.json) against the same raw disk digest, [replayed the gates](D:/outputs/hx-parity-20261227/refresh-firmware-gates.json) and [compared the creation and reopening receipts](D:/outputs/hx-parity-20261227/refresh-files.json). UEFI also passed all 44 fields and the overall verdict. Both modes reached A → unhealthy B → healthy A. UEFI passed all 22 desktop and 35 dialog checks, including typing and both STOP latches. Its 200 requests also took 2 ms at the median and 95th percentile, 8 ms maximum, with no errors. All six pre-rollback files matched after reopening in each mode. The document differed between independent trials (2,256 versus 2,255 bytes), while the other five files matched across trials. The replay refused four altered inputs per mode, and the output checker rejected twelve damaged cases. No physical UEFI or Secure Boot claim follows from virtual firmware.
- **Use digits and inspect the draft.** I compared the original 620 text requests with [620 whole-number drafts](D:/outputs/hx-parity-20261227/refresh-voice-review.json) and [620 three-digit drafts](D:/outputs/hx-parity-20261227/refresh-digits-review.json). I verified the seven active source files against this commit and reran the deterministic text parser on the stored Windows synthetic speech results. Ordinary numbers gave 547 correct selections, 15 correct refusals and 58 misses, including 48 different tool IDs. All 58 misses were held for editing. “Run an example of tool digits zero four zero” illustrates the better wording. Digit-by-digit requests returned 605 intended selections and 15 intended refusals. Of those, 115 still required review. No plan was submitted or task executed in the speech trials. Meeting `HIVE-341` and broadcast `HIVE-345` both refused as expected. This is a check of a synthetic Windows voice and request parser. It says nothing about a physical mic, a Linux recognizer, faster-whisper or approval reliability.
- **Input revision and package identity.** I matched the [clean build, installer and SBOM](D:/outputs/hx-parity-20261227/input.json) and [compared the inputs](D:/outputs/hx-parity-20261227/input-inputs.json) against the Git objects, the source-test receipt, the staged diagnostic and the earlier disks. The 14,854 MiB private disk configured all 770 packages. The pinned package list still comprises the 652 original archives and seven additions with matching versions, architecture, components and archive hashes. The 659 packages total 414,582,408 bytes. FFmpeg is the same `7:7.1.5-0+deb13u1` archive tested under WSL. The new SBOM counted 1,947 payload files, plus 17 test fixtures in the proof. The four staged kiosk and coordinator files and Home Room hash matched the committed versions. The local policy check passed. **The distribution hold remains in force.** Resolve the libpcaudio0 notice discrepancy, private-only PocketSphinx exception and corresponding source review before any release. Payload SHA-256 `21fb2ccdb3a9379ed9c7a26e41ec9f0a1516bba72e7ee29e821684615c71e718`, room `9432627d98f563ecac8b4c2b0a56dbc086e82a8c8b56b4503dd723f2a0802d3a`, SBOM `ca7a04a187608235d425a709946c9a51595d4a1ec6d4635ad38384af6ee35378`.
- **Source at `06e33c90fb`.** On the clean input revision, [167 Python tests and 27 interface checks passed on Windows](D:/outputs/hx-parity-20261227/input-source-1.json). Of the 14 Python skips, 12 required symlinks and two exercised Linux ownership and library links. [All 49 tests in those three files passed under Linux](D:/outputs/hx-parity-20261227/input-linux-1.json), 35 of them repeats. That gives **181 distinct Python cases** plus 27 interface cases. The suite includes seven STOP refresh cases. The change returns focus to the active WebKit document on dialog dismissal, checks whether STOP has changed even while a normal draft is open, and gives that check a response that skips the speech inventory. The coordinator sets `JOBLIB_MULTIPROCESSING=0`. Seven image files changed. I verified that the keyboard scorer itself retained SHA-256 `20ffc3c33120a8d2a78e917b0f17c32114643980b604dfc02a4f368cc97debb3`. Only booted tests can establish that the keyboard and STOP work together.
- **What the render guard covers.** The same commit changed Windows creator jobs. I ran [33 separate simulated cases](D:/outputs/hx-parity-20261227/input-reserve-1.json) with real child launches and socket connections blocked in the Python test process. The four independent backends must corroborate a closed LM Studio desktop before treating it as absent. Uncertain inventory, a reopened service and loss of memory all triggered refusal in the relevant tests. The 46 GiB threshold is available system commit for HIVE’s LTX video job. It does not refer to GPU memory, OBS or Studio system requirements. No actual model switched or rendered. These checks do not reserve capacity for an external encoder or isolate a driver crash.
- **Corrective disk and package identity.** I matched the [build and installer records](D:/outputs/hx-parity-20261227/corrected.json) and [input comparison](D:/outputs/hx-parity-20261227/corrected-inputs.json) to the clean source, builder console, committed room and package bill of materials. The checked Home Room SHA-256 is `da7dea4712cce28744ce2022d909353ac2c2c561bc65052052619e3917dd0943`. The image has 770 fully configured packages and zero partial installs. The root used 2,233,888 KiB of 6,102,624 KiB. The Debian section is unchanged from the preceding clean proof. All 652 stock entries and seven private additions match by name, version, architecture, component and archive digest. The 659 archives total 414,582,408 bytes. FFmpeg still matches the WSL codec exercise. The scan covered copyright files and reported zero blocking matches. Seven policy references and three encoded room matches were recorded. The new bill of materials digest is `344892c41235bfb6e0a7ee2a71b3d0047deb19ccf7a614f5260dc1cdbe15cc13`. The 1,944 payload files in that bill and 17 proof fixtures account for the 1,961-file test payload. **Release remains on hold** for the libpcaudio0 notice discrepancy, the private-only speech exception and corresponding-source review.
- **Input revision, BIOS.** [Three boot records](D:/outputs/hx-parity-20261227/input-bios.json) · [22 desktop checks and 35 native-dialog assertions](D:/outputs/hx-parity-20261227/input-bios-gates.json) · [six file pairs](D:/outputs/hx-parity-20261227/input-bios-creator.json). The original keyboard test passed, including the exact note, the rose and the 3D part through review and save. I found no missing or failed checks. Across 200 page requests there were zero errors, a 2 ms median, a 2 ms 95th percentile and a 6 ms maximum after ten warmups. The wrong key returned 1. The signed faulty update installed in B, failed health and returned to healthy A with the state canary intact. All six outputs retained their sizes and hashes. The movie was 419,179 bytes. Synthetic speech was recorded as checked in both phases. The replay rejected a different commit, altered console data and both tampered verdicts.
- **Input revision, UEFI and the combined verdict.** [Both three-boot sequences](D:/outputs/hx-parity-20261227/input-firmware.json) · [independent checks](D:/outputs/hx-parity-20261227/input-firmware-gates.json) · [matching results](D:/outputs/hx-parity-20261227/input-files.json). Both firmware verdicts contain **44 true fields plus the overall pass**. This includes the 22 desktop checks. UEFI repeated all 35 native-dialog assertions. It measured a 2 ms median and 95th percentile, 9 ms maximum and no errors over 200 requests. Both guest STOP shortcuts set the file and coordinator latch in each firmware mode. That gate does not inspect a previously open draft. UEFI rejected the wrong signer, installed the deliberately unhealthy B and returned to healthy A. All six outputs matched their pre-rollback versions. Five were also identical across firmware runs. The document had a different digest between runs. This establishes persistence within each run. No cross-run reproducibility is assumed. Each firmware replay rejected four incorrect or modified inputs. The output verifier rejected 12 deliberately damaged cases.
- **Corrective BIOS.** [Three boot records](D:/outputs/hx-parity-20261227/corrected-bios.json) · [22 kiosk checks](D:/outputs/hx-parity-20261227/corrected-bios-gates.json) · [creator replay](D:/outputs/hx-parity-20261227/corrected-bios-creator.json). **BIOS failed overall on one check.** All three QEMU exits were zero. Healthy A → unhealthy B → healthy A preserved the state canary. The wrong key was rejected. The coordinator journeys, renderer recovery, STOP bindings and 21 of 22 desktop checks passed. Across 200 requests after warm-up, the median was 1 ms, the 95th percentile 2 ms and maximum 6 ms. There were zero transport errors. The previous BIOS 95th percentile was 120 ms. This is an in-page round trip under the conditions of each run. A faster sample does not establish a consistent performance change on hardware. The page refused a synthetic draft, Super+Space opened the editable dialog, Escape dismissed it and the command field reported focus. The exact 58-character note check then failed **before Enter**. Creation reported unavailable input. Reopen exited with code 1. The empty pair of receipts provides no file persistence evidence.
- **Corrective UEFI and combined result.** [Replayed boot records](D:/outputs/hx-parity-20261227/corrected-firmware.json) · [latency, input and recovery](D:/outputs/hx-parity-20261227/corrected-firmware-gates.json) · [file pairs](D:/outputs/hx-parity-20261227/corrected-files.json). **UEFI passed** all 22 desktop checks, including the note, rose and 3D part through review, approval and saved output. Across 200 replies with no errors, median and 95th percentile were both 2 ms, maximum 11 ms. The earlier UEFI 95th percentile was 117 ms. Each test boot exited zero. The wrong key was rejected. The deliberately unhealthy B slot fell back to healthy A and retained the state canary. All six test files had positive sizes and distinct hashes. Drawing, game, song, movie, tool example and document matched on reopen by byte count and SHA-256, including the 419,179-byte movie. The recorded synthetic speech checks passed on both sides of rollback. These are **guest receipts**, independent of whether a real Resolve library and camera originals can be restored. Each firmware replay rejected four damaged or misattributed copies. The file comparison has 12 separate rejection cases. The combined replay correctly returned nonzero for BIOS. This pair does not isolate the cause to firmware, focus, hardware or timing.
- **A fresh interactive window could take a shorter request.** I [matched 15 capture hashes and three launcher components](D:/outputs/hx-parity-20261227/window-replay.json) and inspected five saved screens. In this supplementary run a separate [review](D:/outputs/hive-os-first-20261226/checks/window-trial-01/03-type-review.png) showed a blue 21-petal GLB. After approval the [result preview](D:/outputs/hive-os-first-20261226/checks/window-trial-01/09-click.png) displayed the rose, 736,252 bytes and 56,040 triangles. Later, the [Home Room field](D:/outputs/hive-os-first-20261226/checks/window-trial-01/12-typed.png) and [native Ask Genie draft](D:/outputs/hive-os-first-20261226/checks/window-trial-01/13-type-review.png) showed the same short request. These are screen readings from a separate synthetic input session. They cannot confirm the saved file's geometry, the 58-character note after repeated recovery or durability across rollback. The final Stop capture is byte-identical to the preceding draft. Use the actual STOP marker and coordinator readings for that claim.
- **Use the viewer’s STOP button.** I exercised the real callbacks of the [736929ee viewer](D:/outputs/hx-parity-20261227/refresh-viewer-controller.json) and [its staged predecessor](D:/outputs/hx-parity-20261227/veil-controller.json) in a withdrawn Tk window with generated frames and no worker. Both linked the intended worker, and the new worker pins the recovery disk. Simulated left Super and Escape produced only Escape down and up. Clicking **STOP** cleared the picture immediately and queued a STOP request. Stale frames stayed hidden until an explicit **Show guest** refresh. That refresh accepted an image containing exactly the old pixels. Keep the window off air and check the actual STOP marker and coordinator before showing it. This tests local behavior only. It cannot attest to the remote screen, physical keyboard, guest response or a different launcher version.
- **STOP hid a selected request on `736929ee22`.** In the [Windows window trial](D:/outputs/hx-parity-20261227/refresh-window-05.json), I checked all 19 picture hashes, the launcher, its runner and the worker against the source and disk receipts. The viewer removed the image and pending input state in 15 ms and was still covered at the four-second check. After an explicit **Show guest** the [selected rose request](D:/outputs/hive-os-first-20261226/checks/window-trial-05/13-type-review.png) was absent on the [first picture at 4.7 s](D:/outputs/hive-os-first-20261226/checks/window-trial-05/14-stop.png) and the [map at 8.7 s](D:/outputs/hive-os-first-20261226/checks/window-trial-05/15-wait.png). [Reopening Ask Genie](D:/outputs/hive-os-first-20261226/checks/window-trial-05/16-ask.png) showed an empty disabled field and active STOP. The 15 ms measures the local callback only.
- **STOP with a pending approval on `736929ee22`.** In the [second run](D:/outputs/hx-parity-20261227/refresh-window-06.json), I matched nine more pictures and the same three scripts. [The reviewed request had an enabled approval button](D:/outputs/hive-os-first-20261226/checks/window-trial-06/03-type-review.png). The cover was present at the immediate and four-second checks. The callback duration rounded to 0.0 ms, which cannot establish zero latency. After deliberate reveal, the [first picture at 4.6 s](D:/outputs/hive-os-first-20261226/checks/window-trial-06/04-stop.png) had no request. [The reopened dialog](D:/outputs/hive-os-first-20261226/checks/window-trial-06/06-ask.png) showed active STOP, an empty disabled entry and disabled Clear STOP. Neither run measured how long a remote viewer could retain buffered pixels.
- **Two window sequences on `06e33c90fb` looked different.** I matched 33 full-size PNGs, each session receipt and the three launcher files to the [first run](D:/outputs/hx-parity-20261227/input-window-03.json) and [second run](D:/outputs/hx-parity-20261227/input-window-04.json). Both workers checked the base image digest on entry and its metadata on exit. In the first, a [completed test export](D:/outputs/hive-os-first-20261226/checks/window-trial-03/05-run.png) preceded a second [selected request](D:/outputs/hive-os-first-20261226/checks/window-trial-03/14-type-review.png) with approval disabled. The pictures at [7.3 s](D:/outputs/hive-os-first-20261226/checks/window-trial-03/15-stop.png) and [11.4 s](D:/outputs/hive-os-first-20261226/checks/window-trial-03/16-wait.png) after the host STOP command were byte-identical to the selected request. [Reopening](D:/outputs/hive-os-first-20261226/checks/window-trial-03/17-ask.png) showed STOP and an empty disabled entry.
- In the second, [a reviewed rose export with “Approve and run” available](D:/outputs/hive-os-first-20261226/checks/window-trial-04/03-type-review.png) was gone by the [first picture at 4.1 s](D:/outputs/hive-os-first-20261226/checks/window-trial-04/04-stop.png). The screen briefly showed the local home view. Its initial “Map unavailable” label had given way to [connected places by 12.2 s](D:/outputs/hive-os-first-20261226/checks/window-trial-04/06-wait.png). [Reopening at the end](D:/outputs/hive-os-first-20261226/checks/window-trial-04/10-ask.png) showed STOP and disabled input. These intervals start at the host command. The pictures do not timestamp the internal latch. They cannot establish deletion, revocation, approval or the exact moment work stopped. Use the disk and coordinator checks below before making that decision.
- **The earlier `673b5df487` window did not refresh after STOP.** I [matched 12 captures and three script hashes](D:/outputs/hx-parity-20261227/window-stop-replay.json) for a second session with an initially empty field. The [old controls](D:/outputs/hive-os-first-20261226/checks/window-trial-02/02-stop.png) remained after about 4.2 s. The 8.2 s and [12.2 s pictures](D:/outputs/hive-os-first-20261226/checks/window-trial-02/04-wait.png) were byte-identical to the [pre-STOP frame](D:/outputs/hive-os-first-20261226/checks/window-trial-02/01-ask.png). After Escape, [reopening](D:/outputs/hive-os-first-20261226/checks/window-trial-02/06-ask.png) displayed active STOP and disabled clearing. [Review](D:/outputs/hive-os-first-20261226/checks/window-trial-02/07-click.png) displayed a confirmation. [Reopening after reload](D:/outputs/hive-os-first-20261226/checks/window-trial-02/11-ask.png) still showed STOP. These frames establish what a viewer could see. The separate probe below timed the underlying signals.
- **Where typing failed.** The [separate instrumented check](D:/outputs/hx-parity-20261227/corrected-keyboard.json) on the same backing digest changed four files, including the kiosk. The [diagnostic observations](D:/outputs/hive-os-first-20261226/os-path/diagnostic-desk05/diagnostic.json) matched all 58 characters immediately after a crash, after reload and at rest, with 58 GTK events, 58 writes and zero observed focus losses in each. The [measurement code](D:/outputs/hive-os-first-20261226/checks/guest-strokes-02.py) recorded largest differences between key event and handler timestamps of 348, 513 and 3 ms respectively. These timestamps concern event delivery on an altered copy. They cannot explain the missing text on clean BIOS by themselves. For a repeat, preserve the first unsuccessful input, log counts and the first mismatch index without the text, and compare compositor focus, GTK focus, WebKit active element, event delivery, rendered value and task receipt at each stage. Include the first attempt after cold boot, renderer replacement, Sway restart and coordinator recovery.
- **Staged keyboard correction.** For [the next instrumented keyboard run](D:/outputs/hx-parity-20261227/staged-keys-06.json), I matched six artifact digests, the four staged source pins, the generated page and all 12 printed record prefixes to the [full diagnostic](D:/outputs/hive-os-first-20261226/os-path/diagnostic-desk06/diagnostic.json). The host log printed only 265 characters per record. The modified overlay replaced or added eight files relative to `673b5df487`. It reported 58 exact characters after renderer recovery, immediately after reload and at rest, no focus losses and a ready key map each time. Maximum event-to-handler timestamp differences were 743, 664 and 13 ms. This run checked the base hash at entry and compared file metadata afterward. The staged STOP suite separately reported seven passing refresh cases. These are development results. The unmodified input revision has separate boot and STOP evidence.
- **Corrective source at `673b5df487`.** I compared this commit with `f510b373d5`. The desktop payload, speech logic, coordinator and hosted application checks changed. The Debian image implementation in `os-image/debian13_desktop` did not. [Windows source results](D:/outputs/hx-parity-20261227/candidate-source-1.json) show 108 Python passes and 14 skips. [Unprivileged Linux results](D:/outputs/hx-parity-20261227/candidate-linux-1.json) show 49 passes including all 14 skips. Counting the 35 repeated cases once gives **122 distinct Python cases**. The two interface suites passed seven tests. A Windows text wrapper failed while printing a Unicode symbol after the tests exited successfully. I rechecked the original logs as UTF-8 and revalidated the files against the commit. These checks cover synthetic speech handling and desktop behavior. The new GTK test uses its own software display. The permission test simulates state transitions without opening a device. Neither can establish actual camera or microphone access.
- **Earlier clean replacement at `f510b373d5`.** The [builder replay](D:/outputs/hx-parity-20261227/rebuild.json) and [package comparison](D:/outputs/hx-parity-20261227/third-inputs.json) agree on the pinned private image `os-first-speech-f510b373d5-03`. Its RAW SHA-256 is `3f50d7633ea8d444e37f1c4360bae52c58e0a1842058b5cd8ca736b692d55e7b`. Both the installer and the recorded package verification completed, including the speech dictionary. The artifact has 770 fully installed packages, zero partial states and a 14,854 MiB apparent disk. It used 2,233,880 KiB of 6,102,624 KiB on the measured root. The 2 GiB writable state area is shared across boot slots. The Debian manifest covers the 659 locked archives, a different count from all installed packages. Its SHA-256 is `e9d1af7ee528f55ce2d39f9f28e7e71aba1304c895e5a6b89aeac3cb44e97490`.
- **Earlier BIOS at `f510b373d5`.** [Replayed boot sequence](D:/outputs/hx-parity-20261227/rebuild-bios.json) · [kiosk and rollback gates](D:/outputs/hx-parity-20261227/rebuild-bios-gates.json) · [creation receipts](D:/outputs/hx-parity-20261227/rebuild-bios-creator.json). All three VM exits were zero. A was healthy, the intentionally bad B was unhealthy, and A returned healthy with the canary intact. The wrong signer was rejected and the intentionally faulty bundle installed under the proof key. The journey set and both STOP bindings passed. The kiosk replaced its renderer, resynchronized and retained job and STOP state. **BIOS failed overall.** Super+Space did not open the editable draft and the six-file check could not start. There were 200 replies without transport errors, median 100 ms and 95th percentile 120 ms against a 50 ms limit. Zero matching receipts means the test did not establish creation or retention. It does not by itself indicate loss of files.
- **Earlier UEFI and joint verdict at `f510b373d5`.** [Both firmware runs](D:/outputs/hx-parity-20261227/rebuild-firmware.json) · [independent rechecks](D:/outputs/hx-parity-20261227/rebuild-firmware-gates.json) · [both sets of creator receipts](D:/outputs/hx-parity-20261227/rebuild-files.json). UEFI also returned A → unhealthy B → healthy A with the wrong signer rejected, the state canary intact and all three exits zero. Saved consoles from both firmware runs yielded the original verdicts. **UEFI failed overall.** All 200 latency requests returned, with a 101 ms median and 117 ms 95th percentile. The shortcut opened the dialog. After dismissal the field got focus but the typed note did not match. The creation test did not start. The round-trip and subframe checks also failed because the page helper could not be installed. This leaves their assertions unverified. It does not establish a user-visible round-trip failure or a broken frame boundary. Both STOP paths, renderer recovery and coordinator journeys passed. No release gate was waived.
- **An instrumented copy points to an input and reload issue.** I rechecked the [modified-copy diagnostics](D:/outputs/hx-parity-20261227/desktop-diagnostics.json) on the earlier `f510b373d5` backing hash. In run 03, page p95 during reload was 119 ms while the host measured 2.73 ms. The separate settled check reported 2 ms and the typed note still failed. Run 04 passed all 12 of its checks, including separate note, rose and SCULTA artifact checks. Its settled p95 was also 2 ms. During reload the page measured 53 ms at p95 with one response taking 3,634 ms. Keep the fast settled measurement and the slow interaction in separate acceptance tests. Verify the exact first keystrokes, editable field and artifact after startup, reload and renderer replacement. Neither modified copy changes a clean firmware verdict or proves six-file persistence.

- **Second build inputs.** The [independent package comparison](D:/outputs/hx-parity-20261227/second-inputs.json) for `f510b373d56dbe06cceb965b97b46653665269ea` found all 652 stock entries unchanged and seven local additions. Architecture, component, version and SHA-256 matched the first build for all 659 archives. This includes FFmpeg package `7:7.1.5-0+deb13u1` with archive SHA-256 `8669bc77e55393c14e0dd257ba9a916007cb6da0e1074c9b5e1d53812024f2af` used by the WSL test. The second scan passed with zero blocking matches, seven tracked policy mentions and three checked Base64 matches. **Redistribution remains blocked** pending libpcaudio0 notice reconciliation, the private-only English speech exception and corresponding-source review. The interrupted second disk lacked a completion receipt. I excluded it from boot testing.
- **The first proof built with unresolved findings.** [Installer and SBOM](D:/outputs/hx-parity-20261227/first-build.json) · [BIOS replay](D:/outputs/hx-parity-20261227/first-bios.json) · [selected boot checks](D:/outputs/hx-parity-20261227/first-bios-gates.json). The `os-first-speech-e8abd75d95-01` proof at `e8abd75d95c08072dd4bdc4835e3ae37bff73ed5` produced RAW SHA-256 `079da0b7e9e49ab231163caff7781ee6489db66374e6b79affcea47f87d12e69`. It used 659 locked additions, 770 installed packages, none in a partial state, and 13 additional proof files. The initial audit logged five AGPL pattern matches in the room page and app bridge and returned false. Do not treat an image build as release clearance. The first test image proved a specific recovery behavior despite other failures.
- **The first BIOS rollback worked despite other failures.** A → intentionally unhealthy B → A, all three QEMU exits zero, bad signature rejected, test bundle installed and state canary intact. The aggregate failed. Two coordinator journeys failed, voice and `f13_comms_status`. The shortcut test failed. Super+Escape produced a STOP file without a readable coordinator confirmation. XF86Stop confirmed both. There were 200 successful measured kiosk round trips after warm-up, median 107 ms and 95th percentile 127 ms against the 50 ms limit. The video-status request succeeded independently of rendering. A renderer replacement recovered the bridge without changing the job or STOP snapshot. The in-guest recovery test for durable jobs passed.
- **The verifier rejected modified evidence.** I tried a wrong commit, a one-byte edit to a copied console, a changed verdict and a changed verdict with a recalculated evidence digest. The reviewer rejected all four. These checks detect mistakes and inconsistent records. They assume a trusted acquisition host.

- **A movie request failed on a development overlay.** In [diagnostic run 06](D:/outputs/hx-parity-20261227/interim-movie.json), the builder’s instrumented overlay on the first disk passed keyboard and latency checks. The six-request creation test failed at the movie step. The string `completed` is the name of a failed assertion checking completion and a task ID. No movie reached independent artifact verification in that run. The result alone does not distinguish rendering failure from a lost completion notification. Its STOP input test also returned `KeyInjectionError`, a failure of the input harness. That exception alone provides no verdict on physical STOP. This explains why an independent editor and a complete exported file check matter even after a responsive kiosk. In [run 08](D:/outputs/hx-parity-20261227/interim-movie-retest.json) all six requests reached done and the artifacts passed the second check. The movie took 28.98 seconds. Both STOP paths produced the file and returned HTTP 200 with the latch set. The overlays were temporary. Use the clean image’s own result for its verdict.
- **Installed catalog on `736929ee22`.** I reconstructed 64 events from 160 serial fragments and matched [620 results](D:/outputs/hx-parity-20261227/refresh-catalog-serial.json) against the source, helper files and new image. The coordinator ran under an enforcing AppArmor profile without application privileges and reported zero denials. The [replay rejected 17 changed records](D:/outputs/hx-parity-20261227/refresh-catalog-controls.json). The status, stage and format for each ID matched the input revision. **582 outputs reopened**, including 14 MP4s and eight WAVs. Thirty requests stopped in planning and eight during execution. [HIVE-341 and HIVE-345](D:/outputs/hive-os-first-20261226/os-path/installed-bound-02/catalog.json) still stopped at planning. There is no demonstrated live meeting or broadcast here.
- **Windows single-engine file checks on frozen `736929ee22` (host-only, separate from guest).** In [HX-OS-FILES-1227.json](D:/outputs/hive-os-first-20261226/HX-OS-FILES-1227.json), 6 of 7 fixed Desk-phrase Windows creator jobs passed with verified output recovery after Coordinator restart (`tesseract-5.4-eng`, `qwen3-reranker-0.6b`, `voicebox-kokoro-82m`, `sdxl-base-1.0`, `juggernaut-xl`, `ace-step-1.5-turbo`), and an optional isolated `ltx-2.5-22b-dev-int8` render passed in 807.1 s (377,197-byte MP4, 21.01 cumulative GPU min, Wan2GP `--profile 5`, min commit 44,501 MiB). `triposr` failed in 46 s under `creator_worker.py` `PRIVATE_ROOT` isolation because `scaffold/gateway/media_lane.py:179` omits `HUGGINGFACE_HUB_CACHE` for `TripoSR/.venv` (`huggingface_hub==0.17.3`). LM Studio stayed closed (`qwen3.5-4b`, `gemma-4-e4b-it-qat`, `gemma-4-26b-a4b-it-qat` untested). These are Windows host engine proofs and do not change any Debian guest or studio production verdict.
- **Installed catalog on `06e33c90fb`.** I reconstructed 64 events from 160 serial fragments and matched [all 620 outcomes](D:/outputs/hx-parity-20261227/input-catalog-serial.json) to the pinned image, helper digests and rebuilt runtime catalog. The temporary overlay had nine additions. It reported an enforcing coordinator profile, no application privileges and no denials in this run. [Seventeen altered copies](D:/outputs/hx-parity-20261227/input-catalog-controls.json) failed the checks. **582 outputs reopened**, including 14 MP4s and eight WAVs. Thirty calls stopped at planning and eight at execution. The only six routes that moved from a failure to a reopened result since `673b5df487` were `HIVE-164`, `213`, `214`, `215`, `217` and `219`. All six returned ZIP archives for development tasks. [Live conferencing and broadcast](D:/outputs/hive-os-first-20261226/os-path/installed-bound-01/catalog.json) still stopped in planning. The former had no meeting provider or approved call session. The latter lacked an approved connector, account and emergency stop control. File-producing examples cannot substitute for those workflows.
- **Corrective installed catalog.** I rebuilt the runtime CSV from the pinned authoring file using the same 11 retained columns as the [packager](../../os-image/debian13_desktop/payload_packager.py), verified both helper file digests and checked all 620 bindings. I reassembled 158 serial fragments into 64 hashed events. All [620 recorded results](D:/outputs/hx-parity-20261227/corrected-catalog-serial.json) matched the saved report in order. The test used a temporary overlay with nine additions, no privileged application session and an enforcing coordinator profile. **576 outputs reopened** after coordinator recreation, including 14 MP4s and eight WAVs. Another 30 stopped in planning and 14 at execution. [Seventeen damaged copies](D:/outputs/hx-parity-20261227/corrected-catalog-controls.json) failed the replay.
- **Changes between the reference and corrective catalogs.** The only two routes that moved from blocked to reopened were `HIVE-202` and `HIVE-210`. Each returned a ZIP. One exercises a small GTK application on a private display. The other checks JavaScript permission-state transitions. `HIVE-343`, `344`, `346`, `347` and `348` also returned ZIPs. None of those receipts demonstrates a virtual webcam, a sustained multi-source recording, a 4K stream, live camera isolation or an audio patch bay. `HIVE-521` produced JSON. `HIVE-345` still blocked live output because the connector, approved account and emergency stop control were missing. **One AppArmor denial** in the [guest summary](D:/outputs/hive-os-first-20261226/os-path/installed-final-01/summary.json) names the coordinator profile, Python, file class, `mknod` and creation mask `c`. The stored record omits the pathname. The narrower tests below separate this symptom from a failed output.
- **Repeated catalog and permission tests.** In a [second 620-example replay](D:/outputs/hx-parity-20261227/corrected-isolation.json), every ID, status, stage, format and blocked reason agreed with the first. The byte-count field agreed on 588 rows, including absent counts. Do not assume byte-for-byte reproducibility. The [repeat record](D:/outputs/hive-os-first-20261226/os-path/installed-events-01/summary.json) classified the one denial as shared memory during examples 85–96. Running [HIVE-096 by itself](D:/outputs/hive-os-first-20261226/os-path/installed-notes-01/summary.json) reproduced it. In the [comparison](D:/outputs/hive-os-first-20261226/os-path/installed-notes-02/summary.json) the only changed overlay file was the test service. The two hash-matched drivers differed by one setting, `JOBLIB_MULTIPROCESSING=0`. The same 77-byte result reopened with the same digest and no reported denial. The coordinator profile remained in enforce mode. This supports a narrow retest with single-process execution. It does not change permissions or prove the whole catalog under that setting.
- **Web content in the application runner.** Two supplemental overlays ran a separate ephemeral WebKit client. The [default client](D:/outputs/hive-os-first-20261226/os-path/trial-views-02/summary.json) reported its internal sandbox off, a rendered 360 × 720 view and zero external requests. The [sandbox-enabled client](D:/outputs/hive-os-first-20261226/os-path/trial-views-03/summary.json) reported the sandbox on, child exit `-5`, diagnostic categories `namespace` and `bwrap`, and no passed render. I verified the client and driver digests, observed results and [the per-test records](D:/outputs/hx-parity-20261227/corrected-isolation.json). This test concerns the supplemental client inside the application runner. It does not determine the main kiosk’s internal sandbox setting. Keep general browsing and sign-in outside this runtime. Preserve the service restrictions while qualifying a supported sandboxed desktop.
- **Scope of the check.** The [catalog replay](./catalog_review.py) verifies the saved records and source. I did not rerun all 620 application calls, open each delivered file or treat a ZIP, JSON or short MP4 as an installed editor. The [preceding replay](D:/outputs/hx-parity-20261227/prior-catalog-serial.json) also matched 620 entries, with its own [17 rejection checks](D:/outputs/hx-parity-20261227/prior-catalog-controls.json).
- **Earlier installed catalog at `f510b373d5`.** I [recounted 620 unique receipts](D:/outputs/hx-parity-20261227/catalog-recount.json) from the [builder’s supplemental Debian test](D:/outputs/hive-os-first-20261226/os-path/installed-sample-02/catalog.json) on the earlier disk with nine test additions. It used synthetic API sessions under AppArmor. Of 620 examples, 574 reported a file that reopened after coordinator recreation, including 14 MP4s and eight WAVs. Thirty stopped in planning and 16 at execution. Entry `HIVE-345` explicitly blocked streaming for missing connector, account and emergency stop control. Git, Go, an appropriate container runtime and some model or driver packs were among the missing prerequisites elsewhere. I matched the commit, disk, lock, input catalog and reported output records without independently rerendering all 574 files. The overlay summary also counts one denial. These API results cannot establish GUI input, camera capture, safe live streaming or recovery after an OS rollback.
- **Replacement source tests.** At `f510b373d5`, [Windows ran 84 passing cases](D:/outputs/hx-parity-20261227/rebuild-tests-1.json) and skipped 12 that need symlinks. The [Linux run passed all 23 slot cases](D:/outputs/hx-parity-20261227/rebuild-linux-slots.json), including the 12 skips and 11 repeated tests. That is **96 distinct cases** across the six test files, many also present in the earlier baseline. The generated room hash was checked against the replacement build. This is a source test count. It cannot clear a failed guest UI gate.
- **The baseline recovery suites passed across two operating systems.** The [focused source-test record](D:/outputs/hx-parity-20261227/source-tests.json) covers 78 distinct tests on `e8abd75d95`. The first Windows run lacked the ignored, generated room fixture. With `HX_ROOM_HTML` pointing to the exact SHA-256 recorded by the builder, 66 passed and 12 symlink cases skipped. The Linux slot suite passed 23/23, including all 12 skips. Eleven of those 23 overlapped with Windows. Run the source commands in section 3 with the matching inputs, then use the Linux command below.
- **File, playback and edit checks added 60 cases.** [Results](D:/outputs/hx-parity-20261227/media-source-tests.json) cover 60 more distinct cases. Windows passed 59 and skipped the POSIX-only profile-directory case. A first attempt to run native tests with Windows packages on WSL had three environment failures. On the builder’s staged Debian Python 3.13.5 and native libraries, all 57 file, playback and shortcut tests passed including the POSIX case. There were 79 `is_reserved()` deprecation warnings in the file handler. The other three Windows tests exercise an actual edit, crossfade, proxy and broadcast refusal paths under test conditions. The combined source coverage is 138 distinct cases, with overlap removed.
- **Recompute both boot verdicts from the evidence.** [proof_review.py](./proof_review.py) compares the clean source and package lock, installer receipt and console, SBOM, firmware evidence, RAW digests, console lengths and hashes. It re-parses the boot markers and recalculates the shipped verdict. A failed replay returns nonzero. A build-only check makes no firmware claim. A separate check of distribution notices, signing, hardware and release artifacts is required.
- **Compare creator outputs after rollback.** [creation_receipts.py](./creation_receipts.py) independently checks the two sets of six named output sizes and digests recorded by each guest, including a different digest for each file. It reports synthetic speech checks independently. It refused 12 simulated defects and a first-generation boot log with no creation receipts. This compares logged receipts. The in-guest checker examines output structure, including the movie header, without playing the game or decoding every recorded frame. The shipping boot score alone does not check these files.

**Replay the four saved catalog runs against the matching commits.** These read the locally saved data and Git objects. They do not boot the image or contact a model.

```powershell
$Audit = 'D:/hive-work/hx-parity-1227/docs/creator-audit'
$Py = 'D:/Plans/hexGenieOS/runtime/python-no-build-s0-02-fix/Scripts/python.exe'
$Base = 'D:/outputs/hive-os-first-20261226/os-path'
$Records = 'D:/outputs/hx-parity-20261227'
$Source = 'D:/hive-work/hx-os-first-1226'
& $Py -IB "$Audit/catalog_review.py" "$Base/installed-bound-02" "$Records/refresh.json" $Source
if ($LASTEXITCODE) { throw 'Recovery revision catalog replay failed' }
& $Py -IB "$Audit/catalog_review.py" "$Base/installed-bound-01" "$Records/input.json" $Source
if ($LASTEXITCODE) { throw 'Input revision catalog replay failed' }
& $Py -IB "$Audit/catalog_review.py" "$Base/installed-final-01" "$Records/corrected.json" $Source
if ($LASTEXITCODE) { throw 'Corrective catalog did not replay' }
& $Py -IB "$Audit/catalog_review.py" "$Base/installed-sample-02" "$Records/rebuild.json" $Source
if ($LASTEXITCODE) { throw 'Earlier catalog did not replay' }
```

```bash
# Existing hexgenie WSL account only. This uses the already present pure Python pytest package.
PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 TMPDIR=/dev/shm python3 -IB -c '
import sys
sys.path.append("/mnt/d/Plans/hexGenieOS/runtime/python/Lib/site-packages")
import pytest
raise SystemExit(pytest.main(["-q","-rs","--tb=short","-p","no:cacheprovider",
    "/mnt/d/hive-work/hx-parity-1227/os-image/debian13_desktop/test_kvm_slot.py"]))'
```

### Additional reproducible checks

**Repeat the generated test on the independent Windows controller.** The [recorder](./soak_probe.py) and [scorer](./soak_review.py) pin Windows FFmpeg and FFprobe 9.0, use their own temporary directory and leave the measurements. They require the existing T3 desktop process on the controller, the audited local runtime and a fresh working directory under `D:/outputs`. The probe checks only the owned T3 loopback page, never a login or model. It uses below-normal process priority, no stream key, no physical capture and no OBS session. Start with at least 10 GiB free on D: and 8 GiB available RAM. The test stops if its recording reaches 1,400 MiB, D: free space falls to 8 GiB or available RAM to 4 GiB. Leave the system idle enough for real-time capture. For the long test allow time after recording for a complete replay. The [diagnostic wrapper](./soak_watch.py) keeps the local HTTP status and page markers or error class without recording page data. The first run used `soak_probe.py` directly. The commands below collect the extra detail. Keep the evidence when a check fails.

```powershell
$Audit = 'D:/hive-work/hx-parity-1227/docs/creator-audit'
$Py = 'D:/Plans/hexGenieOS/runtime/python-no-build-s0-02-fix/Scripts/python.exe'
$Here = Join-Path 'D:/outputs' ('hx-rehearsal-' + [guid]::NewGuid().ToString('N'))
$null = New-Item -Path $Here -ItemType Directory -ErrorAction Stop
Push-Location -LiteralPath $Here
try {
    & $Py -IB "$Audit/priming_probe.py" windows
    if ($LASTEXITCODE) { throw 'Check the local encoder and packet timing' }
    foreach ($Duration in 12,1800) {
        $Mode = if ($Duration -eq 12) { 'smoke' } else { 'half-hour' }
        $Record = Join-Path $Here "$Mode.json"
        $Lines = & $Py -IB -u "$Audit/soak_watch.py" --run $Mode
        $Code = $LASTEXITCODE
        if ($Lines) {
            [IO.File]::WriteAllLines($Record,[string[]]$Lines,[Text.UTF8Encoding]::new($false))
        }
        if (-not $Lines) { throw 'No recording evidence' }
        & $Py -IB "$Audit/soak_explain.py" $Record --seconds $Duration
        if ($Code -or $LASTEXITCODE) { throw 'Combined check failed. Read the saved media and T3 results separately' }
        & $Py -IB "$Audit/soak_review.py" $Record --seconds $Duration
        if ($LASTEXITCODE) { throw 'Review the controller, recording and receiver evidence' }
    }
} finally { Pop-Location }
```

**Reproduce the timing comparison.** [Generated clip](./timing_probe.py) · [sample-tail check](./timing_tail.py) · [independent scorer](./timing_review.py). The saved [Windows](D:/outputs/hx-parity-20261227/timing-windows-1.jsonl) and [Debian](D:/outputs/hx-parity-20261227/timing-debian-wsl-1.jsonl) runs are paired with the [Windows tail](D:/outputs/hx-parity-20261227/tail-windows-1.jsonl) and [Debian tail](D:/outputs/hx-parity-20261227/tail-debian-wsl-1.jsonl) reruns. From the same D drive lab, use a new directory for the generated tests. Both test programs remove their own scratch media. The first loop replays the original measurements without recoding.

```powershell
$Audit = 'D:/hive-work/hx-parity-1227/docs/creator-audit'
$Py = 'D:/Plans/hexGenieOS/runtime/python-no-build-s0-02-fix/Scripts/python.exe'
$Kit = 'D:/outputs/hx-parity-20261227'
foreach ($Bench in 'windows','debian-wsl') {
    & $Py -IB "$Audit/timing_review.py" "$Kit/timing-$Bench-1.jsonl" "$Kit/tail-$Bench-1.jsonl"
    if ($LASTEXITCODE) { throw 'Timing evidence mismatch' }
}
$New = Join-Path 'D:/outputs' ('hx-clock-' + [guid]::NewGuid().ToString('N'))
$null = New-Item -Path $New -ItemType Directory -ErrorAction Stop
Push-Location -LiteralPath $New
try {
    foreach ($Probe in 'timing_probe.py','timing_tail.py') {
        & $Py -IB "$Audit/$Probe" windows
        if ($LASTEXITCODE) { throw 'Windows clock check failed' }
        wsl.exe --distribution hexgenie --user hexgenie --cd /home/hexgenie --exec /usr/bin/python3 -IB "/mnt/d/hive-work/hx-parity-1227/docs/creator-audit/$Probe" debian-wsl
        if ($LASTEXITCODE) { throw 'Debian clock check failed' }
    }
} finally { Pop-Location }
```

**Repeat the native file checks.** Use seven source modules from `736929ee22` and the original synthetic fixture set. The [probe](./picker_probe.py) verifies the hashes of the source and clips before running in a private temporary directory. It imports the original picker code. Only the test profile and the STOP generation are simulated. No job is submitted. Use the dedicated WSL account for Linux, with at least 64 MiB free in its private temporary workspace.

```powershell
$Audit = 'D:/hive-work/hx-parity-1227/docs/creator-audit'
$Source = 'D:/hive-work/hx-os-first-1226'
$Fixtures = 'D:/outputs/hx-parity-20261227/camera-fixtures'
$Py = 'D:/Plans/hexGenieOS/runtime/python-no-build-s0-02-fix/Scripts/python.exe'
& $Py -IB "$Audit/picker_probe.py" $Source $Fixtures $PWD.ProviderPath --revision 736929ee22f4ce1f1edb6d9826e8c0c024e5a602
if ($LASTEXITCODE) { throw 'Windows picker check incomplete' }
wsl.exe --distribution hexgenie --user hexgenie --cd /home/hexgenie --exec /usr/bin/python3 -IB /mnt/d/hive-work/hx-parity-1227/docs/creator-audit/picker_probe.py /mnt/d/hive-work/hx-os-first-1226 /mnt/d/outputs/hx-parity-20261227/camera-fixtures /dev/shm --revision 736929ee22f4ce1f1edb6d9826e8c0c024e5a602
if ($LASTEXITCODE) { throw 'Linux picker check incomplete' }
```

The **33 simulated Windows cases** used the same pinned Python environment on the input and recovery revisions. To select those exact cases, use the following in the source worktree after verifying the test sources. These tests use mocks for the GPU, service, model and command invocations. Use a disposable test profile, with production closed and no network access.

```powershell
$Py = 'D:/Plans/hexGenieOS/runtime/python/Scripts/python.exe'
if ((git rev-parse HEAD) -ne '736929ee22f4ce1f1edb6d9826e8c0c024e5a602' -or (git status --porcelain -- scaffold/gateway)) { throw 'Wrong creator sources' }
$env:PYTEST_DISABLE_PLUGIN_AUTOLOAD = '1'
$env:OTEL_SDK_DISABLED = 'true'
$Cases = @(
    'scaffold/gateway/test_creator_gpu.py::test_closed_desktop_requires_confirmation_at_every_grant'
    'scaffold/gateway/test_creator_gpu.py::test_ambiguous_or_changed_desktop_refuses_even_for_an_empty_card'
    'scaffold/gateway/test_creator_gpu.py::test_no_closed_shortcut_from_unknown_status'
    'scaffold/gateway/test_creator_gpu.py::test_desktop_port_opens_during_stopped_check'
    'scaffold/gateway/test_creator_gpu.py::test_stopped_shortcut_never_used_for_vision'
    'scaffold/gateway/test_creator_gpu.py::test_tasklist_corroborates_the_closed_desktop'
    'scaffold/gateway/test_creator_gpu.py::test_video_commit_budget_includes_weights_and_reserve'
    'scaffold/gateway/test_creator_gpu.py::test_video_memory_loss_after_grant_reports_memory'
    'scaffold/gateway/test_media_lane.py::test_ltx_commit_before_any_desktop_changes'
    'scaffold/gateway/test_media_lane.py::test_low_memory_profile_only_for_ltx'
)
& $Py -IB -m pytest -vv -rs --tb=short -p no:cacheprovider @Cases
if ($LASTEXITCODE) { throw 'Review the simulated inventory and memory tests' }
```

**On the recovery revision `736929ee22`**, run the three interface suites and eleven Python files under [patch and requalify](#patch-and-requalify-without-touching-production) on the clean, pinned tree. Re-run the three files with operating-system-specific checks under the dedicated Linux user. Set `TREE` to the absolute Linux path of that checkout. Use a different label for any new build.

```bash
set -euo pipefail
: "${TREE:?Absolute Linux path to the clean recovery revision checkout}"
test "$(git -C "$TREE" rev-parse HEAD)" = 736929ee22f4ce1f1edb6d9826e8c0c024e5a602
test -z "$(git -C "$TREE" status --porcelain --untracked-files=no -- os-image/debian13_desktop scaffold/capabilities)"
PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 OTEL_SDK_DISABLED=true TMPDIR=/dev/shm python3 -IB - "$TREE" <<'PY'
import pathlib, sys
root = pathlib.Path(sys.argv[1]).resolve(strict=True)
sys.path.insert(0, str(root))
sys.path.append("/mnt/d/Plans/hexGenieOS/runtime/python/Lib/site-packages")
import pytest
cases = ["os-image/debian13_desktop/test_kvm_slot.py",
         "scaffold/capabilities/test_gtk_desktop.py",
         "scaffold/capabilities/test_permission_runtime.py"]
raise SystemExit(pytest.main(["-q", "--no-header", "-rs", "--tb=short", "-p", "no:cacheprovider",
                              *(str(root / case) for case in cases)]))
PY
```

For the earlier `f510b373d5` Linux slot run, use the same Linux command above with the matching clean source at `/mnt/d/hive-work/hx-os-first-1226` and check that the test file matches the linked input hash. From the audit worktree in Windows PowerShell, the extra media suite uses the reviewed Python runtime with an explicit checkout path. The WSL test script uses the builder’s verified, extracted Debian userland while its temporary staging tree exists. It checks pinned test dependencies, runs in a fresh directory and blocks network and subprocess use during the tests.

```powershell
$Tree = 'D:/hive-work/hx-parity-1227'
Set-Location -LiteralPath $Tree
$env:PYTEST_DISABLE_PLUGIN_AUTOLOAD = '1'
$env:OTEL_SDK_DISABLED = 'true'
$Nodes = @(
    'os-image/debian13_desktop/test_native_files.py'
    'os-image/debian13_desktop/test_native_playback.py'
    'os-image/debian13_desktop/test_native_shortcuts.py'
    'scaffold/adapters_factory/test_f15_video_nle.py::test_real_edl_validate_render_crossfade_concat_and_proxy'
    'scaffold/adapters_factory/test_f15_video_nle.py::test_refuse_broadcast_direct'
    'scaffold/adapters_factory/test_f15_video_nle.py::test_routes_auth_guest_stop_m3_and_broadcast'
)
& 'D:/Plans/hexGenieOS/runtime/python/Scripts/python.exe' -IB -c "import sys; sys.path.insert(0,'$Tree'); import pytest; raise SystemExit(pytest.main(sys.argv[1:]))" -q -rs -p no:cacheprovider --tb=short @Nodes
wsl.exe -d hexgenie --user hexgenie --exec /usr/bin/python3 -IB /mnt/d/hive-work/hx-parity-1227/docs/creator-audit/native_checks.py
```

To reproduce the cross-platform codec check, use an empty working directory and an idle GPU. The checked-in probes require the existing package cache and verified local runtimes. The profile run returns a failure if **any** requested profile changes chroma or cannot encode/decode. Inspect all per-format rows and run the ingestion test separately. The WSL calls are independent of the VM. The two MOV probes use the CPU. Their per-variant results include deliberate negative controls. A successful exit means at least one verified local remux path exists.

```powershell
$Audit = 'D:/hive-work/hx-parity-1227/docs/creator-audit'
$Py = 'D:/Plans/hexGenieOS/runtime/python-no-build-s0-02-fix/Scripts/python.exe'
$Script = '/mnt/d/hive-work/hx-parity-1227/docs/creator-audit/wsl_media.py'
# Optional local regeneration. This creates a separate fixture set.
& $Py -IB "$Audit/profile_probe.py" --keep ./new-camera-fixtures
# Pinned binaries from the local Debian caches, Windows GPU transport
wsl.exe -d hexgenie --user hexgenie --exec /usr/bin/python3 -IB -u $Script --nvenc --profiles
$ProfileCode = $LASTEXITCODE
# Original retained set, independent of any regeneration above
$Fixtures = '/mnt/d/outputs/hx-parity-20261227/camera-fixtures'
$Digest = 'd0119c630a8a9a5ebbc7f02385f2236e515b5164e0f177d492805f3fa5c20d34'
wsl.exe -d hexgenie --user hexgenie --exec /usr/bin/python3 -IB -u $Script --nvenc --ingest $Fixtures --manifest-sha256 $Digest
wsl.exe -d hexgenie --user hexgenie --exec /usr/bin/python3 -IB -u $Script --avc-mov --ingest $Fixtures --manifest-sha256 $Digest
wsl.exe -d hexgenie --user hexgenie --exec /usr/bin/python3 -IB -u $Script --avc-mov
"Profile test exit $ProfileCode, import test exit $LASTEXITCODE"
```

### Independent failure exercise

[lab.py](./lab.py) uses the existing [KVM runner](../../os-image/debian13_desktop/kvm_runner.py) to open a fresh disposable qcow2 overlay with a read-only RAW backing. The launcher acquires the build team’s existing exclusive lock for the whole disk check and run. It checks the exact build label, source, mode, disk hash and absence of another guest. It adds a temporary, networkless **test-only** service through [systemd SMBIOS credentials](https://manpages.debian.org/trixie/systemd/systemd.1.en.html) and the [test unit generator](https://manpages.debian.org/trixie/systemd/systemd-debug-generator.8.en.html). [guest_check.py](./guest_check.py) requires the isolated proof identity, slot A, read-only root, no NIC and the test fixture before acting. The procedure enables no product login or remote access. These results describe an instrumented proof guest.

[watch_trial.py](./watch_trial.py) records independent host responses and file-only media results. [trial_summary.py](./trial_summary.py) checks three service snapshots, compares the source disk before and after the trial and separates process health from task success. Linux CLI samples must start and finish within the WSL-observed outage. Windows measurements must also fit the host’s observed interval, excluding two seconds at either end. A host timestamp discrepancy greater than two seconds rejects the overlap claim. [trial_controls.py](./trial_controls.py) challenges the parser against modified copies. The media exercise uses two temporary FFmpeg processes with an [MPEG-TS pipe and a separate MKV output](https://ffmpeg.org/ffmpeg-formats.html#tee). The [receiver test](./receiver_probe.py) also ends a synthetic receiver early. The host transport has no network destination, credentials or live feed. A separate RTMP compatibility check replays a two-second generated file between two unprivileged FFmpeg processes on guest loopback only. It requires the isolated VM identity and no network interface other than loopback. It does not run OBS, publish externally or validate a streaming service.

**Recovery revision at `736929ee22`.** At audit checkout `3b320decdc248f1eacba43b4fe5d1c60358e8a41` I ran a [fresh offline overlay](D:/outputs/hx-parity-20261227/refresh-cpu.jsonl). The eight boot checks, QEMU exit, mark-good result, final Windows page and before/after disk hashes passed. The [serial replay](D:/outputs/hx-parity-20261227/refresh-cpu-uart.json) reconstructed 18,938 bytes from all 31 records. The host arrival offsets were 0, −1 and −1 ms. The overlay used 9,043,968 bytes. The [controlled replay](D:/outputs/hx-parity-20261227/refresh-cpu-controls.json) checked 38 changed copies. Six of seven checks passed. The sole missing check was the intentionally excluded OBS recording. The [status reader tests](D:/outputs/hx-parity-20261227/refresh-status-controls.json) rejected all 18 damaged, mistimed or mismatched inputs. The [inventory comparison](D:/outputs/hx-parity-20261227/refresh-comparison.json) matches the reference across eight groups.

**Input revision at `06e33c90fb`.** With audit code `6ddbc9dca0a4841a00ad10a8fb5cfe760a205772`, the [fresh trial](D:/outputs/hx-parity-20261227/input-cpu.jsonl) completed on an independent overlay. QEMU and the wrapper both exited 0. The eight initial checks, mark-good result, final controller read and before/after disk hashes matched. [All 31 guest events](D:/outputs/hx-parity-20261227/input-cpu-uart.json) reconstructed 18,950 bytes with the original channel hash. The host arrival offsets were −15, +4 and −13 ms against the guest channel timestamps. The [score](D:/outputs/hx-parity-20261227/input-cpu.json) met six checks, including both controllers, CPU output, receiver and restoration. OBS was deliberately excluded to avoid further GPU use. [Thirty-eight changed copies](D:/outputs/hx-parity-20261227/input-cpu-controls.json) were checked for invalid, missing or misleading evidence. The [cross-check](D:/outputs/hx-parity-20261227/input-comparison.json) confirms that all requested program lookups and selected package results matched the corrective guest.

**Why the first overlap attempt was rejected.** In the [incomplete run](D:/outputs/hx-parity-20261227/incomplete-overlap.json), a kernel audit message split a hardware record on the first serial console. On Windows the read-only OBS statistics helper temporarily restricted process launches in its own interpreter. A simultaneous FFmpeg start correctly raised `PermissionError: stats scope`. The independent NVENC process still produced 360 seconds, 10,800 decoded frames and two 48 kHz AAC tracks. It reported zero rendering and encoding skips, and each source showed one frame-number jump. The partial run could not prove overlaps. No missing event was reconstructed. The rerun preserves the statistics restrictions in a dedicated child and uses a second file-only serial port for measurements. A [concurrent receiver check](D:/outputs/hx-parity-20261227/controller-receiver.json) then passed four separate controller samples while recording and receiving all 595 frames.

**A separate boot failed before capture.** The [second attempt](D:/outputs/hx-parity-20261227/excluded-boot-2.json) exited QEMU cleanly after 306.9 seconds with a negative boot health result and zero bytes from the private test service. The disk hash stayed unchanged. No recording started. A controller sample also timed out during startup. The original summary retained only the aggregate health result, so the failed subcheck and cause are unknown. Subsequent attempts retain the individual booleans, mark-good return code and timestamps of failed controller probes. A timeout whose interval could overlap the outage invalidates the Windows controller check.

**Earlier measured overlap at `f510b373d5`.** The [complete event log](D:/outputs/hx-parity-20261227/guest-trial.jsonl), [replayed verdict](D:/outputs/hx-parity-20261227/guest-trial.json) and [thirty altered-log checks](D:/outputs/hx-parity-20261227/guest-trial-controls.json) agree on the log’s SHA-256 `b4819fcf0be933287e95dbc9289889e21eb0d5aa8fd12a3c6e951550b501ef33`. Re-scoring matched the original verdict, then the parser rejected 28 damaged copies, excluded all Windows samples for clock skew on one and detected stalled counters on one. The trial used host and guest scripts at audit commit `70095019b9cc01d589378e2d36cd2ce183f8f8e7`. For the exact historical copy, read those files with `git show` at that commit. A subsequent change adds the separate recovery exercise below. The recorded scripts were hashed against disk before that change.

All eight health checks were true at boot and RAUC returned zero. The new QCOW2 file grew to 9,109,504 bytes. The recorded raw SHA-256 before and after matched the verified build. The guest clock measured 60.058 s between the outage markers. WSL measured 60.068 s and the receipt timestamps differed from those on Windows by at most 1 ms. The scripts recorded when messages arrived. They cannot bound device or network latency. The parser used the interior of both observed windows with a two-second margin. No Windows sample failed in the run. The restored criterion checks service, authenticated socket, kiosk PID and mapped window. It does not imply a fully loaded or usable page.

**Corrective overlap and final timeout.** At audit commit `66a04e8e8ac72c73cd7c82f9fbfebde0b85c9a53` the [log](D:/outputs/hx-parity-20261227/corrected-trial.jsonl) ended at `obs_end` with the engine exit code 0 at 12:50:20.196. The caller exited 1 after the 45-second timeout in `controller_sample()`. No final `after` record was written. The timeout does not distinguish a slow host, peer query, HTTP check, OBS stats call or process launch. The later standalone sample took 0.456 s including startup. I did not append a substitute. The original and revised default scorers both rejected the incomplete log. The [interruption report](D:/outputs/hx-parity-20261227/corrected-trial.json) preserves the seven in-window and recovery checks and explicitly fails the missing closing check.

The [31 serial records](D:/outputs/hx-parity-20261227/corrected-trial-uart.json) reproduced 18,952 bytes and the guest-channel SHA-256. The QEMU return and RAUC mark-good return were 0. Eight boot checks passed. The overlay reached 8,585,216 bytes and the backing digest matched. The WSL observation interval was 60.059 s, with the largest absolute Windows arrival offset 19 ms. These are local receipt timestamps. No time bound on a remote operator is implied. The [replay comparison](D:/outputs/hx-parity-20261227/corrected-comparison.json) requires identical inventory values, working Linux CLI and HTML across all nine phases, independent file replay and the same health contradictions on both disks.

**The revised recorder keeps failures visible.** At `6d750b1eaf2aa1090b84095205863ddf6902955a` I separated the WSL process exit from the final Windows check and added a controller error record. The standard scorer also requires the expected T3 process, two successful page checks and an online mesh before and after the outage. Both test hosts rejected three simulated interrupted endings. The [38 checks against altered reference logs](D:/outputs/hx-parity-20261227/reference-strict-controls.json) cover eight additional closing and opening errors. The complete reference verdict reproduced unchanged. The diagnostic command later in this section can extract observations only from a missing closing check. It always returns a nonzero status.

**Separate CPU and T3 retest.** Using the same disk, I [repeated the outage](D:/outputs/hx-parity-20261227/corrected-cpu.jsonl) from an independent overlay with `--headless-t3 --obs-seconds 0` to limit further GPU use. The wrapper exit, final Windows check and disk hash were all recorded. QEMU and the wrapper returned 0. During 60.060 s down, all 13 Windows samples reached T3 locally and through the host’s own tailnet address. The Pixel was online with zero direct T3 sockets in those 13 observations. All nine Linux HTML and project queries succeeded, including two inside the outage. Both host CPU outputs advanced during 55 samples. The recording decoded to 3,947 frames in 131.566 s and the receiver counted 3,947. Both guest CPU codecs, direct edit fallback, local replay and explicit remux passed again. The [verdict](D:/outputs/hx-parity-20261227/corrected-cpu.json), [38 altered copies](D:/outputs/hx-parity-20261227/corrected-cpu-controls.json) and [31 serial events](D:/outputs/hx-parity-20261227/corrected-cpu-uart.json) agree. **This rerun qualifies controller and CPU behavior only.** The OBS gate remains false by design. Do not combine results from separate runs to claim a full corrective-image pass.

**Recovery drill at `736929ee22`.** On a fresh overlay of the recovery disk, I reproduced the STOP latch, kiosk termination, unsuccessful reload and two separate service restarts. The [recorded events](D:/outputs/hx-parity-20261227/refresh-repair.jsonl), [independent score](D:/outputs/hx-parity-20261227/refresh-repair.json) and [serial hash](D:/outputs/hx-parity-20261227/refresh-repair-uart.json) agree. At 15 s after kiosk exit and again 45 s after the reload handler, the kiosk remained absent while status still read live and loaded. Restarting Sway restored a loaded kiosk in **5.789 s**. A separate coordinator restart took **6.650 s** while preserving the desktop. The session remained healthy and loaded 20.061 s later. Both STOP indicators stayed latched at every observation, and the backing disk hash stayed unchanged.

**Recovery drill at `06e33c90fb`.** A separate overlay reproduced the stale status after kiosk loss. The [eleven recorded events](D:/outputs/hx-parity-20261227/input-repair.jsonl), [independent score](D:/outputs/hx-parity-20261227/input-repair.json) and [serial hash](D:/outputs/hx-parity-20261227/input-repair-uart.json) agree. The kiosk remained absent after 15 s and another 45 s after the reload request. Its status still said live and loaded. A Sway restart returned a loaded kiosk in 6.458 s. A separate coordinator restart took 7.180 s with the same desktop. Reload then worked and the session was healthy at the next check 20.086 s later. Every observation after STOP showed both indicators, and the backing image digest stayed unchanged.

**The earlier `f510b373d5` recovery drill checked page readiness.** The [raw observations](D:/outputs/hx-parity-20261227/desktop-repair.jsonl) and [replayed checks](D:/outputs/hx-parity-20261227/desktop-repair.json) use the same verified disk and a new overlay, with the recovery script from `faa229a30f12a425da8a586f10e805492b04c3f7`. The exclusive lock refused an initial launch while another guest held the slot. It made no VM changes. In the completed run the deployed Sway STOP handler latched both the marker and coordinator state. The kiosk host was then terminated. At 15 seconds its status file still said live and loaded while no kiosk, mapped window or WebKit child remained. Invoking the normal Sway reload handler left it absent 45 seconds later. Both handlers ran through Sway IPC. The main firmware tests separately exercised the STOP key bindings.

Restarting Sway returned one mapped client, a new kiosk and WebKit renderer, loaded page and healthy coordinator in 6.371 seconds, without changing the coordinator PID. Restarting the coordinator separately took 8.411 seconds while preserving the new Sway and kiosk PIDs. A subsequent reload of the live kiosk advanced generation from 1 to 2. The final observation 20.088 seconds later still found loaded content, PipeWire, WirePlumber and authenticated coordinator health. Both STOP indicators remained true at every sampled point after the latch. No STOP reset or effect request was made. The disk hash stayed unchanged. All 15 damaged copies of that log were rejected. These times describe one run. Input reliability and post-repair export still need separate qualification.

**Corrective recovery drill at `673b5df487`.** On a separate overlay I repeated the STOP latch, kiosk termination, unsuccessful reload and two service restarts. [Saved events](D:/outputs/hx-parity-20261227/corrected-repair.jsonl), [independent verdict](D:/outputs/hx-parity-20261227/corrected-repair.json) and [11-event serial comparison](D:/outputs/hx-parity-20261227/corrected-repair-uart.json) agree. The live and loaded status was stale with the kiosk gone after 15 seconds. The reload request still left it missing after another 45 seconds. Restarting Sway restored a loaded page in **7.737 seconds**. The coordinator restarted separately in **5.779 seconds** without losing the desktop. A subsequent page reload worked. The page and authenticated coordinator were ready 20.064 seconds later. Every observation from the initial latch showed both STOP indicators set. The backing hash matched on exit. Fifteen modified copies were rejected. These measurements require the test-only service and do not create an operator login.

**Why the first graphics and sound run was insufficient.** The [first run](D:/outputs/hx-parity-20261227/native-session-initial.jsonl) at probe revision `25382d6c` used a fresh guest, one GTK window and no real devices. All 58 typed characters matched in that GTK entry. Two frame samples returned unchanged dark colors instead of the requested pattern. The native PipeWire monitor contained both distinct signals in 31 qualifying 100 ms blocks, but the recorder returned 1 after I sent SIGINT. [PipeWire 1.4.2](https://github.com/PipeWire/pipewire/blob/1.4.2/src/tools/pw-cat.c#L1940-L1961) sets success on a drained stream. Its [signal handler](https://github.com/PipeWire/pipewire/blob/1.4.2/src/tools/pw-cat.c#L836-L859) quits the loop without setting that flag. The [strict checks](D:/outputs/hx-parity-20261227/native-session-initial-checks.json) correctly did not award a clean pass. I replaced the theme-colored widgets with opaque pixel buffers, moved sampling until after text entry and selected a fixed-length recording. This changes multiple variables and cannot identify the cause of the first visual failure.

**The next session check separated input, visibility and audio.** With [probe revision `0ca9e47a`](D:/outputs/hx-parity-20261227/native-session.jsonl), the non-root GTK client initialized through `GdkWaylandDisplay`. The test entry again received exactly 58 of 58 characters while focused. Both 1280 × 720 captures showed the same dark samples despite swapping two opaque color buffers. The window reported mapped and fullscreen but inactive by capture time. X11 did not initialize. I found no X11 socket, `DISPLAY`, session D-Bus address or either expected bus socket. I did find a Pulse socket. The FFmpeg recorder exited `-25` before playback. On this x86-64 Linux system signal 25 is [SIGXFSZ](https://man7.org/linux/man-pages/man2/getrlimit.2.html). The test inherited an 8 MiB file limit. [Pulse client shared memory](https://manpages.debian.org/trixie/pulseaudio/pulse-client.conf.5.en.html) usually uses a 64 MiB allocation. The [verdict](D:/outputs/hx-parity-20261227/native-session-checks.json) credits keyboard input only. It cannot identify which object hit the limit.

**Recovery revision with the kiosk running.** On a clean overlay of `736929ee22`, the [separate Wayland app](D:/outputs/hx-parity-20261227/refresh-focus.jsonl) again received all 58 characters exactly while focused, matching all eight [serial records](D:/outputs/hx-parity-20261227/refresh-focus-uart.json) (3,289 bytes) and an unchanged backing disk. The [scored verdict](D:/outputs/hx-parity-20261227/refresh-focus.json) confirmed `wayland_views_verified: false` (static first window), `x11_initialized: false` (`x11_exit: 0`), `null_monitor_verified: true` with 31 simultaneous 100 ms blocks, identical Sway/coordinator processes and zero physical devices.

**Input revision with the kiosk running.** The [separate Wayland app](D:/outputs/hx-parity-20261227/input-focus.jsonl) received all 58 characters exactly on `06e33c90fb`. Before and after each asynchronous capture, GTK was active, mapped and focused. Sway identified the intended visible fullscreen client at (0, 0) with a 1280 × 720 rectangle and no other visible client. The two half-width widgets were each 640 × 720. The frame counter stayed at 2 at all four observations. Neither sample contained any exact red or blue grid matches, and the target coordinates remained RGB (46, 36, 61) and (7, 6, 14) after the requested swap. The [visual test failed](D:/outputs/hx-parity-20261227/input-focus.json). This does not identify the failing component. The client deliberately exited normally while reporting X11 initialization false. No X11 socket, session-bus environment variable or tested bus socket was found.

**Reopening the app changed the result.** I isolated keyboard delivery from rendering with a new [guest test](./display_case.py), [launcher](./display_lab.py) and [result checker](./display_review.py). All used the same GTK client text, SHA-256 `8b513d1005bded85ffb84a2da11d04545fdc6d1b6c5507dfa1b8769e43f8b043`. Each session had one powered 1280 × 720 guest output. I kept the same Sway and coordinator PIDs during each experiment. The client always ran under the guest desktop account. STOP stayed set once requested. No screenshot left the guest.

- The first [three launches](D:/outputs/hx-parity-20261227/input-visibility.jsonl) at audit revision `ddb3ef320d6120771268ac47a1546128c0aa8f1e` showed a static first window. A launch after STOP with the kiosk still present and a launch 15 s after kiosk loss both showed the expected swap. I [verified ten records](D:/outputs/hx-parity-20261227/input-visibility.json) and rejected [23 altered copies](D:/outputs/hx-parity-20261227/input-visibility-controls.json). This left open whether time, reopening or STOP made the difference.
- I then repeated the test at `62657ee0a5f0a1db31149e24981ad8b5e13701fe`, with **two launches before STOP**. With [an immediate first attempt](D:/outputs/hx-parity-20261227/input-immediate.jsonl), the GTK counter again stayed at 2 and neither color appeared. [All three subsequent launches](D:/outputs/hx-parity-20261227/input-immediate.json) showed both markers in the correct order and reversed them on request. The first success preceded STOP and kiosk loss. Each successful sample found 256 red and 256 blue grid points and the counter advanced from 21 to 24. The [25 rejection checks](D:/outputs/hx-parity-20261227/input-immediate-controls.json) include a changed delay and mismatched STOP state.
- On another clean overlay I [waited 45.082 s](D:/outputs/hx-parity-20261227/input-delayed.jsonl) after observing the loaded desktop. The [delayed first window](D:/outputs/hx-parity-20261227/input-delayed.json) still stayed at frame 2. All three later openings showed the required swap, including the second launch **before STOP** and the one after the kiosk was gone. The checker rejected [25 altered copies](D:/outputs/hx-parity-20261227/input-delayed-controls.json). I [replayed all three logs](D:/outputs/hx-parity-20261227/window-launch-comparison.json) against the exact versions of the test code archived in Git. All 11 test fields received their 58 characters exactly. The first opening in each missed the visible pattern. All eight later openings passed. A 45 s startup wait was insufficient. STOP and kiosk loss were unnecessary for the observed recovery. The guest remained offline with no hardware display, real capture application or external monitor.
- On `736929ee22` (`os-first-speech-736929ee22-01`), both [immediate launch (`--delay 0`, elapsed 0.099 s)](D:/outputs/hx-parity-20261227/refresh-visibility.jsonl) and [45-second delayed launch (`--delay 45`, elapsed 45.075 s)](D:/outputs/hx-parity-20261227/refresh-visibility-45.jsonl) reproduced the exact same pattern. In both [scored verdicts](D:/outputs/hx-parity-20261227/refresh-visibility.json) and [delayed results](D:/outputs/hx-parity-20261227/refresh-visibility-45.json) (13 UART records each, unchanged backing disk, same Sway and coordinator PIDs, STOP preserved), the initial opening accepted all 58 keys (`entry_exact: true`) while returning static dark RGB `[51, 38, 59]` and `[7, 6, 14]` (clock `[1, 1, 1, 1]` at delay 0; `[2, 2, 2, 2]` at delay 45, zero red/blue grid hits), leaving `all_views_verified: false`. All three subsequent openings (`reopened` before STOP, `stopped` and `empty`) displayed swapping red/blue frames (`[238, 16, 8]` / `[7, 20, 238]`, clock `[21, 21, 24, 24]`, 256/256 grid hits). Both independent replay suites rejected 25 of 25 altered copies ([delay 0 controls](D:/outputs/hx-parity-20261227/refresh-visibility-controls.json), [delay 45 controls](D:/outputs/hx-parity-20261227/refresh-visibility-45-controls.json)).

**Operator consequence.** Check a visible change on the intended output before typing anything private. With a disposable client, close and reopen that client if the picture fails. Never close the only recorder or an unsaved project for this check. A launch issue, keyboard issue and whole-compositor failure require different responses. I have no proof that reopening would restore a specific production application.

The same session passed a **virtual stereo** check. FFmpeg captured 240,000 stereo frames at 48 kHz through `auto_null.monitor`. Both expected channels were distinct together in 17 of 50 measured 100 ms blocks. Playback and capture both returned zero. All eight records [matched the serial stream](D:/outputs/hx-parity-20261227/input-focus-uart.json). There was no sound card, camera or microphone, and no portal capture. The kernel, desktop, coordinator and disk checks remained intact.

**Focused retest on the corrective disk.** In the [final measured session](D:/outputs/hx-parity-20261227/native-session-focused.jsonl) at probe revision `66a04e8e`, I retained the test keyboard and kept the entry visible. Both GTK and the Sway tree identified the probe as focused before each sample. All 58 characters matched. The two 1280 × 720 samples were still identical at the target coordinates, RGB (46, 36, 61) and (7, 6, 14). The red and blue blocks should have exchanged sides. This **fails the external window visibility check** on the kiosk session. It does not identify the cause or invalidate the UEFI kiosk’s own tests. GTK also failed X11 initialization without an X server. The original kiosk, compositor and coordinator stayed up.

The monitor test used a private, unprivileged client configuration with `enable-shm=no` and `autospawn=no`, retaining the 8 MiB limit. Both clients returned 0. FFmpeg recorded exactly 240,000 stereo frames with no error bytes or forced stop. The 710 Hz left and 1,570 Hz right signals met the channel-separation threshold together in 20 of the 50 measured 100 ms blocks. That clears the routing threshold of 15 blocks. It does **not** demonstrate uninterrupted capture of the full three-second stimulus. The [scored replay](D:/outputs/hx-parity-20261227/native-session-focused-checks.json) matched all eight serial records and the backing disk hash. It returned 1 overall because the color check failed. The initial and intermediate probe logs need their respective script revisions for full rescoring. The current `--serial-only` check can verify their transcript bytes without changing the code.

**The first sample after STOP found no draft on `736929ee22`.** At audit checkout `3b320decdc248f1eacba43b4fe5d1c60358e8a41` I typed six synthetic characters without submitting on a disposable, unnetworked overlay. The [ten serial records](D:/outputs/hx-parity-20261227/stop-dialog-refresh.jsonl) reproduced all 1,831 bytes. The [disk marker and coordinator](D:/outputs/hx-parity-20261227/stop-dialog-refresh.json) first agreed 1.477 s after STOP. The dialog was closed at 0.027, 1.032, 4.050, 8.005 and 12.048 s after that observation. The kiosk, task IDs and backing hash were unchanged. This is a sample of dialog state, independent of the two Windows viewer trials and their display timing.

**The six-character draft closed on `06e33c90fb`.** I repeated the [same no-submit test](D:/outputs/hx-parity-20261227/stop-dialog-input.jsonl) on a fresh offline overlay. The [replay](D:/outputs/hx-parity-20261227/stop-dialog-input.json) matched all 10 serial events and 1,936 bytes, the helper, launch scripts, disk identity and unchanged backing. The on-disk marker and coordinator first agreed at 0.642 s. The six-letter draft was still open and focused 0.054 s later. The dialog was closed at 1.015, 4.026, 8.019 and 12.038 s after dual confirmation. Same kiosk, same task IDs. This passes the four-second check. The [separate window tests](D:/outputs/hx-parity-20261227/input-window-03.json) include a different starting state where selected text remained visible. Keep the feed private until the screen itself is clear.

**An open native draft survived STOP on `673b5df487`.** Using the [pinned test client](./draft_stop.py) on an offline, disposable copy, I opened an empty field, entered only the six fixed letters `sample` and pressed Super+Escape. The disk marker and coordinator first agreed after 0.501 s. At 0.047, 1.051, 4.017, 8.041 and 12.006 s from that observation the native field reported open, editing and six characters. The PID and task ID checks remained stable. I sent no Enter, click, approval or unlock. This test measured the field length and focus. It cannot establish character equality, immediate pixel state, rejection of a new request or invalidation of an old approval. Do not treat STOP as screen redaction.

The [raw log](D:/outputs/hx-parity-20261227/stop-dialog-673.jsonl) matched the [ten serial records](D:/outputs/hx-parity-20261227/stop-dialog-673.json), all eight startup checks and the backing disk hash. The [evaluator](./draft_summary.py) requires a closed dialog or zero length at 4, 8 and 12 s. Four seconds is a proposed test threshold. **This run failed that test.** On Windows and Linux the [negative controls](./draft_controls.py) exercised three refusal paths, three outcomes and 12 damaged logs. The following read-only replay expects exit 1 and the recorded negative finding. A parser error is not a valid result.

```powershell
$Audit = 'D:/hive-work/hx-parity-1227/docs/creator-audit'
$Py = 'D:/Plans/hexGenieOS/runtime/python-no-build-s0-02-fix/Scripts/python.exe'
$Case = 'D:/outputs/hx-parity-20261227/stop-dialog-673.jsonl'
$Revision = '673b5df4879b8d7735f15270d9f8efc4cba21800'
$Disk = '8eca78738179ec4c6a4c80410ee47017390e243ac2fd545810c9af1e569398b1'
$ProofSlot = 'os-first-speech-673b5df487-01'
& $Py -IB "$Audit/draft_controls.py"
if ($LASTEXITCODE) { throw 'Draft evaluator controls failed' }
$Response = & $Py -IB "$Audit/draft_summary.py" $Case $Revision $Disk $ProofSlot
$RC = $LASTEXITCODE
$Draft = ($Response -join [Environment]::NewLine) | ConvertFrom-Json -ErrorAction Stop
if ($RC -ne 1 -or $Draft.serial_match -ne $true -or $Draft.uart_records -ne 10 -or
    $Draft.latched -ne $true -or $Draft.jobs_unchanged -ne $true -or $Draft.retained_at_last_sample -ne $true -or
    $Draft.clear_from_four_seconds -ne $false -or $Draft.unmodified_base -ne $true) { throw 'Unexpected draft result' }
$Draft.observations | Format-Table elapsed,open,length,focused,no_draft
```

**Replay the three earlier session tests.** Their verifier binds the launcher and guest scripts to each run. Later launcher revisions add a draft test and correctly fail the earlier hash check. I extracted the four original files from each local audit revision using Git and reproduced all three JSON scores exactly. All returned 1 because the visible picture test failed. Only the last run passed the stereo check. Verify the [manifest](D:/outputs/hx-parity-20261227/SHA256SUMS) first, keep the [archived revision and hash index](D:/outputs/hx-parity-20261227/archived-sessions-673.json) with the logs and run the following from the trusted Windows lab. It uses temporary folders on D and leaves the checkout alone.

```powershell
$Root = 'D:/hive-work/hx-parity-1227'
$Py = 'D:/Plans/hexGenieOS/runtime/python-no-build-s0-02-fix/Scripts/python.exe'
$Kit = 'D:/outputs/hx-parity-20261227'
@'
from pathlib import Path
from hashlib import sha256
from tempfile import TemporaryDirectory
from zipfile import ZipFile
from io import BytesIO
import json, subprocess, sys
repo, kit = map(Path, sys.argv[1:])
files = ["session_summary.py", "session_probe.py", "guest_check.py", "lab.py"]
index = json.loads((kit / "archived-sessions-673.json").read_bytes())
for name, rev in [["native-session-initial","25382d6c9b3249e5e8ccefe1c84b9084a1e6faac"],
                  ["native-session","0ca9e47a31378cafbe626757a0ad4210cc99d2bd"],
                  ["native-session-focused","66a04e8e8ac72c73cd7c82f9fbfebde0b85c9a53"]]:
    saved = index[name]
    log = kit / (name + ".jsonl")
    score = json.loads((kit / (name + "-checks.json")).read_bytes())
    assert saved["revision"] == rev and sha256(log.read_bytes()).hexdigest() == saved["sha256"]
    cmd = ["git", "--no-replace-objects", "-C", str(repo), "archive", "--format=zip"]
    buf = subprocess.check_output(cmd + [rev + ":docs/creator-audit"] + files)
    with TemporaryDirectory(dir=kit.parent) as d, ZipFile(BytesIO(buf)) as z:
        assert set(z.namelist()) == set(files)
        for f in files:
            data = z.read(f)
            assert sha256(data).hexdigest() == saved["scripts"][f]
            (Path(d) / f).write_bytes(data)
        run = subprocess.run([sys.executable, "-IB", str(Path(d) / files[0]), str(log),
                              score["commit"], score["disk_sha256"], score["slot"]],
                             capture_output=True, timeout=60)
        assert run.returncode == 1 and not run.stderr and json.loads(run.stdout) == score
        print(name, "matched", "picture", score["wayland_views_verified"], "stereo", score["null_monitor_verified"])
'@ | & $Py -IB - $Root $Kit
if ($LASTEXITCODE) { throw 'Archive, score or transcript mismatch' }
```

**Read the retained timeout evidence without booting a guest.** This should print `incomplete=true`, `observed_continuity=false` and `final_controller_sample` in `failed_checks`. Exit 1 alone is insufficient, since a parsing error also fails. This check treats the original log as read-only.

```powershell
$Audit = 'D:/hive-work/hx-parity-1227/docs/creator-audit'
$Py = 'D:/Plans/hexGenieOS/runtime/python-no-build-s0-02-fix/Scripts/python.exe'
$Original = 'D:/outputs/hx-parity-20261227/corrected-trial.jsonl'
$Review = & $Py -IB "$Audit/trial_summary.py" $Original --interrupted
$Status = $LASTEXITCODE
$Evidence = ($Review -join [Environment]::NewLine) | ConvertFrom-Json -ErrorAction Stop
if ($Status -ne 1 -or $Evidence.incomplete -ne $true -or $Evidence.observed_continuity -ne $false -or
    $Evidence.failed_checks -notcontains 'final_controller_sample') { throw 'Unexpected interrupted-trial result' }
$Evidence | Select-Object incomplete,observed_continuity,failed_checks,guest_seconds
```

**Replay the current STOP and CPU-only results without booting anything.** This uses the saved log and the checkout that produced it. The CPU trial returns 1 from the combined scorer by design. Require exactly the excluded OBS check and verify the independent guest serial channel.

```powershell
$Audit = 'D:/hive-work/hx-parity-1227/docs/creator-audit'
$Kit = 'D:/outputs/hx-parity-20261227'
$Py = 'D:/Plans/hexGenieOS/runtime/python-no-build-s0-02-fix/Scripts/python.exe'
$Slot = 'os-first-speech-736929ee22-01'
$Commit = '736929ee22f4ce1f1edb6d9826e8c0c024e5a602'
$RawSHA = '686d142b2282566fb9e5f2b594156ebeef3fdfcd57de38f4c08d3de25e6b2bdd'
$Check = & $Py -IB "$Audit/draft_summary.py" "$Kit/stop-dialog-refresh.jsonl" $Commit $RawSHA $Slot
if ($LASTEXITCODE) { throw 'STOP evidence did not replay' }
$Draft = ($Check -join [Environment]::NewLine) | ConvertFrom-Json -ErrorAction Stop
if ($Draft.latched -ne $true -or $Draft.jobs_unchanged -ne $true -or
    $Draft.serial_match -ne $true -or $Draft.clear_from_four_seconds -ne $true) { throw 'Review STOP' }
$Draft | Select-Object seconds_to_dual_stop,clear_from_four_seconds
$Log = "$Kit/refresh-cpu.jsonl"
& $Py -IB "$Audit/trial_status.py" $Log $Commit $RawSHA $Slot --replay down
if ($LASTEXITCODE -ne 1) { throw 'Expected a recorded outage with missing desktop and coordinator' }
& $Py -IB "$Audit/trial_status_controls.py" $Log $Commit $RawSHA $Slot
if ($LASTEXITCODE) { throw 'Status reader evidence mismatch' }
$Check = & $Py -IB "$Audit/trial_summary.py" $Log
$Result = $LASTEXITCODE
$Trial = ($Check -join [Environment]::NewLine) | ConvertFrom-Json -ErrorAction Stop
if ($Result -ne 1 -or $Trial.commit -cne $Commit -or $Trial.disk_sha256 -cne $RawSHA -or
    $Trial.observed_continuity -ne $false -or ($Trial.failed_checks -join ',') -cne 'obs_recording' -or
    $Trial.host_obs.requested_seconds -ne 0) { throw 'Unexpected CPU-only evidence' }
$Trial | Select-Object guest_seconds,failed_checks
& $Py -IB "$Audit/trial_controls.py" $Log $Commit $RawSHA $Slot
if ($LASTEXITCODE) { throw 'Recheck the evidence before use' }
& $Py -IB "$Audit/session_summary.py" $Log $Commit $RawSHA $Slot --serial-only
if ($LASTEXITCODE) { throw 'Guest channel mismatch' }
```

**Run a new live trial.** The combined example below requests a new five-minute OBS run. The input and recovery revisions used `--headless-t3 --obs-seconds 0` with the same launcher. For a CPU-only repeat, change 300 to 0 and apply the narrow CPU-only check above to the new log in place of the combined verdict. Never accept a second missing check.

The following examples target the recovery revision. Run only in the dedicated lab after the builder has handed off the exact proof, with no other VM or image job and no ongoing recording. Require spare host storage and GPU capacity, a clean audit checkout with reviewed probes, and matching pins. Run from a fresh private directory under `D:/outputs` with at least 8 GiB free. The trial sets an inherited 256 MiB growth limit per QEMU file. It budgets for a disposable overlay, a normal console and a separate test console, then checks drive space again before recording. The CPU recorder uses a 4 Mbit/s video ceiling and a 2,820 s limit. Its guard requests termination if the private recording reaches 1.75 GiB or available space falls below 6 GiB. A storage abort invalidates the result. This guard affects only the audit recorder. The separate OBS test uses a 4 Mbit/s NVENC target with at most 600 seconds of synthetic footage. The VM limit is 2,700 s and its trial unit allows 1,800 s, separate from normal boot and shutdown. The OBS limit is shorter. Missing overlap fails the check even if a file is later recovered. The diagnostic exercise intentionally interrupts **only** processes in its disposable test environment. Never adapt those interruptions to a real event or a production profile.

```powershell
$Audit = 'D:/hive-work/hx-parity-1227/docs/creator-audit'
$Py = 'D:/Plans/hexGenieOS/runtime/python-no-build-s0-02-fix/Scripts/python.exe'
$Slot = 'os-first-speech-736929ee22-01'
$Commit = '736929ee22f4ce1f1edb6d9826e8c0c024e5a602'
$RawSHA = '686d142b2282566fb9e5f2b594156ebeef3fdfcd57de38f4c08d3de25e6b2bdd'
$Log = Join-Path (Get-Location) 'creator-trial.jsonl'
& $Py -IB "$Audit/control_tests.py"
if ($LASTEXITCODE) { throw 'Parser preflight failed' }
wsl.exe -d hexgenie --user hexgenie --exec /usr/bin/python3 -IB /mnt/d/hive-work/hx-parity-1227/docs/creator-audit/control_tests.py
if ($LASTEXITCODE) { throw 'Relay preflight failed' }
if (Test-Path -LiteralPath $Log) { throw 'Choose a fresh location' }
& $Py -IB "$Audit/receiver_probe.py"
if ($LASTEXITCODE) { throw 'Receiver preflight failed' }
$Writer = [System.IO.StreamWriter]::new($Log,$false,[System.Text.UTF8Encoding]::new($false))
$Writer.AutoFlush = $true
try {
    & $Py -IB -u "$Audit/watch_trial.py" $Slot $Commit $RawSHA --headless-t3 --obs-seconds 300 |
        ForEach-Object { $Writer.WriteLine($_) }
    $Code = $LASTEXITCODE
} finally { $Writer.Dispose() }
if ($Code) { throw 'Trial incomplete. Preserve the log' }
& $Py -IB "$Audit/trial_summary.py" $Log
$ContinuityStatus = $LASTEXITCODE
& $Py -IB "$Audit/trial_controls.py" $Log $Commit $RawSHA $Slot
if ($LASTEXITCODE) { throw 'Review trial integrity before interpreting results' }
if ($ContinuityStatus) { throw 'Missing or failed overlap checks. Review failed_checks and the original log' }
```

The independent review found that a summary could be emitted without controller samples, that the deadlines and working folder needed explicit bounds and that a probe exception could masquerade as downtime. The revised parser requires a healthy starting desktop and an unambiguous outage. Its [synthetic tests](./control_tests.py) now challenge it with 38 changes including a malformed transport, controller timeouts, missing measurements, failed restoration, a stopped receiver, short recording, uncertain clocks and absent controller evidence at the boundaries. A separate blocked-CLI simulation delivered all nine guest markers while preserving all nine T3 responses. A temporary lock test on Linux refused concurrent ownership, a missing file, a directory and an indirect path, then verified release and unchanged contents. A child process also proved that the file-size limit held and was restored afterward. A mock low-space stop and invalidation check passed. With these settings the [bounded receiver retest](D:/outputs/hx-parity-20261227/bounded-receiver.json) received all 260 recorded frames. After deliberately stopping the second receiver at frame 120, the local recording reached 259 frames and decoded successfully.

The full continuity verdict requires at least three complete Windows responses inside the time window, two successful Linux checks from distinct outage phases, advancing OBS, recorder and receiver counters, matching receiver and recording totals, full recording coverage, OBS content verification and a restored guest. A complete log can contain negative results. Read the actual tool outcomes, guest frames, counters, warnings and restoration fields. Treat local page checks, a successful CLI query and an authenticated login from a real peer as separate tests. Compare OBS frame timing and audio at the receiver. Retain host samples before and after any controller update.

**Repeat the recovery drill on a separate clean overlay.** From the same private Windows lab directory, after the preceding VM has fully stopped, re-use the exact `$Slot`, `$Commit`, `$RawSHA`, `$Py` and `$Audit` values above. [The second guest script](./desktop_recovery.py) requests STOP through Sway, exercises both restart commands, and never issues a STOP reset. It intentionally exits the test kiosk and eventually powers off this one disposable test guest. The [read-only verifier](./repair_summary.py) checks service identities, successful page loading, STOP, audio processes, reloading and a final settled observation.

```powershell
$env:WSL_UTF8 = '1'
$Repair = Join-Path (Get-Location) 'repair-trial.jsonl'
if (Test-Path -LiteralPath $Repair) { throw 'Choose a fresh repair log' }
$Writer = [System.IO.StreamWriter]::new($Repair,$false,[System.Text.UTF8Encoding]::new($false))
$Writer.AutoFlush = $true
try {
    wsl.exe --distribution hexgenie --user hexgenie --cd /home/hexgenie --exec /usr/bin/python3 -IB /mnt/d/hive-work/hx-parity-1227/docs/creator-audit/lab.py $Slot $Commit $RawSHA --desktop-recovery |
        ForEach-Object { $Writer.WriteLine($_) }
    $Code = $LASTEXITCODE
} finally { $Writer.Dispose() }
if ($Code) { throw 'Incomplete recovery test. Retain the evidence' }
& $Py -IB "$Audit/repair_summary.py" $Repair $Commit $RawSHA $Slot
if ($LASTEXITCODE) { throw 'Recovery proof incomplete' }
```

**Verify a desktop and audio session without touching the cameras.** Use [the synthetic session probe](./session_probe.py) and [its evaluator](./session_summary.py) with the three matching identities above, on a new temporary overlay. Run one exercise at a time. This probe creates its own unprivileged GTK client on the proof’s Wayland socket and requests two in-memory [grim](https://manpages.debian.org/trixie/grim/grim.1.en.html) samples. It reduces each frame to two center samples, coarse red and blue counts and basic window measurements. Capture runs asynchronously so it does not block GTK’s event loop. Check the recorded frame counter independently. Sway focus and GTK state must agree before and after each capture. No screenshots leave guest memory. It attempts to enter the same fixed 58 characters as the clean BIOS note through the proof’s Wayland keyboard in a focused, non-submitting GTK entry. This step requires focus on the probe’s own client and uses no Enter key. Check `gtk_entry_exact` independently of the two colors and the sound result. It also requests an X11 initialization in the empty test environment. The trial does not manufacture an X server or supply a `DISPLAY` value. Inspect socket presence and the actual kiosk session separately.

For sound, the probe requires no capture devices, no sound card, one virtual `auto_null` sink, zero audio sources and the expected local Pulse-compatible socket. It plays the generated stereo signal using [pw-play](https://manpages.debian.org/trixie/pipewire-bin/pw-cat.1.en.html). The current probe configures only its short-lived Pulse client for socket transport and captures only `auto_null.monitor` through [FFmpeg’s Pulse input](https://ffmpeg.org/ffmpeg-devices.html#pulse) with the [local server address](https://manpages.debian.org/trixie/pulseaudio/pulseaudio.1.en.html) specified. Require clean exits, no recorder errors, exactly 240,000 stereo frames at 48 kHz signed 16-bit and at least 15 simultaneous 100 ms blocks containing the correct distinct signals. This tests software routing. It cannot measure hardware monitoring latency, camera sync, echo or OBS portal access.

```powershell
$env:WSL_UTF8 = '1'
$Session = Join-Path (Get-Location) 'session-test.jsonl'
if (Test-Path -LiteralPath $Session) { throw 'Choose a fresh session log' }
$Writer = [System.IO.StreamWriter]::new($Session,$false,[System.Text.UTF8Encoding]::new($false))
$Writer.AutoFlush = $true
try {
    wsl.exe --distribution hexgenie --user hexgenie --cd /home/hexgenie --exec /usr/bin/python3 -IB /mnt/d/hive-work/hx-parity-1227/docs/creator-audit/lab.py $Slot $Commit $RawSHA --session-test |
        ForEach-Object { $Writer.WriteLine($_) }
    $Code = $LASTEXITCODE
} finally { $Writer.Dispose() }
if ($Code) { throw 'Session trial incomplete. Retain evidence' }
& $Py -IB "$Audit/session_summary.py" $Session $Commit $RawSHA $Slot
if ($LASTEXITCODE) { throw 'Inspect the display and monitor results separately' }
```

**Check first launch and relaunch separately.** Use the same unprivileged lab, exact boot receipt and clean audit checkout. Run after the other VM has fully stopped and the builder has released the proof lock. Each run uses its own network-free test overlay and fresh short-lived GTK processes. It first tries an ordinary launch and a second one. It then latches STOP, tests with the kiosk still present, checks the on-disk marker and coordinator again, terminates only the identified test kiosk and tries the same client after the kiosk is gone. The VM shuts down without clearing STOP. These controlled faults must never target a real show. The first run below starts as soon as the page is ready. The second waits 45 s. The visibility scorer returns 1 if any window missed the pattern, even if later launches succeeded. Examine the individual results and require a matching serial record.

```powershell
# Reuse the private lab variables $Audit, $Py, $Commit, $RawSHA, $Slot above.
$env:WSL_UTF8 = '1'
foreach ($Delay in 0,45) {
    $LogView = Join-Path (Get-Location) "window-$Delay.jsonl"
    if (Test-Path -LiteralPath $LogView) { throw 'Choose an unused test directory' }
    $W = [IO.StreamWriter]::new($LogView,$false,[Text.UTF8Encoding]::new($false))
    $W.AutoFlush = $true
    try {
        wsl.exe --distribution hexgenie --user hexgenie --cd /home/hexgenie --exec /usr/bin/python3 -IB /mnt/d/hive-work/hx-parity-1227/docs/creator-audit/display_lab.py $Slot $Commit $RawSHA --delay $Delay |
            ForEach-Object { $W.WriteLine($_) }
        $Code = $LASTEXITCODE
    } finally { $W.Dispose() }
    if ($Code) { throw 'Incomplete display drill. Keep the log' }
    $Output = & $Py -IB "$Audit/display_review.py" $LogView $Commit $RawSHA $Slot
    $Code = $LASTEXITCODE
    if ($Code -notin @(0,1) -or -not $Output) { throw 'Invalid display record' }
    $Score = ($Output -join [Environment]::NewLine) | ConvertFrom-Json -ErrorAction Stop
    if ($Score.serial_match -ne $true -or $Score.delay -ne $Delay -or
        $Score.all_views_verified -ne ($Code -eq 0)) { throw 'Incomplete verification' }
    $Score.tests | ConvertTo-Json -Depth 8
    if ($Code) { Write-Warning 'At least one launch failed. Keep the external-app gate closed.' }
}
```

**Test a new disk with the same fixed draft.** Use the same fresh lab directory and verified `$Commit`, `$Slot`, `$RawSHA`, `$Audit` and `$Py` as above. Run the controls first. An unreviewed keyboard helper, an existing dialog, missing focus or a non-proof environment must stop the test. Keep the guard intact if the candidate changes. A read-only log replay is sufficient to inspect the earlier result.

```powershell
& $Py -IB "$Audit/draft_controls.py"
if ($LASTEXITCODE) { throw 'Draft controls failed' }
$env:WSL_UTF8 = '1'
$StopLog = Join-Path (Get-Location) 'draft-stop.jsonl'
if (Test-Path -LiteralPath $StopLog) { throw 'Choose a fresh draft log' }
$Writer = [System.IO.StreamWriter]::new($StopLog,$false,[System.Text.UTF8Encoding]::new($false))
$Writer.AutoFlush = $true
try {
    wsl.exe --distribution hexgenie --user hexgenie --cd /home/hexgenie --exec /usr/bin/python3 -IB /mnt/d/hive-work/hx-parity-1227/docs/creator-audit/lab.py $Slot $Commit $RawSHA --draft-stop |
        ForEach-Object { $Writer.WriteLine($_) }
    $Code = $LASTEXITCODE
} finally { $Writer.Dispose() }
if ($Code) { throw 'Draft trial incomplete. Retain evidence' }
& $Py -IB "$Audit/draft_summary.py" $StopLog $Commit $RawSHA $Slot
if ($LASTEXITCODE) { throw 'Draft retained or proof incomplete. Read the transcript' }
```

**Cross-check serial capture separately.** I reconstructed the guest’s original test-channel bytes, including the serial line endings, and compared their length and SHA-256 with the VM record. Both earlier `f510b373d5` logs matched in full, with [31 events for the outage](D:/outputs/hx-parity-20261227/guest-trial-uart.json) and [11 for recovery](D:/outputs/hx-parity-20261227/desktop-repair-uart.json). The session evaluator rejected 17 malformed copies and distinguished nine missing or failed results on both host systems. This verifies internal agreement. Keep a separately trusted copy of the final checksums to detect later changes.

```powershell
foreach ($Journal in @($Log,$Repair,$Session)) {
    & $Py -IB "$Audit/session_summary.py" $Journal $Commit $RawSHA $Slot --serial-only
    if ($LASTEXITCODE) { throw 'Do not rely on a partial or mismatched guest transcript' }
}
```

### What remains outside this audit

No production configuration, accounts, real projects, vault content, publishing destinations, live cameras, microphones, license activations, driver installations, release keys, boot partitions or production Postiz data were changed. The reviewed commands for future staging are separate from measured results. This report is a private compatibility and recovery assessment. It does not authorize a release, public stream, privileged install or hardware cutover.
