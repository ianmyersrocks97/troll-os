# A-03 | Ruflo 3.88.0 offline evidence

**Static checks PASS. Runtime NOT_RUN. Admission WITHHELD.** EXTEND the pinned-file approach in `tools/audit_spawn_locks.py` for HI-03.

The earlier HX-NEXT-06 reconciliation (`ledger/overseer/packets/HX-NEXT-06/a1/ruflo-3.88-reconciliation-s8.json`) identified four additional binaries and five lock paths lacking terms. This check repeats the local file comparisons below, without repeating the prior registry or archive inventory. Paths in both tables start at `D:/Caches/npm/_npx/2ed56890c96f58f7/node_modules/`. Prefix each with `node_modules/` for its key in the 621-entry `.package-lock.json`.

## Native outputs

All four are PE32+ AMD64 by header. The three package roots have separate lock integrity values. Both SQLite manifests and LICENSE files indicate MIT. The hnswlib-node manifest and LICENSE.txt indicate Apache-2.0. These package labels do not establish the contents or provenance of the compiled outputs.

| Package path | Version | File under build/Release | SHA-256 | Origin evidence |
| --- | --- | --- | --- | --- |
| agentic-flow/node_modules/better-sqlite3 | 11.10.0 | better_sqlite3.node | `6db3fb5bf8593291daa1f0f03786b0017e3a05960084087b2a31d14df463b874` | Local project |
| agentic-flow/node_modules/better-sqlite3 | 11.10.0 | test_extension.node | `094d1b0cc8f399d8319cbffc839d92de5e8bc0af9353a6fdd5f1e0d49b1d1dbd` | Local project |
| better-sqlite3 | 12.11.1 | better_sqlite3.node | `e75b8c024a85179d8e0e51203a8b8867916e9a51327ce3953db5f8483cc9a91e` | Local prebuild |
| hnswlib-node | 3.0.0 | addon.node | `3388b949eec9289735c542a05bd854c2919c11f8fda73d54b02bf9d75172f416` | Local project |

- **Local project** means adjacent node-gyp `build/config.gypi` targets Release, x64 and Node module version 137. Each same-stem `build/*.vcxproj` specifies a .node target, Release x64 and v143 toolset. Three builds remain unverified. Configuration cannot establish which source or tools produced those bytes.
- **Local prebuild** means the sole regular member of `D:/Caches/npm/_prebuilds/4d2ad7-better-sqlite3-v12.11.1-node-v137-win32-x64.tar.gz` matches byte for byte in memory. The local archive SHA-256 is `4ee5e653174d6ddd301605d351798cdae2613da06c4f37ecdce263021fcf1255`. No independent signature, trusted upstream digest or ABI check.

## Five unresolved terms records

Each package lacks a lock license and manifest license declaration. Each package's own README.md labels its License section MIT at the line below. No separate license or notice file surfaced at these five package roots in the initial inspection. No parent terms assumed. The two security paths share README bytes but have distinct package.json hashes.

| Package path | Version | Lock status | Line | README SHA-256 |
| --- | --- | --- | --- | --- |
| @claude-flow/cli/node_modules/@claude-flow/mcp | 3.1.9 | Bundled in CLI 3.88.0 | 467 | `97e68068d018acee50aaf87550c0b0676c2f1eb613fcc024334f50dc4c9e87dc` |
| @claude-flow/cli/node_modules/@claude-flow/security | 3.0.8 | Bundled in CLI 3.88.0 | 335 | `37d544df7626c7cd3770d30cb5e7d69a03ae3e9f55dc634ad551689d39418fc0` |
| @claude-flow/memory | 3.4.3 | Standalone | 898 | `690b2b7bf74b6d7d741e0c468ed36e816034b5396b37ef93ea2ccae86214e55c` |
| @claude-flow/security | 3.0.8 | Standalone | 335 | `37d544df7626c7cd3770d30cb5e7d69a03ae3e9f55dc634ad551689d39418fc0` |
| @claude-flow/shared | 3.0.11 | Standalone | 356 | `709f215c295a2ccb89dd9fe5d0f13d12ecd14f0e8c031beae632e7d8ba916ed1` |

## Reproduce from the worktree root on Windows

```
python -IB tools/audit_ruflo_outputs.py test
python -IB tools/audit_ruflo_outputs.py contract
python -IB tools/audit_ruflo_outputs.py security
```

All modes check the pinned local inputs. `contract` prints all nine records with full SHA-256 values including manifests, build evidence, lock and reconciliation. `test` changes copies of inventory records. `security` challenges path, header, byte and digest comparisons. Checks cover only the named files on a stable local filesystem. No package execution, installation, network or legal review. Independent provenance or reviewed isolated rebuilds and package-specific terms review remain open alongside the other HX-NEXT-06 gates.
