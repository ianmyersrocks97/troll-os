"""Shared arithmetic for the utility adapter and its isolated worker.

Keep this module independent of the adapter package. Importing its registry
also starts the 3D stack before the worker can accept calculator requests.
"""
from __future__ import annotations

import re
from typing import Any


_FORBIDDEN_EXPR_RE = re.compile(r"__|import|exec|eval|open|lambda|getattr|setattr|class|globals|locals", re.IGNORECASE)


def _safe_parse_sympy(expression: str) -> Any:
    expr_str = str(expression or "").strip()
    if not expr_str or len(expr_str) > 512:
        raise ValueError("expression must be 1..512 characters")
    if _FORBIDDEN_EXPR_RE.search(expr_str):
        raise ValueError("expression contains forbidden identifier")
    # Only math requests need the symbolic engine. Give each parse its own namespace.
    import sympy as sp
    from sympy.parsing.sympy_parser import parse_expr, standard_transformations

    allowed_locals: dict[str, Any] = {
        "pi": sp.pi,
        "E": sp.E,
        "e": sp.E,
        "I": sp.I,
        "oo": sp.oo,
        "sqrt": sp.sqrt,
        "sin": sp.sin,
        "cos": sp.cos,
        "tan": sp.tan,
        "asin": sp.asin,
        "acos": sp.acos,
        "atan": sp.atan,
        "sinh": sp.sinh,
        "cosh": sp.cosh,
        "tanh": sp.tanh,
        "exp": sp.exp,
        "log": sp.log,
        "ln": sp.log,
        "abs": sp.Abs,
        "Abs": sp.Abs,
        "factorial": sp.factorial,
        "floor": sp.floor,
        "ceiling": sp.ceiling,
        "Rational": sp.Rational,
        "x": sp.Symbol("x"),
        "y": sp.Symbol("y"),
        "z": sp.Symbol("z"),
        "t": sp.Symbol("t"),
    }

    safe_globals: dict[str, Any] = {
        "__builtins__": {},
        "Integer": sp.Integer,
        "Float": sp.Float,
        "Rational": sp.Rational,
        "Symbol": sp.Symbol,
        "Function": sp.Function,
    }
    return parse_expr(
        expr_str,
        local_dict=allowed_locals,
        global_dict=safe_globals,
        transformations=standard_transformations,
        evaluate=True,
    )


def evaluate_expression(expression: str, *, precision: int = 12) -> dict[str, Any]:
    """Safely evaluate arithmetic/scientific expressions with SymPy 1.14.0."""
    expr = _safe_parse_sympy(expression)
    import sympy as sp

    simplified = sp.simplify(expr)
    if simplified in (sp.zoo, sp.nan, sp.oo, -sp.oo):
        raise ZeroDivisionError(f"domain/singularity error evaluating {expression!r}: {simplified}")
    numeric_eval = simplified.evalf(int(precision))
    if numeric_eval.is_number and numeric_eval.is_real is False:
        raise ValueError(f"non-real domain result for {expression!r}: {numeric_eval}")
    numeric_float = float(numeric_eval) if numeric_eval.is_number else None
    return {
        "expression": expression,
        "exact": str(simplified),
        "numeric_str": str(numeric_eval),
        "numeric": numeric_float,
        "precision": int(precision),
        "sympy_version": sp.__version__,
    }


def symbolic_calculus(
    expression: str,
    operation: str,
    *,
    variable: str = "x",
) -> dict[str, Any]:
    """Evaluate symbolic diff, integrate, simplify, solve, factor, or expand via SymPy."""
    if variable not in {"x", "y", "z", "t"}:
        raise ValueError(f"unsupported variable {variable!r}; use one of x, y, z, t")
    import sympy as sp

    var = sp.Symbol(variable)
    expr = _safe_parse_sympy(expression)
    op = str(operation).strip().lower()
    if op == "diff":
        res: Any = sp.diff(expr, var)
    elif op == "integrate":
        res = sp.integrate(expr, var)
    elif op == "simplify":
        res = sp.simplify(expr)
    elif op == "expand":
        res = sp.expand(expr)
    elif op == "factor":
        res = sp.factor(expr)
    elif op == "solve":
        res = sp.solve(expr, var)
    else:
        raise ValueError(f"unsupported symbolic operation: {operation!r}")
    return {
        "expression": expression,
        "operation": op,
        "variable": variable,
        "result": [str(r) for r in res] if isinstance(res, list) else str(res),
        "sympy_version": sp.__version__,
    }
