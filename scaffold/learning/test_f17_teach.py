"""Focus 17 Lane 3 acceptance tests: Teaching Studio (teach_studio.py + routes_f17_teach.py)."""
from __future__ import annotations

import ast
import asyncio
import copy
import functools
import hashlib
import html as htmlmod
import importlib.util
import json
import os
import re
import sqlite3
import subprocess
import sys
import threading
from contextlib import contextmanager
from datetime import date
from pathlib import Path
from unittest import mock
from urllib.parse import quote

import pytest
from fastapi import FastAPI, HTTPException, Request
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scaffold.coordinator import routes_f17_teach as routes  # noqa: E402
from scaffold.coordinator.f17_http import PROFILE_CHANGED_DETAIL, F17Gates  # noqa: E402
from scaffold.learning import teach_studio as ts  # noqa: E402
from scaffold.learning.teach_studio import CALM, CourseError, TeachStore  # noqa: E402

BASE = "770e10982323d2621ddd17c300e07d3b0547eae7"
CONTRACT = json.loads((ROOT / "scaffold/interface/genesis/fixtures/focus17-contract.json").read_text("utf-8"))
CHECKER_PATH = Path(r"D:\hive-work\focus17-briefs\wave0\f17_contract_check.py")
if CHECKER_PATH.exists():
    _spec = importlib.util.spec_from_file_location("f17_contract_check_l3", CHECKER_PATH)
    checker = importlib.util.module_from_spec(_spec)
    _spec.loader.exec_module(checker)  # type: ignore[union-attr]
else:  # pragma: no cover
    checker = None

TODAY = date(2026, 12, 19)
T = "/api/f17/teach"
U = {"x-hg-token": "u"}
W = {"x-hg-token": "w"}
BUSY = {"detail": "teach store busy"}


def examples(route: str) -> dict:
    return {e["name"]: e for e in CONTRACT["routes"][route]["examples"]}


def route_key(method: str, path: str) -> str:
    path = path.split("?")[0]
    if method == "GET" and path.startswith(f"{T}/courses/"):
        return f"GET {T}/courses/{{course_id}}"
    return f"{method} {path}"


class PausingGates(F17Gates):
    """bound_profile waits on a barrier twice (arrive, then release) while `pause` is set."""

    def __init__(self) -> None:
        super().__init__()
        self.pause: threading.Barrier | None = None
        self.events: list[str] = []

    def profile_snapshot(self, read_profile_id):
        self.events.append("snapshot")
        return super().profile_snapshot(read_profile_id)

    @contextmanager
    def bound_profile(self, gen):
        if self.pause is not None:
            self.pause.wait()
            self.pause.wait()
        with super().bound_profile(gen):
            yield


class Env:
    def __init__(self, tmp_path: Path, *, pid: str = "p1", **store_kw) -> None:
        self.state = {"pid": pid, "guest": False, "stopped": False}
        self.gates = PausingGates()
        self.db = tmp_path / "f17_teach.sqlite"

        def check_token(request: Request) -> None:
            tok = request.headers.get("x-hg-token")
            if tok == "u":
                request.state.actor = "user"
            elif tok == "w":
                request.state.actor = "hive"
            else:
                raise HTTPException(status_code=401, detail="missing or invalid token")

        def require_user_actor(request: Request, detail: str) -> None:
            if getattr(request.state, "actor", "hive") != "user":
                raise HTTPException(status_code=403, detail=detail)

        self.ctx = {"check_origin": lambda r: None, "check_token": check_token,
                    "require_user_actor": require_user_actor, "is_guest": lambda: self.state["guest"],
                    "is_stopped": lambda: self.state["stopped"], "active_profile_id": lambda: self.state["pid"],
                    "f17_gates": self.gates, "f17_teach_db": self.db, "today": lambda: TODAY}
        with mock.patch.object(routes, "TeachStore", functools.partial(TeachStore, **store_kw)):
            router = routes.build_router(self.ctx)
        app = FastAPI()
        app.include_router(router)
        self.app = app
        self.c = TestClient(app)

    def call(self, method: str, path: str, body=None, *, raw: bytes | None = None, headers=U, client=None):
        c = client or self.c
        if raw is not None:
            r = c.request(method, path, content=raw, headers={**headers, "content-type": "application/json"})
        elif body is not None:
            r = c.request(method, path, json=body, headers=headers)
        else:
            r = c.request(method, path, headers=headers)
        if checker is not None:
            checker.validate_response(CONTRACT, route_key(method, path), r.status_code, r.json())
        return r

    def add(self, deck="maths", front="f", back="b", tags=None, **kw):
        body = {"deck": deck, "front": front, "back": back}
        if tags is not None:
            body["tags"] = tags
        return self.call("POST", f"{T}/cards/add", body, **kw)

    def dump(self) -> list[tuple]:
        if not self.db.exists():
            return []
        with sqlite3.connect(self.db) as conn:
            try:
                return conn.execute("SELECT * FROM f17_srs_card ORDER BY profile_id, id").fetchall()
            except sqlite3.OperationalError:
                return []


def store_for(tmp_path: Path, **kw) -> tuple[TeachStore, F17Gates]:
    return TeachStore(tmp_path / "s.sqlite", today=lambda: TODAY, **kw), F17Gates()


def counter_ids(prefix="c-"):
    n = iter(range(1, 10 ** 6))
    return lambda: f"{prefix}{next(n):04d}"


def course_with(**edits) -> dict:
    """The contract's valid example course, with a text field replaced."""
    c = copy.deepcopy(examples(f"POST {T}/courses/validate")["valid"]["request"]["course"])
    for k, v in edits.items():
        if k in ("title", "summary"):
            c[k] = v
        elif k == "lesson_title":
            c["lessons"][0]["title"] = v
        elif k == "step_text":
            c["lessons"][0]["steps"][0]["text"] = v
        elif k in ("front", "back"):
            c["lessons"][0]["steps"][1][k] = v
    return c


# ---- corpus (r3 M5: prose for free text, written-out slug equivalents for restricted fields) ----
REFUSED_PROSE = ["XP", "\u0425\u0420", "streaks", "s t r e a k", "\u0455tr\u0435ak", "st\u200break", "unlock",
                 "locked", "badge", "overdue", "daily bonus", "countdown", "FOMO", "level up", "leaderboard",
                 "reward", "don't miss", "dont miss", "trophies", "prerequisites", "earn 100 points", "90% score",
                 "your score", "high score"]
REFUSED_SLUGS = ["xp", "streaks", "unlock", "locked", "badge", "overdue", "daily-bonus", "countdown", "fomo",
                 "level-up", "leaderboard", "reward", "dont-miss", "trophies", "prerequisites", "high-score",
                 "your-score"]
ACCEPTED_PROSE = ["expression", "points on the line", "plot 5 points", "express", "lockstep", "sea level",
                  "z-score", "rank of a matrix", "score the line", "90% confidence interval"]
ACCEPTED_SLUGS = ["expression", "points-on-the-line", "plot-5-points", "express", "lockstep", "sea-level",
                  "z-score", "rank-of-a-matrix", "score-the-line", "90-confidence-interval"]
PROSE_FIELDS = ("title", "summary", "lesson_title", "step_text", "front", "back")


def test_calm_corpus_all_entry_points(tmp_path):
    env = Env(tmp_path)
    for w in REFUSED_PROSE:
        for f in PROSE_FIELDS:
            r = env.call("POST", f"{T}/courses/validate", {"course": course_with(**{f: w})})
            assert (r.status_code, r.json()) == (400, {"detail": CALM}), (w, f)
        for f in ("front", "back"):
            r = env.add(**{f: w})
            assert (r.status_code, r.json()) == (400, {"detail": CALM}), (w, f)
    for s in REFUSED_SLUGS:
        for r in (env.add(deck=s), env.add(tags=[s]), env.call("GET", f"{T}/cards/due?deck={s}"),
                  env.call("POST", f"{T}/cards/export", {"deck": s})):
            assert (r.status_code, r.json()) == (400, {"detail": CALM}), s
    for w in ACCEPTED_PROSE:
        for f in PROSE_FIELDS:
            assert env.call("POST", f"{T}/courses/validate", {"course": course_with(**{f: w})}).status_code == 200
        assert env.add(front=w, back=w).status_code == 200
    for s in ACCEPTED_SLUGS:
        assert env.add(deck=s, tags=[s]).status_code == 200, s
        due = env.call("GET", f"{T}/cards/due?deck={s}").json()
        assert [c["deck"] for c in due["cards"]] == [s]
        assert env.call("POST", f"{T}/cards/export", {"deck": s}).status_code == 200
    for bad in ("Points On The Line", "z score"):  # refused for shape, never for calm
        for r in (env.add(deck=bad), env.call("GET", f"{T}/cards/due?deck={quote(bad)}"),
                  env.call("POST", f"{T}/cards/export", {"deck": bad})):
            assert r.status_code == 400 and r.json()["detail"] != CALM and bad not in r.text
    assert env.dump() and all(row[0] == "p1" for row in env.dump())


test_calm_math_and_grammar_compatible_corpus = test_calm_corpus_all_entry_points


def test_calm_error_detail_is_fixed_and_never_echoes(tmp_path):
    env = Env(tmp_path)
    for w in REFUSED_PROSE:
        with pytest.raises(ts.CalmDesignError) as ei:
            ts.check_teach_text(w, "title")
        assert str(ei.value) == CALM
        for r in (env.call("POST", f"{T}/courses/validate", {"course": course_with(title=w)}), env.add(front=w)):
            assert r.json() == {"detail": CALM} and r.content == json.dumps({"detail": CALM}, separators=(",", ":")).encode()
    for s in REFUSED_SLUGS:
        r = env.add(deck=s)
        assert r.json() == {"detail": CALM} and s not in r.text
    ex = examples(f"POST {T}/courses/validate")["calm_refused"]
    r = env.call("POST", f"{T}/courses/validate", ex["request"])
    assert (r.status_code, r.json()) == (ex["status"], ex["response"])
    assert CONTRACT["details"]["calm"] == CALM


def test_maths_words_accepted(tmp_path):
    for w in ACCEPTED_PROSE + ACCEPTED_SLUGS:
        ts.check_teach_text(w, "text")
    for w in ACCEPTED_PROSE:
        for f in PROSE_FIELDS:
            ts.validate_course(course_with(**{f: w}))
        c = copy.deepcopy(ts.BUILTIN_COURSES[0])
        c["lessons"][0]["steps"][2]["alt"] = w
        ts.validate_course(c)
    store, gates = store_for(tmp_path)
    for w, s in zip(ACCEPTED_PROSE, ACCEPTED_SLUGS):
        assert store.add_card("p1", gates.profile_gen, gates, s, w, w, [s])["card"]["front"] == w
        assert store.export_anki_text("p1", gates.profile_gen, gates, s)["rows"] == 1


def _mutations():
    base = ts.get_course("lines-and-slopes")
    out = []

    def m(fn):
        c = copy.deepcopy(base)
        fn(c)
        out.append(c)

    lesson = lambda c: c["lessons"][0]  # noqa: E731
    for key in ("locked", "unlock_after", "prerequisite", "xp", "streak", "score", "reward"):
        for i in range(4):
            m(lambda c, k=key, i=i: lesson(c)["steps"][i].__setitem__(k, False))
        m(lambda c, k=key: lesson(c).__setitem__(k, 0))
        m(lambda c, k=key: c.__setitem__(k, 0))
    m(lambda c: lesson(c)["steps"][0].__setitem__("kind", "quiz"))
    for i in range(4):
        m(lambda c, i=i: lesson(c)["steps"][i].__setitem__("extra", "x"))
    code = copy.deepcopy(ts.get_course("python-first-steps"))
    code["lessons"][0]["steps"][1]["extra"] = "x"
    out.append(code)
    for bad in ("Lines", "-x", "a_b", "", "a" * 65):
        m(lambda c, b=bad: c.__setitem__("id", b))
        m(lambda c, b=bad: lesson(c).__setitem__("id", b))
        m(lambda c, b=bad: lesson(c)["steps"][0].__setitem__("id", b))
    m(lambda c: c["lessons"].append({"id": "two", "title": "Two", "steps": [
        {"id": "what", "kind": "explain", "text": "Again."}]}))
    m(lambda c: lesson(c)["steps"][1].__setitem__("problem_kind", "cubic"))
    code2 = copy.deepcopy(ts.get_course("python-first-steps"))
    code2["lessons"][0]["steps"][1]["exercise_id"] = "no-such-exercise"
    out.append(code2)
    plot = lambda c: lesson(c)["steps"][2]  # noqa: E731
    m(lambda c: plot(c).pop("alt"))
    m(lambda c: plot(c).__setitem__("x_max", plot(c)["x_min"]))
    m(lambda c: plot(c).update(x_min=5, x_max=-5))
    m(lambda c: plot(c).__setitem__("x_max", 1e6 + 1))
    m(lambda c: plot(c).__setitem__("x_min", float("nan")))
    m(lambda c: plot(c).__setitem__("x_min", True))
    setters = [lambda c, v: c.__setitem__("title", v), lambda c, v: c.__setitem__("summary", v),
               lambda c, v: lesson(c).__setitem__("title", v), lambda c, v: lesson(c)["steps"][0].__setitem__("text", v),
               lambda c, v: plot(c).__setitem__("alt", v), lambda c, v: lesson(c)["steps"][3].__setitem__("front", v),
               lambda c, v: lesson(c)["steps"][3].__setitem__("back", v)]
    for s in setters:
        for bad in ("", "a" * 2001, "a\x00b", "a\rb"):
            m(lambda c, s=s, b=bad: s(c, b))
    step = lambda i: {"id": f"s{i}", "kind": "explain", "text": "Read."}  # noqa: E731
    m(lambda c: c.__setitem__("lessons", [{"id": f"l{i}", "title": "L", "steps": [step(i)]} for i in range(33)]))
    m(lambda c: lesson(c).__setitem__("steps", [step(i) for i in range(25)]))
    m(lambda c: c.__setitem__("lessons", [{"id": f"l{j}", "title": "L", "steps": [step(j * 24 + i) for i in range(24)]}
                                          for j in range(11)]))  # 264 > 256 steps
    m(lambda c: lesson(c).__setitem__("steps", [{**lesson(c)["steps"][2], "id": f"p{i}"} for i in range(17)]))
    return out


def test_courses_validate_and_builtins(tmp_path, monkeypatch):
    env = Env(tmp_path)
    for name, ex in examples(f"GET {T}/courses/{{course_id}}").items():
        r = env.call("GET", f"{T}/courses/{ex['path']['course_id']}")
        assert (r.status_code, r.json()) == (ex.get("status", 200), ex["response"]), name
    ex = examples(f"GET {T}/status")["status"]
    assert env.call("GET", f"{T}/status").json() == ex["response"]
    ex = examples(f"GET {T}/exercises")["list"]
    assert env.call("GET", f"{T}/exercises").json() == ex["response"]
    ex = examples(f"POST {T}/courses/validate")["valid"]
    assert env.call("POST", f"{T}/courses/validate", ex["request"]).json() == ex["response"]
    r = env.call("POST", f"{T}/courses/validate", raw=b"{" + b"x" * 262144)  # 256 KiB + 1, invalid JSON
    assert r.status_code == 413

    def boom(*a, **k):
        raise AssertionError("validation sampled a plot")
    monkeypatch.setattr(ts, "plot_samples", boom)
    for c in ts.BUILTIN_COURSES:
        assert ts.validate_course(copy.deepcopy(c)) == c
    assert env.call("POST", f"{T}/courses/validate", {"course": ts.get_course("lines-and-slopes")}).status_code == 200
    ok = ts.get_course("lines-and-slopes")
    ok["lessons"][0]["steps"][0]["text"] = "a\nb"
    ts.validate_course(ok)
    muts = _mutations()
    assert len(muts) > 90
    for i, c in enumerate(muts):
        with pytest.raises(CourseError):
            ts.validate_course(c)
        try:
            raw = json.dumps({"course": c}, allow_nan=False).encode()
        except ValueError:  # NaN cannot travel as JSON; read_json refuses it anyway
            continue
        r = env.call("POST", f"{T}/courses/validate", raw=raw)
        assert r.status_code == 400 and r.json()["detail"].startswith("CourseError: "), i


PLOT_REFUSED = ["x^x", "x^9", "x^-9", "x^2^2", "x^0.5", "2^x", "y", "sin", "sin(x, 1)", "foo(x)", "x.real", "1e7",
                "123456789", "1000001", "__import__", "x if x else 1", "[x]", '"x"', "lambda: x",
                "+".join(["x"] * 40), "sin(" * 13 + "x" + ")" * 13]


def test_plot_examples_exact_and_refusals(tmp_path, monkeypatch):
    env = Env(tmp_path)
    for name, ex in examples(f"POST {T}/plot").items():
        r = env.call("POST", f"{T}/plot", ex["request"])
        assert (r.status_code, r.json()) == (ex.get("status", 200), ex["response"]), name
    calls = []
    real = ts._walk_value
    monkeypatch.setattr(ts, "_walk_value", lambda *a: calls.append(a) or real(*a))
    for e in PLOT_REFUSED:
        with pytest.raises(ValueError):
            ts.plot_samples(e)
        assert env.call("POST", f"{T}/plot", {"expr": e}).status_code == 400, e
    assert calls == []
    ts.plot_samples("x", n=2)
    assert len(calls) == 2  # the spy does see real sampling
    code = ("import sys; sys.path.insert(0, sys.argv[1]); from scaffold.learning import teach_studio as ts\n"
            "for e in ['+'.join(['x'] * 12), 'sin(' * 6 + 'x' + ')' * 6, 'x^8']:\n"
            "    assert ts.plot_samples(e, -1e6, 1e6, 1001)['n'] == 1001\nprint('OK')")
    p = subprocess.run([sys.executable, "-I", "-B", "-c", code, str(ROOT)], capture_output=True, text=True, timeout=5)
    assert p.returncode == 0 and p.stdout.strip() == "OK", p.stderr


def test_plot_parse_errors_are_400_not_500(tmp_path):
    env = Env(tmp_path)
    for e in ["1+" * 99 + "1", "(" * 99 + "x" + ")" * 99, "(" * 13 + "x" + ")" * 13, "2x", "x+", ")", "(x",
              "x" * 201, "x\u00b2"]:
        r = env.call("POST", f"{T}/plot", {"expr": e})
        assert r.status_code == 400 and r.json()["detail"].startswith("ValueError: "), e
        assert e not in r.json()["detail"]
    r = env.call("POST", f"{T}/plot", {"expr": "(" * 12 + "x" + ")" * 12})
    assert r.status_code == 200
    assert r.json()["points"] == env.call("POST", f"{T}/plot", {"expr": "x"}).json()["points"]


def test_srs_schedule_sm2(tmp_path):
    s = {"ease": 2.5, "interval_days": 0, "reps": 0}
    got = []
    for g in (5, 5, 4):
        s = ts.srs_schedule(s, g, TODAY)
        got.append((s["interval_days"], s["ease"], s["due"]))
    assert got == [(1, 2.6, "2026-12-20"), (6, 2.7, "2026-12-25"), (16, 2.7, "2027-01-04")]
    r = ts.srs_schedule(s, 2, TODAY)
    assert (r["interval_days"], r["reps"]) == (1, 0)
    e = {"ease": 2.5, "interval_days": 0, "reps": 0}
    for _ in range(10):
        e = ts.srs_schedule(e, 0, TODAY)
        assert e["ease"] >= 1.3
    assert e["ease"] == 1.3
    env = Env(tmp_path, new_id=counter_ids())
    cid = env.add().json()["card"]["id"]
    for g in (6, True, "5", -1, 5.0):
        r = env.call("POST", f"{T}/cards/review", {"card_id": cid, "grade": g})
        assert r.status_code == 400, g
        with pytest.raises(ValueError):
            ts.srs_schedule(s, g, TODAY)
    ex = examples(f"POST {T}/cards/review")["reviewed"]
    (tmp_path / "b").mkdir()
    env2 = Env(tmp_path / "b", new_id=counter_ids())
    env2.add(front="slope of 2*x+1", back="2", tags=["lines"])
    r = env2.call("POST", f"{T}/cards/review", ex["request"])
    assert r.json() == ex["response"]


def test_srs_repeat_reviews_capped_no_overflow(tmp_path):
    store, gates = store_for(tmp_path)
    cid = store.add_card("p1", 0, gates, "maths", "f", "b")["card"]["id"]
    for _ in range(60):
        card = store.review("p1", 0, gates, cid, 5)["card"]
        assert card["interval_days"] <= ts.MAX_INTERVAL_DAYS
        date.fromisoformat(card["due"])
    assert card["interval_days"] == 3650 and card["reps"] == 60
    assert ts.srs_schedule({"ease": 1e308, "interval_days": 10 ** 30, "reps": 9}, 5, TODAY)["interval_days"] == 3650


def test_parallel_reviews_no_lost_update(tmp_path):
    store, gates = store_for(tmp_path)
    cid = store.add_card("p1", 0, gates, "maths", "f", "b")["card"]["id"]
    bar = threading.Barrier(2)
    errs = []

    def go():
        try:
            bar.wait()
            store.review("p1", 0, gates, cid, 5)
        except Exception as exc:  # noqa: BLE001
            errs.append(exc)
    ts_ = [threading.Thread(target=go) for _ in range(2)]
    [t.start() for t in ts_]
    [t.join(30) for t in ts_]
    assert errs == []
    with sqlite3.connect(store.db_path) as conn:
        assert conn.execute("SELECT reps FROM f17_srs_card").fetchone() == (2,)


def test_deck_cap_atomic_under_race(tmp_path):
    env = Env(tmp_path)
    assert env.add().status_code == 200
    with sqlite3.connect(env.db) as conn:
        conn.executemany("INSERT INTO f17_srs_card VALUES ('p1', ?, 'maths', 'f', 'b', '[]', 2.5, 0, 0, '2026-12-19')",
                         [(f"fill-{i}",) for i in range(4998)])
    bar = threading.Barrier(2)
    res = []
    clients = [TestClient(env.app), TestClient(env.app)]

    def go(c):
        bar.wait()
        res.append(env.add(client=c).status_code)
    th = [threading.Thread(target=go, args=(c,)) for c in clients]
    [t.start() for t in th]
    [t.join(60) for t in th]
    assert sorted(res) == [200, 400]
    with sqlite3.connect(env.db) as conn:
        assert conn.execute("SELECT COUNT(*) FROM f17_srs_card WHERE deck='maths'").fetchone() == (5000,)


NEUTRAL = [("a\tb", "a b"), ("a\nb", "a b"), ("a\rb", "a b"), ("a\x00b", "a b"), ("=1+1", "'=1+1"),
           ("  +cmd", "'  +cmd"), ("-2", "'-2"), ("@x", "'@x"), ("#x", "'#x"), ("|x", "'|x"), ("a=b", "a=b")]


def test_export_two_rows_exact_bytes(tmp_path):
    env = Env(tmp_path, new_id=counter_ids())
    env.add(front="slope of 2*x+1", back="2", tags=["lines"])
    ex = examples(f"POST {T}/cards/export")["exported"]
    r = env.call("POST", f"{T}/cards/export", ex["request"])
    assert r.json() == ex["response"]
    env.add(front="2+2", back="4", tags=["sums", "a-b_c"])
    head = "#separator:tab\n#html:false\n#notetype:Basic\n#deck:maths\n#tags column:3\n"
    text = head + "slope of 2*x+1\t2\tlines\n2+2\t4\tsums a-b_c\n"
    r = env.call("POST", f"{T}/cards/export", {"deck": "maths"}).json()
    assert r == {"ok": True, "deck": "maths", "filename": "maths.txt", "text": text, "rows": 2,
                 "bytes": len(text.encode("utf-8")), "format": "anki_tsv"}
    assert r["bytes"] == 110
    rows = [ln.split("\t") for ln in r["text"].split("\n")[5:-1]]
    assert rows == [["slope of 2*x+1", "2", "lines"], ["2+2", "4", "sums a-b_c"]]
    for i, (raw, want) in enumerate(NEUTRAL):
        assert env.add(deck=f"n{i}", front=raw, back=raw, tags=["t-1"]).status_code == 200
        out = env.call("POST", f"{T}/cards/export", {"deck": f"n{i}"}).json()["text"]
        lines = out.split("\n")
        assert len(lines) == 7 and lines[-1] == ""
        assert lines[5].split("\t") == [want, want, "t-1"], raw
    assert env.add(tags=["=x"]).status_code == 400  # a tag can never start a formula: slug pattern


PRIVATE = [("POST", f"{T}/cards/add", {"deck": "maths", "front": "f", "back": "b"}),
           ("POST", f"{T}/cards/review", {"card_id": "c-0001", "grade": 5}),
           ("GET", f"{T}/cards/due?deck=maths", None),
           ("POST", f"{T}/cards/export", {"deck": "maths"})]


def test_profile_snapshot_taken_before_await(tmp_path, monkeypatch):
    env = Env(tmp_path, new_id=counter_ids())
    env.add()
    ev = env.gates.events
    real_thread, real_read = asyncio.to_thread, routes.read_json

    async def spy_thread(fn, *a, **k):
        ev.append("to_thread")
        return await real_thread(fn, *a, **k)

    async def spy_read(*a, **k):
        ev.append("read_json")
        return await real_read(*a, **k)
    monkeypatch.setattr(asyncio, "to_thread", spy_thread)
    monkeypatch.setattr(routes, "read_json", spy_read)
    for method, path, body in PRIVATE:
        ev.clear()
        assert env.call(method, path, body).status_code == 200, path
        want = ["snapshot", "to_thread"] if method == "GET" else ["snapshot", "read_json", "to_thread"]
        assert ev == want, (path, ev)


def _paused(env: Env, method: str, path: str, body):
    bar = threading.Barrier(2, timeout=20)
    env.gates.pause = bar
    out = {}
    t = threading.Thread(target=lambda: out.setdefault("r", env.call(method, path, body)))
    t.start()
    bar.wait()                                # the request is between BEGIN/query and bound_profile
    env.gates.profile_changing("profile_switch")
    bar.wait()                                # release it
    t.join(30)
    env.gates.pause = None
    return out["r"]


def test_profile_switch_between_begin_and_commit_rolls_back(tmp_path):
    env = Env(tmp_path, new_id=counter_ids())
    env.add(front="keep me")
    before = env.dump()
    for method, path, body in PRIVATE:
        r = _paused(env, method, path, body)
        assert (r.status_code, r.json()) == (409, {"detail": PROFILE_CHANGED_DETAIL}), path
        assert "keep me" not in r.text
        assert env.dump() == before, path


def test_two_profiles_isolated_and_foreign_id_404_equals_unknown(tmp_path):
    env = Env(tmp_path)
    env.state["pid"] = "p1"
    c1 = env.add(front="same").json()["card"]
    env.state["pid"] = "p2"
    c2 = env.add(front="same").json()["card"]
    for pid, mine in (("p1", c1), ("p2", c2)):
        env.state["pid"] = pid
        assert [c["id"] for c in env.call("GET", f"{T}/cards/due?deck=maths").json()["cards"]] == [mine["id"]]
        assert env.call("POST", f"{T}/cards/export", {"deck": "maths"}).json()["rows"] == 1
    env.state["pid"] = "p2"
    foreign = env.call("POST", f"{T}/cards/review", {"card_id": c1["id"], "grade": 5})
    unknown = env.call("POST", f"{T}/cards/review", {"card_id": "c-ffffffff", "grade": 5})
    assert foreign.status_code == 404 and foreign.content == unknown.content == b'{"detail":"card not found"}'
    env.state["guest"] = True
    for method, path, body in PRIVATE:
        assert env.call(method, path, body).status_code == 403, path
    env.state["guest"] = False
    for method, path, body in PRIVATE + PUBLIC:
        assert env.call(method, path, body, headers=W).status_code == 403, path
    assert env.call("GET", f"{T}/status", headers=W).status_code == 200


def test_lesson_package_exact_bytes_and_csp(tmp_path):
    env = Env(tmp_path)
    body = {"course_id": "lines-and-slopes", "lesson_id": "slope"}
    a, b = env.call("POST", f"{T}/lesson/package", body), env.call("POST", f"{T}/lesson/package", body)
    assert a.status_code == 200 and a.content == b.content
    p = a.json()
    page = p["html"]
    assert page.startswith("<!doctype html>\n") and '<html lang="en">' in page
    assert f'<meta http-equiv="Content-Security-Policy" content="{ts.LESSON_CSP}">' in page
    assert p["csp"] == "default-src 'none'; style-src 'unsafe-inline'; img-src data:"
    assert "<script" not in page.lower()
    alt = ts.get_course("lines-and-slopes")["lessons"][0]["steps"][2]["alt"]
    assert [htmlmod.unescape(t) for t in re.findall(r"<svg[^>]*><title>(.*?)</title>", page)] == [alt]
    assert p["a11y"] == {"lang": "en", "headings_ok": True, "images_without_alt": 0, "has_text_alternative": True}
    assert (p["filename_html"], p["filename_txt"]) == ("lines-and-slopes-slope.html", "lines-and-slopes-slope.txt")
    assert p["bytes"] == len(page.encode()) + len(p["txt"].encode())
    assert hashlib.sha256(page.encode()).hexdigest() == LESSON_HTML_SHA256
    c = ts.validate_course(course_with(title="</h1><script>", lesson_title="</h1><script>"))
    evil = ts._package(c, c["lessons"][0])["html"]
    assert "<script" not in evil.lower() and "&lt;/h1&gt;&lt;script&gt;" in evil
    ex = examples(f"POST {T}/lesson/package")["unknown"]
    r = env.call("POST", f"{T}/lesson/package", ex["request"])
    assert (r.status_code, r.json()) == (404, ex["response"])
    assert env.call("POST", f"{T}/lesson/package", {"course_id": "nope", "lesson_id": "x"}).json() == \
        {"detail": "course not found"}


LESSON_HTML_SHA256 = "eb2f48ff4bb164822216d6eb0572455640624ca55fffab64b75992fe0c53e9b1"

PUBLIC = [("GET", f"{T}/courses/lines-and-slopes", None), ("GET", f"{T}/exercises", None),
          ("POST", f"{T}/courses/validate", {"course": ts.get_course("lines-and-slopes")}),
          ("POST", f"{T}/plot", {"expr": "x^2"}),
          ("POST", f"{T}/lesson/package", {"course_id": "lines-and-slopes", "lesson_id": "slope"})]

_AUDIT = {"on": False, "events": []}


def _hook(event, args):
    if _AUDIT["on"] and event in ("open", "os.mkdir", "os.rename", "os.replace"):
        _AUDIT["events"].append((event, args))


def test_no_file_writes_anywhere(tmp_path):
    env = Env(tmp_path, new_id=counter_ids())
    sys.addaudithook(_hook)
    allowed = {str(env.db) + s for s in ("", "-journal", "-wal", "-shm")}
    _AUDIT["events"].clear()
    _AUDIT["on"] = True
    try:
        assert env.call("GET", f"{T}/status").status_code == 200
        for method, path, body in PRIVATE + PUBLIC:
            assert env.call(method, path, body).status_code == 200, path
        probe = tmp_path / "probe.txt"
        open(probe, "w").close()  # positive control: the spy must see this write
    finally:
        _AUDIT["on"] = False
    bad = []
    wflags = os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_APPEND | os.O_TRUNC
    for event, args in _AUDIT["events"]:
        if event == "open":
            path, mode, flags = args
            writes = (isinstance(mode, str) and any(ch in mode for ch in "wax+")) or \
                     (mode is None and isinstance(flags, int) and flags & wflags)
            if writes and str(path) not in allowed:
                bad.append((event, args))
        else:
            bad.append((event, args))
    assert [str(a[0]) for _, a in bad] == [str(probe)], bad
    assert env.dump()


def test_cold_status_and_exercises_spawn_nothing():
    code = r"""
import os, subprocess, sys
def boom(*a, **k):
    raise RuntimeError("spawn attempted")
class NoPopen(subprocess.Popen):  # a class, so asyncio's windows_utils can still subclass it at import
    def __init__(self, *a, **k):
        raise RuntimeError("spawn attempted")
subprocess.Popen = NoPopen; subprocess.run = boom; os.system = boom
sys.path.insert(0, sys.argv[1])
from fastapi import FastAPI, Request
from fastapi.testclient import TestClient
from scaffold.coordinator.f17_http import F17Gates
from scaffold.coordinator.routes_f17_teach import build_router
def tok(r: Request):
    r.state.actor = "user"
def user(r, d):
    pass
ctx = {"check_origin": lambda r: None, "check_token": tok, "require_user_actor": user, "is_guest": lambda: False,
       "is_stopped": lambda: False, "active_profile_id": lambda: "p1", "f17_gates": F17Gates(),
       "f17_teach_db": sys.argv[2]}
app = FastAPI(); app.include_router(build_router(ctx)); c = TestClient(app)
a = c.get("/api/f17/teach/status"); b = c.get("/api/f17/teach/exercises")
assert a.status_code == 200 and a.json()["code_sandbox"]["execution"] == "NOT_RUN", a.text
assert b.status_code == 200 and len(b.json()["exercises"]) == 3, b.text
print("OK")
"""
    import tempfile
    with tempfile.TemporaryDirectory() as d:
        p = subprocess.run([sys.executable, "-I", "-B", "-c", code, str(ROOT), str(Path(d) / "cold.sqlite")],
                           capture_output=True, text=True, timeout=120)
        assert not (Path(d) / "cold.sqlite").exists()  # status and exercises never open the store
    assert p.returncode == 0 and p.stdout.strip() == "OK", p.stderr


PRODUCT = [ROOT / "scaffold/learning/teach_studio.py", ROOT / "scaffold/coordinator/routes_f17_teach.py"]


def test_no_execution_code():
    banned = {"subprocess", "runpy", "exec", "eval", "compile", "__import__"}
    for f in PRODUCT:
        src = f.read_text("utf-8")
        assert "scaffold.sandbox" not in src and "subprocess" not in src and "runpy" not in src, f
        for node in ast.walk(ast.parse(src)):
            if isinstance(node, ast.Import):
                assert not any(a.name.split(".")[0] in banned or a.name.startswith("scaffold.sandbox")
                               for a in node.names), f
            elif isinstance(node, ast.ImportFrom):
                mod = node.module or ""
                assert mod.split(".")[0] not in banned and not mod.startswith("scaffold.sandbox"), f
                assert not any(a.name in banned or a.name == "sandbox" for a in node.names), f
            elif isinstance(node, ast.Name):
                assert node.id not in banned, (f, node.id)
            elif isinstance(node, ast.Attribute):
                assert node.attr not in banned, (f, node.attr)
    assert not any("/run" in r for r in CONTRACT["routes"] if "/teach/" in r)
    paths = {r.path for r in routes.build_router({**{k: None for k in routes._REQUIRED_CTX},
                                                   "f17_teach_db": "unused.sqlite"}).routes}
    assert not any("run" in p for p in paths) and len(paths) == 10


def test_router_contract_validation(tmp_path):
    if checker is None:  # pragma: no cover
        pytest.skip("f17_contract_check.py is absent")
    env = Env(tmp_path, new_id=counter_ids())
    everything = [("GET", f"{T}/status", None)] + PRIVATE + PUBLIC
    for method, path, body in everything:
        assert env.call(method, path, body, headers={}).status_code == 401, path
    env.state["stopped"] = True
    for method, path, body in PRIVATE[:2]:
        r = env.call(method, path, body)
        assert (r.status_code, r.json()) == (423, {"detail": "STOP is latched"}), path
    env.state["stopped"] = False
    env.state["guest"] = True
    for method, path, body in PRIVATE:
        assert env.call(method, path, body).status_code == 403, path
    for method, path, body in PUBLIC:
        assert env.call(method, path, body).status_code == 200, path  # public teaching material stays open
    env.state["guest"] = False
    for method, path, body in PRIVATE + PUBLIC:
        assert env.call(method, path, body, headers=W).status_code == 403, path
    spoofs = {"today": "2030-01-01", "profile_id": "p2", "tests": [], "output_path": "C:/x"}
    for method, path, body in PRIVATE + PUBLIC:
        for k, v in spoofs.items():
            if method == "GET":
                r = env.call("GET", (path + ("&" if "?" in path else "?")) + f"{k}=1")
                if "/cards/due" in path:
                    assert r.status_code == 400, (path, k)
                continue
            r = env.call(method, path, {**body, k: v})
            assert r.status_code == 400 and k not in r.json()["detail"], (path, k)
    for method, path, body in everything:
        assert env.call(method, path, body).status_code == 200, path
    for route, spec in CONTRACT["routes"].items():
        if "/teach/" not in route:
            continue
        for ex in spec["examples"]:
            checker.validate_request(CONTRACT, route, ex)


def test_card_busy_contract_and_rollback(tmp_path):
    env = Env(tmp_path, new_id=counter_ids(), timeout=0.1)
    cid = env.add(front="secret front").json()["card"]["id"]
    before = env.dump()
    holder = sqlite3.connect(env.db, isolation_level=None)
    holder.execute("BEGIN EXCLUSIVE")
    try:
        for method, path, body in [("POST", f"{T}/cards/add", {"deck": "maths", "front": "new", "back": "b"}),
                                   ("POST", f"{T}/cards/review", {"card_id": cid, "grade": 5}),
                                   ("GET", f"{T}/cards/due?deck=maths", None),
                                   ("POST", f"{T}/cards/export", {"deck": "maths"})]:
            r = env.call(method, path, body)
            assert (r.status_code, r.json()) == (503, BUSY), path
            assert "secret" not in r.text
    finally:
        holder.execute("ROLLBACK")
        holder.close()
    assert env.dump() == before
    for r in (env.call("POST", f"{T}/cards/add", {"front": "f", "back": "b"}), env.add(deck=""), env.add(deck="a/b"),
              env.call("GET", f"{T}/cards/due"), env.call("GET", f"{T}/cards/due?deck="),
              env.call("GET", f"{T}/cards/due?deck=a/b"), env.call("POST", f"{T}/cards/export", {"deck": "a/b"})):
        assert r.status_code == 400 and "a/b" not in r.json()["detail"], r.text


class FakeProfile:
    def __init__(self, gates):
        self.gates, self.pid = gates, "default"

    def __call__(self):
        return self.pid

    def initialize(self):
        self.gates.profile_changing("profile_init")
        self.pid = "p_1"


def _assert_p1_owns_card(env: Env):
    rows = env.dump()
    assert rows and {r[0] for r in rows} == {"p_1"}
    cards = env.call("GET", f"{T}/cards/due?deck=maths").json()["cards"]
    assert [c["front"] for c in cards] == ["first"]
    assert env.call("POST", f"{T}/cards/review", {"card_id": cards[0]["id"], "grade": 5}).status_code == 200
    assert env.call("POST", f"{T}/cards/export", {"deck": "maths"}).json()["rows"] == 1


def test_first_card_survives_profile_initialization(tmp_path):
    # Order A: the add snapshots "default", then initialization lands before its commit -> 409, no row.
    (tmp_path / "a").mkdir()
    env = Env(tmp_path / "a")
    fake = FakeProfile(env.gates)
    env.ctx["active_profile_id"] = fake
    bar = threading.Barrier(2, timeout=20)
    env.gates.pause = bar
    out = {}
    t = threading.Thread(target=lambda: out.setdefault("r", env.add(front="first")))
    t.start()
    bar.wait()
    fake.initialize()
    bar.wait()
    t.join(30)
    env.gates.pause = None
    assert (out["r"].status_code, out["r"].json()) == (409, {"detail": PROFILE_CHANGED_DETAIL})
    assert env.dump() == []
    assert env.add(front="first").status_code == 200
    _assert_p1_owns_card(env)
    # Order B: initialization first, then the add commits under p_1.
    (tmp_path / "b").mkdir()
    env = Env(tmp_path / "b")
    fake = FakeProfile(env.gates)
    env.ctx["active_profile_id"] = fake
    bar = threading.Barrier(2, timeout=20)
    t = threading.Thread(target=lambda: (bar.wait(), out.__setitem__("r", env.add(front="first"))))
    t.start()
    fake.initialize()
    bar.wait()
    t.join(30)
    assert out["r"].status_code == 200 and out["r"].json()["card"]["front"] == "first"
    _assert_p1_owns_card(env)
    for d in ("a", "b"):
        with sqlite3.connect(tmp_path / d / "f17_teach.sqlite") as conn:
            assert conn.execute("SELECT COUNT(*) FROM f17_srs_card WHERE profile_id = 'default'").fetchone() == (0,)


def test_regression_tutor_unchanged():
    d = subprocess.run(["git", "diff", "--quiet", "dfbeb5a5381a0b3950867dcf92ef12397ad85b1b", "--", "scaffold/learning/tutor_engine.py"], cwd=ROOT)
    assert d.returncode == 0
    p = subprocess.run([sys.executable, "-B", "-m", "pytest", "scaffold/learning/test_learning_and_tutor.py", "-q",
                        "-p", "no:cacheprovider"], cwd=ROOT, capture_output=True, text=True, timeout=600)
    assert p.returncode == 0, p.stdout[-2000:]
