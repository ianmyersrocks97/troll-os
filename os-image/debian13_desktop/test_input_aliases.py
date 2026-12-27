"""Display selections by their original names and confine transport aliases to one job."""
from __future__ import annotations

import base64
import pytest

from test_native_files import files, context, api, IntentError
from scaffold.coordinator.operation_intent import attachments


def test_original_name_and_file_unchanged_during_upload(context):
    c = context
    assert not c.files.inputs()
    spec = "Battle Pass, Pack & Promotion System Spec (1) (1).md"
    originals = {spec: b"Complete draft.", "Selection-1.MD": b"x", "Plan #2.md": b"y"}
    for name, data in originals.items():
        (c.root / name).write_bytes(data)
    rows = {row.name: row for row in c.files.inputs()}
    selected = c.files.select([rows[k] for k in originals], "keyboard")
    assert spec in selected.summary and set(rows) == set(originals)
    copies = selected.contents(c.api.client)
    assert [item["name"] for item in copies] == ["selection-2.md", "Selection-1.MD", "selection-3.md"]
    assert [base64.b64decode(item["b64"]) for item in attachments(copies)] == list(originals.values())
    assert {p.name: p.read_bytes() for p in c.root.iterdir()} == originals
    (c.root / spec).write_bytes(b"Now changed.")
    with pytest.raises(IntentError):
        c.files.select([rows[spec]], "pointer")


@pytest.mark.parametrize("value", [
    ".secret.md", "../report.md", "name:stream.txt", "CON.txt", "Lpt1.txt", "a/b.md",
    "a\\b.md", "name\u202e.txt", "x\n.log", "D:\\other.md", ".&bad.md", "new&file.m$d",
])
def test_expanded_local_selection_never_permits_paths_or_unsafe_leaves(value):
    assert not files._selectable(value)
    with pytest.raises(IntentError):
        list(files._wire_names([value]))
