"""English requests must resolve to real tools and satisfy the independent file checks."""
from __future__ import annotations

import base64
from hashlib import sha256
import json
from zipfile import ZipFile

import pytest

from scaffold.capabilities.execution import execute
from scaffold.capabilities.office_language import parse
from scaffold.capabilities.productivity_base import load, read
from scaffold.capabilities.productivity_docs import _form_example, _pdf, _simple, docx_text
from scaffold.capabilities.productivity_xlsx import Formula, read_book, write_book
from scaffold.creative.design import ActionError


# These are complete user utterances paired only with output IDs and selected names.
# No tool examples or stored settings may be substituted for their requested inputs.
CASES = (
    (7, "Give me 12 random numbers between 3 and 9"),
    (12, "Convert ff from hexadecimal to binary"),
    (12, "Re-encode this file from UTF-8 to UTF-16", "north.txt"),
    (15, 'Make a print preview of this file titled "Reading copy"', "north.txt"),
    (21, 'Make a copy of this file called "Order 93.txt"', "north.txt"),
    (22, 'Find files with "North" in their names', "north.txt", "west.odt"),
    (23, "Please zip these files", "north.txt", "field.md"),
    (23, "Extract the contents of this archive", "notes.zip"),
    (24, "Calculate the SHA-512 checksum of this file", "west.odt"),
    (24, "Hash today's file.bin with BLAKE2b", "today's file.bin"),
    (25, "Find exact duplicates among these files", "abstract.xyz", "west.odt"),
    (26, "How big are these files?", "north.txt", "west.odt"),
    (27, 'Number my files with the prefix "Sketch"', "north.txt", "field.md"),
    (30, "Back up my files as version 18 and keep the last 3 versions", "north.txt", "field.md"),
    (35, "Show me the metadata for the selected files", "north.txt", "west.odt"),
    (38, 'Search inside this zip for "arrival"', "notes.zip"),
    (41, 'Replace "seven" with "eight" in the attached file', "north.txt"),
    (41, 'Change "two" to "three" in "Two plus two."'),
    (42, 'Create a Word document titled "Review" containing "Inspect the café signs."'),
    (42, "Convert this Markdown to Word", "field.md"),
    (42, "Convert the attached file to DOCX", "north.txt"),
    (42, "Convert this PDF to a text-only Word document", "south.pdf"),
    (43, "Extract the text from this PDF", "north.pdf"),
    (43, "Read this PDF", "south.pdf"),
    (43, "Turn my Word document into a PDF", "supplies.docx"),
    (43, "Convert this text file into PDF", "north.txt"),
    (43, 'Make a PDF titled "On location": "Check labels first."'),
    (44, 'Merge "south.pdf" and "north.pdf" into one PDF', "north.pdf", "south.pdf"),
    (44, "Extract pages 2, 1 from my PDF", "north.pdf"),
    (44, "Keep pages 1 through 2 of this file", "north.pdf"),
    (45, 'Fill the field "name" in this PDF form with "Casey"', "form.pdf"),
    (46, 'Create a five-slide presentation titled "Film": "Start": "A"; "Gear": "B"; "Set": "C"; "Sound": "D"; "End": "E"'),
    (48, "Compare the selected files", "north.txt", "south.txt"),
    (48, 'Compare "First version." with "Second version."'),
    (49, 'Convert “Plan 3.md” into HTML', "Plan 3.md"),
    (49, 'Render Markdown as HTML: "# Welcome\n\nNew plans."'),
    (51, 'Make a book proof titled "Studio": "Open the doors"; "Turn on lights"'),
    (53, "Make this scanned PDF searchable", "scan.pdf"),
    (54, 'Draft a letter to "The studio" from "Alex" about "New lens" including "Meet at nine", "Bring a bag"'),
    (55, "Proofread my text file", "draft.txt"),
    (55, 'Proofread this: "The the  project is ready ."'),
    (58, "Generate API docs for this Python module", "sample.py"),
    (61, "Make a spreadsheet with columns Item and Units, total Units: Paper 7, Pens 5"),
    (62, "What percentage is 36 of 240?"),
    (63, "Make a budget for 2027-04: income Sales $1,500, costs Paper $40 and Postage $22.37"),
    (64, 'Log an expense of $83.59 at "Shop" on 2027-02-08 under "Fixtures"'),
    (65, "Estimate monthly payments on a $12,000 loan at 4.5% APR for 3 years"),
    (66, "Calculate compound interest on $1,000 at 4% compounded quarterly for 5 years"),
    (67, "Compare bank statements in these files", "bank-a.csv", "bank-b.csv"),
    (68, "Group spending by category: Rent $12.50, Supplies $8.15, Rent $4"),
    (69, "Clean my inventory table: sketch 4, canvas 9, SKETCH 3"),
    (70, "Convert my CSV to Excel", "packing.csv"),
    (70, "Convert this CSV to JSON with columns label as text, quantity as integer, ready as boolean", "sales.csv"),
    (70, "Turn this JSON into a spreadsheet", "sales.json"),
    (70, "Save this workbook as a CSV file", "plain.xlsx"),
    (71, "Check inventory counts: expected SK1 20, SK2 25, counted SK1 21, SK2 19"),
    (72, 'Draft a USD invoice for "Cedar": 2 "Tripod" at $15.49 each and 3 "Lens" at $9.50 each with 7.25% tax'),
    (72, 'Prepare a quote for "Mila" in EUR: 4 "Paper" at 3.20 each with 0% sales tax'),
    (77, "Explain the formulas in this spreadsheet", "math.xlsx"),
    (84, 'Create a calendar event called "Studio tour" on 2027-04-03 at 10:30 UTC for 45 minutes'),
    (85, "Can you make a checklist: charge batteries, pack lenses and test the lights?"),
    (85, 'Make a checklist due 2027-09-14: "Sand, paint and seal", "Mount hardware"'),
    (85, 'Make a checklist: "One" due 2028-02-29, "Two"'),
    (87, 'Create a note called "Ideas" in notebook "Studio": "Try another lens."'),
    (88, "Log my time for Art on 2027-01-15 from 10:45 to 12:00 UTC"),
    (97, 'Prepare a 30-minute meeting agenda for "Launch": Planning 10 minutes, Setup 15 minutes'),
    (121, 'Make an offline reader for my Markdown file called "Guide"', "field.md"),
    (122, 'Make flashcards for 2027-04-03: "Ports": "2"; "Doors": "4"'),
    (123, 'Check my typing speed against "Open the book", I typed "Open the bok" in 7 seconds'),
    (125, "Plot y = x^2 - 2x + 1 from -2 to 5"),
    (126, "Draw a triangle with sides 3, 4 and 5"),
    (131, "Make a large print copy of this file at 175% with black text on white", "north.txt"),
    (133, 'Create a quiz on "Art" from "Canvas: painting surface\nPalette: color range"'),
    (147, "What is the median of 3, 5, 2, 9 and 8?"),
    (148, 'Make a histogram with 3 bins called "Shipping" of "Days": 1, 2, 4, 5, 6'),
    (148, 'Make a line chart titled "Stock" for "Count": 22, 4, 18'),
    (149, 'Create a dashboard called "Purchases": "West": "Paint": 45; "East": "Paper": 55'),
    (150, "Fit a linear regression for x = 0, 1, 2 and y = 3, 5, 7"),
    (157, 'What is the average of "Orders": 12, 20, 13?'),
    (421, 'Find the exact word "Garden" in these files', "north.txt", "field.md"),
    (422, 'Search my notes for "garden opening"', "north.txt", "field.md"),
    (425, 'Save a prompt named digest: "List three key facts and quote the source."'),
    (428, "According to these notes, when is the garden opening?", "north.txt", "field.md"),
    (429, 'Extract the fields "Color" and "Venue" from my notes', "field.md", "north.txt"),
    (441, "Differentiate 4x^3 - 7x + 2"),
    (441, "Integrate 5x² + 2x"),
    (442, "Find a root of x^2 - 2 between 0 and 2"),
    (451, "Show a qubit rotation by 90 degrees"),
    (452, "Draw a water molecule"),
    (483, "Adjust local stock for SK1 from 20 by -3"),
    (484, 'Draft a product listing for "Picture frame" with SKU PIC9 at USD 18.95, stock 6'),
    (487, "Calculate gross pay for Art for 44 hours at $21.50 per hour with overtime after 40 hours at 1.5x"),
    (489, 'Compare unit prices in USD: "A": 2 kg for 18.50 versus "B": 500 g for 4.00'),
    (494, "Analyze campaign cards on 2027-04-03: 500 impressions, 50 clicks, 6 conversions and $25 spent"),
    (585, 'Search the HIVE catalog for "HIVE-070"'),
)


def _inputs(root, names):
    from scaffold.capabilities.productivity_docs import fixture_image, render_docx
    for name in names:
        file = root / name
        if name == "form.pdf":
            _form_example(root)
        elif name == "scan.pdf":
            fixture_image(["Camera shop", "Studio desk"]).save(file, format="PDF", resolution=144)
        elif name.endswith(".pdf"):
            _simple(root, name, "", ["North", "East"] if name.startswith("north") else ["South"], per_page=1)
        elif name == "notes.zip":
            with ZipFile(file, "x") as z:
                z.writestr("text/a.txt", "The train arrival is at seven.")
        elif name == "supplies.docx":
            render_docx(root, name, "Supplies", ["Two boxes of pencils."])
        elif name == "math.xlsx":
            write_book(root, name, {"Data": [["Items"], [7], [2], [Formula("SUM(A2:A3)", 9)]]})
        elif name == "plain.xlsx":
            write_book(root, name, {"Data": [["Code", "Quantity"], ["0021", 7]]})
        else:
            data = {
                "abstract.xyz": "unusual data", "west.odt": "unusual data", "today's file.bin": "new data",
                "north.txt": "The garden opening is at seven.\nVenue: North\n", "south.txt": "Arrival is at eight.\n",
                "field.md": "# Studio\n\nColor: Red\nVenue: South\n", "Plan 3.md": "# Welcome\n\nNew plans.",
                "draft.txt": "The the  project is ready .",
                "sample.py": 'def count(orders):\n    """Count pending orders."""\n    return len(orders)\n',
                "packing.csv": "Item name,Code,Amount\nLens,00201,9\n", "sales.csv": "label,quantity,ready\nPaper,13,true\n",
                "sales.json": '[{"label":"Paper","quantity":13,"ready":true}]',
                "bank-a.csv": "reference,date,cents\nA1,2027-03-08,2800\nB2,2027-03-08,500\n",
                "bank-b.csv": "reference,date,cents\nA1,2027-03-08,2800\nB2,2027-03-08,900\n",
            }[name]
            file.write_bytes(data.encode("utf-8"))


def _request(root, case):
    from scaffold.coordinator.operation_intent import prepare
    number, request, *names = case
    _inputs(root, names)
    fields = [{"name": name, "b64": base64.b64encode((root / name).read_bytes()).decode("ascii")} for name in names]
    parsed = parse(request, names)
    assert parsed and parsed[0] == number
    plan = prepare("TEE, " + request, {"input_files": fields} if fields else {})
    assert plan and plan["action"] == "operation" and plan["params"]["key"] == f"HIVE-{number:03d}"
    assert not plan["params"]["example"] and plan["params"]["files"] == fields
    assert plan["params"]["arguments"] == parsed[1]
    return parsed[1]


def _check_semantics(root, n, data, names):
    # The shared executor has already re-read and checked all declared artifacts.
    # Assert independent expected facts here so a different but valid job can't pass.
    first = names[0]
    result = load(root, first) if first.endswith(".json") else None
    if n == 7:
        assert len(result["numbers"]) == 12 and all(3 <= v <= 9 for v in result["numbers"])
    elif n == 12:
        if data["kind"] == "text":
            assert (root / names[-1]).read_bytes().decode("utf-16") == read(root, "north.txt")
        else:
            assert result["output"] == "11111111"
    elif n == 15:
        assert not result["spooled"] and result["pages"] == 1
    elif n == 21:
        assert read(root, "Order 93.txt") == read(root, "north.txt")
    elif n == 22:
        assert result["matches"] == ["north.txt"]
    elif n == 23:
        if "archive" in data:
            assert "arrival" in read(root, "extracted/text/a.txt")
        else:
            with ZipFile(root / first) as archive:
                assert set(archive.namelist()) == {"field.md", "north.txt"}
    elif n == 24:
        assert result["algorithm"] in ("sha512", "blake2b") and len(result["digest"]) == 128
    elif n == 25:
        assert result["groups"] == [["abstract.xyz", "west.odt"]] and not result["deleted"]
    elif n == 26:
        assert result["folders"]["."]["logical_bytes"] == sum((root / name).stat().st_size for name in data["files"])
    elif n == 27:
        assert sorted(result["reverse"]) == ["renamed/Sketch-001.md", "renamed/Sketch-002.txt"]
    elif n == 30:
        with ZipFile(root / first) as archive:
            manifest = json.loads(archive.read("manifest.json"))
            assert manifest["keep_last"] == 3 and manifest["version"] == 18
    elif n == 35:
        assert {v["path"] for v in result["files"]} == {"north.txt", "west.odt"}
    elif n == 38:
        assert result["first_matches"][0]["text"] == "arrival"
    elif n == 41:
        assert "eight" in read(root, first) or read(root, first) == "Two plus three."
    elif n == 42:
        assert any(value in docx_text(root, first) for value in ("café", "Studio", "garden opening", "South"))
    elif n == 43:
        if first.endswith(".txt"):
            assert read(root, first) == "North\n\nEast"
        elif first.endswith(".json"):
            assert result["pages"] == ["South"]
        else:
            assert any(key in _pdf(root, first)[0] for key in ("labels", "garden", "pencils"))
    elif n == 44:
        assert _pdf(root, first) in (["South", "North", "East"], ["East", "North"], ["North", "East"])
    elif n == 45:
        assert b"/V (Casey)" in (root / first).read_bytes()
    elif n == 46:
        assert "Start" in read(root, first) and "Film" in read(root, first)
    elif n == 48:
        assert "-" in read(root, first) and "+" in read(root, first)
    elif n == 49:
        assert '<h1 id="welcome">Welcome</h1>' in read(root, first)
    elif n == 51:
        assert "Open the doors" in _pdf(root, first)[0]
    elif n == 53:
        assert "studio" in _pdf(root, first)[0].lower()
    elif n == 54:
        assert "Dear The studio" in read(root, first) and "Alex" in read(root, first)
    elif n == 55:
        assert read(root, first) == "The project is ready."
    elif n == 58:
        assert "count(orders)" in read(root, first)
    elif n == 61:
        assert read_book(root, first)[0]["Table!B4"] == 12
    elif n == 62:
        assert result["percent"] == "15.0000"
    elif n == 63:
        assert result["remaining_cents"] == 143763
    elif n == 64:
        assert result["total_cents"] == 8359
    elif n == 65:
        import csv
        rows = list(csv.DictReader(read(root, first).splitlines()))
        assert len(rows) == 36 and rows[-1]["balance_cents"] == "0"
    elif n == 66:
        assert result["periods"] == 20 and result["final_cents"] == 122019
    elif n == 67:
        assert result["matched"] == ["A1"] and result["differences"][0]["reference"] == "B2"
    elif n == 68:
        assert result["pivot"]["Rent"] == 1650 and result["total_cents"] == 2465
    elif n == 69:
        assert result["clean"] == {"SKETCH": 4, "CANVAS": 9} and result["rejected"][0]["row"] == 3
    elif n == 70:
        if first.endswith(".xlsx"):
            cells, formulas = read_book(root, first)
            assert not formulas and (cells["Data!B2"] == "00201" or cells["Data!C2"] is True)
        elif first.endswith(".csv"):
            assert "0021,7" in read(root, first)
        else:
            assert result == [{"label": "Paper", "quantity": 13, "ready": True}]
    elif n == 71:
        assert result["variance"] == {"SK1": 1, "SK2": -6}
    elif n == 72:
        assert result["status"] == "draft" and result["total_cents"] == {"USD": 6379, "EUR": 1280}[result["currency"]]
    elif n == 77:
        assert result["formulas"][0]["value"] == 9
    elif n == 84:
        assert "20270403T103000Z" in read(root, first) and "20270403T111500Z" in read(root, first)
    elif n == 85:
        assert result["tasks"] == data["tasks"] and "[ ]" in read(root, "checklist.txt")
    elif n == 87:
        assert "Try another lens." in read(root, "note-1.txt")
    elif n == 88:
        assert result["project_seconds"] == {"Art": 4500}
    elif n == 97:
        assert result["remaining_minutes"] == 5
    elif n == 121:
        assert result["chapters"] == ["Studio"]
    elif n == 122:
        assert "Ports" in read(root, names[-1]) and "Doors" in read(root, names[-1])
    elif n == 123:
        assert result["edits"] == 1
    elif n == 125:
        assert result["real_roots"] == [1]
    elif n == 126:
        assert result["area"] == pytest.approx(6)
    elif n == 131:
        assert result["zoom"] == 175 and result["contrast"] == 21
    elif n == 133:
        assert result["cards"][1]["answer"] == "color range"
    elif n == 147:
        assert result["median"] == 5
    elif n == 148:
        assert result.get("counts") == [2, 1, 2] or result.get("values") == [22, 4, 18]
    elif n == 149:
        assert result["grand_total"] == 100
    elif n == 150:
        assert result["slope"] == 2 and result["intercept"] == 3
    elif n == 157:
        assert result["statistics"]["mean"] == 15
    elif n == 421:
        assert result["hits"][0]["spans"][0]["quote"] == "garden"
    elif n == 422:
        assert result["ranked"][0]["id"] == "doc1"
    elif n == 425:
        assert result["versions"][0]["id"] == "digest" and result["activated"] is False
    elif n == 428:
        assert result["quote"]["answer"] == "The garden opening is at seven."
    elif n == 429:
        assert "Red" in json.dumps(result["documents"][0]["facts"])
    elif n == 441:
        assert result["coefficients"] in (["-7", "0", "12"], ["0", "0", "1", "5/3"])
    elif n == 442:
        assert result["x"] == pytest.approx(2**.5)
    elif n == 451:
        assert result["probabilities"]["0"] == pytest.approx(.5)
    elif n == 452:
        assert "water" in read(root, names[-1])
    elif n == 483:
        assert result["closing"]["SK1"] == 17
    elif n == 484:
        assert not result["published"] and result["listings"][0]["price_cents"] == 1895
    elif n == 487:
        assert result["gross_cents"] == 98900 and result["review_required"]
    elif n == 489:
        assert result["ranked"][0]["source"] == "B"
    elif n == 494:
        assert result["click_rate"] == "0.100000" and result["conversion_per_click"] == "0.120000"
    elif n == 585:
        assert result["runtime_tested"] is False and any(row["id"] == "HIVE-070" for row in result["results"])
    else:
        raise AssertionError("Add an independent semantic check")


def run_case(root, case):
    from scaffold.capabilities.operations import get_tool
    data = _request(root, case)
    number = case[0]
    original = {n: sha256((root / n).read_bytes()).hexdigest() for n in case[2:]}
    receipt = execute(get_tool(f"HIVE-{number:03d}"), data, root)
    assert receipt["scope"] == "bounded" and receipt["limits"]
    assert all(sha256((root / n).read_bytes()).hexdigest() == h for n, h in original.items())
    _check_semantics(root, number, data, list(receipt["files"]))
    return receipt


@pytest.mark.parametrize("case", CASES, ids=[f"english-{row[0]:03d}" for row in CASES])
def test_english_to_verified_artifact(case, tmp_path):
    run_case(tmp_path, case)


@pytest.mark.parametrize(("text", "files"), [
    ("Upload this file to my account", ["budget.txt"]),
    ("Unzip the file and run the installer", ["tools.zip"]),
    ("Extract the PDF then email it", ["private.pdf"]),
    ("Convert this CSV to Excel then remove the original", ["sheet.csv"]),
    ("Convert this CSV to Excel and delete the original", ["sheet.csv"]),
    ("Convert this CSV to Excel and issue a refund", ["sheet.csv"]),
    ("Convert this CSV to Excel but only use half the rows", ["sheet.csv"]),
    ("Convert this CSV to Excel", ["a.csv", "wrong.txt"]),
    ("Convert my workbook to JSON", ["sheet.csv"]),
    ("Convert this CSV to Excel", []), ("Convert this PDF to Excel", ["a.pdf"]),
    ("Hash this file", ["../a.txt"]), ("Hash this file", [r"C:\source.txt"]),
    ("Check the SHA-256 of abc.txt", ["other.txt"]), ("Hash this file", ["a/b.txt"]),
    ("Hash this file", ["CON.txt"]), ("Hash this file", ["file.txt:stream"]),
    ("Hash this file", [".hidden.txt"]), ("Hash this file", ["A.txt", "a.txt"]),
    ("Hash this file", ["x\u202ey.txt"]), ("Hash this file", ["a\0b.txt"]),
    ("Zip these files", ["first.txt", "second.exe"]), ("Zip these files", ["a.zip"]),
    ("Zip these files", ["a.txt", "a.txt"]), ("Zip these files", ["ü.txt", "Ü.txt"]),
    ("Merge these PDFs", ["a.pdf", "b.zip"]),
    ('Merge "b.pdf" and "b.pdf"', ["a.pdf", "b.pdf"]),
    ("Extract pages one and 2 from this PDF", ["draft.pdf"]),
    ('Fill and sign this PDF', ["form.pdf"]), ('Fill field "name" with "One" and submit', ["form.pdf"]),
    ('Use this CSV as a shell command', ["sheet.csv"]),
    ("Read my personal files", []), ("Search all drives for cottage", []),
    ('Find "build" in this file', ["folder.pdf"]), ('Read out "secret" and send it', []),
    ('Generate an example of a checklist', []), ('Set an alarm every day', []),
    ('Make a checklist from my latest email', []), ('Make a checklist with these files', ["a.csv"]),
    ('Make a checklist: pack, then send a message to Saul', []),
    ('Make a checklist: "first" and "second" then erase my notes', []),
    ('Save a prompt named cmd: $(whoami)', []), ('Make a PDF saying "x" or "y"', []),
    ('Create a word document: "incomplete quote', []),
    ('Replace "old" with "new" everywhere on disk', []),
    ('Hash this file; ping google.com', ["data.dat"]),
    ('Send an invoice to "Cedar" for $25', []), ('Pay "Cedar" 25 USD', []),
    ('Estimate compound interest on $12.235 at 9% compounded monthly for 5 years', []),
    ('Calculate gross pay for real account', []), ('Calculate the percentage of infinity', []),
    ('Calculate the median of 1, not-a-number, 3', []),
    ('Differentiate 2x^(1/2)', []), ('Integrate x + alert(1)', []),
    ('Plot 3 * x^5 from -2 to 4', []), ('Differentiate 2 3x', []),
    ('Differentiate ' + '1' * 5000, []), ('Do not hash this file', ["x.txt"]),
    ('Create an executable spreadsheet from this csv', ["x.csv"]),
    ('Search for memories in another profile', []),
    ("Import the calendar event and notify people", []),
])
def test_reject_unselected_unsupported_and_remote_requests(text, files):
    assert parse(text, files) is None


@pytest.mark.parametrize(("text", "files"), [
    ("Convert this CSV to Excel", ["one.csv", "two.csv"]),
    ("Merge PDF files", ["a.pdf"]),
    ('Keep pages 3 through 1 from this PDF', ["note.pdf"]),
    ('Keep page 41 from this PDF', ["note.pdf"]),
    ('Keep page 0 from this PDF', ["note.pdf"]),
    ('Convert this CSV to JSON with columns id: int, ID: text', ["table.csv"]),
    ('Make a copy of this file called "../new.txt"', ["data.txt"]),
    ('Make a copy of this file called "other.exe"', ["data.txt"]),
    ('Make a checklist for 2027-02-29: pack', []),
    ('Make a checklist: finish due tomorrow', []),
    ('Make an invoice', []),
    ('Draft an invoice for "Cedar": 2 "Tripod" at 9.75 with 5% tax', []),
    ('Calculate compound interest on $700 at 6% for 3 years', []),
    ('Draw a triangle with sides 1, 2 and 9', []),
])
def test_ambiguity_is_explicit_and_does_not_echo_input(text, files):
    with pytest.raises(ActionError) as err:
        parse(text, files)
    assert 20 < len(str(err.value)) <= 140 and not any(name in str(err.value) for name in files)


def test_literal_text_remains_data_and_only_picker_can_supply_names(monkeypatch):
    import builtins
    import os
    import subprocess

    def no_io(*args, **kwargs):
        raise AssertionError("Parser did I/O")

    from scaffold.capabilities import office_tools_files  # pre-load the constant extension sets
    assert office_tools_files.MAX_FILES >= 16
    monkeypatch.setattr(builtins, "open", no_io)
    monkeypatch.setattr(os, "open", no_io)
    monkeypatch.setattr(subprocess, "Popen", no_io)
    assert parse('Create a Word document saying "Send a letter.\\nCheck, then delete temp files."'.replace("\\n", "\n"), []) == (
        42, {"template": "document", "text": "Send a letter.\nCheck, then delete temp files."})
    assert parse('Convert "Résumé.csv" to Excel', ["RÉSUMÉ.CSV"]) == (
        70, {"source": "RÉSUMÉ.CSV", "schema_mode": "preserve", "format": "xlsx"})
    assert parse("Compare 'B.TXT' and 'A.TXT'", ["a.txt", "b.txt"]) == (
        48, {"source": "b.txt", "revision_source": "a.txt"})
    assert parse('Search "journal.md" for "Petal"', ["JOURNAL.md"])[0] == 421
