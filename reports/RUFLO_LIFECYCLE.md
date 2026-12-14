# A-04 | Ruflo 3.88.0 lifecycle evidence

**Static checks PASS. Runtime NOT_RUN. Admission WITHHELD.** EXTEND A-03's pinned reads and coverage for HX-NEXT-06. All 621 installed names, versions, manifest hashes, bundle markers, install flags and selected hook hashes match the prior probe and pinned lock where applicable. These observations establish no execution history.

## What the ten flags cover

| Manifest declarations per path | Paths | With lock `hasInstallScript` |
| --- | ---: | ---: |
| Install stage only | 6 | 6 |
| Install stage and prepare | 3 | 3 |
| Prepare only | 52 | 1 |
| None of these four events | 560 | 0 |

The 64 declarations across 61 paths comprise 1 preinstall, 3 install, 5 postinstall and 55 prepare. All nine paths with install-stage declarations carry a flag. Google, argon2 and ONNX also declare prepare. The tenth flag belongs to hnswlib-node. Its native inputs are consistent with an implicit build, but the precise reason the lock producer set that flag is unknown. Prepare alone does not establish an install action. For example, `ip-address` 10.7.7 (`package.json` line 29) asks Git to set `core.hooksPath` to `hooks` and can suppress failure. That prepare-only path has no install flag.

## Direct evidence

Paths start at `D:/Caches/npm/_npx/2ed56890c96f58f7/node_modules/`. Prefix with `node_modules/` for the lock key. M refers to the package's own `package.json` line. Other lines refer to the named direct input. SHA-256 prefixes below identify observations in the full contract. All effects are conditional on invocation.

| Package path and version | Event and input | Source evidence and limits |
| --- | --- | --- |
| `@google/genai` 1.52.0 | M63 preinstall, M64 prepare, `scripts/prepare.js` absent | Preinstall only echoes a message. Prepare separately names a Node script. Even its `scripts` directory was absent at inspection. The missing input tells us nothing about whether preinstall ran. |
| `@claude-flow/cli` 3.88.0 | M100 postinstall, `scripts/postinstall.cjs` · `146dd3100720` | Lines 52–78 and 137–153 search up to 12 levels for multiple AgentDB copies including pnpm layouts, with a resolution fallback (32–38). Lines 81–92 recursively copy missing directories from each `dist/src` into `dist`, potentially outside the CLI package. Errors can be swallowed. The exports helper (95–134) could rewrite AgentDB's manifest at 132, but main calls only the copy phase. |
| `agentdb` 3.10.1 | M66 postinstall, `scripts/postinstall.cjs` · `a861a999e194` | Lines 7–30 return for truthy CI or the skip variable equal to `true`. Otherwise they try loading sql.js and better-sqlite3, catching load errors. Module initialization effects are unknown. |
| `agentic-flow` 3.5.5 | M37 postinstall, `scripts/postinstall.js` · `27dce118c815` | Lines 19–40 check three relative locations for a manifest named agentdb. Lines 43–93 can rewrite that package's `dist/controllers/index.js` with .js suffixes on six imports. Missing targets and an already patched ReflexionMemory skip the edit. Lines 96–139 catch resolution or patch failures. M5 declares ESM, so the three probes using `require.resolve` may themselves fail. The write is not Windows-only. |
| `onnxruntime-node` 1.30.0 | M21 postinstall, M24 TypeScript prepare, `script/install.js` · `241c40edfafd` | Lines 19–29 load helpers, metadata and bootstrap global-agent before skip checks. A false flag exits. An undefined flag can skip a local install or an already complete set (64–79, 121–132). Lines 81–118 select and validate platform/architecture entries and form `bin/napi-v6` destinations. Line 134 delegates installation with feeds. Comments at 10–16 describe binary downloads via NuGet. Actual requests, checks, writes and platform coverage remain unknown. |
| `protobufjs` 7.6.6 | M52 postinstall, `scripts/postinstall.js` · `5af8463b97ee` | M4 sets the version scheme to `~`. Lines 3–20 look two directories above the script directory for a manifest and return on read or parse failure. Lines 22–31 can warn on stderr if a dependency range starts differently. No direct file write here. |
| `agentic-flow/node_modules/better-sqlite3` 11.10.0 | M33 install, `binding.gyp` · `2a48a110d17a` | Requests prebuild-install with a Release node-gyp rebuild fallback. Lines 6–12 and 33–35 specify the SQLite dependency, C++ addon and conditional test extension source. A-03 found two local project outputs here. |
| `better-sqlite3` 12.11.1 | M41 install, `binding.gyp` · `2a48a110d17a` | Same fallback and target lines, separate manifest and lock identity. A-03 found a local prebuild byte match here. Neither observation proves a particular install branch, download or build. |
| `argon2` 0.44.0 | M52 install, M54 TypeScript prepare, `binding.gyp` · `08313551bc40` | Install requests node-gyp-build via cross-env with ZERO_AR_DATE set to 1. The build file uses Node subprocess expressions for compiler flags and node-addon-api includes (3, 86) and specifies a static library, architecture-specific C sources and an addon (54–87). Prebuilt selection and tool execution unknown. |
| `hnswlib-node` 3.0.0 | M16 gypfile true, M18 Husky prepare, `binding.gyp` · `58560f127e68` | No explicit install-stage declaration. Lines 2–10 define the addon target with a Node subprocess expression for node-addon-api includes. A-03 observed a local project output. The Husky declaration alone cannot explain its origin. |

**Failure visibility.** AgentDB, agentic-flow and ip-address also append a shell fallback to `true`. It can mask a nonzero exit where available. SQLite fallback success can hide prebuild failure. ONNX and protobufjs name extensionless paths, so the pinned .js files are candidates. Resolution, helper code, build dependencies, other prepare targets and transitive effects were outside the inspection. No package code, installers or network were used. No license or admission decision follows from this evidence.

## Reproduce on Windows at the worktree root

```
python -IB tools/audit_ruflo_lifecycle.py test
python -IB tools/audit_ruflo_lifecycle.py contract
python -IB tools/audit_ruflo_lifecycle.py security
```

All modes verify A-03's reconciliation and lock plus `s9-hook-preflight.json` in `ledger/overseer/packets/HX-NEXT-06/a1/`. The source for both aggregate pins was the adjacent ignored `ruflo-3.88-package-probe.log`, checked against the reconciliation's `source_probe_sha256` before parsing. Reruns need no raw log. For each aggregate, hash compact sorted-key JSON encoded as UTF-8 over all lock keys. The first maps each key to its manifest SHA-256 and is checked before parsing any manifest. The second maps each key to the probe fields `name`, `version`, `installed_version`, `bundled`, `install_flag`, `manifest_sha256` and `hooks`. Each hook value is SHA-256 of its decoded command string in UTF-8.

`contract` emits the 61 declaring paths with event digests and the ten direct observations, excluding lexical hints and command text. `test` changes scope, identities, flags, bindings and hooks in memory. `security` checks altered bytes, changed presence, unsafe names and reparse rejection. Reads assume a stable local filesystem without concurrent swaps. The checks cover only the named files and observed absence. Independent provenance, licensing, runtime safety and the remaining HX-NEXT-06 gates stay open.
