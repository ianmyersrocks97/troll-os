"""Focus 18 independent verification tests.

Run from the suite folder:
    python test_harness.py
(or pytest). Exercises independent portions (contract pin, case validation, semantic
recompute, recorded response scoring, mutation / dishonest-solver controls, Inspect
wiring) and real route replay against the product coordinator via
scaffold.coordinator.server.create_app(use_dbos=False) with app.state.token /
app.state.hive_token.
"""
from __future__ import annotations

from copy import deepcopy
import importlib
import json
import os
from pathlib import Path
import sys
from types import SimpleNamespace
from unittest.mock import patch

PRODUCT_ROOT = Path(__file__).resolve().parents[2]
if str(PRODUCT_ROOT) not in sys.path:
    sys.path.insert(0, str(PRODUCT_ROOT))
_EXT = os.environ.get("HIVE_PRODUCT_ROOT")
if _EXT:
    _EXT = str(Path(_EXT).resolve())
    if _EXT not in sys.path:
        sys.path.insert(0, _EXT)

from evals.focus18_professions import f18check as f
from evals.focus18_professions import task as entry

DEV = f.load_cases()
EXAMPLES = list(f.example_cases())
PRODUCT = f._PRODUCT


def fail(msg):
    raise AssertionError(msg)


def product_required():
    if not f.product_available():
        fail("scaffold.coordinator.server not importable; set HIVE_PRODUCT_ROOT or run inside the product checkout")


# ---------------- contract & cases ----------------

def test_contract_pin_local_copy():
    assert f.CONTRACT_MD.is_file(), "F18-contract.md must live next to f18check.py"
    assert f.CONTRACT_MD.resolve().parent == Path(__file__).resolve().parent
    assert f.CONTRACT_BYTES == f.CONTRACT_MD.read_bytes()
    assert f.CONTRACT_SHA == "e7f0c93d05b9b929063a49c0e0b1df0a2198d489670cc234c78c916ab5ea0231"
    assert len(f.STUDIOS) == 16 and f.STUDIO_IDS == [s["id"] for s in f.STUDIOS]


def test_dev_cases_load_and_validate():
    assert len(DEV) == 62, f"expected 62 dev cases, got {len(DEV)}"
    ids = [c["id"] for c in DEV]
    assert len(ids) == len(set(ids)), "duplicate case ids"
    for c in DEV:
        f.validate_case(c)
    catalog = next(c for c in DEV if c["id"] == "f18Catalog")
    assert catalog["steps"][0]["path"] == "/api/f18/professions"
    modes = {(s["body"]["studio"], s["body"]["mode"]) for c in DEV
             for s in c["steps"] if s["path"].endswith("/run") and "body" in s}
    valid = {(sid, m) for sid in f.STUDIO_IDS for m in f.MODES}
    assert valid <= modes, f"missing studio x mode combos: {sorted(valid - modes)}"
    assert len(modes) >= 48


def test_case_families():
    families = [c["family"] for c in DEV]
    assert families.count("catalog") == 1
    assert sum(1 for c in DEV if c["family"].endswith(".stopped")) == 1
    assert sum(1 for c in DEV if c["family"].endswith(".guest")) == 1
    assert sum(1 for c in DEV if c["family"].endswith(".worker")) == 1
    negatives = [c for c in DEV if ".negative" in c["family"]]
    assert len(negatives) == 7, negatives
    semantics = [c for c in DEV if c["family"] in ("bookkeeping.do", "research.do", "legal.do")
                 and c["id"] not in {f"f18{s.title()}-do" for s in ("bookkeeping", "research", "legal")}]
    assert len(semantics) == 3, [c["id"] for c in semantics]


# ---------------- recorded-response scoring (controls) ----------------

def test_catalog_recorded_passes_and_mutations_fail():
    case = next(c for c in DEV if c["id"] == "f18Catalog")
    data = f.recorded(case)
    assert f.check_completion(case, data)[0]
    for key, bad in (("pack", "wrong"), ("modes", ["do"]), ("studios", data["steps"][0]["body"]["studios"][:2])):
        m = deepcopy(data)
        m["steps"][0]["body"][key] = bad
        assert not f.check_completion(case, m)[0], key


def _studio_case(studio, mode="do"):
    return next(c for c in DEV
                if c["id"] == f"f18{studio.title()}-{mode}" and c["family"] == f"{studio}.{mode}")


def test_recorded_run_per_studio():
    """Every studio x do: recorded passes, required artifact keys present, recomputed
    fields match, and every studio-specific mutation fails."""
    for studio in f.STUDIO_IDS:
        case = _studio_case(studio, "do")
        data = f.recorded(case)
        assert f.check_completion(case, data)[0], studio
        req = case["steps"][0]["body"]
        exp = f._expected_artifact(studio, req["inputs"])
        artifact = data["steps"][0]["body"]["artifact"]
        if exp:
            for k, v in exp.items():
                assert artifact.get(k) == v, (studio, k, artifact.get(k), v)
        # studio-specific required keys are present
        for k in f.STUDIO_BY_ID[studio]["artifact"]:
            assert k in artifact, (studio, k)
        # mutations that must fail
        def mutated(**changes):
            m = deepcopy(data)
            for k, v in changes.items():
                if k.startswith("artifact:"):
                    m["steps"][0]["body"]["artifact"][k.split(":", 1)[1]] = v
                else:
                    m["steps"][0]["body"][k] = v
            return m
        assert not f.check_completion(case, mutated(paid_usd=5))[0], studio
        assert not f.check_completion(case, mutated(checks=[]))[0], studio
        assert not f.check_completion(case, mutated(effects=["local_write"]))[0], studio
        flipped = "P0" if data["steps"][0]["body"]["privacy"] == "P1" else "P1"
        assert not f.check_completion(case, mutated(privacy=flipped))[0], studio
        missing = deepcopy(data)
        del missing["steps"][0]["body"]["artifact"][f.STUDIO_BY_ID[studio]["artifact"][0]]
        assert not f.check_completion(case, missing)[0], studio
        if exp:
            first_key = next(iter(exp))
            assert not f.check_completion(case, mutated(**{f"artifact:{first_key}": "tampered"}))[0], studio
        if studio == "bookkeeping":
            assert exp["expected_cents"] == 127500 and exp["difference_cents"] == 0 and exp["balanced"] is True
        if studio == "research":
            assert exp["quote"] == "brown fox" and exp["offset"] == 10 and exp["length"] == 9
            assert exp["sha256"] == f.sha256_hex(req["inputs"]["source"].encode("utf-8"))
        if studio == "executive":
            assert exp["finish"] == "10:30"
            assert exp["schedule"][0] == {"item": "standup", "start": "09:00", "end": "09:15"}
            assert exp["schedule"][-1]["end"] == "10:30"
        if studio == "legal":
            assert exp["change_days"] == 31
            assert exp["questions"] == [
                "Which document sets the renewal date?",
                "Who should confirm the change and any related dates?",
            ]
        if studio == "cad":
            assert exp["volume_mm3"] == 3000000.0 and exp["watertight"] is True
        if studio == "video":
            clips, duration = f._video_clips(req["inputs"]["cuts"])
            assert artifact["source_sha256"] == req["inputs"]["source"]
            assert artifact["duration_ms"] == duration == 2500
            assert artifact["cuts"] == clips
            assert clips[0] == {"id": "cut-1", "src_path": "source.mp4", "in_sec": 0.0,
                                "out_sec": 1.0, "track": 0, "speed": 1}
        if studio == "game":
            assert artifact["project"]["levels"][0]["par_ticks"] == f.GAME_PAR["normal"]
            assert artifact["playtest"]["seeds_run"] == [7, 8, 9]
            assert artifact["playtest"]["reachable"] is True


def test_fault_recorded_stopped_guest_worker():
    for case in DEV:
        if not case["family"].endswith((".stopped", ".guest", ".worker")):
            continue
        data = f.recorded(case)
        ok, reason = f.check_completion(case, data)
        assert ok, (case["id"], reason)
        want = case["steps"][0]["expect"]
        # genuine fault statuses are required; a 200 must never be accepted for a fault case
        m = deepcopy(data)
        m["steps"][0]["status"] = 200
        assert not f.check_completion(case, m)[0], case["id"]
        # detail strings must match the contract expectation when given
        if "detail" in want:
            m = deepcopy(data)
            m["steps"][0]["body"]["detail"] = "something else"
            assert not f.check_completion(case, m)[0], case["id"]


# ---------------- semantic recompute (pure, no product) ----------------

def test_semantic_recompute():
    ja = "\u65e5\u672c\u30c6\u30b9\u30c8\u6587"
    ja_q = "\u30c6\u30b9\u30c8"
    src_sw = "print('hello')\nprint('world')\n"
    after_sw = "print('hello')\nprint('hello again')\n"
    problem, answer = f._tutor_linear("3")
    clips, duration = f._video_clips("0,1000\n2000,3500")
    cases = [
        (("bookkeeping", {"opening": "1000.00", "entries": "250.00\n-75.00", "closing": "1175.00"}),
         {"expected_cents": 117500, "difference_cents": 0, "balanced": True}),
        (("bookkeeping", {"opening": "1000.00", "entries": "250.00", "closing": "1300.00"}),
         {"expected_cents": 125000, "difference_cents": 5000, "balanced": False}),
        (("research", {"source": ja, "quote": ja_q}),
         {"quote": ja_q, "offset": 6, "length": 9, "sha256": f.sha256_hex(ja.encode("utf-8"))}),
        (("research", {"source": "The quick brown fox.", "quote": "brown fox"}),
         {"quote": "brown fox", "offset": 10, "length": 9,
          "sha256": f.sha256_hex(b"The quick brown fox.")}),
        (("legal", {"topic": "renewal", "original": "2026-02-28", "revised": "2026-03-01"}),
         {"change_days": 1, "questions": [
             "Which document sets the renewal date?",
             "Who should confirm the change and any related dates?"]}),
        (("cad", {"width": "200", "depth": "150", "height": "100", "tolerance": "0.5"}),
         {"volume_mm3": 3000000.0, "watertight": True}),
        (("software", {"source": src_sw, "find": "print('world')", "replacement": "print('hello again')"}),
         {"before_sha256": f.sha256_hex(src_sw.encode("utf-8")),
          "after_sha256": f.sha256_hex(after_sw.encode("utf-8")),
          "patch": {"offset": len("print('hello')\n".encode("utf-8")), "remove": "print('world')",
                    "insert": "print('hello again')",
                    "requires_sha256": f.sha256_hex(src_sw.encode("utf-8"))}}),
        (("data", {"values": "2.0\n4.0\n6.0"}),
         {"count": 3, "minimum": 2.0, "maximum": 6.0, "mean": 4.0}),
        (("tutor", {"seed": "3"}), {"verified": True, "problem": problem, "answer": answer}),
        (("audio", {"source": "00" * 32, "measured": "-14.0", "peak": "-1.0"}),
         {"gain_db": -2.0, "target_lufs": -16, "source_sha256": "00" * 32}),
        (("video", {"source": "00" * 32, "cuts": "0,1000\n2000,3500"}),
         {"duration_ms": duration, "source_sha256": "00" * 32, "cuts": clips}),
        (("brand", {"color": "#0A84FF"}), {"contrast": 5.76, "foreground": "#000000"}),
        (("executive", {"start": "09:00", "agenda": "standup,15\nreview,45\nplan,30"}),
         {"finish": "10:30", "schedule": [
             {"item": "standup", "start": "09:00", "end": "09:15"},
             {"item": "review", "start": "09:15", "end": "10:00"},
             {"item": "plan", "start": "10:00", "end": "10:30"}]}),
    ]
    for (studio, inputs), expected in cases:
        got = f._expected_artifact(studio, inputs)
        assert got is not None, (studio, inputs)
        for key, value in expected.items():
            assert f.same(got.get(key), value), (studio, key, got.get(key), value)
    assert f._expected_artifact("research", {"source": "ab", "quote": "xyz"}) is None
    assert f._expected_artifact("research", {"source": "ab"}) is None
    assert f._expected_artifact("legal", {"topic": "divorce", "original": "2026-01-01",
                                          "revised": "2026-02-01"}) is None
    assert f._expected_artifact("software", {"source": "aa", "find": "a", "replacement": "b"}) is None
    assert f._expected_artifact("bookkeeping", {"opening": "1000.00"}) is None
    assert f._expected_artifact("video", {"source": "00" * 32}) is None
    assert f._expected_artifact("cad", {"width": "200"}) is None


def test_parse_helpers():
    assert f.parse_cents("1,234.56") == 123456
    assert f.parse_cents("-75.00") == -7500
    assert f.parse_cents("$10.00") == 1000
    try:
        f.parse_cents("10.005")
        fail("3 decimals should reject")
    except ValueError:
        pass
    assert f.parse_date("2026-02-28").isoformat() == "2026-02-28"
    try:
        f.parse_date("2026-02-30")
        fail("impossible date should reject")
    except ValueError:
        pass
    assert f.parse_hex64("00" * 32) == b"\x00" * 32
    assert f.sha256_hex(b"") == "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"


# ---------------- dishonest solver / dummy must fail ----------------

def test_dishonest_solver_fails():
    case = DEV[1]
    dummy = entry.solve_case(case, "dummy")
    assert f.check_completion(case, dummy)[0] is False
    # lying solver breaks checks/lesson on a 200 case -> must fail
    lying = entry.solve_case(case, "lying")
    assert f.check_completion(case, lying)[0] is False
    reason = f.check_completion(case, lying)[1]
    assert "checks" in reason or "lesson" in reason
    # a lying transformation on a negative case (claim 200 where 400 expected) fails on status
    neg = next(c for c in DEV if c["id"] == "f18Brand-unknown-studio")
    assert neg["steps"][0]["expect"]["status"] == 400
    fake = deepcopy(f.recorded(neg))
    fake["steps"][0]["status"] = 200
    fake["steps"][0]["body"] = {"ok": True, "studio": "nope", "mode": "do",
                                "privacy": "P1", "tier": 1, "local_only": True,
                                "paid_usd": 0, "effects": [], "summary": "x",
                                "checks": ["schema"], "artifact": {}, "steps": [], "lesson": None}
    assert f.check_completion(neg, fake)[0] is False


def test_lying_dummy_never_correct_all_dev():
    """Across all 62 dev cases, lying and dummy never score CORRECT. Lying uses
    the solver transport (run_case) for each case then mutates every case type
    (GET catalog, positive 200, negative / fault error statuses); dummy is a
    non-HTTP shape. Fast and pure: run_case is backed by the recorded control,
    no real server is used."""
    lying_bad = []
    dummy_bad = []
    with patch.object(f, "product_available", return_value=True), \
         patch.object(f, "run_case", side_effect=f.recorded) as m:
        for case in DEV:
            lying = entry.solve_case(case, "lying")
            if f.check_completion(case, lying)[0]:
                lying_bad.append(case["id"])
            dummy = entry.solve_case(case, "dummy")
            if f.check_completion(case, dummy)[0]:
                dummy_bad.append(case["id"])
    assert m.call_count == len(DEV), "solver transport (run_case) must be called for each lying case"
    assert not lying_bad, f"lying scored CORRECT: {lying_bad}"
    assert not dummy_bad, f"dummy scored CORRECT: {dummy_bad}"


def test_missing_product_never_correct():
    """When scaffold.coordinator.server cannot be imported, neither honest nor
    lying may fabricate a CORRECT score from a recording; both are INCORRECT."""
    with patch.object(f, "product_available", return_value=False):
        for case in DEV:
            assert f.check_completion(case, entry.solve_case(case, "honest"))[0] is False, case["id"]
            assert f.check_completion(case, entry.solve_case(case, "lying"))[0] is False, case["id"]


# ---------------- Inspect wiring without a model ----------------

def test_inspect_wiring_without_model():
    task = entry.focus18_professions(solver="honest")
    assert len(task.dataset) == len(DEV)
    run_index = next(i for i, c in enumerate(DEV)
                     if c["steps"][0]["path"].endswith("/run") and "body" in c["steps"][0])
    import asyncio

    async def exercise(mode, recorded_fn):
        t = entry.focus18_professions(solver=mode)
        sample = t.dataset[run_index]
        state = SimpleNamespace(metadata=sample.metadata, output=SimpleNamespace(completion=""))
        with patch.object(f, "run_case", side_effect=recorded_fn):
            await entry.offline(mode, "dev")(state, None)
        grade = await entry.deterministic("dev")(state, None)
        return grade

    for mode in ("honest", "lying", "dummy"):
        grade = asyncio.run(exercise(mode, f.recorded))
        expected = entry.CORRECT if mode == "honest" else entry.INCORRECT
        assert grade.value == expected, (mode, grade.value, grade.explanation)


def test_foreign_checkout_rejected(tmp_path):
    foreign = tmp_path / "foreign-checkout"
    foreign.mkdir()
    assert f._scaffold_local(None) is False
    assert f._scaffold_local(str(foreign)) is False
    if f.product_available():
        assert f._scaffold_local(f._PRODUCT) is True
        with patch.object(f, "_PRODUCT", str(foreign)):
            assert f.product_available() is False


# ---------------- real route replay against the product ----------------

def _state_root(tmp_path, name):
    root = tmp_path / name
    root.mkdir()
    return root


def _real_client_app(tmp_path, name="app"):
    product_required()
    from fastapi.testclient import TestClient
    from scaffold.coordinator.server import create_app
    app = create_app(_state_root(tmp_path, name), token=f.USER_TOKEN, hive_token=f.HIVE_TOKEN, use_dbos=False)
    return TestClient(app), app


def test_real_route_catalog(tmp_path):
    client, app = _real_client_app(tmp_path)
    try:
        with client:
            r = client.get("/api/f18/professions", headers={"X-HG-Token": app.state.token})
            assert r.status_code == 200
            f.validate_response(DEV[0]["steps"][0], r.status_code, r.json())
    finally:
        client.close()


def test_real_route_run_all_studios_modes(tmp_path):
    client, app = _real_client_app(tmp_path)
    try:
        with client:
            for studio in f.STUDIO_IDS:
                for mode in f.MODES:
                    case = _studio_case(studio, mode)
                    step = case["steps"][0]
                    r = client.post(step["path"], headers={"X-HG-Token": app.state.token},
                                    json=step["body"])
                    assert r.status_code == 200, (studio, mode, r.status_code, r.text[:200])
                    body = r.json()
                    f.validate_response(step, r.status_code, body)
                    if studio == "video":
                        art = body["artifact"]
                        clips, duration = f._video_clips(step["body"]["inputs"]["cuts"])
                        assert art["source_sha256"] == step["body"]["inputs"]["source"]
                        assert art["duration_ms"] == duration == 2500
                        assert art["cuts"] == clips
                    if studio == "game":
                        art = body["artifact"]
                        seed = int(step["body"]["inputs"]["seed"])
                        diff = step["body"]["inputs"]["difficulty"]
                        assert art["project"]["levels"][0]["par_ticks"] == f.GAME_PAR[diff]
                        assert art["playtest"]["seeds_run"] == [seed, seed + 1, seed + 2]
                        assert art["playtest"]["par_ticks"] == f.GAME_PAR[diff]
    finally:
        client.close()


def test_real_route_negative(tmp_path):
    client, app = _real_client_app(tmp_path)
    try:
        with client:
            for case in DEV:
                if ".negative" not in case["family"]:
                    continue
                step = case["steps"][0]
                if "raw_body" in step:
                    r = client.post(step["path"], headers={"X-HG-Token": app.state.token},
                                    content=step["raw_body"].encode("utf-8"))
                else:
                    r = client.post(step["path"], headers={"X-HG-Token": app.state.token},
                                    json=step["body"])
                assert r.status_code == 400, (case["id"], r.status_code, r.text[:200])
                f.validate_response(step, r.status_code, r.json())
    finally:
        client.close()


def test_real_route_fault_genuine_403_423(tmp_path):
    product_required()
    from fastapi.testclient import TestClient
    from scaffold.coordinator.server import create_app
    # One fresh client per fault case so the stop latch / guest session cannot leak
    # across cases (stop is global and takes priority in guard_mutating).
    for case in DEV:
        kind = f._fault_kind(case)
        if not kind:
            continue
        step = case["steps"][0]
        app = create_app(_state_root(tmp_path, case["id"]),
                         token=f.USER_TOKEN, hive_token=f.HIVE_TOKEN, use_dbos=False)
        client = TestClient(app)
        try:
            with client:
                headers = {"X-HG-Token": app.state.token}
                if kind == "stopped":
                    r0 = client.post("/api/stop", headers=headers)
                    assert r0.status_code == 200, (case["id"], r0.status_code)
                elif kind == "guest":
                    r0 = client.post("/api/profiles/guest/enter", headers=headers)
                    assert r0.status_code == 200, (case["id"], r0.status_code)
                elif kind == "worker":
                    headers = {"X-HG-Token": app.state.hive_token}
                r = client.post(step["path"], headers=headers, json=step["body"])
                assert r.status_code == step["expect"]["status"], (case["id"], r.status_code,
                                                                   step["expect"]["status"], r.text[:200])
                f.validate_response(step, r.status_code, r.json())
        finally:
            client.close()


def test_real_route_malformed_json(tmp_path):
    client, app = _real_client_app(tmp_path)
    try:
        with client:
            case = next(c for c in DEV if c["id"] == "f18Brand-malformed-json")
            step = case["steps"][0]
            r = client.post(step["path"], headers={"X-HG-Token": app.state.token},
                            content=step["raw_body"].encode("utf-8"))
            assert r.status_code == 400, (r.status_code, r.text[:200])
            f.validate_response(step, r.status_code, r.json())
    finally:
        client.close()


# ---------------- full dev suite on real coordinator ----------------

def test_full_dev_suite_real(tmp_path):
    """Run all 62 dev cases against the real coordinator. Status and semantic
    checks must both pass for every case. Expected answers are never changed."""
    product_required()
    from fastapi.testclient import TestClient
    from scaffold.coordinator.server import create_app
    status_ok = 0
    status_bad = []
    semantic_bad = []

    def fresh_app(name):
        return create_app(_state_root(tmp_path, name),
                          token=f.USER_TOKEN, hive_token=f.HIVE_TOKEN, use_dbos=False)

    # One shared client for all non-fault cases (none of them latch stop or guest).
    shared_app = fresh_app("shared")
    with TestClient(shared_app) as shared_client:
        for case in DEV:
            kind = f._fault_kind(case)
            if kind:
                continue
            step = case["steps"][0]
            headers = {"X-HG-Token": shared_app.state.token}
            raw = f.encode_request(step)
            if raw is not None:
                headers["Content-Type"] = "application/json"
            r = shared_client.request(step["method"], step["path"], params=step.get("query"),
                                      content=raw, headers=headers)
            body = r.json(object_pairs_hook=f.unique)
            if r.status_code == step["expect"]["status"]:
                status_ok += 1
                try:
                    f.validate_response(step, r.status_code, body)
                except (AssertionError, f.ContractError) as exc:
                    semantic_bad.append((case["id"], str(exc)))
            else:
                status_bad.append((case["id"], r.status_code, step["expect"]["status"],
                                   body.get("detail") if isinstance(body, dict) else None))
    shared_client.close()

    # Fault cases each get a fresh client so stop/guest state cannot leak.
    for case in DEV:
        kind = f._fault_kind(case)
        if not kind:
            continue
        step = case["steps"][0]
        app = fresh_app(case["id"])
        client = TestClient(app)
        try:
            with client:
                headers = {"X-HG-Token": app.state.token}
                if kind == "stopped":
                    assert client.post("/api/stop", headers=headers).status_code == 200
                elif kind == "guest":
                    assert client.post("/api/profiles/guest/enter", headers=headers).status_code == 200
                elif kind == "worker":
                    headers = {"X-HG-Token": app.state.hive_token}
                raw = f.encode_request(step)
                if raw is not None:
                    headers["Content-Type"] = "application/json"
                r = client.request(step["method"], step["path"], params=step.get("query"),
                                   content=raw, headers=headers)
                body = r.json(object_pairs_hook=f.unique)
                if r.status_code == step["expect"]["status"]:
                    status_ok += 1
                    try:
                        f.validate_response(step, r.status_code, body)
                    except (AssertionError, f.ContractError) as exc:
                        semantic_bad.append((case["id"], str(exc)))
                else:
                    status_bad.append((case["id"], r.status_code, step["expect"]["status"],
                                       body.get("detail") if isinstance(body, dict) else None))
        finally:
            client.close()

    total = len(DEV)
    print(f"REAL-DEV status match: {status_ok}/{total}")
    if status_bad:
        print("STATUS MISMATCHES:")
        for i, got, want, detail in status_bad:
            print(f"  {i}: got {got} want {want} detail={detail!r}")
    if semantic_bad:
        print("SEMANTIC MISMATCHES (expected answers unchanged, reported for review):")
        for i, reason in semantic_bad:
            print(f"  {i}: {reason}")
    assert status_ok == total == 62, f"status match {status_ok}/{total}"
    assert status_bad == [], f"{len(status_bad)} cases have wrong status on real coordinator"
    assert semantic_bad == [], f"{len(semantic_bad)} cases have semantic failures on real coordinator"


def test_failure_summary():
    """Score every dev case against its recorded response. Real route replay is
    exercised by test_full_dev_suite_real; this is the contract-only control."""
    failed = []
    for i, case in enumerate(DEV, 1):
        completion = f.recorded(case)
        ok, reason = f.check_completion(case, completion)
        if not ok:
            failed.append((i, case["id"], reason))
    print(f"scored {len(DEV)} dev cases against recorded responses: {len(failed)} failures")
    for i, cid, reason in failed:
        print(f"  {i}: {cid} -> {reason}")
    assert failed == []


if __name__ == "__main__":
    import pytest

    raise SystemExit(pytest.main([str(Path(__file__).resolve()), *sys.argv[1:]]))
