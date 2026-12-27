"""Native file test roots are disposable. No kiosk state, microphone, GPU or network is needed."""
from __future__ import annotations

import base64
from dataclasses import replace
import hashlib
import io
import json
import os
from pathlib import Path
import struct
import sys
from types import SimpleNamespace
import wave

import pytest

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parents[1]), str(HERE / "rootfs_overlay/usr/libexec/hexgenie")]
import kiosk_files as files
from kiosk_intent import IntentError, SessionChanged, parse_prefill
from kiosk_preview import preview
from kiosk_protocol import ProtocolError
from test_native_intent import api, job, planned, writes

PROFILE = "p_0123456789ab"
TASK = "genie-" + "a" * 32
ROUTE = "/api/comp/intent/jobs/" + TASK
COMPOSE = "/api/comp/intent/compose"


@pytest.fixture
def context(api, monkeypatch, tmp_path):
    monkeypatch.setattr(files, "_HOME", tmp_path)
    api.profile = api.profiles[0]["id"] = PROFILE
    stop = {"hardware": False, "latched": False, "profile_generation": 1, "stop_generation": 2, "control_generation": 0}
    api.replies["/api/health"] = 200, {"native_stop": stop}
    row = job("done", TASK)
    data = b"Blue petals stay."
    headers = {"Content-Type": "text/plain; charset=utf-8", "Content-Length": str(len(data)),
               "Content-Disposition": 'attachment; filename="petals.txt"'}
    output = {"id": "result", "name": "petals.txt", "type": "text/plain", "bytes": len(data),
              "sha256": hashlib.sha256(data).hexdigest()}
    row["task"].update(kind="intent", profile_id=PROFILE, outputs=[output])
    api.replies[ROUTE] = 200, row
    api.replies["/api/tasks"] = 200, {"tasks": [{"kind": "photo"}, row["task"]]}
    plan = planned()
    plan["t2_proposal"]["proposal"]["payload"]["profile_id"] = PROFILE
    api.replies[COMPOSE] = 200, plan
    ctx = SimpleNamespace(api=api, stop=stop, output=output, task=row["task"], headers=headers, data=data,
                          status=200, files=files.NativeFiles(api.client), root=tmp_path / "Downloads/HIVE" / PROFILE)

    class Connection:
        def __init__(self, path, timeout):
            assert path == files.COORD_SOCK and timeout > 0

        def request(self, method, path, body, headers):
            assert (method, path, body) == ("GET", ROUTE + "/output", None)
            assert headers == {"X-HG-Token": api.token, "Accept": "text/plain"}

        def getresponse(self):
            return SimpleNamespace(status=ctx.status, getheader=ctx.headers.get, read=lambda limit: ctx.data[:limit])

        def close(self):
            pass

    monkeypatch.setattr(files, "UnixHTTPConnection", Connection)
    ctx.result, = ctx.files.history()
    return ctx


def test_output_contract_and_kiosk_isolation(context):
    from scaffold.coordinator import intent_jobs

    assert files._TYPES == intent_jobs.TYPES
    assert files._MAX_OUTPUT == intent_jobs.MAX_OUTPUT
    from kiosk_contract import COMMITTED_URI
    from kiosk_protocol import DocumentSession

    session = DocumentSession()
    for extra in ({"input_files": []}, {"file": "petals.txt"}, {"task": TASK}, {"action": "export"}):
        with pytest.raises(ProtocolError):
            parse_prefill(json.dumps({"v": 1, "text": "", "cap": "", **extra}), session, COMMITTED_URI)


@pytest.mark.parametrize("bad", [{"name": "../bad.txt"}, {"name": "NUL.txt"}, {"name": "demo.exe"},
                                  {"name": "private/notes.txt"}, {"type": "text/html"}, {"bytes": False},
                                  {"bytes": 0}, {"bytes": 32 * 1024 * 1024 + 1}, {"sha256": "?"}, {"id": "other"}])
def test_result_names_types_and_caps_are_bound(context, bad):
    context.output.update(bad)
    assert not context.files.history()
    with pytest.raises(IntentError):
        context.files.fetch(context.result)


@pytest.mark.parametrize("bad", ["redirect", "filename", "content-type", "size", "hash", "transfer", "wrong plan",
                                 "truncated", "other profile", "stale task"])
def test_output_requires_matching_headers_metadata_and_digest(context, bad):
    c = context
    if bad == "redirect":
        c.status = 302
    if bad == "filename":
        c.headers["Content-Disposition"] = 'attachment; filename="other.txt"'
    if bad == "content-type":
        c.headers["Content-Type"] = "text/html"
    if bad == "size":
        c.headers["Content-Length"] = "2"
    if bad == "hash":
        c.data = b"A" * len(c.data)
    if bad == "transfer":
        c.headers["Transfer-Encoding"] = "chunked"
    if bad == "truncated":
        c.data = c.data[:-1]
    if bad == "wrong plan":
        c.task["plan_sha256"] = "b" * 64
    if bad == "other profile":
        c.task["profile_id"] = "different"
    if bad == "stale task":
        c.task["id"] = "genie-" + "b" * 32
    c.files.review_export(c.result)
    with pytest.raises(IntentError):
        c.files.export(c.result, "keyboard")
    assert not c.root.exists()


def test_explicit_export_is_private_no_overwrite_no_replay(context):
    c = context
    assert preview(c.files, c.result).text == c.data.decode()
    with pytest.raises(IntentError):
        c.files.review_export(replace(c.result))
    with pytest.raises(IntentError):
        c.files.export(c.result, "keyboard")
    assert c.result.digest in c.files.review_export(c.result)
    with pytest.raises(IntentError):
        c.files.export(c.result, "voice")
    assert c.files.export(c.result, "pointer").startswith("Saved ")
    path = c.root / c.result.filename
    assert path.read_bytes() == c.data
    if os.name == "posix":
        assert path.stat().st_mode & 0o777 == 0o600 and c.root.stat().st_mode & 0o777 == 0o700
    with pytest.raises(IntentError):
        c.files.export(c.result, "keyboard")
    path.write_bytes(b"keep")
    c.files.review_export(c.result)
    assert "Nothing was replaced" in c.files.export(c.result, "keyboard")
    assert path.read_bytes() == b"keep" and list(c.root.iterdir()) == [path]


def test_revoke_during_export_rolls_back_own_file_only(context, monkeypatch):
    c = context
    c.files.inputs()
    existing = c.root / "keep.txt"
    existing.write_bytes(b"prior file")
    original = os.link

    def revoke(*args, **kwargs):
        original(*args, **kwargs)
        c.stop["stop_generation"] += 1

    monkeypatch.setattr(os, "link", revoke)
    c.files.review_export(c.result)
    with pytest.raises(SessionChanged):
        c.files.export(c.result, "pointer")
    assert list(c.root.iterdir()) == [existing] and existing.read_bytes() == b"prior file"


def test_pick_requires_fresh_private_rows_and_separate_approval(context):
    c = context
    assert c.files.inputs() == ()
    path = c.root / "a photo (1).png"
    path.write_bytes(c.data)
    (c.root / ".private").write_bytes(b"not visible")
    (c.root / "empty").touch()
    (c.root / "folder").mkdir()
    item, = c.files.inputs()
    for invalid in ((replace(item),), (), (item, item), (item,) * 17):
        with pytest.raises(IntentError):
            c.files.select(invalid, "keyboard")
    with pytest.raises(IntentError):
        c.files.select((item,), "voice")
    selection = c.files.select((item,), "pointer")
    assert not writes(c.api)
    path.write_bytes(b"changed")
    with pytest.raises(IntentError):
        c.files.select((item,), "pointer")
    plan = c.api.client.plan("Convert this photo to webp", selection)
    assert item.name in plan.message and plan.review
    post, = writes(c.api)
    assert post[:2] == ("POST", COMPOSE)
    assert post[2] == {"text": "Convert this photo to webp", "data_class": "P0",
                        "input_files": [{"name": item.name, "b64": base64.b64encode(c.data).decode()}]}
    assert str(c.root) not in str(post)
    c.stop["stop_generation"] += 2
    with pytest.raises(SessionChanged):
        c.api.client.plan("Another request", selection)
    assert len(writes(c.api)) == 1


@pytest.mark.parametrize(("name", "alias"), [
    ("Screen Grab #99.png", "screenshot-1.png"),
    ("SCREEN__capture #3.JPG", "screenshot-1.JPG"),
    ("Window.-Capture #2.jpg", "screenshot-1.jpg"),
    ("local screenshot 100%.png", "screenshot-1.png"),
    ("ſcreen grab #1.png", "screenshot-1.png"),
    ("wİndow capture #2.png", "screenshot-1.png"),
    ("wındow capture #3.png", "screenshot-1.png"),
    ("My Screen-Shot " + "a" * 110 + ".png", "screenshot-1.png"),
    ("Screen Grab 99.png", "Screen Grab 99.png"),
    ("Scene grab #99.png", "selection-1.png"),
    ("Portrait #99.png", "selection-1.png"),
])
def test_capture_consent_label_survives_transport_alias(name, alias):
    from scaffold.capabilities.capture_policy import require_capture, screen_input

    assert list(files._wire_names([name])) == [alias]
    assert screen_input("", [name]) == screen_input("", [alias])
    if screen_input("", [name]):
        with pytest.raises(ValueError, match="permission"):
            require_capture({}, [alias])
        require_capture({"capture_consent": True}, [alias])


def test_aliases_skip_existing_and_generated_names_without_losing_capture_label(context):
    c = context
    assert not c.files.inputs()
    names = ["Screen Grab #99.png", "Portrait #99.png", "Window capture & saved.PNG",
             "SCREENSHOT-1.PNG", "Selection-3.png", "Screen Grab #100.png"]
    expected = ["screenshot-2.png", "selection-4.png", "screenshot-5.PNG",
                "SCREENSHOT-1.PNG", "Selection-3.png", "screenshot-6.png"]
    for i, name in enumerate(names):
        (c.root / name).write_bytes(bytes([i]))
    rows = {i.name: i for i in c.files.inputs()}
    selected = c.files.select(tuple(rows[name] for name in names), "keyboard")
    assert all(name in selected.summary for name in names)
    assert selected.contents(c.api.client) == [
        {"name": alias, "b64": base64.b64encode(bytes([i])).decode()} for i, alias in enumerate(expected)]
    assert not writes(c.api)
    with pytest.raises(IntentError):
        list(files._wire_names(["Screen Grab #1.png", "screen grab #1.PNG"]))


def test_no_hardlink_traversal_or_profile_change(context):
    c = context
    c.files.inputs()
    secret = c.root.parent / "other-profile.txt"
    secret.write_bytes(b"private")
    os.link(secret, c.root / "link.txt")
    assert not c.files.inputs()
    c.api.generation += 2
    with pytest.raises(SessionChanged):
        c.files.fetch(c.result)


@pytest.mark.skipif(os.name != "posix", reason="descriptor-relative production branch")
def test_profile_root_cannot_redirect_to_another_directory(context):
    c = context
    c.files.inputs()
    c.root.rmdir()
    other = c.root.parent / "other"
    other.mkdir()
    c.root.symlink_to(other, target_is_directory=True)
    c.files.review_export(c.result)
    with pytest.raises(IntentError):
        c.files.export(c.result, "keyboard")
    assert not list(other.iterdir())


def test_inert_previews_and_no_markup_execution(context):
    class Memory:
        def fetch(self, _):
            return self.data

        def check(self):
            pass

    raw = Memory()
    raw.data = b"<script>not a document</script>\x00"
    assert "<script>" not in preview(raw, replace(context.result, mime="text/html")).text
    text = preview(raw, context.result).text
    assert "<script>" in text and "\x00" not in text
    raw.data = bytes(70000)
    assert len(preview(raw, context.result).text) < 66000
    buf = io.BytesIO()
    with wave.open(buf, "wb") as tone:
        tone.setparams((1, 2, 16000, 0, "NONE", ""))
        tone.writeframes(bytes(32000))
    raw.data = buf.getvalue()
    graph = preview(raw, replace(context.result, mime="audio/wav"))
    assert graph.image[:2] == (620, 140) and "1.00 seconds" in graph.text
    raw.data = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII=")
    assert preview(raw, replace(context.result, mime="image/png")).image[:2] == (1, 1)
    raw.data = b"broken"
    assert not preview(raw, replace(context.result, mime="image/png")).image


def glb(mutator=None):
    buf = struct.pack("<9f3H2x", -1, -1, 0, 1, -1, 0, 0, 1, 0, 0, 1, 2)
    doc = {"buffers": [{"byteLength": 42}],
           "bufferViews": [{"byteLength": 36, "buffer": 0}, {"byteOffset": 36, "byteLength": 6, "buffer": 0}],
           "accessors": [{"bufferView": 0, "count": 3, "type": "VEC3", "componentType": 5126},
                         {"bufferView": 1, "count": 3, "type": "SCALAR", "componentType": 5123}],
           "meshes": [{"primitives": [{"indices": 1, "attributes": {"POSITION": 0}}]}]}
    if mutator:
        mutator(doc)
    header = json.dumps(doc).encode()
    header += b" " * (-len(header) % 4)
    return (struct.pack("<4sIII4s", b"glTF", 2, 28 + len(header) + len(buf), len(header), b"JSON")
            + header + struct.pack("<I4s", len(buf), b"BIN\0") + buf)


def test_same_closed_geometry_in_all_three_views():
    from kiosk_model import project, read_geometry

    data = glb()
    scene = read_geometry(data)
    assert scene.triangles == 1
    views = [project(scene, 128, 96, *scene.pose(mode), mode == "3D") for mode in ("2D", "2.5D", "3D")]
    assert all(len(view) == 128 * 96 * 4 and any(view[3::4]) for view in views)
    assert len(set(views)) == 3
    for bad in (data[:-1], data + b"?", glb(lambda d: d["buffers"][0].update(uri="file:///not-opened")),
                glb(lambda d: d.update(images=[{}])), glb(lambda d: d["accessors"][1].update(count=1200000)),
                glb(lambda d: d.update(nodes=[{"scale": [1, 1, 1]}]))):
        with pytest.raises(ValueError):
            read_geometry(bad)
