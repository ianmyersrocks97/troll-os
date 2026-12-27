"""Exercise every adapter with real isolated inputs. The wrapper also checks saved bytes and path boundaries."""
from __future__ import annotations

import copy
import json
from pathlib import Path
from zipfile import ZipFile

import pytest

from scaffold.capabilities.core import Blocked
from scaffold.capabilities.productivity import TOOLS
from scaffold.capabilities.productivity_base import digest, load, read
from scaffold.capabilities.productivity_xlsx import read_book


BY_ID = {t.number: t for t in TOOLS}


@pytest.mark.parametrize("token", ["b2", "b3", "b4"])
def test_private_staging_cannot_generate_a_protected_suffix(monkeypatch, tmp_path, token):
    import tempfile
    from scaffold.docs_pipeline.office_studio import ProtectedAssetError
    from scaffold.v4_governance.retention import is_protected

    # Reproduce the generated segment that collided with retention on Debian.
    random_leaf = "o58chg" + token
    monkeypatch.setattr(tempfile, "_get_candidate_names", lambda: iter([random_leaf]))
    assert is_protected(tmp_path / (".office-" + random_leaf) / "address-proof.docx")
    tool = BY_ID[485]
    request = tool.example(tmp_path)
    result = tool.run(request, tmp_path)
    assert tool.verify(request, result, tmp_path)
    assert not list(tmp_path.glob(".office-*"))

    # An actual protected parent must still be rejected before publication.
    protected = tmp_path / token
    protected.mkdir()
    with pytest.raises(ProtectedAssetError):
        tool.run(request, protected)
    assert not list(protected.iterdir())


def test_complete_inventory():
    assert len(TOOLS) == 80 and set(BY_ID) == set(range(41, 101)) | set(range(481, 501))
    assert all(t.aliases and t.scope == "bounded" and t.limits for t in TOOLS)


@pytest.mark.parametrize("tool", TOOLS, ids=lambda t: t.id)
def test_real_files_preserved_inputs_and_tamper_evidence(tool, tmp_path):
    body = tool.example(tmp_path)
    before = {p.name: digest(p) for p in tmp_path.iterdir() if p.is_file()}
    snapshot = copy.deepcopy(body)
    with pytest.raises(ValueError):
        tool.run({}, tmp_path)
    with pytest.raises(Blocked):
        tool.run({**body, "publish": True}, tmp_path)
    try:
        result = tool.run(body, tmp_path)
    except Blocked as exc:
        if "Tesseract" in str(exc) and tool.number in (53, 76):
            pytest.skip(str(exc))
        raise
    assert body == snapshot and json.dumps(result, allow_nan=False)
    assert tool.verify(body, result, tmp_path)
    assert all(digest(tmp_path / k) == v for k, v in before.items())
    for name in result["files"]:
        assert name not in before and not Path(name).is_absolute()
    first = tmp_path / result["files"][0]
    first.write_bytes(first.read_bytes() + b"\x00")
    assert not tool.verify(body, result, tmp_path)


def _run(n, root, data):
    result = BY_ID[n].run(data, root)
    assert BY_ID[n].verify(data, result, root)
    return result["files"]


def test_text_endings_html_and_resume_order(tmp_path):
    names = _run(41, tmp_path, {"text": "a\nb", "edits": [{"before": "b", "after": "c"}]})
    assert read(tmp_path, names[0]) == "a\nc"
    assert "-b\n" in read(tmp_path, names[1]) and "+c\n" in read(tmp_path, names[1])
    files = _run(49, tmp_path, {"markdown": "# House\n\n<script>bad()</script>\n![a](https://example.invalid/picture)\n\n[title](#house)"})
    html = read(tmp_path, files[0])
    assert "<script" not in html and "<img" not in html and 'href="#house"' in html and "default-src 'none'" in html
    _run(42, tmp_path, {"template": "resume", "title": "Ari", "paragraphs": ["Work", "Studio", "Skills", "Design"]})
    with pytest.raises(ValueError):
        BY_ID[41].run({"text": "a", "edits": []}, tmp_path)
    assert read(tmp_path, names[0]) == "a\nc"


@pytest.mark.parametrize("number,update", [
    (41, {"text": "missing"}),
    (44, {"parts": [{"file": "../private.pdf", "pages": [1]}]}),
    (45, {"fields": {"unknown": "value"}}),
    (46, {"slides": [{"heading": "long", "body": ["x" * 300]}]}),
    (47, {"recipients": [{"id": "a", "name": "M"}, {"id": "a", "name": "N"}]}),
    (50, {"tex": r"\section{X}\input{unapproved}"}),
    (57, {"sources": {"0": "No supporting text"}}),
    (58, {"source": "../external.py"}),
    (59, {"canon": {}}),
    (60, {"claims": [{"source": "A", "quote": "Unsupported."}]}),
    (61, {"columns": ["A", "A"]}),
    (62, {"base": 0}),
    (63, {"income": [{"category": "Cash", "cents": True}]}),
    (64, {"transactions": [{"id": "one", "date": "2026-04-31", "merchant": "a", "cents": 500}]}),
    (65, {"months": -1}),
    (66, {"years": 0}),
    (68, {"rows": [{"category": "A", "cents": -1}]}),
    (70, {"source": "D:/unapproved.csv"}),
    (72, {"tax_bps": "8.75%"}),
    (73, {"as_of": "March 1"}),
    (74, {"brackets": [{"through_cents": 123, "rate_bps": 800}]}),
    (75, {"cases": []}),
    (77, {"source": "demo.xlsx:attachment"}),
    (78, {"stress_reduction_bps": 10001}),
    (80, {"history_cents": [25]}),
    (81, {"recipient": "other@example.invalid"}),
    (82, {"recipient_id": "missing"}),
    (83, {"contacts": [{"id": "bad", "name": "A", "email": "a@example.invalid\nBcc: another"}]}),
    (84, {"local_start": "2027-03-14T02:30"}),
    (84, {"local_start": "2027-11-07T01:30"}),
    (87, {"notes": [{"id": "a", "title": "Note", "text": "Input", "links": ["missing"]}]}),
    (91, {"rules": [{"field": "sender", "contains": "a", "label": "important", "delete": True}]}),
    (92, {"selected_ids": ["unknown"]}),
    (93, {"recipient": "someone@example.invalid"}),
    (95, {"notes": ["[200m] No time"]}),
    (97, {"minutes": 5}),
    (481, {"view": "administrator"}),
    (483, {"movements": [{"id": "m1", "sku": "R1", "delta": -99}]}),
    (484, {"products": [{"sku": "a", "quantity": 5, "price_cents": -1, "currency": "USD", "title": "A"}]}),
    (486, {"changes": [{"id": "unknown", "action": "cancel"}]}),
    (487, {"regular_minutes": -1}),
    (488, {"journal": [{"entry": "x", "date": "2027-03-10", "account": "A", "debit_cents": 500, "credit_cents": 0}]}),
    (490, {"values": {"units": 3}}),
    (491, {"responses": [{"name": "private"}]}),
    (492, {"avoid": ["Kiln"]}),
    (494, {"daily": [{"date": "2027-03-02", "impressions": 3, "clicks": 5, "conversions": 1, "spend_cents": 0}]}),
    (495, {"legs": []}),
    (497, {"new_version": "v1"}),
    (498, {"claims": [{"competitor": "Example", "quote": "unsupported", "sources": ["A"]}]}),
    (499, {"risks": []}),
])
def test_invalid_input_fails_closed(number, update, tmp_path):
    tool = BY_ID[number]
    body = tool.example(tmp_path)
    original = {f.name for f in tmp_path.iterdir()}
    with pytest.raises((ValueError, Blocked)):
        tool.run({**body, **update}, tmp_path)
    assert {f.name for f in tmp_path.iterdir()} == original


@pytest.mark.parametrize("number,update", [
    (45, {"signature": "sign"}), (56, {"memory": {"Rose": "Rosa"}}),
    (81, {"send": True}), (82, {"deliver": True}), (86, {"privacy": "plaintext"}),
    (98, {"consent": False}), (100, {"grants": ["save_note"]}),
    (481, {"authorized": False}), (485, {"purchase": True}), (487, {"pay": True}),
    (490, {"submit": True}), (496, {"authorized": False}), (500, {"grants": ["read_customer_ids"]}),
])
def test_missing_permissions_never_become_live_operations(number, update, tmp_path):
    tool = BY_ID[number]
    data = tool.example(tmp_path)
    before = set(tmp_path.iterdir())
    with pytest.raises(Blocked):
        tool.run({**data, **update}, tmp_path)
    assert set(tmp_path.iterdir()) == before


def test_formula_trust_and_csv_roundtrip(tmp_path):
    tool = BY_ID[70]
    sample = tool.example(tmp_path)
    original = _run(70, tmp_path, sample)[0]
    cells, formulas = read_book(tmp_path, original)
    assert cells["Data!B3"] is None and cells["Data!C3"] is False and not formulas
    output = _run(70, tmp_path, {**sample, "source": original, "format": "json"})[0]
    assert load(tmp_path, output)[1] == {"name": "Ink", "units": None, "available": False}
    final = _run(70, tmp_path, {**sample, "source": output, "format": "csv"})[0]
    assert "Ink,,False" in read(tmp_path, final)
    demo = BY_ID[77].example(tmp_path)["source"]
    with ZipFile(tmp_path / demo) as z, ZipFile(tmp_path / "hostile.xlsx", "w") as target:
        for member in z.namelist():
            raw = z.read(member).replace(b"A2*B2", b"WEBSERVICE(&quot;http://example.invalid/&quot;)")
            target.writestr(member, raw)
    with pytest.raises(ValueError):
        BY_ID[77].run({"source": "hostile.xlsx"}, tmp_path)


def test_untrusted_csv_is_never_written_as_formula(tmp_path):
    (tmp_path / "in.json").write_text('[{"name":" =SUM(A1:A4)"}]', "utf-8")
    with pytest.raises(ValueError):
        BY_ID[70].run({"source": "in.json", "schema": {"name": "text"}, "format": "csv"}, tmp_path)
    assert not (tmp_path / "converted.csv").exists()


def test_known_amounts_and_date_edges(tmp_path):
    table = {}
    for n in (62, 66, 72, 73, 74, 79, 89, 487, 489):
        folder = tmp_path / str(n)
        folder.mkdir()
        file = _run(n, folder, BY_ID[n].example(folder))[0]
        table[n] = load(folder, file)
    assert table[62]["percent"] == "17.5000"
    assert table[66]["final_cents"] == 110494
    assert table[72]["total_cents"] == 2899
    assert table[73]["renewals"][0]["next"] == "2028-02-29" and table[73]["renewals"][1]["next"] is None
    assert table[74]["estimate_cents"] == 3146
    assert table[79]["by_month_and_category"]["2026-02 · Uncategorized"] == 250
    assert table[89]["routines"][0]["missed"] == 2
    assert table[487]["gross_cents"] == 81058
    assert table[489]["ranked"][0]["id"] == "b"


def test_calendar_privacy_concurrency_and_deadlines(tmp_path):
    calendar = _run(84, tmp_path, BY_ID[84].example(tmp_path))
    body = read(tmp_path, calendar[0])
    assert "20270313T190000Z" in body and "20270314T180000Z" in body
    data = BY_ID[90].example(tmp_path)
    data["attendees"][0]["authorized"] = False
    with pytest.raises(Blocked):
        BY_ID[90].run(data, tmp_path)
    data = BY_ID[88].example(tmp_path)
    data["sessions"].append({**data["sessions"][0], "id": "overlap"})
    with pytest.raises(ValueError):
        BY_ID[88].run(data, tmp_path)
    jobs = BY_ID[99].example(tmp_path)
    jobs["tasks"][0]["after"] = ["b"]
    with pytest.raises(ValueError):
        BY_ID[99].run(jobs, tmp_path)
    booking = BY_ID[486].example(tmp_path)
    booking["changes"].pop(1)
    with pytest.raises(ValueError):
        BY_ID[486].run(booking, tmp_path)


def test_journal_boundary_and_filtered_search(tmp_path):
    tool = BY_ID[86]
    body = tool.example(tmp_path)
    result = tool.run(body, tmp_path)
    assert body["entry"].encode() not in (tmp_path / result["files"][0]).read_bytes()
    (tmp_path / body["key_file"]).write_bytes(b"x" * 32)
    assert not tool.verify(body, result, tmp_path)
    data = BY_ID[96].example(tmp_path)
    output = _run(96, tmp_path, data)
    assert [r["id"] for r in load(tmp_path, output[0])["matches"]] == ["a"]


@pytest.mark.parametrize("fault", [{"customer": "missing"}, {"quantity": 9999}, {"id": "o1"}])
def test_failed_order_rolls_back_without_emitting_partial_databases(tmp_path, fault):
    tool = BY_ID[500]
    data = tool.example(tmp_path)
    data["orders"].append({**data["orders"][0], "id": "o2", **fault})
    with pytest.raises(ValueError):
        tool.run(data, tmp_path)
    assert list(tmp_path.iterdir()) == []


def test_a_hash_alone_cannot_attest_to_wrong_amounts(tmp_path):
    tool = BY_ID[72]
    data = tool.example(tmp_path)
    result = tool.run(data, tmp_path)
    name = result["files"][0]
    row = load(tmp_path, name)
    row["total_cents"] += 10
    (tmp_path / name).write_text(json.dumps(row), "utf-8")
    result["sha256"][name] = digest(tmp_path / name)
    assert not tool.verify(data, result, tmp_path)


def test_preserve_schema_reads_headers_and_keeps_csv_as_text(tmp_path):
    text = 'Item name,Serial,Multi line,Empty\r\nCafé,00123,"Line 1\r\nLine 2",\r\n'
    (tmp_path / "stock.csv").write_bytes(text.encode("utf-16"))
    def convert(name, fmt):
        return _run(70, tmp_path, {"source": name, "format": fmt, "schema_mode": "preserve"})[0]
    sheet = convert("stock.csv", "xlsx")
    cells, formulas = read_book(tmp_path, sheet)
    assert not formulas and cells["Data!B2"] == "00123" and cells["Data!D2"] == ""
    results = load(tmp_path, convert(sheet, "json"))
    assert results == [{"Item name": "Café", "Serial": "00123", "Multi line": "Line 1\r\nLine 2", "Empty": ""}]
    assert read(tmp_path, convert("converted.json", "csv")) == text


def test_preserve_integer_boolean_null_and_formula_safety(tmp_path):
    data = [{"Caption": "=2+2", "Number": 17, "OK": True, "Comment": None}]
    (tmp_path / "supplied.json").write_text(json.dumps(data), "utf-8")
    options = {"source": "supplied.json", "schema_mode": "preserve"}
    sheet = _run(70, tmp_path, {**options, "format": "xlsx"})[0]
    cells, formulas = read_book(tmp_path, sheet)
    assert not formulas and cells["Data!A2"] == "=2+2" and cells["Data!C2"] is True
    result = _run(70, tmp_path, {**options, "source": sheet, "format": "json"})[0]
    assert load(tmp_path, result) == data
    with pytest.raises(Blocked):
        BY_ID[70].run({**options, "format": "csv"}, tmp_path)
    assert not (tmp_path / "converted.csv").exists()
    with pytest.raises(ValueError):
        BY_ID[70].run({**options, "format": "json", "schema": {"Number": "int"}}, tmp_path)


@pytest.mark.parametrize("name,content", [
    ("rows.csv", b"Name,name\nA,B"), ("rows.csv", b"a,b\nx"),
    ("rows.csv", b'Name,count\n"forgot quote,5'), ("rows.csv", b"\xff\xfe\x00\x00a\x00\x00\x00"),
    ("rows.json", b'[{"tag":"a"},{"other":"b"}]'), ("rows.json", b'[{"tag":false,"tag":1}]'),
    ("rows.json", b'[{"tag":3.25}]'), ("rows.json", b'[{"nested":{"value":"A"}}]'),
])
def test_preserve_rejects_ambiguous_or_unsupported_tables(tmp_path, name, content):
    (tmp_path / name).write_bytes(content)
    with pytest.raises((ValueError, Blocked)):
        BY_ID[70].run({"source": name, "format": "xlsx", "schema_mode": "preserve"}, tmp_path)
    assert [p.name for p in tmp_path.iterdir()] == [name]


def test_preserve_rejects_formulas_and_extra_sheets(tmp_path):
    from scaffold.capabilities.productivity_xlsx import Formula, write_book
    for name, sheets in [
        ("multiple.xlsx", {"Data": [["Age"], [3]], "More": [["Units"], [8]]}),
        ("calculations.xlsx", {"Rows": [["Sales"], [1], [Formula("SUM(A2:A2)", 1)]]}),
    ]:
        write_book(tmp_path, name, sheets)
        with pytest.raises(ValueError):
            BY_ID[70].run({"source": name, "format": "json", "schema_mode": "preserve"}, tmp_path)


def test_file_conversion_keeps_text_only_and_never_runs_markup(tmp_path):
    from scaffold.capabilities.productivity_docs import docx_text
    source = "# Réunion\n\n* Light\n* Lens\n\n<script>doNotRun()</script>"
    (tmp_path / "plan.md").write_bytes(source.encode("utf-8-sig"))
    doc = _run(42, tmp_path, {"template": "document", "source": "plan.md"})[0]
    assert docx_text(tmp_path, doc).startswith("Réunion\n• Light\n• Lens")
    html = read(tmp_path, _run(49, tmp_path, {"source": "plan.md"})[0])
    assert "&lt;script&gt;" in html and "<script>" not in html
    with pytest.raises(ValueError):
        BY_ID[49].run({"source": "plan.md", "markdown": "# Surprise"}, tmp_path)
    assert _run(43, tmp_path, {"source": doc, "format": "pdf"})[0].endswith(".pdf")
    other = tmp_path / "wide"
    other.mkdir()
    (other / "wide.md").write_text("# 日本", encoding="utf-8")
    wide = _run(42, other, {"template": "document", "source": "wide.md"})[0]
    with pytest.raises(Blocked):  # outside the PDF writer's Western character set
        BY_ID[43].run({"source": wide, "format": "pdf"}, other)


def test_read_inputs_and_make_plain_text_pdf(tmp_path):
    body = "A small note\r\n\r\nWith two paragraphs.\r\n"
    (tmp_path / "draft.txt").write_bytes(body.encode("utf-16"))
    doc = _run(42, tmp_path, {"template": "document", "source": "draft.txt"})[0]
    proof = _run(43, tmp_path, {"format": "pdf", "source": doc})[0]
    plain = _run(43, tmp_path, {"format": "txt", "source": proof})[0]
    assert read(tmp_path, plain).split() == body.split()
    change = _run(41, tmp_path, {"source": "draft.txt", "edits": [{"before": "small", "after": "short"}]})[0]
    assert read(tmp_path, change) == body.replace("small", "short")
    with pytest.raises(ValueError):
        BY_ID[41].run({"source": "draft.txt", "text": "X", "edits": []}, tmp_path)


def test_page_order_and_undated_checklist(tmp_path):
    from scaffold.capabilities.productivity_docs import _page_text, _pdf
    parts = BY_ID[44].example(tmp_path)["parts"]
    merged = _run(44, tmp_path, {"parts": [{"file": p["file"], "pages": "all"} for p in reversed(parts)]})[0]
    pages = _page_text(_pdf(tmp_path, merged))
    assert [p[-1] for p in pages] == ["C", "A", "B"]
    checklist = _run(85, tmp_path, {"tasks": [
        {"id": "z", "task": "Read", "done": False}, {"id": "a", "task": "Review", "done": True},
        {"id": "b", "task": "Draft", "done": False, "due": "2027-04-06"}]})
    assert read(tmp_path, checklist[1]) == "[ ] 2027-04-06  Draft\n[ ] Read\n[x] Review\n"
    assert load(tmp_path, checklist[0])["tasks"][1]["due"] is None
