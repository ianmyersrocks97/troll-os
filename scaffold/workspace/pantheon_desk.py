"""Temporary offline site preview. Use the isolated launcher documented in W15."""
from __future__ import annotations

import json
import os
import re
from contextlib import closing
from pathlib import Path

from scaffold.runner import site_recipe as site
from scaffold.runner.site_recipe import SCOPES, STEPS, digest, read, require, sha
from hive import pantheon_runtime as pan, resource_leases, task_control, work_orders
from hive.selection_pipeline import open_readonly
from textual.app import App
from textual.containers import Horizontal, VerticalScroll
from textual.widgets import Button, Static

CHECK = "verifier:json-required-fields@v1"
ROOT = site.LEDGER / "packets/W15-WORKSPACE/a1"
POLICY = b"policy_version: 1\n"
GOALS = {"prints": "Check links and package a woodcut portfolio",
         "glass": "Check links and package a glass gallery"}


def contract(name):
    """The host supplies every field, including the path. No widget describes permissions."""
    require(type(name) is str and name in GOALS, "unknown example")
    order = dict(schema="hive-work-order-v1", input=str(Path.cwd() / name), goal=GOALS[name],
                 wall_s=20, disk_bytes=20 << 20,
                 steps=[dict(capability=t, action=a, attempts=1) for t, a in STEPS])
    check = dict(step=1, output="audit.json", verifier=CHECK,
                 acceptance=dict(kind="json-required-fields",
                                 required_fields=["action", "coverage", "references", "index_sha256"]))
    task = dict(task_id=f"hive:task:desk-{name}", task_rev=1, objective=order["goal"],
                family="hive:family:site@v1", capability_ids=["hive:cap:C08"],
                mode="practice", activity="PRACTICE", risk="R1", constraints={},
                acceptance=dict(checks=[check], required_outputs=["audit.md", "audit.json", "preview.zip"]),
                budget=dict(input_tokens=0, output_tokens=0, spend=0, wall_seconds=20, attempts=1))
    nodes = [dict(id=node, operator=f"hive:tool:{tool}@1", operator_kind="rules",
                  inputs={"site": "schema:site-dir@v1"}, outputs={key: f"schema:{schema}@v1"},
                  settings={"work_order_step": i})
             for i, (node, tool, key, schema) in enumerate([
                 ("audit", "site.audit", "report", "site-audit-report"),
                 ("preview", "site.preview", "archive", "site-preview-zip")], 1)]
    recipe = dict(template="hive:rcp:RCP02", nodes=nodes, edges=[], combine="sequential",
                  run="sequential", verifier=CHECK, context_policy={})
    return task, recipe, order


def references(name):
    files, manifest = site.inputs(name)
    _, css, texture, image, page = SCOPES[name]
    links = re.findall(rb'(?:src|href)="([^"]+)"', files["index.html"])
    require(sorted(s.decode() for s in links) == sorted((css, image, page))
            and re.findall(rb"url\(([^)]+)\)", files[css]) == [texture.encode()], "local links")
    return files, manifest


def check_result(reader, view, job):
    """Bind the immutable result to current output manifests, observations and receipts."""
    row = view["result"]
    result = reader.artifact(row["ref"])
    require(row["sha256"] == digest(result) and result["schema"] == pan.RESULT_SCHEMA
            and result["job_id"] == job["job_id"] and result["binding_digest"] == view["binding"]["digest"]
            and result["recipe_id"] == view["recipe"]["recipe_id"] and result["combine"] == "sequential"
            and result["qualification"]["status"] == "UNKNOWN"
            and result["verification"] == view["verification"]["checks"]
            and result["markers"] == view["markers"]["issued"]
            and all(result[k] == view[k] for k in ("acceptance", "claims", "costs")), "result identity")
    for member, step, raw, effect, live in zip(result["members"], view["steps"], job["steps"],
                                                result["effects"], view["effects"], strict=True):
        outputs = [dict(name=n, sha256=h) for n, h in sorted(raw["output_manifest"].items())]
        require(member["outputs"] == member["raw_output"] == outputs
                and all(member[k] == step[k] for k in ("operator", "node", "inputs", "attempts", "winning_attempt"))
                and effect == dict(operation_id=live["operation_id"], step=live["step"], ready=True,
                                   policy_receipt=live["gate"]["policy_receipt"]), "result member")
    events = [e for e in reader.store.iter_events(job["job_id"]) if e["event_type"] == "pantheon.result_recorded"]
    require(len(events) == 1 and reader.artifact(events[0]["envelope"]["evidence_ref"]) == {"ref": row["ref"]},
            "result receipt")


class Reader:
    """Reuse only W11's artifact, tool projection and raw output checks on a read-only Store."""

    artifact = site.Driver.artifact
    projection = site.Driver.projection
    outputs = site.Driver.outputs

    def __init__(self, store):
        self.store, self.wo = store, work_orders
        self.root, self.state = Path.cwd(), store.root

    def inspect(self, name):
        task, recipe, order = contract(name)
        files, hashes = references(name)
        registry = {"capabilities": {}, "pins": {}}
        definition = dict(order=order, input_manifest=hashes, registry=registry)
        jid = "wo-" + digest(f"artifacts/{digest(definition)}.json")[:16]
        job = self.wo.inspect(self.store, jid)
        bound = pan.execution_binding(self.store, job)
        saved = self.artifact(job["definition_ref"])
        submission = self.artifact(saved.pop("pantheon_submission_ref"))
        documents = dict(task=pan.validate_task(task)["task"], recipe=pan.validate_recipe(recipe)["recipe"],
                         order=order)
        require(saved == definition and submission == dict(documents, digest=digest(documents))
                and bound["digest"] == digest(documents) and bound["intent_id"] == f"desk-{name}"
                and bound["requirement_revision"] == job["requirement_revision"] == 1
                and not job["amendments"] and job["lease"] is None and job["goal"] == GOALS[name]
                and job["job_id"] == jid and not job["binding_ref"], "wrong binding")
        view = pan.inspect_bound(self.store, jid)
        status = view["canonical"]
        cursor = job["cursor"]
        ctl = view["controls"]
        require(view["bound"] and not view["stale"] and not view["problems"]
                and view["qualification"]["fingerprint_current"]
                and view["qualification"]["status"] == "UNKNOWN"
                and type(cursor) is int and cursor == status["cursor"] == len(job["steps"]) <= 2
                and job["state"] == status["state"] and ctl["desired_state"] == job["desired_state"]
                and not any(ctl[k] for k in ("stop_file", "lease_live", "supervisor_pause"))
                and job["desired_state"] in ("PAUSED", "CANCELLED", "RUNNING")
                and all(job["usage"][k] == 0 for k in ("model_calls", "input_tokens", "cached_tokens", "output_tokens"))
                and view["costs"]["attempts"] == cursor and view["costs"]["spend"] == 0
                and (not cursor or job["disk_lease"]), "unexpected state")
        if job["desired_state"] == "CANCELLED":
            require(job["state"] == "BLOCKED" and job["blocker"] == "operator cancel" and cursor < 2
                    and job["controls"][-1]["status"] == "ACKNOWLEDGED", "cancel not acknowledged")
        elif ctl["held_pause"]:
            require(job["state"] == job["desired_state"] == "PAUSED" and cursor < 2
                    and job["controls"][-1]["status"] == "HELD"
                    and ctl["held_pause"] == job["controls"][-1]["intent_id"], "not held")
        else:
            # A released hold can leave the executor parked even at cursor zero.
            expected = ("QUEUED", "PAUSED", "VERIFIED")[cursor]
            if not cursor and job["controls"]:
                require(job["controls"][-1]["kind"] == "resume"
                        and job["controls"][-1]["status"] == "APPLIED", "resume intent")
                expected = "PAUSED"
            require(job["desired_state"] == "RUNNING" and job["state"] == expected, "job state")
        self.projection(job, self.wo.current_snapshot(registry))
        self.outputs(name, job, files, hashes)
        for i, (effect, stage) in enumerate(zip(view["effects"], view["steps"], strict=True)):
            gate = effect["gate"]
            require(effect["capability"] == STEPS[i][0] and effect["risk"] == "R1"
                    and effect["step"] == i + 1 and effect["permission"] == "Make", "effect")
            if i < cursor:
                require(gate["ready"] and gate["decision"] == "allow"
                        and gate["policy_receipt"] == gate["expected_policy_receipt"]
                        and re.fullmatch(r"hive:policy:[0-9a-f]{64}", gate["policy_receipt"])
                        and stage["verified_on_disk"] and stage["observation_ok"], "policy")
            else:
                require(not gate["policy_receipt"] and stage["state"] == "PENDING", "premature receipt")
        check, = view["verification"]["checks"]
        if cursor:
            require(view["acceptance"]["verified"] and check["verifier"] == CHECK and check["step"] == 1
                    and check["output"] == "audit.json" and check["status"] == "valid"
                    and check["outcome"] == "accepted" and re.fullmatch(r"hive:verdict:[a-f0-9]{64}", check["receipt_id"]),
                    "unverified report")
        if cursor == 2:
            require(view["acceptance"]["met"] and view["result"], "missing result")
            check_result(self, view, job)
        else:
            require(not view["result"], "premature result")
        return job, view


def journal(state, job):
    evidence = []
    for filename, count in (("workorder-usage.jsonl", job["cursor"]), ("run_ledger.jsonl", int(job["cursor"] == 2))):
        path = state / filename
        if not path.exists():
            require(not count, "missing ledger")
            continue
        raw = read(path, 131072)
        rows = [json.loads(line) for line in raw.splitlines()]
        require(len(rows) == count and work_orders.UsageLedger(path, {}).verify_chain()
                and all(r["task_id"] == job["job_id"] for r in rows), "ledger integrity")
        if filename.startswith("workorder"):
            for row, step in zip(rows, job["steps"], strict=True):
                attempt, = step["attempts"]
                require(row["model_calls"] == row["cost_usd"] == 0 and row["accepted"] is True
                        and all(row[k] == attempt[k] for k in ("invocation_id", "observation_ref", "operation_id")),
                        "usage identity")
        evidence.append(sha(raw))
    return evidence


class Desk:
    """One fixed example per temporary session. The host retains a witness, never a queue."""

    def __init__(self, ticket=None):
        self.root = Path.cwd()
        self.state = self.root / "state"
        self.ticket = ticket
        self.name = ticket["name"] if ticket else None
        self.planned = bool(ticket)
        self.ready()
        require(self.state.exists() == bool(ticket), "unknown store")
        if ticket:
            self.inspect()

    def ready(self):
        require(self.root == Path.cwd() == Path(os.environ["HIVE_STATE_DIR"]) and self.root.parent == ROOT
                and re.fullmatch(r"desk-[a-z0-9_]{8}", self.root.name) and resource_leases._is_fx(None)
                and os.environ["HIVE_RESOURCE_FIXTURE"] == "1" and not (site.LEDGER / "STOP").exists()
                and read(self.root / "policy.yaml") == POLICY, "host authority")
        if (self.state / "STOP").exists():
            raise Stopped

    def make(self, name):
        self.ready()
        require(not self.ticket, "already bound")
        contract(name)
        references(name)
        self.name, self.planned = name, False

    def plan(self):
        self.ready()
        docs = contract(self.name)
        references(self.name)
        require(pan.support(*docs)["executable"], "unsupported")
        self.planned = True
        return docs[2]

    def _read(self):
        self.ready()
        with closing(open_readonly(self.state)) as store:
            job, view = Reader(store).inspect(self.name)
        token = dict(name=self.name, job=job["job_id"], proof=digest([job, view, journal(self.state, job)]))
        return job, view, token

    def inspect(self, *, status=False):
        job, view, token = self._read()
        require(token == self.ticket, "stale witness")
        if status:
            live = pan.status(self.state, job["job_id"])
            require(live["bound"] and not live["stale"] and live["controls"] == view["controls"]
                    and live["cursor"] == job["cursor"] and live["state"] == job["state"], "status")
        return job, view

    def archive(self):
        job, view = self.inspect()
        require(job["cursor"] == 2, "unfinished")
        raw = read(Path(job["steps"][1]["accepted"]))
        require(sha(raw) == job["steps"][1]["output_manifest"]["preview.zip"], "archive changed")
        return raw, view["result"]["sha256"]

    def act(self, key):
        self.ready()
        require(type(key) is str and key in ("d", "a", "z", "h", "u", "c")
                and self.name and self.planned, "invalid request")
        old, before = self.inspect() if self.ticket else (None, None)
        if key == "d":
            self.plan()
            self.ready()
            acknowledged = pan.submit(self.state, *contract(self.name), intent_id=f"desk-{self.name}")
            require(acknowledged["bound"] and acknowledged["duplicate"] is bool(old), "submit")
            jid = acknowledged["job_id"]
            if old:
                return self.inspect()
        else:
            require(old and old["cursor"] < 2 and old["desired_state"] != "CANCELLED", "closed")
            jid = old["job_id"]
            held = before["controls"]["held_pause"]
            self.ready()
            if key == "c":
                task_control.intent(self.state, dict(kind="cancel", task_id=jid, expected_revision=1,
                                    intent_id="cancel-" + jid, reason="Cancel this offline preview"))
            elif key == "h":
                require(not held, "already paused")
                pan.halt(self.state, jid, intent_id=f"hold-{jid}-{len(old['controls'])}", expected_revision=1)
            elif key == "u":
                require(held, "no held pause")
                pan.resume(self.state, jid, pause_intent=held, expected_revision=1)
            else:
                require(not held and old["cursor"] == (0 if key == "a" else 1), "wrong boundary")
                ran = pan.run(self.state, jid, max_steps=1)
                require(ran["run"]["advanced_steps"] == 1 and ran["run"]["attempted"]
                        and not ran["run"]["verification_errors"] and ran["run"]["model_calls"] == 0
                        and (key != "z" or ran["result"]["recorded"]), "unverified run")
        job, view, token = self._read()
        cursor = old["cursor"] if old else 0
        require(job["job_id"] == jid and job["cursor"] == cursor + int(key in ("a", "z"))
                and job["desired_state"] == {"h": "PAUSED", "c": "CANCELLED"}.get(key, "RUNNING")
                and (not old or job["steps"][:cursor] == old["steps"]), "transition")
        self.ticket = token
        return job, view


class Stopped(Exception):
    pass


ACTIONS = (("1 Prints", "2 Glass", "P Plan", "R Research", "D Do"),
           ("A Check", "Z Pack", "H Hold", "U Resume", "C Cancel"),
           ("M Make", "O Outputs", "T Status", "S Settings", "Q Quit"))
LABELS = {item[0].lower(): item for row in ACTIONS for item in row}
MAKE = """Choose a sample site to check and zip.
1  Woodcut prints   /  hill print and studio notes
2  Glass forms      /  cobalt bowl and kiln process

Press 1 or 2, then P to see the plan.
Local files only. No accounts, AI or publishing.
Exit or 4-minute timeout deletes all demo files."""


def lines_of_hash(value):
    require(re.fullmatch("[0-9a-f]{64}", value), "invalid digest")
    return f"  {value[:32]}\n  {value[32:]}"


def output_text(job, view):
    count = job["cursor"]
    if not count:
        return "No files produced." if job["desired_state"] == "CANCELLED" else "No files yet. A checks the links."
    files = {n: h for step in job["steps"] for n, h in step["output_manifest"].items()}
    check = view["verification"]["checks"][0]
    text = ["4 local links present  /  1 stylesheet checked",
            "audit.md   audit.json   /   report fields accepted"]
    if count == 2:
        facts = job["steps"][1]["attempts"][0]["observation"]["facts"]
        text += [f"preview.zip   /   5 files, {facts['total_bytes']} bytes unpacked",
                 "All five files match. Local preview only.",
                 "", "Result receipt  /  SHA-256", lines_of_hash(view["result"]["sha256"])]
    else:
        text += ["Packaging cancelled." if job["desired_state"] == "CANCELLED" else "Archive pending."]
    text += ["", "Verified files  /  SHA-256"]
    for name, value in files.items():
        text.extend((name, lines_of_hash(value)))
    text += ["", "Report verdict", lines_of_hash(check["receipt_id"].split(":")[-1])]
    for effect in view["effects"][:count]:
        text += [f"Step {effect['step']} permission", lines_of_hash(effect["gate"]["policy_receipt"].split(":")[-1])]
    return "\n".join(text)


def status_text(job, view):
    costs = view["costs"]
    return "\n".join([
        f"{job['job_id']}  /  revision 1  /  R1 practice",
        f"{costs['attempts']} of 2 attempts  /  {costs['wall_s']:.3f} of 20 active seconds",
        "0 model calls  /  $0 spend  /  no network",
        "20 MiB disk estimate  /  one attempt per stage",
        "Disk admission recorded." if job.get("disk_lease") else "Disk check pending.",
        "Fixture accounting only. No live hardware readings.",
        "Hold and cancel apply between stages.",
        "Cancel does not switch off hardware.",
        "Direct Pantheon controls remain available.",
        "No promotion or public result. Exit deletes files.",
        "Bound task  /  SHA-256", lines_of_hash(view["task"]["sha256"]),
        "Binding  /  SHA-256", lines_of_hash(view["binding"]["digest"]),
    ])


class Preview(App, inherit_bindings=False):
    """Buttons and shortcuts share a single dispatcher. No pasted commands or text entry."""
    ENABLE_COMMAND_PALETTE = False
    ENABLE_HUD = False
    ENABLE_NOTIFICATIONS = False
    ALLOW_SELECT = False
    BINDINGS = [("tab", "focus_next", ""), ("shift+tab", "focus_previous", ""),
                ("ctrl+c", "quit", "")]
    CSS = """
    Screen { background: #101d2b; color: #f3f8ff; padding: 0 1; }
    #title { color: #80e5d8; text-style: bold; height: 2; padding: 0 1; }
    #progress { background: #223f58; text-style: bold; padding: 0 1; height: 1; }
    #paper { margin: 1 0; height: 1fr; padding: 0 1; overflow-x: hidden; }
    #copy { height: auto; }
    #hint { height: 2; color: #ffdf90; text-style: bold; padding: 0 1; }
    Horizontal { height: 1; }
    Button { width: 1fr; height: 1; border: none; padding: 0;
             background: #24384e; color: #e3ebfa; text-style: none; }
    Button:focus, Button:focus:hover { background: #80e5d8; color: #081321; text-style: bold underline; }
    #help { color: #bccde2; height: 2; padding: 1 0 0 1; }
    Screen.strong, .strong Button, .strong #progress { background: black; color: white; }
    .strong #title, .strong #help, .strong #hint { color: yellow; }
    .strong Button:focus { background: yellow; color: black; }
    """

    def __init__(self, host):
        super().__init__()
        self.host = host
        self.pack = pan.interface(pack="plain")
        self.page = "Make"
        self.contrast = False

    def compose(self):
        yield Static(id="title", markup=False)
        yield Static(id="progress", markup=False)
        with VerticalScroll(id="paper", can_focus=False):
            yield Static(id="copy", markup=False)
        yield Static(id="hint", markup=False)
        for row in ACTIONS:
            with Horizontal():
                for item in row:
                    button = Button(item, id="key" + item[0].lower())
                    # Keep room for the focus marker and a space on either side.
                    button.styles.min_width = len(item) + 4
                    yield button
        yield Static("Tab to move   Enter to choose   PgUp/PgDn to scroll", id="help", markup=False)

    def on_mount(self):
        self.set_timer(240, self.exit)
        self.query_one("#key1").focus()
        self.choose("t" if self.host.ticket else "m")

    def on_descendant_focus(self, event):
        for button in self.query(Button):
            button.label = ("> " if button is event.widget else "") + LABELS[button.id[-1]]

    def on_button_pressed(self, event):
        self.choose(event.button.id[-1])

    def on_key(self, event):
        if event.key in ("pagedown", "pageup"):
            paper = self.query_one("#paper")
            method = paper.scroll_page_down if event.key == "pagedown" else paper.scroll_page_up
            method(animate=False)
        elif event.key in LABELS or event.key in ("g", "b"):
            self.choose(event.key)
        elif event.is_printable:
            self.query_one("#hint", Static).update("Unknown key. Use the shortcuts below.")

    def show(self, page, progress, body, hint):
        self.page = page
        title = "Mount Olympus / Home" if self.pack["pack"] == "greek" else "Home"
        self.query_one("#title", Static).update(f"SITE PREVIEW   /   Temporary offline demo\n{title}   /   {page}")
        self.query_one("#progress", Static).update(progress)
        self.query_one("#copy", Static).update(body)
        self.query_one("#hint", Static).update(hint)
        self.query_one("#paper").scroll_home(animate=False)

    def choose(self, key):
        if key == "q":
            self.exit()
            return
        try:
            self.navigate(key)
        except Stopped:
            self.show("Stopped", "STOP in effect", "No further work allowed. The stop stays in place.",
                      "Q closes the temporary demo.")
        except Exception:
            # A failure invalidates the displayed result. Never render exception text or artifacts.
            self.show("Check failed", "No trusted result", "Could not confirm authority, files or receipts.",
                      "No preview approved. Q closes the demo.")

    def navigate(self, key):
        host = self.host
        host.ready()
        if type(key) is not str or key not in (*LABELS, "g", "b"):
            raise ValueError
        if key in ("1", "2") and not host.ticket:
            host.make({"1": "prints", "2": "glass"}[key])
            key = "m"
        name = host.name
        if key == "d" and host.planned:
            job, view = host.act(key)
        else:
            job, view = host.inspect(status=key == "t") if host.ticket else (None, None)
        if key in ("h", "u", "a", "z", "c") and job and job["cursor"] < 2 and job["desired_state"] != "CANCELLED":
            held = job["desired_state"] == "PAUSED"
            available = ("c", "u") if held else ("c", "h", "a" if not job["cursor"] else "z")
            if key in available:
                job, view = host.act(key)
        state = "Choose a sample"
        hint = "Start here   /   1 Prints or 2 Glass"
        if name:
            state = f"{name.title()}   /   0 of 2   /   Ready to plan"
            hint = "P to preview the plan." if not host.planned else "D to queue this sample."
        if job:
            count = job["cursor"]
            summary, hint = (("Queued", "A to check links. H to hold or C to cancel."),
                             ("Links checked", "Z to pack files. H to hold or C to cancel."),
                             ("Verified", "O for files and receipts. Q deletes the demo."))[count]
            if job["desired_state"] == "CANCELLED":
                summary, hint = "BLOCKED / operator cancel", "Cancelled between stages. No hardware shutdown."
            elif job["desired_state"] == "PAUSED":
                summary, hint = "On hold", "U resumes this hold. C cancels the job."
            state = f"{name.title()}   /   {count} of 2   /   {summary}"
            if key in ("1", "2"):
                hint = "Sample locked. Q closes this temporary job."
        if key in ("s", "g", "b"):
            if key == "g":
                pack = pan.interface(pack="plain" if self.pack["pack"] == "greek" else "greek")
                require(all(self.pack[k] == pack[k] for k in ("controls", "authority")), "theme")
                home = next(p for p in pack["places"] if p["id"] == "slot:place:P01")
                require(home["plain_name"] == "Home" and home["label"] in ("Mount Olympus · Home", "Home"), "home")
                self.pack = pack
            if key == "b":
                self.contrast = not self.contrast
                self.screen.set_class(self.contrast, "strong")
            body = (f"G   Labels       {self.pack['pack'].title()}\n"
                    f"B   Contrast     {'High' if self.contrast else 'Standard'}\n\n"
                    "Display only. Permissions and results stay fixed.\n"
                    "M returns to Make. T shows task status.")
            page = "Settings"
        elif key == "m" or not name:
            page = "Make"
            body = MAKE if not name else (GOALS[name] + "\n\n" + (
                "Sample locked for this job. Q to close it." if job else
                "Use 1 or 2 to change the sample before Do.\nR inspects files. P shows the steps and limits."))
        elif key == "p":
            order = host.plan()
            page = "Plan"
            body = (f"{order['goal']}\n\n"
                    "1   Check local links  /  index and linked CSS\n"
                    "2   Pack preview.zip   /  compare all five files\n"
                    "One try each. 20 active seconds. 20 MiB estimate.\n"
                    "Local staging only. No AI or publishing.\n"
                    "Hold or cancel between stages. Exit deletes files.")
            if not job:
                hint = "D to queue. A then checks links."
        elif key == "r":
            data, hashes = references(name)
            _, css, tile, image, page_name = SCOPES[name]
            page = "Research"
            body = (f"index.html links to {css}, {image}, {page_name}\n"
                    f"{css} loads {tile}\n\n"
                    "Four local references. No external lookup.\n"
                    "One CSS level. Other pages are not followed.\n"
                    "Pinned file sizes and SHA-256\n" +
                    "\n".join(f"{n}   {len(data[n])} bytes\n{lines_of_hash(v)}" for n, v in hashes.items()))
        elif not job:
            page, body = "Make", GOALS[name] + "\n\nReview the plan and use Do before running."
        elif key == "t" or key in ("d", "u", "c", "h", "1", "2"):
            page, body = ("Do" if key == "d" else "Status"), status_text(job, view)
        else:
            page, body = "Outputs", output_text(job, view)
        self.show(page, state, body, hint)
