"""Lean-Code Refactor Rules & Repo Context Compression Harness (Phase 3 #11 nanolize).

Analyzes Python modules offline for structural bloat (unused imports, oversized functions,
deep control-flow nesting, oversized files) and produces ultra-compact signature skeletons
(`compress_python_skeleton`) to maximize local LLM context efficiency.
"""
from __future__ import annotations

import ast
import os
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from scaffold.harmonia.secret_scan import DEFAULT_IGNORE_DIRS

HANDSFREE_LEVEL = "H0"
DATA_CLASS_MAX = "P0"


@dataclass(frozen=True)
class LeanFinding:
    rule_id: str
    path: str
    line: int
    symbol: str
    detail: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _max_nesting_depth(node: ast.AST, current: int = 0) -> int:
    nested_types = (ast.If, ast.For, ast.AsyncFor, ast.While, ast.With, ast.AsyncWith, ast.Try, ast.Match)
    best = current
    for child in ast.iter_child_nodes(node):
        nxt = current + 1 if isinstance(child, nested_types) else current
        best = max(best, _max_nesting_depth(child, nxt))
    return best


def analyze_python_file(
    path: Path,
    *,
    root: Path | None = None,
    max_func_lines: int = 80,
    max_nesting: int = 4,
    max_file_lines: int = 500,
) -> dict[str, Any]:
    """Run nanolize lean-code rules against a single Python source file."""
    rel = os.path.relpath(path, root).replace("\\", "/") if root else str(path)
    src = path.read_text(encoding="utf-8", errors="replace")
    lines = src.splitlines()
    findings: list[LeanFinding] = []

    if len(lines) > max_file_lines:
        findings.append(LeanFinding("NANO-LARGE-FILE", rel, 1, path.name, f"file has {len(lines)} lines (> {max_file_lines})"))

    try:
        tree = ast.parse(src, filename=rel)
    except SyntaxError:
        return {"path": rel, "lines": len(lines), "finding_count": len(findings), "findings": [f.to_dict() for f in findings]}

    # Track imported local aliases vs referenced Name ids
    imported: dict[str, int] = {}
    used_names: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                local = alias.asname or alias.name.split(".")[0]
                if not local.startswith("_"):
                    imported.setdefault(local, node.lineno)
        elif isinstance(node, ast.ImportFrom):
            if node.module == "__future__":
                continue
            for alias in node.names:
                if alias.name == "*":
                    continue
                local = alias.asname or alias.name
                if not local.startswith("_"):
                    imported.setdefault(local, node.lineno)
        elif isinstance(node, ast.Name):
            used_names.add(node.id)
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            end_ln = getattr(node, "end_lineno", node.lineno) or node.lineno
            flen = end_ln - node.lineno + 1
            if flen > max_func_lines:
                findings.append(LeanFinding(
                    "NANO-LONG-FUNC",
                    rel,
                    node.lineno,
                    node.name,
                    f"function spans {flen} lines (> {max_func_lines}); consider splitting",
                ))
            depth = _max_nesting_depth(node, 0)
            if depth > max_nesting:
                findings.append(LeanFinding(
                    "NANO-DEEP-NESTING",
                    rel,
                    node.lineno,
                    node.name,
                    f"nesting depth {depth} (> {max_nesting}); flatten with guard clauses",
                ))

    for sym, lineno in sorted(imported.items(), key=lambda kv: kv[1]):
        if sym not in used_names:
            line_txt = lines[lineno - 1] if 1 <= lineno <= len(lines) else ""
            if "noqa" not in line_txt:
                findings.append(LeanFinding("NANO-UNUSED-IMPORT", rel, lineno, sym, f"imported '{sym}' appears unused"))

    return {
        "path": rel,
        "lines": len(lines),
        "finding_count": len(findings),
        "findings": [f.to_dict() for f in findings],
    }


def compress_python_skeleton(src: str) -> dict[str, Any]:
    """Compress Python source into a signature+docstring skeleton for tight local LLM context."""
    tree = ast.parse(src)
    out: list[str] = []
    mod_doc = ast.get_docstring(tree)
    if mod_doc:
        out.append(f'"""{mod_doc.splitlines()[0][:120]}"""')

    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            prefix = "async def" if isinstance(node, ast.AsyncFunctionDef) else "def"
            args = ast.unparse(node.args)
            ret = f" -> {ast.unparse(node.returns)}" if node.returns else ""
            out.append(f"{prefix} {node.name}({args}){ret}: ...")
        elif isinstance(node, ast.ClassDef):
            bases = ", ".join(ast.unparse(b) for b in node.bases)
            hdr = f"class {node.name}({bases}):" if bases else f"class {node.name}:"
            out.append(hdr)
            for item in node.body:
                if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    prefix = "async def" if isinstance(item, ast.AsyncFunctionDef) else "def"
                    args = ast.unparse(item.args)
                    ret = f" -> {ast.unparse(item.returns)}" if item.returns else ""
                    out.append(f"    {prefix} {item.name}({args}){ret}: ...")

    skeleton = "\n".join(out) + ("\n" if out else "")
    orig_chars = max(1, len(src))
    comp_chars = len(skeleton)
    return {
        "skeleton": skeleton,
        "original_chars": len(src),
        "compressed_chars": comp_chars,
        "compression_ratio": round(1.0 - (comp_chars / orig_chars), 4),
    }


def audit_repo_leanness(root: Path, *, max_files: int = 1000) -> dict[str, Any]:
    """Scan a directory tree for nanolize bloat metrics."""
    root = Path(root)
    scanned = 0
    total_lines = 0
    findings: list[dict[str, Any]] = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(d for d in dirnames if d not in DEFAULT_IGNORE_DIRS)
        for fn in sorted(filenames):
            if not fn.endswith(".py"):
                continue
            if scanned >= max_files:
                break
            scanned += 1
            rep = analyze_python_file(Path(dirpath) / fn, root=root)
            total_lines += rep["lines"]
            findings.extend(rep["findings"])
    return {
        "root": str(root),
        "scanned_files": scanned,
        "total_lines": total_lines,
        "finding_count": len(findings),
        "findings": findings,
    }
