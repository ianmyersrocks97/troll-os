# hive_op: HIVE-OP/1.0 envelope schema + validator (adoption step a)

Offline scaffold only. **Nothing live uses it**: no prompt path, runner, router or
eval imports it. Owner-supplied spec, `intake-1220b/HIVE-OP-PLAN.md` section 4(a).
Stdlib only; no model calls; no new package.

- `schema.json`: envelope keys `f,t,op,m,s,g,p,d` as the spec defines them.
- `validate.py`: `validate_text()` / `validate_file()` return `{ok, status, errors, warnings, notes, d_data_only}`.
  Rejects bad JSON, duplicate/unknown/missing keys, wrong types, opcode not valid for `m`
  (also checked per `p[]` line), raw `«»` in `d[].v` (escape as `\u00ab`/`\u00bb`).
  Key order is a warning. Text in `d[].v` is data and is never read as opcodes.
- Only `m:"ec"` can be `ok`. `m:"zc"` (Hanzi) parses but returns `status: not_enabled`, `ok: false`.
- CLI: `python validate.py file.json` exits 0 only if ok (1 invalid, 3 not_enabled, 2 unreadable).
- `fixtures/`: valid ec, unused Hanzi, malformed cases, one injection case.

Run tests (from the repo root):

    D:/Plans/hexGenieOS/runtime/python/Scripts/python.exe -B -m pytest -p no:cacheprovider scaffold/hive_op -q

Open owner decisions (plan section 5), none taken here:
1. Adopt HIVE-OP at all, given the daily Nanbeige seat splits some Hanzi opcodes at text start.
2. Keep Magnitude / port 10100 out of scope, or add that runtime (parked today).
3. Store promotion stays D10 owner-signed grants; reject any SQ-1 daemon or HMAC fallback signer.
4. Confirm new spec documents never override `docs/genesis-1217/v2/OWNER_SETTINGS.md`.
