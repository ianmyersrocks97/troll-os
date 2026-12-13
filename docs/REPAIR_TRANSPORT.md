# REC-01: repair exec transport candidate

**Overall: BLOCKED.** Synthetic protocol controls are a separate result. This
candidate has no live connector, activation command, engine process, Inspect
provider, or dependency patch. It does not repair the installed runtime.

## Target and disposition

Candidate: `D:/hive-work/hexgenie-continuation-20261212/plan`, branch
`continuation/20261212`, base `014a471467df6818e80a35755efd91778ab55b12`.
Source `D:/Plans/hexGenieOS` is read-only. No release URL applies to this lane.
Disposition: **EXTEND** the adopted Inspect/Docker-compatible route. New code is
limited to a direct exec protocol core and synthetic controls; it does not
replace Compose, sandbox policy, Inspect scorers, or fixture ownership.

## Existing route and choice

The installed, pinned Inspect AI 0.3.297 artifact has:

- `docker/docker.py:DockerSandboxEnvironment.exec`: forwards argv, cwd, env and
  user to `compose_exec`, and uses in-container `/usr/bin/timeout -k 5s` when
  requested. A host CLI kill alone does not prove remote children stopped.
- `docker/compose.py:compose_exec` and `compose_command`: invoke
  `docker compose ... exec`; the implementation includes host timeout and
  unread-stdin retry behavior. `write_file` sends stdin; `read_file` captures tar
  as binary. These paths all need honest streaming semantics.
- `registry.py:sandboxenv` and `environment.py:SandboxEnvironment`: the provider
  registration/lifecycle extension point, allowing an external provider without
  monkeypatching installed files.

The smallest operational route remains the built-in Docker sandbox on a
compatible direct engine/Compose transport, or a co-located execution stack
without the observed Windows Docker-to-Podman forwarding boundary. Neither is
proved available here: the VM is stopped, and changing engines or installing
another client is outside this candidate. No installed setting was found in
the examined exec call path to selectively control FIN by AttachStdin.

The source diagnosis observed Docker 29.8.2 -> Podman 5.8.1 via an SSH-forwarded
TCP endpoint lose both output streams when FIN was propagated. Holding FIN fixed
constant no-stdin controls. That is a bounded observation, not a demonstrated
Podman root-cause patch. Its `probe.py` logs payloads and is unsuitable for real
traffic. This candidate does not reuse that logger.

A general HTTP relay would need to forward broad container lifecycle API calls,
track concurrent create/start metadata, and safely support ambiguous requests.
Instead `scaffold/transport/exec_core.py` is a smaller **direct API core** over an
injected already-scoped connected socket. It uses explicit AttachStdin and owns
the half-close decision. It is not wired to Inspect yet; that is a separate,
reviewed provider/lifecycle task, not a hidden claim of an end-to-end fix.

## Implemented boundary

- Single-use object, one full 64-hex owned container ID and digest-pinned image.
  IDs are never interpolated from argv. Only container inspect, exec create,
  exec start, exec inspect, and force-delete of that exact owned container exist.
- A narrow running-container profile is checked before exec: fixed non-root
  user, read-only root, network none, no added caps/devices/binds/host namespaces
  or ports, no-new-privileges, bounded pids/memory/CPU and fixed scratch tmpfs.
  Mismatched profiles fail before exec; this is metadata validation, not proof
  of isolation against an untrusted engine or concurrent owner mutations.
- Command is a JSON argv array, with fixed user/cwd and no implicit shell.
  No TTY, detach, caller env, arbitrary user/cwd, archive API, generic HTTP
  forwarding, mounts, socket exposure, or container creation is implemented.
- HTTP/1.x bounded headers and Content-Length JSON only; chunked, duplicate
  headers/JSON keys, malformed frames, unsupported streams/upgrades and uncertain
  exec IDs/states fail closed. API version is exactly v1.40.
- Non-TTY stdout/stderr frames are captured as bytes separately. An explicit
  stdin byte value, including empty bytes, receives honest EOF; absent stdin
  deliberately leaves the upstream write half open. Duplex pumping prevents a
  child that writes before reading stdin from deadlocking the adapter.
- Default wall bound 30s, cleanup bound 3s, output 4 MiB combined, input 1 MiB,
  headers 16 KiB and JSON 64 KiB, with hard maximums. The trusted connector must
  honor its supplied absolute deadline; it is not supplied in this candidate.
- Cancel, timeout, malformed response, disconnect or output overflow after exec
  may have been created trigger force-delete of the explicitly owned container.
  Cleanup uses its own bound and ignores the original cancellation. Failed
  deletion is explicitly `FAILED_remote_lifecycle_unknown`; no exec retries.
  A delete acknowledgement is still not a live-engine child-death proof.
- Returned output and failure partial output stay in memory. Persistable evidence
  contains fixed reason codes, byte counts, exit code and cleanup status only.
  The core has no logs, content digests, argv dumps, request/response recording,
  credentials, or disk writes. Applications must protect returned output.

## Synthetic controls and reproducibility

From the candidate directory:

```powershell
& 'D:/Plans/hexGenieOS/runtime/python/Scripts/python.exe' -B scaffold/transport/capture_controls.py
```

Uses only CPython stdlib from the existing 3.11.9 runtime. Socketpairs have no
listener and never connect to the engine/SSH/VM. The fake peer parses actual
request bytes and models the FIN regression; it never executes submitted argv.
Tests cover argv metacharacters/Unicode, fragmented binary output, separate
stderr/nonzero exit, stdin EOF including empty input, synthetic file roundtrip
inside candidate evidence, large output before input, cancellation and timeout
with synthetic child removal, cleanup failure, output cap, malformed protocol,
restriction rejection and refusal to retry. These are transport contract
controls, not operating-system process-tree, filesystem permission or egress
tests. Full names/results and content-free receipts live in `evidence/rec-01/`.

## Required gates before activation or completion

1. Different-family reviewer PASS on this exact manifest. Claude quota blocking
   is not a waiver; builder tests cannot serve as independent review.
2. Select a compatible built-in route first. If extending, separately review an
   external Inspect provider and bounded connector, exclusive container
   ownership, cancellation propagation, startup/teardown, immutable restrictive
   creation config and engine attestation/identity. Never grant a shared user's
   container to this core: uncertain exec cleanup destroys its whole container.
3. Authorize bounded live controls with the existing pinned image and validate
   actual Podman/Docker inspect response shapes. Strict v1.40 framing/profile may
   reject that engine; rejection must remain visible, not silently relaxed.
4. Prove real argv/streams/file byte identity, stdin EOF, nonzero status, timeout,
   cancellation, grandchildren and sample-final teardown. Successful exec alone
   does not prove detached descendants died; sample cleanup still owns that.
   Prove real non-root, read-only root, network/mount/device/socket denials.
5. VERIFY runs actual Inspect repair acceptance with its untouched scorers,
   fixtures and sealed holdouts, including existing positive and negative cases.
   Any mock/synthetic stand-in is NOT_RUN for this gate.

There has been no VM/engine activation, model inference, install, installed
dependency/scorer/fixture change, host service change, commit, merge or push.
