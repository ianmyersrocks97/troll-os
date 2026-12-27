"""Closed file-input templates for shared tools.

A slot records only the installed operation and portable controls. A private
operation and its attachment stream are reconstructed from the current user's
picker only. Nothing in this module executes tools, chooses files or issues grants.
"""
from __future__ import annotations

from scaffold.creative.design import ActionError

HANDSFREE_LEVEL = "H1"
DATA_CLASS_MAX = "P0"

_UNSUPPORTED = "Choose a verified resize, rotation, image conversion, CSV workbook or whole-PDF merge."
_INPUT = "Choose fresh files of the required kind and count for this tool."
_IMAGE = ".png,.jpg,.jpeg,.webp"
_SLOTS = {
    "HIVE-044": (".pdf", 2, 12),
    "HIVE-070": (".csv", 1, 1),
    "HIVE-242": (_IMAGE, 1, 1),
    "HIVE-243": (_IMAGE, 1, 12),
}


def _check(condition, reason=_UNSUPPORTED):
    if not condition:
        raise ActionError(reason)


def _dimension(value):
    _check(type(value) is int and 16 <= value <= 4096)
    return value


def _controls(key, options):
    _check(type(key) is str and key in _SLOTS and type(options) is dict)
    if key == "HIVE-044":
        _check(options == {"pages": "all"})
        return {"pages": "all"}
    if key == "HIVE-070":
        _check(options == {"format": "xlsx", "schema_mode": "preserve"})
        return {"format": "xlsx", "schema_mode": "preserve"}
    if key == "HIVE-243":
        _check(set(options) == {"format"} and options["format"] in ("png", "jpeg", "webp"))
        return {"format": options["format"]}
    # HIVE-242: deliberately no arbitrary crop boxes, filenames or dynamic expressions.
    _check(options and set(options) <= {"size", "long_edge", "rotate"}
           and not ("size" in options and "long_edge" in options))
    result = {}
    if "size" in options:
        dimensions = options["size"]
        _check(type(dimensions) is list and len(dimensions) == 2)
        result["size"] = [_dimension(v) for v in dimensions]
    if "long_edge" in options:
        result["long_edge"] = _dimension(options["long_edge"])
    if "rotate" in options:
        angle = options["rotate"]
        _check(type(angle) is int and angle in (-270, -180, -90, 90, 180, 270))
        result["rotate"] = angle
    return result


def _shape(key, options):
    return {"version": 1, "action": "circle_slot", "params": {"key": key, "options": _controls(key, options)}}


def _envelope(recipe, action, fields):
    _check(type(recipe) is dict and set(recipe) == {"version", "action", "params"}
           and type(recipe["version"]) is int and recipe["version"] == 1 and recipe["action"] == action
           and type(recipe["params"]) is dict and set(recipe["params"]) == fields)
    return recipe["params"]


def clean_slot(recipe):
    params = _envelope(recipe, "circle_slot", {"key", "options"})
    return _shape(params["key"], params["options"])


def input_slot(recipe):
    key = clean_slot(recipe)["params"]["key"]
    accept, low, high = _SLOTS[key]
    return {"accept": accept, "min": low, "max": high}


def describe_slot(recipe):
    params = clean_slot(recipe)["params"]
    key, options = params["key"], params["options"]
    if key == "HIVE-044":
        return "Merge 2–12 PDFs in selected order · all pages · 40 pages total"
    if key == "HIVE-070":
        return "CSV to Excel · keep original text, including leading zeros"
    if key == "HIVE-243":
        fmt = options["format"]
        return "Convert up to 12 images to " + fmt.upper() + (" · white background" if fmt == "jpeg" else "")
    edits = []
    if "rotate" in options:
        angle = options["rotate"]
        edits.append(f"Rotate {abs(angle)}° " + ("clockwise" if angle < 0 else "counterclockwise"))
    if "size" in options:
        x, y = options["size"]
        edits.append(f"Resize to {x} × {y} px")
    if "long_edge" in options:
        edits.append(f"Long edge {options['long_edge']} px")
    return " · ".join([*edits, "PNG"])


def _inputs(key, rows):
    from .operation_intent import attachments
    accept, low, high = _SLOTS[key]
    _check(type(rows) is list and low <= len(rows) <= high, _INPUT)
    files = attachments(rows)
    _check(all(row["name"].lower().endswith(tuple(accept.split(","))) for row in files), _INPUT)
    return files


def from_operation(recipe):
    """Strip a completed, private operation to the exact shareable form or return None.

    The caller remains responsible for verifying the server receipt and output.
    User-provided schemas, examples, annotations and any extra settings are excluded.
    """
    try:
        p = _envelope(recipe, "operation", {"key", "example", "arguments", "files"})
        key, args = p["key"], p["arguments"]
        _check(type(key) is str and key in _SLOTS and p["example"] is False and type(args) is dict)
        names = [row["name"] for row in _inputs(key, p["files"])]
        if key == "HIVE-044":
            _check(set(args) == {"parts"} and type(args["parts"]) is list and len(args["parts"]) == len(names))
            _check(all(type(row) is dict and set(row) == {"file", "pages"} and row["pages"] == "all"
                       and type(row["file"]) is str for row in args["parts"]))
            _check(sorted(row["file"] for row in args["parts"]) == sorted(names))
            return _shape(key, {"pages": "all"})
        field = {"HIVE-070": "source", "HIVE-242": "image", "HIVE-243": "images"}[key]
        _check(args.get(field) == (names if field == "images" else names[0]))
        return _shape(key, {k: value for k, value in args.items() if k != field})
    except (ActionError, ValueError, TypeError, KeyError):
        return None


def bind_slot(recipe, input_files):
    """Build a private operation for the normal approval path. Never persist this recipe."""
    params = clean_slot(recipe)["params"]
    key, options = params["key"], params["options"]
    files = _inputs(key, input_files)
    names = [row["name"] for row in files]
    if key == "HIVE-044":
        data = {"parts": [{"file": name, "pages": "all"} for name in names]}
    elif key == "HIVE-070":
        data = {"source": names[0], **options}
    elif key == "HIVE-242":
        data = {"image": names[0], **options}
    else:
        data = {"images": names, **options}
    return {"version": 1, "action": "operation", "params": {
        "key": key, "example": False, "arguments": data, "files": files,
    }}
