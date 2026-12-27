"""Exercise English web operations with real local requests and no live targets."""
import json
import socket
import pytest

from scaffold.creative.design import ActionError
from . import web_language, web_tools
from .core import Blocked

PROMPTS = {
    181: 'Make a static website titled "Field trips" with intro "Essentials" and sections "Gear": "Bring boots", "Water": "Pack two bottles"',
    182: 'Design a responsive layout called "Studio" with intro "Projects" and cards "Echo" with "Record an idea"',
    183: "Preview my selected HTML file locally",
    184: 'Test a local HTTP request with fields title is "Harvest" and status is "ready"',
    185: 'Build a checklist app called "Pack" with tasks "Keys", "Water" and "Sunscreen"',
    186: 'Create a local task API for "Sort", "Pack" and "Ship"',
    187: "Test session roles allowing editor and denying visitor",
    188: 'Create an offline web app called "Hike" with intro "Prepare" and items "Map" and "Water"',
    190: "Prepare a reverse proxy for field.test on local port 8091",
    191: "Stage these two HTML files, current one first",
    192: "Make DNS records for field.test with TTL 300, web to 192.0.2.5 and mail to 192.0.2.6",
    193: "Measure latency for this page over 3 local requests",
    194: "Check uptime for status codes 200, 503, 502, 200 and alert after 2 failures",
    195: 'Build a disclosure component for "Where do I start?" with answer "Choose one branch."',
    196: 'Map JSON fields plant_id="42" to id, label="Golden apple" to name',
    197: "Improve the reading order of this article",
    198: 'Prepare a static release check for "Notes" with intro "In the field" and cards "Trees": "Count them" requiring "Notes" and "Trees"',
    199: 'Test a sandbox checkout for "Notebook" with 7 in stock, 2 ordered at 350 cents each',
    200: "Rehearse a local rollout for notes from 1 to 2 healthy and gallery from 5 to 6 failed",
}
TOOLS = {tool.number: tool for tool in web_tools.TOOLS}


def selections(number, root):
    if number in (183, 191, 193, 197):
        current = TOOLS[number].example(root)
        if number == 191:
            return [current["current"], current["previous"]]
        return [current["source"]]
    return []


@pytest.mark.parametrize("number", PROMPTS)
def test_web_request(number, tmp_path):
    names = selections(number, tmp_path)
    originals = {name: (tmp_path / name).read_bytes() for name in names}
    case = web_language.parse("Could you please " + PROMPTS[number] + "?", names)
    assert case and case[0] == number
    tool = TOOLS[number]
    result = tool.run(case[1], tmp_path)
    assert tool.verify(case[1], result, tmp_path)
    assert all((tmp_path / name).read_bytes() == data for name, data in originals.items())
    if number in (183, 184, 193):
        proof = tmp_path / result["files"][0]
        data = json.loads(proof.read_bytes())
        data["length"] += 1
        proof.write_text(json.dumps(data), encoding="utf8")
        assert not tool.verify(case[1], result, tmp_path)


@pytest.mark.parametrize("number", (183, 184, 193))
@pytest.mark.skipif(not web_tools._UNIX_HTTP, reason="Requires a Unix socket pair")
def test_debian_http_uses_only_a_socket_pair(number, tmp_path, monkeypatch):
    def deny(*args, **kwargs):
        pytest.fail("Unexpected network call")

    monkeypatch.setattr(web_tools, "HTTPServer", deny)
    monkeypatch.setattr(socket, "getaddrinfo", deny)
    monkeypatch.setattr(socket, "create_connection", deny)
    args = TOOLS[number].example(tmp_path)
    out = TOOLS[number].run(args, tmp_path)
    assert TOOLS[number].verify(args, out, tmp_path)
    assert json.loads((tmp_path / out["files"][0]).read_bytes())["bind"] == "AF_UNIX"


def test_probe_stops_without_a_result(tmp_path, monkeypatch):
    monkeypatch.setattr(web_tools, "cancelled", lambda: True)
    with pytest.raises(InterruptedError):
        TOOLS[193].run(TOOLS[193].example(tmp_path), tmp_path)
    assert [p.name for p in tmp_path.iterdir()] == ["article.html"]


@pytest.mark.parametrize("phrase,names", [
    ("Preview https://example.org", []),
    ("Test HTTP request with fields mail is my password", []),
    ('Test HTTP request with fields city is "Seattle" then send to Luke', []),
    ('Test a JSON request with fields tag="one" and tag="two"', []),
    ("Make a reverse proxy for public.com on port 8040", []),
    ("Prepare a reverse proxy for field.test on local port 70000", []),
    ("Make DNS records for field.test with TTL 600, evil to 127.0.0.1", []),
    ("Make DNS records for field.test with TTL 20, local to 192.0.2.10", []),
    ("Check uptime from 200, 400 and alert after 0 failures", []),
    ("Stage these two HTML files", ["before.html", "after.html"]),
    ("Measure latency for this page over 9 requests", ["one.html"]),
    ("Improve the reading order of this article", ["article.exe"]),
    ("Preview the local page", ["one.html", "two.html"]),
    ("Make a website then upload it", []),
    ("Run a container with an external service", []),
    ("Test a checkout for boots and charge my card", []),
    ('Test a checkout for "boots" with 2 in stock, 3 ordered at 400 cents', []),
])
def test_refuse_unbounded_or_missing_request(phrase, names):
    try:
        result = web_language.parse(phrase, names)
    except ActionError:
        return
    assert result is None


def test_accessible_rewrite_keeps_repeated_text_in_place(tmp_path):
    source = tmp_path / "copy.html"
    source.write_text("<h3>Fruit</h3><p>Apple</p><h4>Fruit</h4><p>Apple</p><p>Apple</p>", encoding="utf8")
    args = {"source": source.name}
    tool = TOOLS[197]
    out = tool.run(args, tmp_path)
    path = tmp_path / out["files"][0]
    page = path.read_text(encoding="utf8")
    assert "<h1>Fruit</h1><p>Apple</p><h2>Fruit</h2><p>Apple</p><p>Apple</p>" in page
    assert tool.verify(args, out, tmp_path)
    path.write_text(page.replace("<p>Apple</p>", "", 1), encoding="utf8")
    assert not tool.verify(args, out, tmp_path)


@pytest.mark.parametrize("extra", ["<div>Important</div>", "<p>missing end", "<script>void 0</script>"])
def test_article_never_silently_loses_unstructured_copy(extra, tmp_path):
    (tmp_path / "article.html").write_text("<h1>Hello</h1><p>Intro</p>" + extra, encoding="utf8")
    with pytest.raises((ValueError, Blocked)):
        web_tools.operation(197, {"source": "article.html"}, tmp_path)
