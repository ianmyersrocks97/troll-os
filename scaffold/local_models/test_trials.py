"""Cross-platform, deterministic service tests. No model weights or graphics card required."""
from types import SimpleNamespace

import pytest

from scaffold.capabilities import inference, inference_language, platform_resources
from scaffold.capabilities.core import Blocked
from scaffold.local_models import desk, service, trials


def model(digest=trials.NANBEIGE, **more):
    return {"sha256": digest, "id": digest[:24], "name": "kept model", "state": "kept", "size": 100,
            "kind": "chat", "format": "gguf", "need_mib": 40, "parameters": 3_000_000_000, "experts": 0, **more}


@pytest.fixture
def installed(monkeypatch, tmp_path):
    s = service.Service(tmp_path, tmp_path, 0, ram=lambda: 8192, obs=lambda: False,
                        card=lambda _: {"free_mib": 4096, "device": "Vulkan0"})
    s.full = False
    rows = [model(), model("1"*64, parameters=7_900_000_000), model("2"*64, parameters=13_000_000_000),
            model("3"*64, parameters=21_000_000_000), model("4"*64, kind="embed", title="Nomic Embed Text v1.5")]
    monkeypatch.setattr(trials, "models", lambda _: rows)
    monkeypatch.setattr(trials, "gone", lambda _: False)
    monkeypatch.setattr(trials, "_rss", lambda _: 50000)
    s.starts = []

    def start(row, where, device, ends, caller):
        s._check(ends)
        s.starts.append((row["id"], row["_trial_slots"], where))
        s.row = row
        if where == "card":
            s.card = lambda _: {"free_mib": 3000, "device": device}
        return True

    def reply(server, check, path, body):
        check()
        if path == "/v1/embeddings":
            match = "rose" in body["input"] or body["input"].startswith("search_query: ")
            return {"data": [{"embedding": [int(match), int(not match)] + [0]*62}]}
        prompt = body["messages"][0]["content"]
        said = next((w for w in ("AMBER", "INDIGO") if w in prompt), "391")
        return {"choices": [{"message": {"content": said}}], "usage": {"prompt_tokens": 12, "completion_tokens": 1},
                "timings": {"prompt_ms": 2.5, "predicted_ms": 3.5}}

    def ask(path, body=None, timeout=1, stop=None):
        if path == "/screen":
            return 200, {}
        assert path == "/trials"
        if body is None:
            return 200, {"numbers": trials.offered(s)}
        try:
            return 200, trials.run(s, body, None)
        except trials.Unavailable as exc:
            return 503, {"error": {"message": str(exc)}}

    m = desk.Models("fixture", fullscreen=lambda: False)
    monkeypatch.setattr(m, "_ask", ask)
    monkeypatch.setattr(desk, "from_environment", lambda: m)
    monkeypatch.setattr(s, "_start", start)
    monkeypatch.setattr(trials, "_request", reply)
    monkeypatch.setattr(inference, "os", SimpleNamespace(name="posix", environ={"HIVE_MODELS_SOCK": "fixture"}))
    return s, rows


@pytest.mark.parametrize("n", sorted(trials.TESTS))
def test_approved_job_writes_and_verifies(installed, tmp_path, n):
    s, rows = installed
    if n == 420:
        assert inference.blocked_reason(n) == trials.NEED[n]
        rows.append(model(trials.GEMMA_26, parameters=26000000000, experts=128))
    assert trials.TESTS == inference._LINUX_TRIALS
    if n not in (404, 417):
        assert inference.blocked_reason(n) is None
    d = inference._example(n, tmp_path)
    files = inference._run(n, d, tmp_path)
    assert inference._verify(n, d, files, tmp_path)
    assert s.row is None and not s.job.locked()
    if n == 420:
        assert s.starts == [(trials.GEMMA_26[:24], 1, "processor"), (trials.NANBEIGE[:24], 1, "processor")]
    elif n != 417:
        assert s.starts == [(next(r["id"] for r in rows if trials.matches(n, r)),
                             2 if n in (415, 419) else 1, "card" if n == 404 else "processor")]


def test_roles(installed, tmp_path):
    s, _ = installed
    d = platform_resources.example(525, tmp_path)
    value = platform_resources.run(525, d, tmp_path)
    body = inference.load(tmp_path, value["files"][0])
    assert platform_resources.verify(525, d, body, value["files"], tmp_path)
    assert len(s.starts) == 1 and s.starts[0][1] == 2


def test_no_substitute(installed):
    s, rows = installed
    rows[:] = [model(state="trial"), model("f"*64, parameters=9_000_000_000),
               model("e"*64, parameters=24_000_000_000, experts=8)]
    assert not trials.matches(404, rows[-1])
    for n in (401, 402, 403, 404, 409, 413, 415, 419):
        assert inference.blocked_reason(n) == trials.NEED[n]
        with pytest.raises(Blocked):
            inference._linux_trial(n, inference._example(n, None))
    assert not s.starts


def test_no_takeover_or_stop_bypass(installed):
    s, _ = installed
    s.proc = SimpleNamespace(poll=lambda: None)
    with pytest.raises(Blocked, match="unload"):
        inference._linux_trial(401, {"prompt": "hello"})
    assert not s.job.locked() and s.proc is not None and not s.starts
    s.stop_word.set()
    with pytest.raises(service.No):
        inference._linux_trial(401, {"prompt": "hello"})
    assert not s.job.locked() and s.proc is not None and not s.starts


def test_disconnect_cleans_up_and_releases(installed, monkeypatch):
    s, _ = installed
    monkeypatch.setattr(trials, "gone", lambda _: bool(s.starts))
    with pytest.raises(Blocked):
        inference._linux_trial(401, {"prompt": "hello"})
    assert not s.job.locked() and s.row is None and s.starts


def test_no_false_gpu_success(installed):
    s, _ = installed
    s.obs = lambda: True
    for n in (404, 417):
        with pytest.raises(Blocked, match="OBS"):
            inference._linux_trial(n, inference._example(n, None))
    assert not s.job.locked() and not s.starts


@pytest.mark.parametrize("words, number", [("test the eight billion model", 402), ("probe a 14b model", 403),
                                           ("time a dense offloaded model", 404)])
def test_spoken_labels(words, number):
    assert inference_language.parse(words, []) == (number, {"prompt": inference._PROBE})

def test_unnamed_picture_uses_installed_pair_and_never_bypasses_consent(installed, monkeypatch, tmp_path):
    from scaffold.gateway import linux_creator
    gemma = "gemma-4-e4b-it-qat"
    monkeypatch.setattr(linux_creator, "inventory", lambda: {gemma: ""})
    monkeypatch.setattr(inference.creator, "blocked_reason", lambda name: None if name == gemma else "missing")
    assert inference.blocked_reason(407) is None
    assert inference._vision_default() == gemma
    with pytest.raises(ValueError, match="permission"):
        inference._work(407, {"image": "screenshot.png", "question": "What?"}, tmp_path)
    with pytest.raises(Blocked, match="missing"):
        inference._work(407, {"model": "qwen3.5-4b", "image": "example.png", "question": "What?"}, tmp_path)


def test_old_record_rechecks_real_header(monkeypatch, tmp_path):
    from scaffold.local_models import gguf
    f = tmp_path / "old.gguf"
    f.write_bytes(b"old file")
    row = model(file=str(f))
    del row["parameters"], row["experts"]
    calls = []
    monkeypatch.setattr(trials, "models", lambda _: [row])
    def read(handle):
        calls.append(handle.read())
        return {"parameters": 7500000000, "experts": 0}
    monkeypatch.setattr(gguf, "about", read)
    for _ in range(2):
        assert trials.matches(402, next(trials.trial_models(tmp_path)))
    assert "parameters" not in row and calls == [b"old file"]
    f.unlink()
    assert not trials.matches(402, next(trials.trial_models(tmp_path)))


def test_shared_cpu_gpu_checks_ram_reserve_and_measured_use(installed, monkeypatch, tmp_path):
    s, rows = installed
    rows[3]["need_mib"] = 17671  # larger than the allowance on the graphics card
    d = inference._example(404, tmp_path)
    with pytest.raises(Blocked, match="sharing"):
        inference._run(404, d, tmp_path)
    assert not s.starts
    s.ram = lambda: 32768
    result = inference._run(404, d, tmp_path)
    assert inference.load(tmp_path, result["files"][0])["residency"]["gpu_layers"] == "auto"
    assert inference._verify(404, d, result, tmp_path)
    # A little drift in other programs' GPU memory is not an offload.
    s.card = lambda _: {"free_mib": 3001, "device": "Vulkan0"}
    with pytest.raises(Blocked, match="memory increase"):
        inference._run(404, d, tmp_path)


def test_auto_placement_uses_the_fit_budget_without_forcing_layers(tmp_path, monkeypatch):
    seen = []
    s = service.Service(tmp_path, tmp_path, 1)
    monkeypatch.setattr(service, "gone", lambda _: False)
    def launch(cmd, **kwargs):
        seen.extend(cmd)
        return SimpleNamespace(poll=lambda: None)
    monkeypatch.setattr(service.subprocess, "Popen", launch)
    monkeypatch.setattr(service, "_Http", lambda *a: SimpleNamespace(
        request=lambda *args: None, getresponse=lambda: SimpleNamespace(status=200), close=lambda: None))
    assert s._start(model(file="local.gguf", _trial_slots=1, _trial_auto_fit=True), "card", "Vulkan0", s.ends, None)
    assert "-ngl" not in seen and seen[seen.index("--fit") + 1] == "on"
    assert seen[seen.index("--fit-ctx") + 1] == "4096"
    assert seen[seen.index("--fit-target") + 1] == "2048"


@pytest.mark.parametrize("n, seconds", [(401, 600), (415, 1200), (419, 1200), (420, 1200)])
def test_trial_time_accounts_for_sequential_loads(n, seconds, monkeypatch):
    m = desk.Models("unused")
    def ask(path, body, timeout, stop):
        assert path == "/trials" and not stop() and timeout == seconds
        return 200, {"ok": True}
    monkeypatch.setattr(m, "_ask", ask)
    assert m.measure(n, ["hi"], lambda: False)["ok"]


def test_nomic_publisher_title_does_not_allow_other_models():
    assert trials.matches(409, model(kind="embed", title="nomic-ai/nomic-embed-text-v1.5"))
    assert not trials.matches(409, model(kind="embed", title="nomic-ai/nomic-embed-text-v1"))
    assert not trials.matches(409, model(kind="chat", title="nomic-ai/nomic-embed-text-v1.5"))
