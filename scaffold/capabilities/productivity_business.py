"""Business operations on supplied copies. No third-party transactions, submissions or live data."""
from __future__ import annotations

from collections import Counter
from contextlib import closing
from datetime import date, timedelta
from decimal import Decimal
from fractions import Fraction
from pathlib import Path
import re
import sqlite3
from tempfile import TemporaryDirectory

from .core import Blocked
from .productivity_base import (cents, entries, integer, key, load, read, records, report, require,
                                rounded, source, text, tools, write)
from .productivity_docs import _diff, docx_text, render_docx
from .productivity_personal import _schedule, address, contacts, offset_time, zone
from .productivity_sheets import forecast, quote, quote_document

HANDSFREE_LEVEL = "H1"
DATA_CLASS_MAX = "P0"

SPECS = {
    481: ("build a customer database|deduplicate customer contacts", "Local SQLite projection of supplied contacts, owner or names-only fields. No connection to a production CRM."),
    482: ("prepare a sales quote|make an order form", "Versioned quote and unsigned order draft in one currency. No order placement."),
    483: ("update stock movements|balance inventory", "Local stock snapshot. One unit per SKU. Reject negative stock and repeated movement IDs."),
    484: ("draft a store listing|prepare a product catalog", "Local SKU and price validation with draft listings. No storefront credentials or publication."),
    485: ("prepare a shipping label|review parcel tracking", "Unpaid address proof with supplied tracking history. No postage, real labels or carrier lookups."),
    486: ("manage appointment bookings|cancel a local booking", "One resource with dated bookings and cancellations. Local records only."),
    487: ("prepare payroll for review", "Gross draft under user-supplied minutes, rates and overtime rules. No deductions, filing or payout."),
    488: ("prepare a bookkeeping report|check a trial balance", "Local balanced journal rows within a month. No posting or accounting advice."),
    489: ("compare supplier quotes", "Common currency, compatible mass, volume or unit count and exact unit prices."),
    490: ("validate application fields|fill an application draft", "Local typed form and review copy. No signature or submission."),
    491: ("make a feedback survey|summarize survey answers", "Single-select questions and aggregate counts. No distribution or individual answer export."),
    492: ("draft product copy|write a product description", "Format supplied facts under a short local brand rubric. No invented claims or publishing."),
    493: ("sort support tickets|draft support replies", "Literal policy matches. Ambiguous tickets stay unassigned. No send."),
    494: ("summarize a marketing campaign|calculate campaign conversion", "Dated counts and observed ratios only. No causal inference or tracking integration."),
    495: ("organize my trip itinerary", "User-confirmed bookings, dates and travel times. No live maps, current-source verification or booking."),
    496: ("organize my medical records for review", "Transcribe explicitly authorized labeled observations, units and record IDs only. No diagnosis, decisions or advice."),
    497: ("compare contract clauses", "Literal clause comparison for a supplied jurisdiction and versions. Qualified review required."),
    498: ("compare competitors|prepare market evidence", "Dated exact excerpts grouped by competitor. No external research or independent truth certification."),
    499: ("make a launch plan", "Combine supplied tasks, dependencies, risks and revenue scenarios. No external work or professional advice."),
    500: ("reconcile orders with stock and accounts|check an order workflow", "Transactional local rehearsal against supplied copies with role-scoped access and double-entry checks. No live fulfillment or posting."),
}


def _consent(d, field="authorized"):
    if d.get(field) is not True:
        raise Blocked("Confirm permission to process the selected records locally.")


def _customer_copy(root, d):
    from scaffold.adapters_factory.ops_contacts import LocalPersonalOpsStore
    _consent(d)
    mode = d["view"]
    require(mode in ("owner", "names_only"))
    people, duplicates = contacts(d["contacts"])
    with TemporaryDirectory(dir=root) as folder:
        file = Path(folder) / "address.sqlite"
        db = LocalPersonalOpsStore(file)
        for p in people:
            db.upsert_contact("local", contact_id=p["id"], display_name=p["name"],
                              email=p["email"] if mode == "owner" else "",
                              phone=p.get("phone", "") if mode == "owner" else "")
        with closing(sqlite3.connect(file)) as conn:
            conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
            conn.execute("PRAGMA journal_mode=DELETE")
            require(conn.execute("SELECT COUNT(*) FROM contacts").fetchone()[0] == len(people))
        write(root, "customers.sqlite", file.read_bytes())
    return {"count": len(people), "duplicates": duplicates, "view": mode}


def _balances(rows):
    return {r["sku"]: integer(r["quantity"], 0, 10**8) for r in records(rows, "sku quantity", unique="sku")}


def _bookings(d):
    reservations = {}
    for row in records(d["changes"], "id action", 500):
        bid = key(row["id"])
        if row["action"] == "cancel":
            require(bid in reservations and reservations[bid]["active"], "Unknown or already cancelled booking.")
            reservations[bid]["active"] = False
        else:
            require(row["action"] == "book" and bid not in reservations, "Duplicate or invalid booking.")
            start, end = offset_time(row["start"]), offset_time(row["end"])
            require(start < end and all(not r["active"] or offset_time(r["start"]) >= end or offset_time(r["end"]) <= start
                                        for r in reservations.values()), "Booking conflict in this resource.")
            reservations[bid] = {"start": start.isoformat(), "end": end.isoformat(), "active": True}
    return reservations


def _payroll(d):
    cap = integer(d["regular_minutes"], 0, 44640)
    factor = integer(d["overtime_bps"], 10000, 50000)
    pay = []
    for person in records(d["time"], "id minutes hourly_cents", 300, unique="id"):
        minutes = integer(person["minutes"], 0, 44640)
        rate = cents(person["hourly_cents"])
        require(rate > 0)
        numerator = min(minutes, cap) * 10000 + max(0, minutes - cap) * factor
        gross = cents(rounded(Decimal(numerator * rate) / 600000))
        pay.append({"id": person["id"], "regular_minutes": min(minutes, cap),
                    "overtime_minutes": max(0, minutes - cap), "gross_cents": gross})
    return {"employees": pay, "gross_cents": sum(row["gross_cents"] for row in pay), "review_required": True}


def _books(d):
    start = date.fromisoformat(text(d["month"], 7) + "-01")
    entries_by_id, accounts = Counter(), {}
    for row in records(d["journal"], "entry date account debit_cents credit_cents"):
        day = date.fromisoformat(row["date"])
        require((day.month, day.year) == (start.month, start.year), "Journal row is outside this period.")
        debit, credit = cents(row["debit_cents"]), cents(row["credit_cents"])
        require((debit == 0) != (credit == 0), "Provide one positive debit or credit on each line.")
        entries_by_id[key(row["entry"])] += debit - credit
        account = accounts.setdefault(text(row["account"], 100), {"debit_cents": 0, "credit_cents": 0})
        account["debit_cents"] += debit
        account["credit_cents"] += credit
    require(not any(entries_by_id.values()), "Balance each entry before producing the report.")
    return {"month": d["month"], "accounts": accounts, "entries": len(entries_by_id),
            "total_cents_each_side": sum(v["debit_cents"] for v in accounts.values())}


UNITS = {"kg": ("g", 1000), "g": ("g", 1), "l": ("ml", 1000), "ml": ("ml", 1), "each": ("each", 1)}


def _compare(d):
    offers = records(d["offers"], "id source quantity unit total_cents currency", 100, unique="id")
    require(len(offers) >= 2)
    unit = UNITS[offers[0]["unit"]][0]
    currency = offers[0]["currency"]
    require(re.fullmatch(r"[A-Z]{3}", currency))
    rows = []
    for row in offers:
        basis, multiple = UNITS[row["unit"]]
        require(basis == unit and row["currency"] == currency, "Use one currency and compatible units.")
        qty = integer(row["quantity"], 1) * multiple
        cost = Fraction(cents(row["total_cents"]), qty)
        rows.append({"id": row["id"], "source": text(row["source"]), "base_units": qty,
                     "cents_numerator": cost.numerator, "units_denominator": cost.denominator})
    rows.sort(key=lambda r: Fraction(r["cents_numerator"], r["units_denominator"]))
    return {"unit": unit, "currency": currency, "ranked": rows}


def _application(d):
    schema = records(d["fields"], "id label type required", 80, unique="id")
    values = d["values"]
    require(isinstance(values, dict) and values.keys() <= {f["id"] for f in schema})
    out = []
    for field in schema:
        name = field["id"]
        require(type(field["required"]) is bool and field["type"] in ("email", "date", "integer", "text", "choice"))
        if name not in values:
            require(not field["required"], "Complete all required fields.")
            continue
        value = values[name]
        if field["type"] == "integer":
            integer(value, -10**8, 10**8)
        elif field["type"] == "choice":
            require(text(value) in entries(field["choices"], 60))
        elif field["type"] == "date":
            date.fromisoformat(value)
        elif field["type"] == "email":
            address(value)
        else:
            text(value)
        out.append({"id": name, "label": text(field["label"]), "value": value})
    require(out)
    return out


def _survey(root, d):
    questions = records(d["questions"], "id prompt options", 40, unique="id")
    responses = entries(d["responses"], 1000, empty=True)
    allowed = {r["id"] for r in questions}
    require(all(type(r) is dict and r.keys() <= allowed for r in responses), "Use answer codes only without identifiers.")
    summary, form = {}, []
    for row in questions:
        qid = row["id"]
        options = [text(v, 80) for v in entries(row["options"], 16)]
        require(len(set(options)) == len(options) and len(options) >= 2)
        lines = ["[ ] " + value for value in options]
        form.extend([text(row["prompt"], 240), *lines])
        answers = [r[qid] for r in responses if qid in r]
        require(all(value in options for value in answers))
        summary[qid] = {"counts": {v: answers.count(v) for v in options}, "missing": len(responses) - len(answers)}
    render_docx(root, "survey.docx", text(d["title"]), form)
    return {"responses": len(responses), "questions": summary}


def _tickets(d):
    rules = records(d["policies"], "id terms response", 50, unique="id")
    terms = {r["id"]: [text(v, 90).casefold() for v in entries(r["terms"], 40)] for r in rules}
    out = []
    for ticket in records(d["tickets"], "id text", 150, unique="id"):
        body = text(ticket["text"], 4096, multiline=True).casefold()
        hits = [r for r in rules if any(word in body for word in terms[r["id"]])]
        only = hits[0] if len(hits) == 1 else None
        out.append({"id": ticket["id"], "policy_id": only["id"] if only else None,
                    "draft": text(only["response"], 1200, multiline=True) if only else None,
                    "review_required": True})
    return {"tickets": out, "sent": False}


def _campaign(d):
    records_in = records(d["daily"], "date impressions clicks conversions spend_cents", 366)
    dates = set()
    totals = Counter()
    for row in records_in:
        day = date.fromisoformat(row["date"])
        require(day not in dates, "Duplicate analytics day.")
        dates.add(day)
        require(integer(row["impressions"], 0, 10**10) >= integer(row["clicks"], 0, 10**10)
                >= integer(row["conversions"], 0, 10**10))
        cents(row["spend_cents"])
        for k in ("impressions", "clicks", "conversions", "spend_cents"):
            totals[k] += row[k]
    def ratio(a, b):
        return f"{Decimal(totals[a]) / totals[b]:.6f}" if totals[b] else None
    return {"campaign": key(d["campaign"]), "start": min(dates).isoformat(), "end": max(dates).isoformat(),
            "totals": dict(totals), "click_rate": ratio("clicks", "impressions"),
            "conversion_per_click": ratio("conversions", "clicks"),
            "attribution": "Observed counts only. The data cannot establish incremental lift."}


def _trip(d):
    visits = records(d["bookings"], "id confirmed source place start end zone", 60, unique="id")
    legs = {(r["from"], r["to"]): r for r in records(d["legs"], "from to minutes source checked", 60, empty=True)}
    result, prior = [], None
    for row in sorted(visits, key=lambda r: offset_time(r["start"])):
        require(row["confirmed"] is True, "Unconfirmed booking in the itinerary.")
        tz = zone(row["zone"])
        start, end = offset_time(row["start"]), offset_time(row["end"])
        require(start < end)
        visit = {"id": row["id"], "source": text(row["source"]), "place": text(row["place"]),
                 "start": start.astimezone(tz).isoformat(), "end": end.astimezone(tz).isoformat(), "zone": row["zone"]}
        if prior:
            leg = legs[(prior["id"], row["id"])]
            duration = integer(leg["minutes"], 0, 2880)
            require(offset_time(prior["end"]) + timedelta(minutes=duration) <= start, "Travel time overlaps the next booking.")
            visit["connection"] = {"minutes": duration, "source": text(leg["source"]),
                                   "checked": date.fromisoformat(leg["checked"]).isoformat()}
        result.append(visit)
        prior = visit
    require(len(d["legs"]) == len(legs) == len(visits) - 1)
    return {"itinerary": result, "review_current_conditions": True}


def _clinical(d):
    _consent(d)
    out = []
    for record in records(d["records"], "id date observations", 100, unique="id"):
        for i, item in enumerate(records(record["observations"], "label value unit", 50), 1):
            out.append({"record": record["id"], "date": date.fromisoformat(record["date"]).isoformat(), "entry": i,
                        "label": text(item["label"], 120), "value": text(item["value"], 45), "unit": text(item["unit"], 40)})
    return {"observations": sorted(out, key=lambda x: (x["date"], x["record"], x["entry"])),
            "review_required": True, "scope": "Verbatim source values for clinician or patient review."}


def _contract(d):
    require(d["old_version"] != d["new_version"])
    old, new = [{r["id"]: text(r["text"], 10000, multiline=True)
                 for r in records(d[k], "id text", 100, unique="id")} for k in ("old", "new")]
    changed = []
    for cid in sorted(old.keys() | new.keys()):
        if old.get(cid) != new.get(cid):
            changed.append({"clause": cid, "before": old.get(cid), "after": new.get(cid),
                            "diff": _diff(old.get(cid, "") + "\n", new.get(cid, "") + "\n")})
    return {"jurisdiction": text(d["jurisdiction"]), "versions": [key(d["old_version"]), key(d["new_version"])],
            "changes": changed, "review": "Literal differences only. Refer interpretation to qualified counsel."}


def _market(d):
    sources = {r["id"]: r for r in records(d["sources"], "id publisher date excerpt", 200, unique="id")}
    findings = []
    for claim in records(d["claims"], "competitor quote sources", 100):
        body = text(claim["quote"])
        refs = [key(v) for v in entries(claim["sources"], 50)]
        require(len(refs) == len(set(refs)))
        evidence = []
        for sid in refs:
            row = sources[sid]
            require(body in text(row["excerpt"], 20000, multiline=True), "The cited claim is missing from the supplied excerpt.")
            evidence.append({"id": sid, "publisher": text(row["publisher"]), "date": date.fromisoformat(row["date"]).isoformat()})
        findings.append({"competitor": text(claim["competitor"]), "quote": body, "evidence": evidence,
                         "publishers": len({v["publisher"].casefold() for v in evidence})})
    return {"question": text(d["question"]), "findings": findings,
            "limits": "The excerpts were supplied locally. Publisher counts do not prove independent reporting."}


def _integrated(root, d):
    if set(entries(d["grants"], 3)) != {"read_customer_ids", "adjust_stock_copy", "write_draft_ledger"}:
        raise Blocked("Authorize all three local copy operations before running the reconciliation.")
    customers = records(d["customers"], "id", 200, unique="id")
    stock = _balances(d["stock"])
    orders = records(d["orders"], "id customer sku quantity unit_cents", 200, unique="id")
    with closing(sqlite3.connect(":memory:")) as db:
        db.executescript("""
            PRAGMA foreign_keys=ON;
            CREATE TABLE customers(id TEXT PRIMARY KEY);
            CREATE TABLE stock(sku TEXT PRIMARY KEY, units INTEGER CHECK(units>=0));
            CREATE TABLE orders(id TEXT PRIMARY KEY, customer TEXT REFERENCES customers(id),
                                sku TEXT REFERENCES stock(sku), units INTEGER, amount_cents INTEGER);
            CREATE TABLE draft(order_id TEXT REFERENCES orders(id), account TEXT, signed_cents INTEGER,
                               PRIMARY KEY(order_id, account));
        """)
        with db:
            db.executemany("INSERT INTO customers VALUES(?)", [(r["id"],) for r in customers])
            db.executemany("INSERT INTO stock VALUES(?,?)", stock.items())
        try:
            with db:
                for order in orders:
                    oid, sku = order["id"], key(order["sku"])
                    count = integer(order["quantity"], 1)
                    value = cents(count * cents(order["unit_cents"]))
                    require(db.execute("UPDATE stock SET units=units-? WHERE sku=? AND units>=?",
                                       (count, sku, count)).rowcount == 1, "Insufficient stock. No order was posted.")
                    db.execute("INSERT INTO orders VALUES(?,?,?,?,?)", (oid, key(order["customer"]), sku, count, value))
                    db.executemany("INSERT INTO draft VALUES(?,?,?)",
                                   [(oid, "Receivable", value), (oid, "Sales", -value)])
                require(db.execute("SELECT SUM(signed_cents) FROM draft").fetchone()[0] == 0)
        except sqlite3.IntegrityError:
            raise ValueError("An order references an unknown customer or SKU. The copy was rolled back.") from None
        result = {"orders": len(orders), "closing_units": dict(db.execute("SELECT sku, units FROM stock")),
                  "gross_cents": db.execute("SELECT SUM(amount_cents) FROM orders").fetchone()[0], "posted": False}
        write(root, "reconciliation.sqlite", db.serialize())
    return result


def operation(n, d, root):
    from .business_language import bind
    d = bind(n, d, root)
    extra = []
    if n == 481:
        result = _customer_copy(root, d)
        extra.append("customers.sqlite")
    elif n == 482:
        number, version = key(d["id"]), integer(d["version"], 1, 10000)
        result = {**quote(d), "id": number, "version": version, "status": "draft"}
        extra.append(quote_document(root, "Quotation", result, f"{number} v{version}"))
        extra.append(render_docx(root, "order-form.docx", "Order request",
                     ["Draft only", f"Quote {number} v{version}", result["recipient"],
                      *[f"{row['quantity']} x {row['description']}" for row in result["items"]],
                      "Requested delivery date ______________________"]))
    elif n == 483:
        balances = _balances(d["stock"])
        opening = dict(balances)
        movements = []
        for row in records(d["movements"], "id sku delta", 500, unique="id"):
            sku = key(row["sku"])
            change = integer(row["delta"], -10**8, 10**8)
            require(sku in balances and change and balances[sku] + change >= 0, "Unknown SKU or insufficient stock.")
            balances[sku] += change
            movements.append({"id": row["id"], "sku": sku, "change": change, "balance": balances[sku]})
        result = {"opening": opening, "movements": movements, "closing": balances}
    elif n == 484:
        products = records(d["products"], "sku title currency price_cents quantity", 500, unique="sku")
        rows = []
        for p in products:
            require(re.fullmatch(r"[A-Z]{3}", p["currency"]))
            rows.append({"sku": p["sku"], "title": text(p["title"], 160), "currency": p["currency"],
                         "price_cents": cents(p["price_cents"]), "quantity": integer(p["quantity"])})
        result = {"listings": rows, "published": False}
    elif n == 485:
        _consent(d)
        carrier = text(d["carrier"], 80)
        require(carrier in entries(d["options"], 25))
        destination = [text(v, 80) for v in entries(d["address"], 5)]
        history = records(d["history"], "time status", 100, empty=True)
        events = sorted([{"time": offset_time(r["time"]).isoformat(), "status": text(r["status"], 100)}
                         for r in history], key=lambda r: r["time"])
        result = {"order": key(d["order"]), "carrier": carrier, "history": events, "postage_purchased": False}
        extra.append(render_docx(root, "address-proof.docx", "UNPAID ADDRESS PROOF",
                                 [*destination, "Review only. No carrier label or postage."]))
    elif n == 486:
        result = {"resource": key(d["resource"]), "bookings": _bookings(d)}
    elif n == 487:
        result = _payroll(d)
    elif n == 488:
        result = _books(d)
    elif n == 489:
        result = _compare(d)
    elif n == 490:
        fields = _application(d)
        result = {"fields": fields, "submitted": False}
        extra.append(render_docx(root, "form.docx", "Application draft",
                                 [f"{r['label']}    {r['value']}" for r in fields]))
    elif n == 491:
        result = _survey(root, d)
        extra.append("survey.docx")
    elif n == 492:
        name = text(d["name"], 100)
        claims = [text(v, 180) for v in entries(d["facts"], 10)]
        style = d["style"]
        require(style in ("compact", "catalog"))
        copy = name + "\n\n" + (" · ".join(claims) if style == "compact" else "\n".join("• " + v for v in claims))
        require(len(copy) <= integer(d["max_chars"], 12, 2048), "The copy exceeds your length budget.")
        require(not any(text(s, 100).casefold() in copy.casefold() for s in entries(d.get("avoid", []), 50, empty=True)),
                "The supplied facts include a disallowed phrase.")
        return {"files": [write(root, "product-draft.txt", copy)]}
    elif n == 493:
        result = _tickets(d)
    elif n == 494:
        result = _campaign(d)
    elif n == 495:
        result = _trip(d)
    elif n == 496:
        result = _clinical(d)
        extra.append(write(root, "review.txt", "\n".join(
            f"[{v['record']} #{v['entry']}] {v['date']}  {v['label']}  {v['value']} {v['unit']}"
            for v in result["observations"])))
    elif n == 497:
        result = _contract(d)
    elif n == 498:
        result = _market(d)
    elif n == 499:
        plan = _schedule(99, d)
        cases = forecast(d)
        risks = [{"risk": text(r["risk"]), "response": text(r["response"])}
                 for r in records(d["risks"], "risk response", 60)]
        result = {"brief": text(d["brief"], 800), "work": plan, "revenue": cases, "risks": risks}
        paragraphs = [d["brief"], *[v["start"] + "   " + v["title"] for v in plan],
                      *[r["risk"] + "   " + r["response"] for r in risks],
                      *[r["id"] + " monthly revenue in cents   " + ", ".join(map(str, r["monthly_cents"]))
                        for r in cases["cases"]]]
        extra.append(render_docx(root, "launch-plan.docx", "Launch plan for review", paragraphs))
    elif n == 500:
        result = _integrated(root, d)
        extra.append("reconciliation.sqlite")
    return {"files": [report(root, f"business-{n}", result), *extra]}


def _database(root, name):
    db = sqlite3.connect(":memory:")
    try:
        db.deserialize(source(root, name, (".sqlite",)).read_bytes())
        db.execute("PRAGMA trusted_schema=OFF")
        db.execute("PRAGMA query_only=ON")
        require(db.execute("PRAGMA integrity_check").fetchone()[0] == "ok")
        return db
    except Exception:
        db.close()
        raise


def verify(n, d, out, root):
    from .business_language import bind
    d = bind(n, d, root)
    files = out["files"]
    if n == 492:
        copy = read(root, files[0])
        return (len(copy) <= d["max_chars"] and copy.startswith(d["name"] + "\n")
                and all(claim in copy for claim in d["facts"]) and not any(v.casefold() in copy.casefold() for v in d.get("avoid", [])))
    result = load(root, files[0])
    if n == 481:
        with closing(_database(root, files[1])) as db:
            rows = db.execute("SELECT contact_id,display_name,email,phone FROM contacts WHERE profile='local'").fetchall()
        people, duplicate = contacts(d["contacts"])
        expected = [(p["id"], p["name"], p["email"] if d["view"] == "owner" else "",
                     p.get("phone", "") if d["view"] == "owner" else "") for p in people]
        return sorted(rows) == sorted(expected) and result["duplicates"] == duplicate and result["count"] == len(rows)
    if n == 482:
        base = sum(v["unit_cents"] * v["quantity"] for v in d["items"])
        stamp = f"{d['id']} v{d['version']}"
        return (result["total_cents"] == base + (base * d["tax_bps"] + 5000) // 10000 and
                all(stamp in docx_text(root, f) and d["recipient"] in docx_text(root, f) for f in files[1:]))
    if n == 483:
        stock = _balances(d["stock"])
        for move in d["movements"]:
            stock[move["sku"]] += move["delta"]
            if stock[move["sku"]] < 0:
                return False
        return stock == result["closing"] and len(d["movements"]) == len(result["movements"])
    if n == 484:
        return (not result["published"] and [(r["sku"], r["price_cents"]) for r in result["listings"]] ==
                [(r["sku"], r["price_cents"]) for r in d["products"]])
    if n == 485:
        label = docx_text(root, files[1])
        return (d["authorized"] is True and "UNPAID ADDRESS PROOF" in label and all(line in label for line in d["address"])
                and not result["postage_purchased"] and result["carrier"] in d["options"])
    if n == 486:
        bookings = result["bookings"]
        live = sorted((row["start"], row["end"]) for row in bookings.values() if row["active"])
        return (all(a[1] <= b[0] for a, b in zip(live, live[1:])) and
                {r["id"] for r in d["changes"] if r["action"] == "cancel"} == {k for k, v in bookings.items() if not v["active"]})
    if n == 487:
        values = [((min(p["minutes"], d["regular_minutes"]) * 10000 +
                   max(0, p["minutes"] - d["regular_minutes"]) * d["overtime_bps"]) *
                   p["hourly_cents"] + 300000) // 600000 for p in d["time"]]
        return (result["review_required"] and values == [p["gross_cents"] for p in result["employees"]]
                and result["gross_cents"] == sum(values))
    if n == 488:
        return (sum(r["credit_cents"] for r in d["journal"]) == sum(r["debit_cents"] for r in d["journal"])
                == result["total_cents_each_side"] == sum(r["credit_cents"] for r in result["accounts"].values()))
    if n == 489:
        ordered = sorted(d["offers"], key=lambda r: Fraction(r["total_cents"], r["quantity"] * UNITS[r["unit"]][1]))
        return [(r["id"], r["source"]) for r in ordered] == [(r["id"], r["source"]) for r in result["ranked"]]
    if n == 490:
        return (not result["submitted"] and d["values"] == {r["id"]: r["value"] for r in result["fields"]}
                and all(str(v) in docx_text(root, files[1]) for v in d["values"].values()))
    if n == 491:
        return (result["responses"] == len(d["responses"]) and all(
            sum(r["counts"].values()) + r["missing"] == result["responses"] for r in result["questions"].values())
            and all(r["prompt"] in docx_text(root, files[1]) for r in d["questions"]))
    if n == 493:
        rules = {row["id"]: row for row in d["policies"]}
        return (not result["sent"] and len(result["tickets"]) == len(d["tickets"]) and all(
            r["review_required"] and r["draft"] == (rules[r["policy_id"]]["response"] if r["policy_id"] else None)
            and r["policy_id"] == d.get("expected", {}).get(r["id"], r["policy_id"]) for r in result["tickets"]))
    if n == 494:
        return bool(result["attribution"]) and all(
            result["totals"][k] == sum(r[k] for r in d["daily"]) for k in ("clicks", "impressions", "conversions", "spend_cents"))
    if n == 495:
        sequence = result["itinerary"]
        return (set(r["id"] for r in sequence) == {r["id"] for r in d["bookings"] if r["confirmed"]} and all(
            offset_time(a["end"]) + timedelta(minutes=b["connection"]["minutes"]) <= offset_time(b["start"])
            for a, b in zip(sequence, sequence[1:])))
    if n == 496:
        raw = read(root, files[1])
        return (d["authorized"] is True and result["review_required"] and
                all(f"[{r['id']} #{i}] {r['date']}  {v['label']}  {v['value']} {v['unit']}" in raw
                    for r in d["records"] for i, v in enumerate(r["observations"], 1)))
    if n == 497:
        before, after = [{r["id"]: r["text"] for r in d[k]} for k in ("old", "new")]
        return (result["jurisdiction"] == d["jurisdiction"] and result["versions"] == [d["old_version"], d["new_version"]]
                and {r["clause"] for r in result["changes"]} == {k for k in before.keys() | after.keys() if before.get(k) != after.get(k)})
    if n == 498:
        sources = {r["id"]: r for r in d["sources"]}
        return (len(result["findings"]) == len(d["claims"]) and all(
            item["quote"] in sources[r["id"]]["excerpt"] and r["date"] == sources[r["id"]]["date"]
            for item in result["findings"] for r in item["evidence"]))
    if n == 499:
        seen = set()
        for step in result["work"]:
            orig = next(x for x in d["tasks"] if x["id"] == step["id"])
            if not set(orig["after"]) <= seen or offset_time(step["end"]) > offset_time(orig["deadline"]):
                return False
            seen.add(step["id"])
        return (len(seen) == len(d["tasks"]) and len(result["risks"]) == len(d["risks"]) and
                result["revenue"] == forecast(d) and d["brief"] in docx_text(root, files[1]))
    if n == 500:
        expected = _balances(d["stock"])
        amount = 0
        for order in d["orders"]:
            expected[order["sku"]] -= order["quantity"]
            amount += order["quantity"] * order["unit_cents"]
        with closing(_database(root, files[1])) as db:
            require(db.execute("PRAGMA foreign_key_check").fetchone() is None)
            balance = dict(db.execute("SELECT account, SUM(signed_cents) FROM draft GROUP BY account"))
            return (not result["posted"] and expected == result["closing_units"] == dict(db.execute("SELECT * FROM stock"))
                    and amount == result["gross_cents"] and balance == {"Receivable": amount, "Sales": -amount}
                    and db.execute("SELECT COUNT(*) FROM orders").fetchone()[0] == len(d["orders"]))
    return False


def example(n, root):
    contacts_in = [{"id": "a1", "name": "Kai", "email": "kai@example.invalid"},
                   {"id": "b2", "name": "Duplicate", "email": "KAI@example.invalid"}]
    window = {"start": "2027-03-22T10:00:00Z", "end": "2027-03-22T11:00:00Z"}
    stock = [{"sku": "R1", "quantity": 12}]
    return {
        481: {"authorized": True, "view": "names_only", "contacts": contacts_in},
        482: {"id": "Q-18", "version": 3, "recipient": "Garden team", "currency": "USD",
              "items": [{"description": "Terracotta pot", "quantity": 9, "unit_cents": 699}], "tax_bps": 725},
        483: {"stock": stock, "movements": [{"id": "m1", "sku": "R1", "delta": -4}, {"id": "m2", "sku": "R1", "delta": 1}]},
        484: {"products": [{"sku": "C2", "title": "Ceramic tray", "price_cents": 1900, "currency": "USD", "quantity": 4}]},
        485: {"authorized": True, "order": "S1", "carrier": "Test carrier", "options": ["Test carrier"],
              "address": ["Example Studio", "Fixture District", "TEST-0000"], "history": [{"time": window["start"], "status": "Packed"}]},
        486: {"resource": "room", "changes": [{"id": "a", "action": "book", **window},
              {"id": "a", "action": "cancel"}, {"id": "b", "action": "book", **window}]},
        487: {"regular_minutes": 2400, "overtime_bps": 15000, "time": [{"id": "e1", "minutes": 2467, "hourly_cents": 1945}]},
        488: {"month": "2027-03", "journal": [
            {"entry": "1", "date": "2027-03-10", "account": "Materials", "debit_cents": 400, "credit_cents": 0},
            {"entry": "1", "date": "2027-03-10", "account": "Cash", "debit_cents": 0, "credit_cents": 400}]},
        489: {"offers": [{"id": "a", "source": "sheet-a", "quantity": 2, "unit": "kg", "total_cents": 1620, "currency": "USD"},
                         {"id": "b", "source": "sheet-b", "quantity": 500, "unit": "g", "total_cents": 390, "currency": "USD"}]},
        490: {"fields": [{"id": "mail", "label": "Email", "type": "email", "required": True},
                         {"id": "units", "label": "Units", "type": "integer", "required": False}],
              "values": {"mail": "kai@example.invalid", "units": 12}},
        491: {"title": "Visitor feedback", "questions": [{"id": "a", "prompt": "Did you find the entrance?", "options": ["Yes", "No"]}],
              "responses": [{"a": "Yes"}, {"a": "Yes"}, {"a": "No"}, {}]},
        492: {"name": "Rose bowl", "facts": ["Kiln fired", "14 cm in diameter"], "style": "catalog", "max_chars": 180, "avoid": ["best"]},
        493: {"policies": [{"id": "shipment", "terms": ["shipping", "tracking"], "response": "Please share your order reference."}],
              "tickets": [{"id": "a", "text": "Is tracking available?"}, {"id": "b", "text": "Do you have red clay?"}],
              "expected": {"a": "shipment", "b": None}},
        494: {"campaign": "spring", "daily": [
            {"date": "2027-03-01", "impressions": 500, "clicks": 25, "conversions": 2, "spend_cents": 620},
            {"date": "2027-03-02", "impressions": 700, "clicks": 42, "conversions": 4, "spend_cents": 750}]},
        495: {"bookings": [
             {"id": "a", "source": "example-a", "confirmed": True, "place": "Gate", "zone": "Europe/London", **window},
             {"id": "b", "source": "example-b", "confirmed": True, "place": "Garden", "zone": "Europe/London",
              "start": "2027-03-22T11:45:00Z", "end": "2027-03-22T12:00:00Z"}],
              "legs": [{"from": "a", "to": "b", "minutes": 20, "source": "sample map", "checked": "2027-03-21"}]},
        496: {"authorized": True, "records": [{"id": "training-row", "date": "2027-03-08",
              "observations": [{"label": "Recorded distance", "value": "480", "unit": "m"}]}]},
        497: {"jurisdiction": "Sample jurisdiction", "old_version": "v1", "new_version": "v2",
              "old": [{"id": "4", "text": "Deliver three samples."}], "new": [{"id": "4", "text": "Deliver four samples."}]},
        498: {"question": "Which size is quoted?", "sources": [{"id": "A", "publisher": "Example supplier",
              "date": "2027-03-01", "excerpt": "The listed size is 12 cm."}],
              "claims": [{"competitor": "Example", "quote": "The listed size is 12 cm.", "sources": ["A"]}]},
        499: {**window, "brief": "Prepare a limited ceramic collection.", "tasks": [
            {"id": "a", "title": "Review stock", "project": "collection", "minutes": 15, "after": [], "deadline": window["end"]},
            {"id": "b", "title": "Prepare photos", "project": "studio", "minutes": 30, "after": ["a"], "deadline": window["end"]}],
              "risks": [{"risk": "Low stock", "response": "Reduce the planned batch."}], "months": 3,
              "history_cents": [86000, 90000, 91000], "scenarios": [{"id": "low", "growth_bps": -250}, {"id": "base", "growth_bps": 500}]},
        500: {"grants": ["read_customer_ids", "adjust_stock_copy", "write_draft_ledger"], "stock": stock,
              "customers": [{"id": "a1"}], "orders": [{"id": "o1", "customer": "a1", "sku": "R1", "quantity": 4, "unit_cents": 395}]},
    }[n]


TOOLS = tools(SPECS, operation, example, verify)
