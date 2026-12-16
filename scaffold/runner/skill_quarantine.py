"""W26 isolated synthetic trial. Only receive() consumes untrusted bytes.

One trusted driver owns the W04 host, approvals, fixture inputs and ephemeral
issuer. Never expose the driver, key, grant or file bindings to an importer.
"""
import json
import os
import secrets
import time
from contextlib import ExitStack
from dataclasses import dataclass

from scaffold.runner import file_primitives as files, stage_receipt as stage, site_recipe as w11
from scaffold.runner.site_recipe import canonical, digest, sha

PROOF = w11.LEDGER / "packets/W11/a1"
PINS = {
    "integration.json": "fbcddcf80d8228d02bc757ac9bf53d7fef1b81f8c514aae33d71e501c29ae2e5",
    "review.md": "a0ca4f4e2ba9529d43de0e261a8953cb6ebbdc3582ed5211e6be76ab934c6d04",
    "after-test.log": "82e310c5314f4a58e2843e5e1b810cc69f90c44979f3959d01113ff0ccf06379",
    "s9-recipe-baseline.json": "7512cd8f5d02cf9d7b7748cbcdf4d8b6fc5fbe397d2a613e1d6ba92e2aa279dd",
}
APP = "W26-local-preview-only"
SOURCE = "synthetic-development-test-issuer"
WORK = "HX-W26-QUARANTINE"
SCOPE = digest([APP, SOURCE, WORK, PINS, w11.PINS])
MAX_BODY, MAX_ZIP = 1024, 1536
MAX_OPS, MAX_INPUT, WALL_S = 48, 48 * 1024, 15


def require(value):
    if not value:
        raise ValueError("denied")


def running():
    for stop in (w11.BASE / "STOP", w11.LEDGER / "STOP"):
        try:
            stop.lstat()
        except FileNotFoundError:
            continue
        raise SystemExit(1)


def qualify(rows, baseline):
    """Reconcile the integrated proof. Queued, paused and same-input runs add no votes."""
    origin, paused, final = rows
    first, middle, last = (row["facts"] for row in rows)
    a, b = first["source"], last["transfer"]
    recipe = origin["checkpoint"]["recipe"]
    require(baseline["schema"] == "hive-typed-recipe-v1" and baseline["verified"] is True
            and baseline["replay_identical"] is True and baseline["model_calls"] == 0
            and baseline["accounting"] == "HIVE_RESOURCE_FIXTURE=1"
            and baseline["stages"] == first["stages"] == w11.skill()["stages"])
    for row, phase, attempts, terminal in zip(rows, ("original", "transfer", "resume"), (2, 3, 4), (1, 1, 2)):
        require(row["phase"] == phase and row["fixture"] is True and row["denied"] == []
                and row["checkpoint"]["recipe"] == recipe and row["receipts"]["chain_ok"] is True
                and (row["receipts"]["attempts"], row["receipts"]["terminal"]) == (attempts, terminal))
    require(first["queued_rejected"] is True and first["replay_votes"] == 1
            and middle["paused_rejected"] is True and middle["stop_held"] is True
            and middle["first_invocation"] == b["invocations"][0] and last["recovered"] == b["job"]
            and last["replay"] == "unchanged" and last["substitutions_refused"] == 5)
    for sighting, edition in ((a, "prints"), (b, "glass")):
        manifest, *assets = w11.SCOPES[edition]
        require(sighting["edition"] == edition and sighting["input"] == manifest
                and final["checkpoint"]["jobs"][edition] == [sighting["job"], sighting["record"]]
                and sighting["attempts"] == [1, 1] and sighting["usage"]["model_calls"] == 0
                and sighting["coverage"] == dict(css_files_examined=assets[:1], css_url_level=True)
                and sorted(sighting["archive"]["paths"]) == sorted(["index.html", *assets])
                and sorted((r["path"], r["status"]) for r in sighting["references"])
                == sorted((name, "present") for name in assets))
    require(origin["checkpoint"]["jobs"]["prints"] == final["checkpoint"]["jobs"]["prints"]
            and paused["checkpoint"]["jobs"]["glass"][0] == b["job"]
            and a["recipe_ref"] is None and b["recipe_ref"] == recipe and b["binding"]
            and a["projection"] == b["projection"] and a["revision"] == b["revision"]
            and all(a[k] != b[k] for k in ("job", "record", "edition", "input", "goal", "definition"))
            and all(a["outputs"][i] != b["outputs"][i] for i in (0, 1)))
    count = len({a["job"], b["job"]})
    require(w11.classification(count, True) == last["classification"] == "candidate")
    return count, [digest([recipe, item]) for item in (a, b)]


def inventory():
    running()
    evidence = {}
    for name, expected in PINS.items():
        data = w11.read(PROOF / name, 65536)
        require(sha(data) == expected)
        evidence[name] = data
    integration = json.loads(evidence["integration.json"])
    baseline = json.loads(evidence["s9-recipe-baseline.json"])
    review = evidence["review.md"].decode().splitlines()
    after = integration["after"]
    require(integration["id"] == "W11" and review[0] == "ACCEPT"
            and "built_sha=" + integration["built_commit"] in review[1]
            and all(r["exit"] == 0 and r["revision"] == integration["commit"] for r in after.values())
            and after["test"]["sha256"] == PINS["after-test.log"] and after["test"]["log"] == "after-test.log"
            and after["fallback"]["exit"] == baseline["exit"] == 0)
    *lines, summary = evidence["after-test.log"].splitlines()
    require(len(lines) == 3 and json.loads(summary)["activation"] == "NOT_RUN")
    rows = []
    for line, phase in zip(lines, (b"original", b"transfer", b"resume")):
        result, name, raw = line.split(b" ", 2)
        require(result == b"PASS" and name == phase)
        rows.append(json.loads(raw))
    count, proofs = qualify(rows, baseline["evidence"]["result"])
    spec = w11.skill()
    body = canonical(dict(application=APP, source=SOURCE, scope=spec["scope"],
                          name=w11.SKILL.name, version=spec["version"], capability=spec["id"],
                          candidate="trace-only", sightings=count, proof_sha256=proofs,
                          evidence_sha256=SCOPE, license="review-required", permitted_operations=[],
                          can_promote=spec["X02"]["can_promote"], credit=False, trusted_for_use=False))
    require(len(body) <= MAX_BODY)
    return body


@dataclass(frozen=True, slots=True)
class Anchor:
    public_key: object
    expires_ns: int
    application: str = APP
    source: str = SOURCE
    revoked: bool = False

    def check(self):
        require(self.application == APP and self.source == SOURCE and self.revoked is False
                and type(self.expires_ns) is int and time.time_ns() < self.expires_ns < 2**63)


@dataclass(frozen=True, slots=True)
class Verdict:
    """Trusted host observation for an exact immutable archive. Never deserialize from the archive."""
    kind: str
    archive: str
    passed: bool


class Trial:
    """Trusted single-use test host. Only an authenticated inventory digest can be retained."""

    def __init__(self, host, anchor, observe, assess, *, injection=None, malware=None):
        self.host, self.anchor = host, anchor
        self._busy = False
        self._scanners = (injection, malware)
        self._approval = self._receiving = None
        self.observe, self.assess = observe, assess
        self.deadline = time.monotonic() + WALL_S
        self.grant = self._issued = self.exported = self.quarantine = None
        self.closed = False
        self.ops = self.input_bytes = self.imports = self.transfers = self.staged = self.verified = 0
        self.verify_ns = 0

    def authorize(self, opt_in):
        """Explicit trusted driver action. No credentials or authorizations in the wire format."""
        running()
        require(opt_in is True and self.grant is None and not self.closed)
        self.grant = stage.Grant(WORK, "local_preview", self.host._root / "preview", SCOPE,
                                 time.time_ns() + WALL_S * 10**9)
        self._issued = self.grant
        self._check("consent")
        return self.grant

    def approve_import(self, digest, opt_in):
        """Separate host decision after export. The wire cannot supply a scanner or a grant."""
        self._check("approve_import")
        require(opt_in is True and type(digest) is str and digest == self.exported
                and self._approval is None and not self.imports and not self._busy)
        self._approval = stage.Grant(WORK, "quarantine", self.host._root / "preview",
                                     digest, self.grant.expires_ns)
        return self._approval

    def _permission(self):
        grant = self._approval
        require(type(grant) is stage.Grant and grant is self._receiving and grant.active()
                and grant.input_digest == self.exported and grant.operation == "quarantine"
                and grant.work_id == WORK and grant.destination == self.host._root / "preview"
                and grant.vault_ref is None and grant.expires_ns == self.grant.expires_ns)

    def _scan(self, raw):
        injection, malware = self._scanners
        require(callable(injection) and callable(malware) and injection is not malware)
        for kind, scanner in (("injection", injection), ("malware", malware)):
            self._check(kind)
            result = scanner(raw)
            self._check(kind + "_complete")
            require(type(result) is Verdict and type(result.kind) is str and result.kind == kind
                    and type(result.archive) is str and result.archive == sha(raw)
                    and result.passed is True)

    def _pause(self):
        if self._approval is not None:
            self._approval.revoke()
            self._approval = None
        if self._issued:
            self._issued.revoke()
        self._issued = self.grant = self.quarantine = None

    def withdraw(self):
        self._pause()
        self.exported = None
        self.closed = True

    def _begin(self, phase):
        if self.ops >= MAX_OPS:
            self.withdraw()
            raise ValueError("denied")
        self.ops += 1
        self._check(phase)

    def _check(self, phase):
        running()
        try:
            g = self.grant
            require(not self.closed and g is self._issued and type(g) is stage.Grant and g.active()
                    and (g.work_id, g.operation, g.destination, g.input_digest, g.vault_ref)
                    == (WORK, "local_preview", self.host._root / "preview", SCOPE, None)
                    and self.ops <= MAX_OPS and time.monotonic() < self.deadline
                    and os.environ.get("HIVE_RESOURCE_FIXTURE") == "1")
            self.anchor.check()
            self.host._check(g)
            idle, foreground, private_memory, sample = self.observe(phase)
            require(idle is True and foreground is False and private_memory is False
                    and self.assess(sample) is None and time.monotonic() < self.deadline)
            self.anchor.check()
            self.host._check(g)
            require(not self.closed and g is self.grant is self._issued and g.active())
            if self._receiving is not None:
                self._permission()
            running()
        except Exception:
            self._pause()
            if self.imports:
                self.withdraw()
            raise ValueError("denied") from None

    def _transfer(self, operation, members):
        self._check("stage")
        require(self.transfers < 2)
        self.transfers += 1
        with ExitStack() as cleanup:
            directory = self.host._root / ("files-" + secrets.token_hex(8))
            directory.mkdir()
            cleanup.callback(directory.rmdir)
            source = directory / "source"
            source.mkdir()
            cleanup.callback(source.rmdir)
            for name, data in members:
                require(name in ("inventory.json", "proof.sig", "archive.zip"))
                require(self.staged + len(data) <= MAX_BODY + 64 + MAX_ZIP)
                self._check("write")
                target = source / name
                with target.open("xb") as stream:
                    cleanup.callback(target.unlink)
                    self.staged += stream.write(data)
            manifest = tuple((name, sha(data)) for name, data in members)
            request = dict(operation=operation, work_id=WORK, capability="HIVE-023", argument="")
            grant = stage.Grant(WORK, operation, directory / "result",
                                files.input_digest(directory, manifest, request), self.grant.expires_ns)
            cleanup.callback(grant.revoke)
            self._check("submit")
            bound = self.host.bind_files(directory=directory, grant=grant, manifest=manifest)
            answer = bound(request)
            self._check("result")
            require(type(answer) is files.Result and answer.operation == operation
                    and answer.capability == "HIVE-023" and not grant.destination.exists())
            return answer.value

    def export(self, signer):
        self._begin("export")
        require(self.exported is None)
        body = inventory()
        self._check("sign")
        signature = signer.sign(body)
        self.anchor.public_key.verify(signature, body)
        members = (("inventory.json", body), ("proof.sig", signature))
        raw = self._transfer("file_pack", members)
        require(len(raw) <= MAX_ZIP and files._unpack(raw) == members)
        self._check("exported")
        self.exported = sha(raw)
        return raw

    def receive(self, raw):
        """No extracted paths, caller keys or flexible JSON. Compare exact authenticated bytes."""
        if self._busy:
            return "denied"
        self._busy = True
        try:
            self._begin("receive")
            self._receiving = self._approval
            self._permission()
            require(self.exported and type(raw) is bytes and 0 < len(raw) <= MAX_ZIP)
            require(self.input_bytes + len(raw) <= MAX_INPUT)
            self.input_bytes += len(raw)
            start = time.perf_counter_ns()
            try:
                members = files._unpack(raw)
                (name, body), (proof, signature) = members
                require((name, proof) == ("inventory.json", "proof.sig")
                        and len(body) <= MAX_BODY and len(signature) == 64)
                self._check("verify")
                self.anchor.public_key.verify(signature, body)
                self.verified += 1
                require(body == inventory() and sha(raw) == self.exported)
            finally:
                self.verify_ns += time.perf_counter_ns() - start
            self._check("authenticated")
            try:
                self._scan(raw)
            except Exception:
                self._receiving.revoke()
                raise
            if self.quarantine is not None:
                require(self.quarantine == sha(body))
                return "unchanged"
            require(self.imports == 0 and self._transfer("file_unpack", (("archive.zip", raw),)) == members)
            self._check("quarantine")
            self.quarantine = sha(body)
            self.imports += 1
            return "quarantined"
        except Exception:
            if self._receiving is not None and not self._receiving.active():
                if self.imports:
                    self.withdraw()
                else:
                    self._pause()
            return "denied"
        finally:
            self._receiving = None
            self._busy = False
