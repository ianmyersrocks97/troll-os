"""Selected data for local knowledge and virtual-device jobs.

Files contain observations or inert test records. They cannot choose a tool, open
other files, approve an action or turn a rehearsal into a live operation.
"""
from __future__ import annotations

from pathlib import PureWindowsPath
import math
import re

from .productivity_base import digest, entries, key, load, require, source

HANDSFREE_LEVEL = "H1"
DATA_CLASS_MAX = "P0"

# In order: exact columns of a primary JSON object (if used), additional
# read-only JSON files, and settings supplied separately by the operator.
# File order is intentional for comparisons and answer keys.
_FORMS = {
    423: ("memories", "", "query as_of limit selected_approved"),
    424: ("store revision nodes edges schema", "", ""),
    426: ("plan input", "", ""),
    427: ("plan input", "previous", "step_budget"),
    431: ("rows test_ids", "", ""),
    432: ("base rank train_rows holdout", "", ""),
    433: ("model version train_rows holdout", "", ""),
    434: ("seeds excluded_inputs", "", "recipe"),
    435: ("sources claims", "", ""),
    436: ("observations", "", ""),
    437: ("transfer", "history", ""),
    438: ("base candidate", "holdout", ""),
    439: ("input outputs", "", ""),
    440: ("plan input", "", "allowed"),
    443: ("seed low high moment count", "", ""),
    444: ("initial rate duration steps", "", ""),
    445: ("angle_degrees mass_kg length_m seconds steps", "", ""),
    446: ("length_m area_m2 force_n modulus_pa elements", "", ""),
    447: ("gap_m viscosity_pa_s gradient_pa_m intervals", "", ""),
    448: ("ohms microfarads volts", "", ""),
    449: ("spacing_mm trace_mm edge_clearance_mm", "", ""),
    450: ("samples sample_rate declared_bandwidth_hz", "", ""),
    453: ("inventory", "", ""),
    454: ("grid_c coefficient steps", "", ""),
    456: ("measurements criteria", "", ""),
    457: ("requirements", "", ""),
    458: ("criteria designs", "", ""),
    459: ("", "plan", ""),
    460: ("ohms volts heat_capacity_j_k cooling_w_k coefficient_per_k seconds steps", "", ""),
    561: ("", "trace", "reference approved_nonprivate"),
    562: ("modifiers subjects excluded", "", "recipe approved_nonprivate"),
    563: ("domain cases", "", ""),
    564: ("model family context floor ceiling tasks", "", ""),
    565: ("arms", "answers", ""),
    566: ("candidate output rubric", "", ""),
    567: ("arms", "answers", ""),
    568: ("arms", "answers", ""),
    569: ("arms allowed", "answers", ""),
    570: ("arms factor", "answers", ""),
    571: ("responses selected synthesis retry retry_calls ensemble_calls", "answers", ""),
    572: ("recipe model max_bytes", "holdout", ""),
    573: ("", "history", "limit approved_nonprivate"),
    574: ("windows", "", ""),
    575: ("champion candidate", "gate", "scope"),
    576: ("champion candidate", "gate", "scope transition draft_approved"),
    577: ("risk_ceiling predictions", "", ""),
    578: ("arms", "answers", ""),
    579: ("arms", "answers", ""),
    580: ("rank bytes_per_parameter adapter_byte_budget layers", "", "scope"),
    581: ("", "run", "scope run_id"),
    582: ("", "usage", "task rate_id microcents_per_unit minimum_units maximum_units"),
    583: ("", "run", "scope approved run_id owner transition"),
    584: ("", "decision", "decision_id"),
    587: ("", "preferences", "scope lines"),
    588: ("", "preferences", "scope action"),
    590: ("controls", "", ""),
    591: ("", "cover", ""),
    593: ("", "pack", ""),
    594: ("", "pack tests", "redistribution_authorized license_notice"),
    595: ("", "older pack tests", ""),
    596: ("", "events", "scope last_seen as_of"),
    597: ("", "receipts", "actor"),
    598: ("", "pack", ""),
    600: ("", "pack tests", "previous approved_draft"),
}

_FRAMES = "frames masks as_of max_age_s"
_DEVICES = {
    461: ("", "observations", "selected interval_s as_of"),
    462: ("lamps", "", "allowed targets brightness"),
    463: ("virtual_plug declared_limit manual_override windows", "", "allowed"),
    464: ("", "observations", "meter interval_s calibration"),
    465: ("", "observations", "selected interval_s as_of field above seen"),
    466: ("test_events", "", ""),
    467: (_FRAMES, "", ""),
    468: (_FRAMES + " classes minimum_pixels labels", "", ""),
    469: (_FRAMES + " channel_threshold minimum_fraction", "", ""),
    473: ("width height start goal blocked step_budget", "", ""),
    474: ("width height start markers steps", "", ""),
    475: ("radius interlock virtual_workspace poses", "", ""),
    476: ("lamps", "", "allowed request"),
    477: (_FRAMES + " selected interval_s", "observations", ""),
    478: ("unit sensors", "observations", ""),
    479: ("width height start goal blocked step_budget", "", "stop_after"),
    480: ("lamps", "", "allowed targets brightness"),
}
_CAMERA = {467, 468, 469, 477}
_SIMULATED = {462, 463, 466, 471, 473, 474, 475, 476, 479, 480}
_FORBIDDEN = frozenset("""
    path paths file files filename directory folder uri url host hostname port socket address location latitude lat lon lng
    longitude gps coordinates endpoint webhook serial_port connection upload download remote online
    script scripts executable cmd command commands argv shell eval exec execute environment credentials
    password password_hash secret token api_key auth authorization key_file private_key access_token
    send publish share install enable grant approve approved consent capture_consent non_sensitive
    approved_nonprivate draft_approved approved_draft authorized redistribution_authorized voted
    payout_verified vetted license_verified opted_in signing_key checkout purchase submit invoke
    automation microphone camera capture write_device activate deploy apply promote network background_job
    live actuate monitor notify flash connect serial_port call_url camera_url track_people identify endpoint_url
""".split())


# Nested record fields are data, never a second settings object. The existing
# domain adapters validate ranges, units, time order and references.
_ROWS = {
    424: {"nodes": "store revision id type label", "edges": "store revision subject relation object",
          "schema": "subject relation object"},
    426: {"plan": "id needs recipe"},
    427: {"plan": "id needs recipe"},
    431: {"rows": "id x label"},
    432: {"train_rows": "x y", "holdout": "x y"},
    433: {"train_rows": "id predicted actual", "holdout": "id predicted actual"},
    435: {"sources": "id body", "claims": "id source quote supported"},
    436: {"observations": "id family split exact original routes"},
    437: {"transfer": "id input expected"},
    439: {"outputs": "id group recipe value"},
    440: {"plan": "id needs recipe"},
    456: {"measurements": "id value unit", "criteria": "id min max unit"},
    457: {"requirements": "id unit low high delta risk"},
    458: {"criteria": "id min max direction weight", "designs": "id metrics"},
    462: {"lamps": "id brand label override online brightness"},
    463: {"windows": "id begin end load"},
    466: {"test_events": "id at test type"},
    468: {"labels": "frame class box"},
    474: {"markers": "id cell"},
    475: {"poses": "a b stopped"},
    476: {"lamps": "id brand label override online brightness"},
    478: {"sensors": "id unit sigma"},
    480: {"lamps": "id brand label override online brightness"},
    563: {"cases": "id group input expected"},
    564: {"tasks": "id family tokens correct attempts"},
    571: {"responses": "id group value"},
    574: {"windows": "date champion cases"},
    577: {"predictions": "id split confidence correct"},
    580: {"layers": "id inputs outputs"},
    590: {"controls": "id content"},
}


def _rows(data, expected):
    require(type(data) is list and all(type(row) is dict and set(row) == set(expected.split()) for row in data),
            "A data record has missing or unsupported columns.")


def _columns(n, data):
    for field, schema in _ROWS.get(n, {}).items():
        if field in data:
            _rows(data[field], schema)
    if n == 436:
        for row in data["observations"]:
            _rows(row["routes"], "id passed units")
    if "arms" in data:
        _rows(data["arms"], "model prompt procedure language agent id isolation runs")
        for row in data["arms"]:
            _rows(row["runs"], "case output calls tokens wall_ms")
    if n == 574:
        for window in data["windows"]:
            _rows(window["cases"], "id expected output")


def _shape(n):
    if n in _DEVICES:
        primary, refs, options = _DEVICES[n]
        options += " approved environment"
        if n in _CAMERA:
            options += " capture_consent non_sensitive"
    else:
        primary, refs, options = _FORMS[n]
    return primary.split(), refs.split(), options.split()


def selection(n, names, **settings):
    """Check cardinality and bind immutable basenames. No file access during planning."""
    primary, refs, options = _shape(n)
    count = int(bool(primary)) + len(refs)
    if (type(names) is not list or not names or len(names) > 16 or
            any(type(name) is not str or not name or PureWindowsPath(name).name != name
                or name in {".", ".."} or ":" in name for name in names)
            or len({name.casefold() for name in names}) != len(names)):
        raise ValueError("Use distinct selected filenames.")
    if not (count < len(names) <= count + 15 if n in _CAMERA else len(names) == count):
        raise ValueError("Choose the requested files in order.")
    if not all(name.lower().endswith(".json") for name in names[:count]) or not all(
            name.lower().endswith(".png") for name in names[count:]):
        raise ValueError("Use JSON data files followed by any required PNG images.")
    if set(options) != set(settings):
        raise ValueError("Settings do not match this operation.")
    return n, {"dataset_files": list(names), "options": settings}


def _bounded(raw, number):
    # This is the second line of defence after strict JSON decoding. Field
    # names that could confer privilege or point at another resource are never data.
    nodes = 0

    def visit(value, depth=0):
        nonlocal nodes
        nodes += 1
        require(depth <= 14 and nodes <= 35_000)
        if isinstance(value, dict):
            require(len(value) <= 240)
            for name, child in value.items():
                require(isinstance(name, str) and 1 <= len(name) <= 100)
                clean = re.sub(r"[- ]", "_", name.casefold())
                lamp_state = (number in {462, 476, 480} and clean == "online" and type(child) is bool
                              and set(value) == {"id", "label", "brand", "online", "override", "brightness"})
                require(clean not in _FORBIDDEN or lamp_state, "Settings cannot be supplied by a data file.")
                if clean == "permissions":
                    require(child == [])
                if clean == "recipe" and isinstance(child, dict):
                    require(set(child) == {"id", "params"})
                if clean == "params":
                    require(type(child) is dict and set(child) <= {"strip", "collapse_ws", "case"})
                require(not re.search(r"[/\\:\x00-\x1f]", name))
                visit(child, depth+1)
        elif isinstance(value, list):
            require(len(value) <= 5000)
            for child in value:
                visit(child, depth+1)
        elif isinstance(value, str):
            require(len(value) <= 8192 and not re.search(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]", value))
            require(not re.search(r"(?i)://|(?:^|\s)(?:[a-z]:[\\/]|[/\\]|\.\.[\\/])", value))
        elif type(value) in (int, float):
            require(abs(value) <= 10**17 and math.isfinite(value))
        else:
            require(value is None or type(value) is bool)

    visit(raw)
    if number == 453:
        # Aggregate metadata only. No sequence strings, files or processing instructions.
        for row in entries(raw["inventory"], 80):
            require(type(row) is dict and set(row) == {"bin", "records", "length_sum", "complete"}
                    and all(type(v) is int for v in row.values()))


def resolve(n, request, root):
    """Read once per execution or verification from the isolated selected-file snapshot."""
    require(type(request) is dict and set(request) == {"dataset_files", "options"} and
            type(request["options"]) is dict)
    names, options = request["dataset_files"], dict(request["options"])
    selection(n, names, **options)
    fields, refs, _ = _shape(n)
    result = dict(options)
    position = 0

    def take():
        nonlocal position
        filename = names[position]
        position += 1
        path = source(root, filename, (".json",), 800_000)
        value = load(root, filename)
        _bounded(value, n)
        return value, filename, digest(path)

    if fields:
        data, _, _ = take()
        require(type(data) is dict and (set(data) == set(fields) or
                n == 468 and set(data) == set(fields) - {"labels"}), "Use exactly the required data fields.")
        _columns(n, data)
        result.update(data)
    for label in refs:
        payload, name, checksum = take()
        if label == "observations" and n in {461, 465, 477}:
            _rows(payload, "id at celsius humidity")
        if label == "observations" and n == 464:
            _rows(payload, "id at reading unit")
        result[label] = name if label == "observations" else {"file": name, "sha256": checksum}
    if n in _CAMERA:
        frames = entries(result["frames"], 15)
        require(len(frames) == len(names)-position and all(type(row) is dict and set(row) == {"id", "at"}
                                                            for row in frames))
        result["frames"] = [{**row, "file": name} for row, name in zip(frames, names[position:])]
    if n == 423:
        require(result.pop("selected_approved") is True)
        for row in entries(result["memories"], 80):
            require(type(row) is dict and set(row) in ({"id", "from", "expires", "text"},
                                                       {"id", "from", "expires", "text", "revoked"}))
            require(type(row.get("revoked", False)) is bool)
            row["authorized"] = True
        result["selected_ids"] = [key(row["id"]) for row in result["memories"]]
    return result
