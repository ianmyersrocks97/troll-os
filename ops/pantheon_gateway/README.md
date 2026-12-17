# W14 gateway staging and diagnostic

Pantheon WO-01 / WO-14, W07, W28, W14-GUEST. The direct CPU benchmark and gateway trial have separate scopes. No HIVE seat was admitted.

The [offline verifier](stage.py) rechecks the exact LiteLLM 1.113.3 index, Linux AMD64 manifest, config and all 30 compressed layers. The original signature verdict comes from [pins.yaml](../../pins.yaml). There was no fresh signature verification. The [local OCI layout](../../artifacts/pantheon-gateway/oci) contains 838,090,937 bytes. Staging is inert and cannot activate the service.

The [capacity probe](../../artifacts/pantheon-gateway/capacity1.json) observed Podman in rootless overlay mode and 4,074,708,992 bytes of free graph storage in a fresh Fedora 44 guest. The combined diagnostic uses the exact Nanbeige model, two CPU variants from the pinned llama.cpp package and the local tokenizer cache. The 871,741,440-byte tar and model fit the 3,500 MiB guest RAM disk. The estimate leaves 4,527,104 bytes after rounding files to pages. Disk consumption while importing layers is separate.

| Trial | Observed outcome | Host observation SHA-256 |
| --- | --- | --- |
| [capacity1](../../../14/guests/capacity1/host-observed.json) | Rootless capability query passed | 1208de5daa9b361edccb34804d174058975d40f34b638ddce426f4afbbf0fda9 |
| [gw1](../../artifacts/pantheon-gateway/gw1.json) | Engine query exceeded the 10-second limit | 51ec4ac1d373be3f74dfe1298751c1983aef52a8736f27a66ec7c4a8d5936dce |
| [gw2](../../artifacts/pantheon-gateway/gw2.json) | Engine ready at 12.236 seconds. Local OCI import exceeded 70 seconds. No inference. | b7fcc5125eb56a0ba7e249a0e9fc84ecf3fca4914b9ab1f251569f75390a899c |

The first two combined trials returned payload exit 2. The second VM shut down normally after 154.588 seconds with 701,562,880 bytes of overlay allocation. File and URL canaries were denied. No network adapter, GPU, host mounts or persistent guest scratch were observed. The incomplete import established no authenticated request, invalid-key refusal, named backend, fallback or HIVE job result.

## Narrow gateway profile

The [payload wrapper](../../os-image/scripts/a2_guest_probe.py#L209) keeps the 120-second standard timeout. W14 task revision b26c1ae6d9b2006c65e051f1867660cb84221488 set a 420-second limit for a clean model run with the exact gw3 path and digest. Its internal import limit is 320 seconds. The [VM guard](../../os-image/scripts/a2_boot.py) stays at 550 seconds.

[gw3](../../artifacts/pantheon-gateway/gw3.json) verified the exact rootless image ID after importing it in 146.199 seconds. The guest reported 2,882,138,112 bytes of free root storage afterward. Podman then exited 125 at stage 7 before the gateway was ready. The VM shut down normally and erased scratch. The host observation digest is dba18a23d61952956d1f2be3fe43f78b8ff46d140621f0ec6015cd2399cbc5cc.

## Rootless launch controls

Both isolated controls used a tiny image created inside Fedora from its own true executable, loader and C library. No weights or gateway keys were used. The [options1 receipt](../../artifacts/pantheon-gateway/options1.json) records eight successful runs, covering every combination of explicit cgroup handling, temporary filesystem and read-only fixture bind. All ran as UID 65532 with no added privileges or capabilities and only the VM loopback. The host observation SHA-256 is beeb610c54c0779eb73cd9b3a41914c6c2b4002048bad68fe93f32b3f916ff38.

The [home1 receipt](../../artifacts/pantheon-gateway/home1.json) isolates the exit 125 cause. Its host observation SHA-256 is 8fb2cbd7d17a6a2268f3df081b838910f3285ba7a98cc69097f503825d882d22.

| Podman home | Container home | Rootless storage | Exit |
| --- | --- | --- | --- |
| Guest home | Guest home | Guest home | 0 |
| /tmp | /tmp | /tmp | 125 |
| Guest home | /tmp | Guest home | 0 |

The home probe also reported errno 39 while closing a temporary directory still used by the rootless engine. The VM shut down and the host confirmed no scratch remained. The new gateway probe separates the engine runtime from temporary key cleanup. W14 revision 04a0f2f00a3f627ce81ad62ac65b8ff5d934225e pins this change to the exact gw4 path and digest. The 420-second payload limit, 550-second VM ceiling and security checks remain unchanged.

## Authenticated guest diagnostic

The [gw4 host review](../../artifacts/pantheon-gateway/gw4.json) verified [the fresh guest observation](../../../14/guests/gw4/host-observed.json) with SHA-256 10554ddf7aa3bd250904fcd276603c16e6c37b032a1d8caa6b1811b7669f2fa2. The rootless OCI import took 137.276 seconds. The payload took 185.989 seconds and the VM shut down normally at 256.993 seconds. The host verified that scratch was gone.

| Request | Observed result |
| --- | --- |
| Missing or invalid master key | HTTP 401 in both cases |
| Authorized local-second | HTTP 200, answer 4, 36 input tokens, 4,999 ms |
| Authorized hive-default with an absent primary on port 18889 | HTTP 200, answer 4, 36 input tokens, 553 ms |
| Authorized local-second after backend shutdown | HTTP 500 |

The direct response model field did not match either expected backend spelling. The fallback response matched. The test recorded only a boolean comparison, so the returned direct label is unknown. Both routes targeted the one CPU worker on port 18887. This establishes a routing fallback only. The second request repeated the first prompt, so the elapsed times do not compare candidate quality or performance. There was no second model, HIVE permission decision, task persistence or seat promotion. Log keyword flags include the intentionally denied calls and the backend shutdown negative test. No raw log text or secret was exported.

## Read-only reproduction

Run the following from the a2 integration root. The VM review reads a retained witness and the previously generated archive. It performs no launch.

```powershell
$py = 'D:/Plans/hexGenieOS/runtime/python-no-build-s0-02-fix/Scripts/python.exe'
& $py -IB ops/pantheon_gateway/stage.py
& $py -IB ops/pantheon_gateway/review.py gw4 d6ab64fe7f8da2d2095393548ba4c98985d257bc4494887548cb864efc381070
```
