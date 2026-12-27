"""Two-stage intent planner: zero-model deterministic skills/planners first, then schema-bound
local model emitting a validated HiveExecutionGraph Proposal (never executes run()).

Charter §12 / A12 invariants:
- HANDSFREE_LEVEL = "H3", DATA_CLASS_MAX = "P1".
- Stage 1 (zero-model): matches deterministic planners or router.skills first (model_calls = 0).
- Stage 2 (schema-bound local): calls DirectRouter.route(..., response_schema=INTENT_GRAPH_SCHEMA),
  validates with scaffold.exec_graph.graph.validate(graph, drivers), and refuses unknown drivers,
  unknown actions, malformed graphs, or unsafe templates.
- NEVER calls exec_graph.graph.run(). Emits a reviewable Proposal structure instead.
- P0 protection: untagged text defaults to P0. No raw P0 user text is ever placed inside the
  emitted graph JSON (only an opaque input_sha256 reference and structural placeholders).
"""
from __future__ import annotations

import ast
import copy
import hashlib
import json
import math
import re
import uuid
from typing import Any, Callable, Mapping

from scaffold.exec_graph.graph import Drivers, GraphError, set_param, validate
from scaffold.harmonia.egress import normalize_data_class
from scaffold.v4_runtime.router import DECLINE_OPTIONS, NEVER_EGRESS_CLASSES, DirectRouter

HANDSFREE_LEVEL = "H3"
DATA_CLASS_MAX = "P1"

INTENT_GRAPH_SCHEMA: dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "required": ["pantheon_id", "mcp_server", "distilled_prompt", "deliverable_summary", "parameters", "nodes"],
    "properties": {
        "pantheon_id": {"type": "string", "minLength": 1, "maxLength": 64},
        "mcp_server": {"type": "string", "minLength": 1, "maxLength": 64},
        "distilled_prompt": {"type": "string", "minLength": 1, "maxLength": 512},
        "deliverable_summary": {"type": "string", "minLength": 1, "maxLength": 512},
        "parameters": {
            "type": "object",
            "additionalProperties": {
                "type": "object",
                "required": ["type", "value", "default", "label"],
                "properties": {
                    "type": {"type": "string", "enum": ["integer", "number", "string", "color_hex", "boolean", "enum"]},
                    "value": {},
                    "default": {},
                    "label": {"type": "string"},
                    "constraints": {"type": "object"},
                },
            },
        },
        "nodes": {
            "type": "array",
            "minItems": 1,
            "maxItems": 16,
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["node_id", "depends_on", "layer1_plain_english", "layer2_param_refs", "layer3_execution"],
                "properties": {
                    "node_id": {"type": "string", "minLength": 1, "maxLength": 64},
                    "depends_on": {"type": "array", "items": {"type": "string"}},
                    "layer1_plain_english": {"type": "string", "minLength": 1, "maxLength": 256},
                    "layer2_param_refs": {"type": "array", "items": {"type": "string"}},
                    "layer3_execution": {
                        "type": "object",
                        "additionalProperties": False,
                        "required": ["engine", "tool_name", "command_template", "deterministic"],
                        "properties": {
                            "engine": {"type": "string", "enum": ["mcp_tool", "python_script", "cli_command"]},
                            "tool_name": {"type": "string", "minLength": 1, "maxLength": 64},
                            "command_template": {"type": "string", "minLength": 1, "maxLength": 512},
                            "deterministic": {"type": "boolean"},
                        },
                    },
                },
            },
        },
    },
}

DeterministicPlanner = Callable[[str, str], dict[str, Any] | None]


_VAR_RE = re.compile(r"\{\{\s*([A-Za-z_]\w*)\s*\}\}")
_SAFE_PANTHEON_IDS = frozenset({
    "poseidon", "daedalus", "hermes", "athena", "hephaestus", "apollo", "hera", "loki",
    "genie", "zeus", "brigid", "ganesh", "thoth", "odin", "golem", "pele",
    "merlin", "iris", "sun_wukong", "anubis", "cerberus", "prometheus", "gaia", "atlas",
    "local",
})


def _sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _rewrite_p0_command_template(template: str, param_map: Mapping[str, str]) -> str:
    """For P0 commands: allow ONLY opaque {{param}} refs (NO string/number/bool literals) and remap kw.arg to a1..aN."""
    mark = "hxvar_"
    if mark in template:
        raise GraphError(f"'{mark}' is reserved")
    try:
        expr = ast.parse(_VAR_RE.sub(lambda m: mark + m[1], template).strip(), mode="eval").body
    except (SyntaxError, ValueError, RecursionError, MemoryError) as exc:
        raise GraphError("command is not one call") from exc
    if not isinstance(expr, ast.Call) or expr.args:
        raise GraphError("command must be name(key=value, ...)")
    parts, f = [], expr.func
    while isinstance(f, ast.Attribute):
        parts.append(f.attr)
        f = f.value
    if not isinstance(f, ast.Name):
        raise GraphError("command must start with a plain name")
    func_name = ".".join([f.id, *reversed(parts)])
    rebuilt_args: list[str] = []
    for kw_idx, kw in enumerate(expr.keywords, start=1):
        v = kw.value
        if kw.arg is None or not isinstance(v, ast.Name) or not v.id.startswith(mark):
            raise GraphError("P0 command_template cannot contain literal values; use opaque parameter references")
        orig_param = v.id[len(mark):]
        mapped_param = param_map.get(orig_param, orig_param)
        rebuilt_args.append(f"a{kw_idx}={{{{{mapped_param}}}}}")
    return f"{func_name}({', '.join(rebuilt_args)})"


def _sanitize_for_p0(graph: dict[str, Any], raw_text: str, pc: str) -> dict[str, Any]:
    """Rebuild P0 (or speech/sensor-derived) graphs strictly from an allowlist; drop all extra/nested keys."""
    digest = _sha256_text(raw_text)
    if pc in NEVER_EGRESS_CLASSES or pc == "P0":
        raw_agent = graph.get("agent") if isinstance(graph.get("agent"), dict) else {}
        mcp_server = str(raw_agent.get("mcp_server", ""))
        pid = str(raw_agent.get("pantheon_id", "")).strip().lower()
        safe_pantheon = pid if pid in _SAFE_PANTHEON_IDS else "local"

        raw_gid = graph.get("graph_id")
        try:
            safe_gid = str(uuid.UUID(str(raw_gid)))
        except (ValueError, TypeError, AttributeError):
            safe_gid = str(uuid.uuid4())

        nodes_in = graph.get("nodes") or []
        if not isinstance(nodes_in, list):
            raise GraphError("nodes must be a list")

        raw_params = graph.get("parameters") or {}
        if not isinstance(raw_params, dict):
            raise GraphError("parameters must be an object")
        param_map: dict[str, str] = {}
        new_params: dict[str, dict[str, Any]] = {}
        for idx, (orig_key, param) in enumerate(raw_params.items(), start=1):
            if not isinstance(param, dict):
                raise GraphError("each parameter must be an object")
            new_key = f"p{idx}"
            param_map[str(orig_key)] = new_key
            ref = f"p0ref:{digest[:12]}:{new_key}"
            new_params[new_key] = {
                "type": "string",
                "value": ref,
                "default": ref,
                "label": f"Parameter {idx}",
            }

        node_map: dict[str, str] = {}
        for idx, node in enumerate(nodes_in, start=1):
            if isinstance(node, dict) and node.get("node_id") is not None:
                node_map[str(node["node_id"])] = f"step_{idx}"

        new_nodes: list[dict[str, Any]] = []
        for idx, node in enumerate(nodes_in, start=1):
            if not isinstance(node, dict):
                raise GraphError("each node must be an object")
            raw_exec = node.get("layer3_execution") if isinstance(node.get("layer3_execution"), dict) else {}
            tool_name = str(raw_exec.get("tool_name", ""))
            tmpl = str(raw_exec.get("command_template", ""))
            safe_exec = {
                "engine": raw_exec.get("engine"),
                "tool_name": tool_name,
                "command_template": _rewrite_p0_command_template(tmpl, param_map),
                "deterministic": bool(raw_exec.get("deterministic", False)),
            }

            raw_deps = node.get("depends_on")
            if raw_deps is None:
                raw_deps = []
            elif not isinstance(raw_deps, list):
                raise GraphError("depends_on must be a list")
            raw_refs = node.get("layer2_param_refs")
            if raw_refs is None:
                raw_refs = []
            elif not isinstance(raw_refs, list):
                raise GraphError("layer2_param_refs must be a list")
            new_deps = [node_map.get(str(d), str(d)) for d in raw_deps]
            new_refs = [param_map.get(str(r), str(r)) for r in raw_refs]
            new_nodes.append({
                "node_id": f"step_{idx}",
                "depends_on": new_deps,
                "layer1_plain_english": f"Step {idx}: run {mcp_server}.{tool_name}",
                "layer2_param_refs": new_refs,
                "layer3_execution": safe_exec,
            })

        return {
            "graph_id": safe_gid,
            "schema_version": "1.0.0",
            "status": "draft",
            "agent": {
                "pantheon_id": safe_pantheon,
                "mcp_server": mcp_server,
            },
            "intent": {
                "raw_dialogue": "",
                "input_sha256": digest,
                "distilled_prompt": f"p0-redacted:{digest[:16]}",
                "deliverable_summary": f"Execute approved {mcp_server} plan ({len(new_nodes)} steps).",
            },
            "parameters": new_params,
            "nodes": new_nodes,
        }
    out = copy.deepcopy(graph)
    out.setdefault("intent", {})["input_sha256"] = digest
    return out


def _catalog_prompt(text: str, drivers: Drivers) -> str:
    catalog = {server: sorted(actions.keys()) for server, actions in sorted(drivers.items())}
    return (
        "Build a JSON execution plan using ONLY the allowed mcp_server and action names below. "
        "Every command_template must be a single call name(key=literal, ...). "
        "Never invent drivers, actions, or shell commands.\n"
        f"ALLOWED_DRIVERS={json.dumps(catalog, sort_keys=True)}\n"
        f"REQUEST={text}"
    )


def _assemble_graph(candidate: Mapping[str, Any], raw_text: str, pc: str,
                    private_binding: Callable[[dict], None] | None = None) -> dict[str, Any]:
    if not isinstance(candidate, dict):
        raise GraphError("planner output must be a JSON object")
    if {"graph_id", "schema_version", "status", "agent", "intent", "parameters", "nodes"} <= set(candidate):
        graph = copy.deepcopy(dict(candidate))
    else:
        raw_dialogue = "" if (pc in NEVER_EGRESS_CLASSES or pc == "P0") else raw_text
        graph = {
            "graph_id": str(uuid.uuid4()),
            "schema_version": "1.0.0",
            "status": "draft",
            "agent": {
                "pantheon_id": candidate.get("pantheon_id", ""),
                "mcp_server": candidate.get("mcp_server", ""),
            },
            "intent": {
                "raw_dialogue": raw_dialogue,
                "distilled_prompt": candidate.get("distilled_prompt", ""),
                "deliverable_summary": candidate.get("deliverable_summary", ""),
            },
            "parameters": copy.deepcopy(candidate.get("parameters", {})),
            "nodes": copy.deepcopy(candidate.get("nodes", [])),
        }
    public = _sanitize_for_p0(graph, raw_text, pc)
    if private_binding is not None:
        # Only the in-process coordinator may hold the pre-redaction arguments.
        # Nothing below attaches them to the returned proposal, log or graph.
        private_binding(graph)
    return public


def _build_proposal(graph: dict[str, Any], *, data_class: str, stage: str, why_line: str) -> dict[str, Any]:
    pid = f"plan-{uuid.uuid4().hex[:16]}"
    safe_pc = "P0" if data_class in NEVER_EGRESS_CLASSES else data_class
    return {
        "id": pid,
        "source": f"intent_planner:{graph['agent']['mcp_server']}",
        "kind": "ask_approval",
        "interruption_class": "timely",
        "data_class": safe_pc,
        "risk_tier": 2,
        "why_plain": " ".join(why_line.split()[:25])[:180],
        "stage": stage,
        "graph_id": graph["graph_id"],
        "node_count": len(graph["nodes"]),
        "mcp_server": graph["agent"]["mcp_server"],
    }


def _decline(reason: str, why_line: str, *, data_class: str, model_calls: int, stage: str) -> dict[str, Any]:
    return {
        "status": "declined",
        "stage": stage,
        "data_class": data_class,
        "reason": reason,
        "why_line": why_line,
        "model_calls": model_calls,
        "requires_approval": False,
        "graph": None,
        "proposal": None,
        "options": list(DECLINE_OPTIONS),
    }


FILL_TRIES = 3
_JSON_TYPES = {"integer": "integer", "number": "number", "boolean": "boolean"}


def _fill_schema(parameters: Mapping[str, Any]) -> dict[str, Any]:
    """Types and choices only. Lengths, patterns and pairs are checked afterwards: a local server's grammar does not take every pattern."""
    fields = {k: {"type": _JSON_TYPES.get(p["type"], "string"), **({"enum": p["constraints"]["options"]} if "options" in p.get("constraints", {}) else {})}
              for k, p in parameters.items()}
    return {"type": "object", "additionalProperties": False, "required": list(fields), "properties": fields}


def _fill_prompt(text: str, parameters: Mapping[str, Any], guide: str, refused: str, last: str | None, quoted: bool = True) -> str:
    def limits(p: Mapping[str, Any]) -> str:
        rules = {x: y for x, y in p.get("constraints", {}).items() if x != "options"}
        if free := re.fullmatch(r"\[\^.*\]\{\d+,(\d+)\}", str(rules.get("pattern"))):       # free text: the pattern itself tells the model nothing
            rules = {"most characters": int(free[1])}
        return f". Limits: {json.dumps(rules)}" if rules else ""
    lines = [f"- {k} ({p['type']}): {p['label']}{limits(p)}" for k, p in parameters.items()]
    example = {k: p["default"] for k, p in parameters.items()}
    # Shown the example again, the model copied its clothes and colour into the second try (26 Dec); its own order has the form already.
    shown = (f"Your last order: {last}\nIt was refused: {refused}\nWrite it again. Change only what the refusal names and keep every other field word for word." if last else
             f"An order for a different wish, only to show the form; do not borrow its content: {json.dumps(example, ensure_ascii=False)}"
             + (f"\nYour last answer was refused: {refused}" if refused else ""))
    return ("Turn the wish into one filled-in order. Answer with one JSON object holding exactly these fields:\n" + "\n".join(lines) + f"\n{guide}\n"
            + ("" if last else f"{shown}\n") + (f"WISH={json.dumps(text, ensure_ascii=False)}" if quoted else text) + (f"\n{shown}" if last else "\nNow write the order for this WISH."))


class IntentPlanner:
    """Two-stage deterministic-first intent planner. Validates graphs; never calls run()."""

    def __init__(
        self,
        router: DirectRouter,
        drivers: Drivers,
        deterministic_planners: Mapping[str, DeterministicPlanner] | None = None,
    ) -> None:
        self.router = router
        self.drivers = drivers
        self.deterministic_planners: dict[str, DeterministicPlanner] = dict(deterministic_planners or {})

    def _check_determinism(self, graph: dict[str, Any]) -> None:
        server = graph["agent"]["mcp_server"]
        actions = self.drivers[server]
        for node in graph["nodes"]:
            tool = node["layer3_execution"]["tool_name"]
            if tool not in actions:
                raise GraphError(f"{node['node_id']}: {server} has no action {tool}")

    def choose(self, text: str, question: str, options: tuple[str, ...], *, data_class: str) -> dict[str, Any]:
        """One closed question about a wish: "choice" is one of the options, or None when the model gave no usable answer. Private text is never asked about."""
        pc = data_class.strip().lower() if data_class.strip().lower() in NEVER_EGRESS_CLASSES else normalize_data_class(data_class)
        out = {"choice": None, "prompt": None, "model": None, "answer": None, "model_calls": 0}
        if not text.strip() or pc in NEVER_EGRESS_CLASSES or pc == "P0":
            return out
        out["prompt"] = f"{question}\nWISH={json.dumps(text, ensure_ascii=False)}\nAnswer with one JSON object: {{\"choice\": one of {json.dumps(options)}}}"
        schema = {"type": "object", "additionalProperties": False, "required": ["choice"], "properties": {"choice": {"type": "string", "enum": list(options)}}}
        routed = self.router.route(out["prompt"], payload_class=pc, response_schema=schema, schema_name="hive_choice")
        out.update(model=routed.get("target"), answer=routed.get("result"), model_calls=int(routed.get("model_calls", 0)))
        if routed.get("mode") == "local-model":
            try:
                choice = json.loads(routed["result"])["choice"]
            except (ValueError, TypeError, KeyError):
                return out
            out["choice"] = choice if choice in options else None
        return out

    def fill(self, text: str, template: Mapping[str, Any], *, data_class: str, check: Callable[[dict[str, Any]], Any] = lambda order: None,
             guide: str = "", leave: tuple[str, ...] = (), given: Mapping[str, Any] | None = None, again: str | None = None, quoted: bool = True) -> dict[str, Any]:
        """A wish and a finished recipe -> the same recipe with its parameters filled in by the local model. Steps and commands stay as they are,
        and nothing runs. `check` is the driver's own rule for an order; `leave` names parameters the model is not asked for;
        `given` holds the values of those that are settled already; `again` is the shorter text used once its own last order goes back with it;
        `quoted=False` says the text is WISH=[...] with every part of it quoted already.
        A refused answer goes back with the reason, at most FILL_TRIES times; every try is in "tries"."""
        pc = data_class.strip().lower() if data_class.strip().lower() in NEVER_EGRESS_CLASSES else normalize_data_class(data_class)
        if not text.strip():
            return _decline("empty_request", "The request was empty, so I made no plan.", data_class=pc, model_calls=0, stage="local_fill")
        if pc in NEVER_EGRESS_CLASSES or pc == "P0":
            return _decline("private_words", "An order keeps the words of the wish, so I do not make one from private text.", data_class=pc, model_calls=0, stage="local_fill")
        wanted = {k: p for k, p in template["parameters"].items() if k not in leave}
        tries, refused, last, calls = [], "", None, 0
        while len(tries) < FILL_TRIES:
            prompt = _fill_prompt(again if again and last else text, wanted, guide, refused, last, quoted)
            routed = self.router.route(prompt, payload_class=pc, response_schema=_fill_schema(wanted), schema_name="hive_order")
            calls += int(routed.get("model_calls", 0))
            tries.append({"prompt": prompt, "model": routed.get("target"), "answer": routed.get("result"), "refused": None})
            if routed.get("mode") != "local-model":
                tries[-1]["refused"] = routed.get("schema_error") or routed.get("reason")
                if routed.get("reason") != "schema_validation_failed":
                    break
                refused = "it was not one JSON object with exactly the asked fields"
                last = None
                continue
            graph = copy.deepcopy(dict(template))
            try:
                order = {**json.loads(routed["result"]), **(given or {})}
                for key, value in order.items():
                    set_param(graph, key, value)
                check(order)
                validate(graph, self.drivers)
            except (ValueError, TypeError, KeyError) as exc:
                tries[-1]["refused"] = refused = str(exc)[:300]
                last = routed["result"]
                continue
            why = f"Filled in the {graph['agent']['mcp_server']} recipe with the local model {routed['target']}, for your approval."
            return {"status": "planned", "stage": "local_fill", "planner": routed["target"], "data_class": pc, "model_calls": calls, "requires_approval": True, "why_line": why,
                    "order": order, "tries": tries, "graph": graph, "proposal": _build_proposal(graph, data_class=pc, stage="local_fill", why_line=why)}
        return {**_decline(f"no_usable_order:{tries[-1]['refused']}", "The local model gave no usable order, so nothing was scheduled.",
                           data_class=pc, model_calls=calls, stage="local_fill"), "tries": tries}

    def plan(
        self,
        text: str,
        *,
        data_class: str | None = None,
        confidence: float = 1.0,
        voice_request: bool = False,
        private_binding: Callable[[dict], None] | None = None,
    ) -> dict[str, Any]:
        """Plan text into a validated graph Proposal. Never executes the graph."""
        if not isinstance(text, str) or not text.strip():
            return _decline("empty_request", "The request was empty, so I made no plan.",
                            data_class="P0", model_calls=0, stage="deterministic")

        raw_pc = data_class.strip().lower() if isinstance(data_class, str) else data_class
        pc = raw_pc if raw_pc in NEVER_EGRESS_CLASSES else normalize_data_class(data_class)

        # Stage 1a: explicit deterministic planners (zero model).
        for name, planner in self.deterministic_planners.items():
            candidate = planner(text, pc)
            if candidate is None:
                continue
            try:
                graph = _assemble_graph(candidate, text, pc, private_binding)
                validate(graph, self.drivers)
                self._check_determinism(graph)
            except (GraphError, TypeError, ValueError) as exc:
                return _decline(
                    f"invalid_deterministic_graph:{exc}",
                    "The deterministic plan failed validation, so nothing was scheduled.",
                    data_class=pc,
                    model_calls=0,
                    stage="deterministic",
                )
            why = f"Built plan with deterministic planner {name}; zero model calls were made."
            return {
                "status": "planned",
                "stage": "deterministic",
                "planner": name,
                "data_class": pc,
                "model_calls": 0,
                "requires_approval": True,
                "why_line": why,
                "graph": graph,
                "proposal": _build_proposal(graph, data_class=pc, stage="deterministic", why_line=why),
            }

        # Stage 1b: registered zero-model router.skills match (never triggers a model call).
        for name, skill in self.router.skills.items():
            res = skill(text)
            if res is None:
                continue
            if isinstance(res, dict) and {"nodes", "mcp_server"} <= set(res):
                try:
                    graph = _assemble_graph(res, text, pc, private_binding)
                    validate(graph, self.drivers)
                    self._check_determinism(graph)
                except (GraphError, TypeError, ValueError) as exc:
                    return _decline(
                        f"invalid_skill_graph:{exc}",
                        "The skill plan failed validation, so nothing was scheduled.",
                        data_class=pc,
                        model_calls=0,
                        stage="deterministic",
                    )
                why = f"Built plan from built-in skill {name}; zero model calls were made."
                return {
                    "status": "planned",
                    "stage": "deterministic",
                    "planner": name,
                    "data_class": pc,
                    "model_calls": 0,
                    "requires_approval": True,
                    "why_line": why,
                    "graph": graph,
                    "proposal": _build_proposal(graph, data_class=pc, stage="deterministic", why_line=why),
                }
            why = f"Handled directly by built-in skill {name}; zero model calls were made."
            return {
                "status": "planned",
                "stage": "deterministic",
                "planner": name,
                "data_class": pc,
                "model_calls": 0,
                "requires_approval": False,
                "why_line": why,
                "skill_result": res,
                "graph": None,
                "proposal": None,
            }

        # Stage 2: schema-bound local model call (A12/A13).
        if not self.drivers:
            return _decline("no_drivers", "No allowed drivers are registered, so I made no plan.",
                            data_class=pc, model_calls=0, stage="local_schema")

        prompt = _catalog_prompt(text, self.drivers)
        routed = self.router.route(
            prompt,
            payload_class="P0" if pc in NEVER_EGRESS_CLASSES else pc,
            confidence=confidence,
            response_schema=INTENT_GRAPH_SCHEMA,
            schema_name="hive_execution_graph_plan",
            voice_request=voice_request,
        )
        calls = int(routed.get("model_calls", 0))
        if routed.get("mode") != "local-model":
            return _decline(
                routed.get("reason") or f"router_{routed.get('mode')}",
                routed.get("why_line") or "The local planner declined to emit a valid plan.",
                data_class=pc,
                model_calls=calls,
                stage="local_schema",
            )

        raw_result = routed.get("result")
        try:
            parsed = json.loads(raw_result) if isinstance(raw_result, str) else raw_result
            if not isinstance(parsed, dict):
                raise GraphError("planner output must be an object")
            graph = _assemble_graph(parsed, text, pc, private_binding)
            validate(graph, self.drivers)
            self._check_determinism(graph)
        except (ValueError, GraphError) as exc:
            return _decline(
                f"invalid_graph:{exc}",
                "The proposed plan referenced an unknown action or failed validation, so I declined it.",
                data_class=pc,
                model_calls=calls,
                stage="local_schema",
            )

        why = f"Proposed a {len(graph['nodes'])}-step {graph['agent']['mcp_server']} plan for your approval."
        return {
            "status": "planned",
            "stage": "local_schema",
            "planner": routed.get("target", "local-model"),
            "data_class": pc,
            "model_calls": calls,
            "requires_approval": True,
            "why_line": why,
            "graph": graph,
            "proposal": _build_proposal(graph, data_class=pc, stage="local_schema", why_line=why),
        }
