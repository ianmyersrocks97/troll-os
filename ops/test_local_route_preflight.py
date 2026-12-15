"""Windows Python 3.11 -IB ops/test_local_route_preflight.py test|contract|security."""
from copy import deepcopy
from dataclasses import replace
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import sys
import tempfile
import time
from unittest.mock import patch


ROOT = Path("D:/hive-work/hx-resume-20261213/integration")
PACKETS = ROOT / "ledger/overseer/packets"
PACKET = PACKETS / "W07-PREFLIGHT/a1"
PYTHON = Path("D:/Plans/hexGenieOS/runtime/python-no-build-s0-02-fix/Scripts/python.exe")
SCRIPT = ROOT / "ops/test_local_route_preflight.py"
LIMIT = time.monotonic() + 60
PINNED = {
    "ops/check_model_profiles.py": "cc4e0aadc9a2dcab82ab19f0090cede78d8f1193e201c9c5abcb69bdd19bace9",
    "ops/check_s0_05_routes.py": "0121fb94829d30e282beaa57d0947f67954abe2f8e51b3fb5a7ad46b763cda45",
    "decisions/D16.md": "77ce4c2118d3c945b4f3ae31b6f1bfef9624c8f488f485290e84c8232447c201",
    "decisions/OWNER_2026-12-12.md": "43b52da1807bd761f32a681b2b009d03f4aa85f2bc2b2f2a816a92007cf935cd",
    "evals/hive_sql/data/shop.sqlite": "ddfc5b95960cdd83ff0e11d534a63225a613704443792fb8ef2ebed6d265a392",
}


def read(path, digest=None, *, hash_only=False):
    for component in reversed(path.parents):
        info = component.lstat()
        assert stat.S_ISDIR(info.st_mode) and not info.st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT
    info = path.lstat()
    assert stat.S_ISREG(info.st_mode) and not info.st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT
    assert info.st_nlink == 1 and 0 < info.st_size < 2**20
    with path.open("rb") as f:
        assert os.path.samestat(os.fstat(f.fileno()), info)
        raw = f.read(2**20)
        assert len(raw) == info.st_size and os.path.samestat(path.lstat(), info)
    if digest is not None:
        assert sha256(raw).hexdigest() == digest
    return (info.st_dev, info.st_ino, info.st_mtime_ns, sha256(raw).digest()), None if hash_only else raw


def inputs():
    """Only paths from this script and the two digest-pinned manifests."""
    p.guard(LIMIT, PACKET)
    stamps = {}

    def saved(path, digest=None, *, hash_only=False):
        stamps[path], blob = read(path, digest, hash_only=hash_only)
        return blob

    probe = p.parse(saved(PACKETS / "W07/a1/s9-route-reserve.json", p.ANCHOR))
    for path in (SCRIPT, ROOT / "ops/local_route_preflight.py"):
        saved(path)
    for name, digest in (PINNED | probe["source_pins"]).items():
        saved(ROOT / name, digest, hash_only=True)
    w05 = p.parse(saved(PACKETS / "W05/a1/s9-dbos-preflight.json",
                        "a64a36da34d3a589767192f1e24db8054a77cb1eb0f539ed207dcffc29723cc7"))
    assert PYTHON == Path(w05["python"]) and w05["interpreter_sha256"] == probe["interpreter_sha256"]
    saved(PYTHON, w05["interpreter_sha256"], hash_only=True)
    saved(ROOT / "requirements.lock", w05["lock_sha256"], hash_only=True)
    for key, pin in w05["records"].items():
        saved(PYTHON.parents[1] / "Lib/site-packages" / key / "RECORD", pin["record_hash"], hash_only=True)
    logs = {}
    for lane, record in probe["records"].items():
        raw = {k: saved(PACKETS / lane / "a1" / k, v) for k, v in record["hashes"].items()}
        review = raw.pop("review.md").splitlines()
        assert review[0] == b"ACCEPT" and review[1].endswith(b"built_sha=" + record["built"].encode())
        accepted = p.parse(raw.pop("integration.json"))
        assert accepted["id"] == lane and accepted["built_commit"] == record["built"]
        assert accepted["commit"] == record["merged"]
        for filename in raw:
            check = accepted["after"][filename[6:-4]]
            assert check["revision"] == record["merged"] and check["log"] == filename
            assert check["sha256"] == record["hashes"][filename] and p.same(check["exit"], 0)
        logs[lane] = raw
    prior = logs["W07-PROFILE"]
    identity = "ledger/overseer/packets/W07/a1/s9-model-identity.json"
    verified = p.parse(saved(ROOT / identity, probe["source_pins"][identity]))
    assert verified["runtime"] == "NOT_RUN"
    for config in (p.profiles.GATEWAY, p.profiles.SWAP):
        assert verified["inputs"][config] == probe["source_pins"][config]
    history = (p.parse(prior["after-test.log"].splitlines()[1]),
               p.parse(prior["after-whole-files.log"]), verified["observed"][1]["evidence"])
    return stamps, probe, history


def launch(group):
    assert Path.cwd().resolve() == ROOT and PACKET.resolve() == PACKET
    start = time.perf_counter()
    with tempfile.TemporaryDirectory(dir=PACKET, prefix="w07-") as tmp:
        assert Path(tmp).resolve() == Path(tmp)
        env = dict.fromkeys(("TMP", "TEMP", "APPDATA", "LOCALAPPDATA", "USERPROFILE", "HOME",
                             "XDG_CACHE_HOME", "XDG_CONFIG_HOME", "XDG_DATA_HOME", "HIVE_STATE_DIR"), tmp)
        env.update(SYSTEMROOT=r"C:\Windows", WINDIR=r"C:\Windows", PATH=str(PYTHON.parent) + r";C:\Windows\System32",
                   HIVE_RESOURCE_FIXTURE="1", DBOS_DISABLE_TELEMETRY="true", DO_NOT_TRACK="1",
                   OTEL_SDK_DISABLED="true", PYTHONDONTWRITEBYTECODE="1")
        before = inputs()[0]
        p.guard(LIMIT, PACKET)
        child = subprocess.run([str(PYTHON), "-IB", str(SCRIPT), group, "--child"], env=env, cwd=tmp,
                               timeout=65, stdin=subprocess.DEVNULL, capture_output=True)
        assert inputs()[0] == before
        assert not child.stderr and len(child.stdout) < 32768
        for line in child.stdout.decode("ascii").splitlines():
            assert re.fullmatch(r"(?:PASS|FAIL|ROW|SWEEP|HISTORY) [a-zA-Z0-9=_. -]{1,550}", line)
            print(line)
        assert child.returncode == 0 and child.stdout.endswith(f"PASS {group}\r\n".encode())
    assert not Path(tmp).exists()
    print("PASS pins cleanup unchanged NOT_RUN seconds", round(time.perf_counter() - start, 3))


def fence(event, args):
    if event == "open":
        path, mode, flags = args
        if (any(c in (mode or "") for c in "wax+")
                or (flags or 0) & (os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_APPEND | os.O_TRUNC)):
            if path in (str(Path.cwd() / "policy.yaml"), str(Path.cwd() / "STOP")):
                return
            raise PermissionError
    if event == "os.remove" and args[0] in (str(Path.cwd() / "STOP"), str(Path.cwd() / "policy.yaml")):
        return
    if event.startswith(("socket.", "subprocess.", "os.exec", "os.spawn", "os.system", "os.startfile",
                         "os.posix_spawn", "os.remove", "os.mkdir", "os.rmdir", "os.link", "os.symlink",
                         "os.rename", "os.chmod", "os.truncate", "os.utime", "os.chdir", "os.putenv",
                         "os.unsetenv", "winreg.", "os.fork", "os.kill", "os.chown")):
        raise PermissionError


def trial(name=None, n=3072, **changes):
    defaults = dict(primary=p.Observation(*p.PRIMARY, True, False, 90, 120, None),
                    observation=p.Observation(*p.ALTERNATE, True, True, 95, 115, 4096),
                    now=100, budget_end=110)
    return p.Review(host, name or p.SECOND, n, **(defaults | changes))


def inspect_case(review, reason):
    result = review.check(review.request)
    expected = reason if reason == "TEST_ONLY_PROPOSAL" else "NO_ALTERNATIVE"
    assert (result["status"], result["reason"]) == (expected, reason)
    assert review.check(review.request) == dict(status="NO_ALTERNATIVE", reason="REVOKED_OR_REPLAY")
    request = p.parse(review.request)
    print("ROW", request["candidate"], request["inputs"], request["reserve"], reason,
          result.get("outcome", "none"), result.get("binding", "-"),
          result.get("request", "-"), result.get("decision", "-"))
    return result


def test():
    models = list(host.policy.models.values())
    assert all(m.provider == "local" and m.endpoint == "http://127.0.0.1:4000/v1"
               and m.input_price_per_1k_tokens == m.output_price_per_1k_tokens
               == m.cached_input_price_per_1k_tokens == 0 and m.default_available
               and m.context_window_tokens == 4096 and m.output_reserve_tokens == 1024 for m in models)
    assert p.same(probe["policy"], dict(model_names=list(host.policy.models),
                                       verified=[m.verified for m in models], available=True, pricing=0,
                                       context=4096, output_reserve=1024, hard_dispatch_ratio=0.8, ceilings_usd=0))
    assert p.same(host.policy.budget_cfg, dict(default_task_usd=0, default_run_usd=0, default_daily_usd=0))
    observation = p.historic(*history)
    assert observation["status"] == "NO_ALTERNATIVE" and observation["current_eligibility"] is None
    assert observation["exclusions"] == {p.ALIAS: "SAME_ARTIFACT", p.SECOND: "CURRENT_EVIDENCE_UNKNOWN"}
    print("HISTORY NO_ALTERNATIVE incumbent=SAME_ARTIFACT local-second=CURRENT_EVIDENCE_UNKNOWN")
    cases = [(p.DEFAULT, 1, 0), *((p.SECOND, n, 0) for n in (3072, 3073, 3276, 3277)),
             (p.SECOND, 1, 0.001), (p.ALIAS, 1, 0)]
    for (name, n, price), row in zip(cases, probe["direct"], strict=True):
        answer = host.decide(name, n, price=price)
        assert p.same(row, dict(requested=name, inputs=n, reserve=1024, estimated=price,
                                outcome=answer.outcome, request=answer.inputs_sha256, decision=answer.sha256()))
        print("ROW direct", name, n, price, answer.outcome, answer.inputs_sha256, answer.sha256())
    start = time.perf_counter()
    counts = dict(both=0, overreserve=0, blocked=0)
    measured = trial().observation
    for n in range(1, 4098):
        ans = host.decide(p.SECOND, n)
        proposed = ans.outcome == p.SECOND
        assert proposed == (n <= (4096 * 4) // 5)
        status = p.result_for(host.policy, ans, p.SECOND, n, measured, 100)
        assert status == ("TEST_ONLY_PROPOSAL" if n <= 4096 - 1024 else
                          "OVER_RESERVE" if n <= 3276 else "POLICY_DENIED")
        counts["blocked" if not proposed else
               "both" if status == "TEST_ONLY_PROPOSAL" else "overreserve"] += 1
    assert p.same(counts, probe["sweep"]["outcomes"])
    print("SWEEP 4097 both", counts["both"], "direct-only", counts["overreserve"],
          "neither", counts["blocked"], "seconds", round(time.perf_counter() - start, 3))
    for n, reason in ((3072, "TEST_ONLY_PROPOSAL"), (3073, "OVER_RESERVE"),
                      (3276, "OVER_RESERVE"), (3277, "POLICY_DENIED")):
        inspect_case(trial(n=n), reason)
    inspect_case(trial(p.DEFAULT, observation=trial().primary), "POLICY_UNVERIFIED")
    inspect_case(trial(p.ALIAS, observation=trial().primary), "PRIMARY_ALIAS")
    inspect_case(trial(observation=None), "DEPLOYMENT_UNKNOWN")
    for changes, reason in ((dict(available=False), "UNAVAILABLE"), (dict(expires=100), "STALE"),
                            (dict(deployment="slot-1"), "WRONG_IDENTITY"), (dict(verified=False), "UNVERIFIED")):
        inspect_case(trial(observation=replace(measured, **changes)), reason)


def refused(function, *args, **kwargs):
    try:
        function(*args, **kwargs)
    except (ValueError, KeyError, FileNotFoundError, PermissionError):
        return
    raise AssertionError


def contract():
    valid = trial()
    obs = valid.observation
    for name in ("other", "local-second ", 1, ["local-second"]):
        refused(trial, name=name)
    for value in (None, True, False, 0, -1, 4098, 1.0, float("inf"), float("nan"), "1", [1]):
        refused(trial, n=value)
    for value in (False, 0.0, 1, -1, float("inf"), float("nan"), "0"):
        refused(host.decide, p.SECOND, 1, price=value)
    for field in ("observed", "expires", "window", "available", "verified", "deployment", "artifact"):
        for value in ("", 0.0, float("nan"), [], {}):
            refused(trial, observation=replace(obs, **{field: value}))
    for bad in (dict(verified=1), dict(available=1), dict(observed=True), dict(expires=95),
                dict(observed=0), dict(window=True), dict(window=0), dict(window=4097)):
        refused(trial, observation=replace(obs, **bad))
    for value in (-1, True, 1.0, float("inf"), 2**63):
        refused(trial, now=value)
        refused(trial, budget_end=value)
    print("PASS strict-types finite-arithmetic bounded-observations")
    for bad, reason in ((dict(deployment=None), "DEPLOYMENT_UNKNOWN"),
                        (dict(artifact=p.PRIMARY[0]), "WRONG_IDENTITY"),
                        (dict(observed=101), "STALE"), (dict(window=None), "CONTEXT_UNKNOWN"),
                        (dict(window=4095), "OVER_RESERVE")):
        inspect_case(trial(observation=replace(obs, **bad)), reason)
    inspect_case(trial(primary=replace(valid.primary, available=True)), "PRIMARY_LOSS_UNCONFIRMED")
    inspect_case(trial(primary=None), "PRIMARY_LOSS_UNCONFIRMED")
    inspect_case(trial(budget_end=100), "BUDGET_EXPIRED")
    price = host.decide(p.SECOND, 1, price=0.001)
    assert price.outcome == "BLOCKED" and "exceeds run ceiling" in price.reasons[0]
    denied = host.gateway.decide(dict(kind="PERMISSION_CHECK", tool="dispatch", allowed_tools=[]))
    assert denied.outcome == "DENY"
    print("PASS zero-budget permission-denied")
    # A real proposal for a different comparison must be rejected even if the
    # candidate, current input length and version are identical.
    real = host.gateway.decide
    saved = []

    def capture(query):
        ans = real(query)
        saved.append(ans)
        return ans

    with patch.object(host.gateway, "decide", capture):
        inspect_case(valid, "TEST_ONLY_PROPOSAL")
    with patch.object(host.gateway, "decide", return_value=saved[0]):
        inspect_case(trial(), "REFUSED")
    for bad in (dict(kind=host.module.DecisionKind.PERMISSION_CHECK), dict(inputs_sha256="0"*64),
                dict(policy_version=True), dict(policy_version=2), dict(outcome=p.DEFAULT),
                dict(evidence=()), dict(evidence=(p.DEFAULT,)), dict(evidence=(p.SECOND, p.SECOND)),
                dict(reasons=())):
        with patch.object(host.gateway, "decide", lambda req: replace(real(req), **bad)):
            inspect_case(trial(), "REFUSED")
    with patch.object(host.gateway, "decide", side_effect=RuntimeError):
        inspect_case(trial(), "REFUSED")
    before_change = trial()
    with patch.object(host.policy.model(p.SECOND), "output_reserve_tokens", 0):
        inspect_case(before_change, "REFUSED")
    print("PASS decision-substitution policy-fault replay")


def security():
    for field, key, replacement in (("configured", "default_order", [p.DEFAULT, p.DEFAULT]),
                                     ("current", "execution", "PASS"), ("current", "context", 4096),
                                     ("current", "eligibility", True), ("s0_05", "status", "PASS")):
        forged = deepcopy(history)
        forged[0][field][key] = replacement
        refused(p.historic, *forged)
    for section, field, value in (("profiles", "tensors", True), ("profiles", "sha256", "0"*64),
                                  ("profiles", "file_type", 15.0), ("profiles", "declared_context", 4096),
                                  ("configured", "backend_id", "unexpected"),
                                  ("configured", "aliases", [p.ALIAS]), ("configured", "model", p.INC)):
        forged = deepcopy(history)
        forged[0][section]["nanbeige"][field] = value
        refused(p.historic, *forged)
    for idx in (1, 2):
        forged = deepcopy(history)
        forged[idx]["nanbeige"] = forged[idx][p.ALIAS]
        refused(p.historic, *forged)
    for raw in (b'{"x":1,"x":1}', b'{"x":NaN}', b'{"x":1e400}', b'{}{}', b"[]"):
        refused(p.parse, raw)
    print("PASS historic-alias substitution invented-runtime malformed")
    with patch.object(host.gateway, "decide") as propose:
        for change in (dict(candidate=p.DEFAULT), dict(inputs=3071), dict(reserve=0), dict(reserve=True),
                       dict(candidate="remote"), dict(candidates=[p.SECOND, p.SECOND]), dict(policy_version=1),
                       dict(endpoint="elsewhere"), dict(prompt="text"), dict(budget=1), dict(path="../x")):
            review = trial()
            bad = p.encode(p.parse(review.request) | change)
            assert review.check(bad)["status"] == "NO_ALTERNATIVE"
            assert review.check(review.request)["reason"] == "REVOKED_OR_REPLAY"
        for bad in (None, {}, 1, b"x"*257, b'{"inputs":1,"inputs":2}', trial().request):
            review = trial()
            assert review.check(bad)["reason"] == "REFUSED"
        review = trial()
        review.revoke()
        inspect_case(review, "REVOKED_OR_REPLAY")
        review = trial()
        review.now = 120
        inspect_case(review, "REFUSED")
        propose.assert_not_called()
    print("PASS changed-requests spent-challenges revocation")
    stop = Path.cwd() / "STOP"
    real = host.gateway.decide
    for action in ("revoke", "stop", "swap", "expire", "edit-query"):
        review = trial()

        def during(query):
            answer = real(query)
            if action == "revoke":
                review.revoke()
            elif action == "stop":
                stop.touch(exist_ok=False)
            elif action == "expire":
                review.now = review.budget_end
            elif action == "swap":
                review.observation = replace(review.observation, deployment="slot-1")
            else:
                query.payload["requested_tokens"] -= 1
            return answer

        with patch.object(host.gateway, "decide", during):
            inspect_case(review, "REFUSED")
        if action == "stop":
            assert host.policy.is_emergency_stopped()
            refused(trial)
            stop.unlink()
    print("PASS mid-check-stop evidence-change revoked expiry mutated-query")
    # Synthetic audit events only. No operations, sockets or credential lookups.
    for event in ("socket.connect", "socket.getaddrinfo", "subprocess.Popen", "os.system", "winreg.OpenKey",
                  "os.rename", "os.remove", "os.link", "os.putenv"):
        refused(sys.audit, event, "forbidden")
    refused(sys.audit, "open", "forbidden", "wb", os.O_WRONLY)
    print("PASS audit-denials")


def run_child(group):
    global host, history, probe
    cwd = Path.cwd()
    assert Path(sys.executable) == PYTHON and cwd == cwd.resolve() == Path(os.environ["HIVE_STATE_DIR"])
    assert cwd.parent == PACKET and re.fullmatch(r"w07-[a-z0-9_]{8}", cwd.name) and not any(cwd.iterdir())
    assert os.environ["HIVE_RESOURCE_FIXTURE"] == "1"
    sys.addaudithook(fence)
    initial, probe, history = inputs()
    sys.path.insert(0, str(ROOT))
    from scaffold.runner import stage_receipt
    module = stage_receipt._gateway_module()
    with (cwd / "policy.yaml").open("xb") as file:
        file.write(p.policy_bytes())
    host = p.Fixture(module, LIMIT)
    original = host.policy.budget_state()
    {"test": test, "contract": contract, "security": security}[group]()
    host.ready()
    assert p.same(original, host.policy.budget_state()) and list(cwd.iterdir()) == [host.path]
    if group == "security":
        missing, changed = trial(), trial()
        host.path.write_bytes(p.policy_bytes().replace(b'"default_run_usd": 0', b'"default_run_usd": 1'))
        inspect_case(changed, "REFUSED")
        refused(p.Fixture, module, LIMIT)
        host.path.unlink()
        inspect_case(missing, "REFUSED")
        refused(p.Fixture, module, LIMIT)
        assert not any(cwd.iterdir()) and p.same(original, host.policy.budget_state())
        print("PASS changed-and-missing-private-policy")
    assert inputs()[0] == initial
    print("PASS", group)


if __name__ == "__main__":
    try:
        if not (__debug__ and sys.flags.isolated and sys.dont_write_bytecode and sys.version_info[:2] == (3, 11)):
            raise ValueError
        assert os.name == "nt" and Path(__file__).resolve() == SCRIPT
        assert len(sys.argv) in (2, 3) and sys.argv[1] in ("test", "contract", "security")
        for source, pin in PINNED.items():
            if source.startswith("ops/"):
                read(ROOT / source, pin)
        sys.path.insert(0, str(ROOT / "ops"))
        import local_route_preflight as p
        if len(sys.argv) == 2:
            launch(sys.argv[1])
        else:
            assert sys.argv[2] == "--child"
            run_child(sys.argv[1])
    except Exception:
        trace = sys.exc_info()[2]
        lines = []
        while trace:
            if Path(trace.tb_frame.f_code.co_filename).name in (SCRIPT.name, "local_route_preflight.py"):
                lines.append(str(trace.tb_lineno))
            trace = trace.tb_next
        print("FAIL lines", " ".join(lines[:8]))
        raise SystemExit(1)
