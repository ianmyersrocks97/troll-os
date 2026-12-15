"""W11. Trusted, single-driver development proof. Only the isolated test host imports this."""
import hashlib
import io
import json
import os
import re
import stat
import zipfile
from pathlib import Path

from scaffold.runner import stage_receipt as authority

BASE = Path("D:/hive-work/hx-resume-20261213/integration")
LEDGER = BASE / "ledger/overseer"
SKILL = BASE / "scaffold/skills/site-preview-transfer"
PINS = ("ffbde3e2be6caa44164f5d5e57a320e5cbb7dc77f49b09311a7c5df5ec52585c",
        "14a778044473eae3aa5e5627898ae02bfcb2f8e3f93994b9112b6d86fc8cfa7f")
STEPS = (("site.audit", "styles"), ("site.preview", "package"))
PRINTS, GLASS = "prints", "glass"
# Independently approved input identities and expected local references, never taken from a job.
SCOPES = {
    PRINTS: ("7dbb8237ee6d4797c3e1992a85e4acb4b2262ec978480b862352ab3d8b3f1679",
             "ink.css", "grain.svg", "hill.svg", "studio.html"),
    GLASS: ("66b47afc63bcad7f0efccd55a895225f4a6d62feadffea218a54d2b22440ead1",
            "light.css", "grid.svg", "bowl.svg", "kiln.html"),
}


def require(condition, why):
    if not condition:
        raise ValueError(why)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()


def digest(value):
    return sha(canonical(value))


def read(path, cap=16384):
    authority._directory(path.parent)
    info = path.lstat()
    require(authority._plain(info) and stat.S_ISREG(info.st_mode) and info.st_nlink == 1
            and info.st_size <= cap, "unsafe file")
    data = path.read_bytes()
    require(len(data) == info.st_size and os.path.samestat(info, path.lstat()), "file changed")
    return data


def skill():
    import yaml
    # Exact reviewed YAML only. Pin before parsing so aliases, duplicate keys and substitutions fail closed.
    authority._directory(SKILL)
    names = ("SKILL.md", "hive.capability.yaml")
    require(sorted(p.name for p in SKILL.iterdir()) == list(names), "skill membership")
    raw = [read(SKILL / name) for name in names]
    doc, sidecar = (data.replace(b"\r\n", b"\n") for data in raw)
    for data, lf in zip(raw, (doc, sidecar)):
        require(data in (lf, lf.replace(b"\n", b"\r\n")), "skill line endings")
    require((sha(doc), sha(sidecar)) == PINS, "skill identity")
    header = yaml.safe_load(doc.split(b"---\n")[1])
    spec = yaml.safe_load(sidecar)
    require(header["name"] == SKILL.name and type(header["description"]) is str and header["description"]
            and header["metadata"] == {"hive-id": "HIVE-437", "hive-version": "1.0.0",
                                       "hive-capability": names[1]}
            and (spec["id"], spec["version"]) == ("HIVE-437", "1.0.0")
            and spec["parameters"]["edition"] == {"type": "string", "enum": list(SCOPES)}
            and spec["steps"] == [dict(capability=t, action=a, attempts=1) for t, a in STEPS]
            and spec["X02"]["can_promote"] is False, "skill contract")
    return spec


def order(edition):
    require(type(edition) is str and edition in SCOPES, "edition")
    spec = skill()
    return dict(schema="hive-work-order-v1", goal=f"Audit and package the {edition} portfolio",
                input=str(Path.cwd() / edition), steps=spec["steps"],
                wall_s=spec["limits"]["wall_s"], disk_bytes=spec["limits"]["disk_bytes"])


def inputs(edition):
    root = Path.cwd() / edition
    identity, *assets = SCOPES[edition]
    authority._directory(root)
    names = sorted(["index.html", *assets])
    require(sorted(p.name for p in root.iterdir()) == names, "site membership")
    data = {n: read(root / n, 1024) for n in names}
    manifest = {n: sha(b) for n, b in data.items()}
    require(digest(manifest) == identity, "input identity")
    return data, manifest


def audit(edition, index_hash, report, markdown):
    _, css, tile, image, page = SCOPES[edition]
    pairs = [(f"css:{css}", tile), *(("html", name) for name in sorted([css, image, page]))]
    rows = [dict(reference=n, source=s, path=n, status="present") for s, n in pairs]
    facts = json.loads(report)
    require(facts["references"] == rows and facts["external"] == [], "unresolved or unexpected reference")
    require(set(facts) == {"scope", "coverage", "index_sha256", "schema", "action", "external", "references"}
            and "linked CSS url() one level" in facts["scope"]
            and facts["coverage"] == dict(css_url_level=True, css_files_examined=[css])
            and facts["index_sha256"] == index_hash and facts["action"] == "styles"
            and type(facts["schema"]) is int and facts["schema"] == 1
            and report == (json.dumps(facts, sort_keys=True, indent=2) + "\n").encode(), "audit facts")
    lines = markdown.decode().splitlines()
    require(lines[:5] == ["# Site audit", "", "Action: `styles`", "", f"Scope: {facts['scope']}"]
            and lines[-8:-1] == ["## External references", "", "- None", "", "## Coverage", "", "CSS `url()` level examined: yes"]
            and [line for line in lines if line.startswith("| ")][1:] ==
            [f"| {s} | `{n}` | `{n}` | present |"
             for s, n in pairs] and lines[-1] == f"CSS files: `{css}`", "report mismatch")
    return facts


def archive(raw, data):
    with zipfile.ZipFile(io.BytesIO(raw)) as bundle:
        require(bundle.namelist() == sorted(data) and not bundle.comment, "archive membership")
        for info in bundle.infolist():
            expected = data[info.filename]
            require(info.orig_filename == info.filename and not info.extra and not info.comment
                    and info.compress_type == zipfile.ZIP_DEFLATED and info.flag_bits == 0
                    and info.external_attr >> 16 == 0o600 and info.file_size == len(expected)
                    and bundle.read(info) == expected, "archive bytes or metadata")
    return dict(paths=sorted(data), file_count=len(data), total_bytes=sum(map(len, data.values())))


def check_recipe(recipe, source, binding, snapshot):
    spec = skill()
    stages = recipe["stages"]
    tools = {t: snapshot["tools"][t]["descriptor_sha256"] for t, _ in STEPS}
    checkers = {t: f"builtin:{t}" for t in tools}
    require(recipe["schema"] == spec["recipe"] and recipe["evidence_job"] == source
            and recipe["source"] == {"kind": "work_order", "job_id": source}
            and recipe["registry_ref"] == binding and recipe["steps"] == spec["steps"]
            and recipe["composition"] is None and recipe["research_sources"] == []
            and recipe["goal"] == order(PRINTS)["goal"] and recipe["wall_s"] == 20
            and recipe["disk_bytes"] == spec["limits"]["disk_bytes"], "recipe evidence")
    require(recipe["preconditions"] == dict(tool_snapshot_revision=snapshot["revision"], tools=tools,
            registry_pins={}, evidence_input_sha256=SCOPES[PRINTS][0], checkers=checkers), "stale recipe")
    ids = ["retrieve-input", "execute-1", "verify-1", "execute-2", "verify-2", "combine"]
    require([s["type"] for s in stages] == spec["stages"] and [s["id"] for s in stages] == ids,
            "typed stage order")
    for i, s in enumerate(stages):
        require(s["deps"] == (ids[i-1:i] if i else []) and s["effect"] is (i in (1, 3)), "stage edges")
    require(stages[0]["reads"] == ["input manifest"]
            and stages[-1]["output"] == "accepted step artifacts + manifests", "stage IO")
    for (t, a), run, verify in zip(STEPS, stages[1:5:2], stages[2:5:2]):
        require(run["repeat_safe"] is snapshot["tools"][t]["repeat_safe"]
                and run["capability"] == t and run["action"] == a and verify["checker"] == checkers[t]
                and run["descriptor_sha256"] == verify["descriptor_sha256"] == tools[t], "stage identity")
    return tools


def classification(distinct, transferred):
    """Upper bound on X02 development status even at or above five passes."""
    policy = skill()["X02"]
    require(policy["can_promote"] is False and policy["promotion_requires"] == {
        "distinct_passes": 5, "sealed_holdout": True, "different_family_verifier": True}, "promotion policy")
    return "candidate" if transferred is True and distinct >= policy["candidate"]["distinct_verified_jobs"] else "insufficient"


class Driver:
    """The test launcher supplies the private profile and last closed checkpoint out of band."""

    def __init__(self, checkpoint):
        self.root = root = Path.cwd()
        self.state = root / "state"
        require(root.parent == LEDGER / "packets/W11/a1" and re.fullmatch("recipe-[a-z0-9_]{8}", root.name)
                and os.environ.get("HIVE_RESOURCE_FIXTURE") == "1" and root == Path(os.environ["HIVE_STATE_DIR"])
                and not (LEDGER / "STOP").exists(), "driver isolation")
        authority._directory(root)
        require(read(root / "policy.yaml") == b"policy_version: 1\n", "policy identity")
        self.module = m = authority._gateway_module()
        self.gateway = m.DecisionGateway(m.ContextPolicy(policy_path=root / "policy.yaml", store_root=root))
        from hive import resource_leases, work_orders, workflow_graph
        require(resource_leases._is_fx(None), "accounting")
        self.wo, self.graph = work_orders, workflow_graph
        self.jobs = dict(checkpoint.get("jobs", {}))
        self.ref = checkpoint.get("recipe")
        require(bool(self.jobs) == self.state.exists(), "unknown store")
        self.store = self.wo.Store(self.state)

    def permit(self, edition):
        plan = order(edition)
        data, manifest = inputs(edition)
        m = self.module
        for tool, _ in STEPS:
            request = dict(kind="PERMISSION_CHECK", tool=tool, allowed_tools=[t for t, _ in STEPS],
                           path=plan["input"], allowed_roots=[str(self.root / edition)],
                           input_digest=digest([plan, manifest, PINS, self.ref]))
            identity = m.DecisionRequest.from_mapping(request).sha256()
            verdict = self.gateway.decide(request)
            require(type(verdict) is m.Decision and verdict.kind is m.DecisionKind.PERMISSION_CHECK
                    and verdict.outcome == "ALLOW" and verdict.inputs_sha256 == identity
                    and type(verdict.policy_version) is int and verdict.policy_version == 1, "authority")
        self.ready()
        return plan, data, manifest

    def ready(self):
        require(not (LEDGER / "STOP").exists() and not (self.state / "STOP").exists()
                and os.environ.get("HIVE_RESOURCE_FIXTURE") == "1"
                and read(self.root / "policy.yaml") == b"policy_version: 1\n", "stop or policy drift")

    def artifact(self, ref):
        require(type(ref) is str and re.fullmatch(r"artifacts/[a-f0-9]{64}\.json", ref), "artifact reference")
        regular = read(self.state / ref, 131072)
        value = self.store.read_artifact(ref)
        require(canonical(value) == regular, "artifact encoding")
        return value

    def projection(self, job, snapshot):
        tools = job["tools"]
        selected = self.artifact(tools["projection_ref"])
        for t, _ in STEPS:
            self.wo.TD.assert_current(selected["descriptors"][t], snapshot)
        authorized = sorted(snapshot["tools"])
        expected = self.wo.TD.project(snapshot, authorized, [t for t, _ in STEPS])
        require(selected == expected and tools["authorized"] == authorized and tools["registry_path"] is None
                and not tools["expansions"] and tools["snapshot_revision"] == snapshot["revision"], "projection")

    def outputs(self, edition, job, data, manifest):
        directory = self.state / "output/workorders" / job["job_id"]
        if not job["cursor"]:
            require(not directory.exists(), "unexpected prior output")
            return
        require(sorted(p.name for p in directory.iterdir()) == [f"step-{i+1}" for i in range(job["cursor"])],
                "unexpected step")
        for i, step in enumerate(job["steps"]):
            tool, action = STEPS[i]
            folder = directory / f"step-{i+1}"
            require([p.name for p in folder.iterdir()] == ["attempt-1"], "unexpected attempt")
            attempt, = step["attempts"]
            files = ("audit.md", "audit.json") if i == 0 else ("preview.zip",)
            target = folder / "attempt-1"
            path = str(target / files[0])
            require(sorted(p.name for p in target.iterdir()) == sorted(files), "output membership")
            values = {name: read(target / name) for name in files}
            require(step["output_manifest"] == {name: sha(b) for name, b in values.items()}, "output hash")
            facts = (audit(edition, manifest["index.html"], values["audit.json"], values["audit.md"])
                     if i == 0 else archive(values["preview.zip"], data))
            observed = self.artifact(attempt["observation_ref"])
            request = self.artifact(attempt["packet_ref"])
            packet = request["packet"]
            require(attempt["state"] == "ACCEPTED" and step["capability"] == tool
                    and attempt["action"] == packet["action"] == action
                    and step["operation_id"] == attempt["operation_id"] == f"{job['job_id']}/r1/step-{i+1}"
                    and step["accepted"] == attempt["artifact"] == packet["artifact"] == path
                    and digest(packet) == attempt["input_digest"] and packet["goal"] == job["goal"]
                    and packet["input"] == str(self.root / edition) and request["gate"]["eligible"] is True
                    and packet["tools"]["projection_ref"] == job["tools"]["projection_ref"]
                    and observed == attempt["observation"] == dict(ok=True, discrepancy="", facts=facts, artifact=path),
                    "attempt evidence")

    def inspect(self, edition):
        require(type(edition) is str and edition in SCOPES and edition in self.jobs, "unknown job")
        jid, identity = self.jobs[edition]
        job = self.wo.inspect(self.store, jid)
        plan, data, manifest = self.permit(edition)
        definition = self.artifact(job["definition_ref"])
        require(definition == dict(order=plan, registry={"capabilities": {}, "pins": {}}, input_manifest=manifest)
                and job["job_id"] == jid == "wo-" + digest(job["definition_ref"])[:16]
                and job["goal"] == plan["goal"] and digest(job) == identity, "job identity")
        if edition == GLASS:
            require(self.ref and self.artifact(job["binding_ref"]) == {"recipe_ref": self.ref},
                    "transfer binding")
        else:
            require(job["binding_ref"] is None, "source binding")
        cursor = job["cursor"]
        require(type(cursor) is int and cursor == len(job["steps"]) <= 2
                and job["state"] == ("QUEUED", "PAUSED", "VERIFIED")[cursor]
                and job["generation"] == cursor and job["requirement_revision"] == 1 and job["lease"] is None
                and job["desired_state"] == "RUNNING" and not job["controls"] and not job["amendments"]
                and (not cursor or job["disk_lease"])
                and all(job["usage"][k] == 0 for k in ("model_calls", "input_tokens", "cached_tokens", "output_tokens")),
                "uncertain or unexpected job")
        self.projection(job, self.wo.current_snapshot(definition["registry"]))
        self.outputs(edition, job, data, manifest)
        return job

    def recipe(self):
        source = self.inspect(PRINTS)
        require(source["state"] == "VERIFIED", "unverified source")
        require(self.ref, "no compiled recipe")
        recipe = self.artifact(self.ref)
        reg = self.artifact(recipe["registry_ref"])
        require(reg == {"capabilities": {}, "pins": {}}, "registry")
        tools = check_recipe(recipe, source["job_id"], recipe["registry_ref"], self.wo.current_snapshot(reg))
        return recipe, tools

    def retain(self, edition, job):
        self.jobs[edition] = [job["job_id"], digest(job)]
        return self.inspect(edition)

    def submit(self, edition):
        plan, _, _ = self.permit(edition)
        require(edition not in self.jobs, "duplicate submission")
        if edition == PRINTS:
            require(not self.jobs and not self.ref, "unexpected history")
            job = self.wo.submit(self.store, plan)
        else:
            self.recipe()
            self.ready()
            result = self.graph.submit_recipe(self.store, self.ref, plan["input"], goal=plan["goal"])
            require(result["input_identity"] == "new input (reuse)" and result["recipe_ref"] == self.ref
                    and result["job_id"] != self.jobs[PRINTS][0], "unchanged transfer")
            job = self.wo.inspect(self.store, result["job_id"])
        require(job["state"] == "QUEUED", "not a new order")
        return self.retain(edition, job)

    def compile(self):
        source = self.inspect(PRINTS)
        require(source["state"] == "VERIFIED" and not self.ref, "cannot compile")
        self.ready()
        record = self.graph.compile_recipe(self.store, source["job_id"])
        self.ref = record["recipe_ref"]
        recipe, tools = self.recipe()
        require(record["recipe"] == recipe, "recipe substitution")
        return tools

    def step(self, edition):
        if self.ref:
            self.recipe()
        prior = self.inspect(edition)
        self.ready()
        job = self.wo.run_job(self.store, prior["job_id"], max_steps=1)
        require(job["definition_ref"] == prior["definition_ref"] and job["tools"] == prior["tools"]
                and job["binding_ref"] == prior["binding_ref"]
                and job["cursor"] == min(prior["cursor"] + 1, 2)
                and prior["steps"] == job["steps"][:prior["cursor"]]
                and (prior["cursor"] < 2 or prior == job), "unexpected transition")
        return self.retain(edition, job)

    def candidate(self, sightings):
        """Count only exact summaries from this Store, revalidated on every assessment."""
        require(type(sightings) is list and len(sightings) <= 8 and self.ref, "sightings")
        seen, ids = {}, set()
        for summary in sightings:
            require(type(summary) is dict and type(summary.get("edition")) is str, "sighting")
            key = summary["edition"]
            if key not in seen:
                seen[key] = self.evidence(key)
            require(canonical(summary) == canonical(seen[key]), "substituted sighting")
            ids.add(summary["job"])
        return classification(len(ids), set(seen) == set(SCOPES))

    def evidence(self, edition):
        if self.ref:
            self.recipe()
        job = self.inspect(edition)
        require(job["state"] == "VERIFIED", "incomplete proof")
        facts, bundle = [s["attempts"][0]["observation"]["facts"] for s in job["steps"]]
        return dict(edition=edition, job=job["job_id"], record=digest(job), input=SCOPES[edition][0],
                    goal=job["goal"], coverage=facts["coverage"], references=facts["references"], archive=bundle,
                    recipe_ref=self.ref if edition == GLASS else None, binding=job["binding_ref"],
                    definition=job["definition_ref"], projection=job["tools"]["projection_ref"],
                    revision=job["tools"]["snapshot_revision"], usage=job["usage"],
                    attempts=[len(s["attempts"]) for s in job["steps"]],
                    observations=[s["attempts"][0]["observation_ref"] for s in job["steps"]],
                    invocations=[s["attempts"][0]["invocation_id"] for s in job["steps"]],
                    outputs=[s["output_manifest"] for s in job["steps"]])
