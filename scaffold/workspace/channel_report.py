"""Two fixed MOM channel reports. Loaded only by the isolated W15 Pilot host."""
import io
import json
import re
import zipfile
from contextlib import closing
from pathlib import Path

from hive import decision_gateway as gateway, workflow_graph as graph
from scaffold.runner import site_recipe as site, stage_receipt as authority
from scaffold.runner.site_recipe import STEPS, digest, read, require, sha
from scaffold.workspace import pantheon_desk as desk
from scaffold.workspace.pantheon_desk import pan, work_orders as wo

# Canonical five-field projections including ordered observations and opaque file identities.
SOURCES = {"corgi": "7d9370e01018f56ecb2d8cff81106c1607b3b120fa86b8e0016e03bdc5516f87",
           "djscratch": "f73d5e09f994ae81e22e92846054d4a63497d5e99f305c4f0a0d1cd3cbdfef9a"}
LABEL = {"corgi": "Corgi", "djscratch": "DJ Scratch"}
REGISTRY = {"capabilities": {}, "pins": {}}


def reports(name, data):
    require(type(name) is str and name in SOURCES and digest(data) == SOURCES[name], "channel identity")
    title = f"{LABEL[name]} / {data['title']}"
    parts = {}
    assets = data["assets"]
    summary = [title, "Active in the local MOM TV manifest",
               f"TV selection  /tv/{data['route']}",
               f"Landing  {data['gameRoute']}  links to  /play/{name}/",
               f"{len(assets)} unique JS and CSS files, {sum(v['bytes'] for v in assets.values())} bytes"]
    for role, heading in (("games", "Landing"), ("play", "Play")):
        page = data["pages"][role]
        rows = page["rows"]
        kinds = [r[0] for r in rows]
        counts = f"{heading}  {kinds.count('JS')} scripts, {kinds.count('CSS')} stylesheets, {kinds.count('Link')} links"
        summary.append(counts)
        lines = [title, counts, page["path"] + "index.html", "SHA-256 " + page["sha256"],
                 ("Two scripts precede the ../../tv/ base." if role == "play" else "No declared base."),
                 "Document order. Query flag only. Repeated links retained.",
                 f"Excluded {kinds.count('Fragment')} fragments and {kinds.count('External')} external stylesheets.", ""]
        lines.extend(f"{i:02}  {kind:<4}  {path}  query={'yes' if query else 'no'}"
                     for i, (kind, path, query) in enumerate(rows, 1) if path)
        parts[role] = "\n".join(lines) + "\n"
    summary.extend(["Play uses ../../tv/ after the first two scripts.",
                    ("Review /tv/dj-booth.css before changing the music desk." if name == "djscratch"
                     else "Check the shared play styles before changing the hunt."),
                    "Only direct local references were checked.",
                    "No browser, runtime, game, Android or live checks."])
    parts["assets"] = "\n".join([title, "ship-haunt-v7 / local pins",
                                  "tv/channel-manifest.json  SHA-256 " + data["manifest"],
                                  "Channel observation  SHA-256 " + SOURCES[name],
                                  "", "Path  Bytes  SHA-256"] +
                                 [f"{p}  {x['bytes']}  {x['sha256']}" for p, x in sorted(assets.items())]) + "\n"
    links = " | ".join(f'<a href="{name}-{key}.txt">{text}</a>' for key, text in
                       (("games", "Landing references"), ("play", "Play references"), ("assets", "Asset hashes")))
    index = (f'<!doctype html><html lang="en"><meta charset="utf-8"><title>{title}</title>\n'
             '<link rel="stylesheet" href="report.css"><main><p>MOM TV / Maintenance report</p>\n'
             f'<h1>{title}</h1>\n' + "".join(f"<p>{line}</p>\n" for line in summary[1:]) +
             f"<nav>{links}</nav></main></html>\n")
    files = {f"{name}-{key}.txt": value.encode("ascii") for key, value in parts.items()}
    files.update({"index.html": index.encode("ascii"), "report.css":
                  b"main{max-width:46em;margin:5% auto;font:18px/1.45 sans-serif;color:#173449}a{color:#075a77}\n"})
    return files, "\n".join(summary)


def documents(name, data):
    """Same steps and acceptance as W15, with a channel-specific task and order."""
    files, _ = reports(name, data)
    goal = f"Check and package the offline MOM TV report for {LABEL[name]} / {data['title']}"
    order = dict(schema="hive-work-order-v1", input=str(Path.cwd() / name), goal=goal,
                 wall_s=20, disk_bytes=20 << 20,
                 steps=[dict(capability=t, action=a, attempts=1) for t, a in STEPS])
    check = dict(step=1, output="audit.json", verifier=desk.CHECK,
                 acceptance=dict(kind="json-required-fields",
                                 required_fields=["action", "coverage", "references", "index_sha256"]))
    task = dict(task_id="hive:task:channel-" + name, task_rev=1, objective=goal, family="hive:family:site@v1",
                capability_ids=["hive:cap:C08"], mode="practice", activity="PRACTICE", risk="R1", constraints={},
                acceptance=dict(checks=[check], required_outputs=["audit.md", "audit.json", "preview.zip"]),
                budget=dict(input_tokens=0, output_tokens=0, spend=0, wall_seconds=20, attempts=1))
    nodes = [dict(id=n, operator=f"hive:tool:{tool}@1", operator_kind="rules",
                  inputs={"site": "schema:site-dir@v1"}, outputs={k: f"schema:{v}@v1"}, settings={"work_order_step": i})
             for i, (n, tool, k, v) in enumerate((("audit", "site.audit", "report", "site-audit-report"),
                                                  ("preview", "site.preview", "archive", "site-preview-zip")), 1)]
    recipe = dict(template="hive:rcp:RCP02", nodes=nodes, edges=[], combine="sequential",
                  run="sequential", verifier=desk.CHECK, context_policy={})
    definition = dict(order=order, registry=REGISTRY, input_manifest={n: sha(raw) for n, raw in files.items()})
    jid = "wo-" + digest(f"artifacts/{digest(definition)}.json")[:16]
    return (task, recipe, order), definition, jid


def audit(files, values):
    """Check every local report link and both formats of the site.audit result."""
    names = sorted(set(files) - {"index.html"})
    require(sorted(s.decode() for s in re.findall(rb'href="([^"]+)"', files["index.html"])) == names
            and b"url(" not in files["report.css"], "report links")
    scope = ("index.html local href/src/poster/data; styles adds inline and linked CSS url() one level; "
             "no srcset, imports, generated URLs, or nested page traversal")
    facts = dict(schema=1, action="styles", scope=scope, external=[], index_sha256=sha(files["index.html"]),
                 coverage=dict(css_url_level=True, css_files_examined=["report.css"]),
                 references=[dict(reference=n, path=n, source="html", status="present") for n in names])
    lines = ["# Site audit", "", "Action: `styles`", "", "Scope: " + scope, "",
             "| Source | Reference | Resolved path | Status |", "|---|---|---|---|",
             *(f"| html | `{n}` | `{n}` | present |" for n in names),
             "", "## External references", "", "- None", "", "## Coverage", "",
             "CSS `url()` level examined: yes", "CSS files: `report.css`"]
    require(values["audit.json"] == (json.dumps(facts, sort_keys=True, indent=2) + "\n").encode()
            and values["audit.md"] == ("\n".join(lines) + "\n").encode(), "audit mismatch")
    return facts


class Reader(desk.Reader):
    """Use W15's Store reader and tool projection. Reconcile the actual channel inputs and outputs."""

    def outputs(self, name, job, files):
        root = self.state / "output/workorders" / job["job_id"]
        count = job["cursor"]
        if not count:
            require(not root.exists(), "unexpected prior effect")
            return
        authority._directory(root)
        require(sorted(p.name for p in root.iterdir()) == [f"step-{n+1}" for n in range(count)], "step count")
        for i, step in enumerate(job["steps"]):
            tool, action = STEPS[i]
            folder = root / f"step-{i+1}"
            target = folder / "attempt-1"
            names = ("preview.zip",) if i else ("audit.md", "audit.json")
            authority._directory(target)
            require(list(folder.iterdir()) == [target] and sorted(p.name for p in target.iterdir()) == sorted(names),
                    "attempt files")
            values = {n: read(target / n) for n in names}
            require(step["output_manifest"] == {n: sha(b) for n, b in values.items()}, "output hash")
            facts = site.archive(values["preview.zip"], files) if i else audit(files, values)
            attempt, = step["attempts"]
            request = self.artifact(attempt["packet_ref"])
            packet = request["packet"]
            path = str(target / names[0])
            require(step["capability"] == tool and attempt["state"] == "ACCEPTED"
                    and packet["action"] == attempt["action"] == action and request["gate"]["eligible"] is True
                    and packet["input"] == str(self.root / name) and packet["goal"] == job["goal"]
                    and packet["tools"]["projection_ref"] == job["tools"]["projection_ref"]
                    and digest(packet) == attempt["input_digest"]
                    and packet["artifact"] == path == step["accepted"] == attempt["artifact"]
                    and step["operation_id"] == attempt["operation_id"] == f"{job['job_id']}/r1/step-{i+1}"
                    and self.artifact(attempt["observation_ref"]) == attempt["observation"]
                    == dict(ok=True, discrepancy="", facts=facts, artifact=path), "attempt evidence")

    def inspect(self, name, data, *, transfer=None):
        (task, recipe, order), definition, jid = documents(name, data)
        job = wo.inspect(self.store, jid)
        saved = self.artifact(job["definition_ref"])
        cursor = job["cursor"]
        require(job["job_id"] == jid and job["goal"] == order["goal"] and job["requirement_revision"] == 1
                and type(cursor) is int and cursor == len(job["steps"]) <= 2 and job["lease"] is None
                and not job["amendments"] and (not cursor or job["disk_lease"])
                and all(job["usage"][k] == 0 for k in ("model_calls", "input_tokens", "cached_tokens", "output_tokens")),
                "unexpected job")
        self.projection(job, wo.current_snapshot(REGISTRY))
        self.outputs(name, job, reports(name, data)[0])
        if transfer:
            require(saved == definition and self.artifact(job["binding_ref"]) == {"recipe_ref": transfer}
                    and job["state"] == ("QUEUED", "PAUSED", "VERIFIED")[cursor]
                    and job["generation"] == cursor and not job["controls"] and job["desired_state"] == "RUNNING",
                    "transfer binding")
            return job
        bound = pan.execution_binding(self.store, job)
        submission = self.artifact(saved.pop("pantheon_submission_ref"))
        docs = dict(task=pan.validate_task(task)["task"], recipe=pan.validate_recipe(recipe)["recipe"], order=order)
        require(saved == definition and submission == dict(docs, digest=digest(docs))
                and bound["digest"] == digest(docs) and bound["intent_id"] == "channel-" + name
                and bound["requirement_revision"] == 1 and not job["binding_ref"], "contract mismatch")
        view = pan.inspect_bound(self.store, jid)
        ctl = view["controls"]
        require(view["bound"] and not view["stale"] and not view["problems"]
                and view["qualification"]["fingerprint_current"] and view["qualification"]["status"] == "UNKNOWN"
                and view["canonical"]["cursor"] == cursor and view["canonical"]["state"] == job["state"]
                and job["desired_state"] == ctl["desired_state"]
                and not any(ctl[k] for k in ("stop_file", "lease_live", "supervisor_pause"))
                and view["costs"]["attempts"] == cursor and view["costs"]["spend"] == 0, "untrusted status")
        if job["desired_state"] == "CANCELLED":
            require(job["state"] == "BLOCKED" and job["blocker"] == "operator cancel" and cursor < 2
                    and job["controls"][-1]["status"] == "ACKNOWLEDGED", "cancel")
        elif ctl["held_pause"]:
            require(job["state"] == job["desired_state"] == "PAUSED" and cursor < 2
                    and job["controls"][-1]["status"] == "HELD"
                    and ctl["held_pause"] == job["controls"][-1]["intent_id"], "pause")
        else:
            expected = ("QUEUED", "PAUSED", "VERIFIED")[cursor]
            if not cursor and job["controls"]:
                require(job["controls"][-1]["kind"] == "resume"
                        and job["controls"][-1]["status"] == "APPLIED", "resume")
                expected = "PAUSED"
            require(job["desired_state"] == "RUNNING" and job["state"] == expected, "state")
        for i, (effect, stage, (tool, _)) in enumerate(zip(view["effects"], view["steps"], STEPS, strict=True)):
            gate = effect["gate"]
            require(effect["capability"] == tool and effect["risk"] == "R1"
                    and effect["permission"] == "Make" and effect["step"] == i + 1, "permission")
            if i < cursor:
                require(gate["ready"] and gate["decision"] == "allow"
                        and gate["policy_receipt"] == gate["expected_policy_receipt"]
                        and re.fullmatch("hive:policy:[0-9a-f]{64}", gate["policy_receipt"])
                        and stage["verified_on_disk"] and stage["observation_ok"], "policy")
            else:
                require(not gate["policy_receipt"] and stage["state"] == "PENDING", "premature receipt")
        check, = view["verification"]["checks"]
        if cursor:
            require(view["acceptance"]["verified"] and check["verifier"] == desk.CHECK and check["step"] == 1
                    and check["output"] == "audit.json" and check["status"] == "valid"
                    and check["outcome"] == "accepted" and re.fullmatch("hive:verdict:[a-f0-9]{64}", check["receipt_id"]),
                    "verdict")
        if cursor == 2:
            require(view["acceptance"]["met"] and view["result"], "result")
            desk.check_result(self, view, job)
        else:
            require(not view["result"], "premature result")
        return job, view


class ChannelDesk(desk.Desk):
    """A trusted host supplies two test-only scopes. Keep Desk.ready and its controller unchanged."""
    def __init__(self, inputs, expires, ticket=None):
        self.inputs, self.expires = inputs, expires
        self.grants = {name: self._scope(name) for name in SOURCES}
        self.gateway = gateway.DecisionGateway(gateway.ContextPolicy(
            policy_path=Path.cwd() / "policy.yaml", store_root=Path.cwd()))
        super().__init__(ticket)

    def _scope(self, name):
        docs, definition, jid = documents(name, self.inputs[name])
        target = Path.cwd() / "state/output/workorders" / jid
        return authority.Grant("HX-W22-" + name.upper(), "channel_report", target,
                               digest([docs, definition, SOURCES[name], str(target)]), self.expires)

    def authorize(self, name, *, stage=False):
        self.ready()
        require(type(name) is str and name in SOURCES, "unknown channel")
        grant = self.grants[name]
        require(type(grant) is authority.Grant and grant == self._scope(name) and grant.active(), "grant")
        folder = self.root / name
        for i, (tool, _) in enumerate(STEPS, 1):
            for path, scope in ((folder, folder), (grant.destination / f"step-{i}", grant.destination)):
                request = dict(kind="PERMISSION_CHECK", tool=tool, allowed_tools=[t for t, _ in STEPS],
                               path=str(path), allowed_roots=[str(scope)], input_digest=grant.input_digest)
                answer = self.gateway.decide(request)
                require(type(answer) is gateway.Decision and answer.kind is gateway.DecisionKind.PERMISSION_CHECK
                        and answer.inputs_sha256 == gateway.DecisionRequest.from_mapping(request).sha256()
                        and type(answer.policy_version) is int and answer.policy_version == 1
                        and answer.outcome == "ALLOW", "denied")
        self.ready()
        require(grant.active(), "revoked")
        files, _ = reports(name, self.inputs[name])
        if stage:
            folder.mkdir()
            for n, raw in files.items():
                with (folder / n).open("xb") as stream:
                    stream.write(raw)
        authority._directory(folder)
        require(sorted(p.name for p in folder.iterdir()) == sorted(files)
                and all(read(folder / n) == raw for n, raw in files.items()), "report input")
        self.ready()
        require(grant.active(), "expired")
        return documents(name, self.inputs[name])[0]

    def make(self, name):
        require(not self.ticket, "locked")
        self.authorize(name)
        self.name, self.planned = name, False

    def plan(self):
        docs = self.authorize(self.name)
        require(pan.support(*docs)["executable"], "unsupported")
        self.planned = True
        return docs[2]

    def _read(self):
        self.authorize(self.name)
        with closing(desk.open_readonly(self.state)) as store:
            job, view = Reader(store).inspect(self.name, self.inputs[self.name])
            events = list(store.iter_events(job["job_id"]))
        proof = digest([job, view, events, desk.journal(self.state, job), self.grants[self.name].input_digest])
        return job, view, dict(name=self.name, job=job["job_id"], proof=proof)

    def act(self, key):
        require(type(key) is str and self.planned and self.name, "plan first")
        if key != "d":
            return super().act(key)
        if self.ticket:
            self.inspect()
        self.plan()
        response = pan.submit(self.state, *self.authorize(self.name), intent_id="channel-" + self.name)
        require(response["bound"] and response["duplicate"] is bool(self.ticket), "submit")
        if self.ticket:
            require(response["job_id"] == self.ticket["job"], "duplicate")
            return self.inspect()
        job, view, token = self._read()
        require(job["job_id"] == response["job_id"] and job["cursor"] == 0, "new job")
        self.ticket = token
        return job, view


KEYS = dict(desk.LABELS, **{"1": "1 Corgi", "2": "2 DJ Scratch"})


class Channels(desk.Preview):
    """W15 key dispatcher, safe error display, timer, focus, scrolling and preferences."""
    def compose(self):
        for widget in super().compose():
            if isinstance(widget, desk.Button):
                text = KEYS[widget.id[-1]]
                widget.label = text
                widget.styles.min_width = len(text) + 4
            yield widget

    def on_descendant_focus(self, event):
        event.stop()
        event.prevent_default()
        for button in self.query(desk.Button):
            button.label = ("> " if button is event.widget else "") + KEYS[button.id[-1]]

    def navigate(self, key):
        host = self.host
        host.ready()
        if key in ("s", "g", "b"):
            super().navigate(key)
            if not host.name:
                self.query_one("#progress").update("MOM TV / Choose a channel")
                self.query_one("#hint").update("1 Corgi or 2 DJ Scratch. M returns to Make.")
            return
        if key in ("1", "2") and not host.ticket:
            host.make("corgi" if key == "1" else "djscratch")
            key = "m"
        name = host.name
        if not name:
            return self.show("Make", "MOM TV / Choose a channel",
                             "1  Corgi / The School Hunt\n2  DJ Scratch / The Music Desk\n\n"
                             "Map the landing and play pages. Check local files.\n"
                             "Exit removes the reports. No site changes.",
                             "Choose 1 or 2. P shows the steps.")
        host.authorize(name)
        job, view = host.inspect(status=key == "t") if host.ticket else (None, None)
        if key == "d" and host.planned:
            job, view = host.act(key)
        if job and job["cursor"] < 2 and job["desired_state"] != "CANCELLED":
            allowed = ("c", "u") if job["desired_state"] == "PAUSED" else ("c", "h", "a" if not job["cursor"] else "z")
            if key in allowed:
                job, view = host.act(key)
        count = job["cursor"] if job else 0
        state, hint = "Selected", "P to plan. R to inspect the local source."
        if job:
            state, hint = (("Queued", "A checks report links. H holds. C cancels."),
                           ("Checked", "Z packs the report. H holds. C cancels."),
                           ("Verified", "O shows the report and receipts. Q deletes files."))[count]
            if job["desired_state"] == "PAUSED":
                state, hint = "On hold", "U resumes. C cancels."
            if job["desired_state"] == "CANCELLED":
                state, hint = "BLOCKED / operator cancel", "No more steps. Q deletes files."
            if key in ("1", "2"):
                hint = "Channel locked. Q closes this session."
        progress = f"{LABEL[name]} / {count} of 2 / {state}"
        data = host.inputs[name]
        if key == "p":
            order = host.plan()
            page, body = "Plan", (order["goal"] + "\n1  Audit report links and local report CSS."
                                  "\n2  Pack five files. Verify every member."
                                  "\nOne try each. 20 active seconds. 20 MiB estimate."
                                  "\nPrivate scratch only. No AI or publishing."
                                  "\nHold or cancel between stages. Exit deletes files.")
            if not job:
                hint = "D to queue. R shows local observations."
        elif key == "r":
            files, brief = reports(name, data)
            page, body = "Research", brief + "\n\n" + "\n".join(v.decode() for n, v in files.items() if n.endswith(".txt"))
        elif key == "m" or not job:
            page, body = "Make", data["title"] + "\nMap the two pages and their direct dependencies."
        elif key in ("t", "d", "h", "u", "c", "1", "2"):
            page, body = ("Do" if key == "d" else "Status"), desk.status_text(job, view)
        else:
            page, body = "Outputs", "No report audited yet."
            if count:
                body = "audit.md and audit.json / report links verified"
            if count == 2:
                raw, proof = host.archive()
                with zipfile.ZipFile(io.BytesIO(raw)) as z:
                    summary = re.findall(r"<(?:h1|p)>([^<>]+)</", z.read("index.html").decode("ascii"))
                    texts = [z.read(n).decode("ascii") for n in z.namelist() if n.endswith(".txt")]
                body += "\npreview.zip / 5 files / private copy\n" + "\n".join(summary + texts)
                body += "\nResult receipt\n" + desk.lines_of_hash(proof)
            for step, effect in zip(job["steps"], view["effects"][:count], strict=True):
                for path, value in step["output_manifest"].items():
                    body += "\n" + path + "\n" + desk.lines_of_hash(value)
                body += "\nPermission\n" + desk.lines_of_hash(effect["gate"]["policy_receipt"][-64:])
            if count:
                body += "\nVerdict\n" + desk.lines_of_hash(view["verification"]["checks"][0]["receipt_id"][-64:])
        self.show(page, progress, body, hint)
