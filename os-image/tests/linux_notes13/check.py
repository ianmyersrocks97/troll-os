"""Independent host readback for an already authenticated builder8 stdout frame."""
import io
import json
from pathlib import Path
import sys
import zipfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import contract as c

CODE = "5e46d8258584c7de5a404392a4e4251a609046d8ca811b0206771330f7e1cfe3"
TAR = "f86b643e1e23661446b0c476a6c7a2955c5144936f3757737894f18ae29c65f9"
TITLES = {"compare": "What changed in the booking deadline?", "checklist": "Check the booking deadlines"}
SECTIONS = {"compare": ("April · before", "May · after"), "checklist": ("Check April", "Check May")}


def lock():
    document = json.loads((HERE / "bridge.lock.json").read_bytes())
    c.need(document["code"] == CODE == c.sha(c.encode(document["members"]))
           and document["application"] == c.version(CODE) and document["media_sha256"] == TAR, "bridge-lock")
    return document


def expected(recipe, job):
    """Rebuild the fixture bytes without importing HIVE, DBOS or the guest scripts."""
    title = TITLES[c.recipe(recipe)]
    c.start(dict(job=job, intent=c.PAYLOAD, version=CODE))
    compare = recipe == "compare"
    citations, blocks = [], []
    paragraphs = ["# " + title, "Project fixtures / " + job]
    for (rel, pin), label in zip(c.NOTES.items(), SECTIONS[recipe], strict=True):
        original = HERE.parents[2] / rel
        c.need(original.resolve(strict=True) == original and 0 < original.stat().st_size <= 4096, "fixture-path")
        raw = original.read_bytes().replace(b"\r\n", b"\n")
        c.need(c.sha(raw) == pin, "fixture-drift")
        lines = raw.splitlines(keepends=True)
        start, quote = len(lines[0]) + len(lines[1]), lines[2].rstrip(b"\n")
        text = quote.decode("ascii")
        location = f"{rel} L3  |  byte {start} + {len(quote)}  |  SHA-256 {pin}"
        citations.append(dict(section=label, path=rel, text=text, sha256=pin, offset=start, length=len(quote), line=3))
        paragraphs.extend(["## " + label, "    " + text, location])
        quote_html = f"<blockquote>{text}</blockquote><small>{location}</small>"
        if compare:
            blocks.append(f'<tr><th scope="row">{label}</th><td>{quote_html}</td></tr>')
        else:
            blocks.append(f"<section><h2>{label}</h2>{quote_html}</section>")
    body = "".join(blocks)
    if compare:
        body = "<table>" + body + "</table>"
    markup = (f'<html lang="en"><head><meta charset="utf-8" /><title>{title}</title></head>'
              '<body style="max-width:54rem;margin:3rem auto;padding:0 1rem;'
              'font:18px/1.55 system-ui;color:#152a35;overflow-wrap:anywhere">'
              f'<h1>{title}</h1><p>Project fixtures / {job}</p>{body}</body></html>')
    docs = {"evidence.json": c.encode(dict(schema="genie-evidence-v1", job=job, recipe=recipe,
                                            citations=citations))[:-1],
            "report.html": markup.encode("utf-8"), "report.md": ("\n\n".join(paragraphs) + "\n").encode("utf-8")}
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as archive:
        for filename in sorted(docs):
            member = zipfile.ZipInfo(filename)
            member.create_system = 3
            member.external_attr = 0o100600 << 16
            archive.writestr(member, docs[filename], compress_type=zipfile.ZIP_DEFLATED, compresslevel=6)
    return docs, c.sha(buf.getvalue())


def single(result, recipe):
    c.need(type(result) is dict and set(result) == {
        "recipe", "job", "intent", "artifact", "members", "verdicts", "seal", "budgets", "dbos_attempts",
        "dbos_steps", "hive_acceptances", "reopened", "publication_unchanged"
    } and result["recipe"] == recipe and result["reopened"] is True and result["publication_unchanged"] is True,
        "result-schema")
    for key, count in (("dbos_attempts", 2), ("dbos_steps", 4), ("hive_acceptances", 1)):
        c.need(type(result[key]) is int and result[key] == count, "result-count")
    docs, artifact = expected(recipe, result["job"])
    c.need(result["artifact"] == artifact and type(result["members"]) is dict
           and result["members"].keys() == docs.keys() | {"receipt.json"}, "artifact")
    c.digest(result["intent"])
    for name, raw in docs.items():
        c.need(result["members"][name] == c.sha(raw), "document-bytes")
    receipt = c.digest(result["members"]["receipt.json"])
    c.need(result["seal"] == c.sha(c.encode(dict(folder="files-" + result["job"][3:],
                                                  digest=receipt, artifact=artifact))), "sealed-proposal")
    c.need(type(result["verdicts"]) is list and len(result["verdicts"]) == 2
           and type(result["budgets"]) is list and len(result["budgets"]) == 2, "evidence")
    for item in result["verdicts"]:
        c.digest(item)
    for b in result["budgets"]:
        c.need(type(b) is dict and set(b) == {"ram_bytes", "disk_bytes", "cpu_busy", "cpu_total"}, "resources")
        c.budget(b["ram_bytes"], b["disk_bytes"], b["cpu_busy"], b["cpu_total"])


def validate(raw):
    """Content integrity only. Builder8 must bind this to its own challenge and fresh no-NIC boot."""
    c.need(type(raw) is bytes and len(raw) <= c.LIMIT, "stdout")
    stream = io.BytesIO(raw)
    record = c.read(stream)
    c.need(stream.read(1) == b"", "trailing")
    current = lock()
    base = dict(schema="hexgenie-linux-notes13-v1", status="PASS", payload=c.PAYLOAD, inventory=c.INVENTORY,
                code=CODE, application=current["application"], hive_yaml="6.0.3", dbos_yaml="6.0.4",
                dbos="3.7.0", accounting="fixture", model_calls=0, paid_usd=0)
    c.need("results" in record and c.encode({k: v for k, v in record.items() if k != "results"}) == c.encode(base),
           "guest-header")
    results = record["results"]
    c.need(type(results) is list and len(results) == 2, "recipes")
    for result, name in zip(results, c.RECIPES, strict=True):
        single(result, name)
    for key in ("job", "intent", "artifact"):
        c.need(results[0][key] != results[1][key], "duplicate-recipe")
    return record


if __name__ == "__main__":
    c.need(len(sys.argv) == 1, "bounded-stdin-only")
    packet = validate(sys.stdin.buffer.read(c.LIMIT + 1))
    print(json.dumps(dict(content="PASS", boot="NOT_CHECKED", recipes=len(packet["results"])), sort_keys=True))
