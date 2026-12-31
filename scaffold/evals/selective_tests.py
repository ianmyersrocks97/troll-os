"""Affected-test selector powered by local code-review-graph + deterministic AST/JS import fallback.

Phase 1 (#5 + #1) Charter & Reforge Gate invariants:
- Selective tests provide EARLY FEEDBACK ONLY (`is_early_feedback_only=True`).
- The full test suite ALWAYS remains the acceptance gate (`full_suite_required=True`).
- Changes touching immutable governance zones (`scaffold/v4_governance/`, `evals/`,
  `pins.yaml`, `reforge_gate.py`, `decisions/`, `egress.py`, `firewall.py`, etc.) are
  flagged as `human_review_required=True` and MUST NEVER bypass user-signed R3 grants.
"""
from __future__ import annotations

import ast
import os
import re
import sqlite3
from collections import deque
from pathlib import Path
from typing import Any, Iterable

HANDSFREE_LEVEL = "H0"
DATA_CLASS_MAX = "P0"

_IGNORE_DIRS = frozenset({
    ".git", "node_modules", "__pycache__", ".pytest_cache", ".venv", "venv", "dist", "build", "runtime",
})

_JS_IMPORT_RE = re.compile(
    r"""(?:import\s+(?:[^'"]+\s+from\s+)?|export\s+[^'"]+\s+from\s+|require\s*\()\s*['"]([^'"]+)['"]"""
)


def _norm_rel(path: str | Path, repo_root: Path) -> str:
    p = Path(path)
    if p.is_absolute():
        try:
            rel = p.resolve().relative_to(repo_root.resolve())
        except ValueError:
            rel = p
    else:
        rel = p
    out = str(rel).replace("\\", "/")
    while out.startswith("./"):
        out = out[2:]
    return out


def is_immutable_zone_path(rel_path: str) -> bool:
    """Delegate directly to canonical `reforge_gate.is_forbidden_path` (no copied/drifting list)."""
    from scaffold.v4_governance.reforge_gate import is_forbidden_path

    norm = str(rel_path or "").replace("\\", "/")
    while norm.startswith("./"):
        norm = norm[2:]
    return bool(is_forbidden_path(norm))


def is_test_file(rel_path: str) -> bool:
    name = Path(rel_path).name.lower()
    if name.endswith(".py"):
        return name.startswith("test_") or name.endswith("_test.py")
    if any(name.endswith(ext) for ext in (".test.js", ".spec.js", ".test.mjs", ".test.ts", ".spec.ts")):
        return True
    return False


def _query_code_review_graph(repo_root: Path, changed_rel: list[str]) -> set[str] | None:
    """Query local `.code-review-graph/graph.db` read-only if present; return None if unavailable."""
    db_path = repo_root / ".code-review-graph" / "graph.db"
    if not db_path.is_file():
        return None
    try:
        conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True, timeout=2.0)
        try:
            cur = conn.cursor()
            tables = {r[0] for r in cur.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
            if not {"nodes", "edges"}.issubset(tables):
                return None
            # Find node qualified_names/file_paths matching changed files and traverse incoming IMPORTS_FROM/CALLS edges.
            placeholders = ",".join("?" for _ in changed_rel)
            if not placeholders:
                return set()
            rows = cur.execute(
                f"SELECT qualified_name, file_path FROM nodes WHERE file_path IN ({placeholders})",
                changed_rel,
            ).fetchall()
            frontier = {r[0] for r in rows if r[0]}
            seen = set(frontier)
            hit_files: set[str] = set()
            for _ in range(3):
                if not frontier:
                    break
                ph = ",".join("?" for _ in frontier)
                edge_rows = cur.execute(
                    f"SELECT source_qualified FROM edges WHERE target_qualified IN ({ph})",
                    list(frontier),
                ).fetchall()
                nxt = {r[0] for r in edge_rows if r[0] and r[0] not in seen}
                if not nxt:
                    break
                seen |= nxt
                nph = ",".join("?" for _ in nxt)
                file_rows = cur.execute(
                    f"SELECT DISTINCT file_path FROM nodes WHERE qualified_name IN ({nph})",
                    list(nxt),
                ).fetchall()
                for (fp,) in file_rows:
                    if fp:
                        norm = _norm_rel(fp, repo_root)
                        if is_test_file(norm):
                            hit_files.add(norm)
                frontier = nxt
            return hit_files
        finally:
            conn.close()
    except sqlite3.Error:
        return None


def _python_module_name(rel_path: str) -> str:
    p = rel_path[:-3] if rel_path.endswith(".py") else rel_path
    if p.endswith("/__init__"):
        p = p[: -len("/__init__")]
    return p.replace("/", ".")


def _extract_python_imports(path: Path, rel_path: str) -> set[str]:
    """Return dotted module targets imported by `path` (best-effort static AST)."""
    try:
        src = path.read_text(encoding="utf-8", errors="replace")
        tree = ast.parse(src, filename=rel_path)
    except (OSError, SyntaxError):
        return set()

    pkg_parts = _python_module_name(rel_path).split(".")
    if not rel_path.endswith("/__init__.py"):
        pkg_parts = pkg_parts[:-1]

    targets: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                targets.add(alias.name)
        elif isinstance(node, ast.ImportFrom):
            mod = node.module or ""
            if node.level > 0:
                base = pkg_parts[: max(0, len(pkg_parts) - (node.level - 1))]
                full = ".".join([*base, *([mod] if mod else [])])
                if full:
                    targets.add(full)
                for alias in node.names:
                    if alias.name != "*":
                        targets.add(f"{full}.{alias.name}" if full else alias.name)
            elif mod:
                targets.add(mod)
                for alias in node.names:
                    if alias.name != "*":
                        targets.add(f"{mod}.{alias.name}")
    return targets


def _extract_js_imports(path: Path, rel_path: str, repo_root: Path) -> set[str]:
    try:
        src = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return set()
    parent = (repo_root / rel_path).parent
    targets: set[str] = set()
    for m in _JS_IMPORT_RE.finditer(src):
        spec = m.group(1)
        if not spec.startswith("."):
            continue
        cand = (parent / spec).resolve()
        for ext in ("", ".js", ".mjs", ".ts", ".tsx", "/index.js", "/index.ts"):
            probe = Path(str(cand) + ext)
            if probe.is_file():
                targets.add(_norm_rel(probe, repo_root))
                break
    return targets


def _build_reverse_import_graph(repo_root: Path, scan_subdirs: Iterable[str] | None = None) -> tuple[dict[str, set[str]], list[str]]:
    """Build reverse dependency map `{imported_rel_path: {importer_rel_path, ...}}` and list all test files."""
    roots = [repo_root / sub for sub in scan_subdirs] if scan_subdirs else [repo_root]
    py_mod_to_file: dict[str, str] = {}
    py_files: list[tuple[Path, str]] = []
    js_files: list[tuple[Path, str]] = []
    all_tests: list[str] = []

    for r in roots:
        if not r.exists():
            continue
        for dirpath, dirnames, filenames in os.walk(r):
            dirnames[:] = [d for d in dirnames if d not in _IGNORE_DIRS]
            for fn in filenames:
                fp = Path(dirpath) / fn
                ext = fp.suffix.lower()
                if ext not in (".py", ".js", ".mjs", ".ts", ".tsx"):
                    continue
                rel = _norm_rel(fp, repo_root)
                if is_test_file(rel):
                    all_tests.append(rel)
                if ext == ".py":
                    py_files.append((fp, rel))
                    py_mod_to_file[_python_module_name(rel)] = rel
                else:
                    js_files.append((fp, rel))

    rev: dict[str, set[str]] = {}
    for fp, rel in py_files:
        for mod in _extract_python_imports(fp, rel):
            target = py_mod_to_file.get(mod)
            if not target and "." in mod:
                target = py_mod_to_file.get(mod.rsplit(".", 1)[0])
            if target and target != rel:
                rev.setdefault(target, set()).add(rel)

    for fp, rel in js_files:
        for target in _extract_js_imports(fp, rel, repo_root):
            if target != rel:
                rev.setdefault(target, set()).add(rel)

    return rev, sorted(set(all_tests))


def select_affected_tests(
    changed_files: Iterable[str | Path],
    *,
    repo_root: Path,
    scan_subdirs: Iterable[str] | None = None,
    max_depth: int = 3,
    use_code_review_graph: bool = True,
) -> dict[str, Any]:
    """Map changed files to affected tests for fast early feedback without bypassing full-suite/R3 gates."""
    repo_root = Path(repo_root).resolve()
    changed_rel = sorted({_norm_rel(p, repo_root) for p in changed_files if str(p).strip()})
    immutable_hits = [p for p in changed_rel if is_immutable_zone_path(p)]

    reasons: dict[str, str] = {}
    selected: set[str] = set()
    backend = "ast_import_graph"

    # 1. Directly changed test files are always selected.
    for rel in changed_rel:
        if is_test_file(rel):
            selected.add(rel)
            reasons[rel] = "changed_directly"

    # 2. Optional code-review-graph SQLite index acceleration.
    if use_code_review_graph and changed_rel:
        crg_hits = _query_code_review_graph(repo_root, changed_rel)
        if crg_hits is not None:
            backend = "code_review_graph+ast_fallback"
            for t in crg_hits:
                selected.add(t)
                reasons.setdefault(t, "code_review_graph_impact")

    # 3. Deterministic Python AST + JS ES-import reverse graph BFS + sibling test naming convention.
    rev, all_tests = _build_reverse_import_graph(repo_root, scan_subdirs=scan_subdirs)
    q: deque[tuple[str, int]] = deque((rel, 0) for rel in changed_rel)
    visited = set(changed_rel)
    while q:
        cur, depth = q.popleft()
        if depth >= max_depth:
            continue
        for importer in rev.get(cur, ()):
            if is_test_file(importer):
                selected.add(importer)
                reasons.setdefault(importer, f"imports:{cur}")
            if importer not in visited:
                visited.add(importer)
                q.append((importer, depth + 1))

    # Naming convention fallback: foo.py -> test_foo.py / test_*foo*.py in same directory
    for rel in changed_rel:
        p = Path(rel)
        stem = p.stem.lower()
        parent = str(p.parent).replace("\\", "/")
        for t in all_tests:
            tp = Path(t)
            tparent = str(tp.parent).replace("\\", "/")
            if tparent == parent and stem and stem in tp.stem.lower():
                selected.add(t)
                reasons.setdefault(t, f"sibling_convention:{rel}")

    ordered = sorted(selected)
    py_tests = [t for t in ordered if t.endswith(".py")]
    js_tests = [t for t in ordered if not t.endswith(".py")]

    return {
        "changed_files": changed_rel,
        "selected_tests": ordered,
        "python_tests": py_tests,
        "js_tests": js_tests,
        "backend": backend,
        "reasons": reasons,
        "immutable_zone_touches": immutable_hits,
        "human_review_required": bool(immutable_hits),
        # Hard Charter / Reforge Gate invariants (NEVER weakened):
        "is_early_feedback_only": True,
        "full_suite_required": True,
        "r3_grant_required": True,
    }
