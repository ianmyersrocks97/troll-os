"""Bounded OOXML sheets. EXTEND the project's minimal XLSX format with typed cells and local formulas.

No macros, external reference traversal, dynamic code or office process. Formula cells
are constructed by the adapter, while user-supplied strings are always literal text.
"""
from __future__ import annotations

from dataclasses import dataclass
from html import escape
from io import BytesIO
import re
from xml.etree import ElementTree as ET
from zipfile import ZipFile, ZIP_DEFLATED

from .productivity_base import BUDGET, entries, require, source, text, write

HANDSFREE_LEVEL = "H1"
DATA_CLASS_MAX = "P0"

NS = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
PACKAGE = "http://schemas.openxmlformats.org/package/2006/relationships"
SHEET = r"[A-Za-z][A-Za-z0-9_]{0,25}"
REF = r"(?:[A-Za-z][A-Za-z0-9_]{0,25}!)?[A-Z][1-9]\d{0,3}"


@dataclass(frozen=True)
class Formula:
    expr: str
    value: int


def _cell(address, value):
    tag = f'<c r="{address}"'
    if value is None:
        return tag + "/>"
    if isinstance(value, str):
        require(len(value) <= 2048 and not re.search(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f\ufffe\uffff]", value))
        # XML normalizes CR and CRLF unless CR is encoded as a character reference.
        literal = escape(value).replace("\r", "&#13;")
        return tag + ' t="inlineStr"><is><t xml:space="preserve">' + literal + "</t></is></c>"
    if type(value) is bool:
        return tag + f' t="b"><v>{int(value)}</v></c>'
    prefix = ""
    if isinstance(value, Formula):
        require(_pattern(value.expr), "Unsupported formula.")
        prefix = f"<f>{escape(value.expr)}</f>"
        value = value.value
    require(type(value) is int and abs(value) < 10**15, "Enter spreadsheet numbers as bounded integers.")
    return tag + f">{prefix}<v>{value}</v></c>"


def write_book(root, name, sheets):
    require(0 < len(sheets) <= 8 and len({k.lower() for k in sheets}) == len(sheets))
    stream = BytesIO()
    names, links, types = [], [], []
    with ZipFile(stream, "w", compression=ZIP_DEFLATED) as z:
        z.writestr("_rels/.rels", f'<Relationships xmlns="{PACKAGE}"><Relationship Id="rId1" '
                   f'Type="{REL}/officeDocument" Target="xl/workbook.xml"/></Relationships>')
        for i, (title, rows) in enumerate(sheets.items(), 1):
            require(re.fullmatch(SHEET, title), "Use a short ASCII sheet name.")
            cells = []
            for row_num, row in enumerate(entries(rows, 1002), 1):
                values = [_cell(chr(65 + c) + str(row_num), v) for c, v in enumerate(entries(row, 26))]
                cells.append(f'<row r="{row_num}">' + "".join(values) + "</row>")
            data = f'<worksheet xmlns="{NS}"><sheetData>' + "".join(cells) + "</sheetData></worksheet>"
            z.writestr(f"xl/worksheets/sheet{i}.xml", data)
            names.append(f'<sheet name="{title}" sheetId="{i}" r:id="rId{i}"/>')
            links.append(f'<Relationship Id="rId{i}" Type="{REL}/worksheet" Target="worksheets/sheet{i}.xml"/>')
            types.append(f'<Override PartName="/xl/worksheets/sheet{i}.xml" '
                         'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>')
        z.writestr("xl/workbook.xml", f'<workbook xmlns="{NS}" xmlns:r="{REL}"><sheets>' + "".join(names)
                   + '</sheets><calcPr calcId="191029" fullCalcOnLoad="1"/></workbook>')
        z.writestr("xl/_rels/workbook.xml.rels", f'<Relationships xmlns="{PACKAGE}">' + "".join(links) + "</Relationships>")
        z.writestr("[Content_Types].xml", '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
                   '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
                   '<Default Extension="xml" ContentType="application/xml"/><Override PartName="/xl/workbook.xml" '
                   'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
                   + "".join(types) + "</Types>")
    return write(root, name, stream.getvalue())


def _pattern(expr):
    return re.fullmatch(rf"({REF})(?:([+*-])({REF}))?|SUM\(([A-Z])(\d+):\4(\d+)\)", expr)


def _compute(expr, table, sheet):
    match = _pattern(expr)
    require(match, "Only SUM over one column, direct references, addition, subtraction and multiplication are supported.")
    left, op, right, col, lo, hi = match.groups()
    refs = []
    def get(ref):
        address = ref if "!" in ref else sheet + "!" + ref
        require(type(table.get(address)) is int, "Missing numeric cell, cycle or unsupported forward reference.")
        refs.append(address)
        return table[address]
    if col:
        require(1 <= int(lo) <= int(hi) <= 1002)
        value = sum(get(col + str(i)) for i in range(int(lo), int(hi) + 1))
        explanation = f"Add {len(refs)} values in column {col}."
    elif op:
        a, b = get(left), get(right)
        value = {"+": a + b, "-": a - b, "*": a * b}[op]
        explanation = f"{left} ({a}) {op} {right} ({b}) = {value}."
    else:
        value = get(left)
        explanation = f"Copy the value of {left}."
    require(abs(value) < 10**15)
    return value, explanation, refs


def _xml(z, part):
    raw = z[part]
    require(not re.search(rb"<!|[\x00]", raw), "Unsupported XML declaration.")
    return ET.fromstring(raw.decode("utf-8-sig"))


def read_book(root, name, *, plain_table=False):
    """Read a local, dense, integer workbook. Never trust cached formula results."""
    cells, formulas = {}, []
    try:
        from .productivity_archive import read_archive
        z = read_archive(source(root, name, (".xlsx",)), max_files=80, max_total=BUDGET - 1)
        require(not any(name.lower().endswith(".bin") for name in z),
                "Binary workbook parts are not supported.")
        book = _xml(z, "xl/workbook.xml")
        rels = {r.get("Id"): r.get("Target") for r in _xml(z, "xl/_rels/workbook.xml.rels")
                if not r.get("TargetMode") and r.get("Type") == REL + "/worksheet"}
        strings = []
        if "xl/sharedStrings.xml" in z:
            strings = ["".join(t.text or "" for t in v.iter(f"{{{NS}}}t")) for v in _xml(z, "xl/sharedStrings.xml")]
        sheets = book.findall(".//{*}sheet")
        require(0 < len(sheets) <= 8)
        if plain_table:
            require(len(sheets) == 1, "Choose one worksheet for conversion.")
        names = set()
        total_refs = 0
        for sheet in sheets:
            label = sheet.attrib["name"]
            require((re.fullmatch(SHEET, label) or (plain_table and re.fullmatch(r"[\w .-]{1,31}", label)))
                    and label.casefold() not in names)
            names.add(label.casefold())
            path = rels[sheet.attrib[f"{{{REL}}}id"]].removeprefix("/xl/")
            require(re.fullmatch(r"worksheets/sheet[1-9]\d?\.xml", path))
            ws = _xml(z, "xl/" + path)
            for cell in ws.findall(".//{*}sheetData/{*}row/{*}c"):
                address = cell.attrib["r"]
                lookup = label + "!" + address
                require(re.fullmatch(r"[A-Z][1-9]\d{0,3}", address)
                        and lookup not in cells and len(cells) < 30000)
                kind, raw = cell.get("t", "n"), cell.findtext("{*}v")
                formula = cell.find("{*}f")
                if formula is not None:
                    require(not plain_table, "Convert only plain values without formulas.")
                    require(not formula.attrib and len(formulas) < 5000)
                    expr = text(formula.text, 128)
                    val, comment, refs = _compute(expr, cells, label)
                    total_refs += len(refs)
                    require(total_refs <= 50000)
                    formulas.append({"cell": lookup, "formula": expr, "value": val, "references": refs,
                                     "explanation": comment, "cache_matches": str(val) == raw})
                elif kind == "inlineStr":
                    val = "".join(t.text or "" for t in cell.iter(f"{{{NS}}}t"))
                elif kind == "s":
                    require(raw.isdigit() and int(raw) < len(strings))
                    val = strings[int(raw)]
                elif kind == "b":
                    require(raw in ("0", "1"))
                    val = raw == "1"
                else:
                    require(kind == "n" and (raw is None or re.fullmatch(r"-?[0-9]{1,15}", raw)))
                    val = int(raw) if raw is not None else None
                cells[lookup] = val
        require(cells, "Workbook is empty.")
    except (ET.ParseError, KeyError, UnicodeError, RuntimeError):
        raise ValueError("Unreadable or unsupported XLSX workbook.") from None
    return cells, formulas
