"""One plain-words request per tool through the real coordinator intent path."""
import base64
import io
import json
import zipfile

import pytest

from scaffold.capabilities.operations import get_tool
from scaffold.capabilities.structure_language import REQUESTS, parse
from scaffold.coordinator.test_intent_jobs import client  # noqa: F401
from scaffold.coordinator.test_operation_intent import job

# tool -> (report file, field, expected), from the tool's own example inputs
EXPECT = {
    656: ("touch-targets.json", "screens", None), 657: ("time-zones.json", "local_date_differs", True),
    658: ("locale-audit.json", "all_preserved", True), 659: ("geofence-trace.json", "entries", 1),
    660: ("theme-audit.json", "missing_controls", {"light": [], "dark": ["#bad"]}),
    686: ("page-labels.json", "matches", [4]), 687: ("reading-ranges.json", "pages", 10),
    688: ("embedded-files.json", "count", 2), 689: ("form-changes.json", "fields_after", 3),
    690: ("metadata-conflicts.json", "conflicts", ["title"]),
}


def test_every_built_row_has_a_request():
    assert set(REQUESTS) == {f"HIVE-{n}" for n in EXPECT} | {"HIVE-717"}   # 717 has its own file, test_table_reader.py


@pytest.mark.parametrize("n", sorted(EXPECT))
def test_plain_words_through_the_coordinator(client, tmp_path, n):  # noqa: F811
    words, names = REQUESTS[f"HIVE-{n}"]
    data = get_tool(f"HIVE-{n}").example(tmp_path)
    if n == 659:
        (tmp_path / "path.json").write_text(json.dumps({"path": data["path"], "fence": data["fence"]}), "utf-8")
    files = [{"name": name, "b64": base64.b64encode((tmp_path / name).read_bytes()).decode()} for name in names]
    task, content = job(client, words, input_files=files)
    assert f"HIVE-{n}" in task["goal"]
    report, field, expected = EXPECT[n]
    if zipfile.is_zipfile(io.BytesIO(content)):
        content = zipfile.ZipFile(io.BytesIO(content)).read("results/" + report)
    out = json.loads(content)
    assert field in out and (expected is None or out[field] == expected)


@pytest.mark.parametrize("words", [
    "Audit the light and dark themes of this page and then publish it", "Do not check this PDF for conflicting metadata",
    "Find printed page 1 in this book", "Check this page", "Stop the location path",
])
def test_other_sentences_are_left_alone(words):
    assert parse(words, ["a.pdf"]) is None
