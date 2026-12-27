"""Typed, offline analytics and small relational jobs. No network or installed database access."""
from __future__ import annotations

from collections import Counter
from contextlib import closing
import csv
from datetime import date, timedelta
import hashlib
from html import escape
from io import BytesIO, StringIO
import json
import math
import operator
import re
import sqlite3
import statistics

from .core import Blocked
from .office_tools_learning import _page
from .office_tools_utilities import image, number
from .productivity_base import (digest, entries, input_text, integer, key, load, read, records, report,
                                require, source, text, tools, write)
from .productivity_sheets import _cast

HANDSFREE_LEVEL = "H1"
DATA_CLASS_MAX = "P0"

SPECS = {
    141: ("sort and filter data|filter a data table", "Typed records with one comparison predicate and a single stable sort key."),
    142: ("create a relational database|build a SQLite database", "Create a new SQLite database with required scalar fields, single keys and declared references. No existing DB writes."),
    143: ("run a SQL query|query local tables", "One bounded, read-only SELECT over explicitly supplied typed tables in memory. No arbitrary DB files or extensions."),
    144: ("import a large CSV|import a dataset into SQLite", "Up to 50,000 rows and eight MiB of UTF-8 CSV. Invalid records reported separately."),
    145: ("validate a data schema|check column types", "Required integer, finite numeric, boolean and text fields. No nested arrays or optional columns."),
    146: ("join and deduplicate tables|merge matching rows", "Left join on an exact text key after dropping identical duplicates. Conflicting keys require review."),
    147: ("compute summary statistics|summarize a data column", "Finite numeric samples. Sample standard deviation requires two or more observations."),
    148: ("plot a distribution|plot a trend", "Static SVG histogram or ordered line chart with source values and explicit axis labels."),
    149: ("build an interactive dashboard|make a filterable dashboard", "Offline keyboard-accessible category sections with totals and native expand/collapse controls."),
    150: ("fit a regression|calculate a correlation", "One numeric predictor with intercept, Pearson correlation and residuals. No causal claims."),
    151: ("forecast a time series|estimate future values", "Regular daily samples. Drift baseline with rolling one-step holdouts and empirical intervals. No guarantees."),
    152: ("cluster data points|find data outliers", "Deterministic one-dimensional k-means, residual outlier threshold and stability check."),
    153: ("train a classifier|evaluate a classification model", "Nearest-centroid model on explicit numeric features. User-supplied holdout IDs. Duplicate feature vectors rejected."),
    154: ("join map locations|find points in regions", "Axis-aligned rectangles in matching EPSG:4326 coordinates. Shared edges can produce multiple matches."),
    155: ("crop a raster|extract a map region", "North-up PNG with provided EPSG:4326 bounds. Integer pixel crop and updated bounds. No reprojection."),
    156: ("ask a question about a table|turn a question into SQL", "Count, sum, average, minimum or maximum with optional grouping. One local table or selected CSV with up to 5,000 rows and 500 groups. Approximate numeric results."),
    157: ("explain the data|summarize computed insights", "Deterministic summary of a named numeric series with exact supporting statistics."),
    158: ("check data quality|report data quality issues", "One manual range and completeness check. Fingerprints suppress repeats. No scheduled run or delivery."),
    159: ("combine data sources|build a data warehouse", "Transactional union of explicitly mapped, compatible tables into a new SQLite file with source lineage. No live warehouse writes."),
    160: ("test a set of hypotheses|analyze sample hypotheses", "Predeclared two-sided one-sample t-tests with Holm correction. Independent numeric samples assumed. Exploratory results only."),
}

_TYPES = {"int": "INTEGER", "number": "REAL", "bool": "INTEGER", "text": "TEXT"}


def _id(value):
    require(re.fullmatch(r"[A-Za-z][A-Za-z0-9_]{0,39}", key(value)) and not value.lower().startswith("sqlite_"),
            "Use simple names for tables and columns.")
    return value


def _q(name):
    return '"' + _id(name) + '"'


def _schema(schema):
    require(type(schema) is dict and 1 <= len(schema) <= 32 and all(_id(k) and t in _TYPES for k, t in schema.items())
            and len({k.casefold() for k in schema}) == len(schema))
    return schema


def _typed(value, kind, *, from_csv=False):
    require(value is not None and value != "", "Missing value.")
    if kind == "number":
        if from_csv:
            require(re.fullmatch(r"[+-]?\d{1,15}(?:\.\d{1,12})?", value))
            value = float(value)
        return number(value)
    return _cast(value, kind, from_csv)


def _validate(schema, rows, *, from_csv=False):
    schema = _schema(schema)
    valid, errors = [], []
    for index, row in enumerate(rows, 2 if from_csv else 1):
        if index > 50001:
            raise ValueError("Import at most 50,000 rows.")
        if type(row) is not dict or set(row) != set(schema):
            errors.append({"row": index, "error": "fields"})
            continue
        converted, bad = {}, []
        for field, kind in schema.items():
            try:
                converted[field] = _typed(row[field], kind, from_csv=from_csv)
            except (ValueError, TypeError, ArithmeticError):
                bad.append(field)
        if bad:
            errors.append({"row": index, "error": "type", "fields": bad})
        else:
            valid.append(converted)
    return valid, errors


def _strict(schema, rows):
    valid, errors = _validate(schema, entries(rows, 5000))
    require(not errors, "Some rows fail the declared schema. Run a schema check first.")
    return valid


def _table(db, table, known):
    name = _id(table["name"])
    require(name.casefold() not in {x.casefold() for x in known})
    schema = _schema(table["schema"])
    pk = _id(table["primary"])
    require(pk in schema and schema[pk] in ("int", "text"))
    columns = []
    for field, kind in schema.items():
        column = f"{_q(field)} {_TYPES[kind]} NOT NULL"
        if field == pk:
            column += " PRIMARY KEY"
        if kind == "bool":
            column += f" CHECK({_q(field)} IN (0,1))"
        columns.append(column)
    for rel in records(table.get("references", []), "field table", 12, empty=True):
        other, field = rel["table"], rel["field"]
        require(other in known and field in schema and known[other]["schema"][known[other]["primary"]] == schema[field])
        columns.append(f"FOREIGN KEY({_q(field)}) REFERENCES {_q(other)}({_q(known[other]['primary'])})")
    db.execute(f"CREATE TABLE {_q(name)} ({', '.join(columns)}) STRICT")
    rows = _strict(schema, table["rows"]) if len(table["rows"]) <= 5000 else table["rows"]
    placeholders = ",".join("?" for _ in schema)
    db.executemany(f"INSERT INTO {_q(name)} VALUES ({placeholders})", ([r[field] for field in schema] for r in rows))
    require(db.execute(f"SELECT COUNT(*) FROM {_q(name)}").fetchone()[0] == len(rows))
    known[name] = {"schema": schema, "primary": pk, "count": len(rows)}


def _build(db, tables):
    catalog = {}
    db.execute("PRAGMA foreign_keys=ON")
    db.execute("PRAGMA temp_store=MEMORY")
    db.execute("BEGIN")
    try:
        for table in records(tables, "name schema primary rows", 16, unique="name"):
            _table(db, table, catalog)
        require(not db.execute("PRAGMA foreign_key_check").fetchall())
        db.commit()
    except BaseException:
        db.rollback()
        raise
    return catalog


def _question(d, catalog):
    match = re.fullmatch(r"(count rows|sum|average|minimum|maximum)(?: (?:of )?(\w+))? (?:from|in) (\w+)(?: (?:by|grouped by) (\w+))?\??",
                         text(d["question"], 150), flags=re.I)
    require(match, "Ask for a count, sum, average, minimum or maximum, optionally grouped by a column.")
    op, field, table, group = match.groups()
    schema = catalog[table]["schema"]
    require((not group or group in schema) and (not field or field in schema))
    op = op.lower()
    if op == "count rows":
        require(not field)
        fn = "COUNT(*)"
    else:
        require(schema[field] in ("number", "int"))
        fn = {"sum": "SUM", "average": "AVG", "minimum": "MIN", "maximum": "MAX"}[op] + "(" + _q(field) + ")"
    group_clause = f" GROUP BY {_q(group)} ORDER BY {_q(group)}" if group else ""
    projection = _q(group) + ", " if group else ""
    return f'SELECT {projection}{fn} AS "result" FROM {_q(table)}{group_clause}'


def _query(db, sql, catalog):
    require(re.match(r"(?i)^SELECT\s", text(sql, 1200, multiline=True).strip()) and not re.search(r";|--|/\*|\x00", sql),
            "Use one short, read-only SELECT.")
    db.execute("PRAGMA query_only=ON")
    db.setlimit(sqlite3.SQLITE_LIMIT_LENGTH, 64 * 1024)
    db.setlimit(sqlite3.SQLITE_LIMIT_EXPR_DEPTH, 30)
    db.setlimit(sqlite3.SQLITE_LIMIT_COMPOUND_SELECT, 2)
    db.setlimit(sqlite3.SQLITE_LIMIT_COLUMN, 64)
    db.setlimit(sqlite3.SQLITE_LIMIT_VDBE_OP, 20000)

    def authorize(action, arg, other, schema, owner):
        if action == sqlite3.SQLITE_SELECT:
            return sqlite3.SQLITE_OK
        if action == sqlite3.SQLITE_READ and schema == "main" and arg in catalog:
            return sqlite3.SQLITE_OK
        if action == sqlite3.SQLITE_FUNCTION and other in ("avg", "min", "max", "count", "sum", "round", "abs", "length"):
            return sqlite3.SQLITE_OK
        return sqlite3.SQLITE_DENY

    db.set_authorizer(authorize)
    ticks = 0

    def progress():
        nonlocal ticks
        ticks += 1
        return int(ticks > 2000)

    db.set_progress_handler(progress, 1000)
    cursor = db.execute(sql)
    labels = [k[0] for k in cursor.description]
    require(len(labels) == len(set(labels)), "Give duplicate result columns distinct aliases.")
    rows, budget = [], 0
    for values in cursor:
        budget += len(json.dumps(values, allow_nan=False))
        require(len(rows) < 500 and budget < (1 << 20), "Narrow this query or use a LIMIT clause.")
        rows.append(list(values))
    return {"sql": sql, "columns": labels, "rows": rows, "read_only": True}


def _csv_table(root, d):
    path = source(root, d["source"], (".csv",))
    schema = _schema(d["schema"])
    with path.open("r", encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream, strict=True)
        require(reader.fieldnames and len(reader.fieldnames) == len(schema)
                and set(reader.fieldnames) == set(schema))
        rows, rejected = _validate(schema, reader, from_csv=True)
    require(rows, "No valid records to import.")
    return {"name": _id(d["name"]), "primary": _id(d["primary"]), "schema": schema, "rows": rows}, {
        "source_sha256": digest(path), "invalid_rows": rejected, "imported": len(rows)}


def _warehouse(d):
    schema = _schema(d["schema"])
    require(not {"origin", "lineage"}.intersection(name.lower() for name in schema))
    rows, counts = [], {}
    for table in records(d["sources"], "name mapping rows", 16, unique="name"):
        name, mapping = key(table["name"]), table["mapping"]
        require(type(mapping) is dict and set(mapping.values()) == set(schema) and len(mapping) == len(schema))
        source_rows = entries(table["rows"], 5000)
        for r in source_rows:
            require(isinstance(r, dict) and set(r) == set(mapping))
        converted = _strict(schema, [{mapping[k]: v for k, v in row.items()} for row in source_rows])
        counts[name] = len(converted)
        for i, row in enumerate(converted, 1):
            rows.append({"lineage": f"{name}/{i}", "origin": name, **row})
    require(len(rows) <= 50000 and len(counts) > 1)
    return {"name": "warehouse", "primary": "lineage", "schema": {"lineage": "text", "origin": "text", **schema},
            "rows": rows}, {"source_counts": counts, "imported": len(rows)}


def _selected_question(root, d):
    """Bind named CSV fields to fixed SQL column names. Never use headers as SQL."""
    require(set(d) <= {"source", "aggregate", "column", "group"})
    op = d["aggregate"]
    require(op in ("count rows", "sum", "average", "minimum", "maximum"))
    require(("column" in d) == (op != "count rows"))
    raw = input_text(root, d["source"], extensions=(".csv",), maximum=4 << 20)
    csv_rows = csv.reader(StringIO(raw, newline=""), strict=True)
    header = next(csv_rows)
    require(1 <= len(header) <= 32)
    lookup = {text(label, 128).casefold(): index for index, label in enumerate(header)}
    require(len(lookup) == len(header), "Give each CSV column a distinct name.")
    fields = {}
    for field in ("group", "column"):
        if field in d:
            label = text(d[field], 128).casefold()
            require(label in lookup, "Choose a column that appears in the CSV header.")
            fields[field] = lookup[label]
    schema, question = {"line_id": "int"}, op
    if "column" in fields:
        schema["amount"] = "number"
        question += " of amount"
    question += " in selected"
    if "group" in fields:
        schema["group_name"] = "text"
        question += " grouped by group_name"
    rows = []
    for index, line in enumerate(csv_rows, 1):
        require(index <= 5000 and len(line) == len(header),
                "Use up to 5,000 CSV rows, each matching the header width.")
        row = {"line_id": index}
        if "group" in fields:
            row["group_name"] = text(line[fields["group"]], 256)
        if "column" in fields:
            row["amount"] = _typed(line[fields["column"]], "number", from_csv=True)
        rows.append(row)
    require(rows, "Select a CSV with a header and at least one data row.")
    table = {"name": "selected", "primary": "line_id", "schema": schema, "rows": rows}
    info = {"source_sha256": digest(source(root, d["source"])), "input_rows": len(rows), "aggregate": op,
            **{field: header[i] for field, i in fields.items()}}
    return {"question": question, "tables": [table]}, info


def _database(n, d, root):
    extra = {}
    if n == 156 and "source" in d:
        d, extra = _selected_question(root, d)
    trusted_input = n in (144, 159)
    if trusted_input:
        table, extra = _csv_table(root, d) if n == 144 else _warehouse(d)
        tables = [table]
    else:
        tables = d["tables"]
        for table in records(tables, "name schema primary rows", 16):
            entries(table["rows"], 5000)
    with closing(sqlite3.connect(":memory:")) as db:
        catalog = _build(db, tables)
        if n in (143, 156):
            sql = _question(d, catalog) if n == 156 else d["sql"]
            return {**_query(db, sql, catalog), **extra}, {}
        require(db.execute("PRAGMA integrity_check").fetchone() == ("ok",))
        return {"tables": catalog, **extra}, {"tables.sqlite": db.serialize()}


def _filter(d):
    rows = _strict(d["schema"], d["rows"])
    field, sort = _id(d["field"]), _id(d["sort"])
    require(sort in d["schema"] and type(d["descending"]) is bool)
    value = _typed(d["value"], d["schema"][field])
    test = {"eq": operator.eq, "ne": operator.ne, "lt": operator.lt, "le": operator.le,
            "gt": operator.gt, "ge": operator.ge}[d["predicate"]]
    chosen = [r for r in rows if test(r[field], value)]
    return {"rows": sorted(chosen, key=lambda r: r[sort], reverse=d["descending"]), "removed": len(rows) - len(chosen)}


def _merge(d):
    on = _id(d["on"])
    result, indexes, dropped = [], [], []
    for side in ("left", "right"):
        rows = entries(d[side], 2000)
        index = {}
        for row in rows:
            require(type(row) is dict and 0 < len(row) <= 40)
            ident = key(row[on])
            if ident in index:
                require(index[ident] == row, "A duplicate key contains different data. Resolve it before joining.")
            index[ident] = row
        indexes.append(index)
        dropped.append(len(rows) - len(index))
    left, right = indexes
    for token in left:
        result.append({"key": token, "left": left[token], "right": right.get(token)})
    return {"rows": result, "duplicates": dropped, "right_only": sorted(set(right) - set(left))}


def _series(values, minimum=2, maximum=5000):
    series = [number(x, -1e9, 1e9) for x in entries(values, maximum)]
    require(len(series) >= minimum)
    return series


def _stats(values):
    vals = _series(values)
    return {"count": len(vals), "sum": math.fsum(vals), "mean": statistics.fmean(vals),
            "median": statistics.median(vals), "minimum": min(vals), "maximum": max(vals),
            "sample_sd": statistics.stdev(vals)}


def _chart(d):
    values = _series(d["values"], 2, 500)
    title = text(d["title"], 100)
    label = text(d["measure"], 80)
    low, high = min(values), max(values)
    require(high > low)
    drawing, chart = [], {"measure": label, "title": title, "kind": d["kind"], "minimum": low, "maximum": high}
    if d["kind"] == "histogram":
        bins = integer(d["bins"], 2, 32)
        counts = [0] * bins
        for value in values:
            counts[min(int((value-low)/(high-low)*bins), bins-1)] += 1
        chart["counts"] = counts
        chart["edges"] = [low + i*(high-low)/bins for i in range(bins+1)]
        width = 630/bins
        for i, value in enumerate(counts):
            y = 322 - 250 * value/max(counts)
            drawing.append(f'<rect x="{50+i*width:.3f}" y="{y:.3f}" width="{width-2:.3f}" height="{322-y:.3f}" fill="#176e76"/>'
                           f'<text x="{50+(i+.5)*width:.3f}" y="{y-6:.3f}" text-anchor="middle">{value}</text>')
        axis = f"{label} from {low} to {high} · count per bin"
    else:
        require(d["kind"] == "line")
        chart["values"] = values
        points = " ".join(f"{50+630*i/(len(values)-1):.3f},{322-250*(x-low)/(high-low):.3f}"
                          for i, x in enumerate(values))
        drawing.append(f'<polyline points="{points}" stroke="#176e76" stroke-width="3" fill="none"/>')
        axis = f"Observations 1–{len(values)} · {label} from {low} to {high}"
    svg = ('<svg xmlns="http://www.w3.org/2000/svg" role="img" viewBox="0 0 740 390">'
           f'<title>{escape(title)}</title><rect width="740" height="390" fill="white"/>'
           f'<text x="50" y="35" font-size="21">{escape(title)}</text>'
           '<path d="M50 68V322H680" fill="none" stroke="#213242"/>'
           f'{"".join(drawing)}<text x="50" y="365">{escape(axis)}</text></svg>')
    return chart, {"chart.svg": svg}


def _dashboard(d):
    groups = {}
    for row in records(d["rows"], "group label value", 1000):
        group, label = text(row["group"], 80), text(row["label"], 160)
        groups.setdefault(group, []).append((label, number(row["value"])))
    require(len(groups) <= 64)
    totals = {k: math.fsum(v for _, v in rows) for k, rows in groups.items()}
    grand = math.fsum(totals.values())
    body = [f"<p>Overall total {grand:g}</p>"]
    for group, items in sorted(groups.items()):
        body.append(f"<details><summary>{escape(group)} — {totals[group]:g} ({len(items)} entries)</summary>"
                    "<table><thead><tr><th>Item</th><th>Value</th></tr></thead><tbody>")
        for label, val in items:
            body.append(f"<tr><td>{escape(label)}</td><td>{val}</td></tr>")
        body.append("</tbody></table></details>")
    return {"totals": totals, "grand_total": grand}, {"dashboard.html": _page(text(d["title"]), "".join(body))}


def _regress(d):
    x, y = _series(d["x"], 3), _series(d["y"], 3)
    require(len(x) == len(y) and len(set(x)) > 1 and len(set(y)) > 1, "Choose two nonconstant paired series.")
    fit = statistics.linear_regression(x, y)
    residuals = [yi - (fit.slope*xi + fit.intercept) for xi, yi in zip(x, y)]
    return {"slope": fit.slope, "intercept": fit.intercept, "correlation": statistics.correlation(x, y),
            "residuals": residuals, "rmse": math.sqrt(statistics.fmean(v*v for v in residuals))}


def _forecast(d):
    rows = records(d["observations"], "date value", 1000)
    dates = [date.fromisoformat(i["date"]) for i in rows]
    require(all(y - x == timedelta(days=1) for x, y in zip(dates, dates[1:])), "Supply consecutive daily observations.")
    values = _series([r["value"] for r in rows], 8)
    errors, covered = [], []
    for i in range(2, len(values)):
        prediction = values[i-1] + (values[i-1] - values[0])/(i-1)
        residual = abs(values[i] - prediction)
        if len(errors) >= 3:
            radius = sorted(errors)[math.ceil(len(errors)*.9)-1]
            covered.append(residual <= radius)
        errors.append(residual)
    delta = (values[-1] - values[0])/(len(values)-1)
    radius = sorted(errors)[math.ceil(len(errors)*.9)-1]
    forecast = []
    for i in range(1, integer(d["horizon"], 1, 90) + 1):
        value = values[-1] + delta*i
        half = radius * math.sqrt(i)
        forecast.append({"date": (dates[-1]+timedelta(days=i)).isoformat(), "estimate": value,
                         "lower": value-half, "upper": value+half})
    return {"forecast": forecast, "rolling_mae": statistics.fmean(errors), "validation_count": len(covered),
            "empirical_one_step_coverage": sum(covered)/len(covered), "interval_method": "90th percentile absolute error, scaled by sqrt(horizon)"}


def _kmeans(values, k):
    unique = sorted(set(values))
    require(len(unique) >= k)
    centers = [unique[round(i*(len(unique)-1)/(k-1))] for i in range(k)]
    for _ in range(50):
        labels = [min(range(k), key=lambda i: abs(centers[i]-v)) for v in values]
        buckets = [[v for v, label in zip(values, labels) if label == i] for i in range(k)]
        require(all(buckets), "This cluster count produced an empty cluster.")
        updated = [statistics.fmean(bucket) for bucket in buckets]
        if updated == centers:
            return centers, labels
        centers = updated
    raise ValueError("Clustering failed to converge. Choose fewer groups.")


def _clusters(d):
    values, k = _series(d["values"], 4, 1000), integer(d["clusters"], 2, 12)
    centers, labels = _kmeans(values, k)
    second, rev_labels = _kmeans(values[::-1], k)
    cutoff = number(d["max_distance"], 0, 1e9)
    return {"centers": centers, "labels": labels, "stable_on_reverse": second == centers and rev_labels[::-1] == labels,
            "outlier_indices": [i for i, (v, label) in enumerate(zip(values, labels)) if abs(v - centers[label]) > cutoff]}


def _classifier(d):
    data = records(d["rows"], "id x label", 2000, unique="id")
    test = {key(v) for v in entries(d["test_ids"], 1000)}
    features = {r["id"]: _series(r["x"], 1, 16) for r in data}
    require(test < set(features) and len(test) == len(d["test_ids"]) and len({len(v) for v in features.values()}) == 1)
    require(len({tuple(x) for x in features.values()}) == len(features), "Identical feature vectors could leak across the holdout.")
    train = [r for r in data if r["id"] not in test]
    labels = Counter(key(r["label"]) for r in train)
    require(2 <= len(labels) <= 30 and min(labels.values()) >= 2)
    centers = {}
    for label in sorted(labels):
        vectors = [features[r["id"]] for r in train if r["label"] == label]
        centers[label] = [statistics.fmean(v) for v in zip(*vectors)]
    baseline = sorted(labels, key=lambda k: (-labels[k], k))[0]
    predictions = []
    for row in data:
        if row["id"] in test:
            vector = features[row["id"]]
            predicted = min(centers, key=lambda k: math.dist(vector, centers[k]))
            predictions.append({"id": row["id"], "predicted": predicted, "actual": key(row["label"])})
    return {"training_count": len(train), "model": centers, "holdout": predictions, "baseline_label": baseline,
            "accuracy": sum(p["predicted"] == p["actual"] for p in predictions)/len(test),
            "baseline_accuracy": sum(p["actual"] == baseline for p in predictions)/len(test)}


def _bounds(raw):
    west, south, east, north = entries(raw, 4)
    require(number(west, -180, 180) < number(east, -180, 180)
            and number(south, -90, 90) < number(north, -90, 90))
    return west, south, east, north


def _spatial(d):
    require(d["points_crs"] == d["regions_crs"] == "EPSG:4326", "Use matching longitude/latitude coordinates.")
    regions = {r["id"]: _bounds(r["bounds"]) for r in records(d["regions"], "id bounds", 100, unique="id")}
    rows = []
    for point in records(d["points"], "id lon lat", 1000, unique="id"):
        x, y = number(point["lon"], -180, 180), number(point["lat"], -90, 90)
        rows.append({"point": point["id"], "regions": [name for name, (w, s, e, n) in regions.items() if w <= x <= e and s <= y <= n]})
    return {"crs": d["points_crs"], "matches": rows}


def _raster(root, d):
    require(d["crs"] == "EPSG:4326")
    img = image(root, d["source"])
    west, south, east, north = _bounds(d["bounds"])
    x1, y1, x2, y2 = entries(d["pixel_box"], 4)
    require(integer(x1, 0, img.width) < integer(x2, 0, img.width)
            and integer(y1, 0, img.height) < integer(y2, 0, img.height))
    dx, dy = (east-west)/img.width, (north-south)/img.height
    bounds = [west + x1*dx, north-y2*dy, west + x2*dx, north-y1*dy]
    raw = BytesIO()
    img.crop((x1, y1, x2, y2)).save(raw, format="PNG")
    return {"bounds": bounds, "crs": "EPSG:4326", "source_sha256": digest(source(root, d["source"]))}, {"region.png": raw.getvalue()}


def _quality(d):
    field = _id(d["field"])
    low, high = number(d["min"]), number(d["max"])
    require(low <= high)
    seen = {text(v, 64) for v in entries(d["seen"], 4000, empty=True)}
    alerts = []
    for row in records(d["rows"], "id", 2000, unique="id"):
        value = row.get(field)
        if type(value) in (int, float) and low <= value <= high:
            continue
        issue = "missing" if value is None else "type" if type(value) not in (int, float) else "range"
        event = [field, row["id"], issue, value, low, high]
        stamp = hashlib.sha256(json.dumps(event, sort_keys=True, allow_nan=False).encode()).hexdigest()
        if stamp not in seen:
            alerts.append({"record": row["id"], "issue": issue, "id": stamp})
            seen.add(stamp)
    return {"alerts": alerts, "seen": sorted(seen), "scheduled": False, "sent": False}


def _tests(root, d):
    from scipy.stats import ttest_1samp
    path = source(root, d["plan"], (".json",))
    require(digest(path) == d["plan_sha256"], "Use the original, fixed analysis plan.")
    plan = load(root, d["plan"])
    alpha = number(plan["alpha"], .0001, .2)
    results = []
    for test in records(plan["tests"], "id sample expected_mean", 40, unique="id"):
        sample = _series(d["samples"][key(test["sample"])], 3)
        require(len(set(sample)) > 1)
        mean = number(test["expected_mean"], -1e9, 1e9)
        result = ttest_1samp(sample, mean, alternative="two-sided")
        results.append({"id": test["id"], "sample": test["sample"], "n": len(sample), "expected": mean,
                        "observed_mean": statistics.fmean(sample), "t": float(result.statistic), "p": float(result.pvalue)})
    previous = 0
    for i, row in enumerate(sorted(results, key=lambda v: v["p"])):
        adjusted = min(1, max(previous, row["p"] * (len(results)-i)))
        row.update(holm_p=adjusted, reject_null=adjusted <= alpha)
        previous = adjusted
    return {"method": "Two-sided one-sample t with Holm adjustment", "plan_sha256": digest(path),
            "alpha": alpha, "tests": results}


def _evaluate(n, d, root):
    if d.get("schedule") or d.get("install") or d.get("activate") or d.get("apply"):
        raise Blocked("This operation supports local results on request. No scheduling or external database changes.")
    if n in (142, 143, 144, 156, 159):
        try:
            return _database(n, d, root)
        except (sqlite3.Error, csv.Error):
            raise ValueError("Check typed fields, unique keys, references and the read-only query.") from None
    if n == 145:
        valid, errors = _validate(d["schema"], entries(d["rows"], 5000))
        return {"valid": len(valid), "invalid": errors}, {}
    if n == 147:
        return _stats(d["values"]), {}
    if n == 148:
        return _chart(d)
    if n == 149:
        return _dashboard(d)
    if n == 155:
        return _raster(root, d)
    if n == 157:
        label = text(d["measure"], 100)
        stat = _stats(d["values"])
        question = text(d["question"], 180)
        require(any(s in question.casefold() for s in ("mean", "summary", "range", "average", "median")))
        insight = (f"{label} has {stat['count']} observations. The mean is {stat['mean']} and the median is {stat['median']}. "
                   f"Values range from {stat['minimum']} to {stat['maximum']}.")
        return {"statistics": stat, "question": question, "insight": insight}, {"summary.txt": insight}
    if n == 160:
        return _tests(root, d), {}
    return {141: _filter, 146: _merge, 150: _regress, 151: _forecast, 152: _clusters,
            153: _classifier, 154: _spatial, 158: _quality}[n](d), {}


def operation(n, d, root):
    info, extra = _evaluate(n, d, root)
    return {"files": [report(root, f"data-{n}", info), *[write(root, k, v) for k, v in extra.items()]]}


def verify(n, d, out, root):
    first, *extra = out["files"]
    row = load(root, first)
    expected, files = _evaluate(n, d, root)
    if row != expected or extra != list(files):
        return False
    if any((source(root, k).read_bytes() if isinstance(v, bytes) else read(root, k)) != v for k, v in files.items()):
        return False
    if n in (142, 144, 159):
        # The serialized bytes above must be identical to a fresh local rebuild before parsing the file.
        with closing(sqlite3.connect(":memory:")) as db:
            db.deserialize(source(root, extra[0]).read_bytes())
            require(not db.execute("PRAGMA foreign_key_check").fetchall())
            for name, table in row["tables"].items():
                require(db.execute(f"SELECT COUNT(*) FROM {_q(name)}").fetchone()[0] == table["count"])
            if n == 159:
                return dict(db.execute("SELECT origin,COUNT(*) FROM warehouse GROUP BY origin")) == row["source_counts"]
            return db.execute("PRAGMA integrity_check").fetchone() == ("ok",)
    if n == 146:
        return (len(row["rows"]) + row["duplicates"][0] == len(d["left"]) and
                sum(r["right"] is not None for r in row["rows"]) + len(row["right_only"]) + row["duplicates"][1] == len(d["right"]))
    if n in (147, 157):
        stats = row if n == 147 else row["statistics"]
        return math.isclose(stats["mean"], stats["sum"] / len(d["values"]))
    if n == 148:
        return sum(row["counts"]) == len(d["values"]) if d["kind"] == "histogram" else row["values"] == d["values"]
    if n == 149:
        return math.isclose(row["grand_total"], math.fsum(r["value"] for r in d["rows"]), abs_tol=1e-8)
    if n == 150:
        return all(math.isclose(row["slope"]*x + row["intercept"] + r, y, abs_tol=1e-5)
                   for x, y, r in zip(d["x"], d["y"], row["residuals"]))
    if n == 151:
        return len(row["forecast"]) == d["horizon"] and all(x["lower"] <= x["estimate"] <= x["upper"] for x in row["forecast"])
    if n == 152:
        return set(row["labels"]) == set(range(d["clusters"]))
    if n == 153:
        return {r["id"] for r in row["holdout"]} == set(d["test_ids"])
    if n == 155:
        return image(root, extra[0]).tobytes() == image(root, d["source"]).crop(tuple(d["pixel_box"])).tobytes()
    if n == 156 and "source" in d:
        table = _selected_question(root, d)[0]["tables"][0]
        groups = {}
        for item in table["rows"]:
            groups.setdefault(item.get("group_name"), []).append(item.get("amount"))
        aggregate = {"count rows": len, "sum": math.fsum, "average": statistics.fmean,
                     "minimum": min, "maximum": max}[d["aggregate"]]
        return len(groups) == len(row["rows"]) and all(
            math.isclose(result[-1], aggregate(groups[result[0] if "group" in d else None]),
                         rel_tol=1e-10, abs_tol=1e-9) for result in row["rows"])
    if n == 160:
        for test in row["tests"]:
            values = d["samples"][test["sample"]]
            manual = (statistics.fmean(values) - test["expected"]) * math.sqrt(len(values)) / statistics.stdev(values)
            require(math.isclose(manual, test["t"], abs_tol=1e-7) and 0 <= test["p"] <= test["holm_p"] <= 1)
    return True


def example(n, root):
    rows = [{"id": 1, "group": "East", "units": 3}, {"id": 2, "group": "West", "units": 10},
            {"id": 3, "group": "East", "units": 8}]
    schema = {"id": "int", "group": "text", "units": "int"}
    table = {"name": "items", "schema": schema, "primary": "id", "rows": rows}
    if n in (142, 143, 156):
        details = {"name": "details", "schema": {"id": "int", "item": "int", "description": "text"},
                   "primary": "id", "references": [{"field": "item", "table": "items"}],
                   "rows": [{"id": 2, "item": 1, "description": "Paint"}, {"id": 4, "item": 3, "description": "Paper"}]}
        data = {"tables": [table, details]}
        if n == 143:
            data["sql"] = "SELECT d.description, i.units FROM details d JOIN items i ON i.id=d.item ORDER BY d.id"
        elif n == 156:
            data["question"] = "Sum of units from items by group"
        return data
    if n == 144:
        data = "id,group,units\n" + "".join(f"{i},East,{i % 12}\n" for i in range(1200)) + "1200,West,bad\n"
        return {"source": write(root, "incoming.csv", data), "schema": schema, "primary": "id", "name": "items"}
    if n == 155:
        from PIL import Image
        img = Image.new("RGB", (10, 10), "white")
        img.putpixel((4, 3), (13, 22, 39))
        raw = BytesIO()
        img.save(raw, format="PNG")
        return {"source": write(root, "map.png", raw.getvalue()), "bounds": [0, 0, 10, 10],
                "pixel_box": [3, 2, 7, 6], "crs": "EPSG:4326"}
    if n == 160:
        plan = {"alpha": .05, "tests": [{"id": "a", "sample": "blue", "expected_mean": 2},
                                        {"id": "b", "sample": "green", "expected_mean": 5}]}
        path = report(root, "plan", plan)
        return {"plan": path, "plan_sha256": digest(root / path),
                "samples": {"blue": [1, 2, 3, 1, 3, 2], "green": [10, 11, 13, 9, 12, 10]}}
    return {
        141: {"rows": rows, "schema": schema, "field": "units", "predicate": "gt", "value": 5, "sort": "units", "descending": True},
        145: {"rows": [*rows, {"id": 4, "group": "West", "units": "bad"}, {"id": 5}], "schema": schema},
        146: {"left": [{"sku": "A"}, {"sku": "A"}, {"sku": "C"}], "right": [{"sku": "A", "v": 9}, {"sku": "B", "v": 7}], "on": "sku"},
        147: {"values": [1, 2, 3, 4, 5]},
        148: {"values": [1, 3, 4, 3, 1, 2, 6, 8], "bins": 4, "kind": "histogram", "title": "Orders", "measure": "Units"},
        149: {"title": "Units by area", "rows": [{"group": r["group"], "label": str(r["id"]), "value": r["units"]} for r in rows]},
        150: {"x": [0, 1, 2, 3], "y": [3, 5, 7, 9]},
        151: {"observations": [{"date": f"2026-01-{i:02d}", "value": 2*i} for i in range(1, 12)], "horizon": 3},
        152: {"values": [0, 1, 1, 2, 10, 11, 11, 12, 17], "clusters": 2, "max_distance": 4},
        153: {"rows": [{"id": f"r{i}", "x": [i, 2*i], "label": "small" if i < 4 else "large"} for i in range(8)],
              "test_ids": ["r1", "r6"]},
        154: {"points_crs": "EPSG:4326", "regions_crs": "EPSG:4326", "regions": [{"id": "area", "bounds": [-3, 0, 6, 4]}],
              "points": [{"id": "in", "lon": 1, "lat": 2}, {"id": "out", "lon": 9, "lat": 2}]},
        157: {"question": "What is the average?", "measure": "Units", "values": [3, 1, 2, 10]},
        158: {"field": "units", "rows": [{"id": "a", "units": 10}, {"id": "b", "units": -2}, {"id": "c"}],
              "min": 0, "max": 15, "seen": []},
        159: {"schema": {"product": "text", "units": "int"}, "sources": [
            {"name": "east", "mapping": {"sku": "product", "qty": "units"}, "rows": [{"sku": "A", "qty": 3}]},
            {"name": "west", "mapping": {"item": "product", "count": "units"}, "rows": [{"item": "B", "count": 8}]}]},
    }[n]


TOOLS = tools(SPECS, operation, example, verify)
