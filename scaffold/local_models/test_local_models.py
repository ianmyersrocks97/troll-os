"""What can be proved on any PC. The real sockets, the real program and STOP are in os-image/.../real_os/test_models_linux.py."""
import json
import struct
from contextlib import nullcontext
from types import SimpleNamespace

import pytest

from scaffold.local_models import desk, gguf, service
from scaffold.scout import needs, scout, screen

GB = 1024


def rows(*sizes):
    return [{"id": f"{i:024x}", "name": f"m{gb}", "kind": "chat", "format": "gguf", "size": int(gb * (1 << 30)), "need_mib": int(gb * GB) + 800,
             "sha256": "0"} for i, gb in enumerate(sizes)]


def test_the_same_limits_as_the_router():
    from scaffold.v4_runtime import router
    assert service.MAX_OUT == router.MAX_LOCAL_OUTPUT_TOKENS
    assert router.MAX_LOCAL_INPUT_TOKENS + router.MAX_LOCAL_OUTPUT_TOKENS < gguf.CTX
    assert router.validate_local_endpoint(desk.ENDPOINT) == desk.ENDPOINT


def test_the_biggest_that_fits_and_why():
    # A 16 GB card with 15.2 GB free has 13.2 to give: gpt-oss 20B goes on it, Gemma 26B does not.
    plan = service.choose(rows(2.5, 11.3, 13.5), "chat", int(13.2 * GB), "", 60 * GB)
    assert [(r["name"], where) for r, where, _ in plan] == [("m11.3", "card"), ("m2.5", "card"), ("m2.5", "processor"), ("m11.3", "processor"), ("m13.5", "processor")]
    assert "biggest one you have that fits" in plan[0][2] and "m13.5 is too big" in plan[0][2] and "12.1 GB" in plan[0][2]
    busy = service.choose(rows(2.5, 11.3), "chat", 0, service.OBS, 8 * GB)
    assert [(r["name"], where) for r, where, _ in busy] == [("m2.5", "processor")]
    assert busy[0][2] == "It runs on the processor because OBS has the graphics card. That is slower."
    measured = service.choose(rows(11.3), "chat", int(13.2 * GB), "", 0, {f"{0:024x}": 14 * GB})
    assert measured == [], "what it really took last time counts more than the estimate"
    assert service.choose(rows(2), "embed", 9999, "", 9999) == []


@pytest.mark.parametrize("obs,full,seen,why", [
    (True, False, {"free_mib": 15000, "device": "Vulkan0"}, service.OBS), (False, None, {"free_mib": 15000, "device": "Vulkan0"}, "fullscreen_unknown"),
    (False, True, {"free_mib": 15000, "device": "Vulkan0"}, "foreground_fullscreen"), (False, False, None, "vram_unknown"),
    (False, False, {"free_mib": 1500, "device": "Vulkan0"}, "below_watermark"), (False, False, {"free_mib": 15000, "device": "Vulkan0"}, "")])
def test_who_goes_before_us(obs, full, seen, why):
    s = object.__new__(service.Service)
    s.obs, s.full, s.card, s.program = (lambda: obs), full, (lambda _: seen), ""
    room, said, card = s._may_use_card()
    assert said == service.CARD_WHY.get(why, why)
    assert (room, card) == ((15000 - 2048, seen) if not why else (0, None))


def test_a_model_that_uses_another_words_for_scores(monkeypatch):
    m = desk.Models("x")
    monkeypatch.setattr(m, "_ask", lambda *a: (200, {"results": [{"index": 1, "relevance_score": 7.0}, {"index": 0, "relevance_score": -7.0}]}))
    low, high = m.rerank("q", ["a", "b"])
    assert 0 <= low < .01 and .99 < high <= 1


def head(meta, tensors=1, after=64):
    def text(t):
        return struct.pack("<Q", len(t)) + t.encode()
    body = b"".join(text(k) + (struct.pack("<I", 8) + text(v) if isinstance(v, str) else struct.pack("<II", 4, v)) for k, v in meta.items())
    return (b"GGUF" + struct.pack("<IQQ", 3, tensors, len(meta)) + body
            + b"".join(text(f"t{i}") + struct.pack("<IQIQ", 1, 4, 0, 0) for i in range(tensors)) + bytes(after))


@pytest.mark.parametrize("meta,kind", [
    ({"general.architecture": "gpt-oss"}, "chat"), ({"general.architecture": "nomic-bert", "nomic-bert.pooling_type": 1}, "embed"),
    ({"general.architecture": "qwen3", "qwen3.pooling_type": 4}, "rerank"), ({"general.architecture": "clip"}, "eyes"),
    ({"general.architecture": "llama", "general.type": "adapter"}, "other")])
def test_kinds(tmp_path, meta, kind):
    (tmp_path / "m").write_bytes(head(meta))
    with open(tmp_path / "m", "rb") as f:
        assert gguf.about(f)["kind"] == kind


@pytest.mark.parametrize("raw", [b"", b"GGUF", head({"a": "b"}, after=0), head({"split.count": 3}), b"PK\x03\x04pickle....", head({"a": "b"})[:40],
                                 b"GGUF" + struct.pack("<IQQ", 3, 1, 1 << 40), b"\xff" * 8 + b"{}"])
def test_damage_is_told_apart(tmp_path, raw):
    (tmp_path / "m").write_bytes(raw)
    with open(tmp_path / "m", "rb") as f, pytest.raises(gguf.BadModel):
        gguf.about(f)


class Router:
    def __init__(self, **out):
        self.out, self.asked = {"result": None, "mode": "declined", "why_line": "no", "model_calls": 0, **out}, []

    def route(self, text, **kw):
        self.asked.append((text, kw))
        return self.out


def test_what_is_a_question_for_the_model(monkeypatch):
    m, r = desk.Models("x"), Router(result=" Paris. ", mode="local-model", model_calls=1)
    monkeypatch.setattr(m, "end", lambda: None)
    monkeypatch.setattr(m, "describe", lambda: "described")
    for text in ("What is the capital of France?", "tell me a joke", "Write me a short poem about rain", "hello", "Is it late?", "Explain photosynthesis"):
        assert m.talk(text, r) == {"why_line": "Paris.", "model_calls": 1}, text
    assert r.asked[0][1] == {"payload_class": "P0", "confidence": 1.0}
    asked = len(r.asked)
    for text in ("Which model are you using?", "what's your model"):
        assert m.talk(text, r)["why_line"] == "described"
    assert "gave its memory back" in m.talk("Stop the answer.", r)["why_line"]
    for text in ("Make a game with a rose", "open settings", "render a film"):
        assert m.talk(text, r) is None, text
    assert len(r.asked) == asked
    assert m.talk("What is that?", Router(why_line=service.STOPPED))["why_line"] == service.STOPPED


def test_the_service_says_it_itself():
    httpx = pytest.importorskip("httpx")
    from scaffold.v4_runtime.router import DirectRouter

    def busy(request):
        assert json.loads(request.content)["max_tokens"] == service.MAX_OUT
        return httpx.Response(423, json={"error": {"code": 423, "message": service.STOPPED}})
    calls = []

    def gone(request):
        calls.append(1)
        raise httpx.ConnectError("no")
    for answer, words in ((busy, service.STOPPED), (gone, desk.OFF)):
        router = DirectRouter(transport=httpx.MockTransport(answer), resolve_local=lambda: nullcontext({"endpoint": desk.ENDPOINT, "model": "local"}))
        router.explain = desk.Models.explain
        assert router.route("What is that?", payload_class="P0")["why_line"] == words
        router.explain = None
        assert "didn't answer" in router.route("What is that?", payload_class="P0")["why_line"], "as before without a service"


def test_stop_needs_an_answer(monkeypatch):
    m = desk.Models("x", "y")
    monkeypatch.setattr(m, "_ask", lambda *a: (_ for _ in ()).throw(FileNotFoundError()))
    monkeypatch.setattr(m, "_keep", lambda *a: (_ for _ in ()).throw(ConnectionRefusedError()))
    m.stop()   # nobody listens: nothing runs
    monkeypatch.setattr(m, "_ask", lambda *a: (_ for _ in ()).throw(TimeoutError()))
    with pytest.raises(OSError):
        m.stop()
    monkeypatch.setattr(m, "_ask", lambda *a: (200, {"stopped": False}))
    with pytest.raises(OSError):
        m.stop()


def test_clear_waits_for_the_socket_to_come_back(monkeypatch):
    m, tries = desk.Models("x"), []

    def ask(*a):
        tries.append(a[0])
        if len(tries) < 3:
            raise FileNotFoundError
        return 200, {}
    monkeypatch.setattr(m, "_ask", ask)
    monkeypatch.setattr(desk.time, "sleep", lambda s: None)
    m.clear()
    assert tries == ["/clear"] * 3


# ---- the Model Scout finds a chat model
REPO, REV, SHA = "maker/Small-Instruct-GGUF", "a" * 40, "b" * 64


def listing(*names, size=3 << 30):
    return {"id": REPO, "sha": REV, "cardData": {"license": "apache-2.0"}, "pipeline_tag": "text-generation",
            "siblings": [{"rfilename": n, "lfs": {"sha256": SHA, "size": s}} for n, s in names]}


def test_the_scout_takes_the_biggest_whole_file_that_fits():
    entry = listing(("m-Q2.gguf", 2 << 30), ("m-Q4.gguf", 5 << 30), ("m-F16.gguf", 30 << 30), ("mmproj-m.gguf", 6 << 30), ("m-00001-of-00002.gguf", 7 << 30))
    got = screen.judge(entry, entry, needs.CHAT)
    assert (got["files"][0]["name"], len(got["files"]), got["library"], got["form"]) == ("m-Q4.gguf", 1, "", "gguf")
    with pytest.raises(screen.Rejected, match="too big"):
        screen.judge(big := listing(("m.gguf", 40 << 30)), big, needs.CHAT)
    with pytest.raises(screen.Rejected, match="no whole GGUF"):
        screen.listing(listing(("model.safetensors", 1 << 30)), needs.CHAT)


class Service:
    def __init__(self, right=True):
        self.here, self.did, self.right = set(), [], right

    def kept(self, ident):
        return ident in self.here

    def settle(self, what, ident):
        self.did.append(what)
        (self.here.add if what == "kept" else self.here.discard)(ident)
        return {"ok": True, **({"gone": True} if what == "drop" else {})}

    def trial(self, ident, stop):
        return [{"case_id": c[0], "passed": self.right, "must": False, "latency_s": .1} for c in desk.CASES]


@pytest.mark.parametrize("right", [True, False])
def test_the_scouts_whole_road(tmp_path, monkeypatch, right):
    from scaffold.learning.recursive_loop import Signer
    entry = listing(("m-Q4.gguf", 5 << 20))
    asked = []

    def door(request, *, stop):
        asked.append(request["do"])
        value = {"search": [entry], "detail": entry, "fetch": {"folder": "x"}}[request["do"]]
        return {"ok": True, "left": 5, "results": [{"ok": True, "value": value} for _ in request["items"]]}
    monkeypatch.setattr(needs, "every", lambda: [needs.CHAT])
    monkeypatch.setattr("shutil.disk_usage", lambda p: SimpleNamespace(free=500 << 30, total=1000 << 30))
    s = scout.Scout(tmp_path / "s", lambda: Signer(seed=b"s" * 32), call_door=door)
    s.models = Service(right)
    (tmp_path / "out").mkdir()

    def do(text):
        plan = s.plan(text)
        return plan["say"] if "say" in plan else s.run(plan["params"], tmp_path / "out", lambda: False).read_text(encoding="utf-8")
    do("look for new models")
    said = do("try number 1")
    if not right:
        assert "FAIL" in said and s.models.did == ["drop"]
        return
    assert "PASS" in said and "5 of 5 short questions" in said
    assert "I can answer with it from now on" in do("keep it")
    assert s.in_use("MODEL-CHAT")["repo"] == REPO and s.status()["in_use"][0]["connected"]

    for broken in ({"settle": lambda *a: (_ for _ in ()).throw(ValueError("read-only"))}, {"settle": lambda *a: None}, {"settle": lambda *a: {"ok": True}},
                   {"settle": lambda *a: (_ for _ in ()).throw(OSError())}):
        s.models.__dict__.update(broken)       # the keeper refuses, says nothing clear, or nobody answers: never called gone
        s.models.here.clear()                  # and the list does not show it any more, which says nothing about the file
        assert "still on this device" in do("remove that model") and s.in_use("MODEL-CHAT") is None
        for k in broken:
            del s.models.__dict__[k]
    assert "were removed" in do("remove that model")
    assert s.models.did == ["kept", "drop"] and "nothing to remove" in do("remove that model")
