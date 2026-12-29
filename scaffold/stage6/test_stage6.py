"""Offline tests for scaffold.stage6 (profiles, covers, planning). No network, no paid spend."""
from __future__ import annotations

import json
import os
import socket
from datetime import datetime

import pytest

from scaffold.stage6 import (
    CoverStore, DailyPlanner, MealPlanner, MomResourceCatalog, ProfileManager, ProjectPlanner,
    UnsafePathError, confine, save_new, private_leak_check, validate_cover_spec,
)
from scaffold.stage6.covers import BUILTIN_COVERS, cover_digest


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    def boom(*a, **k):
        raise AssertionError("network call attempted")
    monkeypatch.setattr(socket, "socket", boom)
    monkeypatch.setattr(socket, "create_connection", boom)


# ------------------------------------------------------------------ profiles
@pytest.fixture
def pm(tmp_path):
    m = ProfileManager(tmp_path / "state")
    yield m
    m.close()


def test_profile_crud_and_persistence(tmp_path):
    m = ProfileManager(tmp_path)
    a = m.create_profile("Ian", "adult", prefs={"notes": ["short answers at work"], "high_contrast": True},
                         boundaries={"quiet_hours": "22:00-07:00", "data_class_max": "P3"})
    c = m.create_profile("Kid", "child")
    assert [p["kind"] for p in m.list_profiles()] == ["adult", "child"]
    assert m.get_profile(c)["boundaries"]["data_class_max"] == "P1"
    assert m.get_profile(c)["boundaries"]["allow_remote"] is False
    assert m.get_profile(c)["prefs"]["reading_level"] == "easy"
    m.update_boundaries(c, {"allow_remote": True})
    assert m.get_profile(c)["boundaries"]["allow_remote"] is True
    m.update_boundaries(c, {"allow_remote": False})
    m.add_memory(a, "SECRET-MEMORY-42")
    m.update_preferences(a, {"motion_reduced": True, "notes": ["short answers at work", "metric units"]})
    m.update_boundaries(a, remove=["quiet_hours"])
    m.switch_active(a)
    m.close()
    assert b"SECRET-MEMORY-42" not in (tmp_path / "profiles.sqlite").read_bytes()
    m2 = ProfileManager(tmp_path)
    assert m2.memories(a) == ["SECRET-MEMORY-42"]
    p = m2.get_profile(a)
    assert p["prefs"]["motion_reduced"] is True and "metric units" in p["prefs"]["notes"]
    assert "quiet_hours" not in p["boundaries"]
    assert m2.active_profile()["id"] == a
    m2.delete_profile(c)
    with pytest.raises(KeyError):
        m2.get_profile(c)
    assert m2.db_path.name == "profiles.sqlite"
    m2.close()


def test_profile_encryption_passphrase_migration_lost_key_and_legacy_child_i16_i18(tmp_path):
    import sqlite3

    # Seed legacy plaintext rows + child profile missing allow_remote.
    db_file = tmp_path / "profiles.sqlite"
    c = sqlite3.connect(str(db_file))
    c.executescript(
        """
        CREATE TABLE profiles(id TEXT PRIMARY KEY, name TEXT NOT NULL, kind TEXT NOT NULL,
          prefs TEXT NOT NULL, boundaries TEXT NOT NULL, created REAL NOT NULL);
        CREATE TABLE memories(profile_id TEXT NOT NULL, text TEXT NOT NULL);
        CREATE TABLE tasks(profile_id TEXT NOT NULL, title TEXT NOT NULL);
        CREATE TABLE meta(k TEXT PRIMARY KEY, v TEXT);
        INSERT INTO profiles VALUES('p_kid', 'Kid', 'child', '{}', '{}', 1.0);
        INSERT INTO memories VALUES('p_kid', 'LEGACY-MEM');
        INSERT INTO tasks VALUES('p_kid', 'LEGACY-TASK');
        """
    )
    c.commit()
    c.close()

    # Passphrase mode derives key without creating profiles.keymat and migrates plaintext rows.
    pm = ProfileManager(tmp_path, passphrase="my-strong-passphrase")
    try:
        assert not (tmp_path / "profiles.keymat").exists()
        assert pm.get_profile("p_kid")["boundaries"]["allow_remote"] is False
        assert pm.get_profile("p_kid")["boundaries"]["data_class_max"] == "P1"
        assert pm.memories("p_kid") == ["LEGACY-MEM"]
        assert pm.tasks("p_kid") == ["LEGACY-TASK"]
        pm.add_task("p_kid", "NEW-SECRET-TASK")
    finally:
        pm.close()
    raw = db_file.read_bytes()
    assert b"LEGACY-MEM" not in raw and b"LEGACY-TASK" not in raw and b"NEW-SECRET-TASK" not in raw

    # Lost keymat with enc:v1: rows refuses to silently generate a new key.
    d2 = tmp_path / "keymat_case"
    d2.mkdir()
    pm2 = ProfileManager(d2)
    a2 = pm2.create_profile("Adult", "adult")
    pm2.add_memory(a2, "KEEP-ME")
    pm2.close()
    (d2 / "profiles.keymat").unlink()
    with pytest.raises(PermissionError, match="profiles.keymat missing"):
        ProfileManager(d2)

    # N3: migrating from profiles.keymat to passphrase re-encrypts all rows, deletes keymat, and rejects wrong passphrase.
    d3 = tmp_path / "keymat_to_pass"
    d3.mkdir()
    pm3 = ProfileManager(d3)
    a3 = pm3.create_profile("Owner", "adult")
    pm3.add_memory(a3, "KEYMAT-MEM")
    pm3.add_task(a3, "KEYMAT-TASK")
    pm3.close()
    assert (d3 / "profiles.keymat").exists()

    pm3_pass = ProfileManager(d3, passphrase="upgraded-passphrase")
    try:
        assert not (d3 / "profiles.keymat").exists()
        assert pm3_pass.memories(a3) == ["KEYMAT-MEM"]
        assert pm3_pass.tasks(a3) == ["KEYMAT-TASK"]
    finally:
        pm3_pass.close()

    with pytest.raises(PermissionError, match="wrong profile passphrase"):
        ProfileManager(d3, passphrase="wrong-passphrase")


@pytest.mark.parametrize("bad", [
    {"quiet_hours": "25:00-07:00"}, {"data_class_max": "P9"}, {"reading_level": 3},
    {"unknown_key": 1}, {"notes": ["x" * 500]}, {"motion_reduced": "yes"},
])
def test_profile_rejects_bad_settings(pm, bad):
    with pytest.raises(ValueError):
        pm.create_profile("A", "adult", boundaries=bad)


def test_profile_kind_rules(pm):
    with pytest.raises(ValueError):
        pm.create_profile("G", "guest")
    with pytest.raises(ValueError):
        pm.create_profile("X", "robot")


def test_m3_hive_actor_refused(pm):
    pid = pm.create_profile("A")
    for call in (
        lambda: pm.create_profile("B", actor="hive"),
        lambda: pm.update_preferences(pid, {"high_contrast": True}, actor="hive"),
        lambda: pm.update_boundaries(pid, {"quiet_hours": "22:00-06:00"}, actor="hive"),
        lambda: pm.switch_active(pid, actor="hive"),
        lambda: pm.delete_profile(pid, actor="hive"),
        lambda: pm.enter_guest(actor="hive"),
    ):
        with pytest.raises(PermissionError):
            call()
    assert pm.get_profile(pid)["prefs"] == {}
    assert not pm.guest_active
    pm.enter_guest()
    with pytest.raises(PermissionError):
        pm.exit_guest(actor="hive")


def test_guest_sandbox_zero_leak_and_wipe(pm):
    secret_pref = "my secret pref: allergic to cats"
    a = pm.create_profile("Ian", prefs={"notes": [secret_pref]}, boundaries={"quiet_hours": "22:00-07:00"})
    pm.add_memory(a, "SECRET-MEMORY-42")
    pm.add_task(a, "SECRET-TASK-7")
    pm.switch_active(a)

    gid = pm.enter_guest()
    assert pm.guest_active and gid.startswith("guest_")
    ctx = pm.active_context()
    assert ctx["kind"] == "guest" and ctx["boundaries"]["data_class_max"] == "P2"
    blob = json.dumps(ctx)
    for s in (secret_pref, "SECRET-MEMORY-42", "SECRET-TASK-7", a, "Ian", "22:00-07:00"):
        assert s not in blob
    # Every household read path is sealed while the guest is active.
    for call in (lambda: pm.get_profile(a), pm.list_profiles, lambda: pm.memories(a),
                 lambda: pm.tasks(a), lambda: pm.add_memory(a, "x"), lambda: pm.switch_active(a),
                 lambda: pm.create_profile("New"), lambda: pm.update_preferences(a, {"high_contrast": True})):
        with pytest.raises(PermissionError):
            call()
    with pytest.raises(PermissionError):
        pm.guest_update_preferences({"data_class_max": "P4"})
    pm.guest_update_preferences({"high_contrast": True})
    pm.add_memory(gid, "guest memory")
    pm.add_task(gid, "guest task")
    pm.guest_scratch_put("draft", "guest scratch")
    assert pm.memories(gid) == ["guest memory"]
    with pytest.raises(RuntimeError):
        pm.enter_guest()

    out = pm.exit_guest()
    assert out == {"wiped": gid, "guest_active": False}
    assert not pm.guest_active
    # Guest data never hit disk and is gone; household intact.
    raw = pm.db_path.read_bytes()
    for s in (b"guest memory", b"guest task", b"guest scratch", gid.encode()):
        assert s not in raw
    with pytest.raises(KeyError):
        pm.memories(gid)
    assert pm.memories(a) == ["SECRET-MEMORY-42"]
    assert pm.active_profile()["id"] == a
    with pytest.raises(RuntimeError):
        pm.exit_guest()
    # A second guest starts empty.
    g2 = pm.enter_guest()
    assert g2 != gid and pm.active_context()["memories"] == [] and pm.active_context()["prefs"] == {}


# ------------------------------------------------------------------ covers
@pytest.fixture
def cs(tmp_path):
    return CoverStore(tmp_path / "covers")


def test_builtin_covers(cs):
    assert set(BUILTIN_COVERS) == {"calm-slate", "warm-paper", "high-contrast-ink"}
    assert set(cs.list_covers()) >= set(BUILTIN_COVERS)
    for cid in BUILTIN_COVERS:
        pv = cs.preview_cover(cid)
        assert pv["id"] == cid and len(pv["digest"]) == 64 and pv["applied"] is False
    assert cs.preview_cover("high-contrast-ink")["motion_scale"] == 0.0


def test_apply_cover_and_m3(cs, tmp_path):
    cs.apply_cover("p_abc", "warm-paper")
    assert CoverStore(tmp_path / "covers").applied_cover("p_abc") == "warm-paper"
    with pytest.raises(PermissionError):
        cs.apply_cover("p_abc", "calm-slate", actor="hive")
    with pytest.raises(KeyError):
        cs.apply_cover("p_abc", "nope")
    assert cs.applied_cover("p_abc") == "warm-paper"


def test_remix_lineage(cs, tmp_path):
    base = cs.get("calm-slate")
    r1 = cs.remix_cover("calm-slate", "Night Slate", "Ana", {"motion_scale": 0.2})
    c1 = cs.get(r1)
    assert c1["attribution"] == {"author": "Ana", "license": "CC0-1.0", "remixed_from": [cover_digest(base)]}
    assert c1["motion_scale"] == 0.2
    r2 = cs.remix_cover(r1, "Night Slate Two", "Ben", {"layout_density": "compact"})
    c2 = cs.get(r2)
    assert c2["attribution"]["remixed_from"] == [cover_digest(base), cover_digest(c1)]
    assert cs.get("calm-slate") == base  # base immutable
    assert CoverStore(tmp_path / "covers").get(r2) == c2
    with pytest.raises(ValueError):
        cs.remix_cover("calm-slate", "Fake", "Eve", {"attribution": {"author": "x", "license": "MIT", "remixed_from": []}})
    with pytest.raises(ValueError):
        cs.remix_cover("calm-slate", "Evil", "Eve", {"orb_skin": "https://evil.example/orb"})
    with pytest.raises(PermissionError):
        cs.remix_cover("calm-slate", "Hive", "hive", actor="hive")


def test_export_strips_private(tmp_path):
    pm = ProfileManager(tmp_path / "s")
    pid = pm.create_profile("Ian", prefs={"notes": ["private household note"]})
    pm.add_memory(pid, "private memory")
    cs = CoverStore(tmp_path / "s")
    cs.apply_cover(pid, "calm-slate")
    rid = cs.remix_cover("calm-slate", "My Cover", "Ian")
    private = [pid, "private household note", "private memory", str(tmp_path), str(cs.path)]
    out = cs.export_cover(rid, forbidden_values=private)
    data = json.loads(out)
    assert set(data) == {"id", "name", "version", "palette", "typography", "orb_skin",
                         "motion_scale", "layout_density", "attribution"}
    assert private_leak_check(data, private) == []
    for v in private:
        assert v not in out
    assert validate_cover_spec(data) == data
    # Leak checker actually catches leaks.
    leaky = dict(data, profile_id=pid, prefs={"notes": ["private household note"]})
    assert len(private_leak_check(leaky, private)) >= 3
    assert private_leak_check({"x": "C:\\Users\\ian\\file"}) != []
    pm.close()


def _good():
    return json.loads(json.dumps(BUILTIN_COVERS["calm-slate"]))


@pytest.mark.parametrize("path,value", [
    ("name", "<script>alert(1)</script>"),
    ("name", "a</b"),
    ("orb_skin", "javascript:alert(1)"),
    ("orb_skin", "VBScript:x"),
    ("orb_skin", "http://x.y/z"),
    ("orb_skin", "https://cdn.example/skin"),
    ("orb_skin", "ftp://x/y"),
    ("orb_skin", "data:text/html,hi"),
    ("orb_skin", "@import foo"),
    ("orb_skin", "url(x)"),
    ("orb_skin", "expression(alert(1))"),
    ("orb_skin", "eval(1)"),
    ("name", "onclick handler"),
    ("name", "img onerror"),
    ("name", "Mellow skin"),
    ("license", "AGPL-3.0"),
])
def test_cover_rejects_active_content(path, value):
    spec = _good()
    if path == "license":
        spec["attribution"]["license"] = value
    else:
        spec[path] = value
    with pytest.raises(ValueError):
        validate_cover_spec(spec)


@pytest.mark.parametrize("mark", ["\u034f", "\u180e"])
@pytest.mark.parametrize("token", ["javascript:", "<script", "https://", "onclick"])
def test_cover_zero_width_obfuscation_u034f_u180e(mark, token):
    spec = _good()
    spec["orb_skin"] = token[:3] + mark + token[3:]
    with pytest.raises(ValueError, match="forbidden content"):
        validate_cover_spec(spec)


@pytest.mark.parametrize("mutate", [
    lambda s: s["palette"].update(bg="red"),
    lambda s: s["palette"].update(bg="expression(1)"),
    lambda s: s["palette"].pop("bg"),
    lambda s: s.update(motion_scale=5),
    lambda s: s.update(motion_scale=True),
    lambda s: s.update(layout_density="huge"),
    lambda s: s["typography"].update(family="Comic Sans"),
    lambda s: s["typography"].update(scale=9),
    lambda s: s.update(version="v1"),
    lambda s: s.update(id="Bad ID"),
    lambda s: s.update(extra="x"),
    lambda s: s.pop("orb_skin"),
    lambda s: s["attribution"].update(remixed_from=["not-a-hash"]),
    lambda s: s["attribution"].update(author="x" * 200),
    lambda s: s.update(name="x" * 500),
])
def test_cover_rejects_bad_types(mutate):
    spec = _good()
    mutate(spec)
    with pytest.raises(ValueError):
        validate_cover_spec(spec)


def test_cover_import_rules(cs):
    with pytest.raises(ValueError):
        cs.import_cover(_good())  # cannot overwrite built-in
    with pytest.raises(PermissionError):
        cs.import_cover(dict(_good(), id="x1"), actor="hive")
    assert cs.import_cover(dict(_good(), id="x1")) == "x1"
    with pytest.raises(ValueError):
        validate_cover_spec("not a dict")


# ------------------------------------------------------------------ meal planner
@pytest.fixture
def mp(tmp_path):
    return MealPlanner(tmp_path / "meals")


def test_plan_week_budget_pantry_allergy(mp):
    p = mp.plan_week(household_size=2, budget_usd=80, max_prep_min=30,
                     pantry={"rice_g": 400}, dietary_exclusions=["nuts", "gluten"])
    rids = set(p["days"].values())
    assert len(p["days"]) == 7
    for rid in rids:
        r = mp.catalog()[rid]
        assert r["prep_min"] <= 30 and not {"nuts", "gluten"} & set(r["allergens"])
    assert p["shopping_cost_usd"] <= 80
    assert p["prep_total_min"] == sum(b["prep_min"] for b in p["prep_schedule"])
    # Pantry is deducted.
    needed_rice = sum(mp.catalog()[r]["ingredients"].get("rice_g", (0, 0))[0] * 2 for r in p["days"].values())
    if needed_rice > 400:
        assert p["shopping_list"]["rice_g"] == pytest.approx(needed_rice - 400)
    else:
        assert "rice_g" not in p["shopping_list"]
    # Vegan filter.
    v = mp.plan_week(1, 50, dietary_exclusions=["vegan"])
    assert all("vegan" in mp.catalog()[r]["tags"] for r in v["days"].values())


def test_plan_week_infeasible(mp):
    with pytest.raises(ValueError):
        mp.plan_week(4, 1.0)
    with pytest.raises(ValueError):
        mp.plan_week(2, 100, max_prep_min=5)
    with pytest.raises(ValueError):
        mp.plan_week(0, 100)


def test_swap_meal_atomic(mp, tmp_path):
    p = mp.plan_week(2, 100, max_prep_min=45, pantry={"egg": 4}, dietary_exclusions=["fish"])
    before = mp.get_plan(p["id"])
    s = mp.swap_meal(p["id"], "mon", "potato-omelette")
    assert s["days"]["mon"] == "potato-omelette"
    assert s["prep_schedule"][0] == {"day": "mon", "recipe_id": "potato-omelette", "prep_min": 25}
    eggs = sum(mp.catalog()[r]["ingredients"].get("egg", (0, 0))[0] * 2 for r in s["days"].values())
    assert s["shopping_list"].get("egg", 0) == pytest.approx(max(eggs - 4, 0))
    assert s["shopping_list"] != before["shopping_list"] or before["days"]["mon"] == "potato-omelette"
    # Persisted.
    assert MealPlanner(tmp_path / "meals").get_plan(p["id"])["days"]["mon"] == "potato-omelette"
    # Rejected swaps leave the plan untouched.
    snap = mp.get_plan(p["id"])
    with pytest.raises(ValueError):
        mp.swap_meal(p["id"], "tue", "salmon-potato")  # fish excluded
    with pytest.raises(ValueError):
        mp.swap_meal(p["id"], "funday", "lentil-soup")
    with pytest.raises(KeyError):
        mp.swap_meal(p["id"], "tue", "unicorn")
    assert mp.get_plan(p["id"]) == snap


def test_swap_over_budget_is_atomic(mp):
    p = mp.plan_week(4, 1000)
    cheap = mp.get_plan(p["id"])
    mp._plans[p["id"]]["budget_usd"] = cheap["shopping_cost_usd"]  # exactly at budget
    snap = mp.get_plan(p["id"])
    with pytest.raises(ValueError, match="over budget"):
        mp.swap_meal(p["id"], "mon", "salmon-potato")
    assert mp.get_plan(p["id"]) == snap


# ------------------------------------------------------------------ MOM catalog
def test_mom_catalog_unattached_is_honest(tmp_path):
    expect = {"catalog_attached": False, "status": "BLOCKED: needs MOM Inc resource catalog (Sources E / E9)",
              "items": [], "end_marker": "End of resources."}
    assert MomResourceCatalog().browse("anything") == expect
    assert MomResourceCatalog(tmp_path / "missing.json").browse() == expect


def test_mom_catalog_local_browse(tmp_path):
    f = tmp_path / "mom.json"
    f.write_text(json.dumps({"items": [
        {"id": "r1", "title": "Food bank hours", "category": "food", "summary": "Saturday pantry",
         "source": "MOM Inc handbook p.4", "date": "2026-11-02"},
        {"id": "r2", "title": "Bus pass help", "category": "transit", "summary": "reduced fare",
         "source": "City transit leaflet", "date": "2026-10-15"},
        {"id": "r3", "title": "No source entry", "category": "food"},
        {"id": "r4", "title": "Bad date", "category": "food", "source": "x", "date": "soon"},
    ]}), "utf-8")
    cat = MomResourceCatalog(f)
    out = cat.browse("pantry")
    assert out["catalog_attached"] and out["status"] == "OK" and out["end_marker"] == "End of resources."
    assert [i["id"] for i in out["items"]] == ["r1"]
    assert out["items"][0]["source"] == "MOM Inc handbook p.4" and out["items"][0]["date"] == "2026-11-02"
    assert [i["id"] for i in cat.browse(category="food")["items"]] == ["r1"]  # no fabricated entries
    assert len(cat.browse()["items"]) == 2
    assert cat.browse("zzz")["items"] == []


@pytest.mark.parametrize("bad", ["\\\\server\\share\\cat.json", "C:\\x\\cat.json:evil", "a/../cat.json"])
def test_mom_catalog_path_confinement(bad):
    with pytest.raises(UnsafePathError):
        MomResourceCatalog(bad)


def test_mom_catalog_rejects_non_json(tmp_path):
    f = tmp_path / "cat.txt"
    f.write_text("[]")
    with pytest.raises(UnsafePathError):
        MomResourceCatalog(f)


# ------------------------------------------------------------------ ics / day plan
def test_ics_roundtrip():
    ev = [{"uid": "a1@x", "summary": "Stand-up; team, daily\\notes", "description": "line1\nline2",
           "location": "Room 4", "start": datetime(2026, 12, 18, 9, 30), "end": datetime(2026, 12, 18, 10, 0)},
          {"summary": "Long " + "é" * 80, "start": datetime(2026, 12, 18, 13, 0), "end": datetime(2026, 12, 18, 14, 0)}]
    text = DailyPlanner.export_ics(ev)
    assert text.startswith("BEGIN:VCALENDAR\r\n") and text.endswith("END:VCALENDAR\r\n")
    assert "\n" not in text.replace("\r\n", "")
    assert all(len(l.encode()) <= 75 for l in text.split("\r\n"))
    assert "Stand-up\\; team\\, daily\\\\notes" in text
    back = DailyPlanner.parse_ics(text)
    assert back[0]["summary"] == ev[0]["summary"] and back[0]["description"] == "line1\nline2"
    assert back[0]["start"] == ev[0]["start"] and back[0]["end"] == ev[0]["end"]
    assert back[1]["summary"] == ev[1]["summary"]


@pytest.mark.parametrize("bad", [
    "", "hello", "BEGIN:VCALENDAR\r\nBEGIN:VEVENT\r\nSUMMARY:x\r\nEND:VEVENT\r\nEND:VCALENDAR",
    "BEGIN:VCALENDAR\r\nBEGIN:VEVENT\r\nDTSTART:notadate\r\nEND:VEVENT\r\nEND:VCALENDAR",
    "BEGIN:VCALENDAR\r\nBEGIN:VEVENT\r\nDTSTART:20261218T100000\r\nDTEND:20261218T090000\r\nEND:VEVENT\r\nEND:VCALENDAR",
    "BEGIN:VCALENDAR\r\nBEGIN:VEVENT\r\nDTSTART:20261218T100000\r\nEND:VCALENDAR",
    "BEGIN:VCALENDAR\r\nno colon line\r\nEND:VCALENDAR",
    "OVERSIZE",
], ids=lambda b: f"len{len(b)}")
def test_ics_rejects_malformed(bad):
    if bad == "OVERSIZE":
        bad = "BEGIN:VCALENDAR\r\nX-PAD:" + "a" * (1024 * 1024) + "\r\nEND:VCALENDAR"
    with pytest.raises(ValueError):
        DailyPlanner.parse_ics(bad)


def test_daily_plan_energy_and_quiet():
    dp = DailyPlanner()
    day = datetime(2026, 12, 18)
    events = DailyPlanner.parse_ics(DailyPlanner.export_ics([
        {"summary": "Dentist", "start": day.replace(hour=10), "end": day.replace(hour=11)},
        {"summary": "Late call", "start": day.replace(hour=22), "end": day.replace(hour=23)},
    ]))
    reminders = [{"title": "Write report", "minutes": 120, "effort": "high"},
                 {"title": "Tax form", "minutes": 60, "effort": "high"},
                 {"title": "Water plants", "minutes": 10, "effort": "low"}]
    b = {"quiet_hours": "21:00-07:00", "work_start": "09:00", "work_end": "17:00"}
    low = dp.build_daily_plan(events, reminders, "low", b)
    high = dp.build_daily_plan(events, reminders, "high", b)
    for plan in (low, high):
        assert plan["end_marker"] == "End of day plan." and plan["day"] == "2026-12-18"
        tasks = [x for x in plan["blocks"] if x["kind"] == "task"]
        for t in tasks:
            assert day.replace(hour=9) <= t["start"] and t["end"] <= day.replace(hour=17)
            assert not (t["start"] < day.replace(hour=11) and t["end"] > day.replace(hour=10))
        assert any(x["kind"] == "quiet" for x in plan["blocks"])
        assert [x for x in plan["blocks"] if x["title"] == "Late call"][0]["in_quiet_hours"] is True
        starts = [x["start"] for x in plan["blocks"]]
        assert starts == sorted(starts) and len(plan["blocks"]) < 20
    low_tasks = [x for x in low["blocks"] if x["kind"] == "task"]
    assert low_tasks[0]["title"] == "Water plants"  # low energy: easy first
    assert sum(1 for x in low_tasks if x["title"] in ("Write report", "Tax form")) == 1
    assert low["unscheduled"] == [{"title": "Tax form", "reason": "energy budget"}]
    assert max((x["end"] - x["start"]).seconds for x in low_tasks) <= 25 * 60
    high_tasks = [x["title"] for x in high["blocks"] if x["kind"] == "task"]
    assert sorted(high_tasks) == ["Tax form", "Water plants", "Write report"] and high["unscheduled"] == []
    with pytest.raises(ValueError):
        dp.build_daily_plan(events, reminders, "turbo", b)


# ------------------------------------------------------------------ project DAG
def test_project_dag(tmp_path):
    pp = ProjectPlanner(tmp_path / "proj")
    pid = pp.create_project("Kitchen")
    ms = pp.add_milestone(pid, "Demo done")
    a = pp.add_task(pid, "Measure")
    b = pp.add_task(pid, "Order parts", depends_on=[a])
    c = pp.add_task(pid, "Install", milestone_id=ms, depends_on=[b], deliverables=["photos.zip", "invoice.pdf"])
    d = pp.add_task(pid, "Clean up", depends_on=[a])
    order = pp.topo_order(pid)
    assert order.index(a) < order.index(b) < order.index(c) and order.index(a) < order.index(d)
    assert [x["id"] for x in pp.next_actions(pid)] == [a]
    pp.set_status(a, "done")
    assert {x["id"] for x in pp.next_actions(pid)} == {b, d}
    z = pp.zoom_deliverable(pid, c)
    assert [x["id"] for x in z["ancestors"]] == [a, b]
    assert z["milestone"] == {"id": ms, "name": "Demo done"}
    assert z["deliverables"] == ["photos.zip", "invoice.pdf"] and z["status"] == "todo"
    assert z["blocked_by"] == [b]
    # Cycles refused, state unchanged.
    with pytest.raises(ValueError, match="cycle"):
        pp.add_dependency(a, c)
    with pytest.raises(ValueError, match="cycle"):
        pp.add_dependency(a, a)
    assert pp.topo_order(pid) == order
    with pytest.raises(KeyError):
        pp.add_task(pid, "ghost", depends_on=["t_missing"])
    assert len(pp.topo_order(pid)) == 4  # rolled back
    other = pp.create_project("Other")
    with pytest.raises(ValueError):
        pp.add_task(other, "x", depends_on=[a])
    with pytest.raises(ValueError):
        pp.set_status(a, "weird")
    pp.close()
    pp2 = ProjectPlanner(tmp_path / "proj")
    assert pp2.topo_order(pid) == order
    pp2.close()


# ------------------------------------------------------------------ confinement
UNSAFE = ["..\\escape", "a/../b", "\\\\server\\share\\state", "//server/share", "C:\\x\\state:ads", "state:stream"]


@pytest.mark.parametrize("bad", UNSAFE)
@pytest.mark.parametrize("cls", [ProfileManager, CoverStore, MealPlanner, ProjectPlanner])
def test_store_path_confinement(cls, bad):
    with pytest.raises(UnsafePathError):
        cls(bad)


def test_confine_rejects_bad_names(tmp_path):
    for name in ("../x", "a/b", "x:ads", "..", ""):
        with pytest.raises(UnsafePathError):
            confine(tmp_path, name)


def test_symlink_state_dir_refused(tmp_path):
    real = tmp_path / "real"
    real.mkdir()
    link = tmp_path / "link"
    try:
        os.symlink(real, link, target_is_directory=True)
    except (OSError, NotImplementedError):
        pytest.skip("symlink creation not permitted on this host")
    with pytest.raises(UnsafePathError):
        ProfileManager(link)
    with pytest.raises(UnsafePathError):
        ProfileManager(link / "sub")


def test_junction_state_dir_refused(tmp_path):
    import subprocess
    real = tmp_path / "real"
    real.mkdir()
    junc = tmp_path / "junc"
    r = subprocess.run(["cmd", "/c", "mklink", "/J", str(junc), str(real)], capture_output=True)
    if r.returncode != 0:
        pytest.skip("junction creation not available")
    with pytest.raises(UnsafePathError):
        CoverStore(junc)
    with pytest.raises(UnsafePathError):
        ProjectPlanner(junc / "sub")


def test_wave3_ics_bare_cr_valarm_and_nfkc_cover_blocklist():
    dp = DailyPlanner()
    ics = dp.export_ics([
        {
            "summary": "hi\rATTACH:http://evil.example/a",
            "start": datetime(2026, 12, 18, 9, 0),
            "end": datetime(2026, 12, 18, 10, 0),
        }
    ])
    assert "\rATTACH:" not in ics
    assert not any(ln.upper().startswith("ATTACH:") for ln in ics.splitlines())

    # VALARM nested DTSTART must NOT overwrite parent VEVENT DTSTART
    nested_ics = (
        "BEGIN:VCALENDAR\r\n"
        "VERSION:2.0\r\n"
        "BEGIN:VEVENT\r\n"
        "DTSTART:20261218T090000\r\n"
        "DTEND:20261218T100000\r\n"
        "SUMMARY:Standup\r\n"
        "BEGIN:VALARM\r\n"
        "TRIGGER:-PT15M\r\n"
        "DTSTART:20261218T230000\r\n"
        "SUMMARY:Alarm hijack\r\n"
        "END:VALARM\r\n"
        "END:VEVENT\r\n"
        "END:VCALENDAR\r\n"
    )
    events = dp.parse_ics(nested_ics)
    assert len(events) == 1
    assert events[0]["start"] == datetime(2026, 12, 18, 9, 0)
    assert events[0]["summary"] == "Standup"

    # Fullwidth NFKC bypass for cover blocklist must be rejected
    import copy
    bad_cover = copy.deepcopy(BUILTIN_COVERS["calm-slate"])
    bad_cover["id"] = "fullwidth-test"
    bad_cover["name"] = "\uff41\uff47\uff50\uff4c theme"
    with pytest.raises(ValueError, match="forbidden content"):
        validate_cover_spec(bad_cover)


def test_direct_coverstore_enforces_x51_and_a2ui_zero_width(cs):
    from scaffold.v4_forge.a2ui_covers import scan as x51_scan

    spec = _good()
    spec["id"] = "fomo-cover"
    spec["name"] = "Last chance 3-day streak"
    with pytest.raises(ValueError):
        cs.import_cover(spec)
    with pytest.raises(ValueError):
        cs.remix_cover("calm-slate", "Last chance 3-day streak", "Ian")
    for mark in ("\u034f", "\u180e"):
        with pytest.raises(ValueError):
            x51_scan({"name": f"str{mark}eak"})


def test_a_power_cut_never_leaves_an_empty_profile_key(tmp_path, monkeypatch):
    """28 Dec 2026: the key was not on the drive yet when the power went. The core then refused to start, for good."""
    key, real = tmp_path / "profiles.keymat", os.fsync

    def cut(fd):
        assert not key.exists()   # nobody may see the key before it is safe
        raise OSError("the power went off")
    monkeypatch.setattr(os, "fsync", cut)
    with pytest.raises(OSError, match="power"):
        ProfileManager(tmp_path)
    assert not list(tmp_path.glob("*.keymat"))
    monkeypatch.setattr(os, "fsync", real)
    ProfileManager(tmp_path).close()
    kept = key.read_bytes()
    assert len(kept) == 32 and list(tmp_path.glob("*.keymat")) == [key]
    with pytest.raises(FileExistsError):   # another process was first
        save_new(key, b"x" * 32)
    ProfileManager(tmp_path).close()
    assert key.read_bytes() == kept and list(tmp_path.glob("*.keymat")) == [key]


@pytest.mark.parametrize("kind", ["harmonia", "comms"])
def test_a_power_cut_never_leaves_half_a_vault(tmp_path, monkeypatch, kind):
    """The vault file holds the only key to a person's data, so it is whole on the drive before anything is locked with it."""
    from scaffold.harmonia.schema import unlock_vault, vault_path
    from scaffold.stage6.comms_vault import comms_vault_path, unlock_comms_vault
    db, real = tmp_path / "x.sqlite", os.fsync
    vault = vault_path(db) if kind == "harmonia" else comms_vault_path(db)
    if kind == "harmonia":
        unlock = lambda word: unlock_vault(db, word, None)
    else:
        unlock = lambda word: unlock_comms_vault(db, "kim", passphrase=word, kdf_iterations=1)[0]

    def cut(fd):
        assert not vault.exists()
        raise OSError("the power went off")
    monkeypatch.setattr(os, "fsync", cut)
    with pytest.raises(OSError, match="power"):
        unlock("open sesame")
    assert not list(tmp_path.iterdir())
    monkeypatch.setattr(os, "fsync", real)
    key = unlock("open sesame")
    assert unlock("open sesame") == key and list(tmp_path.iterdir()) == [vault]
    # Two at once: the second one takes the key of the first, it never replaces it.
    there = type(vault).exists
    monkeypatch.setattr(type(vault), "exists", lambda p, **k: p != vault and there(p, **k))
    assert unlock("open sesame") == key
