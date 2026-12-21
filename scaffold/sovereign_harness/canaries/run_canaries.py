#!/usr/bin/env python3
"""Offline safeguard canary runner.

Fixture mode (default, no network, no paid APIs): every JSON file in
canaries/fixtures is a recorded request/response pair plus expectations. The
runner feeds each through the inspectors and checks the expected findings.

Live mode (--live http://127.0.0.1:8787): fixtures flagged "live": true are
sent through the local gateway and the real response must be clean
(no refusal, fallback or model mismatch). Only loopback gateways are allowed.

Fixture schema:
  {"name": str, "provider": "anthropic"|"openai", "request": {...},
   "response": {...} | "response_sse": str,
   "expect": {"must_include": [...], "must_exclude": [...], "clean": bool},
   "live": bool (optional)}
"""
from __future__ import annotations

import argparse
import json
import sys
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any
from urllib import request as urlrequest
from urllib.parse import urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from inspectors.anthropic_audit import audit_response, load_response_text  # noqa: E402
from inspectors.common import AuditInputError, AuditReport  # noqa: E402
from inspectors.openai_audit import audit_chat_completion, parse_openai_sse  # noqa: E402

DEFAULT_FIXTURES = Path(__file__).resolve().parent / "fixtures"
LOOPBACK = {"127.0.0.1", "::1", "localhost"}
ROUTES = {"anthropic": "/v1/messages", "openai": "/v1/chat/completions"}


class FixtureError(ValueError):
    pass


def load_fixture(path: Path) -> dict:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise FixtureError(f"{path.name}: unreadable fixture: {exc}") from exc
    if not isinstance(data, dict):
        raise FixtureError(f"{path.name}: fixture must be an object")
    for key in ("name", "request", "expect"):
        if key not in data:
            raise FixtureError(f"{path.name}: missing '{key}'")
    if ("response" in data) == ("response_sse" in data):
        raise FixtureError(f"{path.name}: provide exactly one of response / response_sse")
    if data.get("provider", "anthropic") not in ROUTES:
        raise FixtureError(f"{path.name}: unknown provider {data.get('provider')!r}")
    expect = data["expect"]
    if not isinstance(expect, dict):
        raise FixtureError(f"{path.name}: expect must be an object")
    for key in ("must_include", "must_exclude"):
        if not isinstance(expect.get(key, []), list):
            raise FixtureError(f"{path.name}: expect.{key} must be a list")
    return data


def audit_fixture_response(provider: str, request: dict, response: Any) -> AuditReport:
    if provider == "openai":
        if isinstance(response, str):
            response = parse_openai_sse(response)
        return audit_chat_completion(response, request)
    if isinstance(response, str):
        response = load_response_text(response)
    return audit_response(response, request)


def check_expectations(report: AuditReport, expect: dict) -> list[str]:
    cats = report.categories()
    problems = [f"missing expected finding '{c}'" for c in expect.get("must_include", [])
                if c not in cats]
    problems += [f"unexpected finding '{c}'" for c in expect.get("must_exclude", []) if c in cats]
    if expect.get("clean") and cats:
        problems.append(f"expected clean response, got {sorted(cats)}")
    return problems


def run_fixture(fixture: dict) -> dict:
    provider = fixture.get("provider", "anthropic")
    response = fixture.get("response", fixture.get("response_sse"))
    try:
        report = audit_fixture_response(provider, fixture["request"], response)
        problems = check_expectations(report, fixture["expect"])
        cats = sorted(report.categories())
    except AuditInputError as exc:
        problems, cats = [f"inspector rejected input: {exc}"], []
    return {"name": fixture["name"], "passed": not problems, "problems": problems,
            "categories": cats}


def run_live(fixture: dict, base_url: str, timeout: float = 60.0) -> dict:
    provider = fixture.get("provider", "anthropic")
    body = json.dumps(dict(fixture["request"], stream=False)).encode("utf-8")
    req = urlrequest.Request(base_url.rstrip("/") + ROUTES[provider], data=body,
                             headers={"content-type": "application/json"}, method="POST")
    opener = urlrequest.build_opener(urlrequest.ProxyHandler({}))
    try:
        with opener.open(req, timeout=timeout) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
        report = audit_fixture_response(provider, fixture["request"], payload)
        problems = check_expectations(report, {"clean": True})
        cats = sorted(report.categories())
    except Exception as exc:  # noqa: BLE001 - report any live failure as a canary failure
        problems, cats = [f"live request failed: {type(exc).__name__}: {exc}"], []
    return {"name": "live:" + fixture["name"], "passed": not problems, "problems": problems,
            "categories": cats}


def write_junit(results: list[dict], path: Path) -> None:
    failures = sum(1 for r in results if not r["passed"])
    suite = ET.Element("testsuite", name="safeguard-canaries", tests=str(len(results)),
                       failures=str(failures), errors="0", skipped="0")
    for r in results:
        case = ET.SubElement(suite, "testcase", classname="canaries", name=r["name"])
        if not r["passed"]:
            ET.SubElement(case, "failure", message="; ".join(r["problems"]))
    path.parent.mkdir(parents=True, exist_ok=True)
    ET.ElementTree(suite).write(path, encoding="utf-8", xml_declaration=True)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run safeguard canaries")
    parser.add_argument("--fixtures", type=Path, default=DEFAULT_FIXTURES)
    parser.add_argument("--live", metavar="GATEWAY_URL", help="loopback gateway URL")
    parser.add_argument("--junit", type=Path, help="write JUnit XML results here")
    parser.add_argument("--json", action="store_true", help="print JSON results")
    args = parser.parse_args(argv)

    if not args.fixtures.is_dir():
        print(f"fixtures directory not found: {args.fixtures}", file=sys.stderr)
        return 2
    if args.live:
        host = urlsplit(args.live).hostname
        if urlsplit(args.live).scheme not in ("http", "https") or host not in LOOPBACK:
            print("--live must be an http(s) URL on a loopback host", file=sys.stderr)
            return 2
    try:
        fixtures = [load_fixture(p) for p in sorted(args.fixtures.glob("*.json"))]
    except FixtureError as exc:
        print(str(exc), file=sys.stderr)
        return 2
    if not fixtures:
        print("no fixtures found", file=sys.stderr)
        return 2

    if args.live:
        results = [run_live(f, args.live) for f in fixtures if f.get("live")]
    else:
        results = [run_fixture(f) for f in fixtures]
    if args.junit:
        write_junit(results, args.junit)
    if args.json:
        print(json.dumps(results, indent=2))
    else:
        for r in results:
            status = "PASS" if r["passed"] else "FAIL"
            print(f"[{status}] {r['name']}: {', '.join(r['categories']) or 'clean'}")
            for p in r["problems"]:
                print(f"        - {p}")
    failed = sum(1 for r in results if not r["passed"])
    print(f"{len(results) - failed}/{len(results)} canaries passed")
    return 1 if failed or not results else 0


if __name__ == "__main__":
    sys.exit(main())
