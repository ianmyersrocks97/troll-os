# Fedora 44 minimal bootc candidate: metadata research (2026-12-17)

Scope: research only. Anonymous public GET/HEAD of Fedora/Quay/GitLab metadata. No layers, no images, no boots, no signing, no Git writes, no existing file changed. Saved metadata (about 13 MB, mostly one SPDX file) is under `D:/hive-work/genesis-checks-1217/fedora-min`. No legal conclusion is made (D13: nothing AGPL ships; counsel signs).

Check it: `python -I -B verify_fedora_min.py` (exit 2 = consistent, blockers remain) and `python -I -B test_verify_fedora_min.py` (18 tests, offline).

## Verdict

A Fedora 44 bootc image far smaller than the current `ublue-os/base-main` base exists and can plausibly clear both blockers. It cannot be called cleared yet. The 60 GB result depends on a layout change, and the signed trial depends on a trust step I could not do without downloading layers.

## Candidates (all identities hash-verified from raw registry bytes)

| | A. `quay.io/bootc-devel/fedora-bootc-44-minimal` | B. `quay.io/fedora/fedora-bootc:44` (= `registry.fedoraproject.org/fedora-bootc:44`) |
|---|---|---|
| Role | Fedora bootc project "minimal" tier, Konflux dev registry. Upstream README: "location and naming is subject to change". Fedora docs say minimal is "not currently shipped as a distinct container". | Official published "standard" tier (Pungi-IoT then cloud-image-uploader). Both registries serve the identical index. |
| Index (pin this) | `sha256:ab9dc30a567cf8f3173e7a3ec9e86883dbd7425fc05e471abd77af218cc27a4b` | `sha256:4156140fab1f29007e4ab10bc892aab39ceac7517963e5b25a388fe2c563b02e` |
| amd64 manifest | `sha256:1f8cdde337f8cb5d15b6cb7a715250b473be06a43d8d31390e59c746b4f9ff5d` | `sha256:3ba51eda4de9d8fff84fecff3e93af2ff0c134927c76ff0022968f53c681f3db` |
| Layers / compressed | 2 / 437,930,216 B | 65 / 1,055,242,124 B |
| Kernel | `kernel-core 7.3.8-200.fc44` (from SBOM) | 7.3.9-200.fc44 (label) |
| Source rev | `c880c9dc9036d70f28adee67b90e0f886f28ca9c` (label = provenance commit) | none in labels |
| Upstream signature | cosign key-based `.sig` on index and amd64 manifest; payload binds the exact digest | none: no `.sig` tag, referrers empty, no lookaside file found |
| Provenance / SBOM | SLSA v0.2 DSSE (`reproducible: false`, completeness all false) and SPDX 2.3 | none attached |

Current base for scale: `base-main` 259 layers, 3,053,921,960 B compressed, plus akmods 813,606,070 B. NVIDIA akmods are built for kernel 7.3.6 and match neither candidate; a CPU-only trial drops them. The old `openssh-server` RPM closure is also not in candidate A (not in its SBOM).

## AGPL blocker (declared metadata only, not a clearance)

- Candidate A SBOM (hash-verified blob `sha256:9d834ecb…f95b`): 240 RPMs, every one with a declared licence, and the string "agpl" occurs 0 times anywhere in the 12 MB document.
- Not resolved: 180 Go modules inside `podman`/`skopeo` have `NOASSERTION` (their RPMs declare `Apache-2.0 AND BSD-2-Clause AND BSD-3-Clause AND ISC AND MIT AND MPL-2.0`), 1,329 kernel-module entries and 10 RPMs use `LicenseRef-*` GPL/MIT-dual labels, 3 OCI and 1 generic entries are `NOASSERTION`. This repo's gates (`license_gate.py`) treat NOASSERTION/unknown LicenseRef as unresolved, so they will fail closed until each class is dispositioned. The verifier pins these exact counts.
- Candidate B has no SBOM, so its AGPL status cannot be assessed from metadata.
- The application payload (LiteLLM and friends, incl. `ddtrace-internal` with no licence text) is a separate existing blocker and is unchanged by the base choice.

## 60 GB blocker (arithmetic from the receipts; expanded size unmeasured)

Old recipe: 43,002,783,744 preserved + 5,368,709,120 overlay + 12,884,901,888 target = 61,256,394,752, which is 1,256,394,752 over before any layer. Swapping the base does not change that by itself. Staged compressed bytes added per candidate (layers + 1,843,200 context + 208,913,927 bootc-image-builder):

| | deficit vs 60 GB, old layout | largest target disk that fits | 10 GiB target |
|---|---|---|---|
| A with bib | 1,905,082,095 | 10,979,819,793 | fits, margin 242,401,553 |
| A, `bootc install to-disk`, no bib | 1,696,168,168 | 11,188,733,720 | fits, margin 451,315,480 |
| B with bib | 2,522,394,003 | 10,362,507,885 | does not fit (-374,910,355) |
| B, no bib | 2,313,480,076 | 10,571,421,812 | does not fit (-165,996,428) |

Only candidate A fits, and only if the target disk is reduced from 12 GiB to about 10 GiB with the overlay unchanged. Unauthorized alternative already on record: counting the backing file once gives 55,303,956,480 before staging, margin 4,047,356,177 after A is staged (diagnostic, `authorized: false`). These figures exclude extracted size (unmeasured) and any application payload.

## Trust findings

- Fedora 44 RPM key: `RPM-GPG-KEY-fedora-44-primary` from `src.fedoraproject.org/rpms/fedora-repos` (sha256 `93642aec…c18a`), armor CRC valid, v4 fingerprint recomputed as `36F6 12DC F27F 7D1A 48A8 35E4 DBFC F71C 6D9F 90A6`, matching the fingerprint already pinned in `os-pins.yaml` for the Fedora Cloud guest. The same key file is on both `rawhide` and `f44`. It is not among the four keys in `os-image/pins/rpm-gpg` (those cover the old NVIDIA/openssh closure).
- Candidate A signature: payload and manifest bind to the exact digests and the DER shape is sane, but signer `SHA256:3+PomDaRt4L952Jh/EljmSu11AMZ6TRWPmbzMpV50BA` (Konflux Tekton Chains) has no public key published beside the image or in the base-images repo or docs I read. The signature is **unverified**.
- Candidate B has no upstream signature at all; trust is TLS plus a pinned digest.
- No RPM or layer signature can be checked from metadata (see below).

## Hard prerequisite to a signed offline trial

One owner-authorized step that this research was not allowed to do, then one decision:

1. **A single digest-pinned layer fetch into the disposable builder** (candidate A: 437,929,773 B + 443 B; verify each blob sha256 equals the pinned digest and the unpacked tar equals the pinned `diff_id`; run `rpmkeys` against the pinned Fedora 44 key for all 240 RPMs; record the expanded size). Until then there is no verified trust root (upstream cosign key unavailable), no RPM signature check and no expanded size. After it, the local dev key (`os-image/keys/hexgenieos-dev-cosign.pub`, default-reject `policy.json`) can sign the locally held copy; that signature attests our own verified bytes, not Fedora's.
2. **A reviewed layout decision**: target disk at about 10 GiB (or the count-once accounting) with the measured expanded size fitting inside the overlay. Neither is granted anywhere I read, and I changed no accounting rule.

Also needed but smaller: a plan for the mutable dev tags (mirror by digest as a local OCI archive, since `latest` and the tier location can change), a disposition for the unresolved licence classes under D13, and a note that A's kernel (7.3.8) differs from the old NVIDIA-matched 7.3.6.

## Unverified here

Expanded size; layer bytes; RPM signatures; whether bib or `bootc install to-disk` accepts a 10 GiB target; boot, rollback and greenboot on A; whether tag `ab9dc30a…` stays retrievable. Candidate A is a development-registry artifact, so choosing it over the official image is a risk call for the owner, not a finding.

## Fetched sources (anonymous GET only)

`quay.io/v2` (anonymous pull token, manifests, config and the three small blobs for A, plus the SPDX blob) · `quay.io/api/v1` tag listings · `registry.fedoraproject.org/v2` and sigstore path probes (404) · `docs.fedoraproject.org/en-US/bootc/*` · `gitlab.com/fedora/bootc/base-images` (README, RELEASE.md, manifests, tekton file, via API/raw) · `src.fedoraproject.org/rpms/fedora-repos` (key). Quay's `/security` endpoint returned `queued` and was discarded.
