"""Closed project corpus and independent document checks. No path, URL or tool from a passage."""
import hashlib
import json
from pathlib import Path
import stat
from xml.etree import ElementTree as ET

ROOT = Path(__file__).resolve().parents[2]
METHOD = "tokenized_bm25"
TOOL = "pantheon.lexrank"
CHECK = "verifier:operator-envelope-reference@v1"
# path, exact bytes (including line endings), query, handwritten reference line, report section
SOURCES = {
    "brief": (
        ("docs/RECEIPT_RECONCILIATION.md", "9dada46b9acd9401acadd860bc4b335a52d1b3a0bfb64e1e453aca4f00aa11bf",
         "canonical match exists_identical", 6, "What happens on replay?"),
        ("docs/REPAIR_LEASE_RELEASE.md", "96da800d46c41a9a08ca718abd63eba3ad0e33f97dfdcc072a3c3b486fd8671b",
         "lease teardown cancellation", 3, "What happens on cancellation?")),
    "compare": (
        ("reports/W08_DATA.md", "0b7b46d79f0cd6201a9fffae4707a1a6b8f5b3c159eb9495f191650fd17011e3",
         "canonical CSV bytes", 12, "CSV round trip"),
        ("reports/W08_PDF.md", "f8b7abb758dfb8dae7ee42b9541c67afa0e9e64fd36fa323919bb6ec7273c013",
         "canonical PDF bytes", 12, "PDF creation")),
}
TITLES = {"brief": "Recovery and cancellation", "compare": "CSV and PDF output contracts"}
FILES = ("evidence.json", "report.html", "report.md")


def require(ok, why):
    if not ok:
        raise ValueError(why)


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def encode(obj):
    return json.dumps(obj, separators=(",", ":"), sort_keys=True, allow_nan=False).encode("ascii")


def digest(obj):
    return sha(encode(obj))


def read(path, limit=131072):
    info = path.lstat()
    require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and info.st_size <= limit
            and path.resolve(strict=True) == path and not info.st_file_attributes & 1024, "unsafe file")
    return path.read_bytes()


def source(spec):
    raw = read(ROOT / spec[0])
    require(sha(raw) == spec[1], "source input hash changed")
    return raw


def candidates(raw):
    lines = raw.splitlines(keepends=True)
    rows = []
    pos = 0
    for n, line in enumerate(lines, 1):
        text = line.rstrip(b"\r\n")
        if text.strip():
            rows.append(dict(id=f"L{n}", text=text.decode(), offset=pos, length=len(text), line=n))
        pos += len(line)
    require(0 < len(rows) <= 100, "line budget")
    return rows


def prepare(name, folder):
    """The host freezes one payload per file. An operator sees only IDs and plain strings."""
    from hive import pantheon_runtime as pan
    require(name in SOURCES, "choose brief or compare, no external corpus admitted")
    tool = pan.TOOLS[TOOL]
    require(tool["capabilities"] == ("hive:cap:C07",), "C07 unavailable")
    nodes, checks, steps, payloads = [], [], [], []
    for i, spec in enumerate(SOURCES[name], 1):
        rows = candidates(source(spec))
        payload = dict(query=spec[2], method=METHOD, k=1,
                       candidates=[dict(id=r["id"], text=r["text"]) for r in rows])
        payloads.append(encode(payload))
        steps.append(dict(capability=TOOL, args={"input": pan.input_name(i)}, action="run", attempts=2))
        nodes.append(dict(id=f"{name}{i}", operator=tool["operator"], operator_kind=tool["kinds"][0],
                          inputs=tool["ports"][0], outputs=tool["ports"][1], settings=dict(work_order_step=i)))
        checks.append(dict(step=i, output="envelope.json", verifier=CHECK, reference_kind="synthetic_fixture",
                           acceptance=dict(kind="operator-envelope-reference", tool_id=TOOL, compare="subset"),
                           reference=dict(status="ok", result=dict(method=METHOD, total_candidates=len(rows),
                                                                   ranking=[dict(id=f"L{spec[3]}", rank=1)]))))
    task = dict(task_id="hive:task:genie-" + name, task_rev=1, objective=TITLES[name],
                family="hive:family:research@v1", capability_ids=["hive:cap:C07"],
                mode="practice", activity="PRACTICE", risk="R1", constraints={},
                acceptance=dict(checks=checks, required_outputs=["envelope.json"]),
                budget=dict(input_tokens=0, output_tokens=0, spend=0, wall_seconds=40, attempts=2))
    recipe = dict(template="hive:rcp:RCP02", nodes=nodes, edges=[], combine="sequential",
                  run="sequential", verifier=CHECK, context_policy={})
    order = dict(schema="hive-work-order-v1", goal=TITLES[name], input=str(folder), steps=steps,
                 wall_s=40, disk_bytes=20 << 20)
    support = pan.support(task, recipe, order)
    require(support["executable"], "Pantheon capability unavailable " + str(support.get("blockers")))
    return (task, recipe, order), payloads


def passages(name, envelopes):
    rows = []
    for spec, env in zip(SOURCES[name], envelopes, strict=True):
        ranking, = env["result"]["ranking"]
        row = candidates(source(spec))[ranking["source_index"]]
        require(row.pop("id") == ranking["id"] and sha(row["text"].encode()) == ranking["text_sha256"]
                and ranking["rank"] == 1 and env["tool_id"] == TOOL and env["status"] == "ok", "ranking mismatch")
        rows.append(dict(row, path=spec[0], sha256=spec[1], section=spec[4]))
    return rows


def location(r):
    return f"{r['path']} L{r['line']}  |  byte {r['offset']} + {r['length']}  |  SHA-256 {r['sha256']}"


def provenance(jid, local):
    return ("D1 / HexGenieOS / Owner-approved local documents / " if local else "Project fixtures / ") + jid


def render(name, jid, rows, *, local=False):
    """Editable Markdown plus a self-contained, scriptless, printable UTF-8 document."""
    title = TITLES[name]
    note = provenance(jid, local)
    md = [f"# {title}", note]
    html = ET.Element("html", lang="en")
    head = ET.SubElement(html, "head")
    ET.SubElement(head, "meta", charset="utf-8")
    ET.SubElement(head, "title").text = title
    body = ET.SubElement(html, "body", style="max-width:54rem;margin:3rem auto;padding:0 1rem;"
                                             "font:18px/1.55 system-ui;color:#152a35;overflow-wrap:anywhere")
    ET.SubElement(body, "h1").text = title
    ET.SubElement(body, "p").text = note
    table = ET.SubElement(body, "table") if name == "compare" else None
    for r in rows:
        md.extend(["## " + r["section"], "    " + r["text"], location(r)])
        if table is None:
            block = ET.SubElement(body, "section")
            ET.SubElement(block, "h2").text = r["section"]
        else:
            tr = ET.SubElement(table, "tr")
            ET.SubElement(tr, "th", scope="row").text = r["section"]
            block = ET.SubElement(tr, "td")
        ET.SubElement(block, "blockquote").text = r["text"]
        ET.SubElement(block, "small").text = location(r)
    return {"report.md": ("\n\n".join(md) + "\n").encode(),
            "report.html": ET.tostring(html, encoding="utf-8"),
            "evidence.json": encode(dict(schema="genie-evidence-v1", job=jid, recipe=name, citations=rows))}


def verify(name, jid, files, *, local=False):
    """Parse the frozen output independently. No call to the renderer or the ranker."""
    require(tuple(sorted(files)) == FILES and all(type(v) is bytes and len(v) <= 65536 for v in files.values()),
            "document manifest")
    data = json.loads(files["evidence.json"])
    expected = []
    for path, pin, _, n, section in SOURCES[name]:
        raw = read(ROOT / path)
        require(sha(raw) == pin, "source drift")
        lines = raw.splitlines(keepends=True)
        start = sum(map(len, lines[:n-1]))
        quote = lines[n-1].rstrip(b"\r\n")
        expected.append(dict(section=section, text=raw[start:start+len(quote)].decode("utf-8"), path=path,
                             line=n, offset=start, length=len(quote), sha256=pin))
    require(files["evidence.json"] == encode(data) == encode(dict(schema="genie-evidence-v1", job=jid,
            recipe=name, citations=expected)), "citation bytes or schema")
    title = TITLES[name]
    note = ("D1 / HexGenieOS / Owner-approved local documents / " if local else "Project fixtures / ") + jid
    md = files["report.md"].decode().splitlines()
    require(md[:3] == ["# " + title, "", note] and len(md) == 15, "Markdown structure")
    raw = files["report.html"]
    require(b"<!" not in raw and b"<?" not in raw and b"\x00" not in raw, "active HTML")
    root = ET.fromstring(raw)
    seq = ["html", "head", "meta", "title", "body", "h1", "p"]
    seq += (["table"] + ["tr", "th", "td", "blockquote", "small"] * 2
            if name == "compare" else ["section", "h2", "blockquote", "small"] * 2)
    require([e.tag for e in root.iter()] == seq and root.findtext("head/title") == root.findtext("body/h1") == title
            and root.findtext("body/p") == note and not any(e.tail for e in root.iter()), "HTML structure")
    for el in root.iter():
        attrs = {"meta": {"charset": "utf-8"}, "html": {"lang": "en"}, "th": {"scope": "row"},
                 "body": {"style": "max-width:54rem;margin:3rem auto;padding:0 1rem;font:18px/1.55 system-ui;"
                                   "color:#152a35;overflow-wrap:anywhere"}}
        require(el.attrib == attrs.get(el.tag, {}) and (not len(el) or not el.text), "HTML attributes")
    blocks = root.findall("body/table/tr") if name == "compare" else root.findall("body/section")
    for i, (r, block) in enumerate(zip(expected, blocks, strict=True)):
        label = f"{r['path']} L{r['line']}  |  byte {r['offset']} + {r['length']}  |  SHA-256 {r['sha256']}"
        require(md[3+i*6:9+i*6] == ["", "## " + r["section"], "", "    " + r["text"], "", label],
                "Markdown citation")
        require(list(block.itertext()) == [r["section"], r["text"], label], "HTML citation")
    return expected
