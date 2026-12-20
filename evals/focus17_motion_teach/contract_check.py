"""Focus 17 contract validator (Rev 3; r3 I22 adds named request helpers). Reference, provided in Wave 0; owned by
the VERIFY lane once copied to evals/focus17_motion_teach/contract_check.py. Implements the type grammar in
focus17-contract.json "_format".

    python -I -B f17_contract_check.py focus17-contract.json   -> validates every example; exit 0 on success
"""
from __future__ import annotations

import json
import math
import re
import sys
from typing import Any


class ContractError(AssertionError):
    pass


def validate(x: Any, t: Any, types: dict[str, Any], path: str = "$") -> None:
    """Raise ContractError unless x matches type t. Objects are closed unless "open": true."""
    def fail(msg: str) -> None:
        raise ContractError(f"{path}: {msg}")

    if isinstance(t, str):
        checks = {"str": lambda: isinstance(x, str), "int": lambda: type(x) is int,
                  "num": lambda: type(x) in (int, float) and math.isfinite(x), "bool": lambda: type(x) is bool,
                  "null": lambda: x is None, "any": lambda: True}
        if t not in checks:
            fail(f"unknown scalar {t!r}")
        if not checks[t]():
            fail(f"{x!r} is not {t}")
        return
    if "ref" in t:
        return validate(x, types[t["ref"]], types, path)
    if "const" in t:
        c = t["const"]
        same = (x is c) if (type(c) is bool or type(x) is bool) else (type(x) in (int, float, str) and type(c) in (int, float, str)
                                                                         and isinstance(x, str) == isinstance(c, str) and x == c)
        if not same:
            fail(f"{x!r} != const {c!r}")
        return
    if "enum" in t:
        if type(x) is bool or x not in t["enum"]:
            fail(f"{x!r} not in {t['enum']}")
        return
    if "nullable" in t:
        return None if x is None else validate(x, t["nullable"], types, path)
    if "list" in t:
        if not isinstance(x, list):
            fail("not a list")
        if not t.get("min", 0) <= len(x) <= t.get("max", 10 ** 9):
            fail(f"length {len(x)} outside [{t.get('min', 0)}, {t.get('max', 'inf')}]")
        for i, e in enumerate(x):
            validate(e, t["list"], types, f"{path}[{i}]")
        return
    if "tuple" in t:
        if not isinstance(x, list) or len(x) != len(t["tuple"]):
            fail("not a tuple of the right length")
        for i, (e, tt) in enumerate(zip(x, t["tuple"])):
            validate(e, tt, types, f"{path}[{i}]")
        return
    if "map" in t:
        if not isinstance(x, dict):
            fail("not a map")
        for k, e in x.items():
            validate(e, t["map"], types, f"{path}.{k}")
        return
    if "tagged" in t:
        tag = x.get(t["tagged"]) if isinstance(x, dict) else None
        if tag not in t["variants"]:
            fail(f"unknown {t['tagged']} {tag!r}")
        return validate(x, t["variants"][tag], types, path)
    if "obj" in t:
        if not isinstance(x, dict):
            fail("not an object")
        missing = set(t["obj"]) - set(t.get("optional", [])) - set(x)
        if missing:
            fail(f"missing keys {sorted(missing)}")
        if not t.get("open"):
            extra = set(x) - set(t["obj"])
            if extra:
                fail(f"invented keys {sorted(extra)}")
        for k, tt in t["obj"].items():
            if k in x:
                validate(x[k], tt, types, f"{path}.{k}")
        return
    fail(f"unknown type form {t!r}")


def validate_response(contract: dict[str, Any], route: str, status: int, body: Any) -> None:
    spec = contract["routes"][route]
    if status == 200:
        if spec["ok"] is None:
            raise ContractError(f"{route}: 200 is never allowed")
        return validate(body, spec["ok"], contract["types"], route)
    if status not in spec["errors"] and status not in contract["transport_errors"]:
        raise ContractError(f"{route}: status {status} not in {spec['errors']} + transport {contract['transport_errors']}")
    validate(body, contract["types"]["Error"], contract["types"], f"{route}#{status}")


def validate_request(contract: dict[str, Any], route: str, ex: dict[str, Any]) -> None:
    """The example's request side must be executable: body against 'body', path/query against their specs."""
    spec, types = contract["routes"][route], contract["types"]
    if "request" in ex and "request_from" in ex:
        raise ContractError(f"{route}/{ex['name']}: both request and request_from")
    if "request_from" in ex:
        helper = (contract.get("request_helpers") or {}).get(ex["request_from"])
        if not isinstance(helper, dict) or helper.get("route") != route:
            raise ContractError(f"{route}/{ex['name']}: request_from does not name a helper for this route")
    if spec.get("body") is None:
        if "request" in ex or "request_from" in ex:
            raise ContractError(f"{route}/{ex['name']}: request on a route without a body")
    elif "request" in ex:
        if ex.get("status", 200) == 400:  # a negative fixture: any JSON object, valid or not
            if not isinstance(ex["request"], dict):
                raise ContractError(f"{route}/{ex['name']}: request must be an object")
        else:
            validate(ex["request"], spec["body"], types, f"{route}/{ex['name']}.request")
    elif not ex.get("request_from"):
        raise ContractError(f"{route}/{ex['name']}: no request")
    params = re.findall(r"{([a-z_]+)}", route)
    if params or "path" in ex:
        if sorted(ex.get("path", {})) != sorted(params):
            raise ContractError(f"{route}/{ex['name']}: path params {sorted(ex.get('path', {}))} != {params}")
        for k in params:
            validate(ex["path"][k], spec["path"][k], types, f"{route}/{ex['name']}.path.{k}")
    if spec.get("query") or "query" in ex:
        validate(ex.get("query"), {"obj": spec.get("query") or {}}, types, f"{route}/{ex['name']}.query")


EXAMPLE_KEYS = {"name", "status", "request", "request_from", "path", "query", "response", "note", "illustrative"}
HELPER_KEYS = {"route", "source", "recipe", "encoding"}


def check_contract(contract: dict[str, Any]) -> int:
    n = 0
    clients = [s["client"] for s in contract["routes"].values()]
    if len(clients) != len(set(clients)):
        raise ContractError("duplicate client method names")
    for route, spec in contract["routes"].items():
        if not spec.get("examples"):
            raise ContractError(f"{route}: no examples")
        if spec.get("body") is not None and type(spec.get("max_body_bytes")) is not int:
            raise ContractError(f"{route}: body route without max_body_bytes")
        for ex in spec["examples"]:
            if set(ex) - EXAMPLE_KEYS:
                raise ContractError(f"{route}/{ex.get('name')}: unknown example keys {sorted(set(ex) - EXAMPLE_KEYS)}")
            validate_request(contract, route, ex)
            validate_response(contract, route, ex.get("status", 200), ex["response"])
            n += 1
    used = {ex["request_from"] for spec in contract["routes"].values() for ex in spec["examples"] if "request_from" in ex}
    helpers = contract.get("request_helpers") or {}
    for name, h in helpers.items():
        if set(h) != HELPER_KEYS or h["route"] not in contract["routes"] or name not in used:
            raise ContractError(f"request_helpers.{name}: keys {sorted(HELPER_KEYS)}, a known route and one use required")
    for f in contract["examples_wire"]["hand_file"]["frames"]:
        validate(f, contract["types"]["HandFrame"], contract["types"], "wire.hand")
    for f in contract["examples_wire"]["pose_file"]["frames"]:
        validate(f, contract["types"]["PoseFrame"], contract["types"], "wire.pose")
    return n


if __name__ == "__main__":
    c = json.loads(open(sys.argv[1], encoding="utf-8").read())
    print(f"{check_contract(c)} examples valid across {len(c['routes'])} routes")
