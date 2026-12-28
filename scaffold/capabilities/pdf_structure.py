"""HIVE-686..690: the structure of a supplied PDF, read with the installed pypdf.

Page labels, bookmarks, embedded-file records, form definitions and metadata.
A PDF is untrusted data: nothing in it is run, no attachment is opened or
written, and encrypted files are refused.
"""
from __future__ import annotations

from datetime import datetime, timezone
import functools
from io import BytesIO
import re
from xml.etree import ElementTree

from .core import Blocked, Tool
from .media_base import checkpoint, read_json, source, target, write_json

HANDSFREE_LEVEL = "H1"
DATA_CLASS_MAX = "P0"
MAX_BYTES = 8 << 20
MAX_PAGES = 2000
MAX_ITEMS = 2000
MAX_DEPTH = 16
_DAMAGED = "The PDF is damaged or cannot be read."


def _open(root, name):
    from pypdf import PdfReader
    path = source(root, name, (".pdf",), MAX_BYTES)
    raw = path.read_bytes()
    if not raw.startswith(b"%PDF-"):
        raise ValueError(_DAMAGED)
    reader = PdfReader(BytesIO(raw))
    if reader.is_encrypted:
        raise Blocked("This PDF is encrypted. Supply an unlocked copy you are allowed to read.")
    if not 0 < len(reader.pages) <= MAX_PAGES:
        raise ValueError(f"The PDF needs 1 to {MAX_PAGES} pages.")
    checkpoint()
    return reader


def _safe(operation):
    """A parser fault on a hostile or broken file is a plain sentence, never a traceback."""
    @functools.wraps(operation)
    def run(d, root):
        try:
            return operation(d, root)
        except (ValueError, Blocked, InterruptedError, OSError):
            raise
        except Exception:
            raise ValueError(_DAMAGED) from None
    return run


def _text(value):
    value = None if value is None else value.get_object() if hasattr(value, "get_object") else value
    return None if value is None else str(value)[:500]


def _obj(value):
    return value.get_object() if hasattr(value, "get_object") else value


def _report(root, name, data):
    write_json(target(root, name), data)
    return {"files": [name]}


# --- 686 printed page labels ---
@_safe
def _labels_run(d, root):
    reader = _open(root, d.get("pdf"))
    labels = [str(label)[:100] for label in reader.page_labels]
    out = {"pages": len(labels), "has_page_labels": "/PageLabels" in reader.trailer["/Root"],
           "labels": [{"physical_page": i + 1, "printed": label} for i, label in enumerate(labels)]}
    wanted = d.get("reference")
    if wanted is not None:
        if type(wanted) is not str or not 0 < len(wanted.strip()) <= 100:
            raise ValueError("Give the printed page as short text, such as iv or A-3.")
        wanted = wanted.strip()
        matches = [i + 1 for i, label in enumerate(labels) if label == wanted]
        out.update(reference=wanted, matches=matches,
                   note=None if matches else "No page carries that printed label. Labels are case sensitive.")
    return _report(root, "page-labels.json", out)


# --- 687 bookmark ranges ---
def _outline(reader, items, level, found):
    if level > MAX_DEPTH:
        raise ValueError(f"The bookmarks are nested deeper than {MAX_DEPTH} levels.")
    for item in items:
        if type(item) is list:
            _outline(reader, item, level + 1, found)
            continue
        if len(found) >= MAX_ITEMS:
            raise ValueError(f"The PDF has more than {MAX_ITEMS} bookmarks.")
        index = reader.get_destination_page_number(item)
        found.append({"title": _text(item.title), "level": level,
                      "start_page": None if index is None or index < 0 else index + 1})


@_safe
def _ranges_run(d, root):
    reader = _open(root, d.get("pdf"))
    found = []
    _outline(reader, reader.outline, 1, found)
    if not found:
        raise Blocked("This PDF has no bookmarks, so no reading ranges can be worked out.")
    for i, row in enumerate(found):
        start, flags = row["start_page"], []
        following = next((r for r in found[i + 1:] if r["level"] <= row["level"]), None)
        end = None
        if start is None:
            flags.append("the bookmark points to no page")
        elif following is None:
            end = len(reader.pages)
        elif following["start_page"] is None or following["start_page"] < start:
            flags.append("the next heading is out of page order, so the end is unknown")
        else:
            end = max(start, following["start_page"] - 1)
        row["candidate_end_page"] = end
        if start is not None and sum(r["start_page"] == start for r in found) > 1:
            flags.append("shares its start page with another heading")
        row["flags"] = flags
    return _report(root, "reading-ranges.json", {"pages": len(reader.pages), "sections": found})


# --- 688 embedded supplements ---
@_safe
def _attachments_run(d, root):
    reader = _open(root, d.get("pdf"))
    found = []

    def add(where, name, description, size):
        checkpoint()
        if len(found) >= MAX_ITEMS:
            raise ValueError(f"The PDF has more than {MAX_ITEMS} embedded files.")
        found.append({"number": len(found) + 1, "where": where, "name": _text(name),
                      "description": _text(description), "declared_bytes": None if size is None else int(size)})

    for item in reader.attachment_list:
        add("document", item.alternative_name or item.name, item.description, item.size)
    for index, page in enumerate(reader.pages):
        for ref in _obj(page.get("/Annots")) or []:
            note = _obj(ref)
            if note.get("/Subtype") != "/FileAttachment":
                continue
            spec = _obj(note.get("/FS")) or {}
            stream = _obj((_obj(spec.get("/EF")) or {}).get("/F"))
            params = _obj(stream.get("/Params")) if stream is not None else None
            add(f"page {index + 1}", spec.get("/UF") or spec.get("/F"),
                spec.get("/Desc") or note.get("/Contents"), (params or {}).get("/Size"))
    names = [row["name"] for row in found]
    return _report(root, "embedded-files.json", {
        "count": len(found), "files": found,
        "repeated_names": sorted({n for n in names if n is not None and names.count(n) > 1}),
        "note": "Listed only. No embedded file was opened, unpacked or saved."})


# --- 689 form definitions ---
_KINDS = {"/Tx": "text", "/Ch": "choice", "/Sig": "signature"}


def _fields(reader):
    """Field definitions by full name. Values (/V, /DV, /AS) are never read."""
    form = _obj(reader.trailer["/Root"].get("/AcroForm"))
    result, count = {}, 0

    def walk(ref, prefix, inherited, depth):
        nonlocal count
        count += 1
        if depth > MAX_DEPTH or count > MAX_ITEMS:
            raise ValueError("The form is too large or nested too deeply.")
        node = _obj(ref)
        here = dict(inherited, **{k: node[k] for k in ("/FT", "/Ff", "/MaxLen", "/Opt") if k in node})
        part = _text(node.get("/T"))
        name = prefix if part is None else part if not prefix else prefix + "." + part
        named = [kid for kid in _obj(node.get("/Kids")) or [] if "/T" in _obj(kid)]
        for kid in named:
            walk(kid, name, here, depth + 1)
        if named or part is None:
            return
        flags, kind = int(_obj(here.get("/Ff", 0))), str(_obj(here.get("/FT", "")))
        if kind == "/Btn":
            kind = "push button" if flags & 65536 else "radio buttons" if flags & 32768 else "checkbox"
        else:
            kind = _KINDS.get(kind, "unknown")
        options = [_text(o) if not isinstance(_obj(o), list) else _text(_obj(o)[-1])
                   for o in _obj(here.get("/Opt")) or []]
        limit = _obj(here.get("/MaxLen"))
        result[name] = {"type": kind, "flags": flags, "max_length": None if limit is None else int(limit),
                        "options": options, "tooltip": _text(node.get("/TU"))}

    for ref in (_obj(form.get("/Fields")) if form else []) or []:
        walk(ref, "", {}, 1)
    checkpoint()
    return result


@_safe
def _forms_run(d, root):
    before, after = _fields(_open(root, d.get("before"))), _fields(_open(root, d.get("after")))
    if not before and not after:
        raise Blocked("Neither PDF has a fillable form.")
    changed = [{"name": n, "changes": {k: {"before": before[n][k], "after": after[n][k]}
                                       for k in before[n] if before[n][k] != after[n][k]}}
               for n in sorted(before.keys() & after.keys()) if before[n] != after[n]]
    return _report(root, "form-changes.json", {
        "fields_before": len(before), "fields_after": len(after),
        "added": [dict(after[n], name=n) for n in sorted(after.keys() - before.keys())],
        "removed": [dict(before[n], name=n) for n in sorted(before.keys() - after.keys())],
        "changed": changed, "note": "Definitions only. Filled-in values are not read or reported."})


# --- 690 conflicting metadata ---
_NS = {"dc": "http://purl.org/dc/elements/1.1/", "xmp": "http://ns.adobe.com/xap/1.0/",
       "rdf": "http://www.w3.org/1999/02/22-rdf-syntax-ns#"}


def _xmp(reader):
    """The XMP values as written, or None when the PDF carries no XMP."""
    ref = reader.trailer["/Root"].get("/Metadata")
    if ref is None:
        return None
    raw = _obj(ref).get_data()
    if len(raw) > 1 << 20:
        raise ValueError("The XMP metadata block is larger than one MiB.")
    if any(mark in raw.replace(b"\0", b"") for mark in (b"<!DOCTYPE", b"<!ENTITY")):
        raise ValueError("The XMP metadata declares XML entities, which are refused.")
    try:
        tree = ElementTree.fromstring(raw)
    except ElementTree.ParseError:
        raise ValueError("The XMP metadata is damaged.") from None

    def values(space, name):
        tag, found = f"{{{_NS[space]}}}{name}", []
        for node in tree.iter():
            if tag in node.attrib:
                found.append(node.attrib[tag])
            if node.tag == tag:
                items = node.findall(".//rdf:li", _NS)
                found += [(x.text or "") for x in items] if items else [node.text or ""]
        return [v.strip()[:500] for v in found if v.strip()]

    return {"title": values("dc", "title"), "author": values("dc", "creator"),
            "created": values("xmp", "CreateDate"), "modified": values("xmp", "ModifyDate")}


def _moment(value):
    """(time, has_zone) from a PDF D: date or an XMP ISO date; None when unreadable."""
    value = value.strip()
    m = re.fullmatch(r"D:(\d{4})(\d\d)?(\d\d)?(\d\d)?(\d\d)?(\d\d)?(?:(Z)(?:00'?00'?)?|([+-])(\d\d)'?(\d\d)?'?)?", value)
    if m:
        y, mo, day, h, mi, s = (int(x) if x else default for x, default in zip(m.groups()[:6], (0, 1, 1, 0, 0, 0)))
        zone = "+00:00" if m[7] else f"{m[8]}{m[9]}:{m[10] or '00'}" if m[8] else ""
        value = f"{y:04d}-{mo:02d}-{day:02d}T{h:02d}:{mi:02d}:{s:02d}{zone}"
    try:
        when = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    return when, when.tzinfo is not None


def _same_date(a, b):
    first, second = _moment(a), _moment(b)
    if not first or not second:
        return a == b
    if first[1] and second[1]:
        return first[0].astimezone(timezone.utc) == second[0].astimezone(timezone.utc)
    return first[0].replace(tzinfo=None) == second[0].replace(tzinfo=None)


def _folded(value):
    return " ".join(value.split())


@_safe
def _metadata_run(d, root):
    reader = _open(root, d.get("pdf"))
    info, xmp = reader.metadata or {}, _xmp(reader)
    fields, conflicts = {}, []
    for field, key in (("title", "/Title"), ("author", "/Author"), ("created", "/CreationDate"),
                       ("modified", "/ModDate")):
        old = _text(info.get(key)) if key in info else None
        new = (xmp or {}).get(field) or []
        if not old or not new:
            status = "missing from both" if not old and not new else "only one source"
        elif field in ("created", "modified"):
            status = "agree" if any(_same_date(old, v) for v in new) else "differ"
        elif field == "title":
            status = "agree" if _folded(old) in map(_folded, new) else "differ"
        else:
            joined = {_folded(sep.join(new)) for sep in (", ", "; ", " and ", " & ", ",", ";")}
            status = "agree" if _folded(old) in joined else "differ"
        fields[field] = {"document_information": old, "xmp": new, "status": status}
        if status == "differ":
            conflicts.append(field)
    return _report(root, "metadata-conflicts.json", {
        "has_xmp": xmp is not None, "conflicts": conflicts, "fields": fields,
        "note": "Both values are kept as written. A value missing from one source is not a contradiction."})


# --- independent checks: walk the PDF objects again by another road ---
def _reader(root, name):
    from pypdf import PdfReader
    return PdfReader(BytesIO((root / name).read_bytes()))


def _roman(n):
    out = ""
    for value, mark in ((1000, "m"), (900, "cm"), (500, "d"), (400, "cd"), (100, "c"), (90, "xc"),
                        (50, "l"), (40, "xl"), (10, "x"), (9, "ix"), (5, "v"), (4, "iv"), (1, "i")):
        out, n = out + mark * (n // value), n % value
    return out


def _number_tree(node, depth=0):
    node = _obj(node)
    pairs = _obj(node.get("/Nums")) or []
    found = {int(pairs[i]): _obj(pairs[i + 1]) for i in range(0, len(pairs), 2)}
    if depth < MAX_DEPTH:
        for kid in _obj(node.get("/Kids")) or []:
            found.update(_number_tree(kid, depth + 1))
    return found


def _labels_check(d, result, root):
    reader, out = _reader(root, d["pdf"]), read_json(root / "page-labels.json")
    catalog = reader.trailer["/Root"]
    ranges = _number_tree(catalog["/PageLabels"]) if "/PageLabels" in catalog else {0: {"/S": "/D"}}
    expected, rule, start = [], {}, 0
    for i in range(len(reader.pages)):
        if i in ranges:
            rule, start = ranges[i], i
        n, style = i - start + int(rule.get("/St", 1)), rule.get("/S")
        letters = chr(ord("a") + (n - 1) % 26) * ((n - 1) // 26 + 1)
        body = {"/D": str(n), "/r": _roman(n), "/R": _roman(n).upper(), "/a": letters,
                "/A": letters.upper()}.get(style, "")
        expected.append((str(rule.get("/P", "")) + body)[:100])
    ok = [row["printed"] for row in out["labels"]] == expected and out["pages"] == len(expected)
    if d.get("reference") is not None:
        ok = ok and out["matches"] == [i + 1 for i, label in enumerate(expected) if label == d["reference"].strip()]
    return ok


def _ranges_check(d, result, root):
    reader, out = _reader(root, d["pdf"]), read_json(root / "reading-ranges.json")
    pages = [page.indirect_reference.idnum for page in reader.pages]
    named, found = reader.named_destinations, []

    def walk(node, level):
        seen = 0
        while node is not None and seen < MAX_ITEMS and level <= MAX_DEPTH:
            item, seen = _obj(node), seen + 1
            dest = item.get("/Dest") or (_obj(item.get("/A")) or {}).get("/D")
            dest = _obj(dest)
            if isinstance(dest, str):
                dest = named[dest].dest_array if dest in named else None
            number = getattr(dest[0], "idnum", None) if isinstance(dest, list) and dest else None
            found.append((str(item["/Title"])[:500], level, pages.index(number) + 1 if number in pages else None))
            walk(item.get("/First"), level + 1)
            node = item.get("/Next")

    walk(_obj(reader.trailer["/Root"]["/Outlines"]).get("/First"), 1)
    if [(r["title"], r["level"], r["start_page"]) for r in out["sections"]] != found:
        return False
    for i, row in enumerate(out["sections"]):
        start, end = row["start_page"], row["candidate_end_page"]
        later = [s for _, level, s in found[i + 1:] if level <= row["level"]]
        if end is not None and not (start <= end <= len(pages) and (end == (max(start, later[0] - 1)
                                    if later else len(pages)))):
            return False
    return True


def _attachments_check(d, result, root):
    reader, out = _reader(root, d["pdf"]), read_json(root / "embedded-files.json")
    names = []

    def name_of(spec):
        spec = _obj(spec)
        return str(spec.get("/UF") or spec.get("/F"))[:500]

    def walk(node, depth):
        node = _obj(node)
        pairs = _obj(node.get("/Names")) or []
        names.extend(name_of(pairs[i + 1]) for i in range(0, len(pairs), 2))
        for kid in (_obj(node.get("/Kids")) or []) if depth < MAX_DEPTH else []:
            walk(kid, depth + 1)

    tree = (_obj(reader.trailer["/Root"].get("/Names")) or {}).get("/EmbeddedFiles")
    if tree is not None:
        walk(tree, 0)
    for page in reader.pages:
        names += [name_of(_obj(a)["/FS"]) for a in _obj(page.get("/Annots")) or []
                  if _obj(a).get("/Subtype") == "/FileAttachment" and "/FS" in _obj(a)]
    return (out["count"] == len(names) == len(out["files"])
            and sorted(str(row["name"]) for row in out["files"]) == sorted(names))


def _forms_check(d, result, root):
    out = read_json(root / "form-changes.json")

    def kinds(name):
        found = {}
        for key, field in (_reader(root, name).get_fields() or {}).items():
            node, kind, flags, seen = field.indirect_reference.get_object(), None, None, 0
            if any("/T" in _obj(k) for k in _obj(node.get("/Kids")) or []):
                continue
            while node is not None and seen < MAX_DEPTH:
                kind, flags = kind or node.get("/FT"), flags if flags is not None else node.get("/Ff")
                node, seen = _obj(node.get("/Parent")), seen + 1
            flags = int(flags or 0)
            found[key[:500]] = (str(kind), bool(flags & 65536), bool(flags & 32768), flags)
        return found

    before, after = kinds(d["before"]), kinds(d["after"])
    changed = {row["name"] for row in out["changed"]}
    return ({row["name"] for row in out["added"]} == after.keys() - before.keys()
            and {row["name"] for row in out["removed"]} == before.keys() - after.keys()
            and {n for n in before.keys() & after.keys() if before[n] != after[n]} <= changed
            <= before.keys() & after.keys())


def _metadata_check(d, result, root):
    reader, out = _reader(root, d["pdf"]), read_json(root / "metadata-conflicts.json")
    info, xmp = reader.metadata or {}, reader.xmp_metadata
    titles = list((xmp.dc_title or {}).values()) if xmp else []
    authors = list(xmp.dc_creator or []) if xmp else []
    title, author = out["fields"]["title"], out["fields"]["author"]
    ok = out["has_xmp"] == (xmp is not None)
    for row, key, values in ((title, "/Title", titles), (author, "/Author", authors)):
        ok = ok and row["document_information"] == (str(info[key])[:500] if key in info else None)
        ok = ok and sorted(row["xmp"]) == sorted(str(v).strip() for v in values if str(v).strip())
    if title["document_information"] and titles:
        differs = _folded(title["document_information"]) not in [_folded(str(v)) for v in titles]
        ok = ok and differs == ("title" in out["conflicts"])
    return ok and out["conflicts"] == [k for k, row in out["fields"].items() if row["status"] == "differ"]


# --- examples ---
def _writer(pages):
    from pypdf import PdfWriter
    writer = PdfWriter()
    for _ in range(pages):
        writer.add_blank_page(width=200, height=200)
    return writer


def _save(writer, root, name):
    with (root / name).open("xb") as stream:
        writer.write(stream)
    return name


def _labels_example(root):
    writer = _writer(6)
    writer.set_page_label(0, 2, style="/r")
    writer.set_page_label(3, 5, style="/D")
    return {"pdf": _save(writer, root, "book.pdf"), "reference": "1"}


def _ranges_example(root):
    writer = _writer(10)
    part = writer.add_outline_item(title="Part one", page_number=0)
    writer.add_outline_item(title="First section", page_number=1, parent=part)
    writer.add_outline_item(title="Second section", page_number=1, parent=part)
    writer.add_outline_item(title="Part two", page_number=6)
    return {"pdf": _save(writer, root, "report.pdf")}


def _attachments_example(root):
    writer = _writer(1)
    writer.add_attachment("data.csv", b"a,b\n1,2\n")
    writer.add_attachment("data.csv", b"a,b\n3,4\n5,6\n")
    return {"pdf": _save(writer, root, "paper.pdf")}


def _form(root, name, kinds, value="private answer"):
    from pypdf.generic import ArrayObject, DictionaryObject, NameObject, NumberObject, TextStringObject
    writer = _writer(1)
    fields = ArrayObject()
    for field, kind in kinds:
        node = DictionaryObject({NameObject("/T"): TextStringObject(field), NameObject("/FT"): NameObject(kind)})
        if kind == "/Tx":
            node[NameObject("/V")] = TextStringObject(value)
            node[NameObject("/MaxLen")] = NumberObject(40)
        fields.append(writer._add_object(node))
    writer._root_object[NameObject("/AcroForm")] = DictionaryObject({NameObject("/Fields"): fields})
    return _save(writer, root, name)


def _forms_example(root):
    return {"before": _form(root, "old-form.pdf", [("name", "/Tx"), ("agree", "/Tx"), ("fax", "/Tx")]),
            "after": _form(root, "new-form.pdf", [("name", "/Tx"), ("agree", "/Btn"), ("email", "/Tx")])}


def _xmp_packet(title, author, created):
    return ('<x:xmpmeta xmlns:x="adobe:ns:meta/"><rdf:RDF xmlns:rdf="%(rdf)s"><rdf:Description rdf:about="" '
            'xmlns:dc="%(dc)s" xmlns:xmp="%(xmp)s">' % _NS
            + f'<dc:title><rdf:Alt><rdf:li xml:lang="x-default">{title}</rdf:li></rdf:Alt></dc:title>'
            f'<dc:creator><rdf:Seq><rdf:li>{author}</rdf:li></rdf:Seq></dc:creator>'
            f'<xmp:CreateDate>{created}</xmp:CreateDate></rdf:Description></rdf:RDF></x:xmpmeta>').encode()


def _with_xmp(root, name, info, packet):
    from pypdf.generic import DecodedStreamObject, NameObject
    writer = _writer(1)
    writer.add_metadata(info)
    if packet is not None:
        stream = DecodedStreamObject()
        stream.set_data(packet)
        writer._root_object[NameObject("/Metadata")] = writer._add_object(stream)
    return _save(writer, root, name)


def _metadata_example(root):
    return {"pdf": _with_xmp(
        root, "memo.pdf", {"/Title": "Final plan", "/Author": "Ada", "/CreationDate": "D:20260301120000+01'00'"},
        _xmp_packet("Draft plan", "Ada", "2026-03-01T11:00:00Z"))}


_BOUND = f"Reads one supplied PDF of at most 8 MiB and {MAX_PAGES} pages with pypdf. Encrypted files are refused. "

TOOLS = [
    Tool(686, _labels_run, _labels_example, _labels_check, scope="bounded",
         limits=_BOUND + "Labels come from the PDF's own label table, not from numbers printed in the page text. "
         "A PDF without a table is numbered 1 onward.", aliases=("printed page lookup",)),
    Tool(687, _ranges_run, _ranges_example, _ranges_check, scope="bounded",
         limits=_BOUND + "End pages are candidates: a section may run onto the page where the next one starts. "
         "Needs bookmarks; headings are not guessed from page text.", aliases=("bookmark reading ranges",)),
    Tool(688, _attachments_run, _attachments_example, _attachments_check, scope="bounded",
         limits=_BOUND + "Lists names, descriptions and declared sizes. Embedded files are never opened, "
         "unpacked, scanned or saved, and a declared size is not verified.", aliases=("list embedded supplements",)),
    Tool(689, _forms_run, _forms_example, _forms_check, scope="bounded",
         limits=_BOUND + "Compares AcroForm definitions by field name; XFA forms and page layout are not compared. "
         "Filled and default values are never read.", aliases=("compare form templates",)),
    Tool(690, _metadata_run, _metadata_example, _metadata_check, scope="bounded",
         limits=_BOUND + "Compares title, author and the two dates between document information and XMP. "
         "It does not say which one is right.", aliases=("metadata conflict check",)),
]
