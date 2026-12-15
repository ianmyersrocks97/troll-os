"""Check the detached page, reviewed development evidence and local preservation scope."""
import hashlib
import json
import os
import re
import stat
import sys
from html.parser import HTMLParser
from pathlib import Path, PureWindowsPath
from urllib.parse import urljoin, urlsplit


ROOT = Path("D:/hive-work/hx-resume-20261213/integration")
PACKETS = ROOT / "ledger/overseer/packets"
SITE = Path("D:/Repos/mominc-mbs.github.io")
PUBLIC = ROOT / "scaffold/website/hex-genesis"
PINS = {
    "W00/observed.json": "645084316b38777b8e6ed63c078a8274f7a20cd08b4dbf48b8c3088b717a28e9",
    "W21/s9-static-routes.json": "8efb2b125feb69b4c6347be7fbb6d1a42198d4544547af76ae5ed6546f8f0063",
    "W21/s9-public-links.json": "3aa94e44b5f5b6e31555f7c68a8623d7bae14db78197cd6f4775eef1a27d5629",
    "W08/integration.json": "d906d90359a19364d4367913e75be54286654f385677b1d0cb083a981ec81c6c",
    "W13-FILE/integration.json": "9903e87da7cc48ba68da73714fd97cd6bfcab838bf65e478007dc459754385f7",
    "W08/review.md": "907628d39957a7ea3fbaf56914ec763684ae5ffa937b0798a57baf1fbb656e0b",
    "W13-FILE/review.md": "4504c0029f1e8c2702357d0d1be7d33f356065e7054634e88a2ac7e082792ff0",
}
# Freeze the entire approved projection, including otherwise invisible CSS, SVG and metadata.
PUBLIC_SHA = {
    "index.html": "72948a8a6696e24edf7f788640409cd8be4eee77fa2b24e512c9e20b39c4e6d4",
    "preview.css": "13acd2607a125d311d60dbb7e85355cd181e71d893ebb1a19a3e426a6e3ea5ea",
    "capabilities.json": "442f5e5f2d62969aa0be54395edbab6e348672106787d38fc962f16f79612937",
}


def sha(data):
    return hashlib.sha256(data).hexdigest()


def canonical(obj):
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()


def require(ok, message):
    if not ok:
        raise ValueError(message)


def safe(name):
    require(all(re.fullmatch(r"[A-Za-z0-9_-]+(?:\.[A-Za-z0-9_-]+)*", part)
                and not PureWindowsPath(part).is_reserved() for part in name.split("/")), "invalid relative path")
    return name


def stamp(path, directory=False):
    record = path.lstat()
    kind = stat.S_ISDIR if directory else stat.S_ISREG
    require(kind(record.st_mode) and not record.st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT
            and (directory or record.st_nlink == 1), "unexpected link or file type")
    return record


def identity(st):
    return st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns


def parents(path):
    for directory in reversed(path.parents[:-1]):
        part = stamp(directory, True)
        yield part.st_dev, part.st_ino


def read(path, digest, size=None, *, public=False):
    chain = tuple(parents(path))
    info = identity(stamp(path))
    require(0 < info[2] <= 131072 and (size is None or size == info[2]), "unexpected file size")
    data = None
    if digest is not None:
        with path.open("rb") as stream:
            require(identity(os.fstat(stream.fileno())) == info, "file switched on open")
            data = stream.read(info[2] + 1)
            require(len(data) == info[2], "short or extended read")
            if public:  # Git checkouts may convert line endings in the three new files only.
                data = data.replace(b"\r\n", b"\n")
            require(sha(data) == digest, "changed bytes")
    require(chain == tuple(parents(path)) and info == identity(stamp(path)), "file changed during read")
    return data


def proof(name):
    work, filename = name.split("/")
    return read(PACKETS / work / "a1" / filename, PINS[name])


def accepted(work, *keys):
    record = json.loads(proof(work + "/integration.json"))
    review = proof(work + "/review.md").decode()
    require(record["id"] == work and review.startswith("ACCEPT\n")
            and "built_sha=" + record["built_commit"] in review.splitlines()[1], "unreviewed work")
    if work == "W13-FILE":
        require("one grammar, one Zira voice" in review and "no microphone, speaker" in review,
                "speech scope")
    for key in keys:
        row = record["after"][key]
        filename = "after-" + key + ".log"
        require(row["revision"] == record["commit"] and row["exit"] == 0 and row["log"] == filename,
                "integration mismatch")
        yield read(PACKETS / work / "a1" / filename, row["sha256"]).decode()


def reports():
    reference, test = accepted("W08", "reference", "test")
    results = [json.loads(line) for line in test.splitlines() if line.startswith("{")]
    oracle = json.loads(reference)
    require(len(results) == 2 and "PASS test_reports_and_repeat" in test and
            oracle["activation"] == "NOT_RUN" and oracle["identical_histogram_bad_tables"] == 2,
            "report scope")
    samples, hashes = [], set()
    for result, key, tag in zip(results, ("public", "synthetic"), ("public", "changed"), strict=True):
        source = oracle[key]
        counts = source["frequencies"]
        require(result["sample"] == tag and result["frequencies"] == counts and len(counts) == 8
                and sum(counts) == source["rows"] == result["rows"]
                and sum(i * n for i, n in enumerate(counts)) == source["orders"] == result["orders"],
                "recomputed order counts")
        require(result["page_sha256"] == source["chart_streams"] and len(result["page_sha256"]) == 2
                and result["replayed"] and result["receipt_files"] == 1, "plots or replay")
        for field in ("table_sha256", "index_sha256", "pdf_sha256", "zip_sha256"):
            require(source[field] == result[field], "independent artifact mismatch")
            hashes.add(result[field])
        hashes.update(result["page_sha256"])
        samples.append(dict(shop=key.title(), customers=sum(counts), orders=source["orders"],
                            without_orders=counts[0], pdf_sha256=source["pdf_sha256"],
                            zip_sha256=source["zip_sha256"]))
    require(len(hashes) == 12 and all(re.fullmatch("[a-f0-9]{64}", h) for h in hashes),
            "expected distinct checked artifacts")
    return samples, oracle["public"]["frequencies"]


def speech():
    log, = accepted("W13-FILE", "test")
    rows = [line.split() for line in log.splitlines() if line.strip()]
    require(rows[-1] == ["PASS", "test", "scratch-removed"] and len(rows) == 19, "file checks")
    actors, cues, pairs, replies, edits = set(), {}, set(), set(), set()
    for turn, review in zip(rows[:-1:2], rows[1::2], strict=True):
        require(len(turn) == 19 and len(review) == 11 and turn[0] == "turn" and review[0] == "review"
                and turn[1:3] == review[1:3] and turn[5] == review[3], "unpaired speech output")
        actor, choice = turn[1:3]
        actors.add(actor)
        pairs.add((actor, choice))
        replies.add(turn[5])
        edits.add(review[8])
        require(cues.setdefault(choice, turn[4]) == turn[4] and float(turn[8]) >= .8
                and 0 < int(turn[9]) < int(turn[10]) < int(turn[11]) <= int(turn[6])
                and 0 <= int(review[4]) < int(review[5]) <= int(turn[7])
                and int(review[5]) - int(review[4]) == 16000, "cue, bounds or trim")
    require(len(actors) == len(cues) == len(set(cues.values())) == 3
            and len(pairs) == len(replies) == len(edits) == 9, "incomplete speech cases")
    return dict(synthetic_characters=len(actors), fixed_cues=len(cues), checked_cases=len(pairs),
                stock_voices=1)


ORIGIN = "https://mominc.online"
CHANNEL = "tv/channel-manifest.json"


def page(route):
    require(route.startswith("/") and route.endswith(("/", ".html")), "invalid route")
    return safe(route[1:] + ("index.html" if route.endswith("/") else ""))


def disjoint():
    tuple(parents(SITE / "hex-genesis"))
    for name in ("hex-genesis", "hex-genesis.html", "hex-genesis.md"):
        try:
            (SITE / name).lstat()
        except FileNotFoundError:
            continue
        raise ValueError("proposed path already present")


def legacy():
    """Only immutable inventory entries become filenames. Never use a parsed URL for I/O."""
    baseline, first, second = (json.loads(proof(name)) for name in
                               ("W00/observed.json", "W21/s9-static-routes.json", "W21/s9-public-links.json"))
    require(first["inventory_sha256"] == PINS["W00/observed.json"]
            and second["source"] == PINS["W21/s9-static-routes.json"]
            and first["source"] == baseline["site"] == SITE.as_posix()
            and first["site"] == baseline["hostname"] == "mominc.online"
            and baseline["route_hashes"] == first["four_W00_raw_hashes"]
            and len(baseline["route_hashes"]) == 4, "site provenance")
    public, active = second["public_targets"], second["active_game_routes"]
    targets = public | active
    require(len(public) == 55 and len(active) == 5 and len(targets) == second["union_target_count"] == 56
            and all(active[k] == public[k] for k in active.keys() & public.keys())
            and sum(v["sha256"] is not None for v in targets.values()) == second["hashed_targets"] == 27,
            "target inventory")
    manifest = {**second["assets"], CHANNEL: second["channel_manifest"]}
    for route, entry in targets.items():
        require(manifest.setdefault(page(route), entry) == entry, "conflicting route aliases")
    for name, pin in baseline["route_hashes"].items():
        require(manifest.setdefault(name, dict(found=True, sha256=pin))["sha256"] == pin, "W00 drift")
    disjoint()
    files = {}
    for name, entry in manifest.items():
        note = name.startswith("hive/notes/")
        require(entry["found"] is True and (entry["sha256"] is None) == note
                and (not note or entry["bytes"] > 0), "unexpected note, missing file or hash")
        files[name] = read(SITE / safe(name), entry["sha256"], entry.get("bytes"))
    disjoint()
    return first, second, files


class References(HTMLParser):
    def __init__(self, source):
        super().__init__()
        self.links = []
        self.feed(source.decode("utf-8"))
        self.close()

    def handle_starttag(self, tag, attrs):
        values = dict(attrs)
        for key in ("href", "src"):
            if key in values:
                self.links.append((tag, values[key]))
        if values.get("http-equiv", "").lower() == "refresh":
            self.links.append(("refresh", values["content"].split("=", 1)[1].strip()))


def check_legacy(first, second, files):
    routes = first["routes"]
    require(all(page(route) in files for section in ("public_targets", "active_game_routes")
                for route in second[section]), "missing known destination")
    urls = re.findall(r"<loc>(.*?)</loc>", files["sitemap.xml"].decode())
    require(files["CNAME"] == b"mominc.online" and len(routes) == 15
            and urls == [ORIGIN + route for route in routes], "sitemap mismatch")
    require(len(second["assets"]) == 32 and len(first["assets"]) == 26 and
            all(sha(files[key]) == val["sha256"] == first["assets"].get(key, val["sha256"])
                for key, val in second["assets"].items()), "script or style drift")
    require(("refresh", "tv/") in References(files["index.html"]).links, "landing redirect")
    handoff = second["app_download_handoff"]
    require(handoff["status"] == "NOT_RUN" and handoff["source"] == "download/index.html"
            and handoff["target"] == "https://myr5.mominc.online/install.html"
            and ("a", handoff["target"]) in References(files[handoff["source"]]).links, "install handoff")
    local, targets, refs, external = set(), set(routes), {}, 0
    for route, row in routes.items():
        name, simple = page(route), set()
        for tag, raw in References(files[name]).links:
            if raw.startswith("#"):
                continue
            # Resolve names as strings only, including query-only links to the current index.
            u = urlsplit(urljoin(ORIGIN + "/" + name, raw))
            if (u.scheme, u.netloc) != ("https", "mominc.online"):
                external += 1
                continue
            path = u.path[1:]
            if u.path.endswith(("/", ".html")):
                targets.add(u.path)
            if path.endswith((".js", ".mjs", ".css")):
                refs.setdefault(path, []).append(name)
            if tag != "refresh" and re.fullmatch(r"[/\w.-]+(?:\?v=[\w.-]+)?", raw.removeprefix(ORIGIN)):
                simple.add(path)
        local.update(simple)
        require(sha(canonical(sorted(simple))) == row["local_paths_sha256"]
                and len(simple) == row["local_path_count"]
                and sorted(p for p in simple if p.endswith((".js", ".css"))) == row["stylesheet_script"]
                and sha(files[name]) == row["sha256"] and len(files[name]) == row["length"], "index drift")
    require(len(local) == first["unique_local_targets"] == 102 and targets == set(second["public_targets"])
            and refs == second["script_references"] and set(refs) == set(second["assets"])
            and external == second["unfollowed_external_or_non_https_links"] == 26, "link inventory")
    counts = {}
    for name in [page(route) for route in routes] + [k for k in refs if k.endswith((".js", ".mjs"))]:
        for kind, pattern in second["expression_source"].items():
            n = len(re.findall(pattern, files[name].decode(), re.I))
            if n:
                counts.setdefault(name, {})[kind] = n
    require(counts == second["keyword_occurrences"] and second["download_paths"] == 0
            and second["omitted_unsafe_paths"] == 0, "static references")
    channels = json.loads(files[CHANNEL])["channels"]
    bindings = [[row[key] for key in ("id", "route", "gameRoute", "status", "active")] for row in channels]
    active = {row["gameRoute"] for row in channels if row["active"]}
    require(len(channels) == second["channels"] == 8 and len(active) == second["active"] == 5
            and active == set(second["active_game_routes"]) and sha(canonical(bindings)) == second["bindings_digest"]
            and sha(files[CHANNEL]) == second["channel_manifest"]["sha256"]
            and CHANNEL.encode() in files["tv/mbs-channels.js"], "channel bindings")


def closed_tree(files):
    require(set(files) == set(PUBLIC_SHA), "unexpected projected resources")


def projection():
    tuple(parents(PUBLIC / "index.html"))
    closed_tree(child.name for child in PUBLIC.iterdir())
    files = {k: read(PUBLIC / k, pin, public=True) for k, pin in PUBLIC_SHA.items()}
    closed_tree(child.name for child in PUBLIC.iterdir())
    return files


class Preview(HTMLParser):
    def __init__(self, data):
        super().__init__()
        self.links, self.ids, self.headings, self.text, self.stack = [], {}, [], [], []
        self.bars, self.styles, self.scopes = [], [], []
        self.feed(data.decode("utf-8"))
        self.close()

    def handle_starttag(self, tag, attrs):
        permitted = ("html head meta title link body a header strong svg path span main section div p "
                     "h1 h2 h3 em figure g rect circle figcaption dl dt dd table caption thead tbody "
                     "tr th td footer").split()
        values = dict(attrs)
        require(tag in permitted and len(values) == len(attrs) and not any(
            key.startswith("on") or key in {"style", "src", "hidden", "download", "target", "xlink:href"}
            or key == "href" and tag not in {"a", "link"} for key in values), "unsafe markup")
        if tag == "a":
            self.links.append(values.get("href"))
        if tag == "link":
            require(values == {"rel": "stylesheet", "href": "preview.css"}, "unexpected stylesheet")
            self.styles.append(tag)
        if "id" in values:
            require(values["id"] not in self.ids, "duplicate target")
            self.ids[values["id"]] = values.get("tabindex")
        if tag in {"h1", "h2", "h3"}:
            self.headings.append(tag)
        if tag == "th":
            self.scopes.append(values.get("scope"))
        if tag == "svg":
            require(values.get("aria-hidden") == "true" or
                    (values.get("role"), values.get("aria-labelledby")) == ("img", "drawing"), "art label")
        if tag == "path" and values["d"].startswith("M29 119V"):
            self.bars = [119 - int(v) for v in re.findall(r" 119V(\d+)", values["d"])]
        if tag not in ("meta", "link"):
            self.stack.append(tag)

    def handle_endtag(self, tag):
        require(self.stack and self.stack.pop() == tag, "unbalanced document")

    def handle_data(self, data):
        if "body" in self.stack and "svg" not in self.stack:
            self.text.extend(data.split())


def contrast(fg, bg):
    def luminance(color):
        channels = [int(color[i:i + 2], 16) / 255 for i in (1, 3, 5)]
        return sum(weight * (v / 12.92 if v <= .04045 else ((v + .055) / 1.055) ** 2.4)
                   for weight, v in zip((.2126, .7152, .0722), channels))
    a, b = sorted(map(luminance, (fg, bg)))
    return (b + .05) / (a + .05)


def check_page(files, samples, frequencies, audio):
    closed_tree(files)
    cap = json.loads(files["capabilities.json"])
    require(cap["status"] == "development-preview" and cap["path"] == "/hex-genesis/"
            and cap["creator"] == "MOM Inc." and cap["product"] == "Hex Genesis OS"
            and canonical(cap["release"]) == canonical(dict(published=False, download=None, signed_update=None,
                                                           public_support=False, runtime_activations=0)),
            "unsupported release")
    expected = [
        dict(evidence="W08", scope="orders per customer including zero, checked PDF chart and ZIP archive",
             samples=samples),
        dict(evidence="W13-FILE", scope="file-only recognition, synthesis and audio editing with fixed grammar",
             **audio),
    ]
    require(canonical(cap["reviewed_local_tests"]) == canonical(expected), "wrong proof or scope")
    require(cap["supported_here"] == ["offline reading", "in-page navigation"]
            and cap["content_sha256_lf"] == {name: sha(files[name]) for name in ("index.html", "preview.css")},
            "content binding")
    doc = Preview(files["index.html"])
    text = " ".join(doc.text)
    require(not doc.stack and doc.styles == ["link"] and doc.links == ["#main", "#report", "#top"]
            and all(doc.ids.get(link[1:]) == "-1" for link in doc.links)
            and "drawing" in doc.ids and doc.headings == "h1 h2 h3 h2 h2".split()
            and doc.scopes == ["col"] * 3 + ["row"] * 2, "structure or focus path")
    numbers = [row["without_orders"] for row in samples]
    numbers += [row[k] for row in samples for k in ("customers", "orders")]
    numbers += [audio[k] for k in ("fixed_cues", "synthetic_characters", "checked_cases")]
    require(list(map(int, re.findall(r"\b\d+\b", text))) == numbers
            and doc.bars == [10 * n for n in frequencies] and len(samples) == 2
            and audio["stock_voices"] == 1 and "one stock voice" in text, "visible measurements")
    require(all(phrase in text for phrase in ["Skip to main content", "Development preview", cap["product"],
            "Make", "Plan", "Research", "Do", "No download available.", "Roadmap", *cap["roles"]]),
            "missing development limits or product")
    css = files["preview.css"].decode()
    require(not re.search(r"url\s*\(|@import|animation|transition|\\", css, re.I)
            and all(s in css for s in (":focus-visible", "prefers-reduced-motion", "overflow-wrap: anywhere",
                                       "minmax(0, 1fr)", "(max-width: 25rem)")), "unsafe or missing styles")
    for color in ("#fff9e9", "#f6e9ce", "#ffb431"):
        require(color in css and contrast("#152526", color) >= 4.5, "body contrast")
    require(contrast("#873b0a", "#fff9e9") >= 4.5 and contrast("#9b3500", "#fff9e9") >= 3, "focus or label")
    require(all(sha(blob) == PUBLIC_SHA[k] for k, blob in files.items()), "unreviewed projection")


def rejects(check, *args):
    try:
        check(*args)
    except ValueError:
        return
    raise AssertionError("accepted invalid " + check.__name__)


def tamper_preview(files, evidence):
    for name in ("../alt.css", "//remote", "C:/foo", r"tv\file", "bad%2fpath",
                 "file:stream", "NUL.txt", "link.", "alias ", "a//b"):
        rejects(safe, name)
    for key in ("other.css", "index.htm", "nested/preview.css"):
        rejects(check_page, {**files, key: b""}, *evidence)
    for name, before, after in (
        ("index.html", b"#report", b"#missing"),
        ("index.html", b"preview.css", b"https://example.invalid/preview.css"),
        ("index.html", b"<main ", b"<script></script><main "),
        ("index.html", b"<svg ", b"<svg onload='run()' "),
        ("index.html", b"120</td>", b"121</td>"),
        ("index.html", b"No download available.", b"Release available now."),
        ("preview.css", b"* {", b"@import 'remote.css'; * {"),
        ("preview.css", b":root", b"/* https://example.invalid/a */ :root"),
    ):
        altered = files[name].replace(before, after, 1)
        require(altered != files[name], "invalid control")
        # Also update the attacker's own digest to exercise independent checks.
        cap = json.loads(files["capabilities.json"])
        cap["content_sha256_lf"][name] = sha(altered)
        rejects(check_page, {**files, name: altered, "capabilities.json": canonical(cap)}, *evidence)
    cap = json.loads(files["capabilities.json"])
    shop, audio = cap["reviewed_local_tests"]
    old, changed = shop["samples"]
    for replacement in (
        {"status": "released"}, {"path": "/hive/"}, {"hidden": {"activate": True}},
        {"release": {**cap["release"], "download": "https://example.invalid/release.zip"}},
        {"release": {**cap["release"], "runtime_activations": 1}},
        {"release": {**cap["release"], "public_support": True}},
        {"reviewed_local_tests": [{**shop, "samples": [old, {**changed, "orders": 120}]}, audio]},
        {"reviewed_local_tests": [{**shop, "samples": [old, {**changed, "pdf_sha256": old["pdf_sha256"]}]}, audio]},
        {"reviewed_local_tests": [shop, {**audio, "scope": "live speech"}]},
        {"reviewed_local_tests": [shop, {k: v for k, v in audio.items() if k != "checked_cases"}]},
    ):
        rejects(check_page, {**files, "capabilities.json": canonical(cap | replacement)}, *evidence)
    rejects(check_page, {**files, "capabilities.json": b"{"}, *evidence)


def tamper_legacy(first, second, files):
    install = second["app_download_handoff"]["target"].encode()
    for key, altered in (
        ("download/index.html", files["download/index.html"].replace(install, b"https://example.invalid/install.html")),
        ("tv/state.js", files["tv/state.js"] + b"\n"),
        ("tv/index.html", files["tv/index.html"].replace(b"state.js", b"other.js")),
        ("index.html", files["index.html"].replace(b"url=tv/", b"url=elsewhere/")),
        (CHANNEL, files[CHANNEL].replace(b"/games/corgi/", b"/games/fuel/")),
        ("sitemap.xml", files["sitemap.xml"].replace(b"/games/sag/", b"/games/new/")),
    ):
        require(altered != files[key], "missing legacy control")
        rejects(check_legacy, first, second, {**files, key: altered})
    rejects(check_legacy, first, second, {k: v for k, v in files.items() if k != "games/goon/index.html"})
    partial = dict(second["public_targets"])
    del partial["/hive/"]
    rejects(check_legacy, first, {**second, "public_targets": partial}, files)


def main(group):
    require(sys.platform == "win32" and sys.version_info[:2] == (3, 11) and Path.cwd() == ROOT
            and sys.flags.isolated and sys.dont_write_bytecode and not (PACKETS.parent / "STOP").exists(),
            "expected assigned Windows workspace, Python 3.11 -IB and no stop")
    files = projection()
    evidence = (*reports(), speech())
    check_page(files, *evidence)
    print("PASS offline projection, semantic structure, focus targets, contrast and release limits")
    samples, _, audio = evidence
    print("PASS W08", ", ".join(f"{s['shop']} {s['customers']}/{s['orders']}" for s in samples),
          "and 12 distinct digests, W13-FILE", audio["checked_cases"], "paired edits")
    if group != "test":
        observations = legacy()
        check_legacy(*observations)
        print("PASS local source scope: W00 4, indexes 15, assets 32, targets 55 + 5 active = 56 unique")
        print("PASS 29 size-only targets, 8 channel bindings and install reference. Live parity NOT_RUN")
        if group == "security":
            tamper_preview(files, evidence)
            tamper_legacy(*observations)
            print("PASS in-memory negative controls for projection, measurements, release state, routes and bytes")


if __name__ == "__main__":
    if len(sys.argv) != 2 or sys.argv[1] not in ("test", "contract", "security"):
        raise SystemExit("choose test, contract or security")
    main(sys.argv[1])
