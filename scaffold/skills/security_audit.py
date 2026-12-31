"""Isolated local static security-audit skill for Troll OS / HIVE (Phase 1 #6).

MIT-inspired clean-room implementation (inspired by Cloudflare `security-audit-skill`
patterns) that runs 100% offline with zero network calls and combines:
1. Offline secret detection via `scaffold.harmonia.secret_scan`.
2. Python static checks: `shell=True`, `os.system`, bare `eval`/`exec`, unsafe `pickle`/`yaml.load`,
   non-loopback `0.0.0.0` binds, and FastAPI mutating routes missing `guard_mutating`.
3. JS/TS static checks: `innerHTML`/`outerHTML`/`document.write` XSS sinks and `eval`/`new Function`.
"""
from __future__ import annotations

import ast
import os
import re
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from scaffold.harmonia.secret_scan import DEFAULT_IGNORE_DIRS, scan_text

HANDSFREE_LEVEL = "H0"
DATA_CLASS_MAX = "P0"

_CODE_EXTS = frozenset({".py", ".js", ".mjs", ".cjs", ".ts", ".tsx", ".jsx"})
_JS_EXTS = frozenset({".js", ".mjs", ".cjs", ".ts", ".tsx", ".jsx"})

_JS_XSS_RE = re.compile(r"(?:\.innerHTML\s*=|\.outerHTML\s*=|\bdocument\.write\s*\()")
_JS_EVAL_RE = re.compile(r"(?:\beval\s*\(|\bnew\s+Function\s*\()")
_BIND_ALL_RE = re.compile(r"""["']0\.0\.0\.0["']""")
_MUTATING_DECORATORS = frozenset({"post", "put", "delete", "patch"})


@dataclass(frozen=True)
class AuditFinding:
    rule_id: str
    severity: str
    path: str
    line: int
    message: str
    remediation: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _audit_python_ast(text: str, rel_path: str) -> list[AuditFinding]:
    findings: list[AuditFinding] = []
    try:
        tree = ast.parse(text, filename=rel_path)
    except SyntaxError as exc:
        findings.append(AuditFinding(
            rule_id="PY-SYNTAX-ERROR",
            severity="high",
            path=rel_path,
            line=exc.lineno or 1,
            message=f"Python file failed AST parse ({exc.msg}); static security checks could not verify it",
            remediation="Fix Python syntax error so static security checks can inspect the file.",
        ))
        return findings

    lines = text.splitlines()

    def _ignored(lineno: int) -> bool:
        if 1 <= lineno <= len(lines):
            ln = lines[lineno - 1]
            return "security-audit: ignore" in ln or "noqa: S" in ln
        return False

    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            lineno = getattr(node, "lineno", 1)
            if _ignored(lineno):
                continue
            func = node.func
            # bare eval(...) / exec(...)
            if isinstance(func, ast.Name) and func.id in ("eval", "exec"):
                findings.append(AuditFinding(
                    rule_id="PY-DYNAMIC-EXEC",
                    severity="high",
                    path=rel_path,
                    line=lineno,
                    message=f"Bare {func.id}() call detected",
                    remediation="Replace dynamic code execution with ast.literal_eval or an explicit allowlist dispatch.",
                ))
            # os.system(...) / pickle.loads(...) / yaml.load(...) without SafeLoader
            if isinstance(func, ast.Attribute):
                attr = func.attr
                owner = func.value.id if isinstance(func.value, ast.Name) else ""
                if owner == "os" and attr == "system":
                    findings.append(AuditFinding(
                        rule_id="PY-SUBPROCESS-SHELL",
                        severity="high",
                        path=rel_path,
                        line=lineno,
                        message="os.system() invokes a shell and risks command injection",
                        remediation="Use subprocess.run([...], shell=False) with an argv list.",
                    ))
                if owner == "pickle" and attr in ("load", "loads"):
                    findings.append(AuditFinding(
                        rule_id="PY-UNSAFE-DESER",
                        severity="high",
                        path=rel_path,
                        line=lineno,
                        message=f"pickle.{attr}() can execute arbitrary code on untrusted input",
                        remediation="Use JSON or a schema-validated format instead of pickle.",
                    ))
                if owner == "yaml" and attr == "load":
                    has_safe_loader = any(
                        kw.arg == "Loader" and isinstance(kw.value, ast.Attribute) and "Safe" in kw.value.attr
                        for kw in node.keywords
                    )
                    if not has_safe_loader:
                        findings.append(AuditFinding(
                            rule_id="PY-UNSAFE-DESER",
                            severity="high",
                            path=rel_path,
                            line=lineno,
                            message="yaml.load() without SafeLoader",
                            remediation="Use yaml.safe_load() instead.",
                        ))
            # subprocess.*(..., shell=True)
            for kw in node.keywords:
                if kw.arg == "shell" and isinstance(kw.value, ast.Constant) and kw.value.value is True:
                    findings.append(AuditFinding(
                        rule_id="PY-SUBPROCESS-SHELL",
                        severity="high",
                        path=rel_path,
                        line=lineno,
                        message="Subprocess invoked with shell=True",
                        remediation="Pass an explicit argv list with shell=False.",
                    ))

        # FastAPI mutating routes missing guard_mutating(...)
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            lineno = getattr(node, "lineno", 1)
            if _ignored(lineno):
                continue
            is_mutating_route = False
            for dec in node.decorator_list:
                if isinstance(dec, ast.Call) and isinstance(dec.func, ast.Attribute):
                    if dec.func.attr.lower() in _MUTATING_DECORATORS:
                        is_mutating_route = True
                        break
            if is_mutating_route:
                called_names: set[str] = set()
                for sub in ast.walk(node):
                    if isinstance(sub, ast.Call):
                        if isinstance(sub.func, ast.Name):
                            called_names.add(sub.func.id)
                        elif isinstance(sub.func, ast.Attribute):
                            called_names.add(sub.func.attr)
                if not (called_names & {"guard_mutating", "require_auth", "verify_token", "guard_admin"}):
                    findings.append(AuditFinding(
                        rule_id="PY-ROUTE-NO-GUARD",
                        severity="high",
                        path=rel_path,
                        line=lineno,
                        message=f"Mutating route '{node.name}' does not call guard_mutating/auth check",
                        remediation="Call guard_mutating(request, ctx) at the start of every mutating endpoint.",
                    ))

    # Non-loopback bind check (Charter P0 loopback-only default)
    for lineno, line in enumerate(lines, start=1):
        if _ignored(lineno):
            continue
        if _BIND_ALL_RE.search(line) and any(tok in line.lower() for tok in ("host", "bind", "listen", "uvicorn", "serve")):
            findings.append(AuditFinding(
                rule_id="PY-UNBOUND-BIND",
                severity="medium",
                path=rel_path,
                line=lineno,
                message="Service binds to 0.0.0.0 instead of loopback 127.0.0.1",
                remediation="Bind local HIVE services strictly to 127.0.0.1 (Charter P0).",
            ))

    return findings


def _audit_js_text(text: str, rel_path: str) -> list[AuditFinding]:
    findings: list[AuditFinding] = []
    for lineno, line in enumerate(text.splitlines(), start=1):
        if "security-audit: ignore" in line:
            continue
        if _JS_XSS_RE.search(line):
            findings.append(AuditFinding(
                rule_id="JS-XSS-SINK",
                severity="medium",
                path=rel_path,
                line=lineno,
                message="DOM HTML injection sink (innerHTML/outerHTML/document.write)",
                remediation="Prefer textContent or sanitized DOM node construction.",
            ))
        if _JS_EVAL_RE.search(line):
            findings.append(AuditFinding(
                rule_id="JS-EVAL-SINK",
                severity="high",
                path=rel_path,
                line=lineno,
                message="Dynamic JS execution via eval() or new Function()",
                remediation="Replace dynamic evaluation with structured data parsing.",
            ))
    return findings


def audit_file(path: Path, *, root: Path | None = None) -> list[AuditFinding]:
    """Run offline secret scan + static security checks against a single source file."""
    if not path.is_file() or path.is_symlink():
        return []
    rel = os.path.relpath(path, root).replace("\\", "/") if root else str(path)
    try:
        raw = path.read_bytes()
    except OSError:
        return []
    if b"\x00" in raw[:8192]:
        return []
    text = raw.decode("utf-8", errors="replace")

    findings: list[AuditFinding] = []
    for sec in scan_text(text, source=rel):
        findings.append(AuditFinding(
            rule_id=f"SECRET-{sec.rule_id}",
            severity=sec.severity,
            path=rel,
            line=sec.line,
            message=f"Potential embedded secret ({sec.rule_id}): {sec.redacted_match}",
            remediation="Remove hardcoded secret and load from 0600 secret mount or vault.",
        ))

    ext = path.suffix.lower()
    if ext == ".py":
        findings.extend(_audit_python_ast(text, rel))
    elif ext in _JS_EXTS:
        findings.extend(_audit_js_text(text, rel))
    return findings


def audit_directory(
    root: Path,
    *,
    ignore_dirs: frozenset[str] = DEFAULT_IGNORE_DIRS,
    max_files: int = 3000,
) -> dict[str, Any]:
    """Audit a directory tree offline and return structured findings + severity counts."""
    root = Path(root)
    scanned = 0
    all_findings: list[dict[str, Any]] = []
    by_sev = {"critical": 0, "high": 0, "medium": 0, "low": 0}
    truncated = False

    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(d for d in dirnames if d not in ignore_dirs)
        for fname in sorted(filenames):
            fpath = Path(dirpath) / fname
            if fpath.suffix.lower() not in _CODE_EXTS:
                continue
            if scanned >= max_files:
                truncated = True
                break
            scanned += 1
            for f in audit_file(fpath, root=root):
                all_findings.append(f.to_dict())
                by_sev[f.severity] = by_sev.get(f.severity, 0) + 1
        if truncated:
            break

    blocking = by_sev["critical"] + by_sev["high"]
    return {
        "ok": blocking == 0 and not truncated,
        "root": str(root),
        "scanned_files": scanned,
        "truncated": truncated,
        "summary_by_severity": by_sev,
        "finding_count": len(all_findings),
        "findings": all_findings,
    }


def format_markdown_report(report: dict[str, Any]) -> str:
    """Format an audit_directory() report into concise Markdown (never exposing raw secrets)."""
    sev = report["summary_by_severity"]
    lines = [
        f"# Offline Security Audit Report (`{report['root']}`)",
        f"- **Status:** {'PASS (0 critical/high)' if report['ok'] else 'FINDINGS REQUIRE REVIEW'}",
        f"- **Scanned files:** {report['scanned_files']} | **Critical:** {sev.get('critical', 0)} | **High:** {sev.get('high', 0)} | **Medium:** {sev.get('medium', 0)}",
        "",
    ]
    if not report["findings"]:
        lines.append("No findings detected.")
    else:
        lines.append("| Severity | Rule | Location | Message |")
        lines.append("|---|---|---|---|")
        for f in report["findings"][:50]:
            lines.append(f"| {f['severity']} | `{f['rule_id']}` | `{f['path']}:{f['line']}` | {f['message']} |")
    return "\n".join(lines) + "\n"
