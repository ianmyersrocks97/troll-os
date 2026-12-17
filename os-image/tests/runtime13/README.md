# Debian 3.13 runtime media

**EXTEND** the 89-file product payload, W14-DUAL mirror and CPython 3.13
wheel supplement. This proposed handoff stages inert bytes for a future
guest. No package code, guest code, installer, workflow or service ran.
No original requirements, payload, desktop launcher or service changed.

Two independently generated copies, `runtime-a.tar` and `runtime-b.tar`,
are in `D:\hive-work\genesis-checks-1217\runtime13`. Both are **42,250,240
bytes**, SHA-256
`586c37d7e753d20b660f9dc5250c411e07100340472ccbe3a4a511f98cfa97e2`.
`media.lock.json` pins the result, `verification.json` records source and
detached checks, and `scope.json` identifies every unresolved explicit
in-package import observed in the product. These are local integrity
records. Authenticating the medium and approving execution remain separate
decisions.

## Why two profiles

| Phase | Material available | Limits |
| --- | --- | --- |
| Linux Notes worker | 61 reachable modules in the pinned source graph, plus PyYAML 6.0.3 in `hive/site` | Reads and ranks local notes. The existing Linux Notebook bypasses DBOS and sets fixture accounting. |
| LexRank operator | Pinned `pantheon_operator_adapter.py` and `pantheon_operators.py` use the standard library | The worker allows only its existing `run` and `verify` commands under a ticket. |
| Desktop | Existing launcher and Pantheon sources | Requires system PyGObject, GTK3 and their dependencies from the separate desktop package plan. These wheels supply none of them. |
| DBOS import phase | 11 locked distributions in `dbos/site`, including PyYAML 6.0.4 | Checks the dependency and serialization APIs. No model, database, DBOS launch or workflow. |

The pinned CMP project requires exactly PyYAML 6.0.3. Debian's 6.0.2-1+b2
and the DBOS lock's 6.0.4 cannot satisfy that pin. Separate clean processes
keep the two `yaml` modules and their native extensions apart. No fallback to
Debian site-packages, environment search paths or cross-profile imports is
intended. The GTK desktop retains its own system interpreter path.

The 6.0.3 amd64 CPython wheel was absent. The already frozen PyPI metadata
at `D:\Plans\hexGenieOS\evidence\s0-02\upstream\pyyaml-pypi.json`
identified one matching release file. A single anonymous HTTPS GET to the
fixed `files.pythonhosted.org` path supplied 801,626 bytes. Its SHA-256 is
`0f29edc409a6392443abf94b9cf89ce99889a1dd5376d94316ae5145dfedd5d6`.
`inputs.py` enforces the exact URL, size, SHA-256, BLAKE2b-256, metadata
hash and release status. The builder verifies the MIT license text, tags,
RECORD and Debian ELF requirements. See `verification.json` for the URL,
identity and linkage details and `../wheels13/README.md` for the other 11
archives. License evidence is descriptive. Distribution approval, including
the bundled native libraries, requires its own review.

## Scope of the dependency proof

`trace13.py` parses 74 product modules, includes the explicit Linux worker
initialization edge, follows straight-line import statements and examines
nested imports by source. The five HIVE modules importing YAML are
`context_policy`, `pantheon_contracts`, `pantheon_verification`, `roles` and
`task_budget`. The active DBOS 3.7.0 wheel closure has 13 metadata edges.
Of 412 non-test Python modules examined, 281 are directly reachable from
DBOS and its serializer. The nine direct roots are click, croniter,
dateutil, dbos, psycopg, six, sqlalchemy, typing_extensions and yaml.
The active closure also includes greenlet and psycopg_binary.

`scope.py` resolves relative and absolute imports separately from the
simple startup graph. It finds two missing eager modules confined to
`hive.goal_runner`, which lies outside the Notes startup set, and 24 missing
roots referenced inside functions. Of those 24, 23 are HIVE modules for
other paths such as slot registration, harnesses, isolation and missions.
The other one is `scaffold.runner.resource_window`. Seven modules contain
dynamic loader calls. The Windows executor bridge references an external
project runner and manifest. Neither is included. The source scan cannot
prove dynamic behavior or that every conditional command works. Test
the narrow Notes flow before expanding the command set.

`scaffold.durable.genie_workflow.execute` requires DBOS, SetWorkflowID,
DBOSPortableJSON, psutil and the CPU, RAM and disk thresholds in
`resource_window`. The desktop and DBOS materials do not provide psutil.
The existing threshold module depends on Windows `owned_pipeline` and does
not ship in the sealed 89 files. A reviewed Linux resource check and a
process boundary for bounded data exchange between profiles are still
required. Do not load the two sites together or use fixture accounting to
claim workflow admission.

## Replay

Use the exact checkout `D:\hive-work\genesis-1217` on `hx/genesis-1217`.
The source pass also needs `C:\hive-work\cmp`, the frozen metadata and the
inputs listed in `../wheels13/README.md`. The detached reader needs the
runtime13 checker files, the pinned lock and one archive in the fixed
staging directory. All commands below are offline.

```powershell
$python = 'D:/Plans/hexGenieOS/runtime/python-no-build-s0-02-fix/Scripts/python.exe'
& $python -IB -S os-image/tests/runtime13/readback.py a
& $python -IB -S os-image/tests/runtime13/readback.py b
& $python -IB -S os-image/tests/runtime13/scope.py
& $python -IB -S os-image/tests/runtime13/test_runtime13.py
wsl.exe -d hexgenie -u hexgenie --exec /usr/bin/python3 -IB -S os-image/tests/runtime13/media.py --verify a
wsl.exe -d hexgenie -u hexgenie --exec /usr/bin/python3 -IB -S os-image/tests/runtime13/media.py --verify b
wsl.exe -d hexgenie -u hexgenie --exec /usr/bin/python3 -IB -S os-image/tests/runtime13/test_runtime13.py
```

When reproducing in an empty approved staging area, the sole acquisition
command is `& $python -IB -S os-image/tests/runtime13/inputs.py --fetch-pyyaml-603`.
It rechecks an existing wheel, refuses invalid bytes and follows no redirects.
Use `--build a` or `--build b` in place of the corresponding `--verify`
only for absent targets. The builder writes exclusively in the designated
scratch directory and refuses to replace existing artifacts. A STOP marker
in the guard paths listed in `inputs.guard` aborts the operation. Treat a
partial file as invalid and retain it for review. No automatic repair or
cleanup runs.

There were 23 passing tests and zero skips in each host environment.
Tests cover tampered manifests, file paths, case and prefix collisions,
undersized and oversized streams, links, modes, padding, appended bytes,
modified source bodies, wrong wheels, mixed profiles and missing files.
External material tests skip when inputs are missing. The production
verification commands fail on missing inputs.

## Guest handoff pending review

1. Authenticate the exact archive size and SHA-256 using a separately
   trusted controller before processing. The USTAR has 773 sorted regular
   records, root ownership metadata, mode 0444, zero mtime and no links.
   The builder and detached verifier never unpack packages to the host.
2. A future reviewed guest stager must project only the 758 `image/usr/`
   entries into a fresh trusted filesystem, stripping only `image/`.
   Require safe parents, exact allowlists, no symlinks or replacement,
   and immutable application trees. Preserve the original 87 application
   files and the two launcher files. Keep the 12 original ZIP archives
   under `wheels/` and three `proof/` documents off the guest import path.
   This is a raw import tree. No scripts, entry points or installation
   hooks were generated. The greenlet header, CMD and OBJ data stay
   non-executable, with their original archive paths and hashes.
3. Verify the 89-file payload digest, inventory and probe against
   `media.lock.json` externally. Require Debian amd64 GIL CPython 3.13.5,
   uid 1000, clean environment, cwd `/`, a trusted standard library and OS
   isolation with networking and extra writes denied. Python audit hooks
   alone cannot contain native code. The future per-process import checks
   are `/usr/bin/python3 -IB -S /usr/lib/hexgenie-runtime13/probe.py hive`
   and `/usr/bin/python3 -IB -S /usr/lib/hexgenie-runtime13/probe.py dbos`.
   Source `guest_entry.py` is a template. Only the sealed guest copy
   contains the substituted inventory digest. It imports the Linux
   connector or DBOS APIs without calling them.
4. Independently verify service launch, GTK startup and the complete
   offline Notes lifecycle on an approved guest. The unchanged service
   uses `python3 -IB` and does not select the new HIVE site automatically.
   A reviewed launcher change is needed. Verify resource refusal, job
   identity, restart, replay, cancellation and duplicate delivery under a
   separately reviewed Linux DBOS adapter. Until then installation, guest
   imports, workflow and admission remain **NOT_RUN**.
