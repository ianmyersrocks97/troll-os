"""Exercise HIVE adapters offline on fresh, isolated inputs. No catalog or score edits.

The default run covers the whole master catalog. Examples are not user requests,
production credentials, physical-device receipts or model quality benchmarks.
"""
from __future__ import annotations

import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import platform
import sys
import tempfile
import time
import traceback

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scaffold.capabilities import catalog_files
from scaffold.adapters_factory.catalog_registry import (CATALOG_CSV_PATH, CATALOG_BINDINGS,
                                                       load_catalog_rows, resolve_callable)
from scaffold.capabilities.core import Blocked
from scaffold.capabilities.execution import execute, deliver
from scaffold.capabilities.operations import MISSING_PACKS, OPERATIONS

HANDSFREE_LEVEL = "H1"
DATA_CLASS_MAX = "P0"


def one(row, parent, debug=False):
    key = row["id"]
    item = {k: row[k] for k in ("id", "capability", "family", "level", "minimum_proof")}
    item.update(status="NOT_RUN", binding=False, scope=None)
    tool = OPERATIONS.get(key)
    if not tool:
        return dict(item, reason="No installed operation.")
    item.update(scope=tool.scope, limits=tool.limits)
    then = time.monotonic()
    try:
        ref = CATALOG_BINDINGS[key]["callable_ref"]
        if resolve_callable(ref) is not tool.run:
            raise ValueError("The approved operation and registry binding differ.")
        item["binding"] = True
        with tempfile.TemporaryDirectory(dir=parent, prefix=key + "-", suffix="-") as folder:
            dest = Path(folder)
            root = dest / "job"
            root.mkdir()
            data = tool.example(root)
            receipt = execute(tool, data, root)
            item["verified_files"] = len(receipt["files"])
            item["result_bytes"] = sum(v["bytes"] for v in receipt["files"].values())
            output = deliver(receipt, root, dest)
            with output.open("rb") as handle:
                item["sha256"] = hashlib.file_digest(handle, "sha256").hexdigest()
            item["delivered_bytes"] = output.stat().st_size
            item["format"] = output.suffix
            # A single example never certifies the complete master row.
            item["status"] = "BOUNDED"
    except Blocked as e:
        item.update(status="BLOCKED", reason=str(e)[:360])
    except Exception as e:
        item.update(status="FAIL", reason=f"{type(e).__name__}: {str(e)[:220]}")
        if debug:
            traceback.print_exc()
    item["elapsed_s"] = round(time.monotonic() - then, 3)
    return item


def selection(value):
    if value == "all":
        return set(range(1, catalog_files.size() + 1))
    out = set()
    for spec in value.split(","):
        lo, _, hi = spec.partition("-")
        first, last = int(lo), int(hi or lo)
        if not 1 <= first <= last <= catalog_files.size():
            raise argparse.ArgumentTypeError(f"Select rows 1–{catalog_files.size()}.")
        out.update(range(first, last + 1))
    return out


def run():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rows", type=selection, default="all", help="For example 1-40,161 or all")
    parser.add_argument("--out", type=Path, required=True, help="Report path, outside the HIVE state directory.")
    parser.add_argument("--accept-bounded", action="store_true",
                        help="Accept checked examples within their limits. Blocked and failing rows still exit nonzero.")
    parser.add_argument("--debug", action="store_true", help="Include exceptions in the local log.")
    args = parser.parse_args()
    rows = load_catalog_rows()
    if {r["id"] for r in rows} != {f"HIVE-{n:03d}" for n in range(1, len(rows) + 1)}:
        parser.error("Expected unique, gapless master capability IDs.")
    args.out.parent.mkdir(parents=True, exist_ok=True)
    events = []
    report = dict(source=hashlib.sha256(CATALOG_CSV_PATH.read_bytes()).hexdigest(),
                  runtime=platform.system(), python=platform.python_version(),
                  master=len(rows), selected=len(args.rows), installed=len(OPERATIONS),
                  unavailable_packs=dict(MISSING_PACKS), checks=events,
                  proof="Local output checks on isolated examples. BOUNDED verifies only the stated scope.")
    started = time.monotonic()
    with tempfile.TemporaryDirectory(prefix="hive-prove-", suffix="-") as scratch:
        for row in rows:
            if int(row["id"].split("-")[1]) not in args.rows:
                continue
            item = one(row, scratch, args.debug)
            events.append(item)
            print(item["id"], item["status"], item.get("reason", item.get("delivered_bytes", "")), flush=True)
            if len(events) % 10 == 0 or len(events) == len(args.rows):
                report["elapsed_s"] = round(time.monotonic()-started, 2)
                report["counts"] = dict(Counter(e["status"] for e in events))
                report["bindings"] = sum(e["binding"] for e in events)
                temp = args.out.with_suffix(".incomplete")
                temp.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
                temp.replace(args.out)
    print(report["counts"], flush=True)
    return outcome(report["counts"], args.accept_bounded)


def outcome(counts, accept_bounded=False):
    if not counts or counts.get("FAIL") or counts.get("NOT_RUN"):
        return 1
    if counts.get("BLOCKED"):
        return 2
    if counts.get("BOUNDED") and not accept_bounded:
        return 3
    return 0


if __name__ == "__main__":
    raise SystemExit(run())
