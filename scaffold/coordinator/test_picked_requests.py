"""Whole-prompt and approval-bound private-file regressions. Generated data only."""
import base64
from io import BytesIO
import json
import secrets
from zipfile import ZipFile

import pytest

from scaffold.capabilities.test_business_language import PROMPTS as BUSINESS, SPOKEN, file_data
from scaffold.creative.design import ActionError
from .operation_intent import describe, resolve_request, run

PAIRS = {
    28: ("Merge these two ZIP snapshots keeping conflicts separate", ["first.zip", "second.zip"]),
    29: ("Encrypt this file with my separate key file", ["report.txt", "vault.key"]),
    40: ("Combine these two project ZIP files for review", ["one.zip", "two.zip"]),
    86: ("Encrypt my journal entry using my local key file", ["journal.md", "vault.key"]),
}


def selected(**files):
    return {"input_files": [{"name": name, "b64": base64.b64encode(raw).decode()} for name,raw in files.items()]}


def archive(files):
    blob = BytesIO()
    with ZipFile(blob, "w") as z:
        for name, data in files.items():
            z.writestr(name, data)
    return blob.getvalue()


def recipe(n, words, body):
    req = resolve_request("TEE, " + words, body)
    assert req["action"] == "operation" and req["params"]["key"] == f"HIVE-{n:03d}"
    assert req == resolve_request(f"HIVE-{n:03d}: {words}", body)
    assert not req["params"]["example"]
    return req["params"]


@pytest.mark.parametrize("n", sorted(PAIRS))
def test_copy_pair_delivery(n, tmp_path):
    words, names = PAIRS[n]
    if n == 28:
        values = [archive({"note.md": "a", "clash.md": "x"}), archive({"story.md": "b", "clash.md": "y"})]
    elif n == 40:
        values = [archive({"main.py": "raise RuntimeError('not executed')"}), archive({"ui.css": "*{}"})]
    else:
        values = [b"  selected only\n\t", secrets.token_bytes(32)]
    params = recipe(n, words, selected(**dict(zip(names,values))))
    assert all(f not in describe(params) for f in names)
    output = run(params, tmp_path, lambda: False)
    assert output.is_file() and list(tmp_path.iterdir()) == [output]
    if n in (29, 86):
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM
        assert values[1] not in output.read_bytes()
        filename, aad = (("encrypted.enc", b"HIVE-file-v1") if n == 29 else ("journal.md.enc", b"journal.md.enc"))
        if output.suffix == ".zip":
            with ZipFile(output) as z:
                assert set(z.namelist()) == {"results/" + filename, "hive-result.json"}
                content = z.read("results/" + filename)
        else:
            content = output.read_bytes()
        assert AESGCM(values[1]).decrypt(content[:12], content[12:], aad) == values[0]
    elif n == 28:
        with ZipFile(output) as z:
            assert json.loads(z.read("results/file-report-028.json"))["conflicts"] == ["clash.md"]
            assert not any(name.endswith("clash.md") for name in z.namelist())
            for side in ("left", "right"):
                assert z.read(f"results/merged-{side}/story.md") == b"b"
                assert z.read(f"results/merged-{side}/note.md") == b"a"
    else:
        with ZipFile(output) as z:
            assert json.loads(z.read("results/projects.json"))["build_executed"] is False
            with ZipFile(BytesIO(z.read("results/backup.zip"))) as backup:
                assert set(backup.namelist()) == {"left/main.py", "right/ui.css"}


@pytest.mark.parametrize("n", sorted(BUSINESS))
def test_business_from_one_selected_file(n, tmp_path):
    raw = json.dumps(file_data(n, tmp_path)).encode()
    params = recipe(n, BUSINESS[n], selected(**{"records.json": raw}))
    assert "records.json" not in describe(params)
    output = run(params, tmp_path, lambda: False)
    assert output.is_file() and list(tmp_path.iterdir()) == [output]


@pytest.mark.parametrize("n", sorted(SPOKEN))
def test_no_file_spoken_business(n):
    recipe(n, SPOKEN[n], {})


@pytest.mark.parametrize("n", [28, 40])
@pytest.mark.parametrize("member", ["nested/file.txt", "../outside.txt", "C:/trace.txt", "vault.key"])
def test_reject_folder_or_hidden_member(tmp_path, n, member):
    params = recipe(n, PAIRS[n][0], selected(**{"a.zip":archive({"ok.txt":"a"}), "b.zip":archive({member:"b"})}))
    with pytest.raises(ActionError):
        run(params, tmp_path, lambda: False)
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("n", [29, 86])
def test_separate_key_only(tmp_path, n):
    words = PAIRS[n][0]
    with pytest.raises(ActionError):
        resolve_request(words, selected(**{"doc.md":b"private"}))
    params = recipe(n, words, selected(**{"doc.md":b"private","empty.key":b"short"}))
    with pytest.raises(ActionError):
        run(params, tmp_path, lambda: False)
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("words", ["Transcribe my recording", "Dictate a note", "Transcribe my WAV",
    "Transcribe a recording", "Transcribe this recording locally", "Transcribe my recording without consent",
    'HIVE-408: {"audio":"voice.wav","consent":1}', 'HIVE-332: {"audio":"voice.wav"}',
    "HIVE-332: Transcribe my recording","HIVE-408: Transcribe my recording"])
def test_no_automatic_wav_consent(words):
    with pytest.raises(ActionError):
        resolve_request(words, selected(**{"voice.wav": b"a"}))


def test_explicit_wav_consent():
    wav = selected(**{"voice.wav":b"a"})
    for n, words in ((408,"Transcribe my WAV with my consent"), (332,"Transcribe this recording locally with my consent")):
        assert recipe(n, words, wav)["arguments"]["consent"] is True


def test_silhouette_preserves_dimensions():
    p = recipe(274, "Make a 3D extrusion of this silhouette to 30mm wide and 5mm deep", selected(**{"shape.png":b"a"}))
    assert p["arguments"]["width"] == 30 and p["arguments"]["depth"] == 5
