"""Focus 5 acceptance tests: Rank 6 recursive loop, Ranks 17/18 tutor, Charter H8 4A/4B. Offline, zero model calls."""
from __future__ import annotations

import ast
import http.server
import inspect
import json
import random
import re
import socket
import sys
import threading
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scaffold import hive_root  # noqa: E402

if str(hive_root.HIVE_SRC) not in sys.path:
    sys.path.insert(0, str(hive_root.HIVE_SRC))

from hive import lineage  # noqa: E402
from hive.run_state import RunStates  # noqa: E402
from hive.storage import Store  # noqa: E402

from scaffold.harmonia import Membrane, check_egress  # noqa: E402
from scaffold.learning import recursive_loop as rl  # noqa: E402
from scaffold.learning import tutor_engine as te  # noqa: E402
from scaffold.learning.recursive_loop import (  # noqa: E402
    Correction, Recipe, RecursiveLearner, SealedHoldout, Signer, optimize_recipe, split_corrections,
)
from scaffold.learning.tutor_engine import (  # noqa: E402
    KINDS, AnkiConnectAdapter, ScaffoldLedger, TutorSession, make_problem, verify_answer, walkthrough,
)

LEARNING_DIR = Path(__file__).resolve().parent
SEED32 = bytes(range(32))


# ---- network: only 127.0.0.1 may ever be dialled ------------------------------------------------
@pytest.fixture(autouse=True)
def loopback_only(monkeypatch):
    real = socket.create_connection

    def guarded(address, *a, **k):
        if address[0] != "127.0.0.1":
            raise OSError(f"network disabled in Focus 5 tests: {address!r}")
        return real(address, *a, **k)

    monkeypatch.setattr(socket, "create_connection", guarded)


@pytest.fixture
def mem(tmp_path):
    m = Membrane(tmp_path / "h.sqlite", tmp_path / "notes")
    yield m
    m.close()


# ---- unseen-correction generators (seeded, no fixed fixtures) -------------------------------------
_MON = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"]


def _gen_dates(r, n):
    out = []
    for _ in range(n):
        y, m, d = r.randint(1990, 2030), r.randint(1, 12), r.randint(1, 28)
        iso = f"{y:04d}-{m:02d}-{d:02d}"
        style = r.choice(["num", "name"])
        text = f"{m}/{d}/{y}" if style == "num" else f"{_MON[m - 1]} {d}, {y}"
        out.append(Correction("dates", text, iso))
    return out


def _gen_names(r, n):
    out = []
    for _ in range(n):
        a = "".join(r.choice("abcdefghij") for _ in range(r.randint(3, 8)))
        b = "".join(r.choice("klmnopqrst") for _ in range(r.randint(3, 8)))
        pad = " " * r.randint(0, 2)
        mangled = r.choice([str.upper, str.lower, lambda s: s])(a)
        out.append(Correction("names", f"{pad}{mangled}{' ' * r.randint(1, 3)}{b.upper()}{pad}", f"{a.title()} {b.title()}"))
    return out


def _gen_amounts(r, n):
    out = []
    for _ in range(n):
        v = r.randint(1000, 99_999_999)
        out.append(Correction("amounts", f" {v:,} ", str(v)))
    return out


def _gen_streets(r, n):
    abbr = {"St": "Street", "Ave": "Avenue", "Rd": "Road", "Blvd": "Boulevard"}
    out = []
    for _ in range(n):
        k = r.choice(list(abbr))
        num, name = r.randint(1, 9999), "".join(r.choice("abcdefghij") for _ in range(5)).title()
        out.append(Correction("streets", f"{num} {name} {k}", f"{num} {name} {abbr[k]}"))
    return out


def _all_domains(seed, n=36):
    r = random.Random(seed)
    return _gen_dates(r, n) + _gen_names(r, n) + _gen_amounts(r, n) + _gen_streets(r, n)


def _learner(tmp_path, **kw):
    return RecursiveLearner(tmp_path / "store", Signer(SEED32), n_trials=kw.pop("n_trials", 80), **kw)


# ---- §12 annotations ---------------------------------------------------------------------------
@pytest.mark.parametrize("mod", [rl, te])
def test_charter_annotations_and_no_model_or_cloud_imports(mod):
    assert mod.HANDSFREE_LEVEL == "H3" and mod.DATA_CLASS_MAX == "P0"
    assert mod.REGISTRY_ENTRY["handsfree_level"] == "H3" and mod.REGISTRY_ENTRY["data_class_max"] == "P0"
    tree = ast.parse(Path(mod.__file__).read_text(encoding="utf-8"))
    doc = ast.get_docstring(tree)
    assert "Charter enforcement" in doc and "§12" in doc
    banned = {"openai", "anthropic", "litellm", "httpx", "requests", "aiohttp", "torch", "transformers", "socket"}
    found = {a.name.split(".")[0] for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
    found |= {n.module.split(".")[0] for n in ast.walk(tree) if isinstance(n, ast.ImportFrom) and n.module and n.level == 0}
    assert not found & banned


def test_uses_canonical_hive_store_and_blocks_remote_p0(tmp_path):
    assert Path(Store.__module__ and sys.modules[Store.__module__].__file__).resolve().is_relative_to(hive_root.HIVE_SRC.resolve())
    with pytest.raises(PermissionError):
        check_egress("learning.remote", "P0", is_local=False)
    assert rl.optuna.__version__ == "5.1.0" and te.sp.__version__ == "1.14.0"


# ---- Rank 6: sealed holdout ----------------------------------------------------------------------
def test_holdout_is_sealed_disjoint_and_invisible_to_the_optimizer():
    cases = _gen_names(random.Random(5), 30)
    dev, hold = split_corrections(cases)
    assert not {hashed for hashed in hold.input_hashes()} & {rl.hashlib.sha256(c.input.encode()).hexdigest() for c in dev}
    assert len(hold) >= 3 and len(hold.seal) == 64
    assert "holdout" not in " ".join(inspect.signature(optimize_recipe).parameters)
    assert sorted(a for a in dir(hold) if not a.startswith("_")) == ["domain", "input_hashes", "score", "seal"]
    assert hold.score(Recipe()) < 1.0
    # the optimizer result depends on dev + seed only
    r1, _ = optimize_recipe(dev, seed=11, n_trials=40)
    r2, _ = optimize_recipe(dev, seed=11, n_trials=40)
    assert r1.sha256 == r2.sha256
    hold._cases = hold._cases + (("tampered", "tampered"),)  # M3: any mutation breaks the seal
    with pytest.raises(PermissionError):
        hold.score(Recipe())


def test_split_is_deterministic_and_rejects_tiny_sets():
    cases = _gen_dates(random.Random(1), 20)
    a = split_corrections(cases)
    b = split_corrections(list(reversed(cases)))
    assert a[1].seal == b[1].seal and [c.input for c in a[0]] == [c.input for c in b[0]]
    with pytest.raises(ValueError):
        split_corrections(cases[:4])
    with pytest.raises(ValueError):
        Correction("bad domain!", "a", "b")
    assert Correction.coerce(("d", "i", "e")) == Correction.coerce({"domain": "d", "input": "i", "expected": "e"})


# ---- Rank 6: end-to-end learning over >= 2 unseen domains ------------------------------------------
def test_learns_four_domains_promotes_signed_and_generalizes_to_fresh_unseen_data(tmp_path):
    learner = _learner(tmp_path)
    decisions = learner.learn(_all_domains(seed=101))
    assert set(decisions) == {"dates", "amounts", "names", "streets"}
    for domain, d in decisions.items():
        assert d.status == "promoted", (domain, d)
        assert d.candidate_holdout_score >= 0.9 and d.candidate_holdout_score > d.incumbent_holdout_score
        assert learner.verify_chain(domain) == []
        assert len(learner.chain(domain)) == 2  # signed baseline root + promoted candidate
        run = RunStates(learner.store).resume(d.candidate_genome)
        assert "ACCEPTED" in json.dumps(run, default=str)
    # brand-new corrections nobody trained or sealed on
    fresh = _all_domains(seed=90210, n=40)
    for domain in decisions:
        cases = [c for c in fresh if c.domain == domain]
        acc = sum(learner.apply(domain, c.input) == c.expected for c in cases) / len(cases)
        assert acc >= 0.9, (domain, acc)
    # different domains learned genuinely different recipes
    assert learner.recipe("dates").params["date"] == "mdy"
    assert learner.recipe("names").params["case"] == "title"
    amounts = learner.recipe("amounts").params  # thousands-separator removal and digits-only are equivalent here
    assert amounts["thousands"] or amounts["digits_only"]
    assert learner.recipe("streets").lookup.get("Ave") == "Avenue"


def test_second_round_is_recursive_warm_started_and_never_lowers_holdout_quality(tmp_path):
    learner = _learner(tmp_path)
    learner.learn(_all_domains(seed=1))
    before = {d: learner.recipe(d).sha256 for d in ("dates", "names")}
    second = learner.learn(_gen_dates(random.Random(77), 30) + _gen_names(random.Random(78), 30))
    for domain, d in second.items():
        assert d.status in {"promoted", "no_gain", "stable"}
        assert d.candidate_holdout_score >= d.incumbent_holdout_score or d.status != "promoted"
        assert learner.verify_chain(domain) == []
    if second["dates"].status != "promoted":
        assert learner.recipe("dates").sha256 == before["dates"]
    # state survives a process restart: reopen the same Store with a fresh learner
    reopened = RecursiveLearner(tmp_path / "store", Signer(SEED32))
    assert reopened.recipe("names").sha256 == learner.recipe("names").sha256
    assert reopened.history("names")[0]["event"] == "baseline"


def test_overfit_memorizer_is_stopped_by_the_sealed_holdout(tmp_path):
    learner = _learner(tmp_path)
    cases = _gen_names(random.Random(3), 30)
    dev, hold = split_corrections(cases)
    learner._ensure_root("names", hold)
    memo = Recipe({"lookup_support": 1, "strip": True, "collapse_ws": True},
                  {tok: exp for c in dev for tok, exp in zip(c.input.split(), c.expected.split())})
    assert rl.accuracy(memo, [(c.input, c.expected) for c in dev]) > 0.9  # looks great on dev
    d = learner.consider("names", memo, hold)
    assert d.status in {"no_gain", "rolled_back"} and d.active_genome == learner.chain("names")[0]["genome"]


# ---- Rank 6: rollback ------------------------------------------------------------------------------
def test_regressing_candidate_is_activated_then_automatically_rolled_back(tmp_path):
    learner = _learner(tmp_path)
    learner.learn(_gen_names(random.Random(9), 40))
    good = learner.incumbent("names")
    cases = _gen_names(random.Random(10), 20)
    hold = split_corrections(cases)[1]
    bad = Recipe({"case": "upper", "strip": True})
    d = learner.consider("names", bad, hold)
    assert d.status == "rolled_back" and "regress" in d.reason or "below" in d.reason
    assert learner.incumbent("names")["genome"] == good["genome"] and learner.recipe("names").sha256 == Recipe.from_json(good["recipe"]).sha256
    events = [h["event"] for h in learner.history("names")]
    assert events[-2:] == ["activated", "rolled_back"]
    assert "REJECTED" in json.dumps(RunStates(learner.store).resume(d.candidate_genome), default=str)
    assert learner.verify_chain("names") == []
    lenient = RecursiveLearner(tmp_path / "store", Signer(SEED32), pass_threshold=0.0)
    d2 = lenient.consider("names", Recipe({"case": "lower", "strip": True, "collapse_ws": True}), hold)
    assert d2.status == "rolled_back" and d2.reason == "regressed on sealed holdout"


def test_recheck_rolls_back_a_promoted_candidate_that_later_regresses(tmp_path):
    learner = RecursiveLearner(tmp_path / "store", Signer(SEED32), pass_threshold=0.5)
    h1 = SealedHoldout("drift", [Correction("drift", w, w.lower()) for w in ("ABC", "DeF", "GHI", "jKl")])
    lower = Recipe({"case": "lower"})
    assert learner.consider("drift", lower, h1).status == "promoted"
    assert learner.recipe("drift").sha256 == lower.sha256
    h2 = SealedHoldout("drift", [Correction("drift", w, w) for w in ("Hello", "World", "Abc", "Def")])
    d = learner.recheck("drift", h2)
    assert d.status == "rolled_back"
    assert learner.recipe("drift").sha256 == Recipe().sha256 and len(learner.chain("drift")) == 1
    assert learner.recheck("drift", h2).status == "stable"


def test_tampered_incumbent_and_wrong_signer_fail_closed(tmp_path):
    learner = _learner(tmp_path)
    learner.learn(_gen_amounts(random.Random(4), 30))
    chain = learner.chain("amounts")
    root_genome = chain[0]["genome"]
    chain[-1]["recipe"] = Recipe({"case": "upper"}).to_json()  # swap the recipe under the signature
    learner.store.set("learning/amounts/chain", chain)
    assert learner.verify_chain("amounts")  # reports the problem
    assert learner.recipe("amounts").sha256 == Recipe().sha256  # auto-rolled back to the signed baseline
    assert learner.incumbent("amounts")["genome"] == root_genome
    chain = learner.chain("amounts")
    chain[0]["recipe"] = Recipe({"case": "upper"}).to_json()
    learner.store.set("learning/amounts/chain", chain)
    with pytest.raises(PermissionError):
        learner.recipe("amounts")
    other = RecursiveLearner(tmp_path / "store", Signer(bytes([7] * 32)))
    with pytest.raises(PermissionError):
        other.consider("amounts", Recipe({"case": "lower"}), split_corrections(_gen_amounts(random.Random(6), 20))[1])


def test_signature_math_and_reproducible_key():
    s1, s2 = Signer(SEED32), Signer(SEED32)
    payload = {"a": 1, "b": [2, 3]}
    sig = s1.sign(payload)
    assert s1.public_hex == s2.public_hex and Signer.verify(s1.public_hex, payload, sig)
    assert not Signer.verify(s1.public_hex, {"a": 2, "b": [2, 3]}, sig) and not Signer.verify(s1.public_hex, payload, "zz")
    with pytest.raises(ValueError):
        Signer(b"short")


# ---- Ranks 17/18: STEM verification ---------------------------------------------------------------
def _truth_text(p):
    return ", ".join(str(r) for r in sorted(p.answer)) if isinstance(p.answer, frozenset) else te.sp.sstr(p.answer)


@pytest.mark.parametrize("kind", KINDS)
def test_sympy_verifies_ground_truth_and_rejects_wrong_answers(kind):
    for seed in range(25):
        p = make_problem(kind, seed)
        assert verify_answer(p, _truth_text(p))["correct"], (kind, seed, p.prompt)
        wrong = "x + 1000003" if not isinstance(p.answer, frozenset) else "424242"
        assert not verify_answer(p, wrong)["correct"]


def test_equivalent_forms_and_integral_constants_are_accepted():
    lin = make_problem("linear", 3)
    root = next(iter(lin.answer))
    assert verify_answer(lin, f"x = {root}")["correct"] and verify_answer(lin, f"{root * 2}/2")["correct"]
    integ = make_problem("integral", 4)
    assert verify_answer(integ, te.sp.sstr(integ.answer) + " + C")["correct"]
    assert verify_answer(integ, te.sp.sstr(integ.answer) + " + 7")["correct"]
    exp = make_problem("expand", 5)
    assert not verify_answer(exp, te.sp.sstr(exp.expr))["correct"]  # right value, but not expanded
    quad = make_problem("quadratic", 6)
    r1, r2 = sorted(quad.answer)
    assert verify_answer(quad, f"x = {r2} or x = {r1}")["correct"] and not verify_answer(quad, str(r1))["correct"]


@pytest.mark.parametrize("hostile", ["__import__('os').system('echo hi')", "x.__class__", "open('f')", "().__class__.__bases__",
                                     "x[0]", "lambda: 1", "", "a" * 500, "os.getcwd()", "x; import os"])
def test_hostile_answers_never_execute_and_never_raise(hostile):
    for kind in KINDS:
        v = verify_answer(make_problem(kind, 1), hostile)
        assert v["correct"] is False and v["readable"] is False


def test_walkthrough_steps_are_short_deterministic_and_verified():
    for kind in KINDS:
        for seed in range(15):
            p = make_problem(kind, seed)
            steps = walkthrough(p)
            assert 2 <= len(steps) <= 8 and steps == walkthrough(make_problem(kind, seed))
            assert all(len(s.split()) <= 25 for s in steps)


# ---- 4A scaffolding ---------------------------------------------------------------------------------
def test_scaffolding_levels_follow_4a_and_never_expose_the_count(mem):
    led = ScaffoldLedger(mem)
    assert led.public_view("h")["label"] == "guide"
    seen = []
    for i in range(5):
        seen.append(led.record_completion("h", unprompted=True))
    assert [v["level"] for v in seen] == [1, 1, 2, 2, 3] and seen[-1]["label"] == "graduated"
    assert all(set(v) == {"habit_id", "level", "label"} for v in seen)
    row = mem.conn.execute("SELECT unprompted_count, graduated_ts FROM scaffolding_level WHERE habit_id='h'").fetchone()
    assert row["unprompted_count"] == 5 and row["graduated_ts"]  # internal only
    assert mem.rank() == {"rank": "Master"}
    assert led.record_completion("h", unprompted=False)["level"] == 3  # prompted help never demotes (M7)
    with pytest.raises(PermissionError):
        led.record_completion("h", unprompted=True, actor="hive")
    # prompted completions do not advance the level
    for _ in range(6):
        led.record_completion("other", unprompted=False)
    assert led.public_view("other")["level"] == 0


def test_session_graduates_after_five_unprompted_and_assisted_work_does_not_count(mem):
    s = TutorSession(mem, "algebra", seed=7)
    first = s.start_problem("linear")
    assert first["scaffold"] == "guide" and "show me how" in first["support"].lower()
    how = s.show_me_how(first["problem_id"])
    assert how["risk_tier"] == 1 and len(how["spoken"].split(".")) <= 3
    prob = s._problems[first["problem_id"]]
    assert s.submit_answer(first["problem_id"], _truth_text(prob))["correct"]
    assert s.ledger.level("algebra") == 0  # assisted completion does not count
    for _ in range(5):
        item = s.start_problem(random.Random(0).choice(KINDS))
        assert s.submit_answer(item["problem_id"], _truth_text(s._problems[item["problem_id"]]))["correct"]
    assert s.ledger.public_view("algebra")["label"] == "graduated"
    quiet = s.start_problem("derivative")
    assert quiet["scaffold"] == "graduated" and "support" not in quiet
    assert not s.submit_answer(quiet["problem_id"], "not valid ^^")["correct"]


def test_levels_shape_the_support_text(mem):
    s = TutorSession(mem, "levels", seed=1)
    seen = {}
    for target in (0, 1, 3, 5):
        while s.ledger.level("levels") < {0: 0, 1: 1, 3: 2, 5: 3}[target]:
            s.ledger.record_completion("levels", unprompted=True)
        p = s.start_problem("expand")
        seen[p["scaffold"]] = p.get("support")
    assert seen["remind"].startswith("Reminder") and seen["check in"].endswith("?") and seen["graduated"] is None


def test_fresh_unseen_examples_never_repeat_and_keep_the_kind(mem):
    s = TutorSession(mem, "fresh", seed=3)
    first = s.start_problem("quadratic")
    prompts = {first["prompt"]}
    for _ in range(40):
        nxt = s.fresh_example(first["problem_id"])
        assert nxt["kind"] == "quadratic" and nxt["prompt"] not in prompts
        prompts.add(nxt["prompt"])


def test_prediction_experiment_commits_before_revealing(mem):
    s = TutorSession(mem, "predict", seed=2)
    q = s.begin_prediction("x^2 + 3*x", at=4)
    assert "20" not in q["prompt"] and "28" not in json.dumps(q)
    miss = s.predict(q["prediction_id"], "10")
    assert miss["matched"] is False and miss["actual"] == "28" and len(miss["experiment"]) == 5
    with pytest.raises(PermissionError):
        s.predict(q["prediction_id"], "28")
    assert s.ledger.level("predict") == 0
    q2 = s.begin_prediction("2*x + 1", at=3)
    assert s.predict(q2["prediction_id"], "7")["matched"] is True and s.ledger.level("predict") == 1
    with pytest.raises(ValueError):
        s.begin_prediction("x", at=1, var="w")


def test_no_pull_back_mechanics_in_any_output(mem):
    s = TutorSession(mem, "m7", seed=5)
    blob = []
    for kind in KINDS:
        item = s.start_problem(kind)
        blob.append(item)
        blob.append(s.show_me_how(item["problem_id"]))
        blob.append(s.submit_answer(item["problem_id"], "nonsense ??"))
        blob.append(s.submit_answer(item["problem_id"], _truth_text(s._problems[item["problem_id"]])))
    text = json.dumps(blob, default=str).lower()
    assert not re.search(r"streak|\bxp\b|points?\b|countdown|unprompted|count\b|last chance|hurry|missing out", text)
    rows = mem.conn.execute("SELECT why_plain FROM provenance_log").fetchall()
    assert rows and all(len(r["why_plain"].split()) <= 25 for r in rows)
    with pytest.raises(ValueError):
        te._clean("Keep your streak alive!")


# ---- loopback Anki adapter --------------------------------------------------------------------------
@pytest.mark.parametrize("url", ["http://192.168.1.5:8765", "http://localhost:8765", "https://127.0.0.1:8765",
                                 "http://user:pw@127.0.0.1:8765", "http://8.8.8.8:8765", "http://[::1]:8765", "file:///etc/x"])
def test_anki_refuses_every_non_loopback_url(url):
    with pytest.raises(PermissionError):
        AnkiConnectAdapter(url)


def _free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


def test_anki_fails_closed_offline_and_session_keeps_the_card_for_later(mem):
    anki = AnkiConnectAdapter(f"http://127.0.0.1:{_free_port()}", timeout=0.5)
    assert anki.ping() == {"ok": False, "offline": True, "error": "Anki is not reachable on this machine."}
    s = TutorSession(mem, "anki", anki=anki, seed=4)
    item = s.start_problem("derivative")
    v = s.submit_answer(item["problem_id"], _truth_text(s._problems[item["problem_id"]]))
    assert v["correct"] and "offline" in v["card"] and len(s.pending_cards) == 1


class _Anki(http.server.BaseHTTPRequestHandler):
    seen: list = []
    mode = "ok"

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        type(self).seen.append(body)
        if type(self).mode == "redirect":
            self.send_response(302)
            self.send_header("Location", "http://203.0.113.9/steal")
            self.end_headers()
            return
        out = json.dumps({"result": 6 if body["action"] == "version" else 1234, "error": None}).encode()
        self.send_response(200)
        self.send_header("Content-Length", str(len(out)))
        self.end_headers()
        self.wfile.write(out)

    def log_message(self, *a):
        pass


@pytest.fixture
def anki_server():
    _Anki.seen, _Anki.mode = [], "ok"
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _Anki)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield srv, _Anki
    srv.shutdown()
    srv.server_close()


def test_anki_talks_to_loopback_ignores_proxies_and_refuses_redirects(anki_server, monkeypatch, mem):
    srv, handler = anki_server
    monkeypatch.setenv("HTTP_PROXY", "http://127.0.0.1:1")
    monkeypatch.setenv("http_proxy", "http://127.0.0.1:1")
    anki = AnkiConnectAdapter(f"http://127.0.0.1:{srv.server_address[1]}", membrane=mem)
    # ProxyHandler({}) registers no proxy_open hooks; the live ping below proves the bogus proxy env is ignored
    assert not any(isinstance(h, te.urllib.request.ProxyHandler) and h.proxies for h in anki._opener.handlers)
    assert anki.ping() == {"ok": True, "offline": False, "result": 6}
    added = anki.add_card("2+2?", "4")
    assert added["ok"] and handler.seen[-1]["action"] == "addNote" and handler.seen[-1]["params"]["note"]["fields"]["Front"] == "2+2?"
    handler.mode = "redirect"
    assert anki.ping()["ok"] is False
    s = TutorSession(mem, "anki-live", anki=AnkiConnectAdapter(f"http://127.0.0.1:{srv.server_address[1]}"), seed=8)
    handler.mode = "ok"
    item = s.start_problem("expand")
    assert s.submit_answer(item["problem_id"], _truth_text(s._problems[item["problem_id"]]))["card"] == "added"


def test_offline_switch_does_not_block_loopback_but_blocks_remote_routes(mem):
    mem.set_offline_switch(True)
    assert check_egress("anki.connect", "P0", is_local=True, membrane=mem) == "P0"
    with pytest.raises(PermissionError):
        check_egress("cloud", "P2", is_local=False, membrane=mem)
