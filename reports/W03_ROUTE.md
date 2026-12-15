# W03-ROUTE | Public HIVE-429 development pair

**EXTEND** the [restricted producer](W03_HOST.md) and [Inspect adapter](W03_INSPECT.md).
The [route](../scaffold/durable/verified_city_route.py) adds a Windows host call and one
fixed Linux relay. The direct checks in both reports remain the fallback. Neither
incumbent changed. A failed route never switches to a weaker grade.

## Private host contract

From the assigned root under the pinned system Python 3.11.9 with `-IB`, use
`run(Job(work_id, public_case), binding_key=key, cancel=event)`. The host chooses
a nonblank ID of at most 128 characters and a built-in integer index 0 or 1 into
the pinned Inspect module's public documents. Keep detached inputs, a random
32-byte key, the returned evidence and the current attempt ID private on the host.

* The host owns HIVE-429 version 1, policy `inspect-city-spans-v1` and the original
  33-byte document. Projection `public-city-prefix-mask-v1` replaces each initial
  `Fact ` or `Claim ` prefix with spaces ending in LF, preserving all positions.
  Both sides check the projected bytes against fixed SHA-256 pins.
* The system WSL launcher uses a minimal environment and the fixed hexgenie
  user, distro, root, Python 3.12.3, isolated flags, script and relay mode.
  The trusted relay receives a fresh 32-byte challenge and the projection.
  It calls the original `_produce` with the projection alone. Local observers
  check the real readiness line, document writes, child status, closed pipes,
  removal of the private sentinel directory and absence of a waitable child.
  The challenge and relay hash bind readiness and final bytes on these trusted
  pipes. Windows confirms receipt of the exact reply with a 32-byte digest.
  The relay waits for this confirmation before reporting success. The host
  requires EOF without trailing bytes, exit zero and a current deadline.
* Existing Landlock ABI 7 restrictions, no-new-privileges, UID 1000, descriptor
  checks, synthetic sentinels, 96 MiB address space, two CPU seconds, 50,000
  characters, 200,000 bytes and the four-second producer deadline remain.
  Relay reads wait at most two seconds per frame. The go/cancel exchange
  also observes the producer deadline. Windows allows 20 seconds
  and 2,112 response bytes including two 32-byte digests. Cancellation at
  readiness reaches the Linux child before document delivery. A later cancel
  denies credit, even if production already completed. An interrupted Windows
  wrapper leaves Linux cleanup uncertain and yields no evidence.
* Real Windows `verify` receives the original and only the completion. It
  enforces the pinned package, task and fixture chain, 50-second scorer timeout,
  scoped scratch, V1/V2 schema and exact checks and V4 Inspect measurement.
  An exact match with accuracy 1.0 passes. A valid mismatch retains its
  authenticated negative result. Invalid data, unsupported grades and uncertain outcomes yield `None`.
* The route HMAC-SHA256 covers the source file profile, producer and dependency
  pins, projection version and digest, full original job, start time, attempt,
  completion and entire Inspect evidence including its own host binding.
  For a pass use `replay(prior, job, attempt=current_attempt, binding_key=key)`
  within 300 seconds of launch on the same host clock. Retain the expected
  attempt independently to distinguish identical retries. Replay rechecks
  pins and authenticates before calling Inspect replay. It emits no producer
  request, receipt or lasting effect.

## Recovery and builder evidence

The a1 coordinator contract failed after 45.707 s when the later production
returned no evidence. A successful rerun's trace ended before that launch.
The historical failure remains unexplained. The original packet is intact.

Two controlled faults in the exact a1 patch were measurable on the real bridge.
A simulated 21 s clock advance inside a successful process wait still allowed
a candidate. With 160 reply bytes removed on Windows, the relay exited zero
even though the host denied credit. On a2 the same probes denied the expired
candidate and returned relay exit 1 on loss. See `builder-{a1,a2}-{expiry,loss}.log`.
These probes establish separate defects, without attributing the a1 failure to either.

The test observer starts afresh for each production. It records up to 24
phase end times and separately keeps the first failing function, line and
elapsed time, even on a public `None`. It records no arguments or payloads.
The first two successful calls are consecutive. A third call checks the
original evidence after the negative controls. All three must be fresh.
There is no automatic retry.

From `D:/hive-work/hx-resume-20261213/integration`, run
`python -IB scaffold/durable/test_verified_city_route.py <mode>`.
The logs below are under `ledger/overseer/packets/W03-ROUTE/a2/`.

| Mode | Tests | Seconds | Exit | Logs and observations |
| --- | ---: | --- | --- | --- |
| test | 2 | 10.786 | 0 | `builder-test.log`. The same quote at offsets 11 and 12 earned 1.0 and 0.0 respectively. Malformed input yielded no evidence. |
| contract | 6 each | 30.501, 30.165, 30.722 | 0 each | `builder-contract.log`, `builder-contract-2.log`, `builder-contract-3.log`. Replay launched only the scorer. A reauthenticated wrong span lost on rescore. Stale, mismatched, missing or malformed evidence failed. |
| security | 6 | 16.977 | 0 | `builder-security-final.log`. Early EOF, lost reply, altered receipt and deadline expiry each launched one bridge and zero scorers. Seven-byte fragments succeeded next. Real cancellation and normal reaping, pin drift, stale frames and synthetic canary checks passed. |

The earlier `builder-security.log` records a test fixture failure before
launch. Its synthetic clock lacked `monotonic_ns`. The corrected fixture
delegates that method to the real clock. All assertions remain.

Git stores LF. This checkout materialized CRLF from the a1 patch, matching
the a1 diagnostic source hashes only after conversion to LF. Tests now pin
both exact route images and reject mixed line endings. The host and relay
use the raw image digest throughout. Evidence cannot cross those images.
Incumbent pins still require their original bytes.

SHA-256 digests

```text
69318212dc0534364e8952034329229df184f1c1c2b53f52ffda1f54f81efc1c  verified_city_route.py LF
6d255bf9b66a3dcf9a37ee7f859e86145b81d2f96df4f8df50f129fce8f2955f  verified_city_route.py CRLF
fbf40f3d5508e596ffc4da0b3ab2c07db84c9d592ba30ceac37d47c6fd199796  test_verified_city_route.py LF
c8940265b756dd9ca5736b83263667b12b36b1d8bfcbf3d64f59220809ba2c87  test_verified_city_route.py CRLF
5e88b7cfb9f7d85eb48c56789d66253ddec2e20a034b1fbff76051bf49f5a61b  case 0
8fca1b5f1723d7a72aa705a23cbb4b86b69f6e6cfe04bd4fcb0908d8091268c7  case 1
```

The trusted checkout, system runtimes, relay, host clock, pipe ownership and
private key custody are assumptions. Fault injection stays in the tests.
This covers one fixed extractor and two public documents. It establishes no
general sandbox, network isolation or protection from hostile peers. Human
anchors, live routing, hardware verification, models, sealed acceptance and
promotion remain **NOT_RUN**. No registration or wider W03 closure.
