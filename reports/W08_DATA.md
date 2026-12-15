# W08-DATA | Local typed data operations

**EXTEND** the [W01 runner](W01_OWNERSHIP.md) with the [W02 master
IDs](W02_CATALOG.md), [W04 grant](W04_AUTHORITY.md), [W08 file host](W08_FILES.md)
and [read-only SQL owner](../evals/hive_sql/sqlcheck.py). The [adapter](../scaffold/runner/data_primitives.py)
runs in a trusted Windows development process. Live ID occupancy and runtime
admission are unknown. There was no registration, production activation, model
call, network request or data publication.

| ID | Operation | Exact subset |
|---|---|---|
| HIVE-070 | `data_csv`, `data_json` | Typed JSON array to canonical CSV bytes and back, with independent parsing and type-sensitive round-trip comparison. |
| HIVE-141 | `data_active` | Keep positive order counts, sort by count descending and customer ID ascending. |
| HIVE-143 | `data_shop` | Public SQLite fixture only. Return ordered integer pairs of customer ID and order count, including zeros. |
| HIVE-145 | `data_validate` | Return immutable validated rows in input order. Any invalid row denies the whole operation. |
| HIVE-146 | `data_join` | Deduplicate two typed JSON tables by ID and left join counts in customer ID order. Exact repeats collapse. Conflicts and orphan orders fail. |
| HIVE-147 | `data_summary` | Customer, order and zero-order customer counts, minimum, maximum and exact rational mean and median. |

## Host handoff

Use the pinned interpreter and preflight from the [test launcher](../scaffold/runner/test_data_primitives.py).
A single trusted driver owns the process, a stable checkout and a private local
workspace with a plain `policy.yaml` containing `policy_version: 1` and a newline.
Start one host. Supply a fresh empty child for each independently approved
operation. This is the exact public SQL invocation after preflight and imports
of `secrets` and `time`. The trusted `workspace` is an absolute Path.

```python
from scaffold.runner import data_primitives as data, stage_receipt as stage

host = data.DataHost(workspace)
directory = workspace / ("data-" + secrets.token_hex(8))
directory.mkdir()
request = dict(work_id="HX-W08", operation="data_shop", capability="HIVE-143")
payload = b""
grant = stage.Grant(request["work_id"], request["operation"], directory / "result",
                    data.input_digest(directory, request, payload), time.time_ns() + 60_000_000_000)
submit = host.bind_data(directory=directory, grant=grant)
answer = submit(request, payload)
```

Only `submit` accepts producer data. Derive the grant from the driver's own
approval. The digest covers the scope name, exact request, payload SHA-256
and fixture SHA-256 for shop (null otherwise) in compact key-sorted ASCII JSON.
The destination is logical and stays vacant. Each invocation and identical
retry needs a fresh matching version 1 PERMISSION_CHECK ALLOW. The host checks
policy, workspace and directory identity, revocation, expiry, private and ledger
STOP before and after permission, around queries and before release. Invalid
bindings raise ValueError. A failed submission returns `"denied"`. Success
returns immutable `Result(capability, operation, value)`. Separate W08-FILES and
W04 bindings remain available under their own approvals. Denial has no bypass.

## Formats and limits

- Each non-SQL payload is 1–65,536 ASCII bytes. JSON nesting is at most three.
  Escapes, duplicate keys, extra fields, signed or noninteger numbers and
  nonfinite values are refused. A report array contains 1–256 objects with
  exactly `customer_id` (unique integer 1–999999), `order_count` (integer 0–256)
  and `tier` (null, `"basic"` or `"plus"`). Validated row tuples follow that order.
  CSV uses precisely those lowercase names, commas, LF ending every line,
  no quotes or padding and an empty final field for null. No free text or
  formula-bearing cell is supported.
- For `data_join` supply one JSON object with `customers` (1–256 objects with
  customer_id and tier) and `orders` (0–256 objects with order_id and customer_id).
  Both IDs follow the same positive integer bounds. Counts conserve distinct
  orders and every distinct customer appears once.
- `data_shop` accepts only empty bytes. The pinned SQL checker runs three fixed
  SELECTs via `run_readonly`, each limited to 257 rows to detect overflow above
  256, with the owner's five-million-step progress limit and five-second lock
  timeout. Physical file checks and the exact shop SHA-256 surround each query.
  Journal, WAL and SHM sidecars refuse access. Python separately counts orders
  from the two ID projections and checks key uniqueness, references, types,
  totals and every ordered pair against the SQL left join.
- A ten-second monotonic deadline is checked at operation boundaries and
  around queries. It cannot interrupt a blocked system call. The isolated
  test child has an 80-second timeout. Protection against concurrent malicious
  changes or code execution in the trusted process is outside scope.

## Builder evidence

At the integration root run the pinned Python with `-IB scaffold/runner/test_data_primitives.py`
and one group below. The launcher verifies W05 preflight, interpreter, RECORDs,
lock, catalog, owner files and public fixture. Scratch and command logs stay
under `ledger/overseer/packets/W08-DATA/a1/`.

| Group | Builder result | Evidence |
|---|---|---|
| `test` | 4 passed, exit 0 | `builder-test.log` covers all seven operations, real SQL, exact replay with fresh authorization, known aggregates, Python statistics and limits. |
| `contract` | 6 passed, exit 0 | `builder-contract.log` covers master IDs, input binding, file fallback, duplicates, type and null drift, altered ties, missing zeros as in an inner join, inflated counts and broken references. |
| `security` | 7 passed, exit 0 | `builder-security.log` covers decision faults, simulated policy and sidecar changes, actual workspace STOP and directory replacement, expiry, revocation, changed fixture bytes in memory, malformed data and formula refusal. |

Independent review remains open. General SQL, XLS/XLSX/ODS, arbitrary CSV
dialects, other predicates, arbitrary joins, other statistical measures and
the remaining W08 families are outside this slice. No production effect or
Inspect route verdict is claimed.
