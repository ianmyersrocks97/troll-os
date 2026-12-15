# W07 preflight after a simulated loss of the primary

**NO_ALTERNATIVE from the saved evidence. Live execution NOT_RUN.** Current
eligibility is unknown. Neither deployment has a current identity, health
observation, effective window, resource lease or permission established here.
Keep W07 and S0-05 BLOCKED for live routing.

**EXTEND** the [offline profiles](W07_PROFILES.md) and [W04 verified bridge](W04_AUTHORITY.md).
[HIVE](W01_OWNERSHIP.md) still owns MODEL_ROUTE, policy, permissions, budgets,
Store and Executor. [LiteLLM](../docs/ACQUISITIONS.md) owns Class B transport
and fallback. This comparison cannot reserve capacity, issue a grant, execute
a candidate, switch routes or record model usage.

## Evidence from the two accepted profiles

The launcher anchors the W07 `s9-route-reserve.json` packet at
`a598fb5620752a75d72b7c758af6a9815de3df2f8e0427fdc22fb74f0459d44d`.
It checks all named inputs and binds the W04, W06, W18-LOCAL and W07-PROFILE
reviews to their built commits and integrated revisions. It verifies each
listed log against its accepted post-integration hash. The W07-PROFILE
`after-test.log` inventory is cross-checked against `after-whole-files.log`,
the earlier W07 identity measurement and the existing profile rules. No
command from a packet runs. The two real configuration files are hashed only.

| Saved aliases | Backend ID | Historical SHA-256 | After primary loss |
|---|---|---|---|
| hive-default, incumbent | openai/gpt-oss-20b | `65d06d31a3977d553cb3af137b5c26b5f1e9297a6aaa29ae7caa98788cde53ab` | Same artifact, exclude both |
| local-second | nanbeige4.3-3b | `13e6af49c47760a4f05cb438ca6d0828ff351f937e9f3fd78ae87a54b23c67d8` | Distinct bytes, current evidence unknown |

No weights were opened. GGUF training context, LM Studio's historical comment,
the configured swap window and old service responses cannot establish a
usable window today. The earlier W06 lightweight job measured whole-host
activity. The W07 preflight had a separate historical sample below a prior
executor threshold. Neither establishes model memory needs or current free
memory. The public SQL baseline was mixed. Its aggregate and the reported
fault cannot establish per-sample attribution or recovery.

## Synthetic comparison

The disposable local policy is version 1 with the original common loopback
label, zero pricing and zero run, task and daily USD ceilings. HIVE receives
one candidate at a time. All seven original request and decision SHA-256 pairs
matched. The test log records each pair. No model request was made.

| Synthetic candidate | Input | Estimated USD | Direct HIVE answer | Host comparison |
|---|---:|---:|---|---|
| hive-default | 1 | 0 | hive-default | Unverified entry |
| local-second | 3,072 | 0 | local-second | Fits with fixture evidence only |
| local-second | 3,073 | 0 | local-second | Insufficient reserve |
| local-second | 3,276 | 0 | local-second | Insufficient reserve |
| local-second | 3,277 | 0 | BLOCKED | Input over limit |
| local-second | 1 | 0.001 | BLOCKED | Synthetic cost exceeds zero ceiling |
| incumbent | 1 | 0 | BLOCKED | Unregistered in test policy and aliases the primary |

An independent integer check compared every actual single-candidate decision
for `local-second` from 1 through 4,097 inputs. The input limit is
`floor(4 × 4096 / 5) = 3276`. Generation requires `input + 1024 <= 4096`.
**3,072** fit both limits, **204** passed only the input gate and **821**
were blocked. The sweep took 4.589 s on this host. These integers are test
shapes. They establish no token usage, model capacity or provider billing.

## Using and checking the comparison

Run the following from the assigned Windows integration root with Python 3.11.
Builder logs are in `ledger/overseer/packets/W07-PREFLIGHT/a1/builder-<group>.log`.

| Command | Builder exit | Wall seconds including child and cleanup |
|---|---:|---:|
| `python -IB ops/test_local_route_preflight.py test` | 0 | 6.112 |
| `python -IB ops/test_local_route_preflight.py contract` | 0 | 1.910 |
| `python -IB ops/test_local_route_preflight.py security` | 0 | 1.510 |

Use [Review](../ops/local_route_preflight.py) only inside the trusted
[test driver](../ops/test_local_route_preflight.py). The driver owns the
candidate, two synthetic identities, slot observations, simulated clock,
budget expiry and exact request. It must attest that the primary is down.
Only `check(data)` consumes request bytes. Each issued challenge is spent even
on failure. The MODEL_ROUTE request digest binds the challenge, input,
reserve, policy, observation and lease. The host rechecks policy and STOP
around each decision and checks for substitution, expiry and revocation
before returning. A changed or missing policy refuses the check. A changed
source or evidence pin aborts the run. No denial initiates another request.

`TEST_ONLY_PROPOSAL` means the sole distinct test option passed this one
comparison. `NO_ALTERNATIVE` includes unknown or expired evidence, wrong
deployment, a blocked policy and insufficient reserve. Log rows for bound
checks show candidate, input, reserve, reason, HIVE outcome, host digest,
request digest and decision digest. Dashes indicate no accepted decision
record. An identical replay cannot repeat an effect.

The launcher validates the W05 interpreter, lock, RECORD metadata and public
SQL fixture hash before launch. The child uses a clean environment,
`HIVE_RESOURCE_FIXTURE=1`, a private temporary profile and the verified
W04 import. It checks for an unchanged budget and removes no original
evidence. The parent checks input identities again and removes its own
scratch. The child has a cooperative 60 s deadline and a 65 s process timeout.
Audit checks deny network, child launches and writes outside the two test
files. These checks assume trusted code, a single driver and exclusive scratch.
Python audit events cannot contain hostile native code or concurrent file
replacement. Peak RAM and VRAM were unmeasured.

To fall back, omit this companion and retain the existing offline profile
and S0-05 checks. No gateway defaults or receipt behavior changed. Before a
live decision, obtain fresh deployment, availability, context and resource
evidence through the existing owners. Preserve D16, D23 and streaming HOLD.
Complete the [S0-05](../workorders/S0-05.md) Inspect comparisons including
repair, per-sample attribution after fault, exact restoration and OBS evidence.
Holdouts and independent VERIFY remain separate. No release or live fallback
is authorized here.
