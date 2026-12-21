# prompt_ir: Prompt Deconstruction Compiler, Phase 1 (deterministic parts)

Offline scaffold. **Nothing live imports it.** No model calls, no network, nothing installed.
Plan and stack dispositions: `docs/prompt-ir/BUILD_PLAN.md`.

- `schema.py`: `PromptIR`, `Step`, `SoftwareBinding`, `MissingSlot`, `SideEffectLevel`, step types, and the
  Stage 0 types (`StreamClass`, bounded read-only `ContextBuffer`, `PromptOrigin`, `route()`).
  Pydantic v2 (pinned 2.14.4 in `pins.yaml`, importable in the runtime); frozen, unknown keys rejected.
- `registry.py` + `fixtures/tools.json`: four mock tools with side-effect levels and JSON Schemas.
- `linter.py`: Stage 5 (cycles, `$step` refs, schema via pinned jsonschema, approvals, missing slots,
  unknown tool / undeclared level) and `default_approvals()` from Stage 4.
- `emit_hive_op.py`: IR to HIVE-OP envelope (`m:"ec"`), refuses unless the linter is clean, output checked by
  `scaffold/hive_op/validate.py`, constraints verbatim in `d[]`. Use `to_json()` to serialise.
- Stage 0 **classifier is not built** (needs a model). Only the `StreamClassifier` protocol exists. Stages 1 to 3 are not built.

Buffer text is context data. It can never create a step, binding or action by itself.

Run (from the repo root):

    D:/Plans/hexGenieOS/runtime/python/Scripts/python.exe -B -m pytest -p no:cacheprovider scaffold/prompt_ir -q

Origin is fail-closed: `lint(ir, reg, trusted_origin)` and `emit(..., origin=)` take the routing origin; a missing
trusted origin or a missing IR origin means MID_CONVERSATION. STANDALONE is honoured only when both say STANDALONE.

Free-text `d[]` convention: constraints, guardrails and check text use kind `node` (verbatim data, not a
diagnostic). Kind `err` is reserved for real errors, so consumers must not read these entries as failures.

Open questions (owner): meaning of "mid-conversation" (placeholder: buffer non-empty), default tiers `f=U t=C2`.
See BUILD_PLAN sections 9 and 10.
