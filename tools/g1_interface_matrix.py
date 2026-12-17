"""Check interface traceability only. Never run an application, build or acceptance case."""
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path, PurePosixPath
import posixpath
import re

ROOT = Path(__file__).resolve().parents[1]
DOC = "docs/genesis-1217/"
SPEC = DOC + "HexGenieOS-Interface-Spec.md"
MATRIX = DOC + "INTERFACE-ACCEPTANCE.md"
ANDROID = "receipts/g1_android_emulator.json"
NOTES = "receipts/g1-notes-view.json"
HISTORY = "receipts/g1_model_views.json"
BUNDLE = "scaffold/interface/genesis/HexGenieOS.html"
ORIGINS = ("D", "E", "P", "E→P")
PINNED = {
    SPEC: "486dd8e0423a2986545cd82138ef4e1916853c14313c1b45a766e8132d8671b7",
    ANDROID: "859ce655a35f1b9ac271b0a2e933e3dd170846678591f935889a9fa34363655b",
    NOTES: "a740eae5a24bba9428e26755d5b9aab37fa72a9a4d2409af7020eac45e5b8abb",
    HISTORY: "8f2d3234aefa47fdc3bf54b64504de490199b9da4ddcf2bc2178573f5971ec4f",
}
REFERENCE = re.compile(r'^\[([A-Za-z0-9 -]+)\]: (\S+) "(Source|Check|Guide|Record) · ([^"]+)"$')
LABEL = re.compile(r"\[([A-Za-z0-9 -]+)\]")
REQUIREMENT = re.compile(r"^- \*\*([A-Z]+-[0-9]+) \x60\[([^\]]+)\]\x60\*\* (.+)$")


def need(value, why):
    if not value:
        raise ValueError(why)


def read(name):
    directory = ROOT / name
    need(directory.is_file() and directory.resolve(strict=True) == directory
         and directory.stat().st_size <= 2_000_000, "unsafe or missing evidence " + name)
    return directory.read_bytes()


def spec_rows(text):
    """Parse definitions, never cross-references or bullet lists inside board prompts."""
    records = {}
    chapter, group = 0, ""
    finished = set()
    for line in text.splitlines():
        title = re.match(r"^## ([0-9]+)\. ", line)
        if title:
            chapter = int(title[1])
            group = {3: "Global", 6: "§6", 7: "§7"}.get(chapter, "")
        section = re.match(r"^### (S[0-9]+|Cross-device) ", line)
        if chapter == 4 and section:
            group = section[1]
        if chapter == 4 and line.startswith("**Done when:**"):
            need(group not in finished, "duplicate exit condition")
            finished.add(group)
        if chapter in (3, 4) and re.match(r"^- \*\*[A-Z]+-", line):
            match = REQUIREMENT.fullmatch(line)
            need(match and match[2] in ORIGINS and group, "invalid spec definition")
            identity, tag, statement = match.groups()
        elif chapter in (6, 7) and (item := re.match(r"^([0-9]+)\. (.+)", line)):
            identity, tag, statement = group + "." + item[1], "—", item[2]
        else:
            continue
        need(identity not in records, "duplicate specification ID " + identity)
        records[identity] = (group, tag, statement)
    need(finished == {f"S{i}" for i in range(1, 11)}, "missing section exit condition")
    for section, length in (("§6", 12), ("§7", 7)):
        need({k for k in records if k.startswith(section)} == {f"{section}.{n}" for n in range(1, length + 1)},
             "numbered item mismatch " + section)
    return records


def target(link):
    need(re.fullmatch(r"[A-Za-z0-9._/-]+", link) and not link.startswith("/"), "invalid evidence path " + link)
    name = posixpath.normpath(DOC + link)
    need(name.startswith(("scaffold/interface/", "ops/typed_bridge/", DOC)) or name in (ANDROID, NOTES, HISTORY),
         "unreviewed evidence scope " + link)
    need(PurePosixPath(name).suffix in (".md", ".mjs", ".py", ".json", ".css", ".html", ".java", ".xml")
         and link == posixpath.relpath(name, DOC), "noncanonical evidence link " + link)
    return name


def trace(matrix, spec, load):
    """Validate all reference labels by content, including named checks that move in a source file."""
    refs, used, rows = {}, set(), {}
    body = []
    for line in matrix.splitlines():
        if not re.match(r"^\[.+?\]:", line):
            body.append(line)
            continue
        ref = REFERENCE.fullmatch(line)
        need(ref, "invalid link declaration")
        label, link, role, anchor = ref.groups()
        need(label.casefold() not in {key.casefold() for key in refs}, "duplicate reference " + label)
        name = target(link)
        text = load(name)
        need(len(anchor.strip()) >= 8 and " ".join(anchor.split()) in " ".join(text.split()),
             "missing content anchor " + label)
        if role == "Check":
            need(("assert" in text or "need(" in text) and name.endswith((".py", ".mjs")),
                 "check lacks an assertion " + label)
        if role == "Source":
            need(name.startswith(("scaffold/interface/", "ops/typed_bridge/"))
                 and not name.endswith((".md", ".test.mjs")) and "/test_" not in name,
                 "implementation source required " + label)
        refs[label] = role, name

    group = ""
    for line in body:
        heading = re.match(r"^### (Global|S[0-9]+|Cross-device|§6|§7)(?: |$)", line)
        if heading:
            group = heading[1]
        for label in LABEL.findall(line):
            need(label in refs, "unresolved reference " + label)
            used.add(label)
        if not line.startswith("| ") or line.startswith(("| Spec |", "| ---")):
            continue
        cells = [cell.strip() for cell in line.strip("|").split("|")]
        need(len(cells) == 5 and line.endswith("|"), "five cells required")
        identity, tag, claim, sources, checks = cells
        need(identity in spec and identity not in rows, "unknown or duplicate row " + identity)
        need((group, tag) == spec[identity][:2], "wrong origin or section " + identity)
        need(len(claim) >= 28, "missing scope " + identity)
        for role, cell in (("Source", sources), ("Check", checks)):
            labels = LABEL.findall(cell)
            need(labels and LABEL.sub("", cell).strip() == "" and all(refs[l][0] == role for l in labels),
                 "wrong evidence role " + identity)
        rows[identity] = group
    need(set(spec) == set(rows), "uncovered definitions " + " ".join(sorted(set(spec) - set(rows))))
    need(set(refs) == used, "unused evidence " + " ".join(sorted(set(refs) - used)))
    names = {name for _, name in refs.values()}
    need({SPEC, ANDROID, NOTES, HISTORY}.issubset(names), "missing evidence record")
    return len(refs)


def check(reader=read, exists=lambda name: (ROOT / name).is_symlink() or (ROOT / name).exists()):
    cache = {}

    def load(name):
        if name not in cache:
            data = reader(name).replace(b"\r\n", b"\n")
            if name in PINNED:
                need(sha256(data).hexdigest() == PINNED[name], "review changed input " + name)
            cache[name] = data.decode("utf-8")
        return cache[name]

    definitions = spec_rows(load(SPEC))
    # The traceability matrix was never written. After the pinned spec is checked,
    # report that instead of crashing or reading another document as the matrix.
    if not exists(MATRIX):
        return dict(status="NOT_RUN", missing_evidence=[MATRIX], runtime_tests_executed=False,
                    release_assessment="unchanged")
    counts = Counter(row[1] for row in definitions.values() if row[1] in ORIGINS)
    matrix = load(MATRIX)
    refs = trace(matrix, definitions, load)
    need("120/144" in matrix and "135" in matrix and sum(counts.values()) == 135, "check inventory scope")
    android = json.loads(load(ANDROID))
    need(android["schema"] == "genesis-android-observation-v1" and android["result"] == "PASS"
         and android["test_only"] is True and android["permissions"] == [] and android["target_sdk"] == 35
         and all(android[k] == "NOT_RUN" for k in ("physical", "publication", "uninstall")),
         "emulator observation scope changed")
    notes = json.loads(load(NOTES))
    history = json.loads(load(HISTORY))
    need(notes["truth"] == "verified-fixture" and notes["model_calls"] == 0
         and [p["id"] for p in notes["pairs"]] == ["harbor", "orchard"], "unexpected Notes scope")
    need([(row["fixture"], row["model_calls"]) for row in history] == [("harbor", 1), ("orchard", 2)]
         and all(row["activation"] is False and row["production_admission"] == "BLOCKED"
                 and row["release_gate"] == "NOT_RUN" and row["notes_model_calls"] == 0 for row in history),
         "unexpected historical trial scope")
    return dict(status="PASS", requirements=sum(counts.values()), origins=dict(counts),
                by_section=dict(Counter(v[0] for v in definitions.values() if v[1] in ORIGINS)),
                numbered_checks=12, requested_inputs=7, references=refs,
                emulator_html_matches_current=sha256(reader(BUNDLE)).hexdigest() == android["html_sha256"],
                runtime_tests_executed=False, release_assessment="unchanged")


if __name__ == "__main__":
    result = check()
    # ASCII escapes: origins contain "E\u2192P", which a cp1252 console cannot print.
    print(json.dumps(result, ensure_ascii=True, sort_keys=True, indent=2))
    raise SystemExit(0 if result["status"] == "PASS" else 3)
