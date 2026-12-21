#!/usr/bin/env python3
"""Summarise gateway telemetry JSONL; exit 1 on silent swaps / sticky fallback / billed refusals."""
from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path

ALERT_CATEGORIES = {"model_mismatch", "sticky_fallback"}
MAX_LINE_BYTES = 1024 * 1024


def summarize(lines) -> dict:
    findings: Counter = Counter()
    swaps: Counter = Counter()
    total = invalid = 0
    for line in lines:
        line = line.strip()
        if not line:
            continue
        if len(line) > MAX_LINE_BYTES:
            invalid += 1
            continue
        try:
            rec = json.loads(line)
        except json.JSONDecodeError:
            invalid += 1
            continue
        if not isinstance(rec, dict):
            invalid += 1
            continue
        total += 1
        cats = rec.get("sovereign.findings") or []
        if isinstance(cats, list):
            findings.update(str(c) for c in cats)
        req, resp = rec.get("gen_ai.request.model"), rec.get("gen_ai.response.model")
        if isinstance(cats, list) and "model_mismatch" in cats:
            swaps[f"{req} -> {resp}"] += 1
    alerts = sorted(c for c in findings if c in ALERT_CATEGORIES or c.startswith("billed_prestream_"))
    return {"records": total, "invalid_lines": invalid, "findings": dict(findings),
            "model_swaps": dict(swaps), "alerts": alerts}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("telemetry", type=Path, help="path to logs/telemetry.jsonl")
    args = parser.parse_args(argv)
    if not args.telemetry.is_file():
        print(f"telemetry file not found: {args.telemetry}", file=sys.stderr)
        return 2
    with args.telemetry.open(encoding="utf-8", errors="replace") as fh:
        summary = summarize(fh)
    print(json.dumps(summary, indent=2))
    return 1 if summary["alerts"] else 0


if __name__ == "__main__":
    sys.exit(main())
