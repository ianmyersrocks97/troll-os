"""HX-NEXT. Bounded sandbox driver, extending HIVE Store + DBOS. No live activation.

One writer per sandbox. Store owns the queue, leases, usage reservations and evidence.
DBOS owns replay within a single attempt. CLI exports are disposable views only.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess as sp
import sys
import time
import urllib.request
import uuid

import psutil

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE.parent / "durable"))
import executor_bridge
import local_query as query
import receipt_effect

if os.getenv("HIVE_EXECUTOR_SRC"):
    raise PermissionError("use the pinned default executor only")
BRIDGE = executor_bridge.load()
from hive.storage import Store, _start_token
from hive.usage_ledger import UsageLedger

POLICY = ROOT / "scaffold/config/continuation.json"
PARENT = Path("D:/Plans/hexGenieOS")
BASE = "bf4461ab92dba0c39206bcded7e9bd9a1d3c5085"
INPUTS = ["evals/hive_sql/sqlcheck.py", "scaffold/config/litellm.config.yaml",
          "scaffold/gateway/hive_wincred.py", "scaffold/durable/hive_pipeline.py",
          "scaffold/durable/executor_dependencies.json", "scaffold/durable/executor_bridge.py",
          "scaffold/durable/executor_boundary.py", "scaffold/durable/receipt_effect.py", "requirements.lock"]
LOCAL = INPUTS + ["scaffold/runner/continuation.py", "scaffold/durable/local_query.py",
                  "scaffold/config/continuation.json"]
RESERVE = 8192   # Full resident context, including output. Never count cached input twice.
LIMIT = 3
REVIEWERS = (("claude", "anthropic"), ("grok", "xai"))
SHA = query.digest


def binding(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def policy(cap=None):
    if hashlib.sha256(POLICY.read_bytes().replace(b"\r\n", b"\n")).hexdigest() != "4510a352dfe3b16da0413fbbc0f960713efc4c1aed1bd078522f93802111fd64":
        raise PermissionError("policy changed")
    p = json.loads(POLICY.read_bytes())
    if cap is not None:
        if type(cap) is not int or cap < 0:
            raise ValueError("invalid cap")
        p["max_total_tokens"] = cap
    return p


def git(*args, repo=PARENT):
    return sp.check_output(["git", "--no-optional-locks", "-C", repo, *args],
                           timeout=15, text=True).strip()


def base():
    head = git("rev-parse", "HEAD")
    if git("branch", "--show-current") != "plan/owner-20261212":
        raise PermissionError("unexpected parent")
    return {"head": head, "scope": binding(git("ls-tree", "-r", head, "--", *INPUTS)),
            "parent_files": binding({k: SHA(PARENT / k) for k in INPUTS}),
            "local": binding({k: SHA(ROOT / k) for k in LOCAL})}


def resources():
    gpu = sp.check_output(["C:/Windows/System32/nvidia-smi.exe",
                           "--query-gpu=memory.free,memory.used,utilization.gpu",
                           "--format=csv,noheader,nounits"], timeout=8, text=True)
    free, used, busy = map(int, gpu.splitlines()[0].split(","))
    models = json.loads(sp.check_output(["C:/Users/ianmy/.lmstudio/bin/lms.exe", "ps", "--json"],
                                        timeout=10))
    resident = (len(models) == 1 and models[0]["identifier"] == "openai/gpt-oss-20b" and
                models[0]["contextLength"] == RESERVE and models[0]["status"] == "idle")
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), query.NoRedirect())
    with opener.open("http://127.0.0.1:4000/health/liveliness", timeout=4) as resp:
        ready = resp.status == 200
    mem = psutil.virtual_memory()
    return dict(ram_free=mem.available, ram_used=mem.used, disk=shutil.disk_usage(ROOT).free,
                cpu=psutil.cpu_percent(interval=.2), vram_free=free, vram_used=used,
                gpu=busy, incumbent=resident, service=ready)


def ready(r):
    # Already loaded, no second model. Do not displace resident memory.
    return (r["ram_free"] >= 2**31 and r["disk"] >= 2**30 and r["cpu"] < 85 and
            r["vram_free"] >= 128 and r["gpu"] < 30 and r["incumbent"] and r["service"])


def select_reviewer(author, available, tried):
    for name, family in REVIEWERS[:1 + policy()["max_alternates"]]:
        if family != author and name not in tried and name in available:
            return name
    return None


def independent(review, expected, author, trusted):
    # 'trusted' is provided by the coordinator from a completed subscription run,
    # never by a candidate or a file in its patch.
    name = review.get("reviewer")
    return bool(name in trusted and dict(REVIEWERS).get(name) not in (None, author) and
                review.get("status") == "PASS" and review.get("binding") == expected and
                binding(review) == trusted[name])


def review_gate(store, name, author, expected, available, trusted):
    """Persist a deferred gate. A changed patch starts a new review cycle."""
    key = "hx/review/" + name
    old = store.get(key, {})
    current = json.loads(json.dumps(old)) if old.get("binding") == expected else {"binding": expected, "tried": []}
    if current.get("status") == "PASS" and independent(current["review"], expected, author, trusted):
        return current
    if current.get("status") == "FAIL":
        return current
    current.pop("review", None)
    current["status"] = "BLOCKED"
    while len(current["tried"]) <= policy()["max_alternates"]:
        who = select_reviewer(author, available, current["tried"])
        if who is None:
            break
        current["tried"].append(who)
        try:
            reply = available[who]()
        except (TimeoutError, ConnectionError):
            store.set(key, current)
            continue
        if reply.get("reviewer") == who and independent(reply, expected, author, trusted):
            current.update(review=reply, status="PASS")
        else:
            current["status"] = "FAIL"
        break
    if current != old:
        store.record_evidence(name, "review_gate", current)
        store.set(key, current)
    return current


def usage(rec):
    u = rec["usage"]
    if not all(u.get(k) is None or (type(u[k]) is int and u[k] >= 0)
               for k in ("total_tokens", "input_tokens", "output_tokens",
                         "cached_input_tokens", "reasoning_output_tokens")):
        raise ValueError("bad usage")
    i, o = u.get("input_tokens"), u.get("output_tokens")
    t = u.get("total_tokens")
    if i is not None and o is not None:
        if t is not None and t != i + o:
            raise ValueError("inconsistent total")
        t = i + o
        if (u.get("cached_input_tokens") or 0) > i or (u.get("reasoning_output_tokens") or 0) > o:
            raise ValueError("invalid usage subset")
    if t is not None and t > RESERVE:
        raise ValueError("exceeded context")
    return t


def run_worker(wid, report):
    dest = query.safe_work(wid)
    dest.mkdir(parents=True, exist_ok=True)
    temp = dest / "tmp"
    temp.mkdir(exist_ok=True)
    env = {k: os.environ[k] for k in ("SystemRoot", "SYSTEMROOT", "windir", "COMSPEC",
                                      "SystemDrive", "PATHEXT", "NUMBER_OF_PROCESSORS") if k in os.environ}
    env.update(HOME=str(dest), USERPROFILE=str(dest), TEMP=str(temp), TMP=str(temp),
               PATH=os.pathsep.join([str(Path(sys.executable).parent), r"C:\Windows\System32"]),
               DBOS_DISABLE_TELEMETRY="true", NO_PROXY="127.0.0.1,localhost",
               OTEL_SDK_DISABLED="true", DO_NOT_TRACK="1")
    with (dest / "worker.log").open("ab") as log:
        p = sp.run([sys.executable, "-IB", query.__file__, wid, report], env=env,
                   cwd=dest, stdout=log, stderr=sp.STDOUT, timeout=175)
    return p.returncode


class Driver:
    def __init__(self, root, cap=None):
        self.root = Path(root)
        if self.root.resolve() != self.root:
            raise PermissionError("linked store")
        self.s = Store(self.root)
        self.lock = UsageLedger(self.root / "usage.jsonl", {})
        with self.lock.locked():
            stored = self.s.get("hx/policy")
            if stored is None:
                stored = policy(cap)
                self.s.set("hx/policy", stored)
                self.s.record_evidence("HX-NEXT-04", "amendment", stored)
            if stored != policy(stored["max_total_tokens"]) or (cap is not None and policy(cap) != stored):
                raise PermissionError("policy mismatch")
            self.p = stored

    def add(self, name, report, deps=()):
        if not re.fullmatch("[a-z0-9-]{1,32}", name) or report not in query.REPORTS:
            raise PermissionError("unsupported job")
        spec = dict(kind="bulk-query", name=name, report=report, dependencies=list(deps),
                    paid_usd=0, target="sandbox", base=base(), policy=binding(self.p))
        if spec["base"]["scope"] != binding(git("ls-tree", "-r", BASE, "--", *INPUTS)):
            raise PermissionError("baseline must be revalidated")
        jid = self.s.enqueue_once("hx/" + name, spec)
        old = self.s.get_job(jid)["spec"]
        if any(old[k] != spec[k] for k in spec if k != "base"):
            raise ValueError("idempotency key conflict")
        return jid

    def checkpoint(self, job, **updates):
        jid = job["id"]
        live = self.s.get_job(jid)
        if (live["owner"], live["generation"]) != (job["owner"], job["generation"]):
            raise PermissionError("lost lease")
        m = self.meta(job)
        m.update(updates)
        self.s.set("hx/" + jid, m)
        self.s.record_evidence(jid, "checkpoint", m)
        return m

    def meta(self, job):
        return self.s.get("hx/" + job["id"], dict(attempt=0, next_eligible=0, lease=None, history=[]))

    def debit(self):
        return sum(entry["debit"] for j in self.s.jobs() for entry in self.meta(j)["history"])

    def renew(self, j, prior, context_used=0):
        # Every call starts a fresh context and keeps cumulative usage in history.
        previous = self.meta(j).get("context", {})
        packet = {"report": j["spec"]["report"], "name": j["spec"]["name"],
                  "parent": j["spec"]["base"]["head"], "last_attempt": len(prior),
                  "resume": "reconcile receipt then DBOS", "policy": self.p["revision"]}
        count = previous.get("number", 0) + 1
        if len(json.dumps(packet).encode()) + query.MAX_OUTPUT > RESERVE:
            raise ValueError("oversized handoff")
        self.checkpoint(j, context={"number": count, "summary": packet, "previous_used": context_used,
                                   "allowance": RESERVE, "lifetime_debit": self.debit()})
        return packet

    def transition(self, job, state):
        self.s.transition(job["id"], state, owner=job["owner"], generation=job["generation"])

    def finish(self, job, status, detail):
        self.s.finish(job["id"], status, detail, job["owner"], job["generation"])

    def compatible(self, job):
        saved = job["spec"]["base"]
        current = base()
        if any(saved[k] != current[k] for k in ("local", "parent_files", "scope")):
            return False
        if saved["head"] != current["head"]:
            self.s.record_evidence(job["id"], "unrelated_parent_revalidated", current)
        return True

    def dependencies(self, job):
        for name in job["spec"]["dependencies"]:
            jid = self.s.get("enqueue:hx/" + name)
            if not jid:
                return False
            dep = self.s.get_job(jid)
            if dep["state"] != "PROMOTED" or not self.intact(dep):
                return False
        return True

    def intact(self, job):
        try:
            result = job["result"]
            path = query.safe_work(result["wid"])
            rp = path / "receipts" / (path.name + ".json")
            return (self.compatible(job) and SHA(rp) == result["review"]["result"] and
                    query.review(path, job["spec"]["report"], json.loads(rp.read_bytes())) == result["review"])
        except (ValueError, OSError, KeyError, TypeError):
            return False

    def authorize(self, job):
        x = job["spec"]
        if (x["kind"] != "bulk-query" or x["target"] != "sandbox" or x["paid_usd"] != 0 or
                x["report"] not in query.REPORTS or x["policy"] != binding(self.p) or
                not re.fullmatch("[a-z0-9-]{1,32}", x["name"]) or self.s.get("hx/policy") != self.p or
                SHA(ROOT / "scaffold/config/litellm.config.yaml") !=
                "5d5c24e5fec0395af696ce75e212bf461fd6f35c7667d296fa7d9509e9a64583"):
            raise PermissionError("unauthorized task")

    def drive(self, j, sample):
        m, spec = self.meta(j), j["spec"]
        self.authorize(j)
        if not self.compatible(j):
            return self.finish(j, "BLOCKED", {"reason": "STALE"})
        prior = m["history"]
        packet = self.renew(j, prior, m.get("context_used", 0))
        if prior and prior[-1].get("pending"):
            # A dead writer's reservation survives. Reconcile the same receipt before dispatch.
            entry = prior[-1]
            path = query.safe_work(entry["wid"])
            if not (path / "receipts" / (path.name + ".json")).exists() and (path / "effects.log").exists():
                steps = (path / "effects.log").read_text().splitlines()
                if any(" execute " in l for l in steps):
                    return self.finish(j, "BLOCKED", {"reason": "unreconciled model effect", "wid": path.name})
        else:
            cap = self.p["max_total_tokens"]
            if cap is not None and self.debit() + RESERVE > cap:
                return self.finish(j, "BLOCKED", {"reason": "finite cap"})
            n = len(prior) + 1
            if n > LIMIT:
                return self.finish(j, "BLOCKED", {"reason": "retry limit"})
            entry = dict(wid=f"HX-LAB-{spec['name']}-{n}", attempt=n, start=time.time(),
                         debit=RESERVE, pending=True, resources=sample, model=query.MODEL,
                         input_bytes=len(query.packet(spec["report"]).encode()))
            prior.append(entry)
        wid = entry["wid"]
        if wid != f"HX-LAB-{spec['name']}-{len(prior)}":
            raise ValueError("invalid reservation")
        self.checkpoint(j, attempt=len(prior), history=prior, lease={"owner": j["owner"], "token": _start_token(os.getpid()),
                        "pid": os.getpid(), "generation": j["generation"], "expires": time.time()+210})
        path = query.safe_work(wid)
        receipt = path / "receipts" / (wid + ".json")
        if not receipt.exists():
            if entry.get("issued") and (path / "worker.log").exists():
                return self.finish(j, "BLOCKED", {"reason": "interrupted worker requires reconciliation"})
            if self.root != query.STATE:
                raise PermissionError("live worker disabled outside sandbox")
            entry.update(issued=True, issued_at=time.time())
            self.checkpoint(j, history=prior)
            try:
                entry["exit"] = run_worker(wid, packet["report"])
            except (ConnectionError, TimeoutError, sp.TimeoutExpired):
                # Never re-issue an interrupted model invocation. Safe pre-launch failure only.
                if not (path / "effects.log").exists() and not (path / "worker.log").exists():
                    entry.update(pending=False, debit=0, dispatched=False)
                    self.checkpoint(j, history=prior)
                raise
        if not entry.get("issued"):
            raise ValueError("foreign receipt")
        self.transition(j, "VERIFYING")
        ok, reason, rec = receipt_effect.validate_file(receipt, wid)
        if not ok:
            raise ValueError("missing or malformed receipt")
        entry.update(usage=rec["usage"], elapsed=time.time()-entry["start"], sha256=SHA(receipt),
                     evidence=str(receipt), source="LiteLLM response")
        total = usage(rec)
        entry["debit"] = total if total is not None else RESERVE
        self.checkpoint(j, history=prior, context_used=entry["debit"])
        self.transition(j, "REVIEWING")
        # Bulk lane uses the independent deterministic Inspect scorer. No BUILD promotion here.
        review = query.review(path, spec["report"], rec)
        if entry["sha256"] != review["result"]:
            raise ValueError("changed receipt")
        boundary = json.loads((path / "executor" / wid / "state.json").read_bytes())
        if (boundary["bridge_mode"] != "executor-functions" or
                SHA(path / "executor" / wid / "best/receipt.json") != entry["sha256"] or
                review["result"] != entry["sha256"] or entry.get("exit", 0) != 0):
            raise ValueError("executor mismatch")
        self.authorize(j)
        if self.meta(j)["lease"]["expires"] <= time.time():
            return self.finish(j, "BLOCKED", {"reason": "lease expired during verification"})
        if not self.compatible(j) or not self.dependencies(j):
            return self.finish(j, "BLOCKED", {"reason": "STALE"})
        result = dict(wid=wid, review=review, scope="sandbox only", base=spec["base"])
        self.finish(j, "PROMOTED", result)

    def wake(self):
        with self.lock.locked():
            recovered = self.s.recover()
            count = 0
            for job in self.s.jobs():
                m = self.meta(job)
                if m["lease"] and job["state"] in ("PROMOTED", "BLOCKED", "RETRY_READY"):
                    for e in m["history"]:
                        e["pending"] = False
                    self.checkpoint(job, lease=None, history=m["history"])
                if job["state"] in ("RUNNING", "VERIFYING", "REVIEWING") and m["lease"] and m["lease"]["expires"] <= time.time():
                    # Shared cross-process lock proves the old writer no longer owns this queue.
                    self.transition(job, "RETRY_READY")
                    job = self.s.get_job(job["id"])
                state = job["state"]
                if state == "RETRY_READY" and self.meta(job)["next_eligible"] <= time.time():
                    self.s.transition(job["id"], "QUEUED")
                elif state != "QUEUED":
                    continue
                if not self.dependencies(job):
                    continue
                try:
                    sample = resources()
                except (OSError, sp.SubprocessError, ValueError, KeyError):
                    sample = None
                if not sample or not ready(sample):
                    if m.get("deferred") != "resources":
                        self.checkpoint(job, deferred="resources")
                    continue
                if m.get("deferred"):
                    self.checkpoint(job, deferred=None)
                j = self.s.claim(str(uuid.uuid4()), job["id"])
                if not j:
                    continue
                count += 1
                try:
                    self.drive(j, sample)
                except Exception as exc:
                    m = self.meta(j)
                    transient = isinstance(exc, (TimeoutError, ConnectionError, sp.TimeoutExpired))
                    # Ambiguous effects are never retried automatically.
                    if transient and m["attempt"] < LIMIT and not any(e["pending"] for e in m["history"]):
                        self.checkpoint(j, next_eligible=time.time()+2**(1+m["attempt"]))
                        state = "RETRY_READY"
                    else:
                        state = "BLOCKED"
                    reason = str(exc)[:100] if type(exc) in (ValueError, PermissionError) else type(exc).__name__
                    self.finish(j, state, {"reason": reason})
                finally:
                    job = self.s.get_job(j["id"])
                    if job["state"] in ("PROMOTED", "BLOCKED", "RETRY_READY"):
                        m = self.meta(job)
                        for e in m["history"]:
                            e["pending"] = False
                        self.checkpoint(job, lease=None, history=m["history"])
                now = time.time()
                if now >= self.s.get("hx/checkpoint_due", 0):
                    self.s.record_evidence("HX-NEXT-04", "interval", {"time": now, "debit": self.debit()})
                    self.s.set("hx/checkpoint_due", now + self.p["checkpoint_seconds"])
            return {"claims": count, "reclaimed": recovered}

    def export(self):
        rows = []
        for j in self.s.jobs():
            state = j["state"]
            if state == "PROMOTED" and (not self.intact(j) or not self.dependencies(j)):
                state = "STALE"
            rows.append(dict(id=j["id"], spec=j["spec"], status=state, result=j["result"], **self.meta(j)))
        return {"policy": self.p, "jobs": rows, "tokens_reserved_or_charged": self.debit()}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("command", choices=["start", "resume", "status"])
    ap.add_argument("--batch", default="proof", help="stable intake id, never reuse for changed specifications")
    ap.add_argument("--finite", type=int, help="initial cap, immutable after first start")
    a = ap.parse_args()
    if query.STATE.resolve() != query.STATE:
        raise PermissionError("linked root")
    d = Driver(query.STATE, a.finite)
    try:
        if a.command == "start":
            for report in query.REPORTS:
                d.add(a.batch + "-" + report, report)
        if a.command != "status":
            print(json.dumps(d.wake()))
        summary = d.export()
        print(json.dumps(summary, indent=2))
        selected = [j for j in summary["jobs"] if j["spec"]["name"].startswith(a.batch + "-")]
        return 0 if selected and all(j["status"] == "PROMOTED" for j in selected) else 2
    finally:
        d.s.close()


if __name__ == "__main__":
    raise SystemExit(main())
