"""Troll OS creator contract. Stubs stand in for actual engines and a physical GPU."""
import base64
import io
import json
import os
from pathlib import Path
from types import SimpleNamespace

import pytest
from PIL import Image

from scaffold.coordinator import engine_intent
from scaffold.gateway import creator, linux_creator
from scaffold.local_models import creator_tools as tools, service

QWEN = "qwen3.5-4b"
E4B = "gemma-4-e4b-it-qat"
SDXL = "sdxl-base-1.0"


def rows(engine=QWEN):
    digests = tools.PAIRS[engine] if engine in tools.PAIRS else (tools.ART[engine],)
    return [{"kind": ("chat", "eyes")[i] if engine in tools.PAIRS else "other", "format": "gguf" if engine in tools.PAIRS else "safetensors",
             "name": "private", "state": "kept", "id": sha[:24], "sha256": sha, "file": "/fixed/" + sha[:24], "size": 100, "need_mib": 1024}
            for i, sha in enumerate(digests)]


def image(width=24):
    out = io.BytesIO()
    im = Image.new("RGB", (width, 20), "red")
    im.putpixel((0, 0), (0, 20, 200))
    im.save(out, "PNG")
    return out.getvalue()


def test_pins_match_admitted_models():
    pins = json.loads((Path(__file__).parents[2] / "pins.yaml").read_bytes())["media_models"]
    assert tools.PAIRS[QWEN] == tuple(row["sha256"] for row in pins["files"] if row["group"] == "vision")
    for name, pair in tools.PAIRS.items():
        if name != QWEN:
            row = pins["local"][name]
            assert pair == (row["sha256"], row["extra_files"][0]["sha256"])
    assert tools.ART == {name: pins["local"][name]["sha256"] for name in tools.ART}


@pytest.mark.parametrize("engine", tools.PAIRS)
def test_pair_requires_exact_kept_eyes_and_accounts_for_memory(engine):
    main, eyes = rows(engine)
    found = tools.pair([main, eyes], engine)
    assert found["need_mib"] == 2048 and found["projector"] == eyes["file"] and found["id"] != main["id"]
    assert tools.inventory([main, eyes])[engine] == ""
    other = rows(E4B if engine == QWEN else QWEN)[1]
    for bad in [other, {**eyes, "state": "trial"}, {**eyes, "kind": "chat"}, {**eyes, "sha256": eyes["id"] + "a"*40}]:
        assert "mmproj" in tools.inventory([main, bad])[engine]
        with pytest.raises(ValueError):
            tools.pair([main, bad], engine)


def test_vision_only_accepts_png_and_question():
    body = {"engine": QWEN, "settings": {"question": "What is it?"}, "png": linux_creator._png(image(1700))}
    engine, answer = tools.request("vision", body)
    assert engine == QWEN and answer["messages"][0]["content"][0]["image_url"]["url"].startswith("data:image/png;base64,")
    for bad in [{"png": "file:///me"}, {"model": "wrong"}, {"settings": {"question": "x", "tools": []}},
                {"engine": SDXL}, {"png": base64.b64encode(image(1700)).decode()}]:
        with pytest.raises(ValueError):
            tools.request("vision", {**body, **bad})


def test_generic_selects_kept_alternative_named_never_swaps(monkeypatch):
    from scaffold.creative.design import RequestHint
    monkeypatch.setattr(engine_intent, "os", SimpleNamespace(name="posix"))
    monkeypatch.setattr(creator, "blocked_reason", lambda key: None if key == E4B else "missing")
    body = {"input_files": [{"name": "flower.png", "b64": base64.b64encode(image()).decode()}]}
    p = engine_intent.prepare("What's in this picture?", body)["params"]
    assert p["engine"] == E4B
    with pytest.raises(RequestHint):
        engine_intent.prepare("Qwen 3.5 4B: What is in the picture?", body)


@pytest.mark.parametrize("engine", tools.ART)
def test_picture_program_and_model_required(engine, monkeypatch):
    monkeypatch.setattr(tools, "SD", Path(__file__).with_name("missing-program"))
    assert "program" in tools.inventory(rows(engine))[engine]
    monkeypatch.setattr(tools, "SD", Path(os.sys.executable))
    assert tools.inventory(rows(engine))[engine] == ""
    assert "safetensors" in tools.inventory([{**rows(engine)[0], "state": "trial"}])[engine]


@pytest.mark.parametrize("extra", [{"seed": True}, {"steps": 61}, {"width": 555}, {"height": -1}, {"output": "a"}, {"prompt": "<lora:unsafe>"}])
def test_settings_are_bounded(extra):
    with pytest.raises(ValueError):
        tools.settings(SDXL, {"prompt": "an apple", **extra})


@pytest.mark.parametrize("gpu", [False, True])
def test_no_raw_prompts_or_paths_in_command_and_cleanup(tmp_path, monkeypatch, gpu):
    from types import SimpleNamespace
    models = service.Service(tmp_path, tmp_path, 1, ram=lambda: 30000)
    monkeypatch.setattr(service, "models", lambda folder: rows(SDXL))
    monkeypatch.setattr(tools, "SD", Path(os.sys.executable))
    placement = (12800, "", {"device": "Vulkan0", "name": "card"}) if gpu else (0, "OBS", None)
    monkeypatch.setattr(models, "_may_use_card", lambda: placement)
    seen = []

    def fake(words, **kw):
        assert "private example" not in str(words)
        assert words[words.index("--backend")+1] == ("vulkan0" if gpu else "cpu")
        if gpu:
            assert float(words[words.index("--max-vram")+1]) == 12.5
        else:
            assert "--max-vram" not in words
        assert Path(words[words.index("--prompt-file")+1]).read_text() == "private example"
        path = Path(words[words.index("--output")+1])
        seen.append(path)
        path.write_bytes(image())
        return SimpleNamespace(poll=lambda: 0, returncode=0, pid=12345678, wait=lambda: 0)

    monkeypatch.setattr(service.os, "killpg", lambda pid, sig: None, raising=False)
    monkeypatch.setattr(service.signal, "SIGKILL", 9, raising=False)
    monkeypatch.setattr(tools.subprocess, "Popen", fake)
    assert models.work("image", {"engine": SDXL, "settings": {"prompt": "private example"}}, None) == (200, image())
    assert seen and not seen[0].exists() and models.proc is None
    models.stop_word.set()
    with pytest.raises(service.No):
        models.work("image", {"engine": SDXL, "settings": {"prompt": "private example"}}, None)
    assert len(seen) == 1


def test_pair_reaches_llama_without_user_text_in_command(tmp_path, monkeypatch):
    models = service.Service(tmp_path, tmp_path, 1, ram=lambda: 30000)
    monkeypatch.setattr(service, "models", lambda folder: rows())
    monkeypatch.setattr(models, "_may_use_card", lambda: (0, "OBS", None))
    seen = []

    def fake(words, **kw):
        seen.append(words)
        return SimpleNamespace(poll=lambda: None)

    class Line:
        sock = None

        def __init__(self, *args):
            pass

        def request(self, method, path, *args):
            if method == "POST":
                assert path == "/v1/chat/completions"
                assert "private example" in args[0]

        def getresponse(self):
            return SimpleNamespace(status=200, read=lambda: b"result")

        def close(self):
            pass

    monkeypatch.setattr(service.subprocess, "Popen", fake)
    monkeypatch.setattr(service, "_Http", Line)
    monkeypatch.setattr(service, "gone", lambda caller: False)
    monkeypatch.setattr(service.select, "select", lambda *args: ([1], [], []))
    body = {"engine": QWEN, "settings": {"question": "private example"}, "png": linux_creator._png(image())}
    assert models.work("vision", body, None) == (200, b"result")
    words, = seen
    assert words[words.index("--mmproj")+1] == rows()[1]["file"]
    assert "--no-mmproj-offload" in words and "private example" not in str(words)



def test_cancelled_client_closes_socket(monkeypatch):
    from contextlib import nullcontext
    closed = []
    line = SimpleNamespace(sock=object(), request=lambda *a: None, close=lambda: closed.append(True))
    client = SimpleNamespace(sock="/tmp/example.sock", choice=nullcontext)
    monkeypatch.setattr(linux_creator.desk, "from_environment", lambda: client)
    monkeypatch.setattr(linux_creator, "_Http", lambda *a: line)
    monkeypatch.setattr(linux_creator.select, "select", lambda *args: ([], [], []))
    stop = iter([False, True])
    with pytest.raises(InterruptedError):
        linux_creator.invoke(SDXL, {"prompt": "an apple"}, None, lambda: next(stop), 10)
    assert closed == [True]


def test_capture_permission_before_linux_route(monkeypatch):
    from scaffold.creative.design import ActionError
    monkeypatch.setattr(engine_intent, "os", SimpleNamespace(name="posix"))
    monkeypatch.setattr(creator, "blocked_reason", lambda key: None)
    body = {"input_files": [{"name": "screenshot.png", "b64": base64.b64encode(image()).decode()}]}
    with pytest.raises(ActionError, match="permission"):
        engine_intent.prepare("What is in this picture?", body)
    plan = engine_intent.prepare("What is in this picture? I have permission to use this image.", body)
    assert plan["params"]["capture_consent"] is True


def test_removed_pair_returns_a_specific_service_error(tmp_path):
    model = service.Service(tmp_path, tmp_path, 0)
    with pytest.raises(tools.Unavailable, match="mmproj"):
        model._ready("vision", QWEN, model.ends, None)


def test_model_page_reflects_the_pair_and_drawing_runtime(monkeypatch):
    main, eyes = rows()
    assert "matching mmproj" in tools.note(main["sha256"], tools.inventory([main]))
    assert "matching model" in tools.note(eyes["sha256"], tools.inventory([eyes]))
    for r in (main, eyes):
        assert "Both files" in tools.note(r["sha256"], tools.inventory([main, eyes]))
    art, = rows(SDXL)
    monkeypatch.setattr(tools, "SD", Path(__file__).with_name("missing-program"))
    assert "needs" in tools.note(art["sha256"], tools.inventory([art]))
    monkeypatch.setattr(tools, "SD", Path(os.sys.executable))
    assert "Drawing files" in tools.note(art["sha256"], tools.inventory([art]))
