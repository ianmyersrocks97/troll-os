"""AST Symbol/Call-Graph Analyzer, Execution Value Scrubber, Transactional Patch+Rollback,
Anthropic SKILL.md Pack Loader (HIVE-425), and Approval-Gated Connectors.

Charter enforcement (Charter §12 / Ranks 29, 30 + HIVE-425):
- §3A (On-device state): AST analysis, tracing, patching, and skill loading run locally
  with $0 paid spend.
- §3B (Graceful degradation): 100% offline-capable; external connectors default to
  read/draft-only and fail closed without explicit T2 approval.
- §5.1 / §10.3 (Data classes): Local code analysis defaults to P1; free_providers
  registry is strictly capped at P2 (rejects P0/P1 private data) with hard monthly caps.
- §5A (Inspectable triggers): Every patch, rollback, skill load, and gated action emits
  SHA-256 digests and structured provenance.
- §10.2 / §12 (Registry metadata): Declares HANDSFREE_LEVEL, DATA_CLASS_MAX,
  emits_provenance, interruption_class, and risk_tier.
- M2 (Untrusted text is DATA): SKILL.md files are strictly parsed as read-only data;
  zero shell execution or eval from skill text.
- Protected MOM boundary: Postiz adapter is strictly loopback 127.0.0.1:4007 with T2
  approval before write and NEVER touches MOM-Postiz WSL.
"""
from __future__ import annotations

import ast
import copy
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
import difflib
import hashlib
import hmac
import json
import os
from pathlib import Path
import re
import secrets
import subprocess
import sys
import tempfile
import threading
from typing import Any, Callable, Mapping
import urllib.parse

import yaml

from scaffold.adapters_factory.media_paths import (
    UnsafeMediaPathError,
    confine_path,
    sha256_file,
    validate_workspace_root,
)

CHARTER_SECTION = "§12"
HANDSFREE_LEVEL = "H0"
DATA_CLASS_MAX = "P1"

CODE_REVIEW_GRAPH_ROOT = Path(r"D:\External Tools\code-review-graph")
CODE_REVIEW_GRAPH_COMMIT = "dbbd18b"
GRAPHIFY_ROOT = Path(r"D:\External Tools\graphify")
GRAPHIFY_COMMIT = "b14b52e"
ANTHROPIC_SKILLS_ROOT = Path(r"D:\Skill Sources\anthropic\skills")
ARTIFACT_SERVER_ROOT = Path(r"D:\External Tools\artifact-server")
ARTIFACT_SERVER_COMMIT = "5af28ac"
BIGCAPITAL_ROOT = Path(r"D:\Repos\bigcapital-local")
POSTIZ_BASE_URL = "http://127.0.0.1:4007"

REGISTRY_ENTRY: dict[str, Any] = {
    "id": "adapters_factory.code_and_skills",
    "role_id": "code",
    "charter_section": CHARTER_SECTION,
    "charter_subsections": ["3A", "3B", "5.1", "5A", "10.2", "10.3", "12", "M2"],
    "data_class_max": DATA_CLASS_MAX,
    "emits_provenance": True,
    "handsfree_level": HANDSFREE_LEVEL,
    "interruption_class": "batch",
    "risk_tier": 2,
    "tools": {
        "code_review_graph": {
            "path": str(CODE_REVIEW_GRAPH_ROOT),
            "commit": CODE_REVIEW_GRAPH_COMMIT,
            "mode": "local-ast-adapter",
        },
        "graphify": {
            "path": str(GRAPHIFY_ROOT),
            "commit": GRAPHIFY_COMMIT,
            "mode": "local-ast-adapter",
        },
        "anthropic_skills": {
            "path": str(ANTHROPIC_SKILLS_ROOT),
            "catalog_id": "HIVE-425",
            "mode": "read-only-data",
        },
        "artifact_server": {
            "path": str(ARTIFACT_SERVER_ROOT),
            "commit": ARTIFACT_SERVER_COMMIT,
            "approval_tier": "T2",
        },
        "bigcapital_local": {
            "path": str(BIGCAPITAL_ROOT),
            "approval_tier": "T2",
        },
        "postiz": {
            "base_url": POSTIZ_BASE_URL,
            "approval_tier": "T2",
            "wsl_forbidden": True,
        },
    },
}


class ApprovalRequiredError(PermissionError):
    """Raised when a T2 write/publish operation is attempted without explicit approval."""


class MonthlyCapExceededError(RuntimeError):
    """Raised when a free-tier provider call would exceed its hard monthly cap."""


class DataClassPolicyError(PermissionError):
    """Raised when P0/P1 data is passed to a P2-capped remote/free provider registry."""


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


# ---------------------------------------------------------------------------
# 1. Pure-Python AST Symbol / Call-Graph Analyzer + Line-Level Value Scrubber
# ---------------------------------------------------------------------------

def _call_name(node: ast.AST) -> str:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        base = _call_name(node.value)
        return f"{base}.{node.attr}" if base else node.attr
    if isinstance(node, ast.Call):
        return _call_name(node.func)
    return "<dynamic>"


def analyze_python_ast(source_code: str, filename: str = "<memory>") -> dict[str, Any]:
    """Parse Python source with stdlib ast and return symbols, imports, and call graph."""
    tree = ast.parse(source_code, filename=filename)
    functions: list[dict[str, Any]] = []
    classes: list[dict[str, Any]] = []
    imports: list[str] = []
    call_graph: dict[str, list[str]] = {}
    module_calls: list[str] = []

    def _collect_calls(body_nodes: list[ast.AST]) -> list[str]:
        found: list[str] = []
        for sub in body_nodes:
            for node in ast.walk(sub):
                if isinstance(node, ast.Call):
                    cname = _call_name(node.func)
                    if cname not in found:
                        found.append(cname)
        return found

    for node in tree.body:
        if isinstance(node, ast.Import):
            for alias in node.names:
                imports.append(alias.name)
        elif isinstance(node, ast.ImportFrom):
            mod = node.module or ""
            for alias in node.names:
                imports.append(f"{mod}.{alias.name}" if mod else alias.name)
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            calls = _collect_calls(node.body)
            call_graph[node.name] = calls
            functions.append({
                "name": node.name,
                "async": isinstance(node, ast.AsyncFunctionDef),
                "lineno": node.lineno,
                "end_lineno": getattr(node, "end_lineno", node.lineno),
                "args": [a.arg for a in node.args.args],
                "decorators": [_call_name(d) for d in node.decorator_list],
                "calls": calls,
                "docstring": ast.get_docstring(node) or "",
            })
        elif isinstance(node, ast.ClassDef):
            methods: list[dict[str, Any]] = []
            for item in node.body:
                if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    qname = f"{node.name}.{item.name}"
                    m_calls = _collect_calls(item.body)
                    call_graph[qname] = m_calls
                    methods.append({
                        "name": item.name,
                        "qualified_name": qname,
                        "lineno": item.lineno,
                        "args": [a.arg for a in item.args.args],
                        "calls": m_calls,
                    })
            classes.append({
                "name": node.name,
                "lineno": node.lineno,
                "end_lineno": getattr(node, "end_lineno", node.lineno),
                "bases": [_call_name(b) for b in node.bases],
                "methods": methods,
                "docstring": ast.get_docstring(node) or "",
            })
        else:
            for sub in ast.walk(node):
                if isinstance(sub, ast.Call):
                    cname = _call_name(sub.func)
                    if cname not in module_calls:
                        module_calls.append(cname)

    if module_calls:
        call_graph["<module>"] = module_calls

    edges = [
        {"from": caller, "to": callee}
        for caller, callees in call_graph.items()
        for callee in callees
    ]
    return {
        "filename": filename,
        "source_sha256": _sha256_bytes(source_code.encode("utf-8")),
        "line_count": len(source_code.splitlines()),
        "imports": imports,
        "functions": functions,
        "classes": classes,
        "call_graph": call_graph,
        "edges": edges,
        "symbol_count": len(functions) + len(classes) + sum(len(c["methods"]) for c in classes),
    }


def analyze_workspace_call_graph(
    workspace_root: str | os.PathLike[str],
    *,
    max_files: int = 200,
) -> dict[str, Any]:
    """Analyze all Python files confined inside workspace_root into one symbol/call graph."""
    root = validate_workspace_root(workspace_root)
    files_analyzed: list[dict[str, Any]] = []
    combined_edges: list[dict[str, str]] = []
    total_symbols = 0

    for py_path in sorted(root.rglob("*.py"))[: max(1, int(max_files))]:
        if "__pycache__" in py_path.parts:
            continue
        confined = confine_path(py_path, root, must_exist=True)
        rel = confined.relative_to(root).as_posix()
        src = confined.read_text(encoding="utf-8", errors="replace")
        analysis = analyze_python_ast(src, filename=rel)
        files_analyzed.append(analysis)
        total_symbols += analysis["symbol_count"]
        for edge in analysis["edges"]:
            combined_edges.append({
                "file": rel,
                "from": f"{rel}::{edge['from']}",
                "to": edge["to"],
            })

    return {
        "workspace_root": str(root),
        "file_count": len(files_analyzed),
        "total_symbols": total_symbols,
        "edges": combined_edges,
        "files": files_analyzed,
    }


def _safe_snapshot(locals_dict: dict[str, Any]) -> dict[str, Any]:
    snap: dict[str, Any] = {}
    for k, v in locals_dict.items():
        if k.startswith("__"):
            continue
        try:
            snap[k] = copy.deepcopy(v)
        except Exception:
            snap[k] = repr(v)
    return snap


_SAFE_TRACE_BUILTINS: dict[str, Any] = {
    "abs": abs,
    "all": all,
    "any": any,
    "bool": bool,
    "chr": chr,
    "dict": dict,
    "divmod": divmod,
    "enumerate": enumerate,
    "filter": filter,
    "float": float,
    "frozenset": frozenset,
    "int": int,
    "isinstance": isinstance,
    "len": len,
    "list": list,
    "map": map,
    "max": max,
    "min": min,
    "ord": ord,
    "pow": pow,
    "range": range,
    "repr": repr,
    "reversed": reversed,
    "round": round,
    "set": set,
    "slice": slice,
    "sorted": sorted,
    "str": str,
    "sum": sum,
    "tuple": tuple,
    "type": type,
    "zip": zip,
    "ArithmeticError": ArithmeticError,
    "AssertionError": AssertionError,
    "Exception": Exception,
    "IndexError": IndexError,
    "KeyError": KeyError,
    "RuntimeError": RuntimeError,
    "TypeError": TypeError,
    "ValueError": ValueError,
    "ZeroDivisionError": ZeroDivisionError,
}


def trace_and_scrub(
    source_code: str,
    entry_fn: str,
    args: tuple[Any, ...] | list[Any] = (),
    predicate: Callable[[dict[str, Any]], bool] | None = None,
    *,
    kwargs: dict[str, Any] | None = None,
    max_steps: int = 2000,
) -> dict[str, Any]:
    """Line-level execution value scrubber that pinpoints the first wrong value.

    Compiles `source_code` in a sandboxed pure-Python namespace (no file/shell/import
    builtins), invokes `entry_fn(*args, **kwargs)` under `sys.settrace`, captures exact
    before/after locals for every executed line, and evaluates `predicate(after_locals)`:
    the first line where `predicate(after_locals)` returns False is pinpointed in
    `first_wrong`.
    """
    filename = "<hive_traced>"
    lines = source_code.splitlines()
    code_obj = compile(source_code, filename, "exec")
    ns: dict[str, Any] = {"__builtins__": dict(_SAFE_TRACE_BUILTINS)}
    exec(code_obj, ns, ns)  # noqa: S102 - isolated pure-Python builtins only

    fn = ns.get(entry_fn)
    if not callable(fn):
        raise KeyError(f"entry_fn {entry_fn!r} not found or not callable in source_code")

    steps: list[dict[str, Any]] = []
    pending_by_frame: dict[int, dict[str, Any]] = {}
    step_counter = 0

    def _finalize_pending(frame_id: int, post_locals: dict[str, Any]) -> None:
        nonlocal step_counter
        pending = pending_by_frame.pop(frame_id, None)
        if pending is None:
            return
        after = _safe_snapshot(post_locals)
        before = pending["locals_before"]
        changed = {
            k: {"before": before.get(k, "<unset>"), "after": after[k]}
            for k in after
            if k not in before or before[k] != after[k]
        }
        pending["locals_after"] = after
        pending["changed_vars"] = changed
        pending["step_index"] = step_counter
        step_counter += 1
        steps.append(pending)

    def _tracer(frame: Any, event: str, arg: Any) -> Any:
        if frame.f_code.co_filename != filename:
            return _tracer
        fid = id(frame)
        if event == "call":
            return _tracer
        if event == "line":
            _finalize_pending(fid, frame.f_locals)
            if len(steps) >= max_steps:
                return None
            lineno = int(frame.f_lineno)
            src_line = lines[lineno - 1].rstrip() if 1 <= lineno <= len(lines) else ""
            pending_by_frame[fid] = {
                "lineno": lineno,
                "func_name": frame.f_code.co_name,
                "source_line": src_line,
                "locals_before": _safe_snapshot(frame.f_locals),
            }
            return _tracer
        if event == "return":
            _finalize_pending(fid, frame.f_locals)
            if steps and steps[-1]["func_name"] == frame.f_code.co_name:
                steps[-1]["return_value"] = _safe_snapshot({"_ret": arg})["_ret"]
            return None
        if event == "exception":
            _finalize_pending(fid, frame.f_locals)
            return _tracer
        return _tracer

    return_value: Any = None
    raised_exc: str | None = None
    prev_trace = sys.gettrace()
    try:
        sys.settrace(_tracer)
        return_value = fn(*tuple(args), **dict(kwargs or {}))
    except Exception as exc:  # noqa: BLE001
        raised_exc = f"{type(exc).__name__}: {exc}"
    finally:
        sys.settrace(prev_trace)

    first_wrong: dict[str, Any] | None = None
    if predicate is not None:
        for step in steps:
            ok = bool(predicate(step["locals_after"]))
            step["predicate_ok"] = ok
            if not ok and first_wrong is None:
                first_wrong = {
                    "step_index": step["step_index"],
                    "lineno": step["lineno"],
                    "func_name": step["func_name"],
                    "source_line": step["source_line"],
                    "changed_vars": step["changed_vars"],
                    "locals_before": step["locals_before"],
                    "locals_after": step["locals_after"],
                }

    return {
        "entry_fn": entry_fn,
        "args": list(args),
        "kwargs": dict(kwargs or {}),
        "return_value": return_value,
        "exception": raised_exc,
        "total_steps": len(steps),
        "first_wrong": first_wrong,
        "trace": steps,
        "provenance": {
            "ts": _utc_now_iso(),
            "tool": "ast+sys.settrace",
            "why_plain": "Traced pure-Python execution line by line to pinpoint first value violation.",
        },
    }


class CodeReviewGraphAdapter:
    """Adapter wrapper pointing to local D:\\External Tools\\code-review-graph (dbbd18b)."""

    PINNED_COMMIT = CODE_REVIEW_GRAPH_COMMIT

    def __init__(self, repo_path: str | os.PathLike[str] = CODE_REVIEW_GRAPH_ROOT):
        self.repo_path = Path(repo_path)

    def inspect_installation(self) -> dict[str, Any]:
        return {
            "tool": "code-review-graph",
            "repo_path": str(self.repo_path),
            "present": self.repo_path.is_dir(),
            "pinned_commit": self.PINNED_COMMIT,
            "mode": "local-ast-adapter",
        }

    def build_review_graph(
        self,
        workspace_root: str | os.PathLike[str],
        *,
        output_json: str | os.PathLike[str] | None = None,
    ) -> dict[str, Any]:
        graph = analyze_workspace_call_graph(workspace_root)
        payload = {
            "adapter": "code-review-graph",
            "pinned_commit": self.PINNED_COMMIT,
            "tool_present": self.repo_path.is_dir(),
            "generated_at": _utc_now_iso(),
            **graph,
        }
        if output_json is not None:
            dst = confine_path(output_json, workspace_root, must_exist=False)
            dst.parent.mkdir(parents=True, exist_ok=True)
            dst.write_text(json.dumps(payload, indent=2), encoding="utf-8")
            payload["output_path"] = str(dst)
        return payload


class GraphifyAdapter:
    """Adapter wrapper pointing to local D:\\External Tools\\graphify (b14b52e)."""

    PINNED_COMMIT = GRAPHIFY_COMMIT

    def __init__(self, repo_path: str | os.PathLike[str] = GRAPHIFY_ROOT):
        self.repo_path = Path(repo_path)

    def inspect_installation(self) -> dict[str, Any]:
        return {
            "tool": "graphify",
            "repo_path": str(self.repo_path),
            "present": self.repo_path.is_dir(),
            "pinned_commit": self.PINNED_COMMIT,
            "mode": "local-ast-adapter",
        }

    def export_knowledge_graph(
        self,
        workspace_root: str | os.PathLike[str],
        *,
        output_json: str | os.PathLike[str] | None = None,
    ) -> dict[str, Any]:
        raw = analyze_workspace_call_graph(workspace_root)
        nodes: list[dict[str, Any]] = []
        seen_ids: set[str] = set()
        for f in raw["files"]:
            fname = f["filename"]
            for fn in f["functions"]:
                nid = f"{fname}::{fn['name']}"
                if nid not in seen_ids:
                    seen_ids.add(nid)
                    nodes.append({"id": nid, "kind": "function", "file": fname, "lineno": fn["lineno"]})
            for cls in f["classes"]:
                cid = f"{fname}::{cls['name']}"
                if cid not in seen_ids:
                    seen_ids.add(cid)
                    nodes.append({"id": cid, "kind": "class", "file": fname, "lineno": cls["lineno"]})
        payload = {
            "adapter": "graphify",
            "pinned_commit": self.PINNED_COMMIT,
            "tool_present": self.repo_path.is_dir(),
            "nodes": nodes,
            "edges": raw["edges"],
        }
        if output_json is not None:
            dst = confine_path(output_json, workspace_root, must_exist=False)
            dst.parent.mkdir(parents=True, exist_ok=True)
            dst.write_text(json.dumps(payload, indent=2), encoding="utf-8")
            payload["output_path"] = str(dst)
        return payload


# ---------------------------------------------------------------------------
# 2. Transactional Patch + Test + Rollback Engine
# ---------------------------------------------------------------------------

def confined_search(
    workspace_root: str | os.PathLike[str],
    pattern: str,
    *,
    glob: str = "**/*.py",
    regex: bool = False,
    max_matches: int = 200,
) -> list[dict[str, Any]]:
    """Search text confined strictly inside workspace_root; blocks traversal/escapes."""
    root = validate_workspace_root(workspace_root)
    if not pattern:
        raise ValueError("search pattern must be non-empty")
    compiled = re.compile(pattern) if regex else None
    matches: list[dict[str, Any]] = []
    for path in sorted(root.glob(glob)):
        if not path.is_file() or "__pycache__" in path.parts:
            continue
        try:
            confined = confine_path(path, root, must_exist=True)
        except UnsafeMediaPathError:
            continue
        rel = confined.relative_to(root).as_posix()
        text = confined.read_text(encoding="utf-8", errors="replace")
        for lineno, line in enumerate(text.splitlines(), start=1):
            hit = bool(compiled.search(line)) if compiled is not None else (pattern in line)
            if hit:
                matches.append({"file": rel, "lineno": lineno, "line": line})
                if len(matches) >= max_matches:
                    return matches
    return matches


def _atomic_write_bytes(target: Path, data: bytes) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=".hive_patch_", dir=str(target.parent))
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(data)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp_path, target)
    except Exception:
        if tmp_path.exists():
            tmp_path.unlink(missing_ok=True)
        raise


class TransactionalPatchEngine:
    """Confined atomic patch + test execution + guaranteed SHA-256 verified rollback."""

    def __init__(self, workspace_root: str | os.PathLike[str]):
        self.workspace_root = validate_workspace_root(workspace_root)

    def search(self, pattern: str, *, glob: str = "**/*.py", regex: bool = False) -> list[dict[str, Any]]:
        return confined_search(self.workspace_root, pattern, glob=glob, regex=regex)

    def apply_patch_and_test(
        self,
        target_path: str | os.PathLike[str],
        patched_content: str,
        test_runner: list[str] | Callable[[], Any],
        *,
        timeout: int = 30,
        enforce_patch_gate: bool = True,
    ) -> dict[str, Any]:
        """Atomically patch a confined file, run tests, and guarantee rollback on failure."""
        target = confine_path(target_path, self.workspace_root, must_exist=True)
        original_bytes = target.read_bytes()
        pre_sha = _sha256_bytes(original_bytes)
        original_text = original_bytes.decode("utf-8", errors="replace")
        new_bytes = patched_content.encode("utf-8")
        post_sha = _sha256_bytes(new_bytes)

        rel_posix = target.relative_to(self.workspace_root).as_posix()
        diff_lines = list(
            difflib.unified_diff(
                original_text.splitlines(keepends=True),
                patched_content.splitlines(keepends=True),
                fromfile=f"a/{rel_posix}",
                tofile=f"b/{rel_posix}",
            )
        )
        diff_text = "".join(diff_lines)
        if enforce_patch_gate:
            from scaffold.v4_runtime.patch_gate import validate_patch
            gate_diff = diff_text or f"--- a/{rel_posix}\n+++ b/{rel_posix}\n"
            gate = validate_patch(gate_diff)
            if not gate["accepted"]:
                return {
                    "target_path": str(target),
                    "status": "rejected_by_patch_gate",
                    "patch_gate_rejected": True,
                    "rejected_reasons": list(gate["rejected_reasons"]),
                    "verdict": gate["verdict"],
                    "pre_sha256": pre_sha,
                    "patched_sha256": post_sha,
                    "final_sha256": pre_sha,
                    "test_passed": False,
                    "test_returncode": None,
                    "test_output": "",
                    "rolled_back": False,
                    "rollback_verified": None,
                    "diff": diff_text,
                    "provenance": {
                        "ts": _utc_now_iso(),
                        "tool": "transactional_patch_engine",
                        "why_plain": "Refused patch before writing because the V4 patch gate rejected it.",
                    },
                }

        test_passed = False
        test_output = ""
        test_returncode: int | None = None
        rolled_back = False
        rollback_verified = False

        _atomic_write_bytes(target, new_bytes)
        try:
            if callable(test_runner):
                outcome = test_runner()
                if isinstance(outcome, dict):
                    test_passed = bool(outcome.get("passed", False))
                    test_output = str(outcome.get("output", ""))
                else:
                    test_passed = bool(outcome)
                    test_output = f"callable returned {outcome!r}"
                test_returncode = 0 if test_passed else 1
            else:
                if not isinstance(test_runner, list) or not test_runner:
                    raise ValueError("test_runner must be a non-empty argv list or callable")
                proc = subprocess.run(
                    [str(a) for a in test_runner],
                    cwd=str(self.workspace_root),
                    shell=False,
                    capture_output=True,
                    text=True,
                    timeout=timeout,
                    check=False,
                )
                test_returncode = int(proc.returncode)
                test_passed = proc.returncode == 0
                test_output = ((proc.stdout or "") + "\n" + (proc.stderr or "")).strip()[-2000:]
        except Exception as exc:  # noqa: BLE001
            test_passed = False
            test_output = f"exception:{type(exc).__name__}:{exc}"
            test_returncode = -1
        finally:
            if not test_passed:
                _atomic_write_bytes(target, original_bytes)
                rolled_back = True
                restored_sha = sha256_file(target)
                rollback_verified = restored_sha == pre_sha
                if not rollback_verified:
                    raise RuntimeError(
                        f"CRITICAL rollback hash mismatch: expected {pre_sha}, got {restored_sha}"
                    )

        final_sha = sha256_file(target)
        return {
            "target_path": str(target),
            "status": "committed" if test_passed else "rolled_back",
            "pre_sha256": pre_sha,
            "patched_sha256": post_sha,
            "final_sha256": final_sha,
            "test_passed": test_passed,
            "test_returncode": test_returncode,
            "test_output": test_output,
            "rolled_back": rolled_back,
            "rollback_verified": rollback_verified if rolled_back else None,
            "diff": "".join(diff_lines),
            "provenance": {
                "ts": _utc_now_iso(),
                "tool": "transactional_patch_engine",
                "why_plain": (
                    "Committed verified patch inside workspace after tests passed."
                    if test_passed
                    else "Rolled back patch atomically and verified pre-patch SHA-256 after test failure."
                ),
            },
        }


# ---------------------------------------------------------------------------
# 3. Anthropic SKILL.md Pack Loader (HIVE-425, Strictly Read-Only Data)
# ---------------------------------------------------------------------------

def _parse_skill_frontmatter(raw_text: str) -> tuple[dict[str, Any], str]:
    """Parse YAML frontmatter strictly as passive data (yaml.safe_load, zero exec)."""
    stripped = raw_text.lstrip("\ufeff")
    if not stripped.startswith("---"):
        raise ValueError("SKILL.md missing opening YAML frontmatter delimiter '---'")
    parts = stripped.split("---", 2)
    if len(parts) < 3:
        raise ValueError("SKILL.md missing closing YAML frontmatter delimiter '---'")
    fm_raw, body = parts[1], parts[2].lstrip("\r\n")
    parsed = yaml.safe_load(fm_raw)
    if not isinstance(parsed, dict):
        raise ValueError("SKILL.md frontmatter did not parse to a YAML mapping")
    return parsed, body


def load_anthropic_skill(skill_md_path: str | os.PathLike[str]) -> dict[str, Any]:
    """Read and validate one Anthropic SKILL.md as read-only data + hive.capability.yaml sidecar."""
    path = Path(skill_md_path).resolve(strict=True)
    if not path.is_file() or path.name != "SKILL.md":
        raise ValueError(f"Expected a SKILL.md file, got: {path}")
    raw_bytes = path.read_bytes()
    digest = _sha256_bytes(raw_bytes)
    text = raw_bytes.decode("utf-8")
    fm, body = _parse_skill_frontmatter(text)

    name = str(fm.get("name") or "").strip()
    description = str(fm.get("description") or "").strip()
    if not name or not description:
        raise ValueError(f"SKILL.md missing required name/description: {path}")
    license_str = str(fm.get("license") or "Unspecified").strip()

    # HIVE-425 normalized hive.capability.yaml sidecar (metadata strictly string -> string)
    sidecar: dict[str, Any] = {
        "schema": "hive.capability.v1",
        "catalog_id": "HIVE-425",
        "capability_id": f"skill.anthropic.{name}",
        "name": name,
        "source_format": "anthropic-skill-md",
        "read_only_data": True,
        "shell_execution_allowed": False,
        "data_class_max": DATA_CLASS_MAX,
        "handsfree_level": HANDSFREE_LEVEL,
        "emits_provenance": True,
        "interruption_class": "batch",
        "risk_tier": 0,
        "metadata": {
            "name": name,
            "description": description,
            "license": license_str,
            "source_dir": path.parent.name,
            "skill_sha256": digest,
            "charter_rule": "M2-untrusted-text-is-data",
            "quarantine_state": "read_only_cataloged",
        },
    }
    return {
        "skill_dir": path.parent.name,
        "path": str(path),
        "name": name,
        "description": description,
        "license": license_str,
        "sha256": digest,
        "bytes": len(raw_bytes),
        "body_lines": len(body.splitlines()),
        "contains_code_blocks": "```" in body,
        "executed_shell": False,
        "sidecar": sidecar,
    }


def load_anthropic_skills(
    skills_root: str | os.PathLike[str] = ANTHROPIC_SKILLS_ROOT,
    *,
    write_sidecar_dir: str | os.PathLike[str] | None = None,
    workspace_root: str | os.PathLike[str] | None = None,
) -> dict[str, Any]:
    """Read & validate all Anthropic SKILL.md packs on disk (strictly read-only data)."""
    root = Path(skills_root).resolve(strict=True)
    if not root.is_dir():
        raise FileNotFoundError(f"Anthropic skills directory not found: {root}")

    skill_files = sorted(root.glob("*/SKILL.md"))
    skills: list[dict[str, Any]] = []
    written_sidecars: list[str] = []

    out_dir: Path | None = None
    if write_sidecar_dir is not None:
        if workspace_root is None:
            raise UnsafeMediaPathError("workspace_root is required when writing sidecar files")
        out_dir = confine_path(write_sidecar_dir, workspace_root, must_exist=False, allow_dir=True)
        out_dir.mkdir(parents=True, exist_ok=True)

    for sf in skill_files:
        rec = load_anthropic_skill(sf)
        skills.append(rec)
        if out_dir is not None:
            sc_path = out_dir / f"{rec['name']}.hive.capability.yaml"
            sc_path.write_text(
                yaml.safe_dump(rec["sidecar"], sort_keys=False, allow_unicode=True),
                encoding="utf-8",
            )
            written_sidecars.append(str(sc_path))

    return {
        "catalog_id": "HIVE-425",
        "skills_root": str(root),
        "count": len(skills),
        "skill_names": [s["name"] for s in skills],
        "skills": skills,
        "written_sidecars": written_sidecars,
        "shell_execution_performed": False,
        "provenance": {
            "ts": _utc_now_iso(),
            "tool": "anthropic_skill_loader",
            "why_plain": f"Loaded and validated {len(skills)} Anthropic SKILL.md files as read-only data.",
        },
    }


# ---------------------------------------------------------------------------
# 4. Approval-Gated Read/Draft Adapters, Free Providers Registry & last30days
# ---------------------------------------------------------------------------

_DRAFT_DIGEST_FIELDS: dict[str, tuple[str, ...]] = {
    "artifact_server.publish": ("artifact_name", "content_sha256", "metadata"),
    "bigcapital.post_journal_entry": ("description", "lines", "total_debits", "total_credits", "balanced"),
    "postiz.write": ("base_url", "channel", "body", "schedule_iso"),
}


def _draft_payload_digest(action: str, draft: Mapping[str, Any]) -> str:
    """Compute canonical SHA-256 digest binding a T2 approval strictly to the exact draft payload."""
    if not isinstance(draft, Mapping):
        raise ApprovalRequiredError(f"T2 draft payload for '{action}' must be a mapping")
    keys = _DRAFT_DIGEST_FIELDS.get(action)
    if keys is not None:
        canonical_obj = {k: draft.get(k) for k in keys}
    else:
        ignored = {"status", "approval", "payload_sha256", "requires_t2_approval", "posted", "published"}
        canonical_obj = {k: v for k, v in draft.items() if k not in ignored}
    try:
        raw = json.dumps(canonical_obj, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8")
    except (TypeError, ValueError) as exc:
        raise ApprovalRequiredError(f"T2 draft payload for '{action}' is not canonical JSON: {exc}") from exc
    return hashlib.sha256(raw).hexdigest()


_JOURNAL_DECIMAL_RE = re.compile(r"^[+-]?\d{1,11}(?:\.\d{1,2})?$")
_JOURNAL_LINE_KEYS = frozenset({"account", "debit", "credit"})
_MAX_JOURNAL_DOLLARS = 10**9


def _parse_journal_cents(raw: Any, field: str) -> int:
    """Parse monetary amount into exact integer cents (no float drift, no bool/NaN/Inf/Overflow)."""
    if isinstance(raw, bool):
        raise ValueError(f"{field} must not be a boolean")
    if isinstance(raw, int):
        if abs(raw) > _MAX_JOURNAL_DOLLARS:
            raise ValueError(f"{field} exceeds supported dollar range")
        cents = raw * 100
    elif isinstance(raw, float):
        if raw != raw or raw in (float("inf"), float("-inf")) or abs(raw) > _MAX_JOURNAL_DOLLARS:
            raise ValueError(f"{field} must be a finite number within supported dollar range")
        text = f"{raw:.2f}"
        if float(text) != raw:
            raise ValueError(f"{field} has more than 2 decimal places: {raw!r}")
        cents = int(Decimal(text) * Decimal(100))
    elif isinstance(raw, str):
        text = raw.strip()
        if not _JOURNAL_DECIMAL_RE.fullmatch(text):
            raise ValueError(f"{field} must be a plain decimal string with at most 2 decimal places")
        cents = int(Decimal(text) * Decimal(100))
    else:
        raise ValueError(f"{field} must be int, float, or plain decimal string")
    if abs(cents) > 10**11:
        raise ValueError(f"{field} exceeds supported cent range")
    return cents


def _validate_approval_store(store: Any, action: str) -> Any:
    """Accept ONLY T2ApprovalStore or the real Harmonia Membrane (reject duck-typed fakes)."""
    if isinstance(store, T2ApprovalStore):
        return store
    from scaffold.harmonia.membrane import Membrane

    if isinstance(store, Membrane):
        return store
    raise ApprovalRequiredError(
        f"T2 approval_store for '{action}' must be a T2ApprovalStore or Harmonia Membrane instance"
    )


class T2ApprovalStore:
    """Thread-safe one-shot local proposal store backing T2 adapter approvals (F6 hardening)."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._records: dict[str, dict[str, Any]] = {}

    def submit_proposal(
        self,
        action: str,
        draft: Mapping[str, Any],
        *,
        risk_tier: int = 2,
        data_class: str = "P0",
        why_plain: str = "",
    ) -> dict[str, Any]:
        if not isinstance(action, str) or not action.strip():
            raise ValueError("action must be a non-empty string")
        if type(risk_tier) is not int or risk_tier < 2:
            raise ApprovalRequiredError(f"T2 proposal requires integer risk_tier >= 2, got {risk_tier!r}")
        if data_class not in ("P0", "P1", "P2"):
            raise ValueError(f"invalid data_class: {data_class!r}")
        digest = _draft_payload_digest(action, draft)
        pid = f"t2-{secrets.token_hex(12)}"
        rec = {
            "proposal_id": pid,
            "action": action,
            "payload_sha256": digest,
            "risk_tier": risk_tier,
            "data_class": data_class,
            "why_plain": str(why_plain or f"Confirm T2 action '{action}' after read-back."),
            "decision": "awaiting_confirm",
            "created_at": _utc_now_iso(),
            "approved_at": None,
            "consumed_at": None,
        }
        with self._lock:
            self._records[pid] = rec
            return copy.deepcopy(rec)

    def confirm_proposal(
        self,
        proposal_id: str,
        *,
        actor: str = "user",
        read_back_confirmed: bool = False,
    ) -> dict[str, Any]:
        if actor != "user":
            raise PermissionError("M3: only the human user may confirm a T2 proposal")
        if read_back_confirmed is not True:
            raise ApprovalRequiredError("T2 confirmation requires read_back_confirmed=True")
        if not isinstance(proposal_id, str) or not proposal_id.strip():
            raise ApprovalRequiredError("proposal_id is required")
        pid = proposal_id.strip()
        with self._lock:
            rec = self._records.get(pid)
            if rec is None:
                raise ApprovalRequiredError(f"T2 proposal not found: {pid}")
            if rec["decision"] != "awaiting_confirm":
                raise ApprovalRequiredError(
                    f"T2 proposal {pid} cannot be confirmed (state={rec['decision']!r})"
                )
            rec["decision"] = "delivered"
            rec["approved_at"] = _utc_now_iso()
            return copy.deepcopy(rec)

    def verify_and_consume(
        self,
        proposal_id: str,
        *,
        action: str,
        draft: Mapping[str, Any],
        min_risk_tier: int = 2,
    ) -> dict[str, Any]:
        if not isinstance(proposal_id, str) or not proposal_id.strip():
            raise ApprovalRequiredError("proposal_id is required")
        pid = proposal_id.strip()
        expected_digest = _draft_payload_digest(action, draft)
        with self._lock:
            rec = self._records.get(pid)
            if rec is None:
                raise ApprovalRequiredError(f"T2 proposal not found in store: {pid}")
            if rec["decision"] != "delivered":
                raise ApprovalRequiredError(
                    f"T2 proposal {pid} is not confirmed or was already consumed (state={rec['decision']!r})"
                )
            if rec["action"] != action:
                raise ApprovalRequiredError(
                    f"T2 proposal {pid} action mismatch: stored {rec['action']!r}, got {action!r}"
                )
            if int(rec["risk_tier"]) < min_risk_tier:
                raise ApprovalRequiredError(
                    f"T2 proposal {pid} risk_tier {rec['risk_tier']} < required {min_risk_tier}"
                )
            if not hmac.compare_digest(str(rec["payload_sha256"]), expected_digest):
                raise ApprovalRequiredError(
                    f"T2 proposal {pid} payload digest mismatch; draft changed after confirmation"
                )
            consumed_at = _utc_now_iso()
            rec["decision"] = "consumed"
            rec["consumed_at"] = consumed_at
            return {
                "approved": True,
                "approval_id": pid,
                "action": action,
                "payload_sha256": expected_digest,
                "risk_tier": int(rec["risk_tier"]),
                "approved_at": str(rec["approved_at"]),
                "consumed_at": consumed_at,
                "verified_against_store": True,
            }


def _require_t2_approval(
    action: str,
    approval: dict[str, Any] | str | None,
    *,
    draft: Mapping[str, Any],
    approval_store: Any = None,
) -> dict[str, Any]:
    """Enforce verified, stored, user-confirmed T2 approval before any write/publish action.

    Never trusts bare caller-supplied ``{"approved": True, ...}`` dicts without checking an
    authoritative store (``T2ApprovalStore`` or Harmonia ``Membrane``).
    """
    if approval_store is None:
        raise ApprovalRequiredError(
            f"T2 approval store required before '{action}'; bare approval dicts are rejected"
        )
    if isinstance(approval, str):
        proposal_id = approval.strip()
    elif isinstance(approval, dict):
        raw_id = approval.get("proposal_id") if approval.get("proposal_id") is not None else approval.get("approval_id")
        proposal_id = raw_id.strip() if isinstance(raw_id, str) else ""
    else:
        raise ApprovalRequiredError(f"T2 approval required before '{action}'; received none")
    if not proposal_id:
        raise ApprovalRequiredError(f"T2 approval for '{action}' must supply a non-empty proposal_id/approval_id")

    if isinstance(approval_store, T2ApprovalStore):
        return approval_store.verify_and_consume(proposal_id, action=action, draft=draft, min_risk_tier=2)

    _validate_approval_store(approval_store, action)
    expected_digest = _draft_payload_digest(action, draft)
    row = approval_store.get_proposal(proposal_id)
    if not isinstance(row, dict):
        raise ApprovalRequiredError(f"T2 proposal not found in Membrane: {proposal_id}")
    if row.get("decision") != "delivered":
        raise ApprovalRequiredError(
            f"T2 proposal {proposal_id} is not confirmed or was already consumed (state={row.get('decision')!r})"
        )
    if int(row.get("risk_tier", 0)) < 2:
        raise ApprovalRequiredError(
            f"T2 proposal {proposal_id} requires risk_tier >= 2, got {row.get('risk_tier')!r}"
        )
    payload = row.get("payload") if isinstance(row.get("payload"), Mapping) else {}
    source_ok = row.get("source") == f"tool:{action}"
    action_ok = payload.get("action") == action
    if not (source_ok or action_ok):
        raise ApprovalRequiredError(
            f"T2 proposal {proposal_id} does not match action '{action}'"
        )
    stored_digest = payload.get("payload_sha256")
    if not isinstance(stored_digest, str) or not hmac.compare_digest(stored_digest, expected_digest):
        raise ApprovalRequiredError(
            f"T2 proposal {proposal_id} payload digest does not match requested draft"
        )
    try:
        consumed = approval_store.consume_proposal(proposal_id, actor="user")
    except PermissionError as exc:
        raise ApprovalRequiredError(str(exc)) from exc
    return {
        "approved": True,
        "approval_id": proposal_id,
        "action": action,
        "payload_sha256": expected_digest,
        "risk_tier": int(row["risk_tier"]),
        "approved_at": str(row.get("decided_ts") or ""),
        "consumed_at": str((consumed or {}).get("consumed_ts") or _utc_now_iso()),
        "verified_against_store": True,
    }


class ArtifactServerAdapter:
    """Approval-gated read/draft adapter for D:\\External Tools\\artifact-server (5af28ac)."""

    PINNED_COMMIT = ARTIFACT_SERVER_COMMIT

    def __init__(
        self,
        repo_path: str | os.PathLike[str] = ARTIFACT_SERVER_ROOT,
        *,
        approval_store: Any = None,
    ):
        self.repo_path = Path(repo_path)
        self._approval_store = (
            _validate_approval_store(approval_store, "artifact_server.publish")
            if approval_store is not None
            else None
        )

    def inspect_installation(self) -> dict[str, Any]:
        return {
            "tool": "artifact-server",
            "repo_path": str(self.repo_path),
            "present": self.repo_path.is_dir(),
            "pinned_commit": self.PINNED_COMMIT,
            "default_mode": "read_draft_only",
            "write_approval_tier": "T2",
        }

    def draft_artifact_publish(self, name: str, content_sha256: str, metadata: dict[str, Any]) -> dict[str, Any]:
        draft = {
            "status": "draft",
            "published": False,
            "requires_t2_approval": True,
            "artifact_name": str(name),
            "content_sha256": str(content_sha256),
            "metadata": copy.deepcopy(dict(metadata)),
        }
        draft["payload_sha256"] = _draft_payload_digest("artifact_server.publish", draft)
        return draft

    def commit_artifact_publish(
        self,
        draft: dict[str, Any],
        *,
        approval: dict[str, Any] | str | None = None,
    ) -> dict[str, Any]:
        if not isinstance(draft, Mapping):
            raise ValueError("artifact draft must be a mapping")
        artifact_name = draft.get("artifact_name")
        content_sha256 = draft.get("content_sha256")
        if not isinstance(artifact_name, str) or not artifact_name.strip():
            raise ValueError("artifact draft requires a non-empty artifact_name")
        if not isinstance(content_sha256, str) or not content_sha256.strip():
            raise ValueError("artifact draft requires a non-empty content_sha256")
        receipt = _require_t2_approval(
            "artifact_server.publish", approval, draft=draft, approval_store=self._approval_store
        )
        return {
            "status": "approved_staged",
            "artifact_name": artifact_name,
            "content_sha256": content_sha256,
            "approval": receipt,
        }


class BigCapitalAdapter:
    """Approval-gated read/draft adapter for D:\\Repos\\bigcapital-local."""

    def __init__(
        self,
        repo_path: str | os.PathLike[str] = BIGCAPITAL_ROOT,
        *,
        approval_store: Any = None,
    ):
        self.repo_path = Path(repo_path)
        self._approval_store = (
            _validate_approval_store(approval_store, "bigcapital.post_journal_entry")
            if approval_store is not None
            else None
        )

    def inspect_installation(self) -> dict[str, Any]:
        return {
            "tool": "bigcapital-local",
            "repo_path": str(self.repo_path),
            "present": self.repo_path.is_dir(),
            "default_mode": "read_draft_only",
            "write_approval_tier": "T2",
        }

    @staticmethod
    def _sum_journal_lines(lines: Any) -> tuple[int, int]:
        if not isinstance(lines, list) or len(lines) < 2:
            raise ValueError("journal draft lines must be a list of at least 2 entries")
        debit_cents = 0
        credit_cents = 0
        for idx, ln in enumerate(lines):
            if not isinstance(ln, Mapping):
                raise ValueError(f"journal line {idx} must be a mapping")
            extra_keys = set(ln.keys()) - _JOURNAL_LINE_KEYS
            if extra_keys:
                raise ValueError(f"journal line {idx} has unexpected keys: {sorted(extra_keys)}")
            account = ln.get("account")
            if not isinstance(account, str) or not account.strip():
                raise ValueError(f"journal line {idx} requires a non-empty account name")
            d_c = _parse_journal_cents(ln.get("debit", 0), f"lines[{idx}].debit")
            c_c = _parse_journal_cents(ln.get("credit", 0), f"lines[{idx}].credit")
            if d_c < 0 or c_c < 0:
                raise ValueError(f"journal line {idx} must not have negative debit or credit")
            if (d_c > 0) == (c_c > 0):
                raise ValueError(f"journal line {idx} must have strictly one positive debit or credit")
            debit_cents += d_c
            credit_cents += c_c
        return debit_cents, credit_cents

    def draft_journal_entry(
        self,
        description: str,
        lines: list[dict[str, Any]],
    ) -> dict[str, Any]:
        debit_cents, credit_cents = self._sum_journal_lines(lines)
        if debit_cents != credit_cents:
            raise ValueError(f"Unbalanced journal draft: debit_cents={debit_cents} != credit_cents={credit_cents}")
        debits = round(debit_cents / 100.0, 2)
        credits = round(credit_cents / 100.0, 2)
        draft = {
            "status": "draft",
            "posted": False,
            "requires_t2_approval": True,
            "description": str(description),
            "lines": copy.deepcopy(list(lines)),
            "total_debits": debits,
            "total_credits": credits,
            "balanced": True,
        }
        draft["payload_sha256"] = _draft_payload_digest("bigcapital.post_journal_entry", draft)
        return draft

    def post_journal_entry(
        self,
        draft: dict[str, Any],
        *,
        approval: dict[str, Any] | str | None = None,
    ) -> dict[str, Any]:
        if not isinstance(draft, Mapping):
            raise ValueError("journal draft must be a mapping")
        desc = draft.get("description")
        if not isinstance(desc, str) or not desc.strip():
            raise ValueError("journal draft requires a non-empty description")
        # Validate draft integrity BEFORE consuming any approval (Minor 5 / I2 / R2 Minor 2).
        debit_cents, credit_cents = self._sum_journal_lines(draft.get("lines"))
        if debit_cents != credit_cents:
            raise ValueError("Cannot post unbalanced journal draft")
        if draft.get("balanced") is not True:
            raise ValueError("Cannot post journal draft without balanced=True")
        stated_debits = _parse_journal_cents(draft.get("total_debits"), "draft.total_debits")
        stated_credits = _parse_journal_cents(draft.get("total_credits"), "draft.total_credits")
        if stated_debits != debit_cents or stated_credits != credit_cents:
            raise ValueError("Journal draft stated totals do not match line sums")
        receipt = _require_t2_approval(
            "bigcapital.post_journal_entry", approval, draft=draft, approval_store=self._approval_store
        )
        return {
            "status": "approved_staged",
            "description": draft["description"],
            "total_debits": round(debit_cents / 100.0, 2),
            "total_credits": round(credit_cents / 100.0, 2),
            "approval": receipt,
        }


class PostizAdapter:
    """Loopback-only Postiz adapter (http://127.0.0.1:4007), T2-gated, NEVER touches MOM-Postiz WSL."""

    WSL_FORBIDDEN = True
    ALLOWED_BASE_URL = POSTIZ_BASE_URL

    def __init__(self, base_url: str = POSTIZ_BASE_URL, *, approval_store: Any = None):
        self._validate_endpoint(base_url)
        self.base_url = base_url.rstrip("/")
        self._approval_store = (
            _validate_approval_store(approval_store, "postiz.write")
            if approval_store is not None
            else None
        )

    @classmethod
    def _validate_endpoint(cls, base_url: str) -> None:
        raw = str(base_url or "")
        if any(ch.isspace() or ord(ch) < 32 for ch in raw) or "?" in raw or "#" in raw or ";" in raw:
            raise PermissionError(
                f"PostizAdapter restricted strictly to http://127.0.0.1:4007, got {base_url!r}"
            )
        lower = raw.lower()
        if "wsl" in lower or "mom-postiz" in lower or "\\\\" in raw:
            raise PermissionError("PostizAdapter NEVER touches MOM-Postiz WSL or UNC paths")
        parsed = urllib.parse.urlparse(raw)
        if (
            parsed.scheme != "http"
            or parsed.hostname != "127.0.0.1"
            or parsed.port != 4007
            or parsed.username is not None
            or parsed.password is not None
            or parsed.path not in ("", "/")
            or parsed.params
            or parsed.query
            or parsed.fragment
        ):
            raise PermissionError(
                f"PostizAdapter restricted strictly to http://127.0.0.1:4007, got {base_url!r}"
            )

    def draft_post(self, channel: str, body: str, *, schedule_iso: str | None = None) -> dict[str, Any]:
        draft = {
            "status": "draft",
            "published": False,
            "base_url": self.base_url,
            "wsl_touched": False,
            "requires_t2_approval": True,
            "channel": str(channel),
            "body": str(body),
            "schedule_iso": schedule_iso,
        }
        draft["payload_sha256"] = _draft_payload_digest("postiz.write", draft)
        return draft

    def schedule_or_publish(
        self,
        draft: dict[str, Any],
        *,
        approval: dict[str, Any] | str | None = None,
    ) -> dict[str, Any]:
        if not isinstance(draft, Mapping):
            raise ValueError("post draft must be a mapping")
        channel = draft.get("channel")
        if not isinstance(channel, str) or not channel.strip():
            raise ValueError("post draft requires a non-empty channel")
        if "base_url" in draft:
            draft_url = draft.get("base_url")
            if not isinstance(draft_url, str) or draft_url.rstrip("/") != self.base_url:
                raise PermissionError(
                    f"post draft base_url {draft_url!r} does not match adapter base_url {self.base_url!r}"
                )
        receipt = _require_t2_approval(
            "postiz.write", approval, draft=draft, approval_store=self._approval_store
        )
        return {
            "status": "approved_staged",
            "base_url": self.base_url,
            "wsl_touched": False,
            "channel": channel,
            "schedule_iso": draft.get("schedule_iso"),
            "approval": receipt,
        }


class FreeProvidersRegistry:
    """P2-capped $0 free provider registry with hard monthly cap enforcement in code."""

    DATA_CLASS_MAX = "P2"
    PAID_SPEND_CAP_USD = 0.0

    def __init__(self, providers: dict[str, dict[str, Any]] | None = None):
        defaults: dict[str, dict[str, Any]] = {
            "openrouter_free": {"monthly_request_cap": 1000, "monthly_token_cap": 500_000, "cost_usd": 0.0},
            "groq_free": {"monthly_request_cap": 500, "monthly_token_cap": 250_000, "cost_usd": 0.0},
            "gemini_free_tier": {"monthly_request_cap": 1000, "monthly_token_cap": 500_000, "cost_usd": 0.0},
        }
        self._providers: dict[str, dict[str, Any]] = dict(defaults if providers is None else providers)
        for name, cfg in self._providers.items():
            if float(cfg.get("cost_usd", 0.0)) != 0.0:
                raise ValueError(f"FreeProvidersRegistry forbids paid provider {name!r}")
        self._usage: dict[str, dict[str, int]] = {}

    def _month_key(self, month: str | None = None) -> str:
        return month or datetime.now(timezone.utc).strftime("%Y-%m")

    def list_providers(self) -> list[dict[str, Any]]:
        return [
            {
                "provider": name,
                "data_class_max": self.DATA_CLASS_MAX,
                "monthly_request_cap": int(cfg["monthly_request_cap"]),
                "monthly_token_cap": int(cfg["monthly_token_cap"]),
                "cost_usd": 0.0,
            }
            for name, cfg in sorted(self._providers.items())
        ]

    def authorize_and_record(
        self,
        provider: str,
        *,
        data_class: str,
        estimated_tokens: int,
        requests: int = 1,
        month: str | None = None,
    ) -> dict[str, Any]:
        """Enforce P2-only data class and hard monthly request/token caps."""
        if str(data_class).upper() != "P2":
            raise DataClassPolicyError(
                f"FreeProvidersRegistry is strictly P2-capped; refused data_class={data_class!r}"
            )
        if provider not in self._providers:
            raise KeyError(f"Unknown free provider: {provider!r}")
        cfg = self._providers[provider]
        req_cap = int(cfg["monthly_request_cap"])
        tok_cap = int(cfg["monthly_token_cap"])
        key = f"{provider}:{self._month_key(month)}"
        used = self._usage.setdefault(key, {"requests": 0, "tokens": 0})
        next_req = used["requests"] + int(requests)
        next_tok = used["tokens"] + int(estimated_tokens)
        if next_req > req_cap:
            raise MonthlyCapExceededError(
                f"Provider {provider!r} monthly request cap exceeded ({next_req} > {req_cap})"
            )
        if next_tok > tok_cap:
            raise MonthlyCapExceededError(
                f"Provider {provider!r} monthly token cap exceeded ({next_tok} > {tok_cap})"
            )
        used["requests"] = next_req
        used["tokens"] = next_tok
        return {
            "authorized": True,
            "provider": provider,
            "data_class": "P2",
            "month": self._month_key(month),
            "requests_used": next_req,
            "requests_remaining": req_cap - next_req,
            "tokens_used": next_tok,
            "tokens_remaining": tok_cap - next_tok,
            "paid_spend_usd": 0.0,
        }


class Last30DaysResearchContract:
    """Zero-key 30-day recency research contract (P2-capped, $0 spend, offline verifiable)."""

    API_KEY_REQUIRED = False
    PAID_SPEND_USD = 0.0
    DATA_CLASS_MAX = "P2"
    WINDOW_DAYS = 30

    def build_query_contract(
        self,
        topic: str,
        *,
        reference_date: datetime | None = None,
        sources: list[str] | None = None,
        data_class: str = "P2",
    ) -> dict[str, Any]:
        if str(data_class).upper() != "P2":
            raise DataClassPolicyError(
                f"last30days contract is P2-only; refused data_class={data_class!r}"
            )
        clean_topic = str(topic or "").strip()
        if not clean_topic:
            raise ValueError("topic must be non-empty")
        now = reference_date or datetime.now(timezone.utc)
        if now.tzinfo is None:
            now = now.replace(tzinfo=timezone.utc)
        since = now - timedelta(days=self.WINDOW_DAYS)
        return {
            "contract": "last30days-v1",
            "topic": clean_topic,
            "api_key_required": self.API_KEY_REQUIRED,
            "paid_spend_usd": self.PAID_SPEND_USD,
            "data_class": "P2",
            "window_days": self.WINDOW_DAYS,
            "window_start_iso": since.isoformat(timespec="seconds"),
            "window_end_iso": now.isoformat(timespec="seconds"),
            "sources": list(sources or ["rss", "public_atom", "local_archive"]),
        }

    def validate_findings(
        self,
        contract: dict[str, Any],
        items: list[dict[str, Any]],
    ) -> dict[str, Any]:
        start_dt = datetime.fromisoformat(contract["window_start_iso"])
        end_dt = datetime.fromisoformat(contract["window_end_iso"])
        accepted: list[dict[str, Any]] = []
        rejected: list[dict[str, Any]] = []
        for item in items:
            pub_raw = str(item.get("published_iso") or "")
            url = str(item.get("url") or "").strip()
            title = str(item.get("title") or "").strip()
            if not pub_raw or not url or not title:
                rejected.append({"item": item, "reason": "missing_required_citation_fields"})
                continue
            try:
                pub_dt = datetime.fromisoformat(pub_raw)
                if pub_dt.tzinfo is None:
                    pub_dt = pub_dt.replace(tzinfo=timezone.utc)
            except ValueError:
                rejected.append({"item": item, "reason": "invalid_published_iso"})
                continue
            if not (start_dt <= pub_dt <= end_dt):
                rejected.append({"item": item, "reason": "outside_30_day_window"})
                continue
            accepted.append({
                "title": title,
                "url": url,
                "published_iso": pub_dt.isoformat(timespec="seconds"),
                "summary": str(item.get("summary") or ""),
            })
        return {
            "contract": contract["contract"],
            "topic": contract["topic"],
            "accepted_count": len(accepted),
            "rejected_count": len(rejected),
            "accepted": accepted,
            "rejected": rejected,
            "api_key_required": False,
            "paid_spend_usd": 0.0,
        }


__all__ = [
    "ANTHROPIC_SKILLS_ROOT",
    "ARTIFACT_SERVER_COMMIT",
    "ARTIFACT_SERVER_ROOT",
    "ApprovalRequiredError",
    "BIGCAPITAL_ROOT",
    "BigCapitalAdapter",
    "CHARTER_SECTION",
    "CODE_REVIEW_GRAPH_COMMIT",
    "CODE_REVIEW_GRAPH_ROOT",
    "CodeReviewGraphAdapter",
    "DATA_CLASS_MAX",
    "DataClassPolicyError",
    "FreeProvidersRegistry",
    "GRAPHIFY_COMMIT",
    "GRAPHIFY_ROOT",
    "GraphifyAdapter",
    "HANDSFREE_LEVEL",
    "Last30DaysResearchContract",
    "MonthlyCapExceededError",
    "POSTIZ_BASE_URL",
    "PostizAdapter",
    "REGISTRY_ENTRY",
    "TransactionalPatchEngine",
    "ArtifactServerAdapter",
    "analyze_python_ast",
    "analyze_workspace_call_graph",
    "confined_search",
    "load_anthropic_skill",
    "load_anthropic_skills",
    "trace_and_scrub",
]
