"""W07 offline candidate review. No dispatch, grant, reservation or transport.

Trusted driver owns the fixture, decision module and observations. Only the
one-shot check consumes request data. Run via the isolated, pinned launcher.
"""
from dataclasses import dataclass, asdict
from hashlib import sha256
import json
from pathlib import Path
import time

import check_model_profiles as profiles
from check_s0_05_routes import DEFAULT, SECOND, INC, ALT, parse, require, same


ALIAS = "incumbent"
NAMES = (DEFAULT, ALIAS, SECOND)
PACKET = profiles.ROOT / "ledger/overseer/packets/W07-PREFLIGHT/a1"
ANCHOR = "a598fb5620752a75d72b7c758af6a9815de3df2f8e0427fdc22fb74f0459d44d"


def encode(obj):
    return json.dumps(obj, allow_nan=False, sort_keys=True, separators=(",", ":")).encode("ascii")


def historic(report, whole, independent):
    """Use only the pinned W07 records, never the GGUF reader or a live probe."""
    configured = report["configured"]
    pair = report["profiles"]
    require(whole.keys() == pair.keys() == independent.keys() == {"incumbent", "nanbeige"}
            and configured.keys() == {"gateway", "default_order", *pair}
            and configured["gateway"] == "LiteLLM"
            and configured["default_order"] == [DEFAULT, SECOND], "pair/order")
    require(same(report["current"], dict.fromkeys(
        ("context", "eligibility", "health", "process", "reasoning", "recovery",
         "served_by", "switching")) | {"execution": "NOT_RUN"})
        and report["s0_05"]["status"] == "BLOCKED"
        and report["s0_05"]["new_execution"] == "NOT_RUN", "invented runtime")
    aliases = {}
    for key, names, model in ((ALIAS, [DEFAULT, ALIAS], INC), ("nanbeige", [SECOND], ALT)):
        conf, row, info = configured[key], whole[key], pair[key]
        require(conf["aliases"] == names and conf["model"] == model
                and conf["backend_id"] == model.removeprefix("openai/")
                and same(conf["configured_context"], None if key == ALIAS else 4096), "alias")
        require(row.keys() == independent[key].keys()
                and all(same(row[k], value) for k, value in independent[key].items() if k != "seconds")
                and same(profiles.profile(key, row, info), info), "artifact")
        for name in names:
            aliases[name] = (row["sha256"], row["revision"], conf["backend_id"])
    require(aliases[DEFAULT][0] != aliases[SECOND][0], "substituted alternate")
    # No evidence of a current deployment, effective window, lease or policy.
    # Count an alias of the dropped primary only once, regardless of labels.
    return dict(status="NO_ALTERNATIVE", primary=DEFAULT, execution="NOT_RUN",
                current_eligibility=None, artifacts=aliases,
                exclusions={name: ("SAME_ARTIFACT" if identity == aliases[DEFAULT]
                                   else "CURRENT_EVIDENCE_UNKNOWN")
                            for name, identity in aliases.items() if name != DEFAULT})


def policy_bytes():
    common = dict(provider="local", endpoint="http://127.0.0.1:4000/v1",
                  context_window_tokens=4096, output_reserve_tokens=1024, default_available=True)
    policy = dict(policy_version=1, models={DEFAULT: dict(common, verified=False),
                                           SECOND: dict(common, verified=True)},
                  budget=dict(default_run_usd=0, default_task_usd=0, default_daily_usd=0),
                  context=dict(hard_dispatch_ratio=0.8))
    return json.dumps(policy, sort_keys=True).encode("ascii")


def guard(deadline, root):
    require(time.monotonic() < deadline, "deadline")
    for path in (profiles.ROOT / "STOP", profiles.ROOT / "ledger/overseer/STOP",
                 PACKET / "STOP", root / "STOP"):
        try:
            path.lstat()
        except FileNotFoundError:
            continue
        raise ValueError("STOP")


# Labels in a separate, finite synthetic fixture. They make no statement
# about the identities behind the historic LiteLLM aliases.
PRIMARY = ("fixture-primary", "slot-1")
ALTERNATE = ("fixture-second", "slot-2")
IDENTITIES = {DEFAULT: PRIMARY, ALIAS: PRIMARY, SECOND: ALTERNATE}


@dataclass(frozen=True, slots=True)
class Observation:
    artifact: str
    deployment: str | None
    verified: bool
    available: bool
    observed: int
    expires: int
    window: int | None


def validate(obs):
    if obs is None:
        return
    require(type(obs) is Observation and type(obs.artifact) is str
            and obs.artifact in (PRIMARY[0], ALTERNATE[0])
            and (obs.deployment is None or type(obs.deployment) is str
                 and obs.deployment in (PRIMARY[1], ALTERNATE[1]))
            and type(obs.verified) is bool and type(obs.available) is bool
            and type(obs.observed) is type(obs.expires) is int
            and 0 <= obs.observed < obs.expires <= obs.observed + 60 < 2**63
            and (obs.window is None or type(obs.window) is int and 0 < obs.window <= 4096),
            "bad observation")


def result_for(policy, answer, name, inputs, obs, now):
    """Never choose a second candidate. Report only the requested comparison."""
    if name == ALIAS:
        return "PRIMARY_ALIAS"
    if answer.outcome == "BLOCKED":
        return "POLICY_DENIED"
    spec = policy.model(name)
    if not spec.verified:
        return "POLICY_UNVERIFIED"
    if obs is None or obs.deployment is None:
        return "DEPLOYMENT_UNKNOWN"
    if (obs.artifact, obs.deployment) != IDENTITIES[name] or obs.artifact == PRIMARY[0]:
        return "WRONG_IDENTITY"
    if not obs.verified:
        return "UNVERIFIED"
    if not obs.observed <= now < obs.expires:
        return "STALE"
    if not obs.available:
        return "UNAVAILABLE"
    if obs.window is None:
        return "CONTEXT_UNKNOWN"
    if inputs * 5 > spec.context_window_tokens * 4:
        return "INPUT_LIMIT"
    if inputs + spec.output_reserve_tokens > min(obs.window, spec.context_window_tokens):
        return "OVER_RESERVE"
    return "TEST_ONLY_PROPOSAL"


class Fixture:
    """A single private test policy and its original, unchanged budget."""

    def __init__(self, module, deadline):
        self.root = Path.cwd()
        self.path = self.root / "policy.yaml"
        self.module, self.deadline = module, deadline
        self.sequence = 0
        require(self.root.parent == PACKET and self.root.resolve() == self.root, "scratch")
        self.original = profiles.snapshot(self.path)
        require(self.original[1][1] == len(policy_bytes()), "policy length")
        self._file()
        policy = self.policy = module.ContextPolicy(policy_path=self.path, store_root=self.root)
        require(same(policy._raw, parse(policy_bytes())), "unrecognized policy")
        self.gateway = module.DecisionGateway(policy)
        self.initial = encode(policy.snapshot())
        self.ready()

    def _file(self):
        guard(self.deadline, self.root)
        require(profiles.snapshot(self.path) == self.original
                and self.path.read_bytes() == policy_bytes(), "changed policy")

    def ready(self):
        self._file()
        require(self.gateway.policy is self.policy and encode(self.policy.snapshot()) == self.initial
                and not self.policy.is_emergency_stopped(), "policy drift")

    def decide(self, name, inputs, *, price=None, binding=None):
        require(type(name) is str and name in NAMES and type(inputs) is int and 1 <= inputs <= 4097
                and (price is None or type(price) is int and price == 0
                     or type(price) is float and price == 0.001), "fixture only")
        task = "w07-public-sweep" if price is None else "w07-public-probe"
        payload = dict(task_id=task, candidates=[name], requested_tokens=inputs)
        if price is not None:
            payload["estimated_cost_usd"] = price
        if binding is not None:
            require(type(binding) is bytes and len(binding) == 32, "host digest")
            payload.update(task_id="w07-test-only", input_digest=binding.hex())
        m = self.module
        req = m.DecisionRequest(m.DecisionKind.MODEL_ROUTE, payload)
        expected = req.sha256()
        self.ready()
        ans = self.gateway.decide(req)
        self.ready()
        require(type(ans) is m.Decision and ans.kind is req.kind is m.DecisionKind.MODEL_ROUTE
                and type(ans.inputs_sha256) is str and expected == ans.inputs_sha256 == req.sha256()
                and type(ans.policy_version) is int and ans.policy_version == 1
                and type(ans.outcome) is str and ans.outcome in (name, "BLOCKED")
                and type(ans.reasons) is tuple and 1 <= len(ans.reasons) <= 4
                and all(type(s) is str and 0 < len(s) <= 160 for s in ans.reasons)
                and type(ans.evidence) is tuple and all(type(s) is str for s in ans.evidence)
                and ans.evidence == (() if ans.outcome == "BLOCKED" else (name,)), "bad decision")
        if ans.outcome != "BLOCKED":
            require(name != ALIAS and (price is None or price == 0)
                    and ans.reasons == ("lowest estimated cost $0.000000 among 1 eligible",),
                    "unexpected proposal")
        return ans


class Review:
    """One comparison after a simulated primary loss. The host owns all state."""

    def __init__(self, fixture, candidate, inputs, primary, observation, now, budget_end):
        fixture.ready()
        require(type(candidate) is str and candidate in NAMES
                and type(inputs) is int and 1 <= inputs <= 4097, "scope")
        self.host = fixture
        self.primary, self.observation = primary, observation
        self.now, self.budget_end = now, budget_end
        fixture.sequence += 1
        self.request = encode(dict(candidate=candidate, inputs=inputs, reserve=1024,
                                   challenge=f"{fixture.root.name}-{fixture.sequence}"))
        self.binding = self._digest()
        self.pending, self.revoked = True, False

    def revoke(self):
        self.revoked = True
        self.pending = False

    def _digest(self):
        for obs in (self.primary, self.observation):
            validate(obs)
        require(type(self.now) is type(self.budget_end) is int
                and 0 <= self.now < 2**63 and 0 <= self.budget_end < 2**63, "time")
        return sha256(encode(dict(request=parse(self.request), policy=sha256(policy_bytes()).hexdigest(),
                                  probe=ANCHOR, identities=IDENTITIES, now=self.now, budget_end=self.budget_end,
                                  primary=asdict(self.primary) if self.primary else None,
                                  observed=asdict(self.observation) if self.observation else None))).digest()

    def check(self, data):
        if not self.pending:
            return dict(status="NO_ALTERNATIVE", reason="REVOKED_OR_REPLAY")
        # Consume even failed attempts. Revocation is checked again at return.
        self.pending = False
        try:
            require(type(data) is bytes and 0 < len(data) <= 256 and data == self.request
                    and self._digest() == self.binding, "challenge")
            self.host.ready()
            if self.now >= self.budget_end:
                return dict(status="NO_ALTERNATIVE", reason="BUDGET_EXPIRED")
            p = self.primary
            if (p is None or (p.artifact, p.deployment) != PRIMARY or not p.verified
                    or not p.observed <= self.now < p.expires or p.available):
                return dict(status="NO_ALTERNATIVE", reason="PRIMARY_LOSS_UNCONFIRMED")
            req = parse(data)
            name, inputs = req["candidate"], req["inputs"]
            require(same(req["reserve"], self.host.policy.model(SECOND).output_reserve_tokens), "reserve")
            answer = self.host.decide(name, inputs, binding=self.binding)
            reason = result_for(self.host.policy, answer, name, inputs, self.observation, self.now)
            status = "TEST_ONLY_PROPOSAL" if reason == "TEST_ONLY_PROPOSAL" else "NO_ALTERNATIVE"
            row = dict(status=status, reason=reason, binding=self.binding.hex(),
                       request=answer.inputs_sha256, decision=answer.sha256(), outcome=answer.outcome)
            self.host.ready()
            require(self.binding == self._digest() and not self.revoked, "expired")
            return row
        except Exception:
            return dict(status="NO_ALTERNATIVE", reason="REFUSED")
