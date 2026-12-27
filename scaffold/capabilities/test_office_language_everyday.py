"""English requests, exact selected bytes and checked local outputs. No fixture job fallback."""
from __future__ import annotations

import base64
from io import BytesIO
import sqlite3
from xml.etree import ElementTree as ET

import pytest

from scaffold.capabilities.execution import execute
from scaffold.capabilities.office_language import parse
from scaffold.capabilities.productivity_archive import read_archive
from scaffold.capabilities.productivity_base import input_text, load, read
from scaffold.capabilities.productivity_docs import _pdf, docx_text, fixture_image
from scaffold.creative.design import ActionError


CASES = (
    (5, 'Create a reminder file for "Review notes" on 2027-05-04 at 15:30 UTC every 2 days for 3 occurrences'),
    (6, "What time is 2027-05-02 at 16:00 UTC in New York and Tokyo?"),
    (10, "Read the QR code from this image", "card.png"),
    (14, "Use Ctrl+Shift+U to uppercase a copy of this note", "lesson.txt"),
    (17, 'Append " for review" to a copy of this note', "lesson.txt"),
    (17, 'Prepend "Draft: " to this note', "lesson.txt"),
    (18, "Read text from this screenshot, I have permission to use this screenshot", "panel.png"),
    (18, "Recognize text in this screenshot, I have permission to use this screenshot", "panel.png"),
    (18, "Identify the words and their positions in this screenshot, I have permission to use this screenshot", "panel.png"),
    (18, "Recognize text with word boxes in this screenshot, I have permission to use this screenshot", "panel.png"),
    (18, "OCR this screenshot, I have permission to use this screenshot", "panel.png"),
    (18, "Read the words on this screen shot, I have permission to use this screen shot", "panel.png"),
    (18, "Extract words from this screen-shot, I have permission to use this screen-shot", "panel.png"),
    (18, "Use Tesseract to read the words in this screen capture, I have permission to use this file", "panel.png"),
    (18, "Tesseract: read the text on this screenshot, I have permission to use this screenshot", "panel.png"),
    (18, "Tesseract: this screen-capture, I have permission to use this screen-capture", "panel.png"),
    (34, 'Show the SMART status for "sample" from this JSON', "snapshot.json"),
    (36, "Find similar photos among these images with hamming distance 2 and color distance 3", "a.png", "b.png"),
    (37, "Suggest folders for these files using Art: ink, cloud; Studio: lights, camera", "lesson.txt", "notes.md"),
    (42, "Turn this Markdown file into a Word document", "plan.md"),
    (43, "Create a PDF from this file", "plan.md"),
    (47, 'Create form letters for "Red team" and "Blue team" using the template "Dear {{name}}, it is ready."'),
    (52, 'Turn this Markdown into an EPUB titled "Field & Sky" by "Studio"', "source.md"),
    (52, "Make an ebook from this note", "source.md"),
    (56, 'Translate "Good morning" to Italian using my glossary: "Good morning" means "Buongiorno"'),
    (60, 'Prepare a cited PDF called "Visits" from source "Guide" containing "Studio doors open at ten." quoting "open at ten."'),
    (81, 'Draft a reply to this email for "desk@example.test" saying "The draft is ready."', "letter.eml"),
    (82, 'Draft a message to "Blue Team" saying "Check the table."'),
    (83, 'Make a vCard for "Front Desk" with email "desk@example.test"'),
    (89, 'Review my routine "Sort notes" every 3 days from 2027-05-01 as of 2027-05-05, completed on 2027-05-01'),
    (94, "Find action items and due dates in this document", "source.md"),
    (94, "Extract due dates from this note", "lesson.txt"),
    (95, "Plan my day on 2027-05-04 from 09:00 to 10:30 UTC with sketch poses 20 minutes and set lights 30 minutes"),
    (98, "Prepare meeting minutes from these captions, I have permission to use these captions", "story.vtt"),
    (99, "Plan project Stage on 2027-05-04 from 09:00 to 10:30 UTC with model 20 minutes and paint 30 minutes after model"),
    (124, 'Look up "sky" from English to Spanish using my glossary: "sky" means "cielo"; "rose" means "rosa"'),
    (134, 'Create a beginner reading guide for "The clef marks pitch. The tune begins." with glossary: "clef" means "Pitch marker"'),
    (137, "Check my algebra steps: 3x + 2 = 11, 3x = 9, x = 4"),
    (138, "Plan my study days 2027-05-01 and 2027-05-02 with a target 80%: ink 40, cloth 60 after ink"),
    (144, "Import this CSV into SQLite table palette with columns id integer, hue text using primary key id", "palette.csv"),
    (151, "Forecast the next 2 days using daily values starting on 2027-05-01: 2, 4, 6, 8, 10, 12, 14, 16"),
    (152, "Cluster 1, 2, 3, 9, 10, 11 into 2 groups with maximum distance 3"),
    (156, 'Show me the sum of "Unit count" by Region in this CSV', "counts.csv"),
    (156, 'What is the average of "Unit count" in this CSV grouped by Region?', "counts.csv"),
    (156, "Count rows in this CSV by SKU", "counts.csv"),
    (156, 'In this CSV, show the minimum of "Unit count"', "counts.csv"),
    (156, 'Find the maximum of "Unit count" from this spreadsheet', "counts.csv"),
    (158, "Flag values outside 2 to 8: 2, missing, 9, 7"),
    (430, "Summarize this Markdown in 2 sentences", "source.md"),
    (430, "Summarize this document", "plan.md"),
    (430, "Give me a short summary of this note", "lesson.txt"),
)


def fixture(name):
    if name.endswith(".png"):
        from scaffold.capabilities.office_tools_utilities import _qr_image
        image = _qr_image("Garden hall") if name == "card.png" else fixture_image(["Studio desk"])
        buffer = BytesIO()
        image.save(buffer, format="PNG")
        return buffer.getvalue()
    if name == "source.md":
        return ('# Notes & <title>\r\n\tThe draft is ready.  Please check the draft by 2027-05-03.\r\n'
                'TODO: Test tomorrow.\r\nAction: Archive on 2027-02-31.\r\nThe draft is ready.\r\n').encode("utf-16")
    if name == "counts.csv":
        return "SKU,Region,Unit count\r\n00023,North,2\r\n030,South,7\r\n00023,North,4\r\n".encode("utf-16")
    return {
        "lesson.txt": "Ink meets cloud. The sky is open.",
        "notes.md": "# Studio\nLights, camera.",
        "plan.md": "# Studio\r\n\r\nA “trial” — first draft.\r\n- Keep this café label.\r\n" + (
            "Review all text and punctuation. Preserve (every) section.\r\n" * 48) + "Final — done.",
        "snapshot.json": '{"smart_status":{"passed":true},"device":{"name":"sample"},"model_name":"Test device"}',
        "letter.eml": "From: desk@example.test\r\nSubject: Edition\r\nMessage-ID: <edition@example.test>\r\n\r\nHow is the draft?",
        "story.vtt": "WEBVTT\n\n00:00:01.000 --> 00:00:02.000\n<v Desk>Please bring the draft.</v>\n",
        "palette.csv": "id,hue\r\n1,amber\r\n2,blue\r\n",
    }[name].encode("utf-8")


def _verify_result(root, n, d, names):
    first = names[0]
    result = load(root, first) if first.endswith(".json") else None
    if n == 5:
        ics = read(root, first)
        assert ics.count("BEGIN:VALARM") == 3 and "20270508T153000Z" in ics
    elif n == 6:
        assert result["America/New_York"] == "2027-05-02T12:00:00-04:00" and result["Asia/Tokyo"] == "2027-05-03T01:00:00+09:00"
    elif n == 10:
        assert read(root, first) == "Garden hall"
    elif n == 14:
        assert read(root, names[-1]) == "INK MEETS CLOUD. THE SKY IS OPEN."
    elif n == 17:
        assert read(root, names[-1]) in ("Ink meets cloud. The sky is open. for review", "Draft: Ink meets cloud. The sky is open.")
    elif n == 18:
        assert "studio" in read(root, names[-1]).casefold() and result["words"][0]["confidence"] > 0
        assert [entry["text"].casefold() for entry in result["words"]] == ["studio", "desk"]
        first_box, second_box = [entry["box"] for entry in result["words"]]
        assert 50 <= first_box[0] < 100 and first_box[0] + first_box[2] < second_box[0]
        assert all(60 <= box[1] < 140 and box[2] > 20 and box[3] > 20 for box in (first_box, second_box))
    elif n == 34:
        assert result["reported_passed"] is True and result["model"] == "Test device"
    elif n == 36:
        assert result["pairs"][0]["hamming"] == 0 and result["review_only"]
    elif n == 37:
        assert {p["path"]: p["suggested_folder"] for p in result["proposals"]} == {"lesson.txt":"Art","notes.md":"Studio"}
        assert result["moved"] is False
    elif n == 42:
        words = input_text(root, "plan.md").replace("# ", "", 1).replace("- Keep", "• Keep").split()
        assert docx_text(root, first).split() == words
    elif n == 43:
        pages = _pdf(root, first)
        assert len(pages) == 2 and " ".join(pages).split() == input_text(root, "plan.md").split()
    elif n == 47:
        assert "Dear Red team" in docx_text(root, first) and "Dear Blue team" in docx_text(root, names[1])
    elif n == 52:
        book = read_archive(root / first, max_files=5, max_total=200_000)
        assert ET.fromstring(book["c0.xhtml"]).findtext(".//{*}p") == input_text(root, "source.md")
        manifest = ET.fromstring(book["book.opf"])
        assert manifest.findtext(".//{*}creator") == d.get("author")
        assert manifest.findtext(".//{*}title") == d.get("title", "source")
        assert manifest.findtext(".//{*}language") == "und"
    elif n == 56:
        assert read(root, first) == "Buongiorno"
    elif n == 60:
        assert "[source1] open at ten." in _pdf(root, first)[0] and load(root, names[1])[0]["quote"] == "open at ten."
    elif n == 81:
        assert "In-Reply-To: <edition@example.test>" in read(root, names[1]) and not result["sent"]
    elif n == 82:
        assert not result["sent"] and result["recipient"] == "Blue Team" and result["message"] == "Check the table."
    elif n == 83:
        assert "EMAIL:desk@example.test\r\n" in read(root, names[1])
    elif n == 89:
        assert result["routines"][0]["next"] == "2027-05-04" and result["routines"][0]["missed"] == 1
    elif n == 94:
        raw = input_text(root, d["source"])
        rows = result["candidates"]
        assert all(raw[r["start"]:r["end"]] == r["evidence"] for r in rows)
        if d["source"] == "source.md":
            assert [r["due"] for r in rows] == ["2027-05-03", None, None]
            assert [r["needs_review"] for r in rows] == [False, True, True]
        else:
            assert not rows
        assert not result["scheduled"]
    elif n in (95, 99):
        tasks = result["schedule"]
        assert len(tasks) == 2 and tasks[1]["end"] == "2027-05-04T09:50:00+00:00"
        assert [t["title"] for t in tasks] == (["model", "paint"] if n == 99 else ["sketch poses", "set lights"])
    elif n == 98:
        assert result["minutes"][0]["start_ms"] == 1000 and result["actions"][0]["evidence"] == "Please bring the draft."
    elif n == 124:
        assert len(result["matches"]) == 1 and result["matches"][0]["translation"] == "cielo"
    elif n == 134:
        assert result["sections"] == 2 and "clef — Pitch marker" in read(root, names[-1])
    elif n == 137:
        assert result["solution"] == "3" and result["incorrect_steps"] == [3]
    elif n == 138:
        assert [a["topic"] for a in result["plan"]] == ["ink", "cloth"]
    elif n == 144:
        db = sqlite3.connect(":memory:")
        try:
            db.deserialize((root / names[1]).read_bytes())
            assert db.execute("SELECT hue FROM palette ORDER BY id").fetchall() == [("amber",), ("blue",)]
        finally:
            db.close()
    elif n == 151:
        assert [r["estimate"] for r in result["forecast"]] == [18, 20]
    elif n == 152:
        assert result["centers"] == [2, 10] and not result["outlier_indices"]
    elif n == 156:
        expected = {"count rows": [["00023", 2], ["030", 1]], "sum": [["North", 6], ["South", 7]],
                    "average": [["North", 3], ["South", 7]], "minimum": [[2]], "maximum": [[7]]}
        assert result["read_only"] and result["rows"] == expected[d["aggregate"]]
        assert "Unit count" not in result["sql"] and "Region" not in result["sql"] and "SKU" not in result["sql"]
    elif n == 158:
        assert not result["sent"] and [a["issue"] for a in result["alerts"]] == ["missing", "range"]
    elif n == 430:
        raw = input_text(root, d["source"])
        assert 0 < len(result["excerpts"]) <= d["max_sentences"]
        assert read(root, names[1]) == "\n\n".join(raw[x["start"]:x["end"]] for x in result["excerpts"])
    else:
        raise AssertionError("Add independent output checks for this request.")


def run_case(root, case):
    from scaffold.capabilities.operations import get_tool
    from scaffold.coordinator.operation_intent import prepare
    number, utterance, *names = case
    files = []
    for name in names:
        raw = fixture(name)
        (root / name).write_bytes(raw)
        files.append({"name": name, "b64": base64.b64encode(raw).decode("ascii")})
    parsed = parse(utterance, names)
    assert parsed and parsed[0] == number
    plan = prepare("TEE, " + utterance, {"input_files": files} if files else {})
    assert plan and plan["action"] == "operation" and plan["params"]["key"] == f"HIVE-{number:03d}"
    assert plan["params"]["files"] == files and not plan["params"]["example"]
    assert plan["params"]["arguments"] == parsed[1]
    receipt = execute(get_tool(plan["params"]["key"]), parsed[1], root)
    assert receipt["scope"] == "bounded" and receipt["limits"]
    for item in files:
        assert (root / item["name"]).read_bytes() == base64.b64decode(item["b64"], validate=True)
    _verify_result(root, number, parsed[1], list(receipt["files"]))
    return receipt


@pytest.mark.parametrize("case", CASES, ids=[f"spoken-{case[0]:03d}" for case in CASES])
def test_everyday_request(case, tmp_path):
    run_case(tmp_path, case)


@pytest.mark.parametrize("words, names", [
    ('Append "ok" to this note and send it', ["a.txt"]),
    ("Give me a summary of my inbox", []),
    ("Summarize another.txt", ["a.txt"]),
    ("Summarize this PDF in 2 sentences", ["book.pdf"]),
    ("Extract due dates from this file and add to my calendar", ["note.md"]),
    ("Read the text from this screenshot", ["image.png"]),
    ("OCR this screen shot", ["image.png"]),
    ("Tesseract: this screen-capture", ["image.png"]),
    ("Tesseract: read the words on this screenshot, I don't have permission to use this screenshot", ["image.png"]),
    ('Read the words on this screen-shot, "I have permission to use this screenshot"', ["image.png"]),
    ("OCR this screenshot, I have permission to use this screenshot and then email it", ["image.png"]),
    ("OCR this screenshot, I have permission to use this screenshot", ["image.jpg"]),
    ("Tesseract: this other screenshot, I have permission to use this screenshot", ["image.png"]),
    ("Recognize text with word boxes in this screenshot", ["image.png"]),
    ("Identify the words and their positions in this screenshot", ["image.png"]),
    ("Make minutes from these captions", ["clip.vtt"]),
    ("Prepare meeting minutes from these captions, I don't have permission to use these captions", ["clip.vtt"]),
    ("Schedule project Stage on 2027-05-01 from 09:00 to 15:00 UTC with draw 30 minutes after unknown", []),
    ('Make a reminder file for "Test" on 2027-05-04 at 16:00 PST', []),
    ("Sum of Quantity in this CSV and import it", ["items.csv"]),
    ("How many rows in this CSV grouped by field; DROP table", ["items.csv"]),
    ("Turn this file into an ebook with DRM", ["a.md"]),
    ('Translate "blue" into anything', []),
    ('Write a reply to this email saying "fine"', ["note.eml"]),
    ('Send a message to "Blue" saying "Hello"', []),
    ("Make a vCard from my contacts", []),
    ("Check my steps: x = 3, y = 0", []),
])
def test_reject_unselected_actions_or_implicit_consent(words, names):
    assert parse(words, names) is None


@pytest.mark.parametrize("words, names", [
    ("Summarize this note", ["a.txt", "b.txt"]),
    ("Sum units in this CSV", ["a.csv", "b.csv"]),
    ('Create an alarm file for "Doors" on 2027-02-29 at 17:00 UTC', []),
    ('Create an alarm file for "Doors" on 2027-02-27 at 26:45 UTC', []),
])
def test_bound_ambiguity_fails_closed(words, names):
    with pytest.raises(ActionError):
        parse(words, names)


@pytest.mark.parametrize("raw", ["Amount,amount\n2,3\n", "Amount\n=4+1\n", "Amount\nNaN\n",
                                 "Amount,Key\n3\n", "Amount\n\n", "Units\n3\n", "Amount\n3\nbad\n"])
def test_invalid_csv_never_returns_a_partial_result(tmp_path, raw):
    from scaffold.capabilities.operations import get_tool
    (tmp_path / "raw.csv").write_bytes(raw.encode())
    with pytest.raises(ValueError):
        get_tool("HIVE-156").run({"source": "raw.csv", "column": "Amount", "aggregate": "sum"}, tmp_path)
    assert list(tmp_path.iterdir()) == [tmp_path / "raw.csv"]


@pytest.mark.parametrize("number, settings", [(52, {}), (94, {}), (430, {"max_sentences": 2})])
def test_selected_text_requires_unambiguous_encoding(number, settings, tmp_path):
    from scaffold.capabilities.operations import get_tool
    from scaffold.capabilities.core import Blocked
    (tmp_path / "raw.md").write_bytes(b"\xffunmarked")
    with pytest.raises(Blocked, match="UTF-8"):
        get_tool(f"HIVE-{number:03d}").run({**settings, "source": "raw.md"}, tmp_path)
    assert list(tmp_path.iterdir()) == [tmp_path / "raw.md"]


def test_unrepresentable_pdf_text_never_silently_replaced(tmp_path):
    from scaffold.capabilities.operations import get_tool
    from scaffold.capabilities.core import Blocked
    (tmp_path / "notes.md").write_text("Draft こんにちは", encoding="utf-8")
    with pytest.raises(Blocked, match="Word"):
        get_tool("HIVE-043").run({"source": "notes.md", "format": "pdf"}, tmp_path)
    assert not (tmp_path / "document.pdf").exists()
