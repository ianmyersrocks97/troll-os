"""Typed, compute-only Pantheon Notes. Run with the pinned Windows Python -IB."""
from contextlib import redirect_stdout
import json
from pathlib import Path
import re
import sys

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from ops.typed_genie import host, proof

QUESTION = "Using only these local notes, what changed between the two versions? Cite each change and save an editable summary."
FOLLOW_UP = "Make those my checklist."
PAIRS = ("harbor", "orchard")
CHANGES = ("C1", "C2", "C3")
CONTROL = ("hold", "resume", "cancel", "withdraw")
STATES = {
    "QUEUED": "Ready. Run this job or restart.",
    "CLAIMED": "Work started. Restart after the active worker exits.",
    "STAGED": "Waiting for verification. Restart to reconcile.",
    "HELD": "Paused. Resume before running.",
    "PARKED": "Stopped after repeated failures. Review the dependency before continuing.",
    "CANCELLED": "Cancelled. Output is closed.",
    "WITHDRAWN": "Permission withdrawn. Output is closed.",
    "ACCEPTED": "Verified. Open by job ID.",
}
HELP = f"""Genie / Pantheon Notes
Local synthetic examples only. No model, paid service or internet.
A comparison saves Markdown, static HTML, PDF and a receipt on this PC.

  compare harbor                 Compare Harbor and show the cited changes
  compare orchard                Try a second pair of notes
  ask harbor "{QUESTION}"
  checklist JOB C1 C3            Save two chosen changes as a checklist
  checklist JOB C2 C3 "{FOLLOW_UP}"
  cite JOB C1 before             Show one exact source line, or choose after
  open JOB                       Recheck a saved result by its job ID
  status                         List local jobs and verify accepted reports

  queue compare harbor           Save work for later
  queue checklist JOB C1 C2      Queue a checklist
  run JOB                        Process one job
  restart                        Recover pending jobs and verify saved work
  hold JOB                       Pause work
  resume JOB                     Return paused work to the queue
  cancel JOB --confirm           Permanently cancel unfinished work
  withdraw JOB --confirm         Permanently revoke this job and dependent checklists

Replace JOB with an ID printed by Genie. Use --json first for structured output.
Copy report.md before editing. Editing the verified original closes verified access.
Withdrawal removes unchanged generated files and keeps edits and audit records.
"""


def parse(args):
    """Closed verb grammar. Never treat commands, user text or paths as tools."""
    def valid(ok):
        host.require(ok, "syntax")
    valid(0 < len(args) <= 8 and all(type(x) is str and 0 < len(x) <= 150 and x.isascii()
                                       and x.isprintable() for x in args))
    queued = args[0] == "queue"
    if queued:
        args = args[1:]
        valid(args and args[0] in ("compare", "ask", "checklist"))
    verb, *rest = args
    if verb in ("status", "restart"):
        valid(not rest)
    elif verb in ("ask", "compare"):
        valid(len(rest) == (2 if verb == "ask" else 1) and rest[0] in PAIRS)
        valid(verb == "compare" or rest[1] == QUESTION)
        verb, rest = "ask", [rest[0], QUESTION]
    else:
        valid(rest and re.fullmatch(host.JOB, rest[0]))
        if verb == "checklist":
            valid(len(rest) in (3, 4) and rest[1] in CHANGES and rest[2] in CHANGES and rest[1] != rest[2])
            valid(len(rest) == 3 or rest[3] == FOLLOW_UP)
            rest = rest[:3] + [FOLLOW_UP]
        elif verb == "cite":
            valid(len(rest) == 3 and rest[1] in CHANGES and rest[2] in ("before", "after"))
        elif verb in ("cancel", "withdraw"):
            valid(rest[1:] == ["--confirm"])
            rest = rest[:1]
        else:
            valid(verb in ("run", "open", "hold", "resume") and len(rest) == 1)
    return verb, rest, queued


def status(owner, job):
    rec = owner.record(job)
    state = rec["state"]
    host.require(state in STATES)
    row = dict(job=job, state=state, recipe=rec["spec"]["recipe"], attempts=rec["attempt"],
               next=STATES[state], verified=False)
    if state in ("CLAIMED", "STAGED") and rec.get("error") == "interrupted (75)":
        row["next"] = "Resources were busy. Check available CPU, memory and disk before restarting."
    if state == "ACCEPTED":
        checked = proof.audit(owner, job)
        row.update(verified=True, receipt_sha256=checked["proof"]["receipt_sha256"])
    return row


def execute(args, profile="notes"):
    verb, params, queued = parse(args)
    if verb == "status" and not (host.WORK / profile).exists():
        host.require(not host.stopped(host.WORK / profile), "STOP")
        return {"jobs": []}
    owner = host.connect(profile, create=verb == "ask")
    from scaffold.runner import genie_notes as notes
    host.require((QUESTION, FOLLOW_UP) == (notes.QUESTION, notes.REQUEST), "scope changed")
    if verb in ("status", "restart"):
        jobs = []
        for job in owner.journey.ids():
            host.require(re.fullmatch(host.JOB, job))
            try:
                if verb == "restart":
                    rec = owner.record(job)
                    if rec["spec"]["selected"] and rec["state"] in ("QUEUED", "CLAIMED", "STAGED"):
                        proof.audit(owner, owner.journey.parent(rec["spec"]["pair"]), parent=True)
                    owner.run(job)
                jobs.append(status(owner, job))
            except Exception:
                host.require(not host.stopped(owner.home), "STOP")
                jobs.append(dict(job=job, state="UNAVAILABLE", recipe="closed", verified=False,
                                 next="Check files, permissions and the original version before reopening."))
        return {"jobs": jobs}
    if verb in ("ask", "checklist"):
        if verb == "checklist":
            parent = proof.audit(owner, params[0], parent=True)
            host.require(parent["recipe"] == "compare", "comparison required")
        ack = owner.command(verb, *params)
        job = ack["job"]
        if not queued:
            owner.run(job)
        row = (proof.audit(owner, job) if not queued and owner.record(job)["state"] == "ACCEPTED"
               else status(owner, job))
        return dict(row, duplicate=ack["duplicate"])
    job = params[0]
    rec = owner.record(job)
    if verb in CONTROL:
        result = owner.command(verb, job)
        return dict(status(owner, job), edits_retained=len(result.get("preserved", [])))
    if verb == "run":
        if rec["spec"]["selected"]:
            proof.audit(owner, owner.journey.parent(rec["spec"]["pair"]), parent=True)
        owner.run(job)
        if owner.record(job)["state"] != "ACCEPTED":
            return status(owner, job)
    verified = proof.audit(owner, job)
    if verb == "cite":
        change, side = params[1:]
        source = next((r[side] for r in verified["changes"] if r["id"] == change), None)
        host.require(source is not None, "missing side")
        return dict(job=job, change=change, side=side, source=source, verified=True)
    return verified


def passage(side, source):
    return [f"  {side.title()}  {source['text']}",
            f"  {source['path']}  line {source['line']}  byte {source['offset']}  length {source['length']}",
            f"  SHA-256 {source['sha256']}"]


def display(result):
    lines = ["Genie / Local samples only. Deterministic comparison. Zero model calls."]
    if "jobs" in result:
        if not result["jobs"]:
            lines.append("No jobs yet. Try compare harbor.")
        for row in result["jobs"]:
            lines.append(f"{row['job']}  {row['recipe']}  {row['state']}  {row['next']}")
    elif "source" in result:
        lines += [f"{result['job']}  {result['change']}", *passage(result["side"], result["source"])]
    else:
        job = result["job"]
        lines.append(f"{job}  {result['recipe']}  {result['state']}")
        if result.get("duplicate"):
            lines.append("Reused the existing job.")
        if "changes" in result:
            lines.append(f"{result['pair'].title()}  /  {result['question']}")
            for row in result["changes"]:
                mark = "[ ] " if result["selected"] else ""
                lines.append(f"\n{mark}{row['id']}  {row['kind']}")
                for side in ("before", "after"):
                    if row[side]:
                        lines.extend(passage(side, row[side]))
            lines.extend(["", "Copy this Markdown file before editing it.", result["report"],
                          "Printable file", result["pdf"], "Receipt SHA-256 " + result["proof"]["receipt_sha256"]])
            if not result["selected"]:
                lines.append(f"Try checklist {job} C1 C3")
        else:
            lines.append(result["next"])
            if "edits_retained" in result:
                lines.append(f"Modified files retained for this job  {result['edits_retained']}")
    return "\n".join(lines)


MESSAGES = {
    "syntax": "Use help for the allowed questions, jobs and sample names. Destructive actions require --confirm.",
    "missing side": "That side is absent or outside the selected changes. Open the job to see its citations.",
    "no profile": "No sample jobs here yet. Try compare harbor.",
    "scope changed": "Profile or adapter changed. Stop and review the original version before continuing.",
    "launcher": "Use the pinned Windows Python 3.11.9 with -IB from the Genesis checkout.",
    "controller busy": "Another controller is active. Wait for it to finish, then check status.",
    "STOP": "A STOP flag is present. Processing remains paused.",
    "output unavailable": "The result has no current acceptance. Check status before opening it.",
    "export drift": "A saved file changed. Your edits are preserved. Verified access is closed.",
    "cancelled or withdrawn report": "That sample was cancelled or withdrawn. Its permission remains closed.",
    "comparison required": "Choose an accepted comparison job for this checklist.",
    "action unavailable": "That action is unavailable in this state. Check status.",
    "unknown job": "Unknown job. Use status to find an ID.",
}


def main(argv, profile="notes"):
    machine = argv[:1] == ["--json"]
    args = argv[1:] if machine else argv
    if not args or args in (["help"], ["--help"], ["-h"]):
        print(json.dumps({"help": HELP}) if machine else HELP)
        return 0
    envelope = dict(schema="typed-genie-v1", fixture=True, activation=False, production_admission="BLOCKED",
                    model_calls=0, paid_usd=0)
    try:
        with redirect_stdout(sys.stderr):
            result = execute(args, profile)
        pending = any(r.get("state") == "UNAVAILABLE" or
                      (args[0] != "status" and r.get("state") in ("PARKED", "CLAIMED", "STAGED"))
                      for r in result.get("jobs", [result]))
        print(json.dumps(dict(envelope, ok=not pending, result=result), sort_keys=True)
              if machine else display(result))
        return 3 if pending else 0
    except Exception as exc:
        code = str(exc) if type(exc) is ValueError and str(exc) in MESSAGES else "unverified"
        notice = MESSAGES.get(code, "Verification stopped. Check the job ID, saved files, pins and local resources.")
        print(json.dumps(dict(envelope, ok=False, error=code, message=notice)) if machine else notice)
        return 2


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
