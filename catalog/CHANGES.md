# Catalog v2 changes (`HIVE_catalog_620_flagged_v2.csv`)

Same 620 rows and IDs as v1. One new column was added, `v2_change`, which is empty unless the row changed. In total, 26 rows changed:

- **14 rows the v1 review missed:** 1 Windows-only, 8 closed defaults, 1 AGPL release hazard, 3 reorders and 1 policy conflict.
- **11 spine rows now name the adopted tool** (`adopt_route`), so an agent grepping the catalog finds the decision.
- **1 security note** on HIVE-017.

Grep, don't load: `grep -E "^HIVE-(4|5)" catalog/HIVE_catalog_620_flagged_v2.csv`.

## Flag counts
| flag | v1 | v2 |
|---|---|---|
| proprietary_default | 35 | 43 |
| windows_only | 21 | 22 |
| route_update | 1 | 4 |
| adopt_route | 0 | 11 |
| licence_review | 0 | 1 |
| policy_update | 0 | 1 |

## Rows changed
| ID | New flag | Why |
|---|---|---|
| HIVE-022 | windows_only | Everything is Windows-only |
| HIVE-087 | proprietary_default | Obsidian is closed-source |
| HIVE-125, 126 | proprietary_default | GeoGebra licence is non-commercial |
| HIVE-162 | proprietary_default | Microsoft's VS Code build uses a proprietary licence (VSCodium is MIT) |
| HIVE-401, 402, 412 | proprietary_default | LM Studio is closed-source: keep it as the host-mode incumbent, but the image default is llama.cpp |
| HIVE-448 | proprietary_default | LTspice listed before ngspice |
| HIVE-468 | licence_review | Ultralytics YOLO is AGPL-3.0 |
| HIVE-034, 205, 293 | route_update | open/headless tool first |
| HIVE-526 | policy_update | token caps replaced by wall-clock/attempt/$ budgets |
| HIVE-425, 427, 510, 531, 527, 541, 542, 549, 563, 566, 569 | adopt_route | adopted tool named (SKILL.md, DBOS, LiteLLM/OTel, ToolHive/srt, cosign, Inspect, Optuna/pyribs) |
| HIVE-017 | (note) | ydotool's daemon needs uinput access, so it needs a W04 grant |

## ID notation (fixes a v1 ambiguity)
Always write alternate rows as **`ALT:HIVE-5xx`**, never `HIVE-5xx` or `ALT-5xx`. For example, the v1 review cited "HIVE-517/518" for the gateway. Master HIVE-517/518 are *form entries* and *Jellyfin*; the gateway rows it meant are **ALT:HIVE-517** (cost metering) and **ALT:HIVE-518** (capped paid model). Masters are 001–620, conditional additions are 621–627, and ALT rows map to masters through 05 Appendix C.

## Resource tags: PROVISIONAL legend
The pack never defines C/H/G/N/D/X. This legend is **inferred from how the 620 rows use the tags**. Confirm it against S06 in the sourcebook PDF before using tags for admission decisions.

| Tag | Inferred meaning | Evidence from the rows |
|---|---|---|
| C | CPU / deterministic; no model needed | 251 rows, all L1–L3; files, utility, security, data |
| H | Hybrid: host CPU + a small resident model or light GPU | 240 rows, mostly L4–L6 "Small LLM + …"; 1–3B models (HIVE-401) |
| G | GPU-heavy: needs dedicated VRAM residency | 110 rows; media, 3D, gamedev, 7–8B models (HIVE-402) |
| N | Network / external service | 86 rows; browser, communication, research |
| D | Physical device or peripheral | 82 rows; devices, audio input, mobile, cameras |
| X | Exceeds one workstation's envelope (offload, cluster, long sim) | 45 rows; science, large-model inference, robotics |

Under this reading, the v1 review's "HIVE-401 is H but 402 is G, which is inconsistent" is **consistent**: a 1–3B model fits the hybrid lane, while 7–8B needs GPU residency.
