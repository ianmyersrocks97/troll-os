"""Trusted, offline G1 route decision. No model activation, transport or credentials.

Only the broker may supply admitted=True, after checking current worker and model
evidence. Persist the returned decision with the job. Never accept a decision or
an admission flag from an input packet. An identical replay yields the same hash.
"""
from base64 import urlsafe_b64encode
import csv
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve()
ROOT = HERE.parents[1]
RUNTIME = ROOT / "runtime"
PYTHON = Path("D:/Plans/hexGenieOS/runtime/python-no-build-s0-02-fix/Scripts/python.exe")
SITE = PYTHON.parents[1] / "Lib/site-packages"
RECORD = SITE / "pyyaml-6.0.4.dist-info/RECORD"
ALIASES = {"nanbeige":"g1-nanbeige-cpu", "incumbent":"g1-gptoss-cpu"}
PINS = {
    PYTHON: "21bb438c0d4a6f1f164b9a646f6ee000340185e5871180aec06db8d3f07c0082",
    RECORD: "92e62b968e39b0a53d69933ffc234208f2e69a8bc3a2c0032efbd0175edaba18",
    ROOT / "requirements.lock": "ee13041e3fe3907ba983ea052275b3200dfdb00166cfabc105d185b272f20ef1",
    ROOT / "scaffold/runner/stage_receipt.py": "bcb9e95119fa3ccad4828441ccea2f8ec18d60e02be45efc8ab9a672f56dd69e",
    ROOT / "scaffold/durable/receipt_effect.py": "bd6eb0425f2de148b1d4a194193fe6e898cfd603238df3469bcc4241d23676c8",
    ROOT / "scaffold/durable/executor_bridge.py": "b1308767e78e1ad1e6a37464fc29c38796a509778ef7c4e92797309627bb052b",
    ROOT / "scaffold/durable/executor_dependencies_20261222.json": "6f2e74603cb96815f2dd6227ad71c3ae5f5b8e83ea237115e35303ca3dd431a5",
}


def _need(ok, why):
    if not ok:
        raise ValueError(why)


def _encode(data):
    return json.dumps(data, allow_nan=False, sort_keys=True, separators=(",", ":")).encode("ascii")


def _plain(path):
    _need(path.resolve(strict=True) == path and not any(
        p.lstat().st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT for p in (path, *path.parents)),
        "indirect route path")


def _guard(home=None):
    paths = [ROOT / "STOP", ROOT / "ledger/overseer/STOP", RUNTIME / "STOP"]
    if home is not None:
        paths.append(home / "STOP")
    _need(not any(os.path.lexists(p) for p in paths), "STOP")


def _pins():
    for path, pin in PINS.items():
        _plain(path)
        _need(sha256(path.read_bytes()).hexdigest() == pin, "changed route dependency " + path.name)
    for name, digest, size in csv.reader(RECORD.read_text(encoding="utf8").splitlines()):
        if not digest:
            continue
        path = SITE / name
        _plain(path)
        raw = path.read_bytes()
        _need(len(raw) == int(size) and "sha256=" + urlsafe_b64encode(
            sha256(raw).digest()).rstrip(b"=").decode() == digest, "changed YAML dependency")


def _inputs(name, job, request_id, token_count, endpoint, admitted, artifacts_sha256=None):
    _need(type(name) is str and name in ALIASES, "unknown model")
    _need(type(job) is str and re.fullmatch(r"wo-[a-f0-9]{16}", job), "wrong job")
    _need(type(request_id) is str and re.fullmatch(r"[a-f0-9]{64}", request_id), "wrong request")
    _need(type(token_count) is int and 1 <= token_count <= 2048, "bad input count")
    _need(type(endpoint) is str and re.fullmatch(r"http://127\.0\.0\.1:40[1-9][0-9]/v1", endpoint),
          "unapproved gateway")
    _need(type(admitted) is bool, "invalid admission")
    _need(artifacts_sha256 is None or (type(artifacts_sha256) is str and
          re.fullmatch(r"[0-9a-f]{64}", artifacts_sha256)), "invalid artifacts")
    alias = ALIASES[name]
    # ContextPolicy records verified but only enforces default_available.
    # Tie both to the same admission and enforce both before returning.
    spec = dict(provider="local", endpoint=endpoint, default_available=admitted, verified=admitted,
                context_window_tokens=4096, output_reserve_tokens=128)
    policy = dict(policy_version=1, mode="enforce", models={alias:spec},
                  budget=dict(default_run_usd=0, default_task_usd=0, default_daily_usd=0),
                  context=dict(hard_dispatch_ratio=0.8, max_nested_dispatch_depth=0))
    binding = dict(alias=alias, job=job, request_id=request_id, token_count=token_count, endpoint=endpoint,
                   policy_sha256=sha256(_encode(policy)).hexdigest())
    if artifacts_sha256 is not None:
        binding["artifacts_sha256"] = artifacts_sha256
    payload = dict(task_id=job, candidates=[alias], requested_tokens=token_count, nested_depth=0,
                   input_digest=sha256(_encode(binding)).hexdigest())
    return policy, binding, payload


def _offline(event, args):
    if event == "open" and args[2] & (os.O_CREAT | os.O_APPEND | os.O_WRONLY | os.O_RDWR | os.O_TRUNC):
        raise PermissionError("read-only decision")
    if event.startswith(("socket.", "subprocess.", "os.exec", "os.spawn", "os.system", "os.startfile",
                         "os.posix_spawn", "os.remove", "os.mkdir", "os.rmdir", "os.link", "os.symlink",
                         "os.rename", "os.chmod", "os.truncate", "os.utime", "os.chdir", "os.fork", "os.kill")):
        raise PermissionError("offline decision")


def _evaluate():
    home = Path.cwd()
    _need(sys.argv[1:] == ["--internal"] and sys.flags.isolated and sys.dont_write_bytecode
          and not sys.flags.optimize and Path(sys.executable) == PYTHON and home.parent == RUNTIME
          and re.fullmatch(r"g1-route-[a-z0-9_]{8}", home.name), "isolated policy home required")
    _guard(home)
    _plain(home)
    _pins()
    sys.pycache_prefix = str(home / "no-cache")
    sys.addaudithook(_offline)
    sys.path.insert(0, str(ROOT))
    from scaffold.runner.stage_receipt import _gateway_module
    # The reviewed bridge checks the entire import closure against its pinned
    # manifest and verifies the exact HIVE policy and gateway module identities.
    m = _gateway_module()
    policy, binding, payload = _inputs(*json.loads(sys.stdin.buffer.read(1024)))
    path = home / "policy.yaml"
    _plain(path)
    _need(path.read_bytes() == _encode(policy), "changed route policy")
    cfg = m.ContextPolicy(policy_path=path, store_root=home)
    alias = binding["alias"]
    model = cfg.model(alias)
    admitted = policy["models"][alias]["verified"]
    _need(_encode(cfg._raw) == _encode(policy) and model.default_available is admitted
          and model.verified is admitted and model.endpoint == binding["endpoint"]
          and model.cost_usd(binding["token_count"], 128) == 0 and not cfg.dry_run,
          "policy did not match the admission")
    req = m.DecisionRequest(m.DecisionKind.MODEL_ROUTE, payload)
    _guard(home)
    answer = m.DecisionGateway(cfg).decide(req)
    _guard(home)
    _need(type(answer) is m.Decision and answer.kind is req.kind and answer.inputs_sha256 == req.sha256()
          and answer.policy_version == 1 and path.read_bytes() == _encode(policy), "unbound decision")
    if answer.outcome != "BLOCKED":
        _need(admitted and answer.outcome == alias and answer.evidence == (alias,), "unexpected route")
        answer.enforce()
    sys.stdout.buffer.write(_encode(dict(decision=answer.as_dict(), decision_sha256=answer.sha256())))


def decide(name, job, request_id, token_count, endpoint, *, admitted=False, artifacts_sha256=None):
    """Return a job-bound decision. Exceptions, STOP or permitted=False forbid dispatch."""
    args = [name, job, request_id, token_count, endpoint, admitted, artifacts_sha256]
    policy, binding, payload = _inputs(*args)
    _guard()
    _pins()
    RUNTIME.mkdir(exist_ok=True)
    _plain(RUNTIME)
    with tempfile.TemporaryDirectory(prefix="g1-route-", dir=RUNTIME) as tmp:
        home = Path(tmp)
        _plain(home)
        _guard(home)
        env = dict.fromkeys(("HOME", "USERPROFILE", "TEMP", "TMP", "APPDATA", "LOCALAPPDATA", "HIVE_STATE_DIR"), tmp)
        env.update(SYSTEMROOT=r"C:\Windows", WINDIR=r"C:\Windows", PATH=str(PYTHON.parent) + r";C:\Windows\System32",
                   DO_NOT_TRACK="1", DBOS_DISABLE_TELEMETRY="true", OTEL_SDK_DISABLED="true")
        path = home / "policy.yaml"
        with path.open("xb") as stream:
            stream.write(_encode(policy))
        proc = subprocess.run([str(PYTHON), "-IB", str(HERE), "--internal"], input=_encode(args),
                              cwd=home, env=env, capture_output=True, timeout=35)
        _guard(home)
        _need(not proc.returncode and not proc.stderr and len(proc.stdout) < 4096, "policy evaluation failed")
        _plain(path)
        _need(path.read_bytes() == _encode(policy), "route policy changed")
        reply = json.loads(proc.stdout)
        _need(type(reply) is dict and reply.keys() == {"decision", "decision_sha256"}
              and _encode(reply) == proc.stdout, "invalid route response")
        raw = reply["decision"]
        expected = sha256(_encode(dict(kind="MODEL_ROUTE", payload=payload))).hexdigest()
        _need(type(raw) is dict and raw.keys() == {"schema_version", "kind", "outcome", "reasons",
                                                   "inputs_sha256", "policy_version", "evidence"}
              and raw["schema_version"] == "hive-decision-gateway-v1" and raw["kind"] == "MODEL_ROUTE"
              and raw["inputs_sha256"] == expected and type(raw["policy_version"]) is int
              and raw["policy_version"] == 1 and type(raw["reasons"]) is list and 1 <= len(raw["reasons"]) <= 4
              and all(type(v) is str and 0 < len(v) <= 160 for v in raw["reasons"])
              and reply["decision_sha256"] == sha256(_encode(raw)).hexdigest(), "decision digest mismatch")
        allowed = (admitted and raw["outcome"] == binding["alias"] and raw["evidence"] == [binding["alias"]]
                   and raw["reasons"] == ["lowest estimated cost $0.000000 among 1 eligible"])
        _need(allowed or (raw["outcome"] == "BLOCKED" and raw["evidence"] == []), "unexpected policy outcome")
    _guard()
    return dict(**binding, **reply, binding=payload["input_digest"], permitted=allowed)


if __name__ == "__main__":
    _evaluate()
