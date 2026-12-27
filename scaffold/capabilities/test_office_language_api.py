"""Exercise real authenticated planning, gated confirmation, execution and download."""
from __future__ import annotations

from base64 import b64encode
from hashlib import sha256
import json
import time

from scaffold.capabilities.productivity_docs import _pdf, _simple
from scaffold.capabilities.productivity_xlsx import read_book
from scaffold.coordinator.test_routes_comp import HIVE, USER, client


def _input(name, data):
    return {"name": name, "b64": b64encode(data).decode("ascii")}


def _approved(c, text, *, input_files, hidden):
    # Cold starts for the isolated reader may exceed the short creator test's
    # polling window. Keep the real admission, job and download path intact.
    plan = c.post("/api/comp/intent/compose", headers=USER, json={"text": text, "input_files": input_files})
    assert plan.status_code == 200, plan.text
    body = plan.json()
    assert body["model_calls"] == 0 and body["graph"]["intent"]["raw_dialogue"] == ""
    assert plan.headers["cache-control"] == "no-store, private" and body["data_class"] == "P0"
    assert all(value not in plan.text for value in hidden)
    for saved in c.state_dir.rglob("plans/*.json"):
        assert all(value not in saved.read_text("utf-8") for value in hidden)
    fields = {"proposal_id": body["t2_proposal"]["id"], "plan_sha256": body["plan_sha256"]}
    confirm = "/api/comp/intent/confirm"
    assert c.post(confirm, headers=USER, json={**fields, "input_modality": "voice"}).status_code == 403
    approval = c.post(confirm, headers=USER, json={**fields, "input_modality": "keyboard"})
    assert approval.status_code == 200, approval.text
    assert all(value not in approval.text for value in hidden)
    url = "/api/comp/intent/jobs/" + approval.json()["task_id"]
    deadline = time.monotonic() + 180
    while True:
        response = c.get(url, headers=USER)
        assert response.status_code == 200 and all(value not in response.text for value in hidden)
        task = response.json()["task"]
        if task["state"] not in {"queued", "running"}:
            break
        assert time.monotonic() < deadline, task
        time.sleep(.15)
    assert task["state"] == "done" and "recipe" not in task, task
    output = c.get(url + "/output", headers=USER)
    assert output.status_code == 200 and sha256(output.content).hexdigest() == task["outputs"][0]["sha256"]
    return task, output.content


def test_selected_csv_and_pdf_flows(client, tmp_path):
    selected = _input("Private summer orders.csv", 'Item,SKU,Qty\r\nCafé,00127,5\r\nNote,=2+2,4\r\n'.encode("utf-16"))
    refused = client.post("/api/comp/intent/compose", headers=HIVE,
                          json={"text": "Convert this CSV to Excel", "input_files": [selected]})
    assert refused.status_code == 403
    task, raw = _approved(client, "TEE, please convert this CSV to Excel.", input_files=[selected],
                          hidden=(selected["name"], selected["b64"], "00127"))
    assert "HIVE-070" in task["goal"]
    (tmp_path / "returned.xlsx").write_bytes(raw)
    cells, formulas = read_book(tmp_path, "returned.xlsx")
    assert not formulas and cells["Data!A2"] == "Café" and cells["Data!B2"] == "00127" and cells["Data!B3"] == "=2+2"
    inputs = []
    for filename, lines in [("private north.pdf", ["Blue Finch", "Garden Visit"]), ("private south.pdf", ["Close Studio"])]:
        _simple(tmp_path, filename, "", lines, per_page=1)
        inputs.append(_input(filename, (tmp_path / filename).read_bytes()))
    task, raw = _approved(client, "TEE, merge these PDFs into one PDF.", input_files=inputs,
                          hidden=tuple(value for item in inputs for value in item.values()))
    assert "HIVE-044" in task["goal"]
    (tmp_path / "returned.pdf").write_bytes(raw)
    assert _pdf(tmp_path, "returned.pdf") == ["Blue Finch", "Garden Visit", "Close Studio"]
    snapshot = json.dumps(client.get("/api/snapshot", headers=USER).json())
    assert all(row["name"] not in snapshot and row["b64"] not in snapshot for row in [selected, *inputs])


def test_no_guess_no_action_and_no_hidden_second_step(client):
    selected = _input("only.csv", b"Title,Count\nRed,7\n")
    for words in ("Convert other.csv to Excel", "Convert this CSV to Excel and send it",
                  "Do not convert this CSV to JSON", "Use the first page from this PDF"):
        reply = client.post("/api/comp/intent/compose", headers=USER, json={"text": words, "input_files": [selected]})
        assert reply.status_code == 400 and selected["b64"] not in reply.text
    assert not list(client.state_dir.rglob("plans/*.json"))


def test_screenshot_text_and_word_boxes_have_distinct_authorized_offers(client):
    from scaffold.capabilities.test_office_language_everyday import fixture
    selection = _input("private-note.png", fixture("panel.png"))
    asks = ("Read the text from this screenshot", "Recognize text in this screenshot",
            "Identify the words and their positions in this screenshot", "Recognize text with word boxes in this screenshot",
            "OCR this screenshot", "Read the words on this screen shot", "Extract words from this screen-shot",
            "Use Tesseract to read the words in this screen capture", "Tesseract: read the text on this screenshot",
            "Tesseract: this screen-capture")
    for words in (*asks, "Read the words on this screenshot, I don't have permission to use this screenshot",
                  'OCR this screenshot, "I have permission to use this screenshot"'):
        rejected = client.post("/api/comp/intent/compose", headers=USER,
                               json={"text": "TEE, " + words, "input_files": [selection]})
        assert rejected.status_code in (400, 403) and "t2_proposal" not in rejected.text
        assert all(value not in rejected.text for value in selection.values())
    assert not list(client.state_dir.rglob("plans/*.json"))
    cases = [(w + ", I have permission to use this screenshot", "HIVE-018") for w in asks]
    cases.extend([("Read the label in this image", "Tesseract"), ("Tesseract: read the label on this photo", "Tesseract")])
    for words, label in cases:
        request = {"text": "TEE, " + words, "input_files": [selection]}
        reply = client.post("/api/comp/intent/compose", headers=USER, json=request)
        assert reply.status_code == 200 and reply.json()["requires_approval"] and reply.json()["model_calls"] == 0
        assert label in reply.text and "Qwen" not in reply.text
        assert ("HIVE-018" in reply.text) == (label == "HIVE-018")
        assert all(value not in reply.text for value in selection.values())


def test_complete_markdown_to_word_pdf_and_excerpts(client, tmp_path):
    from scaffold.capabilities.productivity_archive import read_archive
    from scaffold.capabilities.productivity_docs import docx_text
    from scaffold.capabilities.test_office_language_everyday import fixture

    raw = fixture("plan.md")
    selected = _input("Selected brief.md", raw)
    origin = raw.decode("utf-8")
    hidden = (selected["name"], selected["b64"], "Preserve (every) section")
    for number, words in [(430, "Summarize this document"), (42, "Turn this Markdown file into a Word document"),
                          (43, "Create a PDF from this file")]:
        task, data = _approved(client, "TEE, " + words, input_files=[selected], hidden=hidden)
        assert f"HIVE-{number:03d}" in task["goal"]
        name = task["outputs"][0]["name"]
        path = tmp_path / name
        path.write_bytes(data)
        if number == 430:
            bundle = read_archive(path, max_files=3, max_total=1 << 20)
            rows = json.loads(bundle["results/knowledge-430.json"])["excerpts"]
            assert 0 < len(rows) <= 3 and all(origin[x["start"]:x["end"]] == x["quote"] for x in rows)
        elif number == 42:
            expected = origin.replace("# ", "", 1).replace("- Keep", "• Keep")
            assert docx_text(tmp_path, name).split() == expected.split()
        else:
            pages = _pdf(tmp_path, name)
            assert len(pages) == 2 and " ".join(pages).split() == origin.split()
