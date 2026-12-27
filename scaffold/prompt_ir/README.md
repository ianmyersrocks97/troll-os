# prompt_ir: Prompt Deconstruction Compiler

One live use: `python -m scaffold.exec_graph wish` sends every wish for a creature through `creation.py`. Local model only,
through the planner's router; nothing installed. The other parts call no model and are used by nothing else live.
Plan and stack dispositions: `docs/prompt-ir/BUILD_PLAN.md`.

- `schema.py`: `PromptIR`, `Step`, `SoftwareBinding`, `MissingSlot`, `SideEffectLevel`, step types, and the
  Stage 0 types (`StreamClass`, bounded read-only `ContextBuffer`, `PromptOrigin`, `route()`).
  Pydantic v2 (pinned 2.14.4 in `pins.yaml`, importable in the runtime); frozen, unknown keys rejected.
- `registry.py` + `fixtures/tools.json`: four mock tools with side-effect levels and JSON Schemas.
- `linter.py`: Stage 5 (cycles, `$step` refs, schema via pinned jsonschema, approvals, missing slots,
  unknown tool / undeclared level) and `default_approvals()` from Stage 4.
- `emit_hive_op.py`: IR to HIVE-OP envelope (`m:"ec"`), refuses unless the linter is clean, output checked by
  `scaffold/hive_op/validate.py`, constraints verbatim in `d[]`. Use `to_json()` to serialise.
- `stage0_rules.py` + `fixtures/stage0_rules.json`: `RulesStreamClassifier` (no model). Fail-safe: DIRECT_PROMPT only
  after a wake phrase at the very start plus a request; unsure goes to the read-only buffer. Fixtures:
  `fixtures/stage0_segments.json` (71 labelled + 3 known ceilings); `python -m scaffold.prompt_ir.test_stage0_rules` prints the numbers.
- `checks.py`: Stage 4, derives pre/post checks and approvals from the registry; only strengthens.
- `emit_targets.py`: Stage 6 structured prompt (Markdown) and execution bundle (JSON); lint-gated like the HIVE-OP emitter.
- `creation.py`: **Stages 1 to 3, for one kind of request only**: a wish for a creature made in 3D.
  Stage 1 is a model answer that code checks: must-haves are copied word for word and together hold every word that matters; facts
  are the model's own, marked so, and one that goes against a must-have is dropped with the reason; a real gap becomes a question.
  Small closed questions come first (two legs or four; what kind of thing it holds; a woman or a man), so code, not the model, picks the
  recipe, the kind and the lending body; one more question asks how the held thing is built. The model gets output room for its thoughts
  on top of the router's limit (`thinking_room` in `fixtures/models.json`).
  Stage 2 is always one step and Stage 3 binds it to the god or the animal recipe, whose payload `IntentPlanner.fill()` writes.
  **There is no general decomposer and no general binder.** Stages 4 and 5 are used as they are; the approval is the owner's look at the pictures.
  An order whose final wording lost a must-have goes back with the reason, within the same three tries. The check compares words, not meaning.
- `wording.py` + `fixtures/models.json`: Stage 6 per reader. One profile per exact model id; an unknown id gets the neutral default and the log
  says so. Every rule is marked "guide" (with the maker's page) or "measured here". Nothing is cut to fit: too long is refused.
- `test_stage4_6.py` runs one end-to-end test with a hand-written stand-in IR.

Buffer text is context data. It can never create a step, binding or action by itself.

Run (from the repo root):

    D:/Plans/hexGenieOS/runtime/python/Scripts/python.exe -B -m pytest -p no:cacheprovider scaffold/prompt_ir -q

Origin is fail-closed: `lint(ir, reg, trusted_origin)` and `emit(..., origin=)` take the routing origin; a missing
trusted origin or a missing IR origin means MID_CONVERSATION. STANDALONE is honoured only when both say STANDALONE.

Free-text `d[]` convention: constraints, guardrails and check text use kind `node` (verbatim data, not a
diagnostic). Kind `err` is reserved for real errors, so consumers must not read these entries as failures.

"Mid-conversation" is decided (owner, 21 Dec): the context buffer was not empty when the DIRECT_PROMPT arrived.
Open questions (owner): default tiers `f=U t=C2`, bare imperatives without a wake phrase.
See BUILD_PLAN sections 9 and 10.
