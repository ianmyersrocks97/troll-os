"""Ranks 17/18 + Charter H8 (4A/4B): adaptive STEM tutor with deterministic sympy verification.

Charter enforcement (§12 annotations):
- 4A (Scaffolded autonomy): `ScaffoldLedger` drives Harmonia `scaffolding_level` rows:
  0 guide -> 1 remind -> 2 check in -> 3 graduated after 5 unprompted completions.
- 4B (Teach, don't hand over): "show me how" is an explicit T1 walkthrough; fresh unseen examples are generated
  and checked deterministically so the student proves the method, not the memorised answer.
- M7 (No pull-back): the internal unprompted count is NEVER exposed. No streaks, XP, points, countdowns or
  loss framing appear in any output; every user-facing string is scanned with the Membrane M7 detector.
- 3A (On-device state): lesson state lives in the Harmonia SQLite DB; the only network path is the loopback
  AnkiConnectAdapter (127.0.0.1 only, proxies ignored, redirects refused, fails closed when offline).
- 3B (Graceful degradation): sympy is deterministic and offline; Anki being down never blocks a lesson.
- 5A (Inspectable triggers): each walkthrough / check / card writes a plain-language provenance row.
- §12: HANDSFREE_LEVEL and DATA_CLASS_MAX below; smoke tests in test_learning_and_tutor.py.
"""
from __future__ import annotations

import json
import random
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from typing import Any

from pathlib import Path

import sympy as sp
from sympy.parsing.sympy_parser import convert_xor, implicit_multiplication_application, parse_expr, standard_transformations

_REPO_ROOT = Path(__file__).resolve().parents[2]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from scaffold.harmonia.egress import check_egress  # noqa: E402
from scaffold.harmonia.membrane import _scan_pullback  # noqa: E402
from scaffold.harmonia.schema import local_now_iso  # noqa: E402

HANDSFREE_LEVEL = "H3"
DATA_CLASS_MAX = "P0"

REGISTRY_ENTRY: dict[str, Any] = {
    "id": "learning.tutor_engine",
    "charter_subsections": ["3A", "3B", "4A", "4B", "5A", "M7"],
    "data_class_max": DATA_CLASS_MAX,
    "emits_provenance": True,
    "handsfree_level": HANDSFREE_LEVEL,
    "interruption_class": "timely",
    "risk_tier": 1,
}

LEVEL_LABELS = {0: "guide", 1: "remind", 2: "check in", 3: "graduated"}
GRADUATION_THRESHOLD = 5
_ACTORS = frozenset({"user", "harmonia"})


def _clean(text: str) -> str:
    """Every sentence the tutor emits must be free of M7 pull-back mechanics and short enough to speak."""
    hit = _scan_pullback({"text": text})
    if hit:
        raise ValueError(f"M7: pull-back mechanic {hit!r} is forbidden in tutor output")
    return text


def _provenance(conn: Any, action: str, why: str, rule_id: str, signals: list[Any]) -> None:
    if len(why.split()) > 25:
        raise ValueError("5A: why_plain must be 25 words or fewer")
    with conn:
        conn.execute(
            "INSERT INTO provenance_log (ts, proposal_id, action, why_plain, rule_id, signals_json, override, override_ts) "
            "VALUES (?, NULL, ?, ?, ?, ?, NULL, NULL)",
            (local_now_iso(), action, why, rule_id, json.dumps(signals)),
        )


# --------------------------------------------------------------------------- 4A scaffolding ledger
class ScaffoldLedger:
    """Reads/writes Harmonia `scaffolding_level`. The unprompted count stays in the DB, never in any return value."""

    def __init__(self, membrane: Any):
        self.membrane = membrane
        self.conn = membrane.conn

    @staticmethod
    def _level_for(count: int) -> int:
        return 0 if count <= 0 else 1 if count < 3 else 2 if count < GRADUATION_THRESHOLD else 3

    def level(self, habit_id: str) -> int:
        row = self.conn.execute("SELECT level FROM scaffolding_level WHERE habit_id = ?", (habit_id,)).fetchone()
        return int(row["level"]) if row else 0

    def public_view(self, habit_id: str) -> dict[str, Any]:
        lv = self.level(habit_id)
        return {"habit_id": habit_id, "level": lv, "label": LEVEL_LABELS[lv]}

    def record_completion(self, habit_id: str, *, unprompted: bool, actor: str = "harmonia") -> dict[str, Any]:
        if actor not in _ACTORS:
            raise PermissionError("M3: only the user or Harmonia may change scaffolding levels")
        if not re.fullmatch(r"[A-Za-z0-9._:-]{1,64}", habit_id):
            raise ValueError("habit_id must be 1-64 safe characters")
        now = local_now_iso()
        with self.conn:
            self.conn.execute("INSERT OR IGNORE INTO scaffolding_level (habit_id, level, unprompted_count) VALUES (?, 0, 0)", (habit_id,))
            row = self.conn.execute("SELECT level, unprompted_count FROM scaffolding_level WHERE habit_id = ?", (habit_id,)).fetchone()
            count = int(row["unprompted_count"]) + (1 if unprompted else 0)
            # Never demote: a prompted completion is fine and carries no penalty (M7).
            level = max(int(row["level"]), self._level_for(count))
            self.conn.execute(
                "UPDATE scaffolding_level SET level = ?, unprompted_count = ?, last_prompt_ts = COALESCE(?, last_prompt_ts), "
                "graduated_ts = CASE WHEN ? = 3 AND graduated_ts IS NULL THEN ? ELSE graduated_ts END WHERE habit_id = ?",
                (level, count, None if unprompted else now, level, now, habit_id),
            )
        if level != int(row["level"]):
            _provenance(self.conn, "scaffold:level", f"Support for {habit_id} moved to {LEVEL_LABELS[level]}.",
                        "tutor.scaffold_level", [{"habit_id": habit_id, "level": level}])
        return self.public_view(habit_id)


# --------------------------------------------------------------------------- safe sympy parsing
_ALLOWED = {
    "x": sp.Symbol("x"), "y": sp.Symbol("y"), "z": sp.Symbol("z"), "t": sp.Symbol("t"), "n": sp.Symbol("n"),
    "C": sp.Symbol("C"), "pi": sp.pi, "e": sp.E, "sin": sp.sin, "cos": sp.cos, "tan": sp.tan, "exp": sp.exp,
    "ln": sp.log, "log": sp.log, "sqrt": sp.sqrt, "abs": sp.Abs,
}
_X = _ALLOWED["x"]
_TRANSFORMS = standard_transformations + (implicit_multiplication_application, convert_xor)
_CHARS = re.compile(r"^[0-9A-Za-z_+\-*/^().,\s]*$")
_BAD_DOT = re.compile(r"(?<!\d)\.|\.(?!\d)")


def _safe_parse(text: str) -> sp.Expr:
    """Parse student text. Allow-listed names only; no attribute access, dunders, brackets or strings."""
    if not isinstance(text, str) or not text.strip() or len(text) > 200:
        raise ValueError("answer must be 1-200 characters")
    if not _CHARS.match(text) or _BAD_DOT.search(text) or "__" in text:
        raise ValueError("answer contains characters the checker does not accept")
    if any(tok not in _ALLOWED for tok in re.findall(r"[A-Za-z_]+", text)):
        raise ValueError("answer uses a name the checker does not know")
    try:
        return parse_expr(text, local_dict=dict(_ALLOWED), transformations=_TRANSFORMS, evaluate=True)
    except Exception as exc:  # noqa: BLE001 - sympy raises many types; all mean "not a valid expression"
        raise ValueError(f"could not read that expression: {type(exc).__name__}") from exc


def _poly(rng: random.Random, degree: int, lo: int = -9, hi: int = 9) -> sp.Expr:
    coeffs = [rng.randint(lo, hi) for _ in range(degree + 1)]
    coeffs[0] = coeffs[0] or rng.choice([-3, -2, 2, 3, 4])
    return sum(c * _X ** (degree - i) for i, c in enumerate(coeffs))


@dataclass
class Problem:
    kind: str
    prompt: str
    expr: sp.Expr
    answer: Any  # sympy expr or frozenset of roots
    seed: int
    problem_id: str = ""
    meta: dict[str, Any] = field(default_factory=dict)


KINDS = ("linear", "quadratic", "derivative", "integral", "expand")


def make_problem(kind: str, seed: int) -> Problem:
    """Deterministic fresh problem; ground truth comes from sympy, never from a stored answer key."""
    rng = random.Random(f"{kind}:{seed}")
    if kind == "linear":
        a, x0, b = rng.choice([2, 3, 4, 5, 6, 7, 8, 9]), rng.randint(-9, 9), rng.randint(-9, 9)
        c = a * x0 + b
        return Problem(kind, f"Solve {a}*x + {b} = {c} for x.", sp.Eq(a * _X + b, c), frozenset({sp.Integer(x0)}), seed,
                       meta={"a": a, "b": b, "c": c})
    if kind == "quadratic":
        r1, r2 = rng.sample(range(-8, 9), 2)
        expr = sp.expand((_X - r1) * (_X - r2))
        return Problem(kind, f"Solve {sp.sstr(expr)} = 0 for x.", sp.Eq(expr, 0), frozenset({sp.Integer(r1), sp.Integer(r2)}), seed)
    if kind == "derivative":
        f = _poly(rng, rng.choice([2, 3]))
        return Problem(kind, f"Differentiate {sp.sstr(f)} with respect to x.", f, sp.diff(f, _X), seed)
    if kind == "integral":
        f = _poly(rng, rng.choice([1, 2]))
        return Problem(kind, f"Integrate {sp.sstr(f)} with respect to x (any constant of integration is fine).", f, sp.integrate(f, _X), seed)
    if kind == "expand":
        a, b = rng.randint(-9, 9), rng.randint(-9, 9)
        f = (_X + a) * (_X + b)
        return Problem(kind, f"Expand {sp.sstr(f)}.", f, sp.expand(f), seed, meta={"a": a, "b": b})
    raise ValueError(f"unknown problem kind {kind!r}; expected one of {KINDS}")


def _roots_from_text(text: str) -> frozenset[sp.Expr]:
    parts = [p for p in re.split(r"\s*(?:,|;|\bor\b|\band\b)\s*", text.strip(), flags=re.I) if p]
    if not parts or len(parts) > 6:
        raise ValueError("give the solution values separated by commas")
    vals = set()
    for p in parts:
        if "=" in p:
            lhs, rhs = p.split("=", 1)
            if lhs.strip() != "x":
                raise ValueError("write solutions as x = value")
            p = rhs
        vals.add(sp.nsimplify(_safe_parse(p)))
    return frozenset(vals)


def verify_answer(problem: Problem, student_text: str) -> dict[str, Any]:
    """Deterministic sympy verdict. Never raises on bad student input: returns correct=False with a hint."""
    try:
        if problem.kind in ("linear", "quadratic"):
            ok = _roots_from_text(student_text) == problem.answer
        else:
            ans = _safe_parse(student_text)
            if problem.kind == "derivative":
                ok = sp.simplify(ans - problem.answer) == 0
            elif problem.kind == "integral":
                ok = sp.simplify(sp.diff(ans, _X) - problem.expr) == 0
            else:  # expand: equivalent AND actually expanded
                ok = sp.simplify(ans - problem.answer) == 0 and sp.expand(ans) == ans
    except ValueError as exc:
        return {"correct": False, "readable": False, "feedback": _clean(f"I could not read that: {exc}.")}
    return {"correct": bool(ok), "readable": True,
            "feedback": _clean("That checks out." if ok else "That does not check out yet. Try again, or ask me to show you how.")}


# --------------------------------------------------------------------------- "show me how" T1 walkthroughs
def walkthrough(problem: Problem) -> list[str]:
    """Deterministic worked steps. The last step is asserted against the sympy ground truth."""
    k, steps = problem.kind, []
    if k == "linear":
        a, b, c = problem.meta["a"], problem.meta["b"], problem.meta["c"]
        x0 = next(iter(problem.answer))
        steps = [f"Subtract {b} from both sides: {a}*x = {c - b}.", f"Divide both sides by {a}: x = {x0}.",
                 f"Check: {a}*({x0}) + {b} = {a * x0 + b}, which equals {c}."]
        assert a * x0 + b == c
    elif k == "quadratic":
        expr = problem.expr.lhs
        fac = sp.factor(expr)
        roots = sorted(problem.answer)
        steps = [f"Factor the left side: {sp.sstr(fac)} = 0.", "Set each factor to zero.",
                 "So x = " + " or x = ".join(str(r) for r in roots) + "."]
        assert frozenset(sp.solve(expr, _X)) == problem.answer
    elif k == "derivative":
        terms = sp.Add.make_args(sp.expand(problem.expr))
        steps = [f"Differentiate each term with the power rule: {sp.sstr(t)} becomes {sp.sstr(sp.diff(t, _X))}." for t in terms]
        steps.append(f"Add the pieces: {sp.sstr(problem.answer)}.")
        assert sp.simplify(sum(sp.diff(t, _X) for t in terms) - problem.answer) == 0
    elif k == "integral":
        terms = sp.Add.make_args(sp.expand(problem.expr))
        steps = [f"Raise the power by one and divide by it: {sp.sstr(t)} becomes {sp.sstr(sp.integrate(t, _X))}." for t in terms]
        steps.append(f"Add the pieces and a constant: {sp.sstr(problem.answer)} + C.")
        assert sp.simplify(sp.diff(problem.answer, _X) - problem.expr) == 0
    elif k == "expand":
        p1, p2 = _X + problem.meta["a"], _X + problem.meta["b"]
        steps = [f"Multiply each term of the first bracket by the second: ({sp.sstr(p1)})*({sp.sstr(p2)}).",
                 f"Collect like terms: {sp.sstr(problem.answer)}."]
        assert sp.expand(problem.expr) == problem.answer
    else:
        raise ValueError(f"unknown problem kind {k!r}")
    return [_clean(s) for s in steps]


# --------------------------------------------------------------------------- loopback Anki adapter
class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a: Any, **k: Any) -> None:  # a redirect could leave loopback
        return None


class AnkiConnectAdapter:
    """AnkiConnect client, strictly http://127.0.0.1. Proxies ignored, redirects refused, offline = fail closed."""

    def __init__(self, base_url: str = "http://127.0.0.1:8765", *, timeout: float = 1.5, membrane: Any = None):
        self.base_url = self._check_loopback(base_url.rstrip("/"))
        self.timeout, self.membrane = timeout, membrane
        self._opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), _NoRedirect())

    @staticmethod
    def _check_loopback(url: str) -> str:
        p = urllib.parse.urlsplit(url)
        if p.scheme != "http" or p.hostname != "127.0.0.1" or p.username or p.password:
            raise PermissionError(f"3A: Anki adapter only talks to http://127.0.0.1, refused {url!r}")
        return url

    def invoke(self, action: str, **params: Any) -> dict[str, Any]:
        check_egress("anki.connect", DATA_CLASS_MAX, is_local=True, membrane=self.membrane)
        body = json.dumps({"action": action, "version": 6, "params": params}).encode()
        req = urllib.request.Request(self._check_loopback(self.base_url), data=body, method="POST",
                                     headers={"Content-Type": "application/json"})
        try:
            with self._opener.open(req, timeout=self.timeout) as resp:
                data = json.loads(resp.read(1_000_000).decode("utf-8"))
        except (urllib.error.URLError, OSError, ValueError):
            return {"ok": False, "offline": True, "error": "Anki is not reachable on this machine."}
        if not isinstance(data, dict) or data.get("error"):
            return {"ok": False, "offline": False, "error": str(data.get("error") if isinstance(data, dict) else "bad reply")}
        return {"ok": True, "offline": False, "result": data.get("result")}

    def ping(self) -> dict[str, Any]:
        return self.invoke("version")

    def add_card(self, front: str, back: str, *, deck: str = "HexGenie", tags: tuple[str, ...] = ("hexgenie",)) -> dict[str, Any]:
        note = {"deckName": deck, "modelName": "Basic", "fields": {"Front": front, "Back": back}, "tags": list(tags),
                "options": {"allowDuplicate": False}}
        return self.invoke("addNote", note=note)


# --------------------------------------------------------------------------- the session harness
class TutorSession:
    """Interactive lesson / prediction / experiment harness driven by the scaffolding level."""

    def __init__(self, membrane: Any, habit_id: str = "stem.practice", *, anki: AnkiConnectAdapter | None = None, seed: int = 0):
        self.membrane, self.habit_id, self.anki = membrane, habit_id, anki
        self.ledger = ScaffoldLedger(membrane)
        self._rng = random.Random(seed)
        self._problems: dict[str, Problem] = {}
        self._assisted: set[str] = set()
        self._done: set[str] = set()
        self._issued: set[tuple[str, str]] = set()
        self._predictions: dict[str, dict[str, Any]] = {}
        self.pending_cards: list[dict[str, str]] = []

    # ---- problems
    def start_problem(self, kind: str) -> dict[str, Any]:
        for _ in range(200):
            prob = make_problem(kind, self._rng.randrange(10**9))
            if (prob.kind, prob.prompt) not in self._issued:
                break
        else:  # pragma: no cover - 200 collisions in a 10^9 seed space
            raise RuntimeError("could not draw a fresh problem")
        return self._register(prob)

    def _register(self, prob: Problem) -> dict[str, Any]:
        prob.problem_id = f"p{len(self._problems) + 1}"
        self._problems[prob.problem_id] = prob
        self._issued.add((prob.kind, prob.prompt))
        level = self.ledger.level(self.habit_id)
        out: dict[str, Any] = {"problem_id": prob.problem_id, "kind": prob.kind, "prompt": prob.prompt,
                               "scaffold": LEVEL_LABELS[level]}
        if level == 0:
            out["support"] = _clean("Say 'show me how' any time and I will walk through it with you.")
        elif level == 1:
            out["support"] = _clean("Reminder: work out the first step, then check it.")
        elif level == 2:
            out["support"] = _clean("What is your first step?")
        return out  # level 3 (graduated): no unsolicited support

    def show_me_how(self, problem_id: str) -> dict[str, Any]:
        """T1 action: a preview of the steps the user asked for. Marks the problem as assisted."""
        prob = self._problems[problem_id]
        steps = walkthrough(prob)
        self._assisted.add(problem_id)
        _provenance(self.membrane.conn, "tutor:walkthrough", "You asked how, so I showed the steps.", "tutor.walkthrough",
                    [{"problem_id": problem_id, "kind": prob.kind, "steps": len(steps)}])
        spoken = _clean(" ".join(steps[:2]))
        return {"risk_tier": 1, "steps": steps, "spoken": spoken, "needs_confirm_to_continue": False}

    def submit_answer(self, problem_id: str, text: str) -> dict[str, Any]:
        prob = self._problems[problem_id]
        verdict = verify_answer(prob, text)
        if verdict["correct"] and problem_id not in self._done:
            self._done.add(problem_id)
            unprompted = problem_id not in self._assisted
            verdict["scaffold"] = self.ledger.record_completion(self.habit_id, unprompted=unprompted)["label"]
            _provenance(self.membrane.conn, "tutor:check", "Your answer was checked with exact algebra and it was right.",
                        "tutor.verify", [{"problem_id": problem_id, "unprompted": unprompted}])
            if self.anki is not None:
                card = {"front": prob.prompt, "back": sp.sstr(prob.answer if not isinstance(prob.answer, frozenset) else sorted(prob.answer))}
                res = self.anki.add_card(card["front"], card["back"])
                verdict["card"] = "added" if res["ok"] else ("saved for later (Anki is offline)" if res["offline"] else "not added")
                if not res["ok"]:
                    self.pending_cards.append(card)
        else:
            verdict["scaffold"] = self.ledger.public_view(self.habit_id)["label"]
        return verdict

    def fresh_example(self, problem_id: str) -> dict[str, Any]:
        """A new unseen problem of the same kind, never one this session has already issued."""
        return self.start_problem(self._problems[problem_id].kind)

    # ---- predict -> experiment -> compare
    def begin_prediction(self, expr_text: str, at: int, var: str = "x") -> dict[str, Any]:
        expr = _safe_parse(expr_text)
        sym = _ALLOWED[var] if var in _ALLOWED else None
        if sym is None or not isinstance(at, int) or abs(at) > 10**6:
            raise ValueError("prediction needs a known variable and a small integer point")
        pid = f"q{len(self._predictions) + 1}"
        self._predictions[pid] = {"expr": expr, "var": sym, "at": at, "committed": None}
        return {"prediction_id": pid, "prompt": _clean(f"Before I run it: what is {sp.sstr(expr)} when {var} = {at}?")}

    def predict(self, prediction_id: str, predicted_text: str) -> dict[str, Any]:
        """Commit a prediction, THEN run the experiment. A second attempt at the same id is refused."""
        q = self._predictions[prediction_id]
        if q["committed"] is not None:
            raise PermissionError("prediction already committed; start a new one")
        guess = _safe_parse(predicted_text)
        q["committed"] = guess
        actual = q["expr"].subs(q["var"], q["at"])
        matched = sp.simplify(guess - actual) == 0
        table = [{str(q["var"]): v, "value": str(q["expr"].subs(q["var"], v))} for v in range(q["at"] - 2, q["at"] + 3)]
        if matched:
            self.ledger.record_completion(self.habit_id, unprompted=True)
        _provenance(self.membrane.conn, "tutor:experiment", "I ran the experiment after your prediction and compared them.",
                    "tutor.experiment", [{"prediction_id": prediction_id, "matched": bool(matched)}])
        return {"matched": bool(matched), "actual": str(actual), "experiment": table,
                "feedback": _clean("Your prediction matched." if matched else f"The experiment gives {actual}. Look at the table to see why.")}
