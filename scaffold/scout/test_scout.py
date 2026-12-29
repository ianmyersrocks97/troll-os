"""The Model Scout against a pretend model site and hand-made ONNX files. No test here uses the network."""
from __future__ import annotations

import hashlib
import io
import json
import re
import subprocess
import sys
import time
import urllib.error
import urllib.request
from email.message import Message
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import parse_qs, urlsplit
from urllib.response import addinfourl

import numpy as np
import pytest

from scaffold.capabilities.catalog_files import load_rows
from scaffold.capabilities.onnx_tuning import _field
from scaffold.creative.design import ActionError
from scaffold.learning.recursive_loop import Signer
from scaffold.scout import checks, door, needs, runner, scout, screen
from scaffold.scout.door_service import DOWNLOAD

HANDSFREE_LEVEL = "H1"
THIRTEEN = [f"HIVE-{n}" for n in (*range(663, 671), *range(716, 721))]
REV, OTHER = "a" * 40, "b" * 40


# ---- hand-made models (the onnx package is not installed)
def _attr(name, value):
    many = isinstance(value, list)
    return _field(5, _field(1, name) + (b"".join(_field(8, v) for v in value) if many else _field(3, value)) + _field(20, 7 if many else 2))


def node(op, inputs, output, **attrs):
    return _field(1, b"".join(_field(1, i) for i in inputs) + _field(2, output) + _field(3, output) + _field(4, op)
                  + b"".join(_attr(k, v) for k, v in attrs.items()))


def onnx(nodes, tables, inputs, outputs):
    def info(name, kind, rank):
        dims = b"".join(_field(1, _field(2, f"{name}{i}")) for i in range(rank))
        return _field(1, name) + _field(2, _field(1, _field(1, kind) + _field(2, dims)))

    def tensor(name, values):
        values = np.asarray(values, np.float32)
        return b"".join(_field(1, d) for d in values.shape) + _field(2, 1) + _field(8, name) + _field(9, values.tobytes())
    graph = (b"".join(nodes) + _field(2, "t") + b"".join(_field(5, tensor(k, v)) for k, v in tables.items())
             + b"".join(_field(11, info(*i)) for i in inputs) + b"".join(_field(12, info(o, 1, r)) for o, r in outputs))
    return _field(1, 8) + _field(7, graph) + _field(8, _field(2, 13))


def vocabulary(extra=()):
    from tokenizers.pre_tokenizers import Whitespace
    texts = [c[k] for cases in checks.CASES.values() for c in cases for k in ("text", "question") if k in c]
    words = {w for t in (*texts, *extra) for w, _ in Whitespace().pre_tokenize_str(t)}
    return {w: i for i, w in enumerate(["[UNK]", "[CLS]", "[SEP]", "<|endoftext|>", *sorted(words)])}


def tokenizer(vocab):
    from tokenizers import Tokenizer, models, pre_tokenizers, processors
    made = Tokenizer(models.WordLevel(vocab, "[UNK]"))
    made.pre_tokenizer = pre_tokenizers.Whitespace()
    made.post_processor = processors.TemplateProcessing(single="[CLS] $A [SEP]", pair="[CLS] $A [SEP] $B:1 [SEP]:1",
                                                        special_tokens=[("[CLS]", 1), ("[SEP]", 2)])
    return made.to_str().encode()


MARKS = {"nine": 1, "notes": 1, "keys": 3, "friday": 1, "apples": 2, "pie": 1, "today": 3, "six": 1}


def punctuator(marks=MARKS, extra=b""):
    vocab = vocabulary()
    table = np.zeros((len(vocab), 4))
    table[:, 0] = 1
    for word, label in marks.items():
        table[vocab[word], label] = 5
    return {"onnx/model.onnx": onnx([node("Gather", ["w", "input_ids"], "logits")], {"w": table}, [("input_ids", 7, 2)], [("logits", 3)]) + extra,
            "config.json": json.dumps({"id2label": {"0": "0", "1": ".", "2": ",", "3": "?"}}).encode(), "tokenizer.json": tokenizer(vocab)}


# ---- a pretend model site
def reply(url, code, body=b"", **headers):
    h = Message()
    for k, v in headers.items():
        h[k] = v
    out = addinfourl(io.BytesIO(body), h, url, code)
    out.msg = "x"
    return out


class Site(urllib.request.HTTPSHandler):
    def __init__(self):
        super().__init__()
        self.models, self.requests, self.redirect, self.fault = {}, [], "https://us.aws.cdn.hf.co/x", None

    def add(self, repo, files, sha=REV, **facts):
        siblings = []
        for name, raw in files.items():
            row = {"rfilename": name, "size": len(raw), "blobId": hashlib.sha1(b"blob %d\0" % len(raw) + raw).hexdigest()}
            if name.endswith((".onnx", ".safetensors")):
                row["lfs"] = {"sha256": hashlib.sha256(raw).hexdigest(), "size": len(raw)}
            siblings.append(row)
        self.models[repo] = {"files": files, "entry": {
            "id": repo, "sha": sha, "gated": False, "private": False, "cardData": {"license": "mit"}, "siblings": siblings,
            "tags": [], "pipeline_tag": "token-classification", "downloads": 10, "lastModified": "2026-01-01", **facts}}
        return self.models[repo]["entry"]

    def https_open(self, req):
        self.requests.append(req)
        if self.fault:
            raise self.fault
        url, parts = req.full_url, urlsplit(req.full_url)
        if parts.hostname != "huggingface.co":
            repo, name = parse_qs(parts.query)["f"][0].split("|")
            return reply(url, 200, self.models[repo]["files"][name])
        if parts.path == "/api/models":
            entries = [m["entry"] for m in self.models.values()] if "punctuat" in parts.query else []
            return reply(url, 200, json.dumps(entries).encode())
        if parts.path.startswith("/api/models/"):
            repo = parts.path[len("/api/models/"):].partition("/revision/")[0]
            return reply(url, 200, json.dumps(self.models[repo]["entry"]).encode())
        repo, _, name = parts.path[1:].partition("/resolve/")
        return reply(url, 302, Location=f"{self.redirect}?f={repo}|{name.partition('/')[2]}")


@pytest.fixture
def site():
    return Site()


@pytest.fixture
def desk(tmp_path, site, monkeypatch):
    monkeypatch.setenv("HIVE_FLIGHT_ROOT", "off")
    monkeypatch.delenv("HIVE_OFFLINE_SWITCH", raising=False)
    monkeypatch.setattr(door.shutil, "disk_usage", lambda p: SimpleNamespace(free=500 * door.GB, total=1000 * door.GB))
    asked = []

    def call(request, *, stop):
        asked.append(request)
        folder = made.root / "door"
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "request.json").write_text(json.dumps(request), encoding="utf-8")
        return door.serve(folder, handlers=[site])
    made = scout.Scout(tmp_path / "scout", lambda: Signer(seed=b"s" * 32), call_door=call)
    made.asked, made.out = asked, tmp_path
    return made


def do(desk, text):
    """The owner says it and approves exactly the plan that was shown."""
    planned = desk.plan(text)
    assert "params" in planned, planned
    label = planned["params"]["label"]
    if label.startswith("Download "):   # plain words first, the long numbers last and exactly as the download service checks them
        assert re.search("[0-9a-f]{40}", label.partition(door.DETAILS)[0]) is None and DOWNLOAD.fullmatch(label)
    made = desk.run(planned["params"], desk.out, lambda: False)
    text = made.read_text(encoding="utf-8")
    if text.startswith("# Trial"):
        assert made.name == f"model-scout-try-{'passed' if 'PASS. ' in text else 'did-not-pass'}.md"
    return text


def looked(desk, site, files=None, **facts):
    site.add("maker/punct", files or punctuator(), **facts)
    do(desk, "look for new models")


# ---- needs
def test_the_needs_are_exactly_the_thirteen_catalog_rows():
    assert [n.id for n in needs.missing()] == THIRTEEN
    assert needs.every(recorded=[]) == needs.missing()
    row = next(r for r in load_rows() if r["id"] == "HIVE-664")
    assert needs.missing([{**row, "review_flag": "READY"}]) == []      # nothing is remembered outside the catalog


def test_spoken_search_for_each_ability_asks_before_sending_catalog_words(desk, site):
    assert [n["id"] for n in desk.status()["needs"]] == THIRTEEN
    for n in needs.missing():
        prompt = needs.search_prompt(n.id)
        assert prompt in desk.unusable(n.id)
        for topic in (n.id, n.title, prompt.removeprefix("Find a model for ")):
            params = desk.plan(f"Hey Trollie, could you find me a model for {topic}?")["params"]
            assert params["target"] == n.id and params["label"] == door.LOOK
    assert desk.plan("Find me a model for a toy train") is None
    assert desk.plan("Find a model for handwriting and send the results") is None
    assert not site.requests and not desk.asked
    site.add("maker/punct", punctuator())
    do(desk, "find a model for punctuation")
    need = needs.specialist("punctuation")
    assert desk.asked[0]["items"] == [dict(words=w, task=t, onnx=o) for w, t, o in need.searches]
    assert len(desk.status()["needs"]) == len(THIRTEEN)
    assert {c["need"] for c in desk.findings()["candidates"]} == {need.id}
    assert all("/resolve/" not in request.full_url for request in site.requests)


def test_same_revision_for_two_abilities_does_not_switch_trial(desk, site, monkeypatch):
    looked(desk, site)
    found = desk.findings()
    [candidate] = found["candidates"]
    found["candidates"].insert(0, dict(candidate, need="HIVE-668"))
    monkeypatch.setattr(desk, "findings", lambda: found)
    params = desk.plan("Try number two")["params"]
    assert params["need"] == "HIVE-664"
    monkeypatch.setattr(desk, "_try_candidate", lambda n, *_: n["id"])
    assert desk._do_try(params, lambda: False) == "HIVE-664"
    found["candidates"].reverse()
    with pytest.raises(ActionError, match="list changed"):
        desk._do_try(params, lambda: False)


def test_shared_model_survives_removing_one_ability(desk, site):
    looked(desk, site)
    do(desk, "try number one")
    do(desk, "keep it")
    entry = desk.in_use("HIVE-664")
    # Simulate an independently adopted second use of exactly the same files.
    desk._write("adopted", need="HIVE-668", title="Other", check="names",
                **{k: entry[k] for k in ("repo", "revision", "licence", "files", "bytes")})
    assert "keep the shared files" in desk.plan("remove that model")["params"]["label"]
    assert "Shared files were kept" in do(desk, "remove that model")
    assert desk.in_use("HIVE-668") is None and desk.unusable("HIVE-664") is None
    assert "already has" in desk.plan("find a model for punctuation")["say"]
    do(desk, "remove that model")
    assert not desk._place("models", entry).exists()


def test_a_model_in_use_is_a_need_only_when_its_own_runs_go_badly():
    current = next(iter(needs.in_use().values()))
    rows = [{"tool": current, "result": "error" if i < 5 else "ok", "run_ms": 10} for i in range(12)]
    found = needs.struggling(rows)
    assert current in [n.current for n in found] and "5 of the last 12 runs failed" in found[0].adds
    assert needs.struggling(rows[5:]) == [] and needs.struggling(rows[:9]) == []


# ---- the door
def test_an_image_without_the_pin_list_has_no_models_in_use(desk, tmp_path, monkeypatch):
    monkeypatch.setattr(needs.in_use, "__defaults__", (tmp_path / "missing.yaml",))
    assert needs.in_use() == {} and len(desk.status()["needs"]) == 13


def make_door(tmp_path, site, **options):
    return door.Door(tmp_path / "door", handlers=[site], words={("ner", "", False)}, **options)


def test_nothing_is_sent_before_the_owner_asks(desk, site, tmp_path):
    site.add("maker/punct", punctuator())
    for text in ("what models did you find", "why did you reject punct", "try number 1", "keep it", "remove that model", "hello"):
        planned = desk.plan(text)
        assert planned is None or "say" in planned
    assert "params" in desk.plan("look for new models")   # still only a plan
    assert site.requests == [] and desk.asked == []
    folder = tmp_path / "d"
    folder.mkdir()
    (folder / "request.json").write_text(json.dumps({"do": "search", "items": [{"words": "ner", "task": "", "onnx": False}]}))
    assert "Nobody asked" in door.serve(folder, handlers=[site], words={("ner", "", False)}).get("error", "") and site.requests == []


@pytest.mark.parametrize("url", ["https://evil.example/x", "http://huggingface.co/x", "https://huggingface.co.evil.example/",
                                 "https://huggingface.co:8443/", "https://user:pw@huggingface.co/", "file:///c:/x",
                                 "https://127.0.0.1/", "https://huggingface.co:x/"])
def test_a_host_outside_the_list_is_refused(tmp_path, site, url):
    with pytest.raises(door.Refused):
        make_door(tmp_path, site)._open(url, door.API_HOSTS, 5)
    assert site.requests == []


@pytest.mark.parametrize("where", ["https://evil.example/x", "http://huggingface.co/x", "https://us.aws.cdn.hf.co/x"])
def test_a_redirect_off_the_list_is_not_followed(tmp_path, site, where):
    site.https_open = lambda req: site.requests.append(req) or reply(req.full_url, 302, Location=where)
    with pytest.raises(door.Refused, match="outside its fixed list"):
        make_door(tmp_path, site).search("ner", "", False)
    assert len(site.requests) == 1


def test_private_words_never_leave(desk, site, tmp_path):
    folder = tmp_path / "x"
    folder.mkdir()
    (folder / "request.json").write_text(json.dumps({"asked": True, "do": "search",
                                                     "items": [{"words": "my tax letter", "task": "", "onnx": False}]}))
    assert "only sends search words" in door.serve(folder, handlers=[site])["results"][0].get("error", "") and site.requests == []
    (folder / "request.json").write_text(json.dumps({"asked": True, "do": "detail", "items": [{"repo": "my/taxes", "revision": REV}]}))
    assert "own search results" in door.serve(folder, handlers=[site])["results"][0].get("error", "") and site.requests == []
    looked(desk, site)
    words = {w for w, _, _ in needs.allowed_searches(needs.missing())}
    for req in site.requests:
        assert {k.lower() for k in dict(req.header_items())} <= {"host", "user-agent", "accept-encoding"}
        assert req.get_header("User-agent") == "model-scout" and req.data is None
        assert set(parse_qs(urlsplit(req.full_url).query).get("search", [])) <= words
    assert len(site.requests) > 10 and tmp_path.name not in " ".join(r.full_url for r in site.requests)


def test_every_request_is_logged_without_signed_keys(tmp_path, site):
    d = make_door(tmp_path, site)
    d.search("ner", "", False)
    d._log("https://us.aws.cdn.hf.co/a?Signature=KEY", time.monotonic(), status=200, bytes=1)
    lines = (tmp_path / "door/requests.jsonl").read_text().splitlines()
    assert len(lines) == 2 and json.loads(lines[0])["status"] == 200 and "KEY" not in lines[1]


def test_request_size_and_count_limits(tmp_path, site, monkeypatch):
    with pytest.raises(door.Refused, match="limit"):
        make_door(tmp_path, site, budget=0).search("ner", "", False)
    assert site.requests == []
    assert make_door(tmp_path, site, budget=10_000).left == door.MAX_REQUESTS
    monkeypatch.setattr(door, "MAX_REPLY", 1)
    with pytest.raises(door.Refused, match="larger"):
        make_door(tmp_path, site).search("ner", "", False)


def test_the_offline_switch_and_a_private_profile_send_nothing(desk, site, tmp_path, monkeypatch):
    def private():
        raise PermissionError
    monkeypatch.setattr(desk, "may_go_online", private)
    with pytest.raises(ActionError, match="set to offline"):
        do(desk, "look for new models")
    assert desk.asked == []
    monkeypatch.setenv("HIVE_OFFLINE_SWITCH", "1")
    with pytest.raises(PermissionError):
        make_door(tmp_path, site).search("ner", "", False)
    assert site.requests == []


def test_no_network_says_so_plainly_and_changes_nothing(desk, site):
    site.fault = urllib.error.URLError("getaddrinfo failed")
    with pytest.raises(ActionError, match="There is no internet connection"):
        do(desk, "look for new models")
    assert desk.history() == [] and "not looked yet" in desk.plan("what models did you find")["say"]


def test_where_no_download_service_exists_it_says_so_before_asking(desk, site, monkeypatch):
    monkeypatch.setattr(desk, "service", "none")
    assert desk.plan("look for new models") == {"say": scout.NO_DOOR} and desk.status()["problem"] == scout.NO_DOOR
    with pytest.raises(ActionError, match="no internet on purpose"):
        desk.run({"do": "look", "at": str(desk.root)}, desk.out, lambda: False)
    assert desk.asked == [] and site.requests == []


# ---- the screen
NEED = next(n for n in needs.missing() if n.id == "HIVE-664")
REJECT = {
    "states no licence": dict(cardData={}),
    "forbids commercial use": dict(cardData={"license": "cc-by-nc-4.0"}),
    "AGPL": dict(cardData={"license": "agpl-3.0"}),
    "licence is unclear": dict(cardData={"license": "other"}),
    "It is locked": dict(gated="auto"),
    "no exact revision": dict(sha="main"),
    "another language": dict(cardData={"license": "mit", "language": ["fr"]}),
    "Pickle files are never opened": dict(siblings=[{"rfilename": "pytorch_model.bin"}, {"rfilename": "config.json"}]),
    "several parts": dict(siblings=[{"rfilename": "a.onnx"}, {"rfilename": "b.onnx"}]),
    "own program code": dict(siblings=[{"rfilename": "model.safetensors"}, {"rfilename": "modeling_x.py"}]),
}


@pytest.mark.parametrize("why", REJECT)
def test_every_listing_rule_rejects_with_its_reason(site, why):
    entry = site.add("maker/punct", punctuator())
    screen.listing(entry, NEED)
    with pytest.raises(screen.Rejected, match=why):
        screen.listing({**entry, **REJECT[why]}, NEED)


def test_half_a_picture_and_text_model_is_rejected(site):
    with pytest.raises(screen.Rejected, match="only half"):
        screen.listing(site.add("maker/clip-text", punctuator()), next(n for n in needs.missing() if n.check == "style"))


def test_size_hash_and_revision_rules(site):
    entry = site.add("maker/punct", punctuator())
    fine = screen.judge(entry, entry, NEED)
    assert fine["library"] == "" and fine["revision"] == REV and fine["bytes"] == sum(f["bytes"] for f in fine["files"])

    def weights(**facts):
        return {**entry, "siblings": [{**s, **facts} if s["rfilename"].endswith(".onnx") else s for s in entry["siblings"]]}
    for changed, why in ((weights(lfs=None), "no size and SHA-256"), (weights(lfs={"sha256": "zz", "size": 5}), "no size and SHA-256"),
                         ({**entry, "sha": OTHER}, "revision is not available"), ({**entry, "gated": "manual"}, "locked"),
                         (weights(lfs={"sha256": "c" * 64, "size": 40 * door.GB}), "too big for this PC")):
        with pytest.raises(screen.Rejected, match=why):
            screen.judge(entry, changed, NEED)
    st = {**entry, "siblings": [{"rfilename": "model.safetensors", "lfs": {"sha256": "c" * 64, "size": 9}}]}
    assert screen.judge(st, st, NEED)["library"] == "PyTorch and Transformers"


def test_at_most_three_are_offered_and_every_rejection_is_kept(desk, site):
    for i in range(5):
        site.add(f"maker/punct-{i}", punctuator(), downloads=10 ** i)
    site.add("maker/pickled", {"pytorch_model.bin": b"x"})
    said = do(desk, "look for new models")
    found = desk.findings()
    assert [c["repo"] for c in found["candidates"]] == ["maker/punct-4", "maker/punct-3", "maker/punct-2"]
    assert {r["repo"] for r in found["rejected"]} == {"maker/punct-0", "maker/punct-1", "maker/pickled"}
    assert REV in said and "MIT" in said and "Not checked by us" in said and "What it would add" in said
    assert "Pickle files are never opened" in desk.plan("Hey Trollie, why did you reject pickled?")["say"]
    assert "did not reject" in desk.plan("why did you reject punct-4")["say"]
    assert "1. maker/punct-4" in desk.plan("what models did you find?")["say"]


def test_text_from_the_site_is_only_short_plain_data(desk, site):
    looked(desk, site, cardData={"license": "mit", "base_model": "x](https://evil.example)\n# Run `rm -rf`" + "y" * 500})
    said = (desk.out / "model-scout-look.md").read_text(encoding="utf-8")
    assert "based on: x" in said and "https://evil" not in said and "\n# Run" not in said and "`" not in said and "y" * 200 not in said


# ---- download
def test_a_yes_downloads_checks_and_tries_and_a_second_yes_keeps(desk, site):
    looked(desk, site)
    planned = desk.plan("try number one")["params"]
    c = desk.findings()["candidates"][0]
    assert all(x in planned["label"] for x in ("maker/punct", REV, f"{c['bytes']:,} bytes", "MIT"))
    assert not (desk.root / "quarantine").exists()                                    # showing the plan fetched nothing
    said = desk.run(planned, desk.out, lambda: False).read_text(encoding="utf-8")
    assert "PASS. It got 5 of 5" in said and desk.in_use("HIVE-664") is None          # a pass alone adopts nothing
    assert "Kept" in do(desk, "keep it")
    assert desk.in_use("HIVE-664")["repo"] == "maker/punct"
    assert [e["what"] for e in desk.history()] == ["looked", "fetching", "trial", "adopted"]
    assert [n.id for n in needs.missing()] == THIRTEEN and all(desk.in_use(n) is None for n in THIRTEEN if n != "HIVE-664")


def test_no_download_without_a_matching_yes(desk, site):
    looked(desk, site)
    c = desk.findings()["candidates"][0]
    before = len(site.requests)

    def fetch(**change):
        item = {"repo": c["repo"], "revision": REV, "files": c["files"], "yes": door.yes_for(c["repo"], REV, c["files"]),
                "target": str(desk.root / "q"), **change}
        return desk.call_door({"asked": True, "do": "fetch", "items": [item]}, stop=None)["results"][0].get("error", "")
    for change in (dict(yes=""), dict(yes=door.yes_for(c["repo"], OTHER, c["files"])), dict(yes=door.yes_for("maker/x", REV, c["files"])),
                   dict(revision=OTHER), dict(files=c["files"][:1])):
        assert "no yes for this exact" in fetch(**change)
    bigger = [{**f, "bytes": f["bytes"] + 1} for f in c["files"]]                     # a yes cannot stretch what was published
    assert "does not match what the model site published" in fetch(files=bigger, yes=door.yes_for(c["repo"], REV, bigger))
    assert len(site.requests) == before and not (desk.root / "q").exists()


def test_a_yes_for_one_revision_is_not_a_yes_for_the_next(desk, site):
    looked(desk, site)
    planned = desk.plan("try number 1")["params"]
    for old in (desk.root / "door/replies").glob("*"):
        old.unlink()
    looked(desk, site, sha=OTHER)
    before = len(site.requests)
    with pytest.raises(ActionError, match="list changed after you said yes"):
        desk.run(planned, desk.out, lambda: False)
    assert len(site.requests) == before


def test_a_wrong_hash_is_deleted_and_never_opened(desk, site, monkeypatch):
    looked(desk, site)
    files = site.models["maker/punct"]["files"]
    files["onnx/model.onnx"] = files["onnx/model.onnx"][:-1] + bytes([files["onnx/model.onnx"][-1] ^ 1])
    monkeypatch.setattr(desk, "trial", lambda *a: pytest.fail("opened"))
    with pytest.raises(ActionError, match="did not match its published hash"):
        do(desk, "try number 1")
    assert not (desk.root / "quarantine").exists() and "No model has passed" in desk.plan("keep it")["say"]


def test_a_file_swapped_in_quarantine_is_not_opened_or_kept(desk, site):
    looked(desk, site)
    do(desk, "try number 1")
    planned, entry = desk.plan("keep it")["params"], desk.history()[-1]
    place = desk._place("quarantine", entry)
    assert scout.intact(place, entry["files"])
    (place / "extra.py").write_text("x")
    assert not scout.intact(place, entry["files"])
    (place / "extra.py").unlink()
    model = place / "onnx/model.onnx"
    model.write_bytes(model.read_bytes()[:-1] + b"!")
    with pytest.raises(ActionError, match="missing or changed"):
        desk.run(planned, desk.out, lambda: False)
    assert "do not match" in desk.trial(entry, place)["why"]


def test_a_download_may_not_be_sent_to_an_unlisted_store(desk, site):
    looked(desk, site)
    site.redirect = "https://evil.example/x"
    with pytest.raises(ActionError, match="outside its fixed list"):
        do(desk, "try number 1")
    assert not (desk.root / "quarantine").exists() and all("evil" not in r.full_url for r in site.requests)


def test_low_disk_refuses_before_asking_and_again_at_the_door(desk, site, monkeypatch):
    looked(desk, site)
    planned = desk.plan("try number 1")["params"]
    before = len(site.requests)
    monkeypatch.setattr(door, "disk_floor", lambda folder: 20 * door.GB)
    monkeypatch.setattr(door.shutil, "disk_usage", lambda p: SimpleNamespace(free=20 * door.GB + 5, total=1000 * door.GB))
    assert "Not enough free space" in desk.plan("try number 1").get("say", "")
    monkeypatch.setattr(desk, "obstacle", lambda *a: "")
    with pytest.raises(ActionError, match="Not enough free space"):
        desk.run(planned, desk.out, lambda: False)
    assert len(site.requests) == before and not (desk.root / "quarantine").exists()


def test_the_free_space_rule_per_drive():
    assert door.disk_floor("D:/x") == 20 * door.GB
    if sys.platform == "win32":
        assert door.disk_floor("C:/x") == 50 * door.GB


def test_a_model_we_cannot_try_is_not_downloaded(desk, site):
    looked(desk, site, {"model.safetensors": b"x" * 9})
    assert "PyTorch and Transformers" in desk.plan("try number 1").get("say", "")
    assert "not built yet" in checks.why_not("unknown", desk.root)
    assert all("your own examples" in checks.why_not(k, desk.root) for k in checks.OWNER_SAMPLES)
    assert not any("/resolve/" in r.full_url for r in site.requests)


# ---- trial, keep, put back
def test_a_failed_trial_is_not_adopted_and_its_files_go(desk, site):
    looked(desk, site, punctuator(marks={}))
    assert "FAIL." in do(desk, "try number 1")
    assert "No model has passed" in desk.plan("keep it").get("say", "") and desk.in_use("HIVE-664") is None
    assert not (desk.root / "quarantine").exists() and "did not pass" in desk.plan("why did you reject punct")["say"]


def test_a_broken_model_is_only_a_failed_trial(desk, site):
    looked(desk, site, {**punctuator(), "onnx/model.onnx": b"not a model"})
    assert "FAIL. The model could not be run" in do(desk, "try number 1")


def test_removing_puts_the_previous_model_back(desk, site):
    site.add("maker/first", punctuator(), downloads=99999)
    site.add("maker/second", punctuator(extra=_field(3, "v2")), downloads=1)
    do(desk, "look for new models")
    for number in ("1", "2"):
        said = do(desk, "try number " + number)
        do(desk, "keep it")
    assert "maker/first, in use today, got 5 right" in said and desk.in_use("HIVE-664")["repo"] == "maker/second"
    planned = desk.plan("remove that model")["params"]
    assert "maker/first comes back" in planned["label"]
    desk.run(planned, desk.out, lambda: False)
    first = desk.in_use("HIVE-664")
    assert first["repo"] == "maker/first" and scout.intact(desk._place("models", first), first["files"])
    with pytest.raises(ActionError, match="changed after you said yes"):       # one yes removes one model
        desk.run(planned, desk.out, lambda: False)
    do(desk, "remove that model")
    assert desk.in_use("HIVE-664") is None and "nothing to remove" in desk.plan("remove that model")["say"]
    assert not list((desk.root / "models").rglob("*.onnx"))


def test_one_yes_is_about_the_trial_that_waited_then(desk, site):
    """Two reviews are made from the same findings. The first trial passes. The second yes knew nothing of it."""
    site.add("maker/first", punctuator(), downloads=99999)
    site.add("maker/second", punctuator(extra=_field(3, "v2")), downloads=1)
    do(desk, "look for new models")
    one, two = (desk.plan(f"try number {n}")["params"] for n in "12")
    desk.run(one, desk.out, lambda: False)
    passed, before = desk._waiting(), len(site.requests)
    with pytest.raises(ActionError, match="nothing was downloaded or deleted"):
        desk.run(two, desk.out, lambda: False)
    with pytest.raises(ActionError, match="nothing was downloaded or deleted"):       # a yes from an older version names none
        desk.run({k: v for k, v in two.items() if k != "waiting"}, desk.out, lambda: False)
    assert desk._waiting() == passed and len(site.requests) == before
    assert scout.intact(desk._place("quarantine", passed), passed["files"])
    fresh = desk.plan("try number 2")["params"]
    assert "This deletes maker/first" in fresh["label"]
    do(desk, "keep it")                                                                # and the other way: it is not waiting any more
    with pytest.raises(ActionError, match="nothing was downloaded or deleted"):
        desk.run(fresh, desk.out, lambda: False)
    do(desk, "try number 2")
    assert desk._waiting()["repo"] == "maker/second"


def test_removed_is_only_said_when_the_files_are_gone(desk, site, monkeypatch):
    looked(desk, site)
    do(desk, "try number 1")
    do(desk, "keep it")
    place = desk._place("models", desk.in_use("HIVE-664"))
    real = scout.shutil.rmtree
    monkeypatch.setattr(scout.shutil, "rmtree", lambda p, **k: None if Path(p) == place else real(p, **k))
    for wanted in ("is no longer used", ""):                                           # it fails twice
        planned = desk.plan("remove that model")["params"]
        path = desk.run(planned, desk.out, lambda: False)
        said = path.read_text("utf-8")
        assert wanted in said and "still on this device" in said and "were removed" not in said and "still-here" in path.name
        assert desk.in_use("HIVE-664") is None and place.is_dir()
    assert planned["label"].startswith("Delete the files of maker/punct")
    monkeypatch.setattr(scout.shutil, "rmtree", real)
    assert "were removed" in do(desk, "remove that model") and not place.exists()
    assert "nothing to remove" in desk.plan("remove that model")["say"]


def test_a_folder_that_cannot_be_seen_is_not_gone(desk, site, monkeypatch):
    looked(desk, site)
    do(desk, "try number 1")
    do(desk, "keep it")
    place, real, lexists = desk._place("models", desk.in_use("HIVE-664")), scout.os.lstat, scout.os.path.lexists
    with monkeypatch.context() as m:
        def lstat(p, **k):
            if str(p) == str(place):
                raise PermissionError(13, "no")
            return real(p, **k)
        m.setattr(scout.os, "lstat", lstat)
        m.setattr(scout.os.path, "lexists", lambda p: False if str(p) == str(place) else lexists(p))      # what it says after any error
        assert "still on this device" in do(desk, "remove that model") and desk._left()
    assert "were removed" in do(desk, "remove that model") and not desk._left()


def test_files_that_are_in_use_again_are_no_leftovers(desk, site, monkeypatch):
    looked(desk, site)
    do(desk, "try number 1")
    do(desk, "keep it")
    place, real = desk._place("models", desk.in_use("HIVE-664")), scout.shutil.rmtree
    with monkeypatch.context() as m:
        m.setattr(scout.shutil, "rmtree", lambda p, **k: None if Path(p) == place else real(p, **k))
        do(desk, "remove that model")
    do(desk, "try number 1")
    do(desk, "keep it")
    assert "removed before" not in desk.plan("remove that model")["params"]["label"] and desk.in_use("HIVE-664")
    assert "were removed" in do(desk, "remove that model") and not place.exists()
    assert "nothing to remove" in desk.plan("remove that model")["say"]


def test_a_model_worse_than_the_one_in_use_does_not_pass(desk, site):
    site.add("maker/first", punctuator(), downloads=99999)
    site.add("maker/second", punctuator({k: v for k, v in MARKS.items() if k != "apples"}), downloads=1)
    do(desk, "look for new models")
    do(desk, "try number 1")
    do(desk, "keep it")
    said = do(desk, "try number 2")
    assert "FAIL. It got 4 of 5" in said and "does better on: list" in said and desk.in_use("HIVE-664")["repo"] == "maker/first"


def test_stop_during_a_trial_leaves_nothing_behind(desk, site):
    looked(desk, site)
    planned = desk.plan("try number 1")["params"]
    with pytest.raises(InterruptedError):
        desk.run(planned, desk.out, lambda: True)
    assert not (desk.root / "quarantine").exists() and not (desk.root / "trial").exists() and desk._waiting() is None


def test_an_edited_history_or_list_is_not_trusted(desk, site):
    looked(desk, site)
    do(desk, "try number 1")
    do(desk, "keep it")
    path = desk.root / "findings.json"
    good = path.read_bytes()
    path.write_bytes(good.replace(b"maker/punct", b"maker/other"))
    assert "changed since the search" in desk.plan("try number 1").get("say", "")
    path.write_bytes(good)
    store = desk._store()
    chain = store.get(scout.CHAIN)
    chain[-1]["repo"] = "maker/other"
    store.set(scout.CHAIN, chain)
    store.db.close()
    assert desk.in_use("HIVE-664") is None and "changed or damaged" in desk.plan("remove that model").get("say", "")


# ---- the runner
def answer(folder, check, files, cases):
    for name, raw in files.items():
        (folder / name).write_bytes(raw)
    model = runner.Model(folder)
    return [checks.right(check, c, runner.CHECKS[check](model, c)) for c in cases]


def labels(*names):
    return json.dumps({"id2label": dict(enumerate(names))}).encode()


def test_names_adapter(tmp_path):
    vocab = vocabulary()
    table = np.zeros((len(vocab), 5))
    table[:, 0] = 1
    for label, words in {1: "Maria Aisha Peter Tom", 2: "Lopez Khan Novak Baker", 3: "Chicago Berlin Portugal", 4: "Siemens Volkswagen"}.items():
        for word in words.split():
            table[vocab[word], label] = 9
    files = {"model.onnx": onnx([node("Gather", ["w", "input_ids"], "logits")], {"w": table}, [("input_ids", 7, 2)], [("logits", 3)]),
             "config.json": labels("O", "B-PER", "I-PER", "B-LOC", "B-ORG"), "tokenizer.json": tokenizer(vocab)}
    assert all(answer(tmp_path, "names", files, checks.CASES["names"]))


def test_sorting_adapter_abstains_on_a_tie(tmp_path):
    vocab = vocabulary(["This message is about money travel health travelling"])
    table = np.zeros((len(vocab), 3))
    table[vocab["money"], 2] = 9
    files = {"model.onnx": onnx([node("Gather", ["w", "input_ids"], "all"), node("ReduceMax", ["all"], "logits", axes=[1], keepdims=0)],
                                {"w": table}, [("input_ids", 7, 2)], [("logits", 2)]),
             "config.json": labels("contradiction", "neutral", "entailment"), "tokenizer.json": tokenizer(vocab)}
    cases = [c for c in checks.CASES["sorting"] if c["id"] in ("bill", "flight", "same-label-twice")]
    assert answer(tmp_path, "sorting", files, cases) == [True, False, True]


def test_passage_adapter_gives_offsets_or_no_answer(tmp_path):
    vocab = vocabulary()
    start, end = np.zeros(len(vocab)), np.zeros(len(vocab))
    start[1] = end[1] = 3
    start[vocab["7741"]] = end[vocab["7741"]] = start[vocab["950"]] = end[vocab["euros"]] = 9
    files = {"model.onnx": onnx([node("Gather", ["s", "input_ids"], "start_logits"), node("Gather", ["e", "input_ids"], "end_logits")],
                                {"s": start, "e": end}, [("input_ids", 7, 2)], [("start_logits", 2), ("end_logits", 2)]),
             "config.json": b"{}", "tokenizer.json": tokenizer(vocab)}
    assert answer(tmp_path, "passage", files, checks.CASES["passage"]) == [True, True, True, True, False]


def test_table_adapters(tmp_path):
    def detr(names, found, scores="logits"):
        logits = np.full((1, len(found), len(names) + 1), -9.0)
        for i, (label, _) in enumerate(found):
            logits[0, i, label] = 9
        return {"model.onnx": onnx([node("Identity", ["l"], scores), node("Identity", ["b"], "pred_boxes")],
                                   {"l": logits, "b": [[b for _, b in found]]}, [("pixel_values", 1, 4)], [(scores, 3), ("pred_boxes", 3)]),
                "config.json": labels(*names)}
    pages = checks.cases_for("tables", tmp_path, tmp_path)
    x0, y0, x1, y1 = pages[1]["expect"][0]
    box = [(x0 + x1) / 1700, (y0 + y1) / 2200, (x1 - x0) / 850, (y1 - y0) / 1100]
    assert answer(tmp_path, "tables", detr(["table"], [(0, box), (1, box)]), pages) == [False, True, False, False]
    drawn = checks.cases_for("structure", tmp_path, tmp_path)
    parts = [(0, box)] * 6 + [(1, box)] * 4 + [(2, box)]
    kinds = ["table row", "table column", "table spanning cell"]
    for scores in ("logits", "pred_logits"):   # both names are in use for the same output
        assert answer(tmp_path, "structure", detr(kinds, parts, scores), drawn) == [False, True, False, False]


def test_depth_and_style_adapters_with_owner_samples(tmp_path):
    from PIL import Image
    Image.fromarray(np.tile(np.linspace(0, 255, 64, dtype=np.uint8), (64, 1))).save(tmp_path / "a.png")
    (tmp_path / "cases.json").write_text(json.dumps([{"image": "a.png", "near_to_far": [[60, 30], [30, 30], [3, 30]]}] * 5))
    assert checks.why_not("depth", tmp_path) == ""
    cases = checks.cases_for("depth", tmp_path, tmp_path)
    files = {"model.onnx": onnx([node("ReduceMean", ["pixel_values"], "depth", axes=[1], keepdims=0)], {}, [("pixel_values", 1, 4)], [("depth", 3)]),
             "config.json": b"{}"}
    assert all(answer(tmp_path, "depth", files, cases))
    assert not any(answer(tmp_path, "depth", {**files, "config.json": b'{"depth_estimation_type":"metric"}'}, cases))
    (tmp_path / "in").mkdir()
    (tmp_path / "in/cases.json").write_text(json.dumps([{"image": "../a.png", "near_to_far": [[1, 1], [2, 2]]}]))
    assert "could not be read" in checks.why_not("depth", tmp_path / "in")        # a sample may not point outside its folder

    vocab = vocabulary(["a picture in retro modern style"])
    table = np.zeros((len(vocab), 1))
    table[vocab["retro"]] = 9
    files = {"model.onnx": onnx([node("Gather", ["w", "input_ids"], "all"), node("ReduceMax", ["all"], "best", axes=[1], keepdims=0),
                                 node("Transpose", ["best"], "logits_per_image")], {"w": table},
                                [("input_ids", 7, 2), ("attention_mask", 7, 2), ("pixel_values", 1, 4)], [("logits_per_image", 2)]),
             "config.json": b"{}", "tokenizer.json": tokenizer(vocab)}
    style = {"id": "s", "image": str(tmp_path / "a.png"), "labels": ["modern", "retro"], "expect": "retro"}
    assert answer(tmp_path, "style", files, [style, {**style, "labels": ["modern", "modern"], "expect": None}]) == [True, True]


SEALED = """
import os, socket, subprocess, sys, urllib.request
from pathlib import Path
from scaffold.scout.runner import seal
home, other = Path(sys.argv[1]), Path(sys.argv[2])
seal(home)
(home / 'ok.txt').write_text('x')
for name, act in {'connect': lambda: socket.create_connection(('127.0.0.1', 9), .1), 'program': lambda: subprocess.run([sys.executable, '-V']),
                  'shell': lambda: os.system('exit 0'), 'web': lambda: urllib.request.urlopen('http://127.0.0.1:9'),
                  'write': lambda: (other / 'x').write_text('x'), 'delete': lambda: os.remove(other / 'keep'),
                  'move': lambda: os.replace(home / 'ok.txt', other / 'y')}.items():
    try:
        act()
    except PermissionError as exc:
        assert 'trial_sealed' in str(exc), name
    else:
        sys.exit('open: ' + name)
"""


def test_the_trial_process_gives_up_the_network_programs_and_other_folders(tmp_path):
    home, other = tmp_path / "home", tmp_path / "other"
    home.mkdir()
    other.mkdir()
    (other / "keep").write_text("x")
    done = subprocess.run([sys.executable, "-B", "-c", SEALED, str(home), str(other)], cwd=scout.REPO_ROOT, capture_output=True,
                          text=True, timeout=120)
    assert done.returncode == 0, done.stderr
    assert (other / "keep").exists()


def test_the_model_process_is_never_told_the_answer():
    for cases in checks.CASES.values():
        assert not any({"expect", "ends", "must"} & set(checks.asked(case)) for case in cases)


def test_the_core_opens_no_connection_itself():
    """Only the door and its own service on Troll OS may import a network library."""
    for path in Path(scout.__file__).parent.glob("*.py"):
        if path.name not in ("door.py", "door_service.py") and not path.name.startswith("test_"):
            text = path.read_text(encoding="utf-8")
            assert not any(f"import {m}" in text for m in ("urllib", "http", "socket", "ssl", "requests", "httpx")), path.name


@pytest.mark.parametrize("text,want", [
    ("Look for new models", ("look", None)), ("Troll OS, keep it", ("keep", None)), ("hey trollie, what models did you find?", ("found", None)),
    ("why did you reject org/Name-1.5?", ("why", "org/Name-1.5")), ("try number 2", ("try", "2")), ("Try number two.", ("try", "two")),
    ("keep it", ("keep", None)), ("please remove that model", ("remove", None)), ("keep it red", None), ("remove that model rose", None),
    ("Hey, Trollie, try model number twenty-three.", ("try", "twenty-three")),
    ("try number eleven", ("try", "eleven")), ("try number two three", None), ("try model airplane", None),
    ("make a model of a car", None), ("stop", None)])
def test_what_it_hears(text, want):
    assert scout.heard(text) == want


def test_depth_requires_marked_points():
    from scaffold.scout import checks
    assert not checks.right("depth", {}, [9, 2])
    assert not checks.right("depth", {"points": []}, [])
    assert checks.right("depth", {"points": [[1, 2], [3, 4]]}, [9, 2])


def test_same_chat_weights_under_different_repository_names(desk):
    first = {"check": "chat", "repo": "a/chat", "files": [{"hash": "sha256:" + "1"*64}]}
    second = dict(first, repo="b/mirror")
    assert desk._shared({"active": [first,second]}, first)
    second["files"] = [{"hash": "sha256:" + "2"*64}]
    assert not desk._shared({"active": [first,second]}, first)


def test_targeted_search_does_not_remove_chat_gap(desk, site, monkeypatch):
    monkeypatch.setattr(needs, "every", lambda: needs.missing() + [needs.CHAT])
    desk.look(target="HIVE-664")
    listed = {row["id"]: row["found"] for row in desk.status()["needs"]}
    assert needs.CHAT.id in listed and listed[needs.CHAT.id] is None
    assert listed["HIVE-664"] is not None
