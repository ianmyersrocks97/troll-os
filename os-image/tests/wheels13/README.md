# Debian CPython 3.13 DBOS wheel supplement

**EXTEND** the W14-DUAL trixie package lock and HX-MASTER/a2 ABI projection.
The checker reuses the locked DBOS graph and existing wheel cache. It reads
the target Debian libraries directly from four authenticated archives. The
existing installer targets the running interpreter. This verifier checks a
different ABI without running Python 3.13 or importing a candidate package.

## Scope and result

Static verification passed for **11 distributions, 13 active dependency
edges and 643 regular files** in the dedicated WSL cache and local supplement.
The 8,359,647 compressed bytes include three newly staged wheels totaling
5,383,328 bytes. See `readback.json` for the measured results. The Debian
target is amd64, Python 3.13.5 and glibc 2.41. The selected wheels target the
ordinary CPython ABI with the GIL enabled.

| Distribution | Bytes | License metadata | SHA-256 |
| --- | ---: | --- | --- |
| [greenlet 3.5.6](https://pypi.org/pypi/greenlet/3.5.6/json) | 623779 | MIT AND PSF-2.0 | `f98e8215e172f567ce80eeaed9107fb4d32b6c44f26983d9b8334658136a205a` |
| [psycopg-binary 3.3.10](https://pypi.org/pypi/psycopg-binary/3.3.10/json) | 3921090 | LGPL-3.0-only | `af0800674809826be11e4889307d910e8a668debbcf0fbbb5e27d815e2ad1595` |
| [PyYAML 6.0.4](https://pypi.org/pypi/pyyaml/6.0.4/json) | 838459 | MIT | `50588147ab2c6a59b5f990a4905db80899a6c2bd197e046a6201f1e67587e794` |

- `supplement.lock.json` records the three fixed URLs, sizes, SHA-256 and
  BLAKE2b-256 digests, PyPI release JSON hashes, tags, license evidence,
  native dependencies and the source lock hashes. Its SHA-256 is
  `9259536f14db6925c685241cd2cc709b9ea1c9c1d80504b98947529703399bc8`.
- `dbos-cp313.lock` proposes one exact allowed wheel hash per distribution
  for the full DBOS 3.7.0 environment. SQLAlchemy uses the cached universal
  wheel. Its SHA-256 is
  `d329e88ee01985b1b8a7aa26b81e3d7afda341cccfe325755d50e36c46439872`.
- The original `pins.yaml`, `requirements.lock`, W14 materials, previous
  blocked projection and CPython 3.12 cache are unchanged. The proposed
  files grant no installation, execution or release approval.

## Repeat the offline checks

Run from `D:\hive-work\genesis-1217` on `hx/genesis-1217`. The three new
wheels and frozen release metadata live in
`D:\hive-work\genesis-checks-1217\wheels13`. The Debian mirror tree must
remain under `D:\hive-work\genesis-checks-1217\mirror\full-a\mirror`.
The eight universal wheels remain under `/home/hexgenie/s0-06/wheels`.
The standalone Windows check uses the pinned HX-MASTER metadata for those
eight. Use the WSL check for fresh readback of all eleven archive files.

```powershell
$python = 'D:/Plans/hexGenieOS/runtime/python-no-build-s0-02-fix/Scripts/python.exe'
& $python -IB -S os-image/tests/wheels13/verify.py --three
& $python -IB -S os-image/tests/wheels13/test_wheels13.py
wsl.exe -d hexgenie -u hexgenie --exec /usr/bin/python3 -IB -S os-image/tests/wheels13/verify.py --all
wsl.exe -d hexgenie -u hexgenie --exec /usr/bin/python3 -IB -S os-image/tests/wheels13/test_wheels13.py
```

Both platforms passed all 16 tests with the listed materials present. Tests
cover malicious paths and links, ZIP limits, duplicate metadata, missing or
modified RECORD entries, wrong target tags, unapproved URLs, redirects,
bad hashes, changed licenses and dependencies, and conflicting ELF library
requirements. The verifier emits a PASS only after regenerating both proposed
locks in memory and comparing every byte. The tests that require external
materials skip when they are absent. The verifier itself fails on missing
inputs.

**Only when the three-wheel staging area is incomplete** the following
explicit operation can fetch the missing fixed artifacts. It does not repair
or overwrite existing bytes.

```powershell
& $python -IB -S os-image/tests/wheels13/sources.py --stage-locked-three
```

The acquisition code allows only the three version-specific JSON endpoints
on pypi.org and their three exact wheel paths on files.pythonhosted.org.
It uses anonymous certificate-checked HTTPS, identity encoding, fixed content
lengths for wheels, 2 MiB per metadata response, 8 MiB per wheel, and no
redirects, proxy settings, package commands, source archives or install step.
Every wheel must also match the original version-specific requirements lock.
A changed release JSON digest needs review even if the wheel is unchanged.
STOP in the work root, overseer, packet, source, checks or staging directory
aborts processing.

## What the checks establish

The checker compares wheel identity, dependency markers and license declarations
to the pinned local evidence and PyPI metadata. The embedded METADATA hashes
for all three new artifacts equal the original HX-MASTER snapshots. It
re-evaluates this exact graph including psycopg's binary extra and SQLAlchemy's
asyncio extra. Unsupported marker forms fail closed. It checks all RECORD
members, rejects links, file overlaps and unexpected startup files, limits
decompression, and reads no archive member into an import path.

`elf.py` reads the ELF headers, DT_NEEDED entries, version tables, SONAMEs and
library search paths. Six CPython extensions and fourteen bundled shared
objects use nine external ABI providers from the locked Debian libc6,
libgcc-s1, libstdc++6 and zlib1g packages. All 124 requested version namespaces
were present. This check does not resolve individual symbols or load native
code. A real guest must still verify the dynamic linker and Python imports.

## Remaining review and runtime work

1. Review the wheel selection, licenses, notices and native component inventory.
   The Linux greenlet wheel contains one non-executable Windows command file
   and two object files under its platform data. Their exact bytes and modes
   are checked. The package also carries C headers. None were run or built.
   The psycopg-binary CycloneDX document lists only three external components
   for fourteen bundled shared objects. Its package-level LGPL declaration
   alone cannot establish the licensing of each bundled library. Complete
   native vulnerability scanning, notices and independent review first.
2. Keep the DBOS environment separate unless a joint dependency decision is
   reviewed. The HIVE payload's pinned CMP pyproject requires PyYAML 6.0.3.
   The root Python lock selects 6.0.4 and Debian's python3-yaml package is
   6.0.2-1+b2. The authenticated guest and Pantheon package lists do not
   include python3-venv or pip. Verify the approved offline installer and
   environment creation path, avoid shadowing the operating system Python,
   and admit the exact bytes before any install. Preserve the required
   hash checks and no-build policy.
3. In an independently approved disposable Debian guest, test interpreter
   identity, installed byte readback, all imports and native library loading.
   Then test DBOS with local SQLite, restart, replay and idempotence under the
   existing HIVE checks. Runtime, product boot, release and legal approval
   remain unmeasured in this lane.
