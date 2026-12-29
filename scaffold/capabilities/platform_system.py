"""Read-only workstation summaries, offline policy checks, and local recovery drills."""
from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import time
from collections import Counter
from pathlib import Path

from . import platform_wsl
from .buildkit import offline_env
from .core import Blocked, confined
from .media_base import digest, items, number, source, target, text
from .platform_base import (approved, archive, assets, check_archive, label, labels, pack, put,
                            read, report, sample_files, stamp, system_metrics, tag)
from .process_lease import captured

HANDSFREE_LEVEL = "H1"
DATA_CLASS_MAX = "P0"

SPECS = {
    221: (("check system usage", "monitor cpu and memory"), "Read-only CPU and memory samples. GPU metrics appear only from an explicitly supplied timestamped capture."),
    222: (("review installed software", "plan a software update"), "Checks declared pins against the local Python distribution inventory and drafts rollback entries. No installation."),
    223: (("configure startup applications", "prepare a startup profile"), "Reversible startup profile plan with dependency order, no host or service changes."),
    224: (("read system events", "filter event logs"), "Authorized, exported event metadata with explicit time zones. No raw personal log messages."),
    225: (("prepare a scheduled task", "reconcile scheduled runs"), "Offline due-time reconciliation for approved job names. No background service or host schedule is created."),
    226: (("check local permissions", "review account access"), "Evaluate a supplied workspace role matrix. No real account changes."),
    227: (("test a firewall policy", "check firewall rules"), "Default-deny policy evaluator for abstract service labels only. Never contacts hosts or modifies firewall rules."),
    228: (("diagnose connectivity", "review dns failures"), "Classifies exported resolver and service health observations. Does not probe a network."),
    229: (("prepare a trusted file transfer", "stage files for a peer"), "Local package and integrity check bound to an owner-approved peer reference. Nothing leaves the job."),
    230: (("summarize network usage", "summarize flow counters"), "Aggregate exported byte counts only. No traffic capture, payloads or host identifiers."),
    231: (("run an isolated runtime check", "verify python isolation"), "A fixed, short interpreter health check with isolated mode and a fresh working directory. No VM or untrusted code."),
    232: (("check the hexgenie linux environment", "check the wsl filesystem boundary"), platform_wsl.LIMITS),
    233: (("review file safety", "compare file scan evidence"), "Compares selected local files to an owner-supplied digest denylist. Not an antivirus verdict."),
    234: (("test a local secret vault", "verify encrypted secret lifecycle"), "Ephemeral encrypted secret lifecycle drill. Never opens an OS vault or accepts user credentials."),
    235: (("check declared service exposure", "review service inventory"), "Compares synthetic service labels with a policy. No host enumeration, network inspection or scanning."),
    236: (("diagnose repeated crashes", "group crash reports"), "Groups authorized event codes by component and reports recurrence without claiming a cause."),
    237: (("check configuration compliance", "evaluate a baseline"), "Compares non-secret local setting flags against an explicit baseline. No remediation."),
    238: (("build an incident timeline", "align event logs"), "Orders authorized metadata by corrected UTC timestamps and reports gaps, never raw payloads."),
    239: (("run a restore drill", "test my backup"), "Local verified archive and isolated restore rehearsal. No production recovery guarantee."),
    240: (("prepare an incident response", "plan incident containment"), "Evidence-based local containment and rollback draft. No real systems are modified."),
}


def _usage(data, root):
    psutil = system_metrics()
    count = number(data.get("samples", 2), 1, 6, integer=True)
    samples = []
    for _ in range(count):
        percent = psutil.cpu_percent(interval=.025)
        memory = psutil.virtual_memory()
        samples.append({"time_ns": time.time_ns(), "cpu_percent": percent, "ram_total": memory.total,
                        "ram_available": memory.available, "ram_pressure": memory.percent})
    gpu = []
    if "gpu_capture" in data:
        for row in items(read(root, data["gpu_capture"]), hi=200):
            gpu.append({"time": stamp(row["time"]).isoformat(), "percent": number(row.get("percent"), 0, 100)})
    return report(root, {"host_samples": samples, "gpu_capture": gpu, "gpu_polled": False})


def _packages(data, root):
    from importlib.metadata import PackageNotFoundError, version
    from packaging.version import Version
    rows = []
    for name, pin in items(data.get("pins"), hi=24):
        module = label(name)
        requested = str(Version(text(pin, 32)))
        try:
            installed = version(module)
        except PackageNotFoundError:
            installed = None
        rows.append({"distribution": module, "installed": installed, "pin": requested,
                     "matches": installed is not None and Version(installed) == Version(requested),
                     "rollback_version": installed})
    return report(root, {"plan": rows, "changed": False})


def _startup(data, root):
    from graphlib import CycleError, TopologicalSorter
    known = labels(data.get("available"))
    previous = labels(data.get("enabled"), lo=0)
    desired = labels(data.get("desired"), lo=0)
    if not set(previous + desired) <= set(known):
        raise ValueError("A startup profile cannot add undeclared services.")
    dependencies = data.get("requires", {})
    if not isinstance(dependencies, dict):
        raise ValueError("List dependencies by approved service name.")
    graph = {name: labels(dependencies.get(name, []), lo=0) for name in desired}
    if any(set(prerequisites) - set(desired) for prerequisites in graph.values()):
        raise ValueError("A required startup dependency is disabled.")
    try:
        order = list(TopologicalSorter(graph).static_order())
    except CycleError as exc:
        raise ValueError("The startup list has a dependency cycle.") from exc
    return report(root, {"enable_order": order, "disable": sorted(set(previous)-set(desired)), "rollback": previous, "applied": False})


def _events(n, data, root):
    approved(data)
    from datetime import timedelta
    raw = read(root, data.get("events"))
    events = []
    shifts = data.get("offset_seconds", {})
    for index, row in enumerate(items(raw, hi=2000)):
        component = label(row.get("component"))
        when = stamp(row.get("time")) + timedelta(seconds=number(shifts.get(component, 0), -86400, 86400))
        severity = row.get("severity")
        if severity not in ("info", "warning", "error", "critical"):
            raise ValueError("Unknown event severity.")
        events.append({"utc": when.isoformat(), "source_row": index, "component": component,
                       "code": label(row.get("code")), "severity": severity})
    events.sort(key=lambda event: (stamp(event["utc"]), event["source_row"]))
    summary = {"source": digest(confined(root, data["events"])), "count": len(events)}
    if n == 224:
        start, end = stamp(data.get("after")), stamp(data.get("before"))
        if start >= end:
            raise ValueError("Choose an increasing time window.")
        summary["events"] = [row for row in events if start <= stamp(row["utc"]) < end]
    if n == 236:
        failures = Counter((r["component"], r["code"]) for r in events if r["severity"] in ("error", "critical"))
        summary["recurring"] = [{"component": a, "code": b, "occurrences": k} for (a,b),k in failures.most_common() if k >= 2]
        summary["cause"] = "undetermined"
    if n == 238:
        threshold = number(data.get("gap_seconds", 300), 1, 86400)
        summary["events"] = events
        summary["gaps"] = [{"after_row": a["source_row"], "seconds": (stamp(b["utc"])-stamp(a["utc"])).total_seconds()}
                           for a,b in zip(events, events[1:]) if (stamp(b["utc"])-stamp(a["utc"])).total_seconds() > threshold]
    if n == 240:
        severe = {e["component"] for e in events if e["severity"] == "critical"}
        owned = set(labels(data.get("owned_components")))
        summary["needs_review"] = sorted(severe-owned)
        summary["draft"] = [{"component": c, "before": "snapshot current policy", "proposal": "pause new work",
                              "rollback": "restore reviewed policy after clearance"} for c in sorted(severe & owned)]
        summary["actions_applied"] = 0
    return report(root, summary)


def _calendar(data, root):
    now = stamp(data.get("as_of"))
    completed = set(labels(data.get("completed"), lo=0))
    cancelled = set(labels(data.get("cancelled"), lo=0))
    known = {}
    for row in items(data.get("schedule"), hi=256):
        key = label(row.get("id"))
        due = stamp(row.get("at"))
        if key in known and known[key]["utc"] != due.isoformat():
            raise ValueError("One scheduling key has conflicting due times.")
        state = "cancelled" if key in cancelled else "complete" if key in completed else "due" if due <= now else "pending"
        known[key] = {"id": key, "utc": due.isoformat(), "state": state}
    return report(root, {"entries": sorted(known.values(), key=lambda r: r["utc"]), "started": 0})


def _policy(n, data, root):
    if n == 226:
        roles = {label(k): set(labels(v, lo=0)) for k,v in data.get("roles").items()}
        accounts = {label(k): label(v) for k,v in data.get("accounts").items()}
        decisions = []
        for req in items(data.get("requests"), hi=256):
            account, permission = [label(x) for x in items(req, 2, 2)]
            decisions.append(permission in roles.get(accounts.get(account), set()))
        return report(root, {"allowed": decisions, "changes": 0})
    if n == 227:
        rules = set()
        for row in items(data.get("allow"), lo=0, hi=64):
            channel, service = items(row, 2, 2)
            if channel not in ("app", "local", "guest"):
                raise ValueError("Use an abstract traffic class.")
            rules.add((channel, label(service)))
        checks = [(label(a), label(b)) in rules for a,b in items(data.get("cases"), hi=64)]
        return report(root, {"allowed": checks, "applied": False})
    if n == 228:
        statuses = []
        for row in items(data.get("observations"), hi=64):
            link, resolved, reachable = [row.get(k) for k in ("link", "resolved", "reachable")]
            if any(type(value) is not bool for value in (link, resolved, reachable)):
                raise ValueError("Provide boolean link, resolution and connection results.")
            statuses.append("link unavailable" if not link else "name unresolved" if not resolved else
                            "service unavailable" if not reachable else "reachable in supplied sample")
        return report(root, {"observations": statuses, "probes": 0})
    if n == 235:
        if data.get("fixture") is not True or set(data)-{"fixture","approved","declared"}:
            raise Blocked("Only the synthetic service-label compliance fixture is available. No network discovery is performed.")
        valid = {"demo-calendar", "demo-viewer", "demo-renderer", "demo-notes"}
        approved_set = set(labels(data.get("approved"),lo=0))
        declared = set(labels(data.get("declared"),lo=0))
        if not (approved_set|declared)<=valid:
            raise ValueError("Use only the built-in, non-networked service labels.")
        return report(root, {"policy_exceptions": sorted(declared-approved_set), "connections": 0})
    if n == 237:
        expected,observed = data.get("baseline"), data.get("observed")
        if not isinstance(expected,dict) or not expected or not isinstance(observed,dict):
            raise ValueError("Provide a non-empty baseline and a configuration snapshot.")
        if not all(type(v) is bool for m in (expected,observed) for v in m.values()):
            raise ValueError("Only boolean configuration flags are permitted.")
        return report(root, {"mismatches": sorted(label(k) for k,v in expected.items() if observed.get(k) is not v), "applied": False})
    raise ValueError("Unknown policy.")


def _transfer(data, root):
    approved(data)
    peer = label(data.get("peer"))
    if peer not in labels(data.get("trusted")):
        raise Blocked("Destination alias is outside this offline transfer plan.")
    if data.get("stage_only") is not True:
        raise Blocked("A trusted peer channel and transfer grant are required to send files.")
    entries = assets(root, data.get("files"))
    files = []
    copied = []
    for i, (name, path, checksum) in enumerate(entries):
        out = target(root, f"transfer-{i+1}{path.suffix.lower()}")
        with out.open("xb") as stream:
            stream.write(path.read_bytes())
        if digest(out) != checksum:
            raise ValueError("Staged file did not match the original.")
        files.append(out.name)
        copied.append({"source": name, "file": out.name, "sha256": checksum})
    return report(root, {"peer_alias": peer, "delivered": False, "entries": copied}, *files)


def _flows(data, root):
    approved(data)
    totals = Counter()
    for row in items(read(root, data.get("capture")), hi=5000):
        if set(row)!={"kind","direction","bytes"} or row["kind"] not in ("stream","datagram") or row["direction"] not in ("in","out"):
            raise ValueError("Only abstract, payload-free traffic counters are accepted.")
        totals[row["kind"]+"_"+row["direction"]] += number(row["bytes"],0,10**12,integer=True)
    return report(root, {"bytes": dict(totals), "total": sum(totals.values()), "identifiers_stored": False})


def _linux_boundary(root):
    """Read only the coordinator's own process and mount flags, never host or user files."""
    from .app_webkit import _confined
    if sys.platform != "linux":
        raise Blocked("Run this check on Linux. To check just the interpreter, say 'Check Python isolation'.")
    try:
        return {"coordinator_confined": _confined(),
                "root_mount_read_only": bool(os.statvfs("/").f_flag & os.ST_RDONLY),
                "job_mount_read_only": bool(os.statvfs(root).f_flag & os.ST_RDONLY)}
    except InterruptedError:
        raise
    except OSError:
        raise Blocked("The Linux process or mount flags could not be read.") from None


def _isolated(data, root):
    linux = data == {"check":"linux-isolation"}
    if not linux and data != {"check":"isolated-python"}:
        raise ValueError("Only the built-in interpreter self-test may be run.")
    boundary = _linux_boundary(root) if linux else None
    if linux and boundary["coordinator_confined"] is not True:
        raise Blocked("Isolation check failed. The Linux coordinator is not confined.")
    code = ("import sys,json,os; print(json.dumps({'isolated':sys.flags.isolated,'no_site':sys.flags.no_site,"
            "'safe_imports': '' not in sys.path,'empty_working_dir':not os.listdir('.'),'version':list(sys.version_info[:3])}))")
    with tempfile.TemporaryDirectory(dir=root,prefix=".probe-") as folder:
        try:
            proc = captured([sys.executable,"-I","-S","-B","-c",code],folder,offline_env(folder),12,
                            max_mib=256,max_processes=4)
        except InterruptedError:
            raise
        except (subprocess.TimeoutExpired,OSError) as exc:
            raise Blocked("The isolated Python self-test was unavailable.") from exc
        if proc.returncode:
            raise Blocked("The isolated Python self-test did not start.")
        profile = json.loads(proc.stdout)
    if linux:
        profile["linux"] = boundary
    return report(root, profile)


def _file_evidence(data,root):
    approved(data)
    blocked = items(data.get("denied_digests"),hi=2000)
    if not all(isinstance(v,str) and re.fullmatch("[a-f0-9]{64}",v) for v in blocked):
        raise ValueError("Only SHA-256 digest references are permitted in this check.")
    denied = set(blocked)
    rows = [{"file":name,"digest":checksum,"listed":checksum in denied} for name,_,checksum in assets(root,data.get("files"))]
    return report(root, {"checks":rows,"scope":"digest comparison only","malware_verdict":None})


def _vault_drill(data,root):
    import secrets
    from cryptography.fernet import Fernet
    if set(data)!={"scope","fixture"} or data.get("fixture") is not True:
        raise Blocked("Use the isolated lifecycle test. No external credential vault is available.")
    scope = label(data["scope"])
    key = Fernet.generate_key()
    # A fresh in-memory secret. No user-supplied credentials, keys or plaintext are serialized.
    secret = secrets.token_bytes(32)
    vault = {scope:Fernet(key).encrypt(secret)}
    def get(name):
        if name not in vault:
            raise PermissionError("No matching active entry.")
        return Fernet(key).decrypt(vault[name])
    matched = get(scope)==secret
    del vault[scope]
    try:
        get(scope)
    except PermissionError:
        return report(root, {"scope":scope,"value_roundtrip":matched,"revoked":True,"persisted":False})
    raise RuntimeError("The ephemeral entry was still available.")


def run(n,data,root):
    if n == 221:
        return _usage(data,root)
    if n == 222:
        return _packages(data,root)
    if n == 223:
        return _startup(data,root)
    if n in (224,236,238,240):
        return _events(n,data,root)
    if n == 225:
        return _calendar(data,root)
    if n in (226,227,228,235,237):
        return _policy(n,data,root)
    if n == 229:
        return _transfer(data,root)
    if n == 230:
        return _flows(data,root)
    if n == 231:
        return _isolated(data,root)
    if n == 232:
        return platform_wsl.run(data,root)
    if n == 233:
        return _file_evidence(data,root)
    if n == 234:
        return _vault_drill(data,root)
    if n == 239:
        return archive(n,data,root)
    raise ValueError("Unknown workstation operation.")



def verify(n, data, body, files, root):
    if n == 221:
        psutil = system_metrics()
        rows=body["host_samples"]
        capacity=psutil.virtual_memory().total
        capture=read(root,data["gpu_capture"]) if "gpu_capture" in data else []
        gpu=[{"time":stamp(row["time"]).isoformat(),"percent":row["percent"]} for row in capture]
        return (not files and body["gpu_polled"] is False and body["gpu_capture"]==gpu
                and len(rows)==data.get("samples",2) and all(0<=r["cpu_percent"]<=100 and r["ram_total"]==capacity
                and 0<=r["ram_available"]<=capacity and 0<=r["ram_pressure"]<=100 for r in rows)
                and all(a["time_ns"]<b["time_ns"] for a,b in zip(rows,rows[1:])))
    if n == 222:
        from importlib.metadata import version, PackageNotFoundError
        if body["changed"] or len(body["plan"])!=len(data["pins"]):
            return False
        for item,(name,requested) in zip(body["plan"],data["pins"]):
            try:
                actual=version(name)
            except PackageNotFoundError:
                actual=None
            if item["installed"]!=actual or item["rollback_version"]!=actual:
                return False
        return True
    if n == 223:
        order=body["enable_order"]
        return (not body["applied"] and body["rollback"]==data["enabled"] and set(order)==set(data["desired"]) and
                all(order.index(dep)<order.index(name) for name in order for dep in data["requires"].get(name,[])))
    if n in (224,236,238,240):
        raw=read(root,data["events"])
        if len(raw)!=body["count"] or body["source"]!=digest(confined(root,data["events"])):
            return False
        if n==224:
            return (all(stamp(data["after"])<=stamp(r["utc"])<stamp(data["before"]) for r in body["events"]) and
                    ("reference_codes" not in data or [r["code"] for r in body["events"]]==data["reference_codes"]))
        if n==236:
            counts=Counter((r["component"],r["code"]) for r in raw if r["severity"] in ("error","critical"))
            return body["cause"]=="undetermined" and {(r["component"],r["code"]):r["occurrences"] for r in body["recurring"]}=={k:v for k,v in counts.items() if v>=2}
        if n==238:
            times=[stamp(e["utc"]).timestamp() for e in body["events"]]
            return (times==sorted(times) and len(times)==len(raw) and
                    all(abs(times[i]-stamp(raw[e["source_row"]]["time"]).timestamp()-data.get("offset_seconds",{}).get(e["component"],0))<.001 for i,e in enumerate(body["events"]))
                    and [r["seconds"] for r in body["gaps"]]==[b-a for a,b in zip(times,times[1:]) if b-a>data.get("gap_seconds",300)])
        return (body["actions_applied"]==0 and {r["component"] for r in body["draft"]}==
                {r["component"] for r in raw if r["severity"]=="critical" and r["component"] in data["owned_components"]})
    if n==225:
        states={r["id"]:r["state"] for r in body["entries"]}
        return (len(states)==len(body["entries"]) and body["started"]==0 and set(states)=={r["id"] for r in data["schedule"]}
                and all(states[r["id"]]==("cancelled" if r["id"] in data["cancelled"] else "complete" if r["id"] in data["completed"]
                                          else "due" if stamp(r["at"])<=stamp(data["as_of"]) else "pending") for r in data["schedule"]))
    if n==226:
        return body["changes"]==0 and body["allowed"]==[kind in data["roles"].get(data["accounts"].get(who),[]) for who,kind in data["requests"]]
    if n==227:
        return not body["applied"] and body["allowed"]==[row in data["allow"] for row in data["cases"]]
    if n==228:
        return (not body["probes"] and len(body["observations"])==len(data["observations"])
                and body["observations"]==data.get("reference",body["observations"]))
    if n==229:
        return (not body["delivered"] and body["peer_alias"]==data["peer"] in data["trusted"] and len(files)==len(data["files"])
                and all(digest(confined(root,a))==digest(confined(root,b)) for a,b in zip(files,data["files"])))
    if n==230:
        records=read(root,data["capture"])
        return (body["total"]==sum(row["bytes"] for row in records)==sum(body["bytes"].values())
                and not body["identifiers_stored"] and set(body["bytes"])<={"stream_in","stream_out","datagram_in","datagram_out"})
    if n==231:
        if data not in ({"check":"isolated-python"}, {"check":"linux-isolation"}) or files:
            return False
        expected = {"isolated":1, "no_site":1, "safe_imports":True, "empty_working_dir":True,
                    "version":list(sys.version_info[:3])}
        if data["check"] == "linux-isolation":
            expected["linux"] = _linux_boundary(root)
            if expected["linux"]["coordinator_confined"] is not True:
                return False
        return tag(body) == tag(expected)
    if n==232:
        return platform_wsl.verify(data,body,files)
    if n==233:
        return (body["malware_verdict"] is None and len(body["checks"])==len(data["files"]) and all(
                row["listed"]==(digest(confined(root,name)) in data["denied_digests"]) for row,name in zip(body["checks"],data["files"])))
    if n==234:
        return body=={"scope":data["scope"],"value_roundtrip":True,"revoked":True,"persisted":False}
    if n==235:
        return body["connections"]==0 and body["policy_exceptions"]==sorted(set(data["declared"])-set(data["approved"]))
    if n==237:
        return not body["applied"] and body["mismatches"]==sorted(k for k,v in data["baseline"].items() if data["observed"].get(k)!=v)
    if n==239:
        return check_archive(n,data,body,files,root)
    return False


def example(n, root):
    if n in (224,236,238,240):
        rows=[{"time":"2026-01-02T10:09:00Z","component":"viewer","code":"Closed","severity":"error"},
              {"time":"2026-01-02T02:00:00-08:00","component":"viewer","code":"Ready","severity":"info"},
              {"time":"2026-01-02T10:00:45Z","component":"viewer","code":"Closed","severity":"critical"},
              {"time":"2026-01-02T10:00:48Z","component":"editor","code":"Slow","severity":"warning"}]
        args={"events":put(root,"events.json",rows),"authorized":True}
        args.update({224:{"after":"2026-01-02T10:00:15Z","before":"2026-01-02T10:01:00Z","reference_codes":["Closed","Slow"]},
                     236:{},238:{"offset_seconds":{"editor":-8},"gap_seconds":120},240:{"owned_components":["viewer"]}}[n])
        return args
    if n in (229,233,239):
        names=sample_files(root)
        args={"files":names,"authorized":True}
        if n==229:
            args.update(stage_only=True,peer="demo-desk",trusted=["demo-desk"])
        if n==233:
            args.update(denied_digests=[digest(confined(root,names[1]))])
        return args
    if n==222:
        from importlib.metadata import version
        return {"pins":[["numpy",version("numpy")],["pillow","0.1"]]}
    if n==230:
        counts=[{"kind":"stream","direction":"out","bytes":80},{"kind":"datagram","direction":"in","bytes":120}]
        return {"capture":put(root,"counters.json",counts),"authorized":True}
    return {
        221:{"samples":2},
        223:{"available":["shell","calendar","viewer"],"enabled":["viewer"],"desired":["calendar","shell"],"requires":{"calendar":["shell"]}},
        225:{"schedule":[{"id":name,"at":"2026-01-01T08:00:00Z"} for name in ("batch","batch","clean","report")],
             "as_of":"2026-01-02T08:00:00Z","completed":["report"],"cancelled":["clean"]},
        226:{"roles":{"editor":["read","save"],"visitor":["read"]},"accounts":{"demo":"editor","guest":"visitor"},
             "requests":[["demo","save"],["guest","save"],["unknown","read"]]},
        227:{"allow":[["app","editor"]],"cases":[["guest","editor"],["app","editor"]]},
        228:{"observations":[{"link":True,"resolved":False,"reachable":False},{"link":True,"resolved":True,"reachable":False}],
             "reference":["name unresolved","service unavailable"]},
        231:{"check":"isolated-python"},
        232:dict(platform_wsl.REQUEST),
        234:{"scope":"demo-local","fixture":True},
        235:{"fixture":True,"declared":["demo-calendar","demo-viewer"],"approved":["demo-viewer"]},
        237:{"baseline":{"offline":True,"autostart":False},"observed":{"offline":True,"autostart":True}},
    }[n]


TOOLS = pack(SPECS,run,example,verify)
