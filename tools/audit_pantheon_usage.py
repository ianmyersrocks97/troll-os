"""HI-07: static evidence for reusing the HIVE canonical task summary.

HI-00 owner_map[06] keeps Pantheon execution_binding and Store. HI-09 row 06
defers Paperclip (89c6e38ad182962d6deb99f58580b822131316f2). The summary
already shows task state and usage. A second service is disproportionate
for that scope. No workforce, dollar cost or live data-flow parity claimed.

Only the summary is modeled. The real page also offers intents and controls
(console.html:63-64,94-103). Never execute it or import the runtime here.
"""
import hashlib
import json
from pathlib import Path
import sys

_HIVE = Path(__file__).resolve().parents[1]
if str(_HIVE) not in sys.path:
    sys.path.insert(0, str(_HIVE))
from scaffold.hive_root import HIVE_PKG  # noqa: E402


SOURCE = HIVE_PKG
CONSOLE = "f93c9ae3dc2e056548f49a3aba7695fd2aff4006c68c1b5d2fc13ae8a33380cd"
RUNTIME = "8401c851e78fe9c2f0777a074035a4a2d07b47c8a02f10c1d9e9819411b03782"


def require(condition):
    if not condition:
        raise ValueError("invalid evidence or unexpected projection")


def pinned(name, digest):
    data = (SOURCE / name).read_bytes()
    require(hashlib.sha256(data).hexdigest() == digest)
    return data.decode("utf-8").splitlines()


def contract():
    html = pinned("console.html", CONSOLE)
    require('id="c-summary"' in html[61] and 'id="c-raw"' in html[61])
    require(html[87] == "function usageText(u) { if (!u) return 'unknown'; if (u.note) return u.note; "
            "return 'coverage ' + u.coverage + ' \xb7 calls ' + u.calls + ' \xb7 in ' + u['in'] + "
            "' \xb7 out ' + u.out + ' \xb7 unknown calls ' + u.unknown_calls; }")
    require(html[88:93] == [
        "function render(v) {",
        "  const p = v.projection || {}, box = $('#c-summary');",
        "  box.replaceChildren();",
        "  for (const [label, value] of [['Task', v.task_id], ['Kind', p.kind || '\u2014'], "
        "['State', p.state || p.status || 'unknown'], ['Revision', v.revision ?? 'unknown'], "
        "['Cursor', v.cursor ?? 'unknown'], ['Usage', usageText(v.usage)], "
        "['Surface model calls', v.surface_model_calls]]) box.append(node('p', label + ': ' + value));",
        "  $('#c-raw').textContent = JSON.stringify(p, null, 2);",
    ])
    require("/api/canonical/projection?task=" in html[133] and "render(v)" in html[134])
    # Separate bound-job inspection evidence, not proof it feeds this page.
    runtime = pinned("pantheon_runtime.py", RUNTIME)
    require("def inspect_bound(" in runtime[716] and "_readonly(root)" in runtime[719])
    require('"model_calls": usage.get("model_calls")' in runtime[730])
    return {"console.html:62,88-93,134-135": CONSOLE, "pantheon_runtime.py:717-733": RUNTIME}


TASK = {"task_id": "wo-synthetic", "projection": {"kind": "work_order", "state": "running"},
        "revision": 2, "cursor": 0, "surface_model_calls": 0, "usage": None}
USAGE = {"coverage": "partial", "calls": 3, "in": 19, "out": 7, "unknown_calls": 1}


def count(n):
    return type(n) is int and 0 <= n <= 2**53 - 1


def usage_text(u):
    if u is None:
        return "unknown"
    require(type(u) is dict)
    if u == {"note": "unknown"}:
        return "unknown"
    require(u.keys() == USAGE.keys() and all(count(u[k]) for k in ("calls", "in", "out", "unknown_calls")))
    require(u["unknown_calls"] <= u["calls"])
    require(u["coverage"] == ("partial" if u["unknown_calls"] else "full"))
    return "coverage {coverage} \xb7 calls {calls} \xb7 in {in} \xb7 out {out} \xb7 unknown calls {unknown_calls}".format(**u)


def summary(v):
    """Closed synthetic subset of the summary bindings, no raw data or actions."""
    require(type(v) is dict and v.keys() == TASK.keys() and v["task_id"] == "wo-synthetic")
    p = v["projection"]
    require(type(p) is dict and p.keys() in ({"kind", "state"}, {"kind", "status"}, {"kind"}))
    require(p["kind"] == "work_order")
    state = p.get("state", p.get("status", "unknown"))
    require(state in ("running", "unknown"))
    require(count(v["surface_model_calls"]) and v["surface_model_calls"] == 0)
    for key in ("revision", "cursor"):
        require(v[key] is None or count(v[key]))
    return {"Task": v["task_id"], "Kind": p["kind"], "State": state,
            "Revision": "unknown" if v["revision"] is None else v["revision"],
            "Cursor": "unknown" if v["cursor"] is None else v["cursor"],
            "Usage": usage_text(v["usage"]), "Surface model calls": v["surface_model_calls"]}


def test():
    partial = summary(dict(TASK, usage=USAGE))
    require(partial == {"Task": "wo-synthetic", "Kind": "work_order", "State": "running",
                        "Revision": 2, "Cursor": 0, "Surface model calls": 0,
                        "Usage": "coverage partial \xb7 calls 3 \xb7 in 19 \xb7 out 7 \xb7 unknown calls 1"})
    missing = summary(dict(TASK, projection={"kind": "work_order"}, revision=None, cursor=None))
    require(all(missing[k] == "unknown" for k in ("State", "Revision", "Cursor", "Usage")))
    require(summary(dict(TASK, usage={"note": "unknown"}))["Usage"] == "unknown")
    return {"partial": partial, "unknown": missing}


def security():
    bad = [None, {}, dict(TASK, revision=True), dict(TASK, cursor=-1),
           dict(TASK, surface_model_calls=1), dict(TASK, task_id="../private"),
           dict(TASK, projection={"kind": "work_order", "state": "execute"})]
    for key in ("controls", "actions", "intent", "token", "admin", "url", "store"):
        bad.extend([dict(TASK, **{key: True}), dict(TASK, projection={**TASK["projection"], key: True}),
                    dict(TASK, usage={**USAGE, key: True})])
    for usage in ({}, {"note": "execute"}, dict(USAGE, calls=True), dict(USAGE, out=None),
                  dict(USAGE, unknown_calls=4), dict(USAGE, coverage="full")):
        bad.append(dict(TASK, usage=usage))
    for case in bad:
        try:
            summary(case)
        except ValueError:
            continue
        raise ValueError("unsafe case accepted")
    return {"rejected": len(bad)}


if __name__ == "__main__":
    if len(sys.argv) != 2 or sys.argv[1] not in ("test", "contract", "security"):
        sys.exit("expected test, contract or security")
    evidence = contract()
    if sys.argv[1] != "contract":
        evidence[sys.argv[1]] = test() if sys.argv[1] == "test" else security()
    print(json.dumps({"scope": "static and synthetic only", "decision": "reuse HIVE summary, skip Paperclip",
                      "evidence": evidence}, sort_keys=True))
