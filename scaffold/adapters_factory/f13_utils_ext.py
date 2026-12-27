"""Focus 13 Wave 1 — Lane 4: Utilities, Focus Chronometer, RAM Clipboard, Offline Currency & Pure-Python QR SVG.

Charter enforcement (Charter §3A, §3B, §5.1, §12, B1, B7):
- B1 Reuse: Imports and wraps deterministic calculators/converters directly from
  `scaffold.adapters_factory.utility_suite` without rebuilding them.
- B7 Isolation: FocusChronometer maintains timers & stopwatches strictly in-memory or
  in `<state_dir>/chronometer.json`, completely isolated from the legacy wake-up subsystem.
- Claude Audit §2 (RAM Clipboard): EphemeralClipboardHistory is OFF by default, strictly
  in-memory RAM only (never persisted to disk or SQLite), enforces bounded TTL (default 300s,
  max 3600s), and blocks any entry carrying password-manager or secret hints.
- Claude Audit §2 (Offline Currency): Uses ONLY user-supplied exchange rates with zero
  network calls and explicit provenance `"user_supplied_rates_offline"`.
- Pure-Python Offline QR SVG: ISO/IEC 18004 Version 1-4 byte-mode QR encoder with GF(256)
  Reed-Solomon ECC and strict-CSP SVG output (`<svg><rect/></svg>`, zero scripts/external refs).
- Wayland Keyboard Macros: Explicitly PARKED per security policy.
"""
from __future__ import annotations

import ast
import atexit
import hashlib
import json
import math
import os
from pathlib import Path
import queue
import re
import secrets
import subprocess
import sys
import tempfile
import threading
import time
from datetime import datetime, timezone
from decimal import Decimal, DecimalException, InvalidOperation, Overflow, ROUND_HALF_UP
from typing import Any, Callable

from scaffold.adapters_factory.utility_suite import (
    calculate_date_duration,
    compute_loan_amortization,
    convert_number_base,
    convert_text_encoding,
    convert_timezone,
    convert_units,
    evaluate_expression,
    generate_secret,
)

_ORIG_EVALUATE_EXPRESSION = evaluate_expression
_REPO_ROOT_STR = str(Path(__file__).resolve().parents[2])

CHARTER_SECTION = "§12"
HANDSFREE_LEVEL = "H2"
DATA_CLASS_MAX = "P1"

REGISTRY_ENTRY: dict[str, Any] = {
    "id": "adapters_factory.f13_utils_ext",
    "role_id": "craft",
    "charter_section": CHARTER_SECTION,
    "charter_subsections": ["3A", "3B", "5.1", "12", "B1", "B7"],
    "data_class_max": DATA_CLASS_MAX,
    "emits_provenance": True,
    "handsfree_level": HANDSFREE_LEVEL,
    "interruption_class": "timely",
    "risk_tier": 0,
    "offline_only": True,
}

__all__ = [
    "CHARTER_SECTION",
    "DATA_CLASS_MAX",
    "HANDSFREE_LEVEL",
    "REGISTRY_ENTRY",
    # B1 utility_suite re-exports
    "evaluate_expression",
    "safe_evaluate_expression",
    "convert_units",
    "convert_timezone",
    "calculate_date_duration",
    "generate_secret",
    "convert_number_base",
    "convert_text_encoding",
    "compute_loan_amortization",
    # B7 Focus Chronometer
    "FocusChronometer",
    # Claude Audit §2 RAM-only TTL Clipboard
    "EphemeralClipboardHistory",
    "PASSWORD_MANAGER_HINTS",
    # Claude Audit §2 Offline Currency
    "convert_currency_offline",
    # Pure-Python Offline QR SVG
    "generate_qr_svg",
    # Parked Wayland Keyboard Macros
    "macros_status",
]


def _wall_iso(wall_ts: float) -> str:
    return datetime.fromtimestamp(float(wall_ts), tz=timezone.utc).isoformat(timespec="seconds")


# ---------------------------------------------------------------------------
# 0. Bounded Safe Expression Evaluation (B3 — Anti-Power-Tower / Timeout Guard)
# ---------------------------------------------------------------------------

_MAX_EXPR_CHARS = 256
_MAX_EXPR_AST_NODES = 64
_MAX_EXPR_AST_DEPTH = 16
_MAX_LITERAL_ABS = 1_000_000_000_000_000
_MAX_CONST_INTERMEDIATE = 1e18
_MAX_POW_EXPONENT = 1000
_MAX_SYMBOLIC_POW_EXPONENT = 12
_MAX_POW_BASE = 1_000_000_000
_MAX_POW_LOG10 = 400.0
_MAX_FACTORIAL_ARG = 200
_MAX_EXP_ARG = 1000

_ALLOWED_CALC_NAMES = frozenset({"pi", "E", "e"})
_ALLOWED_CALC_FUNCS = frozenset({
    "sqrt",
    "sin",
    "cos",
    "tan",
    "asin",
    "acos",
    "atan",
    "sinh",
    "cosh",
    "tanh",
    "exp",
    "log",
    "ln",
    "abs",
    "Abs",
    "factorial",
    "floor",
    "ceiling",
    "Rational",
    "pow",
})

_ALLOWED_CALC_BINOPS = (ast.Add, ast.Sub, ast.Mult, ast.Div, ast.FloorDiv, ast.Mod, ast.Pow)
_ALLOWED_CALC_UNARYOPS = (ast.UAdd, ast.USub)
_ALLOWED_CALC_NODE_TYPES = (
    ast.Expression,
    ast.BinOp,
    ast.UnaryOp,
    ast.Call,
    ast.Name,
    ast.Constant,
    ast.Load,
    *_ALLOWED_CALC_BINOPS,
    *_ALLOWED_CALC_UNARYOPS,
)


def _try_eval_const_num(node: ast.AST) -> int | float | None:
    """Safely evaluate bounded constant numeric sub-trees (without growth ops) for fail-closed bound checks."""
    if isinstance(node, ast.Constant):
        if isinstance(node.value, bool) or not isinstance(node.value, (int, float)):
            return None
        if isinstance(node.value, float) and not math.isfinite(node.value):
            return None
        if abs(node.value) > _MAX_LITERAL_ABS:
            return None
        return node.value
    if isinstance(node, ast.Name):
        if node.id == "pi":
            return math.pi
        if node.id in ("e", "E"):
            return math.e
        return None
    if isinstance(node, ast.UnaryOp):
        inner = _try_eval_const_num(node.operand)
        if inner is None:
            return None
        if isinstance(node.op, ast.UAdd):
            return +inner
        if isinstance(node.op, ast.USub):
            return -inner
        return None
    if isinstance(node, ast.BinOp) and not isinstance(node.op, ast.Pow):
        left = _try_eval_const_num(node.left)
        right = _try_eval_const_num(node.right)
        if left is None or right is None:
            return None
        try:
            if isinstance(node.op, ast.Add):
                val: int | float = left + right
            elif isinstance(node.op, ast.Sub):
                val = left - right
            elif isinstance(node.op, ast.Mult):
                val = left * right
            elif isinstance(node.op, ast.Div):
                if right == 0:
                    return None
                val = left / right
            elif isinstance(node.op, ast.FloorDiv):
                if right == 0:
                    return None
                val = left // right
            elif isinstance(node.op, ast.Mod):
                if right == 0:
                    return None
                val = left % right
            else:
                return None
        except (OverflowError, ZeroDivisionError, ValueError):
            return None
        if not math.isfinite(val) or abs(val) > _MAX_CONST_INTERMEDIATE:
            return None
        return val
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and not node.keywords:
        fname = node.func.id
        fname_l = fname.lower()
        args_vals = [_try_eval_const_num(a) for a in node.args]
        if any(v is None for v in args_vals):
            return None
        try:
            if fname_l == "abs" and len(args_vals) == 1:
                out: int | float = abs(args_vals[0])  # type: ignore[arg-type]
            elif fname_l == "floor" and len(args_vals) == 1:
                out = math.floor(args_vals[0])  # type: ignore[arg-type]
            elif fname_l == "ceiling" and len(args_vals) == 1:
                out = math.ceil(args_vals[0])  # type: ignore[arg-type]
            elif fname_l == "sqrt" and len(args_vals) == 1:
                v = float(args_vals[0])  # type: ignore[arg-type]
                if v < 0:
                    return None
                out = math.sqrt(v)
            elif fname_l == "sin" and len(args_vals) == 1:
                out = math.sin(float(args_vals[0]))  # type: ignore[arg-type]
            elif fname_l == "cos" and len(args_vals) == 1:
                out = math.cos(float(args_vals[0]))  # type: ignore[arg-type]
            elif fname_l == "tan" and len(args_vals) == 1:
                out = math.tan(float(args_vals[0]))  # type: ignore[arg-type]
            elif fname_l == "asin" and len(args_vals) == 1:
                v = float(args_vals[0])  # type: ignore[arg-type]
                if v < -1.0 or v > 1.0:
                    return None
                out = math.asin(v)
            elif fname_l == "acos" and len(args_vals) == 1:
                v = float(args_vals[0])  # type: ignore[arg-type]
                if v < -1.0 or v > 1.0:
                    return None
                out = math.acos(v)
            elif fname_l == "atan" and len(args_vals) == 1:
                out = math.atan(float(args_vals[0]))  # type: ignore[arg-type]
            elif fname_l == "tanh" and len(args_vals) == 1:
                out = math.tanh(float(args_vals[0]))  # type: ignore[arg-type]
            elif fname_l in ("log", "ln") and len(args_vals) == 1:
                v = float(args_vals[0])  # type: ignore[arg-type]
                if v <= 0.0:
                    return None
                out = math.log(v)
            elif fname == "Rational" and len(args_vals) == 1:
                out = float(args_vals[0])  # type: ignore[arg-type]
            elif fname == "Rational" and len(args_vals) == 2:
                denom = args_vals[1]
                if denom == 0:
                    return None
                out = float(args_vals[0]) / float(denom)  # type: ignore[arg-type]
            else:
                return None
        except (OverflowError, ZeroDivisionError, ValueError):
            return None
        if not math.isfinite(out) or abs(out) > _MAX_CONST_INTERMEDIATE:
            return None
        return out
    return None


def _contains_growth_op(node: ast.AST) -> bool:
    for sub in ast.walk(node):
        if isinstance(sub, ast.BinOp) and isinstance(sub.op, ast.Pow):
            return True
        if isinstance(sub, ast.Call) and isinstance(sub.func, ast.Name):
            if sub.func.id.lower() in {"pow", "factorial", "exp", "sinh", "cosh"}:
                return True
    return False


def _check_pow_bounds(base_node: ast.AST, exp_node: ast.AST, *, in_pow: bool) -> None:
    """Fail-closed magnitude validation for `base ** exp` and `pow(base, exp)`."""
    if in_pow:
        raise ValueError("nested exponentiation / power towers are not permitted")
    if _contains_growth_op(exp_node):
        raise ValueError("nested exponentiation or growth function inside exponent is not permitted")
    if _contains_growth_op(base_node):
        raise ValueError("nested exponentiation or growth function inside base is not permitted")

    exp_val = _try_eval_const_num(exp_node)
    if exp_val is None or not math.isfinite(exp_val):
        raise ValueError("exponent must evaluate to a bounded finite constant")
    if abs(exp_val) > _MAX_POW_EXPONENT:
        raise ValueError(f"exponent magnitude exceeds limit ({_MAX_POW_EXPONENT})")

    base_val = _try_eval_const_num(base_node)
    if base_val is None:
        # Symbolic base (e.g. (x + 1)**3): enforce tight integer exponent cap
        if abs(exp_val) > _MAX_SYMBOLIC_POW_EXPONENT or not float(exp_val).is_integer():
            raise ValueError(
                f"symbolic exponentiation requires integer exponent with magnitude <= {_MAX_SYMBOLIC_POW_EXPONENT}"
            )
        return
    if not math.isfinite(base_val) or abs(base_val) > _MAX_POW_BASE:
        raise ValueError(f"exponentiation base magnitude exceeds limit ({_MAX_POW_BASE})")
    if abs(base_val) > 1.0 and abs(exp_val) > 0.0:
        est_log10 = abs(float(exp_val)) * math.log10(abs(float(base_val)))
        if est_log10 > _MAX_POW_LOG10:
            raise ValueError(f"exponentiation result magnitude exceeds limit (10^{int(_MAX_POW_LOG10)})")


def _validate_expression_ast(expression: str) -> str:
    if not isinstance(expression, str):
        raise ValueError("expression must be a string")
    expr_str = expression.strip()
    if not expr_str or len(expr_str) > _MAX_EXPR_CHARS:
        raise ValueError(f"expression must be 1..{_MAX_EXPR_CHARS} characters")

    # Reject raw postfix factorial notation or oversized n! before AST parsing
    if "!" in expr_str:
        raise ValueError("postfix '!' factorial notation is not permitted; use factorial(n) with n <= 200")

    # Normalize '^' to '**' for AST inspection so power towers using '^' are caught too
    ast_src = expr_str.replace("^", "**")
    try:
        tree = ast.parse(ast_src, mode="eval")
    except SyntaxError as exc:
        raise ValueError(f"invalid expression syntax: {exc.msg}") from exc

    node_count = 0
    max_depth = 0

    def _walk(node: ast.AST, depth: int, in_pow: bool, in_factorial: bool, is_call_func: bool = False) -> None:
        nonlocal node_count, max_depth
        node_count += 1
        if node_count > _MAX_EXPR_AST_NODES:
            raise ValueError(f"expression exceeds maximum AST node limit ({_MAX_EXPR_AST_NODES})")
        if depth > _MAX_EXPR_AST_DEPTH:
            raise ValueError(f"expression exceeds maximum AST depth ({_MAX_EXPR_AST_DEPTH})")
        if depth > max_depth:
            max_depth = depth

        if not isinstance(node, _ALLOWED_CALC_NODE_TYPES):
            raise ValueError(f"unsupported expression syntax: {type(node).__name__}")

        if isinstance(node, ast.Constant):
            if isinstance(node.value, bool) or not isinstance(node.value, (int, float)):
                raise ValueError("only numeric literals are permitted in expressions")
            if isinstance(node.value, float) and not math.isfinite(node.value):
                raise ValueError("non-finite literal is not permitted")
            if abs(node.value) > _MAX_LITERAL_ABS:
                raise ValueError(f"numeric literal exceeds maximum magnitude ({_MAX_LITERAL_ABS})")

        elif isinstance(node, ast.Name) and not is_call_func:
            if node.id not in _ALLOWED_CALC_NAMES:
                raise ValueError(f"unsupported identifier in math expression: {node.id!r}")

        next_in_pow = in_pow
        next_in_factorial = in_factorial

        if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Pow):
            _check_pow_bounds(node.left, node.right, in_pow=in_pow)
            next_in_pow = True

        elif isinstance(node, ast.Call):
            if not isinstance(node.func, ast.Name):
                raise ValueError("only direct named math function calls are permitted")
            if node.keywords:
                raise ValueError("keyword arguments are not permitted in math expressions")
            fname = node.func.id
            if fname not in _ALLOWED_CALC_FUNCS:
                raise ValueError(f"unsupported math function: {fname!r}")
            fname_l = fname.lower()
            if fname_l == "pow":
                if len(node.args) != 2:
                    raise ValueError("pow() requires exactly 2 arguments")
                _check_pow_bounds(node.args[0], node.args[1], in_pow=in_pow)
                next_in_pow = True
            elif fname_l == "factorial":
                if in_factorial:
                    raise ValueError("nested factorial is not permitted")
                if len(node.args) != 1:
                    raise ValueError("factorial() requires exactly 1 argument")
                if _contains_growth_op(node.args[0]):
                    raise ValueError("exponentiation or nested growth inside factorial() is not permitted")
                arg_val = _try_eval_const_num(node.args[0])
                if arg_val is None or not math.isfinite(arg_val):
                    raise ValueError(
                        f"factorial() requires a bounded constant numeric argument in 0..{_MAX_FACTORIAL_ARG}"
                    )
                if arg_val < 0 or arg_val > _MAX_FACTORIAL_ARG:
                    raise ValueError(f"factorial argument must be in 0..{_MAX_FACTORIAL_ARG}")
                next_in_factorial = True
            elif fname_l in ("exp", "sinh", "cosh"):
                if len(node.args) != 1:
                    raise ValueError(f"{fname}() requires exactly 1 argument")
                if _contains_growth_op(node.args[0]):
                    raise ValueError(f"nested growth inside {fname}() is not permitted")
                arg_val = _try_eval_const_num(node.args[0])
                if arg_val is None or not math.isfinite(arg_val):
                    raise ValueError(
                        f"{fname}() requires a bounded constant numeric argument (magnitude <= {_MAX_EXP_ARG})"
                    )
                if abs(arg_val) > _MAX_EXP_ARG:
                    raise ValueError(f"{fname}() argument magnitude exceeds limit ({_MAX_EXP_ARG})")
            elif fname == "Rational":
                if len(node.args) not in (1, 2):
                    raise ValueError("Rational() requires 1 or 2 arguments")
                for a in node.args:
                    v = _try_eval_const_num(a)
                    if v is None or not math.isfinite(v) or abs(v) > _MAX_POW_BASE:
                        raise ValueError("Rational() arguments must be bounded finite constants")

        if isinstance(node, ast.Call):
            _walk(node.func, depth + 1, next_in_pow, next_in_factorial, is_call_func=True)
            for arg in node.args:
                _walk(arg, depth + 1, next_in_pow, next_in_factorial, is_call_func=False)
        else:
            for child in ast.iter_child_nodes(node):
                _walk(child, depth + 1, next_in_pow, next_in_factorial, is_call_func=False)

    _walk(tree, 0, False, False)
    return ast_src


_CALC_WORKER_SCRIPT = (
    "import json, sys\n"
    # Import the same evaluator as utility_suite without starting the media adapters.
    "from scaffold.expression_math import evaluate_expression\n"
    # Integer folding alone leaves the symbolic simplifier unloaded. Exercise
    # an irrational sum during the bounded, request-free startup so the first
    # symbolic input gets the same two-second computation budget as the next.
    "evaluate_expression('sqrt(2) + 1')\n"
    "sys.stdout.write(json.dumps({'ready': True}) + '\\n')\n"
    "sys.stdout.flush()\n"
    "for line in sys.stdin:\n"
    "    line = line.strip()\n"
    "    if not line:\n"
    "        continue\n"
    "    try:\n"
    "        req = json.loads(line)\n"
    "        res = evaluate_expression(req['expression'], precision=int(req.get('precision', 12)))\n"
    "        out = {'ok': True, 'value': res}\n"
    "    except ZeroDivisionError as exc:\n"
    "        out = {'ok': False, 'error_type': 'ZeroDivisionError', 'message': str(exc)}\n"
    "    except ValueError as exc:\n"
    "        out = {'ok': False, 'error_type': 'ValueError', 'message': str(exc)}\n"
    "    except Exception as exc:\n"
    "        out = {'ok': False, 'error_type': type(exc).__name__, 'message': str(exc)}\n"
    "    sys.stdout.write(json.dumps(out) + '\\n')\n"
    "    sys.stdout.flush()\n"
)


class _CalcSubprocessWorker:
    """Single-flight, hard-killable subprocess worker for SymPy evaluation.

    Prevents any runaway expression from holding the coordinator GIL, leaking memory,
    or piling up background threads that starve /api/stop.
    """

    def __init__(self) -> None:
        self._sem = threading.Semaphore(1)
        self._proc: subprocess.Popen[str] | None = None

    def _kill_proc(self) -> None:
        proc = self._proc
        self._proc = None
        if proc is None:
            return
        try:
            if proc.poll() is None:
                proc.kill()
            proc.wait(timeout=2.0)
        except Exception:
            pass
        for stream in (proc.stdin, proc.stdout, proc.stderr):
            if stream is not None:
                try:
                    stream.close()
                except Exception:
                    pass

    @staticmethod
    def _readline_with_timeout(stream: Any, timeout_sec: float) -> str | None:
        q: queue.Queue[str] = queue.Queue(maxsize=1)

        def _reader() -> None:
            try:
                q.put(stream.readline())
            except Exception:
                q.put("")

        t = threading.Thread(target=_reader, name="f13-calc-pipe", daemon=True)
        t.start()
        try:
            return q.get(timeout=timeout_sec)
        except queue.Empty:
            return None

    def _ensure_started(self, startup_timeout: float = 15.0) -> subprocess.Popen[str]:
        if self._proc is not None and self._proc.poll() is None:
            return self._proc
        self._kill_proc()
        env = dict(os.environ)
        existing_pp = env.get("PYTHONPATH", "")
        if _REPO_ROOT_STR not in existing_pp.split(os.pathsep):
            env["PYTHONPATH"] = (
                f"{_REPO_ROOT_STR}{os.pathsep}{existing_pp}" if existing_pp else _REPO_ROOT_STR
            )
        proc = subprocess.Popen(
            [sys.executable, "-B", "-u", "-c", _CALC_WORKER_SCRIPT],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            env=env,
        )
        self._proc = proc
        ready_line = self._readline_with_timeout(proc.stdout, startup_timeout)
        if not ready_line:
            self._kill_proc()
            raise RuntimeError("calculator worker subprocess failed to start")
        try:
            ready_obj = json.loads(ready_line)
        except ValueError as exc:
            self._kill_proc()
            raise RuntimeError(f"calculator worker returned invalid handshake: {exc}") from exc
        if not ready_obj.get("ready"):
            self._kill_proc()
            raise RuntimeError("calculator worker handshake rejected")
        return proc

    def evaluate(self, expression: str, *, precision: int, timeout_sec: float) -> dict[str, Any]:
        acquired = self._sem.acquire(blocking=False)
        if not acquired:
            raise TimeoutError("calculator worker busy; try again shortly")
        try:
            proc = self._ensure_started()
            assert proc.stdin is not None and proc.stdout is not None
            payload = json.dumps({"expression": expression, "precision": precision}) + "\n"
            try:
                proc.stdin.write(payload)
                proc.stdin.flush()
            except OSError:
                self._kill_proc()
                proc = self._ensure_started()
                assert proc.stdin is not None and proc.stdout is not None
                proc.stdin.write(payload)
                proc.stdin.flush()

            line = self._readline_with_timeout(proc.stdout, timeout_sec)
            if line is None:
                self._kill_proc()
                raise TimeoutError(f"expression evaluation timed out after {timeout_sec:.2f}s")
            if not line:
                self._kill_proc()
                raise ValueError("calculator worker exited unexpectedly")
            resp = json.loads(line)
            if resp.get("ok"):
                return resp["value"]
            err_type = str(resp.get("error_type", "ValueError"))
            msg = str(resp.get("message") or "").strip() or f"{err_type}: expression could not be evaluated"
            if err_type == "ZeroDivisionError":
                raise ZeroDivisionError(msg)
            raise ValueError(msg)
        finally:
            self._sem.release()

    def shutdown(self) -> None:
        acquired = self._sem.acquire(timeout=0.5)
        try:
            self._kill_proc()
        finally:
            if acquired:
                self._sem.release()


_CALC_WORKER = _CalcSubprocessWorker()
_MONKEYPATCH_CALC_SEM = threading.Semaphore(1)
atexit.register(_CALC_WORKER.shutdown)


def safe_evaluate_expression(
    expression: str,
    *,
    precision: int = 12,
    timeout_sec: float = 2.0,
) -> dict[str, Any]:
    """Safely evaluate a bounded numeric math expression with AST DoS pre-screening
    and a hard-killable isolated subprocess worker.

    Wraps `utility_suite.evaluate_expression` (B1 reuse) while rejecting symbolic algebra
    blowups, power towers, oversized exponents/bases/factorials, excessive AST size/depth,
    and runaway evaluations without blocking the coordinator GIL or leaking threads/RAM.
    """
    if isinstance(precision, bool) or not isinstance(precision, int) or not (1 <= precision <= 50):
        raise ValueError("precision must be an integer in 1..50")
    if isinstance(timeout_sec, bool) or not isinstance(timeout_sec, (int, float)):
        raise ValueError("timeout_sec must be a positive number")
    timeout_f = float(timeout_sec)
    if not math.isfinite(timeout_f) or timeout_f <= 0.0:
        raise ValueError("timeout_sec must be a finite positive number")

    sanitized_expr = _validate_expression_ast(expression)

    # Production path: evaluate in the isolated, hard-killable child process (zero coordinator GIL).
    if evaluate_expression is _ORIG_EVALUATE_EXPRESSION:
        return _CALC_WORKER.evaluate(sanitized_expr, precision=precision, timeout_sec=timeout_f)

    # Test-only fallback when a unit test monkeypatches `f13_utils_ext.evaluate_expression`.
    if not _MONKEYPATCH_CALC_SEM.acquire(timeout=timeout_f):
        raise TimeoutError(f"expression evaluation timed out after {timeout_f:.2f}s")
    try:
        result_box: dict[str, Any] = {}
        error_box: list[BaseException] = []

        def _worker() -> None:
            try:
                result_box["value"] = evaluate_expression(sanitized_expr, precision=precision)
            except BaseException as exc:  # noqa: BLE001
                error_box.append(exc)

        worker = threading.Thread(target=_worker, name="f13-safe-calc", daemon=True)
        worker.start()
        worker.join(timeout=timeout_f)
        if worker.is_alive():
            raise TimeoutError(f"expression evaluation timed out after {timeout_f:.2f}s")
        if error_box:
            raise error_box[0]
        if "value" not in result_box:
            raise ValueError("expression evaluation produced no result")
        return result_box["value"]
    finally:
        _MONKEYPATCH_CALC_SEM.release()


# ---------------------------------------------------------------------------
# 1. Focus Chronometer (B7 — Strict Isolation, Monotonic + Wall Timestamps)
# ---------------------------------------------------------------------------

class FocusChronometer:
    """Deterministic focus stopwatch & timer tracker using monotonic + wall clocks.

    State is held in memory and, when `state_dir` is provided, optionally persisted
    solely to `<state_dir>/chronometer.json` via atomic replacement.
    """

    def __init__(
        self,
        state_dir: str | os.PathLike[str] | None = None,
        *,
        monotonic_fn: Callable[[], float] | None = None,
        wall_fn: Callable[[], float] | None = None,
    ) -> None:
        self._lock = threading.RLock()
        self._monotonic = monotonic_fn or time.monotonic
        self._wall = wall_fn or time.time
        self._state_file: Path | None = None
        if state_dir is not None:
            resolved_dir = Path(state_dir).resolve()
            resolved_dir.mkdir(parents=True, exist_ok=True)
            self._state_file = resolved_dir / "chronometer.json"
        self._timers: dict[str, dict[str, Any]] = {}
        if self._state_file is not None and self._state_file.is_file():
            self._load_state()

    @property
    def state_file(self) -> Path | None:
        return self._state_file

    def _load_state(self) -> None:
        if self._state_file is None or not self._state_file.is_file():
            return
        try:
            raw = json.loads(self._state_file.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return
        timers = raw.get("timers")
        if not isinstance(timers, dict):
            return
        now_wall = float(self._wall())
        now_mono = float(self._monotonic())
        for tid, entry in timers.items():
            if not isinstance(entry, dict):
                continue
            status = str(entry.get("status", "idle"))
            elapsed_acc = float(entry.get("elapsed_accumulated", 0.0))
            started_mono: float | None = None
            started_wall: float | None = None
            if status == "running":
                # Recover elapsed wall duration across process restarts without negative drift
                prev_wall = entry.get("started_wall")
                if isinstance(prev_wall, (int, float)) and now_wall >= float(prev_wall):
                    elapsed_acc += float(now_wall - float(prev_wall))
                started_mono = now_mono
                started_wall = now_wall
            self._timers[str(tid)] = {
                "timer_id": str(tid),
                "name": str(entry.get("name", tid)),
                "kind": str(entry.get("kind", "stopwatch")),
                "duration_seconds": (
                    float(entry["duration_seconds"])
                    if entry.get("duration_seconds") is not None
                    else None
                ),
                "status": status,
                "elapsed_accumulated": max(0.0, elapsed_acc),
                "started_mono": started_mono,
                "started_wall": started_wall,
                "created_at": str(entry.get("created_at", _wall_iso(now_wall))),
                "updated_at": str(entry.get("updated_at", _wall_iso(now_wall))),
                "laps": list(entry.get("laps", [])),
            }

    def _persist(self) -> None:
        if self._state_file is None:
            return
        now_mono = float(self._monotonic())
        now_wall = float(self._wall())
        payload_timers: dict[str, Any] = {}
        for tid, t in self._timers.items():
            elapsed_now = self._compute_elapsed_unlocked(t, now_mono)
            payload_timers[tid] = {
                "timer_id": tid,
                "name": t["name"],
                "kind": t["kind"],
                "duration_seconds": t["duration_seconds"],
                "status": t["status"],
                "elapsed_accumulated": round(elapsed_now, 6),
                "started_wall": now_wall if t["status"] == "running" else None,
                "created_at": t["created_at"],
                "updated_at": t["updated_at"],
                "laps": list(t["laps"]),
            }
        data = json.dumps(
            {
                "schema": "f13.chronometer.v1",
                "updated_at": _wall_iso(now_wall),
                "timers": payload_timers,
            },
            indent=2,
            sort_keys=True,
        )
        self._state_file.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp_name = tempfile.mkstemp(
            prefix=".chronometer_",
            suffix=".tmp",
            dir=str(self._state_file.parent),
        )
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                fh.write(data)
            os.replace(tmp_name, self._state_file)
        except Exception:
            try:
                os.unlink(tmp_name)
            except OSError:
                pass
            raise

    def _compute_elapsed_unlocked(self, t: dict[str, Any], now_mono: float) -> float:
        elapsed = float(t["elapsed_accumulated"])
        if t["status"] == "running" and t["started_mono"] is not None:
            elapsed += max(0.0, now_mono - float(t["started_mono"]))
        return elapsed

    def _format_timer_unlocked(self, t: dict[str, Any], now_mono: float, now_wall: float) -> dict[str, Any]:
        elapsed = self._compute_elapsed_unlocked(t, now_mono)
        duration = t["duration_seconds"]
        remaining: float | None = None
        completed = False
        if duration is not None:
            remaining = max(0.0, float(duration) - elapsed)
            completed = remaining <= 0.0 and (t["status"] == "running" or elapsed >= float(duration))
        return {
            "timer_id": t["timer_id"],
            "name": t["name"],
            "kind": t["kind"],
            "status": "completed" if completed and t["status"] == "running" else t["status"],
            "elapsed_seconds": round(elapsed, 6),
            "duration_seconds": duration,
            "remaining_seconds": round(remaining, 6) if remaining is not None else None,
            "completed": completed,
            "laps": list(t["laps"]),
            "lap_count": len(t["laps"]),
            "created_at": t["created_at"],
            "updated_at": t["updated_at"],
            "snapshot_wall_iso": _wall_iso(now_wall),
            "snapshot_monotonic": round(now_mono, 6),
        }

    def _get_timer_unlocked(self, timer_id: str) -> dict[str, Any]:
        tid = str(timer_id or "").strip()
        if tid not in self._timers:
            raise KeyError(f"unknown chronometer timer_id: {timer_id!r}")
        return self._timers[tid]

    def create_timer(
        self,
        name: str = "Focus Session",
        *,
        kind: str | None = None,
        duration_seconds: float | None = None,
        timer_id: str | None = None,
    ) -> dict[str, Any]:
        with self._lock:
            clean_name = str(name or "Focus Session").strip()[:120] or "Focus Session"
            if duration_seconds is not None:
                dur = float(duration_seconds)
                if not math.isfinite(dur) or dur <= 0.0:
                    raise ValueError("duration_seconds must be a finite positive number")
            else:
                dur = None
            resolved_kind = (
                str(kind).strip().lower()
                if kind is not None
                else ("timer" if dur is not None else "stopwatch")
            )
            if resolved_kind not in {"stopwatch", "timer"}:
                raise ValueError(f"unsupported chronometer kind: {kind!r}; expected 'stopwatch' or 'timer'")
            if resolved_kind == "timer" and dur is None:
                raise ValueError("duration_seconds is required when kind='timer'")

            tid = str(timer_id).strip() if timer_id else f"chr-{secrets.token_hex(6)}"
            if not tid or len(tid) > 64:
                raise ValueError("timer_id must be 1..64 characters")
            if tid in self._timers:
                raise ValueError(f"timer_id already exists: {tid!r}")

            now_mono = float(self._monotonic())
            now_wall = float(self._wall())
            now_iso = _wall_iso(now_wall)
            entry = {
                "timer_id": tid,
                "name": clean_name,
                "kind": resolved_kind,
                "duration_seconds": dur,
                "status": "idle",
                "elapsed_accumulated": 0.0,
                "started_mono": None,
                "started_wall": None,
                "created_at": now_iso,
                "updated_at": now_iso,
                "laps": [],
            }
            self._timers[tid] = entry
            self._persist()
            return self._format_timer_unlocked(entry, now_mono, now_wall)

    def start(self, timer_id: str) -> dict[str, Any]:
        with self._lock:
            t = self._get_timer_unlocked(timer_id)
            now_mono = float(self._monotonic())
            now_wall = float(self._wall())
            if t["status"] != "running":
                t["status"] = "running"
                t["started_mono"] = now_mono
                t["started_wall"] = now_wall
                t["updated_at"] = _wall_iso(now_wall)
                self._persist()
            return self._format_timer_unlocked(t, now_mono, now_wall)

    def pause(self, timer_id: str) -> dict[str, Any]:
        with self._lock:
            t = self._get_timer_unlocked(timer_id)
            now_mono = float(self._monotonic())
            now_wall = float(self._wall())
            if t["status"] == "running":
                t["elapsed_accumulated"] = self._compute_elapsed_unlocked(t, now_mono)
                t["started_mono"] = None
                t["started_wall"] = None
                t["status"] = "paused"
                t["updated_at"] = _wall_iso(now_wall)
                self._persist()
            return self._format_timer_unlocked(t, now_mono, now_wall)

    def resume(self, timer_id: str) -> dict[str, Any]:
        with self._lock:
            t = self._get_timer_unlocked(timer_id)
            now_mono = float(self._monotonic())
            now_wall = float(self._wall())
            if t["status"] == "paused":
                t["status"] = "running"
                t["started_mono"] = now_mono
                t["started_wall"] = now_wall
                t["updated_at"] = _wall_iso(now_wall)
                self._persist()
            elif t["status"] == "idle":
                t["status"] = "running"
                t["started_mono"] = now_mono
                t["started_wall"] = now_wall
                t["updated_at"] = _wall_iso(now_wall)
                self._persist()
            return self._format_timer_unlocked(t, now_mono, now_wall)

    def lap(self, timer_id: str, label: str = "") -> dict[str, Any]:
        with self._lock:
            t = self._get_timer_unlocked(timer_id)
            now_mono = float(self._monotonic())
            now_wall = float(self._wall())
            elapsed = self._compute_elapsed_unlocked(t, now_mono)
            prev_elapsed = float(t["laps"][-1]["elapsed_seconds"]) if t["laps"] else 0.0
            lap_entry = {
                "index": len(t["laps"]) + 1,
                "label": str(label or f"Lap {len(t['laps']) + 1}").strip()[:80],
                "elapsed_seconds": round(elapsed, 6),
                "split_seconds": round(max(0.0, elapsed - prev_elapsed), 6),
                "recorded_at": _wall_iso(now_wall),
            }
            t["laps"].append(lap_entry)
            t["updated_at"] = _wall_iso(now_wall)
            self._persist()
            snap = self._format_timer_unlocked(t, now_mono, now_wall)
            snap["last_lap"] = lap_entry
            return snap

    def reset(self, timer_id: str) -> dict[str, Any]:
        with self._lock:
            t = self._get_timer_unlocked(timer_id)
            now_mono = float(self._monotonic())
            now_wall = float(self._wall())
            t["status"] = "idle"
            t["elapsed_accumulated"] = 0.0
            t["started_mono"] = None
            t["started_wall"] = None
            t["laps"] = []
            t["updated_at"] = _wall_iso(now_wall)
            self._persist()
            return self._format_timer_unlocked(t, now_mono, now_wall)

    def snapshot(self, timer_id: str | None = None) -> dict[str, Any]:
        with self._lock:
            now_mono = float(self._monotonic())
            now_wall = float(self._wall())
            if timer_id is not None:
                t = self._get_timer_unlocked(timer_id)
                return self._format_timer_unlocked(t, now_mono, now_wall)
            timers = [
                self._format_timer_unlocked(t, now_mono, now_wall)
                for _, t in sorted(self._timers.items())
            ]
            return {
                "count": len(timers),
                "timers": timers,
                "snapshot_wall_iso": _wall_iso(now_wall),
                "snapshot_monotonic": round(now_mono, 6),
                "state_file": str(self._state_file) if self._state_file is not None else None,
            }


# ---------------------------------------------------------------------------
# 2. RAM-Only TTL Clipboard History (Claude Audit §2)
# ---------------------------------------------------------------------------

PASSWORD_MANAGER_HINTS: tuple[str, ...] = (
    "x-kde-passwordmanagerhint",
    "password",
    "secret",
    "concealed",
    "org.freedesktop.secret",
)


def _detect_sensitive_hint(
    mime_type: str | None,
    metadata: dict[str, Any] | None,
    hints: list[str] | tuple[str, ...] | None,
) -> str | None:
    tokens: list[str] = []
    if mime_type:
        tokens.append(str(mime_type))
    if hints:
        for h in hints:
            tokens.append(str(h))
    if isinstance(metadata, dict):
        for k, v in metadata.items():
            tokens.append(str(k))
            if isinstance(v, (str, int, float, bool)):
                tokens.append(str(v))
            elif isinstance(v, (list, tuple)):
                tokens.extend(str(item) for item in v)
    haystack = " ".join(tokens).lower()
    for hint in PASSWORD_MANAGER_HINTS:
        if hint in haystack:
            return hint
    return None


class EphemeralClipboardHistory:
    """Strictly RAM-only, opt-in (OFF by default) clipboard history with TTL expiry.

    Never writes to disk or SQLite. Refuses any entry carrying password-manager hints.
    """

    DEFAULT_TTL_SECONDS = 300
    MAX_TTL_SECONDS = 3600
    DEFAULT_MAX_ENTRIES = 25

    def __init__(
        self,
        *,
        enabled: bool = False,
        ttl_seconds: int = DEFAULT_TTL_SECONDS,
        max_entries: int = DEFAULT_MAX_ENTRIES,
        monotonic_fn: Callable[[], float] | None = None,
        wall_fn: Callable[[], float] | None = None,
    ) -> None:
        ttl = int(ttl_seconds)
        if ttl < 1 or ttl > self.MAX_TTL_SECONDS:
            raise ValueError(f"ttl_seconds must be between 1 and {self.MAX_TTL_SECONDS}")
        cap = int(max_entries)
        if cap < 1 or cap > 256:
            raise ValueError("max_entries must be between 1 and 256")
        self._lock = threading.RLock()
        self._enabled = bool(enabled)
        self._ttl_seconds = ttl
        self._max_entries = cap
        self._monotonic = monotonic_fn or time.monotonic
        self._wall = wall_fn or time.time
        self._entries: list[dict[str, Any]] = []

    @property
    def enabled(self) -> bool:
        with self._lock:
            return self._enabled

    @property
    def ttl_seconds(self) -> int:
        with self._lock:
            return self._ttl_seconds

    @property
    def max_entries(self) -> int:
        with self._lock:
            return self._max_entries

    def _purge_expired_unlocked(self, now_mono: float) -> int:
        before = len(self._entries)
        self._entries = [e for e in self._entries if float(e["expires_at_mono"]) > now_mono]
        return before - len(self._entries)

    def purge_expired(self) -> int:
        with self._lock:
            return self._purge_expired_unlocked(float(self._monotonic()))

    def toggle(
        self,
        enabled: bool,
        *,
        ttl_seconds: int | None = None,
        max_entries: int | None = None,
    ) -> dict[str, Any]:
        with self._lock:
            if ttl_seconds is not None:
                ttl = int(ttl_seconds)
                if ttl < 1 or ttl > self.MAX_TTL_SECONDS:
                    raise ValueError(f"ttl_seconds must be between 1 and {self.MAX_TTL_SECONDS}")
                self._ttl_seconds = ttl
            if max_entries is not None:
                cap = int(max_entries)
                if cap < 1 or cap > 256:
                    raise ValueError("max_entries must be between 1 and 256")
                self._max_entries = cap
            self._enabled = bool(enabled)
            if not self._enabled:
                # Turning history off immediately purges RAM entries for privacy
                self._entries.clear()
            else:
                self._purge_expired_unlocked(float(self._monotonic()))
                if len(self._entries) > self._max_entries:
                    self._entries = self._entries[-self._max_entries :]
            return self.status()

    def push(
        self,
        text: str,
        *,
        mime_type: str = "text/plain",
        metadata: dict[str, Any] | None = None,
        hints: list[str] | tuple[str, ...] | None = None,
    ) -> dict[str, Any]:
        with self._lock:
            now_mono = float(self._monotonic())
            now_wall = float(self._wall())
            self._purge_expired_unlocked(now_mono)

            if not self._enabled:
                return {
                    "recorded": False,
                    "reason": "clipboard_history_disabled",
                    "enabled": False,
                    "ram_only": True,
                    "entry_count": len(self._entries),
                }

            blocked = _detect_sensitive_hint(mime_type, metadata, hints)
            if blocked is not None:
                return {
                    "recorded": False,
                    "reason": "password_manager_hint_blocked",
                    "blocked_hint": blocked,
                    "enabled": True,
                    "ram_only": True,
                    "entry_count": len(self._entries),
                }

            content = str(text)
            if not content:
                raise ValueError("clipboard text must be non-empty")

            entry_id = f"clip-{secrets.token_hex(6)}"
            entry = {
                "entry_id": entry_id,
                "text": content,
                "mime_type": str(mime_type or "text/plain"),
                "length": len(content),
                "sha256": hashlib.sha256(content.encode("utf-8")).hexdigest(),
                "recorded_at": _wall_iso(now_wall),
                "recorded_at_mono": now_mono,
                "expires_at_mono": now_mono + float(self._ttl_seconds),
                "ttl_seconds": self._ttl_seconds,
            }
            self._entries.append(entry)
            if len(self._entries) > self._max_entries:
                self._entries = self._entries[-self._max_entries :]
            return {
                "recorded": True,
                "entry": self._public_entry(entry, now_mono),
                "enabled": True,
                "ram_only": True,
                "entry_count": len(self._entries),
            }

    @staticmethod
    def _public_entry(entry: dict[str, Any], now_mono: float) -> dict[str, Any]:
        remaining = max(0.0, float(entry["expires_at_mono"]) - now_mono)
        return {
            "entry_id": entry["entry_id"],
            "text": entry["text"],
            "mime_type": entry["mime_type"],
            "length": entry["length"],
            "sha256": entry["sha256"],
            "recorded_at": entry["recorded_at"],
            "ttl_seconds": entry["ttl_seconds"],
            "remaining_seconds": round(remaining, 3),
        }

    def list_entries(self) -> list[dict[str, Any]]:
        with self._lock:
            now_mono = float(self._monotonic())
            self._purge_expired_unlocked(now_mono)
            return [self._public_entry(e, now_mono) for e in reversed(self._entries)]

    def clear(self) -> dict[str, Any]:
        with self._lock:
            cleared = len(self._entries)
            self._entries.clear()
            return {
                "cleared": cleared,
                "enabled": self._enabled,
                "ram_only": True,
                "persisted_to_disk": False,
                "entry_count": 0,
            }

    def status(self) -> dict[str, Any]:
        with self._lock:
            now_mono = float(self._monotonic())
            purged = self._purge_expired_unlocked(now_mono)
            return {
                "enabled": self._enabled,
                "ram_only": True,
                "persisted_to_disk": False,
                "ttl_seconds": self._ttl_seconds,
                "max_ttl_seconds": self.MAX_TTL_SECONDS,
                "max_entries": self._max_entries,
                "entry_count": len(self._entries),
                "purged_expired": purged,
                "entries": [self._public_entry(e, now_mono) for e in reversed(self._entries)],
            }


# ---------------------------------------------------------------------------
# 3. Offline Currency Converter (Claude Audit §2 — User-Supplied Rates Only)
# ---------------------------------------------------------------------------

def convert_currency_offline(
    amount: float,
    from_currency: str,
    to_currency: str,
    user_rates: dict[str, float],
) -> dict[str, Any]:
    """Convert currency strictly offline using ONLY user-supplied exchange rates.

    `user_rates` maps ISO currency codes to positive finite numeric rates relative to
    a common base (e.g. `{"USD": 1.0, "EUR": 0.92, "GBP": 0.79}`). Zero network calls.
    """
    if not isinstance(user_rates, dict) or not user_rates:
        raise ValueError("user_rates must be a non-empty dict of currency codes to positive rates")

    if isinstance(amount, bool):
        raise ValueError(f"invalid amount: {amount!r}")
    try:
        amt_float = float(amount)
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValueError(f"invalid amount: {amount!r}") from exc
    if not math.isfinite(amt_float):
        raise ValueError("amount must be finite")

    src = str(from_currency or "").strip().upper()
    dst = str(to_currency or "").strip().upper()
    if not src or not dst:
        raise ValueError("from_currency and to_currency must be non-empty")

    normalized: dict[str, Decimal] = {}
    for code, raw_rate in user_rates.items():
        clean_code = str(code or "").strip().upper()
        if not clean_code:
            raise ValueError("currency code in user_rates cannot be empty")
        if isinstance(raw_rate, bool):
            raise ValueError(f"invalid rate for {clean_code!r}: {raw_rate!r}")
        try:
            rf = float(raw_rate)
            if not math.isfinite(rf) or rf <= 0.0:
                raise ValueError(f"rate for {clean_code!r} must be a finite positive number")
            dec = Decimal(str(raw_rate))
            if not dec.is_finite():
                raise ValueError(f"rate for {clean_code!r} must be finite")
        except (TypeError, ValueError, InvalidOperation, Overflow, DecimalException, OverflowError) as exc:
            raise ValueError(f"invalid rate for {clean_code!r}: {raw_rate!r}") from exc
        if dec <= 0:
            raise ValueError(f"rate for {clean_code!r} must be > 0")
        normalized[clean_code] = dec

    if src not in normalized:
        raise ValueError(f"missing source currency in user_rates: {src!r}")
    if dst not in normalized:
        raise ValueError(f"missing target currency in user_rates: {dst!r}")

    try:
        dec_amount = Decimal(str(amount))
        if not dec_amount.is_finite():
            raise ValueError("amount must be finite")
        effective_rate = normalized[dst] / normalized[src]
        converted_exact = dec_amount * effective_rate
        if not effective_rate.is_finite() or not converted_exact.is_finite():
            raise ValueError("currency conversion overflowed to non-finite value")
        rounded_dec = converted_exact.quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP)
        rate_dec = effective_rate.quantize(Decimal("0.000001"), rounding=ROUND_HALF_UP)
        out_amount = float(dec_amount)
        out_converted = float(rounded_dec)
        out_rate = float(rate_dec)
    except (InvalidOperation, Overflow, DecimalException, ZeroDivisionError, OverflowError) as exc:
        raise ValueError(f"currency calculation overflow or invalid numeric operation: {exc}") from exc

    if not (math.isfinite(out_amount) and math.isfinite(out_converted) and math.isfinite(out_rate)):
        raise ValueError("currency conversion result is non-finite")

    return {
        "amount": out_amount,
        "from_currency": src,
        "to_currency": dst,
        "converted_amount": out_converted,
        "converted_str": format(rounded_dec, "f"),
        "effective_rate": out_rate,
        "offline": True,
        "network_calls": 0,
        "provenance": "user_supplied_rates_offline",
    }


# ---------------------------------------------------------------------------
# 4. Offline Pure-Python QR Code SVG Generator (ISO/IEC 18004 V1-V4 Byte Mode)
# ---------------------------------------------------------------------------

# GF(256) with primitive polynomial x^8 + x^4 + x^3 + x^2 + 1 (0x11D)
_GF_EXP = [0] * 512
_GF_LOG = [0] * 256
_x = 1
for _i in range(255):
    _GF_EXP[_i] = _x
    _GF_LOG[_x] = _i
    _x <<= 1
    if _x & 0x100:
        _x ^= 0x11D
for _i in range(255, 512):
    _GF_EXP[_i] = _GF_EXP[_i - 255]


def _gf_mul(a: int, b: int) -> int:
    if a == 0 or b == 0:
        return 0
    return _GF_EXP[_GF_LOG[a] + _GF_LOG[b]]


def _rs_generator_poly(degree: int) -> list[int]:
    poly = [1]
    for i in range(degree):
        factor = [1, _GF_EXP[i]]
        nxt = [0] * (len(poly) + 1)
        for j, a in enumerate(poly):
            for k, b in enumerate(factor):
                nxt[j + k] ^= _gf_mul(a, b)
        poly = nxt
    return poly


def _rs_encode(data: list[int], ec_count: int) -> list[int]:
    gen = _rs_generator_poly(ec_count)
    reg = [0] * ec_count
    for byte in data:
        factor = byte ^ reg[0]
        reg = reg[1:] + [0]
        if factor != 0:
            for i in range(ec_count):
                reg[i] ^= _gf_mul(gen[i + 1], factor)
    return reg


# (version, ecc): (total_data_cw, ec_per_block, num_blocks, data_per_block)
_QR_V1_V4_SPEC: dict[tuple[int, str], tuple[int, int, int, int]] = {
    (1, "L"): (19, 7, 1, 19),
    (1, "M"): (16, 10, 1, 16),
    (1, "Q"): (13, 13, 1, 13),
    (1, "H"): (9, 17, 1, 9),
    (2, "L"): (34, 10, 1, 34),
    (2, "M"): (28, 16, 1, 28),
    (2, "Q"): (22, 22, 1, 22),
    (2, "H"): (16, 28, 1, 16),
    (3, "L"): (55, 15, 1, 55),
    (3, "M"): (44, 26, 1, 44),
    (3, "Q"): (34, 18, 2, 17),
    (3, "H"): (26, 22, 2, 13),
    (4, "L"): (80, 20, 1, 80),
    (4, "M"): (64, 18, 2, 32),
    (4, "Q"): (48, 26, 2, 24),
    (4, "H"): (36, 16, 4, 9),
}

_QR_ALIGNMENT_CENTER: dict[int, int | None] = {
    1: None,
    2: 18,
    3: 22,
    4: 26,
}

_QR_ECC_FORMAT_BITS: dict[str, int] = {
    "L": 0b01,
    "M": 0b00,
    "Q": 0b11,
    "H": 0b10,
}


def _select_qr_version(byte_len: int, ecc: str) -> int:
    for version in (1, 2, 3, 4):
        total_data_cw, _, _, _ = _QR_V1_V4_SPEC[(version, ecc)]
        # Byte mode header = 4-bit mode (0100) + 8-bit length (for V1..V9) = 12 bits
        max_bytes = (total_data_cw * 8 - 12) // 8
        if byte_len <= max_bytes:
            return version
    max_v4 = (_QR_V1_V4_SPEC[(4, ecc)][0] * 8 - 12) // 8
    raise ValueError(
        f"payload too large for QR Version 1-4 ECC {ecc}: {byte_len} bytes (max {max_v4})"
    )


def _build_qr_codewords(raw: bytes, version: int, ecc: str) -> list[int]:
    total_data_cw, ec_per_block, num_blocks, data_per_block = _QR_V1_V4_SPEC[(version, ecc)]
    bits: list[int] = []

    def append_bits(val: int, count: int) -> None:
        for shift in range(count - 1, -1, -1):
            bits.append((val >> shift) & 1)

    # Byte mode indicator (0100) + 8-bit character count
    append_bits(0b0100, 4)
    append_bits(len(raw), 8)
    for b in raw:
        append_bits(b, 8)

    cap_bits = total_data_cw * 8
    # Terminator (up to 4 zero bits)
    term = min(4, cap_bits - len(bits))
    append_bits(0, term)
    # Pad to byte boundary
    while len(bits) % 8 != 0:
        bits.append(0)

    data_cw: list[int] = []
    for i in range(0, len(bits), 8):
        byte_val = 0
        for bit in bits[i : i + 8]:
            byte_val = (byte_val << 1) | bit
        data_cw.append(byte_val)

    pad_bytes = (0xEC, 0x11)
    pad_idx = 0
    while len(data_cw) < total_data_cw:
        data_cw.append(pad_bytes[pad_idx & 1])
        pad_idx += 1

    # Split into RS blocks & interleave
    data_blocks: list[list[int]] = []
    ec_blocks: list[list[int]] = []
    offset = 0
    for _ in range(num_blocks):
        block = data_cw[offset : offset + data_per_block]
        offset += data_per_block
        data_blocks.append(block)
        ec_blocks.append(_rs_encode(block, ec_per_block))

    interleaved: list[int] = []
    for i in range(data_per_block):
        for blk in data_blocks:
            interleaved.append(blk[i])
    for i in range(ec_per_block):
        for blk in ec_blocks:
            interleaved.append(blk[i])
    return interleaved


def _format_bits(ecc: str, mask: int) -> int:
    data = (_QR_ECC_FORMAT_BITS[ecc] << 3) | (mask & 0x7)
    rem = data << 10
    poly = 0b10100110111
    for bit in range(14, 9, -1):
        if rem & (1 << bit):
            rem ^= poly << (bit - 10)
    return ((data << 10) | rem) ^ 0b101010000010010


def _mask_condition(mask: int, r: int, c: int) -> bool:
    if mask == 0:
        return (r + c) % 2 == 0
    if mask == 1:
        return r % 2 == 0
    if mask == 2:
        return c % 3 == 0
    if mask == 3:
        return (r + c) % 3 == 0
    if mask == 4:
        return ((r // 2) + (c // 3)) % 2 == 0
    if mask == 5:
        return ((r * c) % 2) + ((r * c) % 3) == 0
    if mask == 6:
        return (((r * c) % 2) + ((r * c) % 3)) % 2 == 0
    return (((r + c) % 2) + ((r * c) % 3)) % 2 == 0


def _qr_penalty(matrix: list[list[int]]) -> int:
    size = len(matrix)
    penalty = 0

    # N1: 5+ consecutive same-color modules in rows and columns
    for r in range(size):
        run_color = matrix[r][0]
        run_len = 1
        for c in range(1, size):
            if matrix[r][c] == run_color:
                run_len += 1
            else:
                if run_len >= 5:
                    penalty += 3 + (run_len - 5)
                run_color = matrix[r][c]
                run_len = 1
        if run_len >= 5:
            penalty += 3 + (run_len - 5)

    for c in range(size):
        run_color = matrix[0][c]
        run_len = 1
        for r in range(1, size):
            if matrix[r][c] == run_color:
                run_len += 1
            else:
                if run_len >= 5:
                    penalty += 3 + (run_len - 5)
                run_color = matrix[r][c]
                run_len = 1
        if run_len >= 5:
            penalty += 3 + (run_len - 5)

    # N2: 2x2 blocks of same color
    for r in range(size - 1):
        for c in range(size - 1):
            v = matrix[r][c]
            if v == matrix[r][c + 1] == matrix[r + 1][c] == matrix[r + 1][c + 1]:
                penalty += 3

    # N3: finder-like patterns in rows and columns
    pat1 = [1, 0, 1, 1, 1, 0, 1, 0, 0, 0, 0]
    pat2 = [0, 0, 0, 0, 1, 0, 1, 1, 1, 0, 1]
    for r in range(size):
        row = matrix[r]
        for c in range(size - 10):
            seg = row[c : c + 11]
            if seg == pat1 or seg == pat2:
                penalty += 40
    for c in range(size):
        col = [matrix[r][c] for r in range(size)]
        for r in range(size - 10):
            seg = col[r : r + 11]
            if seg == pat1 or seg == pat2:
                penalty += 40

    # N4: dark/light balance
    dark = sum(sum(row) for row in matrix)
    total = size * size
    pct = (dark * 100) / total
    penalty += int(abs(pct - 50) // 5) * 10
    return penalty


def _place_format_info(matrix: list[list[int]], ecc: str, mask: int) -> None:
    size = len(matrix)
    bits = _format_bits(ecc, mask)

    def bit_at(idx: int) -> int:
        return (bits >> idx) & 1

    # Top-left around finder
    coords_a = [
        (8, 0), (8, 1), (8, 2), (8, 3), (8, 4), (8, 5), (8, 7), (8, 8),
        (7, 8), (5, 8), (4, 8), (3, 8), (2, 8), (1, 8), (0, 8),
    ]
    for i, (r, c) in enumerate(coords_a):
        matrix[r][c] = bit_at(14 - i)

    # Bottom-left & top-right
    coords_b = [
        (size - 1, 8), (size - 2, 8), (size - 3, 8), (size - 4, 8),
        (size - 5, 8), (size - 6, 8), (size - 7, 8),
        (8, size - 8), (8, size - 7), (8, size - 6), (8, size - 5),
        (8, size - 4), (8, size - 3), (8, size - 2), (8, size - 1),
    ]
    for i, (r, c) in enumerate(coords_b):
        matrix[r][c] = bit_at(14 - i)


def _encode_qr_matrix_pure(payload: str, ecc: str) -> tuple[list[list[int]], int, int]:
    raw = payload.encode("utf-8")
    version = _select_qr_version(len(raw), ecc)
    size = 17 + 4 * version
    codewords = _build_qr_codewords(raw, version, ecc)

    base: list[list[int]] = [[0] * size for _ in range(size)]
    is_func: list[list[bool]] = [[False] * size for _ in range(size)]

    def set_func(r: int, c: int, val: int) -> None:
        if 0 <= r < size and 0 <= c < size:
            base[r][c] = val
            is_func[r][c] = True

    # Finder patterns + separators
    for top, left in ((0, 0), (0, size - 7), (size - 7, 0)):
        for dr in range(-1, 8):
            for dc in range(-1, 8):
                r, c = top + dr, left + dc
                if not (0 <= r < size and 0 <= c < size):
                    continue
                if 0 <= dr <= 6 and 0 <= dc <= 6:
                    dark = (
                        dr in (0, 6)
                        or dc in (0, 6)
                        or (2 <= dr <= 4 and 2 <= dc <= 4)
                    )
                    set_func(r, c, 1 if dark else 0)
                else:
                    set_func(r, c, 0)

    # Timing patterns
    for i in range(8, size - 8):
        val = 1 if i % 2 == 0 else 0
        set_func(6, i, val)
        set_func(i, 6, val)

    # Alignment pattern (V2..V4 have a single center at (center, center))
    align = _QR_ALIGNMENT_CENTER[version]
    if align is not None:
        for dr in range(-2, 3):
            for dc in range(-2, 3):
                dark = max(abs(dr), abs(dc)) != 1
                set_func(align + dr, align + dc, 1 if dark else 0)

    # Reserve format info areas & place fixed dark module
    for i in range(9):
        if i != 6:
            is_func[8][i] = True
            is_func[i][8] = True
    for i in range(8):
        is_func[8][size - 1 - i] = True
        is_func[size - 1 - i][8] = True
    set_func(4 * version + 9, 8, 1)

    # Place data bits in upward/downward zig-zag columns (right to left, skipping col 6)
    bit_stream: list[int] = []
    for cw in codewords:
        for shift in range(7, -1, -1):
            bit_stream.append((cw >> shift) & 1)

    bit_idx = 0
    col = size - 1
    upward = True
    while col > 0:
        if col == 6:
            col -= 1
        rows = range(size - 1, -1, -1) if upward else range(size)
        for r in rows:
            for dc in (0, -1):
                c = col + dc
                if not is_func[r][c]:
                    base[r][c] = bit_stream[bit_idx] if bit_idx < len(bit_stream) else 0
                    bit_idx += 1
        upward = not upward
        col -= 2

    # Evaluate all 8 masks and pick the lowest penalty
    best_mask = 0
    best_matrix: list[list[int]] | None = None
    best_penalty: int | None = None
    for mask in range(8):
        candidate = [row[:] for row in base]
        for r in range(size):
            for c in range(size):
                if not is_func[r][c] and _mask_condition(mask, r, c):
                    candidate[r][c] ^= 1
        _place_format_info(candidate, ecc, mask)
        pen = _qr_penalty(candidate)
        if best_penalty is None or pen < best_penalty:
            best_penalty = pen
            best_mask = mask
            best_matrix = candidate

    assert best_matrix is not None
    return best_matrix, version, best_mask


def generate_qr_svg(
    payload: str,
    *,
    ecc: str = "M",
    scale: int = 8,
    border: int = 4,
) -> dict[str, Any]:
    """Generate a strict-CSP offline QR code SVG (pure Python Version 1-4 encoder).

    Returns strict-CSP `<svg ...><rect .../></svg>` with zero `<script>` or external refs,
    along with matrix dimensions, matrix data, version, mask, and SHA-256 digest.
    """
    text = str(payload if payload is not None else "")
    if not text:
        raise ValueError("QR payload must be non-empty")
    ecc_level = str(ecc or "M").strip().upper()
    if ecc_level not in _QR_ECC_FORMAT_BITS:
        raise ValueError(f"unsupported QR ecc level: {ecc!r}; expected one of L, M, Q, H")
    px = int(scale)
    quiet = int(border)
    if px < 1 or px > 64:
        raise ValueError("scale must be in 1..64")
    if quiet < 0 or quiet > 16:
        raise ValueError("border must be in 0..16")

    matrix, version, mask = _encode_qr_matrix_pure(text, ecc_level)
    size = len(matrix)
    total_modules = size + 2 * quiet
    svg_dim = total_modules * px

    rects = [f'<rect x="0" y="0" width="{svg_dim}" height="{svg_dim}" fill="#ffffff"/>']
    for r, row_vals in enumerate(matrix):
        y = (r + quiet) * px
        for c, val in enumerate(row_vals):
            if val:
                x = (c + quiet) * px
                rects.append(f'<rect x="{x}" y="{y}" width="{px}" height="{px}" fill="#000000"/>')

    svg = (
        f'<svg xmlns="http://www.w3.org/2000/svg" '
        f'viewBox="0 0 {svg_dim} {svg_dim}" '
        f'width="{svg_dim}" height="{svg_dim}" '
        f'role="img" aria-label="QR code">'
        + "".join(rects)
        + "</svg>"
    )
    digest = hashlib.sha256(svg.encode("utf-8")).hexdigest()
    return {
        "svg": svg,
        "sha256": digest,
        "version": version,
        "ecc": ecc_level,
        "mask": mask,
        "matrix_size": size,
        "width": svg_dim,
        "height": svg_dim,
        "border": quiet,
        "scale": px,
        "payload_bytes": len(text.encode("utf-8")),
        "matrix": matrix,
        "engine": "pure_python_qr_v1_v4",
        "strict_csp": True,
        "offline": True,
    }


# ---------------------------------------------------------------------------
# 5. Parked Wayland Keyboard Macros
# ---------------------------------------------------------------------------

def macros_status() -> dict[str, Any]:
    """Return explicit PARKED status for Wayland keyboard macros."""
    return {
        "status": "PARKED",
        "available": False,
        "reason": "Wayland keyboard macros require ydotool/uinput input injection (parked per security policy)",
    }
