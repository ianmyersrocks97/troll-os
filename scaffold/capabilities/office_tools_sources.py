"""Read user-authorized offline captures as data. URLs identify sources, never network requests."""
from __future__ import annotations

import csv
from datetime import date
from email.utils import parsedate_to_datetime
from html import escape
from html.parser import HTMLParser
from io import StringIO
import re
from urllib.parse import urljoin, urlsplit, urldefrag
from xml.etree import ElementTree

from .core import Blocked
from .office_tools_utilities import image
from .productivity_base import (cents, digest, entries, integer, key, load, read, records, report,
                                require, source, text, tools, write)
from .productivity_personal import offset_time

HANDSFREE_LEVEL = "H1"
DATA_CLASS_MAX = "P0"
_SAVED = "Only authorized local captures. No live web access. "

SPECS = {
    101: ("read a saved article|browse an offline page", _SAVED + "Text-only reader, restricted to the selected HTTPS origins."),
    102: ("search saved web pages|find a dated fact", _SAVED + "Rank exact query terms in dated text with excerpt offsets."),
    103: ("import an authorized download|verify a download", _SAVED + "Validate captured bytes, URL chain, type, size and known hash. Network download unavailable."),
    104: ("read my RSS feed|read saved feed entries", _SAVED + "RSS 2.0 with GUIDs and publication timestamps."),
    105: ("bookmark a page|save a page for offline reading", _SAVED + "Save a tagged, searchable bookmark and static reader copy."),
    106: ("compare product specs|compare product specifications", _SAVED + "Require supplied model IDs and literal named specifications."),
    107: ("archive a saved web page|make an offline archive", _SAVED + "Text and omission inventory. Does not copy scripts or remote assets."),
    108: ("extract a web table|read a table from a page", _SAVED + "Exact rectangular HTML tables with one header row and no merged cells."),
    109: ("find matching feed entries|check RSS for new items", _SAVED + "One manual pass using a caller-supplied seen list. No scheduler, polling or delivery."),
    110: ("check website links|find broken links", _SAVED + "Compare local page links with supplied same-origin response records. No crawler."),
    111: ("import a public dataset|check a dataset version", _SAVED + "Validate an already acquired public CSV using its trusted source manifest."),
    112: ("search downloaded papers|rank a bibliography", _SAVED + "Rank selected article text with supplied bibliographic data. No remote indexes."),
    113: ("compare news reports|check event coverage", _SAVED + "Same-event literal claims with explicit event dates and source attribution."),
    114: ("summarize a web page|summarize a saved article", _SAVED + "Extractive summary with offsets in normalized visible text."),
    115: ("extract source facts|extract facts from pages", _SAVED + "Literal label-value fields, evidence spans and explicit missing data."),
    116: ("compare retailer prices|track product prices", _SAVED + "Dated, exact SKU and currency matches. Integer minor units. No live refresh."),
    117: ("compare provider terms|compare service terms", _SAVED + "Version-dated, exact clause headings and quotes. No legal interpretation."),
    118: ("review literature|build a cited literature review", _SAVED + "Source-supported excerpts and explicit differences on supplied research fields. No inferred claims."),
    119: ("compare conflicting claims|check primary sources", _SAVED + "Source groups are caller-declared. Conflicts remain unresolved for review."),
    120: ("update my evidence library|update an evidence graph", _SAVED + "Manual versioned ledger updates with hash checks, dedupe and dependency retractions. No background refresh."),
}


def _url(value):
    link = text(value, 700)
    parsed = urlsplit(link)
    require(parsed.scheme == "https" and not parsed.fragment and parsed.hostname
            and re.fullmatch(r"[A-Za-z0-9.-]+", parsed.netloc) and parsed.netloc == parsed.hostname
            and all(0 < len(word) <= 63 and not word.startswith("-") and not word.endswith("-")
                    for word in parsed.netloc.split("."))
            and not re.search(r"[\s\\]", link),
            "Use a canonical HTTPS URL without credentials, a port, spaces or a fragment.")
    return link


def _guard(d):
    if d.get("authorized") is not True or any(d.get(x) for x in
                                                ("network", "fetch", "subscribe", "watch", "download", "crawl")):
        raise Blocked("Use authorized saved captures. Live browsing, downloads and monitoring require separate approval.")
    allowed = set()
    for name in entries(d["origins"], 32):
        origin = _url(name)
        require(origin == "https://" + urlsplit(origin).netloc, "Specify origins without paths.")
        allowed.add(origin)
    return allowed


def _authorized(url, allowed):
    canonical = _url(url)
    if "https://" + urlsplit(canonical).netloc not in allowed:
        raise Blocked("The source is outside the approved origin list.")
    return canonical


class _Page(HTMLParser):
    """Extract inert text, link references and simple tables. Re-render only escaped text."""
    HIDDEN = {"script", "style", "template", "noscript", "svg", "iframe", "object", "head"}
    BLOCKS = {"h1", "h2", "h3", "h4", "h5", "h6", "p", "li", "div", "article", "section",
              "blockquote", "tr", "br", "dt", "dd", "pre", "td", "th"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.hidden = []
        self.parts, self.links, self.tables = [], [], []
        self.omitted = 0
        self.row = self.table = self.cell = None

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag in {"img", "script", "video", "audio", "iframe", "object", "link", "embed", "source"}:
            self.omitted += 1
        if tag in self.HIDDEN:
            self.hidden.append(tag)
        if self.hidden:
            return
        if tag == "a" and "href" in attrs and attrs["href"]:
            self.links.append(attrs["href"])
            require(len(self.links) <= 500)
        if tag in self.BLOCKS:
            self.parts.append("\n")
        if tag == "table":
            require(self.table is None and len(self.tables) < 30, "Choose unnested tables.")
            self.table = []
        elif tag == "tr" and self.table is not None:
            require(self.row is None and len(self.table) < 1001)
            self.row = []
        elif tag in ("th", "td") and self.row is not None:
            require(self.cell is None and len(self.row) < 64 and all(attrs.get(k, "1") == "1" for k in ("colspan", "rowspan")),
                    "Choose a rectangular web table with no merged cells.")
            self.cell = []

    def handle_endtag(self, tag):
        if self.hidden:
            if self.hidden[-1] == tag:
                self.hidden.pop()
            return
        if tag in self.BLOCKS:
            self.parts.append("\n")
        if tag in ("td", "th") and self.cell is not None:
            self.row.append(" ".join("".join(self.cell).split()))
            self.cell = None
        elif tag == "tr" and self.row is not None:
            require(self.cell is None)
            self.table.append(self.row)
            self.row = None
        elif tag == "table" and self.table is not None:
            require(self.row is None)
            self.tables.append(self.table)
            self.table = None

    def handle_data(self, data):
        if not self.hidden:
            self.parts.append(data)
            if self.cell is not None:
                self.cell.append(data)

    def body(self):
        self.close()
        require(not self.hidden and self.table is None, "The captured HTML is incomplete.")
        lines = [" ".join(s.split()) for s in "".join(self.parts).splitlines()]
        return text("\n".join(x for x in lines if x), 400_000, multiline=True)


def _pages(d, root, allowed):
    result = []
    total = 0
    for row in records(d["pages"], "id url title date file", 40, unique="id"):
        path = source(root, row["file"], (".html", ".htm", ".txt", ".md"), 400_000)
        total += path.stat().st_size
        require(total <= 2_000_000)
        url = _authorized(row["url"], allowed)
        title = text(row["title"], 240)
        stamp = date.fromisoformat(row["date"]).isoformat()
        raw = path.read_bytes().decode("utf-8")
        parsed = _Page()
        if path.suffix.lower() in (".html", ".htm"):
            parsed.feed(raw)
            body = parsed.body()
        else:
            body = text(raw, 400_000, multiline=True)
        meta = {"id": row["id"], "url": url, "title": title, "date": stamp, "sha256": digest(path)}
        result.append((meta, body, parsed, row))
    return result


def _reader(meta, body):
    paragraphs = "".join("<p>" + escape(line) + "</p>" for line in body.splitlines())
    return ('<!doctype html><html lang="en"><meta charset="utf-8">'
            '<meta http-equiv="Content-Security-Policy" content="default-src \'none\'; base-uri \'none\'">'
            '<meta name="viewport" content="width=device-width, initial-scale=1">'
            f'<title>{escape(meta["title"])}</title><main><h1>{escape(meta["title"])}</h1>'
            f'<p>{escape(meta["url"])} · {meta["date"]}</p>{paragraphs}</main></html>')


def _span(body, start, end):
    require(0 <= start < end <= len(body))
    return {"start": start, "end": end, "quote": body[start:end]}


def _rank(n, d, pages):
    query = sorted(set(re.findall(r"[\w-]+", text(d["query"], 160))))
    require(0 < len(query) <= 12, "Use up to twelve query terms.")
    start, end = date.fromisoformat(d["start"]), date.fromisoformat(d["end"])
    require(start <= end)
    ranked = []
    for meta, body, _, row in pages:
        if not start <= date.fromisoformat(meta["date"]) <= end:
            continue
        terms = {}
        for word in query:
            found = re.search(r"(?<!\w)" + re.escape(word) + r"(?!\w)", body, flags=re.I)
            if found:
                terms[word] = _span(body, found.start(), found.end())
        if not terms:
            continue
        extra = {}
        if n == 112:
            extra = {"authors": [text(a, 120) for a in entries(row["authors"], 60)],
                     "publication": text(row["publication"], 150)}
        first = min(v["start"] for v in terms.values())
        ranked.append({"source": meta, "hits": terms, "matched_terms": len(terms), **extra,
                       "excerpt": _span(body, max(0, first - 60), min(len(body), first + 130))})
    return {"ranked": sorted(ranked, key=lambda r: (-r["matched_terms"], r["source"]["id"]))}


def _download(n, d, root, allowed):
    manifest = d["manifest"]
    url = _authorized(manifest["url"], allowed)
    chain = [_authorized(s, allowed) for s in entries(manifest["redirects"], 4, empty=True)]
    require(len(set(chain + [url])) == len(chain) + 1, "The supplied redirect chain loops.")
    path = source(root, d["source"], (".txt", ".json", ".csv", ".png"), 2_000_000)
    suffix = path.suffix.lower()
    mime = {".txt": "text/plain", ".json": "application/json", ".csv": "text/csv", ".png": "image/png"}[suffix]
    require(mime == manifest["mime"] and path.stat().st_size == integer(manifest["bytes"], 1, 2_000_000)
            and digest(path) == manifest["sha256"], "The capture does not match its supplied size, media type or digest.")
    raw = path.read_bytes()
    if suffix == ".png":
        image(root, d["source"])
    elif suffix == ".json":
        load(root, d["source"])
    else:
        text(raw.decode("utf-8"), 2_000_000, multiline=True)
    meta = {"url": url, "redirects": chain, "sha256": digest(path), "mime": mime, "bytes": len(raw), "local": True}
    if n == 111 or suffix == ".csv":
        require(suffix == ".csv")
        reader = csv.reader(StringIO(raw.decode("utf-8")), strict=True)
        try:
            fields = next(reader)
            require(1 <= len(fields) == len(set(fields)) <= 64 and all(text(v, 80) for v in fields))
            count = 0
            for row in reader:
                count += 1
                require(len(row) == len(fields) and count <= 25_000)
            require(count > 0)
        except (StopIteration, csv.Error):
            raise ValueError("The CSV structure is invalid.") from None
        if n == 111:
            require(manifest["public"] is True and fields == manifest["schema"])
            meta.update(dataset=key(manifest["dataset"]), version=key(manifest["version"]),
                        agency=text(manifest["agency"], 100), published=date.fromisoformat(manifest["date"]).isoformat())
        meta.update(fields=fields, rows=count)
    return meta, {"imported" + suffix: raw}


def _feed(n, d, root, allowed):
    url = _authorized(d["url"], allowed)
    path = source(root, d["source"], (".rss", ".xml"), 512_000)
    raw = path.read_bytes().decode("utf-8")
    require(not re.search(r"<!\s*(?:DOCTYPE|ENTITY)", raw, re.I), "RSS must be free of declarations and entities.")
    try:
        feed = ElementTree.fromstring(raw)
    except ElementTree.ParseError:
        raise ValueError("Choose a well-formed RSS 2.0 file.") from None
    require(feed.tag == "rss" and feed.get("version") == "2.0")
    since, asof = offset_time(d["since"]), offset_time(d["as_of"])
    require(since <= asof)
    seen = {text(s, 200) for s in entries(d.get("seen", []), 5000, empty=True)}
    rule = text(d["term"], 80).casefold() if n == 109 else ""
    hits = []
    consumed = set(seen)
    for item in entries(feed.findall("./channel/item"), 500, empty=True):
        gid = text(item.findtext("guid"), 200)
        published = parsedate_to_datetime(text(item.findtext("pubDate"), 100))
        require(published.tzinfo is not None, "Feed entries need timezone offsets.")
        title = text(item.findtext("title"), 512)
        if gid in consumed or not since <= published <= asof or rule not in title.casefold():
            continue
        consumed.add(gid)
        hits.append({"guid": gid, "title": title, "url": _authorized(item.findtext("link"), allowed),
                     "published": published.isoformat(), "age_seconds": int((asof - published).total_seconds())})
    return {"feed": url, "new": hits, "seen": sorted(consumed), "delivered": False}


def _links(meta, parsed, d, allowed):
    present = {}
    for record in records(d["responses"], "url status", 500, empty=True):
        url = _authorized(record["url"], allowed)
        require(url not in present and urlsplit(url).netloc == urlsplit(meta["url"]).netloc)
        present[url] = integer(record["status"], 100, 599)
    observed, rejected = [], 0
    for ref in parsed.links:
        link = urldefrag(urljoin(meta["url"], ref))[0]
        if urlsplit(link).netloc != urlsplit(meta["url"]).netloc or not link.startswith("https://"):
            rejected += 1
            continue
        status = present.get(_url(link))
        observed.append({"url": link, "status": status, "broken": status >= 400 if status is not None else None})
    return {"source": meta, "links": observed, "omitted_external": rejected}


def _evidence(body, fields):
    evidence = {}
    for label in fields:
        pattern = r"^" + re.escape(label) + r":[ \t]*([^\n]+)$"
        matches = list(re.finditer(pattern, body, re.M | re.I))
        require(len(matches) <= 1, "A source repeats a label. Select an unambiguous excerpt.")
        if not matches:
            evidence[label] = None
            continue
        hit = matches[0]
        evidence[label] = {"value": text(hit.group(1).strip(), 1000), **_span(body, hit.start(), hit.end())}
    return evidence


def _quotes(body):
    from scaffold.docs_pipeline.local_summary import extractive_summary_contract
    from scaffold.docs_pipeline.local_summary import _SENTENCE_SPLIT_RE
    summary = extractive_summary_contract(body, max_chars=1200)
    require(summary["ok"], "Select an article with short, complete sentences.")
    parts = [s.strip() for s in _SENTENCE_SPLIT_RE.split(body.strip()) if s.strip()]
    quotes, cursor = [], 0
    for i, sentence in enumerate(parts):
        start = body.index(sentence, cursor)
        cursor = start + len(sentence)
        if i in summary["source_indices"]:
            quotes.append(_span(body, start, cursor))
    require(summary["summary"] == " ".join(q["quote"] for q in quotes))
    return quotes


def _compare(n, d, pages):
    fields = [text(value, 80) for value in entries(d["fields"], 24)]
    require(len({v.casefold() for v in fields}) == len(fields) and all(":" not in field for field in fields))
    require(len(pages) >= (1 if n == 115 else 2), "Select at least two sources to compare.")
    labels = {106: ["Model"], 113: ["Event", "Event date"], 117: ["Provider", "Version date"]}
    all_fields = list(dict.fromkeys(labels.get(n, []) + fields))
    rows = []
    for meta, body, _, raw in pages:
        data = _evidence(body, all_fields)
        for label in labels.get(n, []):
            require(data[label], f"Source lacks the required {label} label.")
        row = {"source": meta, "evidence": data}
        if n == 106:
            require(raw["model"] == data["Model"]["value"])
        if n == 113:
            require(data["Event"]["value"] == text(d["event"], 150)
                    and date.fromisoformat(data["Event date"]["value"]) == date.fromisoformat(d["event_date"]))
        if n == 117:
            date.fromisoformat(data["Version date"]["value"])
        if n in (118, 119):
            require(type(raw["primary"]) is bool)
            row.update(primary=raw["primary"], source_group=key(raw["source_group"]))
        rows.append(row)
    differences = [f for f in fields if len({r["evidence"][f]["value"] for r in rows if r["evidence"][f]}) > 1]
    missing = {f: [r["source"]["id"] for r in rows if not r["evidence"][f]] for f in fields}
    result = {"sources": rows, "differing_values": differences, "missing": missing}
    extra = {}
    if n in (118, 119):
        question = text(d["question"], 300)
        result.update(question=question, distinct_declared_primary_groups=len({r["source_group"] for r in rows if r["primary"]}),
                      unresolved=differences, missing_primary_evidence=[
                          f for f in fields if not any(row["primary"] and row["evidence"][f] for row in rows)])
        lines = [question, "", "Source excerpts"]
        for field in fields:
            lines.append("\n" + field + (" (conflicting values)" if field in differences else ""))
            for row in rows:
                meta = row["source"]
                quote = row["evidence"][field]
                cite = f'{meta["id"]}, {meta["date"]}, {meta["url"]}'
                lines.append(f'{cite} — {quote["quote"] if quote else "No matching statement"}')
        extra["review.txt"] = "\n".join(lines) + "\n"
    return result, extra


def _prices(d, pages):
    sku, currency = key(d["sku"]), text(d["currency"], 3)
    require(re.fullmatch(r"[A-Z]{3}", currency))
    prices, seen = [], set()
    for meta, body, _, _ in pages:
        labels = _evidence(body, ["SKU", "Currency", "Price cents"])
        require(all(labels.values()) and labels["SKU"]["value"] == sku and labels["Currency"]["value"] == currency)
        token = labels["Price cents"]["value"]
        require(re.fullmatch(r"[0-9]{1,10}", token))
        retailer = urlsplit(meta["url"]).netloc
        pair = retailer, meta["date"]
        require(pair not in seen, "Choose one observation per retailer per day.")
        seen.add(pair)
        prices.append({"source": meta, "retailer": retailer, "cents": cents(int(token)), "evidence": labels})
    prices.sort(key=lambda p: (p["source"]["date"], p["retailer"]))
    return {"sku": sku, "currency": currency, "observations": prices,
            "lowest_cents": min(p["cents"] for p in prices)}


def _library(d, root, pages):
    # A previous version is accepted only with its original digest and valid ordered references.
    previous = {"version": 0, "records": []}
    before = None
    if d.get("previous") is not None:
        before = digest(source(root, d["previous"], (".json",)))
        require(before == d["previous_sha256"], "The previous ledger differs from its expected digest.")
        previous = load(root, d["previous"])
    version = integer(previous["version"], 0, 100000) + 1
    indexed, by_hash = {}, {}
    for row in records(previous["records"], "id url sha256 date depends status", 500, unique="id", empty=True):
        require(row["status"] in ("active", "retracted", "affected") and row["sha256"] not in by_hash
                and set(entries(row["depends"], 30, empty=True)) <= set(indexed))
        indexed[row["id"]] = row.copy()
        by_hash[row["sha256"]] = row["id"]
    aliases = previous.get("duplicates", {}).copy()
    require(type(aliases) is dict and all(key(alias) not in indexed and key(ref) in indexed
                                         for alias, ref in aliases.items()))
    for meta, body, _, raw in pages:
        ident = meta["id"]
        if ident in aliases:
            require(indexed[aliases[ident]]["sha256"] == meta["sha256"], "Duplicate IDs cannot be rebound.")
            continue
        if ident in indexed:
            require(indexed[ident]["sha256"] == meta["sha256"], "New versions need distinct source IDs.")
            continue
        if meta["sha256"] in by_hash:
            aliases[ident] = by_hash[meta["sha256"]]
            continue
        deps = sorted({aliases.get(key(k), k) for k in entries(raw.get("depends", []), 30, empty=True)})
        require(set(deps) <= set(indexed), "List source records before the entries that depend on them.")
        indexed[ident] = {**meta, "depends": deps, "status": "active", "excerpt": _quotes(body)[0]}
        by_hash[meta["sha256"]] = ident
    require(len(indexed) <= 500 and len(aliases) <= 500)
    for ident in entries(d["retract"], 500, empty=True):
        indexed[aliases.get(key(ident), ident)]["status"] = "retracted"
    for row in indexed.values():
        if row["status"] == "active" and any(indexed[k]["status"] != "active" for k in row["depends"]):
            row["status"] = "affected"
    return {"version": version, "previous_sha256": before, "records": list(indexed.values()), "duplicates": aliases}


def _evaluate(n, d, root):
    allowed = _guard(d)
    if n in (103, 111):
        return _download(n, d, root, allowed)
    if n in (104, 109):
        return _feed(n, d, root, allowed), {}
    if n == 120 and not d["pages"]:
        require(d.get("previous") and d["pages"] == [])
        return _library(d, root, []), {}
    pages = _pages(d, root, allowed)
    if n in (102, 112):
        return _rank(n, d, pages), {}
    if n in (106, 113, 115, 117, 118, 119):
        return _compare(n, d, pages)
    if n == 116:
        return _prices(d, pages), {}
    if n == 120:
        return _library(d, root, pages), {}
    require(len(pages) == 1)
    meta, body, parsed, _ = pages[0]
    if n in (101, 105, 107):
        result = {"source": meta, "characters": len(body), "assets_omitted": parsed.omitted,
                  "captured_at": offset_time(d["captured_at"]).isoformat()}
        if n == 105:
            result["tags"] = sorted({key(k) for k in entries(d["tags"], 30)})
        return result, {"reader.html": _reader(meta, body)}
    if n == 108:
        table = parsed.tables[integer(d["table_index"], 0, len(parsed.tables) - 1)]
        fields = [text(k, 100) for k in entries(d["schema"], 64)]
        require(len(table) > 1 and table[0] == fields and len(set(fields)) == len(fields)
                and all(len(row) == len(fields) for row in table), "The selected table differs from the expected schema.")
        return {"source": meta, "fields": fields, "rows": [dict(zip(fields, row)) for row in table[1:]]}, {}
    if n == 110:
        return _links(meta, parsed, d, allowed), {}
    return {"source": meta, "quotes": _quotes(body)}, {"visible-text.txt": body}


def operation(n, d, root):
    result, extra = _evaluate(n, d, root)
    filename = "ledger" if n == 120 else f"source-{n}"
    if n == 120:
        filename += f'-{result["version"]:06d}'
    return {"files": [report(root, filename, result), *[write(root, k, v) for k, v in extra.items()]]}


def verify(n, d, out, root):
    first, *extra = out["files"]
    meta = load(root, first)
    expected, files = _evaluate(n, d, root)
    if meta != expected or extra != list(files):
        return False
    for path, raw in files.items():
        if (raw != read(root, path) if isinstance(raw, str) else raw != source(root, path).read_bytes()):
            return False
    if n in (103, 111):
        return digest(source(root, extra[0])) == d["manifest"]["sha256"]
    if n in (104, 109):
        seen = {i["guid"] for i in meta["new"]}
        return len(seen) == len(meta["new"]) and not seen.intersection(d.get("seen", []))
    if n == 114:
        raw = read(root, extra[0])
        return all(q["quote"] == raw[q["start"]:q["end"]] for q in meta["quotes"])
    if n == 120:
        state = {x["id"]: x["status"] for x in meta["records"]}
        return all(all(state[k] == "active" for k in r["depends"]) for r in meta["records"] if r["status"] == "active")
    return True


def example(n, root):
    a, b = "https://archive.invalid", "https://source.invalid"
    d = {"authorized": True, "origins": [a, b]}
    if n in (103, 111):
        path = write(root, "saved.csv", "year,total\n2024,8\n2025,11\n")
        manifest = {"url": a + "/annual.csv", "redirects": [a + "/public/annual.csv"], "mime": "text/csv",
                    "sha256": digest(root / path), "bytes": (root / path).stat().st_size, "public": True,
                    "dataset": "sample", "schema": ["year", "total"], "version": "v2", "agency": "Fixture archive",
                    "date": "2026-02-08"}
        return {**d, "source": path, "manifest": manifest}
    if n in (104, 109):
        items = "".join(f"<item><guid>{idx}</guid><title>{title}</title><link>{a}/{idx}</link>"
                        f"<pubDate>Fri, 09 Jan 2026 10:00:00 GMT</pubDate></item>"
                        for idx, title in [(1, "Garden review"), (2, "Map"), (1, "Garden review")])
        path = write(root, "saved.rss", '<rss version="2.0"><channel>' + items + '</channel></rss>')
        return {**d, "source": path, "url": a + "/rss", "since": "2026-01-08T00:00:00Z",
                "as_of": "2026-01-10T00:00:00Z", "term": "garden", "seen": []}
    rows = []
    for i, origin in enumerate([a, b], 1):
        label = "blue" if i == 1 else "green"
        html = (f'<article><h1>Garden review {i}</h1><p>The map displays a garden. The garden is near a pond.</p>'
                f'<p>Model: cart{i}</p><p>Color: {label}</p><p>Event: Show</p><p>Event date: 2026-01-01</p>'
                f'<p>Provider: site{i}</p><p>Version date: 2026-01-0{i}</p><p>SKU: plant-01</p>'
                f'<p>Currency: USD</p><p>Price cents: {1700 - 100 * i}</p><script>discardThis()</script>'
                '<a href="/map">Map</a><a href="/old">Archive</a><a href="https://other.invalid">Unrelated</a>'
                '<table><tr><th>Map</th><th>Zone</th></tr><tr><td>Garden</td><td>A</td></tr></table></article>')
        path = write(root, f"capture{i}.html", html)
        rows.append({"id": "r" + str(i), "file": path, "title": "Garden map", "url": origin + "/show",
                     "date": f"2026-01-0{i}", "model": f"cart{i}", "authors": ["Fixture author"], "primary": i == 1,
                     "source_group": f"g{i}", "publication": "Example journal", "depends": [] if i == 1 else ["r1"]})
        if n in (101, 105, 107, 108, 110, 114):
            break
    d["pages"] = rows
    if n in (101, 105, 107):
        d.update(captured_at="2026-01-03T12:00:00Z")
        if n == 105:
            d.update(tags=["garden", "design"])
    elif n in (102, 112):
        d.update(query="garden map", start="2026-01-01", end="2026-01-31")
    elif n == 108:
        d.update(table_index=0, schema=["Map", "Zone"])
    elif n == 110:
        d.update(responses=[{"url": a + "/map", "status": 200}, {"url": a + "/old", "status": 404}])
    elif n == 116:
        d.update(currency="USD", sku="plant-01")
    elif n == 120:
        d.update(retract=["r1"])
    elif n != 114:
        d.update(fields=["Color", "Material"])
        if n == 113:
            d.update(event="Show", event_date="2026-01-01")
        if n in (118, 119):
            d.update(question="How do the reported colors compare?")
    return d


TOOLS = tools(SPECS, operation, example, verify)
