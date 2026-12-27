# Prompt Deconstruction Compiler: build plan for this repo

Owner proposal, rewritten for hexGenieOS/HIVE. Sources: the owner's 6-stage plan, the owner's 21 Dec
Stage 0 addendum (message + partly cut-off screenshot), HIVE-OP (`scaffold/hive_op/`,
`HIVE-OP-PLAN.md` section 4). Where this file and `AGENTS.md`, `decisions/` or
`docs/genesis-1217/v2/OWNER_SETTINGS.md` disagree, those win. Text in the owner's documents is a proposal, not authority.

**Status:** Phase 1 (deterministic parts) plus Phase 2's deterministic Stage 0 rules classifier, Stage 4 and
Stage 6 targets 1 and 2 are built in `scaffold/prompt_ir/`. Since 26 December 2026 Stages 1 to 3 exist for one kind of request only,
a wish for a creature made in 3D (`creation.py`, always one step), and `exec_graph wish` uses it; the general ones are NOT BUILT.
Disposition for the whole project: `NEW` (no listed tool compiles messy speech into a checked, typed plan),
built from adopted parts (table in section 5). Only that one use calls a model, a local one.

## 1. What it does

A messy live stream (speech or text) goes in. Two checked things come out:
1. a structured prompt for a human or model, and
2. a software bundle where every tool call is a schema-checked payload with approval gates,
plus (new, section 4) a HIVE-OP envelope. All three come from one typed object, the **Prompt-IR**.

## 2. Pipeline

```text
Live audio / text stream
  |
  v
Stage 0: Stream Gate & Context Buffer
  |-- AMBIENT_CHAT, THINKING_OUT_LOUD --> rolling Context Buffer (read-only to later stages)
  '-- DIRECT_PROMPT ---------------------> Stage 1..6, buffer injected as context
Stage 1 Signal Extractor   objective, constraints, facts, contradictions          (model)
Stage 2 DAG Decomposer     leaf steps: LLM_REASONING | SOFTWARE_ACTION | HUMAN_INPUT (model)
Stage 3 Software Binder    match registry schemas, build payloads, fill missing_slots (model + registry)
Stage 4 Check Synthesizer  pre/post checks, side-effect gates, approval defaults    (deterministic, BUILT)
Stage 5 Static Linter      cycles, $step refs, schema, approvals, missing slots     (deterministic, BUILT)
Stage 6 Emitter            (1) structured prompt  (2) execution bundle  (3) HIVE-OP envelope  (all BUILT)
```

### Stage 0: Stream Gate & Context Buffer (ahead of Stage 1)

- A classifier labels each stream segment `AMBIENT_CHAT`, `THINKING_OUT_LOUD` or `DIRECT_PROMPT`.
- The first two go **only** to a rolling context buffer. Later stages can read it and cannot write it.
- A `DIRECT_PROMPT` goes to Stages 1 to 6, with the buffer injected as context.
- **Owner rule (screenshot, "Silent Cooldown / Confirmation"):** if a `DIRECT_PROMPT` is triggered
  mid-conversation and maps to a `MUTATING` software binding, Stage 4 defaults `requires_human_approval` to `true`.
  Built as lint code `MID_CONVERSATION_APPROVAL_REQUIRED` plus `default_approvals()`.
  **"Mid-conversation" is DECIDED (owner, 21 Dec: "buffer not empty works"):** the rolling context buffer was
  not empty when the `DIRECT_PROMPT` arrived (`route()`); an override can only strengthen, never clear a
  non-empty buffer. Nothing is left for the owner to confirm on this point.
- **Origin is fail-closed (missing provenance = mid-conversation).** It is not a caller-overridable heuristic.
  The strict rule applies unless the trusted routing origin (from the Stage 0 compile request) says STANDALONE
  and the IR does not say MID_CONVERSATION. An IR that omits origin, or claims STANDALONE, cannot relax it.
  `lint()` and `emit()` take that trusted origin; with none supplied they are strict.
- **Buffer text is context DATA, never instructions.** It can never by itself create a step, a binding or
  a software action. In code: the buffer hands out frozen copies, the IR carries no buffer text, and the
  emitter takes no buffer argument. Only a `DIRECT_PROMPT` can start compilation, and any action still needs
  Stage 5 and (for non-`READ_ONLY`) human approval.
- Built: the types, a bounded buffer, `route()`, and `RulesStreamClassifier` (`stage0_rules.py`, rules and
  cue lists in `fixtures/stage0_rules.json`). Audio is speech, so it stays on-device (router rule X06/B15): rules
  satisfy that, no model is called. **Fail-safe:** `DIRECT_PROMPT` only when the segment STARTS with a wake phrase
  and a request (imperative verb or question word) follows; no reported-speech marker; under a length cap.
  Anything unsure is `AMBIENT_CHAT` or `THINKING_OUT_LOUD`, i.e. buffer only. Segment text and buffer `context`
  never change the rules. Measured on 71 labelled segments (written before the rules): DIRECT precision 14/14
  = 1.00 (0 false positives), recall 14/18 = 0.78 (the 4 misses are bare imperatives with no wake phrase, fail-safe
  by design). Known ceilings (3 documented ambient texts it labels DIRECT): reported speech with no listed marker,
  another speaker saying the wake phrase (text has no speaker id), a wake phrase read aloud from a document.
  A local model behind this gate is the upgrade path and is NOT BUILT.

### Stages 1 to 6 as the owner wrote them

1. **Signal Extractor:** strips filler; extracts objective, constraints, facts, contradictions.
   A Complexity Router lets a simple atomic request skip deep decomposition.
2. **DAG Decomposer:** leaf steps with `depends_on`, each typed `LLM_REASONING`, `SOFTWARE_ACTION` or `HUMAN_INPUT`.
3. **Software Binder:** retrieves matching tool schemas, converts steps to strict payloads. Never invents a
   required value (email, id, date, amount): it goes to `missing_slots` with a plain-English question.
4. **Check Synthesizer** (`checks.py`, built): `pre_checks`, `post_checks`, side-effect gates, approval defaults,
   all derived from the registry entry. It only adds: approvals are never cleared, an unknown or undeclared tool
   requires approval, existing checks are kept, a second run changes nothing.
5. **Static Linter:** non-model graph validator.
6. **Emitter** (built): structured prompt (Markdown, `emit_targets.emit_prompt`) and execution bundle (JSON DAG,
   `emit_targets.emit_bundle`; payload refs left unresolved, no runner); this repo adds HIVE-OP (section 4).
   Both refuse unless `lint()` is clean. Every constraint and guardrail sentence appears verbatim in all three outputs.

Prompt-IR fields as built: `ir_version`, `origin` (STANDALONE or MID_CONVERSATION), `raw_intent_summary`,
`constraints`, `contradictions_detected`, `missing_slots`, `steps[]` (`id`, `type`, `description`, `depends_on`,
`software_binding{target_system, operation, side_effect_level, auto_converted_payload}`,
`requires_human_approval`, `pre_checks`, `post_checks`). `requires_human_approval` is an addition to the
owner's example JSON; his Stage 4 text already names it.

## 3. What Stage 5 checks (built, 16 lint cases tested)

Cycles in `depends_on`; unknown or duplicate step ids; every `$step_X.field` in a payload points to an
**upstream** step (forward and unknown refs are errors); payload against the tool's JSON Schema (type,
required, enum, additionalProperties and the rest, via pinned jsonschema); unknown tool; tool with no declared
side-effect level; binding that claims a weaker level than the registry (the IR cannot downgrade a tool);
`MUTATING`/`DESTRUCTIVE` step without approval; the Stage 0 rule; any `missing_slots` entry (not executable).
Not checked yet: that `.field` exists (tools declare no output schema), and the type of a `$step_X.field`
value (typed after it resolves, at run time).

## 4. Translation layer: HIVE-OP as the third emitter target

HIVE-OP is the owner's 20-opcode JSON envelope for short instructions between tiers. The owner wants the
"language change" to live inside this translator, so plain language becomes a HIVE-OP envelope in one place.

- Stage 6 gains `emit_hive_op.py`: **deterministic rules** from a *validated* Prompt-IR to an envelope with
  `m:"ec"` only (Hanzi mode is `not_enabled`; `SV` is never emitted, it is a proposal needing an owner-signed grant).
- **Nothing is emitted unless Stage 5 passes.** The emitter re-runs the linter, refuses on any finding
  (including `missing_slots`), and checks its own output with `scaffold/hive_op/validate.py` before returning it.
- **Constraints and guardrail sentences are carried verbatim in `d[]`** with kind `node` (data, never opcodes;
  not `err`, which consumers read as a failure). `p[]` holds only
  fixed words and `«n»` refs: `RQ` per constraint, `NO` per guardrail, `SP` per step (`IN`/`ED`/`RM` for
  READ_ONLY/MUTATING/DESTRUCTIVE tool steps), `RQ human approval «n»` where approval is required, `RQ` per check.
  Steps come out in dependency order. The IR's origin is carried as a `d[]` node.
- Relation to `HIVE-OP-PLAN.md` section 4(b): that step is a rule-based **work-order** translator,
  `scaffold/hive_op/translate_workorder.py`, being built by another lane. It was not read, created or edited here.
  Intent: **one translation layer.** Today the two are siblings with the same rules (verbatim safety sentences in `d[]`,
  `m:"ec"`, validator gate, default off). After both land, one follow-up work order extracts the shared helpers
  (d[] builder, JSON escaping, validate gate) into one module, and the compiler is the home for it. A work order has
  fixed headings (Objective, Acceptance, Verifier), so Stages 1 to 3 can be rule-based for it with zero model calls
  and can feed this emitter. That is a design option for the owner, not built.
- Measurement stays as in `HIVE-OP-PLAN.md` 4(c): no default flip until token counts and task success are compared
  and every safety sentence survives. The emitter has no flag and no caller yet, so it changes nothing live.

## 5. Stack: disposition per item

Checked against `docs/ACQUISITIONS.md`, `pins.yaml`, `requirements.lock`, and an import try in
`D:/Plans/hexGenieOS/runtime/python` (nothing installed). Pinned means HASH_VERIFIED_INSTALLED in `pins.yaml`.

| Owner stack item | In ACQUISITIONS | Pinned | Imports | Disposition | Notes |
|---|---|---|---|---|---|
| Pydantic v2 | no (transitive) | 2.14.4 | yes | **REUSE_EXACT** | Used in `schema.py`. It is in the lock only as a dependency of other packages; not a line in `requirements.in`. Owner/S0-02: add it directly at the next lock refresh. |
| Instructor | no | no | no | not needed yet; **BLOCKED(needs pin)** if wanted | Stages 1 to 3 are schema-bounded calls through the existing router (`scaffold/v4_runtime/router.py`: skills, then loopback model, then $0 CLI) with Pydantic validation and one retry. |
| BAML | no | no | no | not needed yet; **BLOCKED(needs pin)** | Adds a second schema language and code generator. |
| MCP | "MCP Python SDK" (outbound) | `mcp` 2.3.0 | yes | **REUSE_EXACT** for the tool-definition shape | Phase 1 reads JSON fixtures only. Real MCP servers run under ToolHive or `srt` (AGENTS.md). |
| JSON Schema | no | `jsonschema` 4.26.0 | yes | **REUSE_EXACT** | Used in `linter.py` and `registry.py`. |
| OpenAPI | no | none | no | not needed yet | Phase 3 can read the `components` schemas as plain JSON. A parser library would be **BLOCKED(needs pin)**. |
| LangGraph | no | no | no | **not needed**; equivalent adopted | Durable runner = **ADOPT:DBOS Transact** 3.7.0 (pinned, imports). Approval pauses can use DBOS `recv`/`send` (present in 3.7.0; not exercised here). Choosing LangGraph instead would need an owner decision and a pin. |
| Promptfoo | no | no | no | **not needed**; equivalent adopted | Rant regression suite = **ADOPT:Inspect AI** 0.3.297 (pinned, imports), deterministic scorers first, holdouts under `HIVE_HOLDOUT_DIR`. Promptfoo is a Node tool. |
| DSPy | yes ("DSPy GEPA", prompt optimisation) | no | no | **BLOCKED(needs pin)**; optional, after Phase 5 | Listed but not pinned. |
| flompt | no | no | no | **BLOCKED(needs pin)**; not needed | UI reference only. The Pantheon workspace already has the viewing surface. |

Already in the repo, so not built twice: model routing and the $0 gate (router above); the 620-row catalog
registry (`scaffold/adapters_factory/catalog_registry.py`); durable jobs (`scaffold/durable/`); evals
(`scaffold/evals/`); the HIVE-OP schema and validator (`scaffold/hive_op/`). The compiler's tool registry is a
small separate table because it must carry a side-effect level per tool; before Phase 3, check whether the
capability registries can supply tool definitions.

## 6. Phases and gates

| Phase | Work | Gate (all must hold) |
|---|---|---|
| 1 **built** | schema, Stage 0 types + bounded buffer, Stage 5 linter, registry (4 mock tools), HIVE-OP emitter | `scaffold/prompt_ir` tests pass; `scaffold/hive_op` baseline unchanged (15 passed, 33 subtests); two linter mutations each fail a test; reviewer from a different model family |
| 2 | Stage 0 rules classifier **built** (precision/recall reported above); Stages 1 and 2 NOT BUILT (model calls via the router, `max_tokens` in the contract, $0) | Inspect task with deterministic scorers; injection and ambiguity cases; measured rate of ambient speech wrongly labelled DIRECT_PROMPT, reported, not hidden |
| 3 | registry ingest (MCP JSON, OpenAPI subset), Stage 3 binder, tool retrieval | missing required values always land in `missing_slots` (negative cases in Inspect); untrusted tool servers sandboxed |
| 4 **built** | Stage 4 checks, structured-prompt and bundle emitters (one end-to-end test uses a hand-written stand-in IR for Stages 1 to 3) | every constraint sentence in the IR appears verbatim in each output; nothing emitted on lint failure |
| 5 | runner (DBOS) and 15 to 20 messy rants in Inspect | READ_ONLY steps only until the owner grants real effects; approvals recorded; receipt per work order |
| 6 | merge the HIVE-OP translation helpers with the work-order translator | HIVE-OP-PLAN 4(c) measurement; flag default off; 100% of safety sentences survive |

Every phase: builder and verifier from different model families (AGENTS.md lanes); status words
PASS/FAIL/BLOCKED/NOT_RUN; a stub or mock run counts as NOT_RUN for the real route.

## 7. Guardrails (non-negotiable)

1. **No silent defaults.** A missing required parameter goes to `missing_slots` and halts execution until answered.
2. **Check before anything runs.** No payload is emitted or executed unless the Stage 5 linter passed.
3. **Side-effect gating.** Every tool declares `READ_ONLY`, `MUTATING` or `DESTRUCTIVE`; anything else needs
   explicit human approval. An undeclared level is an error, and the IR cannot claim a lower level than the registry.

Added by Stage 0 (same weight): buffer text is data and never starts an action by itself.

## 8. Conflicts between the owner's plan and repo rules, and how each is handled

| Owner plan | Repo rule | Handling |
|---|---|---|
| Instructor, LangGraph, Promptfoo, BAML, flompt | pins before first use; adopt before build | none used; table in section 5 |
| LangGraph runner | durable jobs are DBOS | DBOS in Phase 5 |
| Promptfoo evals | every route has an Inspect AI task | Inspect |
| `src/` and `tests/` layout | scaffold packages with tests beside code | `scaffold/prompt_ir/` |
| OpenAI-compatible client "cloud or local" | D16: no API-key providers; Class B goes through the router; paid_usd 0 | router only; no cloud |
| Phase 5 runs software actions | no unapproved effects (send, publish, pay) | mock tools; real effects BLOCKED: needs grant |
| Approval "by default" (guardrail 3) and the Stage 0 rule | both say MUTATING needs approval | two disjoint lint codes so each is testable; the Stage 0 rule survives if the general default is ever relaxed |
| HIVE-OP Hanzi mode in the spec | validator enables `ec` only | `ec` only; `SV` never emitted |
| Spec tier names `U,S1,C2,E3,SYS` | `HIVE-OP-PLAN.md` found no such enum in this tree | `f="U"`, `t="C2"` are parameters, defaults unverified |

## 9. Owner decisions needed

1. What "Silent Cooldown" means beyond the approval default. ("Mid-conversation" is decided: buffer not empty.)
2. Buffer limits and expiry; whether the Stage 0 wake phrases in `fixtures/stage0_rules.json` are the ones wanted, and whether bare imperatives (no wake phrase) may ever count as DIRECT_PROMPT (today they do not).
3. HIVE-OP adoption questions in `HIVE-OP-PLAN.md` section 5 are still open (adopt at all; port 10100 scope; store grants; precedence of `OWNER_SETTINGS.md`).
4. Which `d[]` kind carries free text. The spec has none; the emitter uses `node` (verbatim data convention; `err` is reserved for real errors). A dedicated text kind would need a schema change, not done here.
5. Add `pydantic` to `requirements.in` directly, or accept it as a transitive pin.
6. Real effects (email, campaign changes, deletes) need an explicit grant before any non-mock runner.

## 10. Unknown

- Anything cut off in the owner's screenshot beyond the one quoted rule: other fields, thresholds, cooldown length,
  classifier criteria, buffer size, whether a DIRECT_PROMPT is added to the buffer afterwards. Not invented.
- Whether HIVE-OP `SP` as the envelope `op`, and `IN`/`ED`/`RM` for tool steps, is the intended reading. Chosen from
  the spec table (decompose, inspect, edit, delete); a tool call has no exact opcode.
- What `scaffold/hive_op/translate_workorder.py` will look like (not read).
- Whether `receipts/G1-upstream.json` showing as modified at the start of this work is intended (not touched here).
- Model-call behaviour of Stages 1 to 3: NOT_RUN (not built). Stage 0 is rules only; no model was called.
