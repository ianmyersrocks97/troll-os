"""Offline spreadsheet and arithmetic jobs. EXTEND HIVE exact cents and Office Studio."""
from __future__ import annotations

from calendar import monthrange
from collections import Counter
import csv
from datetime import date
from decimal import Decimal, localcontext
from html import escape
from io import StringIO
import re
import unicodedata
from uuid import uuid4

from .core import Blocked
from .productivity_base import (cents, entries, input_text, integer, key, load, read, records, report, require,
                                rounded, source, target, text, tools, totals, write)
from .productivity_docs import docx_text, fixture_image, ocr, render_docx
from .productivity_xlsx import Formula, read_book, write_book

HANDSFREE_LEVEL = "H1"
DATA_CLASS_MAX = "P0"

SPECS = {
    61: ("create a spreadsheet|make a table", "One XLSX table of integer, text and Boolean cells with a recalculating total."),
    62: ("calculate a percentage|compute a ratio", "Part over a positive base, with four decimal places."),
    63: ("make a monthly budget|balance my household budget", "Local monthly plan with exact cents, no account connection."),
    64: ("log expenses|track manual expenses", "Supplied ledger snapshot with exact ID duplicate checks."),
    65: ("calculate loan repayments|make an amortization schedule", "Fixed nominal annual rate with monthly payments rounded to cents. No fees or rate changes."),
    66: ("estimate compound interest", "Fixed nonnegative nominal rate with no deposits, fees or taxes."),
    67: ("reconcile bank statements|compare statement exports", "Two local CSV exports, exact reference, date and integer-cent matching."),
    68: ("make a pivot chart|group spending by category", "One category axis and one nonnegative integer amount. Static SVG chart."),
    69: ("clean an inventory table", "Normalize SKU case and integer counts with explicit rejected rows."),
    70: ("convert a spreadsheet|convert CSV to JSON|convert JSON to XLSX", "One table of up to 500 rows and 26 columns. CSV stays text unless typed. Raw integers, text, Boolean and null only. No formulas, macros or layout."),
    71: ("reconcile stock counts", "Exact SKU quantities in one count snapshot."),
    72: ("generate an invoice|prepare a quotation", "Draft DOCX in one currency, integer quantity and one supplied tax rate. No sending or collection."),
    73: ("track subscriptions|check renewal dates", "Next monthly or yearly renewal from the supplied anchor date. No external cancellations."),
    74: ("apply my tax brackets", "Arithmetic from a named user-supplied progressive schedule only. No legal interpretation or filing."),
    75: ("build a scenario workbook|test a price change", "Editable XLSX price and quantity cases with recalculating margin formulas."),
    76: ("extract an invoice|check a scanned invoice", "Local English Tesseract for a numeric invoice ID and labeled integer total in cents."),
    77: ("explain spreadsheet formulas", "Small XLSX with integer references, one arithmetic operator or a vertical SUM. No macros, forward references or external links."),
    78: ("build a cash flow workbook", "Monthly base and stressed cash flows in cents with opening and closing reconciliations."),
    79: ("categorize my spending|find spending patterns", "Exact merchant rules, monthly totals and an explicit uncategorized bucket."),
    80: ("forecast monthly sales|compare revenue scenarios", "Fixed user-supplied growth assumptions and a one-step holdout. No statistical confidence claims."),
}


def _csv(root, name, rows):
    stream = StringIO(newline="")
    for row in rows:
        for value in row:
            if isinstance(value, str):
                check = unicodedata.normalize("NFKC", value).lstrip()
                require(check and check[0] not in "=+-@" and "\t" not in value
                        and not any(unicodedata.category(c) == "Cf" for c in value),
                        "CSV text must be nonempty and cannot start a formula.")
    csv.writer(stream).writerows(rows)
    return write(root, name, stream.getvalue())


def _csv_rows(root, filename):
    body = input_text(root, filename, (".csv",), 2 << 20)
    rows = []
    try:
        for row in csv.reader(StringIO(body, newline=""), strict=True):
            require(len(rows) < 501 and 0 < len(row) <= 26, "Choose up to 500 rows and 26 columns.")
            rows.append(row)
    except csv.Error:
        raise ValueError("Check the CSV separators, quoting and cell lengths.") from None
    return rows


def _plain_table(root, filename):
    """Read the user's actual headers and cell types, never infer numbers from text."""
    ext = source(root, filename, (".csv", ".json", ".xlsx"), 2 << 20).suffix.lower()
    if ext == ".csv":
        rows = _csv_rows(root, filename)
    elif ext == ".json":
        values = entries(load(root, filename), 500)
        require(type(values[0]) is dict and 1 <= len(values[0]) <= 26)
        headers = list(values[0])
        require(all(type(item) is dict and item.keys() == values[0].keys() for item in values))
        rows = [headers, *([item[k] for k in headers] for item in values)]
    else:
        cells, _ = read_book(root, filename, plain_table=True)
        addresses = [cell.split("!", 1)[1] for cell in cells]
        height = max(int(a[1:]) for a in addresses)
        width = max(ord(a[0]) - 64 for a in addresses)
        require(1 < height <= 501 and width <= 26)
        prefix = next(iter(cells)).split("!", 1)[0] + "!"
        rows = [[cells.get(prefix + chr(65 + i) + str(r)) for i in range(width)] for r in range(1, height + 1)]
    require(1 < len(rows) <= 501 and 0 < len(rows[0]) <= 26)
    names = [unicodedata.normalize("NFC", text(label, 128)).casefold() for label in rows[0]]
    require(len(names) == len(set(names)), "Use a distinct name for each column.")
    for row in rows[1:]:
        require(len(row) == len(names), "Each record must match the table header.")
        for value in row:
            if type(value) is str:
                require(len(value) <= 2048 and not re.search(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f\ufffe\uffff]", value))
            elif type(value) is int:
                integer(value, -(10**15-1), 10**15-1)
            else:
                require(value is None or type(value) is bool, "Use text, integers, Boolean or blank cells.")
    return rows


def _cast(value, kind, from_csv):
    if value is None or (from_csv and value == ""):
        return None
    if kind == "text":
        return text(value, 2048)
    if kind == "int":
        if from_csv:
            require(re.fullmatch(r"-?(0|[1-9]\d{0,13})", value))
            return int(value)
        return integer(value, -(10**14), 10**14)
    require(kind == "bool")
    if from_csv:
        require(value.lower() in ("true", "false"))
        return value.lower() == "true"
    require(type(value) is bool)
    return value


def _table(root, filename, schema):
    require(isinstance(schema, dict) and 0 < len(schema) <= 26
            and all(key(k) and v in ("int", "text", "bool") for k, v in schema.items()))
    ext = source(root, filename, (".csv", ".json", ".xlsx"), 2 << 20).suffix.lower()
    if ext == ".csv":
        lines = _csv_rows(root, filename)
    elif ext == ".json":
        records_in = entries(load(root, filename), 500)
        require(all(isinstance(r, dict) and set(r) == set(schema) for r in records_in))
        lines = [list(schema)] + [[r[k] for k in schema] for r in records_in]
    else:
        cells, formulas = read_book(root, filename, plain_table=True)
        require(not formulas and len({addr.split("!")[0] for addr in cells}) == 1,
                "Choose a single sheet of plain data without formulas.")
        prefix = next(iter(cells)).split("!")[0] + "!"
        count, remainder = divmod(len(cells), len(schema))
        require(not remainder and 1 < count <= 501)
        lines = [[cells[prefix + chr(65 + c) + str(i)] for c in range(len(schema))] for i in range(1, count + 1)]
    require(1 < len(lines) <= 501 and lines[0] == list(schema) and all(len(row) == len(schema) for row in lines))
    return [{k: _cast(v, schema[k], ext == ".csv") for k, v in zip(schema, row)} for row in lines[1:]]


def _statement(root, name):
    rows = _table(root, name, {"reference": "text", "date": "text", "cents": "int"})
    records(rows, "reference date cents", unique="reference")
    return {r["reference"]: {"date": date.fromisoformat(r["date"]).isoformat(),
                             "cents": cents(r["cents"], signed=True)} for r in rows}


def _budget(d):
    month = text(d["month"], 7)
    require(date.fromisoformat(month + "-01").strftime("%Y-%m") == month)
    amounts = {}
    for side in ("income", "costs"):
        rows = records(d[side], "category cents", empty=True)
        for r in rows:
            cents(r["cents"])
        amounts[side] = totals(rows, "category", "cents")
    return {"month": month, **amounts, "remaining_cents": sum(amounts["income"].values()) - sum(amounts["costs"].values())}


def _loan(data):
    balance = cents(data["principal_cents"])
    require(balance)
    periods = integer(data["months"], 1, 600)
    rate = Decimal(integer(data["annual_bps"], 0, 50000)) / 120000
    payment = rounded(Decimal(balance) / periods if not rate else balance * rate / (1 - (1 + rate) ** -periods))
    rows = []
    for i in range(1, periods + 1):
        interest = rounded(balance * rate)
        principal = balance if i == periods else min(balance, payment - interest)
        require(principal > 0, "Amount too small for this term after rounding.")
        balance -= principal
        rows.append([i, principal + interest, principal, interest, balance])
        if not balance:
            break
    return rows


def quote(d):
    recipient = text(d["recipient"], 100)
    require(re.fullmatch(r"[A-Z]{3}", d["currency"]))
    items = []
    for row in records(d["items"], "description quantity unit_cents", 100):
        units, price = integer(row["quantity"], 1, 100000), cents(row["unit_cents"])
        items.append({"description": text(row["description"], 120), "quantity": units,
                      "unit_cents": price, "line_cents": cents(units * price)})
    subtotal = cents(sum(row["line_cents"] for row in items))
    bps = integer(d["tax_bps"], 0, 10000)
    tax = rounded(Decimal(subtotal * bps) / 10000)
    return {"recipient": recipient, "items": items, "currency": d["currency"], "tax_bps": bps,
            "subtotal_cents": subtotal, "tax_cents": tax, "total_cents": cents(subtotal + tax)}


def quote_document(root, label, data, number):
    def amount(value):
        return f"{data['currency']} {value // 100}.{value % 100:02d}"
    paragraphs = ["Prepared for " + data["recipient"]]
    paragraphs += [f"{v['description']}   {v['quantity']} x {amount(v['unit_cents'])}   {amount(v['line_cents'])}"
                   for v in data["items"]]
    paragraphs.extend(["Subtotal " + amount(data["subtotal_cents"]), "Tax " + amount(data["tax_cents"]),
                       "Total " + amount(data["total_cents"]), "Draft for review"])
    return render_docx(root, "draft.docx", label + " " + number, paragraphs)


def _renewal(row, today):
    start = date.fromisoformat(row["start"])
    period = integer(row["months"], 1, 12)
    require(period in (1, 12) and type(row["cancelled"]) is bool)
    if row["cancelled"]:
        return None
    delta = max(0, (today.year - start.year) * 12 + today.month - start.month)
    offset = (delta // period) * period
    for m in (offset, offset + period):
        year, month = divmod(start.month - 1 + m, 12)
        y, mm = start.year + year, month + 1
        when = date(y, mm, min(start.day, monthrange(y, mm)[1]))
        if when >= today:
            return when.isoformat()
    raise ValueError("Unable to calculate renewal.")


def _tax(d):
    base = cents(d["base_cents"])
    rules = records(d["brackets"], "through_cents rate_bps", 32)
    require(rules[-1]["through_cents"] is None, "Use an open-ended final bracket.")
    low, numerator, lines = 0, 0, []
    for i, rule in enumerate(rules):
        upper = rule["through_cents"]
        bps = integer(rule["rate_bps"], 0, 10000)
        if upper is None:
            require(i == len(rules) - 1)
            upper = max(low, base)
        else:
            require(cents(upper) > low)
        taxable = max(0, min(base, upper) - low)
        lines.append({"slice_cents": taxable, "rate_bps": bps})
        numerator += taxable * bps
        low = upper
    return {"rule_version": key(d["rule_version"]), "base_cents": base, "slices": lines,
            "estimate_cents": (numerator + 5000) // 10000, "review_required": True}


def _model(root, d):
    rows = [["Case", "Units", "Price cents", "Unit cost cents", "Fixed cents", "Sales", "Variable", "Gross", "Net"]]
    for i, case in enumerate(records(d["cases"], "name units price_cents unit_cost_cents fixed_cents", 60), 2):
        units, price = integer(case["units"], 1), cents(case["price_cents"])
        cost, fixed = cents(case["unit_cost_cents"]), cents(case["fixed_cents"])
        gross = units * (price - cost)
        rows.append([text(case["name"]), units, price, cost, fixed, Formula(f"B{i}*C{i}", units * price),
                     Formula(f"B{i}*D{i}", units * cost), Formula(f"F{i}-G{i}", gross),
                     Formula(f"H{i}-E{i}", gross - fixed)])
    require(len(rows) >= 3, "Supply at least two scenarios.")
    return write_book(root, "scenarios.xlsx", {"Scenarios": rows})


def _cashflow(root, d):
    plans = {}
    monthly = records(d["months"], "period in_cents out_cents", 120)
    cut = integer(d["stress_reduction_bps"], 0, 10000)
    totals_table = [["Case", "Closing cents"]]
    for name, reduction in [("Base", 0), ("Stress", cut)]:
        rows = [["Month", "Opening", "Receipts", "Outlays", "Before outlays", "Closing"]]
        closing = cents(d["opening_cents"], signed=True)
        last = None
        for i, line in enumerate(monthly, 2):
            when = date.fromisoformat(line["period"] + "-01")
            month = 12 * when.year + when.month
            require(last is None or month - last == 1, "Enter consecutive months.")
            last = month
            opening = closing if i == 2 else Formula(f"F{i-1}", closing)
            incoming = (cents(line["in_cents"]) * (10000 - reduction) + 5000) // 10000
            outgoing = cents(line["out_cents"])
            before = closing + incoming
            closing = before - outgoing
            rows.append([line["period"], opening, incoming, outgoing, Formula(f"B{i}+C{i}", before),
                         Formula(f"E{i}-D{i}", closing)])
        plans[name] = rows
        totals_table.append([name, Formula(f"{name}!F{len(rows)}", closing)])
    return write_book(root, "cash-flow.xlsx", {**plans, "Summary": totals_table})


def forecast(d):
    history = [cents(v) for v in entries(d["history_cents"], 120)]
    periods = integer(d["months"], 1, 36)
    rates = records(d["scenarios"], "id growth_bps", 12, unique="id")
    require(len(history) >= 3 and len(rates) >= 2, "Supply three observed months and two scenarios.")
    paths = []
    for row in rates:
        growth = integer(row["growth_bps"], -10000, 5000)
        def project(v):
            return cents((v * (10000 + growth) + 5000) // 10000)
        values = [history[-1]]
        for _ in range(periods):
            values.append(project(values[-1]))
        paths.append({"id": row["id"], "growth_bps": growth, "monthly_cents": values[1:],
                      "holdout_error_cents": project(history[-2]) - history[-1]})
    return {"cases": paths, "last_month_range_cents": [min(x["monthly_cents"][-1] for x in paths),
            max(x["monthly_cents"][-1] for x in paths)], "assumption": "Constant monthly growth at the supplied rates."}


def _pivot(root, categories):
    require(0 < len(categories) <= 50 and min(categories.values()) >= 0)
    height, peak = 60 + 32 * len(categories), max(1, *categories.values())
    parts = [f'<svg xmlns="http://www.w3.org/2000/svg" width="900" height="{height}" role="img">',
             '<title>Total cents by category</title><rect width="100%" height="100%" fill="#f7f6f0"/>']
    for i, (name, value) in enumerate(sorted(categories.items())):
        y = 24 + 32 * i
        parts += [f'<text x="16" y="{y+16}">{escape(text(name, 24))}</text>',
                  f'<rect x="232" y="{y}" width="{round(435*value/peak)}" height="20" fill="#306c76"/>',
                  f'<text x="690" y="{y+16}">{value}</text>']
    return write(root, "totals.svg", "".join(parts) + "</svg>")


def operation(n, d, root):
    extra = []
    if n == 61:
        headers = [text(v, 64) for v in entries(d["columns"], 26)]
        require(len(headers) == len(set(headers)))
        rows = entries(d["rows"], 500)
        require(all(isinstance(r, list) and len(r) == len(headers) for r in rows))
        col = headers.index(d["sum_column"])
        total = sum(integer(row[col], -10**11, 10**11) for row in rows)
        letter = chr(65 + col)
        footer = ["Total"] + [None] * (len(headers) - 1)
        footer[col] = Formula(f"SUM({letter}2:{letter}{len(rows)+1})", total)
        return {"files": [write_book(root, "table.xlsx", {"Table": [headers, *rows, footer]})]}
    if n == 62:
        part, base = integer(d["part"], -10**12, 10**12), integer(d["base"], 1, 10**12)
        rate = Decimal(part) / base
        result = {"ratio": f"{rate:.4f}", "percent": f"{100*rate:.4f}"}
    elif n == 63:
        result = _budget(d)
    elif n in (64, 79):
        ledger, duplicates, groups = {}, [], Counter()
        rules = d.get("merchant_rules", {})
        require(type(rules) is dict)
        for row in records(d["transactions"], "id date merchant cents"):
            tid = key(row["id"])
            if tid in ledger:
                require(row == ledger[tid], "Two different transactions have the same ID.")
                duplicates.append(tid)
                continue
            ledger[tid] = row
            day = date.fromisoformat(row["date"])
            shop = text(row["merchant"], 128)
            label = text(row["category"] if n == 64 else rules.get(shop, "Uncategorized"), 100)
            groups[f"{day:%Y-%m} · {label}"] += cents(row["cents"], signed=True)
        result = {"duplicates": duplicates, "by_month_and_category": dict(groups), "total_cents": sum(groups.values())}
        if n == 64:
            result["ledger"] = [{"id": r["id"], "date": r["date"], "category": r["category"],
                                 "cents": r["cents"], "merchant": r["merchant"]} for r in ledger.values()]
    elif n == 65:
        rows = _loan(d)
        columns = ["month", "payment_cents", "principal_cents", "interest_cents", "balance_cents"]
        return {"files": [_csv(root, "amortization.csv", [columns, *rows])]}
    elif n == 66:
        principal = cents(d["principal_cents"])
        bps = integer(d["annual_bps"], 0, 20000)
        frequency = integer(d["periods_per_year"], 1, 366)
        periods = integer(d["years"], 1, 100) * frequency
        with localcontext() as context:
            context.prec = 64
            final = rounded(principal * (1 + Decimal(bps) / (10000 * frequency)) ** periods)
        result = {"periods": periods, "final_cents": cents(final), "interest_cents": final - principal}
    elif n == 67:
        left, right = _statement(root, d["first"]), _statement(root, d["second"])
        matched = sorted(k for k in left if left[k] == right.get(k))
        different = [{"reference": k, "first": left.get(k), "second": right.get(k)}
                     for k in sorted((left.keys() | right.keys()) - set(matched))]
        result = {"matched": matched, "differences": different,
                  "totals_cents": [sum(v["cents"] for v in side.values()) for side in (left, right)]}
    elif n == 68:
        rows = records(d["rows"], "category cents")
        require(all(cents(r["cents"]) >= 0 for r in rows))
        grouped = totals(rows, "category", "cents")
        result = {"pivot": grouped, "total_cents": sum(grouped.values())}
        extra.append(_pivot(root, grouped))
    elif n == 69:
        clean, rejected = {}, []
        for i, row in enumerate(records(d["rows"], "sku quantity")):
            sku = row["sku"].upper().strip() if isinstance(row["sku"], str) else ""
            raw = str(row["quantity"]).strip()
            if not re.fullmatch(r"[A-Z0-9_-]{1,40}", sku) or not re.fullmatch(r"[0-9]{1,8}", raw) or sku in clean:
                rejected.append({"row": i + 1, "reason": "duplicate" if sku in clean else "invalid"})
                continue
            clean[sku] = int(raw)
        result = {"clean": clean, "rejected": rejected}
    elif n == 70:
        fmt = d["format"]
        require(fmt in ("csv", "json", "xlsx"))
        require(("schema" in d) != ("schema_mode" in d))
        if "schema" in d:
            values = _table(root, d["source"], d["schema"])
            table = [list(d["schema"])] + [list(v.values()) for v in values]
        else:
            require(d["schema_mode"] == "preserve")
            table = _plain_table(root, d["source"])
            values = [dict(zip(table[0], row)) for row in table[1:]]
        if fmt == "csv":
            # Blank strings and nulls both have the empty CSV representation.
            try:
                name = _csv(root, "converted.csv", [[None if v == "" else v for v in row] for row in table])
            except ValueError:
                if "schema" in d:
                    raise
                raise Blocked("CSV export refused. Check for formula-like text, tabs or unsafe whitespace. Try XLSX.") from None
        elif fmt == "xlsx":
            name = write_book(root, "converted.xlsx", {"Data": table})
        else:
            name = report(root, "converted", values)
        return {"files": [name], "rows": len(values)}
    elif n == 71:
        stock, counts = [{key(row["sku"]): integer(row["quantity"]) for row in
                          records(d[k], "sku quantity", unique="sku")} for k in ("expected", "counted")]
        result = {"variance": {sku: counts.get(sku, 0) - stock.get(sku, 0)
                               for sku in sorted(stock.keys() | counts.keys())},
                  "expected": sum(stock.values()), "observed": sum(counts.values())}
    elif n == 72:
        label = d["kind"]
        require(label in ("Invoice", "Quotation"))
        result = {**quote(d), "id": str(uuid4()), "kind": label, "status": "draft"}
        extra.append(quote_document(root, label, result, result["id"]))
    elif n == 73:
        today = date.fromisoformat(d["as_of"])
        bills = records(d["subscriptions"], "id start months cancelled price_cents", unique="id")
        result = {"as_of": today.isoformat(), "renewals": [{"id": x["id"], "next": _renewal(x, today),
                  "price_cents": cents(x["price_cents"]), "cancelled": x["cancelled"]} for x in bills]}
    elif n == 74:
        result = _tax(d)
    elif n == 75:
        return {"files": [_model(root, d)]}
    elif n == 76:
        from PIL import Image
        image = source(root, d["source"], (".png", ".jpg", ".jpeg"))
        with Image.open(image) as im:
            require(im.format in ("PNG", "JPEG") and im.width * im.height <= 12_000_000)
            im.verify()
        body = ocr(root, image).upper()
        numbers = re.findall(r"(?m)^INVOICE\s+([0-9]{1,12})[ ]*$", body)
        amounts = re.findall(r"(?m)^TOTAL CENTS\s+([0-9]{1,11})[ ]*$", body)
        require(len(numbers) == len(amounts) == 1, "Could not uniquely read the invoice number and total. Review the scan.")
        result = {"invoice": numbers[0], "total_cents": int(amounts[0]), "review_required": True,
                  "id_matches": numbers[0] == text(d["expected_invoice"]),
                  "difference_cents": int(amounts[0]) - cents(d["expected_cents"])}
    elif n == 77:
        _, formulas = read_book(root, d["source"])
        require(formulas, "No supported formulas found in this workbook.")
        result = {"formulas": formulas}
    elif n == 78:
        return {"files": [_cashflow(root, d)]}
    elif n == 80:
        result = forecast(d)
    return {"files": [report(root, f"report-{n}", result), *extra]}


def verify(n, d, out, root):
    files = out["files"]
    first = files[0]
    if n in (61, 75, 78):
        cells, formulas = read_book(root, first)
        if not formulas or not all(f["cache_matches"] for f in formulas):
            return False
        if n == 61:
            col = d["columns"].index(d["sum_column"])
            return (len(formulas) == 1 and formulas[0]["value"] == sum(r[col] for r in d["rows"]) and
                    all(cells[f"Table!{chr(65+j)}{i}"] == value and type(cells[f"Table!{chr(65+j)}{i}"]) is type(value)
                        for i, row in enumerate([d["columns"], *d["rows"]], 1) for j, value in enumerate(row)))
        if n == 75:
            return all(cells[f"Scenarios!I{i}"] == (r["price_cents"] - r["unit_cost_cents"]) * r["units"] - r["fixed_cents"]
                       for i, r in enumerate(d["cases"], 2)) and len(formulas) == 4 * len(d["cases"])
        for summary_row, label in enumerate(("Base", "Stress"), 2):
            balance = d["opening_cents"]
            for i, month in enumerate(d["months"], 2):
                if cells[f"{label}!B{i}"] != balance:
                    return False
                ratio = 1 if label == "Base" else Decimal(1) - Decimal(d["stress_reduction_bps"]) / 10000
                balance += rounded(month["in_cents"] * ratio) - month["out_cents"]
                if cells[f"{label}!F{i}"] != balance:
                    return False
            if cells[f"Summary!B{summary_row}"] != balance:
                return False
        return True
    if n == 65:
        balance = d["principal_cents"]
        rows = list(csv.DictReader(StringIO(read(root, first))))
        for i, row in enumerate(rows, 1):
            interest = (balance * d["annual_bps"] + 60000) // 120000
            principal = int(row["principal_cents"])
            balance -= principal
            if (principal <= 0 or int(row["month"]) != i or int(row["interest_cents"]) != interest or
                    int(row["payment_cents"]) != principal + interest or balance != int(row["balance_cents"])):
                return False
        return balance == 0 and len(rows) <= d["months"]
    if n == 70:
        if "schema_mode" in d:
            before = _plain_table(root, d["source"])
            after = _plain_table(root, first)
            if d["format"] == "csv":
                before = [["" if v is None else str(v) for v in row] for row in before]
            return (d["schema_mode"] == "preserve" and "schema" not in d and first == "converted." + d["format"]
                    and out["rows"] == len(before)-1 and before == after
                    and all(type(a) is type(b) for left, right in zip(before, after) for a, b in zip(left, right)))
        return _table(root, first, d["schema"]) == _table(root, d["source"], d["schema"])
    data = load(root, first)
    if n == 62:
        return (abs(Decimal(data["ratio"]) - Decimal(d["part"]) / d["base"]) <= Decimal(".00005") and
                abs(Decimal(data["percent"]) - Decimal(d["part"] * 100) / d["base"]) <= Decimal(".00005"))
    if n == 63:
        return (data["remaining_cents"] == sum(x["cents"] for x in d["income"]) - sum(x["cents"] for x in d["costs"])
                and data["income"] == totals(d["income"], "category", "cents") and data["costs"] == totals(d["costs"], "category", "cents"))
    if n in (64, 79):
        unique = {x["id"]: x for x in d["transactions"]}
        typed = Counter()
        for row in unique.values():
            label = row["category"] if n == 64 else d.get("merchant_rules", {}).get(row["merchant"], "Uncategorized")
            typed[row["date"][:7] + " · " + label] += row["cents"]
        return (sum(v["cents"] for v in unique.values()) == data["total_cents"] == sum(data["by_month_and_category"].values())
                and dict(typed) == data["by_month_and_category"] and len(data["duplicates"]) == len(d["transactions"]) - len(unique))
    if n == 66:
        with localcontext() as ctx:
            ctx.prec = 64
            balance = Decimal(d["principal_cents"])
            require(data["periods"] == d["years"] * d["periods_per_year"])
            for _ in range(data["periods"]):
                balance += balance * d["annual_bps"] / (10000 * d["periods_per_year"])
            return data["final_cents"] == rounded(balance) == d["principal_cents"] + data["interest_cents"]
    if n == 67:
        a, b = [_statement(root, d[k]) for k in ("first", "second")]
        same = {k for k in a.keys() & b.keys() if a[k] == b[k]}
        return (same == set(data["matched"]) and {r["reference"] for r in data["differences"]} == (a.keys() | b.keys()) - same
                and data["totals_cents"] == [sum(row["cents"] for row in side.values()) for side in (a, b)])
    if n == 68:
        return (sum(row["cents"] for row in d["rows"]) == data["total_cents"] == sum(data["pivot"].values())
                and data["pivot"] == totals(d["rows"], "category", "cents")
                and read(root, files[1]).count("<rect ") == len(data["pivot"]) + 1)
    if n == 69:
        return (len(d["rows"]) == len(data["clean"]) + len(data["rejected"]) and
                all(re.fullmatch(r"[A-Z0-9_-]+", k) and type(v) is int and v >= 0 for k, v in data["clean"].items()))
    if n == 71:
        return sum(data["variance"].values()) == sum(r["quantity"] for r in d["counted"]) - sum(r["quantity"] for r in d["expected"])
    if n == 72:
        total = sum(row["quantity"] * row["unit_cents"] for row in d["items"])
        doc = docx_text(root, files[1])
        return (total + (total * d["tax_bps"] + 5000) // 10000 == data["total_cents"]
                and data["id"] in doc and d["recipient"] in doc and data["status"] == "draft")
    if n == 73:
        return (len(data["renewals"]) == len(d["subscriptions"]) and all(
            r["next"] == _renewal(orig, date.fromisoformat(d["as_of"])) for r, orig in zip(data["renewals"], d["subscriptions"])))
    if n == 74:
        return (sum(r["slice_cents"] for r in data["slices"]) == d["base_cents"]
                and data["rule_version"] == d["rule_version"] and data["estimate_cents"] ==
                rounded(sum(Decimal(r["slice_cents"]) * r["rate_bps"] / 10000 for r in data["slices"])))
    if n == 76:
        return (data["difference_cents"] == data["total_cents"] - d["expected_cents"]
                and data["id_matches"] == (data["invoice"] == d["expected_invoice"])
                and ("sample_cents" not in d or data["total_cents"] == d["sample_cents"]))
    if n == 77:
        cells, formulas = read_book(root, d["source"])
        return data["formulas"] == formulas and all(r in cells for f in formulas for r in f["references"])
    if n == 80:
        if len(d["scenarios"]) != len(data["cases"]):
            return False
        for case, inputs in zip(data["cases"], d["scenarios"]):
            rate = 1 + Decimal(inputs["growth_bps"]) / 10000
            if case["holdout_error_cents"] != rounded(d["history_cents"][-2] * rate) - d["history_cents"][-1]:
                return False
            value = d["history_cents"][-1]
            for entry in case["monthly_cents"]:
                value = rounded(value * rate)
                if value != entry:
                    return False
        return all(len(r["monthly_cents"]) == d["months"] for r in data["cases"])
    return False


def example(n, root):
    if n == 67:
        for name, amount in [("a", 500), ("b", 510)]:
            _csv(root, name + ".csv", [["reference", "date", "cents"], ["A1", "2026-01-04", 900],
                                     ["B2", "2026-01-05", amount]])
        return {"first": "a.csv", "second": "b.csv"}
    if n == 70:
        write(root, "table.csv", "name,units,available\nBooks,7,true\nInk,,false\n")
        return {"source": "table.csv", "schema": {"name": "text", "units": "int", "available": "bool"}, "format": "xlsx"}
    if n == 76:
        fixture_image(["INVOICE 4372", "TOTAL CENTS 13240"]).save(target(root, "scan.png"))
        return {"source": "scan.png", "expected_invoice": "4372", "expected_cents": 13000, "sample_cents": 13240}
    if n == 77:
        write_book(root, "demo.xlsx", {"Prices": [["Count", "Price", "Total"], [3, 24, Formula("A2*B2", 72)]]})
        return {"source": "demo.xlsx"}
    tx = {"id": "A1", "date": "2026-02-01", "merchant": "Bus", "category": "Travel", "cents": 250}
    return {
        61: {"columns": ["Product", "Count", "Stocked"], "rows": [["Ink", 3, True], ["Paper", 9, True]], "sum_column": "Count"},
        62: {"part": 7, "base": 40},
        63: {"month": "2026-07", "income": [{"category": "Pay", "cents": 168400}],
             "costs": [{"category": "Housing", "cents": 72000}, {"category": "Food", "cents": 18000}]},
        64: {"transactions": [tx, dict(tx), {**tx, "id": "A2", "cents": 750}]},
        65: {"principal_cents": 250000, "annual_bps": 600, "months": 12},
        66: {"principal_cents": 100000, "annual_bps": 500, "years": 2, "periods_per_year": 12},
        68: {"rows": [tx, {**tx, "category": "Food", "cents": 800}, {**tx, "cents": 600}]},
        69: {"rows": [{"sku": " a1 ", "quantity": " 03 "}, {"sku": "A1", "quantity": 1}, {"sku": "BAD", "quantity": -2}]},
        71: {"expected": [{"sku": "B", "quantity": 4}], "counted": [{"sku": "B", "quantity": 3}, {"sku": "A", "quantity": 2}]},
        72: {"kind": "Invoice", "recipient": "Rose team", "currency": "USD", "tax_bps": 750,
             "items": [{"description": "Clay pot", "quantity": 3, "unit_cents": 899}]},
        73: {"as_of": "2028-02-03", "subscriptions": [
            {"id": "a", "start": "2027-01-31", "months": 1, "price_cents": 2500, "cancelled": False},
            {"id": "b", "start": "2027-04-01", "months": 12, "price_cents": 1199, "cancelled": True}]},
        74: {"rule_version": "test-v3", "base_cents": 32050,
             "brackets": [{"through_cents": 10000, "rate_bps": 500}, {"through_cents": None, "rate_bps": 1200}]},
        75: {"cases": [{"name": name, "units": count, "price_cents": 1250, "unit_cost_cents": 425, "fixed_cents": 2200}
                       for name, count in [("Low", 4), ("High", 12)]]},
        78: {"opening_cents": 50000, "stress_reduction_bps": 2000, "months": [
            {"period": "2026-11", "in_cents": 8000, "out_cents": 7400}, {"period": "2026-12", "in_cents": 9500, "out_cents": 10050}]},
        79: {"transactions": [tx, {**tx, "id": "A2", "merchant": "Market"}], "merchant_rules": {"Bus": "Transport"}},
        80: {"history_cents": [75000, 72800, 79350], "months": 3,
             "scenarios": [{"id": "low", "growth_bps": -700}, {"id": "high", "growth_bps": 1500}]},
    }[n]


TOOLS = tools(SPECS, operation, example, verify)
