"""Attach marked samples to one explicit trial. These bytes never enter a door request."""
from __future__ import annotations

import base64
import re
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory

from scaffold.creative.design import ActionError
from . import checks

HANDSFREE_LEVEL = "H1"
DATA_CLASS_MAX = "P0"


def selected(check, raw):
    from scaffold.capabilities.capture_policy import screen_input
    from scaffold.coordinator.f17_http import parse_strict_json
    from scaffold.coordinator.operation_intent import attachments

    if check not in checks.OWNER_SAMPLES:
        raise ActionError("This trial uses built-in tests. Remove the selected files first.")
    files = attachments(raw)
    contents = {f["name"]: f["b64"] for f in files}
    if "cases.json" not in contents or len(contents["cases.json"]) > 65536:
        raise ActionError("Attach a small cases.json with your marked examples.")
    audio = check in ("sound", "language")
    field = "audio" if audio else "image"
    try:
        rows = parse_strict_json(base64.b64decode(contents.pop("cases.json")))
        if type(rows) is not list or not checks.FEWEST_SAMPLES <= len(rows) <= 15:
            raise ValueError
        for row in rows:
            name = row[field]
            if name not in contents or not re.search(r"\.wav$" if audio else r"\.(?:jpe?g|png)$", name, re.I):
                raise ValueError
            if audio and row.get("consent") is not True:
                raise ActionError("Confirm local processing for each marked recording in cases.json.")
            if not audio and screen_input("", [name]) and row.get("capture_consent") is not True:
                raise ActionError("Confirm permission for each marked screen capture in cases.json.")
        if len(rows) != len(contents) or {r[field] for r in rows} != set(contents):
            raise ValueError
    except ActionError:
        raise
    except (ValueError, KeyError, TypeError):
        raise ActionError("Attach 5 to 15 different examples and identify each by its exact filename in cases.json.") from None
    return files


@contextmanager
def temporary_samples(root, check, files, stop):
    if files is None:
        yield None
        return
    root.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix="marked-", dir=root) as folder:
        for file in selected(check, files):
            if stop():
                raise InterruptedError
            with (Path(folder) / file["name"]).open("xb") as out:
                out.write(base64.b64decode(file["b64"], validate=True))
        if checks.why_not(check, folder):
            raise ActionError("Check your marked examples. Expected " + checks.OWNER_SAMPLES[check] + ". Nothing downloaded.")
        yield Path(folder)
