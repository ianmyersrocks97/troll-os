"""Portable controls never transport a creator file, filename, schema or free-form input."""
from __future__ import annotations

from base64 import b64encode
from contextlib import closing
from copy import deepcopy
from io import BytesIO
import json

from PIL import Image
import pytest

from scaffold.capabilities.execution import execute
from scaffold.capabilities.operations import get_tool
from scaffold.capabilities.productivity_docs import _simple, _pdf
from scaffold.capabilities.productivity_xlsx import read_book
from scaffold.coordinator import circles as c
from scaffold.coordinator.circle_slots import bind_slot, clean_slot, describe_slot, from_operation, input_slot
from scaffold.coordinator.task_store import TaskStore
from scaffold.coordinator.test_circles import _do, _join, _receipt, clock
from scaffold.creative.design import ActionError


def slot(number, **options):
    return {"version": 1, "action": "circle_slot", "params": {"key": f"HIVE-{number:03d}", "options": options}}


CSV = slot(70, format="xlsx", schema_mode="preserve")
ROTATE = slot(242, rotate=-90)
RESIZE = slot(242, rotate=90, size=[80, 45])
EDGE = slot(242, long_edge=48)
WEBP = slot(243, format="webp")
PDF = slot(44, pages="all")


def attach(name, raw):
    return {"name": name, "b64": b64encode(raw).decode("ascii")}


def picture(color="green", fmt="PNG"):
    buf = BytesIO()
    Image.new("RGB", (128, 64), color).save(buf, format=fmt)
    return buf.getvalue()


@pytest.mark.parametrize("manifest", [CSV, ROTATE, RESIZE, EDGE, WEBP, PDF])
def test_real_member_data_is_bound_but_never_shared(manifest, tmp_path):
    if manifest == CSV:
        files = {"Member orders.csv": b"Product,Code\nLens,00201\n"}
    elif manifest == PDF:
        files = {}
        for name, lines in [("red.pdf", ["One", "Two"]), ("blue.pdf", ["Three"])]:
            _simple(tmp_path, name, "", lines, 1)
            files[name] = (tmp_path / name).read_bytes()
    elif manifest == WEBP:
        files = {"Dock.png": picture(), "Station.jpeg": picture("red", "JPEG")}
    else:
        files = {"New photo.png": picture()}
    for name, raw in files.items():
        (tmp_path / name).write_bytes(raw)
    fresh = [attach(name, raw) for name, raw in files.items()]
    before = deepcopy(manifest)
    job = bind_slot(manifest, fresh)
    data = job["params"]
    assert data["files"] == fresh and data["example"] is False
    assert from_operation(job) == before == clean_slot(manifest) == manifest
    public = json.dumps([manifest, describe_slot(manifest), input_slot(manifest)])
    assert all(row["name"] not in public and row["b64"] not in public for row in fresh)
    assert not any(word in public for word in ("Member", "Station", "Lens", "00201"))
    receipt = execute(get_tool(data["key"]), data["arguments"], tmp_path)
    names = list(receipt["files"])
    if manifest == CSV:
        assert read_book(tmp_path, names[0])[0]["Data!B2"] == "00201"
    elif manifest == PDF:
        assert _pdf(tmp_path, names[0]) == ["One", "Two", "Three"]
    elif manifest == WEBP:
        assert len(names) == 2
        for name in names:
            with Image.open(tmp_path / name) as image:
                assert image.format == "WEBP" and image.size == (128, 64)
    else:
        with Image.open(tmp_path / names[0]) as image:
            assert image.size == ((64, 128) if manifest == ROTATE else (80, 45) if manifest == RESIZE else (48, 24))


@pytest.mark.parametrize("bad", [
    None, [], {**CSV, "version": True}, {**CSV, "version": 2}, {**CSV, "action": "operation"},
    {**CSV, "name": "Private"}, {**CSV, "params": {**CSV["params"], "owner": "new"}},
    slot(70, format="xlsx", schema_mode="preserve", schema={"customer": "text"}),
    slot(70, format="json", schema_mode="preserve"), slot(44, pages=[1]),
    slot(44, pages="all", parts=[]), slot(242), slot(242, rotate=False), slot(242, rotate=45),
    slot(242, size=[16, 4097]), slot(242, size=[16, 16], long_edge=16), slot(242, crop=[0, 0, 20, 20]),
    slot(242, long_edge=True), slot(242, rotate=0), slot(243, format="svg"), slot(243, format="jpg"),
    slot(243, format="jpeg", tags={}), slot(244, contrast=1), slot(585, query="hello"),
])
def test_closed_manifest_only(bad):
    with pytest.raises(ActionError):
        clean_slot(bad)
    with pytest.raises(ActionError):
        bind_slot(bad, [attach("x.png", b"x")])
    assert from_operation(bad) is None


@pytest.mark.parametrize(("manifest", "names"), [
    (CSV, []), (CSV, ["owner.csv", "other.csv"]), (CSV, ["x.json"]), (CSV, ["private.csv.exe"]),
    (CSV, ["../x.csv"]), (CSV, ["nul.csv"]), (CSV, [r"C:\my.csv"]), (CSV, ["one.csv:data"]),
    (WEBP, ["x.jpg", "X.JPG"]), (WEBP, ["x.tiff"]), (WEBP, [f"{i}.jpg" for i in range(13)]),
    (ROTATE, ["x.jpg", "y.png"]), (PDF, ["x.pdf"]), (PDF, ["x.pdf", "y.docx"]),
])
def test_picker_accepts_only_current_basename_types(manifest, names):
    with pytest.raises(ActionError):
        bind_slot(manifest, [attach(name, b"member") for name in names])


def test_operation_is_never_inferred_by_filename_or_untrusted_data():
    attached = [attach("one.csv", b"value\n2")]
    before = bind_slot(CSV, attached)
    for patch in [{"extra": {}}, {"files": []}, {"example": True}, {"example": 0},
                  {"files": [{"name": "one.csv", "b64": "!"}]}, {"files": [{"name": "other.csv", "b64": "YQ=="}]}]:
        assert from_operation({**before, "params": {**before["params"], **patch}}) is None
    for patch in [{"source": "other.csv"}, {"notes": "Private"}, {"shell": False}, {"publish": True}]:
        job = deepcopy(before)
        job["params"]["arguments"].update(patch)
        assert from_operation(job) is None
    pdf = bind_slot(PDF, [attach("left.pdf", b"left"), attach("right.pdf", b"right")])
    pdf["params"]["arguments"]["parts"][0]["pages"] = [1]
    assert from_operation(pdf) is None
    with pytest.raises(ActionError):
        bind_slot(CSV, [{"name": "x.csv", "b64": "eA==", "callback": "file"}])


def _slot_receipt(tasks, pid, manifest=CSV, *, ticket=None):
    row = _receipt(tasks, pid, recipe=None, ticket=ticket)
    row.pop("recipe")
    row.update(circle_recipe=manifest, summary={"engine": manifest["params"]["key"]})
    tasks.store.set("task/" + row["id"], row)
    return row


def test_slot_needs_a_sealed_original_receipt_and_member_grant(tmp_path, clock):
    with closing(TaskStore(tmp_path)) as tasks:
        cid = _do(tasks, "origin", "create", name="Supplies")["circle_id"]
        for edits in ({"recipe": CSV}, {"summary": {"engine": "HIVE-243"}},
                      {"circle_recipe": {**CSV, "filename": "private.csv"}}, {"circle_use_id": "reused"}):
            invalid = _slot_receipt(tasks, "origin")
            invalid.update(edits)
            tasks.store.set("task/" + invalid["id"], invalid)
            with pytest.raises(ValueError):
                _do(tasks, "origin", "share", circle_id=cid, task_id=invalid["id"])
        good = _slot_receipt(tasks, "origin")
        assert c.view(tasks.for_intents("origin"), "origin")["shareable"] == [
            {"task_id": good["id"], "label": describe_slot(CSV), "input_slot": input_slot(CSV)}]
        iid = _do(tasks, "origin", "share", circle_id=cid, task_id=good["id"])["item_id"]
        _join(tasks, cid, "recipient")
        view = c.view(tasks.for_intents("recipient"), "recipient")
        assert view["items"][0]["input_slot"] == {"min": 1, "max": 1, "accept": ".csv"}
        assert all(string not in json.dumps(view) for string in ("private.png", "/home", good["id"], '"origin"'))
        request = {"circle_id": cid, "item_id": iid}
        prepared = _do(tasks, "recipient", "prepare", **request)
        assert prepared["recipe"] == CSV
        uid = prepared["use_id"]
        job = bind_slot(CSV, [attach("member.csv", b"A,B\n2,3\n")])
        for who, recipe in (("origin", job), ("recipient", CSV),
                            ("recipient", bind_slot(WEBP, [attach("drawing.png", picture())]))):
            with pytest.raises(ValueError):
                c.verify_circle_use(tasks, who, uid, recipe)
        c.verify_circle_use(tasks, "recipient", uid, job)
        clock[0] += c.MIN_USE_MS
        tasks.store.db.execute("BEGIN IMMEDIATE")
        with tasks.store.db:
            completed = _slot_receipt(tasks, "recipient", ticket=uid)
            c.finish_circle_use(tasks, "recipient", completed)
        with pytest.raises(ValueError):
            c.verify_circle_use(tasks, "recipient", uid, job)
        assert not c.view(tasks, "recipient")["shareable"]
        with pytest.raises(ValueError):
            _do(tasks, "recipient", "share", task_id=completed["id"], circle_id=cid)
        assert "member.csv" not in json.dumps(tasks.store.get(c.KEY))
        again = _do(tasks, "recipient", "prepare", **request)["use_id"]
        _do(tasks, "origin", "unshare", **request)
        with pytest.raises(ValueError):
            c.verify_circle_use(tasks, "recipient", again, job)
