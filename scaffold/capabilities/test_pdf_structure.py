"""HIVE-686..690 against the checks written in the capability file of 26 Dec 2026."""
import json

import pytest
from pypdf import PdfReader

from scaffold.capabilities import pdf_structure as pdf
from scaffold.capabilities.core import Blocked
from scaffold.capabilities.execution import execute
from scaffold.capabilities.operations import get_tool

REPORTS = {686: "page-labels.json", 687: "reading-ranges.json", 688: "embedded-files.json",
           689: "form-changes.json", 690: "metadata-conflicts.json"}


def run(n, root, data):
    execute(get_tool(f"HIVE-{n}"), data, root)
    return json.loads((root / REPORTS[n]).read_text(encoding="utf-8"))


def example(n, root):
    return get_tool(f"HIVE-{n}").example(root)


def test_686_printed_page_one_follows_the_roman_preface(tmp_path):
    out = run(686, tmp_path, example(686, tmp_path))
    assert [r["printed"] for r in out["labels"]] == ["i", "ii", "iii", "1", "2", "3"]
    assert out["matches"] == [4] and out["has_page_labels"]


def test_686_returns_every_duplicate_and_prefixed_labels(tmp_path):
    writer = pdf._writer(4)
    writer.set_page_label(0, 1, style="/D", prefix="A-")
    writer.set_page_label(2, 3, style="/D", prefix="A-")
    name = pdf._save(writer, tmp_path, "dup.pdf")
    out = run(686, tmp_path, {"pdf": name, "reference": "A-2"})
    assert out["matches"] == [2, 4]


def test_687_a_nested_heading_does_not_end_its_parent(tmp_path):
    rows = run(687, tmp_path, example(687, tmp_path))["sections"]
    assert [(r["start_page"], r["candidate_end_page"]) for r in rows] == [(1, 6), (2, 2), (2, 6), (7, 10)]
    assert [bool(r["flags"]) for r in rows] == [False, True, True, False]


def test_687_needs_bookmarks(tmp_path):
    name = pdf._save(pdf._writer(2), tmp_path, "plain.pdf")
    with pytest.raises(Blocked, match="no bookmarks"):
        run(687, tmp_path, {"pdf": name})


def test_688_same_named_files_are_listed_twice_and_never_written(tmp_path):
    out = run(688, tmp_path, example(688, tmp_path))
    assert out["count"] == 2 and [r["name"] for r in out["files"]] == ["data.csv"] * 2
    assert out["repeated_names"] == ["data.csv"]
    assert sorted(p.name for p in tmp_path.iterdir()) == ["embedded-files.json", "paper.pdf"]


def test_688_a_hostile_name_stays_text_and_scripts_are_ignored(tmp_path):
    writer = pdf._writer(1)
    from pypdf.generic import DictionaryObject, NameObject, TextStringObject
    writer._root_object[NameObject("/OpenAction")] = DictionaryObject({
        NameObject("/S"): NameObject("/JavaScript"), NameObject("/JS"): TextStringObject("app.alert('run me')")})
    writer.add_attachment("../../escape.exe", b"MZ")
    name = pdf._save(writer, tmp_path, "evil.pdf")
    out = run(688, tmp_path, {"pdf": name})
    assert out["files"][0]["name"] == "../../escape.exe"
    assert not (tmp_path.parent.parent / "escape.exe").exists()
    assert sorted(p.name for p in tmp_path.iterdir()) == ["embedded-files.json", "evil.pdf"]


def test_689_text_turned_checkbox_is_flagged_and_values_stay_out(tmp_path):
    out = run(689, tmp_path, example(689, tmp_path))
    assert [r["name"] for r in out["added"]] == ["email"] and [r["name"] for r in out["removed"]] == ["fax"]
    (row,) = out["changed"]
    assert row["name"] == "agree" and row["changes"]["type"] == {"before": "text", "after": "checkbox"}
    assert "private answer" not in (tmp_path / "form-changes.json").read_text(encoding="utf-8")


def test_690_keeps_both_titles_and_reads_equal_instants_as_agreeing(tmp_path):
    out = run(690, tmp_path, example(690, tmp_path))
    assert out["conflicts"] == ["title"]
    assert out["fields"]["title"] == {"document_information": "Final plan", "xmp": ["Draft plan"], "status": "differ"}
    assert out["fields"]["created"]["status"] == "agree" and out["fields"]["author"]["status"] == "agree"


def test_690_missing_xmp_is_not_a_contradiction(tmp_path):
    name = pdf._with_xmp(tmp_path, "only.pdf", {"/Title": "Alone"}, None)
    out = run(690, tmp_path, {"pdf": name})
    assert out["conflicts"] == [] and not out["has_xmp"] and out["fields"]["title"]["status"] == "only one source"


def test_690_refuses_xml_entities(tmp_path):
    bomb = b'<!DOCTYPE x [<!ENTITY a "aaaa">]><x>&a;</x>'
    name = pdf._with_xmp(tmp_path, "bomb.pdf", {}, bomb)
    with pytest.raises(ValueError, match="entities"):
        run(690, tmp_path, {"pdf": name})


def data_for(n, name):
    return {"before": name, "after": name} if n == 689 else {"pdf": name}


@pytest.mark.parametrize("n", sorted(REPORTS))
@pytest.mark.parametrize("body", [b"", b"not a pdf at all", b"%PDF-1.7\n1 0 obj << /Type", None],
                         ids=["empty", "not-pdf", "cut", "nothing"])
def test_damaged_or_empty_input_writes_nothing(tmp_path, n, body):
    if body is not None:
        (tmp_path / "bad.pdf").write_bytes(body)
    with pytest.raises((ValueError, OSError)):
        execute(get_tool(f"HIVE-{n}"), data_for(n, "bad.pdf") if body is not None else {}, tmp_path)
    assert [p.name for p in tmp_path.iterdir()] == ([] if body is None else ["bad.pdf"])


def test_encrypted_and_oversized_files_are_refused(tmp_path):
    writer = pdf._writer(1)
    writer.encrypt("secret", algorithm="RC4-128")
    name = pdf._save(writer, tmp_path, "locked.pdf")
    with pytest.raises(Blocked, match="encrypted"):
        run(688, tmp_path, {"pdf": name})
    name = pdf._save(pdf._writer(pdf.MAX_PAGES + 1), tmp_path, "long.pdf")
    with pytest.raises(ValueError, match="pages"):
        run(686, tmp_path, {"pdf": name})
    assert len(PdfReader(tmp_path / name).pages) == pdf.MAX_PAGES + 1


@pytest.mark.parametrize("n,key,wrong", [
    (686, "matches", [1]), (687, "sections", []), (688, "count", 1), (689, "added", []), (690, "conflicts", []),
])
def test_the_independent_check_rejects_a_wrong_answer(tmp_path, n, key, wrong):
    tool = get_tool(f"HIVE-{n}")
    data = tool.example(tmp_path)
    result = tool.run(data, tmp_path)
    assert tool.verify(data, result, tmp_path)
    path = tmp_path / REPORTS[n]
    out = json.loads(path.read_text(encoding="utf-8"))
    path.write_text(json.dumps(dict(out, **{key: wrong})), encoding="utf-8")
    assert not tool.verify(data, result, tmp_path)
