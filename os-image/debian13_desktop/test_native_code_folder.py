"""Disposable profile snapshots. No home, microphone or desktop access."""
import base64
from dataclasses import replace
import io
import os
from types import SimpleNamespace
import zipfile

import pytest

from test_native_files import api, context, files, IntentError, SessionChanged, writes
from kiosk_intent_ui import IntentDialog
from kiosk_files_ui import FilesPanel
from scaffold import code_scope


def project(context):
    assert not context.files.inputs()
    root = context.root / "Garden"
    (root / "src").mkdir(parents=True)
    (root / "src" / "feature.py").write_bytes(b"def hello(): return 3")
    return root


def test_code_folder_private_snapshot_and_review(context):
    root = project(context)
    (root / "app.ts").write_bytes(b"function green(){}")
    for directory in (".git", "node_modules", "vendor", "build", "env", "target", "secrets"):
        (root / directory).mkdir()
        (root / directory / "copy.js").write_bytes(b"private")
    for file, data in [("config.ts", b"skip"), (".env", b"skip"), ("secret.py", b"skip"),
                       ("app.js", b'const API_KEY = "secret"'), ("empty.py", b""),
                       ("binary.py", b"\0binary"), ("movie.mp4", b"skip")]:
        (root / file).write_bytes(data)
    assert not context.files.inputs()  # regular pickers, including Circles
    row, = context.files.inputs(projects=True)
    assert row.project
    with pytest.raises(IntentError):
        context.files.select_project(row, "voice")
    with pytest.raises(IntentError):
        context.files.select_project(replace(row), "keyboard")
    with pytest.raises(IntentError):
        context.files.select([row], "keyboard")
    selected = context.files.select_project(row, "pointer")
    assert selected.copies == context.files.select_project(row, "keyboard").copies
    assert selected.source_count == 2 and selected.skipped == 14
    assert not writes(context.api)
    (root / "app.ts").write_bytes(b"changed after selection")
    plan = context.api.client.plan("Map this codebase", selected)
    assert plan.review and "Garden" in plan.message and "2 source files" in plan.message
    post, = writes(context.api)
    assert post[:2] == ("POST", "/api/comp/intent/compose")
    payload, = post[2]["input_files"]
    assert payload["name"] == "project-skipped-14.zip"
    assert "14 entries skipped" in plan.message and payload["name"] not in plan.message
    with zipfile.ZipFile(io.BytesIO(base64.b64decode(payload["b64"]))) as snapshot:
        assert snapshot.namelist() == ["app.ts", "src/feature.py"]
        assert snapshot.read("app.ts") == b"function green(){}"
        assert all(i.compress_type == zipfile.ZIP_STORED for i in snapshot.infolist())
    assert not (context.root / payload["name"]).exists()
    context.stop["stop_generation"] += 2
    with pytest.raises(SessionChanged):
        context.api.client.plan("Map this codebase", selected)
    assert len(writes(context.api)) == 1


@pytest.mark.parametrize("path", [
    "../root.js", "/root.py", "c:root.js", "C:/x.py", "a\\b.py", "a//x.py", "a/./x.py",
    "a/../x.py", ".git/config", "src/.env.py", "NUL.js", "b\u202epy.js", "passwOrd.c",
    "x.py\n", "private-key.kt", "auth.js", "setup.cfg", "a/" * 20 + "f.py",
])
def test_code_paths_are_relative_nonsecret_and_bounded(path):
    assert not code_scope.allowed_path(path)


@pytest.mark.parametrize("data", [
    b"", b"x\xff", b"x\0", b'password="something"', b'{"token": "sample"}',
    b"-----BEGIN OPENSSH PRIVATE KEY-----", b"ghp_" + b"x" * 32, b"sk-" + b"1" * 24,
    b'SECRET_KEY = "example"', b'password: str = "example"', b"password: Optional[str] = 'example'",
    b'url = "postgresql://username:password@localhost/data"', b"https://exampletoken@localhost",
])
def test_skip_credential_markers_and_binary(data):
    assert not code_scope.safe_source(data)


def test_links_and_replaced_folders_do_not_select_outside_profile(context):
    root = project(context)
    other = context.root.parent / "outside.py"
    other.write_bytes(b"outside()")
    os.link(other, root / "linked.py")
    if os.name == "posix":
        (root / "redirect.py").symlink_to(other)
        (root / "loop").symlink_to(context.root, target_is_directory=True)
    row, = context.files.inputs(projects=True)
    assert context.files.select_project(row, "keyboard").source_count == 1
    root.rename(root.with_name("moved"))
    root.mkdir()
    with pytest.raises(IntentError):
        context.files.select_project(row, "keyboard")
    assert not writes(context.api)


@pytest.mark.parametrize("limit", ["MAX_FILES", "MAX_BYTES", "MAX_FILE"])
def test_limit_failure_is_not_a_partial_result(context, monkeypatch, limit):
    root = project(context)
    (root / "index.js").write_bytes(b"hello()")
    monkeypatch.setattr(code_scope, limit, 1)
    row, = context.files.inputs(projects=True)
    with pytest.raises(IntentError, match="smaller"):
        context.files.select_project(row, "pointer")
    assert not writes(context.api)


@pytest.mark.parametrize("draft", ["", "Who calls green?"])
def test_entry_defaults_without_overwriting_user_text(context, draft):
    project(context)
    row, = context.files.inputs(projects=True)
    selection = context.files.select_project(row, "keyboard")
    assert selection.copies[0][0] == "project-skipped-0.zip"
    entry = SimpleNamespace(get_text=lambda: draft, set_text=lambda value: setattr(entry, "value", value))
    owner = SimpleNamespace(entry=entry, _attach=SimpleNamespace(set_label=lambda value: None),
                            _leave_library=lambda: None, _edited=lambda: None)
    IntentDialog._attach_files(owner, selection)
    assert getattr(entry, "value", draft) == (draft or "Map this codebase")
    assert owner._selection is selection


def test_folder_failure_returns_to_picker_not_connection_error(context):
    root = project(context)
    (root / "src" / "feature.py").write_bytes(b"\0")
    row, = context.files.inputs(projects=True)
    messages = []
    owner = SimpleNamespace(_work=lambda collect, finish: finish(collect()))
    panel = owner._library = SimpleNamespace(files=context.files, _reset=lambda: None, owner=owner,
                                             _current=lambda: row, revision=0, _message=messages.append)
    FilesPanel._project(panel, row, "keyboard")
    assert "No eligible" in messages[-1]
    context.stop["stop_generation"] += 2
    with pytest.raises(SessionChanged):
        FilesPanel._project(panel, row, "keyboard")


def test_large_manifests_never_displace_source(context, monkeypatch):
    root = project(context)
    (root / "package-lock.json").write_bytes(b"x" * (code_scope.MAX_FILE + 1))
    (root / "package.json").write_bytes(b"x" * 401)
    monkeypatch.setattr(code_scope, "MAX_BYTES", 420)
    row, = context.files.inputs(projects=True)
    selected = context.files.select_project(row, "keyboard")
    assert selected.source_count == 1 and selected.skipped == 2
    with zipfile.ZipFile(io.BytesIO(selected.copies[0][1])) as archive:
        assert archive.namelist() == ["src/feature.py"]
