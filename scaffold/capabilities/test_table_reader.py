"""HIVE-717 with a hand-made model: every state of the kept model, the grid, the words and the check."""
import base64
import hashlib
import io
import json
import zipfile

import numpy as np
from PIL import Image, ImageDraw, ImageFont
import pytest

from scaffold.adapters_factory import catalog_registry as registry
from scaffold.capabilities import local_ocr, table_reader as reader
from scaffold.capabilities.core import Blocked
from scaffold.capabilities.execution import CheckFailed, check_outputs, execute
from scaffold.capabilities.operations import OPERATIONS, get_tool, unavailable
from scaffold.capabilities.structure_language import REQUESTS, parse
from scaffold.capabilities.test_catalog_supplement import test_supplement_joins_and_only_built_rows_are_ready as catalog_is_consistent
from scaffold.coordinator.operation_intent import prepare
from scaffold.coordinator.test_intent_jobs import USER, client  # noqa: F401
from scaffold.coordinator.test_operation_intent import job
from scaffold.creative.design import ActionError
from scaffold.scout import connected, scout
from scaffold.scout.test_scout import REV, desk, do, labels, node, onnx, punctuator, site  # noqa: F401

HANDSFREE_LEVEL = "H1"
KINDS = ["table", "table column", "table row", "table column header", "table projected row header", "table spanning cell"]
TOOL = get_tool("HIVE-717")
SIZE = 400, 200      # four columns of 100, four rows of 50; the header joins the last three columns
GRID = [("table", 0, 0, 400, 200), ("table column header", 0, 0, 400, 50), ("table spanning cell", 100, 0, 400, 50),
        *[("table row", 0, 50 * r, 400, 50 * r + 50) for r in range(4)],
        *[("table column", 100 * c, 0, 100 * c + 100, 200) for c in range(4)]]


def model(found=GRID):
    w, h = SIZE
    scores = np.full((1, len(found), len(KINDS) + 1), -9.0)
    for i, (kind, *_) in enumerate(found):
        scores[0, i, KINDS.index(kind)] = 9
    boxes = [[(a + c) / 2 / w, (b + d) / 2 / h, (c - a) / w, (d - b) / h] for _, a, b, c, d in found]
    return {"model.onnx": onnx([node("Identity", ["l"], "logits"), node("Identity", ["b"], "pred_boxes")],
                               {"l": scores, "b": [boxes]}, [("pixel_values", 1, 4)], [("logits", 3), ("pred_boxes", 3)]),
            "config.json": labels(*KINDS)}


def keep(desk, files, need="HIVE-717", title="Rebuild table structure", check="structure"):  # noqa: F811
    """As if it just passed its trial; keeping it is the Scout's real step."""
    entry = {"need": need, "title": title, "check": check, "repo": "maker/grid", "revision": REV, "licence": "MIT",
             "files": [{"name": n, "bytes": len(raw), "hash": "sha256:" + hashlib.sha256(raw).hexdigest()} for n, raw in files.items()],
             "bytes": sum(map(len, files.values()))}
    place = desk._place("quarantine", entry)
    for name, raw in files.items():
        (place / name).parent.mkdir(parents=True, exist_ok=True)
        (place / name).write_bytes(raw)
    desk._write("trial", **entry, passed=True, why="ok", runs=[], against=None)
    return do(desk, "keep it")


@pytest.fixture
def served(desk, monkeypatch):  # noqa: F811
    monkeypatch.setattr(connected, "_desk", desk)
    return desk


def picture(path, blank=((2, 1),)):
    page = Image.new("RGB", SIZE, "white")
    pen, font = ImageDraw.Draw(page), ImageFont.load_default(20)
    for r in range(4):
        for c in range(4):
            if r == 0 and c > 1:
                continue
            pen.rectangle((100 * c, 50 * r, 399 if r == 0 and c == 1 else min(100 * c + 100, 399), min(50 * r + 50, 199)), outline="black", width=2)
            if (r, c) not in blank:
                pen.text((100 * c + 14, 50 * r + 13), ("Fruit" if c == 0 else "Sales") if r == 0 else str(100 * r + 11 * c), fill="black", font=font)
    page.save(path)
    return path.name


@pytest.fixture
def folder(tmp_path):
    made = tmp_path / "job"
    made.mkdir()
    picture(made / "table.png")
    return made


def gaps(desk):  # noqa: F811
    return "Rebuild table structure" in [n["title"] for n in desk.status()["needs"]]


def refused(folder, why, data=None):
    """The same plain reason when it is planned, shown and run, and nothing is made."""
    before = sorted(folder.iterdir())
    assert "needs an AI model kept by the Model Scout" in unavailable(TOOL) and why in unavailable(TOOL)
    entry = registry.get_catalog_entry("HIVE-717")
    assert entry["availability"] == "blocked" and entry["blocked_reason"] == unavailable(TOOL)
    files = [{"name": "table.png", "b64": "WA=="}]
    with pytest.raises(ActionError, match="needs an AI model kept"):
        prepare(REQUESTS["HIVE-717"][0], {"input_files": files})
    with pytest.raises(Blocked) as error:
        execute(TOOL, data or {"image": "table.png"}, folder)
    assert why in str(error.value) and sorted(folder.iterdir()) == before
    catalog_is_consistent()


def test_without_a_kept_model_it_says_so_and_does_nothing(served, folder, monkeypatch):
    monkeypatch.setattr(scout, "_child", lambda *a, **k: pytest.fail("a process was started"))
    refused(folder, "None is in use")
    assert gaps(served)
    monkeypatch.setattr(connected, "_desk", None)
    refused(folder, "not running here")


def test_ready_while_kept_and_a_gap_again_after_removal(served, folder, site):  # noqa: F811
    said = keep(served, model())
    assert "It is connected" in said and "NOT READY" not in said
    assert unavailable(TOOL) is None and not gaps(served)
    assert served.status()["in_use"][0]["use"] == "Connected: this ability uses it."
    assert registry.get_catalog_entry("HIVE-717")["availability"] == "check_on_run"
    catalog_is_consistent()
    do(served, "look for new models")
    assert "HIVE-717" not in [n["id"] for n in served.findings()["needs"]] and not gaps(served)
    do(served, "remove that model")
    assert gaps(served)
    refused(folder, "None is in use")


def test_a_kept_model_without_a_connection_says_not_connected(served, monkeypatch):
    # Punctuation now ships connected. Exercise the unconnected state explicitly.
    monkeypatch.setattr(connected, "CONNECTED", connected.CONNECTED - {"HIVE-664"})
    said = keep(served, punctuator(), "HIVE-664", "Restore punctuation", "punctuation")
    assert "does not use it yet" in said and "NOT READY" in said and "connected:" not in said
    assert "not connected" in served.status()["in_use"][0]["use"]
    assert len(served.status()["needs"]) >= 13                          # both are still gaps
    assert connected.missing("HIVE-664") is None and unavailable(TOOL)


def test_a_damaged_file_is_never_opened(served, folder, monkeypatch):
    keep(served, model())
    path = served._place("models", served.in_use("HIVE-717")) / "model.onnx"
    path.write_bytes(path.read_bytes()[:-1] + b"!")
    monkeypatch.setattr(scout, "_child", lambda *a, **k: pytest.fail("a process was started"))
    refused(folder, "missing or changed")
    assert gaps(served) and "missing or changed" in served.status()["in_use"][0]["use"]
    monkeypatch.setattr(served, "unusable", lambda need: None)     # changed between the look and the run
    with pytest.raises(Blocked, match="do not match their published hashes"):
        execute(TOOL, {"image": "table.png"}, folder)


@pytest.mark.parametrize("how", ["edited", "not a database"])
def test_a_damaged_history_means_no_model(served, folder, how):
    keep(served, model())
    if how == "edited":
        store = served._store()
        chain = store.get(scout.CHAIN)
        chain[-1]["repo"] = "maker/other"
        store.set(scout.CHAIN, chain)
        store.db.close()
    else:
        for path in (served.root / "history").glob("hive.sqlite3*"):
            path.write_bytes(b"not a database " * 400)
    refused(folder, "changed or damaged")
    assert gaps(served) and "changed or damaged" in served.status()["problem"]


def test_the_table_comes_back_with_its_joined_header_blank_and_words(served, folder):
    keep(served, model())
    before = {p: p.read_bytes() for p in served.root.rglob("*") if p.is_file()}
    receipt = execute(TOOL, {"image": "table.png"}, folder)
    assert set(receipt["files"]) == {"table.html", "table-boxes.json"}
    out = json.loads((folder / "table-boxes.json").read_text("utf-8"))
    assert (out["rows"], out["columns"], out["header_rows"], len(out["cells"])) == (4, 4, 1, 14)
    cells = {(c["row"], c["column"]): c for c in out["cells"]}
    assert (cells[0, 1]["rows"], cells[0, 1]["columns"], cells[0, 1]["box"]) == (1, 3, [100, 0, 400, 50])
    assert cells[2, 1]["text"] == ""                                                    # blank stays blank
    assert out["model"] == {"repo": "maker/grid", "revision": REV}
    page = (folder / "table.html").read_text("utf-8")
    assert '<th colspan="3"' in page and "<script" not in page
    try:
        local_ocr._check(local_ocr._EXECUTABLE, local_ocr._BIN_SHA)
    except Blocked:
        assert all(not c["text"] for c in out["cells"]) and "could not be read" in out["text"]
    else:
        assert cells[0, 0]["text"] == "Fruit" and cells[0, 1]["text"] == "Sales" and cells[3, 3]["text"] == "333"
    # Nothing is left or changed outside the two files.
    assert {p.name for p in folder.iterdir()} == {"table.png", "table.html", "table-boxes.json"}
    assert {p: p.read_bytes() for p in served.root.rglob("*") if p.is_file()} == before


def test_it_runs_only_in_the_scouts_sealed_offline_process(served, folder, monkeypatch):
    keep(served, model())
    real, seen = scout._child, []
    monkeypatch.setattr(scout, "_child", lambda module, where, *a, **k: seen.append((module, where, k)) or real(module, where, *a, **k))
    monkeypatch.setattr("socket.socket", lambda *a, **k: pytest.fail("network"))
    execute(TOOL, {"image": "table.png"}, folder)
    [(module, where, options)] = seen
    assert module == "scaffold.scout.runner" and options["offline"] is True and folder in where.parents and not where.exists()


@pytest.mark.parametrize("name,raw", [("table.png", b"these are words"), ("table.jpg", b"\x89PNG\r\n\x1a\n broken"), ("table.txt", b"x"), ("table.png", b"GIF89a")])
def test_not_a_picture_is_refused(served, tmp_path, monkeypatch, name, raw):
    keep(served, model())
    monkeypatch.setattr(scout, "_child", lambda *a, **k: pytest.fail("a process was started"))
    (tmp_path / "job").mkdir()
    (tmp_path / "job" / name).write_bytes(raw)
    with pytest.raises(ValueError):
        execute(TOOL, {"image": name}, tmp_path / "job")
    assert [p.name for p in (tmp_path / "job").iterdir()] == [name]


def test_stop_during_the_run_leaves_nothing(served, folder, monkeypatch):
    keep(served, model())
    real, started = scout._child, []
    monkeypatch.setattr(scout, "_child", lambda *a, **k: started.append(1) or real(*a, **k))
    asked = []

    def stop():
        asked.append(bool(started))
        return asked.count(True) > 2          # the model's process is already running
    with pytest.raises(InterruptedError):
        execute(TOOL, {"image": "table.png"}, folder, check=stop)
    assert started and [p.name for p in folder.iterdir()] == ["table.png"]
    assert served.lock.acquire(blocking=False)
    served.lock.release()
    execute(TOOL, {"image": "table.png"}, folder)


def said(found):
    return [{"label": kind, "score": .99 - i / 1000, "box": box} for i, (kind, *box) in enumerate(found)]


@pytest.mark.parametrize("found,why", [
    ([], "does not see a table"),
    ([p for p in GRID if p[0] != "table"], "does not see a table"),
    ([p for p in GRID if p[0] != "table column"], "columns: 0"),
    ([p for p in GRID if p[0] != "table row"] + [("table row", 0, 0, 400, 50)], "rows: 1"),
    ([("table", 0, 0, 100, 200), ("table", 200, 0, 400, 200)] + GRID[3:], "more than one"),
    (GRID + [("table row", 0, 190, 90, 200)], "do not cross"),
    ([("table", 0, 0, float("nan"), 200)] + GRID[1:], "not numbers"),
])
def test_boxes_that_are_not_one_table_are_refused(found, why):
    with pytest.raises(Blocked, match="nothing was made. .*" + why):
        reader.build(said(found), *SIZE)


def test_a_picture_without_a_table_is_refused_by_the_whole_ability(served, folder):
    keep(served, model([("table row", 0, 0, 400, 50)]))
    with pytest.raises(Blocked, match="does not see a table"):
        execute(TOOL, {"image": "table.png"}, folder)
    assert [p.name for p in folder.iterdir()] == ["table.png"]


def test_second_readings_and_clashing_joins_never_add_cells():
    extra = [("table row", 0, 52, 400, 98), ("table spanning cell", 0, 0, 200, 100), ("table column", -50, 0, 99, 200)]
    out = reader.build(said(GRID + extra), *SIZE)
    assert (out["rows"], out["columns"], len(out["cells"])) == (4, 4, 14) and "1 joined cells were left out" in out["notes"][-1]
    assert "Joined cells: 1. " in out["notes"][0] and "check these" in reader._page({**out, "text": ""})   # a wrong join is never silent
    assert reader.build(said([p for p in GRID if p[0] != "table spanning cell"]), *SIZE)["notes"] == []
    gap = reader.build(said([p for p in GRID if p != ("table row", 0, 100, 400, 150)]), *SIZE)
    assert gap["rows"] == 3 and "A row may be missing" in gap["notes"][0]


@pytest.mark.parametrize("reply", [Blocked("no reader"), "90", "20"])
def test_words_come_only_from_a_sure_reader(tmp_path, monkeypatch, reply):
    def recognize(root, png, *, boxes):
        if isinstance(reply, Blocked):
            raise reply
        width = Image.open(io.BytesIO(png)).width / SIZE[0]
        box = [round(v * width) for v in (14, 63, 30, 20)]
        head = "level page_num block_num par_num line_num word_num left top width height conf text".split()
        return "\t".join(head) + "\n" + "\t".join(map(str, [5, 1, 1, 1, 1, 1, *box, reply, "<b>100"]))
    monkeypatch.setattr(local_ocr, "recognize", recognize)
    picture(tmp_path / "t.png")
    grid = reader.build(said(GRID), *SIZE)
    note = reader.fill(grid, Image.open(tmp_path / "t.png"), tmp_path)
    cells = {(c["row"], c["column"]): c["text"] for c in grid["cells"]}
    assert cells[1, 0] == ("<b>100" if reply == "90" else None) and cells[2, 1] == "" and cells[3, 3] is None
    assert ("no reader" if isinstance(reply, Blocked) else "could not read") in note
    assert "<b>" not in reader._page({**grid, "text": note})


@pytest.mark.parametrize("break_it", [
    lambda o: o["cells"].pop(), lambda o: o["cells"][1].update(columns=2), lambda o: o["cells"][0].update(rows=2),
    lambda o: o["cells"][0].update(box=[0, 0, 150, 50]), lambda o: o["cells"][-1].update(box=[300, 150, 500, 200]),
    lambda o: o["cells"][3].update(text="made up"), lambda o: o.update(source_sha256="0" * 64),
])
def test_the_check_catches_a_wrong_result(served, folder, break_it):
    keep(served, model())
    result = TOOL.run({"image": "table.png"}, folder)
    assert check_outputs(TOOL, {"image": "table.png"}, result, folder)
    path = folder / "table-boxes.json"
    out = json.loads(path.read_text("utf-8"))
    break_it(out)
    for page in (None, reader._page(out)):           # the boxes alone, then a page that agrees with them
        path.write_text(json.dumps(out), encoding="utf-8")
        if page:
            if "made up" in page or out["source_sha256"] == "0" * 64:
                continue
            (folder / "table.html").write_text(page, encoding="utf-8")
        with pytest.raises(CheckFailed):
            check_outputs(TOOL, {"image": "table.png"}, result, folder)


def test_plain_words_through_the_coordinator(client, folder):  # noqa: F811
    words, [name] = REQUESTS["HIVE-717"]
    files = [{"name": name, "b64": base64.b64encode((folder / name).read_bytes()).decode()}]
    url = "/api/comp/intent/compose"
    reply = client.post(url, headers=USER, json={"text": words, "input_files": files})
    assert reply.status_code == 200 and reply.json()["status"] == "needs_input"
    assert reply.json()["requires_approval"] is False and "t2_proposal" not in reply.json()
    assert "needs an AI model kept by the Model Scout" in reply.json()["why_line"]
    assert "Find a model for table structure" in reply.json()["why_line"]
    desk = connected._desk                                                 # noqa: F811 - the app's own Scout
    assert desk.root == (client.state_dir / "scout").resolve()
    desk_out, desk.out = getattr(desk, "out", None), folder.parent
    keep(desk, model())
    task, content = job(client, words, input_files=files)
    assert "HIVE-717" in task["goal"]
    with zipfile.ZipFile(io.BytesIO(content)) as made:
        assert {"results/table.html", "results/table-boxes.json"} <= set(made.namelist())
    shot = [{**files[0], "name": "screenshot.png"}]
    reply = client.post(url, headers=USER, json={"text": words, "input_files": shot})
    assert reply.status_code == 400 and "permission" in reply.text
    allowed = prepare(words + ", I have permission to use this image", {"input_files": shot})
    assert allowed["params"]["arguments"] == {"image": "screenshot.png", "capture_consent": True}


@pytest.mark.parametrize("words,mine", [
    ("Rebuild the table in this picture", True), ("please rebuild table structure", True), ("Rebuild the table structure from this photo.", True),
    ("rebuild the table in this picture and send it", False), ("rebuild the shed", False), ("do not rebuild the table", False)])
def test_what_it_hears(words, mine):
    found = parse(words, ["t.jpg"])
    assert (found == (717, {"image": "t.jpg"})) is mine and (found is None) is not mine
    assert "HIVE-717" in OPERATIONS
