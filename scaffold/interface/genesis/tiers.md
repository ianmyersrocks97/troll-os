# S6 · Tier preview

**EXTEND** the existing [desk profiles](../profiles.mts) and HIVE’s read-only edition projection. The self-contained desk can change its presentation, show a position description and estimate a memory requirement. The live HIVE job queue, model dispatch and authority store are disconnected. No edition, model qualification, lease or extra permission is earned by selecting a view.

## Integration

- Add `tierPanel({navigate,signal})` to the panel map. It returns an array of DOM children and uses [the shared controls](controls.mjs) and [scoped CSS](tiers.css).
- Read `selectedTier()` for the footer. It returns `Butler`, `Genie` or `Pantheon`. Refresh on the document event `hexgenie-tier-change`. The event detail has only a `tier` display name.
- The view starts at Butler unless the owner previously chose **Remember**. That action stores only the selected identifier under `hexgenie.v1.tier`. Replacing the saved choice and resetting it require confirmation. Declining leaves it untouched. The example memory values are temporary.
- Use the arrow keys on the selected radio button to switch views. The short level-up illustration is a preview. Skip ends it immediately. Reduced motion bypasses it. Pantheon’s five-lobe illustration follows Board 06 and does not represent five active jobs.

## HIVE source

The original desk’s `profiles.mts` supplies the three names. The current HIVE `slot_registry.project_interface` supplies the edition ceiling and visible position list. At the default ceiling, each view has the same authority map and the same seven controls. The offline panel shows role descriptions and direct-place counts only. It does not claim to implement those HIVE places.

| View | HIVE detail | Visible positions | Direct places |
| --- | --- | ---: | ---: |
| Butler | simple | 1 | 7 |
| Genie | guided | 12 | 10 |
| Pantheon | advanced | 21 | 14 |

The tests compare a canonical digest of the detail level, number of direct places and ordered pairs of slot IDs and plain names. To check the projection again with the existing pinned Python environment, run this read-only example from the worktree root.

```powershell
@'
import hashlib, json, sys
sys.path.insert(0, "C:/hive-work/cmp/src")
from hive.slot_registry import project_interface
for tier in ("butler", "genie", "pantheon"):
    v = project_interface("edition." + tier)
    rows = [[p["id"].split(":")[-1], p["plain_name"]] for p in v["positions"] if p["presentation"] == "full"]
    body = [v["level"], sum(p["reach"] == "direct" for p in v["places"]), rows]
    print(tier, hashlib.sha256(json.dumps(body, separators=(",", ":")).encode()).hexdigest())
'@ | & 'D:/Plans/hexGenieOS/runtime/python-no-build-s0-02-fix/Scripts/python.exe' -IB -
```

## Hardware examples

Only user-entered **available** memory is considered. Unknown numbers remain unknown. RAM and VRAM stay separate. A known shortage in either required dimension is sufficient to flag a shortfall.

- [G1’s CPU worker](../../../ops/g1_worker_completion.py) requires more than 8 GiB of available RAM beyond its per-process budget. The 5 and 15 GiB budgets produce strict thresholds of more than 13 and 23 GiB. The two examples run separately on the host.
- HIVE’s existing resident GPU check reserves 2,048 MiB of RAM and 2,048 MiB of GPU memory plus 512 MiB for an incremental request. These floors are inclusive. This assumes the model is already loaded. It does not estimate the cost of loading weights.
- Phone and watch examples describe a controller that needs a paired host. The desk does not detect hardware, pair devices, inspect installed software or query running processes. A positive memory result cannot start work. A host still needs fresh measurements, disk capacity, scheduling, policy and model checks.

The hardware thresholds are independent of the presentation levels. The source specification leaves earning rules open, and HIVE does not convert RAM numbers into editions.

| Source at review | SHA-256 with LF line endings |
| --- | --- |
| C:/hive-work/cmp/src/hive/slot_registry.py | `b540727bd8c4121f0f478ac4d814957c2fb15e3e9941e312ff2f76db17ec86fe` |
| C:/hive-work/cmp/configs/slots.yaml | `b77cfc4787360f38c9a6478fef4fe044d8c30faf5ac0fc5b020a759aafdd61c1` |
| C:/hive-work/cmp/src/hive/local_profile.py | `8b464290bbc256672bc31f2d6f9d77b01c82b5238e2b786fe265295bb6d3b972` |
| C:/hive-work/cmp/configs/local_profile.json | `ef180861660b69e8e6490a8daa61d9fc4d81e7a6a251424ca3a874fe0bafe96c` |
| ops/g1_worker_completion.py | `7817e1e1eb83407f71ea7ef7a99bf7623f897b93ec9166bd01936ec583e3706c` |

## Verification

Run `node --test scaffold/interface/genesis/tiers.test.mjs` from the worktree root. Tests build this module in memory with the existing City dependencies and exercise the local shell in disposable offline Chromium contexts. The suite covers HIVE projection parity, boundary values, unavailable storage, explicit preferences, keyboard and touch interaction, motion cancellation, and the placement of controls at large text sizes. The small screens are simulated viewports.
