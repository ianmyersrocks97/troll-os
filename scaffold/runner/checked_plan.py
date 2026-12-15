"""HI-06 development only. Trusted single driver. Data may supply only exact proposal bytes."""
import os
import re
import time
from pathlib import Path

from scaffold.runner import site_recipe as w11, stage_receipt as w04
from scaffold.runner.site_recipe import canonical, digest, require

PACKET = w11.LEDGER / "packets/HI-06-DAG/a1"
WORK = "HX-HI-06-DAG"
EDITIONS = ("prints", "glass")
REGISTRY = dict(capabilities={}, pins={})
GRAPH = "workflow_graph.submit"


def complete(spec):
    """Pure comparison on host-built fixtures. Never dispatch or submit a definition here."""
    from hive import workflow_graph
    require(type(spec) is dict and set(spec) == {"nodes"} and type(spec["nodes"]) is list
            and 2 <= len(spec["nodes"]) <= workflow_graph.MAX_NODES, "shape")
    jobs = set()
    for node in spec["nodes"]:
        require(type(node) is dict and set(node) == {"id", "type", "deps", "child"}, "node")
        name, kind, deps, child = (node[k] for k in ("id", "type", "deps", "child"))
        require(type(name) is str and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}", name)
                and type(kind) is str and kind in ("execute", "combine"), "label or kind")
        require(type(deps) is list and len(deps) < len(spec["nodes"])
                and all(type(d) is str for d in deps) and len(set(deps)) == len(deps), "dependencies")
        if kind == "combine":
            require(child == "self", "parent")
        elif deps:
            # Only the inert comparison matrix uses dependent definitions.
            require(child == {"work_order": {"goal": "fixture " + name}}, "definition")
        else:
            require(type(child) is dict and set(child) == {"job_id"}, "child")
            jid = child["job_id"]
            require(type(jid) is str and (jid == "fixture-" + name or re.fullmatch(r"wo-[0-9a-f]{16}", jid))
                    and jid not in jobs, "job identity")
            jobs.add(jid)
    plan = workflow_graph.validate_graph(spec)
    # HIVE already proved acyclicity and a unique typed combine. No other sink may remain.
    used = {d for n in plan["nodes"] for d in n["deps"]}
    require(used == {n["id"] for n in plan["nodes"]} - {plan["combine"]}, "outside combination")
    return plan


def order(edition):
    require(type(edition) is str and edition in EDITIONS, "edition")
    return dict(schema="hive-work-order-v1", goal=f"Audit and package the {edition} portfolio",
                input=str(Path.cwd() / edition), wall_s=20, disk_bytes=20 << 20,
                steps=[dict(capability=t, action=a, attempts=1) for t, a in w11.STEPS])


def boundary(job):
    cursor = job["cursor"]
    require(type(cursor) is int and cursor == len(job["steps"]) <= 2
            and job["state"] == ("QUEUED", "PAUSED", "VERIFIED")[cursor]
            and job["lease"] is None and job["desired_state"] == "RUNNING"
            and job["generation"] == cursor and job["requirement_revision"] == 1
            and not job["controls"] and not job["amendments"] and job["binding_ref"] is None
            and not job.get("upstream") and not job.get("graph") and (not cursor or job["disk_lease"])
            and all(job["usage"][k] == 0 for k in ("model_calls", "input_tokens", "cached_tokens", "output_tokens")),
            "uncertain job")


class Host:
    """Only a trusted launcher supplies the private workspace, witnesses and individual W04 grants."""
    # Reuse W11's content-addressed reads, descriptor and per-attempt evidence checks verbatim.
    artifact = w11.Driver.artifact
    projection = w11.Driver.projection
    outputs = w11.Driver.outputs

    def __init__(self, checkpoint):
        self.root = root = Path.cwd()
        self.state = root / "state"
        require(root.parent == PACKET and re.fullmatch("dag-[a-z0-9_]{8}", root.name)
                and root == Path(os.environ["HIVE_STATE_DIR"]), "isolation")
        self.ready()
        self.receipts = w04.ReceiptHost(root)
        from hive import decision_gateway, resource_leases, work_orders, workflow_graph
        require(resource_leases._is_fx(None), "fixture")
        self.wo, self.graph, self.module = work_orders, workflow_graph, decision_gateway
        self.gateway = decision_gateway.DecisionGateway(
            decision_gateway.ContextPolicy(policy_path=root / "policy.yaml", store_root=root))
        self.jobs = checkpoint.get("jobs", {})
        self.parent = checkpoint.get("parent")
        require(bool(self.jobs) == self.state.exists(), "unknown Store")
        self.store = self.wo.Store(self.state)

    def ready(self):
        require(os.environ.get("HIVE_RESOURCE_FIXTURE") == "1"
                and not any((p / "STOP").exists() for p in (w11.BASE, w11.LEDGER, PACKET, self.root, self.state))
                and w11.read(self.root / "policy.yaml") == b"policy_version: 1\n", "stop or drift")

    def permit(self, grant, operation, body):
        self.ready()
        target = self.state / "hive.sqlite3"
        require(type(grant) is w04.Grant and type(grant.work_id) is type(grant.operation) is str
                and grant.work_id == WORK and grant.operation == operation
                and type(grant.destination) is type(target) and str(grant.destination) == str(target)
                and type(grant.input_digest) is str and grant.input_digest == digest(body)
                and grant.vault_ref is None and grant.active()
                and grant.expires_ns <= time.time_ns() + 60_000_000_000, "grant")
        m = self.module
        request = dict(kind="PERMISSION_CHECK", tool=operation, allowed_tools=[grant.operation],
                       path=str(target), allowed_roots=[str(self.state)], input_digest=grant.input_digest)
        identity = m.DecisionRequest.from_mapping(request).sha256()
        decision = self.gateway.decide(request)
        require(type(decision) is m.Decision and decision.kind is m.DecisionKind.PERMISSION_CHECK
                and decision.outcome == "ALLOW" and decision.inputs_sha256 == identity
                and type(decision.policy_version) is int and decision.policy_version == 1, "permission")
        self.ready()
        require(grant.active(), "lapsed")

    def inspect(self, edition):
        self.ready()
        plan = order(edition)
        require(edition in self.jobs, "missing job")
        jid, witness = self.jobs[edition]
        job = self.wo.inspect(self.store, jid)
        boundary(job)
        data, manifest = w11.inputs(edition)
        require(jid == job["job_id"] == "wo-" + digest(job["definition_ref"])[:16]
                and digest(job) == witness and job["goal"] == plan["goal"]
                and self.artifact(job["definition_ref"]) ==
                dict(order=plan, registry=REGISTRY, input_manifest=manifest), "child witness")
        self.projection(job, self.wo.current_snapshot(REGISTRY))
        self.outputs(edition, job, data, manifest)
        return job

    def child_request(self, edition):
        body = dict(order=order(edition), manifest=w11.inputs(edition)[1])
        if edition not in self.jobs:
            return "work_orders.submit", body
        job = self.inspect(edition)
        body.update(job=job["job_id"], record=digest(job))
        cursor = job["cursor"]
        return (w11.STEPS[cursor][0] if cursor < 2 else "verified.replay"), body

    def child(self, edition, grant):
        operation, body = self.child_request(edition)
        self.permit(grant, operation, body)
        if operation == "work_orders.submit":
            job = self.wo.submit(self.store, body["order"])
            require(job["state"] == "QUEUED", "unexpected job")
        else:
            prior = self.wo.inspect(self.store, body["job"])
            require(digest(prior) == body["record"] and grant.active(), "changed job")
            job = self.wo.run_job(self.store, body["job"], max_steps=1)
            require(job["definition_ref"] == prior["definition_ref"] and job["tools"] == prior["tools"]
                    and job["cursor"] == min(2, prior["cursor"] + 1)
                    and job["steps"][:prior["cursor"]] == prior["steps"]
                    and (prior["cursor"] < 2 or prior == job), "transition")
        self.jobs[edition] = [job["job_id"], digest(job)]
        return self.inspect(edition)

    def proposal(self):
        nodes, evidence = [], {}
        for name in EDITIONS:
            job = self.inspect(name)
            require(job["state"] == "VERIFIED", "unfinished")
            nodes.append(dict(id=name, type="execute", child=dict(job_id=job["job_id"]), deps=[]))
            evidence[name] = dict(record=digest(job), definition=job["definition_ref"],
                                  observations=[s["attempts"][0]["observation_ref"] for s in job["steps"]],
                                  outputs=[s["output_manifest"] for s in job["steps"]])
        nodes.append(dict(id="join", type="combine", deps=list(EDITIONS), child="self"))
        parent = dict(order("prints"), goal="Pending review of both portfolio audits")
        return dict(graph=dict(nodes=nodes), evidence=evidence, parent=parent)

    def submit(self, data, grant):
        # No foreign mapping methods, parser, filenames, definitions or caller-owned graph objects.
        body = self.proposal()
        require(type(data) is bytes and data == canonical(body), "proposal")
        spec = complete(body["graph"])
        require(self.store.get(self.graph.GRAPHS, []) == ([self.parent[0]] if self.parent else []),
                "unexpected graph")
        if self.parent:
            self.check_parent(body, spec)
        self.permit(grant, GRAPH, body)
        result = self.graph.submit(self.store, body["parent"], body["graph"])
        if not self.parent:
            self.parent = [result["job_id"], digest(result)]
        require(self.parent == [result["job_id"], digest(result)], "changed parent")
        return self.check_parent(body, spec)

    def check_parent(self, body, spec):
        jid, witness = self.parent
        row = self.wo.inspect(self.store, jid)
        expected = dict(order=body["parent"], registry=REGISTRY,
                        input_manifest=w11.inputs("prints")[1], graph=spec)
        require(witness == digest(row) and jid == row["job_id"] == "wo-" + digest(row["definition_ref"])[:16]
                and self.artifact(row["definition_ref"]) == expected
                and self.store.get(self.graph.GRAPHS) == [jid]
                and [j["job_id"] for j in self.wo.list_jobs(self.store)] ==
                [self.jobs[n][0] for n in EDITIONS] + [jid], "parent definition")
        graph = self.graph.show(self.store, jid)["graph"]
        require(row["state"] == "QUEUED" and not row["steps"] and row["cursor"] == row["generation"] == 0
                and row["lease"] is None and self.graph.combine_blocked(row)
                and graph == row["graph"] and graph["revision"] == 1 and graph["state"] == "PENDING"
                and graph["expected_heads"] is graph["integrated"] is None and graph["combine"] == "join"
                and graph["order"] == [n["id"] for n in spec["nodes"]]
                and set(graph["nodes"]) == set(graph["order"]), "parent state")
        for node in spec["nodes"]:
            bound = graph["nodes"][node["id"]]
            child_id = None if node["id"] == "join" else self.jobs[node["id"]][0]
            require(bound["state"] == "PENDING" and bound["head"] is None and bound["child_job_id"] == child_id
                    and all(bound[k] == node[k] for k in ("deps", "child", "type")), "child binding")
        return row
