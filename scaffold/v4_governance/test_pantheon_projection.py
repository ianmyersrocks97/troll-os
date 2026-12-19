"""Focus 10 Lane 1: T51 ID integrity, T54 projection export, T55 edition parity."""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

_REPO_ROOT = Path(__file__).resolve().parents[2]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from . import pantheon_projection as pp  # noqa: E402

SHA = "a" * 64
MANIFEST = "implementation/focus10-publication.json"
EVIDENCE = [{"note_id": "PANTHEON", "manifest": MANIFEST, "sha256": SHA}]
INDEX = {MANIFEST: SHA}


def _good(readiness="SMOKE_PASSED", **kw):
    return {"readiness": readiness, "scope": "profile.cpu duty", "as_of": "2026-12-18",
            "evidence": EVIDENCE, **kw}


def _write_catalog(tmp_path, mutate):
    import yaml
    doc = yaml.safe_load(pp.DEFAULT_SLOTS_YAML.read_text(encoding="utf-8"))
    mutate(doc)
    p = tmp_path / "slots.yaml"
    p.write_text(yaml.safe_dump(doc, sort_keys=False), encoding="utf-8")
    return p


# -- headers and catalog -------------------------------------------------------------------------
def test_module_headers_and_constants():
    assert (pp.HANDSFREE_LEVEL, pp.DATA_CLASS_MAX) == ("H0", "P2")
    assert pp.PROJECTION_SCHEMA == "hive-public-projection-v1"
    assert len(pp.VALID_MARKERS) == 10 and len(pp.VALID_READINESS) == 11
    assert pp.VALID_EDITIONS == ("edition.butler", "edition.genie", "edition.pantheon")
    assert len(pp.REQUIRED_SEVEN_CONTROLS) == 7
    assert pp.DEFAULT_SLOTS_YAML == Path(pp.__file__).resolve().parents[1] / "config" / "pantheon_slots.yaml"


def test_catalog_loads_with_full_counts():
    cat = pp.load_slots_catalog()
    counts = {k: len(cat[k]) for k in ("positions", "places", "domains", "capabilities",
                                        "system_areas", "recipe_templates", "editions")}
    assert counts == {"positions": 21, "places": 14, "domains": 9, "capabilities": 26,
                      "system_areas": 11, "recipe_templates": 10, "editions": 3}
    assert cat["positions"][0]["id"] == "slot:position:S01" and cat["positions"][-1]["id"] == "slot:position:S21"
    assert {e["id"]: e["max_level"] for e in cat["editions"]} == {
        "edition.butler": "simple", "edition.genie": "guided", "edition.pantheon": "full"}
    assert set(cat["theme_packs"]) == {"plain", "greek", "starship"}
    assert cat["theme_packs"]["greek"]["slot:position:S05"] == "Athena"
    assert cat["theme_packs"]["greek"]["slot:domain:D06"] == "Urania"
    assert cat["theme_packs"]["greek"]["slot:place:P09"] == "Tartarus"
    locks = {r["id"]: r["lock"] for r in cat["positions"]}
    assert locks["slot:position:S01"] == "open" and locks["slot:position:S02"] == "locked"
    assert locks["slot:position:S13"] == "split"


def test_catalog_refuses_duplicate_yaml_keys(tmp_path):
    p = tmp_path / "dup.yaml"
    p.write_text(pp.DEFAULT_SLOTS_YAML.read_text(encoding="utf-8") + 'slots_version: "2.0.0"\n',
                 encoding="utf-8")
    with pytest.raises(ValueError, match="duplicate YAML key"):
        pp.load_slots_catalog(p)


# -- T51 -----------------------------------------------------------------------------------------
@pytest.mark.parametrize("ref", ["slot:position:S01", "slot:place:P14", "slot:domain:D09",
                                 "hive:cap:C02", "hive:sys:SYS01", "hive:rcp:RCP10", "hive:ms:MS4",
                                 "hive:gap:N06", "hive:rtx:RT-X02", "edition.butler",
                                 "profile.cpu", "device.role.phone", "seat:S07", "hive:marker:VER"])
def test_scoped_id_accepted(ref):
    assert pp.validate_scoped_id(ref) == {"ok": True, "namespace": pp.validate_scoped_id(ref)["namespace"], "id": ref}


@pytest.mark.parametrize("ref", ["S01", "D01", "P01", "X01", "", " ", "slot:position:S01 ",
                                 "slot:position:\tS01", "hive:cap:C01\n", "slot:position:S22",
                                 "slot:position:P01", "slot:domain:S01", "edition.platinum",
                                 "bogus:ns:S01", ":S01", "hive:cap:C1"])
def test_scoped_id_rejected(ref):
    with pytest.raises(ValueError):
        pp.validate_scoped_id(ref)


def test_scoped_id_rejects_non_string():
    with pytest.raises(ValueError):
        pp.validate_scoped_id(None)  # type: ignore[arg-type]


def test_alias_round_trip():
    cat = pp.load_slots_catalog()
    assert len(cat["seat_aliases"]) == 21
    for alias, slot in cat["seat_aliases"].items():
        assert pp.resolve_alias(cat, alias) == slot
        assert cat["_aliases_reverse"][slot] == alias
    assert pp.resolve_alias(cat, "slot:position:S03") == "slot:position:S03"
    with pytest.raises(ValueError):
        pp.resolve_alias(cat, "S03")


@pytest.mark.parametrize("name,mutate,match", [
    ("planted S under place", lambda d: d["places"][0].update(id="slot:place:S01"), "namespace"),
    ("planted D under position", lambda d: d["positions"][0].update(id="slot:position:D01"), "namespace"),
    ("planted X bare id", lambda d: d["domains"][0].update(id="X01"), "bare short id"),
    ("duplicate id", lambda d: d["positions"][1].update(id="slot:position:S01"), "duplicate id"),
    ("duplicate key across kinds", lambda d: d["places"][0].update(key="LEAD"), "duplicate key"),
    ("bad lock", lambda d: d["positions"][0].update(lock="maybe"), "lock"),
    ("alias collision", lambda d: d["seat_aliases"].update({"seat:S02": "slot:position:S01"}), "both map"),
    ("alias to unknown", lambda d: d["seat_aliases"].update({"seat:S02": "slot:position:S99"}), "unknown slot"),
    ("bare alias", lambda d: d["seat_aliases"].update({"S02": "slot:position:S02"}), "bare short id"),
    ("pack changes lock", lambda d: d["theme_packs"]["greek"].update({"lock": "open"}), "not a slot id"),
    ("missing position", lambda d: d["positions"].pop(), "exactly 21"),
    ("bad edition level", lambda d: d["editions"][0].update(max_level="god"), "max_level"),
    ("controls trimmed", lambda d: d["seven_controls"].pop(), "seven_controls"),
])
def test_catalog_rejects_collisions_and_violations(tmp_path, name, mutate, match):
    with pytest.raises(ValueError, match=match):
        pp.load_slots_catalog(_write_catalog(tmp_path, mutate))


def test_pack_lint_finds_strings_outside_pack_files(tmp_path):
    (tmp_path / "ok.py").write_text("plain = 'Operator'\n", encoding="utf-8")
    (tmp_path / "leak.py").write_text("x = 1\nname = 'Zeus'  # Cerberus too\n", encoding="utf-8")
    (tmp_path / "test_fixture.py").write_text("'Hephaestus'\n", encoding="utf-8")
    (tmp_path / "node_modules").mkdir()
    (tmp_path / "node_modules" / "a.js").write_text("'Kronos'\n", encoding="utf-8")
    packs = tmp_path / "packs"
    packs.mkdir()
    (packs / "greek.yaml").write_text("S01: Zeus\n", encoding="utf-8")
    (tmp_path / "blob.bin").write_bytes(b"\x00\xffZeus")
    out = pp.lint_pack_strings([tmp_path], allowed_pack_paths=[packs])
    assert out["ok"] is False
    assert {(Path(v["path"]).name, v["line"], v["name"]) for v in out["violations"]} == {
        ("leak.py", 2, "Zeus"), ("leak.py", 2, "Cerberus")}
    assert out["files_scanned"] == 2


def test_pack_lint_clean_tree_and_ambiguous_words(tmp_path):
    (tmp_path / "a.md").write_text("Texture Atlas and the Captain's Echo; Zeusish\n", encoding="utf-8")
    out = pp.lint_pack_strings(tmp_path)
    assert out == {"ok": True, "violations": [], "files_scanned": 1}


def test_pack_lint_on_this_module_is_clean():
    here = Path(pp.__file__).resolve()
    assert pp.lint_pack_strings([here])["ok"] is True


# -- T54 -----------------------------------------------------------------------------------------
def test_projection_defaults_unknown_and_validates():
    doc = pp.build_current_projection(as_of="2026-12-18")
    assert doc["schema"] == "hive-public-projection-v1" and doc["generated_by"] == "seed"
    assert doc["enums"] == {"markers": list(pp.VALID_MARKERS), "readiness": list(pp.VALID_READINESS)}
    st = doc["status"]
    assert len(st["capabilities"]) == 26 and len(st["system_areas"]) == 11
    assert len(st["recipe_templates"]) == 10 and len(st["milestones"]) == 4
    assert len(st["gaps"]) == 6 and len(st["device_roles"]) == 7
    for section in ("capabilities", "system_areas", "recipe_templates"):
        for row in st[section]:
            assert row["readiness"] == "UNKNOWN"
            assert (row["evidence"], row["scope"], row["as_of"]) == ([], None, None)
    assert all(r["state"] == "UNKNOWN" for r in st["milestones"] + st["device_roles"])
    assert all(r["disposition"] == "unknown" for r in st["gaps"])
    assert all(p["state"] == "UNKNOWN" for prof in st["profiles"] for p in prof["edition_panels"])
    assert {p["edition"] for p in st["profiles"][0]["edition_panels"]} == set(pp.VALID_EDITIONS)
    assert pp.validate_projection(doc) == {"ok": True, "errors": []}


def test_projection_registry_has_no_pack_strings():
    doc = pp.build_current_projection(as_of="2026-12-18")
    text = json.dumps(doc["registry"])
    cat = pp.load_slots_catalog()
    for name in pp.pack_names(cat):
        assert f'"{name}"' not in text
    assert set(doc["registry"]["positions"][0]) == {"id", "key", "plain_name", "job", "advanced", "lock"}
    assert doc["registry"]["slots_version"] == "1.0.0"
    assert "greek" not in text and "starship" not in text


@pytest.mark.parametrize("bad", ["C:\\Users\\x\\model.gguf", "D:/hive-work/x.json", "/home/ian/x",
                                 "/Users/ian/x", "\\\\server\\share", "holdout/case-17.json",
                                 "evaluator_store/run.db", "api_key=abc", "sk-abcdefgh12345678",
                                 "-----BEGIN PRIVATE KEY-----", "Bearer abcdefgh1234"])
def test_projection_refuses_private_content(bad):
    with pytest.raises(ValueError, match="private"):
        pp.build_current_projection(as_of="2026-12-18", evidence_index=INDEX,
                                    status_overrides={"hive:cap:C02": _good(scope=bad)})


def test_projection_refuses_missing_or_unresolved_evidence():
    with pytest.raises(ValueError, match="evidence"):
        pp.build_current_projection(as_of="2026-12-18", evidence_index=INDEX,
                                    status_overrides={"hive:cap:C02": _good(evidence=[])})
    with pytest.raises(ValueError, match="evidence_index"):
        pp.build_current_projection(as_of="2026-12-18", status_overrides={"hive:cap:C02": _good()})
    with pytest.raises(ValueError, match="does not resolve"):
        pp.build_current_projection(as_of="2026-12-18", evidence_index={MANIFEST: "b" * 64},
                                    status_overrides={"hive:cap:C02": _good()})
    with pytest.raises(ValueError, match="scope"):
        pp.build_current_projection(as_of="2026-12-18", evidence_index=INDEX,
                                    status_overrides={"hive:cap:C02": _good(scope=None)})
    with pytest.raises(ValueError, match="as_of"):
        pp.build_current_projection(as_of="2026-12-18", evidence_index=INDEX,
                                    status_overrides={"hive:cap:C02": _good(as_of=None)})


def test_projection_refuses_bad_overrides():
    for ov in ({"C02": _good()}, {"hive:cap:C99": _good()}, {"hive:cap:C27": _good()},
               {"hive:cap:C02": _good(readiness="PASS")}, {"hive:cap:C02": _good(readiness=0)},
               {"hive:cap:C02": {"readiness": "UNKNOWN", "rank": 1}}):
        with pytest.raises(ValueError):
            pp.build_current_projection(as_of="2026-12-18", evidence_index=INDEX, status_overrides=ov)


def test_projection_resolving_evidence_and_failures_preserved():
    ov = {"hive:cap:C02": _good("QUALIFIED_SCOPED", verifier="exact@v1", tested=40, held_out=10),
          "hive:cap:C03": _good("REJECTED"), "hive:cap:C07": _good("REVOKED"),
          "hive:sys:SYS02": _good("BLOCKED"), "hive:rcp:RCP01": _good("INCONCLUSIVE"),
          "hive:ms:MS1": {"state": "SMOKE_PASSED", "scope": "m1", "as_of": "2026-12-18", "evidence": EVIDENCE},
          "hive:gap:N06": {"disposition": "partial", "scope": "halt", "as_of": "2026-12-18", "evidence": EVIDENCE},
          "hive:rtx:RT-X02": {"state": "BLOCKED", "scope": "phone", "as_of": "2026-12-18", "evidence": EVIDENCE},
          "profile.cpu": {"edition_panels": {"edition.butler": {
              "state": "AVAILABLE", "scope": "cpu", "as_of": "2026-12-18", "evidence": EVIDENCE}}}}
    doc = pp.build_current_projection(as_of="2026-12-18", source_head="b2c7a7a",
                                      status_overrides=ov, evidence_index=INDEX)
    caps = {r["id"]: r for r in doc["status"]["capabilities"]}
    assert caps["hive:cap:C02"]["readiness"] == "QUALIFIED_SCOPED" and caps["hive:cap:C02"]["tested"] == 40
    assert caps["hive:cap:C03"]["readiness"] == "REJECTED"
    assert caps["hive:cap:C07"]["readiness"] == "REVOKED"
    assert caps["hive:cap:C01"]["readiness"] == "UNKNOWN"
    assert doc["status"]["system_areas"][1]["readiness"] == "BLOCKED"
    assert doc["status"]["recipe_templates"][0]["readiness"] == "INCONCLUSIVE"
    assert doc["status"]["gaps"][5]["disposition"] == "partial"
    assert doc["status"]["profiles"][0]["edition_panels"][0]["state"] == "AVAILABLE"
    assert doc["generated_by"] == "v4_governance.pantheon_projection" and doc["source_head"] == "b2c7a7a"
    assert pp.validate_projection(doc, evidence_index=INDEX)["ok"] is True
    assert pp.validate_projection(doc, evidence_index={})["ok"] is False


def test_validate_projection_catches_tampering():
    base = pp.build_current_projection(as_of="2026-12-18")

    def broken(fn):
        d = json.loads(json.dumps(base))
        fn(d)
        return pp.validate_projection(d)

    cases = {
        "schema": lambda d: d.update(schema="v0"),
        "marker enum": lambda d: d["enums"]["markers"].pop(),
        "pack in registry": lambda d: d["registry"]["positions"][0].update(plain_name="Zeus"),
        "drive letter": lambda d: d.update(note="D:/x"),
        "holdout": lambda d: d["status"]["capabilities"][0].update(scope="holdout labels"),
        "unknown as zero": lambda d: d["status"]["capabilities"][0].update(readiness=0),
        "unknown as pass": lambda d: d["status"]["capabilities"][0].update(readiness="pass"),
        "no evidence": lambda d: d["status"]["capabilities"][0].update(readiness="AVAILABLE"),
        "row removed": lambda d: d["status"]["capabilities"].pop(),
        "registry row removed": lambda d: d["registry"]["domains"].pop(),
        "inventory_ref non-null": lambda d: d.update(inventory_ref="inv.json"),
        "enums non-dict": lambda d: d.update(enums="not-a-dict"),
        "pack in status": lambda d: d["status"]["capabilities"][0].update(scope="Zeus"),
        "profiles non-dict entry": lambda d: d["status"]["profiles"].append("bad"),
        "edition_panels non-list": lambda d: d["status"]["profiles"][0].update(edition_panels="bad"),
        "evidence manifest non-str": lambda d: d["status"]["capabilities"][0].update(
            readiness="AVAILABLE", scope="local", as_of="2026-12-18",
            evidence=[{"note_id": "n1", "manifest": [], "sha256": "0" * 64}],
        ),
    }
    for label, fn in cases.items():
        res = broken(fn)
        assert res["ok"] is False and res["errors"], label
    # Unhashable manifest must also fail validation cleanly when evidence_index is supplied.
    bad_ev = json.loads(json.dumps(base))
    bad_ev["status"]["capabilities"][0].update(
        readiness="AVAILABLE", scope="local", as_of="2026-12-18",
        evidence=[{"note_id": "n1", "manifest": [], "sha256": "0" * 64}],
    )
    assert pp.validate_projection(bad_ev, evidence_index={})["ok"] is False
    assert pp.validate_projection([])["ok"] is False  # type: ignore[arg-type]


def test_cli_round_trip(tmp_path, capsys):
    out = tmp_path / "CURRENT_PROJECTION.json"
    assert pp.main(["--out", str(out), "--as-of", "2026-12-18", "--source-head", "b2c7a7ac"]) == 0
    doc = json.loads(out.read_text(encoding="utf-8"))
    assert doc["as_of"] == "2026-12-18" and doc["source_head"] == "b2c7a7ac"
    assert pp.main(["--validate", str(out)]) == 0
    doc["registry"]["positions"][0]["plain_name"] = "Zeus"
    out.write_text(json.dumps(doc), encoding="utf-8")
    assert pp.main(["--validate", str(out)]) == 1
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "a.py").write_text("'Morpheus'\n", encoding="utf-8")
    assert pp.main(["--lint-packs", str(tmp_path / "src")]) == 1
    assert pp.main(["--as-of", "18-12-2026"]) == 2
    capsys.readouterr()


# -- T55 -----------------------------------------------------------------------------------------
def test_edition_parity_same_contract_hash():
    task = {"objective": "sum", "values": [1, 2, 3], "family": "hive:family:numeric@v1"}
    contracts = [pp.project_edition_contract(e, task_input=task, recipe_id="rcp-abc123")
                 for e in pp.VALID_EDITIONS]
    assert len({c["contract_sha256"] for c in contracts}) == 1
    assert [c["max_level"] for c in contracts] == ["simple", "guided", "full"]
    assert all(c["records_deleted"] == 0 for c in contracts)
    assert all(c["task_input"] == task and c["task_input"] is not task for c in contracts)
    butler = contracts[0]
    assert butler["max_level"] == "simple"
    assert tuple(butler["controls"]) == pp.REQUIRED_SEVEN_CONTROLS
    assert all(v["reachable"] for v in butler["controls"].values())
    assert all(c["controls"] == butler["controls"] for c in contracts)
    other = pp.project_edition_contract("edition.butler", task_input=task, recipe_id="rcp-other")
    assert other["contract_sha256"] != butler["contract_sha256"]
    reordered = pp.project_edition_contract("edition.genie", recipe_id="rcp-abc123",
                                            task_input=dict(reversed(list(task.items()))))
    assert reordered["contract_sha256"] == butler["contract_sha256"]


def test_edition_contract_rejects_bad_input():
    with pytest.raises(ValueError):
        pp.project_edition_contract("edition.platinum", task_input={}, recipe_id="r")
    with pytest.raises(ValueError):
        pp.project_edition_contract("butler", task_input={}, recipe_id="r")
    with pytest.raises(ValueError):
        pp.project_edition_contract("edition.butler", task_input=[], recipe_id="r")  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        pp.project_edition_contract("edition.butler", task_input={}, recipe_id=" ")


# -- degraded runtime ----------------------------------------------------------------------------
def test_degraded_import_without_heavy_packages():
    code = (
        "import sys\n"
        "for m in ('numpy','sklearn','torch','transformers','httpx','tenacity','psutil','litellm','joblib','pickle'):\n"
        "    sys.modules[m] = None\n"
        f"sys.path.insert(0, {str(_REPO_ROOT)!r})\n"
        "from scaffold.v4_governance import pantheon_projection as pp\n"
        "doc = pp.build_current_projection(as_of='2026-12-18')\n"
        "assert pp.validate_projection(doc)['ok']\n"
        "print('ok')\n"
    )
    res = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=60)
    assert res.returncode == 0, res.stderr
    assert res.stdout.strip() == "ok"


def test_forbidden_strings_absent_from_non_test_files():
    import re
    for p in (Path(pp.__file__), pp.DEFAULT_SLOTS_YAML):
        text = p.read_text(encoding="utf-8")
        assert not re.search(r"(?i)agpl|affero|mellow", text), p
        assert not re.search(r"(?m)^\s*(?:import|from)\s+(?:numpy|sklearn|torch|transformers|httpx|"
                             r"tenacity|psutil|litellm|joblib|pickle)\b", text), p
