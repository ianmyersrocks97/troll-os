"""Contract checks and adversarial cases for local utilities, file, source and classroom jobs."""
from __future__ import annotations

from copy import deepcopy
import json
import os
from pathlib import Path
import secrets
import sqlite3
import stat
import subprocess
import sys
from zipfile import ZipFile, ZipInfo

import pytest

from scaffold.capabilities.core import Blocked
from scaffold.capabilities.office_tools import TOOLS
from scaffold.capabilities.office_tools_data import _build
from scaffold.capabilities.productivity_base import digest, load, read, write

BY_ID = {tool.number: tool for tool in TOOLS}


def test_explicit_coverage():
    assert len(TOOLS) == 100 and set(BY_ID) == set(range(1, 41)) | set(range(101, 161))
    assert all(tool.scope == "bounded" and tool.limits and tool.aliases for tool in TOOLS)


def test_timer_checks_stop_while_waiting(tmp_path, monkeypatch):
    from scaffold.capabilities.execution import execute
    sleeps = []
    monkeypatch.setattr("scaffold.capabilities.office_tools_utilities.time.sleep", sleeps.append)
    with pytest.raises(InterruptedError):
        execute(BY_ID[4], {"duration_ms": 30000, "name": "Rest", "kind": "timer"},
                tmp_path, check=lambda: bool(sleeps))
    assert sleeps == [.05] and not list(tmp_path.iterdir())


def test_arbitrary_selected_extension_is_opaque_for_inspection_only(tmp_path):
    import hashlib
    contents = b"Opaque local instrument data."
    for name in ("device.instrument", "gear.project"):
        (tmp_path / name).write_bytes(contents)
    files = ["device.instrument", "gear.project"]
    assert _proof(22, tmp_path, {"files": files, "query": "project"})["matches"] == ["gear.project"]
    assert _proof(24, tmp_path, {"source": files[0], "algorithm": "sha256"})["digest"] == hashlib.sha256(contents).hexdigest()
    assert _proof(25, tmp_path, {"files": files})["groups"] == [files]
    assert _proof(26, tmp_path, {"files": files})["folders"]["."]["logical_bytes"] == 2*len(contents)
    assert len(_proof(35, tmp_path, {"files": files})["files"]) == 2
    with pytest.raises(ValueError):
        BY_ID[23].run({"files": files, "operation": "compress"}, tmp_path)


def test_registry_discovery_keeps_protected_modules_lazy():
    code = """import sys
from scaffold.capabilities import office_tools, productivity
blocked = ('scaffold.learning', 'scaffold.memory_store', 'scaffold.sandbox', 'scaffold.harmonia_channels')
unexpected = [name for name in sys.modules if name.startswith(blocked)]
assert not unexpected, unexpected
assert len(office_tools.TOOLS) + len(productivity.TOOLS) == 180
"""
    subprocess.run([sys.executable, "-B", "-c", code], cwd=Path(__file__).resolve().parents[2],
                   check=True, timeout=180, shell=False)


def _proof(n, root, data=None, **patch):
    tool = BY_ID[n]
    body = {**(tool.example(root) if data is None else data), **patch}
    result = tool.run(body, root)
    assert tool.verify(body, result, root)
    first = result["files"][0]
    return load(root, first) if first.endswith(".json") else read(root, first)


def _snapshot(root):
    return {p.relative_to(root).as_posix(): digest(p) for p in root.rglob("*") if p.is_file()}


@pytest.mark.parametrize("tool", TOOLS, ids=lambda tool: tool.id)
def test_real_examples_no_source_changes_and_detect_tampering(tool, tmp_path):
    try:
        data = tool.example(tmp_path)
        before, request = _snapshot(tmp_path), deepcopy(data)
        with pytest.raises(ValueError):
            tool.run({}, tmp_path)
        with pytest.raises(Blocked):
            tool.run({**data, "network": True}, tmp_path)
        result = tool.run(data, tmp_path)
    except Blocked as exc:
        if tool.number in (18, 128, 129, 130, 136, 139) and any(
                tag in str(exc).lower() for tag in ("speech", "tesseract", "voice", "recognizer", "ffmpeg", "ffprobe")):
            pytest.skip(str(exc))
        raise
    assert request == data and json.dumps(result, allow_nan=False)
    assert tool.verify(data, result, tmp_path)
    assert _snapshot(tmp_path) == {**before, **result["sha256"]}
    assert not set(before).intersection(result["files"])
    assert not any(Path(p).is_absolute() for p in result["files"])
    if tool.number == 18:
        assert read(tmp_path, "recognized.txt").lower() == "screen review export files"
    if tool.number == 130:
        receipt = load(tmp_path, result["files"][0])
        assert receipt["offline"] and 0 <= receipt["word_error_rate"] <= .25
        if sys.platform == "win32":
            assert receipt["engine"] == "windows-speech-en-us"
    (tmp_path / result["files"][0]).write_bytes(b"tampered")
    assert not tool.verify(data, result, tmp_path)


@pytest.mark.parametrize(("n", "patch"), [
    (1, {"expression": "sqrt(-1)"}), (1, {"expression": "x+1"}), (1, {"expression": "open('x')"}),
    (2, {"to": "kg"}), (3, {"rates": {"USD": 1, "EUR": 0}}), (4, {"duration_ms": 0}),
    (5, {"local_start": "2026-03-08T02:30:00"}), (6, {"zones": ["../zone"]}),
    (8, {"box": [10, 30, 9000, 500]}), (9, {"frame_ms": 101}),
    (10, {"payload": "🌎"*40}), (11, {"zone": "America/New_York", "start": "2026-11-01T01:20:00"}),
    (12, {"value": "ZZ"}), (13, {"recall": 3}),
    (14, {"shortcuts": [{"binding": "ctrl+u", "action": "lower"}, {"binding": "Ctrl+U", "action": "title"}]}),
    (17, {"steps": [{"action": "select", "start": 0, "end": 10000}]}),
    (19, {"question": "Where is Future?"}), (20, {"goal": "Prepare something else"}),
    (21, {"destination": "../outside.txt"}), (21, {"destination": "report.txt"}), (21, {"destination": "data.cmd"}),
    (22, {"files": ["dir/file.txt", "DIR/file.txt"]}), (24, {"source": "a:b"}),
    (25, {"files": ["report.txt", "report.txt"]}), (27, {"prefix": "a/b"}),
    (28, {"policy": "replace"}), (30, {"version": True}), (31, {"sha256": "0"*64}),
    (34, {"device": "another"}), (35, {"tags": {"other.txt": ["secret"]}}), (36, {"max_hamming": 64}),
    (39, {"dependencies": ["missing.txt"]}), (102, {"start": "2027-01-01"}),
    (104, {"since": "2026-01-11T00:00:00Z"}), (108, {"schema": ["Unexpected"]}),
    (113, {"event_date": "2020-01-01"}), (116, {"sku": "unrelated"}),
    (119, {"fields": ["Color", "color"]}), (120, {"retract": ["unknown"]}),
    (122, {"cards": [{"id": "a", "front": "One", "back": "1", "grade": 8}]}),
    (123, {"seconds": 0}), (125, {"a": 0, "b": 0}), (126, {"a": 10}),
    (127, {"submission": "import sys"}), (131, {"foreground": "#101010"}),
    (133, {"notes": "Word: one\nword: two"}), (137, {"steps": [{"a": 0, "b": 1, "c": 1}]}),
    (138, {"days": ["2026-01-01", "2026-01-01"]}), (140, {"lessons": [
        {"id": "lesson", "objective": "Add", "lesson": "Pairs", "expression": "2+2", "answer": 5}]}),
    (141, {"value": "not a number"}), (142, {"tables": [{"name": "items", "primary": "id",
        "schema": {"id": "int"}, "rows": [{"id": 1}, {"id": 1}]}]}),
    (143, {"sql": "DELETE FROM items"}), (143, {"sql": "SELECT 1; SELECT 2"}),
    (143, {"sql": "SELECT name FROM sqlite_master"}), (143, {"sql": "SELECT random()"}),
    (146, {"left": [{"sku": "A", "qty": 1}, {"sku": "A", "qty": 2}]}), (147, {"values": [True, 1]}),
    (148, {"bins": 1}), (150, {"x": [1, 1, 1, 1]}), (151, {"horizon": 91}),
    (152, {"clusters": 30}), (153, {"test_ids": ["bogus"]}), (154, {"points_crs": "EPSG:3857"}),
    (155, {"pixel_box": [0, 0, 20, 20]}), (156, {"question": "Change every row"}),
    (156, {"question": "count rows from sqlite_master"}), (160, {"plan_sha256": "0"*64}),
])
def test_reject_malformed_without_leaving_partial_outputs(n, patch, tmp_path):
    data = BY_ID[n].example(tmp_path)
    before = _snapshot(tmp_path)
    with pytest.raises(ValueError):
        BY_ID[n].run({**data, **patch}, tmp_path)
    assert before == _snapshot(tmp_path)


@pytest.mark.parametrize(("n", "body"), [
    (5, {"activate": True}), (7, {"kind": "password", "password": "not-allowed"}),
    (8, {"live": True}), (9, {"capture_consent": False}), (13, {"approved": False}),
    (14, {"target": "desktop"}), (15, {"print": True}), (16, {"operation": "connect"}),
    (17, {"target": "desktop"}), (18, {"capture_consent": False}), (19, {"click": True}),
    (20, {"goal": "Make a DOCX, PDF and ZIP", "allowed": ["zip"]}),
    (21, {"delete": True}), (28, {"overwrite": True}), (29, {"key": "inline"}),
    (32, {"owned": False}), (33, {"unmounted": False}), (40, {"build": True}),
    (101, {"authorized": False}), (103, {"download": True}), (109, {"watch": True}),
    (110, {"crawl": True}), (128, {"authorized": False}), (129, {"clone": True}),
    (130, {"consent": False}), (132, {"transcript": "open another app", "allow": ["next page"]}),
    (136, {"consent": False}), (139, {"authorized": False}), (158, {"schedule": "daily"}),
    (159, {"apply": True}),
])
def test_hardware_and_external_effects_blocked(n, body, tmp_path):
    with pytest.raises(Blocked):
        BY_ID[n].run(body, tmp_path)
    assert not list(tmp_path.iterdir())


def test_utilities_known_answers(tmp_path):
    assert _proof(1, tmp_path)["value"] == pytest.approx(10)
    assert _proof(2, tmp_path)["converted_value"] == pytest.approx(0)
    assert _proof(3, tmp_path)["converted_str"] == "112.5000"
    assert _proof(4, tmp_path, kind="stopwatch")["elapsed_seconds"] >= .03
    ics = _proof(5, tmp_path)
    assert "DTSTART:20260307T140000Z" in ics and "DTSTART:20260308T130000Z" in ics
    assert _proof(6, tmp_path)["America/New_York"] == "2026-03-08T03:00:00-04:00"
    assert _proof(11, tmp_path)["seconds"] == 172800
    assert _proof(12, tmp_path)["output"] == "11111111"
    snippets = _proof(13, tmp_path)
    assert snippets["newest_first"] == ["Two", "One"] and snippets["omitted"] == 1 and "Skip" not in str(snippets)


def test_password_kept_out_of_metadata(tmp_path):
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    material = secrets.token_bytes(32)
    body = {"kind": "password", "privacy": "encrypted", "length": 25, "key_file": write(tmp_path, "key.key", material)}
    result = BY_ID[7].run(body, tmp_path)
    assert BY_ID[7].verify(body, result, tmp_path)
    encrypted = (tmp_path / "password.enc").read_bytes()
    value = AESGCM(material).decrypt(encrypted[:12], encrypted[12:], b"password.enc")
    assert len(value) == 25 and value.decode() not in json.dumps(result)
    assert result["files"] == ["password.enc"]


@pytest.mark.parametrize("payload", ["Hello", "こんにちは", "长"*9, "café"*10, "x"*78])
def test_qr_roundtrip_unicode_versions_and_damage(payload, tmp_path):
    from PIL import Image
    tool = BY_ID[10]
    generated = tool.run({"payload": payload}, tmp_path)
    assert tool.verify({"payload": payload}, generated, tmp_path)
    assert _proof(10, tmp_path, {"source": "qr.png"}) == payload
    with Image.open(tmp_path / "qr.png") as img:
        img.putpixel((5, 5), 0)
        img.save(tmp_path / "damaged.png")
    with pytest.raises(ValueError):
        tool.run({"source": "damaged.png"}, tmp_path)


def test_transcode_and_bad_input(tmp_path):
    input_file = write(tmp_path, "text.txt", "Hôtel")
    data = {"kind": "text", "source": input_file, "from": "utf-8", "to": "utf-16"}
    result = BY_ID[12].run(data, tmp_path)
    assert BY_ID[12].verify(data, result, tmp_path)
    assert (tmp_path / "converted.txt").read_text("utf-16") == "Hôtel"
    with pytest.raises(ValueError):
        BY_ID[12].run({**data, "to": "ascii"}, tmp_path)


def test_macro_cancel_and_workflow_preview(tmp_path):
    row = _proof(17, tmp_path, cancel_at=1)
    assert row["applied"] == 1 and row["cancelled"]
    assert read(tmp_path, "edited.txt") == read(tmp_path, "input.txt")
    draft = _proof(20, tmp_path, {"source": "input.txt", "goal": "Prepare a Word and PDF archive", "title": "Test",
                                  "allowed": ["docx", "pdf", "zip"], "dry_run": True})
    assert draft["dry_run"] and not (tmp_path / "document.zip").exists()


def test_late_target_collision_rolls_back(tmp_path):
    data = BY_ID[20].example(tmp_path)
    write(tmp_path, "document.zip", b"preserve")
    before = _snapshot(tmp_path)
    with pytest.raises(ValueError):
        BY_ID[20].run(data, tmp_path)
    assert _snapshot(tmp_path) == before


@pytest.mark.parametrize("member", ["../elsewhere.txt", "/outside.txt", "folder\\outside.txt", "C:/file.txt",
                                    "file.txt:stream", ".hidden/key.txt", "batch.cmd", "dir/../bad.txt"])
def test_zip_rejects_bad_paths(member, tmp_path):
    with ZipFile(tmp_path / "input.zip", "w") as z:
        z.writestr("keep.txt", b"unchanged")
        z.writestr(member, b"bad")
    if "\\" in member:
        # zipfile's Windows writer normalizes the slash. Restore the raw foreign
        # member name in both headers so the parser actually sees a backslash.
        archive = tmp_path / "input.zip"
        archive.write_bytes(archive.read_bytes().replace(member.replace("\\", "/").encode(), member.encode()))
    with pytest.raises(ValueError):
        BY_ID[23].run({"archive": "input.zip", "operation": "extract"}, tmp_path)
    assert not (tmp_path / "extracted").exists()


def test_zip_rejects_links_and_file_prefixes(tmp_path):
    entry = ZipInfo("link.txt")
    entry.create_system = 3
    entry.external_attr = (stat.S_IFLNK | 0o777) << 16
    for name, members in [("a.zip", [entry]), ("b.zip", ["A.txt", "a.txt"]), ("c.zip", ["name.txt", "name.txt/file.txt"])]:
        with ZipFile(tmp_path / name, "w") as z:
            for member in members:
                z.writestr(member, b"data")
        with pytest.raises(ValueError):
            BY_ID[23].run({"archive": name, "operation": "extract"}, tmp_path)


def test_zip_round_trip_and_digest_known_answer(tmp_path):
    write(tmp_path, "abc.txt", b"abc")
    hashed = _proof(24, tmp_path, {"source": "abc.txt", "algorithm": "sha256"})
    assert hashed["digest"] == "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"
    BY_ID[23].run({"operation": "compress", "files": ["abc.txt"]}, tmp_path)
    restored = _proof(23, tmp_path, {"operation": "extract", "archive": "archive.zip"})
    assert restored["hashes"]["abc.txt"] == hashed["digest"] and read(tmp_path, "extracted/abc.txt") == "abc"


def test_no_conflict_overwrite(tmp_path):
    result = _proof(28, tmp_path)
    assert result["conflicts"] == ["conflict.txt"]
    assert not (tmp_path / "merged-left/conflict.txt").exists()
    assert read(tmp_path, "a/conflict.txt") == "Version A" and read(tmp_path, "b/conflict.txt") == "Version B"


def test_reclamation_and_similarity(tmp_path):
    info = _proof(39, tmp_path)
    assert info["review"][0]["keep"] == "report.txt" and info["logical_bytes"] == len(read(tmp_path, "copy.txt"))
    assert len(_proof(36, tmp_path)["pairs"]) == 1
    assert _proof(33, tmp_path)["matches"][0]["offset"] == 68


def test_read_only_link_and_renamed_copy(tmp_path):
    write(tmp_path, "file.txt", "old")
    try:
        os.link(tmp_path / "file.txt", tmp_path / "linked.txt")
    except OSError:
        pytest.skip("No hard link support")
    with pytest.raises(ValueError):
        BY_ID[21].run({"source": "linked.txt", "destination": "new.txt"}, tmp_path)


def test_reader_sanitizes_and_enforces_declared_origin(tmp_path):
    data = BY_ID[101].example(tmp_path)
    with pytest.raises(Blocked):
        BY_ID[101].run({**data, "origins": ["https://unrelated.invalid"]}, tmp_path)
    info = _proof(101, tmp_path, data)
    doc = read(tmp_path, "reader.html")
    assert info["assets_omitted"] == 1 and "discardThis" not in doc and "<script" not in doc
    assert "default-src 'none'" in doc and "The garden is near a pond." in doc


def test_capture_redirect_and_checksum(tmp_path):
    data = BY_ID[103].example(tmp_path)
    data["manifest"]["redirects"].append("https://elsewhere.invalid/file.csv")
    with pytest.raises(Blocked):
        BY_ID[103].run(data, tmp_path)
    data["manifest"]["redirects"].pop()
    (tmp_path / data["source"]).write_text("other", encoding="utf-8")
    with pytest.raises(ValueError):
        BY_ID[103].run(data, tmp_path)


def test_rss_no_entities_once_and_age(tmp_path):
    data = BY_ID[109].example(tmp_path)
    xml = write(tmp_path, "bad.xml", '<!DOCTYPE rss [<!ENTITY title "Rejected">]><rss version="2.0"/>')
    with pytest.raises(ValueError):
        BY_ID[109].run({**data, "source": xml}, tmp_path)
    first = _proof(109, tmp_path, data)
    assert len(first["new"]) == 1 and first["new"][0]["age_seconds"] == 14*3600
    second = tmp_path / "second"
    second.mkdir()
    assert not _proof(109, second, seen=first["seen"])["new"]


def test_tables_missing_fields_and_comparison(tmp_path):
    data = BY_ID[115].example(tmp_path)
    facts = _proof(115, tmp_path, data)
    assert facts["missing"]["Material"] == ["r1", "r2"]
    assert facts["differing_values"] == ["Color"]
    compare = _proof(119, tmp_path, data, question="Which colors?")
    assert compare["unresolved"] == ["Color"] and compare["distinct_declared_primary_groups"] == 1
    page = data["pages"][0]
    table = _proof(108, tmp_path, data, pages=[page], table_index=0, schema=["Map", "Zone"])
    assert table["rows"] == [{"Map": "Garden", "Zone": "A"}]


def test_update_library_retracts_dependents_and_rejects_stale_digest(tmp_path):
    data = BY_ID[120].example(tmp_path)
    data["pages"].append({**data["pages"][0], "id": "duplicate"})
    first = _proof(120, tmp_path, data, retract=[])
    assert first["duplicates"] == {"duplicate": "r1"} and len(first["records"]) == 2
    file = "ledger-000001.json"
    patch = {**data, "pages": [], "previous": file, "previous_sha256": digest(tmp_path / file), "retract": ["duplicate"]}
    next_version = _proof(120, tmp_path, patch)
    assert [r["status"] for r in next_version["records"]] == ["retracted", "affected"]
    assert next_version["duplicates"] == first["duplicates"]
    with pytest.raises(ValueError):
        BY_ID[120].run({**patch, "previous_sha256": "0"*64}, tmp_path)


def test_classroom_known_answers(tmp_path):
    assert _proof(122, tmp_path)["cards"][0]["schedule"]["due"] == "2026-10-02"
    assert _proof(123, tmp_path)["edits"] == 1
    assert _proof(125, tmp_path)["real_roots"] == [-3, 3]
    assert _proof(126, tmp_path)["area"] == pytest.approx(6)
    assert not _proof(127, tmp_path, submission="x+1")["correct"]
    assert _proof(131, tmp_path)["contrast"] == 21
    assert _proof(132, tmp_path)["page"] == 2
    assert _proof(137, tmp_path, steps=[{"a": 2, "b": 1, "c": 3}, {"a": 2, "b": 0, "c": 4}])["first_error"] == 2
    assert [row["topic"] for row in _proof(138, tmp_path)["plan"]] == ["add", "multiply"]


def test_relational_constraints_and_rollback(tmp_path):
    data = BY_ID[142].example(tmp_path)
    data["tables"][1]["rows"][0]["item"] = 900
    db = sqlite3.connect(":memory:")
    try:
        with pytest.raises(sqlite3.IntegrityError):
            _build(db, data["tables"])
        assert not db.in_transaction
        assert not db.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
    finally:
        db.close()
    with pytest.raises(ValueError):
        BY_ID[142].run(data, tmp_path)
    assert not list(tmp_path.iterdir())


def test_read_only_queries_and_expected_filters(tmp_path):
    assert _proof(141, tmp_path)["rows"][0]["units"] == 10
    assert _proof(143, tmp_path)["rows"] == [["Paint", 3], ["Paper", 8]]
    assert _proof(144, tmp_path)["invalid_rows"] == [{"row": 1202, "error": "type", "fields": ["units"]}]
    assert _proof(145, tmp_path)["valid"] == 3
    assert _proof(156, tmp_path)["rows"] == [["East", 11], ["West", 10]]


def test_numeric_outputs_and_metrics(tmp_path):
    assert _proof(147, tmp_path)["sample_sd"] == pytest.approx(2.5**.5)
    assert _proof(149, tmp_path)["grand_total"] == 21
    assert _proof(150, tmp_path)["slope"] == 2
    assert _proof(151, tmp_path)["rolling_mae"] == 0
    clusters = _proof(152, tmp_path)
    assert clusters["outlier_indices"] == [8] and clusters["stable_on_reverse"]
    model = _proof(153, tmp_path)
    assert model["accuracy"] == 1 and model["baseline_accuracy"] == .5
    assert _proof(154, tmp_path)["matches"][-1]["regions"] == []
    assert _proof(155, tmp_path)["bounds"] == [3, 4, 7, 8]
    assert [r["reject_null"] for r in _proof(160, tmp_path)["tests"]] == [False, True]


def test_quality_alerts_are_deduplicated(tmp_path):
    result = _proof(158, tmp_path)
    assert [r["issue"] for r in result["alerts"]] == ["range", "missing"]
    second = tmp_path / "second"
    second.mkdir()
    assert not _proof(158, second, seen=result["seen"])["alerts"]


def test_classifier_split_rejects_feature_leakage(tmp_path):
    body = BY_ID[153].example(tmp_path)
    body["rows"][1]["x"] = body["rows"][2]["x"]
    with pytest.raises(ValueError):
        BY_ID[153].run(body, tmp_path)
