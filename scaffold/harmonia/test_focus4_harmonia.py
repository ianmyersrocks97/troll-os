"""Focus 4 Lane 1 acceptance tests: Charter Steps H3/H4/H5 + HV4-05, all offline with zero model calls."""
from __future__ import annotations

import ast
import json
import socket
import sys
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scaffold.harmonia import (  # noqa: E402
    FATIGUE_RULE,
    QUIET_MODE_RULE,
    RECORDED_DAY_REPLAY_FIXTURE,
    WIND_DOWN_RULE,
    ActivityWatchAdapter,
    Membrane,
    StateEngineConfig,
    compute_fatigue_score,
    compute_solar_phase,
    default_registry_entries,
    defer_wind_down,
    evaluate_tick,
    make_mock_hive_proposal,
    read_latest_snapshot,
    replay_activity_day,
    rotation_for_state,
    run_wind_down,
)
from scaffold.harmonia import membrane as membrane_mod  # noqa: E402
from scaffold.harmonia import registry as registry_mod  # noqa: E402
from scaffold.harmonia import schema, state_engine, wind_down  # noqa: E402

HARMONIA_DIR = Path(__file__).resolve().parent
MODEL_SDKS = {"openai", "anthropic", "litellm", "httpx", "requests", "aiohttp", "torch", "transformers", "socket"}
PST = timezone(timedelta(hours=-8))
OWNER_CRIT = {**make_mock_hive_proposal(pid="crit", interruption_class="critical", rule_id="safety.emergency"), "source": "harmonia"}


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    """Network off for every test; fast KDF for vault tests."""
    def denied(*a, **k):
        raise OSError("network disabled in Focus 4 tests")

    monkeypatch.setattr(socket, "create_connection", denied)
    monkeypatch.setattr(schema, "KDF_ITERATIONS", 1000)


@pytest.fixture
def m(tmp_path):
    mem = Membrane(tmp_path / "h.sqlite", tmp_path / "notes")
    yield mem
    mem.close()


def _imports(name: str) -> set[str]:
    found: set[str] = set()
    for node in ast.walk(ast.parse((HARMONIA_DIR / name).read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            found |= {a.name.split(".")[0] for a in node.names}
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            found.add(node.module.split(".")[0])
    return found


# ---- §12 header: no model / cloud imports, comments, handsfree level ----------------------------
@pytest.mark.parametrize("name,extra_banned", [
    ("state_engine.py", set()),               # urllib allowed here only: 127.0.0.1 ActivityWatch client
    ("wind_down.py", {"urllib", "http"}),
    ("membrane.py", {"urllib", "http"}),
])
def test_no_model_or_cloud_imports(name, extra_banned):
    assert not (_imports(name) & (MODEL_SDKS | extra_banned))
    doc = ast.get_docstring(ast.parse((HARMONIA_DIR / name).read_text(encoding="utf-8")))
    assert "HV4-05" in doc or "1B" in doc


def test_handsfree_level_is_h3():
    for mod in (state_engine, wind_down, membrane_mod, registry_mod):
        assert mod.HANDSFREE_LEVEL == "H3"


# ---- HV4-05 rotation ----------------------------------------------------------------------------
@pytest.mark.parametrize("mode,lock,want", [
    ("deep_focus", 0, "ACTIVE"), ("light_work", 0, "ACTIVE"), ("transition", 0, "ACTIVE"),
    ("fatigued", 0, "CONSOLIDATING"), ("wind_down", 0, "CONSOLIDATING"),
    ("rest", 0, "DORMANT"), ("away", 0, "DORMANT"),
    ("deep_focus", 1, "OVERRIDE"), ("rest", True, "OVERRIDE"),
])
def test_rotation_mapping(mode, lock, want):
    assert rotation_for_state(mode, lock) == want


def test_rotation_synced_to_control_state_preserving_stop_and_offline(m):
    with pytest.raises(ValueError):
        rotation_for_state("napping", 0)
    m.override("stop")
    m.set_offline_switch(True)
    gen = m.control_state()["generation"]
    m.set_biological_state(mode="rest")
    cs = m.control_state()
    assert cs["rotation"] == "DORMANT" and cs["stop_latched"] and cs["offline_switch"] and cs["generation"] == gen
    m.set_biological_state(mode="fatigued")
    assert m.control_state()["rotation"] == "CONSOLIDATING"
    assert m.override("manual_mode")["rotation"] == "OVERRIDE"
    assert m.override("auto_mode")["rotation"] == "CONSOLIDATING"


def test_dormant_ten_batch_zero_delivered_one_morning_digest(m):
    m.set_biological_state(mode="away")
    for i in range(10):
        r = m.submit(make_mock_hive_proposal(pid=f"night_{i}", interruption_class="batch", rule_id="hive.overnight"))
        assert r["decision"] == "batched"
    # hive-claimed critical and timely still wait; owner-allowlisted critical delivers (HV4-05 table)
    assert m.submit(make_mock_hive_proposal(pid="hive_crit", interruption_class="critical"))["decision"] == "batched"
    assert m.submit(OWNER_CRIT, actor="harmonia")["decision"] == "delivered"
    assert m.hive_background_allowed() is True  # Charter §2.1: a hive job started in DORMANT still runs
    assert [p["id"] for p in m.list_proposals("delivered")] == ["crit"]

    d = m.morning_digest()
    assert d["count"] == 11 and d["total"] == 11 and d["end_of_digest"] is True and not d["truncated"]
    assert all(i["provenance_id"] for i in d["items"])
    assert "End of digest." in d["spoken_summary"]
    assert m.morning_digest()["count"] == 0  # one digest, then nothing


def test_consolidating_batches_and_digest_is_bounded(m):
    m.set_biological_state(mode="fatigued")
    for i in range(7):
        assert m.submit(make_mock_hive_proposal(pid=f"c{i}", interruption_class="timely"))["decision"] == "batched"
    m.set_biological_state(mode="wind_down")
    assert m.submit(make_mock_hive_proposal(pid="dig", interruption_class="digest"))["decision"] == "batched"
    first = m.morning_digest(max_items=5)
    assert first["count"] == 5 and first["total"] == 8 and first["truncated"] and first["end_of_digest"]
    assert m.morning_digest(max_items=5)["count"] == 3
    with pytest.raises(ValueError):
        m.morning_digest(max_items=0)
    m.override("manual_mode")
    assert m.morning_digest()["manual_lock"] is True


# ---- 2A offline circadian -----------------------------------------------------------------------
def test_offline_solar_phase_and_outputs():
    # NOAA sanity: equinox solar noon at the equator is near zenith.
    assert compute_solar_phase(datetime(2026, 3, 20, 12, 7, tzinfo=timezone.utc), 0.0, 0.0)["solar_elevation_deg"] > 88
    noon = compute_solar_phase(datetime(2026, 6, 21, 13, 0, tzinfo=timezone(timedelta(hours=-7))))
    evening = compute_solar_phase(datetime(2026, 6, 21, 20, 15, tzinfo=timezone(timedelta(hours=-7))))
    night = compute_solar_phase(datetime(2026, 12, 18, 23, 0, tzinfo=PST))
    assert noon["solar_phase"] == "day" and noon["speech_max_sentences"] >= 2
    assert evening["solar_phase"] == "evening"
    for late in (evening, night):
        assert late["color_temp_k"] <= 3800 and late["speech_max_sentences"] == 1
        assert late["color_temp_k"] < noon["color_temp_k"] and late["blob_energy"] < noon["blob_energy"]
    assert night["solar_phase"] == "night"
    # lat/lon are inputs, not constants
    at = datetime(2026, 12, 18, 12, 0, tzinfo=PST)
    assert compute_solar_phase(at, 0.0, -120.0)["solar_elevation_deg"] != compute_solar_phase(at)["solar_elevation_deg"]


def test_config_is_per_user_and_fatigue_bounded():
    cfg = StateEngineConfig(focus_cycle_minutes=60, transition_minutes=10, lat=51.5, lon=-0.1)
    assert (cfg.focus_cycle_minutes, cfg.transition_minutes, cfg.lat) == (60, 10, 51.5)
    d = StateEngineConfig()
    assert (d.focus_cycle_minutes, d.transition_minutes, d.interruptions_per_cycle, d.fatigue_switch_threshold) == (90, 15, 2, 18)
    assert compute_fatigue_score(0, 0, 10) == 0.0
    assert compute_fatigue_score(999, 9999, 23, 5.0, 5.0) == 1.0
    assert compute_fatigue_score(20, 180, 19.5) > compute_fatigue_score(20, 15, 13)
    assert 0.0 <= compute_fatigue_score(float("nan"), -5, 3) <= 1.0


# ---- H4 ActivityWatch adapter -------------------------------------------------------------------
@pytest.mark.parametrize("url", [
    "http://example.com:5600", "https://127.0.0.1:5600", "http://localhost:5600",
    "http://10.0.0.5:5600", "http://user:pw@127.0.0.1:5600", "file:///etc/passwd",
])
def test_activitywatch_refuses_non_loopback(url):
    with pytest.raises(PermissionError, match="127.0.0.1"):
        ActivityWatchAdapter(url)


def test_activitywatch_offline_fails_closed(m, monkeypatch):
    monkeypatch.setenv("HTTP_PROXY", "http://proxy.example:3128")
    aw = ActivityWatchAdapter()
    # ProxyHandler({}) replaces the env-proxy default, so no handler can route off-machine.
    assert not any(isinstance(h, urllib.request.ProxyHandler) for h in aw._opener.handlers)
    snap = aw.snapshot(datetime(2026, 12, 18, 19, 30, tzinfo=PST))
    assert snap["available"] is False and snap["switches_10m"] is None and snap["source"] == "offline"
    m.set_biological_state(mode="light_work")
    tick = evaluate_tick(m, snap)
    assert tick["mode"] == "light_work" and tick["offer"] is None and tick["fatigue_score"] is None


def test_activitywatch_reads_loopback_events(monkeypatch):
    at = datetime(2026, 12, 18, 19, 30, tzinfo=PST)
    apps = ["browser", "chat", "mail", "editor"]
    win = [{"timestamp": (at - timedelta(seconds=30 * i)).isoformat(), "duration": 30, "data": {"app": apps[i % 4]}}
           for i in range(1, 21)]
    responses = {
        "/api/0/buckets/": {"aw-watcher-window_pc": {"type": "currentwindow"}, "aw-watcher-afk_pc": {"type": "afkstatus"}},
        "/api/0/buckets/aw-watcher-window_pc/events": win,
        "/api/0/buckets/aw-watcher-afk_pc/events": [],
    }
    seen = []

    class Resp:
        def __init__(self, body):
            self.body = json.dumps(body).encode()

        def read(self):
            return self.body

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    aw = ActivityWatchAdapter()

    def fake_open(url, timeout):
        seen.append(url)
        return Resp(responses[urllib.parse.urlsplit(url).path])

    monkeypatch.setattr(aw._opener, "open", fake_open)
    snap = aw.snapshot(at)
    assert snap["source"] == "activitywatch" and snap["available"] and snap["switches_10m"] == 19
    assert all(u.startswith("http://127.0.0.1:5600/") for u in seen)


# ---- H4 full-day replay + 1B not-now --------------------------------------------------------------
def test_recorded_day_replay(m):
    fx = RECORDED_DAY_REPLAY_FIXTURE
    r = replay_activity_day(m, fx)
    assert r["mode_sequence"] == fx["expected"]["mode_sequence"]
    assert r["rotations_seen"] == ["ACTIVE", "CONSOLIDATING", "DORMANT"]
    assert len(r["offers"]) == fx["expected"]["offers"] == 1
    lo, hi = fx["expected"]["offer_window"]
    assert lo <= r["offers"][0]["ts"] <= hi and r["offers"][0]["decision"] == "delivered"
    assert len([p for p in m.list_proposals() if p["id"].startswith("fatigue-")]) == 1
    why = m.why(m.conn.execute("SELECT id FROM provenance_log WHERE rule_id = ?", (FATIGUE_RULE,)).fetchone()["id"])
    assert "window switches" in why["why_plain"]


def _high(at, session):
    return {"ts": at, "available": True, "afk": False, "switches_10m": 24, "session_minutes": session,
            "focus_streak_minutes": 0}


def test_not_now_suppresses_offer_for_a_full_cycle(m):
    cfg = StateEngineConfig()
    t0 = datetime(2026, 12, 18, 19, 0, tzinfo=PST)
    first = evaluate_tick(m, _high(t0, 200), cfg)
    assert first["offer"] and first["offer"]["decision"] == "delivered" and first["mode"] == "fatigued"
    deferred = defer_wind_down(m, now=t0 + timedelta(minutes=5), config=cfg)
    assert deferred["provenance_id"] == first["offer"]["provenance_id"]
    assert m.why(deferred["provenance_id"])["override"] == "not_now"
    offers = []
    for k in range(2, 19):  # 10 .. 90 minutes after the offer, still switching hard, crossing a transition
        tick = evaluate_tick(m, _high(t0 + timedelta(minutes=5 * k), 200 + 5 * k), cfg)
        offers += [tick] if tick["offer"] else []
    assert offers == []
    again = evaluate_tick(m, _high(t0 + timedelta(minutes=95), 295), cfg)
    assert again["offer"] is not None  # one full cycle after "not now"

    # a spoken "not now" straight through the membrane also defers a full cycle (engine clock)
    m.override("not_now", provenance_id=again["offer"]["provenance_id"])
    t1 = t0 + timedelta(minutes=100)
    assert evaluate_tick(m, _high(t1, 300), cfg)["offer"] is None
    assert evaluate_tick(m, _high(t1 + timedelta(minutes=85), 385), cfg)["offer"] is None
    assert evaluate_tick(m, _high(t1 + timedelta(minutes=90), 390), cfg)["offer"] is not None

    # too much: threshold above 1.0, so the next eligible offer is suppressed outright
    m.override("too_much", provenance_id=m.conn.execute(
        "SELECT id FROM provenance_log WHERE rule_id = ? ORDER BY id DESC LIMIT 1", (FATIGUE_RULE,)).fetchone()["id"])
    later = evaluate_tick(m, _high(t1 + timedelta(minutes=90 + 95), 480), cfg)
    assert later["offer"] is None and later["offer_suppressed"] == "too_much threshold"


# ---- H5 wind down ---------------------------------------------------------------------------------
def _wind_down_roundtrip(tmp_path, **secrets):
    db, notes = tmp_path / "h.sqlite", tmp_path / "notes"
    mem = Membrane(db, notes, **secrets)
    try:
        mem.start_intent("Ship the wind-down lane", "all Focus 4 tests pass")
        mem.set_biological_state(mode="deep_focus")
        mem.submit(make_mock_hive_proposal(pid="held", interruption_class="batch", say="Overnight photo batch done."))
        res = run_wind_down(mem, active_tasks=["Write the receipt"], modified_files=["scaffold/harmonia/wind_down.py"],
                            next_step="Run the review lane")
        assert res["mode"] == "wind_down" and res["rotation"] == "CONSOLIDATING"
        assert mem.active_intent() is None
        assert mem.conn.execute("SELECT outcome FROM intent_anchor").fetchone()[0] == "paused"
        assert mem.why(res["provenance_id"])["rule_id"] == WIND_DOWN_RULE
        assert res["digest_pending"] == 1
    finally:
        mem.close()
    nxt = Membrane(db, notes, **secrets)  # next day: a fresh process with only local state
    try:
        snap = read_latest_snapshot(nxt)
    finally:
        nxt.close()
    for needle in ("Ship the wind-down lane", "all Focus 4 tests pass", "Write the receipt",
                   "scaffold/harmonia/wind_down.py", "Run the review lane", "Overnight photo batch done."):
        assert needle in snap["text"]
    return Path(res["snapshot_path"])


def test_wind_down_plain_snapshot_resumes(tmp_path):
    path = _wind_down_roundtrip(tmp_path)
    assert path.suffix == ".md" and "Run the review lane" in path.read_text(encoding="utf-8")


def test_wind_down_encrypted_snapshot_resumes(tmp_path):
    path = _wind_down_roundtrip(tmp_path, passphrase="correct horse")
    assert path.name.endswith(".md.enc")
    assert b"Ship the wind-down lane" not in path.read_bytes()
    assert not list((tmp_path / "notes").glob("*.md"))


def test_wind_down_spoken_override_and_no_offer_defer(m):
    assert read_latest_snapshot(m) is None
    m.start_intent("Read mail")
    res = m.override("wind_down")
    assert res["snapshot"]["ok"] and m.biological_state()["mode"] == "wind_down"
    assert read_latest_snapshot(m)["provenance_id"] == res["snapshot"]["provenance_id"]
    before = m.why()
    d = defer_wind_down(m)  # no offer on record: must not mark an unrelated provenance row
    assert d["provenance_id"] is None and m.why(before["id"])["override"] is None
    with pytest.raises(ValueError):
        run_wind_down(m, outcome="vanished")


# ---- H3 intent readback ---------------------------------------------------------------------------
def test_intent_readback(m):
    none = m.readback_intent()
    assert none["active"] is False and "What are we doing?" in none["spoken_summary"]
    m.start_intent("Tune the state engine", "replay matches")
    rb = m.readback_intent()
    assert rb["active"] and rb["intent"] == "Tune the state engine" and rb["done_when"] == "replay matches"
    assert rb["elapsed_minutes"] == 0 and rb["started_ts"]
    assert "Tune the state engine" in rb["spoken_summary"] and "replay matches" in rb["spoken_summary"]


# ---- quiet mode, later, M3 ------------------------------------------------------------------------
def test_quiet_mode_no_schema_change(m):
    tables = {r[0] for r in m.conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    assert m.is_quiet_mode() is False
    assert m.override("go_quiet")["quiet_mode"] is True and m.is_quiet_mode()
    assert m.rule_weight(QUIET_MODE_RULE)["threshold"] == 1.0
    assert m.override("speak_again")["quiet_mode"] is False
    assert m.rule_weight(QUIET_MODE_RULE)["threshold"] == 0.0
    assert m.set_quiet_mode(True) is True
    assert {r[0] for r in m.conn.execute("SELECT name FROM sqlite_master WHERE type='table'")} == tables
    with pytest.raises(ValueError, match="M3"):
        m.submit(make_mock_hive_proposal(pid="spoof", rule_id=QUIET_MODE_RULE))


def test_quiet_mode_persists_in_encrypted_vault(tmp_path):
    a = Membrane(tmp_path / "v.sqlite", tmp_path / "n", passphrase="pw")
    try:
        a.set_quiet_mode(True)
    finally:
        a.close()
    b = Membrane(tmp_path / "v.sqlite", tmp_path / "n", passphrase="pw")
    try:
        assert b.encrypted and b.is_quiet_mode()
    finally:
        b.close()


def test_later_moves_item_to_next_digest(m):
    r = m.submit(make_mock_hive_proposal(pid="now", interruption_class="timely"))
    assert r["decision"] == "delivered"
    ov = m.override("later", provenance_id=r["provenance_id"])
    assert ov["moved_to_digest"] is True and m.why(r["provenance_id"])["override"] == "later"
    assert [p["id"] for p in m.list_proposals("batched")] == ["now"]
    assert [i["id"] for i in m.morning_digest()["items"]] == ["now"]


@pytest.mark.parametrize("call", [
    lambda m: evaluate_tick(m, {"ts": datetime(2026, 12, 18, 12, tzinfo=PST)}, actor="hive"),
    lambda m: run_wind_down(m, actor="hive"),
    lambda m: defer_wind_down(m, actor="hive"),
    lambda m: m.morning_digest(actor="hive"),
    lambda m: m.set_quiet_mode(True, actor="hive"),
    lambda m: m.override("go_quiet", actor="hive"),
    lambda m: m.override("later", actor="hive"),
    lambda m: m.override("wind_down", actor="hive"),
])
def test_m3_hive_refused(m, call):
    with pytest.raises(PermissionError, match="M3"):
        call(m)
    assert m.is_quiet_mode() is False and m.biological_state()["mode"] == "light_work"


# ---- 1A bounded lists + registry ------------------------------------------------------------------
def test_list_proposals_bounded(m):
    m.set_biological_state(mode="deep_focus")
    for i in range(7):
        m.submit(make_mock_hive_proposal(pid=f"b{i}", interruption_class="batch"))
    pages = [m.list_proposals_bounded("batched", limit=3, offset=o) for o in (0, 3, 6)]
    assert [p["count"] for p in pages] == [3, 3, 1]
    assert all(p["total"] == 7 and p["end_of_list"] is True and p["limit"] == 3 for p in pages)
    assert [i["id"] for p in pages for i in p["items"]] == [p["id"] for p in m.list_proposals("batched")]
    assert m.list_proposals_bounded(limit=10_000)["limit"] == 200
    assert len(m.list_proposals()) == 7  # unbounded legacy API unchanged
    for bad in ({"limit": 0}, {"offset": -1}, {"limit": "5"}):
        with pytest.raises(ValueError):
            m.list_proposals_bounded(**bad)


def test_registry_focus4_entries():
    entries = {e["id"]: e for e in default_registry_entries()}
    assert entries["harmonia.membrane"]["handsfree_level"] == "H3"
    for rid in ("voice.wyoming_loop", "voice.closed_grammar", "harmonia.state_engine", "harmonia.wind_down",
                "audio.music_player", "audio.hum_studio", "audio.narration_pipeline"):
        assert entries[rid]["emits_provenance"] is True and entries[rid]["data_class_max"] == "P0"
