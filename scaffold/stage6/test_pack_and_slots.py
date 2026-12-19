"""Offline tests for W07a/W12 pack_and_slots.py and Spec v4 §7.1/§9 U07 schedule_gate.py."""
from __future__ import annotations

import copy
import socket
import sqlite3
from pathlib import Path

import pytest
import yaml

from scaffold.stage6 import UnsafePathError
from scaffold.stage6 import onboarding as ob
from scaffold.stage6 import pack_and_slots as ps
from scaffold.v4_governance import pantheon_projection as pp
from scaffold.v4_governance import schedule_gate as sg

REPO_ROOT = Path(__file__).resolve().parents[2]

EXPECTED_25_WORK_ORDERS = {
    "W00", "W01", "W02", "W02b", "W03a", "W03b", "W04a", "W04b",
    "W05a", "W05b", "W06a", "W06b", "W07a", "W07b", "W07c", "W08a",
    "W09a", "W09b", "W09c", "W10", "W11", "W12", "W13", "W14", "W15",
}


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    def boom(*a, **k):
        raise AssertionError("network call attempted")

    monkeypatch.setattr(socket, "socket", boom)
    monkeypatch.setattr(socket, "create_connection", boom)


def _write_mutated_yaml(tmp_path: Path, mutate) -> Path:
    doc = yaml.safe_load(ps.DEFAULT_SLOTS_YAML.read_text(encoding="utf-8"))
    mutate(doc)
    out = tmp_path / "pantheon_slots.yaml"
    out.write_text(yaml.safe_dump(doc, sort_keys=False), encoding="utf-8")
    return out


# ------------------------------------------------------------------ Headers & T51 cleanliness
def test_charter_headers_and_clean_sources():
    assert ps.HANDSFREE_LEVEL == "H3"
    assert ps.DATA_CLASS_MAX == "P0"
    assert sg.HANDSFREE_LEVEL == "H0"
    assert sg.DATA_CLASS_MAX == "P0"

    targets = [
        Path(ps.__file__).resolve(),
        Path(ob.__file__).resolve(),
        Path(sg.__file__).resolve(),
    ]
    for path in targets:
        low = path.read_text(encoding="utf-8").lower()
        for banned in ("ag" + "pl", "aff" + "ero", "mel" + "low"):
            assert banned not in low
        # T51: zero hardcoded pack display names in production logic.
        lint = pp.lint_pack_strings([path])
        assert lint["ok"] is True, f"pack string lint failed on {path.name}: {lint['violations']}"


# ------------------------------------------------------------------ W07a YAML pack loader
def test_load_slots_and_packs_full_catalog():
    cat = ps.load_slots_and_packs()
    assert len(cat["positions"]) == 21
    assert len(cat["places"]) == 14
    assert len(cat["domains"]) == 9
    assert len(cat["slots_by_id"]) == 44
    assert len(cat["editions"]) == 3
    assert cat["packs"] == ("plain", "greek", "starship")
    assert cat["seven_controls"] == ps.REQUIRED_SEVEN_CONTROLS
    assert cat["theme_packs"]["greek"]["slot:position:S01"] == "Zeus"
    assert cat["theme_packs"]["starship"]["slot:place:P01"] == "The Bridge"
    assert cat["theme_packs"]["greek"]["slot:domain:D05"] == "Talos"


def test_dynamic_future_pack_loaded_from_yaml(tmp_path):
    custom_yaml = _write_mutated_yaml(
        tmp_path,
        lambda doc: doc["theme_packs"].update(
            {
                "garden": {
                    "slot:position:S01": "Head Gardener",
                    "slot:place:P01": "Greenhouse",
                    "slot:place:P02": "Seed Bed",
                    "slot:domain:D05": "Trellis",
                }
            }
        ),
    )
    cat = ps.load_slots_and_packs(custom_yaml)
    assert "garden" in cat["packs"]
    assert ps.resolve_slot_title("slot:position:S01", pack="garden", catalog=cat) == "Head Gardener"
    # Unmapped slots in the new pack fall back cleanly to plain_name.
    assert ps.resolve_slot_title("slot:position:S02", pack="garden", catalog=cat) == "Overseer"

    # Menus, world map, and onboarding acts dynamically pick up the new pack.
    menus = ps.build_menus_from_slots(pack="garden", edition="edition.butler", catalog=cat)
    home = next(p for p in menus["regions"]["above"] if p["slot_id"] == "slot:place:P01")
    assert home["title"] == "Greenhouse"

    wmap = ps.build_world_map(pack="garden", catalog=cat)
    above_p01 = next(p for p in wmap["regions"]["above"]["places"] if p["slot_id"] == "slot:place:P01")
    assert above_p01["title"] == "Greenhouse"
    assert above_p01["positions"][0]["title"] == "Head Gardener"

    acts = ob._build_twelve_acts(catalog=cat)
    assert acts[0]["pack_titles"]["garden"] == "Welcome to Greenhouse"
    assert acts[1]["pack_titles"]["garden"] == "Head Gardener"
    assert acts[4]["pack_titles"]["garden"] == "Seed Bed"


def test_loader_refuses_duplicate_yaml_keys(tmp_path):
    dup = tmp_path / "dup.yaml"
    dup.write_text(
        ps.DEFAULT_SLOTS_YAML.read_text(encoding="utf-8") + '\nslots_version: "9.9.9"\n',
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="duplicate YAML key"):
        ps.load_slots_and_packs(dup)


@pytest.mark.parametrize(
    "bad_key,bad_val",
    [
        ("lock", "open"),
        ("required", False),
        ("advanced", False),
        ("permission", "all"),
        ("level", "full"),
        ("recipe", "RCP01"),
        ("S01", "Bare Short Refused"),
    ],
)
def test_loader_refuses_structural_keys_or_bare_ids_in_theme_pack(tmp_path, bad_key, bad_val):
    p = _write_mutated_yaml(tmp_path, lambda d: d["theme_packs"]["greek"].update({bad_key: bad_val}))
    with pytest.raises(ValueError):
        ps.load_slots_and_packs(p)


def test_resolve_slot_title_priority_and_immutability():
    cat = ps.load_slots_and_packs()
    before = copy.deepcopy(cat)

    # Priority 1: user custom cosmetic label overrides pack and plain_name.
    custom = {"slot:position:S01": "My Desk Lead"}
    assert ps.resolve_slot_title("slot:position:S01", pack="greek", custom_labels=custom, catalog=cat) == "My Desk Lead"

    # Priority 2: YAML pack display name overrides plain_name.
    assert ps.resolve_slot_title("slot:position:S01", pack="greek", custom_labels={}, catalog=cat) == "Zeus"
    assert ps.resolve_slot_title("slot:position:S01", pack="starship", catalog=cat) == "Captain"

    # Priority 3: plain_name fallback.
    assert ps.resolve_slot_title("slot:position:S01", pack="plain", catalog=cat) == "Operator"

    # T51: bare short IDs refused.
    for bare in ("S01", "P01", "D01", "", "slot:position:S99"):
        with pytest.raises(ValueError):
            ps.resolve_slot_title(bare, catalog=cat)

    # Catalog structural fields are untouched.
    assert cat == before


# ------------------------------------------------------------------ Menus (T55) & World Mapper (W12)
def test_build_menus_from_slots_editions_and_t55_seven_controls():
    cat = ps.load_slots_and_packs()
    butler = ps.build_menus_from_slots(pack="plain", edition="edition.butler", catalog=cat)
    genie = ps.build_menus_from_slots(pack="greek", edition="edition.genie", catalog=cat)
    pantheon = ps.build_menus_from_slots(
        pack="starship",
        edition="edition.pantheon",
        custom_labels={"slot:place:P01": "Command Deck"},
        catalog=cat,
    )

    assert set(butler["regions"]) == {"above", "center", "below", "edge"}
    assert butler["max_level"] == "simple"
    assert genie["max_level"] == "guided"
    assert pantheon["max_level"] == "full"

    # T55: All 7 required controls MUST be present and reachable at edition.butler (and all higher editions).
    for menu in (butler, genie, pantheon):
        assert tuple(menu["seven_controls"]) == ps.REQUIRED_SEVEN_CONTROLS
        assert set(menu["controls"]) == set(ps.REQUIRED_SEVEN_CONTROLS)
        visible_places = {
            p["slot_id"]
            for items in menu["regions"].values()
            for p in items
        }
        for ctrl in ps.REQUIRED_SEVEN_CONTROLS:
            info = menu["controls"][ctrl]
            assert info["reachable"] is True
            assert info["place_id"] in visible_places

    # Edition progression: butler < genie < pantheon places; butler/genie hide advanced positions.
    butler_places = {p["slot_id"] for items in butler["regions"].values() for p in items}
    genie_places = {p["slot_id"] for items in genie["regions"].values() for p in items}
    pantheon_places = {p["slot_id"] for items in pantheon["regions"].values() for p in items}
    assert len(butler_places) == 10  # 9 required + P12 (limits control)
    assert len(genie_places) == 12   # + P09 (Sandbox) + P11 (Permission request)
    assert len(pantheon_places) == 14  # all 14 places (+ P08 Erase, P14 Trials)
    assert len(butler["positions"]) == 12
    assert len(pantheon["positions"]) == 21
    assert all(not p["advanced"] for p in butler["positions"])

    # Custom cosmetic label appears in menu without mutating structural keys.
    p01 = next(p for p in pantheon["regions"]["above"] if p["slot_id"] == "slot:place:P01")
    assert p01["title"] == "Command Deck"
    assert p01["key"] == "MEETING"
    assert p01["required"] is True


def test_build_world_map_covers_all_regions_places_positions_and_domains():
    wmap = ps.build_world_map(
        pack="greek",
        custom_labels={"slot:position:S05": "Lead Reviewer", "slot:domain:D05": "Code Craft"},
    )
    assert wmap["counts"] == {"regions": 4, "places": 14, "positions": 21, "domains": 9}
    assert set(wmap["regions"]) == {"above", "center", "below", "edge"}

    seen_places: list[str] = []
    seen_positions: list[str] = []
    seen_domains: list[str] = []
    titles_by_id: dict[str, str] = {}
    locks_by_pos: dict[str, str] = {}

    for reg_name, reg_obj in wmap["regions"].items():
        assert reg_obj["region"] == reg_name
        for place in reg_obj["places"]:
            seen_places.append(place["slot_id"])
            titles_by_id[place["slot_id"]] = place["title"]
            for pos in place["positions"]:
                seen_positions.append(pos["slot_id"])
                titles_by_id[pos["slot_id"]] = pos["title"]
                locks_by_pos[pos["slot_id"]] = pos["lock"]
            for dom in place["domains"]:
                seen_domains.append(dom["slot_id"])
                titles_by_id[dom["slot_id"]] = dom["title"]

    assert len(seen_places) == 14 and len(set(seen_places)) == 14
    assert len(seen_positions) == 21 and len(set(seen_positions)) == 21
    assert len(seen_domains) == 9 and len(set(seen_domains)) == 9
    assert len(wmap["domains"]) == 9

    assert titles_by_id["slot:position:S01"] == "Zeus"
    assert titles_by_id["slot:position:S05"] == "Lead Reviewer"
    assert titles_by_id["slot:domain:D05"] == "Code Craft"
    assert locks_by_pos["slot:position:S02"] == "locked"
    assert locks_by_pos["slot:position:S08"] == "locked"


# ------------------------------------------------------------------ Cosmetic-only SlotLabelStore
def test_slot_label_store_wal_persistence_and_reset(tmp_path):
    store = ps.SlotLabelStore(tmp_path)
    assert store.db_path == tmp_path / "stage6_slot_labels.sqlite"
    assert store.db_path.is_file()

    conn = sqlite3.connect(str(store.db_path))
    try:
        assert str(conn.execute("PRAGMA journal_mode").fetchone()[0]).lower() == "wal"
    finally:
        conn.close()

    r1 = store.set_label("slot:position:S01", "Chief Desk")
    assert r1["ok"] is True
    assert r1["label"] == "Chief Desk"
    r2 = store.set_label("slot:place:P04", "My Bench")
    assert r2["labels"] == {"slot:place:P04": "My Bench", "slot:position:S01": "Chief Desk"}

    # Reopen from disk to confirm durability.
    reopened = ps.SlotLabelStore(tmp_path)
    assert reopened.get_labels() == {"slot:place:P04": "My Bench", "slot:position:S01": "Chief Desk"}

    # Reset removes only that slot's custom label.
    res = reopened.reset_label("slot:position:S01")
    assert res["ok"] is True and res["removed"] is True
    assert reopened.get_labels() == {"slot:place:P04": "My Bench"}
    assert ps.resolve_slot_title("slot:position:S01", pack="plain", custom_labels=reopened.get_labels()) == "Operator"


@pytest.mark.parametrize("bad_actor", ["hive", "agent", "system", "assistant", "", None])
def test_slot_label_store_m3_non_user_refused(tmp_path, bad_actor):
    store = ps.SlotLabelStore(tmp_path)
    with pytest.raises(PermissionError, match="M3: user actor required"):
        store.set_label("slot:position:S01", "Desk", actor=bad_actor)
    with pytest.raises(PermissionError, match="M3: user actor required"):
        store.apply_patch("slot:position:S01", {"label": "Desk"}, actor=bad_actor)
    with pytest.raises(PermissionError, match="M3: user actor required"):
        store.reset_label("slot:position:S01", actor=bad_actor)
    assert store.get_labels() == {}


def test_slot_label_store_guest_mode_refused_zero_writes(tmp_path):
    store = ps.SlotLabelStore(tmp_path)
    with pytest.raises(PermissionError, match="guest_mode_slot_edit_refused"):
        store.set_label("slot:position:S01", "Guest Label", actor="user", guest_mode=True)
    with pytest.raises(PermissionError, match="guest_mode_slot_edit_refused"):
        store.apply_patch("slot:position:S01", {"label": "Guest Label"}, actor="user", guest_mode=True)
    with pytest.raises(PermissionError, match="guest_mode_slot_edit_refused"):
        store.reset_label("slot:position:S01", actor="user", guest_mode=True)

    conn = sqlite3.connect(str(store.db_path))
    try:
        assert conn.execute("SELECT COUNT(*) FROM slot_labels").fetchone()[0] == 0
    finally:
        conn.close()


@pytest.mark.parametrize("bad_slot", ["S01", "P01", "D01", "seat:S01", "slot:position:S99", "", "S01 ", None])
def test_slot_label_store_t51_rejects_bare_or_unknown_slot_ids(tmp_path, bad_slot):
    store = ps.SlotLabelStore(tmp_path)
    with pytest.raises(ValueError):
        store.set_label(bad_slot, "Clean Name")
    with pytest.raises(ValueError):
        store.reset_label(bad_slot)
    assert store.get_labels() == {}


@pytest.mark.parametrize(
    "bad_label",
    [
        "",
        "   ",
        "x" * 65,
        "bad\nline",
        "bad\x00nul",
        "bad\x1fctrl",
        "bad\x7fdel",
        "<script>alert(1)</script>",
        "javascript:void(0)",
        "https://example.com",
        "Daily Streak",
        "7-day streak",
        "s\u200btreak",
        "Last Chance",
        "Limited Time",
        "Act Now",
        "Don't Miss Out",
        "Countdown",
        "Expires Soon",
        "Unread Badge",
        "Red Badge",
        "Push Notification",
        "Push Alert",
        "FOMO Desk",
    ],
)
def test_slot_label_store_x51_and_label_validation_refuses_bad_labels(tmp_path, bad_label):
    store = ps.SlotLabelStore(tmp_path)
    with pytest.raises(ValueError):
        store.set_label("slot:position:S01", bad_label)
    assert store.get_labels() == {}


@pytest.mark.parametrize(
    "field,val",
    [
        ("lock", "open"),
        ("key", "CUSTOM"),
        ("region", "above"),
        ("required", False),
        ("permission", "admin"),
        ("recipe", "RCP01"),
    ],
)
def test_slot_label_store_refuses_structural_edits(tmp_path, field, val):
    store = ps.SlotLabelStore(tmp_path)
    with pytest.raises(ValueError, match="structural"):
        store.set_label("slot:position:S01", "Valid Label", **{field: val})
    with pytest.raises(ValueError, match="structural"):
        store.apply_patch("slot:position:S01", {"label": "Valid Label", field: val})
    assert store.get_labels() == {}


@pytest.mark.parametrize(
    "bad_path",
    [
        "",
        "   ",
        "abc\x00def",
        "../escape",
        "\\\\server\\share\\dir",
        "C:\\temp\\dir:ads",
    ],
)
def test_slot_label_store_path_confinement(bad_path):
    with pytest.raises((UnsafePathError, ValueError)):
        ps.SlotLabelStore(bad_path)


# ------------------------------------------------------------------ U07 Schedule Dependency Gate
def test_schedule_dag_covers_all_25_work_orders_and_is_acyclic():
    assert set(sg.WORK_ORDER_DAG) == EXPECTED_25_WORK_ORDERS
    assert len(sg.TOPOLOGICAL_WORK_ORDERS) == 25
    assert sg.verify_dag_acyclic() is True

    # Verify required critical chains X01, X02, X03 exist in the DAG.
    w09b_prereqs = set(sg.transitive_prerequisites("W09b"))
    assert {"W00", "W01", "W02", "W03a"} <= w09b_prereqs

    w10_prereqs = set(sg.transitive_prerequisites("W10"))
    assert {"W05a", "W06a"} <= w10_prereqs

    w11_prereqs = set(sg.transitive_prerequisites("W11"))
    w14_prereqs = set(sg.transitive_prerequisites("W14"))
    assert {"W02b", "W05a"} <= w11_prereqs
    assert {"W02b", "W05a"} <= w14_prereqs

    # Synthetic cycle must be detected and refused.
    cyclic = {
        "A": {"depends_on": ("B",)},
        "B": {"depends_on": ("A",)},
    }
    with pytest.raises(ValueError, match="cycle"):
        sg.verify_dag_acyclic(cyclic)


def test_schedule_gate_honest_repo_inspection_never_fabricates_verified(tmp_path):
    # Real repo root inspection: strictly read-only, honest statuses.
    report = sg.evaluate_schedule_gate(repo_root=REPO_ROOT)
    assert report["ok"] is True
    assert report["dependency_order_ok"] is True
    assert report["violations"] == []
    assert report["invariants"] == {
        "X01_guard_before_anchor": True,
        "X02_thin_selector_before_side_task": True,
        "X03_packet_body_before_delegation": True,
    }
    assert len(report["work_orders"]) == 25

    by_id = {row["id"]: row for row in report["work_orders"]}
    # Never fabricates implemented_verified or active_production.
    for row in report["work_orders"]:
        assert row["status"] not in ("implemented_verified", "active_production")
    # Built software foundations are marked partial with relative evidence paths.
    assert by_id["W01"]["status"] == "partial"
    assert by_id["W07a"]["status"] == "partial"
    assert "scaffold/stage6/pack_and_slots.py" in by_id["W07a"]["evidence_paths"]

    # W07b accurate Spec v4 §7.1 label and portable windows ops evidence.
    assert by_id["W07b"]["title"] == "Windows operations, portable installer, repair, uninstall"
    assert by_id["W07b"]["status"] == "partial"
    assert "scaffold/v4_governance/windows_ops.py" in by_id["W07b"]["evidence_paths"]

    # W11 checks real portable-handoff artifacts (NOT generic server.py).
    assert by_id["W11"]["status"] == "partial"
    assert "scaffold/adapters_factory/story_and_handoff.py" in by_id["W11"]["evidence_paths"]
    assert "scaffold/v4_runtime/device_mesh.py" in by_id["W11"]["evidence_paths"]
    assert "scaffold/coordinator/server.py" not in by_id["W11"]["evidence_paths"]

    # Hardware-deferred work orders without software protocol stay honestly planned.
    for hw_wo in ("W09b", "W13"):
        assert by_id[hw_wo]["status"] == "planned"
        assert by_id[hw_wo]["hardware_deferred"] is True
        assert by_id[hw_wo]["hardware_tested"] is False

    # W14 has software protocol evidence (device_mesh.py + tests) -> honestly partial software-only with hardware_tested=False.
    assert by_id["W14"]["status"] == "partial"
    assert by_id["W14"]["hardware_deferred"] is True
    assert by_id["W14"]["hardware_tested"] is False
    assert "D-PHONE" in (by_id["W14"]["hardware_note"] or "")
    assert "scaffold/v4_runtime/device_mesh.py" in by_id["W14"]["evidence_paths"]

    # Empty directory -> everything honestly planned, still valid dependency order.
    empty_report = sg.evaluate_schedule_gate(repo_root=tmp_path)
    assert empty_report["ok"] is True
    assert empty_report["dependency_order_ok"] is True
    assert all(row["status"] == "planned" for row in empty_report["work_orders"])


def test_inspect_repo_statuses_requires_both_module_and_test_and_real_w11_artifacts(tmp_path):
    # Generic server.py alone does NOT make W11 partial.
    (tmp_path / "scaffold" / "coordinator").mkdir(parents=True)
    (tmp_path / "scaffold" / "coordinator" / "server.py").write_text("# stub\n", encoding="utf-8")
    (tmp_path / "scaffold" / "coordinator" / "test_coordinator.py").write_text("# stub\n", encoding="utf-8")
    statuses_only_server, _ = sg.inspect_repo_statuses(tmp_path)
    assert statuses_only_server["W11"] == "planned"

    # Module without test file stays planned (W07b and W14).
    (tmp_path / "scaffold" / "v4_governance").mkdir(parents=True)
    (tmp_path / "scaffold" / "v4_governance" / "windows_ops.py").write_text("# stub\n", encoding="utf-8")
    (tmp_path / "scaffold" / "v4_runtime").mkdir(parents=True)
    (tmp_path / "scaffold" / "v4_runtime" / "device_mesh.py").write_text("# stub\n", encoding="utf-8")
    statuses_no_tests, _ = sg.inspect_repo_statuses(tmp_path)
    assert statuses_no_tests["W07b"] == "planned"
    assert statuses_no_tests["W14"] == "planned"
    assert statuses_no_tests["W11"] == "planned"

    # Adding the test file promotes W07b and W14 to partial, while W11 still needs story_and_handoff.py.
    (tmp_path / "scaffold" / "v4_runtime" / "test_device_mesh_and_winops.py").write_text("# stub\n", encoding="utf-8")
    statuses_with_tests, _ = sg.inspect_repo_statuses(tmp_path)
    assert statuses_with_tests["W07b"] == "partial"
    assert statuses_with_tests["W14"] == "partial"
    assert statuses_with_tests["W11"] == "planned"

    # Adding story_and_handoff.py completes W11 real handoff artifacts + test evidence -> partial.
    (tmp_path / "scaffold" / "adapters_factory").mkdir(parents=True)
    (tmp_path / "scaffold" / "adapters_factory" / "story_and_handoff.py").write_text("# stub\n", encoding="utf-8")
    statuses_full_w11, _ = sg.inspect_repo_statuses(tmp_path)
    assert statuses_full_w11["W11"] == "partial"


def test_schedule_gate_positive_ordered_completion():
    statuses = {wo: "planned" for wo in sg.WORK_ORDER_DAG}
    for done in ("W00", "W01", "W02", "W02b", "W03a", "W03b", "W04a", "W04b", "W05a", "W06a", "W08a", "W09a"):
        statuses[done] = "implemented_verified"
    statuses["W10"] = "implemented_verified"
    statuses["W11"] = "implemented_verified"
    statuses["W09b"] = "partial"

    report = sg.evaluate_schedule_gate(statuses=statuses)
    assert report["ok"] is True
    assert report["dependency_order_ok"] is True
    assert report["violations"] == []
    assert all(report["invariants"].values())


def test_schedule_gate_refuses_x01_x02_x03_and_general_dag_violations():
    # X01: W09b active/verified before W03a guard.
    base = {wo: "planned" for wo in sg.WORK_ORDER_DAG}
    base.update({"W00": "implemented_verified", "W01": "implemented_verified", "W02": "implemented_verified", "W09b": "partial"})
    r_x01 = sg.evaluate_schedule_gate(statuses=base)
    assert r_x01["ok"] is True
    assert r_x01["dependency_order_ok"] is False
    assert r_x01["invariants"]["X01_guard_before_anchor"] is False
    assert any(v["rule"] == "X01_guard_before_anchor" for v in r_x01["violations"])

    # X02: W10 active before W05a/W06a thin selector.
    s_x02 = {wo: "planned" for wo in sg.WORK_ORDER_DAG}
    s_x02["W10"] = "in_progress"
    r_x02 = sg.evaluate_schedule_gate(statuses=s_x02)
    assert r_x02["dependency_order_ok"] is False
    assert r_x02["invariants"]["X02_thin_selector_before_side_task"] is False
    assert any(v["rule"] == "X02_thin_selector_before_side_task" for v in r_x02["violations"])

    # X03: W11 or W14 active before W02b packet / W05a body adapter.
    for target in ("W11", "W14"):
        s_x03 = {wo: "planned" for wo in sg.WORK_ORDER_DAG}
        s_x03[target] = "partial"
        r_x03 = sg.evaluate_schedule_gate(statuses=s_x03)
        assert r_x03["dependency_order_ok"] is False
        assert r_x03["invariants"]["X03_packet_body_before_delegation"] is False
        assert any(v["rule"] == "X03_packet_body_before_delegation" and v["work_order"] == target for v in r_x03["violations"])

    # General DAG rule: W07b implemented_verified while W07a is blocked.
    s_dag = {wo: "implemented_verified" for wo in sg.WORK_ORDER_DAG}
    s_dag["W07a"] = "blocked"
    s_dag["W07b"] = "active_production"
    r_dag = sg.evaluate_schedule_gate(statuses=s_dag)
    assert r_dag["dependency_order_ok"] is False
    assert any(
        v["rule"] == "DAG_prerequisite_order" and v["work_order"] == "W07b" and v["prerequisite"] == "W07a"
        for v in r_dag["violations"]
    )


def test_assert_can_start_fail_closed_and_positive():
    # Positive: all prerequisites of W10 met (verified).
    met = {wo: "planned" for wo in sg.WORK_ORDER_DAG}
    for wo in sg.transitive_prerequisites("W10"):
        met[wo] = "implemented_verified"
    ok = sg.assert_can_start("W10", met)
    assert ok["ok"] is True and ok["can_start"] is True and ok["work_order_id"] == "W10"
    assert ok["software_foundation_only"] is False
    assert ok["require_verified"] is False

    ok_strict = sg.assert_can_start("W10", met, require_verified=True)
    assert ok_strict["ok"] is True
    assert ok_strict["require_verified"] is True
    assert ok_strict["software_foundation_only"] is False

    # Partial prereqs: allowed under default software-foundation mode (flags software_foundation_only=True),
    # refused under strict require_verified=True.
    partial_met = dict(met)
    partial_met["W06a"] = "partial"
    ok_partial = sg.assert_can_start("W10", partial_met)
    assert ok_partial["ok"] is True
    assert ok_partial["can_start"] is True
    assert ok_partial["software_foundation_only"] is True
    assert ok_partial["partial_prerequisites"] == ["W06a"]

    with pytest.raises(sg.ScheduleOrderViolation) as exc_strict:
        sg.assert_can_start("W10", partial_met, require_verified=True)
    assert exc_strict.value.work_order_id == "W10"
    assert "X02_thin_selector_before_side_task" in exc_strict.value.violated_invariants

    # Fail-closed X01: W09b refused if W03a is planned or omitted (unknown).
    with pytest.raises(sg.ScheduleOrderViolation) as exc_x01:
        sg.assert_can_start("W09b", {"W00": "implemented_verified", "W01": "implemented_verified", "W02": "implemented_verified", "W03a": "planned"})
    assert exc_x01.value.work_order_id == "W09b"
    assert "X01_guard_before_anchor" in exc_x01.value.violated_invariants

    # Fail-closed X02: W10 refused if W06a is blocked.
    bad_w10 = dict(met)
    bad_w10["W06a"] = "blocked"
    with pytest.raises(sg.ScheduleOrderViolation) as exc_x02:
        sg.assert_can_start("W10", bad_w10)
    assert "X02_thin_selector_before_side_task" in exc_x02.value.violated_invariants

    # Fail-closed X03: W14 refused if W02b is omitted (unknown).
    with pytest.raises(sg.ScheduleOrderViolation) as exc_x03:
        sg.assert_can_start("W14", {"W05a": "implemented_verified"})
    assert "X03_packet_body_before_delegation" in exc_x03.value.violated_invariants

    # Unknown work order or invalid status -> ValueError.
    with pytest.raises(ValueError):
        sg.assert_can_start("W99", {})
    with pytest.raises(ValueError):
        sg.assert_can_start("W01", {"W00": "shipped_maybe"})
