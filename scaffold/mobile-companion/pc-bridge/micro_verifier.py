"""Slot 2 Deterministic Micro-Verifier Evaluator (Safe AST math + Python syntax audit, zero eval)."""
from __future__ import annotations

import ast
from dataclasses import dataclass
import operator
import re
from typing import Any

_EQ_RE = re.compile(r"([(\s]*-?\d+(?:\.\d+)?[)\s]*(?:[+\-*/][(\s]*-?\d+(?:\.\d+)?[)\s]*)+)\s*=\s*(-?\d+(?:\.\d+)?)")
_PY_BLOCK_RE = re.compile(r"```(?:python|py)\n([\s\S]*?)```", re.IGNORECASE)

_BIN_OPS = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
}
_UNARY_OPS = {
    ast.UAdd: operator.pos,
    ast.USub: operator.neg,
}


@dataclass(frozen=True)
class AuditFinding:
    kind: str
    detail: str


def safe_eval_arithmetic(expr: str) -> float | None:
    try:
        tree = ast.parse(expr.strip(), mode="eval")
    except SyntaxError:
        return None

    def _visit(node: ast.AST) -> float:
        if isinstance(node, ast.Expression):
            return _visit(node.body)
        if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)) and not isinstance(node.value, bool):
            return float(node.value)
        if isinstance(node, ast.UnaryOp) and type(node.op) in _UNARY_OPS:
            return float(_UNARY_OPS[type(node.op)](_visit(node.operand)))
        if isinstance(node, ast.BinOp) and type(node.op) in _BIN_OPS:
            lhs = _visit(node.left)
            rhs = _visit(node.right)
            if isinstance(node.op, ast.Div) and rhs == 0:
                raise ZeroDivisionError()
            return float(_BIN_OPS[type(node.op)](lhs, rhs))
        raise ValueError("Unsupported AST node")

    try:
        return _visit(tree)
    except ValueError:
        return None


def audit_slot1_output(text: str) -> list[AuditFinding]:
    findings: list[AuditFinding] = []
    for match in _EQ_RE.finditer(text):
        # Skip expressions preceded by '^' (e.g. "2^3 + 1 = 9") so exponentiation isn't misread as "3 + 1 = 9"
        if match.start() > 0 and text[match.start() - 1] == "^":
            continue
        lhs, rhs_raw = match.group(1), match.group(2)
        claimed = float(rhs_raw)
        # Allow decimal-rounding tolerance matching the claimed decimal precision (e.g. 10 / 3 = 3.33 -> tol 0.0055)
        decimals = len(rhs_raw.split(".")[1]) if "." in rhs_raw else 0
        tol = max(1e-6, 0.55 * (10.0 ** -decimals)) if decimals > 0 else 1e-6
        try:
            actual = safe_eval_arithmetic(lhs)
        except ZeroDivisionError:
            findings.append(AuditFinding("division_by_zero", f"Expression '{lhs}' divides by zero"))
            continue
        if actual is not None and abs(actual - claimed) > tol:
            findings.append(
                AuditFinding("math_mismatch", f"Claimed {lhs} = {claimed}, actual is {actual}")
            )

    for block in _PY_BLOCK_RE.finditer(text):
        code = block.group(1)
        try:
            ast.parse(code)
        except SyntaxError as exc:
            findings.append(AuditFinding("python_syntax_error", f"SyntaxError at line {exc.lineno}: {exc.msg}"))

    return findings


def verify_and_summarize(text: str, specialist_verdict: dict[str, Any] | None = None) -> dict[str, Any]:
    findings = audit_slot1_output(text)
    spec_ok = True if specialist_verdict is None else bool(specialist_verdict.get("passed", False))
    passed = len(findings) == 0 and spec_ok
    return {
        "passed": passed,
        "deterministic_findings": [{"kind": f.kind, "detail": f.detail} for f in findings],
        "corrected_output": None if passed else (specialist_verdict or {}).get("corrected_output"),
    }
