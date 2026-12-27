"""Physical interfaces stay unopened. Every reading is a synthetic selected snapshot."""
from __future__ import annotations

import base64
import json

import pytest

from .devices import TOOLS
from .devices_language import parse
from .execution import execute
from .knowledge_language_data import _CAMERA, _DEVICES, _SIMULATED
from .office_tools_utilities import image
from .productivity_base import digest, load, report

ITEMS = {t.number: t for t in TOOLS}
REQUESTS = {
    461: "Check temperature and humidity for s1, s2 every 60 seconds as of 2026-04-01T10:03:00Z",
    462: "Simulate lamp a at 40 percent",
    463: "Check the simulated schedule for virtual plug p1",
    464: "Check meter m1 readings every 60 seconds with calibration 1",
    465: "Find celsius crossings above 20 for s1, s2 every 60 seconds as of 2026-04-01T10:03:00Z",
    466: "Review the alarm test events in this JSON",
    467: "Review these masked frames",
    468: "Detect colored markers in these frames",
    469: "Find scene changes in these frames",
    470: "Read the EAN-13 barcode in this PNG",
    471: "Test status and byte echo 27 on virtual serial device v1",
    472: "Check this Arduino HEX image for 1024 bytes with SHA-256 {digest}",
    473: "Simulate a robot route on this grid",
    474: "Map this simulated room from the recorded steps",
    475: "Simulate the robot arm poses in this JSON",
    476: 'Test the virtual lamp request "Set the desk lamp to 35 percent." for a, b',
    477: "Build a snapshot dashboard from these readings and frames",
    478: "Combine the sensor observations with these weights",
    479: "Test the virtual robot route with a pause after 3 steps",
    480: "Simulate cross-brand lamps a, b at 40 percent",
}


def make_case(n, root):
    values = ITEMS[n].example(root)
    names, images = [], []
    words = REQUESTS[n].format(digest=values.get("sha256"))
    words += ", I approve this " + ("local simulation" if n in _SIMULATED else "offline snapshot")
    if n in _CAMERA:
        words += ", I have permission to use these non-sensitive images"
    if n == 470:
        words += ", I have permission to use this non-sensitive image"
        names = [values["source"]]
    if n == 472:
        names = [values["image"]]
    if n in _DEVICES:
        columns, refs, _ = _DEVICES[n]
        if columns:
            body = {k: values[k] for k in columns.split()}
            if n in _CAMERA:
                images = [row["file"] for row in body["frames"]]
                body["frames"] = [{"id": row["id"], "at": row["at"]} for row in body["frames"]]
            names.append(report(root, "snapshot", body))
        names.extend(values[name] for name in refs.split())
    return words, names + images


def check_task(n, words, names, root, *, check_route=False):
    choice = parse(words, names)
    assert choice and choice[0] == n, n
    if check_route:
        from scaffold.coordinator.operation_intent import prepare
        files = [{"name": name, "b64": base64.b64encode((root/name).read_bytes()).decode()} for name in names]
        operation = prepare("TEE, " + words, {"input_files": files} if names else {})
        assert operation["action"] == "operation"
        assert operation["params"] == {"key": f"HIVE-{n:03d}", "arguments": choice[1], "files": files, "example": False}
    before = {name: digest(root/name) for name in names}
    assert set(before) == {f.name for f in root.iterdir()}
    receipt = execute(ITEMS[n], choice[1], root)
    assert receipt["scope"] == "bounded" and receipt["limits"]
    assert all(digest(root/name) == value for name, value in before.items())
    r = load(root, f"device-{n}.json")
    checks = {
        461: lambda: not r["polled"] and [item["stale"] for item in r["sensors"]] == [False, True],
        462: lambda: r["receipts"][0]["after"] == 40 and not r["hardware_changed"],
        463: lambda: r["exceeds_declared_limit"] and r["peak_simulated_load"] == 70 and not r["scheduled"],
        464: lambda: r["known_delta_wh"] == pytest.approx(120) and len(r["gaps"]) == 1,
        465: lambda: len(r["threshold_events"]) == 1 and not r["delivered"],
        466: lambda: not r["live_relay"] and not r["safety_monitoring"] and len(r["test_log"]) == 2,
        467: lambda: image(root, "masked-review.png").getpixel((201, 116)) == (0, 0, 0) and not r["live"],
        468: lambda: r["metrics"] == {"hits": 3, "precision": 1, "recall": 1}
                     and {row["class"] for row in r["detections"]} == {"red_marker"},
        469: lambda: [row["changed"] for row in r["comparisons"]] == [False, True],
        470: lambda: r["digits"] == "1234567890128" and r["confirmed_lines"] == 9,
        471: lambda: r["replies"][1]["payload"] == {"value": 27} and not r["hardware_connected"],
        472: lambda: r["image_sha256"] == before["sample.hex"] and not r["flashed"],
        473: lambda: r["steps"] == 9 and r["path"][-1] == [5, 4],
        474: lambda: r["mean_pre_correction_error_cells"] == 1,
        475: lambda: r["status"] == "stopped" and len(r["poses"]) == 1 and not r["hardware_changed"],
        476: lambda: r["receipts"][0]["after"] == 35 and not r["hardware_changed"],
        477: lambda: len(r["sensors"]) == 2 and not r["camera"]["live"] and (root/"dashboard.html").is_file(),
        478: lambda: r["rmse"] == pytest.approx(0) and r["estimates"][2]["estimate"] is None,
        479: lambda: r["stop_trace"] == r["path"][:4] and not r["deployment_allowed"],
        480: lambda: [v["after"] for v in r["receipts"]] == [40, 40] and not r["hardware_changed"],
    }
    assert checks[n](), n
    return receipt


@pytest.mark.parametrize("n", sorted(ITEMS))
def test_selected_device_request(n, tmp_path):
    words, names = make_case(n, tmp_path)
    prefix = words.split(", I approve")[0]
    assert parse(prefix, names) is None
    assert parse(prefix + ', "I approve this offline snapshot"', names) is None
    assert parse(words + " and connect to my device", names) is None
    if n in _CAMERA or n == 470:
        assert parse(words.split(", I have permission")[0], names) is None
        assert parse(words.replace("non-sensitive", "sensitive"), names) is None
    check_task(n, words, names, tmp_path)


@pytest.mark.parametrize("extra", [
    {"port": 80}, {"approved": True}, {"url": "https://example.invalid"},
    {"capture_consent": True}, {"gps": [1, 1]}, {"file": "outside.png"}, {"password": "not-a-secret"},
])
def test_snapshot_cannot_enable_devices_or_approve_itself(extra, tmp_path):
    words, names = make_case(467, tmp_path)
    data = load(tmp_path, names[0])
    data["frames"][0].update(extra)
    (tmp_path/names[0]).write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(ValueError):
        ITEMS[467].run(parse(words, names)[1], tmp_path)
    assert not (tmp_path/"masked-review.png").exists()


def test_rejects_unselected_images_and_simulation_mismatch(tmp_path):
    words, names = make_case(467, tmp_path)
    assert parse(words, names[1:]) is None
    assert parse(words, names[:1]) is None
    assert parse(words, [*names, names[-1]]) is None
    assert parse(words, names[:-1] + ["../other.png"]) is None
    assert parse(words.replace("offline snapshot", "local simulation"), names) is None
    with pytest.raises(ValueError):
        ITEMS[467].run(parse(words, names[:-1])[1], tmp_path)
    assert parse("Start the live relay", []) is None
    assert parse("Flash a connected board, I approve this local simulation", ["test.hex"]) is None


def test_selected_meter_is_the_only_source(tmp_path):
    words, names = make_case(464, tmp_path)
    rows = load(tmp_path, names[0])
    rows[-1]["reading"] = 1200
    (tmp_path/names[0]).write_text(json.dumps(rows), encoding="utf-8")
    data = parse(words, names)[1]
    execute(ITEMS[464], data, tmp_path)
    assert load(tmp_path, "device-464.json")["known_delta_wh"] == pytest.approx(200)
