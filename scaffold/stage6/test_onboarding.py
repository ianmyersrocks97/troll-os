"""Offline tests for scaffold.stage6.onboarding (Spec v4 §7.2, T06, AX13, T55)."""
from __future__ import annotations

import builtins
import importlib
import socket
import sqlite3
import sys
from pathlib import Path

import pytest

from scaffold.stage6.onboarding import (
    DATA_CLASS_MAX,
    HANDSFREE_LEVEL,
    TWELVE_ACTS,
    VALID_EDITIONS,
    VALID_PACKS,
    OnboardingStore,
    _load_optional_slot_plain_names,
    _require_user,
)

EXPECTED_ACTS = [
    ("intro", []),
    ("slot:position:S01", ["slot:position:S01"]),
    ("slot:place:P11", ["slot:place:P11"]),
    ("slot:position:S07+slot:place:P12", ["slot:position:S07", "slot:place:P12"]),
    ("slot:place:P02", ["slot:place:P02"]),
    ("slot:place:P03", ["slot:place:P03"]),
    ("slot:place:P05", ["slot:place:P05"]),
    ("slot:place:P07", ["slot:place:P07"]),
    ("slot:place:P13", ["slot:place:P13"]),
    ("first_quest", []),
    ("slot:place:P10", ["slot:place:P10"]),
    ("nightfall", []),
]

PACK_STRINGS = (
    "plain",
    "greek",
    "starship",
    "zeus",
    "olympus",
    "captain",
    "bridge",
    "atlas",
    "styx",
    "asphodel",
    "delphi",
    "hypnos",
)


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    def boom(*a, **k):
        raise AssertionError("network call attempted")

    monkeypatch.setattr(socket, "socket", boom)
    monkeypatch.setattr(socket, "create_connection", boom)


@pytest.fixture
def store(tmp_path):
    return OnboardingStore(tmp_path / "nested" / "onboarding.sqlite")


def test_charter_constants_and_clean_source():
    assert HANDSFREE_LEVEL == "H3"
    assert DATA_CLASS_MAX == "P0"
    assert VALID_PACKS == ("plain", "greek", "starship")
    assert VALID_EDITIONS == ("edition.butler", "edition.genie", "edition.pantheon")

    src = (Path(__file__).resolve().parent / "onboarding.py").read_text(encoding="utf-8").lower()
    for banned in ("ag" + "pl", "aff" + "ero", "mel" + "low"):
        assert banned not in src


def test_twelve_acts_exact_order_and_canonical_ids():
    assert len(TWELVE_ACTS) == 12
    assert [(a["act_id"], a["slot_ids"]) for a in TWELVE_ACTS] == EXPECTED_ACTS
    assert [a["index"] for a in TWELVE_ACTS] == list(range(1, 13))

    for act in TWELVE_ACTS:
        assert isinstance(act["plain_title"], str) and act["plain_title"]
        assert isinstance(act["summary"], str) and act["summary"]
        assert set(act["pack_titles"]) == set(VALID_PACKS)
        assert act["pack_titles"]["plain"] == act["plain_title"]
        for pack in VALID_PACKS:
            assert isinstance(act["pack_titles"][pack], str) and act["pack_titles"][pack]
        # Zero pack strings in canonical act_id or slot_ids.
        canonical_tokens = [act["act_id"], *act["slot_ids"]]
        for token in canonical_tokens:
            low = token.lower()
            for ps in PACK_STRINGS:
                assert ps not in low


def test_wal_mode_and_initial_status(tmp_path):
    db_file = tmp_path / "deep" / "dir" / "onboarding.sqlite"
    store = OnboardingStore(db_file)
    assert db_file.is_file()

    conn = sqlite3.connect(str(db_file))
    try:
        mode = conn.execute("PRAGMA journal_mode").fetchone()[0]
        assert str(mode).lower() == "wal"
        tables = {
            r[0]
            for r in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            ).fetchall()
        }
        assert {"onboarding_meta", "onboarding_acts", "onboarding_preferences"} <= tables
    finally:
        conn.close()

    st = store.status()
    assert st["pack"] == "plain"
    assert st["edition"] == "edition.butler"
    assert st["completed_count"] == 0
    assert st["total_acts"] == 12
    assert st["completed_act_ids"] == []
    assert st["next_act_id"] == "intro"
    assert st["preferences"] == {}
    assert len(st["acts"]) == 12
    assert all(not a["completed"] and a["completed_utc"] is None for a in st["acts"])


def test_localized_pack_rendering_and_cosmetic_set_pack(store):
    store.complete_act("intro", preferences={"voice": "warm"}, now_utc=1700000001.0)

    plain_acts = store.list_acts(pack="plain")
    greek_acts = store.list_acts(pack="greek")
    starship_acts = store.list_acts(pack="starship")

    for rendered in (plain_acts, greek_acts, starship_acts):
        assert [(a["act_id"], a["slot_ids"]) for a in rendered] == EXPECTED_ACTS
        assert [a["index"] for a in rendered] == list(range(1, 13))
        assert rendered[0]["completed"] is True
        assert rendered[0]["completed_utc"] == 1700000001.0

    # Spot-check localized titles across all 3 packs.
    assert plain_acts[1]["display_title"] == "Operator"
    assert greek_acts[1]["display_title"] == "Zeus"
    assert starship_acts[1]["display_title"] == "Captain"

    assert plain_acts[2]["display_title"] == "Permission request"
    assert greek_acts[2]["display_title"] == "The Gates"
    assert starship_acts[2]["display_title"] == "Boarding Hatch"

    assert greek_acts[8]["display_title"] == "Cave of Hypnos"
    assert starship_acts[8]["display_title"] == "Lower decks, night watch"

    assert greek_acts[10]["display_title"] == "Styx"
    assert starship_acts[10]["display_title"] == "Articles Office"

    # set_pack is cosmetic only: preserves completed acts and preferences.
    st_greek = store.set_pack("greek")
    assert st_greek["pack"] == "greek"
    assert st_greek["completed_act_ids"] == ["intro"]
    assert st_greek["preferences"] == {"voice": "warm"}
    assert st_greek["acts"][1]["display_title"] == "Zeus"
    assert st_greek["acts"][1]["act_id"] == "slot:position:S01"

    st_star = store.set_pack("starship")
    assert st_star["pack"] == "starship"
    assert st_star["completed_act_ids"] == ["intro"]
    assert st_star["preferences"] == {"voice": "warm"}
    assert st_star["acts"][1]["display_title"] == "Captain"


def test_complete_acts_and_persistence_across_reopen(tmp_path):
    db_file = tmp_path / "persist.sqlite"
    s1 = OnboardingStore(db_file)

    r1 = s1.complete_act(
        "intro",
        preferences={"quiet_hours": "22:00-07:00", "reduced_motion": True},
        now_utc=1700000100.5,
    )
    assert r1["completed_act"] == "intro"
    assert r1["completed_count"] == 1
    assert r1["completed_act_ids"] == ["intro"]
    assert r1["next_act_id"] == "slot:position:S01"
    assert r1["preferences"] == {"quiet_hours": "22:00-07:00", "reduced_motion": True}

    r2 = s1.complete_act(
        "slot:place:P02",
        preferences={"brevity": "short", "reduced_motion": False},
        now_utc=1700000200.0,
    )
    assert r2["completed_act"] == "slot:place:P02"
    assert r2["completed_count"] == 2
    assert r2["completed_act_ids"] == ["intro", "slot:place:P02"]
    assert r2["next_act_id"] == "slot:position:S01"
    assert r2["preferences"] == {
        "brevity": "short",
        "quiet_hours": "22:00-07:00",
        "reduced_motion": False,
    }

    s1.set_pack("greek")
    s1.set_edition("edition.genie")

    # Reopen from disk in a brand-new store instance.
    s2 = OnboardingStore(db_file)
    st = s2.status()
    assert st["pack"] == "greek"
    assert st["edition"] == "edition.genie"
    assert st["completed_count"] == 2
    assert st["completed_act_ids"] == ["intro", "slot:place:P02"]
    assert st["next_act_id"] == "slot:position:S01"
    assert st["preferences"] == {
        "brevity": "short",
        "quiet_hours": "22:00-07:00",
        "reduced_motion": False,
    }
    by_id = {a["act_id"]: a for a in st["acts"]}
    assert by_id["intro"]["completed_utc"] == 1700000100.5
    assert by_id["slot:place:P02"]["completed_utc"] == 1700000200.0

    # Complete all remaining acts -> next_act_id becomes None.
    for aid, _ in EXPECTED_ACTS:
        if aid not in st["completed_act_ids"]:
            s2.complete_act(aid, now_utc=1700000300.0)
    final = OnboardingStore(db_file).status()
    assert final["completed_count"] == 12
    assert final["next_act_id"] is None
    assert final["completed_act_ids"] == [aid for aid, _ in EXPECTED_ACTS]


def test_guest_mode_refusal_writes_zero_rows(tmp_path):
    db_file = tmp_path / "guest.sqlite"
    store = OnboardingStore(db_file)

    with pytest.raises(PermissionError, match="guest_mode_onboarding_refused"):
        store.complete_act(
            "intro",
            preferences={"theme": "dark"},
            actor="user",
            guest_active=True,
        )

    st = store.status()
    assert st["completed_count"] == 0
    assert st["completed_act_ids"] == []
    assert st["preferences"] == {}

    conn = sqlite3.connect(str(db_file))
    try:
        assert conn.execute("SELECT COUNT(*) FROM onboarding_acts").fetchone()[0] == 0
        assert conn.execute("SELECT COUNT(*) FROM onboarding_preferences").fetchone()[0] == 0
    finally:
        conn.close()


@pytest.mark.parametrize("bad_actor", ["hive", "agent", "system", "", None])
def test_m3_non_user_actor_refused(store, bad_actor):
    with pytest.raises(PermissionError, match="M3: user actor required"):
        _require_user(bad_actor)
    with pytest.raises(PermissionError, match="M3: user actor required"):
        store._require_user(bad_actor)
    with pytest.raises(PermissionError, match="M3: user actor required"):
        store.complete_act("intro", preferences={"a": 1}, actor=bad_actor)
    with pytest.raises(PermissionError, match="M3: user actor required"):
        store.set_pack("greek", actor=bad_actor)
    with pytest.raises(PermissionError, match="M3: user actor required"):
        store.set_edition("edition.pantheon", actor=bad_actor)
    with pytest.raises(PermissionError, match="M3: user actor required"):
        store.reset_progress(actor=bad_actor)

    st = store.status()
    assert st["pack"] == "plain"
    assert st["edition"] == "edition.butler"
    assert st["completed_count"] == 0
    assert st["preferences"] == {}


def test_t55_edition_switch_preserves_acts_and_preferences(tmp_path):
    db_file = tmp_path / "t55.sqlite"
    store = OnboardingStore(db_file)
    store.complete_act("intro", preferences={"voice": "calm"}, now_utc=1700001000.0)
    store.complete_act("slot:position:S01", preferences={"budget_gb": 12}, now_utc=1700001005.0)
    store.complete_act("slot:place:P10", preferences={"strict_gate": True}, now_utc=1700001010.0)

    expected_acts = ["intro", "slot:position:S01", "slot:place:P10"]
    expected_prefs = {"budget_gb": 12, "strict_gate": True, "voice": "calm"}

    for edition in ("edition.genie", "edition.pantheon", "edition.butler"):
        res = store.set_edition(edition)
        assert res["edition"] == edition
        assert res["records_deleted"] == 0
        assert res["completed_count"] == 3
        assert res["completed_act_ids"] == expected_acts
        assert res["preferences"] == expected_prefs

    reopened = OnboardingStore(db_file).status()
    assert reopened["edition"] == "edition.butler"
    assert reopened["completed_act_ids"] == expected_acts
    assert reopened["preferences"] == expected_prefs


def test_reset_progress_keeps_preferences_pack_and_edition(tmp_path):
    db_file = tmp_path / "reset.sqlite"
    store = OnboardingStore(db_file)
    store.set_pack("starship")
    store.set_edition("edition.pantheon")
    store.complete_act("intro", preferences={"units": "metric"}, now_utc=1700002000.0)
    store.complete_act("nightfall", preferences={"quiet_hours": "23:00-06:00"}, now_utc=1700002001.0)

    after = store.reset_progress()
    assert after["completed_count"] == 0
    assert after["completed_act_ids"] == []
    assert after["next_act_id"] == "intro"
    assert after["pack"] == "starship"
    assert after["edition"] == "edition.pantheon"
    assert after["preferences"] == {"quiet_hours": "23:00-06:00", "units": "metric"}
    assert all(not a["completed"] and a["completed_utc"] is None for a in after["acts"])

    reopened = OnboardingStore(db_file).status()
    assert reopened["completed_count"] == 0
    assert reopened["pack"] == "starship"
    assert reopened["edition"] == "edition.pantheon"
    assert reopened["preferences"] == {"quiet_hours": "23:00-06:00", "units": "metric"}


@pytest.mark.parametrize(
    "bad_path",
    [
        "",
        "   ",
        "\x00",
        "abc\x00def.sqlite",
        "\\\\server\\share\\onboarding.sqlite",
        "//server/share/onboarding.sqlite",
        "../escape.sqlite",
        "C:\\temp\\onboarding.sqlite:ads",
        None,
        123,
    ],
)
def test_bad_db_paths_rejected(bad_path):
    with pytest.raises(ValueError):
        OnboardingStore(bad_path)


def test_db_path_directory_and_bad_timeout_rejected(tmp_path):
    with pytest.raises(ValueError):
        OnboardingStore(tmp_path)
    for bad_timeout in (-1, True, "30000"):
        with pytest.raises(ValueError):
            OnboardingStore(tmp_path / "ok.sqlite", busy_timeout_ms=bad_timeout)


def test_bad_inputs_rejected_without_mutating_state(store):
    for bad_act in ("unknown", "", "zeus", "slot:place:P99", 123, None):
        with pytest.raises(ValueError):
            store.complete_act(bad_act)

    for bad_pack in ("klingon", "", "PLAIN", 42):
        with pytest.raises(ValueError):
            store.set_pack(bad_pack)
        with pytest.raises(ValueError):
            store.list_acts(pack=bad_pack)

    for bad_edition in ("edition.pro", "butler", "", None, 1):
        with pytest.raises(ValueError):
            store.set_edition(bad_edition)

    for bad_ts in (float("nan"), float("inf"), -5.0, True, "1700000000"):
        with pytest.raises(ValueError):
            store.complete_act("intro", now_utc=bad_ts)

    bad_prefs = [
        ["not", "a", "dict"],
        "not a dict",
        {f"k{i}": i for i in range(33)},  # > 32 keys
        {"big": "x" * (16 * 1024)},  # > 16 KiB serialized
        {"bad_val": object()},
        {"bad_set": {1, 2}},
        {"nan_val": float("nan")},
        {"inf_val": float("inf")},
        {"": "empty key"},
        {"a" * 129: "too long key"},
        {123: "non-str key"},
        {"bad\nkey": 1},
        {"bad\rkey": 1},
        {"bad\tkey": 1},
        {"bad\x00key": 1},
        {"bad\x1fkey": 1},
        {"bad\x7fkey": 1},
        {"bad\x85key": 1},
    ]
    for prefs in bad_prefs:
        with pytest.raises(ValueError):
            store.complete_act("intro", preferences=prefs)

    # Zero mutations occurred from any rejected call.
    st = store.status()
    assert st["completed_count"] == 0
    assert st["preferences"] == {}
    assert st["pack"] == "plain"
    assert st["edition"] == "edition.butler"


def test_optional_pantheon_slots_reader_fallback_and_parse(tmp_path):
    assert _load_optional_slot_plain_names(tmp_path / "does_not_exist.yaml") == {}

    sample = tmp_path / "pantheon_slots.yaml"
    sample.write_text(
        "slots:\n"
        "- id: S01\n"
        "  kind: position\n"
        "  plain_name: Operator\n"
        "- id: P10\n"
        "  kind: place\n"
        "  plain_name: 'Permissions'\n",
        encoding="utf-8",
    )
    assert _load_optional_slot_plain_names(sample) == {"S01": "Operator", "P10": "Permissions"}


def test_degraded_import_without_numpy_or_sklearn(monkeypatch, tmp_path):
    real_import = builtins.__import__

    def guarded_import(name, globals=None, locals=None, fromlist=(), level=0):
        root = name.split(".", 1)[0]
        if root in ("numpy", "sklearn"):
            raise ModuleNotFoundError(f"blocked optional package: {name}")
        return real_import(name, globals, locals, fromlist, level)

    monkeypatch.setattr(builtins, "__import__", guarded_import)
    monkeypatch.delitem(sys.modules, "numpy", raising=False)
    monkeypatch.delitem(sys.modules, "sklearn", raising=False)
    monkeypatch.delitem(sys.modules, "scaffold.stage6.onboarding", raising=False)

    mod = importlib.import_module("scaffold.stage6.onboarding")
    assert mod.HANDSFREE_LEVEL == "H3"
    assert mod.DATA_CLASS_MAX == "P0"
    assert len(mod.TWELVE_ACTS) == 12

    s = mod.OnboardingStore(tmp_path / "degraded.sqlite")
    out = s.complete_act("intro", preferences={"offline": True}, now_utc=1700003000.0)
    assert out["completed_act"] == "intro"
    assert out["completed_count"] == 1
