# Pantheon Notes desktop bridge

A first-party Windows host can ask the [typed Genie controller](../typed_genie/README.md) for a deterministic comparison or checklist, present its exact citations and offer an editable Markdown copy in Work. Only the approved synthetic Harbor and Orchard pairs are available. The interface has no write-back operation. It accepts no user documents, prompts, file locations, URLs, credentials, model responses or shell commands.

## Host contract

Launch a new process with the following fixed settings for each request. Keep the launcher and working directory under control of the trusted desktop host. The UI only supplies an allowlisted packet.

| Setting | Required value |
| --- | --- |
| Executable | `D:\Plans\hexGenieOS\runtime\python-no-build-s0-02-fix\Scripts\python.exe` |
| Working directory | `D:\hive-work\genesis-1217` |
| Argument array | `["-IB","ops/typed_bridge/worker.py"]` |
| Input | One UTF-8 JSON object, at most 512 bytes. Close stdin within 5 seconds. |
| Output | One JSON object on stdout followed by LF, at most 24 KiB total. Drain the pipe while waiting. |
| Time limit | 180 seconds per process, including input. Allow 190 seconds at the host. |
| Exit | 0 for success or 2 for refusal. Reject unexpected exits, absent output or malformed replies. |

Use direct process creation, no shell, no inherited secrets, and a fixed working directory. Bind requests to the initiating trusted desktop window. Treat all other renderers and embedded content as untrusted. The host should validate the request before launch, then verify the response schema, action, job or selection, safety fields and plain-text constraints again. Discard stale results if the user has switched jobs. The pipe has no listener or authentication feature. Do not expose it to web pages, URL handlers, extensions or a general command runner.

## Requests

Send exactly one of these objects. Additional or duplicate fields are refused. Replace the example job with an ID returned by the bridge.

```json
{"schema":"typed-bridge-v1","action":"compare","pair":"harbor"}
```

```json
{"schema":"typed-bridge-v1","action":"checklist","job":"wo-0123456789abcdef","selected":["C1","C3"]}
```

```json
{"schema":"typed-bridge-v1","action":"open","job":"wo-0123456789abcdef"}
```

```json
{"schema":"typed-bridge-v1","action":"cite","job":"wo-0123456789abcdef","change":"C1","side":"before"}
```

```json
{"schema":"typed-bridge-v1","action":"status"}
```

```json
{"schema":"typed-bridge-v1","action":"restart"}
```

- The pair is `harbor` or `orchard`. A job ID is `wo-` followed by exactly 16 lowercase hexadecimal characters.
- Select two distinct changes from `C1`, `C2` and `C3`. The controller normalizes their order. A checklist requires an accepted comparison as its parent.
- Side is `before` or `after`. Asking for an absent side or a change outside a checklist is refused.
- Status lists verified state. Restart asks the controller to recover pending work and recheck accepted jobs. A timeout does not imply cancellation. Check status before deciding to restart.

## Replies

All replies carry these fixed fields.

```json
{"schema":"typed-bridge-v1","fixture":true,"activation":false,"production_admission":"BLOCKED","model_calls":0}
```

Success adds `ok: true`, `action` matching the request and `result`.

| Action | Result fields |
| --- | --- |
| Compare, checklist, open | `job`, `state="ACCEPTED"`, `verified=true`, `pair`, `recipe`, `selected`, `parent`, `changes`, `markdown`, `markdown_sha256`, `receipt_sha256` |
| Cite | `job`, `verified=true`, `change`, `side`, `source` |
| Status, restart | `jobs`, an array with at most eight rows. Each has `job`, `state`, `verified`, `pair`, `recipe`, `selected`, `attempts`. |

A comparison has recipe `compare`, an empty selection and a null parent. A checklist has recipe `checklist`, two selected change IDs and its comparison job as parent. Each change has `id`, `kind` (Changed, Removed or Added), `before` and `after`. An absent side is null. Each present side or citation source carries `file` (a sample basename), `sha256`, `line` (one-based), `offset` (zero-based UTF-8 byte offset), `length` (byte count excluding line endings) and `text`. No filesystem paths cross the pipe.

A refusal adds only `ok: false`, `error` and a fixed human-readable `message`. Possible codes are `bad_request`, `bad_launcher`, `busy`, `stopped`, `unavailable`, `missing_side`, `pending` and `timeout`. No result, input echo or exception details accompany a refusal.

## Editing and recovery

1. On a verified report, hash the UTF-8 bytes of `markdown` before altering line endings. Compare with `markdown_sha256`. The worker caps Markdown at 8 KiB.
2. Present it as inert text. Offer an explicit action to copy into a fresh editor buffer. Keep any existing draft intact. Do not evaluate markup, resolve links or run commands.
3. Keep the original job ID and two hashes separate from the draft. Once edited, the draft is the user's independent copy. The verified badge applies only to the original.
4. Reopen by job ID for a fresh verified copy. Never send draft text back to this bridge.

The worker checks the pinned interpreter and CLI sources. It delegates the reviewed HIVE, DBOS and G1 reopening checks to the CLI. It then matches the request, regenerates the exact export from the pinned synthetic sources, rechecks the saved Markdown and receipt hashes, and reads each cited line again at its recorded byte location. A per-profile Windows byte lock covers the full operation alongside W28's own worker fencing. Only the fixed existing W28 ranking and verifier subprocesses run within this path. There is no inference or network transport.

For development the dedicated desktop profile is `D:\hive-work\genesis-checks-1217\typed-genie\trial-bd9e1217` with the sibling marker `trial-bd9e1217.desktop`. It uses W28's accepted isolated profile naming convention and has no fault verb. The bridge never selects the CLI's `notes` profile. Only a comparison may initialize the desktop profile. First-use status returns an empty list. No other action creates state on first use. The trusted host must protect the checked-out code, the pinned dependencies and the local profile. This development adapter grants no production admission.

## Reproduce in the Genesis checkout

```powershell
$python = 'D:\Plans\hexGenieOS\runtime\python-no-build-s0-02-fix\Scripts\python.exe'
& $python -IB ops\typed_bridge\test_contract.py
& $python -IB ops\typed_bridge\test_smoke.py --integration harbor
& $python -IB ops\typed_bridge\test_smoke.py --integration orchard
```

Each smoke runs the worker's actual pipe handler in fresh processes using a separate random disposable profile. It verifies the initial absence of data, lock contention, comparison, citations, checklist, refusal of edit submissions, restart, status and exact reopens. It edits a copy in memory and compares the original ten files' SHA-256 digests, file identities and modification times, plus the exact count of two receipts. Successful runs remove only their validated disposable profile and lock marker. No ordinary desktop or CLI data participates.
