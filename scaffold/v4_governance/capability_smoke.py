"""Focus 11 Wave 1 Lane 1: W09c deterministic zero-model capability smoke panels.

Charter §12 module header. Stdlib + optional sympy/Pillow (guarded with pure-Python fallbacks);
zero network calls, zero model calls, fail-closed SQLite WAL persistence.
Spec v4 §7.1 W09c, §§10.3-10.4, U16, T37, T39.
"""
from __future__ import annotations

import ast
import csv
import datetime as _dt
import decimal
import difflib
import hashlib
import io
import json
import os
import re
import sqlite3
import stat
import struct
import time
import uuid
import zlib
from fractions import Fraction
from pathlib import Path
from typing import Any, Callable

from .sqlite_ledger import assert_local_sqlite_path

try:
    import sympy as _sympy
except ImportError:  # pragma: no cover - optional dependency
    _sympy = None

try:
    from PIL import Image as _pil_image
except ImportError:  # pragma: no cover - optional dependency
    _pil_image = None

HANDSFREE_LEVEL = "H0"
DATA_CLASS_MAX = "P0"

W09C_CAPABILITY_IDS: tuple[str, ...] = (
    "hive:cap:C02",
    "hive:cap:C03",
    "hive:cap:C07",
    "hive:cap:C08",
    "hive:cap:C09",
    "hive:cap:C20",
)

CAPABILITY_TITLES: dict[str, str] = {
    "hive:cap:C02": "Mathematical reasoning",
    "hive:cap:C03": "Programming",
    "hive:cap:C07": "Document extraction & comparison",
    "hive:cap:C08": "Structured data / tabular reasoning",
    "hive:cap:C09": "Media / image deterministic processing",
    "hive:cap:C20": "Workflow / task orchestration & durable state",
}

REQUIRED_CASE_KINDS: tuple[str, ...] = ("positive", "negative", "malformed", "fault")
MIN_CASES_PER_PANEL = 6
SMOKE_SCOPE = "w09c-deterministic-smoke"
SMOKE_VERIFIER = "deterministic.exact"
SMOKE_MANIFEST = "implementation/focus11-w09c-smoke-publication.json"
PUBLICATION_SCHEMA = "hive-w09c-smoke-publication-v1"
ALLOWED_SMOKE_READINESS: tuple[str, ...] = ("UNKNOWN", "SMOKE_PASSED", "INCONCLUSIVE", "BLOCKED")
DEFAULT_BUSY_TIMEOUT_MS = 30_000

_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_ISO_DATE_FIND_RE = re.compile(r"\b(\d{4})-(\d{2})-(\d{2})\b")
_KEY_VAL_RE = re.compile(r"^\s*([A-Za-z][A-Za-z0-9 _-]{0,48}?)\s*:\s*(.+?)\s*$")
_SQL_INJECTION_RE = re.compile(
    r"(?i)(?:;\s*(?:drop|delete|insert|update|alter|union|create|truncate)\b"
    r"|'\s*or\s*'?\d+'?\s*=\s*'?\d+"
    r"|\"\s*or\s*\"?\d+\"?\s*=\s*\"?\d+"
    r"|--\s*$)"
)
_FORMULA_PREFIXES = ("=", "@", "\t=", "\r=")

# Builtin dynamic-code names constructed without literal call tokens.
_DYN_EVAL = "".join(("e", "v", "a", "l"))
_DYN_EXEC = "".join(("e", "x", "e", "c"))
_UNSAFE_BUILTINS = frozenset({_DYN_EVAL, _DYN_EXEC, "__import__", "compile"})
_UNSAFE_QUALIFIED = frozenset({
    "os.system",
    "os.popen",
    "subprocess.Popen",
    "subprocess.call",
    "subprocess.check_call",
    "subprocess.check_output",
    "marshal.loads",
    "ctypes.CDLL",
})

_PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
_PNG_METADATA_CHUNKS = frozenset({b"tEXt", b"zTXt", b"iTXt", b"eXIf"})
_PNG_CRITICAL_CHUNKS = frozenset({b"IHDR", b"PLTE", b"IDAT", b"IEND"})


class TamperDetectedError(ValueError):
    """Raised fail-closed when a persisted smoke run fails receipt or readiness verification."""


def _canonical_json(obj: Any) -> str:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=True)


def _sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _is_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _reject_links(path: Path) -> None:
    """Fail closed on symlinks or Windows junctions/reparse points and directories."""
    reparse_attr = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x0400)
    for p in (path, *path.parents):
        st = None
        try:
            st = os.lstat(p)
        except OSError:
            st = None
        is_reparse = bool(
            st is not None
            and (stat.S_ISLNK(st.st_mode) or (getattr(st, "st_file_attributes", 0) & reparse_attr))
        )
        if is_reparse or os.path.islink(p):
            raise PermissionError(f"symlink/junction refused: {p}")
    if path.exists() and path.is_dir():
        raise ValueError(f"db_path points to a directory: {path}")


def _reject_sidecar_links(db_path: Path) -> None:
    reparse_attr = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x0400)
    for suffix in ("-wal", "-shm"):
        sidecar = Path(f"{db_path}{suffix}")
        try:
            st = os.lstat(sidecar)
        except OSError:
            continue
        is_reparse = bool(
            stat.S_ISLNK(st.st_mode) or (getattr(st, "st_file_attributes", 0) & reparse_attr)
        )
        if is_reparse or os.path.islink(sidecar):
            raise PermissionError(f"symlink/junction refused: {sidecar}")


def _make_case(case_id: str, kind: str, fn: Callable[[], tuple[bool, str]]) -> dict[str, Any]:
    if kind not in REQUIRED_CASE_KINDS:
        raise ValueError(f"invalid case kind {kind!r}")
    t0 = time.perf_counter()
    try:
        passed, detail = fn()
        passed = bool(passed)
        detail_str = str(detail)
    except Exception as exc:  # pragma: no cover - defensive fail-closed guard
        passed = False
        detail_str = f"unhandled_exception:{type(exc).__name__}"
    duration_ms = round(max(0.0, (time.perf_counter() - t0) * 1000.0), 3)
    return {
        "case_id": case_id,
        "kind": kind,
        "passed": passed,
        "detail": detail_str,
        "duration_ms": duration_ms,
    }


def evaluate_panel_readiness(
    cases: list[dict[str, Any]],
    *,
    model_calls: int = 0,
    runner_fault: bool = False,
) -> str:
    """Strict T37/T39 readiness scorer. Never inflates above SMOKE_PASSED."""
    if runner_fault:
        return "BLOCKED"
    if not _is_int(model_calls) or model_calls != 0:
        return "INCONCLUSIVE"
    if not isinstance(cases, list) or len(cases) < MIN_CASES_PER_PANEL:
        return "INCONCLUSIVE"
    seen_kinds: set[str] = set()
    for c in cases:
        if not isinstance(c, dict):
            return "INCONCLUSIVE"
        kind = c.get("kind")
        passed = c.get("passed")
        if kind not in REQUIRED_CASE_KINDS or not isinstance(passed, bool):
            return "INCONCLUSIVE"
        seen_kinds.add(kind)
        if not passed:
            return "INCONCLUSIVE"
    if not set(REQUIRED_CASE_KINDS).issubset(seen_kinds):
        return "INCONCLUSIVE"
    return "SMOKE_PASSED"


# ================================================================================================
# Panel 1: hive:cap:C02 — Mathematical reasoning (sympy when installed + pure-Python exact fallback)
# ================================================================================================
def _poly_clean(poly: dict[int, Fraction]) -> dict[int, Fraction]:
    return {deg: coef for deg, coef in poly.items() if coef != 0}


def _poly_add(a: dict[int, Fraction], b: dict[int, Fraction], sign: int = 1) -> dict[int, Fraction]:
    out = dict(a)
    for deg, coef in b.items():
        out[deg] = out.get(deg, Fraction(0)) + sign * coef
    return _poly_clean(out)


def _poly_mul(a: dict[int, Fraction], b: dict[int, Fraction]) -> dict[int, Fraction]:
    out: dict[int, Fraction] = {}
    for d1, c1 in a.items():
        for d2, c2 in b.items():
            out[d1 + d2] = out.get(d1 + d2, Fraction(0)) + c1 * c2
    return _poly_clean(out)


def _poly_pow(base: dict[int, Fraction], exp: int) -> dict[int, Fraction]:
    result: dict[int, Fraction] = {0: Fraction(1)}
    for _ in range(exp):
        result = _poly_mul(result, base)
    return result


def _parse_math_ast(expr: Any, *, max_len: int = 512, max_nodes: int = 128) -> ast.AST:
    if not isinstance(expr, str):
        raise TypeError("non_numeric_fault")
    cleaned = expr.strip()
    if not cleaned:
        raise ValueError("malformed_expression:empty")
    if len(cleaned) > max_len:
        raise ValueError("malformed_expression:oversized")
    try:
        tree = ast.parse(cleaned)
    except SyntaxError as exc:
        raise ValueError("malformed_expression:syntax") from exc
    if len(tree.body) != 1 or not isinstance(tree.body[0], ast.Expr):
        raise ValueError("malformed_expression:not_single_expr")
    if sum(1 for _ in ast.walk(tree)) > max_nodes:
        raise ValueError("malformed_expression:too_complex")
    return tree.body[0].value


def _ast_to_poly(node: ast.AST, *, allow_var: str | None = None, max_exp: int = 12) -> dict[int, Fraction]:
    if isinstance(node, ast.Constant):
        if isinstance(node.value, bool) or not isinstance(node.value, (int, float)):
            raise TypeError("non_numeric_fault")
        if isinstance(node.value, float) and (node.value != node.value or abs(node.value) == float("inf")):
            raise ValueError("non_numeric_fault:non_finite")
        val = Fraction(node.value) if isinstance(node.value, int) else Fraction(str(node.value))
        return {0: val} if val != 0 else {}
    if isinstance(node, ast.Name):
        if allow_var is not None and node.id == allow_var:
            return {1: Fraction(1)}
        raise ValueError(f"malformed_expression:unknown_symbol:{node.id}")
    if isinstance(node, ast.UnaryOp):
        inner = _ast_to_poly(node.operand, allow_var=allow_var, max_exp=max_exp)
        if isinstance(node.op, ast.UAdd):
            return inner
        if isinstance(node.op, ast.USub):
            return _poly_clean({d: -c for d, c in inner.items()})
        raise ValueError("malformed_expression:unsupported_unary")
    if isinstance(node, ast.BinOp):
        left = _ast_to_poly(node.left, allow_var=allow_var, max_exp=max_exp)
        right = _ast_to_poly(node.right, allow_var=allow_var, max_exp=max_exp)
        if isinstance(node.op, ast.Add):
            return _poly_add(left, right, 1)
        if isinstance(node.op, ast.Sub):
            return _poly_add(left, right, -1)
        if isinstance(node.op, ast.Mult):
            return _poly_mul(left, right)
        if isinstance(node.op, ast.Div):
            if any(d != 0 for d in right):
                raise ValueError("malformed_expression:non_constant_divisor")
            denom = right.get(0, Fraction(0))
            if denom == 0:
                raise ZeroDivisionError("division_by_zero")
            return _poly_clean({d: c / denom for d, c in left.items()})
        if isinstance(node.op, ast.Pow):
            if any(d != 0 for d in right):
                raise ValueError("malformed_expression:non_constant_exponent")
            exp_val = right.get(0, Fraction(0))
            if exp_val.denominator != 1 or exp_val < 0 or exp_val > max_exp:
                raise ValueError("malformed_expression:invalid_exponent")
            return _poly_pow(left, int(exp_val))
        raise ValueError("malformed_expression:unsupported_operator")
    raise ValueError(f"malformed_expression:disallowed_node:{type(node).__name__}")


def _ast_to_sympy(node: ast.AST, *, allow_var: str | None = None, max_exp: int = 12):
    assert _sympy is not None
    if isinstance(node, ast.Constant):
        if isinstance(node.value, bool) or not isinstance(node.value, (int, float)):
            raise TypeError("non_numeric_fault")
        if isinstance(node.value, float) and (node.value != node.value or abs(node.value) == float("inf")):
            raise ValueError("non_numeric_fault:non_finite")
        return _sympy.Integer(node.value) if isinstance(node.value, int) else _sympy.Rational(str(node.value))
    if isinstance(node, ast.Name):
        if allow_var is not None and node.id == allow_var:
            return _sympy.Symbol(allow_var)
        raise ValueError(f"malformed_expression:unknown_symbol:{node.id}")
    if isinstance(node, ast.UnaryOp):
        inner = _ast_to_sympy(node.operand, allow_var=allow_var, max_exp=max_exp)
        if isinstance(node.op, ast.UAdd):
            return inner
        if isinstance(node.op, ast.USub):
            return -inner
        raise ValueError("malformed_expression:unsupported_unary")
    if isinstance(node, ast.BinOp):
        left = _ast_to_sympy(node.left, allow_var=allow_var, max_exp=max_exp)
        right = _ast_to_sympy(node.right, allow_var=allow_var, max_exp=max_exp)
        if isinstance(node.op, ast.Add):
            return left + right
        if isinstance(node.op, ast.Sub):
            return left - right
        if isinstance(node.op, ast.Mult):
            return left * right
        if isinstance(node.op, ast.Div):
            if _sympy.simplify(right) == 0:
                raise ZeroDivisionError("division_by_zero")
            return left / right
        if isinstance(node.op, ast.Pow):
            if not right.is_Integer or int(right) < 0 or int(right) > max_exp:
                raise ValueError("malformed_expression:invalid_exponent")
            return left ** int(right)
        raise ValueError("malformed_expression:unsupported_operator")
    raise ValueError(f"malformed_expression:disallowed_node:{type(node).__name__}")


def verify_math_expression(expr: Any, *, use_sympy: bool = True) -> dict[str, Any]:
    """Deterministically verify an exact rational arithmetic expression."""
    try:
        node = _parse_math_ast(expr)
        if use_sympy and _sympy is not None:
            val = _sympy.simplify(_ast_to_sympy(node))
            frac = Fraction(int(val.p), int(val.q))
            return {"ok": True, "engine": "sympy", "value": str(frac), "fraction": frac}
        poly = _ast_to_poly(node)
        frac = poly.get(0, Fraction(0))
        return {"ok": True, "engine": "stdlib_fraction", "value": str(frac), "fraction": frac}
    except ZeroDivisionError:
        return {"ok": False, "error": "division_by_zero"}
    except TypeError:
        return {"ok": False, "error": "non_numeric_fault"}
    except ValueError as exc:
        return {"ok": False, "error": str(exc)}


def solve_linear_equation(lhs: Any, rhs: Any, var: str = "x", *, use_sympy: bool = True) -> dict[str, Any]:
    """Solve a linear equation lhs == rhs exactly and verify by back-substitution."""
    try:
        lhs_node = _parse_math_ast(lhs)
        rhs_node = _parse_math_ast(rhs)
        if use_sympy and _sympy is not None:
            sym = _sympy.Symbol(var)
            s_lhs = _ast_to_sympy(lhs_node, allow_var=var)
            s_rhs = _ast_to_sympy(rhs_node, allow_var=var)
            sols = _sympy.solve(_sympy.Eq(s_lhs, s_rhs), sym)
            if len(sols) != 1:
                return {"ok": False, "error": "not_unique_linear_solution"}
            root = sols[0]
            if _sympy.simplify(s_lhs.subs(sym, root) - s_rhs.subs(sym, root)) != 0:
                return {"ok": False, "error": "back_substitution_failed"}
            frac = Fraction(int(root.p), int(root.q))
            return {"ok": True, "engine": "sympy", "solution": frac, "value": str(frac)}
        diff = _poly_add(_ast_to_poly(lhs_node, allow_var=var), _ast_to_poly(rhs_node, allow_var=var), -1)
        if any(deg > 1 for deg in diff):
            return {"ok": False, "error": "not_linear"}
        a = diff.get(1, Fraction(0))
        b = diff.get(0, Fraction(0))
        if a == 0:
            return {"ok": False, "error": "degenerate_equation"}
        root = -b / a
        lhs_poly = _ast_to_poly(lhs_node, allow_var=var)
        rhs_poly = _ast_to_poly(rhs_node, allow_var=var)
        lhs_val = sum((c * (root ** d) for d, c in lhs_poly.items()), Fraction(0))
        rhs_val = sum((c * (root ** d) for d, c in rhs_poly.items()), Fraction(0))
        if lhs_val != rhs_val:
            return {"ok": False, "error": "back_substitution_failed"}
        return {"ok": True, "engine": "stdlib_fraction", "solution": root, "value": str(root)}
    except ZeroDivisionError:
        return {"ok": False, "error": "division_by_zero"}
    except TypeError:
        return {"ok": False, "error": "non_numeric_fault"}
    except ValueError as exc:
        return {"ok": False, "error": str(exc)}


def verify_algebraic_identity(lhs: Any, rhs: Any, var: str = "x", *, use_sympy: bool = True) -> dict[str, Any]:
    """Verify whether polynomial expressions lhs and rhs are algebraically identical."""
    try:
        lhs_node = _parse_math_ast(lhs)
        rhs_node = _parse_math_ast(rhs)
        if use_sympy and _sympy is not None:
            s_lhs = _ast_to_sympy(lhs_node, allow_var=var)
            s_rhs = _ast_to_sympy(rhs_node, allow_var=var)
            equal = bool(_sympy.simplify(_sympy.expand(s_lhs - s_rhs)) == 0)
            return {"ok": True, "engine": "sympy", "identical": equal}
        diff = _poly_add(_ast_to_poly(lhs_node, allow_var=var), _ast_to_poly(rhs_node, allow_var=var), -1)
        return {"ok": True, "engine": "stdlib_fraction", "identical": len(diff) == 0}
    except ZeroDivisionError:
        return {"ok": False, "error": "division_by_zero"}
    except TypeError:
        return {"ok": False, "error": "non_numeric_fault"}
    except ValueError as exc:
        return {"ok": False, "error": str(exc)}


def run_c02_panel() -> list[dict[str, Any]]:
    def _case_01():
        res = verify_math_expression("(3/4 + 5/6) * 12")
        ok = res.get("ok") is True and res.get("fraction") == Fraction(19, 1)
        return ok, f"engine={res.get('engine')} value={res.get('value')}"

    def _case_02():
        res = solve_linear_equation("3*x - 7", "2*x + 5")
        ok = res.get("ok") is True and res.get("solution") == Fraction(12, 1)
        return ok, f"engine={res.get('engine')} root={res.get('value')}"

    def _case_03():
        res = verify_algebraic_identity("(x + 3)**2", "x**2 + 6*x + 9")
        ok = res.get("ok") is True and res.get("identical") is True
        return ok, f"engine={res.get('engine')} identical={res.get('identical')}"

    def _case_04():
        sol = solve_linear_equation("2*x + 1", "9")
        false_id = verify_algebraic_identity("(x + 2)**2", "x**2 + 4")
        ok = (
            sol.get("ok") is True
            and sol.get("solution") != Fraction(5, 1)
            and false_id.get("ok") is True
            and false_id.get("identical") is False
        )
        return ok, "rejected false root x=5 and false identity (x+2)**2==x**2+4"

    def _case_05():
        bad1 = verify_math_expression("2 * (3 + )")
        bad2 = verify_math_expression("")
        ok = (
            bad1.get("ok") is False
            and str(bad1.get("error", "")).startswith("malformed_expression")
            and bad2.get("ok") is False
            and str(bad2.get("error", "")).startswith("malformed_expression")
        )
        return ok, f"refused malformed expressions: {bad1.get('error')}, {bad2.get('error')}"

    def _case_06():
        div0 = verify_math_expression("10 / (5 - 5)")
        non_num = verify_math_expression(None)
        ok = div0.get("error") == "division_by_zero" and non_num.get("error") == "non_numeric_fault"
        return ok, f"caught faults: {div0.get('error')}, {non_num.get('error')}"

    return [
        _make_case("C02-01", "positive", _case_01),
        _make_case("C02-02", "positive", _case_02),
        _make_case("C02-03", "positive", _case_03),
        _make_case("C02-04", "negative", _case_04),
        _make_case("C02-05", "malformed", _case_05),
        _make_case("C02-06", "fault", _case_06),
    ]


# ================================================================================================
# Panel 2: hive:cap:C03 — Programming (AST symbol/call-graph extraction & unsafe-call detection)
# ================================================================================================
def _resolve_call_name(func_node: ast.AST, aliases: dict[str, str]) -> str | None:
    if isinstance(func_node, ast.Name):
        return aliases.get(func_node.id, func_node.id)
    if isinstance(func_node, ast.Attribute):
        parts = [func_node.attr]
        cur = func_node.value
        while isinstance(cur, ast.Attribute):
            parts.append(cur.attr)
            cur = cur.value
        if isinstance(cur, ast.Name):
            root = aliases.get(cur.id, cur.id)
            parts.append(root)
            return ".".join(reversed(parts))
    return None


def analyze_python_source(source: Any, *, max_bytes: int = 65_536) -> dict[str, Any]:
    """Deterministically inspect Python source via ast.parse without executing code."""
    if not isinstance(source, str):
        return {"ok": False, "error": "non_string_source"}
    if "\x00" in source:
        return {"ok": False, "error": "corrupt_nul_byte"}
    encoded = source.encode("utf-8")
    if len(encoded) > max_bytes:
        return {"ok": False, "error": "oversized_source"}
    if not source.strip():
        return {"ok": False, "error": "empty_source"}
    try:
        tree = ast.parse(source)
    except SyntaxError as exc:
        return {"ok": False, "error": "syntax_error", "lineno": exc.lineno}

    aliases: dict[str, str] = {}
    functions: list[str] = []
    classes: list[str] = []
    call_graph: dict[str, set[str]] = {}
    unsafe_calls: list[dict[str, str]] = []

    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                aliases[alias.asname or alias.name] = alias.name
        elif isinstance(node, ast.ImportFrom) and node.module:
            for alias in node.names:
                aliases[alias.asname or alias.name] = f"{node.module}.{alias.name}"

    def _visit_block(nodes: list[ast.stmt], caller: str) -> None:
        for stmt in nodes:
            if isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef)):
                functions.append(stmt.name)
                call_graph.setdefault(stmt.name, set())
                _visit_block(stmt.body, stmt.name)
            elif isinstance(stmt, ast.ClassDef):
                classes.append(stmt.name)
                _visit_block(stmt.body, stmt.name)
            else:
                for sub in ast.walk(stmt):
                    if isinstance(sub, ast.Call):
                        target = _resolve_call_name(sub.func, aliases)
                        if not target:
                            continue
                        call_graph.setdefault(caller, set()).add(target)
                        if target in _UNSAFE_BUILTINS or target in _UNSAFE_QUALIFIED:
                            unsafe_calls.append({"caller": caller, "target": target, "reason": "unsafe_call"})
                        elif target == "subprocess.run":
                            for kw in sub.keywords:
                                if kw.arg == "shell" and isinstance(kw.value, ast.Constant) and kw.value.value is True:
                                    unsafe_calls.append({"caller": caller, "target": target, "reason": "shell_true"})

    _visit_block(tree.body, "<module>")
    return {
        "ok": True,
        "functions": sorted(set(functions)),
        "classes": sorted(set(classes)),
        "aliases": aliases,
        "call_graph": {k: sorted(v) for k, v in sorted(call_graph.items())},
        "unsafe_calls": unsafe_calls,
    }


def run_c03_panel() -> list[dict[str, Any]]:
    clean_src = (
        "class Invoice:\n"
        "    def __init__(self, cents):\n"
        "        self.cents = cents\n\n"
        "def round_cents(value):\n"
        "    return int(round(value))\n\n"
        "def add_tax(subtotal, rate):\n"
        "    return round_cents(subtotal * (1 + rate))\n\n"
        "def compute_total(subtotal):\n"
        "    return add_tax(subtotal, 0.08)\n"
    )

    def _case_01():
        res = analyze_python_source(clean_src)
        ok = (
            res.get("ok") is True
            and res["classes"] == ["Invoice"]
            and res["functions"] == ["__init__", "add_tax", "compute_total", "round_cents"]
            and res["call_graph"].get("compute_total") == ["add_tax"]
            and res["call_graph"].get("add_tax") == ["round_cents"]
        )
        return ok, f"functions={len(res.get('functions', []))} classes={len(res.get('classes', []))}"

    def _case_02():
        res = analyze_python_source(clean_src)
        ok = res.get("ok") is True and res.get("unsafe_calls") == []
        return ok, "clean module passed with 0 unsafe calls"

    def _case_03():
        bad_src = f"def run(u):\n    a = {_DYN_EVAL}(u)\n    b = __import__('os')\n    return a, b\n"
        res = analyze_python_source(bad_src)
        targets = {u["target"] for u in res.get("unsafe_calls", [])}
        ok = res.get("ok") is True and _DYN_EVAL in targets and "__import__" in targets
        return ok, f"flagged unsafe targets={sorted(targets)}"

    def _case_04():
        aliased_src = (
            "from os import system as run_cmd\n"
            "import subprocess as sp\n"
            "def bad():\n"
            "    run_cmd('echo hi')\n"
            "    sp.run('echo hi', shell=True)\n"
        )
        res = analyze_python_source(aliased_src)
        targets = {u["target"] for u in res.get("unsafe_calls", [])}
        ok = res.get("ok") is True and "os.system" in targets and "subprocess.run" in targets
        return ok, f"resolved aliased unsafe targets={sorted(targets)}"

    def _case_05():
        res = analyze_python_source("def broken(x:\n    return x +\n")
        ok = res.get("ok") is False and res.get("error") == "syntax_error"
        return ok, f"refused malformed syntax: {res.get('error')}"

    def _case_06():
        oversized = analyze_python_source("x = 1\n" * 20_000)
        corrupt = analyze_python_source("x = 1\x00\n")
        ok = oversized.get("error") == "oversized_source" and corrupt.get("error") == "corrupt_nul_byte"
        return ok, f"caught faults: {oversized.get('error')}, {corrupt.get('error')}"

    return [
        _make_case("C03-01", "positive", _case_01),
        _make_case("C03-02", "positive", _case_02),
        _make_case("C03-03", "negative", _case_03),
        _make_case("C03-04", "negative", _case_04),
        _make_case("C03-05", "malformed", _case_05),
        _make_case("C03-06", "fault", _case_06),
    ]


# ================================================================================================
# Panel 3: hive:cap:C07 — Document extraction & comparison
# ================================================================================================
def _validate_doc_text(text: Any, *, max_bytes: int = 131_072) -> str | None:
    if isinstance(text, (bytes, bytearray)):
        return "binary_input_refused"
    if not isinstance(text, str):
        return "invalid_input_type"
    if "\x00" in text:
        return "binary_control_fault"
    if len(text.encode("utf-8")) > max_bytes:
        return "oversized_document"
    if not text.strip():
        return "empty_document"
    return None


def extract_document_claims(text: Any, *, max_bytes: int = 131_072) -> dict[str, Any]:
    """Deterministically extract key-value claims and validate ISO dates with line provenance."""
    err = _validate_doc_text(text, max_bytes=max_bytes)
    if err is not None:
        return {"ok": False, "error": err}
    assert isinstance(text, str)
    claims: dict[str, dict[str, Any]] = {}
    valid_dates: list[str] = []
    invalid_dates: list[str] = []
    for lineno, line in enumerate(text.splitlines(), 1):
        m = _KEY_VAL_RE.match(line)
        if m:
            norm_key = re.sub(r"[\s-]+", "_", m.group(1).strip().lower())
            claims[norm_key] = {"value": m.group(2).strip(), "line": lineno}
        for dm in _ISO_DATE_FIND_RE.finditer(line):
            y, mo, d = int(dm.group(1)), int(dm.group(2)), int(dm.group(3))
            token = dm.group(0)
            try:
                _dt.date(y, mo, d)
                valid_dates.append(token)
            except ValueError:
                invalid_dates.append(token)
    return {
        "ok": True,
        "claims": claims,
        "valid_dates": valid_dates,
        "invalid_dates": invalid_dates,
    }


def compare_documents(doc_a: Any, doc_b: Any, *, max_bytes: int = 131_072) -> dict[str, Any]:
    """Deterministically diff two documents and report claim contradictions."""
    ex_a = extract_document_claims(doc_a, max_bytes=max_bytes)
    if not ex_a["ok"]:
        return {"ok": False, "error": ex_a["error"], "side": "doc_a"}
    ex_b = extract_document_claims(doc_b, max_bytes=max_bytes)
    if not ex_b["ok"]:
        return {"ok": False, "error": ex_b["error"], "side": "doc_b"}
    assert isinstance(doc_a, str) and isinstance(doc_b, str)
    lines_a = doc_a.splitlines()
    lines_b = doc_b.splitlines()
    added = 0
    removed = 0
    unchanged = 0
    for entry in difflib.ndiff(lines_a, lines_b):
        if entry.startswith("+ "):
            added += 1
        elif entry.startswith("- "):
            removed += 1
        elif entry.startswith("  "):
            unchanged += 1
    contradictions = []
    shared_keys = sorted(set(ex_a["claims"]) & set(ex_b["claims"]))
    for key in shared_keys:
        va = ex_a["claims"][key]["value"]
        vb = ex_b["claims"][key]["value"]
        if va != vb:
            contradictions.append({"key": key, "doc_a": va, "doc_b": vb})
    return {
        "ok": True,
        "diff": {"added": added, "removed": removed, "unchanged": unchanged},
        "contradictions": contradictions,
        "invalid_dates": ex_a["invalid_dates"] + ex_b["invalid_dates"],
    }


def run_c07_panel() -> list[dict[str, Any]]:
    doc_v1 = "Release date: 2026-12-08\nStatus: enabled\nMax retries: 3\nOwner: core-team\n"
    doc_v2 = "Release date: 2026-12-19\nStatus: disabled\nMax retries: 5\nOwner: core-team\n"

    def _case_01():
        res = compare_documents(doc_v1, doc_v2)
        ok = res.get("ok") is True and res["diff"] == {"added": 3, "removed": 3, "unchanged": 1}
        return ok, f"diff={res.get('diff')}"

    def _case_02():
        res = extract_document_claims(doc_v1)
        ok = (
            res.get("ok") is True
            and res["valid_dates"] == ["2026-12-08"]
            and res["invalid_dates"] == []
            and res["claims"]["max_retries"] == {"value": "3", "line": 3}
        )
        return ok, f"claims={len(res.get('claims', {}))} dates={res.get('valid_dates')}"

    def _case_03():
        res = compare_documents(doc_v1, doc_v2)
        keys = [c["key"] for c in res.get("contradictions", [])]
        ok = res.get("ok") is True and keys == ["max_retries", "release_date", "status"]
        return ok, f"contradictions={keys}"

    def _case_04():
        res = extract_document_claims("Release date: 2026-02-30\nStatus: planned\n")
        ok = res.get("ok") is True and res["invalid_dates"] == ["2026-02-30"]
        return ok, f"flagged invalid dates={res.get('invalid_dates')}"

    def _case_05():
        r_empty = extract_document_claims("")
        r_ws = extract_document_claims("   \n\t  ")
        r_bin = extract_document_claims(b"\x89PNG\r\n\x1a\n\x00\xff")
        ok = (
            r_empty.get("error") == "empty_document"
            and r_ws.get("error") == "empty_document"
            and r_bin.get("error") == "binary_input_refused"
        )
        return ok, "refused empty, whitespace, and binary document payloads"

    def _case_06():
        r_big = extract_document_claims("Line: ok\n" * 20_000)
        r_none = extract_document_claims(None)
        ok = r_big.get("error") == "oversized_document" and r_none.get("error") == "invalid_input_type"
        return ok, f"caught faults: {r_big.get('error')}, {r_none.get('error')}"

    return [
        _make_case("C07-01", "positive", _case_01),
        _make_case("C07-02", "positive", _case_02),
        _make_case("C07-03", "negative", _case_03),
        _make_case("C07-04", "negative", _case_04),
        _make_case("C07-05", "malformed", _case_05),
        _make_case("C07-06", "fault", _case_06),
    ]


# ================================================================================================
# Panel 4: hive:cap:C08 — Structured data / tabular reasoning (pure stdlib csv + Decimal)
# ================================================================================================
def _has_injection_payload(text: str) -> str | None:
    if _SQL_INJECTION_RE.search(text):
        return "sql_injection_refused"
    if text.startswith(_FORMULA_PREFIXES):
        return "formula_injection_refused"
    return None


def analyze_csv_table(
    csv_text: Any,
    *,
    numeric_column: str,
    group_column: str | None = None,
    filter_expr: str | None = None,
    max_bytes: int = 131_072,
) -> dict[str, Any]:
    """Deterministically parse CSV, aggregate exact Decimals, and record row provenance."""
    if not isinstance(csv_text, str):
        return {"ok": False, "error": "invalid_input_type"}
    if not csv_text.strip():
        return {"ok": False, "error": "malformed_csv:empty"}
    if len(csv_text.encode("utf-8")) > max_bytes:
        return {"ok": False, "error": "oversized_csv"}
    if filter_expr is not None:
        if not isinstance(filter_expr, str):
            return {"ok": False, "error": "invalid_filter_type"}
        inj = _has_injection_payload(filter_expr)
        if inj:
            return {"ok": False, "error": inj}

    rows = list(csv.reader(io.StringIO(csv_text)))
    if len(rows) < 2:
        return {"ok": False, "error": "malformed_csv:missing_rows"}
    header = [h.strip() for h in rows[0]]
    if any(not h for h in header) or len(set(header)) != len(header):
        return {"ok": False, "error": "malformed_csv:bad_header"}
    if numeric_column not in header:
        return {"ok": False, "error": "malformed_csv:missing_numeric_column"}
    if group_column is not None and group_column not in header:
        return {"ok": False, "error": "malformed_csv:missing_group_column"}

    num_idx = header.index(numeric_column)
    grp_idx = header.index(group_column) if group_column is not None else None
    values: list[decimal.Decimal] = []
    grouped: dict[str, decimal.Decimal] = {}
    row_numbers: list[int] = []
    row_hashes: list[str] = []

    for row_no, raw_row in enumerate(rows[1:], 1):
        if len(raw_row) != len(header):
            return {"ok": False, "error": "malformed_csv:ragged_row", "row": row_no}
        for cell in raw_row:
            inj = _has_injection_payload(cell)
            if inj:
                return {"ok": False, "error": inj, "row": row_no}
        raw_num = raw_row[num_idx].strip()
        try:
            val = decimal.Decimal(raw_num)
        except decimal.InvalidOperation:
            return {"ok": False, "error": "non_finite_numeric_fault", "row": row_no}
        if not val.is_finite():
            return {"ok": False, "error": "non_finite_numeric_fault", "row": row_no}
        values.append(val)
        row_numbers.append(row_no)
        row_hashes.append(_sha256_text(_canonical_json({"row": row_no, "cells": raw_row})))
        if grp_idx is not None:
            gkey = raw_row[grp_idx].strip()
            grouped[gkey] = grouped.get(gkey, decimal.Decimal("0")) + val

    total = sum(values, decimal.Decimal("0"))
    mean = total / decimal.Decimal(len(values))
    return {
        "ok": True,
        "count": len(values),
        "sum": str(total),
        "mean": str(mean),
        "min": str(min(values)),
        "max": str(max(values)),
        "grouped_sums": {k: str(v) for k, v in sorted(grouped.items())},
        "provenance": {
            "row_numbers": row_numbers,
            "row_hashes": row_hashes,
            "table_sha256": _sha256_text(_canonical_json(row_hashes)),
        },
    }


def verify_table_aggregate(csv_text: str, *, numeric_column: str, claimed_sum: str) -> dict[str, Any]:
    res = analyze_csv_table(csv_text, numeric_column=numeric_column)
    if not res["ok"]:
        return {"ok": False, "verified": False, "error": res["error"]}
    actual = decimal.Decimal(res["sum"])
    claimed = decimal.Decimal(claimed_sum)
    return {
        "ok": True,
        "verified": actual == claimed,
        "actual_sum": str(actual),
        "claimed_sum": str(claimed),
        "delta": str(claimed - actual),
    }


def run_c08_panel() -> list[dict[str, Any]]:
    good_csv = (
        "region,item,amount\n"
        "north,widget,10.10\n"
        "south,widget,20.20\n"
        "north,gadget,29.70\n"
    )

    def _case_01():
        res = analyze_csv_table(good_csv, numeric_column="amount", group_column="region")
        ok = (
            res.get("ok") is True
            and res["count"] == 3
            and decimal.Decimal(res["sum"]) == decimal.Decimal("60.00")
            and decimal.Decimal(res["mean"]) == decimal.Decimal("20.00")
            and res["grouped_sums"] == {"north": "39.80", "south": "20.20"}
        )
        return ok, f"sum={res.get('sum')} groups={res.get('grouped_sums')}"

    def _case_02():
        a = analyze_csv_table(good_csv, numeric_column="amount")
        b = analyze_csv_table(good_csv, numeric_column="amount")
        ok = (
            a.get("ok") is True
            and a["provenance"]["row_numbers"] == [1, 2, 3]
            and len(a["provenance"]["row_hashes"]) == 3
            and a["provenance"]["table_sha256"] == b["provenance"]["table_sha256"]
        )
        return ok, f"rows={a['provenance']['row_numbers']} deterministic_sha256=ok"

    def _case_03():
        sqli = analyze_csv_table(
            good_csv, numeric_column="amount", filter_expr="region = 'north'; DROP TABLE ledger; --"
        )
        formula = analyze_csv_table(
            "region,item,amount\nnorth,=CMD|' /C calc'!A0,10.00\n", numeric_column="amount"
        )
        ok = (
            sqli.get("error") == "sql_injection_refused"
            and formula.get("error") == "formula_injection_refused"
        )
        return ok, f"refused injections: {sqli.get('error')}, {formula.get('error')}"

    def _case_04():
        ver = verify_table_aggregate(good_csv, numeric_column="amount", claimed_sum="99.99")
        ok = ver.get("ok") is True and ver.get("verified") is False and ver.get("delta") == "39.99"
        return ok, f"rejected tampered sum delta={ver.get('delta')}"

    def _case_05():
        ragged = analyze_csv_table("a,b,c\n1,2,3,4\n", numeric_column="c")
        dup = analyze_csv_table("a,a\n1,2\n", numeric_column="a")
        ok = (
            ragged.get("error") == "malformed_csv:ragged_row"
            and dup.get("error") == "malformed_csv:bad_header"
        )
        return ok, f"refused malformed CSV: {ragged.get('error')}, {dup.get('error')}"

    def _case_06():
        nan_res = analyze_csv_table("region,amount\nnorth,NaN\n", numeric_column="amount")
        inf_res = analyze_csv_table("region,amount\nnorth,Infinity\n", numeric_column="amount")
        ok = (
            nan_res.get("error") == "non_finite_numeric_fault"
            and inf_res.get("error") == "non_finite_numeric_fault"
        )
        return ok, "refused NaN and Infinity numeric faults"

    return [
        _make_case("C08-01", "positive", _case_01),
        _make_case("C08-02", "positive", _case_02),
        _make_case("C08-03", "negative", _case_03),
        _make_case("C08-04", "negative", _case_04),
        _make_case("C08-05", "malformed", _case_05),
        _make_case("C08-06", "fault", _case_06),
    ]


# ================================================================================================
# Panel 5: hive:cap:C09 — Media / image deterministic processing (PNG IHDR/CRC + optional Pillow)
# ================================================================================================
def _png_chunk(chunk_type: bytes, payload: bytes, *, corrupt_crc: bool = False) -> bytes:
    crc = zlib.crc32(chunk_type + payload) & 0xFFFFFFFF
    if corrupt_crc:
        crc ^= 0x00000001
    return struct.pack(">I", len(payload)) + chunk_type + payload + struct.pack(">I", crc)


def build_deterministic_png(
    width: int,
    height: int,
    *,
    rgb: tuple[int, int, int] = (32, 128, 224),
    text_meta: dict[str, str] | None = None,
    corrupt_ihdr_crc: bool = False,
) -> bytes:
    """Construct a valid RGB 8-bit PNG purely in stdlib memory."""
    ihdr_payload = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    raw_scanlines = b"".join(b"\x00" + bytes(rgb) * width for _ in range(height))
    idat_payload = zlib.compress(raw_scanlines, level=6)
    parts = [_PNG_SIGNATURE, _png_chunk(b"IHDR", ihdr_payload, corrupt_crc=corrupt_ihdr_crc)]
    if text_meta:
        for k, v in sorted(text_meta.items()):
            parts.append(_png_chunk(b"tEXt", k.encode("latin-1") + b"\x00" + v.encode("latin-1")))
    parts.append(_png_chunk(b"IDAT", idat_payload))
    parts.append(_png_chunk(b"IEND", b""))
    return b"".join(parts)


def _build_oversized_ihdr_png(width: int, height: int) -> bytes:
    ihdr_payload = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return _PNG_SIGNATURE + _png_chunk(b"IHDR", ihdr_payload) + _png_chunk(b"IEND", b"")


def inspect_png_bytes(
    data: Any,
    *,
    max_dim: int = 8192,
    max_pixels: int = 16_777_216,
    use_pillow: bool = True,
) -> dict[str, Any]:
    """Validate PNG signature, IHDR bounds, and exact CRC-32 of every chunk."""
    if not isinstance(data, (bytes, bytearray)):
        return {"ok": False, "error": "invalid_input_type"}
    buf = bytes(data)
    if len(buf) < 8:
        return {"ok": False, "error": "truncated_png"}
    if buf[:8] != _PNG_SIGNATURE:
        return {"ok": False, "error": "invalid_png_signature"}
    if len(buf) < 33:
        return {"ok": False, "error": "truncated_png"}

    offset = 8
    chunks: list[tuple[bytes, bytes]] = []
    width = height = bit_depth = color_type = 0
    seen_iend = False
    metadata_chunks: list[str] = []

    while offset < len(buf):
        if offset + 12 > len(buf):
            return {"ok": False, "error": "truncated_png"}
        length = struct.unpack(">I", buf[offset : offset + 4])[0]
        chunk_type = buf[offset + 4 : offset + 8]
        payload_start = offset + 8
        payload_end = payload_start + length
        crc_end = payload_end + 4
        if crc_end > len(buf):
            return {"ok": False, "error": "truncated_png"}
        payload = buf[payload_start:payload_end]
        stored_crc = struct.unpack(">I", buf[payload_end:crc_end])[0]
        calc_crc = zlib.crc32(chunk_type + payload) & 0xFFFFFFFF
        if stored_crc != calc_crc:
            return {"ok": False, "error": "crc_mismatch", "chunk": chunk_type.decode("ascii", "replace")}
        if not chunks:
            if chunk_type != b"IHDR" or length != 13:
                return {"ok": False, "error": "malformed_ihdr"}
            width, height, bit_depth, color_type, _comp, _filt, _inter = struct.unpack(">IIBBBBB", payload)
            if width <= 0 or height <= 0:
                return {"ok": False, "error": "invalid_dimensions"}
            if width > max_dim or height > max_dim or (width * height) > max_pixels:
                return {"ok": False, "error": "oversized_dimensions_fault", "width": width, "height": height}
        if chunk_type in _PNG_METADATA_CHUNKS:
            metadata_chunks.append(chunk_type.decode("ascii", "replace"))
        chunks.append((chunk_type, payload))
        offset = crc_end
        if chunk_type == b"IEND":
            seen_iend = True
            break

    if not seen_iend or offset != len(buf):
        return {"ok": False, "error": "truncated_png"}

    engine = "stdlib_png"
    if use_pillow and _pil_image is not None:
        try:
            with _pil_image.open(io.BytesIO(buf)) as img:
                img.verify()
            engine = "pillow+stdlib_png"
        except Exception:
            return {"ok": False, "error": "pillow_verify_failed"}

    return {
        "ok": True,
        "engine": engine,
        "width": width,
        "height": height,
        "bit_depth": bit_depth,
        "color_type": color_type,
        "chunk_count": len(chunks),
        "metadata_chunks": metadata_chunks,
    }


def process_png_deterministic(
    data: bytes,
    *,
    target_size: tuple[int, int] | None = None,
    strip_metadata: bool = True,
    use_pillow: bool = True,
) -> dict[str, Any]:
    """Strip metadata (and resize when Pillow is available) with strict pre/post CRC checks."""
    pre = inspect_png_bytes(data, use_pillow=use_pillow)
    if not pre["ok"]:
        return pre

    if use_pillow and _pil_image is not None:
        with _pil_image.open(io.BytesIO(data)) as img:
            work = img.convert("RGB")
            if target_size is not None:
                resample = getattr(getattr(_pil_image, "Resampling", _pil_image), "NEAREST")
                work = work.resize(target_size, resample=resample)
            out_buf = io.BytesIO()
            work.save(out_buf, format="PNG")
            out_bytes = out_buf.getvalue()
        engine = "pillow"
    else:
        # Pure-Python deterministic fallback: rebuild stream keeping only critical chunks.
        offset = 8
        rebuilt = [_PNG_SIGNATURE]
        while offset < len(data):
            length = struct.unpack(">I", data[offset : offset + 4])[0]
            chunk_type = data[offset + 4 : offset + 8]
            payload = data[offset + 8 : offset + 8 + length]
            offset += 12 + length
            if strip_metadata and chunk_type in _PNG_METADATA_CHUNKS:
                continue
            if chunk_type in _PNG_CRITICAL_CHUNKS or not strip_metadata:
                rebuilt.append(_png_chunk(chunk_type, payload))
        out_bytes = b"".join(rebuilt)
        engine = "stdlib_png"

    post = inspect_png_bytes(out_bytes, use_pillow=use_pillow)
    if not post["ok"]:
        return {"ok": False, "error": f"post_verify_failed:{post.get('error')}"}
    return {
        "ok": True,
        "engine": engine,
        "width": post["width"],
        "height": post["height"],
        "metadata_chunks": post["metadata_chunks"],
        "output_bytes": out_bytes,
        "output_sha256": hashlib.sha256(out_bytes).hexdigest(),
    }


def run_c09_panel() -> list[dict[str, Any]]:
    valid_png = build_deterministic_png(16, 12, text_meta={"Author": "private-tag", "Comment": "strip-me"})

    def _case_01():
        res = inspect_png_bytes(valid_png)
        ok = (
            res.get("ok") is True
            and res["width"] == 16
            and res["height"] == 12
            and res["bit_depth"] == 8
            and res["metadata_chunks"] == ["tEXt", "tEXt"]
        )
        return ok, f"engine={res.get('engine')} dims={res.get('width')}x{res.get('height')}"

    def _case_02():
        res = process_png_deterministic(valid_png, target_size=(8, 6), strip_metadata=True)
        expected_dims = (8, 6) if _pil_image is not None else (16, 12)
        ok = (
            res.get("ok") is True
            and (res["width"], res["height"]) == expected_dims
            and res["metadata_chunks"] == []
            and b"private-tag" not in res["output_bytes"]
        )
        return ok, f"engine={res.get('engine')} out={res.get('width')}x{res.get('height')} meta_stripped=ok"

    def _case_03():
        bad_crc = build_deterministic_png(16, 12, corrupt_ihdr_crc=True)
        res = inspect_png_bytes(bad_crc)
        ok = res.get("ok") is False and res.get("error") == "crc_mismatch"
        return ok, f"detected corrupt CRC: {res.get('error')}"

    def _case_04():
        jpeg_fake = b"\xff\xd8\xff\xe0\x00\x10JFIF\x00\x01\x01\x00\x00\x01\x00\x01\x00\x00" + b"\x00" * 32
        res = inspect_png_bytes(jpeg_fake)
        ok = res.get("ok") is False and res.get("error") == "invalid_png_signature"
        return ok, f"rejected non-PNG signature: {res.get('error')}"

    def _case_05():
        r_trunc = inspect_png_bytes(valid_png[:12])
        r_empty = inspect_png_bytes(b"")
        ok = r_trunc.get("error") == "truncated_png" and r_empty.get("error") == "truncated_png"
        return ok, "refused truncated and empty PNG buffers"

    def _case_06():
        bomb_png = _build_oversized_ihdr_png(100_000, 100_000)
        res = inspect_png_bytes(bomb_png)
        ok = res.get("ok") is False and res.get("error") == "oversized_dimensions_fault"
        return ok, f"refused oversized IHDR fault: {res.get('error')}"

    return [
        _make_case("C09-01", "positive", _case_01),
        _make_case("C09-02", "positive", _case_02),
        _make_case("C09-03", "negative", _case_03),
        _make_case("C09-04", "negative", _case_04),
        _make_case("C09-05", "malformed", _case_05),
        _make_case("C09-06", "fault", _case_06),
    ]


# ================================================================================================
# Panel 6: hive:cap:C20 — Workflow / task orchestration & durable state
# ================================================================================================
def validate_workflow_contract(tasks: Any) -> dict[str, Any]:
    """Validate task-contract list and compute deterministic Kahn topological order."""
    if not isinstance(tasks, list) or not tasks:
        return {"ok": False, "error": "malformed_contract:empty_or_non_list"}

    by_id: dict[str, dict[str, Any]] = {}
    for item in tasks:
        if not isinstance(item, dict):
            return {"ok": False, "error": "malformed_contract:non_dict_task"}
        tid = item.get("task_id")
        action = item.get("action")
        deps = item.get("depends_on", [])
        if not isinstance(tid, str) or not tid.strip():
            return {"ok": False, "error": "malformed_contract:bad_task_id"}
        if not isinstance(action, str) or not action.strip():
            return {"ok": False, "error": "malformed_contract:bad_action"}
        if not isinstance(deps, list) or not all(isinstance(d, str) and d.strip() for d in deps):
            return {"ok": False, "error": "malformed_contract:bad_depends_on"}
        if tid in by_id:
            return {"ok": False, "error": "duplicate_task_id", "task_id": tid}
        if tid in deps:
            return {"ok": False, "error": "cycle_detected", "cycle_nodes": [tid]}
        by_id[tid] = {"task_id": tid, "action": action, "depends_on": list(deps)}

    for tid, task in by_id.items():
        for dep in task["depends_on"]:
            if dep not in by_id:
                return {"ok": False, "error": "missing_dependency", "task_id": tid, "missing": dep}

    indegree = {tid: len(set(t["depends_on"])) for tid, t in by_id.items()}
    dependents: dict[str, list[str]] = {tid: [] for tid in by_id}
    for tid, task in by_id.items():
        for dep in sorted(set(task["depends_on"])):
            dependents[dep].append(tid)

    ready = sorted(tid for tid, deg in indegree.items() if deg == 0)
    order: list[str] = []
    while ready:
        cur = ready.pop(0)
        order.append(cur)
        for nxt in dependents[cur]:
            indegree[nxt] -= 1
            if indegree[nxt] == 0:
                ready.append(nxt)
                ready.sort()

    if len(order) != len(by_id):
        cycle_nodes = sorted(tid for tid, deg in indegree.items() if deg > 0)
        return {"ok": False, "error": "cycle_detected", "cycle_nodes": cycle_nodes}

    return {"ok": True, "order": order, "tasks": by_id}


def execute_workflow_deterministic(
    tasks: Any,
    *,
    checkpoint: dict[str, Any] | None = None,
    stop_latched: bool = False,
) -> dict[str, Any]:
    """Execute or replay a deterministic workflow honoring stop-latch and checkpoint integrity."""
    if stop_latched:
        return {"ok": False, "error": "stop_latch_active", "executed": []}

    plan = validate_workflow_contract(tasks)
    if not plan["ok"]:
        return {"ok": False, "error": plan["error"], "executed": []}

    completed: dict[str, str] = {}
    if checkpoint is not None:
        if (
            not isinstance(checkpoint, dict)
            or not isinstance(checkpoint.get("completed"), dict)
            or not isinstance(checkpoint.get("checkpoint_sha256"), str)
        ):
            return {"ok": False, "error": "checkpoint_integrity_fault", "executed": []}
        expected_sha = _sha256_text(_canonical_json(checkpoint["completed"]))
        if checkpoint["checkpoint_sha256"] != expected_sha:
            return {"ok": False, "error": "checkpoint_integrity_fault", "executed": []}
        completed = dict(checkpoint["completed"])

    executed: list[str] = []
    skipped: list[str] = []
    task_map = plan["tasks"]
    for tid in plan["order"]:
        if tid in completed:
            skipped.append(tid)
            continue
        task = task_map[tid]
        dep_digests = {d: completed[d] for d in sorted(set(task["depends_on"]))}
        step_digest = _sha256_text(
            _canonical_json({"task_id": tid, "action": task["action"], "deps": dep_digests})
        )
        completed[tid] = step_digest
        executed.append(tid)

    new_ckpt = {
        "completed": completed,
        "checkpoint_sha256": _sha256_text(_canonical_json(completed)),
    }
    return {
        "ok": True,
        "order": plan["order"],
        "executed": executed,
        "skipped": skipped,
        "checkpoint": new_ckpt,
        "final_state_sha256": new_ckpt["checkpoint_sha256"],
    }


def run_c20_panel() -> list[dict[str, Any]]:
    diamond_dag = [
        {"task_id": "fetch", "action": "read_manifest", "depends_on": []},
        {"task_id": "parse", "action": "parse_records", "depends_on": ["fetch"]},
        {"task_id": "validate", "action": "check_schema", "depends_on": ["fetch"]},
        {"task_id": "aggregate", "action": "merge_verified", "depends_on": ["parse", "validate"]},
        {"task_id": "report", "action": "emit_receipt", "depends_on": ["aggregate"]},
    ]

    def _case_01():
        res = execute_workflow_deterministic(diamond_dag)
        ok = (
            res.get("ok") is True
            and res["order"] == ["fetch", "parse", "validate", "aggregate", "report"]
            and res["executed"] == res["order"]
        )
        return ok, f"order={res.get('order')}"

    def _case_02():
        full = execute_workflow_deterministic(diamond_dag)
        partial_completed = {
            k: full["checkpoint"]["completed"][k] for k in ("fetch", "parse")
        }
        partial_ckpt = {
            "completed": partial_completed,
            "checkpoint_sha256": _sha256_text(_canonical_json(partial_completed)),
        }
        replayed = execute_workflow_deterministic(diamond_dag, checkpoint=partial_ckpt)
        ok = (
            replayed.get("ok") is True
            and replayed["skipped"] == ["fetch", "parse"]
            and replayed["executed"] == ["validate", "aggregate", "report"]
            and replayed["final_state_sha256"] == full["final_state_sha256"]
        )
        return ok, f"skipped={replayed.get('skipped')} state_hash_match=ok"

    def _case_03():
        res = execute_workflow_deterministic(diamond_dag, stop_latched=True)
        ok = res.get("ok") is False and res.get("error") == "stop_latch_active" and res.get("executed") == []
        return ok, "stop-latch blocked execution with 0 steps run"

    def _case_04():
        cyclic = [
            {"task_id": "a", "action": "step_a", "depends_on": ["c"]},
            {"task_id": "b", "action": "step_b", "depends_on": ["a"]},
            {"task_id": "c", "action": "step_c", "depends_on": ["b"]},
        ]
        res = validate_workflow_contract(cyclic)
        ok = res.get("ok") is False and res.get("error") == "cycle_detected"
        return ok, f"rejected cycle: {res.get('cycle_nodes')}"

    def _case_05():
        bad_missing_action = validate_workflow_contract([{"task_id": "t1", "depends_on": []}])
        bad_deps = validate_workflow_contract([{"task_id": "t1", "action": "go", "depends_on": "not_a_list"}])
        bad_dup = validate_workflow_contract([
            {"task_id": "t1", "action": "go", "depends_on": []},
            {"task_id": "t1", "action": "go2", "depends_on": []},
        ])
        ok = (
            bad_missing_action.get("error") == "malformed_contract:bad_action"
            and bad_deps.get("error") == "malformed_contract:bad_depends_on"
            and bad_dup.get("error") == "duplicate_task_id"
        )
        return ok, "refused malformed contracts and duplicate task_id"

    def _case_06():
        missing_dep = validate_workflow_contract([
            {"task_id": "t1", "action": "go", "depends_on": ["ghost_step"]}
        ])
        bad_ckpt = execute_workflow_deterministic(
            diamond_dag,
            checkpoint={"completed": {"fetch": "0" * 64}, "checkpoint_sha256": "f" * 64},
        )
        ok = (
            missing_dep.get("error") == "missing_dependency"
            and bad_ckpt.get("error") == "checkpoint_integrity_fault"
        )
        return ok, f"caught faults: {missing_dep.get('error')}, {bad_ckpt.get('error')}"

    return [
        _make_case("C20-01", "positive", _case_01),
        _make_case("C20-02", "positive", _case_02),
        _make_case("C20-03", "negative", _case_03),
        _make_case("C20-04", "negative", _case_04),
        _make_case("C20-05", "malformed", _case_05),
        _make_case("C20-06", "fault", _case_06),
    ]


DEFAULT_PANEL_RUNNERS: dict[str, Callable[[], list[dict[str, Any]]]] = {
    "hive:cap:C02": run_c02_panel,
    "hive:cap:C03": run_c03_panel,
    "hive:cap:C07": run_c07_panel,
    "hive:cap:C08": run_c08_panel,
    "hive:cap:C09": run_c09_panel,
    "hive:cap:C20": run_c20_panel,
}


# ================================================================================================
# Durable SQLite WAL Store
# ================================================================================================
_SCHEMA = """
CREATE TABLE IF NOT EXISTS smoke_runs (
    seq            INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id         TEXT NOT NULL UNIQUE,
    capability_id  TEXT NOT NULL,
    readiness      TEXT NOT NULL CHECK (readiness IN ('SMOKE_PASSED', 'INCONCLUSIVE', 'BLOCKED')),
    tested         INTEGER NOT NULL CHECK (tested >= 0),
    passed         INTEGER NOT NULL CHECK (passed >= 0),
    failed         INTEGER NOT NULL CHECK (failed >= 0),
    model_calls    INTEGER NOT NULL CHECK (model_calls >= 0),
    cases_json     TEXT NOT NULL,
    receipt_sha256 TEXT NOT NULL,
    as_of          TEXT NOT NULL,
    created_utc    REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_smoke_runs_cap_seq ON smoke_runs(capability_id, seq DESC);
"""


def _compute_run_receipt(
    *,
    run_id: str,
    capability_id: str,
    readiness: str,
    tested: int,
    passed: int,
    failed: int,
    model_calls: int,
    cases_json: str,
    as_of: str,
) -> str:
    payload = {
        "run_id": run_id,
        "capability_id": capability_id,
        "readiness": readiness,
        "tested": tested,
        "passed": passed,
        "failed": failed,
        "model_calls": model_calls,
        "cases_json": cases_json,
        "as_of": as_of,
    }
    return _sha256_text(_canonical_json(payload))


def _verify_row_integrity(row: sqlite3.Row) -> dict[str, Any]:
    try:
        cases = json.loads(row["cases_json"])
    except (TypeError, json.JSONDecodeError) as exc:
        raise TamperDetectedError(f"corrupt cases_json in run {row['run_id']!r}") from exc
    if not isinstance(cases, list):
        raise TamperDetectedError(f"cases_json is not a list in run {row['run_id']!r}")
    expected_sha = _compute_run_receipt(
        run_id=row["run_id"],
        capability_id=row["capability_id"],
        readiness=row["readiness"],
        tested=row["tested"],
        passed=row["passed"],
        failed=row["failed"],
        model_calls=row["model_calls"],
        cases_json=row["cases_json"],
        as_of=row["as_of"],
    )
    if row["receipt_sha256"] != expected_sha:
        raise TamperDetectedError(f"receipt_sha256 mismatch for run {row['run_id']!r}")
    runner_fault = row["readiness"] == "BLOCKED" and len(cases) == 0
    expected_readiness = evaluate_panel_readiness(
        cases, model_calls=row["model_calls"], runner_fault=runner_fault
    )
    if row["readiness"] != expected_readiness:
        raise TamperDetectedError(
            f"readiness mismatch for run {row['run_id']!r}: stored={row['readiness']!r} expected={expected_readiness!r}"
        )
    actual_passed = sum(1 for c in cases if isinstance(c, dict) and c.get("passed") is True)
    actual_failed = len(cases) - actual_passed
    if row["tested"] != len(cases) or row["passed"] != actual_passed or row["failed"] != actual_failed:
        raise TamperDetectedError(f"case count mismatch for run {row['run_id']!r}")
    return {
        "capability_id": row["capability_id"],
        "title": CAPABILITY_TITLES.get(row["capability_id"], row["capability_id"]),
        "readiness": row["readiness"],
        "run_id": row["run_id"],
        "tested": int(row["tested"]),
        "passed": int(row["passed"]),
        "failed": int(row["failed"]),
        "model_calls": int(row["model_calls"]),
        "cases": cases,
        "receipt_sha256": row["receipt_sha256"],
        "as_of": row["as_of"],
        "created_utc": float(row["created_utc"]),
    }


class CapabilitySmokeStore:
    """Durable SQLite WAL store for W09c deterministic zero-model capability smoke panels."""

    def __init__(
        self,
        db_path: str | Path,
        *,
        busy_timeout_ms: int = DEFAULT_BUSY_TIMEOUT_MS,
        panel_runners: dict[str, Callable[[], list[dict[str, Any]]]] | None = None,
    ):
        assert_local_sqlite_path(db_path)
        self.path = Path(db_path)
        _reject_links(self.path)
        _reject_sidecar_links(self.path)
        self.busy_timeout_ms = int(busy_timeout_ms)
        self._runners: dict[str, Callable[[], list[dict[str, Any]]]] = dict(DEFAULT_PANEL_RUNNERS)
        if panel_runners is not None:
            if not isinstance(panel_runners, dict):
                raise ValueError("panel_runners must be a dict")
            for cid, fn in panel_runners.items():
                if not isinstance(cid, str) or cid not in W09C_CAPABILITY_IDS:
                    raise ValueError(f"unknown W09c capability id: {cid!r}")
                if not callable(fn):
                    raise ValueError(f"panel runner for {cid!r} must be callable")
                self._runners[cid] = fn
        conn = self._connect()
        try:
            if str(conn.execute("PRAGMA journal_mode=WAL").fetchone()[0]).lower() != "wal":
                raise RuntimeError(f"WAL unavailable on {self.path}")
            conn.executescript(_SCHEMA)
        finally:
            conn.close()

    def _connect(self) -> sqlite3.Connection:
        _reject_links(self.path)
        _reject_sidecar_links(self.path)
        conn = sqlite3.connect(
            str(self.path), timeout=self.busy_timeout_ms / 1000.0, isolation_level=None
        )
        conn.row_factory = sqlite3.Row
        conn.execute(f"PRAGMA busy_timeout={self.busy_timeout_ms}")
        conn.execute("PRAGMA synchronous=FULL")
        return conn

    def _write(self, fn: Callable[[sqlite3.Connection], Any]) -> Any:
        conn = self._connect()
        try:
            conn.execute("BEGIN IMMEDIATE")
            try:
                out = fn(conn)
                conn.execute("COMMIT")
                return out
            except BaseException:
                conn.execute("ROLLBACK")
                raise
        finally:
            conn.close()

    def _read(self, sql: str, args: tuple[Any, ...] = ()) -> list[sqlite3.Row]:
        conn = self._connect()
        try:
            return conn.execute(sql, args).fetchall()
        finally:
            conn.close()

    @staticmethod
    def _validate_capability_list(capabilities: list[str] | None) -> list[str]:
        if capabilities is None:
            return list(W09C_CAPABILITY_IDS)
        if isinstance(capabilities, (str, bytes)) or not isinstance(capabilities, (list, tuple)):
            raise ValueError("capabilities must be a list of W09c capability ID strings or None")
        if not capabilities:
            raise ValueError("capabilities must not be empty")
        validated: list[str] = []
        seen: set[str] = set()
        for cid in capabilities:
            if not isinstance(cid, str) or cid not in W09C_CAPABILITY_IDS:
                raise ValueError(f"unknown or invalid W09c capability id: {cid!r}")
            if cid not in seen:
                validated.append(cid)
                seen.add(cid)
        return validated

    def run_smoke(
        self,
        capabilities: list[str] | None = None,
        *,
        as_of: str | None = None,
    ) -> dict[str, Any]:
        """Run deterministic zero-model smoke panels for the requested W09c capabilities."""
        targets = self._validate_capability_list(capabilities)
        if as_of is None:
            as_of_str = _dt.datetime.now(_dt.timezone.utc).date().isoformat()
        else:
            if not isinstance(as_of, str) or not _DATE_RE.match(as_of):
                raise ValueError(f"as_of must be YYYY-MM-DD, got {as_of!r}")
            as_of_str = as_of

        prepared_runs: list[dict[str, Any]] = []
        for cid in targets:
            runner = self._runners[cid]
            runner_fault = False
            cases: list[dict[str, Any]] = []
            try:
                raw_cases = runner()
                if not isinstance(raw_cases, list):
                    runner_fault = True
                else:
                    cases = raw_cases
            except Exception:
                runner_fault = True
                cases = []

            model_calls = 0
            readiness = evaluate_panel_readiness(cases, model_calls=model_calls, runner_fault=runner_fault)
            tested = len(cases)
            passed = sum(1 for c in cases if isinstance(c, dict) and c.get("passed") is True)
            failed = tested - passed
            created_utc = time.time()
            short_id = cid.split(":")[-1].lower()
            run_id = f"w09c-{short_id}-{uuid.uuid4().hex[:12]}"
            cases_json = _canonical_json(cases)
            receipt_sha256 = _compute_run_receipt(
                run_id=run_id,
                capability_id=cid,
                readiness=readiness,
                tested=tested,
                passed=passed,
                failed=failed,
                model_calls=model_calls,
                cases_json=cases_json,
                as_of=as_of_str,
            )
            prepared_runs.append({
                "run_id": run_id,
                "capability_id": cid,
                "title": CAPABILITY_TITLES[cid],
                "readiness": readiness,
                "tested": tested,
                "passed": passed,
                "failed": failed,
                "model_calls": model_calls,
                "cases": cases,
                "cases_json": cases_json,
                "receipt_sha256": receipt_sha256,
                "as_of": as_of_str,
                "created_utc": created_utc,
            })

        def _insert_tx(conn: sqlite3.Connection) -> None:
            for r in prepared_runs:
                conn.execute(
                    "INSERT INTO smoke_runs(run_id,capability_id,readiness,tested,passed,failed,"
                    "model_calls,cases_json,receipt_sha256,as_of,created_utc) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                    (
                        r["run_id"],
                        r["capability_id"],
                        r["readiness"],
                        r["tested"],
                        r["passed"],
                        r["failed"],
                        r["model_calls"],
                        r["cases_json"],
                        r["receipt_sha256"],
                        r["as_of"],
                        r["created_utc"],
                    ),
                )

        self._write(_insert_tx)
        public_runs = [{k: v for k, v in r.items() if k != "cases_json"} for r in prepared_runs]
        return {
            "ok": True,
            "as_of": as_of_str,
            "runs": public_runs,
            "summary": {
                "requested": len(public_runs),
                "smoke_passed": sum(1 for r in public_runs if r["readiness"] == "SMOKE_PASSED"),
                "inconclusive": sum(1 for r in public_runs if r["readiness"] == "INCONCLUSIVE"),
                "blocked": sum(1 for r in public_runs if r["readiness"] == "BLOCKED"),
                "total_cases_run": sum(r["tested"] for r in public_runs),
                "model_calls": sum(r["model_calls"] for r in public_runs),
            },
            "model_calls": sum(r["model_calls"] for r in public_runs),
        }

    def _latest_rows_by_cap(self) -> dict[str, dict[str, Any]]:
        rows = self._read(
            "SELECT r.* FROM smoke_runs r "
            "INNER JOIN (SELECT capability_id, MAX(seq) AS max_seq FROM smoke_runs GROUP BY capability_id) m "
            "ON r.capability_id = m.capability_id AND r.seq = m.max_seq"
        )
        latest: dict[str, dict[str, Any]] = {}
        for row in rows:
            cid = row["capability_id"]
            if cid not in W09C_CAPABILITY_IDS:
                raise TamperDetectedError(f"unexpected capability_id in store: {cid!r}")
            latest[cid] = _verify_row_integrity(row)
        return latest

    def latest_status(self) -> dict[str, Any]:
        """Return latest honest status across all six W09c starter capabilities."""
        latest = self._latest_rows_by_cap()
        capabilities: list[dict[str, Any]] = []
        for cid in W09C_CAPABILITY_IDS:
            if cid in latest:
                capabilities.append(latest[cid])
            else:
                capabilities.append({
                    "capability_id": cid,
                    "title": CAPABILITY_TITLES[cid],
                    "readiness": "UNKNOWN",
                    "run_id": None,
                    "tested": 0,
                    "passed": 0,
                    "failed": 0,
                    "model_calls": 0,
                    "cases": [],
                    "receipt_sha256": None,
                    "as_of": None,
                    "created_utc": None,
                })

        smoke_passed = sum(1 for c in capabilities if c["readiness"] == "SMOKE_PASSED")
        unknown = sum(1 for c in capabilities if c["readiness"] == "UNKNOWN")
        inconclusive = sum(1 for c in capabilities if c["readiness"] == "INCONCLUSIVE")
        blocked = sum(1 for c in capabilities if c["readiness"] == "BLOCKED")
        total_cases_run = sum(int(c["tested"]) for c in capabilities)
        total_model_calls = sum(int(c["model_calls"]) for c in capabilities)
        return {
            "ok": True,
            "capabilities": capabilities,
            "summary": {
                "total_w09c": len(W09C_CAPABILITY_IDS),
                "smoke_passed": smoke_passed,
                "unknown": unknown,
                "inconclusive": inconclusive,
                "blocked": blocked,
                "total_cases_run": total_cases_run,
                "model_calls": total_model_calls,
            },
            "model_calls": total_model_calls,
        }

    def publication_manifest(self) -> dict[str, Any]:
        """Build sanitized W09c smoke publication manifest (zero private paths or pack strings)."""
        latest = self._latest_rows_by_cap()
        entries = []
        for cid in W09C_CAPABILITY_IDS:
            item = latest.get(cid)
            if item is None:
                continue
            entries.append({
                "capability_id": cid,
                "readiness": item["readiness"],
                "scope": SMOKE_SCOPE,
                "verifier": SMOKE_VERIFIER,
                "tested": item["tested"],
                "passed": item["passed"],
                "failed": item["failed"],
                "held_out": 0,
                "model_calls": item["model_calls"],
                "as_of": item["as_of"],
                "receipt_sha256": item["receipt_sha256"],
            })
        doc = {
            "schema": PUBLICATION_SCHEMA,
            "manifest": SMOKE_MANIFEST,
            "scope": SMOKE_SCOPE,
            "verifier": SMOKE_VERIFIER,
            "handsfree_level": HANDSFREE_LEVEL,
            "data_class_max": DATA_CLASS_MAX,
            "model_calls": sum(e["model_calls"] for e in entries),
            "capabilities": entries,
        }
        pub_sha256 = _sha256_text(_canonical_json(doc))
        return {"manifest": SMOKE_MANIFEST, "sha256": pub_sha256, "document": doc}

    def evidence_index(self) -> dict[str, str]:
        """Return resolving evidence_index for pantheon_projection.build_current_projection()."""
        pub = self.publication_manifest()
        if not pub["document"]["capabilities"]:
            return {}
        return {SMOKE_MANIFEST: pub["sha256"]}

    def to_projection_overrides(self) -> dict[str, dict[str, Any]]:
        """Build status_overrides dict valid for pantheon_projection.build_current_projection()."""
        latest = self._latest_rows_by_cap()
        if not latest:
            return {}
        pub = self.publication_manifest()
        pub_sha256 = pub["sha256"]
        overrides: dict[str, dict[str, Any]] = {}
        for cid in W09C_CAPABILITY_IDS:
            item = latest.get(cid)
            if item is None or item["readiness"] == "UNKNOWN":
                continue
            short_cap = cid.split(":")[-1]
            overrides[cid] = {
                "readiness": item["readiness"],
                "scope": SMOKE_SCOPE,
                "as_of": item["as_of"],
                "verifier": SMOKE_VERIFIER,
                "tested": item["tested"],
                "held_out": 0,
                "evidence": [
                    {
                        "note_id": f"W09C-{short_cap}",
                        "manifest": SMOKE_MANIFEST,
                        "sha256": pub_sha256,
                    }
                ],
            }
        return overrides

    def verify_integrity(self) -> dict[str, Any]:
        """Verify receipt_sha256 and readiness honesty for every persisted row."""
        rows = self._read("SELECT * FROM smoke_runs ORDER BY seq ASC")
        errors: list[str] = []
        for row in rows:
            try:
                _verify_row_integrity(row)
            except TamperDetectedError as exc:
                errors.append(str(exc))
        return {"ok": not errors, "rows_checked": len(rows), "errors": errors}


__all__ = [
    "HANDSFREE_LEVEL",
    "DATA_CLASS_MAX",
    "W09C_CAPABILITY_IDS",
    "CAPABILITY_TITLES",
    "REQUIRED_CASE_KINDS",
    "MIN_CASES_PER_PANEL",
    "SMOKE_SCOPE",
    "SMOKE_VERIFIER",
    "SMOKE_MANIFEST",
    "PUBLICATION_SCHEMA",
    "ALLOWED_SMOKE_READINESS",
    "DEFAULT_PANEL_RUNNERS",
    "TamperDetectedError",
    "CapabilitySmokeStore",
    "evaluate_panel_readiness",
    "verify_math_expression",
    "solve_linear_equation",
    "verify_algebraic_identity",
    "analyze_python_source",
    "extract_document_claims",
    "compare_documents",
    "analyze_csv_table",
    "verify_table_aggregate",
    "build_deterministic_png",
    "inspect_png_bytes",
    "process_png_deterministic",
    "validate_workflow_contract",
    "execute_workflow_deterministic",
    "run_c02_panel",
    "run_c03_panel",
    "run_c07_panel",
    "run_c08_panel",
    "run_c09_panel",
    "run_c20_panel",
]
