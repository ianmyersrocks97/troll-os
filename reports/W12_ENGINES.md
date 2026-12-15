# W12 | Keep W08 media and scalar geometry

**EXTEND** the two reviewed experiments with a [test-only comparison](../tools/tests/test_engine_choice.py).
**Experiment PASS. Activation NOT_RUN.** The faster PCM kernel changed samples.
NumPy gave the same three meshes and cost more per complete child.
No change to [ownership](W01_OWNERSHIP.md), [W08](W08_NATIVE.md),
[W10 provisioning](W10_PROVISIONER.md), providers, authorization or defaults.

## Rule before timing

Require the accepted sources, inputs, historical controls, current pin checks,
fresh authorized execution, exact results and full paired observations. Stop on
missing, mixed, stale, malformed, denied or over-budget evidence. Never reroute a
denial. Discard an incorrect candidate regardless of speed. Compare medians of
complete child wall time within each family. Prefer the incumbent on ties.
Even a correct candidate winning every pair and the pooled warm median earns
only further review. A startup-only advantage or inconsistent pairs cannot do
that. Keep the existing path in every case.

## Evidence

* **HIVE-323/324, [mono WAV](W12_PCM.md).** The [W08 contract](W08_MEDIA.md)
  covers unsigned expansion, exact trim and sample peak normalization.
  All 16 complete W08 outputs agreed with the trial oracle over 98,617
  frames. The driver verified the in-memory conversion → crop → half-gain chain,
  16 scoped grants, 16 reauthorized replays and empty result directories.
  Both engines received 230,424 bytes and returned 197,938 per batch.
  All rates, lengths and peaks agreed. **audioop failed** on 24,580 samples
  in six cases, each one step low. The tie, thirds and edge cases accounted
  for 1, 2 and 1. At half gain the input `[-2,-1,0,1,2]` gave
  `[-1,-1,0,0,1]` instead of `[-1,-1,0,1,1]`. The rollup checks all three
  complete WAV hashes for this witness and the full ordered case and reference
  digest across all 16 cases. The quarter-gain chunks contributed 6,144,
  10,240 and 8,192. Their 24,576 differences over the signed 16-bit domain
  agree with the **separate** retained five-gain probe. It found 16,384,
  24,576, 28,672, 30,720 and 31,744 changes at divisors 2 through 32 by
  doubling. Its 132,096 changes overlap the batch and cannot be added to it.
* **HIVE-261, [closed prisms](W12_GEOMETRY.md).** Scalar and NumPy 2.4.6
  both passed. Each batch used 4,577 input bytes and produced 13,652 bytes
  of binary STL. The independent decoder checked ordered corners, outward
  normals, seams, bounds and signed volume. The rollup matches all three
  digests against the independent face proof and retained scalar replay.
  Dimensions 5×7×4, 15×4×17 and 60×900×5 gave volumes 140, 850 and 179,950.
  Accepted controls denied every one of 268 coherent face and normal
  reversals, a broken seam preserving volume and bounds, and two order
  substitutions. The earlier tetrahedron controls also preserved dimensions
  and volume in 12 bad orientations. Those are separate historical controls.
  Four new scalar runs matched, including both scalar replays in BA pairs.

## Timing and review cost

Run `ea768aa4f39a`, milliseconds, median (minimum–maximum). Four fresh
processes per arm in AB, BA, BA, AB pairs, with one first batch and five
warm batches each. Recomputed from the 4 first and 20 warm observations per
arm. Fresh processes share OS caches. Load and scheduling can change ranks.

| Arm | Launch to entry | First batch | Warm batch | Entire child |
|---|---:|---:|---:|---:|
| W08 | 31.85 (31.21–34.24) | 13.27 (13.01–13.58) | 13.01 (12.37–13.85) | 587.49 (583.43–591.38) |
| audioop | 18.19 (18.04–20.05) | 0.513 (0.497–0.532) | 0.422 (0.395–0.481) | 120.75 (118.87–122.80) |
| Scalar | 32.41 (31.43–33.48) | 1.397 (1.355–1.751) | 1.229 (1.201–1.618) | 973.70 (962.84–986.42) |
| NumPy | 34.71 (32.40–36.91) | 0.933 (0.921–0.952) | 0.644 (0.616–0.790) | 1,241.99 (1,227.32–1,266.21) |

Wall covers startup, admission, imports, repeated work, verification, pipe
transfer and exit. Outer trials took 5.084 s for media and 9.871 s for
geometry. W08 checks structure inside its kernel and uses the admitted
environment with site enabled. The built-in uses prevalidated offsets
and system Python without site. It adds no package and reports deprecation
for removal in 3.13. An extra traced batch peaked at 2,435,445 and 264,929
bytes respectively. Only W08 ran the real permission path. Its separate
host took 1,565.07 ms, with 76.83 ms in initial submissions including
1.36 ms of gateway time. There is no end-to-end audioop route.

Scalar integer operations and packing are directly inspectable. The
vector path adds array layout, int64 bounds and native runtime review.
Both pay about 525 ms setup including the same payload checks. NumPy
import alone cost 256.28 ms median (253.62–268.94). Its verified RECORD
covers 1,062 checked files totaling 41,713,113 bytes with 21 native files
and 17 notices. Two unused launchers stay excluded. Preserve the upstream
notice and native redistribution questions in the geometry report. No
license clearance, new scan, RSS, VRAM or disk high-water measurement.

## Reproduction and limits

Use the private continuation checkout at
`D:/hive-work/hx-resume-20261213/integration` and Windows CPython 3.11.9
from `C:/Users/ianmy/AppData/Local/Programs/Python/Python311`.
The local evidence directory is `ledger/overseer/packets/`. Keep the
W12/a1 preflight JSON, reviewed W05 and W08 inputs used by the children,
and these accepted packets with exact integration and review pins.

| Packet | Accepted revision | Additional historical proof |
|---|---|---|
| W12-PCM/a1 | `161163e8a7439ab828ba0ef2b86695e78146fa44` | after-independent-rounding.log |
| W12-GEO/a1 | `6a793626c540af106ee30305abfe9e34e02ad114` | after-faces.log |

Both packets require their hash-bound after-test, after-contract and
after-security logs for replay detection, counterexamples and controls.
The previous denial test recorded 15 revoked grants, one workspace STOP and
zero candidate commands. The previous geometry security test ran a separate
verified scalar replay. No command from these records executes. Only two
fixed `-IB` test drivers run, with their own private scratch, startup checks,
authority and original budgets. The outer test checks STOP and pins at
boundaries, limits each driver to 80 s and 16 KiB, and allows 150 s total.
Uniform LF or CRLF is allowed for tracked text. Binary and private evidence
pins are exact. It accepts only successful fresh pipes with empty stderr,
binds their bytes to one run nonce, family, revision, driver and measured
interval, and checks scratch cleanup. These local digests depend on stable
trusted startup, checkout and installed files. They provide neither signed
attestation nor a hostile-code sandbox. No publication path is exercised.

| Command from root | Exit | Seconds | W12/a1 |
|---|---:|---:|---|
| `python -IB tools/tests/test_engine_choice.py test` | 0 | 15.102 | builder-test.log |
| `python -IB tools/tests/test_engine_choice.py contract` | 0 | 0.186 | builder-contract.log |
| `python -IB tools/tests/test_engine_choice.py security` | 0 | 0.225 | builder-security.log |

Contract rejected 38 edits plus malformed and stale reports. Its artificial
ties, slower correct candidate and fast wrong output are controls only.
Security tested STOP, deadline, changed pins, swapped runs, false authority,
bad capture bindings and false fallback. Neither control suite launches a
child. Inspect the test log for raw samples and the recomputed ranges.

The [acquisition list](../docs/ACQUISITIONS.md) and [build plan](../BUILD_PLAN.md)
still leave Sculta, Blender, build123d, manifold3d, trimesh and X17 Palette Grid
outside this pinned comparison. No admitted engine pin or reviewed route here
for those tools. This evidence cannot qualify Photoshop, general CAD or
geometry, arbitrary audio, perceived loudness, video, document conversion,
native devices, open user workloads or a release.
