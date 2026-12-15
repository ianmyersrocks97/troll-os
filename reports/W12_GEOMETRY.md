# W12 geometry | Retain the scalar fallback

**Experiment PASS. Both exact on this batch. Activation NOT_RUN.**
Scalar ranked first on complete child time. NumPy reduced warm computation
but its import alone took a median 258 ms. This is a local development
comparison for the W02 HIVE-261 requirement to inspect and convert models
with proof of dimensions, topology and orientation.

**EXTEND** the [W12 PCM comparison](W12_PCM.md) approach. Reuse installed
CPython and NumPy. Neither defines this closed indexed-mesh contract or
checks the intended seams, so the [adapter](../tools/compare_geometry.py)
adds those checks and a binary STL conversion. The [acquisition list](../docs/ACQUISITIONS.md)
names broader engines. No approved lock entry here for Sculta, Blender,
build123d, manifold3d or trimesh. None acquired, loaded or assessed.
General mesh processing, repair, parametric CAD and B-rep remain untested.
No service, operator, W04 permission, registration, release or installation.

## Frozen acceptance

The [driver](../tools/tests/test_compare_geometry.py) admits only the three
generated solids in order. First require valid pins, complete trials, exact
analytic bounds and signed volumes, outward normals, watertight seams,
ordered triangles and byte-identical replays. A single failure stops this
comparison before ranking. Rank survivors on median complete child wall
time, with scalar first on ties. Retain scalar regardless of rank. A separate
fresh scalar replay must reproduce a verified prior result. Never retry
through a denied dependency or STOP.

| Extrusion | Points | Faces | XYZ dimensions | Signed volume | STL bytes |
|---|---:|---:|---|---:|---:|
| Offset box | 8 | 12 | 5 × 7 × 4 | 140 | 684 |
| Sloping panel | 10 | 16 | 15 × 4 × 17 | 850 | 884 |
| Parabolic polygon | 122 | 240 | 60 × 900 × 5 | 179950 | 12084 |

Each input is a pair of tuples of integer XYZ triples and zero-based index
triples. Bounds are ±1024 per coordinate, 128 vertices and 256 triangles per
mesh. No floats, bools, coincident points, extra fields or paths. Lower and
upper rings have matching counterclockwise XY order. Only these simple
convex, single-shell, genus-zero prisms with known cap and side diagonals
are accepted. Plan equality excludes arbitrary concave, self-intersecting
and nonmanifold meshes. No general intersection algorithm. Unitless
coordinates, no welding tolerance. The panel area is a trapezoid of area
46 plus a triangle of area 4. The polygon connects consecutive integer
samples of y = x² − 600 for −30 through 30, closed by the horizontal chord.
Summing unit strips gives area (4n³ − n)/3 with n = 30, or 35990.

Python uses integer cross products, edge counters and struct packing.
NumPy uses int64 indexed gathers, cross products, sorted directed edges,
axis reductions and packed records. Differences are at most 2048 per axis
and cross components at most 2 × 2048². Their squared norm and the sum
of 256 scalar triple products both fit signed int64. Each converter checks
opposite directed edges and computes six times volume by scalar triple
products. Only normal normalization needs floating arithmetic.

The output has an 80-byte zero-padded HIVE-261 header, little-endian uint32
triangle count, then 50 bytes per triangle with a unit normal and three
ordered vertices in binary32 and a zero uint16 attribute. Maximum 12884
bytes per mesh. A separate decoder reads those bytes at fixed offsets.
It reconstructs vertex IDs, tests outward orientation against the interior
mean using projected minors, checks canonical binary32 normal bytes,
and sums projected XY area times mean height for signed volume. Each
undirected edge must occur once in each direction. Every triangle and
corner must match in order, including diagonal choice. No error allowance
after binary32 rounding. The parent repeats the decode and compares frozen
SHA-256 values from the first validated trial.

An altered bottom triangle on the box substitutes one corner, introducing
overlap and a gap. All eight vertices, twelve distinct outward triangles,
bounds and signed volume 140 survive. Edge incidence fails. A separate
face permutation and cyclic rotation retain closed seams and volume but
fail order. Contract controls reject 36 malformed meshes, 19 bad outputs,
3 false measurement claims and 7 bad pipe responses. Cases include zero
area, winding reversal, missing and repeated faces, NaN, huge integers,
invalid indices, negative zero in a normal and trailing bytes.

## Local timings

Four fresh pairs in scalar/NumPy, NumPy/scalar, NumPy/scalar, scalar/NumPy
order. Each process converts one first batch and five warm batches.
Each batch has 4577 bytes as compact ASCII JSON and 13652 STL bytes.
All 48 batches agreed. Batch SHA-256
`a8b3bc09c6f038b4f086a42459f4cf76bffd92edd98d71f364288ed41e69d519`.

| Milliseconds, median (min to max) | Scalar | NumPy 2.4.6 |
|---|---:|---:|
| Launch to entry, 4 | 32.890 (31.952 to 33.296) | 33.743 (33.056 to 35.271) |
| Common setup and admission, 4 | 521.973 (514.641 to 530.830) | 521.513 (514.001 to 558.353) |
| Optional import interval, 4 | 0.0006 (0.0006 to 0.0007) | 258.299 (251.558 to 281.497) |
| First conversion batch, 4 | 1.407 (1.384 to 1.442) | 0.937 (0.922 to 0.972) |
| Warm conversion batch, 20 | 1.231 (1.207 to 1.622) | 0.649 (0.618 to 0.859) |
| Entire child, 4 | 970.187 (969.040 to 980.493) | 1231.688 (1228.395 to 1312.699) |

The conversion interval includes input checks, geometry computation and
packing. Independent decoding is outside it. Child wall includes launch,
setup, optional import, all six batches, verification, pin recheck, pipe
transfer and exit. Scalar's optional import slot measures branch overhead.
Both pay the same admission checks even for unused NumPy files.
The parent also checks admission before and after the series. OS caches
remain warm across fresh processes. Scheduling and cache effects limit
generalization. No end-to-end application speed claim. RAM, VRAM and
temporary disk high-water were not instrumented. No GPU operation.

## Admission and limits

Run from the assigned Windows integration checkout with its private W05
and W12 preflight evidence. Use system CPython 3.11.9 at
`C:/Users/ianmy/AppData/Local/Programs/Python/Python311/python.exe`.
The prescribed `-IB` bootstrap checks identity and restarts under `-IB -S`
before loading the adapter. The bootstrap assumes trusted system startup.
Direct `-IB -S` also works. Both trial arms use
`D:/Plans/hexGenieOS/runtime/python-no-build-s0-02-fix/Scripts/python.exe`
with `-IB -S`, isolated temporary profile and cache paths, empty working
directory and a fixed environment. OpenBLAS, MKL and OpenMP thread
settings are 1 before import. No site startup in the trial or candidate.
Only the NumPy child adds an import finder restricted to verified NumPy
origins. Site-packages never enters the module search path.

The driver pins the source, catalog, lock, pins manifest, preflight data,
interpreter files, venv config and Python DLL. Source checkouts accept LF
or uniform CRLF. Binary and installed file digests are exact. W12 proof
SHA-256 `3cadc244995a95c190717a9dbeb5ed8102da2d95fd981a0b2a720bb4ba72086a`
is data only. NumPy RECORD SHA-256
`84aaa261971d0b2f4623112a97b0534338c1dfd8862629747c879a0d52d9e797`.
Each arm checks 1062 payload files totaling 41713113 bytes, including
21 native files and 17 notices. No required Python distribution edges.
The proof excludes two unused console launchers outside the package
tree. Neither enters the trial. Historical OSV zero matches at capture
on 2026-12-13 only. No fresh scan or legal clearance.

CPython's installed notice identifies PSF License Version 2 and separately
licensed material. NumPy metadata reports BSD-3-Clause AND 0BSD AND MIT
AND Zlib AND CC0-1.0. Its bundled notice also identifies OpenBLAS under
BSD-3-Clause, LAPACK under BSD-3-Clause-Open-MPI and GCC runtime under
GPL-3.0-or-later WITH GCC-exception-3.1. Preserve notices and review
native redistribution, including the bundled MSVC runtime, before any
shipping decision. No redistribution here.

Security controls alter expected pins and in-memory reads of RECORD,
Python, DLL and extension bytes, test path drift, shadow imports, a
private STOP marker, expiry and an invalid prior result. Denied plans
launch zero children. Six synthetic audit denials run in each real child
before import. The audit hook blocks Python file writes, arbitrary reads,
network and subprocess requests in this trusted probe. It cannot contain
hostile native code or concurrent replacement of the runtime. Stable
checkout and trusted OS assumed. Conversion must return within 1 second,
child watchdog 15 seconds, series deadline 60 seconds and pipe and report
caps 16 KiB each. Only the private pipe carries STL. Temporary directories
must be empty and removed. No publication path exists, including on replay.

| Reproduction command | Exit | Seconds | Private log |
|---|---:|---:|---|
| `python -IB tools/tests/test_compare_geometry.py test` | 0 | 9.877 | builder-test.log |
| `python -IB tools/tests/test_compare_geometry.py contract` | 0 | 0.488 | builder-contract.log |
| `python -IB tools/tests/test_compare_geometry.py security` | 0 | 3.226 | builder-security.log |

The logs under `ledger/overseer/packets/W12-GEO/a1/` contain hashes,
counts, control outcomes and nanosecond samples. Compare hashes and
control counts on rerun. Timings vary.
