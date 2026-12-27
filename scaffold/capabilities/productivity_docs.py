"""Documents, saved copies only. EXTEND Office Studio, deck and the local OCR adapter."""
from __future__ import annotations

import ast
import difflib
from html import escape
from io import BytesIO
import os
from pathlib import Path
import re
from tempfile import TemporaryDirectory
import textwrap
from xml.etree import ElementTree as ET
from zipfile import ZipFile

from .core import Blocked
from .productivity_pdf import local_form, pdf_job, proof_pdf
from .productivity_base import (digest, entries, input_text, integer, key, load, read, records, report, require,
                                source, target, text, tools, write)

HANDSFREE_LEVEL = "H1"
DATA_CLASS_MAX = "P0"

SPECS = {
    41: ("edit a plain text file|replace text and show the diff", "Up to 100 unique passage edits in 64,000 characters of plain text. Outputs a copy and diff. No in-place changes."),
    42: ("format a letter|format my resume", "DOCX from plain text, simple Markdown, text-only PDF or structured sections. Source layouts and media are excluded."),
    43: ("make a searchable PDF|read a PDF", "Extract PDF text or lay out Western WinAnsi text from TXT, literal Markdown or DOCX. Up to 40 pages. No source styles, images, scans or encryption."),
    44: ("merge PDFs|split PDF pages", "Up to 12 static, unencrypted PDFs and 40 pages total. No annotations or object streams. A restricted worker must be available."),
    45: ("fill a PDF form", "Text-only AcroForm fields on restricted Windows. Debian accepts the built-in name form. No signatures or submission."),
    46: ("make a slide deck|create a presentation", "Five text slides with offline HTML and Marp source."),
    47: ("merge form letters|print mailing labels", "Local DOCX batches from literal fields. No send or printing."),
    48: ("compare two revisions|diff my documents", "Text comparison with original line endings, UTF-8 or marked UTF-16. No layout comparison."),
    49: ("convert Markdown to HTML", "Offline HTML with local anchors. Images, embedded code and external links are disabled."),
    50: ("typeset a math paper", "Small TeX subset for numbered sections, labels, references, fractions and equations. No TeX subprocess."),
    51: ("lay out a book|make a publication proof", "Text-only PDF with trim and bleed boxes. Helvetica, no press or color certification."),
    52: ("make an ebook|convert chapters to EPUB", "EPUB 3 with navigation from plain chapters or one selected TXT or literal Markdown file. Up to 80,000 characters per chapter. No DRM or store delivery."),
    53: ("make a scan searchable|OCR a scanned PDF", "Up to five image-only PDF pages, one image per page, local English Tesseract. Review OCR accuracy."),
    54: ("draft an email from a brief|draft a letter", "Structured brief to editable draft. No send."),
    55: ("proofread my prose|show tracked edits", "Spacing, repeated words and explicit corrections. Human meaning review required."),
    56: ("translate with a glossary|translate a short document", "Exact line translation from supplied bilingual memory. Unknown lines require review."),
    57: ("make a deck from source material", "Five exact, source-linked excerpts in offline HTML and Marp."),
    58: ("document a Python module|generate API documentation", "Top-level Python symbols and docstrings. Parse only. No execution of examples."),
    59: ("assemble a manuscript|check chapter continuity", "Assemble supplied scenes, bind named canon facts and record version hashes."),
    60: ("build a cited research report", "Exact source excerpts with local citations in a review PDF. Does not certify claims."),
}


def render_docx(root, name, title, paragraphs):
    from scaffold.docs_pipeline.office_studio import create_docx
    create_docx(title, paragraphs, target(root, name), root)
    return name


def docx_text(root, name):
    from scaffold.docs_pipeline.office_studio import read_docx_text
    return read_docx_text(source(root, name, (".docx",)), root)["text"]


def _winansi(value):
    """Office Studio writes Latin-1 bytes into a WinAnsi-encoded Helvetica stream.

    Convert explicitly to the declared PDF encoding, including em dashes and
    curly quotes. Reject unsupported characters before the writer can substitute.
    """
    try:
        return value.encode("cp1252").decode("latin-1")
    except UnicodeEncodeError:
        raise Blocked("This PDF writer supports Western WinAnsi text. Use a Word document to keep other characters.") from None


def _simple(root, name, title, lines, per_page=38):
    from scaffold.docs_pipeline.office_studio import create_simple_pdf
    wrapped = [w for line in lines for w in (textwrap.wrap(line, 62) or [""])]
    require(0 < len(wrapped) <= per_page * 40, "Split the document into smaller parts.")
    create_simple_pdf(_winansi(title), [_winansi(w) for w in wrapped], target(root, name), root, lines_per_page=per_page)
    return name


def _pdf_bytes(root, name):
    return source(root, name, (".pdf",)).read_bytes()


def _pdf(root, name):
    """Only the restricted parser sees PDF bytes. Host receives plain strings."""
    return pdf_job("inspect", [_pdf_bytes(root, name)])


def _page_text(pages):
    return [p.strip() for p in pages]


def _form_example(root):
    write(root, "form.pdf", local_form())


def _fill(root, d, *, verify=None):
    if d.get("signature") is not None:
        raise Blocked("Signing requires separate authorization and an identity. This job fills text fields only.")
    raw = _pdf_bytes(root, d["source"])
    values = d["fields"]
    require(type(values) is dict and 0 < len(values) <= 60
            and all(text(k, 80) and text(v, 120).isascii() for k, v in values.items()))
    if raw == local_form():
        # This path recognizes only byte-for-byte HIVE-authored blank forms.
        require(set(values) == {"name"})
        filled = local_form(values["name"])
        if verify is not None:
            return _pdf_bytes(root, verify) == filled
    else:
        if os.name != "nt":
            raise Blocked("The Debian form writer only supports HIVE's built-in blank name form.")
        if verify is not None:
            return pdf_job("checkfill", [raw, _pdf_bytes(root, verify)], fields=values)
        filled = pdf_job("fill", [raw], fields=values)
    return write(root, "filled.pdf", filled)


def _selection(root, parts, *, verify=None):
    sources, pages = [], []
    remaining = 8 << 20
    for part in records(parts, "file pages", 12):
        raw = _pdf_bytes(root, part["file"])
        remaining -= len(raw)
        require(remaining >= 0)
        sources.append(raw)
        pages.append(part["pages"])
    if verify is not None:
        return pdf_job("checkmerge", [*sources, _pdf_bytes(root, verify)], pages=pages)
    return pdf_job("merge", sources, pages=pages)


def _book(d):
    title = text(d["title"], 50)
    sections = [text(v, 4500, multiline=True) for v in entries(d["sections"], 15)]
    lines = [row for part in sections for row in textwrap.wrap(part, 62)]
    pages = [lines[pos:pos+32] for pos in range(0, len(lines), 32)]
    pages[0].insert(0, title)
    return proof_pdf(pages)


def fixture_image(lines):
    from PIL import Image, ImageDraw, ImageFont
    image = Image.new("RGB", (1200, 520), "white")
    draw = ImageDraw.Draw(image)
    for i, line in enumerate(lines):
        draw.text((60, 70 + i * 100), line, fill="black", font=ImageFont.load_default(size=54))
    return image


def ocr(root, image):
    from .local_ocr import recognize
    from scaffold.gateway.creator import image_bytes
    return text(recognize(root, image_bytes(image.read_bytes())), 10_000, multiline=True)


def _searchable(root, src):
    from .execution import cancelled, stopped
    raw = _pdf_bytes(root, src)
    layers = []
    for scan in pdf_job("images", [raw]):
        stopped(cancelled)
        with TemporaryDirectory(dir=root) as tmp:
            path = Path(tmp) / "page.png"
            path.write_bytes(scan)
            words = ocr(root, path)
            lines = textwrap.wrap(words, 62)
            require(1 <= len(lines) <= 38, "Split dense pages before OCR.")
            layers.append(lines)
    overlay = proof_pdf(layers, invisible=True)
    return write(root, "searchable.pdf", pdf_job("overlay", [raw, overlay]))


def _diff(old, new):
    lines = difflib.unified_diff(old.splitlines(keepends=True), new.splitlines(keepends=True),
                                 fromfile="before.txt", tofile="after.txt")
    return "".join(line if line.endswith("\n") else line + "\n\\ No newline at end of file\n"
                   for line in lines) or "No differences.\n"


def _markdown(body):
    from markdown_it import MarkdownIt
    parser = MarkdownIt("commonmark", {"html": False, "maxNesting": 12}).disable("image")
    parser.validateLink = lambda link: bool(re.fullmatch(r"#[\w-]{1,80}", link))
    html = parser.render(body)
    def heading(m):
        label = re.sub(r"[^\w]+", "-", m[2].lower()).strip("-")
        return f'<h{m[1]} id="{label}">{m[2]}</h{m[1]}>'
    html = re.sub(r"<h([1-6])>([^<]+)</h\1>", heading, html)
    return ('<!doctype html><meta charset="utf-8"><meta http-equiv="Content-Security-Policy" '
            'content="default-src \'none\'"><title>Local document</title><main>' + html + "</main>")


def _slides(n, d):
    slides = []
    for row in records(d["slides"], "heading body", 5):
        lines = [text(v, 72) for v in entries(row["body"], 7)]
        if n == 57:
            ref = key(row["source"])
            source_text = text(d["sources"][ref], 80_000, multiline=True)
            require(all(line in source_text for line in lines), "Each slide line must be present in its source.")
            lines.append("Source " + ref)
        slides.append((text(row["heading"], 48), lines))
    require(len(slides) == 5, "The local deck renderer accepts five slides.")
    return slides


def _tex(body):
    refs, number = {}, 0
    for tag, label in re.findall(r"\\(section|label)\{([^{}]+)\}", body):
        if tag == "section":
            number += 1
        else:
            require(number and key(label) not in refs, "Use a unique label after a section.")
            refs[label] = str(number)
    require(1 <= number <= 100, "Include numbered sections.")
    body = re.sub(r"\\label\{[^{}]+\}", "", body)
    body = re.sub(r"\\ref\{([^{}]+)\}", lambda m: refs[m[1]], body)
    body = re.sub(r"\\frac\{([^{}]+)\}\{([^{}]+)\}", r"(\1)/(\2)", body)
    counter = iter(range(1, number + 1))
    body = re.sub(r"\\section\{([^{}]+)\}", lambda m: f"\n{next(counter)}. {m[1]}\n", body)
    require("\\" not in body and not body.count("$") % 2, "Only sections, labels, references and simple equations are supported.")
    return [line.strip().replace("$", "") for line in body.splitlines() if line.strip()]


def _book_source(root, d):
    if "source" not in d:
        text(d["author"])
        return d
    require(set(d) <= {"source", "title", "author", "language"})
    body = text(input_text(root, d["source"]), 80_000, multiline=True)
    title = text(d.get("title", Path(d["source"]).stem))
    return {"title": title, "author": text(d["author"]) if "author" in d else None,
            "language": key(d.get("language", "und")), "id": digest(source(root, d["source"])),
            "chapters": [{"title": title, "text": body}]}


def _ebook(root, d):
    d = _book_source(root, d)
    title = escape(text(d["title"]))
    creator = "<dc:creator>" + escape(d["author"]) + "</dc:creator>" if d["author"] else ""
    chapters = records(d["chapters"], "title text", 40)
    nav, manifest, spine = [], [], []
    buffer = BytesIO()
    with ZipFile(buffer, "w") as z:
        z.writestr("mimetype", "application/epub+zip")
        z.writestr("META-INF/container.xml",
                   '<container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container">'
                   '<rootfiles><rootfile full-path="book.opf" media-type="application/oebps-package+xml"/></rootfiles></container>')
        def html(name, body):
            return ('<html xmlns="http://www.w3.org/1999/xhtml" xmlns:epub="http://www.idpf.org/2007/ops">'
                    f'<head><title>{name}</title></head><body>{body}</body></html>')
        for i, chapter in enumerate(chapters):
            heading = escape(text(chapter["title"]))
            content = escape(text(chapter["text"], 80000, multiline=True)).replace("\r", "&#13;")
            z.writestr(f"c{i}.xhtml", html(heading, f'<h1>{heading}</h1><p xml:space="preserve" '
                                          f'style="white-space: pre-wrap">{content}</p>'))
            nav.append(f'<li><a href="c{i}.xhtml">{heading}</a></li>')
            manifest.append(f'<item id="c{i}" href="c{i}.xhtml" media-type="application/xhtml+xml"/>')
            spine.append(f'<itemref idref="c{i}"/>')
        z.writestr("toc.xhtml", html(title, '<nav epub:type="toc"><ol>' + "".join(nav) + "</ol></nav>"))
        z.writestr("book.opf", '<package xmlns="http://www.idpf.org/2007/opf" version="3.0" unique-identifier="uid">'
                   '<metadata xmlns:dc="http://purl.org/dc/elements/1.1/">'
                   f'<dc:identifier id="uid">{escape(key(d["id"]))}</dc:identifier><dc:title>{title}</dc:title>'
                   f'{creator}<dc:language>{key(d["language"])}</dc:language>'
                   '<meta property="dcterms:modified">1970-01-01T00:00:00Z</meta></metadata>'
                   '<manifest><item id="nav" href="toc.xhtml" media-type="application/xhtml+xml" properties="nav"/>'
                   + "".join(manifest) + "</manifest><spine>" + "".join(spine) + "</spine></package>")
    return write(root, "book.epub", buffer.getvalue())


def _translate(d):
    memory = d["memory"]
    require(isinstance(memory, dict) and 1 <= len(memory) <= 500)
    text(d["language"], 35)
    translated = []
    for line in text(d["document"], 50_000, multiline=True).split("\n"):
        prefix, body = re.fullmatch(r"(\s*(?:#{1,6} |[-*] |\d+\. )?)(.*)", line).groups()
        if body and body not in memory:
            raise Blocked("Provide a reviewed translation for every line in the requested language.")
        translated.append(prefix + (text(memory[body], 2048) if body else ""))
    return "\n".join(translated)


def _symbols(source_text):
    try:
        tree = ast.parse(source_text, filename="documented.py")
    except SyntaxError:
        raise ValueError("Supply a valid Python module.") from None
    rows = []
    for node in tree.body:
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            continue
        doc = ast.get_docstring(node) or ""
        for line in doc.splitlines():
            if line.lstrip().startswith(">>> "):
                try:
                    ast.parse(line.lstrip()[4:], mode="exec")
                except SyntaxError:
                    raise ValueError("A supplied example has a syntax error.") from None
        args = "" if isinstance(node, ast.ClassDef) else "(" + ast.unparse(node.args) + ")"
        rows.append({"symbol": node.name, "line": node.lineno, "signature": node.name + args, "doc": doc})
    require(rows, "No top-level functions or classes were found.")
    return rows


def _body(root, d, key="text", filename="source"):
    """Require one literal or one privately staged file, never an ambiguous mix."""
    require((filename in d) != (key in d))
    body = input_text(root, d[filename]) if filename in d else d[key]
    return text(body, 64000, multiline=True)


def _document_body(root, d):
    if "source" in d:
        require("text" not in d)
        ext = source(root, d["source"], (".txt", ".pdf", ".md")).suffix.lower()
        if ext == ".pdf":
            pages = _page_text(_pdf(root, d["source"]))
            if not all(pages):
                raise Blocked("This PDF has pages without text. Run scan OCR first.")
            return text("\n\n".join(pages), 64000, multiline=True)
    return _body(root, d).replace("\r\n", "\n").replace("\r", "\n")


def _pdf_body(root, d):
    if "source" in d:
        require("text" not in d)
        filename = d["source"]
        if source(root, filename, (".txt", ".md", ".docx")).suffix.lower() == ".docx":
            return text(docx_text(root, filename), 50000, multiline=True)
    return text(_body(root, d), 50000, multiline=True)


def operation(n, d, root):
    if n in (41, 48, 55):
        original = _body(root, d)
        updated = original
        if n == 48:
            updated = _body(root, d, "revision", "revision_source")
        elif n == 55:
            updated = re.sub(r" +([.,!?])", r"\1", re.sub(r" {2,}", " ", original))
            updated = re.sub(r"\b(the|a|an|and)(?: +\1\b)+", r"\1", updated, flags=re.I)
        else:
            for change in records(d["edits"], "before after", 100, empty=True):
                old, new = text(change["before"], 5000, multiline=True), change["after"]
                require(isinstance(new, str) and len(new) <= 5000 and updated.count(old) == 1,
                        "Select a unique original passage to edit.")
                updated = updated.replace(old, new)
                require(0 < len(updated) <= 64000)
        files = [write(root, "revisions.diff", _diff(original, updated))]
        if n != 48:
            files.insert(0, write(root, "edited.txt", updated))
    elif n == 42 and d.get("template") == "document":
        body = _document_body(root, d)
        title = text(d["title"], 80) if "title" in d else ""
        name = "document.docx"
        if d.get("source", "").lower().endswith(".md"):
            from scaffold.docs_pipeline.office_studio import markdown_to_docx
            markdown_to_docx(body, target(root, name), root, title=title or None)
        else:
            render_docx(root, name, title, entries(body.split("\n"), 2000))
        files = [name]
    elif n == 42:
        require(d["template"] in ("letter", "resume"))
        title = text(d["title"], 55)
        blocks = [text(s, 350) for s in entries(d["paragraphs"], 16)]
        require(sum(len(textwrap.wrap(v, 76)) for v in blocks) <= 32, "Shorten this one-page layout.")
        if d["template"] == "resume":
            # Short, one-line headings introduce each group of resume paragraphs.
            from scaffold.docs_pipeline.office_studio import create_docx
            require(len(blocks) % 2 == 0, "Pair every resume section heading with its description.")
            headings = [{"level": 1, "text": text(label, 60), "before_index": i}
                        for i, label in enumerate(blocks[::2])]
            create_docx(title, blocks[1::2], target(root, "resume.docx"), root, headings=headings)
            files = ["resume.docx"]
        else:
            files = [render_docx(root, "letter.docx", title, blocks)]
    elif n == 43:
        require(d.get("format") in (None, "pdf", "txt"))
        if "source" in d and d.get("format") != "pdf":
            require("text" not in d and "title" not in d)
            name = d["source"]
            files = []
        else:
            require(d.get("format") != "txt")
            title = text(d["title"], 52) if "title" in d else ""
            body = _pdf_body(root, d)
            _winansi(body)  # Reject any unsupported characters before splitting lines.
            name = _simple(root, "document.pdf", title, body.splitlines())
            files = [name]
        pages = _page_text(_pdf(root, name))
        require(all(pages), "This PDF has pages without text. Use the scan OCR tool.")
        if d.get("format") == "txt":
            files.append(write(root, "pages.txt", "\n\n".join(pages)))
        elif d.get("format") != "pdf":
            files.append(report(root, "pages", {"pages": pages, "count": len(pages)}))
    elif n == 44:
        parts = records(d["parts"], "file pages", 12)
        before = {row["file"]: digest(source(root, row["file"])) for row in parts}
        files = [write(root, "selected.pdf", _selection(root, parts))]
        return {"files": files, "sources": before}
    elif n == 45:
        files = [_fill(root, d)]
    elif n in (46, 57):
        from scaffold.docs_pipeline.deck import render_offline_html, render_marp_markdown
        slides = _slides(n, d)
        files = [write(root, "slides.html", render_offline_html(slides, title=text(d["title"]))),
                 write(root, "slides.md", render_marp_markdown(slides))]
    elif n == 47:
        from scaffold.docs_pipeline.office_studio import _substitute_fields_once
        template = text(d["template"], 4000, multiline=True)
        require("{{name}}" in template, "Include the recipient name field in the template.")
        files = []
        for i, rec in enumerate(records(d["recipients"], "id name", 48, unique="id")):
            require(len(rec) <= 16 and all(key(k) and text(v, 256) for k, v in rec.items()))
            body = _substitute_fields_once(template, rec, record_index=i)
            files.append(render_docx(root, f"letter-{i+1:02d}.docx", "", body.splitlines()))
    elif n == 49:
        files = [write(root, "document.html", _markdown(text(_body(root, d, "markdown"), 60000, multiline=True)))]
    elif n == 50:
        files = [_simple(root, "paper.pdf", text(d["title"], 52),
                         _tex(text(d["tex"], 14000, multiline=True)))]
    elif n == 51:
        files = [write(root, "book-proof.pdf", _book(d))]
    elif n == 52:
        files = [_ebook(root, d)]
    elif n == 53:
        scan = source(root, d["source"])
        before = digest(scan)
        return {"files": [_searchable(root, d["source"])], "input_sha256": before}
    elif n == 54:
        facts = [text(v) for v in entries(d["points"], 20)]
        body = f"Dear {text(d['audience'])},\n\n{text(d['purpose'])}\n\n" + "\n".join(facts)
        files = [write(root, "draft.txt", body + "\n\n" + text(d["sender"]) + "\n")]
    elif n == 56:
        files = [write(root, "translated.txt", _translate(d))]
    elif n == 58:
        rows = _symbols(text(read(root, d["source"]), 50000, multiline=True))
        content = "\n\n".join(f"{r['signature']}    [line {r['line']}]\n{r['doc']}" for r in rows)
        files = [write(root, "api.txt", content), report(root, "symbols", rows)]
    elif n == 59:
        canon = d["canon"]
        require(isinstance(canon, dict) and 1 <= len(canon) <= 80)
        require(all(key(k) and text(v, 80) for k, v in canon.items()))
        ledger = []
        version = integer(d["version"], 1, 10000)
        files = []
        for i, part in enumerate(records(d["chapters"], "title scene", 40)):
            scene = text(part["scene"], 32000, multiline=True)
            tags = re.findall(r"\{\{([a-zA-Z0-9_.-]+)\}\}", scene)
            require(tags and set(tags) <= canon.keys(), "Resolve every named canon fact in the scene.")
            body = re.sub(r"\{\{([a-zA-Z0-9_.-]+)\}\}", lambda m: canon[m[1]], scene)
            require("{{" not in body and "}}" not in body and len(body) <= 100000)
            filename = write(root, f"v{version}-chapter-{i+1}.txt", text(part["title"]) + "\n\n" + body)
            ledger.append({"file": filename, "facts": sorted(set(tags)), "sha256": digest(source(root, filename))})
            files.append(filename)
        files.append(report(root, "continuity", {"version": version, "canon": canon, "chapters": ledger}))
    elif n == 60:
        sources = records(d["sources"], "id title text", 25, unique="id")
        by_id = {r["id"]: r for r in sources}
        claims = records(d["claims"], "source quote", 60)
        require({v["source"] for v in claims} == set(by_id), "Cite each supplied source at least once.")
        lines = []
        for row in claims:
            sid = row["source"]
            quote = text(row["quote"], 350)
            require(quote in text(by_id[sid]["text"], 60000, multiline=True), "Quote missing from the named source.")
            lines.append(f"[{sid}] {quote}")
        lines.append("Sources")
        lines.extend(f"[{r['id']}] {text(r['title'])}" for r in sources)
        files = [_simple(root, "report.pdf", text(d["title"], 50), lines), report(root, "citations", claims)]
    return {"files": files}


def verify(n, d, out, root):
    names = out["files"]
    first = names[0]
    if n in (41, 48, 55):
        original = _body(root, d)
        edited = _body(root, d, "revision", "revision_source") if n == 48 else read(root, first)
        if n == 41:
            expected = original
            for change in d["edits"]:
                expected = expected.replace(change["before"], change["after"], 1)
            if edited != expected:
                return False
        if n == 55:
            words = re.findall(r"\w+|[^\w\s]", original, re.UNICODE)
            kept = [w for i, w in enumerate(words) if not (i and w.lower() in ("the", "a", "an", "and")
                                                          and w.lower() == words[i-1].lower())]
            if re.findall(r"\w+|[^\w\s]", edited, re.UNICODE) != kept:
                return False
        return read(root, names[-1]) == _diff(original, edited)
    if n == 42:
        actual = docx_text(root, first)
        if d.get("template") == "document":
            body = _document_body(root, d)
            title = d["title"] + "\n" if "title" in d else ""
            if d.get("source", "").lower().endswith(".md"):
                body = re.sub(r"(?m)^[ \t]*#{1,3}[ \t]+", "", body)
                body = re.sub(r"(?m)^[ \t]*[-*+][ \t]+", "• ", body)
                return actual.strip() and actual.split() == (title + body).split()
            return actual == title + body
        return actual.splitlines() == [d["title"], *d["paragraphs"]]
    if n == 43:
        if d.get("format") == "pdf":
            pages = _page_text(_pdf(root, first))
            expected = d.get("title", "") + "\n" + _pdf_body(root, d)
            return all(pages) and "".join(" ".join(pages).split()) == "".join(expected.split())
        if d.get("format") == "txt":
            pages = _page_text(_pdf(root, d["source"]))
            return all(pages) and read(root, first) == "\n\n".join(pages)
        data = load(root, names[-1])
        pages = _page_text(_pdf(root, d.get("source", first)))
        if "text" in d and " ".join(d["text"].split()) not in " ".join(" ".join(pages).split()):
            return False
        return data == {"pages": pages, "count": len(pages)} and all(pages)
    if n == 44:
        selected = {p["file"] for p in d["parts"]}
        return (set(out["sources"]) == selected and all(digest(source(root, f)) == h for f, h in out["sources"].items())
                and _selection(root, d["parts"], verify=first))
    if n == 45:
        return _fill(root, d, verify=first)
    if n in (46, 57):
        from scaffold.docs_pipeline.deck import split_marp_slides, verify_deck_security
        html = read(root, first)
        slides = split_marp_slides(read(root, names[-1]))
        return (verify_deck_security(html)["ok"] and len(slides) == 5 and
                all(escape(v) in html for h, lines in _slides(n, d) for v in [h, *lines]))
    if n == 47:
        return (len(names) == len(d["recipients"]) and
                all(docx_text(root, f) == re.sub(r"\{\{(\w+)\}\}", lambda m: row[m[1]], d["template"])
                    for f, row in zip(names, d["recipients"])))
    if n == 49:
        html = read(root, first)
        return ("<script" not in html.lower() and "default-src 'none'" in html
                and html == _markdown(_body(root, d, "markdown")) and "<main>" in html)
    if n in (50, 51, 60):
        doc = _pdf(root, first)
        rendered = " ".join(" ".join(_page_text(doc)).split())
        if n == 50:
            return all(" ".join(s.split()) in rendered for s in _tex(d["tex"])) and "\\ref" not in rendered
        if n == 51:
            return (_pdf_bytes(root, first) == _book(d)
                    and all(" ".join(x.split()) in rendered for x in d["sections"]))
        sources = {row["id"]: row["text"] for row in d["sources"]}
        return (load(root, names[1]) == d["claims"] and all(
            r["quote"] in sources[r["source"]] and f"[{r['source']}] " + " ".join(r["quote"].split()) in rendered
            for r in d["claims"]))
    if n == 52:
        from .productivity_archive import read_archive
        d = _book_source(root, d)
        book = read_archive(source(root, first), max_files=44, max_total=8 << 20)
        if any(b"<!" in blob for blob in book.values()):
            return False
        manifest = ET.fromstring(book["book.opf"])
        toc = ET.fromstring(book["toc.xhtml"])
        links = [el.attrib.get("href") for el in toc.findall(".//{*}a")]
        if links != [f"c{i}.xhtml" for i in range(len(d["chapters"]))]:
            return False
        for name, chapter in zip(links, d["chapters"]):
            page = ET.fromstring(book[name])
            if page.findtext(".//{*}h1") != chapter["title"] or page.findtext(".//{*}p") != chapter["text"]:
                return False
        return (next(iter(book)) == "mimetype" and book["mimetype"] == b"application/epub+zip"
                and manifest.findtext(".//{*}title") == d["title"] and manifest.findtext(".//{*}creator") == d["author"]
                and manifest.findtext(".//{*}language") == d["language"] and manifest.findtext(".//{*}identifier") == d["id"])
    if n == 53:
        pages = pdf_job("checkocr", [_pdf_bytes(root, d["source"]), _pdf_bytes(root, first)])
        return (out["input_sha256"] == digest(source(root, d["source"])) and all(pages)
                and d.get("sample", "") in " ".join(pages))
    if n == 54:
        return first == "draft.txt" and all(w in read(root, first) for w in [d["purpose"], d["audience"], *d["points"]])
    if n == 56:
        translated = read(root, first)
        return translated.count("\n") == d["document"].count("\n") and translated == _translate(d)
    if n == 58:
        symbols = load(root, names[1])
        docs = read(root, first)
        return symbols == _symbols(read(root, d["source"])) and all(r["signature"] in docs for r in symbols)
    if n == 59:
        ledger = load(root, names[-1])
        return (ledger["canon"] == d["canon"] and ledger["version"] == d["version"]
                and len(ledger["chapters"]) == len(d["chapters"]) and all(
                    digest(source(root, row["file"])) == row["sha256"]
                    and all(d["canon"][k] in read(root, row["file"]) for k in row["facts"])
                    for row in ledger["chapters"]))
    return False


def example(n, root):
    if n == 44:
        _simple(root, "one.pdf", "First", ["A", "B"], 1)
        _simple(root, "two.pdf", "Second", ["C"])
        return {"parts": [{"file": "one.pdf", "pages": [2, 1]}, {"file": "two.pdf", "pages": [1]}]}
    if n == 45:
        _form_example(root)
        return {"source": "form.pdf", "fields": {"name": "Kai"}}
    if n == 53:
        buf = BytesIO()
        fixture_image(["STUDIO 42", "Blue rose"]).save(buf, format="PDF", resolution=144)
        write(root, "scan.pdf", buf.getvalue())
        return {"source": "scan.pdf", "sample": "STUDIO 42"}
    if n == 58:
        write(root, "example.py", 'def petals(stems: int):\n    """Count petals.\\n>>> petals(2)"""\n    return stems * 14\n')
        return {"source": "example.py"}
    if n in (46, 57):
        topics = ["Stem", "Bud", "Petals", "Color", "Export"]
        slides = [{"heading": name, "body": ["Inspect " + name.lower()], "source": str(i)}
                  for i, name in enumerate(topics)]
        return {"title": "From seed to rose", "slides": slides, "sources": {r["source"]: r["body"][0] for r in slides}}
    return {
        41: {"text": "Blue rose.\nOne leaf.\n", "edits": [{"before": "One leaf", "after": "Two leaves"}]},
        42: {"template": "letter", "title": "Visit request", "paragraphs": ["Dear Kai,", "May we visit on Friday?", "Ari"]},
        43: {"title": "Design notes", "text": "Model a rose with fourteen petals."},
        47: {"template": "Dear {{name}}\nVisit {{place}}.", "recipients": [
            {"id": "1", "name": "Kai", "place": "Bay 1"}, {"id": "2", "name": "Lou", "place": "Bay 3"}]},
        48: {"text": "First\nSecond\n", "revision": "First\nThird\n"},
        49: {"markdown": "# Rose\n\n[Open petals](#petals)\n\n## Petals\n\nFourteen red petals."},
        50: {"title": "Ratios", "tex": "\\section{Count}\\label{base}\n$r=\\frac{4}{5}$\n\\section{Use}\nSee section \\ref{base}."},
        51: {"title": "Rose field guide", "sections": ["Find the stem.", "Count the petals."]},
        52: {"title": "Petals", "author": "Ari", "language": "en", "id": "book1",
             "chapters": [{"title": "Seed", "text": "Bed one."}, {"title": "Bloom", "text": "The bud opened."}]},
        54: {"audience": "Garden team", "sender": "Kai", "purpose": "Please check the new beds.", "points": ["Meet at eight."]},
        55: {"text": "The the  rose is  blue ."},
        56: {"language": "es", "document": "# Roses\n- Blue rose", "memory": {"Roses": "Rosas", "Blue rose": "Rosa azul"}},
        59: {"version": 3, "canon": {"lead": "Ari", "city": "Mesa"}, "chapters": [
            {"title": "Dawn", "scene": "{{lead}} left {{city}}."}, {"title": "Dusk", "scene": "{{lead}} returned to {{city}}."}]},
        60: {"title": "Bed inventory", "sources": [{"id": "A", "title": "East log", "text": "Three roses bloomed."},
             {"id": "B", "title": "West log", "text": "Two roses bloomed."}],
             "claims": [{"source": "A", "quote": "Three roses bloomed."}, {"source": "B", "quote": "Two roses bloomed."}]},
    }[n]


TOOLS = tools(SPECS, operation, example, verify)
