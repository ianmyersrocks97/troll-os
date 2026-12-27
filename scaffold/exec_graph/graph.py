"""Run, edit, explain and crystallize a HiveExecutionGraph (Universal Automation Blueprint v1.0, phases 2 and 4).

A command_template is text a person can read and edit, but it is never executed as code. It is parsed as ONE call
with literal keyword arguments, e.g. `create_rose_petals(count={{petal_count}}, golden_angle=137.5)`, and the call
name must be an action of the node's driver. Parameters are substituted as values, never pasted into text.

Whether an action is deterministic is decided by the driver. The JSON's own `deterministic` flag cannot raise it.
Disposition: NEW. learning/recipe_graph.py qualifies model recipes and has no parameters, commands or artifacts.
"""
from __future__ import annotations

import ast
import copy
import hashlib
import json
import math
import os
import re
import tempfile
import time
from dataclasses import dataclass
from graphlib import CycleError, TopologicalSorter
from pathlib import Path
from typing import Any, Callable, Mapping
from urllib.parse import unquote, urlparse
from urllib.request import url2pathname

import jsonschema

from scaffold.adapters_factory.media_paths import confine_path, sha256_file

HANDSFREE_LEVEL = "H0"
DATA_CLASS_MAX = "P1"

SCHEMA = json.loads((Path(__file__).parent / "hive-execution-graph.v1.json").read_text(encoding="utf-8"))
_VAR = re.compile(r"\{\{\s*([A-Za-z_]\w*)\s*\}\}")
_NODE_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}")
_SKILL_ID = re.compile(r"skill\.[a-z0-9_]+\.[a-z0-9_]+")
_TYPES = {"integer": int, "number": (int, float), "string": str, "color_hex": str, "boolean": bool, "enum": str}
MAX_TEXT = 4096


class GraphError(ValueError):
    """The graph, a parameter or a command was refused. Nothing ran."""


@dataclass(frozen=True)
class Action:
    """fn(args, inputs, out_dir) -> path of the one file it made inside out_dir. inputs = upstream files, in depends_on order."""
    fn: Callable[[dict[str, Any], list[Path], Path], Path]
    deterministic: bool


Drivers = Mapping[str, Mapping[str, Action]]  # mcp_server id -> call name -> action


# --- checks -----------------------------------------------------------------------------------------------------------

def check_value(key: str, p: Mapping[str, Any], value: Any) -> Any:
    kind, c = p["type"], p.get("constraints", {})
    if not isinstance(value, _TYPES[kind]) or (isinstance(value, bool) and kind != "boolean"):
        raise GraphError(f"{key}: expected {kind}")
    if kind in ("integer", "number"):
        if not math.isfinite(value) or value < c.get("min", -math.inf) or value > c.get("max", math.inf):
            raise GraphError(f"{key}: {value} is outside {c.get('min')} to {c.get('max')}")
        if c.get("step"):
            steps = (value - c.get("min", 0)) / c["step"]
            if abs(steps - round(steps)) > 1e-6:
                raise GraphError(f"{key}: {value} is not a step of {c['step']}")
    if isinstance(value, str):
        if len(value) > MAX_TEXT:
            raise GraphError(f"{key}: too long")
        if kind == "color_hex" and not re.fullmatch(r"#[0-9A-Fa-f]{6}", value):
            raise GraphError(f"{key}: expected #RRGGBB")
        if "pattern" in c and not re.fullmatch(c["pattern"], value):
            raise GraphError(f"{key}: does not match its pattern")
    if (kind == "enum" or "options" in c) and value not in c.get("options", ()):
        raise GraphError(f"{key}: not one of its options")
    return value


def parse_command(template: str, values: Mapping[str, Any]) -> tuple[str, dict[str, Any], set[str]]:
    """-> (call name, arguments, parameters used). Refuses everything except name(key=literal, ...)."""
    if len(template) > MAX_TEXT:
        raise GraphError("command is too long")
    used: set[str] = set()

    def value_of(name: str) -> Any:
        if name not in values:
            raise GraphError(f"unknown parameter {{{{{name}}}}}")
        used.add(name)
        return values[name]

    mark = "hxvar_"
    if mark in template:
        raise GraphError(f"'{mark}' is reserved")
    try:
        call = ast.parse(_VAR.sub(lambda m: mark + m[1], template).strip(), mode="eval").body
    except (SyntaxError, ValueError, RecursionError, MemoryError) as exc:
        raise GraphError("command is not one call") from exc
    if not isinstance(call, ast.Call) or call.args:
        raise GraphError("command must be name(key=value, ...)")
    parts, f = [], call.func
    while isinstance(f, ast.Attribute):
        parts.append(f.attr)
        f = f.value
    if not isinstance(f, ast.Name):
        raise GraphError("command must start with a plain name")
    args: dict[str, Any] = {}
    for kw in call.keywords:
        if kw.arg is None or kw.arg in args:
            raise GraphError("each argument needs its own name")
        v = kw.value
        if isinstance(v, ast.Name) and v.id.startswith(mark):
            args[kw.arg] = value_of(v.id[len(mark):])
            continue
        try:
            lit = ast.literal_eval(v)
        except (ValueError, TypeError, SyntaxError, RecursionError, MemoryError) as exc:
            raise GraphError(f"{kw.arg}: only plain values are allowed") from exc
        if isinstance(lit, str):
            whole = re.fullmatch(mark + r"([A-Za-z_]\w*)", lit)
            lit = value_of(whole[1]) if whole else lit
            if not whole and mark in lit:
                raise GraphError(f"{kw.arg}: a parameter must be the whole value")
        elif not isinstance(lit, (int, float, bool)):
            raise GraphError(f"{kw.arg}: only text, numbers and true/false are allowed")
        args[kw.arg] = lit
    return ".".join([f.id, *reversed(parts)]), args, used


def values_of(graph: Mapping[str, Any]) -> dict[str, Any]:
    return {k: p["value"] for k, p in graph["parameters"].items()}


def order(graph: Mapping[str, Any]) -> list[dict[str, Any]]:
    nodes = {n["node_id"]: n for n in graph["nodes"]}
    try:
        return [nodes[i] for i in TopologicalSorter({i: n["depends_on"] for i, n in nodes.items()}).static_order()]
    except CycleError as exc:
        raise GraphError("steps depend on each other in a circle") from exc


def validate(graph: Any, drivers: Drivers) -> None:
    try:
        jsonschema.validate(graph, SCHEMA)
    except jsonschema.ValidationError as exc:
        raise GraphError(f"{'/'.join(map(str, exc.absolute_path)) or 'graph'}: {exc.message[:200]}") from exc
    for k, p in graph["parameters"].items():
        for field in ("default", "value"):
            check_value(k, p, p[field])
    ids = [n["node_id"] for n in graph["nodes"]]
    if len({i.casefold() for i in ids}) != len(ids) or not all(_NODE_ID.fullmatch(i) for i in ids):
        raise GraphError("node ids must be unique, short and plain")
    server = graph["agent"]["mcp_server"]
    if server not in drivers:
        raise GraphError(f"no driver named {server}")
    for n in graph["nodes"]:
        if not set(n["depends_on"]) <= set(ids):
            raise GraphError(f"{n['node_id']}: depends on a missing step")
        name, _, used = parse_command(n["layer3_execution"]["command_template"], values_of(graph))
        if name not in drivers[server]:
            raise GraphError(f"{n['node_id']}: {server} has no action {name}")
        said = set(_VAR.findall(n["layer1_plain_english"]))
        if not said <= set(graph["parameters"]):
            raise GraphError(f"{n['node_id']}: its sentence names an unknown parameter")
        # An unlisted parameter would survive an edit without the step re-running: a wrong result that looks finished.
        if not used | said <= set(n["layer2_param_refs"]) <= set(graph["parameters"]):
            raise GraphError(f"{n['node_id']}: layer2_param_refs must list {sorted(used | said)} and only real parameters")
    # A parameter named only in the summary would let the summary claim something no step did.
    if not set(_VAR.findall(graph["intent"]["deliverable_summary"])) <= {k for n in graph["nodes"] for k in n["layer2_param_refs"]}:
        raise GraphError("the summary names a parameter that no step uses")
    order(graph)


# --- edits ------------------------------------------------------------------------------------------------------------

def _stale(graph: dict[str, Any], first: set[str]) -> list[str]:
    hit = []
    for n in order(graph):
        if n["node_id"] in first or first & set(n["depends_on"]):
            first.add(n["node_id"])
            if n.get("state", {}).get("status", "pending") != "pending":
                n["state"]["status"] = "stale"
            hit.append(n["node_id"])
    if hit:
        graph["status"] = "draft"
    return hit


def set_param(graph: dict[str, Any], key: str, value: Any) -> list[str]:
    """Change one parameter; returns the steps that must run again. A new value keeps a skill crystallized."""
    if key not in graph["parameters"]:
        raise GraphError(f"unknown parameter {key}")
    p = graph["parameters"][key]
    if check_value(key, p, value) == p["value"]:
        return []
    p["value"] = value
    return _stale(graph, {n["node_id"] for n in graph["nodes"] if key in n["layer2_param_refs"]})


def set_command(graph: dict[str, Any], node_id: str, template: str, drivers: Drivers) -> list[str]:
    """Edit one step's command. The result is a new recipe, so it stops being a crystallized skill."""
    new = copy.deepcopy(graph)
    node = next((n for n in new["nodes"] if n["node_id"] == node_id), None)
    if node is None:
        raise GraphError(f"no step {node_id}")
    node["layer3_execution"]["command_template"] = template
    used = parse_command(template, values_of(new))[2]
    said = set(_VAR.findall(node["layer1_plain_english"]))
    node["layer2_param_refs"] = sorted(used | said)
    new.pop("crystallization", None)
    validate(new, drivers)
    hit = _stale(new, {node_id})
    graph.clear()
    graph.update(new)
    return hit


# --- run --------------------------------------------------------------------------------------------------------------

def artifact(node: Mapping[str, Any], root: str | os.PathLike[str]) -> Path | None:
    """The step's file, only if it is still there, inside the sandbox and unchanged."""
    s = node.get("state", {})
    url = urlparse(s.get("artifact_uri") or "")
    if s.get("status") != "done" or url.scheme != "file" or url.netloc:
        return None
    try:
        path = confine_path(url2pathname(unquote(url.path)), root, must_exist=True)
        return path if sha256_file(path) == s.get("artifact_sha256") else None
    except (OSError, ValueError, PermissionError):
        return None


def _resolve(graph: Mapping[str, Any], n: Mapping[str, Any]) -> tuple[str, dict[str, Any], str]:
    name, args, _ = parse_command(n["layer3_execution"]["command_template"], values_of(graph))
    return name, args, f"{name}({', '.join(f'{k}={v!r}' for k, v in args.items())})"


def _made_from(graph: Mapping[str, Any], n: Mapping[str, Any], command: str, inputs: list[str]) -> str:
    """Everything a step's result depends on: driver, command, the parameters it lists, and its input files."""
    body = [graph["agent"]["mcp_server"], command, {k: graph["parameters"][k]["value"] for k in n["layer2_param_refs"]}, inputs]
    return hashlib.sha256(json.dumps(body, sort_keys=True).encode()).hexdigest()


def finished(graph: Mapping[str, Any]) -> dict[str, Path]:
    """The steps whose saved file is really the result of the graph as it reads now. run, receipt and crystallize all ask here."""
    nodes, root, good = {n["node_id"]: n for n in graph["nodes"]}, graph["agent"].get("sandbox_root") or "", {}
    for n in order(graph):
        ups = n["depends_on"]
        path = artifact(n, root) if all(u in good for u in ups) else None
        if path is None:
            continue
        try:
            made = _made_from(graph, n, _resolve(graph, n)[2], [nodes[u]["state"]["artifact_sha256"] for u in ups])
        except (GraphError, KeyError):
            continue
        if n["state"].get("made_from") == made:
            good[n["node_id"]] = path
    return good


def run(graph: dict[str, Any], drivers: Drivers, *, should_stop: Callable[[], bool] = lambda: False,
        save: Callable[[dict[str, Any]], None] = lambda g: None) -> dict[str, list[str]]:
    """Run only what is missing or stale. Failed or stopped work leaves finished steps in place for the next run."""
    validate(graph, drivers)
    root = Path(graph["agent"].get("sandbox_root") or "")
    if not root.is_absolute() or not root.is_dir():
        raise GraphError("sandbox_root must be an existing absolute folder")
    actions = drivers[graph["agent"]["mcp_server"]]
    report: dict[str, list[str]] = {"ran": [], "reused": []}
    files = finished(graph)
    digests = {n["node_id"]: n["state"]["artifact_sha256"] for n in graph["nodes"] if n["node_id"] in files}
    graph["status"] = "running"
    for n in order(graph):
        i, ups = n["node_id"], n["depends_on"]
        if i in files:
            report["reused"].append(i)
            continue
        if should_stop():
            graph["status"] = "draft"
            save(graph)
            return report
        name, args, command = _resolve(graph, n)
        _stale(graph, {i})  # saved before the work, so a crash here cannot leave later steps looking finished
        graph["status"] = "running"
        n["layer3_execution"]["resolved_command"] = command
        n["state"] = {"status": "running", "error": None}
        save(graph)
        start = time.perf_counter()
        try:
            out = confine_path(f"steps/{i}", root, allow_dir=True)
            out.mkdir(parents=True, exist_ok=True)
            files[i] = confine_path(actions[name].fn(args, [files[u] for u in ups], out), out, must_exist=True)
            digests[i] = sha256_file(files[i])
        except Exception as exc:  # a driver may fail in any way; the step must record it instead of staying "running"
            n["state"] = {"status": "error", "error": f"{type(exc).__name__}: {str(exc)[:500]}"}
            graph["status"] = "failed"
            save(graph)
            raise
        n["state"] = {"status": "done", "execution_ms": round((time.perf_counter() - start) * 1000),
                      "artifact_uri": files[i].as_uri(), "artifact_sha256": digests[i], "error": None,
                      "made_from": _made_from(graph, n, command, [digests[u] for u in ups])}
        report["ran"].append(i)
        save(graph)
    c = graph.get("crystallization", {})
    graph["status"] = "crystallized" if c.get("is_crystallized") and c.get("compiled_hash") == compiled_hash(graph) else "completed"
    save(graph)
    return report


def write_json(path: str | os.PathLike[str], graph: Mapping[str, Any]) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as f:
            json.dump(graph, f, indent=2, ensure_ascii=False, allow_nan=False)
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


# --- explain ----------------------------------------------------------------------------------------------------------

def receipt(graph: Mapping[str, Any]) -> dict[str, Any]:
    """The deliverable card: summary on top, numbered steps with the exact command below. No model writes it.

    Checked again here: a step whose file, command, parameters or inputs changed since it ran is shown as stale, not done.
    """
    v = {k: str(x) for k, x in values_of(graph).items()}
    fill = lambda text: _VAR.sub(lambda m: v.get(m[1], m[0]), text)  # noqa: E731
    good, steps = finished(graph), []
    for n in order(graph):
        s = n.get("state", {})
        status = s.get("status", "pending")
        if status == "done" and n["node_id"] not in good:
            status = "stale"
        steps.append({"node_id": n["node_id"], "status": status, "text": fill(n["layer1_plain_english"]),
                      "command": f"[{n['layer3_execution'].get('resolved_command', 'not run yet')}]",
                      "ms": s.get("execution_ms"), "error": s.get("error")})
    status = "draft" if graph["status"] in ("completed", "crystallized") and any(s["status"] != "done" for s in steps) else graph["status"]
    return {"summary": fill(graph["intent"]["deliverable_summary"]), "status": status, "steps": steps}


# --- crystallize ------------------------------------------------------------------------------------------------------

def compiled_hash(graph: Mapping[str, Any]) -> str:
    """Identity of the recipe: not of one run, its folder or its current parameter values."""
    c = graph.get("crystallization", {})
    body = {"agent": {k: graph["agent"][k] for k in ("pantheon_id", "mcp_server")},
            "parameters": {k: {x: y for x, y in p.items() if x not in ("value", "ui_binding")} for k, p in graph["parameters"].items()},
            "nodes": [[n["node_id"], n["depends_on"], n["layer1_plain_english"], n["layer2_param_refs"],
                       n["layer3_execution"]["command_template"]] for n in graph["nodes"]],
            "skill": [c.get("skill_id"), c.get("display_name"), c.get("trigger_phrases")]}
    return "sha256:" + hashlib.sha256(json.dumps(body, sort_keys=True, allow_nan=False).encode()).hexdigest()


def _plain(text: str) -> str:
    return " ".join(re.findall(r"[a-z0-9]+", text.lower()))


class Skills:
    """Folder of crystallized graphs, one JSON per skill. No model is imported or called here."""

    def __init__(self, folder: str | os.PathLike[str], drivers: Drivers):
        self.folder, self.drivers = Path(folder), drivers

    def crystallize(self, graph: Mapping[str, Any], skill_id: str, display_name: str, phrases: list[str]) -> dict[str, Any]:
        validate(graph, self.drivers)
        if not _SKILL_ID.fullmatch(skill_id) or not phrases or any(len(_plain(p).split()) < 2 for p in phrases):
            raise GraphError("a skill needs an id like skill.name.task and trigger phrases of two words or more")
        good = finished(graph)
        for n in graph["nodes"]:
            name = parse_command(n["layer3_execution"]["command_template"], values_of(graph))[0]
            if n["node_id"] not in good:
                raise GraphError(f"{n['node_id']}: not finished, or changed since it ran")
            # Blueprint phase 4 needs the file's flag too: it may opt a step out, but only the driver can opt it in.
            if not (n["layer3_execution"]["deterministic"] and self.drivers[graph["agent"]["mcp_server"]][name].deterministic):
                raise GraphError(f"{n['node_id']}: {name} is not repeatable")
        mine = {_plain(p) for p in phrases}
        for other in self.all():
            if other["crystallization"]["skill_id"] != skill_id and mine & {_plain(p) for p in other["crystallization"]["trigger_phrases"]}:
                raise GraphError(f"a trigger phrase already belongs to {other['crystallization']['skill_id']}")
        skill = copy.deepcopy(dict(graph))
        skill["status"] = "crystallized"
        skill["agent"].pop("sandbox_root", None)
        skill["intent"]["raw_dialogue"] = ""  # the person's own words are not part of a reusable skill
        for p in skill["parameters"].values():
            p["value"] = p["default"]
        for n in skill["nodes"]:
            n.pop("state", None)
            n["layer3_execution"].pop("resolved_command", None)
        skill["crystallization"] = {"is_crystallized": True, "skill_id": skill_id, "display_name": display_name,
                                    "trigger_phrases": list(phrases), "bypass_llm": True}
        skill["crystallization"]["compiled_hash"] = compiled_hash(skill)
        write_json(self.folder / f"{skill_id}.json", skill)
        return skill

    def all(self) -> list[dict[str, Any]]:
        """Skills whose content still matches their hash. A damaged or edited file is left out, so the model path is used."""
        good = []
        for path in sorted(self.folder.glob("skill.*.json")):
            try:
                g = json.loads(path.read_text(encoding="utf-8"))
                validate(g, self.drivers)
                c = g["crystallization"]
                if c["is_crystallized"] and c["bypass_llm"] and path.stem == c["skill_id"] and c["compiled_hash"] == compiled_hash(g):
                    good.append(g)
            except (OSError, ValueError, KeyError, TypeError):
                continue
        return good

    def match(self, text: str) -> dict[str, Any] | None:
        """The one skill whose phrase is in the text (longest wins). A tie means unsure, so None."""
        said, best = f" {_plain(text)} ", []
        for g in self.all():
            size = max((len(_plain(p)) for p in g["crystallization"]["trigger_phrases"] if f" {_plain(p)} " in said), default=0)
            if size:
                best.append((size, g))
        best.sort(key=lambda x: -x[0])
        return best[0][1] if best and (len(best) == 1 or best[0][0] > best[1][0]) else None

    def start(self, skill: Mapping[str, Any], sandbox_root: str | os.PathLike[str], overrides: Mapping[str, Any]) -> dict[str, Any]:
        """A fresh graph from a skill. The caller passes parameter values; run() does the rest."""
        g = copy.deepcopy(dict(skill))
        g["agent"]["sandbox_root"] = str(sandbox_root)
        for k, v in overrides.items():
            set_param(g, k, v)
        return g
