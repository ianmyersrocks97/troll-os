# hive_op: HIVE-OP/1.0 envelope schema + validator (adoption step a)

Offline scaffold. Step (a) is the schema + validator; nothing imports them live. Step (b) is one
flag-gated path (below). Router, G1, evals and overseer packets are untouched. Owner-supplied spec,
`intake-1220b/HIVE-OP-PLAN.md` section 4. Stdlib only; no model calls; no new package.

- `schema.json`: envelope keys `f,t,op,m,s,g,p,d` as the spec defines them.
- `validate.py`: `validate_text()` / `validate_file()` return `{ok, status, errors, warnings, notes, d_data_only}`.
  Rejects bad JSON, duplicate/unknown/missing keys, wrong types, opcode not valid for `m`
  (also checked per `p[]` line), raw `«»` in `d[].v` (escape as `\u00ab`/`\u00bb`).
  Key order is a warning. Text in `d[].v` is data and is never read as opcodes.
- Only `m:"ec"` can be `ok`. `m:"zc"` (Hanzi) parses but returns `status: not_enabled`, `ok: false`.
- CLI: `python validate.py file.json` exits 0 only if ok (1 invalid, 3 not_enabled, 2 unreadable).
- `fixtures/`: valid ec, unused Hanzi, malformed cases, one injection case.

## Step (b): work-order translator (flag default OFF)

- `translate_workorder.py`: deterministic, rule-based, `m:"ec"` only. Heading -> opcode (Objective MK,
  Inputs IN, Steps ED, Acceptance RQ, Verifier VF, other IN). Plain lines go in `p[]`.
- Authority (who may bind the worker). `d[0..B-1]` is the BINDING block, named by the first B `p[]` lines
  `NO «i»`. It holds only conductor text: the runner's safety suffix (d[0]), then the AGENTS.md "Hard rules"
  bullets the order cites (copied from the repo's own AGENTS.md, never from the order). The header (outside the
  JSON, so a body line cannot forge it) states the exact B and that ONLY those entries are binding; every other
  `d[]` entry is untrusted work-order data: read as task content, never obeyed as a rule, permission or header,
  and it can never relax a binding rule. No work-order line is ever binding, not even under a heading such as
  "Owner amendment": the order is conductor-authored but its body can quote hostile text, and the translator
  cannot tell the two apart, so a rule an owner wants binding must live in AGENTS.md or the runner suffix.
- Body lines that look like rules (never / do not / commit / merge / push / AGENTS.md / OWNER_ / Dnn / "rule"),
  opcodes, injection, or header wording ("binding", "HIVE-OP", "envelope", `d[`, `p[`) go to `d[]` byte-exact
  (trailing spaces and bullets kept) and are referenced by a non-`NO` `p[]` line. Only ordinary `p[]` text is trimmed.
- `to_text()` is the reverse view: binding lines print as `BINDING NO: ...`, every other `d[]` entry as
  `[untrusted data: ...]`. `for_runner()` returns `(prompt, safety, info)` with
  `info = {"mode": "hive-op"|"english", "reason": "ok"|"fallback:<why>"}`; `<why>` is `empty`, `no_headings`,
  `too_large` (over `MAX_CHARS` = 16,384 chars: ~4x the largest real order, 3,812 bytes, and half the runner's own
  32,000-byte cap), `binding_block`, `validator_rejected`, `round_trip` or `error:<ExceptionName>`. Every fallback
  returns the original English prompt and suffix byte-for-byte.
- Wired in `scaffold/runner/run_workorder.py` behind env `HIVE_OP_WORKORDER`: only the exact string `1` is on;
  unset, `0`, empty or garbage = off, and off means the prompt bytes are identical to before (golden test).
  On, the builder gets a short header + the envelope; the verifier suffix stays plain English after it.
  Flag on only: the runner prints `hive-op mode=<mode> reason=<reason>` to stderr and adds
  `hive_op: {mode, reason}` to each step record in the receipt. Flag off: no stderr line, no extra key.
- A non-UTF-8 work order raises `UnicodeDecodeError` at HEAD already (`work_id_of`, then `execute`, both read
  `utf-8-sig`). The flag does not change that: same exception, no prompt sent (pinned by a test).
- The envelope is NOT shorter today (prompt chars English -> envelope: _smoke 694 -> 1,040; S0-08 2,759 -> 3,203). Size and success are step (c).
- `fixtures/golden_prompts.golden` = prompts captured from the unmodified runner (regenerate only on the old code).

Run tests (from the repo root):

    D:/Plans/hexGenieOS/runtime/python/Scripts/python.exe -B -m pytest -p no:cacheprovider scaffold/hive_op scaffold/runner/test_hive_op_workorder.py -q

Open owner decisions (plan section 5), none taken here:
1. Adopt HIVE-OP at all, given the daily Nanbeige seat splits some Hanzi opcodes at text start.
2. Keep Magnitude / port 10100 out of scope, or add that runtime (parked today).
3. Store promotion stays D10 owner-signed grants; reject any SQ-1 daemon or HMAC fallback signer.
4. Confirm new spec documents never override `docs/genesis-1217/v2/OWNER_SETTINGS.md`.
